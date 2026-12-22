"""CSV exporter with spreadsheet formula-injection neutralization."""

from __future__ import annotations

from typing import Any


def export_safe_csv(headers: list[str], rows: list[dict[str, Any]]) -> str:
    lines = [",".join(headers)]
    for row in rows:
        cells = []
        for h in headers:
            val = "" if row.get(h) is None else str(row.get(h))
            if val.startswith(("=", "+", "-", "@")):
                val = "'" + val
            cells.append(val)
        lines.append(",".join(cells))
    return "\n".join(lines) + "\n"
