from typing import TypedDict

from langchain_huggingface import HuggingFaceEndpointEmbeddings

from app.repositories.es.value_es_repository import ValueESRepository
from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository


# 自定义上下文，包含一些不可变的依赖模块对象
class DataAgentContext(TypedDict):
    embedding_client: HuggingFaceEndpointEmbeddings  # 向量服务器客户端
    column_qdrant_repo: ColumnQdrantRepository  # 字段向量库
    metric_qdrant_repo: MetricQdrantRepository  # 指标向量库
    value_es_repo: ValueESRepository  # 字段值全文索引库
    meta_mysql_repo: MetaMysqlRepository  # 元数据库
    dw_mysql_repo: DWMysqlRepository  # 数据仓库