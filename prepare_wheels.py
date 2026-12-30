"""Prepare exactly the Windows x64 CPython 3.11 wheels listed in wheels.json."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent

def sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-dir", type=Path, help="Copy pinned wheels from an existing wheelhouse without using a network")
    parser.add_argument("--check", action="store_true", help="Only verify an existing wheels directory")
    args = parser.parse_args()
    manifest = json.loads((ROOT / "wheels.json").read_text(encoding="utf8"))
    target = ROOT / "wheels"
    missing = {}
    for name, expected in manifest.items():
        if name != Path(name).name or not name.endswith(".whl"):
            raise ValueError("Invalid wheel name")
        p = target / name
        if not p.is_file() or sha256(p) != expected:
            missing[name] = expected
    if not missing:
        print(f"Verified {len(manifest)} wheels for CPython 3.11, Windows x64")
        return
    if args.check:
        raise SystemExit("Missing or different wheel(s): " + ", ".join(missing))
    if any((target / n).exists() for n in missing):
        raise SystemExit("Unexpected local wheel content. Review and move the affected files before preparing dependencies.")
    with tempfile.TemporaryDirectory() as d:
        source = args.from_dir or Path(d)
        if args.from_dir is None:
            pins = []
            for name, expected in missing.items():
                package, version, _ = name.split("-", 2)
                pins.append(f"{package}=={version} --hash=sha256:{expected}")
            lock = source / "wheels.txt"
            lock.write_text("\n".join(pins) + "\n", encoding="ascii")
            subprocess.run([
                sys.executable, "-m", "pip", "download", "--disable-pip-version-check",
                "--only-binary=:all:", "--require-hashes", "--no-deps",
                "--platform", "win_amd64", "--implementation", "cp", "--python-version", "311",
                "--abi", "cp311", "--dest", str(source), "-r", str(lock)
            ], check=True)
        for name, expected in missing.items():
            if not (source / name).is_file() or sha256(source / name) != expected:
                raise SystemExit(f"Could not verify {name}")
        target.mkdir(exist_ok=True)
        for name in missing:
            shutil.copyfile(source / name, target / name)
    for name, expected in manifest.items():
        if sha256(target / name) != expected:
            raise SystemExit(f"Verification failed for {name}")
    print(f"Prepared {len(manifest)} verified Windows wheels in {target}")

if __name__ == "__main__":
    main()
