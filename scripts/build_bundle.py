"""Build dist/airlock.mcpb: the one-click Claude Desktop extension that staff install.

  uv run python scripts/build_bundle.py

The bundle uses the MCPB "uv" runtime: Claude Desktop installs Python and the dependencies itself,
so the coordinator needs no Python, no terminal and no API key. It ships the invented sample data
for practice runs, and never ships answer keys, caches, outputs or secrets.

The official MCPB tool (Node.js) validates the manifest and packs the bundle. If validation fails,
the build stops and nothing is packed.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "dist" / "bundle"
OUT = ROOT / "dist" / "airlock.mcpb"
MCPB = ["npx", "@anthropic-ai/mcpb@2.1.2"]
NEVER_SHIP = {"answer-keys", ".cache", "out", ".venv", "reference"}


def stage() -> None:
    shutil.rmtree(STAGE, ignore_errors=True)
    STAGE.mkdir(parents=True)
    for f in ("pyproject.toml", "uv.lock", ".python-version", "README.md"):
        shutil.copy2(ROOT / f, STAGE / f)
    shutil.copytree(ROOT / "src" / "airlock", STAGE / "src" / "airlock", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(ROOT / "data" / "sample", STAGE / "data" / "sample")
    for f in ("main.py", "icon.png"):
        shutil.copy2(ROOT / "mcpb" / f, STAGE / f)
    manifest = json.loads((ROOT / "mcpb" / "manifest.json").read_text())
    manifest["version"] = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    (STAGE / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    shipped = [p.relative_to(STAGE) for p in STAGE.rglob("*") if p.is_file()]
    bad = [p for p in shipped if NEVER_SHIP & set(p.parts) or p.name.startswith(".env")]
    if bad:
        sys.exit(f"Refusing to bundle: {bad}")
    print(f"Staged {len(shipped)} files in {STAGE.relative_to(ROOT)}")


def pack() -> None:
    if shutil.which("npx") is None:
        sys.exit("The MCPB tool needs Node.js (npx). Install Node.js, then run this again.")
    OUT.unlink(missing_ok=True)
    subprocess.run(MCPB + ["validate", str(STAGE / "manifest.json")], check=True)
    subprocess.run(MCPB + ["pack", str(STAGE), str(OUT)], check=True)
    print(f"Built {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    stage()
    pack()
