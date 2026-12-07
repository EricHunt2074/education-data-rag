import json
from dataclasses import dataclass
from hashlib import file_digest, sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "finetune" / "data" / "edu_sql_v1"
SCHEMA = ROOT / "conf" / "meta_config.yaml"


@dataclass(frozen=True)
class Turn:
    sample_id: str
    family: str
    task: str
    number: int
    prompt: list[dict[str, str]]
    answer: str


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def jsonl(path: Path):
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"{path}:{line_number}: JSONL 格式错误") from error


def load_split(data_dir: Path, track: str, split: str) -> list[Turn]:
    path = data_dir / f"{track}_{split}.jsonl"
    raw = path.read_bytes()
    manifest_path = data_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected = manifest["files"][path.name]["sha256"]
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"{path} 与数据清单的 SHA-256 不一致")

    turns = []
    seen = set()
    for row in jsonl(path):
        sample_id = row["id"]
        if sample_id in seen:
            raise ValueError(f"{path}: 重复样本 {sample_id}")
        seen.add(sample_id)
        messages = row["messages"]
        for index, message in enumerate(messages):
            if message["role"] == "assistant":
                if index == 0 or messages[index - 1]["role"] != "user" or not message["content"].strip():
                    raise ValueError(f"{sample_id}: 助手标签缺少问题或有效答案")
                turns.append(Turn(sample_id, row["family"], row["task"], index, messages[:index], message["content"]))
        if not messages or messages[-1]["role"] != "assistant":
            raise ValueError(f"{sample_id}: 样本必须以助手答案结束")
    if not turns:
        raise ValueError(f"{path}: 没有助手标签")
    return turns


def check_disjoint(*splits: list[Turn]) -> None:
    seen_ids, seen_families = set(), set()
    for split in splits:
        ids = {turn.sample_id for turn in split}
        families = {turn.family for turn in split}
        if ids & seen_ids or families & seen_families:
            raise ValueError("数据切分存在跨集合重复 ID 或语义模板")
        seen_ids.update(ids)
        seen_families.update(families)


def qwen_prompt(tokenizer, messages: list[dict[str, str]]) -> list[int]:
    return tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True, enable_thinking=False,
    )


def supervised_example(tokenizer, turn: Turn, max_length: int) -> dict:
    prefix = qwen_prompt(tokenizer, turn.prompt)
    answer = tokenizer.encode(turn.answer, add_special_tokens=False) + [tokenizer.eos_token_id]
    if len(prefix) + len(answer) > max_length:
        raise ValueError(f"{turn.sample_id}: {len(prefix) + len(answer)} tokens 超过 --max-length {max_length}")
    return {"input_ids": prefix + answer, "labels": [-100] * len(prefix) + answer}


def new_output_dir(path: Path) -> None:
    if path.exists() and any(path.iterdir()):
        raise ValueError(f"输出目录非空，请换一个运行目录：{path}")
    path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
