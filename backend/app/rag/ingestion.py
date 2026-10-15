from pathlib import Path

from app.services.html_parser import parse_html_report
from app.services.step_extractor import extract_va01_steps
from app.rag.models import Document


def ingest_html_report(
    html: str, document_name: str, report_id: str, source: str = "uploaded_report"
) -> list[Document]:
    """Convert a report into section-aware documents ready for chunking."""
    parsed = parse_html_report(html)
    documents: list[Document] = []
    current_section: str | None = None
    for element in parsed["elements"]:
        if element["type"] == "heading":
            text = element["text"]
            section = text
            current_section = section
        elif element["type"] == "text":
            text = element["text"]
            section = current_section
        elif element["type"] == "field":
            text = f'{element["label"]}: {element["value"]}'
            section = current_section
        else:
            rows = [" | ".join(row) for row in element["rows"]]
            text = "\n".join(rows)
            section = "table"
        if text.strip():
            documents.append(
                Document(
                    text=text,
                    source=source,
                    document_name=document_name,
                    report_id=report_id,
                    section=section,
                )
            )

    for step in extract_va01_steps(html):
        text = " | ".join(
            value for value in [
                f"Step {step['step_number']}",
                step["screen"],
                step["action"],
                f"{step['field']}: {step['value']}" if step["field"] else "",
                step["response"],
                step["status"],
            ] if value
        )
        if text:
            documents.append(
                Document(
                    text=text,
                    source=source,
                    document_name=document_name,
                    report_id=report_id,
                    section="VA01 procedure",
                    step=step["step_number"],
                )
            )
    return documents


def ingest_file(path: Path, report_id: str, source: str = "uploaded_report") -> list[Document]:
    return ingest_html_report(
        path.read_text(encoding="utf-8", errors="replace"),
        document_name=path.name,
        report_id=report_id,
        source=source,
    )
