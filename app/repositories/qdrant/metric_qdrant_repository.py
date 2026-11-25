from qdrant_client import AsyncQdrantClient

"""
操作qdrant库的指标数据的持久层模块
"""
class MetricQdrantRepository:
    def __init__(self, client: AsyncQdrantClient):
        self.client = client
