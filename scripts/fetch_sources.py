"""Download the article behind every grounded highlight and store its full text.

Writes data/sources/<url hash>.txt and data/sources_report.json with one status
per source.

A source is "ok" only if its highlights occur in the extracted text. This
catches paywalls, consent pages and broken extractions.
"""

import argparse
import hashlib
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import httpx
import pandas as pd
import trafilatura
from bs4 import BeautifulSoup
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data/datasets/srs-highlights/data/grounded-00000-of-00001.parquet"
MIN_COVERAGE = 0.8
NGRAM = 20


def text_path(url: str) -> Path:
    return ROOT / "data/sources" / f"{hashlib.sha256(url.encode()).hexdigest()[:16]}.txt"


def letters(text: str) -> str:
    """Letters and digits only, so hyphenation and line breaks do not matter."""
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).lower())


def coverage(highlight: str, text_letters: str) -> float:
    """Share of the highlight's character n-grams that occur in the text."""
    h = letters(highlight)
    n = min(NGRAM, len(h))
    grams = [h[i : i + n] for i in range(len(h) - n + 1)]
    return sum(g in text_letters for g in grams) / len(grams)


def raw_text(html: bytes) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer"]):
        tag.decompose()
    return soup.get_text("\n")


def extractions(response: httpx.Response):
    """Yield (method, text) candidates, cleanest first."""
    if response.content[:5] == b"%PDF-":
        reader = PdfReader(BytesIO(response.content))
        yield "pypdf", "\n".join(page.extract_text() or "" for page in reader.pages)
        return
    html = response.content
    yield "trafilatura", trafilatura.extract(html, include_comments=False) or ""
    yield "trafilatura-recall", trafilatura.extract(html, include_comments=False, favor_recall=True) or ""
    yield "raw-html", raw_text(html)


def fetch(client: httpx.Client, url: str) -> tuple[httpx.Response, str]:
    """Fetch the live page; use the Internet Archive only if the page is gone."""
    try:
        response = client.get(url)
        if response.status_code not in (404, 410):
            response.raise_for_status()
            return response, "live"
    except httpx.ConnectError:
        pass
    response = client.get(f"https://web.archive.org/web/2025id_/{url}")
    response.raise_for_status()
    return response, "archive"


def process(client: httpx.Client, url: str, highlights: list[str]) -> dict:
    result = {"url": url, "highlights": len(highlights)}
    try:
        response, origin = fetch(client, url)
        best = None
        for method, text in extractions(response):
            text_letters = letters(text)
            scores = [coverage(h, text_letters) for h in highlights]
            if best is None or min(scores) > min(best[2]):
                best = (method, text, scores)
            if min(scores) >= MIN_COVERAGE:
                break
    except Exception as e:
        return result | {"status": "failed", "error": f"{type(e).__name__}: {e}".split("\n")[0][:200]}
    method, text, scores = best
    found = sum(s >= MIN_COVERAGE for s in scores)
    result |= {
        "status": "ok" if found == len(scores) else "incomplete",
        "origin": origin,
        "method": method,
        "chars": len(text),
        "found": found,
        "coverage": [round(s, 2) for s in scores],
    }
    out = text_path(url)
    if result["status"] == "ok":
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
    else:
        out.unlink(missing_ok=True)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="fetch sources that are already stored, too")
    args = parser.parse_args()

    report_path = ROOT / "data/sources_report.json"
    old = {r["url"]: r for r in json.loads(report_path.read_text())} if report_path.exists() else {}
    groups = pd.read_parquet(DATASET).groupby("source_url")["highlight"].apply(list)
    todo = {u: h for u, h in groups.items() if args.all or old.get(u, {}).get("status") != "ok"}

    headers = {"User-Agent": "flashcard-arena-fetch/0.1"}
    with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client, ThreadPoolExecutor(6) as pool:
        for r in pool.map(lambda item: process(client, *item), todo.items()):
            old[r["url"]] = r
    report = [old[u] for u in groups.index]
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False))

    ok = [r for r in report if r["status"] == "ok"]
    print(f"{len(ok)}/{len(report)} sources, {sum(r['highlights'] for r in ok)}/{sum(r['highlights'] for r in report)} highlights")
    for r in report:
        if r["status"] != "ok":
            print(r["status"], r["highlights"], r["url"], r.get("error") or f"{r['method']} {r['chars']} chars {r['coverage']}")


if __name__ == "__main__":
    main()
