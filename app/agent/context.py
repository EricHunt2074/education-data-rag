from typing import TypedDict

from langchain_huggingface import HuggingFaceEndpointEmbeddings

from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


# 自定义上下文，包含一些不可变的依赖模块对象
class DataAgentContext(TypedDict):
    embedding_client: HuggingFaceEndpointEmbeddings  # 向量服务器客户端
    column_qdrant_repo: ColumnQdrantRepository  # 字段向量库
    metric_qdrant_repo: MetricQdrantRepository  # 指标向量库
    value_es_repo: ValueESRepository  # 字段值全文索引库
    meta_mysql_repo: MetaMysqlRepository  # 元数据库
    dw_mysql_repo: DWMysqlRepository  # 数据仓库


async def bind_knowledge_build(context: DataAgentContext) -> None:
    # 元数据库会话以 REPEATABLE READ 保持本次查询看到的版本与元数据一致。
    build = await context["meta_mysql_repo"].get_current_build()
    if build is None:
        raise RuntimeError("元知识库尚未发布，请先运行构建脚本。")
    context["value_es_repo"].index_name = build.es_index
    context["column_qdrant_repo"].collection_name = build.column_collection
    context["metric_qdrant_repo"].collection_name = build.metric_collection
