"""Stage 3 check: do the system agent's decisions fit the real numbers?

Usage: check.py ANSWER FACTS ROOM PLAN_OUT
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1]))
from common import answer_from, stop, tidy  # noqa: E402

KEEP = {"database", "config", "data"}


def problems(plan, facts, room):
    found = []
    request, limit = plan["memory_request_mi"], plan["memory_limit_mi"]
    if room["name_already_used"]:
        found.append(f"something called {facts['name']} is already running")
    if not 16 <= request <= limit <= 4 * request:
        found.append(f"memory request {request} Mi and limit {limit} Mi don't make sense together")
    if limit > 2048:
        found.append(f"a limit of {limit} Mi would let one app take half a node")
    if request > room["largest_memory_request_that_fits_mi"]:
        found.append(f"it asks for {request} Mi, but only {room['largest_memory_request_that_fits_mi']} Mi fits on a node")
    if limit > room["largest_memory_limit_mi"]:
        found.append(f"it may use {limit} Mi, but the emptiest node has only {room['largest_memory_limit_mi']} Mi free")
    if not 5 <= plan["cpu_request_m"] <= 1000:
        found.append(f"a CPU request of {plan['cpu_request_m']}m is out of range")
    use = {v["path"]: v["use"] for v in facts["volumes"]}
    if sorted(s["path"] for s in plan["storage"]) != sorted(use):
        return found + ["the storage plan doesn't match the app's folders"]
    for s in plan["storage"]:
        if use[s["path"]] in KEEP and s["kind"] != "local-path":
            found.append(f"{s['path']} holds {use[s['path']]}, so it can't be temporary")
        if s["kind"] == "local-path" and not 1 <= s["size_gi"] <= 20:
            found.append(f"{s['path']} has an unreasonable size of {s['size_gi']} Gi")
    total = sum(s["size_gi"] for s in plan["storage"] if s["kind"] == "local-path")
    if total > room["storage_free_gi"]:
        found.append(f"it wants {total} Gi of storage, but only {room['storage_free_gi']} Gi is free")
    return found


def main(answer_file, facts_file, room_file, out):
    plan, cost = answer_from(answer_file)
    facts, room = (json.loads(Path(f).read_text()) for f in (facts_file, room_file))
    print("## 3. Fit: how it should run on this cluster\n")
    print("| Decision | Choice |\n|---|---|")
    print(f"| Memory | {plan['memory_request_mi']} Mi normally, {plan['memory_limit_mi']} Mi at most |")
    print(f"| Room for it | {room['largest_memory_request_that_fits_mi']} Mi memory, {room['storage_free_gi']} Gi storage |")
    for s in plan["storage"]:
        print(f"| `{tidy(s['path'])}` | {s['kind']}{', %s Gi' % s['size_gi'] if s['kind'] == 'local-path' else ''} |")
    for c in plan["concerns"]:
        print(f"\n**{c['level'].capitalize()}, {tidy(c['about'], 80)}:** {tidy(c['why'], 500)}")
    print(cost)
    blockers = [f"the system agent says {tidy(c['about'], 80)} must be fixed first" for c in plan["concerns"] if c["level"] == "blocker"]
    if reasons := problems(plan, facts, room) + blockers:
        stop(*reasons)
    # The agent's sentences are for you. Only the numbers go on.
    storage = [{"path": s["path"], "kind": s["kind"], "size_gi": s["size_gi"]} for s in plan["storage"]]
    numbers = {k: plan[k] for k in ("memory_request_mi", "memory_limit_mi", "cpu_request_m")}
    Path(out).write_text(json.dumps(facts | numbers | {"storage": storage}, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
