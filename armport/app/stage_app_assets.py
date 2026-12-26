#!/usr/bin/env python3
"""Add the ARM64 option to extracted app assets; never builds/signs an APK."""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import tempfile
import zipfile

import armport_client_package as package

ROOT = Path(__file__).resolve().parents[2]
# Current creation/reopen helpers need these dependencies even with the
# retained stock x86 client/server packages. Optional visual/zone payloads
# remain selected by the donor inventory; adding just their helper would
# falsely advertise an incomplete asset bundle.
# The device checks the client inventory against the same bound (client_startup_diagnostic.
# verify_assets). The first 0.13.85 APK build stopped here at 97 entries against the old 96
# (run 45700074655), after the whole runtime chain had passed.
CLIENT_INVENTORY_LIMIT = 128
GUEST_DEPENDENCIES = (
    'client_attempt_retry.py', 'character_session_budget.py',
    'character_server_data_cache.py', 'texture_header_index.py',
    'native_responsiveness_contract.py', 'client_gpu_profile.py',
    'server_cache_package.py', 'server_message_cache_format.py', 'server_fx_catalog.py',
    'native_character_events.py', 'native_training_save.py',
    'stationary_contact_evidence.py', 'task_gate_evidence.py',
    # LocalCharacterServer imports this to check archive/manifest presence.
    # The helper alone does not activate zones or audio; both payloads must exist.
    'zone_asset_package.py',
    # The server's immutable input-copy budgets import these constants even
    # when the retained donor has no optional client visual payload.
    'client_visual_assets.py',
    # Cache ancestry validation imports these before rejecting unsupported
    # producers and taking its existing original-loader fallback.
    'native_monorail_contract.py', 'native_map_startup_contract.py',
    # On-demand zone requests (inert unless COH_EXTERNAL_MAPS=1 and the
    # external-maps DbServer layer is installed); imported by the server.
    'external_map_supervisor.py',
    # The game's own zone travel policy (inert unless COH_STOCK_TRAVEL=1 and
    # the external-maps layer is installed); imported by character_zoning.
    'zone_travel.py',
    # Every static zone and the shared zone tree's collision leaves; imported
    # by character_zoning and character_session_budget.
    'zone_index.py',
    # 0.13.84: the mission maps' own collision leaves (installed only with
    # COH_MISSION_MAPS=1); imported by local_character_server.
    'mission_index.py',
    # Zone beacon graphs for the shared zone tree (0.13.65); installs nothing
    # unless the graph's archive, manifest and lock are all present.
    'zone_beacon_package.py',
    # 0.13.96: a mission map's navigation graph (navigation map pack); imported by
    # character_zoning when a mission's server starts.
    'mission_beacon_package.py',
    # 0.13.67: an unchanged install step is skipped by its launch receipt; imported
    # by character_creation_diagnostic.
    'launch_receipts.py',
    # 0.13.85: the Primalist's definition files (used only with COH_PRIMALIST=1 or once the
    # saved game knows the class); imported by local_login_server and local_character_server.
    'single_player_content.py',
)

# 0.13.85: armport/content/single-player packed for the guest (single_player_content.py).
SINGLE_PLAYER_CONTENT = ROOT / 'armport/content/single-player'
SINGLE_PLAYER_ARCHIVE = 'single-player-content.zip'


def single_player_content(root=SINGLE_PLAYER_CONTENT):
    """The content folder as one deterministic archive: its manifest and every listed file."""
    raw = (root / 'manifest.json').read_bytes()
    manifest = json.loads(raw)
    listed = manifest['files']
    package.require(manifest.get('format') == 1 and manifest.get('name') == 'single-player-content'
                    and isinstance(listed, dict) and 0 < len(listed) <= 256, 'Invalid single-player content manifest')
    package.require(hashlib.sha256(json.dumps(listed, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                    == manifest.get('files_sha256'), 'Single-player content identity differs')
    on_disk = {path.relative_to(root / 'data').as_posix() for path in (root / 'data').rglob('*') if path.is_file()}
    package.require(on_disk == set(listed), 'Single-player content folder differs from its manifest')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, data in [('manifest.json', raw)] + [('data/' + name, (root / 'data' / name).read_bytes())
                                                      for name in sorted(listed)]:
            if name != 'manifest.json':
                record = listed[name[5:]]
                package.require(len(data) == record['bytes'] and hashlib.sha256(data).hexdigest() == record['sha256'],
                                'Single-player content file differs from its manifest: ' + name)
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return {SINGLE_PLAYER_ARCHIVE: buffer.getvalue()}

# 14.0.19: the local market's price table (armport/server/local_market_prices.py). The file is
# kept in the repository; the DbServer reads it only with the "Auction house" option.
LOCAL_MARKET_TABLE = 'market-prices.txt'


def local_market_table():
    """The pinned table as one runtime payload (refused if the repository's file is another)."""
    import sys
    sys.path.insert(0, str(ROOT / 'armport/server'))
    import local_market_prices
    package.require(local_market_prices.TABLE_NAME == LOCAL_MARKET_TABLE, 'The price table changed its name')
    return {LOCAL_MARKET_TABLE: local_market_prices.committed_table()}

# The device's reopen runs the zoning flow (the Thor APK's runtime manifest sets
# character_zoning_enabled). The CI guest's retained 0.10.0 donor predates it,
# so a CI run of the game's own zone travel adds the flow's modules and sets the
# flag (interactive_host, COH_STOCK_TRAVEL=1); the shipped APK never uses this.
ZONING_HELPERS = ('character_zoning.py', 'character_zoning_scheduler.py', 'native_monorail_events.py')

WORLD_PINS = frozenset(('MANIFEST_SHA256', 'ARCHIVE_SHA256', 'ARCHIVE_BYTES',
                        'PAYLOAD_BYTES', 'FILE_COUNT', 'FILES_SHA256'))


def world_pin_values(raw):
    """Read constants without executing a retained helper."""
    result = {}
    assignments = []
    for node in ast.parse(raw).body:
        if not isinstance(node, ast.Assign):
            continue
        names = [n.id for target in node.targets for n in ast.walk(target)
                 if isinstance(n, ast.Name)]
        if not WORLD_PINS.intersection(names):
            continue
        package.require(len(node.targets) == 1 and set(names) <= WORLD_PINS,
                        'Mixed world pin assignment')
        value = ast.literal_eval(node.value)
        values = value if isinstance(node.targets[0], (ast.Tuple, ast.List)) else [value]
        package.require(len(names) == len(values), 'Malformed world pins')
        for name, value in zip(names, values):
            valid = (type(value) is int and value > 0 if name.endswith('BYTES') or name == 'FILE_COUNT'
                     else isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value))
            package.require(name not in result and valid, 'Invalid world pin: ' + name)
            result[name] = value
        assignments.append((node, names))
    package.require(set(result) == WORLD_PINS, 'Incomplete world pins')
    return result, assignments


def bind_world_helper(current, donor):
    """Keep current validation code, bound to the authenticated donor payload.

    The retained 0.10 world predates the current 27-texture extension. Copying
    today's hardcoded constants alongside that old archive rejects valid donor
    bytes. Only the six immutable data constants are transplanted; no checks or
    bounds are removed and no code from the donor is executed.
    """
    pins, _ = world_pin_values(donor)
    _, assignments = world_pin_values(current)
    lines = current.splitlines(keepends=True)
    for node, names in reversed(assignments):
        lines[node.lineno - 1:node.end_lineno] = [
            ', '.join(names) + ' = ' + ', '.join(repr(pins[n]) for n in names) + '\n']
    bound = ''.join(lines)
    package.require(world_pin_values(bound)[0] == pins, 'World pin binding failed')
    return bound


def pin(path):
    return {'bytes': path.stat().st_size, 'sha256': package.digest(path)}


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


DBSERVER_PAYLOADS = ('startup-dbserver.exe', 'startup-dbserver-manifest.json')
EXTERNAL_MAPS_KEY = 'armport_external_maps_dbserver'


EXTERNAL_MAPS_WORKFLOW = '.github/workflows/armport-external-maps-dbserver.yml'


def external_maps_build_run(run_json, directory):
    """The package comes from one successful run of its own workflow at its own commit."""
    run = json.loads(Path(run_json).read_text())
    manifest = json.loads((Path(directory) / 'startup-dbserver-manifest.json').read_text())
    package.require(run.get('path') == EXTERNAL_MAPS_WORKFLOW and run.get('status') == 'completed'
                    and run.get('conclusion') == 'success'
                    and re.fullmatch('[0-9a-f]{40}', run.get('head_sha') or '')
                    and run.get('head_sha') == manifest.get('repository_commit'),
                    'External map DbServer package is not from one successful build run at its own commit')
    return {'run_id': run.get('id'), 'head_sha': run['head_sha']}


def external_maps_dbserver(source, directory, ci_runtime=False):
    """On-demand zone DbServer (armport/server/package_external_maps_dbserver.py).

    Replaces only the two DbServer payloads. The package must validate against
    its own build commit and sit on exactly the donor's level-up DbServer (same
    executable pin and the same five-layer ancestry). It installs inert: map
    requests are published only when the supervisor sets COH_WINE_DB_EXTERNAL_MAPS=1.

    ci_runtime: the CI guest's retained 0.10.0 donor predates the startup
    DbServer layers, so there is no donor level-up DbServer to compare with.
    The package's own validated five-layer ancestry is then the contract (the
    guest re-checks every layer before it replaces DbServer.exe) and the
    payloads are added, never shipped: only armport-app-runtime uses this.
    """
    import sys
    sys.path.insert(0, str(ROOT / 'armport/server'))
    import package_external_maps_dbserver as external_maps
    raw = (directory / external_maps.MANIFEST).read_bytes()
    value = json.loads(raw)
    external_maps.validate_package(directory, value.get('repository_commit', ''))
    if ci_runtime:
        package.require(not any((source / name).exists() for name in DBSERVER_PAYLOADS),
                        'The CI donor unexpectedly carries a startup DbServer')
    else:
        donor = json.loads((source / 'startup-dbserver-manifest.json').read_text())
        package.require(pin(source / 'startup-dbserver.exe') == external_maps.BASE_LEVELUP_EXECUTABLE
                        and donor.get('role') == 'manual_atlas_dbserver_levelup_ui_repair'
                        and {key: donor.get('files', {}).get('DbServer.exe', {}).get(key) for key in ('bytes', 'sha256')}
                            == external_maps.BASE_LEVELUP_EXECUTABLE
                        and all(donor.get(key) == value.get(key) for key in
                                ('build_input', 'startup_bundle_build_input', 'levelup_ui_repair_build_input')),
                        'The external map DbServer does not sit on the donor level-up DbServer')
    generated = {'startup-dbserver.exe': (directory / 'DbServer.exe').read_bytes(), 'startup-dbserver-manifest.json': raw}
    record = {'role': value['role'], 'repository_commit': value['repository_commit'],
              'executable': {'bytes': value['files']['DbServer.exe']['bytes'],
                             'sha256': value['files']['DbServer.exe']['sha256']},
              'base_executable': external_maps.BASE_LEVELUP_EXECUTABLE,
              'build_input_sha256': hashlib.sha256(json.dumps(value['external_maps_build_input'], sort_keys=True,
                                                   separators=(',', ':')).encode()).hexdigest(),
              'enabled_by_default': False,
              'admission': 'ci_runtime_addition' if ci_runtime else 'donor_levelup_replacement'}
    return generated, record


ZONE_BEACONS_KEY = 'armport_zone_beacons'
ZONE_BEACONS_WORKFLOW = '.github/workflows/armport-zone-beacons.yml'


def zone_beacons(directory, run_json):
    """Zone graphs (tools/android/interactive/generate_zone_beacons.py) from one successful run.

    Thor 0.13.63, Mercy Island: "Beacon file not loaded for map: ...", so its pets
    and NPCs could not walk to a target. Each graph present in the run's artifact
    must pass the shipped guest validator (role, map, native CRC/readback/32-route
    proofs, input identity) against its APK lock, and come from the run's own
    commit. Its archive, manifest and lock are added to the runtime only; the
    guest's zone_beacon_package installs them into the shared zone tree.
    """
    import sys
    sys.path.insert(0, str(ROOT / 'tools/android/interactive'))
    import generate_zone_beacons as zone_graphs
    directory, run = Path(directory), json.loads(Path(run_json).read_text())
    package.require(run.get('path') == ZONE_BEACONS_WORKFLOW and run.get('status') == 'completed'
                    and run.get('conclusion') == 'success' and re.fullmatch('[0-9a-f]{40}', run.get('head_sha') or ''),
                    'Zone graphs are not from one successful armport-zone-beacons run')
    guest = zone_graphs.manifest_validator()
    generated, records = {}, {}
    for map_id in sorted(guest.WORLDS):
        names = guest.names(map_id)
        report_path = directory / ('zone-beacons-%d-generation-report.json' % map_id)
        present = [(directory / names[key]).is_file() for key in ('archive', 'manifest', 'lock')]
        if not any(present):
            continue
        package.require(all(present) and report_path.is_file(), 'Incomplete zone graph package for map %d' % map_id)
        report = json.loads(report_path.read_text())
        value, lock = guest.read_manifest(directory / names['manifest'], directory / names['lock'], map_id)
        package.require(report.get('status') == 'passed' and report.get('map_id') == map_id
                        and report.get('repository_commit') == run['head_sha']
                        and report.get('archive') == lock['archive'] == pin(directory / names['archive'])
                        and report.get('manifest') == lock['manifest'] and report.get('native') == value['native'],
                        'Zone graph %d does not match its own generation run' % map_id)
        with zipfile.ZipFile(directory / names['archive']) as archive:
            package.require(sorted(archive.namelist()) == sorted((names['graph'], names['date'], names['manifest']))
                            and archive.read(names['manifest']) == (directory / names['manifest']).read_bytes(),
                            'Zone graph %d archive closure differs' % map_id)
        for key in ('archive', 'manifest', 'lock'):
            generated[names[key]] = (directory / names[key]).read_bytes()
        records[str(map_id)] = {'map': names['map'], 'run_id': run.get('id'), 'head_sha': run['head_sha'],
                                'archive': lock['archive'], 'manifest': lock['manifest'],
                                'full_world_crc': value['native']['full_world_crc'],
                                'combat_beacons': value['native']['combat_beacons'],
                                'device_validated': False}
    package.require(records, 'The zone graph artifact holds no graph this guest defines')
    return generated, records


GPU_A8XX_KEY = 'client_gpu_runtime_a8xx'
GPU_A8XX_WORKFLOW = '.github/workflows/armport-odin3-gpu.yml'


def gpu_a8xx_recipe():
    """tools/android/gpu-runtime/a8xx/package.py: the package's own builder and verifier."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('coh_gpu_a8xx_package', ROOT / 'tools/android/gpu-runtime/a8xx/package.py')
    recipe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(recipe)
    return recipe


def gpu_a8xx(directory, run_json):
    """The second driver package (tools/android/gpu-runtime/a8xx) from one successful run of its workflow.

    Owner, 2026-12-26, for the AYN Odin 3: beside the donor's driver package for the Thor's
    Adreno 740, which stays the donor's byte for byte, the APK carries a Turnip for the Adreno
    8xx. The guest picks one of the two by the chip KGSL names (client_gpu_profile.choose_package),
    so on the Thor nothing of this package is ever opened. The folder must hold the archive and
    its manifest and nothing else, and pass the package's own verification against this
    checkout's recipe: the same lock, the same recipe sources, the binaries' recorded checks
    repeated. The archive joins the client inventory, where the guest looks for it. Nothing in it
    has run on a GPU: the record says so.
    """
    recipe = gpu_a8xx_recipe()
    directory, run = Path(directory), json.loads(Path(run_json).read_text())
    package.require(run.get('path') == GPU_A8XX_WORKFLOW and run.get('status') == 'completed'
                    and run.get('conclusion') == 'success' and re.fullmatch('[0-9a-f]{40}', run.get('head_sha') or '')
                    and type(run.get('id')) is int,
                    'The Adreno 8xx driver package is not from one successful armport-odin3-gpu run')
    lock = recipe.load_lock()
    try:
        outer = recipe.verify(directory, lock, run['head_sha'])
    except recipe.PackageError as failure:
        package.require(False, 'The Adreno 8xx driver package does not verify: ' + str(failure))
    package.require(outer['run_url'].rsplit('/', 1)[-1] == str(run['id']),
                    'The Adreno 8xx driver package names another run than the one given')
    inner, name = outer['hardware_manifest'], lock['archive']
    record = {'format': 1, 'archive': name, 'bytes': outer['files'][name]['bytes'], 'sha256': outer['files'][name]['sha256'],
              'package': inner['package'], 'mesa_version': inner['mesa_version'], 'driver_version': inner['driver_version'],
              'kgsl_chip_ids': inner['kgsl_chip_ids'], 'probe_protocol': inner['probe_protocol'],
              'run_id': run['id'], 'head_sha': run['head_sha'], 'experimental': True,
              'physical_hardware_validated': False, 'device_validated': False}
    return {name: (directory / name).read_bytes()}, record


NAVIGATION_MAPS_KEY = 'navigation_map_pack'


def navigation_maps(directory, run_json):
    """The navigation map pack's descriptor (package_navigation_maps.py) from one successful pack run.

    Owner, 2026-11-09: every zone's navigation map reaches the phone as a separate
    pack to import, like the asset pack. The APK carries only the pack's descriptor,
    the trust root of every imported map, and records its identity; the app imports
    and binds the pack and the guest installs each zone's map when that zone starts.
    """
    import sys
    sys.path.insert(0, str(ROOT / 'tools/android/interactive'))
    import package_navigation_maps as maps_pack
    directory, run = Path(directory), json.loads(Path(run_json).read_text())
    package.require(run.get('path') == ZONE_BEACONS_WORKFLOW and run.get('status') == 'completed'
                    and run.get('conclusion') == 'success' and re.fullmatch('[0-9a-f]{40}', run.get('head_sha') or ''),
                    'The navigation map pack is not from one successful armport-zone-beacons pack run')
    package.require(sorted(p.name for p in directory.iterdir()) == sorted([maps_pack.DESCRIPTOR,
                    'navigation-maps-build-report.json']), 'The navigation map artifact holds other files')
    raw = (directory / maps_pack.DESCRIPTOR).read_bytes()
    descriptor = maps_pack.validate_descriptor(json.loads(raw))
    package.require(raw == maps_pack.encoded(descriptor), 'The navigation map descriptor is not canonical')
    report = json.loads((directory / 'navigation-maps-build-report.json').read_bytes())
    digest = hashlib.sha256(raw).hexdigest()
    package.require(report.get('id') == maps_pack.PACK_ID and report.get('version') == descriptor['version']
                    and report.get('descriptor') == {'bytes': len(raw), 'sha256': digest}
                    and sorted(report.get('volumes', {}).get(name, {}).get('volume') for name in report.get('volumes', {}))
                    == sorted(descriptor['volumes']), 'The navigation map report differs from its descriptor')
    maps = sorted(int(m) for m in report['maps'])
    guest = maps_pack.zone_graphs.manifest_validator()
    # 0.13.96 (owner, 2026-11-30): mission maps' graphs, in 32 archives beside the zones' (mission_beacon_package).
    mission_files = sorted(name for name in descriptor['files'] if maps_pack.is_mission_file(name))
    missions = report.get('mission_maps')
    package.require(maps and all(('runtime/' + guest.names(m)['archive']) in descriptor['files'] for m in maps)
                    and len(descriptor['files']) == 2 * len(maps) + len(mission_files),
                    'The navigation map report names other maps')
    package.require((missions is None) == (not mission_files), 'The navigation map report and descriptor differ on mission maps')
    record = {'format': 1, 'id': descriptor['id'], 'version': descriptor['version'], 'manifest_bytes': len(raw),
              'manifest_sha256': digest, 'release_tag': 'coh-navigation-maps-v' + descriptor['version'],
              'volumes': {name: row['volume'] for name, row in sorted(report['volumes'].items())},
              'pack_run_id': run.get('id'), 'pack_head_sha': run['head_sha'], 'maps': maps,
              'maps_without_graph': report.get('maps_without_graph', []), 'device_validated': False}
    if missions is not None:
        # Pack 1.2.0 (0.13.97): later maps are further series of archives (mission_beacon_package.SERIES).
        buckets = maps_pack.mission_buckets(missions)
        package.require(type(missions.get('map_count')) is int and missions['map_count'] > 0
                        and len(mission_files) == 2 * sum(len(rows) for rows in buckets.values())
                        and all(descriptor['files'].get(maps_pack.mission_graphs.pack_member(int(index), key, series)) == row.get(key)
                                for series, rows in buckets.items() for index, row in rows.items()
                                for key in ('archive', 'manifest'))
                        and sum(row.get('maps', 0) for rows in buckets.values() for row in rows.values()) == missions['map_count'],
                        'The navigation map report names other mission archives')
        record['mission_maps'] = {'maps': missions['map_count'], 'buckets': sum(len(rows) for rows in buckets.values()),
                                  'series': {series: sum(row.get('maps', 0) for row in rows.values())
                                             for series, rows in sorted(buckets.items())},
                                  'maps_without_graph': missions.get('maps_without_graph_count'),
                                  'volumes': report.get('mission_volumes', []), 'runs': missions.get('runs', [])}
    return {maps_pack.DESCRIPTOR: raw}, record


def stage(source, armport, output, repository_commit, external=None, *,
          server_archive=None, server_variant=None, server_run_id=None, upstream_root=ROOT,
          server_option=False, dbserver=None, dbserver_ci_runtime=False, zoning=False, zone_graphs=None,
          navigation=None, content_root=None, gpu_a8xx_package=None):
    """external: payloads the app installs from its external asset pack (0.13.x
    apps). They are listed in the runtime manifest but not packaged; each must
    match the pack manifest's pin and is neither required on disk nor copied."""
    external = dict(external or {})
    metrics = server_archive is not None
    package.require(metrics == (server_variant is not None) == (server_run_id is not None),
                    'Metrics staging requires archive, variant and build run together')
    # server_option (0.13.52): keep the donor game archive byte-identical and add
    # the admitted Thor server as a second archive that only the launch option uses.
    package.require(not server_option or (metrics and server_variant == 'thor_certified_startup'),
                    'The server option carries only the admitted Thor server')
    package.require(re.fullmatch('[0-9a-f]{40}', repository_commit), 'Exact repository commit required')
    package.require(not output.exists(), 'Fresh app asset output required')
    runtime = json.loads((source / 'runtime-manifest.json').read_text())
    client = json.loads((source / 'client-manifest.json').read_text())
    package.require(runtime.get('format') == client.get('format') == 1
                    and client.get('scope') == 'actual_client_startup_guest', 'Existing client manifest required')
    package.require(set(external) <= set(runtime['files']), 'External payload not in the runtime manifest')
    for name, expected in runtime['files'].items():
        package.require(re.fullmatch('[A-Za-z0-9_.-]+', name) and name not in ('.', '..'), 'Unsafe app payload')
        path = source / name
        if name in external:
            package.require(external[name] == expected and not path.exists(),
                            'External asset-pack payload differs: ' + name)
            continue
        package.require(path.is_file() and not path.is_symlink()
                        and pin(path) == expected, 'Donor app payload differs: ' + name)
    package.require(all(runtime['files'].get(name) == expected for name, expected in client['files'].items()),
                    'Inner/outer app inventories disagree')
    with tempfile.TemporaryDirectory(prefix='armport-package-check-') as temporary:
        document = package.unpack(armport, Path(temporary) / 'client')
    generated = {}
    if metrics:
        import server_package
        import armport_server_metrics_contract as contract
        with tempfile.TemporaryDirectory(prefix='armport-server-stage-') as temporary:
            staged_game = Path(temporary) / 'game-package.tar.gz'
            server_package.patch_game(source / 'game-package.tar.gz', server_archive, staged_game,
                variant=server_variant, repository_commit=repository_commit, run_id=server_run_id,
                upstream_root=upstream_root)
            binding = server_package.runtime_binding(server_archive, staged_game,
                variant=server_variant, repository_commit=repository_commit, run_id=server_run_id,
                upstream_root=upstream_root)
            archive_name = contract.OPTION_ARCHIVE if server_option else 'game-package.tar.gz'
            generated = {archive_name: staged_game.read_bytes(), contract.BINDING: encoded(binding)}
        runtime[contract.WRAPPER] = contract.summary(binding)
        if server_option:
            runtime[contract.OPTION] = contract.option_record()
    dbserver_record = None
    package.require(dbserver is not None or not dbserver_ci_runtime, 'CI DbServer addition needs a package')
    package.require(not zoning or dbserver_ci_runtime, 'The CI zoning flow needs the CI external-maps DbServer')
    package.require(not zoning or 'character_zoning_enabled' not in runtime,
                    'The donor already carries a zoning runtime profile')
    if dbserver is not None:
        if dbserver_ci_runtime:
            package.require(not any(name in runtime['files'] for name in DBSERVER_PAYLOADS),
                            'The CI donor already lists a startup DbServer')
        else:
            package.require(all(name in runtime['files'] and name not in external for name in DBSERVER_PAYLOADS),
                            'The donor carries no packaged DbServer to replace')
        replaced, dbserver_record = external_maps_dbserver(source, dbserver, ci_runtime=dbserver_ci_runtime)
        generated.update(replaced)
    zone_records, zone_payloads = None, ()
    if zone_graphs is not None:
        graph_payloads, zone_records = zone_beacons(*zone_graphs)
        package.require(not set(graph_payloads) & (set(runtime['files']) | set(generated)),
                        'The donor already carries a zone graph payload')
        generated.update(graph_payloads)
        zone_payloads = tuple(graph_payloads)
    navigation_record = None
    if navigation is not None:
        # The descriptor stays out of the bounded client inventory, as the zone graphs.
        descriptor_payload, navigation_record = navigation_maps(*navigation)
        package.require(not set(descriptor_payload) & (set(runtime['files']) | set(generated)),
                        'The donor already carries a navigation map descriptor')
        generated.update(descriptor_payload)
        zone_payloads = zone_payloads + tuple(descriptor_payload)
    gpu_a8xx_record = None
    if gpu_a8xx_package is not None:
        # In the client inventory, unlike the zone graphs: the guest takes its pin from there.
        gpu_payload, gpu_a8xx_record = gpu_a8xx(*gpu_a8xx_package)
        package.require(not set(gpu_payload) & (set(runtime['files']) | set(generated)),
                        'The donor already carries an Adreno 8xx driver package')
        generated.update(gpu_payload)
    # content_root: CI's update probe stages a second folder with an earlier version's content.
    content_payload = single_player_content(content_root or SINGLE_PLAYER_CONTENT)
    package.require(not set(content_payload) & (set(runtime['files']) | set(generated)),
                    'The donor already carries single-player content')
    generated.update(content_payload)
    # The archive stays out of the bounded client inventory, as the zone graphs: the runtime
    # manifest pins it and its loader checks every file against the archive's own manifest.
    zone_payloads = zone_payloads + tuple(content_payload)
    # 14.0.19: the local market's price table, pinned by the runtime manifest like the content.
    market_payload = local_market_table()
    package.require(not set(market_payload) & (set(runtime['files']) | set(generated)),
                    'The donor already carries a market price table')
    generated.update(market_payload)
    zone_payloads = zone_payloads + tuple(market_payload)
    replacements = {'armport-client.zip': armport,
                    'armport_client_package.py': Path(__file__).with_name('armport_client_package.py'),
                    'armport_interactive.py': Path(__file__).with_name('armport_interactive.py'),
                    'client_stdio.py': Path(__file__).with_name('client_stdio.py'),
                    'server_metrics.py': Path(__file__).with_name('server_metrics.py'),
                    'character_creation_diagnostic.py': ROOT / 'android/guest/character_creation_diagnostic.py'}
    if metrics:
        replacements['armport_server_metrics_contract.py'] = ROOT / 'android/guest/armport_server_metrics_contract.py'
    if zoning:
        runtime['character_zoning_enabled'] = True
    for name in set(client['files']) | set(GUEST_DEPENDENCIES) | set(ZONING_HELPERS if zoning else ()):
        source_helper = ROOT / 'android/guest' / name
        if name.endswith('.py') and source_helper.is_file():
            replacements[name] = source_helper
    output.mkdir(parents=True)
    # Ordinary copies keep the retained donor independent of future edits.
    for name in runtime['files']:
        if name not in replacements and name not in generated and name != 'client-manifest.json' and name not in external:
            shutil.copyfile(source / name, output / name)
    for name, path in replacements.items():
        if name == 'atlas_world_assets.py':
            # source was authenticated against both inventories above.
            (output / name).write_text(bind_world_helper(path.read_text(), (source / name).read_text()))
        else:
            shutil.copyfile(path, output / name)
        record = pin(output / name)
        runtime['files'][name] = client['files'][name] = record
    for name, raw in generated.items():
        (output / name).write_bytes(raw)
        runtime['files'][name] = pin(output / name)
        # Zone graphs stay out of the bounded client inventory (as the DbServer pair).
        if name in client['files'] or name not in DBSERVER_PAYLOADS + zone_payloads:
            client['files'][name] = runtime['files'][name]
    package.require(len(client['files']) <= CLIENT_INVENTORY_LIMIT,
                    'Client inventory bound exceeded: %d entries' % len(client['files']))
    (output / 'client-manifest.json').write_bytes(encoded(client))
    runtime['files']['client-manifest.json'] = pin(output / 'client-manifest.json')
    runtime['repository_commit'] = repository_commit
    runtime['armport_client'] = {'archive_sha256': package.digest(armport),
        'executable_sha256': document['files']['CityOfHeroes.exe']['sha256'],
        'client_run_id': document['client_run_id'], 'data_run_id': document['data_run_id'],
        'machine': 'ARM64', 'default_architecture': 'x86'}
    if dbserver_record is not None:
        runtime[EXTERNAL_MAPS_KEY] = dbserver_record
    if zone_records is not None:
        runtime[ZONE_BEACONS_KEY] = zone_records
    if navigation_record is not None:
        runtime[NAVIGATION_MAPS_KEY] = navigation_record
    if gpu_a8xx_record is not None:
        runtime[GPU_A8XX_KEY] = gpu_a8xx_record
    (output / 'runtime-manifest.json').write_bytes(encoded(runtime))
    return runtime['armport_client']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'armport', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--repository-commit', required=True)
    parser.add_argument('--server-archive', type=Path)
    parser.add_argument('--server-variant', choices=('retained_progress', 'thor_certified_startup'))
    parser.add_argument('--server-run-id', type=int)
    parser.add_argument('--upstream-root', type=Path, default=ROOT)
    parser.add_argument('--server-option', action='store_true')
    parser.add_argument('--dbserver', type=Path, help='external map DbServer package directory')
    print(json.dumps(stage(**vars(parser.parse_args()))))


if __name__ == '__main__':
    main()
