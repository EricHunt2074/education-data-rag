from app.services.query_service import QueryService


# 返回依赖的查询业务对象的函数
def get_query_service():
    return QueryService()