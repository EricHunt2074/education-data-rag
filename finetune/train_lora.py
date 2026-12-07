import argparse
import json
from importlib.metadata import version
from pathlib import Path

from finetune.dataset import (
    DATASET, check_disjoint, digest, load_split, new_output_dir, supervised_example, write_json,
)


def parse_args():
    parser = argparse.ArgumentParser(description="使用本地 Qwen3 权重训练教育问数 LoRA")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, default=DATASET)
    parser.add_argument("--track", choices=("sql", "policy"), default="sql")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check-data", action="store_true", help="只测试 tokenizer、长度与监督标签")
    parser.add_argument("--resume", type=Path, help="同一输出目录下的 checkpoint-* 路径")
    parser.add_argument("--max-length", type=int, default=3072)
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--accumulation", type=int, default=4)
    parser.add_argument("--learning-rate", type=float, default=1e-4)
    parser.add_argument("--rank", type=int, default=8)
    parser.add_argument("--alpha", type=int, default=16)
    parser.add_argument("--dropout", type=float, default=0.05)
    parser.add_argument("--precision", choices=("bf16", "fp16"), default="bf16")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    if not args.output and not args.check_data:
        parser.error("训练需要 --output")
    if min(args.max_length, args.epochs, args.batch_size, args.accumulation, args.learning_rate, args.rank, args.alpha) <= 0:
        parser.error("训练长度、轮数、批量、累积步数、学习率、rank 和 alpha 必须为正数")
    if args.max_steps == 0 or args.max_steps < -1 or not 0 <= args.dropout < 1:
        parser.error("--max-steps 必须是 -1 或正数，--dropout 必须在 [0, 1) 内")
    return args


def load_tokenizer(model_dir: Path):
    from transformers import AutoTokenizer

    config = json.loads((model_dir / "config.json").read_text(encoding="utf-8"))
    if config.get("model_type") != "qwen3":
        raise ValueError(f"当前脚本需要 Qwen3 模型，实际为 {config.get('model_type')!r}")
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    if not tokenizer.chat_template or tokenizer.eos_token != "<|im_end|>" or tokenizer.pad_token_id is None:
        raise ValueError("Qwen3 tokenizer 缺少有效聊天模板、结束或填充标记")
    return tokenizer


def collate(features, *, torch, pad_token_id):
    # 右侧补齐，输入中的上下文和补齐位置均不参与 loss。
    width = max(len(item["input_ids"]) for item in features)
    input_ids, labels, attention = [], [], []
    for item in features:
        size = len(item["input_ids"])
        padding = width - size
        input_ids.append(item["input_ids"] + [pad_token_id] * padding)
        labels.append(item["labels"] + [-100] * padding)
        attention.append([1] * size + [0] * padding)
    return {name: torch.tensor(value, dtype=torch.long) for name, value in (
        ("input_ids", input_ids), ("labels", labels), ("attention_mask", attention),
    )}


def run_config(args, torch) -> dict:
    weights = sorted(args.model_dir.glob("model*.safetensors"))
    if not weights:
        raise ValueError("模型目录缺少 model*.safetensors 权重")
    return {
        "track": args.track,
        "parameters": {
            name: getattr(args, name) for name in (
                "max_length", "epochs", "max_steps", "batch_size", "accumulation",
                "learning_rate", "rank", "alpha", "dropout", "precision", "seed",
            )
        },
        "data_sha256": {
            split: digest(args.data_dir / f"{args.track}_{split}.jsonl")
            for split in ("train", "validation")
        },
        "model_dir": str(args.model_dir.resolve()),
        "model_sha256": {path.name: digest(path) for path in [
            *weights, *(args.model_dir / name for name in ("config.json", "tokenizer.json", "tokenizer_config.json")),
        ]},
        "versions": {name: version(name) for name in ("torch", "transformers", "peft", "accelerate")},
        "gpu": torch.cuda.get_device_name(),
    }


def run_training(args, tokenizer, features, validation):
    from functools import partial
    import torch
    from peft import LoraConfig, TaskType, get_peft_model
    from transformers import AutoModelForCausalLM, Trainer, TrainingArguments, set_seed

    if not torch.cuda.is_available():
        raise RuntimeError("未检测到 CUDA。请检查 NVIDIA 驱动与 PyTorch CUDA 构建。")
    if args.precision == "bf16" and not torch.cuda.is_bf16_supported():
        raise RuntimeError("当前 CUDA 环境不支持 BF16，可显式选择 --precision fp16。")
    torch.empty(1, device="cuda").zero_()
    set_seed(args.seed)

    metadata = run_config(args, torch)
    metadata_file = args.output / "train_run.json"
    if args.resume:
        if args.resume.resolve().parent != args.output.resolve() or not (args.resume / "trainer_state.json").is_file():
            raise ValueError("--resume 必须指向 --output 目录下的有效 checkpoint-*")
        if json.loads(metadata_file.read_text(encoding="utf-8")) != metadata:
            raise ValueError("续训参数、模型或数据与原运行不一致")
    else:
        new_output_dir(args.output)
        write_json(metadata_file, metadata)

    model = AutoModelForCausalLM.from_pretrained(
        args.model_dir, local_files_only=True,
        dtype=torch.bfloat16 if args.precision == "bf16" else torch.float16,
    )
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=args.rank, lora_alpha=args.alpha, lora_dropout=args.dropout,
        target_modules=["q_proj", "v_proj"], bias="none",
    ))
    model.print_trainable_parameters()
    options = TrainingArguments(
        output_dir=str(args.output),
        per_device_train_batch_size=args.batch_size, per_device_eval_batch_size=1,
        gradient_accumulation_steps=args.accumulation,
        learning_rate=args.learning_rate, num_train_epochs=args.epochs, max_steps=args.max_steps,
        lr_scheduler_type="cosine", warmup_ratio=0.05, optim="adamw_torch",
        bf16=args.precision == "bf16", fp16=args.precision == "fp16",
        gradient_checkpointing=True, gradient_checkpointing_kwargs={"use_reentrant": False},
        prediction_loss_only=True, eval_strategy="epoch", save_strategy="epoch",
        load_best_model_at_end=True, metric_for_best_model="eval_loss", greater_is_better=False,
        save_total_limit=2, logging_steps=1, report_to="none", seed=args.seed, data_seed=args.seed,
        remove_unused_columns=False, label_names=["labels"],
    )
    trainer = Trainer(
        model=model, args=options, train_dataset=features, eval_dataset=validation,
        processing_class=tokenizer,
        data_collator=partial(collate, torch=torch, pad_token_id=tokenizer.pad_token_id),
    )
    result = trainer.train(resume_from_checkpoint=str(args.resume) if args.resume else None)
    trainer.save_model(str(args.output / "adapter"))
    trainer.save_metrics("train", result.metrics)
    trainer.save_metrics("eval", trainer.evaluate())
    trainer.save_state()


def main():
    args = parse_args()
    train = load_split(args.data_dir, args.track, "train")
    validation = load_split(args.data_dir, args.track, "validation")
    test = load_split(args.data_dir, args.track, "test")
    check_disjoint(train, validation, test)
    tokenizer = load_tokenizer(args.model_dir)
    encoded = {}
    splits = [("train", train), ("validation", validation)]
    if args.check_data:
        splits.append(("test", test))
    for name, turns in splits:
        items = [supervised_example(tokenizer, turn, args.max_length) for turn in turns]
        encoded[name] = items
        print(f"{name}：{len(items)} 个助手回合，最长 {max(len(item['input_ids']) for item in items)} tokens")
    if not args.check_data:
        run_training(args, tokenizer, encoded["train"], encoded["validation"])


if __name__ == "__main__":
    main()
