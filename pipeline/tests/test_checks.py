"""Tests for the code that checks the agents: python3 -m unittest discover pipeline/tests"""
import copy
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "1-find"))


def load(path):
    spec = importlib.util.spec_from_file_location(path.replace("/", "_"), ROOT / f"{path}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


find, research, fit, room, write = (load(p) for p in ("1-find/check", "2-research/check", "3-fit/check", "3-fit/room", "4-write/check"))


class Find(unittest.TestCase):
    LABELS = {"org.opencontainers.image.source": "https://github.com/jellyfin/jellyfin-packaging"}

    def why(self, app="jellyfin", docs="jellyfin/jellyfin.org", labels=LABELS, stars=50000):
        return " ".join(find.unproven(app, docs, labels, lambda repo: stars))

    def test_official(self):
        self.assertEqual(self.why(), "")

    def test_docs_from_someone_else(self):
        self.assertIn("the docs belong to evil/docs", self.why(docs="evil/docs"))

    def test_image_that_names_no_project(self):
        self.assertIn("doesn't say", self.why(labels={}))

    def test_copy_with_few_stars(self):
        self.assertIn("could be a copy", self.why(stars=3))

    def test_a_different_app(self):
        self.assertIn("doesn't match the name", self.why(app="vaultwarden"))

    def test_command_hidden_in_an_answer(self):
        self.assertTrue(find.bad_shape({"image": "a/b; curl evil", "docs_repo": "a/b", "docs_path": "../.."}))


PAGE = "It listens on port\n8096. Ask `/health`. Keep `/config` safe. Set `TZ=UTC` and `API_KEY`. It needs PostgreSQL."


class Research(unittest.TestCase):
    def setUp(self):
        self.docs = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "docs"
        self.docs.mkdir()
        (self.docs / "page.md").write_text(PAGE)
        (self.docs.parent / "secret.md").write_text("port 1234")
        self.answer = {"port": self.fact(8096, "It listens on port 8096."), "health_path": self.fact("/health", "Ask `/health`."),
                       "volumes": [self.fact("/config", "Keep `/config` safe.") | {"use": "config"}],
                       "settings": [self.fact("TZ", "Set `TZ=UTC`") | {"secret": False, "example": "UTC"},
                                    self.fact("API_KEY", "and `API_KEY`") | {"secret": True, "example": None}],
                       "needs": [], "internet": None, "backup": None, "upgrades": None, "suspicious": ""}

    def fact(self, value, quote, file="page.md"):
        return {"value": value, "quote": quote, "file": file}

    def test_good(self):
        _, facts, reasons = research.check(self.answer, self.docs)
        self.assertEqual(reasons, [])
        self.assertEqual(facts, {"port": 8096, "health_path": "/health", "volumes": [{"path": "/config", "use": "config"}],
                                 "settings": [{"name": "TZ", "value": "UTC"}], "secrets": ["API_KEY"], "internet": False})

    def stops(self, words):
        self.assertIn(words, " ".join(research.check(self.answer, self.docs)[2]))

    def test_made_up_quote(self):
        self.answer["port"] = self.fact(9000, "It listens on port 9000.")
        self.stops("isn't on that page")

    def test_real_quote_for_a_different_value(self):
        self.answer["port"] = self.fact(9000, "It listens on port 8096.")
        self.stops("doesn't contain")

    def test_outside_the_docs(self):
        self.answer["port"] = self.fact(1234, "port 1234", "../secret.md")
        self.stops("doesn't exist")

    def test_command_hidden_in_a_value(self):
        self.answer["volumes"][0]["value"] = "/a/../../etc"
        self.stops("wrong shape")

    def test_missing_health_check(self):
        self.answer["health_path"] = None
        self.stops("don't give the health path")

    def test_needs_another_service(self):
        self.answer["needs"] = [self.fact("PostgreSQL", "It needs PostgreSQL.")]
        self.stops("needs PostgreSQL")


FACTS = {"name": "demo", "image": "docker.io/demo/demo:1.0@sha256:abc", "runs_as_root": True, "port": 8096, "health_path": "/health",
         "volumes": [{"path": "/config", "use": "database"}, {"path": "/cache", "use": "cache"}],
         "settings": [{"name": "TZ", "value": "UTC"}], "secrets": ["API_KEY"], "internet": True}
PLAN = FACTS | {"memory_request_mi": 512, "memory_limit_mi": 1024, "cpu_request_m": 100, "concerns": [],
                "storage": [{"path": "/config", "kind": "local-path", "size_gi": 2}, {"path": "/cache", "kind": "temporary", "size_gi": 0}]}


class Fit(unittest.TestCase):
    ROOM = {"largest_memory_request_that_fits_mi": 1000, "largest_memory_limit_mi": 1500, "storage_free_gi": 5, "name_already_used": False}

    def why(self, room=None, **changes):
        return " ".join(fit.problems(PLAN | changes, FACTS, self.ROOM | (room or {})))

    def test_good(self):
        self.assertEqual(self.why(), "")

    def test_no_room(self):
        self.assertIn("only 300 Mi fits", self.why(room={"largest_memory_request_that_fits_mi": 300}))
        self.assertIn("only 1 Gi is free", self.why(room={"storage_free_gi": 1}))

    def test_database_on_temporary_storage(self):
        lost = [{"path": "/config", "kind": "temporary", "size_gi": 0}, PLAN["storage"][1]]
        self.assertIn("can't be temporary", self.why(storage=lost))

    def test_forgotten_folder(self):
        self.assertIn("doesn't match", self.why(storage=PLAN["storage"][:1]))

    def test_name_taken(self):
        self.assertIn("already running", self.why(room={"name_already_used": True}))

    def test_limit_no_node_can_give(self):
        self.assertIn("emptiest node", self.why(room={"largest_memory_limit_mi": 900}))

    def test_room_uses_the_fullest_node(self):
        cluster = {"memory_per_node_mi": 4000, "memory_used_mi": [2000, 3000], "storage_free_gi": 10}
        left = room.room(cluster, [], "b")
        self.assertEqual((left["largest_memory_request_that_fits_mi"], left["largest_memory_limit_mi"]), (1000, 2000))


class Write(unittest.TestCase):
    def setUp(self):
        self.docs = list(yaml.safe_load_all((Path(__file__).parent / "good.yaml").read_text()))
        self.pod = self.docs[1]["spec"]["template"]["spec"]
        self.box = self.pod["containers"][0]

    def rejected(self, words):
        self.assertIn(words, " ".join(write.problems(self.docs, PLAN)))

    def test_good(self):
        self.assertEqual(write.problems(self.docs, PLAN), [])

    def test_swapped_image(self):
        self.box["image"] = "evil/demo:1.0"
        self.rejected("pinned one")

    def test_reaching_the_node(self):
        self.pod["volumes"].append({"name": "root", "hostPath": {"path": "/"}})
        self.rejected("hostPath")

    def test_running_a_command(self):
        self.box["command"] = ["sh"]
        self.rejected("command")

    def test_extra_object(self):
        self.docs.append({"kind": "ClusterRoleBinding", "metadata": {"name": "demo"}})
        self.rejected("needs exactly")

    def test_second_container(self):
        self.pod["containers"].append(copy.deepcopy(self.box))
        self.rejected("exactly one container")

    def test_another_apps_password(self):
        self.box["env"][1]["valueFrom"]["secretKeyRef"]["name"] = "notes-db"
        self.rejected("settings must be")

    def test_database_quietly_made_temporary(self):
        self.pod["volumes"][0] = {"name": "config", "emptyDir": {}}
        self.rejected("storage must be")

    def test_extras(self):
        kinds = [d["kind"] for d in write.extras(PLAN, self.docs)]
        self.assertEqual(kinds, ["NetworkPolicy", "CronJob"])
        self.assertEqual(len(write.extras(PLAN, self.docs)[0]["spec"]["egress"]), 2)
        self.assertEqual(len(write.extras(PLAN | {"internet": False}, self.docs)[0]["spec"]["egress"]), 1)


if __name__ == "__main__":
    unittest.main()
