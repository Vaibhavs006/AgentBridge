"""Typed records produced by the static-analysis layer."""

from pydantic import BaseModel, Field


class ImportInfo(BaseModel):
    module: str                    # absolute dotted module (relative imports resolved when possible)
    names: list[str] = Field(default_factory=list)
    aliases: dict[str, str] = Field(default_factory=dict)   # local name -> fully qualified target
    level: int = 0
    lineno: int
    in_function: bool = False

    @property
    def top_level(self) -> str:
        return self.module.split(".")[0] if self.module else ""


class FunctionInfo(BaseModel):
    id: str                        # "<rel_path>::<qualname>" - unique within a report
    name: str
    qualname: str
    module: str
    file: str
    language: str = "python"
    lineno: int                    # first line incl. decorators
    def_lineno: int                # line of the "def" keyword
    end_lineno: int
    signature: str
    is_async: bool = False
    class_name: str | None = None
    decorators: list[str] = Field(default_factory=list)
    has_docstring: bool = False
    calls: list[str] = Field(default_factory=list)          # dotted call targets, e.g. "requests.get"
    referenced_names: list[str] = Field(default_factory=list)  # root names loaded in the body
    loc: int = 0
    complexity: int | None = None
    complexity_rank: str | None = None


class ClassInfo(BaseModel):
    name: str
    qualname: str
    module: str
    file: str
    lineno: int
    end_lineno: int
    bases: list[str] = Field(default_factory=list)
    methods: list[str] = Field(default_factory=list)


class ModuleInfo(BaseModel):
    module: str
    file: str
    language: str = "python"
    is_package: bool = False
    loc: int = 0
    chars: int = 0
    functions: list[FunctionInfo] = Field(default_factory=list)
    classes: list[ClassInfo] = Field(default_factory=list)
    imports: list[ImportInfo] = Field(default_factory=list)
    parse_error: str | None = None
