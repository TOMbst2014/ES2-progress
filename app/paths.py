"""Resolve editable project assets for source runs and the desktop executable."""
from pathlib import Path
import sys


def project_root():
    if not getattr(sys, 'frozen', False):
        return Path(__file__).resolve().parent.parent
    executable_dir = Path(sys.executable).resolve().parent
    for folder in (executable_dir, *list(executable_dir.parents)[:3]):
        if (folder / 'run.py').is_file() and (folder / 'static' / 'index.html').is_file():
            return folder
    return executable_dir


ROOT = project_root()
BUNDLE = Path(getattr(sys, '_MEIPASS', ROOT))
STATIC = ROOT / 'static' if (ROOT / 'static').is_dir() else BUNDLE / 'static'
