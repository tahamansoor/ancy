"""Build the release files in dist/: one wheel per CPU type, install.sh and checksums.

Each wheel carries the Go tools, so installing needs no Go. Everything is built
from a temporary copy, so nothing is left behind in the source folder.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
CPUS = {"x86_64": "amd64", "aarch64": "arm64"}  # uname -m: GOARCH


def run(*command, **options):
    subprocess.run([str(c) for c in command], check=True, **options)


def main() -> None:
    version = (ROOT / "src/ancy/__init__.py").read_text().split('__version__ = "')[1].split('"')[0]
    changed = subprocess.run(
        ["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True
    ).stdout
    if changed:
        print("WARNING: there are uncommitted changes. Do not publish these files.")

    shutil.rmtree(DIST, ignore_errors=True)
    DIST.mkdir()
    sums = {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        source = tmp / "source"
        source.mkdir()
        for name in ("pyproject.toml", "README.md", "LICENSE"):
            shutil.copy(ROOT / name, source)
        shutil.copytree(
            ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info")
        )
        run(sys.executable, "-m", "pip", "wheel", "--quiet", "--no-deps", "-w", tmp / "pure", source)
        (pure,) = (tmp / "pure").glob("*.whl")

        for cpu, goarch in CPUS.items():
            work = tmp / cpu
            run(sys.executable, "-m", "wheel", "unpack", "-d", work, pure, stdout=subprocess.DEVNULL)
            (unpacked,) = work.iterdir()
            binary = unpacked / "ancy" / "bin" / "ancy-tools"
            # Static, so the same file runs on any Linux distribution.
            run(
                "go", "build", "-trimpath", "-ldflags=-s -w", "-o", binary, "./cmd/ancy-tools",
                cwd=ROOT / "tools",
                env={**os.environ, "CGO_ENABLED": "0", "GOOS": "linux", "GOARCH": goarch},
            )
            binary.chmod(0o755)
            (work / "out").mkdir()
            run(sys.executable, "-m", "wheel", "pack", "-d", work / "out", unpacked, stdout=subprocess.DEVNULL)
            (packed,) = (work / "out").glob("*.whl")
            run(
                sys.executable, "-m", "wheel", "tags", "--remove",
                "--platform-tag", f"manylinux_2_17_{cpu}.musllinux_1_1_{cpu}", packed,
                stdout=subprocess.DEVNULL,
            )
            (tagged,) = (work / "out").glob("*.whl")
            shutil.copy(tagged, DIST)
            sums[cpu] = (tagged.name, hashlib.sha256(tagged.read_bytes()).hexdigest())

    script = (ROOT / "scripts/install.sh").read_text().replace("@VERSION@", version)
    for cpu, (name, digest) in sums.items():
        script = script.replace(f"@WHEEL_{cpu}@", name).replace(f"@SHA_{cpu}@", digest)
    (DIST / "install.sh").write_text(script)
    lines = [f"{digest}  {name}\n" for name, digest in sums.values()]
    lines.append(f"{hashlib.sha256(script.encode()).hexdigest()}  install.sh\n")
    (DIST / "SHA256SUMS").write_text("".join(lines))
    print(f"ancy {version}: " + ", ".join(sorted(p.name for p in DIST.iterdir())))


if __name__ == "__main__":
    main()
