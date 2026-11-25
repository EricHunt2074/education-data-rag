from sqlalchemy.ext.asyncio import AsyncSession

"""
操作mysql的meta库的持久层模块
"""
class MetaMysqlRepository:
    def __init__(self, session: AsyncSession):
        self.session = session
