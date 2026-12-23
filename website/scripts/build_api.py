"""Build the website API and Markdown pages after installing this checkout's wheel."""

import os
import re
import shutil
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, distribution
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "website/static/api"
GUIDE = '<a href="/PyRattle/docs/first-run/">First run guide</a>'


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def verify_install(revision: str) -> None:
    # Releases and source builds can share a version. Compare the actual
    # modules used for introspection with the committed Python sources.
    try:
        wheel = distribution("pyrattl")
    except PackageNotFoundError:
        raise SystemExit("Install the current PyRattle wheel before building the API.")
    package = wheel.locate_file("pyrattl")
    spec = find_spec("pyrattl")
    if (
        not isinstance(package, Path)
        or not spec
        or spec.origin != str(package / "__init__.py")
        or not wheel.read_text("WHEEL")
    ):
        raise SystemExit("Expected a non-editable PyRattle wheel installation.")

    sources = git("ls-tree", "-r", "--name-only", revision, "src/pyrattl").decode()
    for source in sources.splitlines():
        if source.endswith(".py"):
            installed = package / Path(source).relative_to("src/pyrattl")
            expected = git("show", f"{revision}:{source}")
            if not installed.is_file() or installed.read_bytes() != expected:
                raise SystemExit(
                    f"Reinstall the wheel for {revision}. Mismatch in {source}"
                )


def restore_history(revision: str) -> None:
    # Only publish reviewed blobs from this commit, never local files or stale output.
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    entries = git("ls-tree", revision, "website/api-history/")
    for entry in entries.splitlines():
        mode, kind, blob, path = entry.decode().split(maxsplit=3)
        match = re.fullmatch(r"website/api-history/([0-9a-f]{40})\.html", path)
        if not match:
            continue
        if mode != "100644" or kind != "blob":
            raise SystemExit(f"Expected a regular HTML snapshot at {path}")
        previous = match[1]
        contents = git("cat-file", "blob", blob)
        if f"Source revision <code>{previous}</code>".encode() not in contents:
            raise SystemExit(f"Incorrect source revision in {path}")
        directory = OUTPUT / previous
        directory.mkdir(parents=True)
        (directory / "index.html").write_bytes(contents)


def build_markdown(root: Path, revision: str) -> None:
    """Mirror top-level guides so sibling .md links resolve on Pages."""
    destination = root / "website/static/markdown"
    destination.mkdir(parents=True, exist_ok=True)
    for stale in destination.glob("*.md"):
        stale.unlink()

    def rewrite(match: re.Match[str]) -> str:
        target = match[1]
        if target == "api/README.md":
            return "../api/"
        path = target.removeprefix("../")
        view = "tree" if (root / path.split("#")[0]).is_dir() else "blob"
        return f"https://github.com/QuicqDev/PyRattle/{view}/{revision}/{path}"

    # Only change link destinations. Keep shell paths and examples intact.
    links = re.compile(r"(?<=\]\()(api/README\.md|\.\./[^)\s]+)(?=\))")
    for guide in (root / "docs").glob("*.md"):
        text = guide.read_text(encoding="utf-8")
        (destination / guide.name).write_text(
            links.sub(rewrite, text), encoding="utf-8"
        )


def main() -> None:
    revision = git("rev-parse", "--verify", "HEAD").decode().strip()
    verify_install(revision)
    restore_history(revision)
    subprocess.run(
        [sys.executable, "-I", ROOT / "docs/api/generate.py", revision, OUTPUT],
        check=True,
    )

    index = OUTPUT / "index.html"
    page = OUTPUT / revision / "index.html"
    reference = page.read_text(encoding="utf-8")
    if not index.is_file() or 'href="../index.html"' not in reference:
        raise SystemExit("The API generator must support revision navigation.")
    listing = index.read_text(encoding="utf-8")
    listing = listing.replace("<h1>", f"<nav>{GUIDE}</nav>\n<h1>", 1)
    index.write_text(listing, encoding="utf-8")
    page.write_text(
        reference.replace("</nav>", f" · {GUIDE}</nav>", 1), encoding="utf-8"
    )
    build_markdown(ROOT, revision)


if __name__ == "__main__":
    # Verify and generate with the same isolated import path.
    if not sys.flags.isolated:
        os.execv(sys.executable, [sys.executable, "-I", __file__])
    main()
