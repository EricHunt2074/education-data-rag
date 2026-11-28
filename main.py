import uuid

import uvicorn
from fastapi import FastAPI
from starlette.requests import Request

from app.api.routers.query_router import query_router
from app.core import lifespan
from app.core.context import set_request_id

# 创建应用对象
app = FastAPI(lifespan=lifespan)

# 注册路由器
app.include_router(query_router)

# 请求中断件
@app.middleware("http")
async def midlleware_fun(request: Request, call_next):
    # 创建请求id并保存
    set_request_id(str(uuid.uuid4()))

    # 调用目标路由，得到返回的响应
    # 返回响应给客户端
    return await call_next(request)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
