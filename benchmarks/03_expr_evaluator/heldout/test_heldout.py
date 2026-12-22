import pytest

from evaluator import evaluate


def test_complex_mixed_precedence():
    assert evaluate("10 - 2 * 3 - 4 / 2 + 1") == pytest.approx(3.0)
    assert evaluate("--3 + -2 ** 2 * 3") == pytest.approx(-9.0)
    assert evaluate("(-2) ** 2") == pytest.approx(4.0)
    assert evaluate("2 ** -2 ** 1") == pytest.approx(0.25)


def test_variables_and_errors():
    assert evaluate("x * y - z", {"x": 4, "y": 2.5, "z": 1}) == pytest.approx(9.0)
    with pytest.raises(NameError):
        evaluate("x + 1", {})
    with pytest.raises(ZeroDivisionError):
        evaluate("10 / (3 - 3)")
    with pytest.raises(SyntaxError):
        evaluate("1 2")
    with pytest.raises(SyntaxError):
        evaluate("   ")
