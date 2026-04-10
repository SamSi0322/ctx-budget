"""Query execution: natural language to relevant code lookup.

Combines ranking, budget management, and formatting to produce
an LLM-optimized context string for a given query.
"""

from dataclasses import dataclass

from ctx_budget.budget import BudgetManager
from ctx_budget.indexer import CodebaseIndex
from ctx_budget.ranker import SymbolRanker, RankedSymbol
from ctx_budget.tokenizer import count_tokens


@dataclass
class QueryResult:
    """Result of a codebase query."""
    context: str           # formatted output for LLM
    symbols_found: int
    files_referenced: int
    tokens_used: int
    budget_remaining: int


def _format_context(budget_result, budget: int) -> str:
    """Format budget result into LLM-optimized markdown.

    Parameters
    ----------
    budget_result : BudgetResult
        The fitted budget result.
    budget : int
        Total token budget.

    Returns
    -------
    str
        Formatted markdown context string.
    """
    tokens_used = budget_result.total_tokens
    lines = []
    lines.append(f"## Codebase Context ({tokens_used:,} / {budget:,} tokens)\n")

    # Group full-source symbols by file
    file_groups: dict[str, list[RankedSymbol]] = {}
    for rs in budget_result.symbols:
        if rs.symbol.name in budget_result.full_source:
            fname = rs.symbol.file
            if fname not in file_groups:
                file_groups[fname] = []
            file_groups[fname].append(rs)

    # Output full source symbols grouped by file
    for filepath, symbols in file_groups.items():
        # Get file description from first symbol's docstring or file path
        basename = filepath.rsplit("/", 1)[-1] if "/" in filepath else filepath
        desc = ""
        for rs in symbols:
            if rs.symbol.docstring:
                desc = rs.symbol.docstring.split("\n")[0]
                break
        header = f"### {basename}"
        if desc:
            header += f" -- {desc}"
        lines.append(header)

        for rs in symbols:
            source = rs.context.rstrip() if rs.context else rs.symbol.signature
            lines.append("```python")
            lines.append(source)
            lines.append("```")
        lines.append("")

    # Output signature-only symbols
    sig_symbols = [
        rs for rs in budget_result.symbols
        if rs.symbol.name in budget_result.signatures_only
    ]
    if sig_symbols:
        lines.append("### Also relevant (signatures only):")
        for rs in sig_symbols:
            fname = rs.symbol.file
            basename = fname.rsplit("/", 1)[-1] if "/" in fname else fname
            lines.append(f"- `{basename}:{rs.symbol.signature}`")
        lines.append("")

    return "\n".join(lines)


def query_codebase(
    index: CodebaseIndex,
    query: str,
    budget: int = 4000,
    top_k: int = 20,
) -> QueryResult:
    """Find relevant code for a natural language query within a token budget.

    Returns a formatted context string optimized for LLM consumption.

    Parameters
    ----------
    index : CodebaseIndex
        The codebase index to search.
    query : str
        Natural language query.
    budget : int
        Maximum token budget for the result.
    top_k : int
        Maximum number of symbols to consider.

    Returns
    -------
    QueryResult
        Formatted query result.
    """
    # Rank symbols by relevance
    ranker = SymbolRanker(index)
    ranked = ranker.search(query, top_k=top_k)

    if not ranked:
        context = f"## Codebase Context (0 / {budget:,} tokens)\n\nNo relevant symbols found for: {query}\n"
        return QueryResult(
            context=context,
            symbols_found=0,
            files_referenced=0,
            tokens_used=0,
            budget_remaining=budget,
        )

    # Fit within budget
    manager = BudgetManager(max_tokens=budget)
    result = manager.fit(ranked)

    # Format context
    context = _format_context(result, budget)
    context_tokens = count_tokens(context)

    return QueryResult(
        context=context,
        symbols_found=len(result.symbols),
        files_referenced=result.files_referenced,
        tokens_used=context_tokens,
        budget_remaining=budget - context_tokens,
    )
