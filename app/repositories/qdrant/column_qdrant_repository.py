from qdrant_client import AsyncQdrantClient

from app.conf.app_config import app_config
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.repositories.qdrant.metadata_qdrant_repository import MetadataQdrantRepository


class ColumnQdrantRepository(MetadataQdrantRepository):
    def __init__(self, client: AsyncQdrantClient):
        super().__init__(client, app_config.qdrant.column_collection)

    async def search(self, keyword_vector: list[float]) -> list[ColumnInfoQdrant]:
        response = await self.client.query_points(
            collection_name=self.collection_name,
            query=keyword_vector,
            score_threshold=0.6,
        )
        return [ColumnInfoQdrant(**point.payload) for point in response.points]
