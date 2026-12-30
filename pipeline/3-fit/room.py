"""Works out how much room the cluster has left, from the files in app/.

Usage: room.py CLUSTER_YAML APP_FOLDER NAME > room.json
"""
import json
import re
import sys
from pathlib import Path

import yaml


def mi(text):
    number, unit = re.fullmatch(r"(\d+)(Mi|Gi)", str(text)).groups()
    return int(number) * (1024 if unit == "Gi" else 1)


def room(cluster, objects, name):
    asked, stored = 0, 0
    for o in objects:
        if o["kind"] in {"Deployment", "StatefulSet"}:
            for box in o["spec"]["template"]["spec"]["containers"]:
                asked += o["spec"].get("replicas", 1) * mi(box["resources"]["requests"]["memory"])
            for claim in o["spec"].get("volumeClaimTemplates", []):
                stored += mi(claim["spec"]["resources"]["requests"]["storage"])
        elif o["kind"] == "PersistentVolumeClaim":
            stored += mi(o["spec"]["resources"]["requests"]["storage"])
    per_node = cluster["memory_per_node_mi"] - cluster["memory_used_by_system_per_node_mi"]
    names = {o["metadata"]["name"] for o in objects}
    return {
        # Assume the apps are spread evenly, and that one node may be down.
        "largest_memory_request_that_fits_mi": per_node - asked // max(cluster["nodes"] - 1, 1),
        "storage_free_gi": cluster["storage_free_gi"] - -(-stored // 1024),
        "name_already_used": name in names,
        "apps_running": sorted(names),
    }


def main(cluster_file, app_folder, name):
    objects = [o for f in sorted(Path(app_folder).glob("*.yaml")) for o in yaml.safe_load_all(f.read_text()) if o]
    print(json.dumps(room(yaml.safe_load(Path(cluster_file).read_text()), objects, name), indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
