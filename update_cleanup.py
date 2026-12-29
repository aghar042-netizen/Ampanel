"""Delete old manual-update ZIPs after a successful panel update."""
import glob
import os
import zipfile

DEFAULT_KEEP = 3
CHOICES = (0, 1, 2, 3, 5, 10)   # 0 = automatic cleanup off


def _is_update_package(path):
    try:
        with zipfile.ZipFile(path) as zf:
            leaves = {n.replace("\\", "/").rsplit("/", 1)[-1] for n in zf.namelist()}
        return "app.py" in leaves and "index.html" in leaves
    except (OSError, zipfile.BadZipFile):
        return False


def prune(installed, keep, directory="/root"):
    """Keep `installed` plus the newest older packages, `keep` files in total.

    Files newer than the installed one (uploaded, not yet installed) and ZIPs
    that are not AMPanel packages are never touched. Returns (count, bytes).
    """
    current = os.path.join(directory, os.path.basename(installed or ""))
    if keep <= 0 or not installed or not os.path.isfile(current):
        return 0, 0
    limit = os.path.getmtime(current)
    older = []
    for path in glob.glob(os.path.join(glob.escape(directory), "ampanel*.zip")):
        if path == current or os.path.islink(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        if st.st_mtime < limit and _is_update_package(path):
            older.append((st.st_mtime, st.st_size, path))
    count = freed = 0
    for _, size, path in sorted(older, reverse=True)[keep - 1:]:
        try:
            os.remove(path)
        except OSError:
            continue
        count += 1
        freed += size
    return count, freed
