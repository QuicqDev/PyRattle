"""Python interface to the installed word_count example."""

import os
import re
import subprocess
import sys

import pyrattl
from standalone.runtime import linux, resource

# A 64-bit usize in decimal followed by println!'s LF.
_STDOUT_LIMIT = 21


class WordCountError(RuntimeError):
    """The word-count program violated its output protocol."""


def count(text: str, timeout: float = 5) -> int:
    """Pass one literal UTF-8 argument and return the complete decimal result.

    Integrity and subprocess errors, including timeouts, propagate to the caller.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    if "\0" in text or os.fsencode(text) != text.encode("utf-8"):
        raise ValueError("text must be representable as one UTF-8 argument")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)):
        raise TypeError("a finite timeout is required")

    if not 0 < timeout <= sys.float_info.max:
        raise ValueError("timeout must be finite and positive")
    if not __package__:
        raise resource.IntegrityError("word count requires an installed package")

    manifest = resource.load_manifest(__package__)
    executable = resource.resolve(
        __package__, manifest, "bin/word_count", host_snapshot=linux.snapshot()
    )
    result = None
    try:
        result = pyrattl.run_bytes(
            executable,
            text,
            check=False,
            timeout=timeout,
            stdout_limit=_STDOUT_LIMIT,
            stderr_limit=0,
        )
    except subprocess.TimeoutExpired:
        pass
    # Raise outside the handler so the original error is not kept as context.
    # It holds the partial count, child stderr and the caller's text.
    if result is None:
        raise subprocess.TimeoutExpired("word_count", timeout)
    if result.returncode:
        raise subprocess.CalledProcessError(result.returncode, "word_count")
    if result.stderr or not re.fullmatch(rb"(?:0|[1-9][0-9]{0,19})\n", result.stdout):
        raise WordCountError("expected one unsigned decimal line and empty stderr")
    return int(result.stdout)
