import asyncio
import math
from datetime import timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi.encoders import jsonable_encoder
from langchain_huggingface import HuggingFaceEndpointEmbeddings
from qdrant_client.models import PointStruct

from app.conf.app_config import app_config
from app.conf.meta_config import meta_config
from app.core.log import logger
from app.models.es.value_info_es import ValueInfoES
from app.models.mysql.column_info_mysql import ColumnInfoMySQL
from app.models.mysql.column_metric_mysql import ColumnMetricMySQL
from app.models.mysql.knowledge_build_mysql import KnowledgeBuildMySQL
from app.models.mysql.metric_info_mysql import MetricInfoMySQL
from app.models.mysql.table_info_mysql import TableInfoMySQL
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


class MetaKnowledgeService:
    def __init__(
        self,
        dw_mysql_repo: DWMysqlRepository,
        meta_mysql_repo: MetaMysqlRepository,
        value_es_repo: ValueESRepository,
        column_qdrant_repo: ColumnQdrantRepository,
        metric_qdrant_repo: MetricQdrantRepository,
        embedding_client: HuggingFaceEndpointEmbeddings,
    ):
        self.dw_mysql_repo = dw_mysql_repo
        self.meta_mysql_repo = meta_mysql_repo
        self.value_es_repo = value_es_repo
        self.column_qdrant_repo = column_qdrant_repo
        self.metric_qdrant_repo = metric_qdrant_repo
        self.embedding_client = embedding_client

    async def build(self) -> KnowledgeBuildMySQL:
        await self._validate_source_schema()
        tables, columns, values = await self._read_warehouse()
        metrics = [
            MetricInfoMySQL(
                id=metric.name,
                name=metric.name,
                description=metric.description,
                relevant_columns=metric.relevant_columns,
                alias=metric.alias,
            )
            for metric in meta_config.metrics
        ]
        column_metrics = [
            ColumnMetricMySQL(column_id=column_id, metric_id=metric.id)
            for metric in metrics
            for column_id in metric.relevant_columns
        ]

        column_payloads = [
            ColumnInfoQdrant(
                id=column.id, name=column.name, type=column.type, role=column.role,
                examples=column.examples, description=column.description,
                alias=column.alias, table_id=column.table_id,
            )
            for column in columns
        ]
        metric_payloads = [
            MetricInfoQdrant(
                id=metric.id, name=metric.name, description=metric.description,
                alias=metric.alias, relevant_columns=metric.relevant_columns,
            )
            for metric in metrics
        ]
        texts = list(dict.fromkeys(
            text
            for payload in [*column_payloads, *metric_payloads]
            for text in (payload["name"], payload["description"], *payload["alias"])
            if text
        ))
        vectors = await self._embed(texts)
        column_points = self._points(column_payloads, vectors)
        metric_points = self._points(metric_payloads, vectors)

        revision = uuid4().hex
        build = KnowledgeBuildMySQL(
            id=1,
            es_index=f"{app_config.es.index_name}-{revision}",
            column_collection=f"{app_config.qdrant.column_collection}-{revision}",
            metric_collection=f"{app_config.qdrant.metric_collection}-{revision}",
        )

        # 索引以新版本名称写入。已有查询继续读取 MySQL 中发布的版本。
        try:
            await self.value_es_repo.build_index(build.es_index, values)
            await self.column_qdrant_repo.build_collection(build.column_collection, column_points)
            await self.metric_qdrant_repo.build_collection(build.metric_collection, metric_points)
            await self.meta_mysql_repo.replace_knowledge(tables, columns, metrics, column_metrics, build)
        except Exception:
            cleanup_results = await asyncio.gather(
                self.value_es_repo.discard_index(build.es_index),
                self.column_qdrant_repo.discard_collection(build.column_collection),
                self.metric_qdrant_repo.discard_collection(build.metric_collection),
                return_exceptions=True,
            )
            for error in cleanup_results:
                if isinstance(error, Exception):
                    logger.warning("清理未发布版本 {} 失败：{}", revision, error)
            raise

        logger.info(
            "已校验待发布版本 {}：{} 张表，{} 个字段，{} 个指标，{} 个指标字段关联，"
            "{} 条 Elasticsearch 记录，{} 个字段向量，{} 个指标向量",
            revision, len(tables), len(columns), len(metrics), len(column_metrics),
            len(values), len(column_points), len(metric_points),
        )
        return build

    async def _validate_source_schema(self) -> None:
        actual_types = await self.dw_mysql_repo.get_column_types()
        differences = []
        for table in meta_config.tables:
            for column in table.columns:
                actual = actual_types.get((table.name, column.name))
                expected = column.column_type.lower().replace(" ", "")
                if actual is None or actual.lower().replace(" ", "") != expected:
                    differences.append(f"{table.name}.{column.name} 期望 {expected}，实际 {actual or '缺失'}")
        if differences:
            raise ValueError("数仓结构和元数据配置不一致：\n" + "\n".join(differences))

    async def _read_warehouse(
        self,
    ) -> tuple[list[TableInfoMySQL], list[ColumnInfoMySQL], list[ValueInfoES]]:
        tables = []
        columns = []
        values = []
        for table in meta_config.tables:
            tables.append(TableInfoMySQL(
                id=table.name, name=table.name, role=table.role, description=table.description,
            ))
            for column in table.columns:
                column_id = f"{table.name}.{column.name}"
                samples = await self.dw_mysql_repo.get_column_values(
                    table.name, column.name, limit=0 if column.sync else 10,
                )
                samples = jsonable_encoder(samples, custom_encoder={Decimal: str, timedelta: str})
                columns.append(ColumnInfoMySQL(
                    id=column_id, name=column.name, type=column.column_type, role=column.role,
                    examples=samples[:10], description=column.description, alias=column.alias,
                    table_id=table.name,
                ))
                if column.sync:
                    for value in dict.fromkeys(str(sample) for sample in samples):
                        if value.strip():
                            values.append(ValueInfoES(
                                id=f"{column_id}.{value}", value=value, type=column.column_type,
                                column_id=column_id, column_name=column.name,
                                table_id=table.name, table_name=table.name,
                            ))
        return tables, columns, values

    async def _embed(self, texts: list[str]) -> dict[str, list[float]]:
        vectors = {}
        batch_size = 16
        size = app_config.qdrant.embedding_size
        for offset in range(0, len(texts), batch_size):
            batch = texts[offset:offset + batch_size]
            try:
                embedded = await asyncio.wait_for(
                    self.embedding_client.aembed_documents(batch), timeout=60,
                )
            except Exception as error:
                address = f"{app_config.embedding.host}:{app_config.embedding.port}"
                raise RuntimeError(f"向量化服务 {address} 处理失败") from error
            if len(embedded) != len(batch) or any(
                len(vector) != size or not all(math.isfinite(value) for value in vector)
                for vector in embedded
            ):
                raise ValueError(f"向量化返回无效，预期 {len(batch)} 个 {size} 维的有限数值向量")
            vectors.update(zip(batch, embedded))
        return vectors

    @staticmethod
    def _points(
        payloads: list[ColumnInfoQdrant] | list[MetricInfoQdrant], vectors: dict[str, list[float]],
    ) -> list[PointStruct]:
        return [
            PointStruct(
                id=str(uuid5(NAMESPACE_URL, f"{payload['id']}\0{text}")),
                payload=payload,
                vector=vectors[text],
            )
            for payload in payloads
            for text in dict.fromkeys((payload["name"], payload["description"], *payload["alias"]))
            if text
        ]
