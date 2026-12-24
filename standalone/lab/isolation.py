"""Offline policy for disposable jobs after staging. No host execution path."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, Protocol, TypedDict


class Limits(TypedDict):
    cpus: int
    memory_bytes: int
    disk_bytes: int
    timeout_seconds: int


@dataclass(frozen=True)
class Mount:
    source: Literal["source", "wheelhouse", "private"]
    target: str
    read_only: bool


@dataclass(frozen=True)
class Plan:
    role: Literal["build", "install"]
    image_digest: str
    argv: tuple[str, ...]
    mounts: tuple[Mount, ...]
    env: dict[str, str]
    limits: Limits
    network: Literal["none"] = "none"
    user: str = "10001:10001"
    read_only_root: bool = True
    drop_all_capabilities: bool = True
    no_new_privileges: bool = True


def plan(role: str, image_digest: str, limits: Limits) -> Plan:
    """Describe a job using a pinned image and a single staged input.

    The environment replaces all inherited variables. The private volume is
    fresh per job and shares one disk quota across output, temp and cache.
    """
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_digest):
        raise ValueError("expected a pinned sha256 image digest")
    if set(limits) != Limits.__required_keys__ or any(
        type(value) is not int or value <= 0 for value in limits.values()
    ):
        raise ValueError("all four limits must be positive integers")

    if role == "build":
        staged = Mount("source", "/input", True)
        argv = ("/lab/build", "/input", "/work/dist")
    elif role == "install":
        staged = Mount("wheelhouse", "/input", True)
        argv = (
            "/usr/bin/python",
            "-I",
            "-m",
            "pip",
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--target=/work/site",
            "--find-links=/input",
            "pyrattl-standalone==0.1.0rc1",
        )
    else:
        raise ValueError("expected build or install")

    return Plan(
        role=role,
        image_digest=image_digest,
        argv=argv,
        mounts=(staged, Mount("private", "/work", False)),
        env={
            "HOME": "/work",
            "TMPDIR": "/work",
            "XDG_CACHE_HOME": "/work/cache",
            "PIP_CONFIG_FILE": "/dev/null",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_INDEX": "1",
        },
        limits=limits.copy(),
    )


class IsolationUnavailable(RuntimeError):
    """No runner can enforce the requested policy."""


class Job(Protocol):
    def wait(self, timeout_seconds: int) -> int:
        """Return exit status or raise TimeoutError at the deadline."""
        ...

    def destroy(self) -> None:
        """Stop the whole job and remove its container and private storage."""
        ...


class Runner(Protocol):
    def supports(self, policy: Plan) -> bool:
        """Check isolation capabilities and local image approval for this role."""
        ...

    def start(self, policy: Plan) -> Job:
        """Start atomically or raise IsolationUnavailable, leaving no resources.

        Require a role-approved, credential-free local image (no build tools
        for install), sanitized staged inputs and enforcement of every limit.
        Allow only the declared mounts and environment, with no host defaults.
        """
        ...


def run(role: str, image_digest: str, limits: Limits, *, runner: Runner | None) -> int:
    """Run only through an isolation provider, including for test stand-ins."""
    policy = plan(role, image_digest, limits)
    if runner is None or not runner.supports(policy):
        raise IsolationUnavailable("required isolation is unavailable")
    job = runner.start(policy)
    try:
        return job.wait(policy.limits["timeout_seconds"])
    finally:
        job.destroy()
