"""Index persistence via JSON.

Saves and loads CodebaseIndex to .ctx-budget/index.json for fast re-queries
without needing to re-parse the entire codebase.
"""

import json
import os
import time

from ctx_budget.indexer import CodebaseIndex

CACHE_DIR = ".ctx-budget"
CACHE_FILE = "index.json"


def _cache_path(root: str) -> str:
    """Get the cache file path for a given root directory."""
    return os.path.join(root, CACHE_DIR, CACHE_FILE)


def save_index(index: CodebaseIndex) -> str:
    """Save a CodebaseIndex to disk.

    Parameters
    ----------
    index : CodebaseIndex
        The index to save.

    Returns
    -------
    str
        Path to the saved cache file.
    """
    cache_dir = os.path.join(index.root, CACHE_DIR)
    os.makedirs(cache_dir, exist_ok=True)

    cache_file = _cache_path(index.root)
    data = index.to_dict()

    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return cache_file


def load_index(root: str) -> CodebaseIndex | None:
    """Load a CodebaseIndex from disk.

    Parameters
    ----------
    root : str
        Root directory of the codebase.

    Returns
    -------
    CodebaseIndex or None
        The loaded index, or None if no cache exists or it's invalid.
    """
    root = os.path.abspath(root)
    cache_file = _cache_path(root)

    if not os.path.isfile(cache_file):
        return None

    try:
        with open(cache_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        return CodebaseIndex.from_dict(data)
    except (json.JSONDecodeError, KeyError, TypeError, OSError):
        return None


def is_cache_fresh(root: str, max_age_seconds: int = 3600) -> bool:
    """Check if the cache is fresh (not too old).

    Parameters
    ----------
    root : str
        Root directory of the codebase.
    max_age_seconds : int
        Maximum age in seconds before cache is considered stale.

    Returns
    -------
    bool
        True if cache exists and is fresh.
    """
    root = os.path.abspath(root)
    cache_file = _cache_path(root)

    if not os.path.isfile(cache_file):
        return False

    try:
        mtime = os.path.getmtime(cache_file)
        age = time.time() - mtime
        return age < max_age_seconds
    except OSError:
        return False


def clear_cache(root: str) -> bool:
    """Remove the cache file.

    Parameters
    ----------
    root : str
        Root directory of the codebase.

    Returns
    -------
    bool
        True if cache was removed, False if it didn't exist.
    """
    root = os.path.abspath(root)
    cache_file = _cache_path(root)

    if os.path.isfile(cache_file):
        os.remove(cache_file)
        return True
    return False
