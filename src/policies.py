"""Policy registry + stale-memory detection for Support Memory.

Why this exists: a validated fix is only as good as the policy it was
validated against. Policies change — when they do, a fix that cites the
old version must not be silently reused. It has to be flagged, drafted
around, and re-validated by a human against the new version.

The registry is the single source of truth for "current" policy
versions. ``check_stale`` (in features.py) compares each validated
fix's source policy + version, parsed from its ``source`` field
(e.g. "ticket T-001 + returns policy v3.2"), against this registry.

Nothing here touches Meko or the network; it is pure data + parsing,
so the Resolver can call ``filter_stale`` on every resolve path.
"""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    """One policy, as it stands today."""

    name: str                    # canonical name, as it appears in sources
    current_version: str         # e.g. "3.3"
    changed_on: str | None = None  # date the current version took effect
    # What changed in the current version vs the previous one, in plain
    # language — this is what a stale fix's re-validation has to cover.
    changes: str = ""
    # Previous version, for the "supersedes" line in reports.
    previous_version: str | None = None


# Current policy versions, verified 2026-12-05.
POLICY_REGISTRY: dict[str, Policy] = {
    "returns policy": Policy(
        name="returns policy",
        current_version="3.3",
        previous_version="3.2",
        changed_on="2026-12-01",
        changes=(
            "Returns policy v3.3 (2026-12-01) supersedes v3.2: damaged-item "
            "refunds now require a photo of the damage BEFORE the refund is "
            "issued, and the 10% off the next order offer was removed."
        ),
    ),
    "exchange policy": Policy(
        name="exchange policy",
        current_version="2.1",
        previous_version=None,
        changed_on=None,
        changes="",
    ),
    "payments faq": Policy(
        name="payments FAQ",
        current_version="1.4",
        previous_version=None,
        changed_on=None,
        changes="",
    ),
    "promo terms": Policy(
        name="promo terms",
        current_version="2.0",
        previous_version=None,
        changed_on=None,
        changes=(
            "Promo terms v2.0: WELCOME10 needs a $50 minimum spend and "
            "excludes sale items."
        ),
    ),
    # Carrier SLA is cited by T-002 but carries no version number, so it
    # can never go stale by version — it is listed here so the parser
    # knows it is a known, current, unversioned source.
    "carrier sla": Policy(
        name="carrier SLA",
        current_version="",
        previous_version=None,
        changed_on=None,
        changes="",
    ),
}

# Aliases the parser accepts, normalised to the registry key.
_POLICY_ALIASES = {
    "returns policy": "returns policy",
    "return policy": "returns policy",
    "exchange policy": "exchange policy",
    "payments faq": "payments faq",
    "payment faq": "payments faq",
    "promo terms": "promo terms",
    "promo code terms": "promo terms",
    "carrier sla": "carrier sla",
}

_VERSION_RE = re.compile(r"v(\d+(?:\.\d+)*)", re.IGNORECASE)
# Matches "returns policy v3.2", "exchange policy v2.1", "payments FAQ"
# (no version), "carrier SLA" (no version).
_POLICY_RE = re.compile(
    r"(returns policy|return policy|exchange policy|payments? faq|"
    r"promo(?: code)? terms|carrier sla)\s*(v\d+(?:\.\d+)*)?",
    re.IGNORECASE,
)


def _version_tuple(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split(".") if p.isdigit())


def parse_policy_source(source: str) -> tuple[str | None, str | None]:
    """Parse a fix's ``source`` field into (registry key, version).

    Returns (None, None) when the source cites no known policy, and
    (key, None) when it cites a policy without a version number
    (e.g. "payments FAQ", "carrier SLA") — an unversioned source can
    never be out of date.
    """
    if not source:
        return None, None
    m = _POLICY_RE.search(source)
    if not m:
        return None, None
    key = _POLICY_ALIASES[m.group(1).lower()]
    version = m.group(2)
    if version:
        version = _VERSION_RE.match(version).group(1)
    return key, version


def is_stale(source: str) -> dict | None:
    """Staleness of one fix, from its ``source`` string.

    Returns None when the fix is current (or its source cites no known
    / unversioned policy); otherwise a dict with the policy, the old
    and current versions, and what changed.
    """
    key, version = parse_policy_source(source)
    if key is None:
        return None
    policy = POLICY_REGISTRY[key]
    if not policy.current_version:
        return None  # unversioned policy: nothing to go stale against
    if version is None:
        return None  # cited without a version: assume current, flag nothing
    if _version_tuple(version) >= _version_tuple(policy.current_version):
        return None
    return {
        "policy": policy.name,
        "old_version": version,
        "current_version": policy.current_version,
        "previous_version": policy.previous_version,
        "changed_on": policy.changed_on,
        "what_changed": policy.changes,
        "status": "stale — needs re-validation",
    }


def filter_stale(hits: list) -> tuple[list, list]:
    """Split memory hits into (usable, stale) by their source policy.

    A stale hit is NEVER in the usable list, so a caller that resolves
    only from ``usable`` can never silently reuse an out-of-date fix.
    Stale hits also get a ``stale`` attribute (the staleness dict) so a
    trace or a demo can say exactly why the fix was skipped.
    """
    usable, stale = [], []
    for hit in hits:
        info = is_stale(hit.record.source)
        if info is None:
            usable.append(hit)
        else:
            hit.stale = info  # type: ignore[attr-defined]
            stale.append(hit)
    return usable, stale


def current_version_for(source: str) -> str | None:
    """Current version of the policy a source cites, or None."""
    key, _ = parse_policy_source(source)
    if key is None:
        return None
    version = POLICY_REGISTRY[key].current_version
    return version or None


def bump_source_to_current(source: str) -> str:
    """Rewrite the version in a ``source`` string to the current one.

    Used by re-validation: "ticket T-001 + returns policy v3.2" becomes
    "ticket T-001 + returns policy v3.3". Sources without a versioned
    policy are returned unchanged.
    """
    key, version = parse_policy_source(source)
    if key is None or version is None:
        return source
    current = POLICY_REGISTRY[key].current_version
    if not current:
        return source
    return _VERSION_RE.sub(f"v{current}", source, count=1)
