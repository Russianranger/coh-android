#!/usr/bin/env python3
"""Which files under maps/missions are mission maps, and how a generation run divides them.

Owner, 2026-11-30 (Thor 0.13.95, export 20261201-005827: "Beacon file not loaded for
map: MAPS/MISSIONS/UNIQUE/I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/
HIDDEN_LONGBOW_BASE.TXT"): "The mission maps are missing beacon data, please work on
adding that for all."

upstream/i24/data/maps/missions holds 5,105 .txt files. 2,569 of them are layers
("..._layer_...": geometry, spawns, audio...): 1,913 that another map file of that tree
names with "Import", and 656 that no file imports any more. The MapServer never loads a
layer by itself. The other 2,536 are the maps here; mission.mapspecs names 1,844 of them
(the random mission sets) and the story arcs name unique ones. A map's inputs are its own
file and every file it imports, directly or through a layer; 54 imported layers belong to
a city zone (Praetorian instances of a zone).

Nothing here reads or writes outside the repository tree; upstream/ is only read.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / 'upstream/i24/data'
FOLDER = 'maps/missions'
# The guest's own rule for a mission map it starts (character_zoning.MISSION_MAP_NAME).
MAP_NAME = re.compile(r'maps/missions/(?:[a-z0-9_][a-z0-9_.-]{0,63}/){1,8}[a-z0-9_][a-z0-9_.-]{0,95}\.txt')
MAX_NAME = 200                      # the host generator's bound (patches/zone-beacons/0001)
IMPORT = re.compile(rb'^[ \t]*Import[ \t]+(\S+)', re.I | re.M)
MAX_MAP_BYTES = 16 * 1024 * 1024
MAX_CLOSURE = 64
# A map whose own and imported text is below this is "small": an interior of trays, seconds
# to minutes of generation. The rest are outdoor maps and instances of whole zones (a zone
# of 5 MB took 77 minutes with three workers, run 42731367743).
SMALL_BYTES = 1000000
SELECTIONS = ('pilot', 'small', 'large', 'all')
# The pilot: the Thor's map, CI's test mission folder (the probe's door picks one of its
# layouts), and one map of each size class spread over the list.
PILOT_NAMED = ('maps/missions/unique/i21_unique_maps/mercy_island/operative_kuzmin/hidden_longbow_base.txt',)
PILOT_FOLDER = 'maps/missions/office/office_30/'
MAX_BATCHES = 64


def require(condition, message):
    if not condition:
        raise ValueError(message)


_INVENTORIES = {}


def inventory(data=DATA):
    """{map file: [bytes, [imported files]]} for every .txt under maps/missions (lower-case names)."""
    key = str(Path(data).resolve())
    if key not in _INVENTORIES:         # 930 MB of text: read once a process
        _INVENTORIES[key] = _inventory(data)
    return _INVENTORIES[key]


def _inventory(data):
    data = Path(data); folder = data / FOLDER
    require(folder.is_dir() and not folder.is_symlink(), 'No mission map folder in the data tree')
    found = {}
    for path in sorted(folder.rglob('*.txt')):
        require(path.is_file() and not path.is_symlink(), 'Mission map files must be regular files')
        name = path.relative_to(data).as_posix()
        require(name == name.lower() and name not in found, 'Mission map file names must be lower case and unique')
        size = path.stat().st_size
        require(0 < size <= MAX_MAP_BYTES, 'Mission map file size outside its bound: ' + name)
        imports = []
        for raw in IMPORT.findall(path.read_bytes()):
            target = raw.decode('latin-1').replace('\\', '/').lower().lstrip('/')
            if target not in imports:
                imports.append(target)
        found[name] = [size, imports]
    return found


def closure(name, files, data=DATA):
    """A map's own file and every file it imports (through layers too), as {name: bytes}.

    A named import the data lacks is left out here; the native map load decides what it
    means (four layers of two maps are absent from the data).
    """
    data = Path(data); seen = {}; pending = [name]
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        if current in files:
            seen[current] = files[current][0]; pending.extend(files[current][1])
        else:
            path = data / current
            if not (re.fullmatch(r'maps/[a-z0-9_./-]{1,190}\.txt', current) and '..' not in current
                    and path.is_file() and not path.is_symlink()):
                continue
            raw = path.read_bytes(); seen[current] = len(raw)
            pending.extend(m.decode('latin-1').replace('\\', '/').lower().lstrip('/') for m in IMPORT.findall(raw))
        require(len(seen) <= MAX_CLOSURE, 'Mission map imports exceed their bound: ' + name)
    return dict(sorted(seen.items()))


def maps(data=DATA):
    """{map: text bytes of its closure} for every mission map the guest could be asked to start."""
    files = inventory(data)
    imported = {target for _, targets in files.values() for target in targets}
    result = {}
    for name in files:
        if (name in imported or '_layer_' in name.rsplit('/', 1)[1] or MAP_NAME.fullmatch(name) is None
                or len(name) > MAX_NAME or '..' in name):
            continue
        result[name] = sum(closure(name, files, data).values())
    return result


def select(kind, weights):
    require(kind in SELECTIONS, 'Unknown mission map selection')
    names = sorted(weights)
    if kind == 'all':
        return names
    if kind == 'small':
        return [n for n in names if weights[n] < SMALL_BYTES]
    if kind == 'large':
        return [n for n in names if weights[n] >= SMALL_BYTES]
    chosen = {n for n in PILOT_NAMED if n in weights} | {n for n in names if n.startswith(PILOT_FOLDER)}
    small = [n for n in names if weights[n] < SMALL_BYTES]
    large = sorted((n for n in names if weights[n] >= SMALL_BYTES), key=lambda n: (weights[n], n))
    chosen.update(small[::max(1, len(small) // 24)][:24])
    # Three outdoor maps: the smallest, one a quarter up the list and the middle one.
    chosen.update(large[i] for i in (0, len(large) // 4, len(large) // 2) if large)
    return sorted(chosen)


def batches(names, weights, count):
    """`count` lists of maps of about equal weight; inside a list the lightest map comes first.

    A job starts its heavy maps last, so a job that runs out of time has finished the most maps.
    """
    require(type(count) is int and 1 <= count <= MAX_BATCHES, 'Batch count outside 1-64')
    order = sorted(names, key=lambda n: (-weights[n], n))
    bins = [[] for _ in range(count)]; loads = [0] * count
    for name in order:
        # A fixed cost per map (process starts) beside its text size.
        index = min(range(count), key=lambda i: (loads[i], i))
        bins[index].append(name); loads[index] += weights[name] + 200000
    return [sorted(members, key=lambda n: (weights[n], n)) for members in bins]


def plan(kind, count, data=DATA):
    weights = maps(data); chosen = select(kind, weights)
    require(chosen, 'No mission map selected')
    if kind == 'pilot':
        # Two jobs: the interiors finish first and can be read while the outdoor maps run.
        require(count == 2, 'The pilot runs as two batches')
        groups = [sorted((n for n in chosen if (weights[n] >= SMALL_BYTES) == bool(index)), key=lambda n: (weights[n], n))
                  for index in (0, 1)]
    else:
        groups = batches(chosen, weights, count)
    listing = hashlib.sha256(json.dumps(sorted(weights.items()), separators=(',', ':')).encode()).hexdigest()
    return {'format': 1, 'select': kind, 'batches': count, 'maps_total': len(weights), 'maps_selected': len(chosen),
            'maps_sha256': listing, 'groups': groups, 'weights': {name: weights[name] for name in chosen}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--select', required=True, choices=SELECTIONS)
    parser.add_argument('--batches', required=True, type=int)
    value = plan(parser.parse_args().select, parser.parse_args().batches)
    print(json.dumps({key: value[key] for key in ('select', 'batches', 'maps_total', 'maps_selected', 'maps_sha256')}
                     | {'sizes': [len(group) for group in value['groups']],
                        'bytes': [sum(value['weights'][n] for n in group) for group in value['groups']]}))
