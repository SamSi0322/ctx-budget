"""Python AST extraction: classes, functions, methods, variables.

Uses stdlib ast module to parse Python files and extract structural
symbols with their signatures, docstrings, and line ranges.
"""

import ast
import os
from dataclasses import dataclass, field


@dataclass
class Symbol:
    """A code symbol extracted from a Python file."""
    name: str
    kind: str              # "class", "function", "method", "variable"
    file: str
    line_start: int
    line_end: int
    signature: str         # e.g., "def authenticate(username: str, password: str) -> bool"
    docstring: str
    parent: str | None     # class name for methods
    decorators: list[str] = field(default_factory=list)
    tokens: int = 0        # estimated token cost of full source

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "name": self.name,
            "kind": self.kind,
            "file": self.file,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "signature": self.signature,
            "docstring": self.docstring,
            "parent": self.parent,
            "decorators": self.decorators,
            "tokens": self.tokens,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Symbol":
        """Deserialize from dictionary."""
        return cls(
            name=data["name"],
            kind=data["kind"],
            file=data["file"],
            line_start=data["line_start"],
            line_end=data["line_end"],
            signature=data["signature"],
            docstring=data.get("docstring", ""),
            parent=data.get("parent"),
            decorators=data.get("decorators", []),
            tokens=data.get("tokens", 0),
        )


def _get_end_lineno(node: ast.AST) -> int:
    """Get the end line number for a node, with fallback."""
    if hasattr(node, "end_lineno") and node.end_lineno is not None:
        return node.end_lineno
    return getattr(node, "lineno", 0)


def _get_decorator_names(node) -> list[str]:
    """Extract decorator names from a function or class definition."""
    decorators = []
    for dec in getattr(node, "decorator_list", []):
        if isinstance(dec, ast.Name):
            decorators.append(dec.id)
        elif isinstance(dec, ast.Attribute):
            parts = []
            current = dec
            while isinstance(current, ast.Attribute):
                parts.append(current.attr)
                current = current.value
            if isinstance(current, ast.Name):
                parts.append(current.id)
            decorators.append(".".join(reversed(parts)))
        elif isinstance(dec, ast.Call):
            if isinstance(dec.func, ast.Name):
                decorators.append(dec.func.id)
            elif isinstance(dec.func, ast.Attribute):
                parts = []
                current = dec.func
                while isinstance(current, ast.Attribute):
                    parts.append(current.attr)
                    current = current.value
                if isinstance(current, ast.Name):
                    parts.append(current.id)
                decorators.append(".".join(reversed(parts)))
    return decorators


def _format_arg(arg: ast.arg) -> str:
    """Format a function argument with optional type annotation."""
    name = arg.arg
    if arg.annotation:
        ann = _annotation_to_str(arg.annotation)
        return f"{name}: {ann}"
    return name


def _annotation_to_str(node: ast.AST) -> str:
    """Convert an annotation AST node to string representation."""
    if isinstance(node, ast.Constant):
        return repr(node.value)
    elif isinstance(node, ast.Name):
        return node.id
    elif isinstance(node, ast.Attribute):
        parts = []
        current = node
        while isinstance(current, ast.Attribute):
            parts.append(current.attr)
            current = current.value
        if isinstance(current, ast.Name):
            parts.append(current.id)
        return ".".join(reversed(parts))
    elif isinstance(node, ast.Subscript):
        value = _annotation_to_str(node.value)
        slice_val = _annotation_to_str(node.slice)
        return f"{value}[{slice_val}]"
    elif isinstance(node, ast.Tuple):
        elts = ", ".join(_annotation_to_str(e) for e in node.elts)
        return elts
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        left = _annotation_to_str(node.left)
        right = _annotation_to_str(node.right)
        return f"{left} | {right}"
    elif isinstance(node, ast.List):
        elts = ", ".join(_annotation_to_str(e) for e in node.elts)
        return f"[{elts}]"
    return "..."


def _build_function_signature(node, is_method: bool = False) -> str:
    """Build a function signature string from an AST node."""
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    args = node.args

    parts = []

    # positional-only args
    for arg in args.posonlyargs:
        parts.append(_format_arg(arg))
    if args.posonlyargs:
        parts.append("/")

    # regular args
    num_defaults = len(args.defaults)
    num_args = len(args.args)
    non_default_count = num_args - num_defaults

    for i, arg in enumerate(args.args):
        # Skip 'self' / 'cls' for methods
        if is_method and i == 0 and arg.arg in ("self", "cls"):
            continue
        formatted = _format_arg(arg)
        if i >= non_default_count:
            default_idx = i - non_default_count
            default = args.defaults[default_idx]
            if isinstance(default, ast.Constant):
                formatted += f" = {repr(default.value)}"
            else:
                formatted += " = ..."
        parts.append(formatted)

    # *args
    if args.vararg:
        parts.append(f"*{_format_arg(args.vararg)}")
    elif args.kwonlyargs:
        parts.append("*")

    # keyword-only args
    for i, arg in enumerate(args.kwonlyargs):
        formatted = _format_arg(arg)
        if i < len(args.kw_defaults) and args.kw_defaults[i] is not None:
            default = args.kw_defaults[i]
            if isinstance(default, ast.Constant):
                formatted += f" = {repr(default.value)}"
            else:
                formatted += " = ..."
        parts.append(formatted)

    # **kwargs
    if args.kwarg:
        parts.append(f"**{_format_arg(args.kwarg)}")

    sig = f"{prefix} {node.name}({', '.join(parts)})"

    # Return annotation
    if node.returns:
        ret = _annotation_to_str(node.returns)
        sig += f" -> {ret}"

    return sig


def _build_class_signature(node: ast.ClassDef) -> str:
    """Build a class signature string from an AST node."""
    bases = []
    for base in node.bases:
        bases.append(_annotation_to_str(base))
    if bases:
        return f"class {node.name}({', '.join(bases)})"
    return f"class {node.name}"


def extract_symbols(filepath: str) -> list[Symbol]:
    """Parse a Python file and extract all classes, functions, and variables.

    Handles edge cases: syntax errors (skip file), encoding errors, empty files.

    Parameters
    ----------
    filepath : str
        Path to a Python file.

    Returns
    -------
    list[Symbol]
        Extracted symbols from the file.
    """
    from ctx_budget.tokenizer import count_tokens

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

    lines = source.splitlines()
    symbols = []
    norm_path = filepath.replace("\\", "/")

    def _get_source_tokens(start: int, end: int) -> int:
        """Estimate tokens for a line range."""
        chunk = "\n".join(lines[start - 1:end])
        return count_tokens(chunk)

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            sig = _build_function_signature(node)
            doc = ast.get_docstring(node) or ""
            end = _get_end_lineno(node)
            symbols.append(Symbol(
                name=node.name,
                kind="function",
                file=norm_path,
                line_start=node.lineno,
                line_end=end,
                signature=sig,
                docstring=doc,
                parent=None,
                decorators=_get_decorator_names(node),
                tokens=_get_source_tokens(node.lineno, end),
            ))

        elif isinstance(node, ast.ClassDef):
            sig = _build_class_signature(node)
            doc = ast.get_docstring(node) or ""
            end = _get_end_lineno(node)
            symbols.append(Symbol(
                name=node.name,
                kind="class",
                file=norm_path,
                line_start=node.lineno,
                line_end=end,
                signature=sig,
                docstring=doc,
                parent=None,
                decorators=_get_decorator_names(node),
                tokens=_get_source_tokens(node.lineno, end),
            ))

            # Extract methods
            for item in ast.iter_child_nodes(node):
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    msig = _build_function_signature(item, is_method=True)
                    mdoc = ast.get_docstring(item) or ""
                    mend = _get_end_lineno(item)
                    symbols.append(Symbol(
                        name=item.name,
                        kind="method",
                        file=norm_path,
                        line_start=item.lineno,
                        line_end=mend,
                        signature=msig,
                        docstring=mdoc,
                        parent=node.name,
                        decorators=_get_decorator_names(item),
                        tokens=_get_source_tokens(item.lineno, mend),
                    ))

        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            # Module-level variable assignments
            if isinstance(node, ast.AnnAssign) and node.target:
                if isinstance(node.target, ast.Name):
                    name = node.target.id
                    ann = _annotation_to_str(node.annotation) if node.annotation else ""
                    if node.value and isinstance(node.value, ast.Constant):
                        sig = f"{name}: {ann} = {repr(node.value.value)}" if ann else f"{name} = {repr(node.value.value)}"
                    else:
                        sig = f"{name}: {ann}" if ann else name
                    end = _get_end_lineno(node)
                    symbols.append(Symbol(
                        name=name,
                        kind="variable",
                        file=norm_path,
                        line_start=node.lineno,
                        line_end=end,
                        signature=sig,
                        docstring="",
                        parent=None,
                        decorators=[],
                        tokens=_get_source_tokens(node.lineno, end),
                    ))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        name = target.id
                        if node.value and isinstance(node.value, ast.Constant):
                            sig = f"{name} = {repr(node.value.value)}"
                        else:
                            sig = name
                        end = _get_end_lineno(node)
                        symbols.append(Symbol(
                            name=name,
                            kind="variable",
                            file=norm_path,
                            line_start=node.lineno,
                            line_end=end,
                            signature=sig,
                            docstring="",
                            parent=None,
                            decorators=[],
                            tokens=_get_source_tokens(node.lineno, end),
                        ))

    return symbols
