"""Stage 4 check: do the files say exactly what the plan says?

Usage: check.py ANSWER PLAN FILE_OUT

Then adds the backup and network rules from templates. Those have one right
answer, so no agent writes them.
"""
import json
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parents[1]))
from common import answer_from, stop, tidy  # noqa: E402

KINDS = {"PersistentVolumeClaim", "Deployment", "Service", "Ingress"}
# Settings that reach outside the app: the node, other passwords, or commands.
FORBIDDEN = {
    "hostPath", "hostNetwork", "hostPID", "hostIPC", "hostPort", "hostAliases", "privileged",
    "capabilities", "secret", "secretRef", "envFrom", "serviceAccount", "serviceAccountName",
    "command", "args", "initContainers", "lifecycle", "nfs", "csi", "projected",
    "externalIPs", "nodeName", "tolerations", "annotations",
}


def keys(thing):
    """Every setting name used anywhere in the files."""
    if isinstance(thing, dict):
        for key, value in thing.items():
            yield key
            yield from keys(value)
    elif isinstance(thing, list):
        for item in thing:
            yield from keys(item)


def problems(docs, plan):
    name, found = plan["name"], []
    kinds = [d.get("kind") for d in docs]
    if set(kinds) - KINDS or any(kinds.count(k) != 1 for k in ("Deployment", "Service", "Ingress")):
        return [f"needs exactly one Deployment, Service and Ingress, plus claims. Got {kinds}"]
    if bad := sorted(FORBIDDEN & set(keys(docs))):
        found.append(f"uses forbidden settings: {', '.join(bad)}")
    for d in docs:
        if not re.fullmatch(rf"{re.escape(name)}(-[a-z0-9-]+)?", d["metadata"]["name"]) or "namespace" in d["metadata"]:
            found.append(f"{d['kind']} must be named after the app, with no namespace")
    get = {d["kind"]: d["spec"] for d in docs}
    template = get["Deployment"]["template"]
    pod = template["spec"]
    if get["Deployment"].get("replicas") != 1 or template["metadata"]["labels"].get("app") != name:
        found.append(f"the Deployment must have 1 replica, with Pods labelled app: {name}")
    if len(pod["containers"]) != 1:
        return found + ["must have exactly one container"]
    box = pod["containers"][0]
    if box["image"] != plan["image"]:
        found.append(f"image must be the pinned one from the plan, not {tidy(box['image'])}")
    if [p["containerPort"] for p in box["ports"]] != [plan["port"]]:
        found.append(f"container port must be {plan['port']}")
    if box["readinessProbe"]["httpGet"]["path"] != plan["health_path"]:
        found.append(f"readiness probe must use {plan['health_path']}")

    # Memory and CPU
    size = lambda mi: {f"{mi}Mi"} | ({f"{mi // 1024}Gi"} if mi % 1024 == 0 else set())  # noqa: E731
    asked, most = box["resources"]["requests"], box["resources"]["limits"]
    if asked["memory"] not in size(plan["memory_request_mi"]) or most["memory"] not in size(plan["memory_limit_mi"]):
        found.append("memory must match the plan")

    # Settings and passwords
    env = {}
    for e in box.get("env", []):
        ref = e.get("valueFrom", {}).get("secretKeyRef", {})
        env[e["name"]] = ("secret", ref.get("name"), ref.get("key")) if "valueFrom" in e else ("value", str(e.get("value")))
    wanted = {s["name"]: ("value", s["value"]) for s in plan["settings"]}
    wanted |= {s: ("secret", f"{name}-secrets", s) for s in plan["secrets"]}
    if env != wanted:
        found.append("settings must be exactly the ones in the plan")

    # Storage: each folder must be mounted, and really be the kind the plan says.
    claims = {d["metadata"]["name"]: d["spec"] for d in docs if d["kind"] == "PersistentVolumeClaim"}
    kinds_of = {}
    for v in pod.get("volumes", []):
        claim = v.get("persistentVolumeClaim", {}).get("claimName")
        if claim in claims:
            spec = claims[claim]
            kinds_of[v["name"]] = (spec["storageClassName"], spec["resources"]["requests"]["storage"])
        elif "emptyDir" in v:
            kinds_of[v["name"]] = ("temporary", None)
    got = {m["mountPath"]: kinds_of.get(m["name"]) for m in box.get("volumeMounts", [])}
    want = {s["path"]: (s["kind"], f"{s['size_gi']}Gi" if s["kind"] == "local-path" else None) for s in plan["storage"]}
    if got != want or len(claims) != sum(s["kind"] == "local-path" for s in plan["storage"]):
        found.append("storage must be exactly what the plan says")

    # The way in
    labels = {"app": name}
    if get["Service"]["selector"] != labels or get["Service"].get("type", "ClusterIP") != "ClusterIP":
        found.append(f"the Service must be internal and select app: {name}")
    if [r["host"] for r in get["Ingress"]["rules"]] != [f"{name}.lab.test"]:
        found.append(f"the only host must be {name}.lab.test")
    return found


def extras(plan, docs, folder=Path(__file__).parent):
    """The network rules, and a nightly backup of each folder worth keeping."""
    text = (folder / "network.yaml").read_text().replace("APP", plan["name"]).replace("8080", str(plan["port"]))
    out = [d for d in yaml.safe_load_all(text) if d]
    if not plan["internet"]:
        out[0]["spec"]["egress"] = out[0]["spec"]["egress"][:1]
    volumes = {v["name"]: v.get("persistentVolumeClaim", {}).get("claimName")
               for d in docs if d["kind"] == "Deployment" for v in d["spec"]["template"]["spec"].get("volumes", [])}
    for claim in filter(None, volumes.values()):
        text = (folder / "backup.yaml").read_text().replace("CLAIM", claim).replace("APP", plan["name"])
        out += [d for d in yaml.safe_load_all(text) if d]
    return out


class Readable(yaml.SafeDumper):
    """Keeps scripts readable, instead of squeezing them onto one line."""


Readable.add_representer(str, lambda dumper, text: dumper.represent_scalar(
    "tag:yaml.org,2002:str", text, style="|" if "\n" in text else None))


def main(answer_file, plan_file, out):
    answer, cost = answer_from(answer_file)
    plan = json.loads(Path(plan_file).read_text())
    print("## 4. Write: the Kubernetes files\n")
    try:
        docs = [d for d in yaml.safe_load_all(answer["yaml"]) if d]
        found = problems(docs, plan)
    except (KeyError, TypeError, AttributeError, yaml.YAMLError) as error:
        found = [f"something is missing or malformed: {type(error).__name__} {tidy(error)}"]
    if found:
        print(cost)
        stop(*found)
    print("They match the plan exactly. Network rules and a nightly backup were added from templates.")
    if plan["secrets"]:
        print(f"\n**You need to do this before merging:** seal a Secret called `{plan['name']}-secrets` "
              f"with these keys: {', '.join(plan['secrets'])}")
    print(cost)
    # Write what was checked, not the agent's raw text.
    Path(out).write_text("# Proposed by the pipeline (.github/workflows/1-propose.yaml).\n"
                         + yaml.dump_all(docs + extras(plan, docs), Dumper=Readable, sort_keys=False))


if __name__ == "__main__":
    main(*sys.argv[1:])
