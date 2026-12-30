"""Looks up a public image: its exact digest, version, labels and user."""
import json
import re
import urllib.error
import urllib.request

INDEX = ("application/vnd.oci.image.index.v1+json,application/vnd.docker.distribution.manifest.list.v2+json,"
         "application/vnd.oci.image.manifest.v1+json,application/vnd.docker.distribution.manifest.v2+json")


def fetch(host, path, token=None):
    request = urllib.request.Request(f"https://{host}/v2/{path}", headers={"Accept": INDEX})
    if token:
        # Unredirected: blobs redirect to storage hosts that must not get the token.
        request.add_unredirected_header("Authorization", "Bearer " + token)
    return urllib.request.urlopen(request, timeout=30)


def anonymous_token(host, name):
    try:
        fetch(host, f"{name}/manifests/latest").close()
        return None
    except urllib.error.HTTPError as error:
        parts = dict(re.findall(r'(\w+)="([^"]*)"', error.headers.get("WWW-Authenticate", "")))
    url = f"{parts['realm']}?service={parts.get('service', '')}&scope=repository:{name}:pull"
    with urllib.request.urlopen(url, timeout=30) as reply:
        answer = json.load(reply)
    return answer.get("token") or answer.get("access_token")


def look_up(image):
    first = image.split("/")[0]
    host, name = (first, image[len(first) + 1:]) if "." in first else ("docker.io", image)
    if host == "docker.io":
        api, name = "registry-1.docker.io", name if "/" in name else f"library/{name}"
    else:
        api = host
    token = anonymous_token(api, name)
    try:
        tag, reply = "latest", fetch(api, f"{name}/manifests/latest", token)
    except urllib.error.HTTPError:
        tag, reply = "stable", fetch(api, f"{name}/manifests/stable", token)
    with reply:
        digest, manifest = reply.headers["Docker-Content-Digest"], json.load(reply)
    if "manifests" in manifest:
        amd64 = next(m["digest"] for m in manifest["manifests"] if m["platform"]["architecture"] == "amd64")
        manifest = json.load(fetch(api, f"{name}/manifests/{amd64}", token))
    config = json.load(fetch(api, f"{name}/blobs/{manifest['config']['digest']}", token)).get("config", {})
    labels = config.get("Labels") or {}
    # Prefer a real version to "latest", if that tag is exactly the same image.
    version = labels.get("org.opencontainers.image.version", "")
    for wanted in (version, f"v{version}"):
        if re.fullmatch(r"v?[0-9][\w.-]*", wanted):
            try:
                with fetch(api, f"{name}/manifests/{wanted}", token) as reply:
                    if reply.headers["Docker-Content-Digest"] == digest:
                        tag = wanted
                        break
            except urllib.error.HTTPError:
                pass
    if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest or ""):
        raise ValueError("the registry gave no digest")
    user = str(config.get("User") or "")
    return {"image": f"{host}/{name}:{tag}@{digest}", "labels": labels, "root": user.split(":")[0] in {"", "0", "root"}}
