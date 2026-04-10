"""Tests for ctx-budget package.

120+ tests covering all modules: symbols, indexer, graph, ranker,
budget, query, cache, CLI, tokenizer, and reporter.
"""

import json
import os
import tempfile
import textwrap
import time

import pytest

from ctx_budget.symbols import Symbol, extract_symbols
from ctx_budget.indexer import (
    FileInfo, CodebaseIndex, build_index,
    _should_exclude_dir, _extract_imports, _get_module_docstring,
)
from ctx_budget.graph import DependencyGraph, build_dependency_graph
from ctx_budget.ranker import (
    SymbolRanker, RankedSymbol, BM25, tokenize,
)
from ctx_budget.budget import BudgetManager, BudgetResult
from ctx_budget.query import query_codebase, QueryResult
from ctx_budget.cache import save_index, load_index, is_cache_fresh, clear_cache
from ctx_budget.tokenizer import count_tokens, using_tiktoken, reset as reset_tokenizer
from ctx_budget.reporter import format_report, format_map
from ctx_budget.cli import main as cli_main


# ============================================================
# Helpers
# ============================================================

def _make_temp_project(files: dict[str, str]) -> str:
    """Create a temporary project directory with the given files.

    Parameters
    ----------
    files : dict
        Mapping of relative path to file content.

    Returns
    -------
    str
        Path to the temporary directory.
    """
    tmpdir = tempfile.mkdtemp(prefix="ctx_budget_test_")
    for rel_path, content in files.items():
        full_path = os.path.join(tmpdir, rel_path.replace("/", os.sep))
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(content))
    return tmpdir


SIMPLE_FUNC = '''\
def greet(name: str) -> str:
    """Say hello to someone."""
    return f"Hello, {name}!"
'''

SIMPLE_CLASS = '''\
class Animal:
    """A base animal class."""

    def __init__(self, name: str):
        self.name = name

    def speak(self) -> str:
        """Make the animal speak."""
        return "..."
'''

SIMPLE_MODULE = '''\
"""A utility module."""

import os
import sys
from pathlib import Path

MAX_SIZE: int = 100
DEBUG = True

def helper(x: int) -> int:
    """Double a number."""
    return x * 2

class Config:
    """Application config."""
    def __init__(self, path: str):
        self.path = path

    def load(self) -> dict:
        """Load config from file."""
        return {}
'''

ASYNC_FUNC = '''\
import asyncio

async def fetch_data(url: str, timeout: int = 30) -> dict:
    """Fetch data from a URL asynchronously."""
    return {}
'''

DECORATED_FUNC = '''\
def my_decorator(func):
    return func

@my_decorator
def decorated_function(x: int) -> int:
    """A decorated function."""
    return x + 1

@staticmethod
def static_helper() -> None:
    """A static helper."""
    pass
'''

MULTI_FILE_A = '''\
"""Module A."""
from module_b import helper_b

def func_a() -> str:
    """Function in module A."""
    return helper_b()
'''

MULTI_FILE_B = '''\
"""Module B."""
from module_c import CONSTANT

def helper_b() -> str:
    """Helper function in B."""
    return str(CONSTANT)
'''

MULTI_FILE_C = '''\
"""Module C."""
CONSTANT = 42

def func_c() -> int:
    """Function in module C."""
    return CONSTANT
'''

AUTH_MODULE = '''\
"""Authentication module."""

SECRET_KEY = "my-secret"

def authenticate(username: str, password: str) -> bool:
    """Verify user credentials."""
    return username == "admin" and password == "secret"

def hash_password(password: str) -> str:
    """Hash a password."""
    return password[::-1]

def verify_token(token: str) -> bool:
    """Verify an auth token."""
    return len(token) > 10

class AuthManager:
    """Manages authentication state."""

    def __init__(self, secret: str):
        self.secret = secret

    def login(self, user: str, pwd: str) -> str:
        """Log in and return token."""
        if authenticate(user, pwd):
            return "token_" + user
        return ""

    def logout(self, token: str) -> bool:
        """Invalidate a token."""
        return True
'''


# ============================================================
# Symbol extraction tests (20+)
# ============================================================

class TestExtractSymbols:
    """Tests for symbols.extract_symbols."""

    def test_extract_function(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        assert len(symbols) == 1
        assert symbols[0].name == "greet"
        assert symbols[0].kind == "function"

    def test_extract_function_signature(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        assert "def greet(name: str) -> str" in symbols[0].signature

    def test_extract_function_docstring(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        assert symbols[0].docstring == "Say hello to someone."

    def test_extract_function_lines(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        assert symbols[0].line_start == 1
        assert symbols[0].line_end >= 3

    def test_extract_class(self, tmp_path):
        p = tmp_path / "cls.py"
        p.write_text(SIMPLE_CLASS)
        symbols = extract_symbols(str(p))
        class_syms = [s for s in symbols if s.kind == "class"]
        assert len(class_syms) == 1
        assert class_syms[0].name == "Animal"

    def test_extract_class_docstring(self, tmp_path):
        p = tmp_path / "cls.py"
        p.write_text(SIMPLE_CLASS)
        symbols = extract_symbols(str(p))
        class_sym = [s for s in symbols if s.kind == "class"][0]
        assert class_sym.docstring == "A base animal class."

    def test_extract_methods(self, tmp_path):
        p = tmp_path / "cls.py"
        p.write_text(SIMPLE_CLASS)
        symbols = extract_symbols(str(p))
        methods = [s for s in symbols if s.kind == "method"]
        assert len(methods) == 2
        names = {m.name for m in methods}
        assert "__init__" in names
        assert "speak" in names

    def test_method_parent(self, tmp_path):
        p = tmp_path / "cls.py"
        p.write_text(SIMPLE_CLASS)
        symbols = extract_symbols(str(p))
        methods = [s for s in symbols if s.kind == "method"]
        for m in methods:
            assert m.parent == "Animal"

    def test_extract_variable(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text(SIMPLE_MODULE)
        symbols = extract_symbols(str(p))
        vars_ = [s for s in symbols if s.kind == "variable"]
        names = {v.name for v in vars_}
        assert "MAX_SIZE" in names
        assert "DEBUG" in names

    def test_variable_signature(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text(SIMPLE_MODULE)
        symbols = extract_symbols(str(p))
        max_size = [s for s in symbols if s.name == "MAX_SIZE"][0]
        assert "MAX_SIZE" in max_size.signature
        assert "100" in max_size.signature

    def test_extract_annotated_variable(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text(SIMPLE_MODULE)
        symbols = extract_symbols(str(p))
        max_size = [s for s in symbols if s.name == "MAX_SIZE"][0]
        assert "int" in max_size.signature

    def test_extract_async_function(self, tmp_path):
        p = tmp_path / "async_.py"
        p.write_text(ASYNC_FUNC)
        symbols = extract_symbols(str(p))
        funcs = [s for s in symbols if s.kind == "function"]
        assert len(funcs) == 1
        assert funcs[0].name == "fetch_data"
        assert "async def" in funcs[0].signature

    def test_extract_decorated_function(self, tmp_path):
        p = tmp_path / "dec.py"
        p.write_text(DECORATED_FUNC)
        symbols = extract_symbols(str(p))
        dec_func = [s for s in symbols if s.name == "decorated_function"][0]
        assert "my_decorator" in dec_func.decorators

    def test_extract_decorators_list(self, tmp_path):
        p = tmp_path / "dec.py"
        p.write_text(DECORATED_FUNC)
        symbols = extract_symbols(str(p))
        dec_func = [s for s in symbols if s.name == "decorated_function"][0]
        assert isinstance(dec_func.decorators, list)

    def test_empty_file(self, tmp_path):
        p = tmp_path / "empty.py"
        p.write_text("")
        symbols = extract_symbols(str(p))
        assert symbols == []

    def test_syntax_error_file(self, tmp_path):
        p = tmp_path / "bad.py"
        p.write_text("def broken(\n")
        symbols = extract_symbols(str(p))
        assert symbols == []

    def test_nonexistent_file(self):
        symbols = extract_symbols("/nonexistent/file.py")
        assert symbols == []

    def test_type_annotations_preserved(self, tmp_path):
        p = tmp_path / "typed.py"
        p.write_text("def process(items: list[str], count: int = 0) -> dict[str, int]:\n    pass\n")
        symbols = extract_symbols(str(p))
        assert len(symbols) == 1
        assert "list[str]" in symbols[0].signature
        assert "dict[str, int]" in symbols[0].signature

    def test_symbol_tokens_positive(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        assert symbols[0].tokens > 0

    def test_symbol_to_dict_roundtrip(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        symbols = extract_symbols(str(p))
        d = symbols[0].to_dict()
        restored = Symbol.from_dict(d)
        assert restored.name == symbols[0].name
        assert restored.kind == symbols[0].kind
        assert restored.signature == symbols[0].signature

    def test_class_with_bases(self, tmp_path):
        p = tmp_path / "inh.py"
        p.write_text("class Dog(Animal):\n    def bark(self) -> str:\n        return 'woof'\n")
        symbols = extract_symbols(str(p))
        cls = [s for s in symbols if s.kind == "class"][0]
        assert "Animal" in cls.signature

    def test_multiple_symbols_in_file(self, tmp_path):
        p = tmp_path / "multi.py"
        p.write_text(AUTH_MODULE)
        symbols = extract_symbols(str(p))
        assert len(symbols) >= 6  # SECRET_KEY, authenticate, hash_password, verify_token, AuthManager + methods


# ============================================================
# FileInfo tests (10+)
# ============================================================

class TestFileInfo:
    """Tests for indexer.FileInfo."""

    def test_fileinfo_creation(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50)
        assert fi.path == "test.py"
        assert fi.lines == 10
        assert fi.tokens == 50

    def test_fileinfo_imports(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50, imports=["os", "sys"])
        assert "os" in fi.imports
        assert "sys" in fi.imports

    def test_fileinfo_symbols(self, tmp_path):
        p = tmp_path / "func.py"
        p.write_text(SIMPLE_FUNC)
        syms = extract_symbols(str(p))
        fi = FileInfo(path="func.py", lines=3, tokens=20, symbols=syms)
        assert len(fi.symbols) == 1

    def test_fileinfo_docstring(self):
        fi = FileInfo(path="test.py", lines=5, tokens=20, docstring="A test module.")
        assert fi.docstring == "A test module."

    def test_fileinfo_to_dict(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50, imports=["os"])
        d = fi.to_dict()
        assert d["path"] == "test.py"
        assert d["lines"] == 10
        assert d["imports"] == ["os"]

    def test_fileinfo_from_dict(self):
        d = {"path": "test.py", "lines": 10, "tokens": 50, "imports": ["os"], "symbols": [], "docstring": ""}
        fi = FileInfo.from_dict(d)
        assert fi.path == "test.py"
        assert fi.lines == 10

    def test_fileinfo_roundtrip(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50, imports=["os", "sys"], docstring="Hello")
        d = fi.to_dict()
        restored = FileInfo.from_dict(d)
        assert restored.path == fi.path
        assert restored.imports == fi.imports
        assert restored.docstring == fi.docstring

    def test_fileinfo_default_imports(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50)
        assert fi.imports == []

    def test_fileinfo_default_symbols(self):
        fi = FileInfo(path="test.py", lines=10, tokens=50)
        assert fi.symbols == []

    def test_imports_extraction(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text(SIMPLE_MODULE)
        imports = _extract_imports(str(p))
        assert "os" in imports
        assert "sys" in imports

    def test_imports_from_import(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text("from os.path import join, exists\n")
        imports = _extract_imports(str(p))
        assert "os.path.join" in imports
        assert "os.path.exists" in imports

    def test_module_docstring(self, tmp_path):
        p = tmp_path / "mod.py"
        p.write_text(SIMPLE_MODULE)
        doc = _get_module_docstring(str(p))
        assert doc == "A utility module."


# ============================================================
# CodebaseIndex tests (10+)
# ============================================================

class TestCodebaseIndex:
    """Tests for indexer.CodebaseIndex and build_index."""

    def test_build_index_from_directory(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        assert index.total_files >= 1
        assert len(index.symbols) >= 1

    def test_build_index_only_py_files(self):
        tmpdir = _make_temp_project({
            "code.py": SIMPLE_FUNC,
            "data.txt": "some data",
            "config.json": "{}",
        })
        index = build_index(tmpdir)
        assert index.total_files == 1
        paths = [fi.path for fi in index.files]
        assert any("code.py" in p for p in paths)

    def test_build_index_excludes_pycache(self):
        tmpdir = _make_temp_project({
            "main.py": SIMPLE_FUNC,
            "__pycache__/cached.py": "x = 1\n",
        })
        index = build_index(tmpdir)
        paths = [fi.path for fi in index.files]
        assert not any("__pycache__" in p for p in paths)

    def test_build_index_excludes_venv(self):
        tmpdir = _make_temp_project({
            "main.py": SIMPLE_FUNC,
            "venv/lib.py": "y = 2\n",
        })
        index = build_index(tmpdir)
        paths = [fi.path for fi in index.files]
        assert not any("venv" in p for p in paths)

    def test_build_index_total_tokens(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        assert index.total_tokens > 0

    def test_build_index_total_files(self):
        tmpdir = _make_temp_project({
            "a.py": SIMPLE_FUNC,
            "b.py": SIMPLE_CLASS,
        })
        index = build_index(tmpdir)
        assert index.total_files == 2

    def test_build_index_indexed_at(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        assert index.indexed_at != ""
        assert "T" in index.indexed_at  # ISO format

    def test_build_index_custom_excludes(self):
        tmpdir = _make_temp_project({
            "main.py": SIMPLE_FUNC,
            "generated/auto.py": "z = 3\n",
        })
        index = build_index(tmpdir, exclude_patterns={"generated"})
        paths = [fi.path for fi in index.files]
        assert not any("generated" in p for p in paths)

    def test_index_to_dict_roundtrip(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        d = index.to_dict()
        restored = CodebaseIndex.from_dict(d)
        assert restored.total_files == index.total_files
        assert len(restored.symbols) == len(index.symbols)
        assert restored.root == index.root

    def test_should_exclude_dir(self):
        assert _should_exclude_dir("__pycache__")
        assert _should_exclude_dir(".git")
        assert _should_exclude_dir("venv")
        assert _should_exclude_dir(".venv")
        assert _should_exclude_dir("node_modules")
        assert not _should_exclude_dir("src")
        assert not _should_exclude_dir("lib")

    def test_build_index_multi_file(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        assert index.total_files == 3
        all_names = {s.name for s in index.symbols}
        assert "func_a" in all_names
        assert "helper_b" in all_names
        assert "CONSTANT" in all_names


# ============================================================
# DependencyGraph tests (10+)
# ============================================================

class TestDependencyGraph:
    """Tests for graph.DependencyGraph."""

    def test_empty_graph(self):
        g = DependencyGraph()
        assert g.dependencies("any.py") == []
        assert g.dependents("any.py") == []

    def test_edges_building(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        assert len(graph.edges) > 0

    def test_dependencies(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        deps_a = graph.dependencies("module_a.py")
        assert "module_b.py" in deps_a

    def test_dependents(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        deps_b = graph.dependents("module_b.py")
        assert "module_a.py" in deps_b

    def test_related_depth_1(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        related = graph.related("module_b.py", depth=1)
        assert "module_a.py" in related or "module_c.py" in related

    def test_related_depth_2(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        related = graph.related("module_a.py", depth=2)
        # At depth 2 from A: B is at depth 1, C is at depth 2
        assert len(related) >= 1

    def test_related_excludes_self(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        related = graph.related("module_a.py", depth=1)
        assert "module_a.py" not in related

    def test_cycle_handling(self):
        tmpdir = _make_temp_project({
            "cycle_a.py": "from cycle_b import fb\ndef fa(): pass\n",
            "cycle_b.py": "from cycle_a import fa\ndef fb(): pass\n",
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        # Should not crash
        related = graph.related("cycle_a.py", depth=5)
        assert isinstance(related, set)

    def test_graph_to_dict(self):
        g = DependencyGraph(edges={"a.py": ["b.py"]})
        g._build_reverse()
        d = g.to_dict()
        assert "edges" in d
        assert "a.py" in d["edges"]

    def test_graph_from_dict(self):
        d = {"edges": {"a.py": ["b.py", "c.py"]}}
        g = DependencyGraph.from_dict(d)
        assert g.dependencies("a.py") == ["b.py", "c.py"]
        assert "a.py" in g.dependents("b.py")

    def test_no_self_edges(self):
        tmpdir = _make_temp_project({
            "self_import.py": "from self_import import something\ndef something(): pass\n",
        })
        index = build_index(tmpdir)
        graph = build_dependency_graph(index)
        deps = graph.dependencies("self_import.py")
        assert "self_import.py" not in deps


# ============================================================
# SymbolRanker / BM25 tests (15+)
# ============================================================

class TestBM25:
    """Tests for the BM25 algorithm."""

    def test_bm25_basic(self):
        corpus = [
            ["hello", "world"],
            ["foo", "bar"],
            ["hello", "foo"],
        ]
        bm25 = BM25(corpus)
        scores = bm25.get_scores(["hello"])
        assert scores[0] > 0
        assert scores[1] == 0
        assert scores[2] > 0

    def test_bm25_top_n(self):
        corpus = [
            ["cat", "dog"],
            ["fish", "bird"],
            ["cat", "bird", "cat"],
        ]
        bm25 = BM25(corpus)
        results = bm25.get_top_n(["cat"], n=2)
        assert len(results) == 2
        assert results[0][1] >= results[1][1]  # sorted by score

    def test_bm25_empty_corpus(self):
        bm25 = BM25([])
        scores = bm25.get_scores(["test"])
        assert scores == []

    def test_bm25_no_match(self):
        corpus = [["hello"], ["world"]]
        bm25 = BM25(corpus)
        results = bm25.get_top_n(["nonexistent"], n=5)
        assert results == []


class TestTokenize:
    """Tests for the BM25 tokenizer."""

    def test_tokenize_basic(self):
        tokens = tokenize("hello world")
        assert "hello" in tokens
        assert "world" in tokens

    def test_tokenize_camelcase(self):
        tokens = tokenize("getUserName")
        assert "get" in tokens
        assert "user" in tokens
        assert "name" in tokens

    def test_tokenize_empty(self):
        assert tokenize("") == []
        assert tokenize(None) == []

    def test_tokenize_removes_short(self):
        tokens = tokenize("a b cd ef")
        assert "a" not in tokens
        assert "b" not in tokens
        assert "cd" in tokens


class TestSymbolRanker:
    """Tests for ranker.SymbolRanker."""

    def _make_index_with_auth(self):
        tmpdir = _make_temp_project({"auth.py": AUTH_MODULE})
        return build_index(tmpdir)

    def test_ranker_search(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("authenticate user")
        assert len(results) > 0

    def test_ranker_top_k(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("authenticate", top_k=3)
        assert len(results) <= 3

    def test_ranker_scores_ordered(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("authenticate password")
        if len(results) >= 2:
            assert results[0].score >= results[1].score

    def test_ranker_empty_query(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("")
        assert results == []

    def test_ranker_no_results(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("zzzznonexistentxyzzy")
        assert results == []

    def test_ranker_result_has_symbol(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("authenticate")
        if results:
            assert isinstance(results[0].symbol, Symbol)
            assert isinstance(results[0].score, float)

    def test_ranker_returns_ranked_symbol(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("password")
        for r in results:
            assert isinstance(r, RankedSymbol)

    def test_ranker_context_populated(self):
        index = self._make_index_with_auth()
        ranker = SymbolRanker(index)
        results = ranker.search("authenticate")
        # Context may be empty if file is gone; just check it doesn't crash
        for r in results:
            assert isinstance(r.context, str)

    def test_ranker_empty_index(self):
        index = CodebaseIndex(root="/tmp/empty", files=[], symbols=[])
        ranker = SymbolRanker(index)
        results = ranker.search("anything")
        assert results == []


# ============================================================
# BudgetManager tests (15+)
# ============================================================

class TestBudgetManager:
    """Tests for budget.BudgetManager."""

    def _make_ranked_symbols(self, count: int = 5) -> list[RankedSymbol]:
        """Create dummy ranked symbols for testing."""
        symbols = []
        for i in range(count):
            sym = Symbol(
                name=f"func_{i}",
                kind="function",
                file=f"file_{i}.py",
                line_start=1,
                line_end=5,
                signature=f"def func_{i}(x: int) -> int",
                docstring=f"Function number {i}.",
                parent=None,
                decorators=[],
                tokens=50,
            )
            context = f"def func_{i}(x: int) -> int:\n    '''Function number {i}.'''\n    return x + {i}\n"
            symbols.append(RankedSymbol(
                symbol=sym,
                score=1.0 - i * 0.1,
                context=context,
            ))
        return symbols

    def test_fit_within_budget(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        assert len(result.symbols) == 3
        assert result.total_tokens > 0
        assert result.total_tokens <= 10000

    def test_fit_over_budget_truncation(self):
        mgr = BudgetManager(max_tokens=50)
        ranked = self._make_ranked_symbols(10)
        result = mgr.fit(ranked)
        assert result.total_tokens <= 50
        assert len(result.symbols) < 10

    def test_fit_budget_used_pct(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        assert 0 <= result.budget_used_pct <= 100

    def test_fit_full_source_list(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        assert len(result.full_source) > 0

    def test_fit_signatures_only_fallback(self):
        # Very tight budget: only signatures should fit
        mgr = BudgetManager(max_tokens=100)
        ranked = self._make_ranked_symbols(5)
        result = mgr.fit(ranked)
        # Either some full source or some signatures
        assert len(result.full_source) + len(result.signatures_only) > 0

    def test_fit_zero_budget(self):
        mgr = BudgetManager(max_tokens=0)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        assert len(result.symbols) == 0
        assert result.total_tokens == 0

    def test_fit_huge_budget(self):
        mgr = BudgetManager(max_tokens=1000000)
        ranked = self._make_ranked_symbols(5)
        result = mgr.fit(ranked)
        assert len(result.full_source) == 5
        assert len(result.signatures_only) == 0

    def test_fit_empty_input(self):
        mgr = BudgetManager(max_tokens=4000)
        result = mgr.fit([])
        assert len(result.symbols) == 0
        assert result.total_tokens == 0

    def test_fit_files_referenced(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(5)
        result = mgr.fit(ranked)
        assert result.files_referenced > 0

    def test_fit_preserves_order(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        # Full source symbols should come before signature-only
        full_idx = [i for i, rs in enumerate(result.symbols) if rs.symbol.name in result.full_source]
        sig_idx = [i for i, rs in enumerate(result.symbols) if rs.symbol.name in result.signatures_only]
        if full_idx and sig_idx:
            assert max(full_idx) < min(sig_idx)

    def test_budget_result_defaults(self):
        result = BudgetResult()
        assert result.symbols == []
        assert result.full_source == []
        assert result.signatures_only == []
        assert result.total_tokens == 0
        assert result.budget_used_pct == 0.0
        assert result.files_referenced == 0

    def test_fit_negative_budget(self):
        mgr = BudgetManager(max_tokens=-100)
        ranked = self._make_ranked_symbols(3)
        result = mgr.fit(ranked)
        assert len(result.symbols) == 0

    def test_fit_single_symbol(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(1)
        result = mgr.fit(ranked)
        assert len(result.symbols) == 1
        assert result.full_source == ["func_0"]

    def test_fit_multiple_files(self):
        mgr = BudgetManager(max_tokens=10000)
        ranked = self._make_ranked_symbols(5)
        result = mgr.fit(ranked)
        # Each symbol is from a different file
        assert result.files_referenced == len(result.symbols)

    def test_fit_budget_pct_zero_when_empty(self):
        mgr = BudgetManager(max_tokens=4000)
        result = mgr.fit([])
        assert result.budget_used_pct == 0.0


# ============================================================
# Query tests (10+)
# ============================================================

class TestQuery:
    """Tests for query.query_codebase."""

    def _make_auth_index(self):
        tmpdir = _make_temp_project({"auth.py": AUTH_MODULE})
        return build_index(tmpdir)

    def test_query_returns_result(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate")
        assert isinstance(result, QueryResult)

    def test_query_context_is_string(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate")
        assert isinstance(result.context, str)

    def test_query_context_has_markdown(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate")
        assert "##" in result.context

    def test_query_budget_respected(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate", budget=500)
        assert result.tokens_used <= 500 + 100  # small tolerance for formatting overhead

    def test_query_symbols_found(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate password")
        assert result.symbols_found > 0

    def test_query_files_referenced(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate")
        assert result.files_referenced >= 1

    def test_query_budget_remaining(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate", budget=4000)
        assert result.budget_remaining >= 0

    def test_query_no_results(self):
        index = self._make_auth_index()
        result = query_codebase(index, "zzzznonexistentxyzzy")
        assert result.symbols_found == 0
        assert "No relevant symbols" in result.context

    def test_query_formatted_output(self):
        index = self._make_auth_index()
        result = query_codebase(index, "password hash")
        assert "Codebase Context" in result.context

    def test_query_with_small_budget(self):
        index = self._make_auth_index()
        result = query_codebase(index, "authenticate", budget=100)
        assert isinstance(result.context, str)

    def test_query_multifile(self):
        tmpdir = _make_temp_project({
            "module_a.py": MULTI_FILE_A,
            "module_b.py": MULTI_FILE_B,
            "module_c.py": MULTI_FILE_C,
        })
        index = build_index(tmpdir)
        result = query_codebase(index, "helper function", budget=4000)
        assert result.symbols_found > 0


# ============================================================
# Cache tests (8+)
# ============================================================

class TestCache:
    """Tests for cache.save_index and load_index."""

    def test_save_and_load(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        save_index(index)
        loaded = load_index(tmpdir)
        assert loaded is not None
        assert loaded.total_files == index.total_files
        assert len(loaded.symbols) == len(index.symbols)

    def test_load_nonexistent(self, tmp_path):
        loaded = load_index(str(tmp_path))
        assert loaded is None

    def test_save_creates_directory(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        cache_path = save_index(index)
        assert os.path.isfile(cache_path)

    def test_cache_is_json(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        cache_path = save_index(index)
        with open(cache_path, "r") as f:
            data = json.load(f)
        assert "root" in data
        assert "files" in data

    def test_invalid_cache_returns_none(self, tmp_path):
        cache_dir = tmp_path / ".ctx-budget"
        cache_dir.mkdir()
        cache_file = cache_dir / "index.json"
        cache_file.write_text("not valid json!!!")
        loaded = load_index(str(tmp_path))
        assert loaded is None

    def test_cache_freshness(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        save_index(index)
        assert is_cache_fresh(tmpdir, max_age_seconds=3600)

    def test_cache_freshness_no_cache(self, tmp_path):
        assert not is_cache_fresh(str(tmp_path))

    def test_clear_cache(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        index = build_index(tmpdir)
        save_index(index)
        assert clear_cache(tmpdir) is True
        assert load_index(tmpdir) is None

    def test_clear_cache_nonexistent(self, tmp_path):
        assert clear_cache(str(tmp_path)) is False


# ============================================================
# CLI tests (10+)
# ============================================================

class TestCLI:
    """Tests for cli.main."""

    def test_help(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            cli_main(["--help"])
        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert "ctx-budget" in captured.out

    def test_version(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            cli_main(["--version"])
        assert exc_info.value.code == 0
        captured = capsys.readouterr()
        assert "0.1.0" in captured.out

    def test_no_command(self, capsys):
        ret = cli_main([])
        assert ret == 1

    def test_init_command(self, capsys):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        ret = cli_main(["init", tmpdir])
        assert ret == 0
        captured = capsys.readouterr()
        assert "Indexed" in captured.out

    def test_query_command(self, capsys):
        tmpdir = _make_temp_project({"auth.py": AUTH_MODULE})
        index = build_index(tmpdir)
        save_index(index)
        ret = cli_main(["query", "authenticate", "--path", tmpdir])
        assert ret == 0
        captured = capsys.readouterr()
        assert "Codebase Context" in captured.out

    def test_query_with_budget(self, capsys):
        tmpdir = _make_temp_project({"auth.py": AUTH_MODULE})
        index = build_index(tmpdir)
        save_index(index)
        ret = cli_main(["query", "password", "--path", tmpdir, "--budget", "500"])
        assert ret == 0

    def test_map_command(self, capsys):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        save_index(index)
        ret = cli_main(["map", tmpdir])
        assert ret == 0
        captured = capsys.readouterr()
        assert "Codebase Map" in captured.out

    def test_report_command(self, capsys):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        save_index(index)
        ret = cli_main(["report", tmpdir])
        assert ret == 0
        captured = capsys.readouterr()
        assert "ctx-budget" in captured.out

    def test_init_nonexistent_dir(self, capsys):
        ret = cli_main(["init", "/nonexistent/path/xyz"])
        assert ret == 1

    def test_query_auto_builds_index(self, capsys):
        tmpdir = _make_temp_project({"main.py": SIMPLE_FUNC})
        ret = cli_main(["query", "greet", "--path", tmpdir])
        assert ret == 0

    def test_query_verbose(self, capsys):
        tmpdir = _make_temp_project({"auth.py": AUTH_MODULE})
        ret = cli_main(["query", "authenticate", "--path", tmpdir, "-v"])
        assert ret == 0
        captured = capsys.readouterr()
        assert "Query Stats" in captured.err


# ============================================================
# Tokenizer tests (5+)
# ============================================================

class TestTokenizer:
    """Tests for tokenizer module."""

    def test_count_tokens_basic(self):
        result = count_tokens("hello world")
        assert result > 0

    def test_count_tokens_empty(self):
        assert count_tokens("") == 0

    def test_count_tokens_long_text(self):
        text = "word " * 1000
        result = count_tokens(text)
        assert result > 100

    def test_using_tiktoken_returns_bool(self):
        result = using_tiktoken()
        assert isinstance(result, bool)

    def test_count_tokens_deterministic(self):
        text = "def hello(): pass"
        a = count_tokens(text)
        b = count_tokens(text)
        assert a == b

    def test_count_tokens_proportional(self):
        short = count_tokens("short")
        long_ = count_tokens("a much longer piece of text with many words")
        assert long_ > short


# ============================================================
# Reporter tests (5+)
# ============================================================

class TestReporter:
    """Tests for reporter module."""

    def test_format_report_header(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        report = format_report(index)
        assert "ctx-budget" in report
        assert "v0.1.0" in report

    def test_format_report_file_count(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        report = format_report(index)
        assert "Files:" in report

    def test_format_report_symbol_count(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        report = format_report(index)
        assert "Symbols:" in report

    def test_format_report_token_distribution(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        report = format_report(index)
        assert "Token distribution" in report

    def test_format_map(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        result = format_map(index)
        assert "Codebase Map" in result

    def test_format_map_shows_symbols(self):
        tmpdir = _make_temp_project({"main.py": SIMPLE_MODULE})
        index = build_index(tmpdir)
        result = format_map(index)
        assert "helper" in result or "Config" in result

    def test_format_report_largest_files(self):
        tmpdir = _make_temp_project({
            "a.py": SIMPLE_MODULE,
            "b.py": SIMPLE_CLASS,
        })
        index = build_index(tmpdir)
        report = format_report(index)
        assert "largest files" in report.lower()

    def test_format_report_empty_index(self):
        index = CodebaseIndex(root="/tmp/empty")
        report = format_report(index)
        assert "Files: 0" in report
