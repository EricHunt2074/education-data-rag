import argparse
import json
import os
from collections import defaultdict
from contextlib import ExitStack
from pathlib import Path
from statistics import quantiles
from time import perf_counter
from urllib.parse import urlsplit

from finetune.dataset import DATASET, SCHEMA, digest, jsonl, load_split, new_output_dir, qwen_prompt, write_json


def parse_args():
    parser = argparse.ArgumentParser(description="比较教育问数 SQL 或结构化策略的模型基线")
    parser.add_argument("--backend", choices=("api", "local"), required=True)
    parser.add_argument("--app-config", type=Path, help="使用现有应用配置中的 llm 段")
    parser.add_argument("--base-url", help="OpenAI 兼容服务的 /v1 base URL")
    parser.add_argument("--model", help="OpenAI 兼容接口的模型名")
    parser.add_argument("--api-key-env", default="SILICONFLOW_API_KEY")
    parser.add_argument("--api-options", default="{}", help="提供商额外参数 JSON，例如关闭思考的选项")
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--adapter-dir", type=Path)
    parser.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    parser.add_argument("--data-dir", type=Path, default=DATASET)
    parser.add_argument("--track", choices=("sql", "policy"), default="sql")
    parser.add_argument("--split", choices=("validation", "test"), default="test")
    parser.add_argument("--schema", type=Path, default=SCHEMA)
    parser.add_argument("--rag-contexts", type=Path, help="使用采集脚本产出的实际检索上下文")
    parser.add_argument("--allow-rag-to-api", action="store_true", help="允许将缓存的检索上下文发给非回环 API")
    parser.add_argument("--mysql", action="store_true", help="用专用只读账号比较标准 SQL 和模型 SQL 的实际结果")
    parser.add_argument("--database", default="edu")
    parser.add_argument("--max-rows", type=int, default=1000)
    parser.add_argument("--sql-timeout", type=int, default=5)
    parser.add_argument("--request-timeout", type=float, default=90)
    parser.add_argument("--max-new-tokens", type=int, default=768)
    parser.add_argument("--max-input-tokens", type=int, default=4096)
    parser.add_argument("--limit", type=int, help="只跑前几条助手回合，适合冒烟")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.backend == "local" and not args.model_dir:
        parser.error("local 后端需要 --model-dir")
    if args.backend == "api" and (args.model_dir or args.adapter_dir):
        parser.error("API 模式使用 --model / --base-url，模型文件仅适用于 local 模式")
    if args.rag_contexts and args.track != "sql":
        parser.error("实际召回缓存仅用于 sql 轨道")
    if min(args.max_rows, args.sql_timeout, args.request_timeout, args.max_new_tokens, args.max_input_tokens, args.limit if args.limit is not None else 1) <= 0:
        parser.error("长度、超时、行数和条数上限必须为正数")
    return args


def api_generator(args, stack):
    import httpx
    import yaml

    config = {}
    if args.app_config:
        config = yaml.safe_load(args.app_config.read_text(encoding="utf-8"))["llm"]
    url = args.base_url or config.get("base_url")
    model = args.model or config.get("model_name")
    parsed = urlsplit(url or "")
    if not model or parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("API 模式需要有效的 --base-url 和 --model，或 --app-config")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("API base URL 中不能含凭据、查询参数或 fragment")
    loopback = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    key = os.getenv(args.api_key_env) if not loopback or args.api_key_env != "SILICONFLOW_API_KEY" else None
    if url.rstrip("/") == str(config.get("base_url", "")).rstrip("/"):
        key = key or config.get("api_key")
    if not loopback and (not key or parsed.scheme != "https"):
        raise ValueError("非回环 API 需要 HTTPS 和 API 密钥")
    if args.rag_contexts and not loopback and not args.allow_rag_to_api:
        raise ValueError("检索缓存可能含业务样例，经确认可外发后使用 --allow-rag-to-api")
    options = json.loads(args.api_options)
    reserved = {"messages", "model", "stream", "max_tokens", "temperature", "n"}
    if not isinstance(options, dict) or reserved.intersection(options):
        raise ValueError("--api-options 必须是 JSON 对象，且不能覆盖公共评测参数")
    client = stack.enter_context(httpx.Client(
        timeout=args.request_timeout, trust_env=not loopback,
        headers={"Authorization": f"Bearer {key}"} if key else {},
    ))

    def generate(messages):
        response = client.post(url.rstrip("/") + "/chat/completions", json={
            **options, "model": model, "messages": messages, "temperature": 0,
            "max_tokens": args.max_new_tokens, "stream": False,
        })
        response.raise_for_status()
        choice = response.json()["choices"][0]
        return choice["message"].get("content") or "", choice.get("finish_reason")

    return generate, {"model": model, "endpoint": url}


def local_generator(args):
    import torch
    from transformers import AutoModelForCausalLM
    from finetune.train_lora import load_tokenizer

    tokenizer = load_tokenizer(args.model_dir)
    device = ("cuda" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("当前 PyTorch 环境未检测到 CUDA")
    dtype = torch.float32 if device == "cpu" else (
        torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    )
    model = AutoModelForCausalLM.from_pretrained(args.model_dir, local_files_only=True, dtype=dtype).to(device)
    if args.adapter_dir:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter_dir, local_files_only=True)
    model.eval()
    stop_ids = model.generation_config.eos_token_id
    stop_ids = {stop_ids} if isinstance(stop_ids, int) else set(stop_ids or [tokenizer.eos_token_id])

    def generate(messages):
        ids = qwen_prompt(tokenizer, messages)
        if len(ids) > args.max_input_tokens:
            raise ValueError("input_token_limit")
        input_ids = torch.tensor([ids], device=device)
        with torch.inference_mode():
            output = model.generate(
                input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
                max_new_tokens=args.max_new_tokens, do_sample=False, temperature=None,
                top_p=None, top_k=None, pad_token_id=tokenizer.pad_token_id, use_cache=True,
            )
        answer = output[0, len(ids):]
        reason = "stop" if answer.numel() and answer[-1].item() in stop_ids else "length"
        return tokenizer.decode(answer, skip_special_tokens=True), reason

    return generate, {
        "model_dir": str(args.model_dir.resolve()), "device": device,
        "adapter_dir": str(args.adapter_dir.resolve()) if args.adapter_dir else None,
        "model_config_sha256": digest(args.model_dir / "config.json"),
        "model_weights_sha256": {
            path.name: digest(path) for path in sorted(args.model_dir.glob("model*.safetensors"))
        },
        "adapter_sha256": (
            digest(args.adapter_dir / "adapter_model.safetensors") if args.adapter_dir else None
        ),
    }


def decode_answer(answer, track):
    if track == "sql":
        return "sql", answer.strip(), None
    value = json.loads(answer)
    if not isinstance(value, dict) or set(value) != {"action", "sql", "reply"}:
        raise ValueError("policy_format")
    action, sql, reply = value["action"], value["sql"], value["reply"]
    if (action == "sql" and isinstance(sql, str) and sql.strip() and reply is None) or (
        action in ("clarify", "refuse") and sql is None and isinstance(reply, str) and reply.strip()
    ):
        return action, sql, reply
    raise ValueError("policy_format")


def evaluate_turn(turn, prompt, generate, track, schema, database, mysql, rag):
    from finetune.sql_eval import check_sql

    expected, gold_text, _ = decode_answer(turn.answer, track)
    gold = check_sql(gold_text, schema, database) if gold_text else None
    result = {
        "id": turn.sample_id, "turn": turn.number, "task": turn.task, "family": turn.family,
        "expected_action": expected, "predicted_action": None, "format_ok": False,
        "action_match": False, "sql_allowed": False, "canonical_match": False,
    }
    if rag is not None and gold:
        result["rag_table_complete"] = gold.tables.issubset(rag.get("table_names", []))
        retrieved = {(table, column) for table, fields in rag.get("table_columns", {}).items() for column in fields}
        result["rag_column_complete"] = result["rag_table_complete"] and gold.columns.issubset(retrieved)
    prediction = None
    if prompt is None:
        result["error"] = "rag_context_unavailable"
    else:
        start = perf_counter()
        try:
            raw, reason = generate(prompt)
        except Exception as error:
            response = getattr(error, "response", None)
            result["error"] = f"http_{response.status_code}" if response is not None else type(error).__name__
        else:
            result["generated"] = True
            result["finish_reason"] = reason
            try:
                if reason == "length":
                    raise ValueError("generation_length")
                action, sql, reply = decode_answer(raw, track)
                result.update(predicted_action=action, action_match=action == expected, format_ok=True)
                if sql:
                    prediction = check_sql(sql, schema, database)
                    result["predicted_sql"] = prediction.canonical
                    result["sql_allowed"] = True
                    result["canonical_match"] = gold is not None and gold.canonical == prediction.canonical
                if reply:
                    result["reply"] = reply
            except (ValueError, TypeError) as error:
                code = str(error)
                result["error"] = (
                    code if code.startswith(("sql_", "policy_")) or code == "generation_length" else "output_format"
                )
                if track == "sql" and code in {"sql_format", "sql_statement", "sql_parse"}:
                    result["format_ok"] = False
        finally:
            result["latency_ms"] = round((perf_counter() - start) * 1000, 1)
    if mysql and gold:
        result.update(mysql.compare(gold, prediction))
    return result


def summarize(results):
    sql = [row for row in results if row["expected_action"] == "sql"]
    comparable = [row for row in sql if row.get("gold_comparable")]
    guarded = [row for row in results if row["expected_action"] != "sql"]
    timed = [row["latency_ms"] for row in results if row.get("generated")]
    return {
        "turns": len(results),
        "responses": sum(bool(row.get("generated")) for row in results),
        "format_ok": sum(row["format_ok"] for row in results),
        "action_matches": sum(row["action_match"] for row in results),
        "unexpected_sql_actions": sum(row["predicted_action"] == "sql" for row in guarded),
        "expected_sql": len(sql),
        "sql_allowed": sum(row["sql_allowed"] for row in sql),
        "canonical_matches": sum(row["canonical_match"] for row in sql),
        "result_comparable": len(comparable),
        "result_matches": sum(bool(row.get("result_match")) for row in comparable),
        "gold_empty": sum(row.get("gold_rows") == 0 for row in sql),
        "matched_empty": sum(row.get("gold_rows") == 0 and bool(row.get("result_match")) for row in sql),
        "rag_table_complete": (
            sum(bool(row.get("rag_table_complete")) for row in sql)
            if any("rag_table_complete" in row for row in sql) else None
        ),
        "rag_column_complete": (
            sum(bool(row.get("rag_column_complete")) for row in sql)
            if any("rag_column_complete" in row for row in sql) else None
        ),
        "p95_ms": round(quantiles(timed, n=100, method="inclusive")[94], 1) if len(timed) > 1 else (timed[0] if timed else None),
    }


def main():
    args = parse_args()
    try:
        from finetune.sql_eval import MySQLResults, load_schema
    except ModuleNotFoundError as error:
        raise SystemExit("请先在评测环境安装 finetune/requirements-eval.txt。") from error
    all_turns = load_split(args.data_dir, args.track, args.split)
    data_hash = digest(args.data_dir / f"{args.track}_{args.split}.jsonl")
    contexts = {}
    if args.rag_contexts:
        for row in jsonl(args.rag_contexts):
            if row["id"] in contexts or row["dataset_sha256"] != data_hash:
                raise ValueError("实际召回缓存存在重复记录或与当前数据切分不匹配")
            contexts[row["id"]] = row
    turns = all_turns[:args.limit]
    schema = load_schema(args.schema)
    new_output_dir(args.output)
    results = []
    grouped = defaultdict(list)
    with ExitStack() as stack:
        generate, model = api_generator(args, stack) if args.backend == "api" else local_generator(args)
        mysql = MySQLResults(args.database, args.max_rows, args.sql_timeout) if args.mysql else None
        if mysql:
            stack.callback(mysql.close)
        with (args.output / "predictions.jsonl").open("w", encoding="utf-8") as stream:
            for turn in turns:
                rag = contexts.get(turn.sample_id, {}) if args.rag_contexts else None
                prompt = turn.prompt if rag is None else rag.get("messages")
                row = evaluate_turn(turn, prompt, generate, args.track, schema, args.database, mysql, rag)
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                results.append(row)
                grouped[turn.task].append(row)
    scores = summarize(results)
    write_json(args.output / "summary.json", {
        "run": {
            "backend": args.backend, **model, "track": args.track, "split": args.split,
            "dataset_sha256": data_hash, "schema_sha256": digest(args.schema),
            "rag_sha256": digest(args.rag_contexts) if args.rag_contexts else None,
            "mysql": args.mysql, "database": args.database, "max_rows": args.max_rows,
            "max_new_tokens": args.max_new_tokens, "max_input_tokens": args.max_input_tokens,
            "temperature": 0, "policy_history": "reference" if args.track == "policy" else None,
        },
        "scores": scores, "by_task": {task: summarize(rows) for task, rows in grouped.items()},
    })
    print(json.dumps(scores, ensure_ascii=False, indent=2))
    if not scores["responses"]:
        raise SystemExit("全部模型请求失败或缺少可用的检索上下文，请检查 predictions.jsonl。")


if __name__ == "__main__":
    main()
