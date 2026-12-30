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
    stored = 0
    for o in objects:
        if o["kind"] in {"Deployment", "StatefulSet"}:
            for claim in o["spec"].get("volumeClaimTemplates", []):
                stored += mi(claim["spec"]["resources"]["requests"]["storage"])
        elif o["kind"] == "PersistentVolumeClaim":
            stored += mi(o["spec"]["resources"]["requests"]["storage"])
    free = [cluster["memory_per_node_mi"] - used for used in cluster["memory_used_mi"]]
    names = {o["metadata"]["name"] for o in objects}
    return {
        # It should start on any node, even the fullest one.
        "largest_memory_request_that_fits_mi": min(free),
        # Above this, no node could ever give it what it's allowed to use.
        "largest_memory_limit_mi": max(free),
        "storage_free_gi": cluster["storage_free_gi"] - -(-stored // 1024),
        "name_already_used": name in names,
        "apps_running": sorted(names),
    }


def main(cluster_file, app_folder, name):
    objects = [o for f in sorted(Path(app_folder).glob("*.yaml")) for o in yaml.safe_load_all(f.read_text()) if o]
    print(json.dumps(room(yaml.safe_load(Path(cluster_file).read_text()), objects, name), indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
