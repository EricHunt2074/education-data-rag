from typing import TypedDict

"""
自定义状态：包含一些可变的状态数据
"""
class DataAgentState(TypedDict):
    query: str # 用户提问
    keywords: list[str] # 关键词列表
    sql: str # 生成SQL
    error: str # 校验SQL失败的错误信息