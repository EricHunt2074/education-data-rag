import os
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal
from pathlib import Path

import sqlglot
import yaml
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope

# Strict subset for the benchmark. The MySQL account must also be read-only.
ALLOWED_NODES = set("""
    Select Union Intersect Except With CTE Subquery Table TableAlias Identifier Column Star
    Alias From Join Where Group Having Order Ordered Limit Offset Distinct
    Literal Null Boolean Paren And Or Not EQ NEQ GT GTE LT LTE In Between Is Exists
    Add Sub Mul Div Mod Neg Case If Count Sum Avg Min Max Coalesce Nullif
    Round Window WindowSpec RowNumber Rank DenseRank Cast DataType DataTypeParam
    Date TsOrDsToDate TsOrDsToTimestamp DateAdd DateSub Interval Var DayOfWeek
    Weekday DayOfMonth Month Year TimeToStr Extract CurrentDate
""".split())
ALLOWED_ANONYMOUS_FUNCTIONS = {"WEEKDAY"}


@dataclass
class CheckedQuery:
    expression: exp.Expression
    canonical: str
    tables: set[str]
    columns: set[tuple[str, str]]

    def bounded_sql(self, max_rows: int) -> str:
        query = self.expression.copy()
        limit = query.args.get("limit")
        if limit is None or int(limit.expression.this) > max_rows + 1:
            query.limit(max_rows + 1, copy=False)
        return query.sql(dialect="mysql")


def load_schema(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {
        table["name"]: {column["name"]: column["column_type"] for column in table["columns"]}
        for table in data["tables"]
    }


def check_sql(sql: str, schema: dict, database: str) -> CheckedQuery:
    if not isinstance(sql, str) or not re.match(r"^\s*(SELECT|WITH)\b", sql, re.I):
        raise ValueError("sql_format")
    if len(sql) > 32768 or re.search(r"/\*|--|#|\x00", sql):
        raise ValueError("sql_tokens")
    try:
        statements = sqlglot.parse(sql, read="mysql")
    except sqlglot.errors.ParseError as error:
        raise ValueError("sql_parse") from error
    try:
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            raise ValueError("sql_statement")
        query = statements[0]
        for node in query.walk():
            if isinstance(node, exp.Anonymous):
                if node.name.upper() not in ALLOWED_ANONYMOUS_FUNCTIONS:
                    raise ValueError("sql_function")
            elif type(node).__name__ not in ALLOWED_NODES:
                raise ValueError("sql_node_" + type(node).__name__)
            if isinstance(node, exp.Star) and not isinstance(node.parent, exp.Count):
                raise ValueError("sql_wildcard_projection")
            if isinstance(node, (exp.Table, exp.Column)):
                if node.catalog or (node.db and node.db.lower() != database.lower()):
                    raise ValueError("sql_database")
                node.set("db", None)
            if isinstance(node, (exp.Limit, exp.Offset)):
                size = node.expression
                if not isinstance(size, exp.Literal) or not size.is_int or int(size.this) < 0:
                    raise ValueError("sql_limit_or_offset")

        tables = set()
        for scope in traverse_scope(query):
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    if not isinstance(source.this, exp.Identifier) or source.name not in schema:
                        raise ValueError("sql_table")
                    tables.add(source.name)
        if not tables:
            raise ValueError("sql_no_business_table")
        qualified = qualify(query.copy(), dialect="mysql", schema=schema, validate_qualify_columns=True)
        columns = set()
        for scope in traverse_scope(qualified):
            for column in scope.columns:
                owner = scope
                while owner is not None and column.table not in owner.sources:
                    owner = owner.parent
                source = owner.sources[column.table] if owner is not None else None
                if isinstance(source, exp.Table):
                    if column.name not in schema[source.name]:
                        raise ValueError("sql_column")
                    columns.add((source.name, column.name))
        return CheckedQuery(qualified, query.sql(dialect="mysql", normalize=True), tables, columns)
    except sqlglot.errors.SqlglotError as error:
        raise ValueError("sql_columns_or_scope") from error


def normalize_cell(value):
    if isinstance(value, bool):
        return Decimal(int(value))
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    if isinstance(value, (date, time)):
        return str(value)
    return value


class MySQLResults:
    def __init__(self, database: str, max_rows: int, timeout_seconds: int):
        import pymysql

        user = os.getenv("EDU_EVAL_MYSQL_USER")
        password = os.getenv("EDU_EVAL_MYSQL_PASSWORD")
        if not user or password is None:
            raise ValueError("启用 --mysql 时请配置专用只读账号 EDU_EVAL_MYSQL_USER 和 EDU_EVAL_MYSQL_PASSWORD")
        self.connection = pymysql.connect(
            host=os.getenv("EDU_EVAL_MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("EDU_EVAL_MYSQL_PORT", "3306")),
            user=user, password=password, database=database, charset="utf8mb4",
            connect_timeout=5, read_timeout=timeout_seconds + 5, write_timeout=5, autocommit=True,
        )
        self.max_rows = max_rows
        self.timeout = timeout_seconds
        self.mysql_error = pymysql.MySQLError

    def close(self):
        self.connection.close()

    def compare(self, gold: CheckedQuery, prediction: CheckedQuery | None) -> dict:
        result = {}
        try:
            self.connection.ping(reconnect=True)
            with self.connection.cursor() as cursor:
                cursor.execute("SET SESSION MAX_EXECUTION_TIME=%s", (self.timeout * 1000,))
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
                gold_width, gold_rows = self._read(cursor, gold)
                result = {"gold_rows": len(gold_rows), "gold_comparable": 0 < len(gold_rows) <= self.max_rows}
                if len(gold_rows) > self.max_rows:
                    return {**result, "gold_error": "row_limit"}
                if prediction is None:
                    return result
                try:
                    predicted_width, predicted_rows = self._read(cursor, prediction)
                except self.mysql_error as error:
                    return {**result, "prediction_error": f"mysql_{error.args[0]}"}
                if len(predicted_rows) > self.max_rows:
                    return {**result, "prediction_error": "row_limit"}
                if gold.expression.args.get("order"):
                    equal_rows = gold_rows == predicted_rows
                else:
                    equal_rows = Counter(gold_rows) == Counter(predicted_rows)
                return {
                    **result, "executed": True, "predicted_rows": len(predicted_rows),
                    "result_match": gold_width == predicted_width and equal_rows,
                }
        except self.mysql_error as error:
            return {**result, "gold_error": f"mysql_{error.args[0]}"}
        finally:
            if self.connection.open:
                self.connection.rollback()

    def _read(self, cursor, query: CheckedQuery):
        cursor.execute(query.bounded_sql(self.max_rows))
        return len(cursor.description), [
            tuple(normalize_cell(value) for value in row) for row in cursor.fetchmany(self.max_rows + 1)
        ]
