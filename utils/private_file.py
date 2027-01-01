import csv
import os
from pathlib import Path
import subprocess
import tempfile


def private_write(target, content):
    # Restrict the empty file before writing, then replace in the same directory.
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".secrets-", delete=False) as file:
        temporary = Path(file.name)
    try:
        if os.name == "nt":
            info = subprocess.check_output(["whoami", "/user", "/fo", "csv", "/nh"],
                                           stderr=subprocess.DEVNULL)
            sid = next(csv.reader(info.decode("ascii", errors="replace").splitlines()))[-1]
            subprocess.run(["icacls", str(temporary), "/inheritance:r", "/grant:r", f"*{sid}:F"],
                           check=True, capture_output=True)
        temporary.write_text(content, encoding="utf-8", newline="")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
