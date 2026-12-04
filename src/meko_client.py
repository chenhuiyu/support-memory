"""Meko client for Support Memory (ContextCon, Theme 02).

Two modes:
  1. LIVE: talks to Meko over its Streamable HTTP MCP endpoint
     (https://mcp.mekodata.ai/mcp, Meko MCP 3.2.4, verified 2026-12-05).
     Set MEKO_MCP_URL + MEKO_API_KEY (in .env, never committed) and the
     client uses MCP tools: conversation_create, memory_search,
     memory_add, memory_get_all, memory_delete_by_id, datapack_describe.
     The datapack is support_memory_datapack.
  2. LOCAL FALLBACK: an in-process store that mirrors the Meko datapack
     schema exactly — same record fields, same search_memory /
     save_memory / get_trace API — seeded from data/seed_tickets.json.
     The demo runs fully offline in this mode, with no paid APIs.

Env vars for the live path (read from the environment, or from a
.env file in the repo root if the env var is not already set):
  MEKO_MCP_URL    e.g. https://mcp.mekodata.ai/mcp
  MEKO_API_KEY    Meko API key for the datapack (keep in .env, never commit)
  MEKO_DATAPACK   e.g. support_memory_datapack
  MEKO_DATAPACK_ID  (optional override; otherwise resolved/verified live)

No live Meko call is made, and no Meko response is faked, unless both
MEKO_MCP_URL and MEKO_API_KEY are set. If they are absent the client
says so in plain text (see MekoClient.mode).

Live-mode notes, verified against the real server:
  - MCP is Streamable HTTP: POST JSON-RPC to the endpoint with
    Accept: application/json, text/event-stream, Authorization: Bearer.
    Responses arrive as SSE (data: {...}) or JSON.
  - Tools are called via tools/call, NOT as JSON-RPC methods.
  - Most tools require a conversation_id first: create one with
    conversation_create (agent_id "support-memory:contextcon").
  - memory_search is cross-agent within the datapack; its "score" is
    Meko's adjusted score and "raw_similarity_score" is the cosine
    similarity. This client reports raw_similarity_score when present,
    else score, so the 0..1 score matches the local store's meaning.
  - memory_add stores plain text; structured provenance lives in the
    metadata JSON string (ticket_id, category, validated_fix, ...).
    The text itself is written in a fixed "Ticket: / Issue: / Fix: /
    Source: / Validated by:" format so a live hit can be parsed back
    into a MemoryRecord deterministically.
  - The live datapack persists across runs. Seeding is idempotent
    (skips a ticket already present, matched by metadata ticket_id),
    and the demo's learned fix (T-NEW-1) is deleted at the start of a
    live demo run so step 3 is genuinely new every time.
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Shared schema — identical for the local store and the live Meko datapack.
# A memory record is one validated fix, with provenance, so any answer
# built on it can be traced back to its source ticket and validator.
# ---------------------------------------------------------------------------

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "i", "my", "me", "it",
    "its", "to", "of", "for", "and", "or", "but", "can", "you", "please",
    "how", "what", "when", "where", "do", "does", "did", "not", "no",
    "in", "on", "at", "with", "from", "by", "as", "if", "so", "am",
}

AGENT_ID = "support-memory:contextcon"
# Verified live 2026-12-05 via datapack_describe (owner, Free tier).
DEFAULT_DATAPACK_ID = "7b330793-05e8-431b-b762-805b3adca8eb"
DEFAULT_DATAPACK_NAME = "support_memory_datapack"


@dataclass
class MemoryRecord:
    """One unit of shared memory: a validated fix + its provenance."""

    ticket_id: str
    category: str
    customer_issue: str
    fix: str
    source: str
    validated_by: str | None = None
    validated_fix: bool = False
    resolution_time_minutes: int | None = None
    live_memory_id: str | None = None  # Meko memory UUID, live mode only

    def to_dict(self) -> dict[str, Any]:
        return {
            "ticket_id": self.ticket_id,
            "category": self.category,
            "customer_issue": self.customer_issue,
            "fix": self.fix,
            "source": self.source,
            "validated_by": self.validated_by,
            "validated_fix": self.validated_fix,
            "resolution_time_minutes": self.resolution_time_minutes,
        }

    def to_memory_text(self) -> str:
        """Fixed text format written to live Meko (see module docstring).

        The Ticket line is load-bearing: memory_get_all does not return
        metadata, so the ticket ID must be in the text for the live
        store to be auditable / deletable by ticket.
        """
        return (
            f"Ticket: {self.ticket_id}\n"
            f"Issue: {self.customer_issue}\n"
            f"Fix: {self.fix}\n"
            f"Source: {self.source}\n"
            f"Validated by: {self.validated_by or 'unknown'}"
        )

    @classmethod
    def from_memory_text(cls, text: str, metadata: dict[str, Any] | None) -> "MemoryRecord":
        meta = metadata or {}
        issue, fix, source, validated_by = "", text, "", None
        m = re.search(r"Issue:\s*(.*?)\nFix:\s*(.*?)\nSource:\s*(.*?)\nValidated by:\s*(.*)$",
                      text, re.DOTALL)
        if m:
            issue, fix, source, validated_by = (g.strip() for g in m.groups())
        return cls(
            ticket_id=str(meta.get("ticket_id") or _ticket_id_from_text(text) or "unknown"),
            category=str(meta.get("category") or ""),
            customer_issue=issue,
            fix=fix,
            source=source or str(meta.get("source") or ""),
            validated_by=meta.get("validated_by") or (validated_by or None),
            validated_fix=bool(meta.get("validated_fix", False)),
            resolution_time_minutes=meta.get("resolution_time_minutes"),
        )


def _ticket_id_from_text(text: str) -> str | None:
    m = re.search(r"\b(T-NEW-\d+|T-\d+)\b", text)
    return m.group(1) if m else None


@dataclass
class SearchHit:
    record: MemoryRecord
    score: float  # 0..1, keyword overlap with the incoming issue

    def to_dict(self) -> dict[str, Any]:
        return {"score": round(self.score, 2), **self.record.to_dict()}


@dataclass
class DecisionTrace:
    """Why the agent did what it did — shown for every answer."""

    issue: str
    action: str  # "reuse_validated_fix" | "draft_new_fix" | "save_corrected_fix"
    memory_hit: SearchHit | None = None
    tokens_sent: int = 0
    tokens_if_stuffed: int = 0
    steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue": self.issue,
            "action": self.action,
            "memory_hit": self.memory_hit.to_dict() if self.memory_hit else None,
            "tokens_sent": self.tokens_sent,
            "tokens_if_stuffed": self.tokens_if_stuffed,
            "steps": self.steps,
        }


def _tokens(text: str) -> int:
    """Rough token estimate (1 token ≈ 4 chars), used for both modes."""
    return max(1, len(text) // 4)


def _keywords(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 2}


def _load_dotenv(repo_root: Path) -> None:
    """Load .env (repo root) into os.environ if a var is not already set.

    Never prints anything — in particular never the API key.
    """
    env_file = repo_root / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key and key not in os.environ:
            os.environ[key] = value


# ---------------------------------------------------------------------------
# Local fallback store — same API as the live datapack.
# ---------------------------------------------------------------------------

class LocalMemoryStore:
    """In-process mirror of a Meko datapack, persisted to JSON."""

    def __init__(self, seed_path: Path, state_path: Path) -> None:
        self.seed_path = seed_path
        self.state_path = state_path
        self.records: list[MemoryRecord] = []
        self._load()

    def _load(self) -> None:
        if self.state_path.exists():
            data = json.loads(self.state_path.read_text())
        else:
            data = json.loads(self.seed_path.read_text())
        for t in data["tickets"]:
            self.records.append(MemoryRecord(
                ticket_id=t["ticket_id"],
                category=t["category"],
                customer_issue=t["customer_issue"],
                fix=t["fix"],
                source=t["source"],
                validated_by=t.get("validated_by"),
                validated_fix=bool(t.get("validated_fix")),
                resolution_time_minutes=t.get("resolution_time_minutes"),
            ))

    def persist(self) -> None:
        payload = {
            "datapack": "support_memory_datapack",
            "tickets": [r.to_dict() for r in self.records],
        }
        self.state_path.write_text(json.dumps(payload, indent=2))

    def search(self, query: str, *, validated_only: bool = True,
               top_k: int = 3) -> list[SearchHit]:
        q = _keywords(query)
        hits: list[SearchHit] = []
        for r in self.records:
            if validated_only and not r.validated_fix:
                continue
            hay = _keywords(r.customer_issue + " " + r.category + " " + r.fix)
            overlap = q & hay
            if not overlap:
                continue
            # Score: overlap vs query terms, boosted for category match.
            score = len(overlap) / max(1, len(q))
            if r.category in query.lower().replace(" ", "_"):
                score = min(1.0, score + 0.1)
            hits.append(SearchHit(record=r, score=score))
        return sorted(hits, key=lambda h: h.score, reverse=True)[:top_k]

    def save(self, record: MemoryRecord) -> None:
        self.records = [r for r in self.records if r.ticket_id != record.ticket_id]
        self.records.append(record)
        self.persist()

    def full_history_text(self) -> str:
        return "\n".join(
            f"{r.ticket_id}: {r.customer_issue} -> {r.fix}" for r in self.records
        )


# ---------------------------------------------------------------------------
# Minimal Streamable-HTTP MCP client (stdlib only).
# ---------------------------------------------------------------------------

class MekoMcpError(RuntimeError):
    pass


class _McpClient:
    """One MCP session: initialize, then tools/call. No key is ever logged."""

    def __init__(self, url: str, api_key: str) -> None:
        self.url = url
        self.api_key = api_key
        self._next_id = 0
        self._session_id: str | None = None
        self._initialised = False

    def _post(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        data = json.dumps(payload).encode()
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "Authorization": "Bearer " + self.api_key,
            "User-Agent": "meko-mcp-installer/1.0",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        req = urllib.request.Request(self.url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
                if sid:
                    self._session_id = sid
                raw = resp.read().decode("utf-8", errors="replace")
                ctype = resp.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:500]
            raise MekoMcpError(f"Meko MCP HTTP {e.code}: {body}") from None
        except Exception as e:  # network / timeout
            raise MekoMcpError(f"Meko MCP request failed: {type(e).__name__}") from None
        msgs: list[dict[str, Any]] = []
        if "text/event-stream" in ctype or raw.startswith("event:"):
            for line in raw.splitlines():
                if line.startswith("data:"):
                    payload_text = line[5:].strip()
                    if payload_text:
                        try:
                            msgs.append(json.loads(payload_text))
                        except json.JSONDecodeError:
                            pass
        elif raw.strip():
            try:
                msgs.append(json.loads(raw))
            except json.JSONDecodeError:
                raise MekoMcpError("Meko MCP returned a non-JSON response") from None
        return msgs

    def _rpc(self, method: str, params: dict[str, Any] | None = None,
             *, notification: bool = False) -> Any:
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if not notification:
            payload["id"] = self._next_id
        if params is not None:
            payload["params"] = params
        msgs = self._post(payload)
        if notification:
            return None
        for m in msgs:
            if "error" in m:
                raise MekoMcpError(f"Meko MCP error: {json.dumps(m['error'])[:500]}")
            if "result" in m:
                return m["result"]
        raise MekoMcpError(f"Meko MCP: no result for {method}")

    def ensure_initialised(self) -> None:
        if self._initialised:
            return
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "support-memory", "version": "0.1.0"},
        })
        try:
            self._rpc("notifications/initialized", notification=True)
        except MekoMcpError:
            pass  # notifications return 202 with no body; ignore
        self._initialised = True

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Call one MCP tool and unwrap the FastMCP text/structured result."""
        self.ensure_initialised()
        result = self._rpc("tools/call", {"name": name, "arguments": arguments})
        if not isinstance(result, dict):
            return result
        # FastMCP wraps results: content[0].text is a JSON string.
        content = result.get("content") or []
        for item in content:
            if item.get("type") == "text":
                text = item.get("text", "")
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {"_text": text}
        structured = result.get("structuredContent") or {}
        if isinstance(structured, dict) and "result" in structured:
            raw = structured["result"]
            if isinstance(raw, str):
                try:
                    return json.loads(raw)
                except json.JSONDecodeError:
                    return {"_text": raw}
            return raw
        return result


# ---------------------------------------------------------------------------
# Client — live Meko when configured, local fallback otherwise.
# ---------------------------------------------------------------------------

class MekoClient:
    """Meko as the single context layer for all three agents."""

    def __init__(self, seed_path: Path | None = None,
                 state_path: Path | None = None,
                 live: bool | None = None) -> None:
        """live: True forces live mode, False forces local fallback,
        None (default) is env-driven — live iff MEKO_MCP_URL and
        MEKO_API_KEY are set (env or .env). The demo passes
        live=args.live so its default stays offline even with a .env
        present; only --live touches the live datapack."""
        base = Path(__file__).resolve().parent.parent
        _load_dotenv(base)
        self.seed_path = seed_path or base / "data" / "seed_tickets.json"
        self.state_path = state_path or base / "data" / "local_datapack.json"
        self.mcp_url = os.environ.get("MEKO_MCP_URL", "").strip()
        self.api_key = os.environ.get("MEKO_API_KEY", "").strip()
        self.datapack = os.environ.get("MEKO_DATAPACK", DEFAULT_DATAPACK_NAME)
        self.datapack_id = os.environ.get("MEKO_DATAPACK_ID", "").strip() or DEFAULT_DATAPACK_ID
        # The local store is always built, so the demo works offline and so
        # the live path can be diffed against it during development. In
        # live mode it is also the mirror used for token baselines/counts.
        self._local = LocalMemoryStore(self.seed_path, self.state_path)
        if live is True:
            self.mode = "live" if (self.mcp_url and self.api_key) else "local-fallback"
        elif live is False:
            self.mode = "local-fallback"
        else:
            self.mode = "live" if (self.mcp_url and self.api_key) else "local-fallback"
        # Reuse threshold: live Meko raw-similarity scores are noisy —
        # an unrelated promo-code query scored 0.30 against the refund
        # fix in a live run, exactly at the local 0.30 threshold, and
        # was wrongly reused. True matches score 0.67–0.70 live, so the
        # live threshold is 0.50; local keyword-overlap scores stay 0.30.
        self.reuse_threshold = 0.50 if self.mode == "live" else 0.30
        self._mcp: _McpClient | None = None
        self._conversation_id: str | None = None
        self.last_saved_memory_id: str | None = None
        self.last_live_token_savings: dict[str, Any] | None = None

    # -- live session -------------------------------------------------------

    def _live(self) -> _McpClient:
        if self._mcp is None:
            self._mcp = _McpClient(self.mcp_url, self.api_key)
        return self._mcp

    def _ensure_conversation(self) -> str:
        if self._conversation_id:
            return self._conversation_id
        result = self._live().call_tool("conversation_create", {
            "agent_id": AGENT_ID,
            "datapack_id": self.datapack_id,
            "title": "Support Memory — ContextCon Theme 02",
        })
        if not isinstance(result, dict) or not result.get("id"):
            raise MekoMcpError("conversation_create did not return an id")
        self._conversation_id = str(result["id"])
        return self._conversation_id

    def live_datapack_status(self) -> dict[str, Any]:
        """Verify the live datapack (name, owner grant, memory count)."""
        conv = self._ensure_conversation()
        result = self._live().call_tool("datapack_describe", {
            "datapack_id": self.datapack_id,
            "include_status": True,
            "conversation_id": conv,
        })
        if isinstance(result, dict) and "error" in result:
            raise MekoMcpError(f"datapack_describe failed: {result['error']}")
        return result if isinstance(result, dict) else {"_raw": result}

    def _live_search(self, query: str, *, top_k: int = 3) -> list[SearchHit]:
        conv = self._ensure_conversation()
        result = self._live().call_tool("memory_search", {
            "query": query,
            "agent_id": AGENT_ID,
            "conversation_id": conv,
            "datapack_id": self.datapack_id,
            "limit": top_k,
        })
        if isinstance(result, dict) and "error" in result:
            raise MekoMcpError(f"memory_search failed: {result['error']}")
        hits: list[SearchHit] = []
        for item in (result or {}).get("results", []) if isinstance(result, dict) else []:
            meta = item.get("metadata") or {}
            record = MemoryRecord.from_memory_text(item.get("memory", ""), meta)
            record.live_memory_id = item.get("id")
            score = item.get("raw_similarity_score", item.get("score", 0.0))
            try:
                score = float(score)
            except (TypeError, ValueError):
                score = 0.0
            hits.append(SearchHit(record=record, score=min(1.0, max(0.0, score))))
        return sorted(hits, key=lambda h: h.score, reverse=True)[:top_k]

    def _live_list_all(self, *, page_size: int = 100) -> list[dict[str, Any]]:
        """All live memories in the datapack (paged)."""
        conv = self._ensure_conversation()
        out: list[dict[str, Any]] = []
        page = 1
        while True:
            result = self._live().call_tool("memory_get_all", {
                "agent_id": AGENT_ID,
                "conversation_id": conv,
                "datapack_id": self.datapack_id,
                "page": page,
                "page_size": page_size,
            })
            if not isinstance(result, dict):
                break
            mems = result.get("memories", []) or []
            out.extend(mems)
            total_pages = result.get("total_pages") or 1
            if page >= total_pages or not mems:
                break
            page += 1
        return out

    def _live_ticket_ids(self) -> set[str]:
        ids: set[str] = set()
        for mem in self._live_list_all():
            text = mem.get("data", "") or ""
            tid = _ticket_id_from_text(text)
            if tid:
                ids.add(tid)
        return ids

    # -- public API (same in both modes) ------------------------------------

    def search_memory(self, query: str, *, validated_only: bool = True,
                      top_k: int = 3) -> list[SearchHit]:
        """context_search: find a validated fix for this issue, if any."""
        if self.mode == "live":
            hits = self._live_search(query, top_k=top_k)
            if validated_only:
                hits = [h for h in hits if h.record.validated_fix]
            return hits
        return self._local.search(query, validated_only=validated_only, top_k=top_k)

    def save_memory(self, record: MemoryRecord) -> None:
        """memory: write a human-validated fix back to the shared datapack."""
        if self.mode == "live":
            conv = self._ensure_conversation()
            metadata = json.dumps({
                "ticket_id": record.ticket_id,
                "category": record.category,
                "validated_fix": bool(record.validated_fix),
                "validated_by": record.validated_by,
                "source": record.source,
                "resolution_time_minutes": record.resolution_time_minutes,
            })
            result = self._live().call_tool("memory_add", {
                "text": record.to_memory_text(),
                "agent_id": AGENT_ID,
                "conversation_id": conv,
                "datapack_id": self.datapack_id,
                "metadata": metadata,
            })
            if isinstance(result, dict) and "error" in result:
                raise MekoMcpError(f"memory_add failed: {result['error']}")
            saved = (result or {}).get("results", []) if isinstance(result, dict) else []
            if saved and isinstance(saved[0], dict) and saved[0].get("id"):
                self.last_saved_memory_id = str(saved[0]["id"])
            # Mirror into the local store so counts / token baselines stay
            # in sync with the live datapack (the local store is a mirror,
            # not a second source of truth in live mode).
            self._local.save(record)
            return
        self._local.save(record)

    def get_trace(self, trace: DecisionTrace) -> dict[str, Any]:
        """traces: the decision trace for one answer (auditable, replayable)."""
        return trace.to_dict()

    def token_comparison(self, retrieved_text: str) -> tuple[int, int]:
        """Tokens sent with Meko (retrieved slice only) vs stuffing all history.

        Estimated (1 token ≈ 4 chars) in both modes; see README.
        """
        sent = _tokens(retrieved_text)
        stuffed = _tokens(self._local.full_history_text())
        return sent, stuffed

    def validated_fix_count(self) -> int:
        return sum(1 for r in self._local.records if r.validated_fix)

    def total_records(self) -> int:
        return len(self._local.records)

    # -- live seeding / demo reset ------------------------------------------

    def ensure_live_seed(self) -> dict[str, int]:
        """Seed the live datapack with the validated fixes from the seed
        file, skipping any ticket already present. Returns counts."""
        if self.mode != "live":
            raise MekoMcpError("ensure_live_seed needs live mode")
        existing = self._live_ticket_ids()
        data = json.loads(self.seed_path.read_text())
        added = skipped = 0
        for t in data["tickets"]:
            if not t.get("validated_fix"):
                continue
            if t["ticket_id"] in existing:
                skipped += 1
                continue
            record = MemoryRecord(
                ticket_id=t["ticket_id"],
                category=t["category"],
                customer_issue=t["customer_issue"],
                fix=t["fix"],
                source=t["source"],
                validated_by=t.get("validated_by"),
                validated_fix=True,
                resolution_time_minutes=t.get("resolution_time_minutes"),
            )
            self.save_memory(record)
            added += 1
        return {"added": added, "skipped": skipped, "live_total": len(self._live_ticket_ids())}

    def reset_live_demo_state(self) -> int:
        """Delete the demo-learned fix (T-NEW-1) from the live datapack so
        a live demo run starts from the clean seed. Returns deleted count.

        Deletion is by live memory UUID, found via memory_search (which
        returns metadata.ticket_id) — memory_get_all does not return
        metadata, and the stored text of an old-format record does not
        mention its own ticket ID, so text matching alone misses it.
        A text-based pass is kept as a fallback for new-format records.
        """
        if self.mode != "live":
            return 0
        deleted = 0
        seen: set[str] = set()

        def _delete(memory_id: str) -> None:
            nonlocal deleted
            if not memory_id or memory_id in seen:
                return
            seen.add(memory_id)
            conv = self._ensure_conversation()
            self._live().call_tool("memory_delete_by_id", {
                "memory_id": memory_id,
                "agent_id": AGENT_ID,
                "conversation_id": conv,
                "datapack_id": self.datapack_id,
            })
            deleted += 1

        for query in ("WELCOME10 promo code", "promo code invalid checkout",
                      "WELCOME10 minimum spend sale items"):
            for hit in self._live_search(query, top_k=10):
                if hit.record.ticket_id == "T-NEW-1" and hit.record.live_memory_id:
                    _delete(hit.record.live_memory_id)
        for mem in self._live_list_all():
            text = mem.get("data", "") or ""
            if _ticket_id_from_text(text) == "T-NEW-1" and mem.get("id"):
                _delete(str(mem["id"]))
        if deleted:
            # Keep the local mirror in sync.
            self._local.records = [r for r in self._local.records if r.ticket_id != "T-NEW-1"]
            self._local.persist()
        return deleted
