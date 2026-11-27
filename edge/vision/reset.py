"""Úplný místní reset dat osob po zastavení jejich výpočetních vláken."""

from pathlib import Path
import re
import shutil


def _checked_tree(root, target):
    target = Path(target).absolute()
    if target == root or not target.is_relative_to(root) or target.resolve() != target:
        raise ValueError("Cil mazani musi zustat v mistnim ulozisti EDGE bez odkazu.")
    paths = [target]
    while paths:
        path = paths.pop()
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError("Data obsahuji odkaz; mazani bylo zastaveno.")
        if path.resolve() != path.absolute():
            raise ValueError("Data smeruji mimo puvodni slozku; mazani bylo zastaveno.")
        if path.is_dir():
            paths.extend(path.iterdir())
    return target


def reset_people(worker, profiles, observations, targets=None):
    """Volá resetovací vlákno. Modely, konfiguraci a identitu EDGE zachová."""
    worker.close()  # Dokončí publikace i zápisy; staré úlohy už nikdy nezmění galerii.
    root = profiles.root
    if observations.root != root:
        raise ValueError("Galerie a pozorovani musi mit stejne mistni uloziste.")
    gallery = _checked_tree(root, root / "profiles")
    _checked_tree(root, profiles.path)
    _checked_tree(root, root / "storage")
    body = _checked_tree(root, root / "storage" / "body-samples")
    if targets is not None:
        if targets.root != root:
            raise ValueError("Cile musi byt ve stejnem mistnim ulozisti.")
        _checked_tree(root, targets.directory)
    folders = [path for path in gallery.iterdir() if path.is_dir()
               and re.fullmatch(r"person-\d+", path.name)] if gallery.exists() else []
    removal_folders = folders + ([body] if body.exists() else [])
    files = sum(sum(path.is_file() for path in folder.rglob("*")) for folder in removal_folders)
    with profiles.lock:
        count = len(profiles.profiles)
        empty = {"profiles": []}
        profiles._write(empty)
        profiles.data, profiles.indexes = empty, {}
        profiles.dirty, profiles.last_flush, profiles.missing_images = False, None, 0
    with observations.lock, observations.db:
        observations.db.execute("DELETE FROM observations")
        observations.db.execute("DELETE FROM body_samples")
        observations.db.execute("DELETE FROM outbox")
        observations.active.clear()
    if targets is not None:
        targets.clear()
    # Uložení nesmí držet zámek SQLite během pomalejšího mazání fotografií.
    for folder in removal_folders:
        _checked_tree(root, folder)
        shutil.rmtree(folder)
    return {"profiles": count, "files": files}
