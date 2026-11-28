import asyncio

import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from starlette.responses import StreamingResponse

from app.api.test.order_router import order_router
from app.api.test.product_router import product_router

# 技术点1: 处理不同类型的请求
# 技术点2：获取不同类型的参数
# 技术点3：使用路由器
# 技术点4：SSE流式响应
# 技术点5：生命周期
# 技术点6：中间件
# 技术点7：依赖注入


# 创建应用对象
app = FastAPI()

# 技术点4：SSE流式响应

async def fake_stream():
    for i in range(10):
        yield 'data: {"data":"abc"} \n\n'
        await asyncio.sleep(1)

async def call_async_generator():
    async for chunk in fake_stream():
        print("---", chunk)


@app.get("/sse")
def test_sse():
    print("处理对/sse的get请求")
    return StreamingResponse(fake_stream(), media_type="text/event-stream")

# 技术点3：使用路由器
# 一个项目包含多个功能模块： product模块（8） / order模块（12）， 所有接口定义一个文件中太大
# 按功能模块拆分分别定义多个路由接口， 每个模块中使用路由器来管理自己模块中的所有路由
# 注册路由器
app.include_router(product_router, prefix="/v1")
app.include_router(order_router, prefix="/v2")



# 技术点2：获取不同类型的参数
"""
- 3种携带文本参数的方式
  - query参数：请求路径？后面的参数，如：/xxx?name=tom&age=12
  - path参数：看似像路径，与路由路径占位对应的部分，如：路由路径：/xxx/{id}，请求：/xxx/2
  - body参数：请求体参数，一般是json格式，如：{"name": "tom", "age": 12}
- 路由函数接收3种不同的参数
  - 接收 body参数：BaseModel子类型的形参
  - 接收path参数：与路由路径中占位同名的形参
  - 接收query参数：其它形参
"""

class BodyParams(BaseModel):
    name: str
    age: int

@app.post("/params/{id}")
def test_params(body_params: BodyParams, id: int, sex:str):
    print("处理对/params的POST请求", id, body_params.name, body_params.age, sex)
    return {"id": id, "name": body_params.name, "age": body_params.age, "sex": sex}




# 技术点1: 处理不同类型的请求
@app.get("/xxx")
def test_get():
    print("处理对/xxx的GET请求")
    return {"data": "/xxx的GET请求的响应数据。。。。"}
@app.post("/xxx")
def test_post():
    print("处理对/xxx的POST请求")
    return {"data": "/xxx的POST请求的响应数据。。。。"}




if __name__ == '__main__':
    uvicorn.run(app, host="0.0.0.0", port=8000)
    # asyncio.run(call_async_generator())