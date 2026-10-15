import re
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.services.html_parser import _clean_text, _visible_text


def _first_text(node: Tag | None, selector: str) -> str:
    match = node.select_one(selector) if node else None
    return _visible_text(match) if match else ""


def _step_number(step: Tag, fallback: int) -> int:
    match = step.select_one(".stephead span")
    value = _visible_text(match) if match else ""
    number = re.search(r"\d+", value)
    return int(number.group()) if number else fallback


def _screen(step: Tag) -> str:
    return _first_text(step, ".gui-top") or _first_text(step, ".sap-title")


def _action(step: Tag, heading: str) -> str:
    paragraphs = [
        _visible_text(node)
        for node in step.select(".stepbody > p")
        if _visible_text(node)
    ]
    return paragraphs[0] if paragraphs else heading


def _fields(step: Tag) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []

    transaction_code = _first_text(step, ".tcode")
    if transaction_code:
        fields.append(("Transaction", transaction_code))

    for field in step.select(".field"):
        label = _first_text(field, "label")
        value_node = field.select_one(".input")
        value = _visible_text(value_node) if value_node else ""

        if label:
            fields.append((label, value))

    for table in step.select("table"):
        rows = table.find_all("tr")

        if not rows:
            continue

        headers = [
            _visible_text(cell)
            for cell in rows[0].find_all(
                ["th", "td"],
                recursive=False,
            )
        ]

        for row in rows[1:]:
            cells = row.find_all(
                ["th", "td"],
                recursive=False,
            )

            if any(cell.name == "th" for cell in cells):
                continue

            for index, cell in enumerate(cells):
                if index >= len(headers):
                    continue

                header = headers[index].strip()
                value = _visible_text(cell)

                if value and header.lower() in {
                    "material",
                    "order quantity",
                    "quantity",
                    "plant",
                    "customer",
                }:
                    fields.append((header, value))

    return fields


def _response(step: Tag) -> str:
    messages = [
        _visible_text(node)
        for node in step.select(
            ".annotation, .warning, .gui-content p"
        )
        if _visible_text(node)
    ]

    for row in step.select("table tr"):
        cells = row.find_all(
            "td",
            recursive=False,
        )

        if cells:
            message = " | ".join(
                _visible_text(cell)
                for cell in cells
                if _visible_text(cell)
            )

            if message:
                messages.append(message)

    return " ".join(dict.fromkeys(messages))


def _status(step: Tag, response: str) -> str:
    text = f"{_visible_text(step)} {response}".lower()

    if "saved" in text:
        return "Success"

    if (
        "error" in text
        or "failed" in text
        or "blocking" in text
    ):
        return "Error"

    if (
        "warning" in text
        or "review" in text
        or step.select_one(".warning")
    ):
        return "Warning"

    if (
        "accepted" in text
        or "determined" in text
    ):
        return "Success"

    return "Informational"


def _normalize_header(value: str) -> str:
    return re.sub(
        r"[^a-z0-9]",
        "",
        value.lower(),
    )


def _extract_table_steps(
    soup: BeautifulSoup,
) -> list[dict[str, Any]]:
    """
    Extract steps from tabular execution reports.

    Supports columns such as:
    Step, Action, Input / Value, Observed Result,
    Status, Evidence, and Duration.
    """

    steps: list[dict[str, Any]] = []

    aliases = {
        "step": {
            "step",
            "stepno",
            "stepnumber",
            "srno",
            "sno",
        },
        "action": {
            "action",
            "stepaction",
            "activity",
            "operation",
        },
        "value": {
            "inputvalue",
            "input",
            "value",
            "inputdata",
        },
        "response": {
            "observedresult",
            "result",
            "response",
            "actualresult",
            "message",
        },
        "status": {
            "status",
            "executionstatus",
            "resultstatus",
        },
        "evidence": {
            "evidence",
            "screenshot",
            "screenshots",
        },
        "duration": {
            "duration",
            "executiontime",
            "time",
            "elapsedtime",
        },
    }

    for table in soup.find_all("table"):
        rows = table.find_all("tr")

        if len(rows) < 2:
            continue

        header_index = None
        column_map: dict[str, int] = {}

        # Find the header row instead of assuming
        # it is always the first row.
        for row_index, row in enumerate(rows[:3]):
            cells = row.find_all(
                ["th", "td"],
                recursive=False,
            )

            normalized = [
                _normalize_header(_visible_text(c))
                for c in cells
            ]

            candidate_map: dict[str, int] = {}

            for key, accepted_names in aliases.items():
                for index, header in enumerate(normalized):
                    if header in accepted_names:
                        candidate_map[key] = index
                        break

            if (
                "step" in candidate_map
                and "action" in candidate_map
            ):
                header_index = row_index
                column_map = candidate_map
                break

        if header_index is None:
            continue

        def cell_value(
            cells: list[Tag],
            key: str,
        ) -> str:
            index = column_map.get(key)

            if index is None or index >= len(cells):
                return ""

            return _visible_text(cells[index])

        for row in rows[header_index + 1:]:
            cells = row.find_all(
                ["th", "td"],
                recursive=False,
            )

            if not cells:
                continue

            number_text = cell_value(
                cells,
                "step",
            )

            action = cell_value(
                cells,
                "action",
            )

            # Ignore empty rows and repeated headers.
            if not number_text or not action:
                continue

            number_match = re.search(
                r"\d+",
                number_text,
            )

            if not number_match:
                continue

            step_number = int(
                number_match.group()
            )

            value = cell_value(
                cells,
                "value",
            )

            response = cell_value(
                cells,
                "response",
            )

            reported_status = cell_value(
                cells,
                "status",
            )

            evidence = cell_value(
                cells,
                "evidence",
            )

            duration = cell_value(
                cells,
                "duration",
            )

            normalized_status = (
                reported_status
                .strip()
                .upper()
            )

            if normalized_status in {
                "DONE",
                "SUCCESS",
                "PASSED",
            }:
                status = "Success"

            elif normalized_status in {
                "ERROR",
                "FAILED",
                "FAIL",
            }:
                status = "Error"

            elif normalized_status in {
                "WARNING",
                "WARN",
            }:
                status = "Warning"

            else:
                status = "Informational"

            steps.append(
                {
                    "step_number": step_number,
                    "screen": "",
                    "action": action,
                    "field": (
                        "Input / Value"
                        if value
                        else ""
                    ),
                    "value": value,
                    "response": response,
                    "status": status,
                    "reported_status": reported_status,
                    "error_message": (
                        response
                        if status == "Error"
                        else ""
                    ),
                    "evidence": evidence,
                    "duration": duration,
                }
            )

    # Remove duplicate step numbers if the same
    # table is repeated in the HTML.
    unique_steps: dict[
        int,
        dict[str, Any],
    ] = {}

    for step in steps:
        unique_steps.setdefault(
            step["step_number"],
            step,
        )

    return sorted(
        unique_steps.values(),
        key=lambda item: item["step_number"],
    )


def extract_va01_steps(
    source: str | Path,
) -> list[dict[str, Any]]:
    """
    Extract ordered VA01 steps.

    Supported input:
        1. HTML string
        2. pathlib.Path pointing to an HTML file

    Extraction order:
        1. Semantic report markup:
           section.step / data-step
        2. Tabular execution report

    The function always converts Path input into
    HTML text before calling BeautifulSoup.
    """

    # ============================================================
    # NORMALIZE INPUT
    # ============================================================

    if isinstance(source, Path):
        try:
            html = source.read_text(
                encoding="utf-8"
            )
        except UnicodeDecodeError:
            # Fallback for reports saved with a different
            # Windows encoding.
            html = source.read_text(
                encoding="cp1252"
            )

    elif isinstance(source, str):
        html = source

    else:
        raise TypeError(
            "extract_va01_steps expects "
            "an HTML string or pathlib.Path."
        )

    if not html.strip():
        return []

    # ============================================================
    # PARSE HTML
    # ============================================================

    soup = BeautifulSoup(
        html,
        "html.parser",
    )

    # ============================================================
    # SEMANTIC STEPS
    # ============================================================

    semantic_steps: list[
        dict[str, Any]
    ] = []

    for index, step in enumerate(
        soup.select(
            "section.step, [data-step]"
        ),
        start=1,
    ):
        heading = (
            _first_text(
                step,
                ".stephead",
            )
            or _first_text(
                step,
                "[data-step-title]",
            )
        )

        response = _response(step)

        fields = _fields(step)

        status = _status(
            step,
            response,
        )

        step_number = _step_number(
            step,
            index,
        )

        if fields:
            field, value = fields[0]

            extra_fields = "; ".join(
                f"{name}: {field_value}"
                for name, field_value in fields[1:]
            )

            if extra_fields:
                value = (
                    f"{value}; "
                    f"{extra_fields}"
                )

        else:
            field = ""
            value = ""

        semantic_steps.append(
            {
                "step_number": step_number,
                "screen": _screen(step),
                "action": _action(
                    step,
                    heading,
                ),
                "field": field,
                "value": value,
                "response": response,
                "status": status,
                "error_message": (
                    response
                    if status == "Error"
                    else ""
                ),
            }
        )

    if semantic_steps:
        return sorted(
            semantic_steps,
            key=lambda item: item[
                "step_number"
            ],
        )

    # ============================================================
    # TABLE FALLBACK
    # ============================================================

    return _extract_table_steps(soup)