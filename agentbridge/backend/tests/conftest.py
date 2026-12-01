from pathlib import Path

import pytest

from agentbridge.analysis.ast_parser import ParsedModule
from agentbridge.analysis.codebase import parse_codebase
from agentbridge.analysis.complexity import ComplexityCalculator
from agentbridge.ingestion.file_scanner import FileScanner

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def sample_root() -> Path:
    return FIXTURES / "sample_app"


@pytest.fixture
def sample_modules(sample_root: Path) -> dict[str, ParsedModule]:
    parsed = parse_codebase(FileScanner(sample_root).scan())
    calc = ComplexityCalculator()
    for p in parsed:
        calc.annotate(p)
    return {p.info.file: p for p in parsed}
