"""Safe recursive-descent arithmetic expression evaluator."""

from __future__ import annotations

import re

_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(\*\*|[+\-*/()])|(\S))"
)


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    for m in _TOKEN_RE.finditer(expr):
        num, ident, op, bad = m.groups()
        if bad is not None:
            raise SyntaxError(f"Unexpected character: {bad!r}")
        if num is not None:
            tokens.append(("NUM", num))
        elif ident is not None:
            tokens.append(("IDENT", ident))
        elif op is not None:
            tokens.append(("OP", op))
    return tokens


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]], env: dict[str, float]) -> None:
        self.tokens = tokens
        self.pos = 0
        self.env = env

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def parse_expr(self) -> float:
        left = self.parse_term()
        tok = self.peek()
        if tok and tok[0] == "OP" and tok[1] in ("+", "-"):
            self.consume()
            right = self.parse_expr()
            return left + right if tok[1] == "+" else left - right
        return left

    def parse_term(self) -> float:
        left = self.parse_power()
        tok = self.peek()
        if tok and tok[0] == "OP" and tok[1] in ("*", "/"):
            self.consume()
            right = self.parse_term()
            if tok[1] == "*":
                return left * right
            return left / right
        return left

    def parse_power(self) -> float:
        left = self.parse_unary()
        tok = self.peek()
        if tok and tok == ("OP", "**"):
            self.consume()
            right = self.parse_power()
            return left ** right
        return left

    def parse_unary(self) -> float:
        tok = self.peek()
        if tok and tok[0] == "OP" and tok[1] in ("+", "-"):
            self.consume()
            val = self.parse_unary()
            return val if tok[1] == "+" else -val
        return self.parse_primary()

    def parse_primary(self) -> float:
        tok = self.peek()
        if tok is None:
            raise SyntaxError("Unexpected end of expression")
        kind, val = tok
        if kind == "NUM":
            self.consume()
            return float(val)
        if kind == "IDENT":
            self.consume()
            if val not in self.env:
                raise NameError(f"Unknown variable: {val}")
            return float(self.env[val])
        if kind == "OP" and val == "(":
            self.consume()
            inner = self.parse_expr()
            closing = self.peek()
            if closing != ("OP", ")"):
                raise SyntaxError("Missing closing parenthesis")
            self.consume()
            return inner
        raise SyntaxError(f"Unexpected token: {val!r}")


def evaluate(expr: str, env: dict[str, float] | None = None) -> float:
    tokens = _tokenize(expr)
    if not tokens:
        raise SyntaxError("Empty expression")
    parser = _Parser(tokens, env or {})
    return parser.parse_expr()
