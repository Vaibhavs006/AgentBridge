"""Layer 2 - Static analysis for JavaScript, TypeScript and Java, using tree-sitter.

Produces the same ModuleInfo / FunctionInfo records as the Python parser, so the later layers do
not need to know the language. Anonymous callbacks count towards the enclosing named function,
like lambdas in Python; named nested functions are scored on their own.
"""

import logging
import posixpath
from collections.abc import Iterator
from functools import lru_cache
from pathlib import PurePosixPath

import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from agentbridge.analysis.ast_parser import ParsedModule
from agentbridge.analysis.complexity import rank_for
from agentbridge.analysis.models import ClassInfo, FunctionInfo, ImportInfo, ModuleInfo

logger = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = frozenset({"javascript", "typescript", "java"})

_FUNCTION_VALUES = {"arrow_function", "function_expression", "function", "generator_function"}
_JS_DECLARATIONS = {"function_declaration", "generator_function_declaration", "method_definition"}
_JAVA_DECLARATIONS = {"method_declaration", "constructor_declaration"}
_CLASS_NODES = {
    "class_declaration", "abstract_class_declaration", "class", "interface_declaration",
    "enum_declaration", "record_declaration",
}
_DECISIONS = {
    "if_statement", "for_statement", "for_in_statement", "enhanced_for_statement", "while_statement",
    "do_statement", "catch_clause", "ternary_expression", "switch_case",
}
_SHORT_CIRCUIT = {"&&", "||", "??"}
_NAME_NODES = {"identifier", "type_identifier", "shorthand_property_identifier"}


@lru_cache(maxsize=None)
def _parser(grammar: str) -> Parser:
    source = {
        "javascript": tree_sitter_javascript.language,
        "typescript": tree_sitter_typescript.language_typescript,
        "tsx": tree_sitter_typescript.language_tsx,
        "java": tree_sitter_java.language,
    }[grammar]
    return Parser(Language(source()))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", "replace") if node is not None and node.text else ""


def _walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


def js_module_name(rel_path: str) -> str:
    """'src/api/index.ts' -> 'src.api'; 'src/user.service.ts' -> 'src.user.service'."""
    p = PurePosixPath(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts[-1] == "index" and len(parts) > 1:
        parts.pop()
    return ".".join(parts)


class TreeSitterParser:
    def parse_file(self, path, rel_path: str, language: str) -> ParsedModule:
        return self.parse_source(path.read_bytes().decode("utf-8", "replace"), rel_path, language)

    def parse_source(self, source: str, rel_path: str, language: str) -> ParsedModule:
        grammar = "tsx" if rel_path.endswith(".tsx") else language
        root = _parser(grammar).parse(source.encode("utf-8")).root_node
        info = ModuleInfo(
            module=js_module_name(rel_path), file=rel_path, language=language, chars=len(source),
            loc=sum(1 for line in source.splitlines() if line.strip()),
        )
        if language == "java":
            package = next((c for c in root.children if c.type == "package_declaration"), None)
            name = _text(package).removeprefix("package").strip(" ;\n") if package else ""
            info.module = f"{name}.{PurePosixPath(rel_path).stem}".lstrip(".")
            info.imports = self._java_imports(root)
        else:
            info.imports = self._js_imports(root, rel_path)
        if root.has_error:
            # tree-sitter recovers from errors, so what could be parsed is still used.
            logger.info("%s contains syntax tree-sitter could not fully parse", rel_path)
        self._visit(root, info, prefix="", class_name=None)
        return ParsedModule(info=info, source=source)

    # ---- imports ---------------------------------------------------------------------------------

    @staticmethod
    def _js_target(spec: str, rel_path: str) -> tuple[str, int]:
        """(module, level): relative specifiers resolve to repo modules, others stay package names."""
        if not spec.startswith("."):
            return spec.removeprefix("node:"), 0
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(rel_path), spec))
        stem, ext = posixpath.splitext(joined)
        if ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            joined = stem
        return joined.removesuffix("/index").replace("/", "."), 1

    def _js_imports(self, root: Node, rel_path: str) -> list[ImportInfo]:
        out: list[ImportInfo] = []

        def add(spec_node: Node | None, binding: Node | None, line: int) -> None:
            spec = _text(spec_node).strip("'\"`")
            if not spec:
                return
            module, level = self._js_target(spec, rel_path)
            names: list[str] = []
            if binding is not None:
                skip: set[int] = set()
                for n in _walk(binding):
                    if n.type in ("import_specifier", "pair_pattern"):   # `a as b` / `{a: b}` bind only b
                        ids = [c for c in n.children if c.type in ("identifier", "property_identifier")]
                        if len(ids) > 1:
                            skip.add(ids[0].id)
                    if n.type in ("identifier", "shorthand_property_identifier_pattern") and n.id not in skip:
                        names.append(_text(n))
            out.append(ImportInfo(module=module, aliases={n: module for n in names}, level=level, lineno=line))

        for n in _walk(root):
            if n.type == "import_statement":
                clause = next((c for c in n.children if c.type == "import_clause"), None)
                add(n.child_by_field_name("source"), clause, n.start_point[0] + 1)
            elif n.type == "call_expression" and _text(n.child_by_field_name("function")) in ("require", "import"):
                args = n.child_by_field_name("arguments")
                spec = next((c for c in args.children if c.type == "string"), None) if args else None
                holder = n.parent
                while holder is not None and holder.type in ("await_expression", "member_expression", "call_expression"):
                    holder = holder.parent
                binding = holder.child_by_field_name("name") if holder and holder.type == "variable_declarator" else None
                add(spec, binding, n.start_point[0] + 1)
        return out

    @staticmethod
    def _java_imports(root: Node) -> list[ImportInfo]:
        out = []
        for n in root.children:
            if n.type != "import_declaration":
                continue
            target = _text(n).removeprefix("import").strip(" ;\n").removeprefix("static ").strip()
            wildcard = target.endswith(".*")
            target = target.removesuffix(".*")
            out.append(ImportInfo(
                module=target, lineno=n.start_point[0] + 1,
                aliases={} if wildcard else {target.rsplit(".", 1)[-1]: target},
            ))
        return out

    # ---- functions and classes -------------------------------------------------------------------

    @staticmethod
    def _function_name(node: Node) -> str | None:
        """Name of a function node, including `const f = () => {}`, `exports.f = ...` and `{f: ...}`."""
        if node.type in _JS_DECLARATIONS | _JAVA_DECLARATIONS:
            return _text(node.child_by_field_name("name")) or None
        if node.type not in _FUNCTION_VALUES or node.parent is None:
            return None
        parent = node.parent
        field = {
            "variable_declarator": "name", "assignment_expression": "left", "pair": "key",
            "public_field_definition": "name", "field_definition": "property",
        }.get(parent.type)
        if field is None:
            return None
        name = _text(parent.child_by_field_name(field)).split(".")[-1].strip("'\"")
        return name if name.replace("$", "_").lstrip("#").isidentifier() else None

    def _visit(self, node: Node, info: ModuleInfo, prefix: str, class_name: str | None) -> None:
        for child in node.children:
            name = self._function_name(child)
            if name and child.child_by_field_name("body") is not None:
                qualname = f"{prefix}{name}"
                info.functions.append(self._function_info(child, info, name, qualname, class_name))
                self._visit(child, info, f"{qualname}.<locals>.", None)
            elif child.type in _CLASS_NODES and child.child_by_field_name("name") is not None:
                cname = _text(child.child_by_field_name("name"))
                first = len(info.functions)
                self._visit(child, info, f"{prefix}{cname}.", cname)
                info.classes.append(ClassInfo(
                    name=cname, qualname=f"{prefix}{cname}", module=info.module, file=info.file,
                    lineno=child.start_point[0] + 1, end_lineno=child.end_point[0] + 1,
                    methods=[f.name for f in info.functions[first:] if f.class_name == cname],
                ))
            else:
                self._visit(child, info, prefix, class_name)

    def _own_nodes(self, func: Node) -> Iterator[Node]:
        stack = list(reversed(func.children))
        while stack:
            n = stack.pop()
            if n.type in _CLASS_NODES or (self._function_name(n) and n.child_by_field_name("body") is not None):
                continue
            yield n
            stack.extend(reversed(n.children))

    def _function_info(self, node: Node, info: ModuleInfo, name: str, qualname: str, class_name: str | None) -> FunctionInfo:
        complexity, calls, names = 1, [], set()
        for n in self._own_nodes(node):
            if n.type in _DECISIONS:
                complexity += 1
            elif n.type == "switch_label" and not _text(n).startswith("default"):
                complexity += 1
            elif n.type == "binary_expression" and _text(n.child_by_field_name("operator")) in _SHORT_CIRCUIT:
                complexity += 1
            elif n.type in ("call_expression", "method_invocation"):
                target = self._call_target(n)
                if target and target not in calls:
                    calls.append(target)
            if n.type in _NAME_NODES:
                names.add(_text(n))

        # `const f = () => {}` / `export function f` start at the statement, not at the arrow
        outer = node
        while outer.parent is not None and outer.parent.type in (
            "variable_declarator", "lexical_declaration", "variable_declaration", "export_statement",
            "assignment_expression", "expression_statement", "pair", "public_field_definition", "field_definition",
        ):
            outer = outer.parent
        body = node.child_by_field_name("body")
        start, end = outer.start_point[0] + 1, node.end_point[0] + 1
        raw = outer.text[: body.start_byte - outer.start_byte].decode("utf-8", "replace")
        fid = f"{info.file}::{qualname}"
        if any(f.id == fid for f in info.functions):   # overloads
            fid = f"{fid}@L{node.start_point[0] + 1}"
        return FunctionInfo(
            id=fid, name=name, qualname=qualname, module=info.module, file=info.file, language=info.language,
            lineno=start, def_lineno=node.start_point[0] + 1, end_lineno=end, signature=" ".join(raw.split()),
            is_async=any(c.type == "async" for c in node.children), class_name=class_name,
            has_docstring=outer.prev_named_sibling is not None and _text(outer.prev_named_sibling).startswith("/**"),
            calls=calls, referenced_names=sorted(names | self._typed_fields(node, names)), loc=end - start + 1,
            complexity=complexity, complexity_rank=rank_for(complexity),
        )

    @staticmethod
    def _call_target(node: Node) -> str:
        if node.type == "method_invocation":
            obj, name = _text(node.child_by_field_name("object")), _text(node.child_by_field_name("name"))
            target = f"{obj}.{name}" if obj else name
        else:
            target = _text(node.child_by_field_name("function"))
        target = target.removeprefix("this.")
        return target if target and "\n" not in target and "(" not in target and len(target) < 100 else ""

    @staticmethod
    def _typed_fields(node: Node, names: set[str]) -> set[str]:
        """Java: a method using field `rest` also references its declared type `RestTemplate`."""
        cls = node.parent
        while cls is not None and cls.type not in _CLASS_NODES:
            cls = cls.parent
        body = cls.child_by_field_name("body") if cls is not None else None
        types: set[str] = set()
        for field in (body.children if body is not None else []):
            if field.type != "field_declaration":
                continue
            declared = {_text(c.child_by_field_name("name")) for c in field.children if c.type == "variable_declarator"}
            if declared & names:
                types |= {_text(n) for n in _walk(field) if n.type == "type_identifier"}
        return types
