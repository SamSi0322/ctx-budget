"""Token counting with tiktoken (optional) and char-based fallback.

Thread-safe lazy initialization. If tiktoken is installed, uses cl100k_base
encoding for accurate counts. Otherwise falls back to ~4 chars/token estimate.
"""

import json
import threading

_encoder = None
_USE_TIKTOKEN = False
_init_lock = threading.Lock()
_initialized = False


def _init():
    """Lazy-initialize the tokenizer. Thread-safe."""
    global _encoder, _USE_TIKTOKEN, _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        try:
            import tiktoken
            _encoder = tiktoken.get_encoding("cl100k_base")
            _USE_TIKTOKEN = True
        except ImportError:
            _USE_TIKTOKEN = False
        _initialized = True


def count_tokens(text: str) -> int:
    """Count tokens in text.

    Uses tiktoken if available, otherwise estimates at ~4 chars/token.
    """
    if not _initialized:
        _init()
    if not text:
        return 0
    text = str(text)
    if _USE_TIKTOKEN:
        return len(_encoder.encode(text))
    # Fallback: roughly 4 chars per token for English text
    return max(1, len(text) // 4)


def count_json_tokens(obj) -> int:
    """Count tokens in the JSON representation of an object."""
    return count_tokens(json.dumps(obj))


def using_tiktoken() -> bool:
    """Return whether tiktoken is being used for counting."""
    if not _initialized:
        _init()
    return _USE_TIKTOKEN


def reset():
    """Reset tokenizer state. Primarily for testing."""
    global _encoder, _USE_TIKTOKEN, _initialized
    with _init_lock:
        _encoder = None
        _USE_TIKTOKEN = False
        _initialized = False
