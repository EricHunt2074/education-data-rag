from fastapi import APIRouter

# 创建product模块的路由器
product_router = APIRouter()

# 使用路由器来注册路由
@product_router.get("/product")
def test_get():
    print("处理对/product的GET请求")
    return {"message": "/product的GET请求响应数据。。。"}

# 可以处理更多的路由