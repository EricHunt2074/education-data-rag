from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import PromptTemplate
from langgraph.runtime import Runtime

from app.agent.context import DataAgentContext
from app.agent.llm import llm
from app.agent.state import DataAgentState
from app.core.log import logger
from app.models.qdrant.column_info_qdrant import ColumnInfoQdrant
from app.prompt.prompt_loader import load_prompt

"""
1. 使用大模型对提问提取语义化的关键词，并与jieba提取的keywords进行去重合并 =》 keywords:list[str]
2. 去keywords进行批量向量化 =》 keyword_vectors: list[list[float]]
3. 遍历每个keyword_vector， 去Qdrant库匹配出字段信息列表， 并去重合并   =》 recall_columns: list[ColumnInfoQdrant]
4. 返回recall_columns
"""
async def recall_column(state: DataAgentState, runtime: Runtime[DataAgentContext]):
    # 输出自定义数据
    runtime.stream_writer("召回字段")

    try:
        query = state["query"]
        keywords = state["keywords"]
        embedding_client = runtime.context["embedding_client"]
        column_qdrant_repo = runtime.context["column_qdrant_repo"]

        # 1. 使用大模型对提问提取语义化的关键词，并与jieba提取的keywords进行去重合并 =》 keywords:list[str]
        template = PromptTemplate(
            template=load_prompt("extend_keywords_for_column_recall"),
            input_variables=["query"]
        )
        output_parser = JsonOutputParser()
        chain = template | llm | output_parser
        result:list[str] = await chain.ainvoke({"query": query})
        logger.info(f"recall_column llm keywords={result}")
        keywords = list(set(result + keywords))

        # 2. 去keywords进行批量向量化 =》 keyword_vectors: list[list[float]]
        keyword_vectors: list[list[float]] = await embedding_client.aembed_documents(keywords)

        # 3. 遍历每个keyword_vector， 去Qdrant库匹配出字段信息列表， 并去重合并   =》 recall_columns: list[ColumnInfoQdrant]

        recall_columns_dict:dict[str, ColumnInfoQdrant] = {}
        for keyword_vector in keyword_vectors:
            column_infos: list[ColumnInfoQdrant] = await column_qdrant_repo.search(keyword_vector)
            for column_info in column_infos:
                recall_columns_dict[column_info["id"]] = column_info
        recall_columns = list(recall_columns_dict.values())

        logger.info(f"召回字段完成： {recall_columns}")

        # 4. 返回recall_columns
        return {"recall_columns": recall_columns}

        return {}
    except Exception as e:
        logger.error(f"召回字段失败: {str(e)}")
        raise