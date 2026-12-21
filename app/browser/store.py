from contextlib import contextmanager
from pathlib import Path
import json
import os
import re
import threading
import uuid

from app.paths import ROOT

DATA = ROOT / 'data' / 'web-models'
_MUTEX = threading.RLock()


class FileLease:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = open(path, 'a+b')
        self.file.seek(0, 2)
        if self.file.tell() == 0:
            self.file.write(b'0')
            self.file.flush()
        self.file.seek(0)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise ValueError('该网页连接正在另一端使用。请先关闭占用它的 Web 服务或客户端，再在这里打开。') from None

    def close(self):
        if self.file.closed:
            return
        self.file.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(self.file.fileno(), fcntl.LOCK_UN)
        self.file.close()

    def __enter__(self): return self
    def __exit__(self, *args): self.close()


def check_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'web_[a-f0-9]{16}', value):
        raise ValueError('网页连接编号无效')
    return value


def registry_path(): return DATA / 'connections.json'


def all_records():
    with _MUTEX:
        path = registry_path()
        if not path.exists(): return []
        return json.loads(path.read_text(encoding='utf-8'))


def get_record(identifier):
    check_id(identifier)
    record = next((r for r in all_records() if r['id'] == identifier), None)
    if not record: raise ValueError('网页连接不存在，请重新添加')
    return record


def save_record(record):
    with _MUTEX, FileLease(DATA / 'registry.lock'):
        records = all_records()
        position=next((i for i,r in enumerate(records) if r['id']==record['id']),None)
        if position is None:records.append(record)
        else:records[position]=record
        path = registry_path()
        temp = path.with_name('connections-' + uuid.uuid4().hex + '.tmp')
        temp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)


def delete_record(identifier):
    check_id(identifier)
    with _MUTEX, FileLease(DATA / 'registry.lock'):
        records = [r for r in all_records() if r['id'] != identifier]
        path = registry_path()
        temp = path.with_name('connections-' + uuid.uuid4().hex + '.tmp')
        temp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(path)
