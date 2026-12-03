"""Client Follow Up — access gate: WHO may see the private board.

The Client Follow Up feature is **strictly private**: currently only the
admin user *Adnan Ahmed*.  Usernames are matched tolerantly for case and the
common ``ahmed`` / ``ahmad`` spelling — ``ADNAN AHMED``, ``adnan ahmed`` and
``Adnan Ahmad`` all match; nobody else ever does.

The list is derived from the users that already exist in Settings (no
separate configuration screen).  To grant another person later, extend
``FOLLOWUP_SURNAMES`` (or add a full-name entry to ``FOLLOWUP_EXTRA_NAMES``)
here — one line, no other code changes.

Fail-closed: unauthenticated, missing or malformed usernames never match.
"""
from __future__ import annotations

import re

# Accepted spellings: first token "adnan" + one of these surnames.
FOLLOWUP_FIRST_NAMES = frozenset({"adnan"})
FOLLOWUP_SURNAMES = frozenset({"ahmed", "ahmad"})

# Exact full names (already normalised) granted access later, if ever needed.
FOLLOWUP_EXTRA_NAMES = frozenset()

_SEP_RE = re.compile(r"[._\-/]+")
_SPACE_RE = re.compile(r"\s+")


def normalize_username(value) -> str:
    """Lowercase, swap punctuation for spaces, collapse whitespace."""
    text = _SEP_RE.sub(" ", str(value or ""))
    return _SPACE_RE.sub(" ", text).strip().lower()


def is_followup_user(user) -> bool:
    """True ONLY for the allowlisted Client Follow Up user (Adnan Ahmed)."""
    try:
        if user is None or not getattr(user, "is_authenticated", False):
            return False
    except Exception:
        return False
    name = normalize_username(getattr(user, "username", ""))
    if not name:
        return False
    if name in FOLLOWUP_EXTRA_NAMES:
        return True
    parts = name.split()
    if len(parts) < 2:
        return False
    return parts[0] in FOLLOWUP_FIRST_NAMES and parts[-1] in FOLLOWUP_SURNAMES
