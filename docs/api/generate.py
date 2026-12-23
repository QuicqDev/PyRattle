"""Build an offline API reference from the matching installed PyRattle wheel."""

import argparse
import inspect
import re
from collections.abc import Iterator
from html import escape
from importlib import import_module
from importlib.metadata import version
from pathlib import Path

REVISION = re.compile("[0-9a-f]{40}")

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


def render_index(destination: Path) -> str:
    revisions = sorted(
        path.name
        for path in destination.iterdir()
        if REVISION.fullmatch(path.name) and (path / "index.html").is_file()
    )
    links = "\n".join(
        f'<li><a href="{revision}/index.html"><code>{revision}</code></a></li>'
        for revision in revisions
    )
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PyRattle API revisions</title>
<style>body {{ font: 1rem/1.5 system-ui; max-width: 56rem; margin: auto; padding: 1rem; overflow-wrap: anywhere }}</style>
<h1>PyRattle API revisions</h1>
<p>Choose a source commit to search its API reference.</p>
<ul>
{links}
</ul>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision", help="full Git commit of the installed source")
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not REVISION.fullmatch(args.revision):
        parser.error("expected a full lowercase Git commit hash")
    page = args.destination / args.revision / "index.html"
    contents = render(args.revision)
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(contents, encoding="utf-8")
    index = args.destination / "index.html"
    index.write_text(render_index(args.destination), encoding="utf-8")
    print(page)


if __name__ == "__main__":
    main()
