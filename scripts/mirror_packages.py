"""Mirror released pyrattl distributions without building or executing them."""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "QuicqDev/PyRattle"
PACKAGE = "ghcr.io/quicqdev/pyrattl"
ORIGINAL = "sha256:3f05679112fd0bdaed35cfa317e2e816c5885f1aa20716d6ef0b53446c95cd27"
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")


def version_key(value):
    if not VERSION.fullmatch(value) or len(value) > 100:
        raise ValueError("Expected a stable major.minor.patch version")
    return tuple(map(int, value.split(".")))


def identify():
    if os.environ["GITHUB_EVENT_NAME"] == "workflow_dispatch":
        return os.environ["VERSION"]

    # publish.yml links the exact publishing run in the release notes.
    # A successful rehearsal can have the same commit, but a different run ID.
    run = int(os.environ["RUN_ID"])
    marker = f"[Publication run](https://github.com/{REPO}/actions/runs/{run})"
    page = 1
    while True:
        request = Request(
            f"https://api.github.com/repos/{REPO}/releases?per_page=100&page={page}",
            headers={"Authorization": "Bearer " + os.environ["GH_TOKEN"]},
        )
        with urlopen(request, timeout=30) as response:
            releases = json.load(response)
        for release in releases:
            if (
                not release["draft"]
                and not release["prerelease"]
                and release["target_commitish"] == os.environ["SOURCE_SHA"]
                and marker in (release["body"] or "")
                and release["tag_name"].startswith("v")
            ):
                return release["tag_name"][1:]
        if len(releases) < 100:
            print("No release from this run. Skipping mirror.")
            return None
        page += 1


def oras(*args):
    return subprocess.check_output(["./oras", *args], text=True)


def manifest(ref):
    return json.loads(oras("manifest", "fetch", PACKAGE + ref))


def mirror(version):
    key = version_key(version)
    with urlopen("https://pypi.org/pypi/pyrattl/json", timeout=30) as response:
        releases = json.load(response)["releases"]
    files = releases[version]
    names = [f"pyrattl-{version}-py3-none-any.whl", f"pyrattl-{version}.tar.gz"]
    if sorted(f["filename"] for f in files) != names:
        raise ValueError("Expected exactly the universal wheel and sdist")

    expected = {}
    for entry in files:
        name = entry["filename"]
        if entry["yanked"] or not entry["url"].startswith(
            "https://files.pythonhosted.org/"
        ):
            raise ValueError(f"Refusing {name}")
        with urlopen(entry["url"], timeout=60) as response:
            data = response.read()
        digest = hashlib.sha256(data).hexdigest()
        if digest != entry["digests"]["sha256"]:
            raise ValueError(f"SHA-256 mismatch for {name}")
        print(digest, name, flush=True)
        expected[name] = "sha256:" + digest
        Path(name).write_bytes(data)

    tags = oras("repo", "tags", PACKAGE).splitlines()
    ref = f"{PACKAGE}:{version}"
    if version not in tags:
        # Preserve the original package's artifact and layer media types.
        original = manifest("@" + ORIGINAL)
        types = {
            layer["annotations"]["org.opencontainers.image.title"]: layer["mediaType"]
            for layer in original["layers"]
        }
        args = []
        if "artifactType" in original:
            args.extend(["--artifact-type", original["artifactType"]])
        else:
            args.extend(
                [
                    "--image-spec",
                    "v1.0",
                    "--artifact-type",
                    original["config"]["mediaType"],
                ]
            )
        oras(
            "push",
            *args,
            "-a",
            f"org.opencontainers.image.source=https://github.com/{REPO}",
            "-a",
            f"org.opencontainers.image.version={version}",
            ref,
            *(name + ":" + types[name.replace(version, "0.0.1")] for name in names),
        )

    layers = manifest(":" + version)["layers"]
    actual = {
        layer["annotations"]["org.opencontainers.image.title"]: layer["digest"]
        for layer in layers
    }
    if len(layers) != 2 or actual != expected:
        raise ValueError(f"Conflicting content at {ref}. Refusing to retag.")
    stable = [v for v in tags if VERSION.fullmatch(v)]
    stable.extend(
        v
        for v, entries in releases.items()
        if VERSION.fullmatch(v) and any(not entry["yanked"] for entry in entries)
    )
    if key == max(map(version_key, stable)):
        oras("tag", ref, "latest")


if __name__ == "__main__":
    if sys.argv[1] == "identify":
        version = identify()
        if version is not None:
            version_key(version)
            with open(os.environ["GITHUB_OUTPUT"], "a") as output:
                print(f"version={version}", file=output)
    elif sys.argv[1] == "mirror":
        mirror(os.environ["VERSION"])
    else:
        raise SystemExit("Expected identify or mirror")
