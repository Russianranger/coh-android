#!/usr/bin/env python3
"""Build the importable navigation map pack from passed armport-zone-beacons map jobs.

Owner, 2026-11-09: a navigation map (native beacon graph) for every zone, reaching
the phone as a separate pack to import, like the asset pack. The pack uses the
asset pack's volume format (package_external_assets.py; AssetPackArchive on the
phone): every volume carries the same descriptor, which the APK also carries, so an
imported ZIP cannot choose its own trusted hashes. Each map's archive, manifest,
lock and generation report must come from a successful map job of one
armport-zone-beacons run and pass the guest's own validator (zone_beacon_package
via generate_zone_beacons.manifest_validator) before it enters the pack.

Layout of --runs: one folder per run id holding run.json and jobs.json (GitHub's
run and jobs API answers) and the run's coh-zone-beacons-<map> artifact folders.
A later run listed in --order replaces an earlier run's graph for the same map.

Owner, 2026-11-30: "The mission maps are missing beacon data, please work on adding that
for all." Mission graphs come from the same workflow's `missions` jobs (--mission-runs,
--mission-order: the run folders hold coh-mission-beacons-<select>-<batch> artifact
folders). They enter the pack as archives ("buckets", android/guest/
mission_beacon_package.py), each with a manifest that pins every map's graph, date file
and map files. --base takes the graphs of a published pack (its descriptor, build
report and volumes) as they are, so every file of that pack stays byte for byte: a phone
that imported the earlier pack already holds those objects and imports only the new
parts. Mission maps added to a base that already holds mission graphs become a new
series of buckets (owner, 2026-12-01: "Start the large maps now": series b of pack 1.2.0).
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import zipfile
import generate_zone_beacons as zone_graphs
import generate_mission_beacons as mission_batches
import mission_beacon_package as mission_graphs
import package_external_assets as assets

FORMAT = 1
PACK_ID = 'coh-navigation-maps'
MANIFEST = 'asset-pack-manifest.json'  # the volume member name AssetPackArchive expects
DESCRIPTOR = 'navigation-maps-manifest.json'  # the APK's copy (assets/runtime) and the release asset
WORKFLOW = '.github/workflows/armport-zone-beacons.yml'
MAX_VOLUME_BYTES = assets.MAX_VOLUME_BYTES
# Room for the descriptor and ZIP headers below GitHub's and AssetPackArchive's 2 GiB bound.
VOLUME_BUDGET = MAX_VOLUME_BYTES - 64 * 1024 * 1024
MAX_FILES = 256
require, encoded, file_pin = assets.require, assets.encoded, assets.file_pin


def volume_filename(version, volume):
    suffix = '' if volume == 'maps' else '-Part-' + volume.rsplit('-', 1)[1]
    return 'COH-Navigation-Maps-' + version + suffix + '.zip'


def validate_descriptor(value):
    require(type(value) is dict and value.get('format') == FORMAT and type(value.get('format')) is int
            and value.get('id') == PACK_ID and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', str(value.get('version', ''))),
            'Unsupported navigation map descriptor')
    files, volumes = value.get('files'), value.get('volumes')
    require(type(files) is dict and 0 < len(files) <= MAX_FILES and type(volumes) is dict and 0 < len(volumes) <= 16,
            'Bounded navigation map inventory required')
    graph = zone_graphs.manifest_validator()
    allowed = {'runtime/' + graph.names(m)[key] for m in graph.WORLDS for key in ('archive', 'manifest')}
    for series, count in mission_graphs.SERIES.items():
        allowed |= {mission_graphs.pack_member(index, key, series) for index in range(count) for key in ('archive', 'manifest')}
        for index in range(count):
            present = {mission_graphs.pack_member(index, key, series) in files for key in ('archive', 'manifest')}
            require(len(present) == 1, 'A mission bucket needs its archive and manifest together: %s%d' % (series, index))
    for name, expected in files.items():
        require(name in allowed and type(expected) is dict and set(expected) == {'bytes', 'sha256'}
                and type(expected['bytes']) is int and 0 < expected['bytes'] < MAX_VOLUME_BYTES
                and re.fullmatch('[0-9a-f]{64}', str(expected['sha256'])), 'Invalid navigation map pin: ' + str(name))
    for map_id in graph.WORLDS:
        present = {'runtime/' + graph.names(map_id)[key] in files for key in ('archive', 'manifest')}
        require(len(present) == 1, 'A map needs its archive and manifest together: ' + str(map_id))
    membership = []
    for volume, names in volumes.items():
        require(re.fullmatch(r'maps(-[1-9][0-9]?)?', volume) and type(names) is list and names == sorted(set(names))
                and names and set(names) <= set(files), 'Invalid navigation map volume')
        require(sum(files[name]['bytes'] for name in names) <= VOLUME_BUDGET, 'Navigation map volume exceeds its bound')
        membership += names
    require(len(membership) == len(set(membership)) and set(membership) == set(files),
            'Volumes must partition every navigation map file exactly once')
    require(len(encoded(value)) <= 262144, 'Navigation map descriptor exceeds the Android bound')
    return value


def checked_map(folder, map_id, run):
    """One map's package from a passed map job, checked as the guest and the APK check it."""
    graph = zone_graphs.manifest_validator(); names = graph.names(map_id)
    report_name = 'zone-beacons-%d-generation-report.json' % map_id
    present = sorted(p.name for p in folder.iterdir())
    require(present == sorted([names['archive'], names['manifest'], names['lock'], report_name]),
            'Incomplete or extra zone graph artifact for map %d' % map_id)
    for path in folder.iterdir():
        require(path.is_file() and not path.is_symlink(), 'Zone graph artifact members must be regular files')
    value, lock = graph.read_manifest(folder / names['manifest'], folder / names['lock'], map_id)
    report = json.loads((folder / report_name).read_bytes())
    archive, manifest = file_pin(folder / names['archive']), file_pin(folder / names['manifest'])
    require(report.get('status') == 'passed' and report.get('map_id') == map_id and report.get('map') == names['map']
            and report.get('repository_commit') == run['head_sha'] and report.get('cleanup_complete') is True
            and report.get('owned_roles') == 0 and report.get('native_worker_spawning_allowed') is False
            and report.get('archive') == lock['archive'] == archive and report.get('manifest') == lock['manifest'] == manifest
            and report.get('native') == value['native'], 'Zone graph %d does not match its own generation job' % map_id)
    with zipfile.ZipFile(folder / names['archive']) as packed:
        infos = packed.infolist()
        require(sorted(i.filename for i in infos) == sorted((names['graph'], names['date'], names['manifest']))
                and all(not i.is_dir() and not i.flag_bits & 1 and stat.S_IFMT(i.external_attr >> 16) in (0, stat.S_IFREG)
                        for i in infos)
                and packed.read(names['manifest']) == (folder / names['manifest']).read_bytes(),
                'Zone graph %d archive closure differs' % map_id)
        for name, expected in value['files'].items():
            digest = hashlib.sha256(); size = 0
            with packed.open(name) as stream:
                while block := stream.read(1024 * 1024):
                    size += len(block); digest.update(block)
            require({'bytes': size, 'sha256': digest.hexdigest()} == expected, 'Zone graph %d payload differs' % map_id)
    native = value['native']
    return {'map_id': map_id, 'map': names['map'], 'archive': archive, 'manifest': manifest,
            'graph_bytes': value['files'][names['graph']]['bytes'], 'full_world_crc': native['full_world_crc'],
            'combat_beacons': native['combat_beacons'], 'connected_beacons': native['connected_beacons'],
            'owned_workers': report.get('owned_workers', 1), 'generation_seconds': report.get('generation_seconds'),
            'paths': {'archive': folder / names['archive'], 'manifest': folder / names['manifest']}}


def collect(runs_root, order):
    """Every map that passed in the listed runs; a later run replaces an earlier one's map."""
    graph = zone_graphs.manifest_validator(); chosen = {}
    for run_id in order:
        folder = Path(runs_root) / str(run_id)
        run = json.loads((folder / 'run.json').read_bytes()); jobs = json.loads((folder / 'jobs.json').read_bytes())
        require(run.get('id') == run_id and run.get('path') == WORKFLOW and run.get('status') == 'completed'
                and re.fullmatch('[0-9a-f]{40}', str(run.get('head_sha', ''))), 'Run %s is not a completed zone graph run' % run_id)
        passed = {}
        for job in jobs.get('jobs', []):
            match = re.fullmatch(r'beacons \(([0-9]+)\)', str(job.get('name', '')))
            if match and job.get('conclusion') == 'success':
                passed[int(match.group(1))] = job.get('id')
        for map_id in sorted(passed):
            require(map_id in graph.WORLDS, 'Run %s generated an unknown map %d' % (run_id, map_id))
            artifact = folder / ('coh-zone-beacons-%d' % map_id)
            require(artifact.is_dir(), 'Passed map %d of run %s has no artifact' % (map_id, run_id))
            chosen[map_id] = dict(checked_map(artifact, map_id, run), run_id=run_id, job_id=passed[map_id],
                                  head_sha=run['head_sha'])
    require(chosen, 'No passed map to pack')
    return chosen


MISSION_FILE = re.compile(r'runtime/mission-beacons-(?:([a-z])-)?([0-9]{2})(?:\.zip|-manifest\.json)')


def is_mission_file(name):
    return name.startswith('runtime/mission-beacons-')


def mission_series(name):
    """The series of a mission bucket file ('' for pack 1.1.0's), or None for a zone file."""
    if not is_mission_file(name):
        return None
    match = MISSION_FILE.fullmatch(name)
    require(match is not None and (match.group(1) or '') in mission_graphs.SERIES, 'Unknown mission bucket file: ' + name)
    return match.group(1) or ''


def mission_buckets(missions):
    """{series: {bucket: row}} of a build report's mission_maps (pack 1.1.0's report has one unnamed series)."""
    if 'series' in missions:
        return {series: row['buckets'] for series, row in missions['series'].items()}
    return {'': missions['buckets']}


def plan_volumes(files):
    """The fewest volumes within the budget (largest first), named maps or maps-1, maps-2...

    Zone graphs and each series of mission graphs never share a volume, in that order: a phone
    that holds the objects of an earlier pack imports only the parts that are new.
    """
    bins = []
    for group in [None] + list(mission_graphs.SERIES):
        own = []
        for name in sorted((n for n in files if mission_series(n) == group), key=lambda n: (-files[n]['bytes'], n)):
            size = files[name]['bytes']; require(size <= VOLUME_BUDGET, 'A single navigation map file exceeds a volume')
            for members in own:
                if sum(files[m]['bytes'] for m in members) + size <= VOLUME_BUDGET:
                    members.append(name); break
            else:
                own.append([name])
        bins += own
    if len(bins) == 1:
        return {'maps': sorted(bins[0])}
    return {'maps-%d' % (i + 1): sorted(members) for i, members in enumerate(bins)}


def base_pack(directory, work):
    """A published pack's graphs: every member verified against its descriptor and extracted.

    `directory` holds that pack's navigation-maps-manifest.json, navigation-maps-build-report.json and
    volume ZIP(s), as its release carries them. Returns (files, inputs, report rows by map id, and
    its mission graphs: None, or {'series': the report's rows by series, 'maps': {map: series},
    'maps_without_graph': the report's reasons}). The mission archives are kept as they are:
    maps added now go into a new series.
    """
    directory, work = Path(directory), Path(work)
    raw = (directory / DESCRIPTOR).read_bytes()
    descriptor = validate_descriptor(json.loads(raw))
    require(raw == encoded(descriptor), 'The base pack descriptor is not canonical')
    report = json.loads((directory / 'navigation-maps-build-report.json').read_bytes())
    require(report.get('id') == PACK_ID and report.get('version') == descriptor['version']
            and report.get('descriptor') == file_pin_bytes(raw) and type(report.get('maps')) is dict,
            'The base pack report differs from its descriptor')
    graph = zone_graphs.manifest_validator()
    files, inputs = {}, {}
    mission_names = {}
    work.mkdir(parents=True, exist_ok=False)
    for volume in sorted(descriptor['volumes']):
        path = directory / volume_filename(descriptor['version'], volume)
        require(file_pin(path) == {k: report['volumes'][path.name][k] for k in ('bytes', 'sha256')},
                'The base pack volume differs from its build report: ' + path.name)
        verify_volume(path, descriptor, volume)
        with zipfile.ZipFile(path) as archive:
            for name in descriptor['volumes'][volume]:
                target = work / name.replace('/', '_')
                with archive.open('payloads/' + name) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output, 1024 * 1024)
                require(file_pin(target) == descriptor['files'][name], 'Base pack member differs: ' + name)
                files[name] = descriptor['files'][name]; inputs[name] = target
                series = mission_series(name)
                if series is not None and name.endswith('-manifest.json'):
                    index = int(MISSION_FILE.fullmatch(name).group(2))
                    for map_name in mission_graphs.check_manifest(json.loads(target.read_bytes()), index, series)['maps']:
                        require(map_name not in mission_names, 'The base pack holds a mission map twice: ' + map_name)
                        mission_names[map_name] = series
    rows = {}
    for key, row in report['maps'].items():
        map_id = int(key)
        require(map_id in graph.WORLDS and all(files.get('runtime/' + graph.names(map_id)[k]) == row[k]
                for k in ('archive', 'manifest')), 'The base pack report names another graph for map %d' % map_id)
        rows[map_id] = dict(row, from_pack=descriptor['version'])
    require(sum(1 for name in files if not is_mission_file(name)) == 2 * len(rows),
            'The base pack holds a zone file its report does not name')
    missions = None
    if mission_names:
        told = report.get('mission_maps')
        require(type(told) is dict, 'The base pack report does not name its mission graphs')
        series = told['series'] if 'series' in told else {'': {key: told[key] for key in (
            'map_count', 'world', 'buckets', 'graph_bytes', 'combat_beacons', 'batches', 'runs')}}
        for name, row in series.items():
            require(row['map_count'] == sum(1 for value in mission_names.values() if value == name)
                    and all(files.get(mission_graphs.pack_member(int(index), key, name)) == bucket[key]
                            for index, bucket in row['buckets'].items() for key in ('archive', 'manifest')),
                    'The base pack report names other mission archives')
            row.setdefault('from_pack', descriptor['version'])
        require(set(series) == set(mission_names.values())
                and sum(len(row['buckets']) for row in series.values()) * 2 == sum(1 for n in files if is_mission_file(n)),
                'The base pack holds a mission archive its report does not name')
        missions = {'series': series, 'maps': mission_names, 'maps_without_graph': dict(told.get('maps_without_graph', {}))}
    return files, inputs, rows, missions


def collect_missions(runs_root, order):
    """Every mission map that passed in the listed runs' batch jobs; a later run replaces an earlier map.

    All batches must come from one generator and one collision world. Returns the chosen maps
    (their record, run, batch and artifact folder), the world identity, and why each planned map
    without a graph has none.
    """
    chosen, world, reasons, batches = {}, None, {}, []
    for run_id in order:
        folder = Path(runs_root) / str(run_id)
        run = json.loads((folder / 'run.json').read_bytes()); jobs = json.loads((folder / 'jobs.json').read_bytes())
        require(run.get('id') == run_id and run.get('path') == WORKFLOW and run.get('status') == 'completed'
                and re.fullmatch('[0-9a-f]{40}', str(run.get('head_sha', ''))), 'Run %s is not a completed zone graph run' % run_id)
        passed = {}
        # The records of every attempt (the workflow asks with filter=all): a batch counts when any
        # record of its job passed; its artifact is then checked like every other.
        for job in jobs.get('jobs', []):
            match = re.fullmatch(r'missions \(([0-9]+)\)', str(job.get('name', '')))
            if match and job.get('status') == 'completed' and job.get('conclusion') == 'success':
                passed[int(match.group(1))] = job.get('id')
        artifacts = {}
        for artifact in sorted(folder.glob('coh-mission-beacons-*')):
            match = re.fullmatch(r'coh-mission-beacons-([a-z]+)-([0-9]+)', artifact.name)
            if match and artifact.is_dir() and int(match.group(2)) in passed:
                artifacts[int(match.group(2))] = artifact
        require(set(artifacts) == set(passed), 'A passed mission batch of run %s has no artifact' % run_id)
        for batch, artifact in sorted(artifacts.items()):
            value = mission_batches.validate_batch(artifact, run['head_sha'])
            require(value['batch'] == batch, 'Mission batch artifact of another batch')
            identity = {key: value[key] for key in ('source_commit', 'data_commit', 'shared_input_files_sha256')}
            identity['collision'] = {key: value['collision'][key] for key in ('zone_files_sha256', 'mission_files_sha256')}
            identity['generator'] = value['generator']
            require(world in (None, identity), 'Mission batches come from different generators or collision worlds')
            world = identity
            batches.append({'run_id': run_id, 'batch': batch, 'select': value['select'], 'job_id': passed[batch],
                            'planned': len(value['planned']), 'passed': len(value['maps']), 'failed': len(value['failed']),
                            'not_attempted': len(value['not_attempted']), 'elapsed_seconds': value.get('elapsed_seconds')})
            for name, row in value['maps'].items():
                chosen[name] = {'record': {key: row[key] for key in ('files', 'inputs', 'native')},
                                'run_id': run_id, 'batch': batch, 'folder': artifact,
                                'generation_seconds': row.get('generation_seconds')}
                reasons.pop(name, None)
            for name, row in value['failed'].items():
                if name not in chosen:
                    reasons[name] = {'reason': str(row.get('reason'))[:160], 'native_line': str(row.get('native_line'))[:200],
                                     'run_id': run_id}
            for name in value['not_attempted']:
                if name not in chosen:
                    reasons.setdefault(name, {'reason': 'not attempted (the job ran out of time)', 'run_id': run_id})
    require(chosen, 'No passed mission map to pack')
    return chosen, world, reasons, batches


def build_buckets(chosen, world, work, series=''):
    """One series' mission archives and their manifests, checked as the guest checks them."""
    work = Path(work); work.mkdir(parents=True, exist_ok=False)
    files, inputs, summary = {}, {}, {}
    sources = {}
    for index in range(mission_graphs.SERIES[series]):
        members = {name: row for name, row in sorted(chosen.items()) if mission_graphs.bucket(name, series) == index}
        if not members:
            continue
        names = mission_graphs.bucket_names(index, series)
        manifest = mission_graphs.check_manifest({'format': 1, 'role': mission_graphs.ROLE, 'bucket': index,
            'buckets': mission_graphs.SERIES[series], **({'series': series} if series else {}),
            'source_commit': world['source_commit'], 'data_commit': world['data_commit'],
            'collision': world['collision'], 'shared_input_files_sha256': world['shared_input_files_sha256'],
            'generator': world['generator'],
            'maps': {name: dict(row['record'], run_id=row['run_id'], batch=row['batch']) for name, row in members.items()}},
            index, series)
        raw = encoded(manifest)
        require(len(raw) <= mission_graphs.MAX_MANIFEST, 'Mission bucket manifest exceeds its bound')
        (work / names['manifest']).write_bytes(raw)
        with zipfile.ZipFile(work / names['archive'], 'x', zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=False) as archive:
            # allowZip64=False: an archive past the phone's 2 GiB bound fails here, not on the phone.
            for name, row in members.items():
                folder = row['folder']
                if folder not in sources:
                    sources[folder] = zipfile.ZipFile(folder / mission_batches.ARCHIVE)
                for member, expected in sorted(row['record']['files'].items()):
                    data = sources[folder].read(member)
                    require(file_pin_bytes(data) == expected, 'Mission graph changed after its batch was checked: ' + member)
                    info = zipfile.ZipInfo(member, (2026, 1, 1, 0, 0, 0)); info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o100444 << 16; info.create_system = 3
                    archive.writestr(info, data, compresslevel=6)
        for key in ('archive', 'manifest'):
            member = mission_graphs.pack_member(index, key, series)
            files[member] = file_pin(work / names[key]); inputs[member] = work / names[key]
        summary[str(index)] = {'maps': len(members), 'archive': files[mission_graphs.pack_member(index, 'archive', series)],
                               'manifest': files[mission_graphs.pack_member(index, 'manifest', series)],
                               'graph_bytes': sum(r['record']['files'][mission_graphs.names(n)['graph']]['bytes']
                                                  for n, r in members.items()),
                               'combat_beacons': sum(r['record']['native']['combat_beacons'] for r in members.values())}
    for source in sources.values():
        source.close()
    return files, inputs, summary


def write_volume(path, descriptor, volume, inputs):
    validate_descriptor(descriptor); raw = encoded(descriptor)
    require(not path.exists() and not path.is_symlink(), 'Fresh navigation map output required')
    try:
        with zipfile.ZipFile(path, 'x', allowZip64=False) as archive:
            archive.writestr(assets.zip_info(MANIFEST, len(raw)), raw)
            for name in descriptor['volumes'][volume]:
                expected = descriptor['files'][name]
                require(file_pin(inputs[name]) == expected, 'Navigation map changed after the descriptor: ' + name)
                with Path(inputs[name]).open('rb') as source, \
                        archive.open(assets.zip_info('payloads/' + name, expected['bytes']), 'w') as target:
                    shutil.copyfileobj(source, target, 1024 * 1024)
        require(path.stat().st_size < MAX_VOLUME_BYTES, 'Navigation map volume exceeded the transport bound')
        verify_volume(path, descriptor, volume)
    except Exception:
        path.unlink(missing_ok=True); raise
    return file_pin(path)


def verify_volume(path, descriptor, volume):
    """The same exact-inventory checks the asset pack volumes get (package_external_assets.verify_volume)."""
    raw = encoded(validate_descriptor(descriptor))
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist(); names = [entry.filename for entry in infos]
        require(names == [MANIFEST] + ['payloads/' + member for member in descriptor['volumes'][volume]]
                and archive.read(MANIFEST) == raw, 'Navigation map volume inventory differs')
        for entry in infos:
            require(entry.create_system == 3 and stat.S_IFMT(entry.external_attr >> 16) == stat.S_IFREG
                    and not entry.is_dir() and not entry.flag_bits & 1 and entry.compress_type == zipfile.ZIP_STORED,
                    'Only regular stored navigation map members allowed')
            expected = (file_pin_bytes(raw) if entry.filename == MANIFEST else descriptor['files'][entry.filename[9:]])
            digest = hashlib.sha256(); received = 0
            with archive.open(entry) as stream:
                while block := stream.read(1024 * 1024):
                    received += len(block); require(received <= expected['bytes'], 'Navigation map member too large')
                    digest.update(block)
            require({'bytes': received, 'sha256': digest.hexdigest()} == expected, 'Navigation map member differs')


def file_pin_bytes(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def build(runs_root, order, output, version, *, base=None, mission_runs=None, mission_order=(), work=None):
    require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version), 'Navigation map pack version required')
    require(order or base is not None, 'Zone graphs come from runs, a base pack, or both')
    output = Path(output)
    # Everything is collected and checked before the output folder exists.
    from_runs = collect(runs_root, order) if order else {}
    collected = collect_missions(mission_runs, mission_order) if mission_order else None
    output.mkdir(parents=True, exist_ok=False)
    work = Path(work) if work is not None else output / '.work'
    inputs, files, maps = {}, {}, {}
    graph = zone_graphs.manifest_validator()
    kept = None
    if base is not None:
        files, inputs, maps, kept = base_pack(base, work / 'base')
    for map_id, row in sorted(from_runs.items()):
        maps[map_id] = row
        for key in ('archive', 'manifest'):
            name = 'runtime/' + graph.names(map_id)[key]
            inputs[name] = row['paths'][key]; files[name] = row[key]
    missions = None
    if collected is not None or kept is not None:
        series = dict(kept['series']) if kept else {}
        reasons = dict(kept['maps_without_graph']) if kept else {}
        have = dict(kept['maps']) if kept else {}
        if collected is not None:
            chosen, world, new_reasons, batches = collected
            # A map the base pack holds keeps its graph there; the rest are a new series.
            chosen = {name: row for name, row in chosen.items() if name not in have}
            require(chosen, 'Every passed mission map is already in the base pack')
            free = [name for name in mission_graphs.SERIES if name not in series]
            require(free, 'No free mission graph series (mission_beacon_package.SERIES)')
            mission_files, mission_inputs, buckets = build_buckets(chosen, world, work / 'missions', free[0])
            files.update(mission_files); inputs.update(mission_inputs)
            series[free[0]] = {'map_count': len(chosen), 'world': world, 'buckets': buckets,
                               'graph_bytes': sum(row['graph_bytes'] for row in buckets.values()),
                               'combat_beacons': sum(row['combat_beacons'] for row in buckets.values()),
                               'batches': batches, 'runs': list(mission_order)}
            have.update({name: free[0] for name in chosen})
            reasons.update({name: row for name, row in new_reasons.items()})
        reasons = {name: row for name, row in reasons.items() if name not in have}
        missions = {'policy': mission_graphs.POLICY, 'map_count': len(have), 'series': dict(sorted(series.items())),
                    'graph_bytes': sum(row['graph_bytes'] for row in series.values()),
                    'combat_beacons': sum(row['combat_beacons'] for row in series.values()),
                    'runs': [run for _, row in sorted(series.items()) for run in row['runs']],
                    'maps_without_graph': dict(sorted(reasons.items())), 'maps_without_graph_count': len(reasons),
                    'supergroup_bases': 'none: a base is built from the database, not from a map file'}
    descriptor = validate_descriptor({'format': FORMAT, 'id': PACK_ID, 'version': version,
                                      'files': dict(sorted(files.items())), 'volumes': plan_volumes(files)})
    (output / DESCRIPTOR).write_bytes(encoded(descriptor))
    receipts = {}
    for volume in sorted(descriptor['volumes']):
        path = output / volume_filename(version, volume)
        receipts[path.name] = dict(write_volume(path, descriptor, volume, inputs), volume=volume)
        path.with_name(path.name + '.sha256').write_text(receipts[path.name]['sha256'] + '  ' + path.name + '\n')
    missing = sorted(set(graph.WORLDS) - set(maps))
    report = {'format': 1, 'id': PACK_ID, 'version': version, 'descriptor': file_pin(output / DESCRIPTOR),
              'volumes': receipts, 'maps': {str(m): {k: v for k, v in row.items() if k != 'paths'} for m, row in sorted(maps.items())},
              'map_count': len(maps), 'maps_without_graph': missing,
              'zones_without_shared_tree_graph_slot': ['Atlas Park (1) and King\'s Row (5) keep their own graphs'],
              'all_members_streamed_and_verified': True, 'device_validated': False}
    if missions is not None:
        report['mission_maps'] = missions
        report['mission_volumes'] = sorted(volume for volume, names in descriptor['volumes'].items()
                                           if any(is_mission_file(name) for name in names))
    (output / 'navigation-maps-build-report.json').write_bytes(encoded(report))
    if work.is_dir() and work.parent == output:
        shutil.rmtree(work)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runs', type=Path, help='Folder of run-id folders (run.json, jobs.json, artifacts)')
    parser.add_argument('--order', default='', help='Zone run ids, comma separated; a later run replaces an earlier map')
    parser.add_argument('--base', type=Path, help='A published pack (descriptor, build report, volumes) whose graphs to keep')
    parser.add_argument('--mission-runs', type=Path, help='Folder of run-id folders holding mission batch artifacts')
    parser.add_argument('--mission-order', default='', help='Mission run ids, comma separated; a later run replaces an earlier map')
    parser.add_argument('--version', required=True)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    def run_ids(text):
        values = [int(value) for value in text.split(',')] if text.strip() else []
        require(len(values) == len(set(values)) and all(value > 0 for value in values), 'Distinct run ids required')
        return values
    order, mission_order = run_ids(args.order), run_ids(args.mission_order)
    require(not order or args.runs is not None, '--order needs --runs')
    require(not mission_order or args.mission_runs is not None, '--mission-order needs --mission-runs')
    result = build(args.runs, order, args.output, args.version, base=args.base, mission_runs=args.mission_runs,
                   mission_order=mission_order)
    print(json.dumps({'status': 'built', 'version': result['version'], 'maps': result['map_count'],
                      'mission_maps': result.get('mission_maps', {}).get('map_count', 0),
                      'mission_maps_without_graph': result.get('mission_maps', {}).get('maps_without_graph_count', 0),
                      'maps_without_graph': result['maps_without_graph'],
                      'volumes': {name: {k: v for k, v in row.items()} for name, row in result['volumes'].items()},
                      'descriptor': result['descriptor']}, sort_keys=True))
