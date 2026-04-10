"""BM25 ranking of code symbols by query relevance.

Pure Python BM25Okapi implementation for ranking symbols against
natural language queries. No external dependencies.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass

from ctx_budget.indexer import CodebaseIndex
from ctx_budget.symbols import Symbol


def tokenize(text: str) -> list[str]:
    """Simple whitespace + punctuation tokenizer for BM25.

    Lowercases, splits on non-alphanumeric, splits camelCase and
    snake_case, removes short tokens.
    """
    if not text:
        return []
    # Split camelCase: insertSpace before uppercase letters
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    text = text.lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    return [t for t in tokens if len(t) > 1]


class BM25:
    """BM25Okapi ranking algorithm.

    Parameters
    ----------
    corpus : list of list of str
        Pre-tokenized documents. Each document is a list of terms.
    k1 : float
        Term frequency saturation parameter. Default 1.5.
    b : float
        Document length normalization parameter. Default 0.75.
    """

    def __init__(self, corpus: list, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_len = [len(doc) for doc in corpus]
        self.avgdl = sum(self.doc_len) / self.corpus_size if self.corpus_size else 1.0

        # Build document frequency index
        self.doc_freqs: dict = {}  # term -> number of docs containing it
        self.tf: list = []  # per-doc term frequencies

        for doc in corpus:
            tf = Counter(doc)
            self.tf.append(tf)
            for term in set(doc):
                self.doc_freqs[term] = self.doc_freqs.get(term, 0) + 1

        # Precompute IDF for each term
        self.idf: dict = {}
        for term, df in self.doc_freqs.items():
            self.idf[term] = math.log(
                (self.corpus_size - df + 0.5) / (df + 0.5) + 1
            )

    def get_scores(self, query: list) -> list[float]:
        """Score all documents against the query."""
        scores = [0.0] * self.corpus_size
        for q_term in query:
            if q_term not in self.idf:
                continue
            idf = self.idf[q_term]
            for i in range(self.corpus_size):
                tf = self.tf[i].get(q_term, 0)
                if tf == 0:
                    continue
                dl = self.doc_len[i]
                numerator = tf * (self.k1 + 1)
                denominator = tf + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
                scores[i] += idf * numerator / denominator
        return scores

    def get_top_n(self, query: list, n: int = 5) -> list[tuple[int, float]]:
        """Return indices of the top-n scoring documents."""
        scores = self.get_scores(query)
        indexed = [(i, s) for i, s in enumerate(scores)]
        indexed.sort(key=lambda x: x[1], reverse=True)
        return [(i, s) for i, s in indexed[:n] if s > 0]


@dataclass
class RankedSymbol:
    """A symbol with its search relevance score."""
    symbol: Symbol
    score: float
    context: str = ""  # surrounding code snippet

    def to_dict(self) -> dict:
        """Serialize to dictionary."""
        return {
            "symbol": self.symbol.to_dict(),
            "score": self.score,
            "context": self.context,
        }


class SymbolRanker:
    """BM25-based symbol search engine.

    Builds a searchable index from symbol names, docstrings, and signatures.

    Parameters
    ----------
    index : CodebaseIndex
        The codebase index to search over.
    """

    def __init__(self, index: CodebaseIndex):
        self.index = index
        self.symbols = list(index.symbols)
        self._source_cache: dict[str, list[str]] = {}

        # Build BM25 corpus from symbol metadata
        corpus = []
        for sym in self.symbols:
            doc_text = " ".join([
                sym.name,
                sym.signature,
                sym.docstring,
                sym.file,
                sym.kind,
                sym.parent or "",
                " ".join(sym.decorators),
            ])
            corpus.append(tokenize(doc_text))

        self.bm25 = BM25(corpus) if corpus else None

    def search(self, query: str, top_k: int = 10) -> list[RankedSymbol]:
        """Return top-K symbols most relevant to the query.

        Parameters
        ----------
        query : str
            Natural language search query.
        top_k : int
            Maximum number of results to return.

        Returns
        -------
        list[RankedSymbol]
            Ranked symbols with scores, ordered by relevance.
        """
        if not self.bm25 or not query:
            return []

        query_tokens = tokenize(query)
        if not query_tokens:
            return []

        results = self.bm25.get_top_n(query_tokens, n=top_k)

        ranked = []
        for idx, score in results:
            sym = self.symbols[idx]
            context = self._get_context(sym)
            ranked.append(RankedSymbol(
                symbol=sym,
                score=score,
                context=context,
            ))

        return ranked

    def _get_context(self, sym: Symbol) -> str:
        """Get the source code context for a symbol."""
        filepath = self._resolve_filepath(sym.file)
        if not filepath:
            return ""

        if filepath not in self._source_cache:
            try:
                with open(filepath, "r", encoding="utf-8", errors="replace") as f:
                    self._source_cache[filepath] = f.readlines()
            except (OSError, IOError):
                return ""

        lines = self._source_cache[filepath]
        start = max(0, sym.line_start - 1)
        end = min(len(lines), sym.line_end)
        return "".join(lines[start:end])

    def _resolve_filepath(self, file_path: str) -> str | None:
        """Resolve a relative file path to an absolute path."""
        root = self.index.root
        candidates = [
            os.path.join(root, file_path),
            file_path,
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                return candidate
        return None


# Need os for file operations
import os
