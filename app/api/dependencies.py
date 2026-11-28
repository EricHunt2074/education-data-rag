from fastapi.params import Depends

from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import meta_mysql_client_manager, dw_mysql_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository
from app.services.query_service import QueryService


async def get_dw_session():
    async with dw_mysql_client_manager.session_factory() as session:
        # return session  # 函数直接结束，在结束前会自动关闭session
        yield session  # 返回session， 但函数没有结束，外部处理完后回到此继续向下执行，跳出with,会自动关闭session

async def get_meta_session():
    async with meta_mysql_client_manager.session_factory() as session:
        # return session  # 函数直接结束，在结束前会自动关闭session
        yield session  # 返回session， 但函数没有结束，外部处理完后回到此继续向下执行，跳出with,会自动关闭session

# 返回依赖的查询业务对象的函数
def get_query_service(
    dw_session=Depends(get_dw_session),
    meta_session=Depends(get_meta_session)
):

    return QueryService(
        dw_mysql_repo=DWMysqlRepository(dw_session),
        meta_mysql_repo=MetaMysqlRepository(meta_session),
        value_es_repo=ValueESRepository(es_client_manager.client),
        column_qdrant_repo=ColumnQdrantRepository(qdrant_client_manager.client),
        metric_qdrant_repo=MetricQdrantRepository(qdrant_client_manager.client),
        embedding_client=embedding_client_manager.client
    )