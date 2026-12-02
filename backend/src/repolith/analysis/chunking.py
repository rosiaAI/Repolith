import ast
import tokenize
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from io import StringIO
from pathlib import PurePosixPath
from typing import Literal


WINDOW_LINES = 80
OVERLAP_LINES = 10
ChunkKind = Literal["class", "function", "method", "module", "fallback"]


@dataclass(frozen=True)
class ChunkSpan:
    kind: ChunkKind
    symbol: str | None
    start_line: int
    end_line: int


@dataclass(frozen=True)
class AnalysisResult:
    chunks: list[ChunkSpan]
    parse_status: Literal["parsed", "fallback"]
    warning: str | None = None


def is_python_file(path: str) -> bool:
    return PurePosixPath(path).suffix.casefold() in {".py", ".pyi"}


def _decorator_lines(source: str) -> list[int]:
    lines = []
    at_statement_start = True
    for token in tokenize.generate_tokens(StringIO(source).readline):
        if token.type in {tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT}:
            at_statement_start = True
        elif token.type not in {tokenize.NL, tokenize.COMMENT, tokenize.ENDMARKER}:
            if at_statement_start and token.exact_type == tokenize.AT:
                lines.append(token.start[0])
            at_statement_start = False
    return lines


def _definitions(tree: ast.Module, source: str) -> list[ChunkSpan]:
    spans = []
    decorators = None
    pending: list[tuple[ast.AST, str, bool]] = [(tree, "", False)]

    while pending:
        node, scope, in_class = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = f"{scope}.{node.name}" if scope else node.name
            kind: ChunkKind = "class" if isinstance(node, ast.ClassDef) else (
                "method" if in_class else "function"
            )
            first = node.lineno
            if node.decorator_list:
                if decorators is None:
                    decorators = _decorator_lines(source)
                expression_line = node.decorator_list[0].lineno
                position = bisect_right(decorators, expression_line)
                first = decorators[position - 1] if position else expression_line
            spans.append(ChunkSpan(kind, scope, first, node.end_lineno or node.lineno))
            in_class = isinstance(node, ast.ClassDef)

        pending.extend((child, scope, in_class) for child in ast.iter_child_nodes(node))

    return sorted(spans, key=lambda span: (span.start_line, -span.end_line))


def _windows(lines: list[str], span: ChunkSpan) -> Iterator[ChunkSpan]:
    step = WINDOW_LINES - OVERLAP_LINES
    for first in range(span.start_line, span.end_line + 1, step):
        last = min(first + WINDOW_LINES - 1, span.end_line)
        if any(line.strip() for line in lines[first - 1:last]):
            yield ChunkSpan(span.kind, span.symbol, first, last)
        if last == span.end_line:
            break


def analyze_python(source: str) -> AnalysisResult:
    with StringIO(source) as stream:
        lines = stream.readlines()

    try:
        definitions = _definitions(ast.parse(source), source)
    except SyntaxError as error:
        warning = f"Синтаксическая ошибка Python на строке {error.lineno or 1}."
    except (RecursionError, tokenize.TokenError):
        warning = "Не удалось выполнить структурный разбор Python."
    else:
        chunks = []
        cursor = 1
        for definition in definitions:
            chunks.extend(_windows(lines, ChunkSpan("module", None, cursor, definition.start_line - 1)))
            chunks.extend(_windows(lines, definition))
            cursor = max(cursor, definition.end_line + 1)
        chunks.extend(_windows(lines, ChunkSpan("module", None, cursor, len(lines))))
        return AnalysisResult(chunks, "parsed")

    return AnalysisResult(
        list(_windows(lines, ChunkSpan("fallback", None, 1, len(lines)))), "fallback", warning
    )
