"""Generate flashcards with a Claude model and grade them with a judge model.

Prompts, answer parsing, reference formatting and tier utilities come from the
memory-machines checkout. Requests go through the Anthropic SDK.

  estimate   count input tokens and print a cost estimate, no paid calls
  run        generate and grade cards for a sample of highlights
  calibrate  let the judge grade human-rated cards and report the agreement

Every call is logged in results/calls.jsonl (see call_log.py). Repeating a
command only sends the requests that have no logged response yet.
"""

import argparse
import asyncio
import contextvars
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd
from anthropic import APIError, AsyncAnthropic, DefaultAsyncHttpxClient
from dotenv import load_dotenv
from tqdm.asyncio import tqdm

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "memory-machines"), str(ROOT / "scripts")]

from call_log import CALLS, append, call_key, load_responses, manifest, now, without_article  # noqa: E402
from fetch_sources import DATASET, text_path  # noqa: E402
from memory_machines.arena.elo import CALIBRATED_JUDGE  # noqa: E402
from memory_machines.arena.generate import _GENERATION_FULL_TEXT_REQUEST_TEMPLATE  # noqa: E402
from memory_machines.arena.parse import parse_memory_prompts  # noqa: E402
from memory_machines.tiering.classify import (  # noqa: E402
    _RESPONSE_TEMPLATE,
    _load_instructions,
    format_reference_cards,
    format_source_context,
)
from memory_machines.utils.format import format_highlight_text  # noqa: E402

INSTRUCTION = ROOT / "memory-machines/memory_machines/arena/instruction/simple.txt"
TIERS = ["T0", "T1", "T2", "T3"]
MAX_TOKENS = 16000

# USD per million tokens (input, output)
PRICES = {
    "claude-sonnet-5-6": (2, 10),
    "claude-sonnet-5-5": (2, 10),
    "claude-sonnet-5": (2, 10),
    "claude-sonnet-4-6": (3, 15),
    "claude-opus-5-6": (4, 20),
    "claude-opus-5-5": (4, 20),
    "claude-haiku-5-5": (0.10, 0.50),
}


class Incomplete(Exception):
    """The response is not a finished answer (refusal, max_tokens, no tier)."""


def cost(model: str, tokens_in: int, tokens_out: int) -> float:
    price_in, price_out = PRICES[model]
    return (tokens_in * price_in + tokens_out * price_out) / 1e6


def load_highlights(limit: int, seed: int, need_article: bool = True) -> list[dict]:
    """Return a shuffled sample. The judge never sees the article, the generator does."""
    df = pd.read_parquet(DATASET)
    if need_article:
        df = df[df["source_url"].map(lambda u: text_path(u).exists())]
    df = df.sample(frac=1, random_state=seed)
    rows = df.head(limit).to_dict("records") if limit else df.to_dict("records")
    for row in rows:
        row["references"] = list(row["references"])
    return rows


def article(url: str) -> str:
    """Same whitespace normalization as memory_machines.arena.generate."""
    text = re.sub(r"\n+", "\n", text_path(url).read_text().strip())
    return re.sub(r" +", " ", text)


def generation_request(row: dict, model: str) -> dict:
    prompt = _GENERATION_FULL_TEXT_REQUEST_TEMPLATE.format(
        title=row["source_meta"]["title"],
        url=row["source_url"],
        author=row["source_meta"]["author"],
        highlight=format_highlight_text(row),
        full_text=article(row["source_url"]),
    )
    return {"model": model, "system": INSTRUCTION.read_text(), "messages": [{"role": "user", "content": prompt}]}


def judge_request(row: dict, references: list[dict], card: str, model: str) -> dict:
    grounded, _ = _load_instructions()
    prompt = grounded.format(
        SOURCE_DESCRIPTION=format_source_context(row),
        RATED_MEMORY_PROMPTS=format_reference_cards(references),
        GENERATED_PROMPT=card,
    )
    return {"model": model, "messages": [{"role": "user", "content": prompt}]}


# Failed attempts of the current call. The SDK retries them without reporting why.
_failed_attempts = contextvars.ContextVar("failed_attempts")


def rate_limit_headers(headers) -> dict:
    return {k: v for k, v in headers.items() if k == "retry-after" or k.startswith("anthropic-ratelimit-")}


async def _note_failed_attempt(response) -> None:
    if response.status_code >= 400:
        _failed_attempts.get().append(
            {"time": now(), "status": response.status_code} | rate_limit_headers(response.headers)
        )


def parse_cards(completion: str) -> list[str]:
    """Upstream parsing, minus remarks after the card.

    parse_memory_prompts only stops at a code fence, a rule or the next "Q.", so
    a closing remark to the user becomes part of the last answer. An answer ends
    at the first blank line that is not followed by a list.
    """
    end = re.compile(r"\n\s*\n(?!\s*(?:[-*\u2022]|\d+[.)])\s)")
    cards = []
    for card in parse_memory_prompts(completion):
        answer = re.search(r"\bA[.:]\s*", card).end()
        cards.append(card[:answer] + end.split(card[answer:], maxsplit=1)[0].rstrip())
    return cards


class Caller:
    def __init__(self, args: argparse.Namespace, run_id: str):
        self.client = AsyncAnthropic(
            max_retries=4,
            http_client=DefaultAsyncHttpxClient(event_hooks={"response": [_note_failed_attempt]}),
        )
        self.semaphore = asyncio.Semaphore(args.concurrency)
        self.effort = args.effort
        self.judge = args.judge
        self.retry_incomplete = args.retry_incomplete
        self.run_id = run_id
        self.responses = load_responses()
        self.spent = 0.0
        self.sent = self.reused = 0
        self.failed_statuses = Counter()

    async def _call(self, request: dict, sample: int, context: dict) -> dict:
        """Return the log record of the response, from the log if it is there."""
        key = call_key(request, sample)
        logged = self.responses.get(key)
        if logged and not (self.retry_incomplete and logged["response"]["stop_reason"] != "end_turn"):
            self.reused += 1
            return logged
        record = {"key": key, "run_id": self.run_id, **context, "sample": sample, "request": request}
        if context["role"] == "generate":
            record["request"] = without_article(request, context["source_url"], article(context["source_url"]))
        async with self.semaphore:
            record["started"] = now()
            record["failed_attempts"] = []
            _failed_attempts.set(record["failed_attempts"])
            start = time.monotonic()
            try:
                raw = await self.client.messages.with_raw_response.create(**request)
                body = await raw.json()
            except APIError as e:
                error = {
                    "type": type(e).__name__,
                    "message": str(e),
                    "status": getattr(e, "status_code", None),
                    "request_id": getattr(e, "request_id", None),
                    "body": e.body,
                }
                self.failed_statuses.update(a["status"] for a in record["failed_attempts"])
                append(CALLS, record | {"seconds": time.monotonic() - start, "response": None, "error": error})
                raise
        usage = body["usage"]
        record |= {
            "seconds": time.monotonic() - start,
            "request_id": raw.request_id,
            "retries": raw.retries_taken,
            "rate_limits": rate_limit_headers(raw.headers),
            "cost_usd": cost(request["model"], usage["input_tokens"], usage["output_tokens"]),
            "response": body,
            "error": None,
        }
        self.failed_statuses.update(a["status"] for a in record["failed_attempts"])
        append(CALLS, record)
        self.responses[key] = record
        self.sent += 1
        self.spent += record["cost_usd"]
        return record

    async def _text(self, request: dict, sample: int, context: dict) -> tuple[str, str]:
        """Return the answer text and the key of its log record."""
        record = await self._call({"max_tokens": MAX_TOKENS, **request}, sample, context)
        response = record["response"]
        if response["stop_reason"] != "end_turn":
            raise Incomplete(f"stop_reason={response['stop_reason']} call={record['key']}")
        return "".join(b["text"] for b in response["content"] if b["type"] == "text"), record["key"]

    async def generate(self, row: dict, model: str) -> tuple[str, str]:
        # Without "display" the logged thinking blocks are empty; the price is the same.
        request = generation_request(row, model) | {
            "thinking": {"type": "adaptive", "display": "summarized"},
            "output_config": {"effort": self.effort},
        }
        return await self._text(request, 0, {"role": "generate", "task_id": row["task_id"], "source_url": row["source_url"]})

    async def grade(self, row: dict, references: list[dict], card: str, sample: int = 0) -> dict:
        # The published judge used a fixed budget of 2,048 thinking tokens.
        # Sonnet 4.6 still accepts that; newer models only think adaptively.
        if self.judge == "claude-sonnet-4-6":
            options = {"thinking": {"type": "enabled", "budget_tokens": 2048}}
        else:
            options = {
                "thinking": {"type": "adaptive", "display": "summarized"},
                "output_config": {"effort": "medium"},
            }
        request = judge_request(row, references, card, self.judge) | options
        text, key = await self._text(request, sample, {"role": "judge", "task_id": row["task_id"]})
        match = re.search(_RESPONSE_TEMPLATE, text)
        if match is None or match.group(1) not in TIERS:
            raise Incomplete(f"no tier in judge response call={key}")
        return {"tier": match.group(1), "reasoning": text, "call": key}


class Run:
    """results/runs/<id>/ with manifest.json, records.jsonl and summary.txt."""

    def __init__(self, args: argparse.Namespace, rows: list[dict]):
        subject = args.model if args.command == "run" else args.judge
        self.id = f"{time.strftime('%Y%m%d-%H%M%S')}_{args.command}_{subject}_n{len(rows)}"
        self.dir = ROOT / "results/runs" / self.id
        self.dir.mkdir(parents=True)
        info = manifest(vars(args), DATASET, rows, text_path)
        (self.dir / "manifest.json").write_text(json.dumps(info, indent=2, ensure_ascii=False))
        self.print(f"run {self.id}")

    def save(self, record: dict) -> dict:
        append(self.dir / "records.jsonl", record)
        return record

    def print(self, line: str) -> None:
        print(line)
        with (self.dir / "summary.txt").open("a") as f:
            f.write(line + "\n")

    def print_totals(self, caller: Caller) -> None:
        if caller.failed_statuses:
            self.print(f"failed attempts by HTTP status: {dict(caller.failed_statuses)}")
        self.print(f"calls: {caller.sent} sent, {caller.reused} reused from the log, cost ${caller.spent:.4f}")


async def estimate(args: argparse.Namespace) -> None:
    rows = load_highlights(args.limit, args.seed)
    client = AsyncAnthropic(max_retries=4)
    semaphore = asyncio.Semaphore(args.concurrency)

    async def count(request: dict) -> int:
        async with semaphore:
            return (await client.messages.count_tokens(**request)).input_tokens

    gen = await asyncio.gather(*[count(generation_request(r, args.model)) for r in rows])
    judge = await asyncio.gather(
        *[count(judge_request(r, r["references"], r["references"][0]["content"], args.judge)) for r in rows]
    )
    cards = args.assume_cards * args.passes
    gen_cost = sum(cost(args.model, n, args.assume_generation_output) for n in gen)
    judge_cost = sum(cost(args.judge, n, args.assume_judge_output) * cards for n in judge)
    print(f"{len(rows)} highlights, generator {args.model}, judge {args.judge}, {args.passes} judge pass(es)")
    print(f"generation input: {sum(gen):,} tokens, largest request {max(gen):,}")
    print(f"estimate: generation ${gen_cost:.2f} + judge ${judge_cost:.2f} = ${gen_cost + judge_cost:.2f}")
    print(
        f"assumes {args.assume_cards} cards per highlight and {args.assume_generation_output}/"
        f"{args.assume_judge_output} output tokens per generation/judge call"
    )


async def run(args: argparse.Namespace) -> None:
    rows = load_highlights(args.limit, args.seed)
    log = Run(args, rows)
    caller = Caller(args, log.id)

    async def process(row: dict) -> dict:
        record = {k: row[k] for k in ("task_id", "source_url", "highlight")}
        try:
            text, key = await caller.generate(row, args.model)
        except (APIError, Incomplete) as e:
            return log.save(record | {"call": None, "completion": None, "cards": [], "errors": [repr(e)]})
        contents = parse_cards(text)
        grades = await asyncio.gather(
            *[caller.grade(row, row["references"], c, p) for c in contents for p in range(args.passes)],
            return_exceptions=True,
        )
        errors = [g for g in grades if isinstance(g, BaseException)]
        for e in errors:
            if not isinstance(e, (APIError, Incomplete)):
                raise e
        cards = []
        for i, content in enumerate(contents):
            own = grades[i * args.passes : (i + 1) * args.passes]
            cards.append({"content": content, "grades": [g for g in own if isinstance(g, dict)]})
        return log.save(
            record | {"call": key, "completion": text, "cards": cards, "errors": [repr(e) for e in errors]}
        )

    records = await tqdm.gather(*[process(r) for r in rows], desc="highlights")

    done = [r for r in records if r["completion"] is not None]
    tiers = Counter(g["tier"] for r in done for c in r["cards"] for g in c["grades"])
    total = sum(tiers.values())
    log.print(f"{len(done)}/{len(records)} highlights, {sum(len(r['cards']) for r in done)} cards, {total} grades")
    log.print("tiers: " + ", ".join(f"{t} {tiers[t]}" for t in TIERS))
    if total:
        log.print(f"usable (T2+T3): {(tiers['T2'] + tiers['T3']) / total:.1%}")
    log.print(f"highlights without a parsed card: {sum(not r['cards'] for r in done)}")
    for r in records:
        for e in r["errors"]:
            log.print(f"failed {r['task_id']} {e}")
    log.print_totals(caller)


async def calibrate(args: argparse.Namespace) -> None:
    """Grade each highlight's held-out card, as in eval_masked_task_tiering."""
    rows = load_highlights(args.limit, args.seed, need_article=False)
    log = Run(args, rows)
    caller = Caller(args, log.id)

    async def process(row: dict) -> dict:
        target = next(r for r in row["references"] if r["test_target"])
        others = [r for r in row["references"] if not r["test_target"]]
        record = {"task_id": row["task_id"], "human": target["tier"], "card": target["content"]}
        try:
            return log.save(record | await caller.grade(row, others, target["content"]) | {"error": None})
        except (APIError, Incomplete) as e:
            return log.save(record | {"tier": None, "error": repr(e)})

    records = await tqdm.gather(*[process(r) for r in rows], desc="cards")

    done = [r for r in records if r["error"] is None]
    matrix = pd.DataFrame(0, index=TIERS, columns=TIERS)
    for r in done:
        matrix.loc[r["human"], r["tier"]] += 1
    log.print("rows: human tier, columns: judge tier")
    log.print(matrix.to_string())
    for name, m in (args.judge, matrix.to_numpy()), ("published Sonnet 4.5", CALIBRATED_JUDGE.confusion_matrix):
        if m.sum():
            verdict = (m[:2, :2].sum() + m[2:, 2:].sum()) / m.sum()
            log.print(f"{name}: same tier {m.trace() / m.sum():.1%}, same usable verdict {verdict:.1%} (n={m.sum()})")
    for r in records:
        if r["error"]:
            log.print(f"failed {r['task_id']} {r['error']}")
    log.print_totals(caller)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["estimate", "run", "calibrate"])
    parser.add_argument("--model", default="claude-sonnet-5-6", choices=PRICES, help="generator")
    parser.add_argument("--judge", default="claude-sonnet-5-6", choices=PRICES)
    parser.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--limit", type=int, default=10, help="number of highlights, 0 for all")
    parser.add_argument("--passes", type=int, default=1, help="judge calls per card")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--retry-incomplete", action="store_true", help="resend calls that stopped early")
    parser.add_argument("--assume-cards", type=float, default=2)
    parser.add_argument("--assume-generation-output", type=int, default=1000)
    parser.add_argument("--assume-judge-output", type=int, default=1500)
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    asyncio.run({"estimate": estimate, "run": run, "calibrate": calibrate}[args.command](args))


if __name__ == "__main__":
    main()
