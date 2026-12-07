from hashlib import sha256

from elasticsearch import AsyncElasticsearch

from app.conf.app_config import app_config
from app.models.es.value_info_es import ValueInfoES


class ValueESRepository:
    def __init__(self, client: AsyncElasticsearch):
        self.client = client
        self.index_name = app_config.es.index_name

    async def build_index(self, name: str, values: list[ValueInfoES]) -> None:
        await self.client.indices.create(
            index=name,
            mappings={
                "dynamic": False,
                "properties": {
                    "id": {"type": "keyword", "index": False},
                    "value": {"type": "text", "analyzer": app_config.es.analyzer},
                    "type": {"type": "keyword", "index": False},
                    "column_id": {"type": "keyword", "index": False},
                    "column_name": {"type": "keyword", "index": False},
                    "table_id": {"type": "keyword", "index": False},
                    "table_name": {"type": "keyword", "index": False},
                },
            },
        )
        batch_size = 200
        for offset in range(0, len(values), batch_size):
            operations = []
            for value in values[offset:offset + batch_size]:
                document_id = sha256(value["id"].encode("utf-8")).hexdigest()
                operations.extend(({"index": {"_id": document_id}}, value))
            response = await self.client.bulk(index=name, operations=operations)
            if response["errors"]:
                failed = next(item["index"] for item in response["items"] if "error" in item["index"])
                raise RuntimeError(f"Elasticsearch 索引 {name} 写入失败，状态码 {failed['status']}")

        await self.client.indices.refresh(index=name)
        count = (await self.client.count(index=name))["count"]
        if count != len(values):
            raise RuntimeError(f"Elasticsearch 索引 {name} 应有 {len(values)} 条记录，实际有 {count} 条")

    async def discard_index(self, name: str) -> None:
        await self.client.options(ignore_status=404).indices.delete(index=name)

    async def search(self, keyword: str) -> list[ValueInfoES]:
        result = await self.client.search(index=self.index_name, query={"match": {"value": keyword}})
        return [ValueInfoES(**hit["_source"]) for hit in result["hits"]["hits"]]
