import yaml
from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.state import DataAgentState
from app.core.log import logger
from app.prompt.prompt_loader import load_prompt

"""
1. 利用大模型对收集的表和字段信息列表进行过滤， 产生需要的表名和字段名的字典  {表名：[字段名1， 字段名2]}
2. 对table_infos进行过滤，过滤掉不需要的表信息和字段信息
3. 返回过滤后的table_infos
"""
async def filter_table(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    # 输出自定义数据
    runtime.stream_writer({"stage": "过滤表和字段"})

    try:
        query = state["query"]
        table_infos = state["table_infos"]

        # 1. 利用大模型对收集的表和字段信息列表进行过滤， 产生需要的表名和字段名的字典  {表名：[字段名1， 字段名2]}
        template = PromptTemplate(
            template=load_prompt("filter_table_info"),
            input_variables=["query", "table_infos"]
        )
        output_parser = JsonOutputParser()
        chain = template | llm | output_parser
        result: dict[str, list[str]] = await chain.ainvoke({
            "query": query,
            "table_infos": yaml.dump(
                table_infos,
                allow_unicode=True, # 保留中文原文，不转换为unicode编码  ‘\u5317\u4eac’
                sort_keys=False, # 不要对数据中的字典中的属性进行排序，保持原来的顺序
            )
        }) # {表名：[字段名1， 字段名2]}

        # 2. 对table_infos进行过滤，过滤掉不需要的表信息和字段信息
        # 问题：在遍历数组过程删除数组元素 =》被删除元素的下一个元素没有被遍历
        # 解决：遍历浅拷贝的数组
        for table_info in table_infos[:]:
            table_name = table_info["name"]
            if table_name not in result:
                table_infos.remove(table_info)  # 过滤表信息
            else:
                for column in table_info["columns"][:]:
                    column_name = column["name"]
                    column_names = result[table_name]
                    if column_name not in column_names:
                        table_info["columns"].remove(column) # 过滤字段信息

        logger.info(f"过滤表和字段完成： {table_infos}")
        # 3. 返回过滤后的table_infos
        return {"table_infos": table_infos}
    except Exception as e:
        logger.error(f"过滤表和字段失败: {str(e)}")
        raise