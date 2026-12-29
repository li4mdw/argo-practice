"""Tests for the two checkers: python3 -m unittest discover agent"""
import copy
import importlib
import tempfile
import unittest
from pathlib import Path

import yaml

facts_check = importlib.import_module("2-check-facts")
files_check = importlib.import_module("4-check-files")

PAGE = "The image is `docker.io/jellyfin/jellyfin:latest`.\nIt listens on port\n8096. Ask `/health`. Keep `/config` safe."


def fact(value, quote, file="page.md"):
    return {"value": value, "quote": quote, "file": file}


class Facts(unittest.TestCase):
    def setUp(self):
        self.docs = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "docs"
        self.docs.mkdir()
        (self.docs / "page.md").write_text(PAGE)
        (self.docs.parent / "secret.md").write_text("port 1234")

    def problem(self, *args, **kw):
        return facts_check.problem_with(args[0], fact(*args[1:], **kw), self.docs)

    def test_good(self):
        self.assertIsNone(self.problem("port", 8096, "It listens on port 8096."))
        self.assertIsNone(self.problem("image", "docker.io/jellyfin/jellyfin:latest", "`docker.io/jellyfin/jellyfin:latest`"))
        self.assertIsNone(self.problem("volume", "/config", "Keep `/config` safe."))

    def test_made_up_quote(self):
        self.assertIn("isn't on that page", self.problem("port", 9000, "It listens on port 9000."))

    def test_real_quote_for_a_different_value(self):
        self.assertIn("doesn't contain", self.problem("port", 9000, "It listens on port 8096."))

    def test_outside_the_docs(self):
        self.assertIn("doesn't exist", self.problem("port", 1234, "port 1234", file="../secret.md"))

    def test_command_hidden_in_a_value(self):
        for kind, value in (("image", "nginx; curl evil"), ("volume", "/a/../../etc"), ("health_path", "/x y"), ("port", "80 90")):
            self.assertIn("wrong shape", self.problem(kind, value, "anything"))


FACTS = {"name": "demo", "image": "demo/demo:latest@sha256:abc", "port": 8096, "health_path": "/health",
         "volumes": [{"path": "/config", "use": "config"}, {"path": "/cache", "use": "cache"}]}
GOOD = """
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: demo-config}
spec: {accessModes: [ReadWriteOnce], storageClassName: local-path, resources: {requests: {storage: 1Gi}}}
---
apiVersion: apps/v1
kind: Deployment
metadata: {name: demo}
spec:
  replicas: 1
  selector: {matchLabels: {app: demo}}
  template:
    metadata: {labels: {app: demo}}
    spec:
      containers:
        - name: demo
          image: demo/demo:latest@sha256:abc
          ports: [{containerPort: 8096}]
          readinessProbe: {httpGet: {path: /health, port: 8096}}
          resources: {requests: {cpu: 100m, memory: 256Mi}, limits: {memory: 1Gi}}
          volumeMounts: [{name: config, mountPath: /config}, {name: cache, mountPath: /cache}]
      volumes:
        - {name: config, persistentVolumeClaim: {claimName: demo-config}}
        - {name: cache, emptyDir: {}}
---
apiVersion: v1
kind: Service
metadata: {name: demo}
spec: {selector: {app: demo}, ports: [{port: 80, targetPort: 8096}]}
---
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata: {name: demo}
spec:
  ingressClassName: traefik
  rules: [{host: demo.lab.test, http: {paths: [{path: /, pathType: Prefix, backend: {service: {name: demo, port: {number: 80}}}}]}}]
"""


class Files(unittest.TestCase):
    def setUp(self):
        self.docs = list(yaml.safe_load_all(GOOD))
        self.pod = self.docs[1]["spec"]["template"]["spec"]

    def rejected(self, words):
        self.assertIn(words, " ".join(files_check.problems(self.docs, FACTS)))

    def test_good(self):
        self.assertEqual(files_check.problems(self.docs, FACTS), [])

    def test_swapped_image(self):
        self.pod["containers"][0]["image"] = "evil/demo:latest"
        self.rejected("pinned one")

    def test_reaching_the_node(self):
        self.pod["volumes"].append({"name": "root", "hostPath": {"path": "/"}})
        self.rejected("hostPath")

    def test_running_a_command(self):
        self.pod["containers"][0]["command"] = ["sh"]
        self.rejected("command")

    def test_extra_object(self):
        self.docs.append({"kind": "ClusterRoleBinding", "metadata": {"name": "demo"}})
        self.rejected("needs exactly")

    def test_second_container(self):
        self.pod["containers"].append(copy.deepcopy(self.pod["containers"][0]))
        self.rejected("exactly one container")


if __name__ == "__main__":
    unittest.main()
