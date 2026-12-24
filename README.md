# flashcards-testing

Reruns the arena of **Memory Machines: Can LLMs create lasting flashcards from
readers' highlights?** by Ozzie Kirkby and Andy Matuschak with current Claude
models. A model turns a highlight and its article into flashcards; a judge
model grades each card from T0 (off-target) to T3 (ready to review) against
human-rated cards.

Original work: [report](https://memory-machines.com/report) ·
[appendix](https://memory-machines.com/appendix) ·
[code](https://github.com/laddermedia/memory-machines) ·
[srs-highlights](https://huggingface.co/datasets/laddermedia/srs-highlights) ·
[srs-prompts](https://huggingface.co/datasets/laddermedia/srs-prompts)

## Results

10 highlights, effort `medium`, one grade per card and judge. "Usable" means T2
or T3. The sample is too small to rank the models.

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
75% of the time. The original judge, Sonnet 4.5, is not available in the API, so
these numbers are not comparable with the published leaderboard.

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
```

`results/calls.jsonl` logs every API call and serves as a cache, so repeated
requests cost nothing. Articles are third-party texts and appear there only as
URL and hash; [sources_report.json](data/sources_report.json) lists them.
