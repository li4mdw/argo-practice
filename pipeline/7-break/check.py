"""Stage 7 checks.

check.py target APP                             who is under attack, and which files a fix may change
check.py attacks APP SOFTWARE SYSTEM EARLIER DISPUTED EVER_BROKEN OUT    are the breakers' attacks usable?
check.py results RESULTS                         show what happened
check.py fix ANSWER RESULTS APP DISPUTED_OUT    is the fix allowed? Writes the files if so
check.py keep RESULTS DISPUTED EVER_BROKEN APP              summarise, and keep the attacks that were beaten
"""
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parents[1]))
from common import answer_from, stop, tidy  # noqa: E402

WORKLOADS = {"Deployment", "StatefulSet"}
NEW_KINDS = {"NetworkPolicy", "PodDisruptionBudget"}
# Settings a fix has no reason to add. They reach the node or other apps, or run something else.
FORBIDDEN = {
    "hostPath", "hostNetwork", "hostPID", "hostIPC", "hostPort", "hostAliases", "privileged", "add",
    "secret", "secretRef", "envFrom", "serviceAccount", "serviceAccountName", "initContainers",
    "nfs", "csi", "projected", "externalIPs", "nodeName", "tolerations", "namespace",
}


def objects_in(text):
    return [o for o in yaml.safe_load_all(text) if o]


def walk(thing):
    if isinstance(thing, dict):
        for key, value in thing.items():
            yield key, value
            yield from walk(value)
    elif isinstance(thing, list):
        for item in thing:
            yield from walk(item)


def target(app, root=Path(".")):
    """The app's own file and code, and the files of the services its settings name."""
    files = {f: objects_in(f.read_text()) for f in sorted((root / "app").glob("*.yaml"))}
    workloads = {o["metadata"]["name"]: f for f, objects in files.items() for o in objects if o["kind"] in WORKLOADS}
    if app not in workloads:
        stop(f"there is no app called {tidy(app)}. Choose from: {', '.join(sorted(workloads))}")
    mine = [o for o in files[workloads[app]] if o["metadata"]["name"] == app]
    named = {str(v) for k, v in walk(mine) if k == "value"}
    change = {workloads[app]} | {f for name, f in workloads.items() if name in named}
    change |= set((root / app).glob("*.py"))
    return {"app": app, "running": sorted(workloads), "may_change": sorted(str(f.relative_to(root)) for f in change)}


def bad_attack(a, running, taken):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,50}", a["name"]) or a["name"] in taken:
        return "its name is malformed or already used"
    if a["app"] not in running or (a["event"] != "none" and a["event_on"] not in running):
        return "it names an app that isn't running"
    if len(a["script"]) + len(a["check"]) > 12000:
        return "its script is too long"
    for script in filter(None, (a["script"], a["check"])):
        try:
            compile(script, "attack", "exec")
        except (SyntaxError, ValueError) as error:
            return f"its script isn't valid Python: {tidy(error)}"
    if "BROKEN" not in (a["check"] or a["script"]) or "HELD" not in (a["check"] or a["script"]):
        return "its script can't give both verdicts"
    return None


def fixed_parts(objects):
    """What a fix must leave exactly as it was."""
    parts = set()
    for o in objects:
        name = (o["kind"], o["metadata"]["name"])
        parts.add(name)
        for key, value in walk(o):
            if key in {"image", "secretKeyRef", "persistentVolumeClaim", "volumeClaimTemplates", "storage", "nfs", "schedule"}:
                parts.add((*name, key, json.dumps(value, sort_keys=True)))
    return parts


def bad_fix(path, old, new, may_change):
    if path not in may_change:
        return f"{tidy(path)} isn't a file it may change"
    try:
        if path.endswith(".py"):
            compile(new, path, "exec")
            return None
        before, after = objects_in(old), objects_in(new)
        if lost := fixed_parts(before) - fixed_parts(after):
            return f"{path} lost or changed: {tidy(sorted(map(str, lost)))}"
        gained = fixed_parts(after) - fixed_parts(before)
        if any(part[0] not in NEW_KINDS for part in gained):
            return f"{path} gained something not allowed: {tidy(sorted(map(str, gained)))}"
        settings = {k for k, _ in walk(after)} - {k for k, _ in walk(before)}
        if bad := settings & FORBIDDEN:
            return f"{path} uses forbidden settings: {', '.join(sorted(bad))}"
    except (SyntaxError, ValueError, yaml.YAMLError, KeyError, TypeError, AttributeError) as error:
        return f"{path} isn't valid: {tidy(error)}"
    return None


def read(file):
    return json.loads(Path(file).read_text())


def table(results):
    print("| Attack | Should always be true | Result | Evidence |\n|---|---|---|---|")
    for r in results:
        print(f"| {tidy(r['name'])} | {tidy(r['claim'])} | {r['result']} | {tidy(r['evidence'], 400)} |")


def attacks(app, software, system, earlier, disputed, ever_broken, out):
    old, skip, ever = read(earlier), read(disputed), read(ever_broken)
    running = target(app)["running"]
    # Every attack that gave a clear answer runs again, to catch a fix that undoes another.
    chosen = [a for a in old if (a["result"] != "UNPROVEN" or a["name"] in ever) and "script" in a and a["name"] not in skip]
    taken = {a["name"] for a in old}
    print("## Attacks\n\n| Breaker | Attack | What it does | Used? |\n|---|---|---|---|")
    for breaker, file in (("Software", software), ("System", system)):
        answer, cost = answer_from(file)
        if not old and not answer["attacks"]:
            stop(f"The {breaker.lower()} breaker wrote no attacks. It said: {tidy(answer['looked_at'], 500)}")
        for a in answer["attacks"]:
            why = bad_attack(a, running, taken)
            print(f"| {breaker} | {tidy(a['name'], 50)} | {tidy(a['tries'], 300)} | {'No: ' + why if why else 'Yes'} |")
            if not why:
                a["event_on"] = "" if a["event"] == "none" else a["event_on"]
                chosen.append(a | {"breaker": breaker})
                taken.add(a["name"])
        print(f"| {breaker} | | {tidy(answer['looked_at'], 500)} {tidy(cost)} | |")
    Path(out).write_text(json.dumps(chosen, indent=2))


def fix(answer_file, results_file, app, disputed_out):
    answer, cost = answer_from(answer_file)
    broken = {r["name"] for r in read(results_file) if r["result"] == "BROKEN"}
    may_change = target(app)["may_change"]
    print("## The writer's answer\n\n| Attack | Answer |\n|---|---|")
    for f in answer["fixed"]:
        print(f"| {tidy(f['name'])} | Fixed: {tidy(f['how'], 400)} |")
    for f in answer["not_a_fault"]:
        print(f"| {tidy(f['name'])} | **You decide.** It says this isn't a fault: {tidy(f['why'], 400)} |")
    print(cost)
    old = {f["path"]: Path(f["path"]).read_text() for f in answer["files"] if f["path"] in may_change}
    reasons = [why for f in answer["files"] if (why := bad_fix(f["path"], old.get(f["path"], ""), f["content"], may_change))]
    if left := broken - {f["name"] for f in answer["fixed"] + answer["not_a_fault"]}:
        reasons.append(f"it didn't answer: {tidy(', '.join(sorted(left)))}")
    if reasons:
        stop(*reasons)
    for f in answer["files"]:
        Path(f["path"]).write_text(f["content"].rstrip() + "\n")
    disputed = read(disputed_out) if Path(disputed_out).exists() else {}
    disputed |= {f["name"]: tidy(f["why"], 400) for f in answer["not_a_fault"] if f["name"] in broken}
    Path(disputed_out).write_text(json.dumps(disputed, indent=2))


class Readable(yaml.SafeDumper):
    pass


Readable.add_representer(str, lambda dumper, text: dumper.represent_scalar(
    "tag:yaml.org,2002:str", text, style="|" if "\n" in text else None))


def keep(results_file, disputed_file, ever_broken_file, app):
    results, disputed, ever = read(results_file), read(disputed_file), set(read(ever_broken_file))
    beaten = [r for r in results if r["result"] == "HELD" and r["name"] in ever]
    left = [r for r in results if r["result"] == "BROKEN"]
    print(f"## 7. Break: the result for {app}\n")
    unsure = [r for r in results if r["result"] == "UNPROVEN" and r["name"] in ever]
    print(f"{len(beaten)} fault(s) found and fixed. {len(left)} still broken. {len(unsure)} changed, but not proven fixed. "
          f"{len(disputed)} for you to judge.\n")
    table(results)
    for name, why in disputed.items():
        print(f"\n**You decide, {tidy(name)}:** the writer says it isn't a fault. {tidy(why, 400)}")
    if beaten:
        file = Path("pipeline/6-sandbox/attacks") / f"{app}.yaml"
        file.parent.mkdir(exist_ok=True)
        old = yaml.safe_load(file.read_text()) if file.exists() else []
        fields = ("name", "app", "claim", "tries", "from", "event", "event_on", "script", "check")
        new = [{k: r[k] for k in fields} for r in beaten if r["name"] not in {o["name"] for o in old}]
        file.write_text("# Attacks that worked, until they were fixed. Stage 6 runs them on every change.\n"
                        + yaml.dump(old + new, Dumper=Readable, sort_keys=False, width=100))


if __name__ == "__main__":
    command, *rest = sys.argv[1:]
    if command == "target":
        print(json.dumps(target(*rest), indent=2))
    else:
        {"attacks": attacks, "results": lambda file: table(read(file)), "fix": fix, "keep": keep}[command](*rest)
