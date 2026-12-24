"""Append-only log of every API call, which doubles as a cache.

results/calls.jsonl gets one line per response or error, flushed to disk before
the result is used. A response is looked up by the hash of its request plus the
sample number, so an identical request is never paid for twice, in any run.

Articles are third-party texts, so the log holds only a reference with their
hash. The text itself goes to data/articles/<hash>.txt, which is not in Git.
"""

import fcntl
import hashlib
import importlib.metadata
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CALLS = ROOT / "results/calls.jsonl"
ARTICLES = ROOT / "data/articles"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def call_key(request: dict, sample: int) -> str:
    return sha256(json.dumps([request, sample], sort_keys=True, ensure_ascii=False).encode())


def without_article(request: dict, url: str, text: str) -> dict:
    """Store the article locally and return the request with a reference to it."""
    digest = sha256(text.encode())
    ARTICLES.mkdir(parents=True, exist_ok=True)
    (ARTICLES / f"{digest}.txt").write_text(text)
    messages = [m | {"content": m["content"].replace(text, f"[article {url} sha256:{digest}]")} for m in request["messages"]]
    return request | {"messages": messages}


def append(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, default=str) + "\n"
    with path.open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def load_responses() -> dict[str, dict]:
    if not CALLS.exists():
        return {}
    with CALLS.open() as f:
        records = [json.loads(line) for line in f]
    return {r["key"]: r for r in records if r["response"] is not None}


def _git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True).stdout.strip()


def manifest(args: dict, dataset: Path, rows: list[dict], source_file) -> dict:
    """Everything needed to tell later what exactly was run."""
    sources = {r["source_url"]: source_file(r["source_url"]) for r in rows}
    return {
        "started": now(),
        "argv": sys.argv,
        "args": args,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "packages": {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()},
        "scripts_sha256": {p.name: sha256(p.read_bytes()) for p in sorted((ROOT / "scripts").glob("*.py"))},
        "memory_machines_commit": _git("rev-parse", "HEAD", cwd=ROOT / "memory-machines"),
        "memory_machines_dirty": _git("status", "--porcelain", cwd=ROOT / "memory-machines"),
        "dataset_sha256": sha256(dataset.read_bytes()),
        "sources_sha256": {u: sha256(p.read_bytes()) for u, p in sources.items() if p.exists()},
        "task_ids": [r["task_id"] for r in rows],
    }
