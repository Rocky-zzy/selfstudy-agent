"""Verify explicitly written witnesses for linear dependence using exact arithmetic."""

import re
from fractions import Fraction


_TOPIC = re.compile(
    r"\blinear(?:ly)?\s+(?:in)?dependen(?:t|ce)\b|"
    r"\b(?:linear|nontrivial)\s+(?:dependence\s+)?relation\b|"
    r"线性(?:无关|相关|依赖)|(?:非平凡|不全为零)的?线性关系",
    re.I,
)
_VAR = r"[A-Za-z](?:_?[0-9]{1,2})?"
_UINT = r"[0-9]{1,6}"
_NUMBER = rf"(?:{_UINT}/{_UINT}|{_UINT}(?:\.[0-9]{{1,6}})?|\.[0-9]{{1,6}})"
_DECLARATION = re.compile(
    rf"(?<![A-Za-z0-9_\\.])(?P<variable>{_VAR})\s*=\s*"
    r"(?P<opening>[(\[])(?P<coords>[^()\[\]]{1,192})[)\]]"
    r"(?!\s*(?:[+*/^=_0-9]|\.[0-9]|-(?!-)))"
)
_TERM = re.compile(
    rf"\s*(?P<sign>[+-])?\s*(?:(?P<scalar>{_NUMBER})\s*\*?\s*)?"
    rf"(?P<variable>{_VAR})(?![0-9A-Za-z_])"
)
_MATH = re.compile(
    r"(?<!\$)\$\$(?P<display>[^$]{1,512})\$\$(?!\$)|"
    r"(?<!\$)\$(?P<inline>[^$\n]{1,512})\$(?!\$)|"
    r"\\\((?P<round>[^$]{1,512}?)\\\)|"
    r"\\\[(?P<square>[^$]{1,512}?)\\\]"
)
_UNCERTAIN = re.compile(
    r"[?？□�…]|\.\.\.|\b(?:unclear|illegible|unreadable|uncertain)\b|"
    r"不清楚|无法辨认|待核|看不清|模糊",
    re.I,
)
_QUALIFIED = re.compile(
    r"\b(?:if|suppose|assuming|assume|hypothetical|not|incorrect|false|"
    r"wrong|cannot|can't|would)\b|(?:若|假设|反设|如果|不成立|错误|并非|不可能)",
    re.I,
)
_CONCLUSION = re.compile(
    r"^\s*(?:(?:therefore|thus|hence|so|because|since|we get|we have)\b[,:]?\s*|"
    r"(?:所以|因此|故|可得|即|因为|由于)[：:，,]?\s*)",
    re.I,
)
_DEPENDENCE_SUFFIX = re.compile(
    r"[，,]\s*(?:(?:so|hence|thus|therefore)\s+(?:the\s+)?"
    r"(?:vectors\s+are\s+)?linearly\s+dependent|"
    r"(?:所以|故|因此)?(?:它们|这些向量|向量组)?线性相关)[.。]?\s*$",
    re.I,
)


def _normalize(source: str) -> str:
    source = source.translate(str.maketrans("−＋＝，（）【】", "-+=,()[]"))
    source = re.sub(r"\\(?:left|right)(?![A-Za-z])", "", source)
    source = re.sub(r"\\(?:cdot|times)(?![A-Za-z])", "*", source)
    source = re.sub(r"\\[,!;: ]|~", " ", source)
    source = re.sub(
        rf"\\(?:dfrac|tfrac|frac)\s*\{{([+-]?{_UINT})\}}\s*\{{({_UINT})\}}",
        r"\1/\2", source,
    )
    # Apply subscripts on both sides of the vector wrapper cleanup.
    for _ in range(2):
        source = re.sub(r"(?<=[A-Za-z}])_\s*\{\s*([0-9]{1,2})\s*\}", r"_\1", source)
        source = re.sub(rf"\\(?:vec|mathbf|boldsymbol|overrightarrow)\s*\{{\s*({_VAR}|0)\s*\}}", r"\1", source)
        source = re.sub(rf"\\vec\s+({_VAR})(?![A-Za-z0-9_])", r"\1", source)
    return source


def _variables(prompt: str) -> dict[str, tuple[Fraction, ...]]:
    # Do not let math delimiters interfere with matching several vector declarations.
    source = _normalize(prompt)
    source = re.sub(r"\$+|\\[()[\]]", " ", source)
    vectors = {}
    dimension = None
    for declaration in _DECLARATION.finditer(source):
        closer = ")" if declaration["opening"] == "(" else "]"
        if source[declaration.end() - 1] != closer:
            return {}
        components = [part.strip() for part in declaration["coords"].split(",")]
        if len(components) > 12 or any(not re.fullmatch(rf"[+-]?{_NUMBER}", part) for part in components):
            return {}
        coordinates = tuple(Fraction(part) for part in components)
        name = declaration["variable"].replace("_", "")
        if name in vectors or len(vectors) >= 12 or dimension not in (None, len(coordinates)):
            return {}
        dimension = len(coordinates)
        vectors[name] = coordinates
    return vectors


def _parts(text: str):
    """Yield an untouched citation and the whole expression it contains."""
    for line in text.splitlines():
        if _UNCERTAIN.search(line) or _QUALIFIED.search(line):
            continue
        if re.search(r"\$|\\[()[\]]", line):
            matches = list(_MATH.finditer(line))
            surrounding = _MATH.sub("", line)
            # Inline fragments split by an equality, or broken delimiters, are ambiguous.
            if re.search(r"[$=＝]|\\[()[\]]", surrounding):
                continue
            for match in matches:
                yield match[0], next(group for group in match.groups() if group is not None)
        else:
            for clause in re.split(r"[;；]", line):
                candidate = _CONCLUSION.sub("", clause)
                candidate = _DEPENDENCE_SUFFIX.sub("", candidate).strip().rstrip(".。")
                if candidate:
                    yield candidate, candidate


def _coefficients(expression: str, variables: tuple[str, ...]) -> list[Fraction] | None:
    if expression.count("=") != 1:
        return None
    coefficients = [Fraction(0) for _ in variables]
    for orientation, side in zip((1, -1), expression.split("=")):
        side = side.strip()
        if side == "0":
            continue
        position = 0
        while position < len(side):
            term = _TERM.match(side, position)
            if not term or (position and not term["sign"]):
                return None
            variable = term["variable"].replace("_", "")
            if variable not in variables:
                return None
            scalar = Fraction(term["scalar"] or "1")
            sign = -1 if term["sign"] == "-" else 1
            coefficients[variables.index(variable)] += orientation * sign * scalar
            position = term.end()
        if not side:
            return None
    return coefficients if any(coefficients) else None


def relation_check(prompt: str, text: str) -> dict | None:
    """Return evidence for one explicit, nontrivial relation, preferring a failed claim."""
    if len(prompt) > 10_000 or len(text) > 10_000 or not _TOPIC.search(prompt):
        return None
    try:
        vectors = _variables(prompt)
    except (ValueError, ZeroDivisionError):
        return None
    if len(vectors) < 2:
        return None

    variables = tuple(vectors)
    success = None
    for quote, expression in _parts(text):
        if len(expression) > 512:
            continue
        try:
            coefficients = _coefficients(_normalize(expression), variables)
        except (ValueError, ZeroDivisionError):
            continue
        if coefficients is None:
            continue
        residual = [sum(coef * value for coef, value in zip(coefficients, values))
                    for values in zip(*vectors.values())]
        ok = not any(residual)
        result = {
            "ok": ok,
            "quote": quote,
            "coefficients": [str(coef) for coef in coefficients],
            "variables": list(variables),
            "detail": "The written relation holds exactly." if ok else
                      "The written relation leaves a nonzero vector.",
            "kind": "linear_relation",
        }
        if not ok:
            return result
        if success is None:
            success = result
    return success
