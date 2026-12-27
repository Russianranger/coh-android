#!/usr/bin/env python3
"""Write files.json (what install.sh fetches) and the pins of the programs in it. Run after any change to the package.

  python3 steamos/make_manifest.py           write
  python3 steamos/make_manifest.py --check   fail when something is out of date
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = 'client/coh-client-x86_64.tar.xz'
ARCHITECT = 'server/mission-server-i686.tar.xz'
DOORS = 'server/doors.db.xz'


def package_files():
    names = ['run.py', 'pins.json', 'README.md', CLIENT, ARCHITECT, DOORS]
    names += ['icon.png'] if (HERE / 'icon.png').is_file() else []
    names += sorted(path.relative_to(HERE).as_posix() for pattern in ('coh/*.py', 'stories/*.storyarc') for path in HERE.glob(pattern))
    return names


def pins_text():
    pins = json.loads((HERE / 'pins.json').read_text())
    for name, path in (('client', CLIENT), ('architect', ARCHITECT)):
        raw = (HERE / path).read_bytes()
        pins['downloads'][name].update(path=path, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    return json.dumps(pins, indent=1) + '\n'


def manifest_text(pins):
    files = {}
    for name in package_files():
        raw = pins.encode() if name == 'pins.json' else (HERE / name).read_bytes()
        files[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    return json.dumps({'format': 1, 'files': files}, indent=1) + '\n'


def main(check):
    pins = pins_text()
    wanted = {'pins.json': pins, 'files.json': manifest_text(pins)}
    stale = [name for name, text in wanted.items()
             if not (HERE / name).is_file() or (HERE / name).read_text() != text]
    if check:
        return 'out of date: ' + ', '.join(stale) if stale else 0
    for name in stale:
        (HERE / name).write_text(wanted[name])
        print('wrote', name)
    return 0


if __name__ == '__main__':
    sys.exit(main('--check' in sys.argv[1:]))
