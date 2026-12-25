# flashcards-testing

Re-evaluates current LLMs on the flashcard arena from *Memory Machines* (Ozzie Kirkby & Andy Matuschak): [report](https://memory-machines.com/report) · [appendix](https://memory-machines.com/appendix) · [code](https://github.com/laddermedia/memory-machines) · [srs-highlights](https://huggingface.co/datasets/laddermedia/srs-highlights) · [srs-prompts](https://huggingface.co/datasets/laddermedia/srs-prompts).

**Setup:** Generators produce flashcards from a highlight and its source article. A judge rates each card from T0 (off-target) to T3 (ready to review) against human-rated references; **usable** = T2 or T3. Primary judge is Sonnet 5.6 (original Sonnet 4.5 is unavailable via API), 1 grade/card. Bracketed ranges are 95% bootstrap CIs over highlights and exclude judge variance.

## Results

### Full set: 176 downloadable highlights (effort: `high`)

| Generator | Cards (/hl) | T0 | T1 | T2 | T3 | Usable | ≥1 usable / hl | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemini 4 Neon (`agy`) | 253 (1.4) | 16 | 65 | 93 | 79 | 68.0% [62, 74] | 85.8% | — |
| Sonnet 5 | 251 (1.4) | 23 | 87 | 91 | 50 | 56.2% [50, 62] | 72.2% | 58.0% |
| Sonnet 5.6 | 418 (2.4) | 56 | 158 | 128 | 76 | 48.8% [44, 54] | 84.1% | — |

- **Gemini 4 Neon vs. Sonnet 5 / 5.6:** +11.8 pp [5.0, 18.6] usable rate and +13.6 pp [6.8, 20.5] highlight coverage over Sonnet 5 at the same card volume (0.46 vs. 0.62 unusable/hl). Over Sonnet 5.6: +19.2 pp [12.7, 25.9] usable rate and matching coverage (+1.7 pp [−4.5, 8.0]) with under half the unusable cards (0.46 vs. 1.22/hl). Equal-count deltas: +11.3 pp [4.6, 18.1] vs. Sonnet 5, +9.1 pp [2.3, 15.9] vs. Sonnet 5.6. Under the report's `CALIBRATED_JUDGE` penalty formula: 80W–39L–57T vs. Sonnet 5, 110W–26L–40T vs. Sonnet 5.6. Ran via `agy` (subscription CLI; minor prompt/tool-schema overhead, 0 tool calls).
- **Sonnet 5.6 vs. 5:** +11.9 pp [4.5, 19.3] highlight coverage, −7.4 pp [−13.4, −1.1] per-card usable rate, and 2× unusable cards/hl (1.22 vs. 0.62). Equal-count usable rate is 57.7% for both; under `CALIBRATED_JUDGE`, 5.6 goes 56W–96L–24T.
- **Baseline:** Sonnet 5 (56.2%) is close to its published 58.0%, on a different judge and highlight subset.

### Prefix: first 33 highlights (effort: `high`)

Same highlight order. Gemini 4 Neon and Helium (`agy`), GPT-6 / GPT-6.3 Astra (`codex`), and Opus 5.6 / Fable 5.2 (`claude`) ran through subscription CLIs (minor prompt/tool-schema overhead, 0 tool calls). **Eq. vs.** = usable-rate delta (pp) truncated to the smaller card count per highlight.

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Eq. vs. 5 | Eq. vs. 5.6 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Gemini 4 Neon | 45 | 3 | 10 | 15 | 17 | 71.1% [60, 82] | | |
| GPT-6.3 Astra | 55 | 3 | 19 | 18 | 15 | 60.0% [48, 73] | +2.3 [−14, 18] | +9.3 [−4, 24] |
| Gemini Helium | 50 | 5 | 16 | 16 | 13 | 58.0% [44, 73] | +2.3 [−11, 16] | +8.0 [−6, 25] |
| GPT-6 Astra | 50 | 4 | 18 | 11 | 17 | 56.0% [46, 68] | +0.0 [−17, 17] | +8.0 [−2, 21] |
| Sonnet 5 | 49 | 4 | 19 | 20 | 6 | 53.1% [40, 65] | | |
| Opus 5.6 | 70 | 10 | 23 | 21 | 16 | 52.9% [43, 63] | +2.2 [−13, 18] | +9.1 [−2, 19] |
| Sonnet 5.6 | 78 | 13 | 30 | 24 | 11 | 44.9% [33, 58] | | |
| Fable 5.2 | 86 | 13 | 36 | 22 | 15 | 43.0% [34, 54] | −4.2 [−19, 11] | −1.4 [−13, 9] |

- GPT-6.3 Astra, Gemini Helium, GPT-6 Astra, Opus 5.6, and Fable 5.2 are indistinguishable from either Sonnet on 33 highlights; at equal card counts, they trail Gemini 4 Neon by 9.1 pp [−25, 7] (GPT-6.3 Astra), 13.3 pp [−28, 2] (Opus 5.6), 13.6 pp [−27, 0] (Helium), and 17.8 pp [−29, −7] (Fable 5.2).
- Opus 5.6 writes 2.1 cards/hl; 87.9% of highlights get at least one usable card (Gemini 4 Neon: 84.8%), at 1.00 vs. 0.39 unusable cards/hl.
- Fable 5.2 writes the most cards (2.6/hl) and the most unusable ones (1.48/hl), with 81.8% highlight coverage; at equal card counts it trails Opus 5.6 by 10.1 pp [−21, 0].
- Both Sonnets score lower on this prefix than on all 176 highlights; rates are not comparable across tables.

## Judge Checks

### Human calibration (held-out human-rated cards)

| Judge | Cards | Exact tier | Usable verdict | API cost / card |
|---|---:|---:|---:|---:|
| Gemini Helium (`agy`, `high`) | 100 | 58.0% | 85.0% | ~$0.039 |
| Gemini 4 Neon (`agy`, `high`) | 100 | 55.0% | 84.0% | ~$0.102 |
| GPT-6.2-Sol (`codex`, `high`) | 100 | 51.0% | 82.0% | ~$0.011 |
| Sonnet 5.6 (`medium`) | 100 | 49.0% | 84.0% | $0.017 |
| GPT-6 Luna (`codex`, `high`) | 100 | 25.0% | 70.0% | ~$0.0006 |
| Published Sonnet 4.5 (report) | 286 | 49.0% | 80.4% | — |

All five 100-card runs grade the same held-out cards (0 tool calls). GPT-6 Luna is significantly worse than every other judge on both metrics (vs. Sonnet 5.6: −24.0 pp [−34.0, −15.0] exact, −14.0 pp [−23.0, −6.0] usable verdict) and grades 0.55 tiers too high on average. Among the other four, Gemini Helium beats Sonnet 5.6 on exact tier by +9.0 pp [1.0, 17.0]; all other exact-tier gaps (Helium vs. GPT-6.2-Sol +7.0 pp [−2.0, 16.0], Gemini 4 Neon vs. Helium −3.0 pp [−11.0, 5.0], vs. Sonnet 5.6 +6.0 pp [−3.0, 15.0]) and all usable-verdict gaps are not significant. API costs use logged token counts at standard paid API rates without caching: Gemini Helium at $1.50/$7.50 per 1M in/out tokens (avg 2,880 in + 4,609 out incl. 3,583 thinking tokens, $3.89 / 100 cards; ran via `agy`), Gemini 4 Neon at $3/$15 (avg 2,880 in + 6,204 out incl. 5,282 thinking tokens, $10.17 / 100 cards; ran via `agy`), GPT-6.2-Sol at $2/$10 (avg 5,003 in + 82 out, $1.08 / 100 cards; ran via `codex`), GPT-6 Luna at $0.10/$0.50 (avg 4,861 in + 199 out, $0.06 / 100 cards; ran via `codex`), and Sonnet 5.6 at $2/$10 (avg 3,656 in + 945 out, $1.68 / 100 cards).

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

# CLI generators (only grading is paid; --cards 0 runs all highlights)
uv run scripts/cli_run.py generate --via codex --cards 50
uv run scripts/cli_run.py grade --via codex --run <run id> --budget 1
uv run scripts/cli_run.py generate --via claude --highlights 33   # login from ~/.privclaude
uv run scripts/cli_run.py regrade --run <run id> --model gemini-helium-high --cards 50
uv run scripts/cli_run.py calibrate --via codex --model gpt-6.2-sol --cards 100
```

API calls are logged and cached in `results/calls.jsonl`, so repeated calls are free. Source articles appear there only as URL and hash ([sources_report.json](data/sources_report.json)).
