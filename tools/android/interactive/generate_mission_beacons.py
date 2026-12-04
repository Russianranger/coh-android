#!/usr/bin/env python3
"""Generate one batch of mission maps' genuine beacon graphs (host only, Windows).

Owner, 2026-11-30: "The mission maps are missing beacon data, please work on adding that
for all." (Thor 0.13.95: "Beacon file not loaded for map: MAPS/MISSIONS/UNIQUE/
I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT"; the mission's
enemies and the hero's pets could not walk to a target.)

The world is the zone generator's (generate_zone_beacons.py: King's Row's generator world
with the shared zone tree's collision leaves) plus the mission maps' own leaves
(mission_index.COLLISION_FILES), which is the tree a mission's server runs in on the
phone with "Start mission maps". The compiled generator is the zone generator; it takes
a maps/missions/... name from COH_ZONE_BEACON_MAP and, for such a map, needs one beacon
where a zone needs more than a thousand (patches/zone-beacons/0001).

One job builds the world once and then makes the maps of its batch one after another:
generation with the owned worker clients, then one fresh process that loads the map
again, compares its collision CRC with the graph's date file, reads the graph back and
finds routes. A map that fails is recorded with its reason and the job goes on. A job
that runs out of time records the maps it did not start. No host tool enters the APK.
No host elapsed time is an Android loading claim.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
import zipfile
import generate_zone_beacons as zone
import mission_maps
import mission_index
import zone_index

kings, shared, producer = zone.kings, zone.shared, zone.producer
ROOT = shared.ROOT
require, pin, canonical = shared.require, shared.pin, shared.canonical
ROLE = 'authentic_native_mission_beacon_graph_batch'
ARCHIVE = 'mission-beacons-batch.zip'
MANIFEST = 'mission-beacons-batch-manifest.json'
SOURCE_FILES = (*zone.SOURCE_FILES, 'tools/android/interactive/generate_mission_beacons.py',
                'tools/android/interactive/mission_maps.py', 'android/guest/mission_index.py')
SHARED_SCOPES = (('data/object_library', ('.geo', '.txt', '.rootnames')), ('data/tricks', ('.txt',)))
MAX_GRAPH = 512 * 1024 * 1024
MAX_FAILURE_EVIDENCE = 48           # failed maps whose native logs are kept
MAP_LINE = re.compile(rb'COH_ZONE_BEACON_MAP_V1 map=([a-z0-9_./-]+)\r?\n')
REASON = re.compile(rb'(Host zone [^\r\n]{0,300}|Fatal[^\r\n]{0,300}|Assertion[^\r\n]{0,300})')


def names(map_name):
    require(mission_maps.MAP_NAME.fullmatch(map_name) is not None and '..' not in map_name
            and len(map_name) <= mission_maps.MAX_NAME, 'Not a mission map name')
    graph = 'data/server/' + map_name + '.v8.bcn'
    return {'map': map_name, 'graph': graph, 'date': graph + '.date'}


def overlay_mission_leaves(archive_path, manifest_path, runtime):
    """The mission maps' own collision leaves, as the phone's zone tree holds them with COH_MISSION_MAPS=1."""
    value = json.loads(Path(manifest_path).read_bytes())
    require(pin(archive_path) == {k: value['archive'][k] for k in ('bytes', 'sha256')}, 'Zone archive pin differs')
    leaves = mission_index.COLLISION_FILES
    require(hashlib.sha256(canonical(list(leaves))).hexdigest() == mission_index.COLLISION_FILES_SHA256
            and len(set(leaves)) == len(leaves) <= 1024, 'Mission collision set differs')
    selected = {}
    for name in leaves:
        record = value['files'].get(name)
        require(isinstance(record, dict) and name.startswith('data/object_library/') and name.endswith('.geo'),
                'Mission leaf outside the pinned zone archive: ' + name)
        selected[name] = {k: record[k] for k in ('bytes', 'sha256')}
    targets = shared.resolve_world_targets(runtime, selected)
    installed = 0
    with zipfile.ZipFile(archive_path) as archive:
        for name, record in selected.items():
            shared.safe(name); target = targets[name]
            if target.exists():
                require(pin(target) == record, 'Existing world geometry conflicts with the mission leaf: ' + name)
                continue
            with archive.open(name) as source: shared.copy_pinned(source, target, record)
            os.utime(target, (1767225600, 1767225600)); installed += 1
    return {'files_sha256': mission_index.COLLISION_FILES_SHA256, 'files': len(selected), 'installed': installed}


def shared_inputs(runtime):
    """Pins of every object library and tricks input (the collision world all mission maps share)."""
    targets = shared.resolve_world_targets(runtime, [scope + '/.mission-inventory' for scope, _ in SHARED_SCOPES])
    records = {}; seen = set(); count = 0
    for scope, suffixes in SHARED_SCOPES:
        root = targets[scope + '/.mission-inventory'].parent
        require(root.is_dir() and not root.is_symlink(), 'Missing collision root: ' + scope)
        for path in root.rglob('*'):
            count += 1
            name = path.relative_to(runtime).as_posix()
            require(count <= 200000 and not path.is_symlink() and name.casefold() not in seen, 'Unsafe/ambiguous collision tree')
            seen.add(name.casefold())
            if path.is_dir(): continue
            require(path.is_file(), 'Special collision input')
            if path.suffix.casefold() in suffixes: records[shared.canonical_input_name(name)] = pin(path)
    require(100 < len(records) <= 16384, 'Incomplete shared collision input inventory')
    return dict(sorted(records.items()))


def map_inputs(runtime, map_name, files):
    """Pins of the map's own file and the files it imports, read from the generator world.

    Each must equal the repository's data file of the same name (the list of maps and their
    imports comes from the repository tree).
    """
    inputs = {}
    for name in mission_maps.closure(map_name, files):
        source = mission_maps.DATA / name
        target = runtime / 'data' / name            # Windows: found in any letter case
        require(target.is_file(), 'The generator world lacks a map file: ' + name)
        record = pin(target)
        require(record == pin(source), 'The generator world\'s map file differs from the repository data: ' + name)
        inputs['data/' + name] = record
    require('data/' + map_name in inputs, 'Mission map file absent')
    return inputs


def native_evidence(log, date, zone_names):
    """The zone witness with a mission map's bounds: one beacon; connections and routes counted."""
    require(MAP_LINE.findall(log) == [zone_names['map'].encode()], 'Native graph proof names another map')
    require(log.count(b'COH_ZONE_COLLISION_LOAD_V1 missing_groups=0 missing_root_models=0') == 1,
            'Fresh collision load failed or lacks missing-input refusal witness')
    require(b'Host zone collision missing' not in log, 'Native world collision input missing')
    placeholders = sorted({value.decode('ascii') for value in zone.NONCOLLISION_LINE.findall(log)})
    require(len(placeholders) <= 64 and all(re.fullmatch(r'[A-Za-z0-9_./-]{1,200}', name)
            and name.casefold().startswith(zone.NONCOLLISION_PREFIXES) for name in placeholders),
            'Only encounter spawn groups may load as empty placeholders')
    text = log.replace(b'COH_ZONE_BEACON_', b'COH_ATLAS_BEACON_')
    matches = shared.NATIVE.findall(text); fresh = shared.FRESH_NATIVE.findall(text)
    require(len(matches) == 1, 'One native graph/CRC/path witness required')
    crc, *values = matches[0]
    require(len(fresh) == 1 and fresh[0] == crc
            and shared.FRESH_NATIVE.search(text).start() < shared.NATIVE.search(text).start(),
            'One matching fresh ordinary-world CRC capture required before graph readback')
    combat, connected, ground, raised, blocks, paths = map(int, values)
    require(1 <= combat <= 1000000 and 0 <= connected <= combat and ground >= 0 and raised >= 0
            and blocks > 0 and 0 <= paths <= 32, 'Native graph/path witness outside bounds')
    require(len(date) == 12, 'Native v9 date sidecar must have exactly 12 bytes')
    version, newest, date_crc = struct.unpack('<iII', date)
    require(version == 9 and date_crc == int(crc, 16), 'Native loaded-world CRC and date sidecar differ')
    result = {'full_world_crc': f'0x{date_crc:08x}', 'combat_beacons': combat, 'connected_beacons': connected,
              'ground_connections': ground, 'raised_connections': raised, 'grid_blocks': blocks,
              'native_pathfinder_successes': paths, 'date_version': version, 'date_latest_data_time': newest,
              'fresh_ordinary_world_crc_verified': True, 'native_full_graph_readback_verified': True,
              'missing_groups': 0, 'missing_root_models': 0, 'native_collision_load_verified': True}
    if placeholders:
        result['noncollision_missing_groups'] = placeholders
    return result


def fresh_proof(runtime, generator, evidence, timeout, zone_names):
    """One fresh process: load the map, compare its CRC with the date file, read the graph back, find routes."""
    command = [str(generator), '-nogui', '-nopigs', '-noencrypt', '-beaconallownovodex',
               '-beacondatatoolsrootpath', str(runtime), '-beaconserver', '127.0.0.1', '-beaconnonetstart']
    path = evidence / 'proof.log'
    with path.open('wb') as log:
        process = subprocess.Popen(command, cwd=runtime, env=zone.role_environment(zone_names, True),
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + max(60, min(timeout, 900))
            while process.poll() is None:
                require(time.monotonic() < deadline and path.stat().st_size <= shared.MAX_LOG, 'Fresh native proof bound')
                time.sleep(.25)
            require(process.returncode == 0, 'Fresh native proof failed')
        finally: kings.stop_roles({'proof': process})
    return native_evidence(path.read_bytes(), (runtime / zone_names['date']).read_bytes(), zone_names)


def failure_reason(evidence, failure):
    """The failure and the native line that names it, if a log has one (bounded, ASCII)."""
    text = str(failure)[:200]
    for role in ('server', 'proof', 'master', 'sentry'):
        path = evidence / (role + '.log')
        if not path.is_file():
            continue
        with path.open('rb') as stream:
            stream.seek(max(0, path.stat().st_size - 65536)); tail = stream.read()
        found = REASON.findall(tail)
        if found:
            return text, role, found[-1].decode('ascii', errors='backslashreplace')[:300]
    return text, None, None


def one_map(runtime, generator, evidence, map_name, files, workers, timeout):
    zone_names = names(map_name)
    inputs = map_inputs(runtime, map_name, files)
    for name in (zone_names['graph'], zone_names['date']):
        (runtime / name).unlink(missing_ok=True)
    started = time.monotonic()
    zone.run_generation(runtime, generator, evidence, timeout, zone_names, workers)
    generated = round(time.monotonic() - started, 3)
    require(all((runtime / n).is_file() for n in (zone_names['graph'], zone_names['date'])), 'Native graph/date absent')
    require(18 < (runtime / zone_names['graph']).stat().st_size <= MAX_GRAPH, 'Native graph size outside its bound')
    witness = native_evidence((evidence / 'server.log').read_bytes(), (runtime / zone_names['date']).read_bytes(), zone_names)
    proof_started = time.monotonic()
    proof = fresh_proof(runtime, generator, evidence, timeout, zone_names)
    require(proof == witness, 'Fresh process graph/CRC/route witness differs from the generation\'s')
    require(map_inputs(runtime, map_name, files) == inputs, 'Map files changed during generation')
    return {'status': 'passed', 'files': {n: pin(runtime / n) for n in (zone_names['graph'], zone_names['date'])},
            'inputs': inputs, 'native': witness, 'generation_seconds': generated,
            'proof_seconds': round(time.monotonic() - proof_started, 3),
            'worker_work': zone.worker_summary(evidence, workers)}


def validate_batch(directory, repository_commit=None):
    """A batch artifact as the pack builder accepts it: the manifest's maps and the archive agree."""
    directory = Path(directory)
    value = json.loads((directory / MANIFEST).read_bytes())
    require(value.get('format') == 1 and value.get('role') == ROLE and value.get('select') in mission_maps.SELECTIONS
            and type(value.get('batch')) is int and type(value.get('batches')) is int
            and 0 <= value['batch'] < value['batches'] <= mission_maps.MAX_BATCHES
            and re.fullmatch('[0-9a-f]{40}', str(value.get('repository_commit')))
            and (repository_commit is None or value['repository_commit'] == repository_commit)
            and value.get('build_input') == producer.expected()
            and value.get('collision', {}).get('zone_files_sha256') == zone_index.COLLISION_FILES_SHA256
            and value['collision'].get('mission_files_sha256') == mission_index.COLLISION_FILES_SHA256
            and re.fullmatch('[0-9a-f]{64}', str(value.get('shared_input_files_sha256')))
            and value.get('cleanup_complete') is True, 'Mission batch identity differs')
    planned, passed, failed, skipped = value.get('planned'), value.get('maps'), value.get('failed'), value.get('not_attempted')
    require(type(planned) is list and planned == sorted(set(planned)) and type(passed) is dict and type(failed) is dict
            and type(skipped) is list and sorted([*passed, *failed, *skipped]) == planned, 'Mission batch map lists differ')
    members = {}
    for map_name, row in passed.items():
        zone_names = names(map_name); native = row.get('native', {})
        require(row.get('status') == 'passed' and set(row.get('files', {})) == {zone_names['graph'], zone_names['date']}
                and row['files'][zone_names['date']].get('bytes') == 12
                and 18 < row['files'][zone_names['graph']].get('bytes', 0) <= MAX_GRAPH
                and 'data/' + map_name in row.get('inputs', {}) and len(row['inputs']) <= mission_maps.MAX_CLOSURE
                and native.get('native_full_graph_readback_verified') is True
                and native.get('fresh_ordinary_world_crc_verified') is True
                and native.get('native_collision_load_verified') is True
                and native.get('missing_groups') == 0 and native.get('missing_root_models') == 0
                and 1 <= native.get('combat_beacons', 0) <= 1000000 and native.get('date_version') == 9
                and re.fullmatch('0x[0-9a-f]{8}', str(native.get('full_world_crc'))), 'Mission graph record differs: ' + map_name)
        for record in (*row['files'].values(), *row['inputs'].values()):
            require(isinstance(record, dict) and set(record) == {'bytes', 'sha256'} and type(record['bytes']) is int
                    and record['bytes'] > 0 and re.fullmatch('[0-9a-f]{64}', str(record['sha256'])), 'Invalid mission graph pin')
        members.update(row['files'])
    with zipfile.ZipFile(directory / ARCHIVE) as archive:
        infos = archive.infolist()
        require(sorted(i.filename for i in infos) == sorted(members) and len(infos) == len(members)
                and all(not i.is_dir() and not i.flag_bits & 1 for i in infos), 'Mission batch archive closure differs')
        for name, expected in members.items():
            digest = hashlib.sha256(); size = 0
            with archive.open(name) as stream:
                while block := stream.read(1024 * 1024):
                    size += len(block); digest.update(block)
            require({'bytes': size, 'sha256': digest.hexdigest()} == expected, 'Mission graph payload differs: ' + name)
            if name.endswith('.date'):
                crc = struct.unpack('<iII', archive.read(name))[2]
                require(f'0x{crc:08x}' == passed[name[len('data/server/'):-len('.v8.bcn.date')]]['native']['full_world_crc'],
                        'Mission graph date CRC differs: ' + name)
    return value


def generate(args):
    require(os.name == 'nt', 'Genuine native generation requires Windows')
    require(re.fullmatch('[0-9a-f]{40}', args.repository_commit) and 600 <= args.budget_seconds <= 20400
            and 120 <= args.map_timeout_seconds <= 14400, 'Bounded exact source invocation required')
    job_started = time.monotonic()
    plan = mission_maps.plan(args.select, args.batches)
    require(0 <= args.batch < len(plan['groups']), 'Batch outside the plan')
    planned = plan['groups'][args.batch]; zone.worker_roles(args.workers)
    files = mission_maps.inventory()
    for name in ('donor_apk', 'asset_archive', 'zones_archive', 'zones_manifest', 'generator', 'build_input', 'work', 'output'):
        setattr(args, name, Path(getattr(args, name)).resolve())
    require(not args.work.exists() and not args.output.exists(), 'Fresh native owned directories required')
    args.work.mkdir(parents=True); args.output.mkdir(parents=True); evidence = args.output / 'evidence'; evidence.mkdir()
    build = json.loads(args.build_input.read_bytes()); require(build == producer.expected(), 'Host generator source receipt differs')
    # The zone generator's world (generate_zone_beacons.generate), then the mission leaves.
    assets = args.work / 'donor'; kings.extract_donor(args.donor_apk, assets)
    data = shared.import_data(assets, args.asset_archive, args.work, evidence).resolve(strict=True)
    runtime = args.work / 'r'; data.parent.rename(runtime)
    shared.extract_tar(assets / 'runtime/game-package.tar.gz', runtime, 'game-package.json')
    shared.extract_tar(assets / 'runtime/dbserver-schema.tar.gz', runtime, 'schema-manifest.json')
    shared.overlay_zip(assets / 'runtime/atlas-world-supplement.zip', assets / 'runtime/atlas-world-supplement-manifest.json', runtime)
    visual = json.loads((assets / 'runtime/client-visual-manifest.json').read_bytes())
    selected = {n: r for n, r in visual['files'].items() if n.startswith('data/object_library/') and n.endswith('.geo')}
    require(len(selected) == 406, 'Retained Atlas object geometry identity changed')
    targets = shared.resolve_world_targets(runtime, selected)
    with zipfile.ZipFile(assets / 'runtime/client-visual-assets.zip') as archive:
        for name, row in selected.items():
            target = targets[name]
            if target.exists(): require(pin(target) == {k: row[k] for k in ('bytes', 'sha256')}, 'Retained original overlap differs'); continue
            with archive.open(name) as source: shared.copy_pinned(source, target, row)
    collision = zone.overlay_collision(args.zones_archive, args.zones_manifest, runtime)
    leaves = overlay_mission_leaves(args.zones_archive, args.zones_manifest, runtime)
    for path in (runtime / 'data').rglob('*'):
        if path.is_file(): os.utime(path, (1767225600, 1767225600))
    world = shared_inputs(runtime); world_sha256 = hashlib.sha256(canonical(world)).hexdigest()
    generator = runtime / 'ZoneBeaconGenerator.exe'; shutil.copyfile(args.generator, generator)
    (runtime / 'tools').mkdir(exist_ok=True)
    setup_seconds = round(time.monotonic() - job_started, 3)
    print('COH_MISSION_BEACON_BATCH_V1 ' + json.dumps({'select': args.select, 'batch': args.batch, 'batches': len(plan['groups']),
          'maps': len(planned), 'setup_seconds': setup_seconds, 'shared_inputs': len(world)}), flush=True)
    passed, failed, skipped = {}, {}, []; kept = 0
    deadline = job_started + args.budget_seconds
    archive_path = args.output / ARCHIVE; problem = None
    try:
        with zipfile.ZipFile(archive_path, 'x', zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            for index, map_name in enumerate(planned):
                remaining = deadline - time.monotonic() - 240
                if remaining < 300:
                    skipped.append(map_name); continue
                folder = evidence / ('%04d' % index)
                started = time.monotonic(); row = None
                for attempt in (1, 2):
                    if folder.exists(): shutil.rmtree(folder)
                    folder.mkdir()
                    try:
                        row = one_map(runtime, generator, folder, map_name, files, args.workers,
                                      int(min(args.map_timeout_seconds, remaining)))
                        break
                    except (ValueError, OSError, subprocess.SubprocessError, struct.error) as failure:
                        text, role, line = failure_reason(folder, failure)
                        # A role that could not start (a port of the previous map still closing): once more.
                        if attempt == 1 and text.startswith('Native role failed') and time.monotonic() - started < 120:
                            time.sleep(10); continue
                        failed[map_name] = {'reason': text, 'role': role, 'native_line': line,
                                            'seconds': round(time.monotonic() - started, 3), 'attempts': attempt}
                        break
                zone_names = names(map_name)
                if row is not None:
                    for name in (zone_names['graph'], zone_names['date']):
                        archive.write(runtime / name, name)
                    passed[map_name] = row
                    shutil.rmtree(folder)
                    summary = {'map': map_name, 'status': 'passed', 'beacons': row['native']['combat_beacons'],
                               'connected': row['native']['connected_beacons'], 'routes': row['native']['native_pathfinder_successes'],
                               'graph_bytes': row['files'][zone_names['graph']]['bytes'],
                               'generation_seconds': row['generation_seconds'], 'proof_seconds': row['proof_seconds']}
                else:
                    kept += 1
                    if kept > MAX_FAILURE_EVIDENCE: shutil.rmtree(folder, ignore_errors=True)
                    summary = dict(failed[map_name], map=map_name, status='failed')
                for name in (zone_names['graph'], zone_names['date']):
                    (runtime / name).unlink(missing_ok=True)
                print('COH_MISSION_BEACON_MAP_V1 ' + json.dumps(dict(summary, index=index, of=len(planned),
                      elapsed=round(time.monotonic() - job_started))), flush=True)
    except BaseException as failure:      # keep what passed; the job still fails below
        problem = failure
        skipped = [name for name in planned if name not in passed and name not in failed]
    world_unchanged = problem is None and shared_inputs(runtime) == world
    manifest = {'format': 1, 'role': ROLE, 'select': args.select, 'batch': args.batch, 'batches': len(plan['groups']),
                'maps_sha256': plan['maps_sha256'], 'repository_commit': args.repository_commit, 'build_input': build,
                'source_commit': build['source_commit'], 'data_commit': visual['data_commit'], 'generator': pin(generator),
                'collision': {'zone_files_sha256': collision['files_sha256'], 'mission_files_sha256': leaves['files_sha256'],
                              'archive': collision['archive'], 'manifest': collision['manifest']},
                'shared_input_files': len(world), 'shared_input_files_sha256': world_sha256,
                'shared_inputs_unchanged_after_generation': world_unchanged,
                'owned_workers': args.workers, 'planned': sorted(planned), 'maps': dict(sorted(passed.items())),
                'failed': dict(sorted(failed.items())), 'not_attempted': sorted(skipped),
                'cleanup_complete': True, 'native_worker_spawning_allowed': False, 'setup_seconds': setup_seconds,
                'source_files': {n: pin(ROOT / n) for n in SOURCE_FILES},
                'elapsed_seconds': round(time.monotonic() - job_started, 3)}
    (args.output / MANIFEST).write_bytes(canonical(manifest))
    (args.output / 'shared-inputs.json').write_bytes(canonical(world))
    if problem is not None:
        raise problem
    require(world_unchanged, 'The shared collision inputs changed during the batch')
    validate_batch(args.output, args.repository_commit)
    print(json.dumps({'status': 'finished', 'select': args.select, 'batch': args.batch, 'planned': len(planned),
                      'passed': len(passed), 'failed': len(failed), 'not_attempted': len(skipped),
                      'archive': pin(archive_path), 'elapsed_seconds': manifest['elapsed_seconds']}))


def summary(directory):
    """One line about a batch for the job's notices (any state the manifest was written in)."""
    value = json.loads((Path(directory) / MANIFEST).read_bytes()); maps = value['maps']
    seconds = sorted(row['generation_seconds'] for row in maps.values()) or [0]
    return {'select': value['select'], 'batch': value['batch'], 'planned': len(value['planned']), 'passed': len(maps),
            'failed': len(value['failed']), 'not_attempted': len(value['not_attempted']),
            'beacons': sum(row['native']['combat_beacons'] for row in maps.values()),
            'graph_bytes': sum(sum(pinned['bytes'] for pinned in row['files'].values()) for row in maps.values()),
            'generation_seconds_sum': round(sum(seconds)), 'generation_seconds_median': seconds[len(seconds) // 2],
            'generation_seconds_max': seconds[-1], 'setup_seconds': value['setup_seconds'],
            'elapsed_seconds': value['elapsed_seconds'],
            'failed_sample': {name: str(row.get('native_line') or row.get('reason'))[:120]
                              for name, row in list(value['failed'].items())[:6]}}


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--summary':
        if (Path(sys.argv[2]) / MANIFEST).is_file():
            value = summary(sys.argv[2])
            print('::notice title=ArmPort mission beacon batch %d::%s' % (value['batch'], json.dumps(value)))
        sys.exit(0)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('donor-apk', 'asset-archive', 'zones-archive', 'zones-manifest', 'generator', 'build-input', 'work', 'output'):
        parser.add_argument('--' + name, required=True, type=Path)
    parser.add_argument('--select', required=True, choices=mission_maps.SELECTIONS)
    parser.add_argument('--batches', required=True, type=int)
    parser.add_argument('--batch', required=True, type=int)
    parser.add_argument('--repository-commit', required=True)
    parser.add_argument('--map-timeout-seconds', type=int, default=5400)
    parser.add_argument('--budget-seconds', type=int, default=18600,
                        help='From this script\'s start: maps that cannot start before it are recorded as not attempted')
    parser.add_argument('--workers', type=int, default=zone.DEFAULT_WORKERS)
    generate(parser.parse_args())
