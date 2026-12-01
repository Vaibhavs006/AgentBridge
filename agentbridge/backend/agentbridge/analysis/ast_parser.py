"""Layer 2 - Static analysis: extract functions, classes and imports with Python's `ast`."""

import ast
import logging
import warnings
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from agentbridge.analysis.models import ClassInfo, FunctionInfo, ImportInfo, ModuleInfo

logger = logging.getLogger(__name__)

FuncNode = ast.FunctionDef | ast.AsyncFunctionDef
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


@dataclass
class ParsedModule:
    """A ModuleInfo plus the raw AST/source, which later layers need but never serialise."""

    info: ModuleInfo
    source: str = ""
    tree: ast.Module | None = None
    function_nodes: dict[str, FuncNode] = field(default_factory=dict)


def iter_own_nodes(func: FuncNode) -> Iterator[ast.AST]:
    """Walk a function body without descending into nested defs/classes (they are analysed separately).

    Lambdas and comprehensions are part of the enclosing function and *are* visited.
    """
    stack: list[ast.AST] = list(reversed(func.body))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _SCOPE_NODES):
            # decorators and default args are evaluated in the enclosing scope
            stack.extend(reversed(node.decorator_list))
            if not isinstance(node, ast.ClassDef):
                stack.extend(reversed(node.args.defaults + [d for d in node.args.kw_defaults if d]))
            continue
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def dotted_name(node: ast.AST) -> str | None:
    """'a.b.c' for Name/Attribute chains; None for anything more dynamic."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    if isinstance(node, ast.Call):  # e.g. requests.Session().get -> "requests.Session().get"
        inner = dotted_name(node.func)
        if inner:
            parts.append(inner + "()")
            return ".".join(reversed(parts))
    return None


def module_name_for(rel_path: str, package_dirs: set[str]) -> tuple[str, bool]:
    """Derive a dotted module name from a path, using __init__.py files to find the package root.

    `package_dirs` is the set of directories (POSIX, relative to the scan root) that contain __init__.py.
    Returns (module_name, is_package).
    """
    p = PurePosixPath(rel_path)
    is_package = p.name == "__init__.py"
    parts = [] if is_package else [p.stem]
    directory = p.parent
    # Climb while the directory is a package; that gives "pkg.sub.mod" even under src/ layouts.
    while str(directory) not in ("", ".") and str(directory) in package_dirs:
        parts.insert(0, directory.name)
        directory = directory.parent
    if is_package and not parts:  # __init__.py whose own dir isn't recognised
        parts = [p.parent.name or "__init__"]
    return ".".join(parts), is_package


def _resolve_relative(module: str | None, level: int, current: str, is_package: bool) -> str:
    if level == 0:
        return module or ""
    pkg_parts = current.split(".") if is_package else current.split(".")[:-1]
    if level - 1 > len(pkg_parts):
        return module or ""  # beyond top-level package; leave unresolved
    base = pkg_parts[: len(pkg_parts) - (level - 1)]
    if module:
        base = base + module.split(".")
    return ".".join(base)


class ASTParser:
    """Parse Python source into ModuleInfo records."""

    def parse_source(self, source: str, rel_path: str, module: str, is_package: bool = False) -> ParsedModule:
        info = ModuleInfo(
            module=module, file=rel_path, is_package=is_package,
            loc=sum(1 for line in source.splitlines() if line.strip()), chars=len(source),
        )
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)  # warnings about the *analysed* code
                tree = ast.parse(source, filename=rel_path, type_comments=False)
        except (SyntaxError, ValueError) as exc:
            # Common for Python 2 code in legacy repos; recorded, not fatal.
            info.parse_error = f"{type(exc).__name__}: {exc}"
            logger.warning("Could not parse %s: %s", rel_path, info.parse_error)
            return ParsedModule(info=info, source=source)

        parsed = ParsedModule(info=info, source=source, tree=tree)
        info.imports = self._collect_imports(tree, module, is_package)
        self._visit_scope(tree.body, parsed, qual_prefix="", class_name=None)
        return parsed

    def parse_file(self, path, rel_path: str, module: str, is_package: bool = False) -> ParsedModule:
        raw = path.read_bytes()
        try:
            source = raw.decode("utf-8")
        except UnicodeDecodeError:
            source = raw.decode("latin-1")
            logger.info("%s is not UTF-8; decoded as latin-1", rel_path)
        return self.parse_source(source, rel_path, module, is_package)

    # ---- imports -------------------------------------------------------------------------------

    def _collect_imports(self, tree: ast.Module, module: str, is_package: bool) -> list[ImportInfo]:
        imports: list[ImportInfo] = []
        # single pass; the flag records whether we are inside a function body
        stack: list[tuple[ast.AST, bool]] = [(tree, False)]
        while stack:
            node, in_fn = stack.pop()
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local = alias.asname or alias.name.split(".")[0]
                    target = alias.name if alias.asname else alias.name.split(".")[0]
                    imports.append(ImportInfo(
                        module=alias.name, names=[], aliases={local: target},
                        lineno=node.lineno, in_function=in_fn,
                    ))
                continue
            if isinstance(node, ast.ImportFrom):
                resolved = _resolve_relative(node.module, node.level, module, is_package)
                aliases = {
                    (a.asname or a.name): f"{resolved}.{a.name}" if resolved else a.name
                    for a in node.names if a.name != "*"
                }
                imports.append(ImportInfo(
                    module=resolved, names=[a.name for a in node.names], aliases=aliases,
                    level=node.level, lineno=node.lineno, in_function=in_fn,
                ))
                continue
            if isinstance(node, (ast.expr, ast.expr_context, ast.operator, ast.boolop, ast.cmpop, ast.unaryop)):
                continue  # imports are statements; skip expression subtrees for speed
            child_in_fn = in_fn or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            stack.extend((c, child_in_fn) for c in ast.iter_child_nodes(node))
        imports.sort(key=lambda i: i.lineno)
        return imports

    # ---- functions & classes -------------------------------------------------------------------

    def _visit_scope(self, body: list[ast.stmt], parsed: ParsedModule, qual_prefix: str, class_name: str | None) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualname = f"{qual_prefix}{node.name}"
                fn = self._function_info(node, parsed.info, qualname, class_name)
                if fn.id in parsed.function_nodes:
                    # redefinitions (property setters, @overload, conditional defs) need unique ids
                    fn.id = f"{fn.id}@L{node.lineno}"
                parsed.info.functions.append(fn)
                parsed.function_nodes[fn.id] = node
                self._visit_scope(node.body, parsed, f"{qualname}.<locals>.", None)
            elif isinstance(node, ast.ClassDef):
                qualname = f"{qual_prefix}{node.name}"
                parsed.info.classes.append(ClassInfo(
                    name=node.name, qualname=qualname, module=parsed.info.module, file=parsed.info.file,
                    lineno=node.lineno, end_lineno=node.end_lineno or node.lineno,
                    bases=[ast.unparse(b) for b in node.bases],
                    methods=[n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))],
                ))
                self._visit_scope(node.body, parsed, f"{qualname}.", node.name)
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.While)):
                # defs guarded by `if TYPE_CHECKING:` / try-import fallbacks etc.
                for child_body in ("body", "orelse", "finalbody", "handlers"):
                    children = getattr(node, child_body, None) or []
                    stmts: list[ast.stmt] = []
                    for c in children:
                        stmts.extend(c.body if isinstance(c, ast.ExceptHandler) else [c])
                    self._visit_scope(stmts, parsed, qual_prefix, class_name)

    @staticmethod
    def _signature(node: FuncNode) -> str:
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        return f"{prefix} {node.name}({ast.unparse(node.args)}){ret}:"

    def _function_info(self, node: FuncNode, mod: ModuleInfo, qualname: str, class_name: str | None) -> FunctionInfo:
        calls: list[str] = []
        names: set[str] = set()
        for sub in iter_own_nodes(node):
            if isinstance(sub, ast.Call):
                target = dotted_name(sub.func)
                if target and target not in calls:
                    calls.append(target)
            elif isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                names.add(sub.id)
        start = min([d.lineno for d in node.decorator_list] + [node.lineno])
        end = node.end_lineno or node.lineno
        return FunctionInfo(
            id=f"{mod.file}::{qualname}",
            name=node.name, qualname=qualname, module=mod.module, file=mod.file,
            lineno=start, def_lineno=node.lineno, end_lineno=end,
            signature=self._signature(node),
            is_async=isinstance(node, ast.AsyncFunctionDef),
            class_name=class_name,
            decorators=[ast.unparse(d) for d in node.decorator_list],
            has_docstring=ast.get_docstring(node) is not None,
            calls=calls,
            referenced_names=sorted(names),
            loc=end - start + 1,
        )
