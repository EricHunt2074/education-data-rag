from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def validate_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    # 输出自定义数据
    runtime.stream_writer({"stage": "校验SQL"})

    try:
        sql = state["sql"]
        dw_mysql_repo = runtime.context["dw_mysql_repo"]
        # 利用expain对sql语法进行校验
        await dw_mysql_repo.validate_sql(sql)
        logger.info("sql校验通过")
        return {"error": None}  # 自动跳转到execute_sql节点
    except Exception as e:
        logger.error(f"校验SQL失败: {str(e)}")
        # 校验失败，失败次数加1
        return {"error": f"校验SQL失败: {str(e)}", "fail_count": state["fail_count"]+1} # 自动跳转到correct_sql节点