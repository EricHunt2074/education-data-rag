from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.state import DataAgentState
from app.core.log import logger


async def filter_table(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    # 输出自定义数据
    runtime.stream_writer("过滤表和字段")

    try:
        # 处理逻辑

        return {}
    except Exception as e:
        logger.error(f"过滤表和字段失败: {str(e)}")
        raise