import yaml
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

MAX_FAIL_COUNT = 5

async def correct_sql(state: DataAgentState, runtime: Runtime[DataAgentContext]):

    # 如果失败次数超过了最大次数，报错
    if state["fail_count"]>MAX_FAIL_COUNT:
        raise Exception("校正SQL失败：超过最大失败次数")

    # 输出自定义数据
    runtime.stream_writer({"stage": "校正SQL"})

    try:
        query = state["query"]
        table_infos = state["table_infos"]
        metric_infos = state["metric_infos"]
        date_info = state["date_info"]
        db_info = state["db_info"]
        sql = state["sql"]
        error = state["error"]

        # 利用大模型生成sql
        template = PromptTemplate(
            template=load_prompt("correct_sql"),
            input_variables=["query", "table_infos", "metric_infos", "date_info", "db_info", "sql", "error"]
        )
        output_parser = StrOutputParser()
        chain = template | llm | output_parser
        sql: str = await chain.ainvoke({
            "query": query,
            "table_infos": yaml.dump(table_infos, allow_unicode=True, sort_keys=False),
            "metric_infos": yaml.dump(metric_infos, allow_unicode=True, sort_keys=False),
            "date_info": yaml.dump(date_info, allow_unicode=True, sort_keys=False),
            "db_info": yaml.dump(db_info, allow_unicode=True, sort_keys=False),
            "sql": sql,
            "error": error,
        })

        logger.info(f"校正SQL完成：{sql}")

        return {"sql": sql, "error": None}  # 自动跳转到validate_sql节点
    except Exception as e:
        logger.error(f"校正SQL失败: {str(e)}")
        raise