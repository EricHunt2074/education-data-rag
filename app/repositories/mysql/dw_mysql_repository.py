from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

"""
操作mysql的dw库的持久层模块
"""
class DWMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # 查询指定表中指定字段的指定数量的值列表
    async def get_column_values(self, table_name, column_name, limit: int=10)->list:
        sql = ""
        if limit==0:
            sql = f"select distinct {column_name} from {table_name}"
        else:
            sql = f"select distinct {column_name} from {table_name} limit {limit}"

        result = await self.session.execute(text(sql))

        # return result.all()  # list[row, row]  => list[val, val]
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

