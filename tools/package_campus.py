"""Create the Campus zip from the release sources, test evidence and instructions."""

import hashlib
from pathlib import Path
import argparse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TOP = {
    ".dockerignore",
    "Dockerfile",
    "compose.yaml",
    "bench/frozen.sha256",
    "README.md",
    "HANDOFF.md",
    "PROGRESS.md",
    "DAY6.md",
    "DAY6-HANDOFF.md",
    "labstack.py",
    "server.py",
    "verify.py",
    "run.cmd",
    "lan_demo.py",
    "demo.py",
    ".gitignore",
    ".gitattributes",
    "release-constraints.txt",
    "requirements.txt",
    "requirements-test.txt",
    "requirements-win.lock",
    "requirements-linux.lock",
}
SOURCE = {"abed", "bench", "ops", "tests", "tools", "static"}
SUFFIX = {".js", ".css", ".html", ".lua", ".py", ".md", ".csv", ".json", ".svg"}
RECORDS = {
    "campus-soak.jsonl",
    "campus-persistent.jsonl",
    "campus-final.jsonl",
    "campus-visible.jsonl",
}
EVIDENCE = {
    "board.png",
    "mobile.png",
    "portal.png",
    "portal-mobile.png",
    "presentation.png",
    "results.png",
    "extended.txt",
    "summary.json",
}


def files():
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if path.is_symlink() or not path.is_file() or "__pycache__" in rel.parts:
            continue
        keep = rel.as_posix() in TOP or rel.as_posix() == "assets/timetable.pdf"
        keep |= rel.parts[0] in SOURCE and path.suffix in SUFFIX
        keep |= rel.parts[0] == "docs" and path.suffix in SUFFIX | {".sha256"}
        keep |= rel.parent.as_posix() == "reports" and rel.name in RECORDS
        keep |= rel.parent.as_posix() == "reports/campus" and rel.name in EVIDENCE
        keep |= rel.parts[0] == "reports" and rel.name == ".gitkeep"
        if keep:
            assert path.resolve().is_relative_to(ROOT)
            yield rel


def build(dest):
    assert not dest.exists(), "Choose a new file name"
    paths = list(files())
    names = {p.as_posix() for p in paths}
    required = (
        TOP
        | {"reports/campus/" + p for p in EVIDENCE}
        | {"reports/" + p for p in RECORDS}
    )
    if required - names:
        raise ValueError(sorted(required - names))
    with zipfile.ZipFile(
        dest, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=8
    ) as archive:
        for rel in paths:
            archive.write(ROOT / rel, "Campus/" + rel.as_posix())
    with zipfile.ZipFile(dest) as archive:
        assert archive.testzip() is None
        for rel in paths:
            assert archive.read("Campus/" + rel.as_posix()) == (ROOT / rel).read_bytes()
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".zip.sha256").write_text(
        f"{sha}  {dest.name}\n", encoding="ascii"
    )
    print(f"Verified {len(paths)} entries, {dest.stat().st_size} bytes, SHA-256 {sha}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
