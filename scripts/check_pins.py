"""Check the reviewed external project inventory offline, optionally against Git."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RULES = {"bazel/rules.bzl", "bazel/proofs.bzl"}
FILES = RULES | {
    "BUILD.bazel",
    "MODULE.bazel",
    "README.md",
    "bazel/BUILD.bazel",
    "tests/outside/.bazelrc",
    "tests/outside/.bazelversion",
    "tests/outside/BUILD.bazel",
    "tests/outside/MODULE.bazel",
    "tests/outside/src/main.rt",
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate pin")
    return result


def check(repo: Path = ROOT, upstream: Path | None = None) -> None:
    pins = json.loads((repo / "tools/pins.json").read_bytes(), object_pairs_hook=unique)
    if not isinstance(pins, dict) or set(pins) != {
        "upstream_sha",
        "bazel",
        "rule_hashes",
        "external_manifest",
    }:
        raise ValueError("unexpected pin schema")
    revision = pins["upstream_sha"]
    support = (repo / "docs/support.md").read_text(encoding="utf-8")
    if (
        not isinstance(revision, str)
        or not re.fullmatch("[0-9a-f]{40}", revision)
        or (
            f"[pin]: https://github.com/anthropics/rattle/tree/{revision}"
            not in support.splitlines()
        )
    ):
        raise ValueError("upstream revision mismatch")

    data = (repo / "tools/external-project.sha256").read_bytes()
    if hashlib.sha256(data).hexdigest() != pins["external_manifest"]:
        raise ValueError("external manifest hash mismatch")
    entries = {}
    for line in data.decode("ascii").splitlines():
        digest, _, name = line.partition("  ")
        if (
            name not in FILES
            or name in entries
            or not re.fullmatch("[0-9a-f]{64}", digest)
        ):
            raise ValueError("invalid external manifest entry")
        entries[name] = digest
    if entries.keys() != FILES:
        raise ValueError("incomplete external manifest")
    if pins["rule_hashes"] != {name: entries[name] for name in RULES}:
        raise ValueError("rule hash mismatch")
    version = (repo / "templates/starter/.bazelversion").read_bytes()
    if (
        version != f"{pins['bazel']}\n".encode()
        or hashlib.sha256(version).hexdigest() != entries["tests/outside/.bazelversion"]
    ):
        raise ValueError("Bazel pin mismatch")

    if upstream is None:
        return
    root = upstream.resolve(strict=True)
    head = subprocess.check_output(
        ["git", "--no-replace-objects", "rev-parse", "--show-toplevel", "HEAD"],
        cwd=root,
        env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        stdin=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    if head != os.fsencode(root) + b"\n" + revision.encode() + b"\n":
        raise ValueError("expected the pinned Git checkout root and HEAD")
    for name, expected in {
        **entries,
        ".bazelversion": entries["tests/outside/.bazelversion"],
    }.items():
        path = root / "rattle" / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"missing or unsafe input: {name}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"source mismatch: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path)
    args = parser.parse_args()
    try:
        check(upstream=args.upstream)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(
        "Repository pins match"
        if args.upstream is None
        else "External project pins match"
    )
