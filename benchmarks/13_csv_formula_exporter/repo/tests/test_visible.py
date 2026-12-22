import csv
import io

from csvsafe import export_safe_csv


def test_formula_neutralized_and_negative_number_preserved():
    text = export_safe_csv(
        ["name", "balance", "note"],
        [{"name": "Alice", "balance": "-42.50", "note": "=CMD|' /C calc'!A0"}],
    )
    parsed = list(csv.reader(io.StringIO(text)))
    assert parsed[0] == ["name", "balance", "note"]
    assert parsed[1][0] == "Alice"
    assert parsed[1][1] == "-42.50"
    assert parsed[1][2].startswith("'")
