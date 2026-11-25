"""Verify every hashed file in an Automower backup manifest."""
import argparse
import hashlib
import json
import sys
from pathlib import Path


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    args = parser.parse_args()

    manifest_path = args.backup / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checked = []
    failures = []
    for item in manifest.get("files", []):
        name = item.get("file")
        expected = item.get("sha256")
        if not name or not expected:
            continue
        path = args.backup / name
        if not path.is_file():
            failures.append({"file": name, "problem": "missing"})
            continue
        actual = digest(path)
        checked.append(name)
        if actual != expected:
            failures.append({"file": name, "problem": "hash mismatch"})

    print(json.dumps({
        "backup": str(args.backup.resolve()),
        "verified_files": len(checked),
        "failures": failures,
        "result": "PASS" if not failures else "FAIL",
    }, indent=2))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
