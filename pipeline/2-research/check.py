"""Stage 2 check: is every fact really in the documentation?

Usage: check.py ANSWER FOUND DOCS_FOLDER DOCS_LINK FACTS_OUT

Only checked values are passed on. The quotes stay behind, so text from the docs
never reaches the later agents.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from common import answer_from, stop, tidy  # noqa: E402

SHAPE = {
    "port": r"[1-9][0-9]{1,4}",
    "health_path": r"/[A-Za-z0-9/_.-]*",
    "volume": r"/[A-Za-z0-9/_.-]+",
    "setting": r"[A-Za-z_][A-Za-z0-9_]{1,60}",
    "needs": r"[A-Za-z0-9][A-Za-z0-9 ._-]{1,40}",
}
MUST_HAVE = ("port", "health_path")


def squash(text):
    return " ".join(text.split())


def problem_with(kind, fact, docs):
    """What is wrong with a fact, or None if it checks out."""
    quote = squash(fact["quote"])
    value = str(fact.get("value", ""))
    if kind in SHAPE and (not re.fullmatch(SHAPE[kind], value) or ".." in value):
        return "the value has the wrong shape"
    if kind == "port" and int(value) > 65535:
        return "that isn't a real port"
    page = (docs / fact["file"].removeprefix("./").removeprefix("docs/")).resolve()
    if not page.is_file():
        page = (docs / fact["file"]).resolve()
    if not page.is_relative_to(docs) or page.suffix not in {".md", ".mdx"} or not page.is_file():
        return "that page doesn't exist in the docs"
    if not 5 <= len(quote) <= 600 or quote not in squash(page.read_text(errors="replace")):
        return "the quote isn't on that page"
    if value not in quote:
        return "the quote doesn't contain the value"
    example = fact.get("example")
    if example is not None and (example not in quote or not re.fullmatch(r"[\w./:@ -]{1,100}", example)):
        return "the example value isn't in the quote"
    return None


def check(answer, docs):
    """Return (rows for the summary, facts to pass on, reasons to stop)."""
    rows, reasons = [], []
    facts = {"volumes": [], "settings": [], "secrets": []}
    found = [(k, answer[k]) for k in ("port", "health_path")]
    found += [("volume", v) for v in answer["volumes"]] + [("setting", v) for v in answer["settings"]]
    found += [("needs", v) for v in answer["needs"]]
    found += [(k, answer[k]) for k in ("internet", "backup", "upgrades")]
    for kind, fact in found:
        if fact is None:
            rows.append((kind, "", "not in the docs", "", ""))
            if kind in MUST_HAVE:
                reasons.append(f"the docs don't give the {kind.replace('_', ' ')}")
            continue
        problem = problem_with(kind, fact, docs)
        value = fact.get("value", "")
        rows.append((kind, value, f"REJECTED: {problem}" if problem else "ok", fact["quote"], fact["file"]))
        if problem:
            reasons.append(f"{kind} {tidy(value)}: {problem}")
        elif kind == "volume":
            facts["volumes"].append({"path": value, "use": fact["use"]})
        elif kind == "setting" and fact["secret"]:
            facts["secrets"].append(value)
        elif kind == "setting":
            if fact["example"] is None:
                reasons.append(f"the app needs {tidy(value)}, but the docs give no value to use")
            facts["settings"].append({"name": value, "value": fact["example"]})
        elif kind == "needs":
            reasons.append(f"it needs {tidy(value)} running next to it, which this pipeline can't set up yet")
        elif kind in MUST_HAVE:
            facts[kind] = value
    paths = [v["path"] for v in facts["volumes"]]
    if len(paths) != len(set(paths)):
        reasons.append("the same folder is listed twice")
    facts["internet"] = answer["internet"] is not None
    return rows, facts, reasons


def main(answer_file, found_file, docs_folder, link, out):
    answer, cost = answer_from(answer_file)
    rows, facts, reasons = check(answer, Path(docs_folder).resolve())
    print("## 2. Research: what the app needs\n")
    print("| Fact | Value | Check | Quote from the docs |\n|---|---|---|---|")
    for kind, value, verdict, quote, file in rows:
        source = f"[{tidy(quote)}]({link}/{tidy(file).replace(' ', '%20')})" if verdict == "ok" else tidy(quote)
        print(f"| {kind.replace('_', ' ')} | {f'`{tidy(value)}`' if value else ''} | {verdict} | {source} |")
    if answer["suspicious"]:
        print("\n**The agent flagged something suspicious:** " + tidy(answer["suspicious"], 400))
    print(cost)
    if reasons:
        stop(*reasons)
    found = json.loads(Path(found_file).read_text())
    Path(out).write_text(json.dumps({k: found[k] for k in ("name", "image", "runs_as_root")} | facts, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
