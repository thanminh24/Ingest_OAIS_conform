"""
Elasticsearch indexing helpers (no external deps).
"""

from __future__ import annotations

import json
import time
import urllib.request
from typing import Dict, List


def index_documents(es_url: str, index: str, docs: List[Dict[str, object]]) -> None:
    """Bulk index docs into Elasticsearch (with simple retry to tolerate startup flaps)."""
    for doc in docs:
        data = json.dumps(doc).encode("utf-8")
        last_err: Exception | None = None
        for attempt in range(5):
            req = urllib.request.Request(
                f"{es_url.rstrip('/')}/{index}/_doc",
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req) as resp:
                    if resp.status < 300:
                        last_err = None
                        break
                    last_err = RuntimeError(f"Failed to index doc: {resp.status} {resp.read()}")
            except Exception as exc:  # noqa: PERF203
                last_err = exc
            time.sleep(2)
        if last_err:
            raise RuntimeError(f"Failed to index doc after retries: {last_err}") from last_err
