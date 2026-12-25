"""Generate cards through a subscription CLI (agy, codex or claude) and grade them.

  generate   one new conversation per highlight, until --cards are reached
  grade      grade the cards of a generate run (paid, stops before --budget)
  regrade    let a model behind agy grade the first --cards cards of a finished run
  calibrate  let a model behind agy grade held-out human-rated cards

Highlights come in the same order as in arena.py, and simple.txt is the system
prompt. All CLIs add something to every request that cannot be turned off:

  agy     the local time, a note about the selected model, the tool manage_task
  codex   the tools exec, wait, request_user_input_async and sleep
  claude  one sentence naming the Agent SDK, the working directory, platform and date

The log records how many tool calls a conversation made.
"""

import argparse
import asyncio
import base64
import json
import os
import re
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

MODELS = {"agy": "gemini-4-neon-high", "codex": "gpt-6-astra", "claude": "claude-opus-5-6"}
EFFORT = "high"  # for agy it is part of the model name
WORKSPACE = arena.ROOT / "agy"
AGENTS = WORKSPACE / ".agents/agents"
CONVERSATIONS = Path.home() / ".gemini/antigravity-cli/conversations"
CODEX_CONFIG = arena.ROOT / "codex/config.toml"
CODEX_LOGIN = Path.home() / ".codex/auth.json"
CLAUDE_CONFIG = Path.home() / ".privclaude"  # login of the privclaude shell function
CLAUDE_FLAGS = [
    "--safe-mode", "--setting-sources", "", "--strict-mcp-config", "--tools", "", "--disable-slash-commands",
    "--no-session-persistence", "--effort", EFFORT, "--output-format", "json",
]
CODEX_WEEKLY_LIMIT = 95  # percent of the weekly quota at which no further call starts


def run_agy(prompt: str, model: str, agent: str = "flashcards") -> dict:
    command = ["agy", "--agent", agent, "--model", model, "--output-format", "json", "--disable-slash-commands"]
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


def run_codex(prompt: str, model: str, instructions: Path | None = arena.INSTRUCTION) -> dict:
    """Run codex with an empty home, so that global AGENTS.md, skills and MCP servers stay out."""
    with tempfile.TemporaryDirectory() as tmp:
        home, cwd = Path(tmp, "home"), Path(tmp, "cwd")
        home.mkdir()
        cwd.mkdir()
        shutil.copy(CODEX_CONFIG, home / "config.toml")
        (home / "auth.json").symlink_to(CODEX_LOGIN)
        if instructions is None:
            instr = Path(tmp, "judge.txt")
            instr.write_text("Follow the instructions in the user prompt.\n")
        else:
            instr = instructions
        command = [
            "codex", "exec", "--ignore-rules", "--skip-git-repo-check", "--sandbox", "read-only", "--web-search", "disabled",
            "--no-subagents", "--no-read-memories", "--model", model, "--effort", EFFORT, "--json",
            "-c", f'model_instructions_file="{instr}"', "-",
        ]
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
        "raw": {"command": command[:-2] + [f"model_instructions_file={instr.name}", "-"], "exit": p.returncode, "output": events, "stderr": p.stderr},
    }


def run_claude(prompt: str, model: str) -> dict:
    """Run claude in an empty directory with the subscription login."""
    # An API key from .env would be billed instead of the subscription.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE"))}
    env["CLAUDE_CONFIG_DIR"] = str(CLAUDE_CONFIG)
    command = ["claude", "-p", *CLAUDE_FLAGS, "--model", model, "--system-prompt-file", str(arena.INSTRUCTION)]
    with tempfile.TemporaryDirectory() as cwd:
        p = subprocess.run(command, cwd=cwd, env=env, input=prompt, capture_output=True, text=True, timeout=600)
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        out = {"is_error": True, "result": f"no JSON: {p.stdout}"}
    models = list(out.get("modelUsage", {}))
    ok = p.returncode == 0 and not out["is_error"] and out["stop_reason"] == "end_turn" and models == [model]
    return {
        "text": out["result"] if ok else None, "usage": out.get("usage"),
        "tool_calls": out["num_turns"] - 1 if ok else None,
        "error": None if ok else f"exit {p.returncode}, models {models}: {out.get('result')}",
        "raw": {"command": command[:-1] + [arena.INSTRUCTION.name], "exit": p.returncode, "output": out, "stderr": p.stderr},
    }


CLIS = {"agy": run_agy, "codex": run_codex, "claude": run_claude}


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
    rows = arena.load_highlights(args.highlights, args.seed)
    version = subprocess.run([args.via, "--version"], capture_output=True, text=True).stdout.strip()
    by_highlights = args.highlights > 0 or args.cards == 0
    suffix = f"n{len(rows)}" if by_highlights else f"{args.cards}cards"
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_run_{args.model}_{args.via}_{suffix}"
    responses = load_responses()
    if args.via == "codex":
        check_codex_login()
    records, total = [], 0
    while len(records) < len(rows) and (by_highlights or total < args.cards):
        # Few parallel calls, and none near the end, so that hardly any highlight is generated in vain.
        size = args.concurrency if by_highlights else max(1, min(args.concurrency, (args.cards - total) // 5))
        batch = rows[len(records) :][:size]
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
        if quota >= CODEX_WEEKLY_LIMIT and len(records) < len(rows) and (by_highlights or total < args.cards):
            raise SystemExit(f"stopped at {quota}% of the weekly quota, {total} cards; the answers are in the log")
    folder = arena.ROOT / "results/runs" / run_id
    folder.mkdir(parents=True)
    info = manifest(vars(args), arena.DATASET, rows[: len(records)], arena.text_path)
    config = {
        "agy": (AGENTS / "flashcards/agent.md").read_text(), "codex": CODEX_CONFIG.read_text(), "claude": CLAUDE_FLAGS,
    }[args.via]
    info |= {"note": f"via {args.via}", "cli_version": version, "cli_config": config}
    (folder / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    (folder / "generated.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    print("run", run_id, len(records), "highlights", total, "cards")


def regrade_one(
    row: dict, card: str, args: argparse.Namespace, run_id: str, version: str, responses: dict,
    references: list[dict] | None = None,
) -> dict:
    request = arena.judge_request(row, row["references"] if references is None else references, card, args.model)
    key = call_key(request | {"via": args.via}, 0)
    if key not in responses:
        start, started = time.monotonic(), now()
        prompt = request["messages"][0]["content"]
        out = run_agy(prompt, args.model, "judge") if args.via == "agy" else run_codex(prompt, args.model, instructions=None)
        tier = re.search(arena._RESPONSE_TEMPLATE, out["text"] or "")
        ok = tier is not None and tier.group(1) in arena.TIERS
        record = {
            "key": key, "run_id": run_id, "role": "judge", "task_id": row["task_id"], "sample": 0, "request": request,
            "note": f"via {args.via}", "started": started, "seconds": time.monotonic() - start, "cost_usd": 0,
            args.via: {"version": version} | {k: v for k, v in out.items() if k not in ("text", "usage", "error")},
            "response": {
                "model": args.model, "stop_reason": "end_turn", "usage": out["usage"],
                "content": [{"type": "text", "text": out["text"]}],
            } if ok else None,
            "error": None if ok else {"type": args.via, "message": out["error"] or "no tier in the answer"},
        }
        append(CALLS, record)
        if not ok:
            raise RuntimeError(f"{args.via} failed for {row['task_id']}: {record['error']}")
        responses[key] = record
    text = responses[key]["response"]["content"][0]["text"]
    return {"tier": re.search(arena._RESPONSE_TEMPLATE, text).group(1), "reasoning": text, "call": key}


async def regrade(args: argparse.Namespace) -> None:
    source = [json.loads(line) for line in (arena.ROOT / "results/runs" / args.run / "records.jsonl").open()]
    source = {r["task_id"]: r for r in source}
    rows = [r for r in arena.load_highlights(0, args.seed) if r["task_id"] in source]
    todo = [(row, card) for row in rows for card in source[row["task_id"]]["cards"]][: args.cards]
    version = subprocess.run(["agy", "--version"], capture_output=True, text=True).stdout.strip()
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_regrade_{args.model}_agy_{len(todo)}cards"
    responses, semaphore = load_responses(), asyncio.Semaphore(args.concurrency)

    async def one(row: dict, card: dict) -> dict:
        async with semaphore:
            grade = await asyncio.to_thread(regrade_one, row, card["content"], args, run_id, version, responses)
        return {"task_id": row["task_id"], "content": card["content"], "before": card["grades"][0]["tier"], **grade}

    records = await asyncio.gather(*[one(*t) for t in todo])
    folder = arena.ROOT / "results/runs" / run_id
    folder.mkdir(parents=True)
    used = list({row["task_id"]: row for row, _ in todo}.values())
    info = manifest(vars(args), arena.DATASET, used, arena.text_path)
    info |= {"note": "via agy", "cli_version": version, "cli_config": (AGENTS / "judge/agent.md").read_text()}
    (folder / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    (folder / "records.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    lines = [f"run {run_id} (via agy)", f"cards of {args.run}: {len(used)} highlights, {len(records)} cards"]
    for name, field in ("before", "before"), (args.model, "tier"):
        tiers = Counter(r[field] for r in records)
        usable = (tiers["T2"] + tiers["T3"]) / len(records)
        lines.append(f"{name}: {', '.join(f'{t} {tiers[t]}' for t in arena.TIERS)}, usable {usable:.1%}")
    (folder / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


async def calibrate(args: argparse.Namespace) -> None:
    """Grade each highlight's held-out human-rated card via agy or codex, as in arena.calibrate."""
    if args.via == "codex":
        check_codex_login()
    rows = arena.load_highlights(args.cards, args.seed, need_article=False)
    version = subprocess.run([args.via, "--version"], capture_output=True, text=True).stdout.strip()
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_calibrate_{args.model}_{args.via}_n{len(rows)}"
    responses, semaphore = load_responses(), asyncio.Semaphore(args.concurrency)
    done_count = 0

    async def one(row: dict) -> dict:
        nonlocal done_count
        target = next(r for r in row["references"] if r["test_target"])
        others = [r for r in row["references"] if not r["test_target"]]
        record = {"task_id": row["task_id"], "human": target["tier"], "card": target["content"]}
        async with semaphore:
            try:
                grade = await asyncio.to_thread(regrade_one, row, target["content"], args, run_id, version, responses, others)
                out = record | grade | {"error": None}
            except RuntimeError as e:
                out = record | {"tier": None, "error": str(e)}
        done_count += 1
        print(f"{done_count}/{len(rows)} {row['task_id']} human={target['tier']} judge={out['tier']}", flush=True)
        return out

    records = await asyncio.gather(*[one(r) for r in rows])
    folder = arena.ROOT / "results/runs" / run_id
    folder.mkdir(parents=True)
    info = manifest(vars(args), arena.DATASET, rows, arena.text_path)
    config = AGENTS / "judge/agent.md" if args.via == "agy" else CODEX_CONFIG
    info |= {"note": f"via {args.via}", "cli_version": version, "cli_config": config.read_text()}
    (folder / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
    (folder / "records.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    done = [r for r in records if r["error"] is None]
    matrix = arena.pd.DataFrame(0, index=arena.TIERS, columns=arena.TIERS)
    for r in done:
        matrix.loc[r["human"], r["tier"]] += 1
    lines = [f"run {run_id} (via {args.via})", "rows: human tier, columns: judge tier", matrix.to_string()]
    for name, m in (args.model, matrix.to_numpy()), ("published Sonnet 4.5", arena.CALIBRATED_JUDGE.confusion_matrix):
        if m.sum():
            verdict = (m[:2, :2].sum() + m[2:, 2:].sum()) / m.sum()
            lines.append(f"{name}: same tier {m.trace() / m.sum():.1%}, same usable verdict {verdict:.1%} (n={m.sum()})")
    for r in records:
        if r["error"]:
            lines.append(f"failed {r['task_id']} {r['error']}")
    (folder / "summary.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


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
    parser.add_argument("command", choices=["generate", "grade", "regrade", "calibrate"])
    parser.add_argument("--via", default="agy", choices=CLIS)
    parser.add_argument("--model", help="default: " + ", ".join(f"{m} for {c}" for c, m in MODELS.items()))
    parser.add_argument("--cards", type=int, default=30, help="stop after the highlight that reaches this number, 0 for all highlights")
    parser.add_argument("--highlights", type=int, default=0, help="exact number of highlights to generate (overrides --cards)")
    parser.add_argument("--run", help="run id to grade or regrade")
    parser.add_argument("--budget", type=float, default=1.0, help="USD limit for grading")
    parser.add_argument("--judge", default="claude-sonnet-5-6", choices=arena.PRICES)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    if args.via == "claude" and args.command in ("regrade", "calibrate"):
        parser.error("--via claude only supports generate and grade")
    args.model = args.model or MODELS[args.via]
    args.effort, args.retry_incomplete = EFFORT, False
    load_dotenv(arena.ROOT / ".env")
    asyncio.run({"generate": generate, "grade": grade, "regrade": regrade, "calibrate": calibrate}[args.command](args))


if __name__ == "__main__":
    main()
