"""Layer 2 - Static analysis for Go, Ruby, PHP, C#, C, C++, Rust, Kotlin, Scala and Swift.

One table describes how each grammar names functions, classes, decisions, calls and imports; the walk
is shared. Imports are read for I/O detection only, so these languages get no file-connection map
(Kotlin and Scala do, through their packages).
"""

import importlib
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import PurePosixPath

from tree_sitter import Language, Node, Parser

from agentbridge.analysis.ast_parser import ParsedModule
from agentbridge.analysis.complexity import rank_for
from agentbridge.analysis.models import ClassInfo, FunctionInfo, ImportInfo, ModuleInfo

_IDENTIFIERS = {
    "identifier", "type_identifier", "constant", "name", "simple_identifier", "package_identifier",
    "namespace_identifier", "field_identifier",
}


@dataclass(frozen=True)
class Spec:
    grammar: str
    functions: frozenset[str]
    decisions: frozenset[str]
    classes: frozenset[str] = frozenset()
    calls: frozenset[str] = frozenset({"call_expression"})
    imports: frozenset[str] = frozenset()
    logical: frozenset[str] = frozenset()      # grammars with a dedicated node for && and ||
    entry: str = "language"
    separator: str = "."
    extra: dict[str, str] = field(default_factory=dict)


def _s(text: str) -> frozenset[str]:
    return frozenset(text.split())


_C_DECISIONS = "if_statement for_statement for_range_loop while_statement do_statement case_statement catch_clause conditional_expression"
SPECS: dict[str, Spec] = {
    "go": Spec("tree_sitter_go", _s("function_declaration method_declaration"),
               _s("if_statement for_statement expression_case type_case communication_case"), imports=_s("import_spec"), separator="/"),
    "ruby": Spec("tree_sitter_ruby", _s("method singleton_method"),
                 _s("if elsif unless while until for when rescue conditional if_modifier unless_modifier while_modifier until_modifier"),
                 _s("class module"), _s("call")),
    "php": Spec("tree_sitter_php", _s("function_definition method_declaration"),
                _s("if_statement else_if_clause for_statement foreach_statement while_statement do_statement case_statement "
                   "catch_clause conditional_expression match_conditional_expression"),
                _s("class_declaration trait_declaration interface_declaration enum_declaration"),
                _s("function_call_expression member_call_expression scoped_call_expression"), _s("namespace_use_clause"),
                entry="language_php", separator="\\"),
    "csharp": Spec("tree_sitter_c_sharp", _s("method_declaration constructor_declaration local_function_statement"),
                   _s("if_statement for_statement foreach_statement while_statement do_statement switch_section "
                      "switch_expression_arm catch_clause conditional_expression"),
                   _s("class_declaration struct_declaration interface_declaration record_declaration"),
                   _s("invocation_expression"), _s("using_directive")),
    "c": Spec("tree_sitter_c", _s("function_definition"), _s(_C_DECISIONS), imports=_s("preproc_include")),
    "cpp": Spec("tree_sitter_cpp", _s("function_definition"), _s(_C_DECISIONS), _s("class_specifier struct_specifier"),
                imports=_s("preproc_include")),
    "rust": Spec("tree_sitter_rust", _s("function_item"), _s("if_expression for_expression while_expression match_arm"),
                 _s("impl_item trait_item"), imports=_s("use_declaration"), separator="::"),
    "kotlin": Spec("tree_sitter_kotlin", _s("function_declaration"),
                   _s("if_expression for_statement while_statement do_while_statement when_entry catch_block"),
                   _s("class_declaration object_declaration"), imports=_s("import import_header"),
                   logical=_s("conjunction_expression disjunction_expression")),
    "scala": Spec("tree_sitter_scala", _s("function_definition"),
                  _s("if_expression for_expression while_expression do_while_expression case_clause"),
                  _s("class_definition object_definition trait_definition"), imports=_s("import_declaration")),
    "swift": Spec("tree_sitter_swift", _s("function_declaration"),
                  _s("if_statement guard_statement for_statement while_statement repeat_while_statement switch_entry "
                     "catch_block ternary_expression"),
                  _s("class_declaration protocol_declaration"), imports=_s("import_declaration"),
                  logical=_s("conjunction_expression disjunction_expression")),
}
GENERIC_LANGUAGES = frozenset(SPECS)


@lru_cache(maxsize=None)
def _parser(language: str) -> Parser:
    spec = SPECS[language]
    return Parser(Language(getattr(importlib.import_module(spec.grammar), spec.entry)()))


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", "replace") if node is not None and node.text else ""


def _walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


class GenericParser:
    def parse_file(self, path, rel_path: str, language: str) -> ParsedModule:
        return self.parse_source(path.read_bytes().decode("utf-8", "replace"), rel_path, language)

    def parse_source(self, source: str, rel_path: str, language: str) -> ParsedModule:
        grammar = "cpp" if rel_path.endswith((".h", ".hh")) else language   # headers may hold C++
        spec = SPECS[grammar]
        root = _parser(grammar).parse(source.encode("utf-8")).root_node
        info = ModuleInfo(
            module=PurePosixPath(rel_path).with_suffix("").as_posix().replace("/", "."), file=rel_path, language=language,
            chars=len(source), loc=sum(1 for line in source.splitlines() if line.strip()),
        )
        if language in ("kotlin", "scala"):
            package = next((c for c in root.children if c.type in ("package_header", "package_clause")), None)
            if package is not None:
                info.module = f"{_text(package).split()[1].strip(';')}.{PurePosixPath(rel_path).stem}"
        if language == "php":
            namespace = next((n for n in root.children if n.type == "namespace_definition"), None)
            if namespace is not None and (name := _text(namespace.child_by_field_name("name"))):
                info.module = f"{name}.{PurePosixPath(rel_path).stem}".replace("\\", ".")
        info.imports = self._imports(root, spec, language)
        self._visit(root, info, spec, "", None)
        return ParsedModule(info=info, source=source)

    @staticmethod
    def _imports(root: Node, spec: Spec, language: str) -> list[ImportInfo]:
        out = []
        for n in _walk(root):
            if n.type not in spec.imports or not n.is_named:
                continue
            line = n.start_point[0] + 1
            raw = " ".join(_text(n).split()).rstrip(";")
            if language == "go":
                target = _text(n.child_by_field_name("path")).strip('"`')
                parts = [p for p in target.split("/") if not re.fullmatch(r"v\d+", p)]
                pairs = [(target, _text(n.child_by_field_name("name")) or (parts[-1] if parts else ""))]
            elif language in ("c", "cpp"):
                target = re.sub(r'^#\s*include\s*|[<>"]', "", raw)
                pairs = [(target, "")]
            else:
                body = re.sub(r"^(import|use|using|pub use|global using)\s+(static\s+|function\s+|const\s+)?", "", raw)
                head, _, group = body.partition("{")
                items = [head.rstrip() + g.strip() for g in group.rstrip("} ").split(",")] if group else [body]
                pairs = []
                for item in items:
                    target, _, alias = item.replace(" => ", " as ").partition(" as ")
                    target = target.strip().lstrip("\\")
                    pairs.append((target, alias.strip() or re.split(r"[.\\]|::", target)[-1]))
            for target, local in pairs:
                aliases = {local: target} if local and local not in ("*", "_", "self") else {}
                out.append(ImportInfo(module=target, aliases=aliases, lineno=line))
        return out

    # ---- functions and classes -------------------------------------------------------------------

    @staticmethod
    def _name(node: Node) -> str:
        named = node.child_by_field_name("name")
        if named is not None:
            return _text(named)
        declarator = node.child_by_field_name("declarator")      # C and C++
        while declarator is not None and declarator.child_by_field_name("declarator") is not None:
            declarator = declarator.child_by_field_name("declarator")
        if declarator is not None:
            return _text(declarator)
        if node.type == "impl_item":                              # Rust
            return re.split(r"[<\s]", _text(node.child_by_field_name("type")))[0]
        return _text(next((c for c in node.children if c.type in _IDENTIFIERS), None))

    @staticmethod
    def _body(node: Node) -> Node | None:
        return node.child_by_field_name("body") or next(
            (c for c in node.children if c.type in ("block", "function_body", "body_statement", "compound_statement",
                                                    "arrow_expression_clause")), None)

    def _visit(self, node: Node, info: ModuleInfo, spec: Spec, prefix: str, class_name: str | None) -> None:
        stack = [(c, prefix, class_name) for c in reversed(node.children)]
        while stack:
            child, pre, cls = stack.pop()
            if child.type in spec.functions and (name := self._name(child)) and self._body(child) is not None:
                fn = self._function(child, info, spec, name, pre, cls)
                info.functions.append(fn)
                pre, cls = f"{fn.qualname}.<locals>.", None
            elif child.type in spec.classes and child.is_named and (name := self._name(child)):
                info.classes.append(ClassInfo(
                    name=name, qualname=f"{pre}{name}", module=info.module, file=info.file,
                    lineno=child.start_point[0] + 1, end_lineno=child.end_point[0] + 1,
                ))
                pre, cls = f"{pre}{name}.", name
            stack.extend((c, pre, cls) for c in reversed(child.children))

    def _own_nodes(self, func: Node, spec: Spec) -> Iterator[Node]:
        stack = list(reversed(func.children))
        while stack:
            n = stack.pop()
            if n.type in spec.functions or (n.type in spec.classes and n.is_named):
                continue
            yield n
            stack.extend(reversed(n.children))

    def _function(self, node: Node, info: ModuleInfo, spec: Spec, name: str, prefix: str, cls: str | None) -> FunctionInfo:
        if info.language == "go" and (receiver := node.child_by_field_name("receiver")) is not None:
            cls = _text(next((n for n in _walk(receiver) if n.type == "type_identifier"), None)) or None
            prefix = f"{cls}." if cls else ""
        if "::" in name:                                           # C++: void Order::process()
            cls, name = name.rsplit("::", 1)
            prefix = f"{cls.replace('::', '.')}."
        complexity, calls, names = 1, [], set()
        for n in self._own_nodes(node, spec):
            if not n.is_named:
                continue
            if n.type in spec.decisions and not re.match(r"(case\s+)?(default|else|_)\b", _text(n)[:12]):
                complexity += 1
            elif n.type in spec.logical:
                complexity += 1
            elif n.type in ("binary_expression", "binary", "infix_expression"):
                operator = _text(n.child_by_field_name("operator"))
                complexity += operator in ("&&", "||", "??", "and", "or")
            if n.type in spec.calls:
                target = self._call_target(n)
                if target and target not in calls:
                    calls.append(target)
            if n.type in _IDENTIFIERS:
                names.add(_text(n))
        body = self._body(node)
        start, end = node.start_point[0] + 1, node.end_point[0] + 1
        signature = " ".join(node.text[: body.start_byte - node.start_byte].decode("utf-8", "replace").split())
        qualname = f"{prefix}{name}"
        fid = f"{info.file}::{qualname}"
        if any(f.id == fid for f in info.functions):
            fid = f"{fid}@L{start}"
        before = node.prev_named_sibling
        return FunctionInfo(
            id=fid, name=name, qualname=qualname, module=info.module, file=info.file, language=info.language,
            lineno=start, def_lineno=start, end_lineno=end, signature=signature.rstrip("={ ").strip(),
            is_async=bool(re.search(r"\b(async|suspend)\b", signature)), class_name=cls,
            has_docstring=before is not None and "comment" in before.type,
            calls=calls, referenced_names=sorted(names), loc=end - start + 1,
            complexity=complexity, complexity_rank=rank_for(complexity),
        )

    @staticmethod
    def _call_target(node: Node) -> str:
        function = node.child_by_field_name("function")
        if function is not None:
            target = _text(function)
        elif (method := node.child_by_field_name("method") or node.child_by_field_name("name")) is not None:
            owner = node.child_by_field_name("receiver") or node.child_by_field_name("object") or node.child_by_field_name("scope")
            target = f"{_text(owner)}.{_text(method)}" if owner is not None else _text(method)
        else:                                                      # Kotlin and Swift
            target = _text(node.children[0]) if node.children else ""
        target = re.sub(r"->|::", ".", target).replace("$", "").removeprefix("this.").removeprefix("self.")
        return target if target and "\n" not in target and "(" not in target and len(target) < 100 else ""
