"""Parse every supported source file of a scan into ParsedModule records."""

import logging
import re
from pathlib import PurePosixPath

from agentbridge.analysis.ast_parser import ASTParser, ParsedModule, module_name_for
from agentbridge.analysis.generic_parser import GENERIC_LANGUAGES, GenericParser
from agentbridge.analysis.treesitter_parser import SUPPORTED_LANGUAGES, TreeSitterParser
from agentbridge.ingestion.file_scanner import ScanResult

logger = logging.getLogger(__name__)

# Third-party code copied into a repository is not the project's own logic.
_VENDORED = re.compile(
    r"(^|/)(vendor|vendors|third_party|bower_components)/|(^|/)(jquery|bootstrap|d3|moment|lodash|angular)[\w.-]*\.js$|\.min\.js$|\.d\.ts$"
)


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
    parsers = dict.fromkeys(SUPPORTED_LANGUAGES, TreeSitterParser()) | dict.fromkeys(GENERIC_LANGUAGES, GenericParser())
    for f in scan.files:
        if f.language not in parsers or _VENDORED.search(f.rel_path):
            continue
        try:
            parsed.append(parsers[f.language].parse_file(f.path, f.rel_path, f.language))
        except (OSError, RecursionError):   # e.g. generated bundles with extreme nesting
            logger.exception("Could not parse %s", f.rel_path)
    return parsed
