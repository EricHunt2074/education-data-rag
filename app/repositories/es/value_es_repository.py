from elasticsearch import AsyncElasticsearch

from app.models.es.value_info_es import ValueInfoES

"""
操作es库的字段值数据的持久层模块
"""
class ValueESRepository:
    index_name = "data-agent_value_index2"
    mappings = {
        "dynamic": False,
        "properties": {
            "id": {"type": "keyword", "index": False},
            "value": {"type": "text", "analyzer": "ik_max_word", "index": True},
            "type": {"type": "keyword", "index": False},
            "column_id": {"type": "keyword", "index": False},
            "column_name": {"type": "keyword", "index": False},
            "table_id": {"type": "keyword", "index": False},
            "table_name": {"type": "keyword", "index": False},
        }
    }

    def __init__(self, client: AsyncElasticsearch):
        self.client = client

    # 创建索引库
    async def _create_index(self):
        client = self.client
        index_name = self.index_name
        # 如果存在先删除
        if await client.indices.exists(index=index_name):
            await client.indices.delete(index=index_name)
        await client.indices.create(
            index=index_name,
            mappings=self.mappings
        )

    # 批量保存多个字段值信息列表
    async def insert_value_infos(self, value_infos: list[ValueInfoES]):
        # 创建索引库  如果存在先删除
        await self._create_index()

        # 需要进行分批处理
        batch_size = 50
        for i in range(0, len(value_infos), batch_size):
            batch_value_infos = value_infos[i:i+batch_size]

            # 遍历value_infos收集operations
            operations = []
            for value_info in batch_value_infos:
                operations.append({
                    "index": {
                        "_index": self.index_name
                    }
                })
                operations.append(value_info)

            # 批量插入多个文档
            await self.client.bulk(
                # operations=value_infos,
                operations=operations,
            )

    async def search(self, keyword:str)->list[ValueInfoES]:
        # 搜索
        result = await self.client.search(
            index=self.index_name,
            query={
                "match": {
                    "value": keyword
                }
            },
        )
        # print(result)
        # print(result["hits"]["hits"][0]["_source"])

        return [ValueInfoES(**item["_source"]) for item in result["hits"]["hits"]]
