# flashcards-testing

Re-evaluates current LLMs on the flashcard arena from **Memory Machines: Can LLMs create lasting flashcards from readers' highlights?** by Ozzie Kirkby and Andy Matuschak. Each generator turns a highlight and its source article into flashcards, and a judge model scores every card from T0 (off-target) to T3 (ready to review) against human-rated cards. Throughout, **usable** means T2 or T3.

Original work: [report](https://memory-machines.com/report) · [appendix](https://memory-machines.com/appendix) · [code](https://github.com/laddermedia/memory-machines) · [srs-highlights](https://huggingface.co/datasets/laddermedia/srs-highlights) · [srs-prompts](https://huggingface.co/datasets/laddermedia/srs-prompts)

## Summary

- **Sonnet 5.6 vs. Sonnet 5 (176 highlights):** Sonnet 5.6 writes more cards per highlight (2.4 vs. 1.4), reaching a usable card on more highlights (+11.9 points [4.5, 19.3]) at a lower per-card usable rate (-7.4 points [-13.6, -1.2]) and twice as many unusable cards to reject (1.2 vs. 0.6). At equal card counts per highlight, both reach 57.7%.
- **Gemini 4 Neon, Gemini Helium and GPT-6 Astra (smaller subsets):** On 67 highlights, Gemini 4 Neon beats both Sonnets; on the first 33, Gemini Helium and GPT-6 Astra cannot be told apart from them. All three ran via subscription CLIs (`agy`, `codex`) rather than an API, and Sonnet scores lower on these subsets than on all 176 highlights.
- **Judge caveats:** Each card was graded once (primarily by Sonnet 5.6, because the original Sonnet 4.5 judge is not available in the API), so bootstrap intervals exclude judge noise. Follow-up checks with Sonnet 4.6 and Gemini Helium leave a small self-preference open.

## Arena Results

Bracketed ranges are 95% bootstrap intervals over highlights and do not capture judge noise (one grade per card).

### All 176 downloadable highlights (Sonnet 5 vs. Sonnet 5.6)

Includes every highlight whose source article could be downloaded, run at effort `high` with judge Sonnet 5.6.

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Highlights with a usable card | Usable in the report |
|---|---|---|---|---|---|---|---|---|
| Sonnet 5 | 251 | 23 | 87 | 91 | 50 | 56.2% [50, 62] | 72.2% | 58.0% |
| Sonnet 5.6 | 418 | 56 | 158 | 128 | 76 | 48.8% [44, 54] | 84.1% | not tested |

- **Baseline check:** Sonnet 5 lands close to its published 58.0% despite a different judge and highlight set, though matching on one model does not establish whether model rankings would also match.
- **Volume vs. precision:** Sonnet 5.6's lower usable share comes from its extra cards—when limited to equally many cards per highlight, both models score 57.7%. Under the original report's formula, which penalizes unusable cards, Sonnet 5.6 wins 52 highlights, loses 89, and ties 35.

### Smaller subsets (Gemini 4 Neon, Gemini Helium and GPT-6 Astra)

Taken from the start of the same highlight order at effort `high`, judged once per card by Sonnet 5.6. Each table compares models on identical highlights. **Equal count** is the point lead over Sonnet 5 or Sonnet 5.6 when both models keep only their first *n* cards per highlight (*n* being the smaller count of the two).

67 highlights:

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Equal count vs. 5 | Equal count vs. 5.6 |
|---|---|---|---|---|---|---|---|---|
| Gemini 4 Neon | 100 | 5 | 25 | 40 | 30 | 70.0% [60, 80] | +17.2 [6, 29] | +14.0 [2, 27] |
| Sonnet 5 | 101 | 8 | 44 | 36 | 13 | 48.5% [40, 58] | | |
| Sonnet 5.6 | 172 | 27 | 70 | 53 | 22 | 43.6% [36, 52] | | |

First 33 of those 67 highlights:

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Equal count vs. 5 | Equal count vs. 5.6 |
|---|---|---|---|---|---|---|---|---|
| GPT-6 Astra | 50 | 4 | 18 | 11 | 17 | 56.0% [46, 68] | +0.0 [-17, 17] | +8.0 [-2, 21] |
| Gemini Helium | 50 | 5 | 16 | 16 | 13 | 58.0% [44, 73] | +2.3 [-11, 16] | +8.0 [-6, 25] |
| Gemini 4 Neon | 45 | 3 | 10 | 15 | 17 | 71.1% [60, 82] | | |
| Sonnet 5 | 49 | 4 | 19 | 20 | 6 | 53.1% [40, 65] | | |
| Sonnet 5.6 | 78 | 13 | 30 | 24 | 11 | 44.9% [33, 58] | | |

- Gemini 4 Neon outperforms both Sonnets on these highlights, while Gemini Helium and GPT-6 Astra cannot be told apart from either Sonnet.
- At equal card counts, Gemini Helium trails Gemini 4 Neon by 13.6 points [-27, 0], which is just short of significant.
- Both Sonnets score lower here than across all 176 highlights, so these percentages do not transfer to the full table.
- Gemini 4 Neon and Gemini Helium (`agy`) and GPT-6 Astra (`codex`) ran through subscription CLIs instead of an API; those CLIs add a little text and tool definitions to the prompt, though no tool was called.

## Judge Checks

Because the original judge (Sonnet 4.5) is unavailable in the API, Sonnet 5.6 served as the primary judge. On 40 human-rated cards, Sonnet 5.6 agreed with the human usable/unusable verdict 75% of the time.

### Sonnet 5.6 vs. Sonnet 4.6 (10 highlights)

Run at effort `medium`, one grade per card and judge. This sample is too small to rank generators.

| Generator | Cards | Usable, judge Sonnet 5.6 | Usable, judge Sonnet 4.6 | Mean tier (5.6 / 4.6) |
|---|---|---|---|---|
| Sonnet 4.6 | 13 | 53.8% | 61.5% | 1.69 / 1.46 |
| Sonnet 5 | 16 | 62.5% | 62.5% | 1.69 / 1.44 |
| Sonnet 5.6 | 19 | 57.9% | 57.9% | 1.74 / 1.42 |
| Opus 5.6 | 18 | 50.0% | 61.1% | 1.61 / 1.50 |

The two judges agree on usability for 55 of 66 cards. It is not clear that Sonnet 5.6 favors its own cards: both judges find the same share of its cards usable, and Sonnet 5.6 assigns higher mean tiers than Sonnet 4.6 to every generator (by 0.11 to 0.25 for others and 0.32 for itself). Still, a small bias remains possible because Sonnet 5.6 ranks itself above Opus 5.6 whereas Sonnet 4.6 does not.

### Sonnet 5.6 vs. Gemini Helium (50 cards)

Gemini Helium (`high`, via `agy`) regraded the first 50 cards (24 highlights) from Sonnet 5.6's 176-highlight run.

| Judge | T0 | T1 | T2 | T3 | Usable |
|---|---|---|---|---|---|
| Sonnet 5.6 | 8 | 19 | 16 | 7 | 46% |
| Gemini Helium | 12 | 18 | 19 | 1 | 40% |

The judges agree on usability for 43 of 50 cards and on the exact tier for 34; when they disagree, Helium is stricter 14 times and more lenient twice. The usable-share gap (-6 points [-19, 7]) is not significant. A judge from another vendor therefore does not rate Sonnet 5.6's cards higher than Sonnet 5.6 does, but whether Sonnet 5.6 favors itself remains open because Helium graded no other generators.

## Setup and Usage

Requires [uv](https://docs.astral.sh/uv/) and `ANTHROPIC_API_KEY=...` in `.env`.

```bash
git submodule update --init
uv sync
curl -fL --create-dirs -o data/datasets/srs-highlights/data/grounded-00000-of-00001.parquet \
  https://huggingface.co/datasets/laddermedia/srs-highlights/resolve/main/data/grounded-00000-of-00001.parquet
uv run scripts/fetch_sources.py
uv run scripts/arena.py estimate --limit 10   # free
uv run scripts/arena.py run --limit 10        # paid

# through a logged-in CLI, only the grading is paid
uv run scripts/cli_run.py generate --via codex --cards 50
uv run scripts/cli_run.py grade --via codex --run <run id> --budget 1
uv run scripts/cli_run.py regrade --run <run id> --model gemini-helium-high --cards 50
```

All API calls are logged and cached in `results/calls.jsonl`, so repeated requests cost nothing. Because articles are third-party texts, they appear there only as a URL and hash; [sources_report.json](data/sources_report.json) lists them.
