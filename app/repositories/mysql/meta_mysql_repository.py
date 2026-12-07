from sqlalchemy import Select, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mysql.column_info_mysql import ColumnInfoMySQL
from app.models.mysql.column_metric_mysql import ColumnMetricMySQL
from app.models.mysql.knowledge_build_mysql import KnowledgeBuildMySQL
from app.models.mysql.metric_info_mysql import MetricInfoMySQL
from app.models.mysql.table_info_mysql import TableInfoMySQL

"""
操作mysql的meta库的持久层模块
"""
class MetaMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def replace_knowledge(
        self,
        tables: list[TableInfoMySQL],
        columns: list[ColumnInfoMySQL],
        metrics: list[MetricInfoMySQL],
        column_metrics: list[ColumnMetricMySQL],
        build: KnowledgeBuildMySQL,
    ) -> None:
        # MySQL 事务同时替换元数据及其外部索引地址。
        for model in (ColumnMetricMySQL, ColumnInfoMySQL, MetricInfoMySQL, TableInfoMySQL):
            await self.session.execute(delete(model))
        self.session.add_all([*tables, *columns, *metrics, *column_metrics])
        await self.session.merge(build)
        await self.session.flush()

    async def get_current_build(self) -> KnowledgeBuildMySQL | None:
        return await self.session.get(KnowledgeBuildMySQL, 1)

    # 获取指定id的字段信息
    async def get_column_info_by_id(self, column_id:str)->ColumnInfoMySQL:
        return await self.session.get(ColumnInfoMySQL, column_id)

    # 查询指定表的所有主键和外键字段信息列表
    async def get_key_column_infos(self, table_id: str)->list[ColumnInfoMySQL]:
        result = await self.session.execute(
            Select(ColumnInfoMySQL)
                .where(ColumnInfoMySQL.table_id==table_id)
                .where(ColumnInfoMySQL.role.in_(["primary_key", "foreign_key"]))
        )

        # return result.all()  # [row, row]
        return result.scalars().all()

    # 查询指定表的信息
    async def get_table_info_by_id(self, table_id:str)->TableInfoMySQL:
        return await self.session.get(TableInfoMySQL, table_id)
