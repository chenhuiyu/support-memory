"""Seed the live Meko datapack and verify it by searching.

Usage:
  python3 src/seed_live.py            (loads .env from the repo root)

Prints only counts, ticket IDs and search scores — never the API key.
Exits non-zero if live mode is not configured or a live call fails.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from meko_client import MekoClient  # noqa: E402


def main() -> int:
    meko = MekoClient()
    if meko.mode != "live":
        print("ERROR: live mode is not configured (MEKO_MCP_URL / MEKO_API_KEY missing).")
        print("Create .env in the repo root — see README 'Live Meko'.")
        return 1

    status = meko.live_datapack_status()
    print(f"Live datapack: {status.get('datapack_name')} "
          f"({status.get('datapack_id')}) — "
          f"memory_count before seed: {status.get('memory_count')}")

    result = meko.ensure_live_seed()
    print(f"Seeded: added={result['added']} skipped={result['skipped']} "
          f"live_total_ticket_ids={result['live_total']}")

    for query in ("damaged mug refund", "WELCOME10 promo code"):
        hits = meko.search_memory(query, validated_only=True, top_k=3)
        if hits:
            for h in hits:
                print(f"Verify '{query}': hit {h.record.ticket_id} "
                      f"score={h.score:.2f} validated={h.record.validated_fix}")
        else:
            print(f"Verify '{query}': no validated hits")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
