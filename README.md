# flashcards-testing

Reruns the arena of **Memory Machines: Can LLMs create lasting flashcards from
readers' highlights?** by Ozzie Kirkby and Andy Matuschak with current models. A model turns a highlight and its article into flashcards; a judge
model grades each card from T0 (off-target) to T3 (ready to review) against
human-rated cards.

Original work: [report](https://memory-machines.com/report) ·
[appendix](https://memory-machines.com/appendix) ·
[code](https://github.com/laddermedia/memory-machines) ·
[srs-highlights](https://huggingface.co/datasets/laddermedia/srs-highlights) ·
[srs-prompts](https://huggingface.co/datasets/laddermedia/srs-prompts)

## Results

"Usable" means T2 or T3.

### 176 highlights

All highlights whose article could be downloaded, effort `high`, judge Sonnet
5.6, one grade per card. Brackets are 95% bootstrap intervals over highlights.

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Highlights with a usable card | Usable in the report |
|---|---|---|---|---|---|---|---|---|
| Sonnet 5 | 251 | 23 | 87 | 91 | 50 | 56.2% [50, 62] | 72.2% | 58.0% |
| Sonnet 5.6 | 418 | 56 | 158 | 128 | 76 | 48.8% [44, 54] | 84.1% | not tested |

**Baseline:** Sonnet 5 lands close to its published value, although the judge
and the set of highlights differ. One model does not show whether the ranking of
models would match too.

**Sonnet 5.6 vs. Sonnet 5:** Sonnet 5.6 writes more cards (2.4 instead of 1.4 per
highlight), and a smaller share of them is usable (-7.4 points [-13.6, -1.2]). It
yields a usable card for more highlights (+11.9 points [4.5, 19.3]), but also
twice as many unusable cards to reject (1.2 instead of 0.6 per highlight). The
report's score penalizes unusable cards; by its formula Sonnet 5.6 wins 52
highlights, loses 89 and ties 35. The lower share comes from the additional
cards: with equally many cards per highlight, both models reach 57.7%.

### Gemini 4 Neon and GPT-6 Astra

Smaller samples from the start of the same highlight order, effort `high`, judge
Sonnet 5.6. Each table compares the models on identical highlights. "Equal count"
is the lead of the model over Sonnet 5 / Sonnet 5.6 in points when both keep
only their first n cards per highlight, n being the smaller number of the two.

67 highlights:

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Equal count vs. 5 | Equal count vs. 5.6 |
|---|---|---|---|---|---|---|---|---|
| Gemini 4 Neon | 100 | 5 | 25 | 40 | 30 | 70.0% [60, 80] | +17.2 [6, 29] | +14.0 [2, 27] |
| Sonnet 5 | 101 | 8 | 44 | 36 | 13 | 48.5% [40, 58] | | |
| Sonnet 5.6 | 172 | 27 | 70 | 53 | 22 | 43.6% [36, 52] | | |

The first 33 of them:

| Generator | Cards | T0 | T1 | T2 | T3 | Usable | Equal count vs. 5 | Equal count vs. 5.6 |
|---|---|---|---|---|---|---|---|---|
| GPT-6 Astra | 50 | 4 | 18 | 11 | 17 | 56.0% [46, 68] | +0.0 [-17, 17] | +8.0 [-2, 21] |
| Gemini 4 Neon | 45 | 3 | 10 | 15 | 17 | 71.1% [60, 82] | | |
| Sonnet 5 | 49 | 4 | 19 | 20 | 6 | 53.1% [40, 65] | | |
| Sonnet 5.6 | 78 | 13 | 30 | 24 | 11 | 44.9% [33, 58] | | |

Gemini 4 Neon beats both Sonnets here. GPT-6 Astra cannot be told apart from
them. The intervals do not include the noise of the judge, which graded each
card once. Sonnet scores lower on these highlights than on all 176, so the
numbers do not transfer to the table above.

Both models ran through subscription CLIs, `agy` and `codex`, not through an API.
The CLIs add a little text and tool definitions to the prompt; no tool was called.

### 10 highlights, two judges


Effort `medium`, one grade per card and judge. The sample is too small to rank
the models.

| Generator | Cards | Usable, judge Sonnet 5.6 | Usable, judge Sonnet 4.6 | Mean tier (5.6 / 4.6) |
|---|---|---|---|---|
| Sonnet 4.6 | 13 | 53.8% | 61.5% | 1.69 / 1.46 |
| Sonnet 5 | 16 | 62.5% | 62.5% | 1.69 / 1.44 |
| Sonnet 5.6 | 19 | 57.9% | 57.9% | 1.74 / 1.42 |
| Opus 5.6 | 18 | 50.0% | 61.1% | 1.61 / 1.50 |

**Does Sonnet 5.6 favor its own cards?** Not clearly. It gives higher tiers than
Sonnet 4.6 to every generator, by 0.11 to 0.25 for the others and 0.32 for
itself. Both judges find the same share of its cards usable. A small bias
remains possible: Sonnet 5.6 ranks itself above Opus 5.6, Sonnet 4.6 does not.
The judges agree on usable or not for 55 of 66 cards.

On 40 human-rated cards, Sonnet 5.6 matched the human usable/unusable verdict
75% of the time. The original judge, Sonnet 4.5, is not available in the API.

## Run

Needs [uv](https://docs.astral.sh/uv/) and `ANTHROPIC_API_KEY=...` in `.env`.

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
```

`results/calls.jsonl` logs every API call and serves as a cache, so repeated
requests cost nothing. Articles are third-party texts and appear there only as
URL and hash; [sources_report.json](data/sources_report.json) lists them.
