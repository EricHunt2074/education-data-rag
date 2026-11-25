import asyncio

from app.services.meta_knowledge_service import MetaKnowledgeService


# 启动知识库的构建
async def start_build():
    # 创建业务对象
    service = MetaKnowledgeService()
    # 调用业务方法进行构建
    await service.build()


if __name__ == '__main__':
    asyncio.run(start_build())