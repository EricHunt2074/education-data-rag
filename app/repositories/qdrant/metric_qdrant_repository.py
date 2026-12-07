from qdrant_client import AsyncQdrantClient

from app.conf.app_config import app_config
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant
from app.repositories.qdrant.metadata_qdrant_repository import MetadataQdrantRepository


class MetricQdrantRepository(MetadataQdrantRepository):
    def __init__(self, client: AsyncQdrantClient):
        super().__init__(client, app_config.qdrant.metric_collection)

    async def search(self, keyword_vector: list[float]) -> list[MetricInfoQdrant]:
        response = await self.client.query_points(
            collection_name=self.collection_name,
            query=keyword_vector,
            score_threshold=0.6,
        )
        return [MetricInfoQdrant(**point.payload) for point in response.points]
