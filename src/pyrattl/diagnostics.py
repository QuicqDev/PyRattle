"""Opt-in diagnostics for subprocess return codes."""

import os
import signal

__all__ = ["explain_signal"]


def explain_signal(returncode: int) -> str | None:
    """Explain a negative POSIX subprocess return code, or return None otherwise.

    Pass the original returncode from CompletedProcess or CalledProcessError.
    The signal identifies how the process ended, but cannot establish why.
    """
    if os.name != "posix" or returncode >= 0:
        return None

    number = -returncode
    try:
        name = signal.Signals(number).name
    except ValueError:
        return f"Terminated by signal {number} (unknown to this Python runtime)."

    message = f"Terminated by {name} (signal {number})."
    if name == "SIGILL":
        return (
            f"{message} Check the CPU features available to the program against "
            "the binary's requirements. A Rattle panic can also raise SIGILL. "
            "Check stderr privately for panic diagnostics, which may be absent."
        )
    if name == "SIGTRAP":
        return (
            f"{message} A Rattle stack overflow can trigger SIGTRAP silently. "
            "Check stack usage and recursion depth."
        )
    return message
