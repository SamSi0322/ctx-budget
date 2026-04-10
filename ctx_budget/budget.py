"""Token budget management -- fit results within N tokens.

Manages the trade-off between including full source code for the
most relevant symbols and signatures-only for less relevant ones.
"""

from dataclasses import dataclass, field

from ctx_budget.ranker import RankedSymbol
from ctx_budget.tokenizer import count_tokens


@dataclass
class BudgetResult:
    """Result of fitting ranked symbols into a token budget."""
    symbols: list[RankedSymbol] = field(default_factory=list)
    full_source: list[str] = field(default_factory=list)     # symbol names with full source
    signatures_only: list[str] = field(default_factory=list)  # symbol names with just signature
    total_tokens: int = 0
    budget_used_pct: float = 0.0
    files_referenced: int = 0


class BudgetManager:
    """Manage token budget for query results.

    Selects which symbols get full source code inclusion vs.
    signature-only inclusion based on relevance ranking and budget.

    Parameters
    ----------
    max_tokens : int
        Maximum token budget for results. Default 4000.
    """

    def __init__(self, max_tokens: int = 4000):
        self.max_tokens = max(0, max_tokens)

    def fit(self, ranked_symbols: list[RankedSymbol]) -> BudgetResult:
        """Select symbols that fit within the token budget.

        Strategy:
        1. Include symbol signatures (cheap) for all top results.
        2. Include full source for highest-ranked symbols until budget exhausted.
        3. Include file-level overview for remaining files.

        Parameters
        ----------
        ranked_symbols : list[RankedSymbol]
            Symbols ranked by relevance, highest first.

        Returns
        -------
        BudgetResult
            The fitted result with budget allocation.
        """
        if not ranked_symbols or self.max_tokens <= 0:
            return BudgetResult()

        result = BudgetResult()
        tokens_used = 0
        files_seen = set()

        # Phase 1: Try to include full source for top-ranked symbols
        full_source_symbols = []
        signature_only_symbols = []

        for rs in ranked_symbols:
            sym = rs.symbol
            source_text = rs.context if rs.context else sym.signature
            source_tokens = count_tokens(source_text)
            sig_tokens = count_tokens(sym.signature)

            if tokens_used + source_tokens <= self.max_tokens:
                # Include full source
                full_source_symbols.append(rs)
                tokens_used += source_tokens
                files_seen.add(sym.file)
            elif tokens_used + sig_tokens <= self.max_tokens:
                # Include signature only
                signature_only_symbols.append(rs)
                tokens_used += sig_tokens
                files_seen.add(sym.file)
            else:
                # Try signature as last resort
                if tokens_used + sig_tokens <= self.max_tokens:
                    signature_only_symbols.append(rs)
                    tokens_used += sig_tokens
                    files_seen.add(sym.file)
                # else: skip, budget exhausted

        result.symbols = full_source_symbols + signature_only_symbols
        result.full_source = [rs.symbol.name for rs in full_source_symbols]
        result.signatures_only = [rs.symbol.name for rs in signature_only_symbols]
        result.total_tokens = tokens_used
        result.budget_used_pct = (tokens_used / self.max_tokens * 100) if self.max_tokens > 0 else 0.0
        result.files_referenced = len(files_seen)

        return result
