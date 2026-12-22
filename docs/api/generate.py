"""Build an offline API reference from the matching installed PyRattle wheel."""

import argparse
import inspect
import re
from collections.abc import Iterator
from html import escape
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

MODULES = (
    "pyrattl",
    "pyrattl.adapter",
    "pyrattl.asyncio_bridge",
    "pyrattl.build",
    "pyrattl.cli",
    "pyrattl.compiler",
    "pyrattl.compiler_diagnostics",
    "pyrattl.contracts",
    "pyrattl.diagnostics",
    "pyrattl.incremental",
    "pyrattl.project",
    "pyrattl.proof",
    "pyrattl.testing",
    "pyrattl.toolchain",
    "pyrattl.verify",
)


def entries(module_name: str) -> Iterator[tuple[str, object]]:
    module = import_module(module_name)
    names = getattr(module, "__all__", None)
    if names is None:
        names = [
            key
            for key, value in vars(module).items()
            if not key.startswith("_")
            and getattr(value, "__module__", None) == module_name
        ]
    for name in sorted(names):
        obj = getattr(module, name)
        yield name, obj
        if inspect.isclass(obj):
            for key, value in vars(obj).items():
                if key.startswith("_") and key != "__call__":
                    continue
                if isinstance(value, property):
                    yield f"{name}.{key}", value
                elif callable(value):
                    yield f"{name}.{key}", getattr(obj, key)


def article(name: str, obj: object) -> str:
    signature = str(inspect.signature(obj)) if callable(obj) else ""
    doc = inspect.getdoc(obj) or ""
    return (
        f'<article id="{name}"><h3><a href="#{name}">{name}</a></h3>'
        f"<code>{escape(signature)}</code><p>{escape(doc)}</p></article>"
    )


def render(revision: str) -> str:
    sections = []
    for module in MODULES:
        items = [article(f"{module}.{name}", obj) for name, obj in entries(module)]
        sections.append(f"<section><h2>{module}</h2>{''.join(items)}</section>")
    template = Path(__file__).with_name("reference.html").read_text(encoding="utf-8")
    return (
        template.replace("{{revision}}", revision)
        .replace("{{version}}", escape(version("pyrattl")))
        .replace("{{sections}}", "\n".join(sections))
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="full Git commit of the installed source")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{40}", args.revision):
        parser.error("expected a full lowercase Git commit hash")
    page = args.destination / args.revision / "index.html"
    contents = render(args.revision)
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(contents, encoding="utf-8")
    print(page)


if __name__ == "__main__":
    main()
