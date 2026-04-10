# ctx-budget

![version](https://img.shields.io/badge/version-0.1.0-blue)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-MIT-green)
![dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)

**Your AI agent wastes 87% of its tokens just finding code. This tool fixes that.**

ctx-budget is an AST-based codebase indexer that gives AI coding agents exactly the code they need -- nothing more, nothing less -- within a strict token budget.

---

## The Problem

AI coding agents are expensive and slow because they read too much code. A typical agent reads **25 files** to find the **3 functions** it actually needs. Claude Code power users report **$150-200/month** bills, mostly from context stuffing. Token costs are the **#1 complaint** in every AI coding tool community.

The root cause: agents lack a structural map of your codebase. They navigate by brute force -- reading file after file, hoping to stumble onto the right function.

## What ctx-budget Does

1. **AST-based indexing** -- Parses every `.py` file, extracting classes, functions, methods, variables, signatures, docstrings, and line ranges.
2. **BM25 search** -- Ranks symbols against natural language queries. No vector database, no embeddings, no API calls.
3. **Token budget management** -- Fits the most relevant code into a strict token limit. Top hits get full source; the rest get signatures only.
4. **LLM-optimized output** -- Returns clean markdown ready for direct injection into any LLM prompt.

---

## Quick Start

### Install

```bash
pip install ctx-budget
```

No dependencies required. Optionally install `tiktoken` for accurate token counts:

```bash
pip install ctx-budget[tiktoken]
```

### Two Commands

**1. Index your codebase:**

```bash
ctx-budget init ./my-project
```

```
Indexing /home/user/my-project ...
Indexed 42 files, 187 symbols
Total tokens: 28,350
Cache saved to: .ctx-budget/index.json
```

**2. Query for relevant code:**

```bash
ctx-budget query "How does authentication work?" --path ./my-project --budget 2000
```

### Example Output

```markdown
## Codebase Context (1,342 / 2,000 tokens)

### app.py -- Verify user credentials against the database.
```python
def authenticate(username: str, password: str) -> bool:
    """Verify user credentials against the database.

    Returns True if valid, False otherwise.
    """
    user = get_user_by_username(username)
    if not user:
        return False
    return verify_password(password, user.hashed_password)
```

```python
def login(username: str, password: str) -> str:
    """Log in a user and return an auth token.

    Returns a JWT token if credentials are valid.
    """
    if not authenticate(username, password):
        raise ValueError("Invalid credentials")
    token = generate_token(username, SECRET_KEY)
    return token
```

```python
def register(username: str, email: str, password: str) -> User:
    """Register a new user account.

    Validates the email, hashes the password, and creates a User record.
    """
    if not validate_email(email):
        raise ValueError("Invalid email address")
    hashed = hash_password(password)
    user = User(id=0, username=username, email=email, hashed_password=hashed)
    return user
```

### Also relevant (signatures only):
- `utils.py:def hash_password(password: str) -> str`
- `utils.py:def verify_password(password: str, hashed: str) -> bool`
- `utils.py:def generate_token(username: str, secret: str) -> str`
```

Three functions with full source. Three more as signatures. 1,342 tokens instead of the entire codebase. The agent gets exactly what it needs.

---

## CLI Reference

### `ctx-budget init [path]`

Index a codebase. Parses all Python files, extracts symbols, and saves a cached index.

| Argument | Default | Description |
|----------|---------|-------------|
| `path`   | `.`     | Directory to index |

### `ctx-budget query <query> [options]`

Search the index with a natural language query and return relevant code within a token budget.

| Option       | Default | Description |
|--------------|---------|-------------|
| `query`      | --      | Natural language query (required) |
| `--path`     | `.`     | Codebase root directory |
| `--budget`   | `4000`  | Maximum token budget for results |
| `-v`         | off     | Show query stats (symbols found, tokens used) |

### `ctx-budget map [path]`

Print a high-level structural map of the codebase: files, classes, functions, and variables.

### `ctx-budget report [path]`

Print a token usage report: largest files, symbol counts, and token distribution by type.

### `ctx-budget watch [path] [--interval N]`

Watch for file changes and automatically reindex. Default poll interval is 5 seconds.

---

## Python API

Use ctx-budget as a library for tighter integration:

```python
from ctx_budget.indexer import build_index
from ctx_budget.query import query_codebase
from ctx_budget.reporter import format_report, format_map
from ctx_budget.cache import save_index, load_index

# Build the index
index = build_index("./my-project")
print(f"Indexed {index.total_files} files, {len(index.symbols)} symbols")

# Save and reload from cache
save_index(index)
index = load_index("./my-project")

# Query for relevant code
result = query_codebase(index, "authentication", budget=2000)
print(result.context)          # formatted markdown for LLM
print(result.symbols_found)    # number of symbols matched
print(result.files_referenced) # number of files touched
print(result.tokens_used)      # tokens consumed
print(result.budget_remaining) # tokens left over

# Codebase overview
print(format_map(index))       # structural map
print(format_report(index))    # token usage report
```

### Key Classes

| Class | Module | Purpose |
|-------|--------|---------|
| `CodebaseIndex` | `ctx_budget.indexer` | Complete index: files, symbols, token counts |
| `Symbol` | `ctx_budget.symbols` | Single code symbol: name, kind, signature, docstring, line range |
| `QueryResult` | `ctx_budget.query` | Query output: context string, stats |
| `BudgetManager` | `ctx_budget.budget` | Fits ranked symbols into a token limit |
| `SymbolRanker` | `ctx_budget.ranker` | BM25-based symbol search engine |
| `BM25` | `ctx_budget.ranker` | Pure-Python BM25Okapi implementation |

---

## How It Works

```
Source Files ──> AST Parser ──> Symbols ──> BM25 Index
                                               │
                        Query: "auth logic"    │
                                  │            │
                                  ▼            ▼
                             Tokenize ──> BM25 Rank
                                              │
                                              ▼
                                      Ranked Symbols
                                              │
                                              ▼
                                       Budget Manager
                                      ┌───────┴───────┐
                                      │               │
                                 Full Source    Signature Only
                                 (top hits)    (remaining)
                                      │               │
                                      └───────┬───────┘
                                              │
                                              ▼
                                    Formatted Context
                                     (LLM-ready MD)
```

**Step by step:**

1. **Parse** -- `ast.parse()` walks every `.py` file and extracts classes, functions, methods, and module-level variables. Each symbol records its name, kind, signature, docstring, decorators, and exact line range.

2. **Tokenize** -- Symbol names, signatures, and docstrings are split into searchable terms. CamelCase and snake_case are handled automatically (`getUserName` becomes `get`, `user`, `name`).

3. **Rank** -- When you query, BM25Okapi scores every symbol against your natural language question. Symbols that share rare terms with your query rank highest.

4. **Budget** -- The `BudgetManager` walks the ranked list top-down. Each symbol either gets full source inclusion (if budget allows) or signature-only inclusion (cheap fallback). It stops when the budget is exhausted.

5. **Format** -- Results are grouped by file and rendered as markdown with fenced code blocks, ready to paste into any LLM prompt.

### What Gets Indexed

Functions, classes, methods, and module-level variables -- each with name, signature (including type annotations), docstring, decorators, parent class, and exact line range.

Directories like `__pycache__`, `.git`, `venv`, `node_modules`, `dist`, `build`, and anything starting with `.` are automatically excluded.

---

## License

MIT
