"""Run the named query blocks in sql/cohort_and_risk_queries.sql with DuckDB.

Blocks start with "-- name: <id>"; the first block ("setup") creates views over the CSVs in
data/processed/. Relative paths in the SQL resolve against the repo root.

Run from the repo root (after build_tables.py):  python src/run_sql.py
Aggregate results print in full; blocks tagged "-- kind: list" print only a summary.
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pandas as pd

import config as cfg

_NAME = re.compile(r"^--\s*name:\s*(\w+)\s*$", re.MULTILINE)
_KIND_LIST = re.compile(r"^--\s*kind:\s*list\s*$", re.MULTILINE)


def parse_blocks(text: str) -> dict[str, str]:
    """Split the SQL file into {name: sql} in file order."""
    matches = list(_NAME.finditer(text))
    blocks = {}
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blocks[m.group(1)] = text[m.end():end].strip()
    return blocks


def connect() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute(f"SET file_search_path = '{cfg.ROOT.as_posix()}'")
    return con


def _query(con: duckdb.DuckDBPyConnection, sql: str) -> pd.DataFrame:
    """Run one SELECT; DuckDB's SUM of integers is HUGEINT, which pandas would turn into
    float64, so convert those columns back to (nullable) integers."""
    rel = con.sql(sql)
    frame = rel.df()
    for col, dtype in zip(rel.columns, rel.types):
        if str(dtype) == "HUGEINT":
            frame[col] = frame[col].astype("Int64")
    return frame


def run_all(sql_path: Path = cfg.SQL_FILE) -> dict[str, pd.DataFrame]:
    blocks = parse_blocks(sql_path.read_text(encoding="utf-8"))
    con = connect()
    con.execute(blocks.pop("setup"))
    results = {name: _query(con, sql) for name, sql in blocks.items()}
    con.close()
    return results


def list_blocks(sql_path: Path = cfg.SQL_FILE) -> set[str]:
    return {name for name, sql in parse_blocks(sql_path.read_text(encoding="utf-8")).items()
            if _KIND_LIST.search(sql)}


def main() -> None:
    results = run_all()
    row_level = list_blocks()
    with pd.option_context("display.width", 200, "display.max_columns", 20):
        for name, frame in results.items():
            print(f"\n=== {name} ({len(frame)} rows) ===")
            if name in row_level:
                spend = frame["TotalExpenditure"]
                print(f"customer-level list: {len(frame)} rows, tiers "
                      f"{frame['risk_tier'].value_counts().to_dict()}, spend {spend.min()}-{spend.max()}")
            else:
                print(frame.to_string(index=False))


if __name__ == "__main__":
    main()
