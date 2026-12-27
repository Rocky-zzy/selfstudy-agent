"""Bounded numerical checks for literal steps in a transcribed answer."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
import re


_MAX_TEXT = 12_000
_MAX_EXPRESSION = 1_500
_MAX_TOKENS = 320
_MAX_DEPTH = 24
_MAX_SIDE = 8
_MAX_BITS = 512
_MAX_RESULTS = 64

_NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]{1,2})?"
_NAME = r"[A-Za-z](?:_(?:[0-9]{1,2}|\{[0-9]{1,2}\}))?"
_MATRIX = r"(?:bmatrix|pmatrix|Bmatrix|matrix|smallmatrix)"
_LAYOUT = r"(?:aligned|align\*?|gathered|gather\*?|equation\*?|split)"
_MATH = re.compile(
    r"(?<!\\)\$\$(?P<display>.*?)\$\$"
    r"|(?<![\\$])\$(?!\$)(?P<inline>[^$\r\n]+)\$(?!\$)"
    r"|(?<!\\)\\\[(?P<bracket>.*?)\\\]"
    r"|(?<!\\)\\\((?P<parenthesis>.*?)\\\)"
    rf"|(?P<layout>\\begin\{{(?P<environment>{_LAYOUT})\}}.*?\\end\{{(?P=environment)\}})",
    re.DOTALL,
)
_ROW_MARKER = re.compile(
    rf"(?P<layout>\\(?:begin|end)\{{{_LAYOUT}\}})"
    r"|(?P<environment>\\(?:begin|end)\{[A-Za-z*]{1,25}\})"
    r"|(?P<group>[(){}\[\]（）｛｝［］])"
    r"|(?P<break>\\\\(?:\[[+-]?(?:[0-9]*\.)?[0-9]+[A-Za-z]{2}\])?|[;；])"
    rf"|(?P<assignment_separator>[,，](?=\s*{_NAME}\s*[=＝]))"
    r"|(?P<newline>\r\n?|\n)"
)
_ASSIGNMENT = re.compile(rf"\s*{_NAME}\s*[=＝]")
_RELATION = re.compile(r"\\approx(?![A-Za-z])|[=＝≈]")
_TOKEN = re.compile(
    rf"(?P<number>{_NUMBER})|(?P<matrix>\\(?:begin|end)\{{{_MATRIX}\}})"
    rf"|(?P<name>{_NAME})|(?P<command>\\[A-Za-z]+|\\[,;! |])|(?P<row>\\\\)"
    r"|(?P<norm_bar>\|\||‖)|(?P<norm_order>_(?:2(?![0-9])|\{2\}))"
    r"|(?P<symbol>[+\-*/^@,(){}\[\]&])|(?P<space>\s+)"
)
_SYMBOLS = str.maketrans(
    "０１２３４５６７８９＋－＊／＾（）｛｝［］，．−×÷·⋅",
    "0123456789+-*/^(){}[],.-*/@@",
)
_COMMANDS = {
    r"\times": "*", r"\cdot": "@", r"\div": "/", r"\frac": "frac",
    r"\dfrac": "frac", r"\tfrac": "frac", r"\sqrt": "sqrt",
    r"\|": "norm_bar", r"\Vert": "norm_bar", r"\lVert": "norm_open", r"\rVert": "norm_close",
}
_SPACING = {r"\,", r"\;", r"\!", r"\ ", r"\quad", r"\qquad"}
_SIZED_BRACKET = re.compile(r"\s*(?:[()\[\]‖]|\|\||\\(?:\||(?:[lr]?Vert)(?![A-Za-z])))")
_PRIORITY = {"+": 10, "-": 10, "*": 20, "/": 20, "@": 20, "^": 40}

Vector = tuple[Fraction, ...]
Matrix = tuple[Vector, ...]


@dataclass(frozen=True)
class _Root:
    """A nonnegative scalar represented by its exact rational square."""

    square: Fraction


Value = Fraction | Vector | Matrix | _Root


class _Unsupported(ValueError):
    """An expression outside the small supported grammar or complexity limits."""


@dataclass(frozen=True)
class _Parsed:
    value: Value
    kind: str
    variables: frozenset[str]


@dataclass(frozen=True)
class _Binding:
    value: Value
    follows_mismatch: bool = False


def _entries(value: Value) -> tuple[tuple[int, ...], tuple[Fraction, ...]]:
    if isinstance(value, Fraction):
        return (), (value,)
    if isinstance(value[0], Fraction):
        return (len(value),), value
    return (len(value), len(value[0])), tuple(item for row in value for item in row)


def _array(items: tuple[Value, ...]) -> Vector | Matrix:
    if not 1 <= len(items) <= _MAX_SIDE:
        raise _Unsupported
    if all(isinstance(item, Fraction) for item in items):
        return items
    if all(isinstance(item, tuple) and len(item) == len(items[0])
           and all(isinstance(cell, Fraction) for cell in item) for item in items):
        return items
    raise _Unsupported


def _checked(value: Value) -> Value:
    cells = (value.square,) if isinstance(value, _Root) else _entries(value)[1]
    if any(max(cell.numerator.bit_length(), cell.denominator.bit_length()) > _MAX_BITS
           for cell in cells):
        raise _Unsupported
    return value


def _scale(value: Value, factor: Fraction) -> Value:
    if isinstance(value, Fraction):
        return value * factor
    if isinstance(value, _Root):
        if factor < 0:
            raise _Unsupported
        return _Root(value.square * factor * factor)
    return tuple(_scale(item, factor) for item in value)


def _sum(left: Value, right: Value, factor: int) -> Value:
    if isinstance(left, Fraction):
        return left + factor * right
    return tuple(_sum(a, b, factor) for a, b in zip(left, right))


def _dot(left: Vector, right: Vector) -> Fraction:
    if len(left) != len(right):
        raise _Unsupported
    return sum((a * b for a, b in zip(left, right)), Fraction())


def _binary(op: str, left: Value, right: Value) -> Value:
    if isinstance(left, _Root) or isinstance(right, _Root):
        if isinstance(right, Fraction) and op == "/":
            return _scale(left, 1 / right)
        if op in {"*", "@"}:
            if isinstance(left, Fraction):
                return _scale(right, left)
            if isinstance(right, Fraction):
                return _scale(left, right)
        raise _Unsupported
    left_shape, _ = _entries(left)
    right_shape, _ = _entries(right)
    if op in {"+", "-"} and left_shape == right_shape:
        return _sum(left, right, 1 if op == "+" else -1)
    if op == "/" and isinstance(right, Fraction):
        return _scale(left, 1 / right)
    if op == "^" and isinstance(left, Fraction) and isinstance(right, Fraction):
        if right.denominator == 1 and abs(right) <= 8 and (left or right):
            return left ** int(right)
    if op in {"*", "@"}:
        if isinstance(left, Fraction):
            return _scale(right, left)
        if isinstance(right, Fraction):
            return _scale(left, right)
        if len(left_shape) == 1 and len(right_shape) == 1 and op == "@":
            return _dot(left, right)
        if len(left_shape) == 2 and len(right_shape) == 1:
            return tuple(_dot(row, right) for row in left)
        if len(left_shape) == 2 and len(right_shape) == 2:
            columns = tuple(zip(*right))
            return tuple(tuple(_dot(row, column) for column in columns) for row in left)
    raise _Unsupported


def _tokens(expression: str) -> list[tuple[str, str]]:
    if len(expression) > _MAX_EXPRESSION:
        raise _Unsupported
    expression = expression.translate(_SYMBOLS)
    tokens = []
    position = 0
    while position < len(expression):
        match = _TOKEN.match(expression, position)
        if match is None:
            raise _Unsupported
        position = match.end()
        kind, value = match.lastgroup, match[0]
        if kind == "space" or value in _SPACING:
            continue
        if value in {r"\left", r"\right"} and _SIZED_BRACKET.match(expression, position):
            continue
        if kind == "command":
            value = _COMMANDS.get(value)
            if value is None:
                raise _Unsupported
            kind = "symbol"
        if kind == "norm_bar":
            value = "norm_bar"
        if len(tokens) == _MAX_TOKENS:
            raise _Unsupported
        tokens.append((kind, value))
    return tokens


def _variable(name: str) -> str | None:
    if re.fullmatch(_NAME, name):
        return name.replace("{", "").replace("}", "")
    return None


class _Parser:
    def __init__(self, expression: str, bindings: dict[str, _Binding]):
        self.tokens = _tokens(expression)
        self.position = 0
        self.bindings = bindings
        self.variables = set()
        self.kind = "arithmetic"
        self.allow_implicit_coefficient = all(value != "/" for _, value in self.tokens)

    def peek(self) -> tuple[str, str]:
        if self.position == len(self.tokens):
            return "", ""
        return self.tokens[self.position]

    def take(self, expected: str | None = None) -> tuple[str, str]:
        token = self.peek()
        if not token[0] or (expected is not None and token[1] != expected):
            raise _Unsupported
        self.position += 1
        return token

    def parse(self) -> _Parsed:
        result = self.expression()
        if self.peek()[0]:
            raise _Unsupported
        return _Parsed(result, self.kind, frozenset(self.variables))

    def expression(self, minimum: int = 0, depth: int = 0) -> Value:
        if depth > _MAX_DEPTH:
            raise _Unsupported
        start = self.position
        left = self.atom(depth)
        while self.tokens[start][1] in {"+", "-"}:
            start += 1
        literal_coefficient = isinstance(left, Fraction) and (
            self.tokens[start][0] == "number" or self.tokens[start][1] == "frac"
        )
        while True:
            kind, op = self.peek()
            implicit = (
                kind == "matrix" and op.startswith(r"\begin") and (isinstance(left, tuple) or literal_coefficient)
                or self.allow_implicit_coefficient
                and (kind == "name" or op == "(")
                and self.tokens[self.position - 1][0] == "number"
            )
            priority = _PRIORITY.get("*" if implicit else op, -1)
            if priority < minimum:
                return left
            if implicit:
                op = "*"
            else:
                self.take()
            right = self.expression(priority + (op != "^"), depth + 1)
            if op == "@" and all(isinstance(value, tuple) and len(_entries(value)[0]) == 1
                                 for value in (left, right)):
                self.kind = "dot_product"
            left = _checked(_binary(op, left, right))
            literal_coefficient = False

    def atom(self, depth: int) -> Value:
        kind, token = self.take()
        if token in {"+", "-"}:
            return _scale(self.expression(30, depth + 1), 1 if token == "+" else -1)
        if token == "frac":
            self.take("{")
            numerator = self.expression(depth=depth + 1)
            self.take("}")
            self.take("{")
            denominator = self.expression(depth=depth + 1)
            self.take("}")
            if not isinstance(numerator, (Fraction, _Root)) or not isinstance(denominator, Fraction):
                raise _Unsupported
            return _checked(_scale(numerator, 1 / denominator))
        if token == "sqrt":
            self.take("{")
            radicand = self.expression(depth=depth + 1)
            self.take("}")
            if not isinstance(radicand, Fraction) or radicand < 0:
                raise _Unsupported
            return _Root(radicand)
        if token in {"norm_bar", "norm_open"}:
            vector = self.expression(depth=depth + 1)
            self.take("norm_close" if token == "norm_open" else "norm_bar")
            if self.peek()[0] == "norm_order":
                self.take()
            if not isinstance(vector, tuple):
                raise _Unsupported
            shape, entries = _entries(vector)
            if len(shape) == 2 and shape[1] != 1:
                raise _Unsupported
            self.kind = "norm"
            return _checked(_Root(_dot(entries, entries)))
        if kind == "number" and len(token) <= 40:
            return _checked(Fraction(token))
        if kind == "name":
            name = _variable(token)
            if name not in self.bindings:
                raise _Unsupported
            self.variables.add(name)
            return self.bindings[name].value
        if kind == "matrix" and token.startswith(r"\begin"):
            return self.matrix(token.replace(r"\begin", r"\end", 1), depth)
        if token in {"(", "[", "{"}:
            close = {"(": ")", "[": "]", "{": "}"}[token]
            items = [self.expression(depth=depth + 1)]
            while token != "{" and self.peek()[1] == ",":
                self.take(",")
                items.append(self.expression(depth=depth + 1))
            self.take(close)
            if len(items) == 1 and token != "[":
                return items[0]
            return _array(tuple(items))
        raise _Unsupported

    def matrix(self, end: str, depth: int) -> Matrix:
        rows = []
        while True:
            row = [self.expression(depth=depth + 1)]
            while self.peek()[1] == "&":
                self.take("&")
                row.append(self.expression(depth=depth + 1))
            if not all(isinstance(cell, Fraction) for cell in row):
                raise _Unsupported
            rows.append(_array(tuple(row)))
            if self.peek()[1] != r"\\":
                break
            self.take(r"\\")
            if self.peek()[1] == end:
                break
        self.take(end)
        return _array(tuple(rows))


def _parse(expression: str, bindings: dict[str, _Binding]) -> _Parsed | None:
    try:
        return _Parser(expression, bindings).parse()
    except (ArithmeticError, ValueError):
        return None


def _rows(text: str, start: int, end: int, math_block: bool):
    environment_depth = group_depth = 0
    position = start
    for marker in _ROW_MARKER.finditer(text, start, end):
        if marker.lastgroup == "environment":
            environment_depth += 1 if marker[0].startswith(r"\begin") else -1
            continue
        if environment_depth:
            continue
        if marker.lastgroup == "group":
            group_depth += 1 if marker[0] in "([{（［｛" else -1
            continue
        if group_depth or (math_block and marker.lastgroup == "newline"):
            continue
        piece = text[position:marker.start()]
        if marker.lastgroup == "assignment_separator" and not _ASSIGNMENT.match(piece):
            continue
        if marker.lastgroup == "newline" and piece.strip().endswith(
            ("+", "-", "*", "/", "^", "=", "×", "÷", "·", r"\times", r"\cdot", r"\div")
        ):
            continue
        if piece.strip():
            yield position, marker.start()
        position = marker.end()
    if text[position:end].strip():
        yield position, end


def _segments(text: str):
    position = 0
    for block in _MATH.finditer(text):
        yield from _rows(text, position, block.start(), False)
        if block.group("layout") is not None:
            start, end = block.span("layout")
        else:
            start, end = next(block.span(name) for name in ("display", "inline", "bracket", "parenthesis")
                              if block.group(name) is not None)
        yield from _rows(text, start, end, True)
        position = block.end()
    yield from _rows(text, position, len(text), False)


def _parts(text: str, start: int, end: int) -> list[tuple[int, int]]:
    if end - start > 2 * _MAX_EXPRESSION:
        return []
    separators = list(_RELATION.finditer(text, start, end))
    if not separators or len(separators) > 16:
        return []
    spans = []
    for right in [match.start() for match in separators] + [end]:
        while start < right and (text[start].isspace() or text[start] == "&"):
            start += 1
        while right > start and (text[right - 1].isspace() or text[right - 1] == "&"):
            right -= 1
        spans.append((start, right))
        if len(spans) <= len(separators):
            start = separators[len(spans) - 1].end()
    return spans if all(left < right for left, right in spans[1:]) else []


def _equal(left: Value, right: Value, tolerance: Fraction) -> bool:
    left_shape, left_cells = _entries(left)
    right_shape, right_cells = _entries(right)
    return left_shape == right_shape and all(
        abs(a - b) <= tolerance for a, b in zip(left_cells, right_cells)
    )


def _root_equal(left: Fraction | _Root, right: Fraction | _Root, tolerance: Fraction) -> bool:
    if any(isinstance(side, Fraction) and side < 0 for side in (left, right)):
        return False
    a, b = (side.square if isinstance(side, _Root) else side * side for side in (left, right))
    # |sqrt(a) - sqrt(b)| <= t iff a + b - t^2 <= 2 sqrt(a b).
    difference = a + b - tolerance * tolerance
    return difference <= 0 or difference * difference <= 4 * a * b


def _one_equation(text):
    """Only one clearly delimited calculation may be used for a policy adjustment."""
    if (not isinstance(text, str) or not 0 < len(text) <= 5000 or
            re.search(r"\[\?|crossed[ -]out|[≈≠]|\\(?:approx|ne|neq)\b", text, re.I)):
        return []
    parts = [p for a, b in _segments(text) if (p := _parts(text, a, b))]
    if len(parts) != 1:
        return []
    return [re.sub(r"^\\(?:therefore|because)\s*", "", text[a:b]) for a, b in parts[0]]


def check_follow_through(previous, current, tolerance):
    """Require an actual numeric dependency and a verified final operation.

    A bare agreement with a key, an unrelated true equality, or an unparsed final
    step gives no evidence. No symbolic expressions are executed.
    """
    parent, child = _one_equation(previous), _one_equation(current)
    if len(parent) < 2 or len(child) < 2 or previous == current:
        return None
    # Read the student's explicit value, including a displayed vector in X=vector=... .
    declared = _variable(parent[0])
    stated = _parse(parent[-1], {})
    literal = parent[-1]
    if stated is None and declared and len(parent) == 3:
        literal = parent[1]
        stated = _parse(literal, {})
    if stated is None or isinstance(stated.value, _Root):
        return None
    bindings = {declared: _Binding(stated.value, True)} if declared else {}
    left, right = (_parse(s, bindings) for s in child[-2:])
    if left is None or right is None:
        return None
    uses_binding = declared and declared in (left.variables | right.variables)
    # An explicit matrix addend must match in full, including its sign and scalar.
    copied_matrix = (isinstance(stated.value, tuple) and r"\begin" in literal and
                     any(child[-2].endswith(op + literal) for op in ("+", "-")))
    if not (uses_binding or copied_matrix) or child[-2] == child[-1]:
        return None
    if not copied_matrix and not any(x in (child[-2]+child[-1]) for x in ("+", "-", "*", "/", "^", "||", r"\|", r"\lVert", r"\frac", r"\times", r"\cdot")):
        return None
    span = _RELATION.split(current)
    result = _comparison(left, right, "=".join(span[-2:]), Fraction(str(tolerance)), bindings, True)
    if result and result["ok"] and not any(not c["ok"] for c in check_math(current, tolerance)):
        return result["detail"]
    return None


def _format(value: Value) -> str:
    if isinstance(value, Fraction):
        return str(value)
    if isinstance(value, _Root):
        return f"sqrt({value.square})"
    return "[" + ", ".join(_format(item) for item in value) + "]"


def _comparison(left: _Parsed, right: _Parsed, quote: str, tolerance: Fraction,
                bindings: dict[str, _Binding], follows_mismatch: bool, norm_chain=False) -> dict | None:
    variables = left.variables | right.variables
    root_count = sum(isinstance(operand.value, _Root) for operand in (left, right))
    if root_count:
        if any(isinstance(operand.value, tuple) for operand in (left, right)) or (
            root_count == 1 and not (norm_chain or "norm" in {left.kind, right.kind})
        ):
            return None
        kind = "norm"
        ok = _root_equal(left.value, right.value, tolerance)
    elif len(_entries(left.value)[0]) != len(_entries(right.value)[0]):
        # Scalars, vectors and one-column matrices may represent the same
        # quantity in different notation.
        return None
    elif variables:
        kind = "substitution"
    elif "dot_product" in {left.kind, right.kind}:
        kind = "dot_product"
    elif isinstance(left.value, tuple) or isinstance(right.value, tuple):
        kind = "matrix"
    else:
        kind = "arithmetic"

    if not root_count:
        ok = _equal(left.value, right.value, tolerance)
    detail = f"Left evaluates to {_format(left.value)}. Right evaluates to {_format(right.value)}."
    if root_count and all(not isinstance(operand.value, Fraction) or operand.value >= 0
                          for operand in (left, right)):
        squares = [value.square if isinstance(value, _Root) else value ** 2 for value in (left.value, right.value)]
        detail += f" The exact squares are {squares[0]} and {squares[1]}."
    if variables:
        stated = ", ".join(f"{name} = {_format(bindings[name].value)}" for name in sorted(variables))
        detail = f"Using the stated {stated}. {detail}"
    follows_mismatch |= any(bindings[name].follows_mismatch for name in variables)
    if follows_mismatch and ok:
        detail += " This step is locally consistent using a value stated after an earlier mismatch."
    elif follows_mismatch:
        detail += " This step still mismatches when evaluated using the stated values."
    elif not ok:
        detail += " This is the first verified mismatch in this calculation."
    return {"kind": kind, "quote": quote, "ok": ok, "detail": detail}


def check_math(text: str, tolerance: float = 1e-6) -> list[dict]:
    """Check literal equalities and nearby substitutions with absolute tolerance.

    This recognizes only fixed numeric syntax. Each quote is a contiguous
    slice of the supplied answer. The results describe local computations.
    """
    if not isinstance(text, str) or not 0 < len(text) <= _MAX_TEXT:
        return []
    if type(tolerance) not in {int, float} or tolerance < 0 or (
        isinstance(tolerance, float) and not math.isfinite(tolerance)
    ):
        raise ValueError("tolerance must be finite and nonnegative")
    absolute = Fraction(str(tolerance))
    bindings: dict[str, _Binding] = {}
    results = []
    tail = None
    pending = None
    for start, end in _segments(text):
        spans = _parts(text, start, end)
        if not spans:
            if text[start:end].strip() in {",", "，"}:
                continue
            bindings.clear()
            tail = pending = None
            continue
        forms = [text[a:b] for a, b in spans]
        parsed = [_parse(form, bindings) for form in forms]
        label = _variable(forms[0]) if forms[0] else None
        continued = not forms[0] and tail is not None
        follows_mismatch = False
        norm_chain = any(part is not None and part.kind == "norm" for part in parsed)
        if continued:
            spans[0], parsed[0], label, follows_mismatch, prior_norm = tail
            norm_chain |= prior_norm
        elif forms[0] and label and all(
            part is None or label not in part.variables for part in parsed[1:]
        ):
            parsed[0] = None
        else:
            label = None

        for index, (left, right) in enumerate(zip(parsed, parsed[1:])):
            if left is None or right is None:
                continue
            quote = text[spans[index][0]:spans[index + 1][1]]
            result = _comparison(left, right, quote, absolute, bindings, follows_mismatch, norm_chain)
            if result is not None:
                results.append(result)
                follows_mismatch |= not result["ok"]
        if parsed[-1] is not None:
            variables = set().union(*(part.variables for part in parsed if part is not None))
            follows_mismatch |= any(bindings[name].follows_mismatch for name in variables)
            if label in bindings and bindings[label].value == parsed[-1].value:
                follows_mismatch |= bindings[label].follows_mismatch
            tail = spans[-1], parsed[-1], label, follows_mismatch, norm_chain
        else:
            tail = None

        if label and parsed[-1] is not None:
            bindings[label] = _Binding(parsed[-1].value, follows_mismatch)
            if pending is not None:
                prior_spans, prior_forms = pending
                left, right = (_parse(form, bindings) for form in prior_forms)
                if left is not None and right is not None:
                    quote = text[prior_spans[0][0]:spans[-1][1]]
                    result = _comparison(left, right, quote, absolute, bindings, False)
                    if result is not None:
                        results.append(result)
                    if result is not None and not result["ok"] and left.variables | right.variables == {label}:
                        bindings[label] = _Binding(bindings[label].value, True)
                        tail = spans[-1], parsed[-1], label, True, norm_chain
                    pending = None
        elif len(spans) == 2 and forms[0] and None in parsed:
            pending = spans, forms
        else:
            pending = None
        if len(results) >= _MAX_RESULTS:
            return results[:_MAX_RESULTS]
    return results
