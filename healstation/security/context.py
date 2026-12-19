"""Per-request context: the request id, and the patient text the request carries.

The patient-text registry backs log redaction (PRIV-04): anything a request or
job registers here is removed from every log record created while it is being
handled.

Two things are kept per registered text:
- overlapping **three-word windows**, so any quoted run of three or more
  consecutive words is found wherever it appears, including a part of the
  original text quoted in an exception message;
- the **exact short phrases** (one or two words, at least eight characters),
  which are too short for a window.

Limit: a single word, or two words shorter than eight characters, taken out of
a longer text is not recognised. The identifying patterns in ``logs.py`` and
the rule that code never logs request content are the other layers.
"""

from __future__ import annotations

import contextvars
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

_request_id: contextvars.ContextVar[str] = contextvars.ContextVar("hs_request_id", default="-")

# Shorter fragments would redact ordinary log words.
MIN_FRAGMENT_CHARS = 8
WINDOW = 3
_CLAUSE_SPLIT = re.compile(r"[\n\r.,;:!?।|]+")
# A word is anything between whitespace and sentence punctuation. Hyphens, matras and
# apostrophes stay inside it, so Devanagari words are not broken up.
_TOKEN = re.compile(r"[^\s.,;:!?।|()\[\]{}\"\u201c\u201d]+")
MAX_REGISTERED_TOKENS = 20_000


def tokenize(text: str) -> list[tuple[str, int, int]]:
    """(lower-cased word, start, end) for each word in ``text``."""
    return [(m.group(0).casefold(), m.start(), m.end()) for m in _TOKEN.finditer(text)]


@dataclass(frozen=True)
class Sensitive:
    phrases: tuple[str, ...] = ()
    windows: frozenset[tuple[str, ...]] = frozenset()


_EMPTY = Sensitive()
_sensitive: contextvars.ContextVar[Sensitive] = contextvars.ContextVar("hs_sensitive", default=_EMPTY)


def current_request_id() -> str:
    return _request_id.get()


def set_request_id(value: str) -> contextvars.Token:
    return _request_id.set(value)


def reset_request_id(token: contextvars.Token) -> None:
    _request_id.reset(token)


def _register(value: str) -> tuple[list[str], set[tuple[str, ...]]]:
    words = [token for token, _, _ in tokenize(value)][:MAX_REGISTERED_TOKENS]
    windows = {tuple(words[i : i + WINDOW]) for i in range(len(words) - WINDOW + 1)}
    phrases = []
    for clause in _CLAUSE_SPLIT.split(" ".join(str(value).split()).lower()):
        clause = clause.strip()
        if len(clause) >= MIN_FRAGMENT_CHARS and len(clause.split()) < WINDOW:
            phrases.append(clause)
    return phrases, windows


def mark_sensitive(*values: str | None) -> None:
    """Register patient-supplied strings for the rest of this request or job."""
    current = _sensitive.get()
    phrases, windows = list(current.phrases), set(current.windows)
    for value in values:
        if value:
            new_phrases, new_windows = _register(str(value))
            phrases += new_phrases
            windows |= new_windows
    if len(phrases) != len(current.phrases) or len(windows) != len(current.windows):
        _sensitive.set(Sensitive(tuple(dict.fromkeys(phrases)), frozenset(windows)))


def begin_sensitive_scope() -> contextvars.Token:
    return _sensitive.set(Sensitive())


def end_sensitive_scope(token: contextvars.Token) -> None:
    _sensitive.reset(token)


def sensitive_now() -> Sensitive:
    return _sensitive.get()


def sensitive_fragments() -> tuple[str, ...]:
    return _sensitive.get().phrases


@contextmanager
def sensitive_scope(values: Iterable[str | None] = ()) -> Iterator[None]:
    """A fresh registry for a job running outside any request."""
    token = _sensitive.set(Sensitive())
    try:
        mark_sensitive(*values)
        yield
    finally:
        _sensitive.reset(token)
