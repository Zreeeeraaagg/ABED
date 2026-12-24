"""Build a local release archive from reviewed source and evidence only."""

from pathlib import Path
import hashlib
import zipfile
import re
import argparse
import shutil
import tempfile
import subprocess
import sys
import os
from tools.verify_bundle import ROOT, OUT, PROFILES, verify_files, validate

manifest = OUT / "SHA256SUMS.txt"
sources = {"abed", "static", "tests", "bench", "ops", "tools"}
toplevel = {
    ".dockerignore",
    ".gitattributes",
    ".gitignore",
    "compose.yaml",
    "demo.py",
    "Dockerfile",
    "labstack.py",
    "lan_demo.py",
    "PROGRESS.md",
    "README.md",
    "HANDOFF.md",
    "release-constraints.txt",
    "requirements-linux.lock",
    "requirements-test.txt",
    "requirements-win.lock",
    "requirements.txt",
    "run.cmd",
    "server.py",
    "verify.py",
}
approved = {
    "acceptance.md",
    "arrivals.csv",
    "burst.png",
    "comparison.png",
    "completed.csv",
    "confirmation.log",
    "crosscheck.json",
    "dashboard.png",
    "demo-trace.json",
    "demo.webm",
    "diagnostics.json",
    "extended.log",
    "firefox-handoff.log",
    "firefox.log",
    "gateway.json",
    "handoff.log",
    "index.html",
    "launcher.json",
    "layouts.log",
    "recovered.png",
    "results.csv",
    "run.json",
    "scorecard.json",
    "stress.json",
    "video.log",
    "webkit.log",
    "release.html",
    "review.png",
    "checks.txt",
    "diagnostic.log",
}
ext = {
    ".json",
    ".jsonl",
    ".csv",
    ".svg",
    ".html",
    ".png",
    ".txt",
    ".md",
    ".lua",
    ".css",
    ".py",
    ".js",
    ".sha256",
}
sensitive = re.compile(
    rb'(?i)bearer [a-z0-9._-]{16,}|redis://[^/\s{}]*@|-----BEGIN (?:RSA |EC )?PRIVATE KEY|a=ice-pwd:[a-z0-9]|a=candidate:[a-z0-9]|C:\\Users\\|"(?:token|password|sdp)"\s*:'
)


def include(path):
    parts = path.relative_to(ROOT).parts
    if path.is_symlink() or any(
        p in (".git", ".runtime", "__pycache__", ".venv", ".pytest_cache")
        for p in parts
    ):
        return False
    if len(parts) == 1:
        return path.name in toplevel
    if parts[0] == "assets":
        return parts[1:] == ("timetable.pdf",)
    if parts[0] in sources:
        return path.suffix in ext
    if parts[0] != "reports":
        return False
    if parts[1] != "day06":
        return (
            parts[1] in {"day01", "day02", "day03", "day04", "day05", "index.html"}
            and path.suffix in ext
            and path.stat().st_size > 0
        )
    if len(parts) == 3:
        if (
            path.suffix == ".jsonl"
            and path.name.startswith("endurance-")
            and not path.with_suffix(".json").exists()
        ):
            return False
        return path.name in approved or bool(
            re.fullmatch(r"endurance-\d{8}T\d{6}\.jsonl?", path.name)
        )
    if parts[2] == "challenges":
        return parts[3] in PROFILES and path.suffix in ext
    return parts[2] in ("events", "figures", "replays") and path.suffix in ext


def archive(destination):
    validate()
    records = []
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or not include(path):
            continue
        data = path.read_bytes()
        name = path.relative_to(ROOT).as_posix()
        if path.suffix not in (".webm", ".png", ".pdf") and sensitive.search(data):
            raise ValueError("Review sensitive pattern in " + name)
        records.append((hashlib.sha256(data).hexdigest(), name))
    names = {n for _, n in records}
    if not toplevel <= names or any(
        "reports/day06/" + f not in names for f in approved
    ):
        raise ValueError("Missing required release file")
    manifest.write_bytes("".join(f"{sha}  {name}\n" for sha, name in records).encode())
    verify_files()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="abed-check-") as tmp:
        staging = Path(tmp)
        filename = staging / "release.zip"
        with zipfile.ZipFile(
            filename, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
        ) as z:
            for name in sorted(names | {manifest.relative_to(ROOT).as_posix()}):
                z.write(ROOT / name, "Day-06/" + name)
        with zipfile.ZipFile(filename) as z:
            if z.testzip() is not None:
                raise ValueError("Invalid CRC")
            z.extractall(staging)
        folder = staging / "Day-06"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)
        for module in (
            "tools.verify_bundle",
            "bench.report",
            "tools.brief",
            "tools.verify_bundle",
        ):
            proc = subprocess.run(
                [sys.executable, "-m", module],
                cwd=folder,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf8",
            )
            if proc.returncode:
                raise RuntimeError(module + " " + proc.stderr[-1200:])
            print("PASS clean extraction", module)
        shutil.copyfile(filename, destination)
    sha = hashlib.sha256(destination.read_bytes()).hexdigest()
    destination.with_suffix(".zip.sha256").write_text(
        sha + "  " + destination.name + "\n", encoding="ascii"
    )
    print(destination.name, sha)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("zip", type=Path)
    args = p.parse_args()
    if args.zip.suffix != ".zip" or args.zip.exists():
        p.error("Choose a new .zip output path")
    archive(args.zip)
