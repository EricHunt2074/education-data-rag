from typing import TypedDict

from app.models.es.value_info_es import ValueInfoES
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.models.qdrant.metric_info_qdrant import MetricInfoQdrant


# 列信息封装实体
class ColumnInfoState(TypedDict):
    name: str
    type: str
    role: str
    examples: list
    description: str
    alias: list[str]

# 表信息封装实体
class TableInfoState(TypedDict):
    name: str
    role: str
    description: str
    columns: list[ColumnInfoState]

# 指标信息封装实体
class MetricInfoState(TypedDict):
    name: str
    description: str
    relevant_columns: list[str]
    alias: list[str]


# 当前日期时间的状态信息
class DateInfoState(TypedDict):
    date: str # 年月日
    weekday: str # 星期
    quarter: str # 季度  Q1-Q4

# 数据库信息
class DBInfoState(TypedDict):
    version: str # 版本号
    dialect: str # 数据库名称

"""
自定义状态：包含一些可变的状态数据
"""
class DataAgentState(TypedDict):
    query: str # 用户提问
    keywords: list[str] # 关键词列表
    sql: str # 生成SQL
    error: str # 校验SQL失败的错误信息
    recall_columns: list[ColumnInfoQdrant] # 召回字段信息列表
    recall_metrics: list[MetricInfoQdrant] # 召回指标信息列表
    recall_values: list[ValueInfoES] # 召回字段值信息列表
    table_infos: list[TableInfoState] # 带字段信息列表的表信息列表
    metric_infos: list[MetricInfoState] # 指标信息列表
    date_info: DateInfoState # 当前日期信息
    db_info: DBInfoState # 数据库信息
    fail_count: int # 校验失败的次数