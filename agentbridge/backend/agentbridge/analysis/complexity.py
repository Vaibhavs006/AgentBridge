"""Per-function McCabe cyclomatic complexity.

Counting rules (documented so the numbers are reproducible):
  base 1, then +1 for each: if/elif, ternary (IfExp), for/async for, while, except handler,
  `case` in a match statement, each `for` and each `if` inside a comprehension,
  assert, and (n-1) for every boolean operator chain with n operands (`a and b or c` -> +2).
  Loop/try `else` blocks add nothing. Nested functions/classes are scored on their own and
  do not inflate the enclosing function; lambdas and comprehensions do.
This is close to, but not guaranteed identical with, radon/mccabe.
"""

import ast
from dataclasses import dataclass

from agentbridge.analysis.ast_parser import FuncNode, ParsedModule, iter_own_nodes

_DECISION_NODES = (ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler, ast.Assert, ast.match_case)


def rank_for(score: int) -> str:
    """Letter grade using the common radon bands."""
    for limit, letter in ((5, "A"), (10, "B"), (20, "C"), (30, "D"), (40, "E")):
        if score <= limit:
            return letter
    return "F"


@dataclass(frozen=True)
class FileComplexity:
    file: str
    functions: int
    total: int
    max: int
    average: float


class ComplexityCalculator:
    def function_complexity(self, node: FuncNode) -> int:
        score = 1
        for sub in iter_own_nodes(node):
            if isinstance(sub, _DECISION_NODES):
                score += 1
            elif isinstance(sub, ast.BoolOp):
                score += len(sub.values) - 1
            elif isinstance(sub, ast.comprehension):
                score += 1 + len(sub.ifs)
        return score

    def annotate(self, parsed: ParsedModule) -> FileComplexity:
        """Fill FunctionInfo.complexity/complexity_rank in place and return the file aggregate."""
        scores: list[int] = []
        for fn in parsed.info.functions:
            node = parsed.function_nodes.get(fn.id)
            if node is None:   # other languages: the tree-sitter parser already counted it
                if fn.complexity is not None:
                    scores.append(fn.complexity)
                continue
            fn.complexity = self.function_complexity(node)
            fn.complexity_rank = rank_for(fn.complexity)
            scores.append(fn.complexity)
        return FileComplexity(
            file=parsed.info.file,
            functions=len(scores),
            total=sum(scores),
            max=max(scores, default=0),
            average=round(sum(scores) / len(scores), 2) if scores else 0.0,
        )
