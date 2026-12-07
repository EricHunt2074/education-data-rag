from qdrant_client import AsyncQdrantClient, models

from app.conf.app_config import app_config


class MetadataQdrantRepository:
    def __init__(self, client: AsyncQdrantClient, collection_name: str):
        self.client = client
        self.collection_name = collection_name

    async def build_collection(self, name: str, points: list[models.PointStruct]) -> None:
        await self.client.create_collection(
            collection_name=name,
            vectors_config=models.VectorParams(
                size=app_config.qdrant.embedding_size,
                distance=models.Distance.COSINE,
            ),
        )
        batch_size = 50
        for offset in range(0, len(points), batch_size):
            await self.client.upsert(
                collection_name=name,
                points=points[offset:offset + batch_size],
                wait=True,
            )

        count = (await self.client.count(collection_name=name, exact=True)).count
        if count != len(points):
            raise RuntimeError(f"Qdrant 集合 {name} 应有 {len(points)} 个向量，实际有 {count} 个")

    async def discard_collection(self, name: str) -> None:
        if await self.client.collection_exists(collection_name=name):
            await self.client.delete_collection(collection_name=name)
