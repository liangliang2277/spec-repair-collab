import csv
import io

from csvsafe import export_safe_csv


def test_whitespace_prefixed_formulas_and_header_neutralization():
    text = export_safe_csv(
        ["=evil_header", "val"],
        [
            {"=evil_header": "  =SUM(A1:A2)", "val": "\t+cmd()"},
            {"=evil_header": "\n@IMPORTXML()", "val": "-cmd+1"},
            {"=evil_header": " -99.5", "val": -1.5e-3},
        ],
    )
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0][0].startswith("'")
    assert rows[1][0].startswith("'")
    assert rows[1][1].startswith("'")
    assert rows[2][0].startswith("'")
    assert rows[2][1].startswith("'")
    # Valid negative scientific float preserved!
    assert float(rows[3][1]) == -0.0015


def test_rfc4180_commas_quotes_and_embedded_newlines():
    text = export_safe_csv(
        ["col1", "col2"],
        [{"col1": 'Hello, "World"', "col2": "line1\r\nline2"}],
    )
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[1] == ['Hello, "World"', "line1\r\nline2"]
