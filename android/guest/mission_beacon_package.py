"""A mission map's navigation graph, put in place before its MapServer loads the map.

Thor 0.13.95 (export 20261201-005827): "Beacon file not loaded for map: MAPS/MISSIONS/
UNIQUE/I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT". Owner,
2026-11-30: "The mission maps are missing beacon data, please work on adding that for
all." Without a graph a mission's enemies and the hero's pets cannot walk to a target.

The graphs are made on the host (tools/android/interactive/generate_mission_beacons.py)
from the world a mission's server runs in on the phone: the shared zone tree with the
mission maps' own collision leaves. They reach the phone in the navigation map pack, in
archives ("buckets"); a map's bucket follows from its name alone, so no index is
needed. The APK's pack descriptor pins each bucket's manifest; the manifest pins each
map's graph, its date file and the map's own text files. Maps added to the pack later
are a new series of buckets with its own archives (SERIES), so a part of the pack that a
phone already holds stays byte for byte and only the new parts are imported. A graph is installed only when
the map files in the tree are the ones it was made from. A supergroup base has no graph
here: its server builds the base from the database, not from a map file.

No Android-only import at module level: the host tools read the same names and checks.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import time
import zipfile
import mission_index
import zone_index

ROLE = 'authentic_native_mission_beacon_graphs'
POLICY = 'native_mission_graph_pinned_map_files_fresh_crc_readback_v1'
BUCKETS = 32
# Series and their bucket counts. '' is pack 1.1.0 (0.13.96: the 2,246 maps under 1 MB of
# map text); 'b' is pack 1.2.0 (owner, 2026-12-01: "Start the large maps now": the 276
# outdoor and zone-sized maps). A later series is asked first.
SERIES = {'': BUCKETS, 'b': 16}
SERIES_ORDER = ('b', '')
# character_zoning.MISSION_MAP_NAME, and the host generator's length bound.
MAP_NAME = re.compile(r'maps/missions/(?:[a-z0-9_][a-z0-9_.-]{0,63}/){1,8}[a-z0-9_][a-z0-9_.-]{0,95}\.txt')
MAX_NAME = 200
MAX_GRAPH = 512 * 1024 * 1024
MAX_MANIFEST = 16 * 1024 * 1024
MAX_ARCHIVE = 2 * 1024 * 1024 * 1024
MAX_MAPS = 4096                     # in one bucket
MAX_INPUTS = 64                     # a map's own file and the layers it imports
MAX_INPUT_BYTES = 16 * 1024 * 1024
NAVIGATION_PACK_ID = 'coh-navigation-maps'
NAVIGATION_DESCRIPTOR = 'navigation-maps-manifest.json'
NAVIGATION_ROOT = '/opt/coh-navigation'
# The generator's source and data, as for every graph (atlas_beacon_package).
SOURCE_COMMIT = '0b75ade0c801735e10c5798f641948a45cc50488'
DATA_COMMIT = 'd51533ec8e6a9cf726b9214968077a05fdcf19f3'
EPOCH = 1767225600                  # the time every installed world file carries
_MANIFESTS = {}                     # (path, sha256) -> a bucket's checked manifest, for the session


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def map_name(value):
    """A mission map's name as the graphs are keyed (forward slashes, lower case), or None."""
    if type(value) is not str or len(value) > 260:
        return None
    name = value.replace('\\', '/').casefold().lstrip('/')
    return name if MAP_NAME.fullmatch(name) is not None and '..' not in name and len(name) <= MAX_NAME else None


def names(name):
    """The MapServer's own beacon file name for a map (beaconGetBeaconFileName) and its date file."""
    require(type(name) is str and map_name(name) == name, 'Not a mission map name')
    graph = 'data/server/' + name + '.v8.bcn'
    return {'map': name, 'graph': graph, 'date': graph + '.date'}


def bucket(name, series=''):
    require(type(name) is str and map_name(name) == name and series in SERIES, 'Not a mission map name')
    return int(hashlib.sha256(name.encode('ascii')).hexdigest()[:8], 16) % SERIES[series]


def bucket_names(index, series=''):
    require(series in SERIES and type(index) is int and 0 <= index < SERIES[series],
            'Mission graph bucket outside its range')
    prefix = 'mission-beacons-%s%02d' % (series + '-' if series else '', index)
    return {'archive': prefix + '.zip', 'manifest': prefix + '-manifest.json'}


def pack_member(index, key, series=''):
    return 'runtime/' + bucket_names(index, series)[key]


def good_pin(record, limit):
    return (isinstance(record, dict) and set(record) == {'bytes', 'sha256'} and type(record['bytes']) is int
            and 0 < record['bytes'] <= limit and re.fullmatch('[0-9a-f]{64}', str(record['sha256'])) is not None)


def check_record(name, row):
    """One map's record in a bucket manifest: its graph, date file, map files and native witness."""
    own = names(name)
    require(isinstance(row, dict) and isinstance(row.get('files'), dict) and isinstance(row.get('inputs'), dict)
            and isinstance(row.get('native'), dict), 'Mission graph record differs: ' + name)
    files, inputs, native = row['files'], row['inputs'], row['native']
    require(set(files) == {own['graph'], own['date']} and good_pin(files[own['graph']], MAX_GRAPH)
            and files[own['graph']]['bytes'] > 18 and good_pin(files[own['date']], 12)
            and files[own['date']]['bytes'] == 12, 'Mission graph file closure differs: ' + name)
    require(0 < len(inputs) <= MAX_INPUTS and 'data/' + name in inputs
            and all(type(key) is str and re.fullmatch(r'data/maps/[a-z0-9_./-]{1,200}\.txt', key) and '..' not in key
                    and good_pin(value, MAX_INPUT_BYTES) for key, value in inputs.items()),
            'Mission graph map file pins differ: ' + name)
    require(native.get('native_full_graph_readback_verified') is True
            and native.get('fresh_ordinary_world_crc_verified') is True
            and native.get('native_collision_load_verified') is True
            and native.get('missing_groups') == 0 and native.get('missing_root_models') == 0
            and native.get('date_version') == 9 and type(native.get('combat_beacons')) is int
            and 1 <= native['combat_beacons'] <= 1000000 and type(native.get('connected_beacons')) is int
            and 0 <= native['connected_beacons'] <= native['combat_beacons']
            and type(native.get('native_pathfinder_successes')) is int and 0 <= native['native_pathfinder_successes'] <= 32
            and re.fullmatch('0x[0-9a-f]{8}', str(native.get('full_world_crc'))) is not None,
            'Mission graph native witness incomplete: ' + name)
    placeholders = native.get('noncollision_missing_groups', [])
    require(isinstance(placeholders, list) and len(placeholders) <= 64 and placeholders == sorted(set(placeholders))
            and all(isinstance(group, str) and re.fullmatch(r'[A-Za-z0-9_./-]{1,200}', group)
                    and group.casefold().startswith(('omni/encounterspawns/', 'object_library/omni/encounterspawns/'))
                    for group in placeholders), 'Mission graph names a missing collision group: ' + name)
    return row


def check_manifest(value, index, series=''):
    """A bucket's manifest: this world, this series and bucket, and only maps that belong in it."""
    require(series in SERIES and isinstance(value, dict) and value.get('format') == 1 and value.get('role') == ROLE
            and value.get('bucket') == index and value.get('buckets') == SERIES[series]
            # The first series' manifests (pack 1.1.0) carry no series name.
            and (value.get('series') == series if series else 'series' not in value)
            and value.get('source_commit') == SOURCE_COMMIT and value.get('data_commit') == DATA_COMMIT
            and isinstance(value.get('collision'), dict)
            and value['collision'].get('zone_files_sha256') == zone_index.COLLISION_FILES_SHA256
            and value['collision'].get('mission_files_sha256') == mission_index.COLLISION_FILES_SHA256
            and re.fullmatch('[0-9a-f]{64}', str(value.get('shared_input_files_sha256'))) is not None
            and isinstance(value.get('maps'), dict) and 0 < len(value['maps']) <= MAX_MAPS,
            'Mission graph manifest is for another world or bucket')
    for name, row in value['maps'].items():
        require(map_name(name) == name and bucket(name, series) == index,
                'Mission graph in another map\'s bucket: ' + str(name))
        check_record(name, row)
    return value


def read_manifest(path, expected, index, series=''):
    """A bucket manifest that equals the APK descriptor's pin; parsed once a session."""
    path = Path(path)
    require(good_pin(expected, MAX_MANIFEST), 'Invalid mission graph manifest pin')
    key = (str(path), expected['sha256'])
    if key not in _MANIFESTS:
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_size == expected['bytes'], 'Mission graph manifest is not the pinned file')
        raw = path.read_bytes()
        require(len(raw) == expected['bytes'] and hashlib.sha256(raw).hexdigest() == expected['sha256'],
                'Mission graph manifest differs from the APK\'s pin')
        _MANIFESTS[key] = check_manifest(json.loads(raw), index, series)
    return _MANIFESTS[key]


def navigation_descriptor(assets):
    """The navigation map pack descriptor this APK pins, or None when it names no pack."""
    path = Path(assets) / NAVIGATION_DESCRIPTOR
    if not path.exists():
        return None
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= 1024 * 1024, 'Navigation map pack descriptor refused')
    value = json.loads(path.read_bytes())
    require(isinstance(value, dict) and value.get('format') == 1 and value.get('id') == NAVIGATION_PACK_ID
            and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', str(value.get('version'))) and isinstance(value.get('files'), dict),
            'Navigation map pack descriptor differs')
    return value


def source(assets, navigation, name):
    """Where a map's graph is in the imported pack, or the reason it has none.

    {'status': 'found', archive, manifest (paths of objects named by SHA-256), pins, bucket, series,
    version} or {'status': 'no_pack' | 'no_mission_graphs_in_pack' | 'part_not_imported' |
    'no_graph_for_this_map'}. Every
    series the descriptor names is asked, the latest first; 'found' names the series whose
    manifest holds the map, or, when none does and every part is imported, the last one asked
    (`install` then answers 'no_graph_for_this_map'). A part that is not imported counts only
    when no imported series holds the map.
    """
    descriptor = None if navigation is None else navigation_descriptor(assets)
    if descriptor is None:
        return {'status': 'no_pack'}
    root = Path(navigation)
    asked = missing = None
    for series in SERIES_ORDER:
        index = bucket(name, series)
        pins = {key: descriptor['files'].get(pack_member(index, key, series)) for key in ('archive', 'manifest')}
        if not (good_pin(pins['archive'], MAX_ARCHIVE) and good_pin(pins['manifest'], MAX_MANIFEST)):
            continue
        require(root.is_dir() and not root.is_symlink(), 'Navigation map objects are not a real directory')
        paths = {key: root / pins[key]['sha256'] for key in pins}
        here = {'version': descriptor['version'], 'bucket': index, **({'series': series} if series else {})}
        try:
            for key, path in paths.items():
                info = path.lstat()
                require(stat.S_ISREG(info.st_mode) and info.st_size == pins[key]['bytes'],
                        'Imported mission graph object differs')
        except FileNotFoundError:
            missing = missing or dict(here, status='part_not_imported')
            continue
        asked = dict(here, status='found', pins=pins, **paths)
        if name in read_manifest(paths['manifest'], pins['manifest'], index, series)['maps']:
            return asked
    if missing is not None:
        return missing
    if asked is not None:
        return asked
    if any(type(key) is str and key.startswith('runtime/mission-beacons-') for key in descriptor['files']):
        return {'status': 'no_graph_for_this_map', 'version': descriptor['version']}    # no bucket of its own
    return {'status': 'no_mission_graphs_in_pack', 'version': descriptor['version']}


def _resolve(runtime, name, context, *, create=False):
    """runtime/name with every folder and the file itself in the tree's own letter case.

    The names here are lower case (the host's map list); the tree keeps the game data's
    spelling ("maps/Missions/Office/Office_30/Office_30_Layout_02_01.txt"). Folders must be
    real directories of the tree; with `create`, missing ones are made (a graph's own) and
    the file itself may not be a link. A map file is a link to the imported game data, as
    every immutable input of a server tree is.
    """
    # atlas_world_assets is in every guest (local_character_server imports it); atlas_beacon_package
    # is not in CI's (probe 46564264423: "No module named 'atlas_beacon_package'").
    import atlas_world_assets as world
    runtime = Path(runtime); world.real_directory(runtime)
    folder, leaf = name.rsplit('/', 1)
    sentinel = folder + '/.mission-graph'
    parent = world.resolve_targets(runtime, [sentinel], context)[sentinel].parent
    current = runtime
    for part in parent.relative_to(runtime).parts:
        current /= part
        if not current.exists():
            require(create, 'The tree lacks a folder of ' + name)
            current.mkdir(mode=0o700)
        world.real_directory(current)
    with os.scandir(parent) as entries:
        matches = [entry.name for entry in entries if entry.name.casefold() == leaf.casefold()]
    require(len(matches) <= 1, 'The tree spells a file in two letter cases: ' + name)
    target = parent / (matches[0] if matches else leaf)
    require(not create or not target.is_symlink(), 'Linked mission graph target: ' + name)
    return target


def _hash(path, limit, context, *, follow=False):
    """bytes and SHA-256 of a bounded regular file; a link is followed only for a map file of the tree."""
    descriptor = os.open(path, os.O_RDONLY | (0 if follow else getattr(os, 'O_NOFOLLOW', 0)))
    try:
        info = os.fstat(descriptor)
        require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, 'Mission map file is not a bounded regular file')
        digest = hashlib.sha256(); total = 0
        while True:
            context.check()
            block = os.read(descriptor, 1024 * 1024)
            if not block:
                break
            total += len(block); digest.update(block)
    finally:
        os.close(descriptor)
    return {'bytes': total, 'sha256': digest.hexdigest()}


def _write(path, raw):
    """A new read-only file in place of whatever was there, never written in place."""
    fd, name = tempfile.mkstemp(prefix='.mission-graph-', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        temporary.chmod(0o400); os.utime(temporary, (EPOCH, EPOCH))
        os.replace(temporary, path)
    finally:
        if temporary.exists(): temporary.unlink()


def install(found, runtime, name, *, context):
    """Verify one map's graph (a `source` result with status 'found') and write it into the server tree.

    The map's own text files in the tree must be the files the graph was made from. The
    object library is the tree's own: its zone and mission leaves are installed from pinned
    archives by the list this manifest names (zone_index, mission_index).
    """
    started = time.monotonic(); runtime = Path(runtime); own = names(name)
    require(isinstance(found, dict) and found.get('status') == 'found', 'No mission graph source')
    series = found.get('series', '')
    manifest = read_manifest(found['manifest'], found['pins']['manifest'], found['bucket'], series)
    row = manifest['maps'].get(name)
    result = {'format': 1, 'policy': POLICY, 'map': name, 'bucket': found['bucket'], 'version': found.get('version'),
              **({'series': series} if series else {})}
    if row is None:
        return dict(result, verified=False, status='no_graph_for_this_map',
                    elapsed_seconds=round(time.monotonic() - started, 6))
    for key, expected in row['inputs'].items():
        context.check()
        path = _resolve(runtime, key, context)
        require(_hash(path, MAX_INPUT_BYTES, context, follow=True) == expected,
                'The tree\'s map file differs from the graph\'s: ' + key)
    targets = {key: _resolve(runtime, key, context, create=True) for key in row['files']}
    payloads = {}
    with zipfile.ZipFile(found['archive']) as packed:
        for key, expected in row['files'].items():
            context.check()
            info = packed.getinfo(key)
            require(not info.is_dir() and not info.flag_bits & 1 and info.file_size == expected['bytes'],
                    'Mission graph member differs: ' + key)
            raw = packed.read(key)
            require({'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()} == expected,
                    'Mission graph member hash differs: ' + key)
            payloads[key] = raw
    version, newest, crc = struct.unpack('<iII', payloads[own['date']])
    require(version == 9 and f'0x{crc:08x}' == row['native']['full_world_crc'], 'Mission graph date CRC differs')
    installed = 0
    for key, raw in payloads.items():
        target = targets[key]
        if target.exists():
            info = target.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size == len(raw) \
                    and _hash(target, MAX_GRAPH, context) == row['files'][key]:
                continue
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'Mission graph target is not a private file')
            target.chmod(0o600); target.unlink()
        _write(target, raw); installed += 1
    return dict(result, verified=True, status='installed_verified_graph' if installed else 'reused_verified_graph',
                installed_files=installed, map_files_checked=len(row['inputs']),
                graph_bytes=row['files'][own['graph']]['bytes'], full_world_crc=row['native']['full_world_crc'],
                combat_beacons=row['native']['combat_beacons'], connected_beacons=row['native']['connected_beacons'],
                elapsed_seconds=round(time.monotonic() - started, 6))
