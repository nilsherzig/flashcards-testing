# flashcards-testing

Re-evaluates current LLMs on the flashcard arena from *Memory Machines* (Ozzie Kirkby & Andy Matuschak): [report](https://memory-machines.com/report) · [appendix](https://memory-machines.com/appendix) · [code](https://github.com/laddermedia/memory-machines) · [srs-highlights](https://huggingface.co/datasets/laddermedia/srs-highlights) · [srs-prompts](https://huggingface.co/datasets/laddermedia/srs-prompts).

**Setup:** Generators produce flashcards from a highlight and its source article. A judge rates each card from T0 (off-target) to T3 (ready to review) against human-rated references; **usable** = T2 or T3. Primary judge is Sonnet 5.6 (original Sonnet 4.5 is unavailable via API), 1 grade/card. Bracketed ranges are 95% bootstrap CIs over highlights and exclude judge variance.

## Results

### Full set: 176 downloadable highlights (effort: `high`)

| Generator | Cards (/hl) | T0 | T1 | T2 | T3 | Usable | ≥1 usable / hl | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Sonnet 5 | 251 (1.4) | 23 | 87 | 91 | 50 | 56.2% [50, 62] | 72.2% | 58.0% |
| Sonnet 5.6 | 418 (2.4) | 56 | 158 | 128 | 76 | 48.8% [44, 54] | 84.1% | — |

- **Sonnet 5.6 vs. 5:** +11.9 pp [4.5, 19.3] highlight coverage, −7.4 pp [−13.6, −1.2] per-card usable rate, and 2× unusable cards/hl (1.2 vs. 0.6). Truncated to equal card counts per highlight, both score 57.7% usable. Under the report's unusable-card penalty formula: 52W–89L–35T for Sonnet 5.6.
- **Baseline:** Sonnet 5 (56.2%) is close to its published 58.0%, on a different judge and highlight subset.

### Prefixes: 67 and 33 highlights (effort: `high`)

Same highlight order. Gemini 4 Neon and Helium (`agy`) and GPT-6 Astra (`codex`) ran through subscription CLIs (minor prompt/tool-schema overhead, 0 tool calls). **Eq. vs.** = usable-rate delta (pp) truncated to the smaller card count per highlight.

**67 highlights:**

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Eq. vs. 5 | Eq. vs. 5.6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemini 4 Neon | 100 | 5 | 25 | 40 | 30 | 70.0% [60, 80] | +17.2 [6, 29] | +14.0 [2, 27] |
| Sonnet 5 | 101 | 8 | 44 | 36 | 13 | 48.5% [40, 58] | | |
| Sonnet 5.6 | 172 | 27 | 70 | 53 | 22 | 43.6% [36, 52] | | |

**First 33 highlights:**

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Eq. vs. 5 | Eq. vs. 5.6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemini 4 Neon | 45 | 3 | 10 | 15 | 17 | 71.1% [60, 82] | | |
| Gemini Helium | 50 | 5 | 16 | 16 | 13 | 58.0% [44, 73] | +2.3 [−11, 16] | +8.0 [−6, 25] |
| GPT-6 Astra | 50 | 4 | 18 | 11 | 17 | 56.0% [46, 68] | +0.0 [−17, 17] | +8.0 [−2, 21] |
| Sonnet 5 | 49 | 4 | 19 | 20 | 6 | 53.1% [40, 65] | | |
| Sonnet 5.6 | 78 | 13 | 30 | 24 | 11 | 44.9% [33, 58] | | |

- Gemini 4 Neon scores higher than both Sonnets on 67 highlights. On 33 highlights, Gemini Helium and GPT-6 Astra are indistinguishable from either Sonnet; at equal card counts, Helium trails Neon by 13.6 pp [−27, 0].
- Both Sonnets score lower on these prefixes than on all 176 highlights; rates are not comparable across tables.

## Judge Checks

- **Human calibration:** Sonnet 5.6 matches human usable/unusable labels on 75% of 40 cards.

### Sonnet 5.6 vs. Sonnet 4.6 (10 highlights, effort: `medium`)

| Generator | Cards | Usable (5.6 / 4.6) | Mean tier (5.6 / 4.6) |
|---|---:|---:|---:|
| Sonnet 4.6 | 13 | 53.8% / 61.5% | 1.69 / 1.46 |
| Sonnet 5 | 16 | 62.5% / 62.5% | 1.69 / 1.44 |
| Sonnet 5.6 | 19 | 57.9% / 57.9% | 1.74 / 1.42 |
| Opus 5.6 | 18 | 50.0% / 61.1% | 1.61 / 1.50 |

Too small to rank generators. 55/66 usable agreement; Sonnet 5.6 assigns higher mean tiers to all models (+0.11–0.25 others, +0.32 self) and ranks Sonnet 5.6 above Opus 5.6 where Sonnet 4.6 does not, so small self-preference bias is not ruled out.

### Sonnet 5.6 vs. Gemini Helium (50 cards, 24 highlights)

First 50 cards from Sonnet 5.6's 176-highlight run, regraded by Gemini Helium (`high` via `agy`).

| Judge | T0 | T1 | T2 | T3 | Usable |
|---|---:|---:|---:|---:|---:|
| Sonnet 5.6 | 8 | 19 | 16 | 7 | 46% |
| Gemini Helium | 12 | 18 | 19 | 1 | 40% |

43/50 usable agreement, 34/50 exact tier; disagreements: Helium stricter 14×, looser 2×; usable delta −6 pp [−19, 7] (not significant). Self-preference remains open because Helium graded no other generators.

## Usage

Requires [uv](https://docs.astral.sh/uv/) and `ANTHROPIC_API_KEY` in `.env`.

```bash
git submodule update --init
uv sync
curl -fL --create-dirs -o data/datasets/srs-highlights/data/grounded-00000-of-00001.parquet \
  https://huggingface.co/datasets/laddermedia/srs-highlights/resolve/main/data/grounded-00000-of-00001.parquet
uv run scripts/fetch_sources.py
uv run scripts/arena.py estimate --limit 10   # free
uv run scripts/arena.py run --limit 10        # paid

# CLI generators (only grading is paid)
uv run scripts/cli_run.py generate --via codex --cards 50
uv run scripts/cli_run.py grade --via codex --run <run id> --budget 1
uv run scripts/cli_run.py regrade --run <run id> --model gemini-helium-high --cards 50
```

API calls are logged and cached in `results/calls.jsonl`, so repeated calls are free. Source articles appear there only as URL and hash ([sources_report.json](data/sources_report.json)).
