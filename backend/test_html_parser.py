from app.services.html_parser import parse_html_report


def test_parser_extracts_content_without_executable_markup():
    parsed = parse_html_report(
        "<html><head><title>Report</title><script>alert(1)</script></head>"
        "<body><h1>Order</h1><label for='code'>Transaction</label>"
        "<input id='code' value='VA01'><p>Submitted</p></body></html>"
    )

    assert parsed["title"] == "Report"
    assert parsed["headings"] == [{"level": 1, "text": "Order"}]
    assert parsed["fields"] == [{"label": "Transaction", "value": "VA01"}]
    assert "alert(1)" not in parsed["visible_text"]


def test_parser_handles_empty_or_malformed_html():
    assert parse_html_report("<html><body><script>ignored</script></body></html>")[
        "summary"
    ] == {"character_count": 0, "heading_count": 0, "table_count": 0, "field_count": 0}
