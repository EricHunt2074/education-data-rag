from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

"""
操作mysql的dw库的持久层模块
"""
class DWMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_column_types(self) -> dict[tuple[str, str], str]:
        result = await self.session.execute(text(
            "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE()"
        ))
        return {(table, column): column_type for table, column, column_type in result}

    async def get_column_values(self, table_name: str, column_name: str, limit: int = 10) -> list:
        quote = self.session.get_bind().dialect.identifier_preparer.quote_identifier
        table, column = quote(table_name), quote(column_name)
        sql = f"SELECT DISTINCT {column} FROM {table} WHERE {column} IS NOT NULL"
        if limit:
            sql += f" ORDER BY {column} LIMIT :limit"
        result = await self.session.execute(text(sql), {"limit": limit} if limit else {})
        return result.scalars().all()

    # 查询数据库信息（名称和版本）
    async def get_db_info(self)->dict[str,str]:
        # 数据库名称
        name = self.session.bind.dialect.name
        # 版本号
        result = await self.session.execute(text("select version()"))
        # version = result.scalars().all()[0]
        version:str = result.scalar()

        return {"dialect": name, "version": version}

    # 校验SQL
    async def validate_sql(self, sql: str):
        await self.session.execute(text(f"explain {sql}"))
        # raise Exception("SQL中的字段名可能有问题")

    # 执行sql查询
    async def execute_sql(self, sql:str)->list:
        result = await self.session.execute(text(sql))
        # return result.mappings().all()  # [rowMapping, rowMapping]  包含字段名和字段值的对象列表
        return [dict(item) for item in result.mappings().all()]

