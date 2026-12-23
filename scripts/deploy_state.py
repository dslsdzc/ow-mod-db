"""Fingerprint the inputs to the static site, independent of commit metadata."""
import hashlib
import os
import subprocess
from pathlib import Path

INPUTS = ("source", "site", "assets", "scripts", "requirements.txt",
          ".github/workflows/sync-translate.yml")


def fingerprint(root: Path) -> str:
    names = subprocess.check_output([
        "git", "ls-files", "-z", "--cached", "--others", "--exclude-standard",
        "--", *INPUTS,
    ], cwd=root).split(b"\0")
    state = hashlib.sha256()
    for name in sorted(set(names) - {b""}):
        path = root / os.fsdecode(name)
        state.update(len(name).to_bytes(8, "big"))
        state.update(name)
        if path.is_file():
            state.update(b"file\0")
            state.update(hashlib.sha256(path.read_bytes()).digest())
        else:
            state.update(b"missing\0")
    return state.hexdigest()


if __name__ == "__main__":
    print(fingerprint(Path(__file__).resolve().parents[1]))
