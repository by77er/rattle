"""python prepare.py SERVICE_REPO ASYNC_REPO EMPTY_DESTINATION

Reads pinned Git objects from local clones, so uncommitted files are ignored.
A directory containing the exact files also works.
"""
from pathlib import Path
import hashlib
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
service, async_repo, root = map(Path, sys.argv[1:])
root.mkdir(exist_ok=False)
base = root / "explicit"
for checkout, library in [(service, "rattle-service"), (async_repo, "rattle-async")]:
    for line in (here / (library + ".blobs")).read_text().splitlines():
        blob, name = line.split(maxsplit=1)
        if (checkout / ".git").exists():
            data = subprocess.check_output(["git", "cat-file", "blob", blob], cwd=checkout)
        else:
            data = (checkout / name).read_bytes()
        digest = hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
        if digest != blob:
            raise ValueError(name)
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
for variant in ["explicit", "infer", "seven"]:
    target = root / variant
    if target != base:
        shutil.copytree(base, target)
    subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(here / (variant + ".diff"))],
                   cwd=target, check=True)
