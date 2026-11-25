from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mysql.column_info_mysql import ColumnInfoMySQL
from app.models.mysql.column_metric_mysql import ColumnMetricMySQL
from app.models.mysql.metric_info_mysql import MetricInfoMySQL
from app.models.mysql.table_info_mysql import TableInfoMySQL

"""
操作mysql的meta库的持久层模块
"""
class MetaMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # 向table_info表中插入多条数据
    def add_table_infos(self, table_infos: list[TableInfoMySQL]):
        self.session.add_all(table_infos)  # insert

    # 向column_info表中插入多条数据
    def add_column_infos(self, column_infos: list[ColumnInfoMySQL]):
        self.session.add_all(column_infos)  # insert

    # 向metric_info表中插入多条数据
    def add_metric_infos(self, metric_infos: list[MetricInfoMySQL]):
        self.session.add_all(metric_infos)  # insert

    # 向column_metric表中插入多条数据
    def add_tcolumn_metrics(self, column_metrics: list[ColumnMetricMySQL]):
        self.session.add_all(column_metrics)  # insert