"""AST-based codebase indexer.

Walks a directory, parses Python files with the ast module, extracts
file-level and symbol-level information into a CodebaseIndex.
"""

import ast
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone

from ctx_budget.symbols import Symbol, extract_symbols
from ctx_budget.tokenizer import count_tokens


# Directories to always exclude from indexing
EXCLUDE_DIRS = {
    "__pycache__", ".git", "venv", ".venv", "node_modules",
    ".tox", ".mypy_cache", ".pytest_cache", "dist", "build",
    ".eggs", "*.egg-info", ".ctx-budget",
}

# File extensions to index
INCLUDE_EXTENSIONS = {".py"}


@dataclass
class FileInfo:
    """Information about an indexed Python file."""
    path: str
    lines: int
    tokens: int
    imports: list[str] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)
    docstring: str = ""

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "path": self.path,
            "lines": self.lines,
            "tokens": self.tokens,
            "imports": self.imports,
            "symbols": [s.to_dict() for s in self.symbols],
            "docstring": self.docstring,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FileInfo":
        """Deserialize from dictionary."""
        return cls(
            path=data["path"],
            lines=data["lines"],
            tokens=data["tokens"],
            imports=data.get("imports", []),
            symbols=[Symbol.from_dict(s) for s in data.get("symbols", [])],
            docstring=data.get("docstring", ""),
        )


@dataclass
class CodebaseIndex:
    """Complete index of a codebase."""
    root: str
    files: list[FileInfo] = field(default_factory=list)
    symbols: list[Symbol] = field(default_factory=list)
    total_tokens: int = 0
    total_files: int = 0
    indexed_at: str = ""

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "root": self.root,
            "files": [f.to_dict() for f in self.files],
            "symbols": [s.to_dict() for s in self.symbols],
            "total_tokens": self.total_tokens,
            "total_files": self.total_files,
            "indexed_at": self.indexed_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CodebaseIndex":
        """Deserialize from dictionary."""
        files = [FileInfo.from_dict(f) for f in data.get("files", [])]
        symbols = [Symbol.from_dict(s) for s in data.get("symbols", [])]
        return cls(
            root=data["root"],
            files=files,
            symbols=symbols,
            total_tokens=data.get("total_tokens", 0),
            total_files=data.get("total_files", 0),
            indexed_at=data.get("indexed_at", ""),
        )


def _should_exclude_dir(dirname: str) -> bool:
    """Check if a directory should be excluded from indexing."""
    if dirname in EXCLUDE_DIRS:
        return True
    if dirname.startswith(".") and dirname != ".":
        return True
    if dirname.endswith(".egg-info"):
        return True
    return False


def _extract_imports(filepath: str) -> list[str]:
    """Extract import statements from a Python file."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
    except (OSError, IOError):
        return []

    if not source.strip():
        return []

    try:
        tree = ast.parse(source, filename=filepath)
    except SyntaxError:
        return []

    imports = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            for alias in node.names:
                if module:
                    imports.append(f"{module}.{alias.name}")
                else:
                    imports.append(alias.name)
    return imports


def _get_module_docstring(filepath: str) -> str:
    """Extract the module-level docstring from a Python file."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
    except (OSError, IOError):
        return ""

    if not source.strip():
        return ""

    try:
        tree = ast.parse(source, filename=filepath)
    except SyntaxError:
        return ""

    return ast.get_docstring(tree) or ""


def _collect_python_files(root: str, exclude_patterns: set | None = None) -> list[str]:
    """Collect all Python files under root, respecting exclusions."""
    if exclude_patterns is None:
        exclude_patterns = set()

    all_excludes = EXCLUDE_DIRS | exclude_patterns
    python_files = []

    for dirpath, dirnames, filenames in os.walk(root):
        # Filter out excluded directories (in-place to prevent os.walk descent)
        dirnames[:] = [
            d for d in dirnames
            if not _should_exclude_dir(d) and d not in all_excludes
        ]

        for filename in filenames:
            if filename.endswith(".py") and not filename.endswith(".pyc"):
                filepath = os.path.join(dirpath, filename)
                python_files.append(filepath)

    return sorted(python_files)


def build_index(root: str, exclude_patterns: set | None = None) -> CodebaseIndex:
    """Build a complete codebase index from a directory.

    Parameters
    ----------
    root : str
        Root directory to index.
    exclude_patterns : set, optional
        Additional directory names to exclude.

    Returns
    -------
    CodebaseIndex
        The complete index.
    """
    root = os.path.abspath(root)
    python_files = _collect_python_files(root, exclude_patterns)

    files = []
    all_symbols = []
    total_tokens = 0

    for filepath in python_files:
        # Normalize path separators
        norm_path = filepath.replace("\\", "/")
        rel_path = os.path.relpath(filepath, root).replace("\\", "/")

        # Read file for line count and token estimation
        try:
            with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                source = f.read()
        except (OSError, IOError):
            continue

        line_count = len(source.splitlines())
        file_tokens = count_tokens(source)

        # Extract symbols
        symbols = extract_symbols(filepath)

        # Extract imports and docstring
        imports = _extract_imports(filepath)
        docstring = _get_module_docstring(filepath)

        file_info = FileInfo(
            path=rel_path,
            lines=line_count,
            tokens=file_tokens,
            imports=imports,
            symbols=symbols,
            docstring=docstring,
        )
        files.append(file_info)
        all_symbols.extend(symbols)
        total_tokens += file_tokens

    index = CodebaseIndex(
        root=root,
        files=files,
        symbols=all_symbols,
        total_tokens=total_tokens,
        total_files=len(files),
        indexed_at=datetime.now(timezone.utc).isoformat(),
    )

    return index
