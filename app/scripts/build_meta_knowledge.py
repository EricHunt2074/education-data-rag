import asyncio
from contextlib import AsyncExitStack

from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import dw_mysql_client_manager, meta_mysql_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.core.log import configure_log_file, logger
from app.models.mysql.base import Base
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.meta_knowledge_service import MetaKnowledgeService


async def ensure_meta_database() -> None:
    manager = meta_mysql_client_manager
    engine = manager.client
    try:
        async with engine.connect():
            pass
    except OperationalError as error:
        if error.orig.args[0] != 1049:  # ER_BAD_DB_ERROR
            raise
        bootstrap = create_async_engine(manager.database_url(include_database=False))
        try:
            name = bootstrap.dialect.identifier_preparer.quote_identifier(manager.config.database)
            async with bootstrap.begin() as connection:
                await connection.execute(text(f"CREATE DATABASE IF NOT EXISTS {name} CHARACTER SET utf8mb4"))
        finally:
            await bootstrap.dispose()

async def ensure_meta_tables() -> None:
    async with meta_mysql_client_manager.client.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        engines = dict((await connection.execute(text(
            "SELECT TABLE_NAME, ENGINE FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA = DATABASE()"
        ))).all())
        unsupported = [name for name in Base.metadata.tables if engines.get(name) != "InnoDB"]
        if unsupported:
            raise RuntimeError(f"元知识库表必须使用 InnoDB：{', '.join(unsupported)}")


async def start_build() -> None:
    logger.info("构建元知识库：{} → {}", dw_mysql_client_manager.config.database, meta_mysql_client_manager.config.database)
    async with AsyncExitStack() as stack:
        for manager in (dw_mysql_client_manager, meta_mysql_client_manager, qdrant_client_manager, es_client_manager):
            manager.init_client()
            stack.push_async_callback(manager.close)

        await ensure_meta_database()
        embedding_client_manager.init_client()
        engine = meta_mysql_client_manager.client
        # 使用独立连接持有 MySQL 命名锁，锁持续到本次发布事务提交。
        lock = {"name": f"build-meta:{meta_mysql_client_manager.config.database}"}
        async with engine.connect() as lock_connection:
            acquired = await lock_connection.scalar(text("SELECT GET_LOCK(:name, 0)"), lock)
            if acquired != 1:
                raise RuntimeError("已有元知识库构建正在运行")

            try:
                await ensure_meta_tables()
                async with (
                    dw_mysql_client_manager.session_factory() as dw_session,
                    meta_mysql_client_manager.session_factory.begin() as meta_session,
                ):
                    service = MetaKnowledgeService(
                        dw_mysql_repo=DWMysqlRepository(dw_session),
                        meta_mysql_repo=MetaMysqlRepository(meta_session),
                        value_es_repo=ValueESRepository(es_client_manager.client),
                        column_qdrant_repo=ColumnQdrantRepository(qdrant_client_manager.client),
                        metric_qdrant_repo=MetricQdrantRepository(qdrant_client_manager.client),
                        embedding_client=embedding_client_manager.client,
                    )
                    build = await service.build()
                    names = build.es_index, build.column_collection, build.metric_collection
            finally:
                await lock_connection.scalar(text("SELECT RELEASE_LOCK(:name)"), lock)

    logger.info("元知识库发布完成。Elasticsearch：{}，Qdrant 字段：{}，Qdrant 指标：{}", *names)


if __name__ == "__main__":
    configure_log_file("build_meta_knowledge.log")
    asyncio.run(start_build())
