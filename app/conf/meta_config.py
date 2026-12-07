from dataclasses import dataclass
from pathlib import Path

from omegaconf import OmegaConf


# ==================== 字段信息配置模型 ====================
@dataclass
class ColumnConfig:
    name: str
    column_type: str
    role: str
    description: str
    alias: list[str]
    sync: bool

# ==================== 表信息配置模型 ====================
@dataclass
class TableConfig:
    name: str
    role: str
    description: str
    columns: list[ColumnConfig]

# ==================== 指标信息配置模型 ====================
@dataclass
class MetricConfig:
    name: str
    description: str
    relevant_columns: list[str]
    alias: list[str]

# ==================== 元数据的总配置模型 ====================
@dataclass
class MetaConfig:
    tables: list[TableConfig]
    metrics: list[MetricConfig]


def _load_meta_config(path: Path) -> MetaConfig:
    config = OmegaConf.to_object(OmegaConf.merge(MetaConfig, OmegaConf.load(path)))

    # 构建知识库时使用表名、表名.字段名、指标名作为主键。
    table_names: set[str] = set()
    column_ids: set[str] = set()
    for table in config.tables:
        if table.name in table_names:
            raise ValueError(f"{path}：重复的表名 {table.name!r}")
        table_names.add(table.name)
        for column in table.columns:
            column_id = f"{table.name}.{column.name}"
            if column_id in column_ids:
                raise ValueError(f"{path}：重复的字段 {column_id!r}")
            column_ids.add(column_id)

    metric_names: set[str] = set()
    for metric in config.metrics:
        if metric.name in metric_names:
            raise ValueError(f"{path}：重复的指标名 {metric.name!r}")
        metric_names.add(metric.name)
        referenced_columns: set[str] = set()
        for column_id in metric.relevant_columns:
            if column_id not in column_ids:
                raise ValueError(f"{path}：指标 {metric.name!r} 引用了未配置的字段 {column_id!r}")
            if column_id in referenced_columns:
                raise ValueError(f"{path}：指标 {metric.name!r} 重复引用了字段 {column_id!r}")
            referenced_columns.add(column_id)

    return config


_yaml_path = Path(__file__).parents[2] / "conf" / "meta_config.yaml"
meta_config: MetaConfig = _load_meta_config(_yaml_path)

if __name__ == "__main__":
    column_count = sum(len(table.columns) for table in meta_config.tables)
    print(f"元数据配置校验通过，共 {len(meta_config.tables)} 张表、{column_count} 个字段、{len(meta_config.metrics)} 个指标。")
