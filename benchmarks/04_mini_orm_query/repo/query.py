"""In-memory relational query builder."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any


class Table:
    def __init__(self, name: str, rows: list[dict[str, Any]]) -> None:
        self.name = name
        self.rows = [dict(r) for r in rows]

    def where(self, predicate: Callable[[dict[str, Any]], bool]) -> Table:
        return Table(self.name, [r for r in self.rows if predicate(r)])

    def order_by(
        self,
        column: str,
        *,
        descending: bool = False,
        nulls_last: bool = True,
    ) -> Table:
        sorted_rows = sorted(
            self.rows,
            key=lambda r: r.get(column),
            reverse=descending,
        )
        return Table(self.name, sorted_rows)

    def group_by_count(self, column: str) -> dict[Any, int]:
        counts: dict[Any, int] = {}
        for row in self.rows:
            val = row.get(column)
            if val is None:
                continue
            counts[val] = counts.get(val, 0) + 1
        return counts

    def inner_join(self, other: Table, *, on: str) -> Table:
        joined: list[dict[str, Any]] = []
        for left in self.rows:
            for right in other.rows:
                if left.get(on) == right.get(on):
                    merged = dict(left)
                    merged.update(right)
                    joined.append(merged)
        return Table(f"{self.name}_{other.name}", joined)
