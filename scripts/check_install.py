"""Check an installed pyrattl using only the current Python interpreter."""

import argparse
import sys
from importlib.metadata import version

import pyrattl


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", action="store_true", help="require the additional source APIs"
    )
    args = parser.parse_args()
    print(f"pyrattl {version('pyrattl')} from {pyrattl.__file__}")
    echo = ("-I", "-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())")
    text = "Hello, 雪!\n"
    if pyrattl.run(sys.executable, *echo, input=text, timeout=5).stdout != text:
        raise SystemExit("Text round trip failed")
    payload = {"items": ["雪", 42, None]}
    if pyrattl.run_json(sys.executable, payload, *echo, timeout=5) != payload:
        raise SystemExit("JSON round trip failed")
    print("Text and JSON round trips passed")

    if args.checkout:
        try:
            from pyrattl import Program
            from pyrattl.toolchain import discover
        except ImportError as exc:
            raise SystemExit(
                f"Install the PyRattle checkout with pip install . ({exc})"
            )
        data = b"\x00\xff"
        program = Program(sys.executable, *echo, timeout=5)
        if program.run_bytes(input=data).stdout != data:
            raise SystemExit("Binary round trip failed")
        # Exercise file lookup without requiring or executing any external tool.
        report = discover(rattle=sys.executable)
        if report.rattle.status in {"missing", "unusable"}:
            raise SystemExit(report.rattle.detail)
        print("Program, binary round trip and local file lookup passed")


if __name__ == "__main__":
    main()
