from contextlib import asynccontextmanager
from app.clients.embedding_client_manager import embedding_client_manager
from app.clients.es_client_manager import es_client_manager
from app.clients.mysql_client_manager import dw_mysql_client_manager, meta_mysql_client_manager
from app.clients.qdrant_client_manager import qdrant_client_manager
from fastapi import FastAPI


@asynccontextmanager
async def lifespan(app:FastAPI):
    # print("在应用初始化时执行一次，一般执行一些初始化操作，比如：初始化客户端")
    embedding_client_manager.init_client()
    dw_mysql_client_manager.init_client()
    meta_mysql_client_manager.init_client()
    qdrant_client_manager.init_client()
    es_client_manager.init_client()
    yield
    # print("在应用结束前执行一次，一般执行一些收尾操作，比如：关闭客户端")
    await dw_mysql_client_manager.close()
    await meta_mysql_client_manager.close()
    await qdrant_client_manager.close()
    await es_client_manager.close()