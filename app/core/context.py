import asyncio
from _contextvars import ContextVar, Token


"""
- 理解ContextVar:

  - 理解context对象：

    - 每个协程都有自己的上下文对象，互不干扰，可以向其中独立设置和获取不同变量名的数据

      => 协程1：context对象：{"aa": 数据1， "bb": 数据2}

      => 协程2：context对象：{"aa": 数据3， "bb": 数据4}

  - 理解ContextVar对象：

    -  我们可以通过ContextVar对象向当前协程的context对象中设置数据、获取数据和重置数据
    -  context_var = ContextVar("aa", default="abc") => 协程1和协程2的context对象：{"aa": "abc"}
           => 协程1：context_var.set("1111")  => 协程1的context对象：{"aa": "1111"}
           => 协程2：context_var.set("2222")  => 协程2的context对象：{"aa": "2222"}
           => 协程1：context_var.get()  => "1111"
           => 协程2：context_var.get()  => "2222"
           => 协程1：context_var.reset() => 协程1的context对象: {"aa": "abc"}

- 注意：

  - ContextVar对象本身并不存储数据，数据存储在协程的context对象中
  - ContextVar对象是多个context对象的共享代理对象
"""
# 创建一个用于保存请求id的context_var对象
_req_context_var = ContextVar("req_id", default="")

# 保存请求id
def set_request_id(req_id:str)->Token:
    return _req_context_var.set(req_id)

# 获取请求id
def get_request_id()->str:
    return _req_context_var.get()

# 重置请求id
def reset_request_id(token: Token):
    _req_context_var.reset(token)


if __name__ == '__main__':
    def other():
        print(get_request_id())

    async def req1():
        print("1---req1() ", get_request_id())  # abc
        token = set_request_id("111")
        token2 = set_request_id("1112")
        token3 = set_request_id("1113")
        await asyncio.sleep(1)
        print("2---req1() ", get_request_id())  # 111
        # other()
        await asyncio.sleep(1)
        reset_request_id(token)
        print("3---req1() ", get_request_id())  # abc

    async def req2():
        await asyncio.sleep(1)
        print("1---req2() ", get_request_id())  # abc
        token = set_request_id("222")
        await asyncio.sleep(2)
        print("2---req2() ", get_request_id())  # 222

    async def test():
        cor1 = req1()
        cor2 = req2()
        await asyncio.gather(cor1, cor2)

    asyncio.run(test())