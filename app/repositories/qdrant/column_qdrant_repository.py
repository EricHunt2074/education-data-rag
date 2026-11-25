from qdrant_client import AsyncQdrantClient

"""
操作qdrant库的字段数据的持久层模块
"""
class ColumnQdrantRepository:
    def __init__(self, client: AsyncQdrantClient):
        self.client = client
