import argparse
import asyncio
import json
from contextlib import AsyncExitStack
from pathlib import Path

import yaml

from finetune.dataset import DATASET, digest, load_split

TABLE_MARK = "可用数据表信息如下：\n"
METRIC_MARK = "可参考的指标信息如下：\n"
DATE_MARK = "当前的时间信息如下：\n"


def parse_args():
    parser = argparse.ArgumentParser(description="采集问数图的实际检索上下文，在 SQL 生成前停止")
    parser.add_argument("--data-dir", type=Path, default=DATASET)
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.timeout <= 0 or (args.limit is not None and args.limit <= 0):
        parser.error("--timeout 和 --limit 必须为正数")
    return args


def question_from(prompt: str, task: str) -> str:
    if task == "correct_sql":
        return prompt.split("原始用户查询如下：\n", 1)[1].split("\n\n待纠正的 SQL 如下：", 1)[0].strip()
    return prompt.split("用户查询如下：\n", 1)[1].rsplit("\n\n输出：", 1)[0].strip()


def replace_retrieval(prompt: str, tables: list, metrics: list) -> str:
    table_start = prompt.index(TABLE_MARK) + len(TABLE_MARK)
    date_start = prompt.index(DATE_MARK, table_start)
    return (
        prompt[:table_start]
        + yaml.safe_dump(tables, allow_unicode=True, sort_keys=False).strip()
        + "\n\n" + METRIC_MARK
        + yaml.safe_dump(metrics, allow_unicode=True, sort_keys=False).strip()
        + "\n\n" + prompt[date_start:]
    )


async def capture(args):
    from app.agent.context import bind_knowledge_build
    from app.agent.graph import compiled_graph
    from app.clients.embedding_client_manager import embedding_client_manager
    from app.clients.es_client_manager import es_client_manager
    from app.clients.mysql_client_manager import dw_mysql_client_manager, meta_mysql_client_manager
    from app.clients.qdrant_client_manager import qdrant_client_manager
    from app.core.log import logger
    from app.repositories.es.value_es_repository import ValueESRepository
    from app.repositories.mysql.dw_mysql_repository import DWMysqlRepository
    from app.repositories.mysql.meta_mysql_repository import MetaMysqlRepository
    from app.repositories.qdrant.column_qdrant_repository import ColumnQdrantRepository
    from app.repositories.qdrant.metric_qdrant_repository import MetricQdrantRepository

    # 正常图会记录检索详情，采集只把上下文写入指定的本地缓存。
    logger.remove()
    turns = load_split(args.data_dir, "sql", args.split)[:args.limit]
    data_hash = digest(args.data_dir / f"sql_{args.split}.jsonl")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    successful = 0
    async with AsyncExitStack() as stack:
        stream = stack.enter_context(args.output.open("x", encoding="utf-8"))
        for manager in (dw_mysql_client_manager, meta_mysql_client_manager, qdrant_client_manager, es_client_manager):
            manager.init_client()
            stack.push_async_callback(manager.close)
        embedding_client_manager.init_client()
        for turn in turns:
            row = {"id": turn.sample_id, "dataset_sha256": data_hash}
            try:
                prompt = turn.prompt[-1]["content"]
                query = question_from(prompt, turn.task)
                async with (
                    dw_mysql_client_manager.session_factory() as dw_session,
                    meta_mysql_client_manager.session_factory() as meta_session,
                ):
                    context = {
                        "dw_mysql_repo": DWMysqlRepository(dw_session),
                        "meta_mysql_repo": MetaMysqlRepository(meta_session),
                        "value_es_repo": ValueESRepository(es_client_manager.client),
                        "column_qdrant_repo": ColumnQdrantRepository(qdrant_client_manager.client),
                        "metric_qdrant_repo": MetricQdrantRepository(qdrant_client_manager.client),
                        "embedding_client": embedding_client_manager.client,
                    }
                    await bind_knowledge_build(context)
                    state = await asyncio.wait_for(
                        compiled_graph.ainvoke(
                            {"query": query, "fail_count": 0}, context=context,
                            interrupt_before=["generate_sql"],
                        ),
                        timeout=args.timeout,
                    )
                if "sql" in state or "table_infos" not in state or "metric_infos" not in state:
                    raise RuntimeError("graph_did_not_stop_at_retrieval_boundary")

                tables, metrics = state["table_infos"], state["metric_infos"]
                row.update(
                    messages=[{"role": "user", "content": replace_retrieval(prompt, tables, metrics)}],
                    table_names=[table["name"] for table in tables],
                    table_columns={table["name"]: [column["name"] for column in table["columns"]] for table in tables},
                    knowledge_index=context["value_es_repo"].index_name,
                )
                successful += 1
            except Exception as error:
                row["error"] = type(error).__name__
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            stream.flush()
    print(f"实际召回已采集 {successful}/{len(turns)} 条。")
    if not successful:
        raise SystemExit("全部实际召回采集失败，请检查后端服务、元知识库和应用的 LLM 配置。")


if __name__ == "__main__":
    asyncio.run(capture(parse_args()))
