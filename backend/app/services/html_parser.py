import re
from typing import Any

from bs4 import BeautifulSoup, Tag


HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
IGNORED_TAGS = {"script", "style", "template", "noscript", "svg"}


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _visible_text(node: Tag) -> str:
    for ignored in node.find_all(IGNORED_TAGS):
        ignored.decompose()
    return _clean_text(node.get_text(" ", strip=True))


def _parse_table(table: Tag) -> dict[str, Any]:
    rows: list[list[str]] = []
    header_indexes: set[int] = set()
    for row in table.find_all("tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        values = [_visible_text(cell) for cell in cells]
        if any(cell.name == "th" for cell in cells):
            header_indexes.update(range(len(rows), len(rows) + 1))
        rows.append(values)

    headers = rows[0] if rows and 0 in header_indexes else []
    data_rows = rows[1:] if headers else rows
    return {
        "headers": headers,
        "rows": data_rows,
        "row_count": len(data_rows),
        "column_count": max((len(row) for row in rows), default=0),
    }


def _parse_field(node: Tag) -> dict[str, str] | None:
    if node.name == "label":
        label = _visible_text(node)
        control_id = node.get("for")
        parent = node.find_parent()
        control = parent.find(id=control_id) if control_id and parent else None
        if control is None:
            control = node.find_next(["input", "select", "textarea"])
            if control is None and parent:
                control = node.find_next(class_="input")
        if control and control.name == "select":
            value = _visible_text(control.find("option", selected=True) or control)
        elif control and control.name in {"input", "textarea"}:
            value = str(control.get("value", "")) or _visible_text(control)
        else:
            value = _visible_text(control) if control else ""
        return {"label": label, "value": value}
    if node.name in {"dt", "dd"}:
        return None
    return None


def parse_html_report(html: str) -> dict[str, Any]:
    """Parse an HTML report into safe, JSON-serializable structured content."""
    soup = BeautifulSoup(html, "html.parser")
    for ignored in soup.find_all(IGNORED_TAGS):
        ignored.decompose()

    headings: list[dict[str, Any]] = []
    tables: list[dict[str, Any]] = []
    fields: list[dict[str, str]] = []
    elements: list[dict[str, Any]] = []
    seen_text: set[str] = set()

    root = soup.body or soup
    for node in root.find_all(list(HEADING_TAGS) + ["table", "p", "li", "dt", "label"]):
        if node.name == "table" and node.find_parent("table"):
            continue
        if node.name in HEADING_TAGS and node.find_parent(list(HEADING_TAGS)):
            continue
        if node.name not in HEADING_TAGS and node.name != "table" and node.find_parent(
            ["table", *HEADING_TAGS, "dt", "dd"]
        ):
            continue
        text = _visible_text(node)
        if not text:
            continue
        if node.name in HEADING_TAGS:
            heading = {"level": int(node.name[1]), "text": text}
            headings.append(heading)
            elements.append({"type": "heading", **heading})
        elif node.name == "table":
            table = _parse_table(node)
            tables.append(table)
            elements.append({"type": "table", **table})
        else:
            field = _parse_field(node)
            if field and field["label"]:
                fields.append(field)
                elements.append({"type": "field", **field})
            elif text not in seen_text:
                seen_text.add(text)
                elements.append({"type": "text", "text": text})

    visible_text = _clean_text(root.get_text(" ", strip=True))
    return {
        "title": _clean_text(soup.title.get_text(" ", strip=True)) if soup.title else "",
        "visible_text": visible_text,
        "headings": headings,
        "tables": tables,
        "fields": fields,
        "elements": elements,
        "summary": {
            "character_count": len(visible_text),
            "heading_count": len(headings),
            "table_count": len(tables),
            "field_count": len(fields),
        },
    }
