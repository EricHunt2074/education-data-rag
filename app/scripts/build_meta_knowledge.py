import asyncio

from sqlalchemy.ext.asyncio import AsyncSession

from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import dw_mysql_client_manager, meta_mysql_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.core.log import logger
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.meta_knowledge_service import MetaKnowledgeService


"""
1. 初始化客户端
2. 创建业务对象， 先得创建session， 创建持久层对象
3. 调用业务方法进行构建
4. 如果成功提交事务，如果失败回滚事务
5. 无论成功还是失败，都要关闭客户端
"""
# 启动知识库的构建
async def start_build():
    logger.info("启动构建")
    # 初始化客户端
    embedding_client_manager.init_client()
    dw_mysql_client_manager.init_client()
    meta_mysql_client_manager.init_client()
    qdrant_client_manager.init_client()
    es_client_manager.init_client()

    try:
        # 创建session
        assert dw_mysql_client_manager.session_factory
        async with (
            dw_mysql_client_manager.session_factory() as dw_session,
            meta_mysql_client_manager.session_factory() as meta_session
        ):
            meta_session: AsyncSession
            # 创建业务对象
            service = MetaKnowledgeService(
                dw_mysql_repo=DWMysqlRepository(dw_session),
                meta_mysql_repo=MetaMysqlRepository(meta_session),
                value_es_repo=ValueESRepository(es_client_manager.client),
                column_qdrant_repo=ColumnQdrantRepository(qdrant_client_manager.client),
                metric_qdrant_repo=MetricQdrantRepository(qdrant_client_manager.client),
                embedding_client=embedding_client_manager.client
            )
            # 调用业务方法进行构建
            await service.build()
            # 构建完成， 提交事务
            # await dw_session.commit()  # 可以不写  =》 因为dw只有查询
            await meta_session.commit()
            logger.info("构建知识完成")
    except Exception as e:
        # 构建失败，回滚事务
        logger.error(f"构建知识库失败: {str(e)}")
        await meta_session.rollback()
    finally:
        # 无论成功还是失败，都要关闭客户端
        await dw_mysql_client_manager.close()
        await meta_mysql_client_manager.close()
        await qdrant_client_manager.close()
        await es_client_manager.close()






if __name__ == '__main__':
    asyncio.run(start_build())