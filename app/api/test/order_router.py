from fastapi import APIRouter

# 创建order模块的路由器
order_router = APIRouter()

# 使用路由器来注册路由
@order_router.get("/order")
def test_get():
    print("处理对/order的GET请求")
    return {"message": "/order的GET请求响应数据。。。"}

# 可以处理更多的路由