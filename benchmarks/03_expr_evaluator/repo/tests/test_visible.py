import pytest

from evaluator import evaluate


def test_left_associativity_sub_and_div():
    assert evaluate("10 - 3 - 2") == pytest.approx(5.0)
    assert evaluate("24 / 6 / 2") == pytest.approx(2.0)


def test_unary_and_power_precedence():
    assert evaluate("-2 ** 2") == pytest.approx(-4.0)
    assert evaluate("2 ** 3 ** 2") == pytest.approx(512.0)
    assert evaluate("2 ** -1") == pytest.approx(0.5)


def test_trailing_tokens_rejected():
    with pytest.raises(SyntaxError):
        evaluate("1 + 2 )")
