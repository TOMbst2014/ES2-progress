"""Install browser automation into both launcher and configured desktop Python."""
from pathlib import Path
import os
import subprocess
import sys

root=Path(__file__).resolve().parent.parent
if __name__=='__main__':
    interpreters={str(Path(sys.executable).resolve())}
    configured=root/'desktop'/'python-path.txt'
    value=os.getenv('VERITY_PYTHON') or (configured.read_text(encoding='utf-8-sig').strip() if configured.exists() else '')
    if value and Path(value).is_file():interpreters.add(str(Path(value).resolve()))
    for executable in sorted(interpreters):
        print('Installing browser component for:',executable,flush=True)
        subprocess.run([executable,'-m','pip','install','-r',str(root/'requirements-web-models.txt')],check=True)
    print('Ready. Restart Verity. Uses installed Microsoft Edge; no separate browser download needed.')
