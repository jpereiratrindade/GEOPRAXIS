import csv
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value):
    require(not isinstance(value,bool), 'Valor booleano não é coordenada, cota ou parâmetro numérico.')
    v = float(value)
    require(math.isfinite(v), 'Número não finito.')
    return v


def ident(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]+', value),
            'Identificador deve ser ASCII, sem espaços ou pontuação.')
    return value


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(',', ':')).encode('ascii')


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def write_new(path, value):
    with Path(path).open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')


def read_csv(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def utc():
    return datetime.now(timezone.utc).isoformat()
