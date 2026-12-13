"""Strict local quality evidence input; not a signature or identity service."""
import hashlib,json,stat
from pathlib import Path
from .parsers import json_pairs,reject_constant

MAX=128*1024**2

def load_bytes(path):
    p=Path(path);s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1 or s.st_size>MAX:
        raise ValueError('质量证据须为独立普通文件，且不超过128 MiB')
    with p.open('rb') as f:raw=f.read(MAX+1)
    if len(raw)>MAX:raise ValueError('质量证据超限')
    return raw

def load_bound(path):
    raw=load_bytes(path)
    try:
        x=json.loads(raw.decode('utf-8-sig'),object_pairs_hook=json_pairs,parse_constant=reject_constant)
        json.dumps(x,allow_nan=False,ensure_ascii=False).encode('utf-8')
    except (ValueError,UnicodeError,RecursionError,TypeError):raise ValueError('质量证据 JSON 无效') from None
    return x,hashlib.sha256(raw).hexdigest()

def read(path):return load_bound(path)[0]

def unchanged(path,expected):
    if load_bound(path)[1]!=expected:raise ValueError('审核期间输入文件变化，须重新审核')
