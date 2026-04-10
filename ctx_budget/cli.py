"""CLI interface for ctx-budget.

Commands: init, query, map, report, watch.
"""

import argparse
import os
import sys
import time

from ctx_budget import __version__
from ctx_budget.indexer import build_index
from ctx_budget.cache import save_index, load_index, is_cache_fresh
from ctx_budget.query import query_codebase
from ctx_budget.reporter import format_report, format_map


def cmd_init(args):
    """Index a codebase (builds structural map)."""
    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print(f"Error: '{root}' is not a directory.", file=sys.stderr)
        return 1

    print(f"Indexing {root} ...")
    index = build_index(root)
    cache_path = save_index(index)

    print(f"Indexed {index.total_files} files, {len(index.symbols)} symbols")
    print(f"Total tokens: {index.total_tokens:,}")
    print(f"Cache saved to: {cache_path}")
    return 0


def cmd_query(args):
    """Query: find relevant code for a natural language question."""
    root = os.path.abspath(args.path)

    # Try loading from cache first
    index = load_index(root)
    if index is None:
        print("No index found. Building index...", file=sys.stderr)
        index = build_index(root)
        save_index(index)

    result = query_codebase(index, args.query, budget=args.budget)
    print(result.context)

    if args.verbose:
        print(f"\n--- Query Stats ---", file=sys.stderr)
        print(f"Symbols found: {result.symbols_found}", file=sys.stderr)
        print(f"Files referenced: {result.files_referenced}", file=sys.stderr)
        print(f"Tokens used: {result.tokens_used}", file=sys.stderr)
        print(f"Budget remaining: {result.budget_remaining}", file=sys.stderr)

    return 0


def cmd_map(args):
    """Show codebase overview (high-level map)."""
    root = os.path.abspath(args.path)

    index = load_index(root)
    if index is None:
        print("No index found. Building index...", file=sys.stderr)
        index = build_index(root)
        save_index(index)

    print(format_map(index))
    return 0


def cmd_report(args):
    """Show token usage report."""
    root = os.path.abspath(args.path)

    index = load_index(root)
    if index is None:
        print("No index found. Building index...", file=sys.stderr)
        index = build_index(root)
        save_index(index)

    print(format_report(index))
    return 0


def cmd_watch(args):
    """Watch mode: auto-reindex on file changes."""
    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print(f"Error: '{root}' is not a directory.", file=sys.stderr)
        return 1

    interval = args.interval
    print(f"Watching {root} for changes (every {interval}s). Press Ctrl+C to stop.")

    # Initial index
    index = build_index(root)
    save_index(index)
    last_mtime = _get_latest_mtime(root)
    print(f"Initial index: {index.total_files} files, {len(index.symbols)} symbols")

    try:
        while True:
            time.sleep(interval)
            current_mtime = _get_latest_mtime(root)
            if current_mtime > last_mtime:
                print("Changes detected, reindexing...")
                index = build_index(root)
                save_index(index)
                last_mtime = current_mtime
                print(f"Reindexed: {index.total_files} files, {len(index.symbols)} symbols")
    except KeyboardInterrupt:
        print("\nStopped watching.")
    return 0


def _get_latest_mtime(root: str) -> float:
    """Get the most recent modification time of any .py file under root."""
    latest = 0.0
    for dirpath, dirnames, filenames in os.walk(root):
        # Skip hidden and common excluded dirs
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".") and d not in (
                "__pycache__", "venv", ".venv", "node_modules"
            )
        ]
        for filename in filenames:
            if filename.endswith(".py"):
                try:
                    mtime = os.path.getmtime(os.path.join(dirpath, filename))
                    latest = max(latest, mtime)
                except OSError:
                    pass
    return latest


def main(argv=None):
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="ctx-budget",
        description="AST-based codebase indexer for AI coding agents.",
    )
    parser.add_argument(
        "--version", action="version",
        version=f"ctx-budget {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # init
    p_init = subparsers.add_parser("init", help="Index a codebase")
    p_init.add_argument("path", nargs="?", default=".", help="Directory to index")
    p_init.set_defaults(func=cmd_init)

    # query
    p_query = subparsers.add_parser("query", help="Query codebase for relevant code")
    p_query.add_argument("query", help="Natural language query")
    p_query.add_argument("--path", default=".", help="Codebase root directory")
    p_query.add_argument("--budget", type=int, default=4000, help="Token budget (default: 4000)")
    p_query.add_argument("-v", "--verbose", action="store_true", help="Show query stats")
    p_query.set_defaults(func=cmd_query)

    # map
    p_map = subparsers.add_parser("map", help="Show codebase overview")
    p_map.add_argument("path", nargs="?", default=".", help="Codebase root directory")
    p_map.set_defaults(func=cmd_map)

    # report
    p_report = subparsers.add_parser("report", help="Show token usage report")
    p_report.add_argument("path", nargs="?", default=".", help="Codebase root directory")
    p_report.set_defaults(func=cmd_report)

    # watch
    p_watch = subparsers.add_parser("watch", help="Watch for changes and auto-reindex")
    p_watch.add_argument("path", nargs="?", default=".", help="Directory to watch")
    p_watch.add_argument("--interval", type=int, default=5, help="Poll interval in seconds")
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 1

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
