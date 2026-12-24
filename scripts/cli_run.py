"""Generate cards through a subscription CLI (agy or codex) and grade them.

  generate   one new conversation per highlight, until --cards are reached
  grade      grade the cards of a generate run (paid, stops before --budget)

Highlights come in the same order as in arena.py, and simple.txt is the system
prompt. Both CLIs add something to every request that cannot be turned off:

  agy     the local time, a note about the selected model, the tool manage_task
  codex   the tools exec, wait, request_user_input_async and sleep

The log records how many tool calls a conversation made.
"""

import argparse
import asyncio
import base64
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

import arena
from call_log import CALLS, append, call_key, load_responses, manifest, now, without_article

MODELS = {"agy": "gemini-4-neon-high", "codex": "gpt-6-astra"}
EFFORT = "high"  # for agy it is part of the model name
AGENT = "flashcards"
WORKSPACE = arena.ROOT / "agy"
AGENT_FILE = WORKSPACE / f".agents/agents/{AGENT}/agent.md"
CONVERSATIONS = Path.home() / ".gemini/antigravity-cli/conversations"
CODEX_CONFIG = arena.ROOT / "codex/config.toml"
CODEX_LOGIN = Path.home() / ".codex/auth.json"
CODEX_WEEKLY_LIMIT = 95  # percent of the weekly quota at which no further call starts


def run_agy(prompt: str, model: str) -> dict:
    command = ["agy", "--agent", AGENT, "--model", model, "--output-format", "json", "--disable-slash-commands"]
    p = subprocess.run(command, cwd=WORKSPACE, input=prompt, capture_output=True, text=True, timeout=600)
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        out = {"status": "NO_JSON", "stdout": p.stdout}
    ok = p.returncode == 0 and out["status"] == "SUCCESS"
    tool_calls = None
    if ok:
        with tempfile.TemporaryDirectory() as tmp:
            for f in CONVERSATIONS.glob(f"{out['conversation_id']}.db*"):
                shutil.copy(f, tmp)
            db = sqlite3.connect(f"{tmp}/{out['conversation_id']}.db")
            # Two steps are the prompt and the answer.
            tool_calls = db.execute("select count(*) from steps").fetchone()[0] - 2
            db.close()
    return {
        "text": out.get("response") if ok else None, "usage": out.get("usage"), "tool_calls": tool_calls,
        "error": None if ok else out.get("error") or out["status"],
        "raw": {"command": command, "exit": p.returncode, "output": out, "stderr": p.stderr},
    }


def check_codex_login() -> None:
    """The login is only linked, so its token must not need a refresh during the run."""
    payload = json.loads(CODEX_LOGIN.read_text())["tokens"]["access_token"].split(".")[1]
    expires = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"]
    if expires - time.time() < 86400:
        raise SystemExit("the codex token expires within a day, run codex once to refresh it")


def run_codex(prompt: str, model: str) -> dict:
    """Run codex with an empty home, so that global AGENTS.md, skills and MCP servers stay out."""
    command = [
        "codex", "exec", "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only", "--web-search", "disabled",
        "--no-subagents", "--no-read-memories", "--model", model, "--effort", EFFORT, "--json",
        "-c", f'model_instructions_file="{arena.INSTRUCTION}"', "-",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        home, cwd = Path(tmp, "home"), Path(tmp, "cwd")
        home.mkdir()
        cwd.mkdir()
        shutil.copy(CODEX_CONFIG, home / "config.toml")
        (home / "auth.json").symlink_to(CODEX_LOGIN)
        env = os.environ | {"CODEX_HOME": str(home)}
        p = subprocess.run(command, cwd=cwd, env=env, input=prompt, capture_output=True, text=True, timeout=600)
        session = [json.loads(line) for f in home.glob("sessions/**/rollout*.jsonl") for line in f.open()]
    events = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    messages = [e["item"]["text"] for e in events if e.get("item", {}).get("type") == "agent_message"]
    usage = next((e["usage"] for e in events if e["type"] == "turn.completed"), None)
    limits = [e["payload"]["rate_limits"] for e in session if e["payload"].get("type") == "token_count" and e["payload"].get("rate_limits")]
    ok = p.returncode == 0 and usage and len(messages) == 1
    return {
        "text": messages[0] if ok else None, "usage": usage,
        "tool_calls": sum(e["type"] == "response_item" and e["payload"]["type"].endswith("_call") for e in session),
        "error": None if ok else f"exit {p.returncode}, {len(messages)} messages",
        "weekly_quota_percent": limits[-1]["secondary"]["used_percent"] if limits else None,
        "raw": {"command": command[:-2] + ["model_instructions_file=simple.txt", "-"], "exit": p.returncode, "output": events, "stderr": p.stderr},
    }


CLIS = {"agy": run_agy, "codex": run_codex}


def generate_one(row: dict, args: argparse.Namespace, run_id: str, version: str, responses: dict) -> dict:
    request = arena.generation_request(row, args.model)
    key = call_key(request | {"via": args.via}, 0)
    if key in responses:
        return responses[key]
    url = row["source_url"]
    record = {
        "key": key, "run_id": run_id, "role": "generate", "task_id": row["task_id"], "source_url": url, "sample": 0,
        "request": without_article(request, url, arena.article(url)), "note": f"via {args.via}", "started": now(),
    }
    start = time.monotonic()
    out = CLIS[args.via](request["messages"][0]["content"], args.model)
    ok = out["text"] and out["text"].strip()
    record |= {
        "seconds": time.monotonic() - start,
        "cost_usd": 0,
        args.via: {"version": version} | {k: v for k, v in out.items() if k not in ("text", "usage", "error")},
        "response": {
            "model": args.model, "stop_reason": "end_turn", "usage": out["usage"],
            "content": [{"type": "text", "text": out["text"]}],
        } if ok else None,
        "error": None if ok else {"type": args.via, "message": out["error"] or "empty answer"},
    }
    append(CALLS, record)
    if not ok:
        raise RuntimeError(f"{args.via} failed for {row['task_id']}: {record['error']}")
    return record


async def generate(args: argparse.Namespace) -> None:
    rows = arena.load_highlights(0, args.seed)
    version = subprocess.run([args.via, "--version"], capture_output=True, text=True).stdout.strip()
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_run_{args.model}_{args.via}_{args.cards}cards"
    responses = load_responses()
    if args.via == "codex":
        check_codex_login()
    records, total = [], 0
    while total < args.cards:
        # Few parallel calls, and none near the end, so that hardly any highlight is generated in vain.
        batch = rows[len(records) :][: max(1, min(4, (args.cards - total) // 5))]
        calls = await asyncio.gather(
            *[asyncio.to_thread(generate_one, r, args, run_id, version, responses) for r in batch]
        )
        for row, call in zip(batch, calls):
            text = call["response"]["content"][0]["text"]
            cards = arena.parse_cards(text)
            total += len(cards)
            records.append({k: row[k] for k in ("task_id", "source_url", "highlight")} | {
                "call": call["key"], "completion": text, "cards": [{"content": c, "grades": []} for c in cards], "errors": []})
            print(row["task_id"], len(cards), "cards, total", total, flush=True)
        quota = max((c[args.via].get("weekly_quota_percent") or 0 for c in calls), default=0)
        if quota >= CODEX_WEEKLY_LIMIT and total < args.cards:
            raise SystemExit(f"stopped at {quota}% of the weekly quota, {total} cards; the answers are in the log")
    folder = arena.ROOT / "results/runs" / run_id
    folder.mkdir(parents=True)
    info = manifest(vars(args), arena.DATASET, rows[: len(records)], arena.text_path)
    config = AGENT_FILE if args.via == "agy" else CODEX_CONFIG
    info |= {"note": f"via {args.via}", "cli_version": version, "cli_config": config.read_text()}
    (folder / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    (folder / "generated.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    print("run", run_id, len(records), "highlights", total, "cards")


async def grade(args: argparse.Namespace) -> None:
    folder = arena.ROOT / "results/runs" / args.run
    records = [json.loads(line) for line in (folder / "generated.jsonl").open()]
    rows = {r["task_id"]: r for r in arena.load_highlights(0, args.seed)}
    caller = arena.Caller(args, args.run)
    # A batch only starts if the budget covers its calls at the highest price seen so far.
    highest = max(r["cost_usd"] for r in caller.responses.values() if r["role"] == "judge")
    todo = [(r, c) for r in records for c in r["cards"]]
    for i in range(0, len(todo), args.concurrency):
        batch = todo[i : i + args.concurrency]
        if caller.spent + highest * len(batch) > args.budget:
            raise SystemExit(f"budget: stopped after {i} cards, ${caller.spent:.4f} spent")
        grades = await asyncio.gather(*[caller.grade(rows[r["task_id"]], rows[r["task_id"]]["references"], c["content"]) for r, c in batch])
        for (_, card), g in zip(batch, grades):
            card["grades"] = [g]
    (folder / "records.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    tiers = Counter(c["grades"][0]["tier"] for _, c in todo)
    summary = (
        f"run {args.run} (via {args.via})\n{len(records)} highlights, {len(todo)} cards\n"
        f"tiers: {', '.join(f'{t} {tiers[t]}' for t in arena.TIERS)}\n"
        f"usable (T2+T3): {(tiers['T2'] + tiers['T3']) / len(todo):.1%}\n"
        f"judge calls: {caller.sent} sent, {caller.reused} reused from the log, cost ${caller.spent:.4f}\n"
    )
    (folder / "summary.txt").write_text(summary)
    print(summary, end="")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["generate", "grade"])
    parser.add_argument("--via", default="agy", choices=CLIS)
    parser.add_argument("--model", help="default: " + ", ".join(f"{m} for {c}" for c, m in MODELS.items()))
    parser.add_argument("--cards", type=int, default=30, help="stop after the highlight that reaches this number")
    parser.add_argument("--run", help="run id to grade")
    parser.add_argument("--budget", type=float, default=1.0, help="USD limit for grading")
    parser.add_argument("--judge", default="claude-sonnet-5-6", choices=arena.PRICES)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    args.model = args.model or MODELS[args.via]
    args.effort, args.retry_incomplete = EFFORT, False
    load_dotenv(arena.ROOT / ".env")
    asyncio.run({"generate": generate, "grade": grade}[args.command](args))


if __name__ == "__main__":
    main()
