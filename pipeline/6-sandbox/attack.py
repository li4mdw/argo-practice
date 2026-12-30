"""Runs attacks on the sandbox cluster, and decides from the evidence if they worked.

Usage: attack.py URL ATTACKS_JSON RESULTS_OUT

An attack is a Python script that runs in its own Pod. It must print
"BROKEN: what it saw" or "HELD: what it saw". Anything else proves nothing. An
attack only counts as BROKEN if it works twice. Code also watches the apps: if
one crashes or doesn't come back, that is BROKEN whatever the script says.
"""
import json
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
import run  # noqa: E402

PYTHON = "python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e"
KEPT = Path(__file__).parent / "attacks"
TIME_FOR_ALL = 15 * 60


def verdict(output, finished):
    """The script's own answer: its last BROKEN or HELD line, if it didn't crash."""
    lines = output.strip().splitlines() or [""]
    answers = [m for line in lines if (m := re.match(r"(BROKEN|HELD)\b:?\s*(.*)", line.strip()))]
    if answers and finished:
        return answers[-1][1], answers[-1][2][:600]
    why = "the script gave no verdict: " if finished else "the script crashed or ran out of time: "
    return "UNPROVEN", (why + " / ".join(lines[-3:]))[:600]


def pod(name, script, labels, first_output):
    """An attacker has no more rights than any other app would."""
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": name, "labels": labels | {"attack": "yes"}},
        "spec": {
            "restartPolicy": "Never", "activeDeadlineSeconds": 90, "terminationGracePeriodSeconds": 1,
            "containers": [{
                "name": "attack", "image": PYTHON, "command": ["python", "-u", "-c", script],
                "env": [{"name": "FIRST_OUTPUT", "value": first_output}],
                "resources": {"requests": {"memory": "32Mi"}, "limits": {"memory": "256Mi"}},
                "securityContext": {"runAsUser": 65534, "allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                # Never ready, so a Service can't send the app's traffic here.
                "readinessProbe": {"exec": {"command": ["false"]}},
                "volumeMounts": [{"name": "backups", "mountPath": "/backups", "readOnly": True}],
            }],
            "volumes": [{"name": "backups", "hostPath": {"path": str(run.BACKUPS)}}],
        },
    }


def run_script(script, labels, first_output=""):
    run.kubectl("delete", "pod", "attack", "--ignore-not-found", "--wait=true")
    run.kubectl("apply", "-f", "-", stdin=json.dumps(pod("attack", script, labels, first_output)))
    for _ in range(60):
        status = json.loads(run.kubectl("get", "pod", "attack", "-o", "json").stdout)["status"]
        if status.get("phase") in {"Succeeded", "Failed"}:
            break
        time.sleep(2)
    output = run.kubectl("logs", "attack", "--tail=60", check=False).stdout[-6000:]
    run.kubectl("delete", "pod", "attack", "--wait=true")
    return output, status.get("phase") == "Succeeded"


def app_pods(obj):
    return [p for p in run.pods_of(obj) if "attack" not in p["metadata"].get("labels", {})]


def restarts(apps):
    return {p["metadata"]["uid"]: (run.label(o), sum(c["restartCount"] for c in p["status"].get("containerStatuses", [])))
            for o in apps for p in app_pods(o)}


def scale(obj, copies):
    run.kubectl("scale", run.label(obj), f"--replicas={copies}")
    if copies == 0:
        for _ in range(30):
            if not app_pods(obj):
                return
            time.sleep(2)


def once(a, apps):
    by_name = {o["metadata"]["name"]: o for o in apps}
    target = by_name.get(a["event_on"])
    labels = by_name[a["app"]]["spec"]["template"]["metadata"]["labels"] if a["from"] == "app" else {}
    before = restarts(apps)
    delete = None
    if a["event"] == "stop":
        scale(target, 0)
    elif a["event"] == "delete_pod":
        def kill():
            for p in app_pods(target)[:1]:
                run.kubectl("delete", "pod", p["metadata"]["name"], "--wait=false", check=False)
        delete = threading.Timer(5, kill)
        delete.start()
    output, finished = run_script(a["script"], labels)
    if delete:
        delete.join()
    if a["event"] == "stop":
        scale(target, target["spec"].get("replicas", 1))

    for o in apps:
        if run.kubectl("rollout", "status", run.label(o), "--timeout=120s", check=False).returncode:
            return "BROKEN", f"code saw that {run.label(o)} wasn't ready 2 minutes later"
    after = restarts(apps)
    for uid, (name, count) in before.items():
        if uid in after and after[uid][1] > count:
            return "BROKEN", f"code saw a container in {name} crash and restart"
    if a["check"]:
        output, finished = run_script(a["check"], labels, output)
    return verdict(output, finished)


def try_attack(a, apps):
    result, evidence = once(a, apps)
    if result == "BROKEN":
        again, second = once(a, apps)
        if again != "BROKEN":
            return "UNPROVEN", f"it worked once ({evidence}) but not the second time ({second})"
    return result, evidence


def no_internet(apps):
    """Attacks may only reach the sandbox. Everything they need is already here."""
    network = json.loads(subprocess.run(["docker", "network", "inspect", run.CLUSTER], capture_output=True, text=True, check=True).stdout)
    bridge = "br-" + network[0]["Id"][:12]
    for rule in (["-i", bridge, "!", "-o", bridge, "-j", "DROP"],
                 ["-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "RETURN"]):
        subprocess.run(["sudo", "iptables", "-I", "DOCKER-USER", *rule], check=True)
    test = ("import socket\ntry:\n socket.create_connection(('1.1.1.1', 443), 5); print('OPEN')\n"
            "except OSError: print('CLOSED')")
    if run_script(test, {})[0].strip() != "CLOSED":
        raise RuntimeError("the attackers can reach the internet, so no attack was run")


def kept():
    return [a for f in sorted(KEPT.glob("*.yaml")) for a in yaml.safe_load(f.read_text())]


def run_all(attacks, apps):
    names = {o["metadata"]["name"] for o in apps}
    # Fetch the image while the internet is still open.
    run_script("print('ready')", {})
    no_internet(apps)
    end = time.time() + TIME_FOR_ALL
    for a in attacks:
        if a["app"] not in names or a["event_on"] not in names | {""}:
            result, evidence = "UNPROVEN", "it names an app that isn't running"
        elif time.time() > end:
            result, evidence = "UNPROVEN", "there was no time left to run it"
        else:
            result, evidence = try_attack(a, apps)
        print(f"{result:9} {a['name']}: {evidence}", flush=True)
        yield a | {"result": result, "evidence": evidence}


def main(url, attacks_file, out):
    attacks = json.loads(Path(attacks_file).read_text())
    objects = run.load("app")
    apps = run.deploy(objects)
    if apps:
        run.answers(objects, url, "before the attacks")
        run.own_tests(url, "before")
        run.backups_restore(objects, url)
    # A fix that breaks normal use is worse than the fault it fixed.
    results = [{"name": f"normal-use-{n}", "claim": "the app works before any attack", "result": "BROKEN", "evidence": text}
               for n, text in enumerate(run.failures, 1)]
    if results:
        results += [a | {"result": "NOT RUN", "evidence": "the app has to work first"} for a in attacks]
    else:
        results = list(run_all(attacks, apps))
    Path(out).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (RuntimeError, subprocess.SubprocessError) as error:
        sys.exit(f"FAIL  {error}")
