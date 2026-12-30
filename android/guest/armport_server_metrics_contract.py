"""Authenticate one staged metrics binary before using its exact old ancestry.

The binding is an APK/runtime-owned asset produced only after repository-side
source, fixture-report and package validation. The runtime inventory pins it,
the game archive and the helper; it is not accepted from the imported data pack.
This reader checks those identities; it does not execute native fixtures.
"""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import re
import struct

WRAPPER = 'armport_server_metrics'
BINDING = 'armport-server-metrics-binding.json'
ROLE = 'armport_server_metrics_runtime_binding'
ASSETS = Path(__file__).resolve().parent
MAX_JSON = 16 * 1024 * 1024
MAX_PE = 64 * 1024 * 1024
VARIANTS = {'retained_progress', 'thor_certified_startup'}
SOURCE = '0b75ade0c801735e10c5798f641948a45cc50488'
DATA = 'd51533ec8e6a9cf726b9214968077a05fdcf19f3'
PATCH = '5656eb55d3dcc7cb45ee7760a9befbf2d08bdae90e72dbd678eda6662bca085f'
RETAINED_MAP = '52f85c9e2cccfe88eb92f0a2c379a45b14eb997339ce902ed7ba5d470f3690fb'
THOR_MAP = 'fea96d0a20f5e245930abd0a97e8cc1da7c4ef4c83ff8a7d5a5c283ba8071363'
# Opt-in ARMPORT_TRUSTED_BINS switch (patch 0120), off unless the guest sets it.
TRUSTED_PATCH = '906433c1e6266f9ee4e6fa41e426676bdde45c9efc9df26dddadfbc2e34f6779'
TEXTPARSER = 'libs/UtilitiesLib/src/utils/textparser.c'
# 0.13.75: the same switch for bin/defnames.bin (no object_library tree scan).
OBJECT_LIBRARY_PATCH = '501b4a1f2ed0fed7e7c65b907b79f380b9e8c28a296c2fefd6c9bbe09a4ad930'
GROUPFILELIB = 'Common/group/groupfilelib.c'
# 0.13.75: opt-in ARMPORT_PHYSX_CACHE (patches/mapserver-physx-cache): cooked collision
# meshes are read back at a later start instead of cooked again.
PHYSX_PATCH = '5f75cfbca88cccd12d6e7fa8417369364b89da768e5722e82c378006b1429092'
PHYSX_HEADER = 'Common/NovodeX/armport_physx_cache.h'
# 0.13.77: the trusted-bin switch for what a start reads ahead (no Defs or Menu tree
# read-ahead; prepared message bins without the listing of their source folders).
START_TREES_PATCH = '8938c02ae55b4f7cbf17c94615fa84df71281a7560d6ed46289cb56c8db07bcb'
INITCOMMON = 'Common/gameComm/initCommon.c'
MESSAGESTORE = 'libs/UtilitiesLib/src/language/MessageStore.c'
# 0.13.77: where "loading map" spends its time, with the metrics variable (measurement only).
LOAD_PROFILE_PATCH = '8de8c69b4ba6115a6b74bb08627e702306d96f18eb99849bdae742b83f312cf9'
LOAD_PROFILE_HEADER = 'Common/group/armport_map_load_profile.h'
LOAD_PROFILE_SOURCES = ('Common/group/group.c', 'Common/group/groupgrid.c', 'MapServer/src/group/groupnetdb.c')
# 0.13.78: the trusted-bin switch for the bounds file of each loaded library file (not read back).
BOUNDS_PATCH = '5fb615789a34e6df0c2fee2b203fb60c47571af32b2571838375be865357d430'
# 0.13.81: opt-in ARMPORT_DEFER_ZONE_LOADS (patches/mapserver-deferred-load): the beacon file and
# the PhysX world are read after "Server ready", while the client loads the zone.
DEFERRED_PATCH = '6992a9ae8d1955eb2469991406aac5873bc0b43c57f2a666f58abe22136d6b3b'
DEFERRED_HEADER = 'MapServer/src/group/armport_deferred_load.h'
DEFERRED_SOURCES = ('MapServer/src/beacon/beaconFile.c', 'MapServer/src/group/groupnetsend.c')
DEFERRED_VARIABLE = 'ARMPORT_DEFER_ZONE_LOADS'
# 0.13.82: always on, no switch (patches/mapserver-single-player): NPC name lists whose lines end
# in LF are read, and one console line says when a client's character has resumed.
SINGLE_PLAYER_PATCH = 'a1b9b89690759bb18becb748ee6e2870f55bb90d6d9ed6d09ae3348c0edffbc1'
SINGLE_PLAYER_SOURCES = ('MapServer/src/gameComm/NpcNames.c', 'MapServer/src/player/parseClientInput.c')
# 0.13.85 (patches/mapserver-single-player/0002): off unless the environment asks. ARMPORT_UNLOCK_ALL=1:
# the one local account owns every store product and loyalty reward and is a VIP (counts of
# consumable products unchanged). ARMPORT_PRIMALIST=1: the Primalist archetype's product is owned.
# 14.0.4: the same patch also reads ARMPORT_CREATION_SETS=1: the products that open a power set, a power
# pool or an archetype (34 codes named in the patch) are owned; nothing else is.
UNLOCK_PATCH = 'b5e9331dfee136e21fc853337e34fa4050a247c711f0b5ebaaac2e43dcceb87b'
# 14.0.7: the same patch holds the VIP Vendor (ARMPORT_POWER_VENDOR=1): three more server sources.
UNLOCK_SOURCES = ('Common/account/AccountData.c', 'MapServer/src/storyarc/pnpc.c', 'MapServer/src/storyarc/contactInteraction.c',
                  'MapServer/src/dbcomm/dbcomm.c', 'Common/entity/character_base.c', 'MapServer/src/cmdparse/cmdserver.c',
                  'MapServer/src/entity/SgrpServer.c')
UNLOCK_ALL_ENV, PRIMALIST_ENV = 'ARMPORT_UNLOCK_ALL', 'ARMPORT_PRIMALIST'
# 0.13.92 (patches/mapserver-single-player/0003): always on. A player still flagged "entering a
# mission" who logs in on a zone returns to where they stood at the mission door (setInitialPosition
# in parseClientInput.c); a zone's own spawn points named MissionStart are not used for it.
MISSION_RETURN_PATCH = 'ec4c5613f40f8537fed78376a8ba13021a443db37343bcadd67304694cee3817'
MISSION_RETURN_SOURCE = 'MapServer/src/player/parseClientInput.c'
MISSION_GONE_PREFIX = 'ARMPORT_MISSION_GONE_V1'
WAYPOINT_PATCH = 'c314b36b4909f7166ecb408c396e74cace05a657ab12cbf159a54602b79a7000'
WAYPOINT_SOURCES = ('MapServer/src/beacon/beacon.c',)
WAYPOINT_PREFIX = 'ARMPORT_WAYPOINT_V1'
# 14.0.20 (patches/mapserver-single-player/0005): the server only, no client change. Off unless the
# environment asks: ARMPORT_SOLO_TASK_FORCES=1 (one hero may start a task force that asks for a team,
# and every task force scales like the game's own scalable ones: the hero's difficulty settings
# decide about archvillains and bosses); ARMPORT_TEAMMATES=1 (the VIP Vendor has a Teammates page; a
# recruited teammate is one of the game's generic hero or villain critters made the hero's pet,
# kept at the hero's side on every map); ARMPORT_SOFT_DEVASSERT=1 (a failed development check is
# reported and survived, as on a live server). Always on: an auction request that stores nothing
# is refused, where it ended the map server (Thor, 2026-12-23: "Assertion failed", AuctionClient.c
# line 1060). pnpc.c and dbcomm.c carry this patch after the unlock patch.
# 14.0.21, the same patch: the VIP Vendor's pages are pictures; each teammate at the hero's side
# takes a tenth of a defeat (TeamReward.c); ARMPORT_ACCOLADE_POWERS=1 owns the store's accolade
# products again (AccountData.c, after the unlock patch) and without it a hero's store accolades
# are removed at login; the local market's refusal of an untraded item is told to the player.
# 14.0.22, the same patch (owner, 2026-12-29): ARMPORT_RESPAWN_WAIT=<seconds> keeps a defeated group
# from coming back before that long (encounter.c and its header); a power the game gives by itself
# whose condition asks the account is not given without ARMPORT_ACCOLADE_POWERS and is taken from a
# hero at login (the game client carries the same lines of the two shared files, patch 0153); every
# hero's VIP Vendor powers are removed once more.
SOLO_PLAY_PATCH = '490a049497a929608dd990aa87feb130bb262b09b64e2e3cf99204ccd4619e45'
SOLO_PLAY_SOURCES = ('MapServer/src/storyarc/contactDialog.c', 'MapServer/src/taskforce.c',
                     'Common/auction/AuctionClient.c', 'libs/UtilitiesLib/src/utils/SuperAssert.c',
                     'MapServer/src/TeamReward.c', 'MapServer/src/generator/encounter.c',
                     'MapServer/src/generator/encounterPrivate.h')
SOLO_TASK_FORCES_ENV, TEAMMATES_ENV, SOFT_DEVASSERT_ENV = 'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_SOFT_DEVASSERT'
TEAMMATES_SELFTEST_ENV = 'ARMPORT_TEAMMATES_SELFTEST'
ACCOLADE_POWERS_ENV, ACCOLADES_SELFTEST_ENV = 'ARMPORT_ACCOLADE_POWERS', 'ARMPORT_ACCOLADES_SELFTEST'
ACCOLADES_PREFIX = 'ARMPORT_ACCOLADES_V1'
STORE_ACCOLADES = 18
# 14.0.22. The respawn wait's value is a number of seconds (1 to 86400), not '1'.
RESPAWN_WAIT_ENV, RESPAWN_SELFTEST_ENV = 'ARMPORT_RESPAWN_WAIT', 'ARMPORT_RESPAWN_SELFTEST'
RESPAWN_PREFIX, UNEARNED_PREFIX = 'ARMPORT_RESPAWN_V1', 'ARMPORT_UNEARNED_V1'
UNEARNED_GIFT_ENV = 'ARMPORT_UNEARNED_GIFT'          # CI only: the hero keeps one such power for the next session's pass to take
ACCOUNT_OPERANDS = ('auth>', 'ProductOwned?', 'LoyaltyOwned?', 'LoyaltyTierOwned?', 'LoyaltyLevelOwned?',
                    'LoyaltyNodesBought>', 'LoyaltyPointsEarned>', 'isVIP?')
# The evaluator's other words about an account, which no automatic power of the game data uses (a desk test reads the data).
OTHER_ACCOUNT_WORDS = ('CertsPurchased>', 'VouchersPurchased>', 'VouchersUnclaimed>', 'ProductAvailable?',
                       'isAccountServerAvailable?', 'isAccountInventoryLoaded?', 'IsReactivationActive?')
VENDOR_POWERS = 110
SOLO_PLAY_CLIENT_PATCH = 'armport/patches/0153-armport-no-unearned-powers.patch'
TEAMMATE_PREFIX = 'ARMPORT_TEAMMATE_V1'
TEAMMATE_ROLES = ('Tank', 'Melee', 'Ranged', 'Support')
AUCTION_REQUEST_PREFIX = 'ARMPORT_AUCTION_REQUEST_V1'
CLIENT_READY_PREFIX = 'ARMPORT_CLIENT_READY_V1'
# Opt-in ARMPORT_SPARE_FILE early zone server (patches/mapserver-zone-travel), off unless
# the guest sets the variable: shared loading first, then a wait for the map id and cookie.
SPARE_PATCH = '76748e6902e5b7fdde0697f99166104c5a5f9b7479a4b099e532ac8f78efb1d3'
SPARE_HEADER = 'MapServer/src/svr/armport_spare_server.h'
GAME_ARCHIVE = 'game-package.tar.gz'
# 0.13.52: an APK may carry the admitted Thor metrics server (with the trusted
# bins switch) as a second archive beside the unchanged device-proven one. The
# guest uses it only when the launch option asks for it.
OPTION = 'armport_server_option'
OPTION_ARCHIVE = 'game-package-trusted.tar.gz'
OPTION_REQUEST = 'COH_TRUSTED_BINS'


def option_record():
    return {'format': 1, 'archive': OPTION_ARCHIVE, 'default_archive': GAME_ARCHIVE,
            'request_environment': OPTION_REQUEST, 'default_selected': False}


def admitted_archive_name(runtime):
    """The archive the runtime binding pins: the option archive when offered."""
    if OPTION not in runtime:
        return GAME_ARCHIVE
    require(canonical(runtime[OPTION]) == canonical(option_record()), 'Server option record differs')
    return OPTION_ARCHIVE


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(raw):
    return {'bytes': len(raw), 'sha256': digest(raw)}


def read_file(path, maximum=MAX_JSON):
    path = Path(path)
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= maximum,
            'Missing, linked or oversized metrics binding/input: ' + path.name)
    before = path.stat()
    raw = path.read_bytes()
    after = path.stat()
    require(0 < len(raw) <= maximum and len(raw) == before.st_size
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
                == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            'Metrics binding/input changed while reading')
    return raw


def parse(raw):
    require(0 < len(raw) <= MAX_JSON, 'Metrics JSON exceeds bound')
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, 'Duplicate metrics JSON key')
            value[key] = item
        return value
    def reject(value):
        raise ValueError('Nonfinite metrics JSON value')
    value = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject)
    require(isinstance(value, dict), 'Metrics JSON object required')
    return value


def summary(binding):
    build = parse(binding['build_manifest_utf8'].encode())
    return {'format': 1, 'variant': build['variant'], 'repository_commit': build['repository_commit'],
        'run_id': build['run_id'], 'server_package': binding['server_package'],
        'game_archive': binding['game_archive'], 'build_manifest': binding['build_manifest'],
        'source_report': binding['source_report'], 'source_receipt_sha256': digest(canonical(build['build_input'])),
        'mapserver': {key: build['files']['MapServer.exe'][key] for key in ('bytes', 'sha256')},
        'runtime_execution_validated': False, 'physical_device_validated': False}


def validate_binding(value):
    require(isinstance(value, dict) and set(value) == {'format', 'role', 'server_package', 'game_archive',
            'build_manifest', 'build_manifest_utf8', 'previous_manifest', 'previous_manifest_utf8',
            'source_report', 'source_report_utf8'} and type(value.get('format')) is int
            and value['format'] == 1 and value['role'] == ROLE, 'Metrics binding shape differs')
    documents = []
    for name in ('build_manifest', 'previous_manifest', 'source_report'):
        require(isinstance(value[name + '_utf8'], str), 'Metrics embedded raw document missing')
        raw = value[name + '_utf8'].encode()
        require(pin(raw) == value[name], 'Metrics embedded raw document pin differs')
        documents.append(parse(raw))
    build, previous, report = documents
    require(build.get('role') == WRAPPER and type(build.get('format')) is int and build['format'] == 1
            and build.get('variant') in VARIANTS
            and re.fullmatch(r'[a-f0-9]{40}', str(build.get('repository_commit')))
            and type(build.get('run_id')) is int and build['run_id'] > 0
            and build.get('run_url') == 'https://github.com/Russianranger/coh-android/actions/runs/' + str(build['run_id'])
            and build.get('source_commit') == previous.get('source_commit') == SOURCE
            and build.get('data_commit') == previous.get('data_commit') == DATA
            and build.get('architecture') == 'Win32' and build.get('configuration') == 'OptDebug'
            and build.get('build_targets') == ['MapServer']
            and all(build.get(key) is False for key in ('postgresql_persistence_fixture', 'shipping_binary_executed',
                'runtime_execution_validated', 'physical_device_validated')),
            'Metrics build identity or validation scope differs')
    require(value['build_manifest_utf8'].encode() == canonical(build)
            and build.get('source_test_report') == value['source_report']
            and build.get('source_test_report_validation') == 'exact_prepared_source_and_unpatched_control_report',
            'Metrics build/source report binding differs')
    source = build.get('build_input', {})
    require(source.get('variant') == build['variant'] and source.get('role') == WRAPPER
            and source.get('source_commit') == SOURCE and source.get('build_targets') == ['MapServer']
            and source.get('patch') == {'path': 'armport/patches/0119-armport-server-tick-file-metrics.patch', 'sha256': PATCH}
            and source.get('native_execution_validated') is False
            and source.get('contract', {}).get('gameplay_decisions_changed') is False
            and source.get('contract', {}).get('disabled_by_default') is True
            and report.get('role') == 'armport_server_metrics_source_checks' and report.get('status') == 'passed'
            and report.get('variant') == build['variant']
            and report.get('build_input_sha256') == digest(canonical(source))
            and report.get('source_sha256') == source.get('patched_sha256')
            and report.get('unpatched_control_failed') is True and report.get('shipping_binary_executed') is False,
            'Metrics source scope or extracted-source report differs')
    require(WRAPPER not in previous and build.get('predecessor') == {
        'manifest': value['previous_manifest'], 'canonical_sha256': digest(canonical(previous)),
        'mapserver': previous.get('files', {}).get('MapServer.exe')}, 'Metrics exact predecessor differs')
    old = previous['files']['MapServer.exe']; current = build.get('files', {}).get('MapServer.exe', {})
    expected_old = RETAINED_MAP if build['variant'] == 'retained_progress' else THOR_MAP
    require(set(build.get('files', {})) == {'MapServer.exe'} and old.get('sha256') == expected_old
            and set(current) == {'bytes', 'sha256', 'pe_machine', 'imports', 'delay_imports'}
            and type(current['bytes']) is int and 0 < current['bytes'] <= MAX_PE
            and re.fullmatch(r'[a-f0-9]{64}', str(current['sha256']))
            and current['sha256'] != old['sha256'] and current['pe_machine'] == 0x14c
            and current['imports'] == old['imports'] and current['delay_imports'] == old['delay_imports'],
            'Metrics MapServer changed architecture or dependency closure')
    return build, previous, report


def load_binding():
    raw = read_file(ASSETS / BINDING)
    value = parse(raw)
    build, previous, report = validate_binding(value)
    runtime = parse(read_file(ASSETS / 'runtime-manifest.json'))
    archive = admitted_archive_name(runtime)
    # The option is only for the Thor lineage with the reviewed switch.
    require(archive == GAME_ARCHIVE or (build['variant'] == 'thor_certified_startup' and parser_changed(build)),
            'Server option requires the Thor server with the trusted bins switch')
    require(runtime.get('files', {}).get(BINDING) == pin(raw)
            and runtime['files'].get(archive) == value['game_archive']
            and runtime.get('repository_commit') == build['repository_commit']
            and canonical(runtime.get(WRAPPER)) == canonical(summary(value)),
            'Metrics binding differs from the authenticated runtime inventory')
    return value, build, previous, report


def verify_archive(path):
    value, _, _, _ = load_binding()
    require(pin(read_file(path, 512 * 1024 * 1024)) == value['game_archive'],
            'Metrics game archive differs from the admitted candidate')
    return value


def _authenticate(path, package):
    value, build, previous, _ = load_binding()
    wrapper = package.get(WRAPPER) if isinstance(package, dict) else None
    require(isinstance(wrapper, dict) and set(wrapper) == {'receipt', 'receipt_sha256'}
            and canonical(wrapper['receipt']) == canonical(build)
            and wrapper['receipt_sha256'] == digest(canonical(build))
            and package.get('files', {}).get('MapServer.exe') == build['files']['MapServer.exe'],
            'Metrics package differs from the admitted build/run/head')
    # Do not expose predecessor metadata until the actual current PE is checked.
    raw = read_file(path, MAX_PE)
    current = build['files']['MapServer.exe']
    require(pin(raw) == {key: current[key] for key in ('bytes', 'sha256')}, 'Current metrics MapServer bytes differ')
    require(len(raw) >= 64 and raw[:2] == b'MZ', 'Current metrics executable has no DOS header')
    offset = struct.unpack_from('<I', raw, 60)[0]
    require(offset <= len(raw) - 26 and raw[offset:offset + 4] == b'PE\0\0'
            and struct.unpack_from('<H', raw, offset + 4)[0] == 0x14c
            and struct.unpack_from('<H', raw, offset + 24)[0] == 0x10b,
            'Current metrics executable is not Win32 PE32')
    reconstructed = copy.deepcopy(package)
    reconstructed.pop(WRAPPER)
    reconstructed['files']['MapServer.exe'] = copy.deepcopy(build['predecessor']['mapserver'])
    require(canonical(reconstructed) == canonical(previous), 'Metrics package changed retained native ancestry')
    if build['variant'] == 'retained_progress':
        import game_device_diagnostic as retained
        require(value['previous_manifest']['sha256'] == retained.MAP_PROGRESS_PACKAGE_SHA256
                and retained.game.mapserver_progress_contract(previous)['producer'] == retained.MAP_PROGRESS_PRODUCER,
                'Metrics retained progress donor changed')
        baseline = previous['inputs']['mapserver_progress']['manifest']['build_input']
    else:
        import native_map_startup_contract as startup
        baseline = startup.embedded_receipt(previous)['build_input']
    require(canonical(build['build_input']['baseline_receipt']) == canonical(baseline),
            'Metrics source baseline does not match retained ancestry')
    spare_server_changed(build)
    object_library_changed(build)
    physx_cache_changed(build)
    start_trees_changed(build)
    load_profile_changed(build)
    bounds_files_changed(build)
    deferred_load_changed(build)
    single_player_changed(build)
    account_unlock_changed(build)
    mission_return_changed(build)
    waypoint_changed(build)
    solo_play_changed(build)
    return previous, _proof(value, build, previous)


def _proof(value, build, previous):
    return dict(summary(value), policy='authenticated_metrics_only_overlay',
        actual_mapserver_sha256=build['files']['MapServer.exe']['sha256'],
        previous_mapserver_sha256=previous['files']['MapServer.exe']['sha256'],
        package_receipt_sha256=digest(canonical(build)),
        source_receipt_sha256=digest(canonical(build['build_input'])),
        native_changed_source_sha256=build['build_input']['patched_sha256'],
        parser_or_definition_sources_changed=parser_changed(build), gameplay_decisions_changed=False)


def parser_changed(build):
    """True only for the reviewed default-off trusted-bin switch in textparser.c."""
    source = build.get('build_input', {})
    changed = TEXTPARSER in source.get('patched_sha256', {})
    require(not changed or (source.get('trusted_bins_patch') == {
                'path': 'patches/mapserver-trusted-bins/0001-trusted-prepared-bins.patch', 'sha256': TRUSTED_PATCH}
            and source.get('contract', {}).get('trusted_bins', {}).get('disabled_by_default') is True),
            'Metrics build changed the text parser outside the reviewed trusted-bin switch')
    return changed


def object_library_changed(build):
    """True only for the reviewed default-off trusted defnames.bin switch in groupfilelib.c."""
    source = build.get('build_input', {})
    changed = GROUPFILELIB in source.get('patched_sha256', {})
    require(not changed or (source.get('object_library_patch') == {
                'path': 'patches/mapserver-trusted-bins/0002-trusted-object-library-bin.patch',
                'sha256': OBJECT_LIBRARY_PATCH}
            and source.get('contract', {}).get('trusted_object_library', {}).get('disabled_by_default') is True
            and source['contract']['trusted_object_library'].get('gameplay_decisions_changed') is False),
            'Metrics build changed the object library loader outside the reviewed trusted-bin switch')
    return changed


def physx_cache_changed(build):
    """True only for the reviewed default-off cooked mesh cache layer."""
    source = build.get('build_input', {})
    changed = PHYSX_HEADER in source.get('patched_sha256', {})
    require(not changed or (source.get('physx_cache_patch') == {
                'path': 'patches/mapserver-physx-cache/0001-cooked-mesh-cache.patch', 'sha256': PHYSX_PATCH}
            and source.get('contract', {}).get('physx_cache', {}).get('disabled_by_default') is True
            and source['contract']['physx_cache'].get('gameplay_decisions_changed') is False),
            'Metrics build changed PhysX mesh loading outside the reviewed cooked mesh cache layer')
    return changed


def start_trees_changed(build):
    """True only for the reviewed default-off start tree and message bin switch."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    changed = INITCOMMON in patched or MESSAGESTORE in patched
    contract = source.get('contract', {})
    require(not changed or (INITCOMMON in patched and MESSAGESTORE in patched
            and source.get('start_trees_patch') == {
                'path': 'patches/mapserver-trusted-bins/0003-trusted-start-trees.patch',
                'sha256': START_TREES_PATCH}
            and all(contract.get(name, {}).get('disabled_by_default') is True
                    and contract[name].get('gameplay_decisions_changed') is False
                    and contract[name].get('environment_variable') == 'ARMPORT_TRUSTED_BINS'
                    for name in ('trusted_start_trees', 'trusted_message_bins'))),
            'Metrics build changed start folder loading outside the reviewed trusted-bin switch')
    return changed


def load_profile_changed(build):
    """True only for the reviewed measurement-only map load profile."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    names = (LOAD_PROFILE_HEADER,) + LOAD_PROFILE_SOURCES
    changed = any(name in patched for name in names)
    entry = source.get('contract', {}).get('map_load_profile', {})
    require(not changed or (all(name in patched for name in names)
            and source.get('load_profile_patch') == {
                'path': 'patches/mapserver-load-profile/0001-map-load-profile.patch',
                'sha256': LOAD_PROFILE_PATCH}
            and entry.get('disabled_by_default') is True and entry.get('measurement_only') is True
            and entry.get('gameplay_decisions_changed') is False),
            'Metrics build changed map loading outside the reviewed load profile')
    return changed


def bounds_files_changed(build):
    """True only for the reviewed default-off trusted bounds file switch in groupfilelib.c."""
    source = build.get('build_input', {})
    entry = source.get('contract', {}).get('trusted_bounds_files')
    changed = 'bounds_files_patch' in source or entry is not None
    require(not changed or (GROUPFILELIB in source.get('patched_sha256', {})
            and source.get('bounds_files_patch') == {
                'path': 'patches/mapserver-trusted-bins/0004-trusted-bounds-files.patch', 'sha256': BOUNDS_PATCH}
            and isinstance(entry, dict) and entry.get('disabled_by_default') is True
            and entry.get('environment_variable') == 'ARMPORT_TRUSTED_BINS'
            and entry.get('gameplay_decisions_changed') is False
            and object_library_changed(build)),
            'Metrics build changed library bounds loading outside the reviewed trusted-bin switch')
    return changed


def deferred_load_changed(build):
    """True only for the reviewed default-off zone load that finishes after "Server ready"."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    names = (DEFERRED_HEADER,) + DEFERRED_SOURCES
    changed = any(name in patched for name in names) or 'deferred_load_patch' in source
    entry = source.get('contract', {}).get('deferred_zone_load')
    require(not changed or (all(name in patched for name in names)
            and source.get('deferred_load_patch') == {
                'path': 'patches/mapserver-deferred-load/0001-finish-zone-load-after-ready.patch',
                'sha256': DEFERRED_PATCH}
            and isinstance(entry, dict) and entry.get('disabled_by_default') is True
            and entry.get('environment_variable') == DEFERRED_VARIABLE
            and entry.get('steps_removed_or_reordered_when_disabled') == []
            and entry.get('gameplay_decisions_changed') is False
            and load_profile_changed(build)),          # groupnetdb.c carries both layers
            'Metrics build changed zone loading outside the reviewed deferred load')
    return changed


def single_player_changed(build):
    """True only for the reviewed name-list reader and client-ready console line."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    changed = any(name in patched for name in SINGLE_PLAYER_SOURCES) or 'single_player_patch' in source
    entry = source.get('contract', {}).get('single_player')
    line = entry.get('client_ready_line') if isinstance(entry, dict) else None
    require(not changed or (all(name in patched for name in SINGLE_PLAYER_SOURCES)
            and source.get('single_player_patch') == {
                'path': 'patches/mapserver-single-player/0001-name-lists-and-ready-line.patch',
                'sha256': SINGLE_PLAYER_PATCH}
            and isinstance(line, dict) and line.get('record_prefix') == CLIENT_READY_PREFIX
            and line.get('fields') == ['utc_ms', 'map_id', 'port', 'name', 'auth']
            and line.get('evidence_only') is True
            and entry.get('gameplay_decisions_changed') is False),
            'Metrics build changed name lists or the ready line outside the reviewed single player patch')
    return changed


def account_unlock_changed(build):
    """True only for the reviewed account unlock switches (both off unless the environment asks)."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    changed = any(name in patched for name in UNLOCK_SOURCES) or 'account_unlock_patch' in source
    entry = source.get('contract', {}).get('account_unlock')
    unlock = entry.get('unlock_all') if isinstance(entry, dict) else None
    primalist = entry.get('primalist') if isinstance(entry, dict) else None
    require(not changed or (all(name in patched for name in UNLOCK_SOURCES)
            and source.get('account_unlock_patch') == {
                'path': 'patches/mapserver-single-player/0002-unlock-account-content.patch',
                'sha256': UNLOCK_PATCH}
            and isinstance(entry, dict)
            and entry.get('environment_variables') == [UNLOCK_ALL_ENV, PRIMALIST_ENV]
            and entry.get('enabled_value') == '1' and entry.get('disabled_by_default') is True
            and isinstance(unlock, dict) and unlock.get('consumable_product_counts_changed') is False
            and isinstance(primalist, dict) and primalist.get('product') == 'ctatprim'
            and primalist.get('owned_only_with') == PRIMALIST_ENV and primalist.get('part_of_unlock_all') is False
            and entry.get('gameplay_decisions_changed_when_unset') is False),
            'Metrics build changed account ownership outside the reviewed unlock patch')
    return changed


def mission_return_changed(build):
    """True only for the reviewed return of a player whose mission map is gone (always on)."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    entry = source.get('contract', {}).get('mission_return')
    changed = 'mission_return_patch' in source or entry is not None
    require(not changed or (MISSION_RETURN_SOURCE in patched
            and source.get('mission_return_patch') == {
                'path': 'patches/mapserver-single-player/0003-mission-enter-flag-on-a-zone.patch',
                'sha256': MISSION_RETURN_PATCH}
            and isinstance(entry, dict)
            and (entry.get('environment_variable'), entry.get('disabled_by_default')) == (None, False)
            and entry.get('function') == 'setInitialPosition' and entry.get('flag') == 'DBFLAG_MISSION_ENTER'
            and entry.get('applies_when') == 'the_flag_is_set_and_the_map_is_static'
            and entry.get('mission_start_lookup_on_a_static_map') is False
            and entry.get('mission_maps_changed') is False
            and entry.get('record_prefix') == MISSION_GONE_PREFIX
            and entry.get('fields') == ['map_id', 'name', 'pos']
            and entry.get('database_rows_written_by_the_patch') is False
            and single_player_changed(build)),          # parseClientInput.c carries both changes
            'Metrics build changed a player\'s arrival outside the reviewed mission return patch')
    return changed


def waypoint_changed(build):
    """True only for the reviewed nearest-beacon rule and waypoint record (always on)."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    entry = source.get('contract', {}).get('waypoint')
    changed = (any(name in patched for name in WAYPOINT_SOURCES) or 'waypoint_patch' in source
               or entry is not None)
    nearest = entry.get('nearest_beacon') if isinstance(entry, dict) else None
    record = entry.get('record') if isinstance(entry, dict) else None
    require(not changed or (all(name in patched for name in WAYPOINT_SOURCES)
            and source.get('waypoint_patch') == {
                'path': 'patches/mapserver-single-player/0004-nearest-beacon-has-connections.patch',
                'sha256': WAYPOINT_PATCH}
            and isinstance(nearest, dict) and isinstance(record, dict)
            and (entry.get('environment_variable'), entry.get('disabled_by_default')) == (None, False)
            and nearest.get('function') == 'beaconGetNearestBeaconHelper'
            and nearest.get('left_out') == 'combat_beacons_with_no_ground_and_no_raised_connection_of_their_own'
            and nearest.get('search_radii_changed') is False and nearest.get('beacon_data_changed') is False
            and record.get('function') == 'parseClientInput' and record.get('input') == 'CLIENTINP_REQUEST_WAYPOINT'
            and record.get('record_prefix') == WAYPOINT_PREFIX
            and record.get('fields') == ['map_id', 'from', 'to', 'same_cluster', 'path', 'answer']
            and record.get('lines_per_map_process') == 64
            and record.get('answer_sent_to_the_client_changed') is False
            and entry.get('database_rows_written_by_the_patch') is False
            and mission_return_changed(build)),         # parseClientInput.c carries all three changes
            'Metrics build changed the nearest beacon or the waypoint answer outside the reviewed waypoint patch')
    return changed


def solo_play_changed(build):
    """True only for the reviewed 14.0.20 server patch: three switches (off unless the environment asks) and
    the refusal of an auction request that stores nothing."""
    source = build.get('build_input', {})
    patched = source.get('patched_sha256', {})
    entry = source.get('contract', {}).get('solo_play')
    changed = (any(name in patched for name in SOLO_PLAY_SOURCES) or 'solo_play_patch' in source
               or entry is not None)
    solo = entry.get('solo_task_forces') if isinstance(entry, dict) else None
    team = entry.get('teammates') if isinstance(entry, dict) else None
    size = solo.get('team_size') if isinstance(solo, dict) else None
    scaling = solo.get('scaling') if isinstance(solo, dict) else None
    upkeep = team.get('upkeep') if isinstance(team, dict) else None
    soft = entry.get('soft_development_checks') if isinstance(entry, dict) else None
    auction = entry.get('auction_request') if isinstance(entry, dict) else None
    share = team.get('share_of_a_defeat') if isinstance(team, dict) else None
    accolades = entry.get('store_accolades') if isinstance(entry, dict) else None
    untraded = auction.get('untraded_abort') if isinstance(auction, dict) else None
    respawn = entry.get('respawn_wait') if isinstance(entry, dict) else None
    unearned = entry.get('unearned_powers') if isinstance(entry, dict) else None
    require(not changed or (all(name in patched for name in SOLO_PLAY_SOURCES)
            and source.get('solo_play_patch') == {
                'path': 'patches/mapserver-single-player/0005-solo-play-and-auction-request.patch',
                'sha256': SOLO_PLAY_PATCH}
            and isinstance(size, dict) and isinstance(scaling, dict) and isinstance(upkeep, dict)
            and isinstance(soft, dict) and isinstance(auction, dict)
            and isinstance(share, dict) and isinstance(accolades, dict) and isinstance(untraded, dict)
            and entry.get('environment_variables') == [SOLO_TASK_FORCES_ENV, TEAMMATES_ENV, SOFT_DEVASSERT_ENV, ACCOLADE_POWERS_ENV,
                                                       RESPAWN_WAIT_ENV]
            and respawn == {'variable': RESPAWN_WAIT_ENV, 'value': 'seconds_1_to_86400', 'counted_from': 'EncounterComplete_with_success_after_an_enemy_fell',
                            'held_in': ['EncounterCheckCleanup', 'EncounterStartAuto', 'the_spawn_definitions_own_timer'],
                            'not_touched': ['groups_left_alive', 'groups_that_only_failed', 'groups_of_bystanders', 'groups_that_rolled_empty',
                                            'mission_maps', 'groups_run_by_scripts'],
                            'record_prefix': RESPAWN_PREFIX, 'selftest_variable': RESPAWN_SELFTEST_ENV}
            and unearned == {'rule': 'an_auto_issue_power_whose_condition_asks_the_account_and_that_the_vip_vendor_does_not_hold',
                             'operands': list(ACCOUNT_OPERANDS),
                             'not_given_by': ['character_GrantAutoIssuePowers', 'character_AddRewardPower'],
                             'only_with': 'ARMPORT_POWER_VENDOR',
                             'taken': 'at_every_login_where_the_vip_vendor_is_on', 'lifted_by': ACCOLADE_POWERS_ENV,
                             'selftest_gift_variable': UNEARNED_GIFT_ENV,
                             'client_told_by': 'a_full_power_redefine',
                             'record_prefix': UNEARNED_PREFIX, 'selftest_variable': ACCOLADES_SELFTEST_ENV}
            and entry.get('vendor_second_removal') == {'mark': 'bit_12_of_the_vendor_tokens_value',
                                                       'record': 'ARMPORT_VIP_VENDOR_V1 swept', 'catalogue_powers': VENDOR_POWERS}
            and entry.get('client_patch') == {'path': SOLO_PLAY_CLIENT_PATCH,
                                              'same_lines_of': ['Common/account/AccountData.c', 'Common/entity/character_base.c']}
            and share == {'function': 'rewardTeamMember', 'source': 'REWARDSOURCE_DROP', 'percent_each': 10, 'most_percent': 50,
                          'of': ['experience', 'influence', 'prestige']}
            and accolades.get('switch') == ACCOLADE_POWERS_ENV and accolades.get('badges') == STORE_ACCOLADES
            and accolades.get('without_the_switch') == 'removed_at_login_where_the_vip_vendor_is_on'
            and accolades.get('earned_accolades_kept') is True
            and accolades.get('record_prefix') == ACCOLADES_PREFIX and accolades.get('selftest_variable') == ACCOLADES_SELFTEST_ENV
            and entry.get('vendor_pages') == {'form': 'pictures_in_the_dialog_text', 'columns': 4, 'powers_a_page': 12}
            and untraded == {'function': 'MapHandleXactAuctionFinalize', 'result': 'kXactCmdRes_Waiting', 'told_by': 'sendDialog'}
            and soft.get('function') == 'assertIsDevelopmentMode' and soft.get('other_assertions_changed') is False
            and auction.get('function') == 'VerifyAddInvItem'
            and auction.get('refused_before_the_development_check') == 'stores_nothing_or_both'
            and auction.get('record_prefix') == AUCTION_REQUEST_PREFIX
            and auction.get('accepted_requests_changed') is False
            and entry.get('enabled_value') == '1' and entry.get('disabled_by_default') is True
            and entry.get('client_changed') is True
            and size.get('function') == 'PlayerCantFormTaskForce' and size.get('check_left_out') == 'CANTTF_TEAMTOOSMALL'
            and size.get('other_requirements_changed') is False
            and scaling.get('function') == 'TaskForceIsScalable' and scaling.get('true_for') == 'every_task_force'
            and team.get('recruited_at') == 'the_vip_vendor' and team.get('roles') == list(TEAMMATE_ROLES)
            and team.get('made_by') == 'character_CreateArenaPet'
            and team.get('level') == 'the_heros_combat_level'
            and team.get('roster_kept_in') == 'bits_8_to_11_of_the_vendor_tokens_value'
            and upkeep.get('function') == 'armportTeammatesTick' and upkeep.get('called_from') == 'dbComm'
            and team.get('record_prefix') == TEAMMATE_PREFIX
            and team.get('selftest_variable') == TEAMMATES_SELFTEST_ENV
            and team.get('data_files_changed') is False
            and entry.get('gameplay_decisions_changed_when_unset') is False
            and account_unlock_changed(build)),         # pnpc.c and dbcomm.c carry both patches
            'Metrics build changed task forces or teammates outside the reviewed solo play patch')
    return changed


def solo_play_available():
    """Whether the admitted metrics MapServer reads ARMPORT_SOLO_TASK_FORCES, ARMPORT_TEAMMATES and
    ARMPORT_SOFT_DEVASSERT (and refuses an empty auction request instead of ending)."""
    try:
        _, build, _, _ = load_binding()
        return solo_play_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def account_unlock_available():
    """Whether the admitted metrics MapServer reads ARMPORT_UNLOCK_ALL and ARMPORT_PRIMALIST."""
    try:
        _, build, _, _ = load_binding()
        return account_unlock_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def client_ready_line_available():
    """Whether the admitted metrics MapServer prints ARMPORT_CLIENT_READY_V1 when a character resumes."""
    try:
        _, build, _, _ = load_binding()
        return single_player_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def deferred_load_available():
    """Whether the admitted metrics MapServer can finish a zone load after it is ready."""
    try:
        _, build, _, _ = load_binding()
        return deferred_load_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def physx_cache_available():
    """Whether the admitted metrics MapServer can read cooked meshes back."""
    try:
        _, build, _, _ = load_binding()
        return physx_cache_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def spare_server_changed(build):
    """True only for the reviewed default-off early zone server layer."""
    source = build.get('build_input', {})
    changed = SPARE_HEADER in source.get('patched_sha256', {})
    require(not changed or (source.get('spare_server_patch') == {
                'path': 'patches/mapserver-zone-travel/0001-spare-zone-server.patch', 'sha256': SPARE_PATCH}
            and source.get('contract', {}).get('spare_server', {}).get('disabled_by_default') is True
            and source['contract']['spare_server'].get('gameplay_decisions_changed') is False),
            'Metrics build changed MapServer startup outside the reviewed early zone server layer')
    return changed


def spare_server_available():
    """Whether the admitted metrics MapServer can wait for its map id and cookie."""
    try:
        _, build, _, _ = load_binding()
        return spare_server_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def trusted_bins_available():
    """Whether the admitted metrics MapServer carries the opt-in switch."""
    try:
        _, build, _, _ = load_binding()
        return parser_changed(build)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def verified_previous(path, package):
    return _authenticate(Path(path), package)


def verify_current_map(path, package):
    return _authenticate(Path(path), package)[1]


def producer_matches(producer, historical_sha256):
    """Bind exported compatibility evidence to this runtime's admitted build."""
    if producer.get('mapserver_sha256') == historical_sha256:
        return True
    try:
        value, build, previous, _ = load_binding()
        proof = producer.get(WRAPPER, {})
        return (build['variant'] == 'thor_certified_startup'
            and previous['files']['MapServer.exe']['sha256'] == historical_sha256
            and producer.get('mapserver_sha256') == build['files']['MapServer.exe']['sha256']
            and producer.get('repository_commit') == build['repository_commit']
            and producer.get('run_id') == build['run_id']
            and canonical(proof) == canonical(_proof(value, build, previous)))
    except (OSError, ValueError, KeyError, TypeError):
        return False
