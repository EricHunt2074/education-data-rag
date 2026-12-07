import asyncio
from typing import Optional

from sqlalchemy import text, Select
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine, AsyncSession, async_sessionmaker

from app.conf.app_config import DBConfig, app_config
from app.models.mysql.table_info_mysql import TableInfoMySQL

"""
用来操作mysql数据库数据的客户端管理器模块
"""
class MysqlClientManager:
    def __init__(self, config: DBConfig, *, isolation_level: str | None = None):
        self.config = config
        self.isolation_level = isolation_level
        self.client:Optional[AsyncEngine] = None  # AsyncEngine|None
        self.session_factory:Optional[async_sessionmaker] = None

    def database_url(self, *, include_database: bool = True) -> URL:
        return URL.create(
            "mysql+asyncmy",
            username=self.config.user,
            password=self.config.password,
            host=self.config.host,
            port=self.config.port,
            database=self.config.database if include_database else None,
            query={"charset": "utf8mb4"},
        )

    def init_client(self):
        self.client = engine = create_async_engine(
            self.database_url(),
            isolation_level=self.isolation_level,
            pool_size=10, # 连接池大小,初始创建的常驻连接数
            max_overflow=5, # 最大临时连接数
            # 获取连接时,首先返回常驻连接,如果用满了,创建临时连接返回,如果用满了,等待指定的时间
            # 在等待期内,如果有常驻连接返回,返回它,如果有临时连接释放,创建新的时时连接返回
            # 超时报错
        )
        self.session_factory = async_sessionmaker(
            self.client,  # 绑定客户端
            autobegin=True,  # 自动开启事务
            autoflush=False,  # 自动刷新(将未提交的更新刷新到暂存区 => 后面的查询可见)
        )

    async def close(self):
        await self.client.dispose()

# 创建用于操作dw库的客户端管理器对象
dw_mysql_client_manager = MysqlClientManager(app_config.db_dw)

# 创建用于操作meta库的客户端管理器对象
meta_mysql_client_manager = MysqlClientManager(app_config.db_meta, isolation_level="REPEATABLE READ")

if __name__ == '__main__':

    # 查询dim_customer表中的前2条数据
    async def test():
        # 初始化客户端
        dw_mysql_client_manager.init_client()

        # 执行sql查询
        # sql = "select * from dim_customer limit 2"
        sql = "select customer_name from dim_customer limit 2"
        # 创建会话
        # async with AsyncSession(
        #     dw_mysql_client_manager.client,
        #     autobegin=True, # 自动开启事务
        #     autoflush=False, # 自动刷新(将未提交的更新刷新到暂存区 => 后面的查询可见)
        # ) as session:
        assert dw_mysql_client_manager.session_factory  # 断言它有值, 就是一个可执行的函数对象
        async with dw_mysql_client_manager.session_factory() as session:
            # 通过会话来执行sql
            result = await session.execute(text(sql))
            # 读取数据
            """
            result.all(): 返回[row, row]  row对象包含当前行字段值的可遍历对象
            result.mappings().all(): 返回[rowMapping, rowMapping]  rowMapping对象包含当前行的字段名和字段值的可遍历对象
            result.scalars().all(): 返回[value, value]  value是第一列的字段值
            """
            # rows = result.all()
            # print(rows, type(rows), type(rows[0]))
            # for row in rows:
            #     for value in row:
            #         print(value)
            # print(rows[1].customer_name)

            # rows = result.mappings().all()
            # print(rows, type(rows), type(rows[0]))
            # for row in rows:
            #     for key, value in row.items():
            #         print(key, value)

            rows = result.scalars().all()
            print(rows, type(rows), type(rows[0]))
            for value in rows:
                print(value)


        # 关闭客户端\
        await dw_mysql_client_manager.close()


    # 测试添加和查询
    # 操作table_info
    async def test_orm():
        meta_mysql_client_manager.init_client()

        # 创建session
        assert meta_mysql_client_manager.session_factory
        async with meta_mysql_client_manager.session_factory() as session:
            # 向table_infos中添加一条记录
            table_info1 = TableInfoMySQL(
                id="dim_customer1",
                name="dim_customer1",
                role="dim",
                description="客户信息表1"
            )
            session.add(table_info1)  # insert ...

            # 向table_infos中添加多条记录
            table_info2 = TableInfoMySQL(
                id="dim_customer2",
                name="dim_customer2",
                role="dim",
                description="客户信息表2"
            )
            table_info3 = TableInfoMySQL(
                id="dim_customer3",
                name="dim_customer3",
                role="dim",
                description="客户信息表3"
            )
            session.add_all([table_info2, table_info3])

            # 提交事务
            await session.commit()

            # 从table_infos中查询一条记录
            table_info = await session.get(TableInfoMySQL, "dim_customer1")
            print(table_info, table_info.description)
            # 从table_infos中查询多条记录
            result = await session.execute(
                Select(TableInfoMySQL)
                .limit(2)
            )   # select * from table_info limit 2
            # table_infos = result.all()  # [row, row]
            table_infos:list[TableInfoMySQL] = result.scalars().all()
            print(table_infos)
            print(table_infos[0].description)


        await meta_mysql_client_manager.close()

    # 测试更新和删除
    # 操作table_info
    async def test_orm2():
        meta_mysql_client_manager.init_client()

        # 创建session
        assert meta_mysql_client_manager.session_factory
        async with meta_mysql_client_manager.session_factory() as session:
            # 更新
            table_info = await session.get(TableInfoMySQL, "dim_customer1")
            table_info.description = 'aaa'  # update语句

            # 删除
            await session.delete(table_info)  # delete语句

            # 提交事务
            await session.commit()

        await meta_mysql_client_manager.close()

    # asyncio.run(test())
    # asyncio.run(test_orm())
    asyncio.run(test_orm2())

