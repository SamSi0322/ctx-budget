"""Output formatting for codebase reports.

Generates human-readable reports about the codebase index including
file sizes, symbol counts, and token distribution.
"""

from ctx_budget import __version__
from ctx_budget.indexer import CodebaseIndex


def format_report(index: CodebaseIndex) -> str:
    """Generate a codebase context report.

    Parameters
    ----------
    index : CodebaseIndex
        The codebase index.

    Returns
    -------
    str
        Formatted report string.
    """
    lines = []
    lines.append(f"ctx-budget v{__version__} -- Codebase Context Report")
    lines.append("=" * 50)
    lines.append(f"Root: {index.root}")
    lines.append(f"Files: {index.total_files}")

    # Count symbol types
    classes = [s for s in index.symbols if s.kind == "class"]
    functions = [s for s in index.symbols if s.kind in ("function", "method")]
    variables = [s for s in index.symbols if s.kind == "variable"]

    total_symbols = len(index.symbols)
    lines.append(
        f"Symbols: {total_symbols} "
        f"({len(classes)} classes, {len(functions)} functions, {len(variables)} variables)"
    )
    lines.append(f"Total tokens: {index.total_tokens:,}")
    lines.append(f"Indexed at: {index.indexed_at}")
    lines.append("")

    # Top largest files
    sorted_files = sorted(index.files, key=lambda f: f.tokens, reverse=True)
    top_n = min(10, len(sorted_files))
    if top_n > 0:
        lines.append(f"Top {top_n} largest files:")
        for i, fi in enumerate(sorted_files[:top_n], 1):
            sym_count = len(fi.symbols)
            lines.append(
                f"  {i:>2}. {fi.path:<30} {fi.tokens:>6,} tokens ({sym_count} symbols)"
            )
        lines.append("")

    # Token distribution by kind
    class_tokens = sum(s.tokens for s in classes)
    func_tokens = sum(s.tokens for s in functions)
    var_tokens = sum(s.tokens for s in variables)
    total_sym_tokens = class_tokens + func_tokens + var_tokens

    if total_sym_tokens > 0:
        lines.append("Token distribution:")
        lines.append(
            f"  Classes:   {class_tokens:>8,} tokens "
            f"({class_tokens * 100 // total_sym_tokens}%)"
        )
        lines.append(
            f"  Functions: {func_tokens:>8,} tokens "
            f"({func_tokens * 100 // total_sym_tokens}%)"
        )
        lines.append(
            f"  Variables: {var_tokens:>8,} tokens "
            f"({var_tokens * 100 // total_sym_tokens}%)"
        )

    return "\n".join(lines)


def format_map(index: CodebaseIndex) -> str:
    """Generate a high-level codebase map.

    Parameters
    ----------
    index : CodebaseIndex
        The codebase index.

    Returns
    -------
    str
        Formatted map string.
    """
    lines = []
    lines.append(f"Codebase Map: {index.root}")
    lines.append("=" * 50)
    lines.append("")

    for fi in sorted(index.files, key=lambda f: f.path):
        desc = fi.docstring.split("\n")[0] if fi.docstring else ""
        header = f"  {fi.path}"
        if desc:
            header += f"  -- {desc}"
        lines.append(header)

        for sym in fi.symbols:
            prefix = "    "
            if sym.kind == "class":
                lines.append(f"{prefix}[class] {sym.signature}")
            elif sym.kind == "method":
                lines.append(f"{prefix}  [method] {sym.signature}")
            elif sym.kind == "function":
                lines.append(f"{prefix}[func]  {sym.signature}")
            elif sym.kind == "variable":
                lines.append(f"{prefix}[var]   {sym.signature}")

        lines.append("")

    return "\n".join(lines)
