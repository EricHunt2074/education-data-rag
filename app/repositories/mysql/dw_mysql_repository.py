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



