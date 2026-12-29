"""Checks the reader's answer with ordinary code. No AI here.

Usage: 2-check-facts.py ANSWER DOCS_FOLDER DOCS_LINK FACTS_OUT

Every fact must have the right shape, and its quote must really be on the page.
Only the checked values are passed on. The quotes stay behind, so text from the
docs never reaches the second agent.
"""
import json
import re
import sys
from pathlib import Path

SHAPE = {
    "image": r"[a-z0-9]+([._/-][a-z0-9]+)*(:[A-Za-z0-9_.-]+)?",
    "port": r"[1-9][0-9]{1,4}",
    "health_path": r"/[A-Za-z0-9/_.-]*",
    "volume": r"/[A-Za-z0-9/_.-]+",
}
USES = {"config", "data", "cache", "media"}


def squash(text):
    return " ".join(text.split())


def tidy(text):
    """Make text from the docs safe to show in the summary table."""
    return re.sub(r"[`|<>\[\]]", " ", squash(str(text)))[:200]


def problem_with(kind, fact, docs):
    """Return what is wrong with a fact, or None if it checks out."""
    value, quote = str(fact["value"]), squash(fact["quote"])
    if not re.fullmatch(SHAPE[kind], value) or ".." in value:
        return "the value has the wrong shape"
    if kind == "port" and int(value) > 65535:
        return "that isn't a real port"
    page = (docs / fact["file"]).resolve()
    if not page.is_relative_to(docs) or page.suffix not in {".md", ".mdx"} or not page.is_file():
        return "that page doesn't exist in the docs"
    if not 5 <= len(quote) <= 500 or quote not in squash(page.read_text(errors="replace")):
        return "the quote isn't on that page"
    if value not in quote:
        return "the quote doesn't contain the value"
    return None


def check(answer, docs):
    """Return (rows for the summary, checked facts, number of problems)."""
    rows, facts, bad = [], {"volumes": []}, 0
    found = [(k, answer[k]) for k in ("image", "port", "health_path")]
    found += [("volume", v) for v in answer["volumes"]]
    for kind, fact in found:
        if fact is None:
            rows.append((kind, "", "MISSING: the docs don't say", "", ""))
            bad += 1
            continue
        fact["file"] = fact["file"].removeprefix("./").removeprefix("docs/")
        problem = problem_with(kind, fact, docs)
        if kind == "volume" and fact["use"] not in USES:
            problem = "unknown use"
        rows.append((kind, fact["value"], "REJECTED: " + problem if problem else "ok", fact["quote"], fact["file"]))
        if problem:
            bad += 1
        elif kind == "volume":
            facts["volumes"].append({"path": fact["value"], "use": fact["use"]})
        else:
            facts[kind] = fact["value"]
    return rows, facts, bad


def main(answer_file, docs_folder, link, out):
    result = json.loads(Path(answer_file).read_text())
    answer = result.get("structured_output")
    if result.get("is_error") or not answer:
        sys.exit("::error::The reader gave no usable answer: " + tidy(result.get("result", "")))
    rows, facts, bad = check(answer, Path(docs_folder).resolve())
    print("## What the reader found\n")
    print("| Fact | Value | Check | Quote |\n|---|---|---|---|")
    for kind, value, verdict, quote, file in rows:
        source = f"[{tidy(quote)}]({link}/{file})" if verdict == "ok" else tidy(quote)
        print(f"| {kind} | `{tidy(value)}` | {verdict} | {source} |")
    if answer["suspicious"]:
        print("\n**The reader flagged something suspicious:** " + tidy(answer["suspicious"]))
    print(f"\nTurns: {result.get('num_turns')}. Estimated cost: ${result.get('total_cost_usd', 0):.2f}")
    if bad:
        print(f"\n**Stopped: {bad} fact(s) missing or rejected.** Nothing was passed on.")
        sys.exit(1)
    Path(out).write_text(json.dumps(facts, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
