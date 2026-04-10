"""Programmatic usage example for ctx-budget.

Shows how to use ctx-budget as a library to index a codebase,
query it, and work with the results.
"""

import os
import sys

# Add parent directory to path for development
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ctx_budget.indexer import build_index
from ctx_budget.query import query_codebase
from ctx_budget.reporter import format_report, format_map
from ctx_budget.graph import build_dependency_graph
from ctx_budget.cache import save_index, load_index


def main():
    # Path to our sample project
    sample_dir = os.path.join(os.path.dirname(__file__), "sample_project")

    # 1. Build the index
    print("=== Building Index ===")
    index = build_index(sample_dir)
    print(f"Indexed {index.total_files} files, {len(index.symbols)} symbols")
    print(f"Total tokens: {index.total_tokens:,}")
    print()

    # 2. Show the codebase map
    print("=== Codebase Map ===")
    print(format_map(index))
    print()

    # 3. Query for authentication-related code
    print("=== Query: 'authentication' ===")
    result = query_codebase(index, "authentication", budget=2000)
    print(result.context)
    print(f"Symbols found: {result.symbols_found}")
    print(f"Files referenced: {result.files_referenced}")
    print(f"Tokens used: {result.tokens_used}")
    print()

    # 4. Build dependency graph
    print("=== Dependency Graph ===")
    graph = build_dependency_graph(index)
    for filepath, deps in graph.edges.items():
        print(f"  {filepath} imports: {', '.join(deps)}")
    print()

    # 5. Show the full report
    print("=== Report ===")
    print(format_report(index))


if __name__ == "__main__":
    main()
