"""Deploys everything in app/ to a throwaway cluster and checks that it works.

Usage: try-it.py URL [FOLDER]     URL is where the cluster's Ingress answers.

Refuses to run on any cluster except the throwaway one.
"""
import base64
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

import yaml

CLUSTER = "k3d-throwaway"
# These need things a throwaway cluster doesn't have, such as Argo CD or the
# private key that decrypts passwords.
SKIP = {"Application", "SealedSecret"}
MARK = "written-before-the-restart"
failures = []


def kubectl(*args, stdin=None, check=True):
    run = subprocess.run(["kubectl", "--context", CLUSTER, *args], input=stdin, text=True, capture_output=True, timeout=240)
    if check and run.returncode:
        raise RuntimeError(f"kubectl {' '.join(args[:4])}: {run.stderr.strip()[:1500]}")
    return run


def report(ok, text):
    print(("PASS  " if ok else "FAIL  ") + text, flush=True)
    if not ok:
        failures.append(text)


def find(thing, key):
    """Every value stored under a key, at any depth."""
    if isinstance(thing, dict):
        for k, v in thing.items():
            if k == key:
                yield v
            yield from find(v, key)
    elif isinstance(thing, list):
        for item in thing:
            yield from find(item, key)


def label(obj):
    return f"{obj['kind'].lower()}/{obj['metadata']['name']}"


def pods_of(obj):
    labels = obj["spec"]["selector"]["matchLabels"]
    pods = json.loads(kubectl("get", "pods", "-o", "json", "-l", ",".join(f"{k}={v}" for k, v in labels.items())).stdout)
    return [p for p in pods["items"] if "deletionTimestamp" not in p["metadata"]]


def started(obj, when):
    done = kubectl("rollout", "status", label(obj), "--timeout=180s", check=False).returncode == 0
    report(done, f"{label(obj)} is ready {when}")
    if not done:
        for pod in [p["metadata"]["name"] for p in pods_of(obj)[:1]]:
            print(kubectl("describe", "pod", pod, check=False).stdout[-1500:])
            print(kubectl("logs", pod, "--all-containers", "--tail=30", check=False).stdout)
    return done


def answers(objects, url, when):
    for ingress in (o for o in objects if o["kind"] == "Ingress"):
        for rule in ingress["spec"]["rules"]:
            for _ in range(20):
                code = subprocess.run(
                    ["curl", "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", "-H", f"Host: {rule['host']}", url],
                    capture_output=True, text=True).stdout
                if code[:1] in "23":
                    break
                time.sleep(3)
            report(code[:1] in "23", f"{rule['host']} answers {when} (got {code})")


def storage(obj):
    """Folders in the first container that are meant to keep their data."""
    spec = obj["spec"]["template"]["spec"]
    kept = {t["metadata"]["name"] for t in obj["spec"].get("volumeClaimTemplates", [])}
    kept |= {v["name"] for v in spec.get("volumes", []) if "persistentVolumeClaim" in v}
    return [m["mountPath"] for m in spec["containers"][0].get("volumeMounts", []) if m["name"] in kept]


def replacement(obj, old):
    """Wait for a new, ready Pod. The rollout status can still describe the old one."""
    for _ in range(60):
        for pod in pods_of(obj):
            ready = any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", []))
            if ready and pod["metadata"]["uid"] != old["metadata"]["uid"]:
                return pod["metadata"]["name"]
        time.sleep(3)
    return None


def survives_restart(obj):
    for folder in storage(obj):
        file = f"{folder}/.try-it"
        old = pods_of(obj)[0]
        name = old["metadata"]["name"]
        kubectl("exec", name, "--", "sh", "-c", f"echo {MARK} > {file} && sync")
        kubectl("delete", "pod", name, "--wait=true")
        new = replacement(obj, old)
        report(bool(new), f"{label(obj)} came back after a restart")
        if new:
            found = kubectl("exec", new, "--", "cat", file, check=False).stdout.strip()
            report(found == MARK, f"{label(obj)} kept its files in {folder}")


def own_tests(url, when):
    """Tests that know what a certain app should do. Each is a script."""
    for test in sorted((Path(__file__).parent / "tests").glob("*.sh")):
        run = subprocess.run([test, when], env={**os.environ, "URL": url}, text=True, capture_output=True, timeout=120)
        report(run.returncode == 0, f"test {test.stem}, {when} the restarts")
        print("      " + (run.stdout + run.stderr).strip()[-1500:])


def main(url, folder="app"):
    objects = [o for f in sorted(Path(folder).glob("*.yaml")) for o in yaml.safe_load_all(f.read_text()) if o]
    for o in objects:
        if o["kind"] in SKIP:
            print(f"SKIP  {label(o)}")
    objects = [o for o in objects if o["kind"] not in SKIP]

    # Made-up passwords, so the real ones never leave the real cluster.
    needed = {}
    for ref in find(objects, "secretKeyRef"):
        needed.setdefault(ref["name"], {})[ref["key"]] = base64.b64encode(secrets.token_hex(16).encode()).decode()
    fakes = [{"apiVersion": "v1", "kind": "Secret", "metadata": {"name": n}, "data": d} for n, d in needed.items()]

    kubectl("apply", "-f", "-", stdin=yaml.safe_dump_all(fakes + objects))
    report(True, f"the cluster accepted all {len(objects)} objects")

    apps = [o for o in objects if o["kind"] in {"Deployment", "StatefulSet"}]
    if all([started(o, "after the first start") for o in apps]):
        answers(objects, url, "after the first start")
        own_tests(url, "before")
        for o in apps:
            survives_restart(o)
        answers(objects, url, "after the restarts")
        own_tests(url, "after")

    print(f"\n{len(failures)} problem(s) found.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f"FAIL  {error}")
