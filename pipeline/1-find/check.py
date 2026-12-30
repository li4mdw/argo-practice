"""Stage 1 check: is this really the app's official image and documentation?

Usage: check.py ANSWER APP FOUND_OUT

The proof is a chain. The image carries a label naming the GitHub project that
built it. That project must be well known, match the app's name, and have the
same owner as the documentation.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from common import answer_from, stop, tidy  # noqa: E402

import registry  # noqa: E402

MIN_STARS = 1000


def stars(repo):
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}")
    if os.environ.get("GITHUB_TOKEN"):
        request.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(request, timeout=30) as reply:
        return json.load(reply)["stargazers_count"]


def bad_shape(answer):
    shapes = {
        "image": r"[a-z0-9]+([._/-]+[a-z0-9]+)*",
        "docs_repo": r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*",
        "docs_path": r"\.|[A-Za-z0-9_][A-Za-z0-9_./-]*",
    }
    return [f"{k} has the wrong shape: `{tidy(answer[k])}`" for k, v in shapes.items()
            if not re.fullmatch(v, answer[k]) or ".." in answer[k]]


def unproven(app, docs_repo, labels, count_stars=stars):
    """Why we can't call this official. An empty list means it's proven."""
    source = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+?)(\.git)?/?", labels.get("org.opencontainers.image.source", ""))
    if not source:
        return ["the image doesn't say which GitHub project built it"]
    owner, name = source[1], source[2]
    plain = re.sub(r"[^a-z0-9]", "", app.lower())
    found = []
    if plain not in re.sub(r"[^a-z0-9]", "", name.lower()):
        found.append(f"the image was built by {owner}/{name}, which doesn't match the name {app}")
    if docs_repo.split("/")[0].lower() != owner.lower():
        found.append(f"the docs belong to {docs_repo}, but the image was built by {owner}")
    best = max((count_stars(r) for r in {f"{owner}/{name}", f"{owner}/{app}"} if exists(r, count_stars)), default=0)
    if best < MIN_STARS:
        found.append(f"{owner}'s project has only {best} GitHub stars, so it could be a copy")
    return found


def exists(repo, count_stars):
    try:
        count_stars(repo)
        return True
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        return False


def main(answer_file, app, out):
    answer, cost = answer_from(answer_file)
    trusted = os.environ.get("DOCS_REPO", "")
    if trusted:
        answer.update(docs_repo=trusted, docs_path=os.environ.get("DOCS_PATH") or ".")
    print(f"## 1. Find: where {app} officially lives\n")
    if bad := bad_shape(answer):
        stop(*bad)
    try:
        info = registry.look_up(answer["image"])
    except (OSError, KeyError, ValueError) as error:
        stop(f"couldn't find the image {tidy(answer['image'])}: {tidy(error)}")
    print(f"| | |\n|---|---|\n| Image | `{info['image']}` |")
    print(f"| Built by | {tidy(info['labels'].get('org.opencontainers.image.source', 'not stated'))} |")
    print(f"| Docs | https://github.com/{answer['docs_repo']} in `{answer['docs_path']}` |")
    print(cost)
    try:
        reasons = unproven(app, answer["docs_repo"], info["labels"])
    except OSError as error:
        stop(f"GitHub didn't answer, so nothing could be confirmed: {tidy(error)}")
    if reasons:
        if not trusted:
            stop(*reasons, "If you've checked this yourself, run it again and fill in the docs repo.")
        print("\n**Not proven official.** You vouched for the docs, so it carries on:")
        print("\n".join(f"- {r}" for r in reasons))
    Path(out).write_text(json.dumps({"name": app, "image": info["image"], "runs_as_root": info["root"],
                                     "docs_repo": answer["docs_repo"], "docs_path": answer["docs_path"]}, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
