"""Parse every Python file of a scan into ParsedModule records."""

import logging
from pathlib import PurePosixPath

from agentbridge.analysis.ast_parser import ASTParser, ParsedModule, module_name_for
from agentbridge.ingestion.file_scanner import ScanResult

logger = logging.getLogger(__name__)


def parse_codebase(scan: ScanResult, parser: ASTParser | None = None) -> list[ParsedModule]:
    parser = parser or ASTParser()
    package_dirs = {
        str(PurePosixPath(f.rel_path).parent) for f in scan.python_files if f.rel_path.endswith("__init__.py")
    }
    parsed: list[ParsedModule] = []
    for f in scan.python_files:
        module, is_pkg = module_name_for(f.rel_path, package_dirs)
        try:
            parsed.append(parser.parse_file(f.path, f.rel_path, module, is_pkg))
        except OSError:
            logger.exception("Could not read %s", f.rel_path)
    return parsed
