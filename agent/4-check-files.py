"""Checks the writer's Kubernetes files with ordinary code. No AI here.

Usage: 4-check-files.py ANSWER FACTS FILE_OUT
"""
import json
import sys
from pathlib import Path

import yaml

KINDS = {"PersistentVolumeClaim", "Deployment", "Service", "Ingress"}
# Settings that reach outside the app: the node, passwords, or other commands.
FORBIDDEN = {
    "hostPath", "hostNetwork", "hostPID", "hostIPC", "hostPort", "hostAliases", "privileged",
    "capabilities", "secret", "secretKeyRef", "secretRef", "serviceAccount",
    "serviceAccountName", "command", "args", "initContainers", "lifecycle", "nfs", "csi",
    "projected", "externalIPs", "nodeName", "tolerations", "annotations",
}


def keys(thing):
    """Every setting name used anywhere in the file."""
    if isinstance(thing, dict):
        for key, value in thing.items():
            yield key
            yield from keys(value)
    elif isinstance(thing, list):
        for item in thing:
            yield from keys(item)


def problems(docs, facts):
    name, found = facts["name"], []
    kinds = [d.get("kind") for d in docs]
    if set(kinds) - KINDS or any(kinds.count(k) != 1 for k in ("Deployment", "Service", "Ingress")):
        return [f"needs exactly one Deployment, Service and Ingress, plus claims. Got {kinds}"]
    bad = sorted(FORBIDDEN & set(keys(docs)))
    if bad:
        found.append(f"uses forbidden settings: {', '.join(bad)}")
    for d in docs:
        if not str(d["metadata"]["name"]).startswith(name) or "namespace" in d["metadata"]:
            found.append(f"{d['kind']} must be named after the app, with no namespace")
    get = {d["kind"]: d["spec"] for d in docs}
    pod = get["Deployment"]["template"]["spec"]
    if len(pod["containers"]) != 1:
        return found + ["must have exactly one container"]
    box = pod["containers"][0]
    if box["image"] != facts["image"]:
        found.append(f"image must be the pinned one from the facts, not {box['image']}")
    if [p["containerPort"] for p in box["ports"]] != [facts["port"]]:
        found.append(f"container port must be {facts['port']}")
    if box["readinessProbe"]["httpGet"]["path"] != facts["health_path"]:
        found.append(f"readiness probe must use {facts['health_path']}")
    if not box["resources"]["limits"]["memory"] in {"256Mi", "512Mi", "768Mi", "1Gi", "1024Mi"}:
        found.append("memory limit must be set, and at most 1Gi")
    if {m["mountPath"] for m in box.get("volumeMounts", [])} != {v["path"] for v in facts["volumes"]}:
        found.append("must mount exactly the volumes in the facts")
    if [r["host"] for r in get["Ingress"]["rules"]] != [f"{name}.lab.test"]:
        found.append(f"the only host must be {name}.lab.test")
    return found


def main(answer_file, facts_file, out):
    result = json.loads(Path(answer_file).read_text())
    answer = result.get("structured_output")
    if result.get("is_error") or not answer:
        sys.exit("The writer gave no usable answer")
    facts = json.loads(Path(facts_file).read_text())
    try:
        docs = [d for d in yaml.safe_load_all(answer["yaml"]) if d]
        found = problems(docs, facts)
    except (KeyError, TypeError, AttributeError, yaml.YAMLError) as error:
        found = [f"something is missing or malformed: {type(error).__name__} {error}"]
    print("## Check of the writer's files\n")
    if found:
        print("**Rejected:**\n" + "\n".join(f"- {p}" for p in found))
        sys.exit(1)
    print("All checks passed.")
    # Write what was checked, not the agent's raw text.
    Path(out).write_text(
        "# Written by the docs agent (.github/workflows/docs-agent.yaml).\n"
        + yaml.safe_dump_all(docs, sort_keys=False)
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
