"""A table of results, the same wherever it is shown: rows of named values (``Table``), written as a
report's Markdown or HTML, a terminal's aligned text, or CSV. A column named ``pass`` judges its
row (True, False, or a word such as "waived"): a report colours it, and ``failed`` counts the rows
that did not pass.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from html import escape
from pathlib import Path
from typing import Any

from frida_core import pick


def shown(value: Any) -> str:
    """A cell as text: a float to four significant digits, None empty, anything else as it prints."""
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4g}"
    return str(value)


@dataclass
class Table:
    """Rows of values under named columns. ``columns`` are the names in order; each row holds a
    value for each, by name. ``title`` names the table where a reader needs it (a terminal's
    heading; a report states it in the first column's header instead of a caption)."""

    columns: list[str]
    rows: list[dict[str, Any]] = field(default_factory=list)
    title: str = ""
    # the column whose value names what a row points at on a drawing beside the table (a check's
    # rule: a layout's marks, ``frida_core.layout.Mark.keys``); none where empty
    link: str = ""

    @classmethod
    def of(cls, rows: Sequence[Mapping[str, Any]], title: str = "") -> Table:
        """A table of rows that all hold the same names: its columns the first row's."""
        return cls(list(rows[0]) if rows else [], [dict(row) for row in rows], title)

    def failed(self) -> int:
        """The rows whose ``pass`` is False."""
        return sum(1 for row in self.rows if row.get("pass") is False)

    def numeric(self, column: str) -> bool:
        """Whether a column holds numbers alone (set to the right)."""
        values = [row.get(column) for row in self.rows if row.get(column) is not None]
        return bool(values) and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in values)

    def text(self) -> str:
        """The table for a terminal: its title, then its columns aligned."""
        cells = [[shown(row.get(column)) for column in self.columns] for row in self.rows]
        widths = [max(len(column), *(len(line[i]) for line in cells)) for i, column in enumerate(self.columns)]
        lines = [self.title] if self.title else []
        lines.append("  " + "  ".join(column.ljust(width) for column, width in zip(self.columns, widths, strict=True)))
        lines += [
            "  " + "  ".join(cell.ljust(width) for cell, width in zip(line, widths, strict=True)) for line in cells
        ]
        return "\n".join(lines)

    def markdown(self) -> str:
        """The table as a Markdown pipe table, numbers to the right."""

        def cell(value: Any) -> str:
            return shown(value).replace("|", "\\|").replace("\n", " ")

        head = "| " + " | ".join(self.columns) + " |"
        rule = "|" + "|".join("---:" if self.numeric(column) else "---" for column in self.columns) + "|"
        body = ["| " + " | ".join(cell(row.get(column)) for column in self.columns) + " |" for row in self.rows]
        return "\n".join([head, rule, *body])

    def html(self, picks: Collection[str] = ()) -> str:
        """The table as HTML: numbers to the right, a ``pass`` cell classed by what it says. A row
        whose ``link`` value is one of ``picks`` (what the drawing beside it marks) can be picked:
        under the pointer, clicked or reached by the Tab key, it lights its marks
        (``frida_core.pick``)."""
        head = "".join(f"<th>{escape(column)}</th>" for column in self.columns)
        body = []
        for row in self.rows:
            cells = []
            for column in self.columns:
                value = row.get(column)
                classes = []
                if self.numeric(column):
                    classes.append("n")
                if column == "pass" and value is not None:
                    classes.append("pass" if value is True else "fail" if value is False else "held")
                attribute = f' class="{" ".join(classes)}"' if classes else ""
                cells.append(f"<td{attribute}>{escape(shown(value))}</td>")
            key = str(row.get(self.link)) if self.link and row.get(self.link) is not None else None
            picked = f' class="pick pick-{pick.name(key)}" tabindex="0"' if key is not None and key in picks else ""
            body.append(f"<tr{picked}>" + "".join(cells) + "</tr>")
        return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"

    def csv(self) -> str:
        out = io.StringIO()
        writer = csv.DictWriter(out, self.columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows({column: row.get(column) for column in self.columns} for row in self.rows)
        return out.getvalue()

    def write_csv(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.csv())
        return path
