#!/usr/bin/env python3
"""Owned Atlas service and read-only proof of one graphical character save."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import time
import zipfile

import local_login_server as login
import game_device_diagnostic as device
import game_evidence as evidence
import game_map_progress as progress
import atlas_world_assets as world
import character_avatar_assets as avatar
import character_server_data_cache as server_data_cache
import server_cache_package
import server_fx_catalog
import native_character_events as character_events
import external_map_supervisor as external_maps

base, game, dbserver, require = login.base, login.game, login.dbserver, login.require
PROFILE, ACCOUNT = login.PROFILE, login.ACCOUNT
# 0.13.62 (owner, 2026-11-08: "make it so ... I can name them something other
# than Thorhero"; Thor 0.13.61 created the villain Ralakar, which this guest did
# not recognize, so the app never unlocked walking or Save). The one local
# character is the account's container ID 1 under whatever name its player gave
# it. CHARACTER is THORHERO (CI's name) until the session reads the real name
# from SQL: the saved row before Reopen starts Wine, or the row the DbServer
# inserts at Enter Game (bind_character). The opt-in native console producers
# (native_character_events, native_monorail_events) still report only THORHERO,
# so any other name is observed through the stock entity logs.
LEGACY_CHARACTER = 'THORHERO'
CHARACTER = LEGACY_CHARACTER
CHARACTER_BOUND = False
# 0.13.87: the hero of this session is no longer always container 1 of the account. The account can
# hold several heroes; the one that enters the game is the session's (bind_hero), and every check
# that used to say "ID 1" reads this.
HERO_ID = 1


def state_inventory(root):
    """Entry counts of the private state folder by name, with session and cache keys folded to *."""
    counts = {}
    with os.scandir(root) as entries:
        for entry in entries:
            name = re.sub(r'[0-9a-f]{16,}', '*', entry.name)[:64]
            counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:64])


def valid_character_name(name):
    """The game's own player-name rules (validate_name.c ValidateName, MAX_PLAYER_NAME_LEN 20)."""
    return (type(name) is str and 3 <= len(name) <= 20 and all(32 <= ord(c) <= 126 for c in name)
            and name == name.strip() and '  ' not in name)


def reset_character():
    """A new session starts unbound (THORHERO until its SQL row names the character)."""
    global CHARACTER, CHARACTER_BOUND, HERO_ID
    CHARACTER, CHARACTER_BOUND, HERO_ID = LEGACY_CHARACTER, False, 1


def bind_character(name):
    """Fix this session's character name from its SQL row; a session never renames it."""
    global CHARACTER, CHARACTER_BOUND
    require(valid_character_name(name),
            'The character name is not one the game accepts (3-20 letters, spaces or punctuation); '
            'preserve all data and export the report')
    require(not CHARACTER_BOUND or name == CHARACTER,
            'The character name changed during this session; preserve all data and export the report')
    CHARACTER, CHARACTER_BOUND = name, True
    return name


def hero_id(value):
    """A character container ID the database can hold."""
    return type(value) is int and 0 < value <= 2147483647


def bind_hero(name, identifier, *, replace=False):
    """Fix this session's hero (name and container ID) from its SQL row.

    replace: the player chose another hero of the account than the one the launch
    expected, or created one; allowed only before the first connection (the caller checks).
    """
    global CHARACTER_BOUND, HERO_ID
    require(hero_id(identifier), 'The character ID is not one the database holds; preserve all data and export the report')
    require(replace or not CHARACTER_BOUND or identifier == HERO_ID,
            'The character changed during this session; preserve all data and export the report')
    if replace:
        CHARACTER_BOUND = False
    bind_character(name)
    HERO_ID = identifier
    return name


def entity_name_prefix():
    """This character's stock entity-log identity, "Name:COHLOCAL", as an exact regex."""
    return '"' + re.escape(CHARACTER) + ':' + re.escape(ACCOUNT) + '"'


def character_label():
    """The character's name once this session has read it from SQL, else a neutral phrase."""
    return CHARACTER if CHARACTER_BOUND else 'your character'


POLL_SECONDS = 15
# 0.13.94: a hero deleted in the game's character list. The DbServer writes one line to its
# "delete" log before it removes the rows (clientcomm.c handleDeletePlayer); a saved hero that is
# gone is accepted only with that line.
DELETE_RECORD = (r'(?m)^\d{6} \d{2}:\d{2}:\d{2} -?\d+ 127\.0\.0\.1 account "COHLOCAL" deleted '
                 r'"(?P<name>[^"\r\n]{1,64})" \((?P<id>[1-9][0-9]{0,9})\)\s*$')
DELETE_RECORD_SECONDS = 15
DELETED_HEROES_POLICY = 'saved_hero_removed_by_the_dbserver_at_the_character_list_v1'


def delete_records(logs):
    """(character id, name) of every complete line of the DbServer's delete log."""
    found = []
    for name, text in logs:
        if not Path(name).name.casefold().startswith('delete_'):
            continue
        complete = text[:text.rfind('\n') + 1]
        found += [(int(match['id']), match['name']) for match in re.finditer(DELETE_RECORD, complete)]
    return found
# The game's own bound on one account's characters on a shard (AccountData.h MAX_SLOTS_PER_SHARD).
HERO_LIMIT = 36
# 0.13.81: how often the session looks for a zone start request between its inspections.
TRAVEL_REQUEST_SECONDS = 0.5
MAP_STARTUP_SECONDS = 2400
SNAPSHOT_LIMIT = 2 * 1024 * 1024
LOGOUT_RECEIPT_LIMIT = 512
LOGOUT_MAX_AGE_MS = 120000
RELOCATION_MAX_AGE_MS = 600000
SERVER_LOG_FILE_LIMIT = 16 * 1024 * 1024
SERVER_LOG_TOTAL_LIMIT = 64 * 1024 * 1024
SERVER_LOG_COUNT_LIMIT = 128
# entworldcoll.c:GroundHeight uses min(-2000, scene_info.minHeight) as a
# synthetic floor when the downward geometry query misses. Atlas also has
# real interiors below Y=0 (City Hall is around -768). Absolute altitude is
# not ground contact; reject the fallback floor while retaining the existing
# two fresh, stable native observations and the separate physical collision gate.
NATIVE_FALL_FLOOR_Y = -2000.0
FALL_FLOOR_CLEARANCE = 1.0
MANUAL_ATLAS_ENVIRONMENT = 'COH_WINE_DB_MANUAL_ATLAS'
# Every DbServer map start builds its MapServer command with
# WeeklyTFCfg_getCurrentWeek (launchercomm.c:1619), which devasserts when
# server/db/weeklyTF.cfg has no entry. The pinned data has no such file
# (schema receipt: absent_in_pinned_data), so the external-maps DbServer's
# first zone start stopped on a modal assertion (Thor, 0.13.55). One past week
# with no tokens: the lookup succeeds and no -WeeklyTFTokens are passed.
WEEKLY_TF_CONFIG_PATH = 'data/server/db/weeklyTF.cfg'
WEEKLY_TF_CONFIG = 'WeeklyTF\n{\n\tEpochStartTime "2012-01-03" "00:00:00"\n}\n'
MANUAL_ATLAS_ACK = ('COH_WINE_DB_MANUAL_ATLAS=1 active: unused Launcher connection wait skipped; '
                    'manual Atlas launch; ordinary DbServer readiness required')
POWER_DELTA_LIMIT = 128
SAVED_POWER_CHANGES_LISTED = 24     # names in one list of saved_power_changes
BOOST_FIELDS = ('containerid', 'subid', 'powerid', 'idx', 'categoryname',
    'powersetname', 'boostname', 'level', 'numcombines', 'var0', 'var1', 'var2', 'var3',
    'slottedpowerupsmask', *(field for index in range(10)
        for field in (f'powerupslottype{index}', f'powerupslotid{index}')))
BOOST_ZERO_DEFAULT_SOURCE = {
    'Common/container/dbcontainerpack.c': '8b4e5b0a65aac6ad79c088cb4367c47118baf1e771b4fbd24cc2155b3b628ecb',
    'DBServer/src/container_sql.c': 'fdb1c9d3540c0cbb0fb64b219f02fc1a852ce3c1c54255227237788f8bad078f',
    'MapServer/src/container/containerloadsave.c': '53eac63aab1577956d85a7cfacbe55fb63c856f6b185d9cb8e2b985117920aa8',
}
COMMUTER_POWER = 'Temporary_Powers.Day_Job_Powers.Day_Job_Movement_Increase_Lesser'
# These pins describe the stock candidate, never evidence that this session
# actually satisfied its time, material-volume and badge predicates.
STOCK_DAYJOB_NATIVE_INPUTS = {
    'MapServer/src/gameSys/DayJob.c': '0d2aeddac19f1ba1b9e91eb660a5d65537ba9fddb7c84a3fe59fabca194a2330',
    'MapServer/src/entity/character_db.c': '688fa8a8678fa639457752dd2359980d248b4da3a9c2357af27f7bce47627f1d',
    'MapServer/src/container/containercallbacks.c': '56b484eded5a1ac2148369c4fac51084cad6ad9c55de6cfec4cbcb2dda90fb73',
    'MapServer/src/container/containerloadsave.c': '53eac63aab1577956d85a7cfacbe55fb63c856f6b185d9cb8e2b985117920aa8',
}
STOCK_DAYJOB_DATA_INPUTS = {
    'data/defs/generic/jobs.dayjobs': '623310c40fc42f96ed32ade02abe82f04c41ca2399fdccffd19bb0e49202215e',
    'data/defs/powers/temporary_powers_day_job_powers.powers': 'ad89404d95756799f6f7a553e11c365aa5f12ff9f2d4357fcf3f48980a65e406',
}


# The accepted native consumer explicitly excludes this folder before loading
# data. This projection is scoped to those exact already-qualified bytes; a
# different future consumer keeps the complete mirror until separately proved.
SERVER_TEXTURE_EXCLUSION_MAP = 'fea96d0a20f5e245930abd0a97e8cc1da7c4ef4c83ff8a7d5a5c283ba8071363'
SERVER_TEXTURE_EXCLUSION_SOURCE = '2048c22f8380931514cefb429790552295e52dd72e03617973820936e116639d'
# Shared read-only server data (armport/PERFORMANCE-PATH.md, "Shared read-only
# server tree"). file.c addAppropriateDataDirs searches <cwd>/serverdata before
# <cwd>/data once both data/ and tools/ exist; writes still go to data/. With it,
# each MapServer's private tree omits SHARED_SERVER_FOLDERS, and runtime/serverdata
# links one shared tree per data identity (real directories, per-file links,
# read-only directories), used by Atlas and King's Row alike.
# CI: scripts.loc alone passed with no side effects (41636702283). Sharing every
# folder no guest proof reads (41648097743) rebuilt sequencers.bin and 21 power
# and salvage bins on every start, so sequencers and player_library stay private.
SHARED_SERVER_ENV = 'COH_SHARED_SERVER_DATA'
SHARED_SERVER_FOLDERS = frozenset({'accountserver', 'aiscript', 'cloth', 'ent_types', 'fonts', 'fx', 'lods',
                                   'menu', 'scenes', 'scripts', 'scripts.loc', 'shaders', 'sound', 'specs',
                                   'texts'})
# CI-only override: 1 = scripts.loc, 2 = every folder except SERVERDATA_PROBE_KEEP.
SERVERDATA_PROBE_ENV = 'COH_SERVERDATA_PROBE'
SERVERDATA_PROBE_ROOTS = ('scripts.loc',)
# Private roots, folders a guest proof or cache identity reads, natively excluded textures.
SERVERDATA_PROBE_KEEP = frozenset({'bin', 'geobin', 'server', 'defs', 'maps', 'object_library',
                                   'tricks', 'texture_library'})
SHARED_TREE_PREFIX = 'shared-server-data-'
# 0.13.52: runtime/serverdata is a real directory of folder links (one per
# shared folder) instead of one link to the shared tree. The engine checks
# serverdata/ before data/ for every file it has not seen, so each private file
# looked up one at a time (bin, geobin, server: never tree-scanned in the Atlas
# console) first missed there; on the Thor `loading map` took 34-35 s with a cold
# private copy against 29 s on 0.13.49. Linking those private folders here too
# makes the first check hit; writes still land in data/ (the link targets).
# Tree-scanned private folders (defs, maps, object_library, ...) are never linked:
# FolderCacheRequestTree scans every data folder, so they would be listed twice.
SERVERDATA_FIRST_LOOKUP_FOLDERS = ('bin', 'geobin', 'server')
SERVERDATA_FIRST_LOOKUP_ENV = 'COH_SERVERDATA_FIRST_LOOKUP'


def serverdata_first_lookup_enabled():
    """On unless the environment sets it to 0 (CI A/B)."""
    value = os.environ.get(SERVERDATA_FIRST_LOOKUP_ENV, '1')
    require(value in ('0', '1'), SERVERDATA_FIRST_LOOKUP_ENV + ' must be 0 or 1')
    return value == '1'


def serverdata_probe_requested():
    """0 (off), 1 (scripts.loc only) or 2 (every folder no guest proof reads)."""
    value = os.environ.get(SERVERDATA_PROBE_ENV, '')
    require(value in ('', '0', '1', '2'), SERVERDATA_PROBE_ENV + ' must be empty, 0, 1 or 2')
    return int(value or 0)


def shared_server_requested():
    value = os.environ.get(SHARED_SERVER_ENV, '')
    require(value in ('', '0', '1'), SHARED_SERVER_ENV + ' must be empty, 0 or 1')
    return value == '1'


def serverdata_probe_roots(level, source):
    if level == 1:
        return list(SERVERDATA_PROBE_ROOTS)
    with os.scandir(source) as entries:
        names = sorted(entry.name for entry in entries
                       if entry.is_dir(follow_symlinks=False) and entry.name.casefold() not in SERVERDATA_PROBE_KEEP)
    require(0 < len(names) <= 64, 'Wide serverdata probe folder set is empty or oversized')
    return names


def shared_server_selection(source):
    """The shared-tree identity record for this start, or None (private mirror only)."""
    level = serverdata_probe_requested()
    if level:
        return {'format': 1, 'selection': 'ci_probe', 'level': level,
                'shared_top_level': serverdata_probe_roots(level, source)}
    if not shared_server_requested():
        return None
    with os.scandir(source) as entries:
        names = sorted(entry.name for entry in entries
                       if entry.is_dir(follow_symlinks=False) and entry.name.casefold() in SHARED_SERVER_FOLDERS)
    require(len({name.casefold() for name in names}) == len(names), 'Case-conflicting shared server folders')
    if not names:
        return None
    return {'format': 1, 'selection': 'app_default_folders_v1', 'shared_top_level': names}


def LOCAL_CLIENT_LINK_OPTIONS():
    """Keep the single local client's link while it loads the zone.

    On the Thor the ARM64 client's first Atlas load took over two minutes
    without servicing its link (0.13.37 report 2026-10-27); the MapServer
    disconnected it on netlink overflow and the client returned to login.
    The original -notimeout option (svr_init.c) keeps local links through
    overflow/logout timers. Used only for the ARM64 client option.
    """
    return ['-notimeout'] if os.environ.get('COH_CLIENT_ARCH', 'x86') == 'arm64' else []

def server_input_projection(package, mapserver_path=None):
    metrics = None
    if isinstance(package, dict) and 'armport_server_metrics' in package:
        import armport_server_metrics_contract as observer
        require(mapserver_path is not None, 'Metrics input projection requires the actual current PE')
        package, metrics = observer.verified_previous(mapserver_path, package)
    if (not isinstance(package, dict) or package.get('source_commit') != device.SOURCE_COMMIT
            or package.get('files', {}).get('MapServer.exe', {}).get('sha256') != SERVER_TEXTURE_EXCLUSION_MAP):
        return None
    result = {'policy': 'exact_native_excluded_texture_directory_v1',
            'excluded_top_level_directories': ['texture_library'],
            'native_consumer_sha256': SERVER_TEXTURE_EXCLUSION_MAP,
            'native_source_path': 'MapServer/src/svr/svr_init.c',
            'native_source_sha256': SERVER_TEXTURE_EXCLUSION_SOURCE,
            'client_inputs_modified': False, 'native_bytes_changed': False}
    if metrics is not None:
        result.update(native_consumer_sha256=metrics['actual_mapserver_sha256'], native_bytes_changed=True,
            retained_native_source_sha256=SERVER_TEXTURE_EXCLUSION_SOURCE,
            native_source_sha256=metrics['native_changed_source_sha256']['MapServer/src/svr/svr_init.c'],
            armport_server_metrics=metrics)
    return result


def stock_power_delta(previous, current, attributes):
    """Describe a bounded selected-row difference; this cannot accept a save.

    Positive UniqueID, rather than a mutable native packing index, identifies
    each original power. The exact Commuter shape is only a stock-compatible
    candidate: the retained MapServer emits no authoritative DayJob witness.
    """
    result = {'format': 1, 'optional': True, 'status': 'unavailable',
        'save_acceptance_changed': False, 'dayjob_grant_verified': False,
        'login_eligibility_verified': False, 'spatial_predicates_verified': False,
        'badge_predicates_verified': False, 'sql_game_mutations_performed': False}
    fields = set(evidence.SELECTED['powers'])
    if not (type(previous) is list and type(current) is list
            and 0 < len(previous) <= POWER_DELTA_LIMIT and 0 < len(current) <= POWER_DELTA_LIMIT
            and type(attributes) is list and len(attributes) <= 100000):
        return dict(result, reason='Power delta input exceeds the finite typed diagnostic scope')
    names = {}
    for attribute in attributes:
        if not (type(attribute) is dict and type(attribute.get('id')) is int
                and attribute['id'] > 0 and attribute['id'] not in names
                and type(attribute.get('name')) is str and attribute['name'].isascii()
                and 0 < len(attribute['name']) <= 255):
            return dict(result, reason='Attribute mapping is not unique and typed')
        names[attribute['id']] = attribute['name']
    indexes = []
    for rows in (previous, current):
        index = {}
        for row in rows:
            if not (type(row) is dict and set(row) == fields
                    and type(row['containerid']) is int and row['containerid'] == HERO_ID
                    and type(row['uniqueid']) is int and 0 < row['uniqueid'] <= 0x7fffffff
                    and row['uniqueid'] not in index
                    and type(row['subid']) is int and 0 <= row['subid'] < POWER_DELTA_LIMIT
                    and type(row['powerid']) is int and 0 < row['powerid'] <= POWER_DELTA_LIMIT
                    and all(type(row[key]) is int and row[key] in names
                            for key in ('categoryname', 'powersetname', 'powername'))
                    and all(row[key] is None or type(row[key]) is int and 0 <= row[key] <= 0x7fffffff
                            for key in ('powerlevelbought', 'powernumboostsbought',
                                        'powersetlevelbought', 'buildnum'))):
                return dict(result, reason='Power rows lack unique positive identity or typed selected fields')
            index[row['uniqueid']] = row
        indexes.append(index)
    before, after = indexes
    semantic = fields - {'subid', 'powerid'}
    deleted = sorted(set(before) - set(after))
    changed = []
    for uid in sorted(set(before) & set(after)):
        differences = sorted(key for key in semantic if not evidence._same(before[uid][key], after[uid][key]))
        if differences:
            changed.append({'uniqueid': uid, 'changed_fields': differences})
    added = []
    for row in current:
        if row['uniqueid'] not in before:
            added.append({'uniqueid': row['uniqueid'], 'selected_row': row.copy(),
                'resolved_power': '.'.join(names[row[key]] for key in ('categoryname', 'powersetname', 'powername'))})
    contiguous = all(row['subid'] == i and row['powerid'] == i + 1 for i, row in enumerate(current))
    preserved = not deleted and not changed
    result.update(status='observed', before_power_count=len(previous), after_power_count=len(current),
        before_power_rows_sha256=digest_json(previous), after_power_rows_sha256=digest_json(current),
        attribute_mapping_sha256=digest_json(attributes), prior_powers_preserved_by_uniqueid=preserved,
        all_prior_semantic_fields_preserved=preserved, current_native_indexes_contiguous=contiguous,
        deleted_uniqueids=deleted, changed_prior_powers=changed, added_powers=added)
    if (preserved and contiguous and len(added) == 1
            and added[0]['resolved_power'].casefold() == COMMUTER_POWER.casefold()
            and type(added[0]['selected_row']['powerlevelbought']) is int
            and added[0]['selected_row']['powerlevelbought'] == 1
            and all(added[0]['selected_row'][key] is None
                    for key in ('powernumboostsbought', 'powersetlevelbought', 'buildnum'))):
        result.update(stock_compatible_candidate=COMMUTER_POWER,
            stock_candidate_native_source_sha256=STOCK_DAYJOB_NATIVE_INPUTS.copy(),
            stock_candidate_data_source_sha256=STOCK_DAYJOB_DATA_INPUTS.copy(),
            unproved_predicates=['current_login_offline_time_over_120_seconds',
                'live_material_volume_DJ_TrainStation', 'DJ_Commuter_badge_not_owned',
                'native_DayJob_grant_and_current_owner_lifecycle'],
            reason='Exact stock-compatible Commuter addition; no native grant or spatial witness, so strict save verification remains required')
    return result


def saved_power_changes(previous, current, attributes):
    """14.0.22: which powers a session's save no longer has and which are new, against the rows
    read before the login.

    For the host's check of a session whose server was to take powers from a saved hero (CI's
    power that came with the account), and for an exported report after the costume powers of an
    earlier version were taken. A power here is one whole selected row without its two packing
    indexes (subid, powerid: the server numbers its rows anew at every save), so a row whose
    level, build or unique ID changed counts as one power gone and one new. The two hashes are
    those of the baseline's and the save's own power rows (table_sha256). This describes the
    difference; it accepts nothing.
    """
    names = {row.get('id'): row.get('name') for row in attributes if isinstance(row, dict)}
    kept = sorted(set(evidence.SELECTED['powers']) - {'subid', 'powerid'})

    def powers(rows):
        found = {}
        for row in rows:
            key = json.dumps([row.get(field) for field in kept], separators=(',', ':'))
            found.setdefault(key, []).append('.'.join(str(names.get(row.get(field), row.get(field)))
                                                      for field in ('categoryname', 'powersetname', 'powername')))
        return found

    before, after = powers(previous), powers(current)
    removed = sorted(name for key, held in before.items() for name in held[len(after.get(key, ())):])
    added = sorted(name for key, held in after.items() for name in held[len(before.get(key, ())):])
    return {'format': 1, 'rows_before': len(previous), 'rows_after': len(current),
            'before_sha256': digest_json(previous), 'after_sha256': digest_json(current),
            'removed_count': len(removed), 'removed': removed[:SAVED_POWER_CHANGES_LISTED],
            'added_count': len(added), 'added': added[:SAVED_POWER_CHANGES_LISTED],
            'a_power_is': 'one_selected_row_without_its_packing_indexes_subid_and_powerid',
            'sql_game_mutations_performed': False}


def enhancement_semantics(boosts, powers, attributes):
    """Normalize native indexes/defaults; preserve nonzero boost payloads.

    convertPowerBoosts stores the current packed PowerID. Resolve that relation
    through the stable UniqueID before comparing attachments across repacking.
    Inventory index and slotted enhancement index remain exact.
    The pinned PACKTYPE_INT/FLOAT serializer omits zeros; the SQL reader skips
    both NULL and zero. Those known numeric payload defaults alone are equal.
    Required attribute IDs, attachment identity and every raw row are retained.
    This bounded current-character scope covers 128 powers, six slots per
    power, and 70 inventory slots; it does not qualify larger endgame profiles
    or independently authorize loot, equipping, combining or enhancement loss.
    """
    require(type(boosts) is list and len(boosts) <= 6010
            and type(powers) is list and 0 < len(powers) <= POWER_DELTA_LIMIT,
            'Enhancement/power inventory exceeds bounded preservation scope')
    known = {row['id'] for row in attributes}
    ids, unique = {}, set()
    for row in powers:
        pid, uid = row.get('powerid'), row.get('uniqueid')
        require(type(pid) is int and 0 < pid <= POWER_DELTA_LIMIT and pid not in ids
                and type(uid) is int and 0 < uid <= 0x7fffffff and uid not in unique,
                'Enhancement attachment has ambiguous power identity')
        ids[pid] = {key: row[key] for key in ('uniqueid', 'buildnum', 'categoryname', 'powersetname', 'powername')}
        unique.add(uid)
    result, subids, locations = [], set(), set()
    for row in boosts:
        require(type(row) is dict and set(row) == set(BOOST_FIELDS)
                and type(row['containerid']) is int and row['containerid'] == HERO_ID
                and type(row['subid']) is int and 0 <= row['subid'] < 6010
                and row['subid'] not in subids and type(row['powerid']) is int,
                'Incomplete, duplicate or foreign enhancement row')
        subids.add(row['subid'])
        index = 0 if row['idx'] is None else row['idx']
        require(type(index) is int and index >= 0, 'Invalid enhancement slot index')
        if row['powerid'] == -1:
            require(index < 70, 'Inventory enhancement slot exceeds native bound')
            location = {'inventory_index': index}
        else:
            require(row['powerid'] in ids and index < 6, 'Enhancement has no exact power/slot relation')
            location = {'power': ids[row['powerid']], 'slot_index': index}
        key = digest_json(location)
        require(key not in locations, 'Duplicate enhancement attachment')
        locations.add(key)
        payload = {key: row[key] for key in BOOST_FIELDS[4:]}
        for key, value in payload.items():
            if key in ('categoryname', 'powersetname', 'boostname'):
                require(type(value) is int and value > 0 and value in known,
                        'Enhancement attribute is absent from authenticated mapping')
            elif key in ('var0', 'var1', 'var2', 'var3'):
                require(value is None or type(value) in (int, float) and math.isfinite(value),
                        'Enhancement floating value is invalid')
                if value is None or value == 0:
                    payload[key] = 0.0
            else:
                require(value is None or type(value) is int and 0 <= value <= 0x7fffffff,
                        'Enhancement integer value is invalid')
                if value is None:
                    payload[key] = 0
        result.append({'location': location, 'payload': payload})
    return sorted(result, key=digest_json)


SHARED_HEAP_ENVIRONMENT = 'COH_SHARED_HEAP'
# Stock MapServer shared memory (SharedMemory.c, SharedHeap.c): the first map
# server parses the shared definitions into named mappings at 0x80000000 and
# later ones map them read-only instead of parsing. Off on the device until
# measured; the native code falls back to private memory when it cannot map.
SHARED_HEAP_LINES = (
    ('disabled_by_option', 'Not using shared memory due to -nosharedmemory'),
    ('reserve_started', 'reserving shared heap space...'),
    ('first_caller', 'initSharedHeapMemoryManager: SMAR_FirstCaller'),
    ('heap_disabled', 'Shared heap disabled: '),
    ('address_outside_space', 'Program address space does not include our desired address'),
    ('address_not_free', 'Our desired address is not free in this process space'),
    ('manager_unavailable', 'Error acquiring shared memory for the memory manager'),
)
# loadend_printf appends the outcome to the "reserving" line, but anything the
# reservation prints itself (the first caller announces SMAR_FirstCaller) moves
# it to a later line, so the outcome is searched in a window after the marker.
SHARED_HEAP_OUTCOME_WINDOW = 4096
SHARED_HEAP_RESERVED = re.compile(r'\breserved (\d{1,6}) MB')
SHARED_HEAP_FAILED = 'failed: no shared heap'


def shared_heap_requested():
    return os.environ.get(SHARED_HEAP_ENVIRONMENT) == '1'


# 0.13.75: cooked collision meshes (patches/mapserver-physx-cache). A zone server cooked
# every collision mesh of its zone at every start (2,265 meshes and 16.6 s of a 50.8 s Atlas
# start in CI run 44398992652; 10.3 s on the Thor in 0.13.73). With ARMPORT_PHYSX_CACHE=<file>
# the admitted server reads a mesh cooked at an earlier start back and cooks only what the
# file does not hold. One file per server build, shared by every zone.
PHYSX_CACHE_ENVIRONMENT = 'COH_PHYSX_CACHE'
PHYSX_CACHE_VARIABLE = 'ARMPORT_PHYSX_CACHE'
PHYSX_CACHE_FOLDER = 'physx-cooked'


def physx_cache_requested():
    return os.environ.get(PHYSX_CACHE_ENVIRONMENT) == '1'


# 0.13.81 (patches/mapserver-deferred-load): a zone server reads its beacon file and starts PhysX
# after "Server ready", while the client loads the zone. Thor 0.13.79: 4.7 s and 1.5 s of the
# 18.8 s a spare zone server loads before a trip's client may connect, and the client then loads
# for about 8 s during which the server waits. Opt-in; only the Fast server has the switch.
DEFER_ZONE_LOADS_ENVIRONMENT = 'COH_DEFER_ZONE_LOADS'
DEFER_ZONE_LOADS_VARIABLE = 'ARMPORT_DEFER_ZONE_LOADS'


def defer_zone_loads_requested():
    return os.environ.get(DEFER_ZONE_LOADS_ENVIRONMENT) == '1'


# 0.13.79 (roadmap phase 3, item 1): emulator settings for the zone servers only. FEX 2510 ran on
# its defaults. On the Thor (0.13.78) a zone start is 44 s and a spare's hand-over 17-20 s of
# x86 code that reads no source folders any more: definitions, group files, beacons. Wine's
# WoW64 FEX module reads FEX_* from the process environment (Source/Windows/WOW64/Module.cpp,
# BTCpuProcessInit -> FEX::Config::LoadConfig(..., _environ, ...) at 320c5f18).
#   tso: x86 store ordering is not emulated for the code of MapServer.exe itself; every other
#        module (Wine's DLLs, the PhysX DLLs) keeps it (ExtendedVolatileMetadata, a module name
#        alone "disables TSO in the module"; the name is the mapped file's base name).
#   x87: x87 arithmetic in 64 bits instead of 80 bits in software (X87ReducedPrecision).
# COH_SERVER_EMULATION is a comma-separated list of these names; anything else is ignored and
# recorded. The DbServer, the launcher and the client never get these variables.
SERVER_EMULATION_ENVIRONMENT = 'COH_SERVER_EMULATION'
SERVER_EMULATION_SETTINGS = {
    'tso': ('FEX_EXTENDEDVOLATILEMETADATA', 'MapServer.exe:mapserver.exe:MAPSERVER.EXE'),
    'x87': ('FEX_X87REDUCEDPRECISION', '1'),
}


def server_emulation_requested():
    """(known setting names in table order, the other tokens) from COH_SERVER_EMULATION."""
    tokens = [token.strip() for token in os.environ.get(SERVER_EMULATION_ENVIRONMENT, '').split(',')]
    tokens = [token for token in tokens if token]
    return ([name for name in SERVER_EMULATION_SETTINGS if name in tokens],
            sorted({token[:24] for token in tokens if token not in SERVER_EMULATION_SETTINGS})[:8])


def apply_server_emulation(environment):
    """Set the requested emulator variables in one zone server's environment; the report section.

    The variables are removed first, so nothing inherited reaches a zone server unrequested.
    """
    for variable, _ in SERVER_EMULATION_SETTINGS.values():
        environment.pop(variable, None)
    requested, ignored = server_emulation_requested()
    applied = {}
    for name in requested:
        variable, value = SERVER_EMULATION_SETTINGS[name]
        environment[variable] = applied[variable] = value
    return {'format': 1, 'requested': requested, 'ignored': ignored, 'environment': applied,
            'scope': 'zone_servers_only', 'is_success_proof': False}


def physx_cache_file(root, mapserver_sha256):
    """The cooked mesh file for one MapServer build under the workspace, its folder made private."""
    require(isinstance(mapserver_sha256, str) and re.fullmatch(r'[0-9a-f]{64}', mapserver_sha256) is not None,
            'MapServer identity for the cooked mesh file is not a SHA-256')
    folder = Path(root) / PHYSX_CACHE_FOLDER
    require(not folder.is_symlink(), 'Cooked mesh folder is a link')
    base.private_dir(folder)
    path = folder / ('meshes-' + mapserver_sha256[:24] + '.bin')
    require(not path.is_symlink() and (not path.exists() or path.is_file()), 'Cooked mesh file is not a plain file')
    return path


def mapserver_memory_arguments():
    """['-nosharedmemory'] unless the shared-memory experiment is requested."""
    return [] if shared_heap_requested() else ['-nosharedmemory']


QUICK_START_ENVIRONMENT = 'COH_SERVER_QUICK_START'
QUICK_START_CONFIG = 'armport-svrconfig.txt'
# Two stock developer switches, read by serverStateLoad() (cmdserver.c) from the file that
# -svrconfig names, before the sequencers load (svr_init.c, serverStateInit):
#   quickLoadAnims 1: seqInitializePostLoad() no longer attaches every animation of every
#     sequencer at start (seqload.c); a move's animation is attached when an entity first
#     uses it (seqsequence.c, seqskeleton.c: "dev mode don't preload anims"). Thor 0.13.73:
#     this step was 64.6 s of a 148 s zone server start (CI: 39.7 of 92.8 s).
#   nofilechangecheck_server 1: no look-up of a source file's date each time a sequencer,
#     animation, FX or behaviour is asked for (seqload.c, animtrack.c, fxinfo.c, fxbhvr.c).
#     The installed data never changes while a server runs.
# The first-use attach runs only in a development-mode server whose sequencers are not in
# shared memory (isDevelopmentMode() && !isSharedMemory()), while the start-up attach is
# skipped whenever the switch is set. Both servers this app ships are OptDebug builds (not
# FINAL) without ./piggs/texts.pigg, which is development mode; the shared-memory
# experiment (COH_SHARED_HEAP) puts sequencers in shared memory, so the config is not used
# with it.
QUICK_START_COMMANDS = ('nofilechangecheck_server 1', 'quickLoadAnims 1')


def server_quick_start_requested():
    return os.environ.get(QUICK_START_ENVIRONMENT) == '1' and not shared_heap_requested()


def mapserver_quick_start_arguments(folder):
    """['-svrconfig', <file>] with the file written in `folder`, or [] when not requested."""
    if not server_quick_start_requested():
        return []
    path = Path(folder) / QUICK_START_CONFIG
    text = ''.join(command + '\n' for command in QUICK_START_COMMANDS)
    require(not path.is_symlink(), 'Server config is a link')
    if not path.is_file() or path.read_bytes() != text.encode():
        base.private_write(path, text)
    windows = base.windows_path(path)
    # svr_init.c copies nothing: the path is argv itself, opened through fileOpen (MAX_PATH).
    require(len(windows) < 240 and ' ' not in windows, 'Server config path is unusable')
    return ['-svrconfig', windows]


def server_quick_start_record():
    return {'format': 1, 'requested': server_quick_start_requested(),
            'refused_with_shared_memory': os.environ.get(QUICK_START_ENVIRONMENT) == '1' and shared_heap_requested(),
            'environment_variable': QUICK_START_ENVIRONMENT, 'config': QUICK_START_CONFIG,
            'commands': list(QUICK_START_COMMANDS) if server_quick_start_requested() else []}


def console_excerpt_line(line, limit=160):
    return ''.join(c if ' ' <= c <= '~' else '?' for c in line.strip())[:limit]


def shared_heap_console(text):
    """Bounded evidence of the native shared-memory decision in one MapServer console."""
    head = text[:1024 * 1024]
    found = {name: head.count(marker) for name, marker in SHARED_HEAP_LINES}
    marker = head.find('reserving shared heap space...')
    window = head[marker:marker + SHARED_HEAP_OUTCOME_WINDOW] if marker >= 0 else ''
    reserved = SHARED_HEAP_RESERVED.search(window)
    failed = window.find(SHARED_HEAP_FAILED)
    if reserved and 0 <= failed < reserved.start():
        reserved = None
    found['heap_reserved'] = 1 if reserved else 0
    found['heap_unavailable'] = 1 if failed >= 0 and not reserved else 0
    reasons = [console_excerpt_line(line.split('Shared heap disabled: ', 1)[1], 120)
               for line in head.splitlines() if 'Shared heap disabled: ' in line][:3]
    excerpt = [console_excerpt_line(line) for line in window.splitlines()[:6]]
    return {'format': 2, 'requested': shared_heap_requested(), 'lines': found,
            'reserved_mib': int(reserved.group(1)) if reserved else None,
            'disabled_reasons': reasons, 'excerpt': excerpt,
            'shared_heap_active': found['heap_reserved'] == 1 and not any(
                found[name] for name in ('disabled_by_option', 'heap_disabled', 'address_outside_space',
                                         'address_not_free', 'manager_unavailable'))}


PROGRESS_POLICY = 'arm64_native_gameplay_progress_v1'
PROGRESS_ENTS_FIELDS = frozenset({'level', 'experiencepoints', 'influencepoints', 'logincount'})
MAX_INTERNAL_LEVEL = 49
# Training assigns at most three enhancement slots per level (stock schedule).
SLOTS_PER_LEVEL = 3


def gameplay_progress(previous, current, attributes, purchases):
    """ARM64: classify a reopen's saved changes as ordinary native play, or say why not.

    Each accepted kind of change is one stock play makes on its own; the narrow
    verifiers above accept them one at a time, ordinary play combines them
    (Thor 0.13.53: training, a Day Job grant and experience in one session; the
    grant's expiry and the auto-set normalization in the next):

    - experience (never lower), influence, login count;
    - a trained level, never lower, with exactly the stock BuyPower records of
      the powers bought at the new levels (at most one per level gained), the
      automatic Inherent powers available by then, and slots bought (at most
      three per level gained);
    - temporary powers granted or expired;
    - the stock auto-set PowerSetLevelBought normalization of Inherent rows.

    ents2, costume parts and every other selected field stay exact, and no
    other prior power may disappear or change. Enhancements keep their own
    preservation check. This reads SQL rows and logs only.
    """
    result = {'format': 1, 'policy': PROGRESS_POLICY, 'accepted': False,
              'sql_game_mutations_performed': False, 'native_award_causality_verified': False}

    def refuse(reason):
        return dict(result, reason=reason)

    if not (type(previous) is dict and type(current) is dict
            and set(previous) == set(current) == set(evidence.SELECTED)):
        return refuse('selected_tables')
    for table in evidence.SELECTED:
        if table not in ('ents', 'powers') and not evidence._same(previous[table], current[table]):
            return refuse('changed_' + table)
    if not (type(previous['ents']) is list and type(current['ents']) is list
            and len(previous['ents']) == len(current['ents']) == 1):
        return refuse('ents_rows')
    before, after = previous['ents'][0], current['ents'][0]
    if type(before) is not dict or type(after) is not dict or set(before) != set(after):
        return refuse('ents_fields')
    if any(not evidence._same(before[key], after[key]) for key in before if key not in PROGRESS_ENTS_FIELDS):
        return refuse('ents_identity')
    values = {}
    for key in ('level', 'experiencepoints', 'influencepoints', 'logincount'):
        pair = []
        for row in (before, after):
            value = row.get(key)
            value = 0 if value is None else value
            if type(value) is not int or not 0 <= value <= 0x7fffffff:
                return refuse('ents_value_' + key)
            pair.append(value)
        values[key] = pair
    (level0, level1), (xp0, xp1) = values['level'], values['experiencepoints']
    if not level0 <= level1 <= MAX_INTERNAL_LEVEL:
        return refuse('level')
    if xp1 < xp0:
        return refuse('experience_decreased')
    if values['logincount'][1] < values['logincount'][0]:
        return refuse('logincount')
    delta = stock_power_delta(previous['powers'], current['powers'], attributes)
    if delta.get('status') != 'observed' or delta.get('current_native_indexes_contiguous') is not True:
        return refuse('power_rows')
    names = {item['id']: item['name'] for item in attributes}

    def resolve(row):
        return '.'.join(names[row[key]] for key in ('categoryname', 'powersetname', 'powername'))

    prior = {row['uniqueid']: row for row in previous['powers']}
    saved = {row['uniqueid']: row for row in current['powers']}
    expired = []
    for uid in delta['deleted_uniqueids']:
        power = resolve(prior[uid])
        if not power.casefold().startswith('temporary_powers.'):
            return refuse('prior_power_removed')
        expired.append({'uniqueid': uid, 'power': power})
    normalized, slots = [], 0
    for change in delta['changed_prior_powers']:
        uid, fields = change['uniqueid'], set(change['changed_fields'])
        old, new = prior[uid], saved[uid]
        if not fields <= {'powersetlevelbought', 'powernumboostsbought'}:
            return refuse('prior_power_changed')
        if 'powersetlevelbought' in fields:
            value, was = new['powersetlevelbought'], old['powersetlevelbought'] or 0
            if (not resolve(new).casefold().startswith('inherent.') or type(value) is not int
                    or not was <= value <= level1):
                return refuse('prior_power_set_level')
            normalized.append(uid)
        if 'powernumboostsbought' in fields:
            value, was = new['powernumboostsbought'] or 0, old['powernumboostsbought'] or 0
            if level1 == level0 or value < was:
                return refuse('prior_power_slots')
            slots += value - was
    if slots > SLOTS_PER_LEVEL * (level1 - level0):
        return refuse('slots_exceed_levels')
    granted, automatic, purchased = [], [], []
    owned = {(row['categoryname'], row['powersetname']) for row in previous['powers']}
    for item in delta['added_powers']:
        row, power = item['selected_row'], item['resolved_power']
        folded, bought = power.casefold(), row['powerlevelbought'] or 0
        if folded.startswith('temporary_powers.'):
            granted.append(power)
        elif folded.startswith('inherent.') and bought <= level1:
            automatic.append(power)
        elif (level0 < bought <= level1 and not row['powernumboostsbought'] and not row['buildnum']
              and ((row['categoryname'], row['powersetname']) in owned or folded.startswith('pool.'))):
            purchased.append({'power': power, 'internal_level': bought})
        else:
            return refuse('added_power_unclassified')
    if len(purchased) > level1 - level0:
        return refuse('purchases_exceed_levels')
    if type(purchases) is not list:
        return refuse('purchase_records_unavailable')
    expected = sorted((item['power'].casefold(), item['internal_level'] + 1) for item in purchased)
    observed = sorted((record['power'].casefold(), record['displayed_level']) for record in purchases)
    if expected != observed:
        return refuse('purchases_differ_from_native_records')
    return dict(result, accepted=True, reason=None,
        internal_level=[level0, level1], experience=[xp0, xp1], influence=values['influencepoints'],
        purchased_powers=purchased, native_purchase_records=purchases, automatic_powers=sorted(automatic),
        granted_temporary_powers=sorted(granted), expired_temporary_powers=expired,
        normalized_set_level_uniqueids=sorted(normalized), slots_bought=slots,
        before_power_rows_sha256=delta['before_power_rows_sha256'],
        saved_power_rows_sha256=delta['after_power_rows_sha256'])


def additive_inventory_enhancements(previous, current, attributes):
    """Describe only new, unmodified inventory rows after semantic validation.

    Existing attachments/payloads remain exact. This observes committed SQL,
    not a particular loot event. Reward.c clamps the displayed award level to
    1..MAX_PLAYER_SECURITY_LEVEL+3 (50+3) and stores level-1; character_AddBoost
    supplies zero combines, vars and powerup slots for a fresh award.
    """
    before = {digest_json(row['location']): row for row in previous}
    after = {digest_json(row['location']): row for row in current}
    if (len(before) != len(previous) or len(after) != len(current)
            or any(key not in after or not evidence._same(row, after[key])
                   for key, row in before.items())):
        return None
    added = [row for key, row in after.items() if key not in before]
    if not 1 <= len(added) <= 70:
        return None
    names = {row['id']: row['name'] for row in attributes}
    result = []
    for row in added:
        location, payload = row['location'], row['payload']
        if (set(location) != {'inventory_index'}
                or type(location['inventory_index']) is not int
                or not 0 <= location['inventory_index'] < 70
                or type(payload['level']) is not int or not 0 <= payload['level'] <= 52
                or any(payload[key] != 0 for key in BOOST_FIELDS[8:])):
            return None
        path = '.'.join(names[payload[key]] for key in ('categoryname', 'powersetname', 'boostname'))
        if re.fullmatch(r'(?i:Boosts)\.[A-Za-z0-9_]{1,120}\.[A-Za-z0-9_]{1,120}', path) is None:
            return None
        result.append({'inventory_index': location['inventory_index'], 'resolved_power': path,
                       'level': payload['level'], 'semantic_sha256': digest_json(row)})
    return sorted(result, key=lambda row: row['inventory_index'])


def observed_inventory_boost_definitions(server, additions, map_id):
    """Check added power names against bounded current readonly input leaves.

    Reuse the source-root identities from server preparation. Runtime definitions
    must be direct links into those readonly input roots. Root identities do not
    prove a leaf's bytes are unchanged since preparation; the returned hashes
    describe this observation only. No native effect or loot cause is inferred.
    """
    require(1 <= len(additions) <= 70, 'Enhancement addition count exceeds inventory bound')
    require(server.ctx.report.get('client_worktree', {}).get('imported_inputs_readonly') is True,
            'Enhancement definitions have no readonly input receipt')
    roots = (server.owner.work.resolve(strict=True), server.owner.args.game_data.resolve(strict=True))
    expected_roots = getattr(server, 'server_data_identity', {}).get('source_roots')
    require(expected_roots == [{'path': str(root),
                'identity': server_data_cache.fingerprint(root, directory=True)} for root in roots],
            'Enhancement definition input root changed after preparation')
    runtime = (getattr(server, 'kings_row_runtime', None) if map_id == 5
               else getattr(server, 'atlas_map_runtime', None) or server.runtime)
    require(runtime is not None, 'Enhancement definitions have no owned map runtime')
    observations, definitions = {}, {}

    def parents(path, root):
        parent = path.parent
        while True:
            info = parent.lstat()
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid(),
                    'Enhancement definition parent is linked or unowned')
            identity = server_fx_catalog._unchanged_leaf(info)
            require(parent not in observations or observations[parent] == identity,
                    'Enhancement definition parent changed during observation')
            observations[parent] = identity
            if parent == root:
                break
            require(root in parent.parents, 'Enhancement definition escaped its prepared root')
            parent = parent.parent

    for addition in additions:
        path = addition['resolved_power']
        require(re.fullmatch(r'(?i:Boosts)\.[A-Za-z0-9_]{1,120}\.[A-Za-z0-9_]{1,120}', path) is not None,
                'Enhancement definition name is invalid')
        if path.casefold() in definitions:
            continue
        server.ctx.check()
        relative = 'data/defs/powers/boosts_' + path.split('.')[1].lower() + '.powers'
        link = runtime / relative
        parents(link, runtime)
        info = link.lstat()
        require(stat.S_ISLNK(info.st_mode) and info.st_uid == os.geteuid(),
                'Enhancement definition is not an owned readonly input link')
        observations[link] = server_fx_catalog._unchanged_leaf(info)
        source = Path(os.readlink(link))
        require(source.is_absolute() and '..' not in source.parts,
                'Enhancement definition link is not an absolute input path')
        root = next((root for root in roots if root in source.parents), None)
        require(root is not None, 'Enhancement definition escaped authenticated input roots')
        parents(source, root)
        leaf = source.lstat()
        require(stat.S_ISREG(leaf.st_mode) and leaf.st_nlink == 1
                and leaf.st_uid == os.geteuid() and not leaf.st_mode & 0o222
                and 0 < leaf.st_size <= 65536,
                'Enhancement definition is not a bounded readonly current input')
        observations[source] = server_fx_catalog._unchanged_leaf(leaf)
        descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            require(server_fx_catalog._unchanged_leaf(os.fstat(descriptor)) == observations[source],
                    'Enhancement definition changed before read')
            with os.fdopen(descriptor, 'rb', closefd=False) as handle:
                raw = handle.read(65537)
            require(len(raw) == leaf.st_size
                    and server_fx_catalog._unchanged_leaf(os.fstat(descriptor)) == observations[source],
                    'Enhancement definition changed during read')
        finally:
            os.close(descriptor)
        # The qualified stock corpus has exactly one top-level Power per file.
        # Do not accept a comment or nested AttribMod Type as a power identity.
        text = re.sub(r'//[^\r\n]*', '', raw.decode('utf-8')).strip()
        depth, types = 0, []
        for line in re.sub(r'"(?:[^"\\]|\\.)*"', '""', text).splitlines():
            if depth == 1 and re.match(r'^\s*Type\s+', line):
                types.append(line.strip())
            depth += line.count('{') - line.count('}')
            require(depth >= 0, 'Malformed enhancement definition nesting')
        require(re.match(r'^Power\s+' + re.escape(path) + r'\s*\{', text, re.I) is not None
                and len(re.findall(r'^\s*Power\s+', text, re.M)) == 1
                and len(types) == 1 and re.fullmatch(r'Type\s+kBoost', types[0])
                and depth == 0 and text.endswith('}'),
                'Enhancement path is absent from its observed kBoost definition')
        definitions[path.casefold()] = {'path': relative, 'sha256': hashlib.sha256(raw).hexdigest(),
                                       'bytes': len(raw)}
    require(all(server_fx_catalog._unchanged_leaf(path.lstat()) == identity
                for path, identity in observations.items()),
            'Enhancement definition or ancestor changed during observation')
    require(expected_roots == [{'path': str(root),
                'identity': server_data_cache.fingerprint(root, directory=True)} for root in roots],
            'Enhancement definition input root changed during observation')
    return definitions


def native_producer_matches(producer):
    if not isinstance(producer, dict):
        return False
    if producer.get('mapserver_sha256') == SERVER_TEXTURE_EXCLUSION_MAP:
        return True
    if 'armport_server_metrics' not in producer:
        return False
    import armport_server_metrics_contract as metrics
    return metrics.producer_matches(producer, SERVER_TEXTURE_EXCLUSION_MAP)


def stock_power_preservation(previous, current, attributes, *, native_sha256, data_sha256, native_producer=None):
    """Preserve permanent powers while recognizing one stock temporary lifecycle.

    Native packing row numbers are not power identity. Commuter is explicitly
    deletable and finite-lived in the authenticated stock definition. Observing
    its addition/expiry is not independent proof of DayJob grant eligibility.
    Unknown temporary powers and every changed/lost permanent power fail closed.
    """
    compatible = native_sha256 == SERVER_TEXTURE_EXCLUSION_MAP or (
        native_producer_matches(native_producer) and native_producer.get('mapserver_sha256') == native_sha256)
    if not compatible or data_sha256 != STOCK_DAYJOB_DATA_INPUTS:
        return None
    delta = stock_power_delta(previous, current, attributes)
    if (delta.get('status') != 'observed' or delta.get('current_native_indexes_contiguous') is not True
            or delta['changed_prior_powers']):
        return None
    names = {row['id']: row['name'].casefold() for row in attributes}
    def temporary(row):
        return ('.'.join(names[row[key]] for key in ('categoryname', 'powersetname', 'powername'))
                == COMMUTER_POWER.casefold()
            and (row['powerlevelbought'] is None or type(row['powerlevelbought']) is int
                 and 0 <= row['powerlevelbought'] <= 49)
            and all(row[key] is None for key in ('powernumboostsbought', 'powersetlevelbought', 'buildnum')))
    before = {row['uniqueid']: row for row in previous}
    after = {row['uniqueid']: row for row in current}
    removed = [before[uid] for uid in delta['deleted_uniqueids']]
    added = [item['selected_row'] for item in delta['added_powers']]
    if (len(removed) + len(added) > 1 or any(not temporary(row) for row in removed + added)
            or any(sum(temporary(row) for row in rows) > 1 for rows in (previous, current))):
        return None
    return {'format': 1, 'verified': True,
        'scope': 'permanent_power_identity_and_authentic_stock_temporary_lifecycle',
        'before_power_rows_sha256': digest_json(previous), 'saved_power_rows_sha256': digest_json(current),
        'permanent_powers_preserved': True, 'packing_indexes_reserialized': True,
        'temporary_power': COMMUTER_POWER if removed or added else None,
        'temporary_lifecycle': 'added' if added else 'removed' if removed else 'unchanged',
        'dayjob_grant_verified': False, 'login_eligibility_verified': False,
        'spatial_predicates_verified': False, 'badge_predicates_verified': False,
        'native_mapserver_sha256': native_sha256, 'definition_sha256': data_sha256.copy(),
        'native_source_sha256': STOCK_DAYJOB_NATIVE_INPUTS.copy(),
        'added_uniqueids': [row['uniqueid'] for row in added],
        'removed_uniqueids': [row['uniqueid'] for row in removed],
        'sql_game_mutations_performed': False}


def manual_atlas_wait_contract():
    return {'environment_variable': MANUAL_ATLAS_ENVIRONMENT, 'enabled_value': '1',
        'disabled_by_default': True, 'startup_acknowledgement': MANUAL_ATLAS_ACK,
        'required_native_configuration': {'start_static': 0, 'fake_auth': True,
            'auth_server_present': False, 'queue_server': False, 'use_logserver': 0,
            'launcher_count': 0, 'launchers_connecting': False,
            'COH_WINE_DB_FIXED_INPUTS': '1', 'COH_WINE_DB_LOOPBACK_ONLY': '1'},
        'activation': 'after_launcher_listener_before_connection_wait',
        'skipped_operation': 'unused_launcher_connection_wait_only',
        'original_minimum_wait_seconds': 15,
        'preserved': ['launcher_listener', 'server_auto_start', 'static_map_list_initialization',
            'remaining_db_init', 'sql_fifo_finish', 'dispatch_main_loop', 'mapserver_readiness'],
        'invalid_request': 'exit_2_before_launcher_wait', 'android_execution_validated': False}



STARTUP_BUNDLE_ROLE = 'manual_atlas_dbserver_startup_bundle'
STARTUP_BUNDLE_BASE_EXECUTABLE = {'bytes': 1663488,
    'sha256': '539afab70c6d57aef4b2230e607e218c7a77d31de7ad10ad89f0253f5c1a09d3'}
STARTUP_BUNDLE_BASE_BUILD_INPUT_SHA256 = '12f42bdb973c2f5712408f7717bee631e23c9cf73e1e38b2f2be4d2cb943a9c2'


def startup_bundle_save_contract():
    return {'provider': 'PostgreSQL', 'table_type': 'TT_SUBCONTAINER',
        'scope': 'cancelled_provisional_child_INSERT_only',
        'match': 'next_command_with_identical_table_pointer_and_SubId_is_DELETE',
        'retained': ['matched_DELETE', 'all_other_row_commands', 'all_column_updates',
            'DELETE_then_INSERT_order', 'SQL_Server_provider', 'parent_container_inserts',
            'FIFO_transaction_commit_before_completion', 'save_ACK_after_SQL_completion',
            'permanent_failure_rollback_and_exit_without_ACK'],
        'ignored_SQL_failures': False, 'UPSERT': False, 'schema_migration': False,
        'profile_reset': False, 'android_execution_validated': False}


def startup_bundle_build_input(build_input):
    """Bind the new row-emitter layer to the exact retained native ancestry."""
    require(digest_json(build_input) == STARTUP_BUNDLE_BASE_BUILD_INPUT_SHA256,
            'Startup bundle changed the retained manual Atlas build input')
    return {'format': 1, 'build_role': STARTUP_BUNDLE_ROLE,
        'source_commit': build_input['source_commit'],
        'base_startup_build_input_canonical_sha256': digest_json(build_input),
        'patch': 'patches/startup-bundle/0001-pg-cancelled-child-insert.patch',
        'patch_sha256': '36ee0b86fad6207166b6a46a6334b0e9846f90d81140fec49dc187d2fb45a600',
        'source_sha256': {'DBServer/src/container_sql.c':
            build_input['base_wine_build_input']['postgresql_build_input']['patched_sha256']['DBServer/src/container_sql.c']},
        'patched_sha256': {'DBServer/src/container_sql.c':
            '0becda9957c9cbe35b11fa28d4c62ad63af5f08faf492bd0013746dadfbec4fc'},
        'unchanged_merger_sha256': '45849f2b9c2ff92db6aadb6e6dcbcfe412b55f57971647e49dbec4ff486e307e',
        'built_target': 'DbServer', 'configuration': 'OptDebug', 'architecture': 'Win32',
        'postgresql_persistence_fixture': False, 'save_contract': startup_bundle_save_contract(),
        'runtime_validation': 'unverified'}



LEVELUP_UI_REPAIR_ROLE = 'manual_atlas_dbserver_levelup_ui_repair'
LEVELUP_UI_REPAIR_BASE_EXECUTABLE = {'bytes': 1664000, 'sha256': 'baf97a253ddccf29575801f66ef56cb7ce75f168062bb0c4ffef796b419c2029'}
LEVELUP_UI_REPAIR_BASE_BUNDLE_SHA256 = '3c8e2fb700eeb086edd96bc28fec274e0a87d44c1d033f5a3141ccbc287c850a'


def levelup_ui_repair_build_input(build_input, bundle):
    """Require the complete current read layer above both frozen save producers."""
    require(digest_json(build_input) == STARTUP_BUNDLE_BASE_BUILD_INPUT_SHA256
            and digest_json(bundle) == LEVELUP_UI_REPAIR_BASE_BUNDLE_SHA256
            and bundle == startup_bundle_build_input(build_input),
            'Level-up read repair changed its retained native ancestry')
    return {'format': 1,
 'build_role': 'manual_atlas_dbserver_levelup_ui_repair',
 'source_commit': '0b75ade0c801735e10c5798f641948a45cc50488',
 'base_startup_build_input_canonical_sha256': '12f42bdb973c2f5712408f7717bee631e23c9cf73e1e38b2f2be4d2cb943a9c2',
 'base_startup_bundle_build_input_canonical_sha256': '3c8e2fb700eeb086edd96bc28fec274e0a87d44c1d033f5a3141ccbc287c850a',
 'patch': 'patches/levelup-ui-repair/0001-pg-empty-row-witness.patch',
 'patch_sha256': '66653e01f415ba00f8e65655b8e9db1e1bbb21d76dd54b3bb4741ea13032671b',
 'source_sha256': {'DBServer/src/container_sql.c': '0becda9957c9cbe35b11fa28d4c62ad63af5f08faf492bd0013746dadfbec4fc',
                   'libs/UtilitiesLib/src/utils/utils.c': '9ed817dc9dd6233fe5e06d7d0958ff9ae87aaec9c159d0c86dd8b129f55a1ecf'},
 'patched_sha256': {'DBServer/src/container_sql.c': '8eaae13bf59dbee9b76ee0c3dff447eef080eb83e943f546ba0da70d0b42c295',
                    'libs/UtilitiesLib/src/utils/utils.c': 'ebcb8d4a08f752abc9f7e9e4cbf7434f977f4144e93f269ee15402bf62353cff'},
 'unchanged_thread_support_sha256': {'libs/UtilitiesLib/src/utils/quick_sprintf.c': '3808e4e601395e94c31a67b6acb075364e1d51c0ef3f1d3599ab06ece6d81d7b',
                                     'libs/UtilitiesLib/src/components/EString.c': 'b8aed7538139a6d910d9e6f408d13a6eefdb421a6d5fb753884a3e092d739de8',
                                     'libs/UtilitiesLib/include/utilitieslib/components/EString.h': 'a13e7b17a67c6f56bad4a6d833b8ed09625e858372be29a8c809bc336e1e664c',
                                     'libs/UtilitiesLib/include/utilitieslib/UtilsCXX/taskthread.hpp': '70a7f4bfbe172ba3a7ee7f9daf77e2d8504176e66c61016fa29d9e99c038c2de'},
 'unchanged_merger_sha256': '45849f2b9c2ff92db6aadb6e6dcbcfe412b55f57971647e49dbec4ff486e307e',
 'unchanged_fifo_sha256': '73b7f30ab56f3deb58066477ea4fb716e7c7094fda3505baede091eb7d4c04aa',
 'built_target': 'DbServer',
 'configuration': 'OptDebug',
 'architecture': 'Win32',
 'postgresql_persistence_fixture': False,
 'save_contract': {'provider': 'PostgreSQL',
                   'table_type': 'TT_SUBCONTAINER',
                   'scope': 'physical_child_row_read_witness_and_order_only',
                   'match': 'row_read_appends_no_non_default_field_compared_with_its_initial_line_count',
                   'effect': 'retain_FAKE_STR_IDX_row_witness_before_later_diff_merge',
                   'row_order': 'ORDER_BY_SubId_on_PostgreSQL_subcontainer_single_container_select_only',
                   'retained': ['non_default_column_reads',
                                'SQL_Server_provider',
                                'parent_container_read_policy',
                                'all_row_and_column_commands',
                                'cancelled_provisional_child_INSERT_filter',
                                'FIFO_transaction_commit_before_completion',
                                'save_ACK_after_SQL_completion',
                                'permanent_failure_rollback_and_exit_without_ACK'],
                   'ignored_SQL_failures': False,
                   'UPSERT': False,
                   'schema_migration': False,
                   'profile_reset': False,
                   'android_execution_validated': False},
 'startup_thread_name_contract': {'scope': 'x_beginthreadex_diagnostic_name_storage_only',
                                  'name': 'complete_source_filename_and_line',
                                  'storage': 'temporary_EString_released_after_synchronous_SetThreadName',
                                  'retained': ['CRT_thread_creation_arguments_and_result',
                                               'caller_thread_id_or_local_fallback',
                                               'assertYouMayFreezeThisThread',
                                               'SetThreadName_API',
                                               'assertion_policy',
                                               'global_quick_sprintf'],
                                  'source_path_length_limit': False,
                                  'android_execution_validated': False},
 'runtime_validation': 'unverified'}


EXTERNAL_MAPS_ROLE = 'manual_atlas_dbserver_external_maps'
# 14.0.18: the app's "servers rest while idle" option, and the DbServer layer's variable for it.
SERVER_IDLE_REST_ENV = 'COH_SERVER_IDLE_REST'
DBSERVER_IDLE_WAIT_ENVIRONMENT = 'COH_WINE_DB_IDLE_WAIT_MS'
DBSERVER_IDLE_WAIT_MS = 15
# The level-up DbServer the device runs (0.13.36 donor) and the exact receipt
# of the on-demand zone layer above it (armport/server/package_external_maps_dbserver.py).
EXTERNAL_MAPS_BASE_EXECUTABLE = {'bytes': 1664512, 'sha256': 'ea1d43d7a1ed61559376563bd8bad68987fbf47a4ec41f0d6fe8fe16cfe933ba'}
EXTERNAL_MAPS_BASE_LEVELUP_SHA256 = '034734e976f55ad1cddb360126b4455a204b58f329a3ea5f364ce7f62bd849cc'
# 14.0.18: the layer also holds the main loop's idle wait (dbinit.c; COH_WINE_DB_IDLE_WAIT_MS, off without it).
# 14.0.19: and the local market (wine_local_market.c; COH_WINE_DB_LOCAL_MARKET, off without it).
# 14.0.20: and five database connections where the stock server opens 65 (Common/sql/sqlconn.h).
EXTERNAL_MAPS_BUILD_INPUT_SHA256 = '436e020a8157de89147b0703ee67d60057970018cdceb5d842b3cf9c20e14534'
# 14.0.19: the app's "Auction house" option; the DbServer layer's three variables for it; the price
# table the app carries (armport/server/local_market_prices.py) and the saved game's slots file.
LOCAL_MARKET_ENV = 'COH_LOCAL_MARKET'
DBSERVER_MARKET_ENVIRONMENT = 'COH_WINE_DB_LOCAL_MARKET'
DBSERVER_MARKET_PRICES_ENVIRONMENT = 'COH_WINE_DB_LOCAL_MARKET_PRICES'
DBSERVER_MARKET_STATE_ENVIRONMENT = 'COH_WINE_DB_LOCAL_MARKET_STATE'
DBSERVER_MARKET_ACK = 'COH_WINE_DB_LOCAL_MARKET=1 active: this DbServer answers the auction house itself'
DBSERVER_MARKET_LINE = 'COH_LOCAL_MARKET_V1 '
LOCAL_MARKET_PRICES = {'name': 'market-prices.txt', 'bytes': 3369125,
                       'sha256': 'ff50f0edda067decf3a2365510d2e29f4c37e8bfbfb05793fba48791a5439754'}
LOCAL_MARKET_SLOTS_NAME = 'local-market.txt'
LOCAL_MARKET_PATH_LIMIT = 199           # the DbServer refuses a path of 200 characters or more
# 14.0.20: the app's three test options for server patch 0005 (solo_play_environment).
SOLO_TASK_FORCES_ENV = 'COH_SOLO_TASK_FORCES'
TEAMMATES_ENV = 'COH_TEAMMATES'
TEAMMATES_SELFTEST_ENV = 'COH_TEAMMATES_SELFTEST'          # CI only
SOFT_SERVER_CHECKS_ENV = 'COH_SOFT_SERVER_CHECKS'
# 14.0.21: the app's experimental option (every hero holds the store's accolades and the veteran
# reward powers); without it a hero's store accolades are removed at login.
ACCOLADE_POWERS_ENV = 'COH_ACCOLADE_POWERS'
ACCOLADES_SELFTEST_ENV = 'COH_ACCOLADES_SELFTEST'          # CI only
# 14.0.22 (owner, 2026-12-29: "respawn on all enemies seems very short ... ideally we set it at 10
# minutes or more"): the seconds a defeated group stays away (the app's option gives 600; empty, 0
# or anything else: the game's own timing). COH_RESPAWN_SELFTEST=1 (CI) lets a zone server try the
# rule on one of its sleeping groups.
# 14.0.22, CI only, with COH_ACCOLADES_SELFTEST: after the login pass the hero is given one power that came
# with the account and keeps it, so that the next session (without this) takes it from a saved hero.
UNEARNED_GIFT_ENV = 'COH_UNEARNED_GIFT'
RESPAWN_WAIT_ENV = 'COH_RESPAWN_WAIT'
RESPAWN_SELFTEST_ENV = 'COH_RESPAWN_SELFTEST'              # CI only
RESPAWN_WAIT_MOST = 86400


def respawn_wait_choice():
    """The seconds asked for (1 to 86400), or 0."""
    value = os.environ.get(RESPAWN_WAIT_ENV, '')
    seconds = int(value) if re.fullmatch(r'[1-9][0-9]{0,4}', value) else 0
    return seconds if seconds <= RESPAWN_WAIT_MOST else 0
# 14.0.21 (Thor, 2026-12-23: the zone prepared while the game started was another hero's in four
# sessions of four): the ID of the hero the player picked on the app's Play tab; that hero is the
# expected one instead of the hero played last. Empty, 0 or a hero that is not saved: as before.
EXPECTED_HERO_ENV = 'COH_EXPECTED_HERO'


def expected_hero_choice():
    """The hero the player picked for this start (its container ID), or None."""
    value = os.environ.get(EXPECTED_HERO_ENV, '')
    return int(value) if re.fullmatch(r'[1-9][0-9]{0,9}', value) else None


def solo_play_environment(environment, map_package, *, vendor):
    """14.0.20: the three test switches of server patch 0005, each only when its app option asks.

    COH_SOLO_TASK_FORCES=1: one hero may start a task force and every task force scales.
    COH_TEAMMATES=1: the VIP Vendor's Teammates page and the teammates' upkeep (only with the
    vendor itself, where they are recruited). COH_SOFT_SERVER_CHECKS=1: a failed development
    check is reported and survived. Only a zone server whose build says it knows the switches
    is given any; another one runs as before. Never a reason to stop a start.
    14.0.21, COH_ACCOLADE_POWERS=1: the store's accolades and the veteran reward powers for every
    hero (only with the vendor, whose login pass gives and removes them). COH_ACCOLADES_SELFTEST=1
    (CI) lets a server without that switch try its removal on a hero.
    14.0.22, COH_RESPAWN_WAIT=<seconds>: a defeated group stays away that long (the one switch whose
    value is a number). COH_RESPAWN_SELFTEST=1 (CI) with it: the server tries the rule on one group.
    COH_UNEARNED_GIFT=1 (CI) with COH_ACCOLADES_SELFTEST: the hero keeps one power that came with the
    account after each login pass, for the next session's pass to take from a saved hero.
    """
    record = {'format': 1, 'scope': 'zone_servers', 'supported_by_the_server': False, 'applied': [], 'reason': None,
              'solo_task_forces_requested': os.environ.get(SOLO_TASK_FORCES_ENV) == '1',
              'teammates_requested': os.environ.get(TEAMMATES_ENV) == '1',
              'soft_checks_requested': os.environ.get(SOFT_SERVER_CHECKS_ENV) == '1',
              'teammates_selftest_requested': os.environ.get(TEAMMATES_SELFTEST_ENV) == '1',
              'accolade_powers_requested': os.environ.get(ACCOLADE_POWERS_ENV) == '1',
              'accolades_selftest_requested': os.environ.get(ACCOLADES_SELFTEST_ENV) == '1',
              'unearned_gift_requested': os.environ.get(UNEARNED_GIFT_ENV) == '1',
              'respawn_wait_seconds_requested': respawn_wait_choice(),
              'respawn_selftest_requested': os.environ.get(RESPAWN_SELFTEST_ENV) == '1'}
    try:
        import armport_server_metrics_contract as contract
        if not isinstance(map_package, dict) or 'armport_server_metrics' not in map_package:
            record['reason'] = 'no_metrics_mapserver'
        elif not contract.solo_play_available():
            record['reason'] = 'switches_not_in_admitted_build'
        else:
            record['supported_by_the_server'] = True
            if record['solo_task_forces_requested']:
                environment[contract.SOLO_TASK_FORCES_ENV] = '1'; record['applied'].append(contract.SOLO_TASK_FORCES_ENV)
            if record['teammates_requested'] and vendor:
                environment[contract.TEAMMATES_ENV] = '1'; record['applied'].append(contract.TEAMMATES_ENV)
                if record['teammates_selftest_requested']:
                    environment[contract.TEAMMATES_SELFTEST_ENV] = '1'; record['applied'].append(contract.TEAMMATES_SELFTEST_ENV)
            elif record['teammates_requested']:
                record['teammates_reason'] = 'the_vip_vendor_is_not_on'
            if record['soft_checks_requested']:
                environment[contract.SOFT_DEVASSERT_ENV] = '1'; record['applied'].append(contract.SOFT_DEVASSERT_ENV)
            if record['accolade_powers_requested'] and vendor:
                environment[contract.ACCOLADE_POWERS_ENV] = '1'; record['applied'].append(contract.ACCOLADE_POWERS_ENV)
            elif record['accolade_powers_requested']:
                record['accolade_powers_reason'] = 'the_vip_vendor_is_not_on'
            elif record['accolades_selftest_requested'] and vendor:
                environment[contract.ACCOLADES_SELFTEST_ENV] = '1'; record['applied'].append(contract.ACCOLADES_SELFTEST_ENV)
                if record['unearned_gift_requested']:
                    environment[contract.UNEARNED_GIFT_ENV] = '1'; record['applied'].append(contract.UNEARNED_GIFT_ENV)
            if record['respawn_wait_seconds_requested']:
                environment[contract.RESPAWN_WAIT_ENV] = str(record['respawn_wait_seconds_requested'])
                record['applied'].append(contract.RESPAWN_WAIT_ENV)
                if record['respawn_selftest_requested']:
                    environment[contract.RESPAWN_SELFTEST_ENV] = '1'; record['applied'].append(contract.RESPAWN_SELFTEST_ENV)
            if not record['applied']:
                record['reason'] = 'not_requested'
    except (OSError, ValueError, KeyError, TypeError, AttributeError, base.DiagnosticError) as error:
        if isinstance(error, base.Cancelled):
            raise
        for name in ('ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',
                     'ARMPORT_ACCOLADE_POWERS', 'ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_RESPAWN_WAIT', 'ARMPORT_RESPAWN_SELFTEST',
                     'ARMPORT_UNEARNED_GIFT'):
            environment.pop(name, None)
        record.update(applied=[], reason='error', error_type=type(error).__name__)
    return record


def external_maps_build_input(build_input, bundle, levelup, external):
    """Accept only the qualified request layer above the exact shipped level-up layer."""
    require(levelup == levelup_ui_repair_build_input(build_input, bundle)
            and digest_json(levelup) == EXTERNAL_MAPS_BASE_LEVELUP_SHA256
            and isinstance(external, dict) and digest_json(external) == EXTERNAL_MAPS_BUILD_INPUT_SHA256
            and external.get('build_role') == EXTERNAL_MAPS_ROLE
            and external.get('base_levelup_ui_repair_build_input_canonical_sha256') == EXTERNAL_MAPS_BASE_LEVELUP_SHA256
            and external.get('request_contract', {}).get('disabled_by_default') is True,
            'External map DbServer layer or its level-up ancestry differs')
    return external


def install_manual_atlas_dbserver(assets, runtime, package):
    """Replace only the fresh owned DbServer after verifying its donor closure."""
    binary = assets / 'startup-dbserver.exe'
    manifest = assets / 'startup-dbserver-manifest.json'
    if not binary.exists() and not manifest.exists():
        return None
    require(binary.is_file() and not binary.is_symlink() and manifest.is_file()
            and not manifest.is_symlink(), 'Incomplete or linked manual Atlas DbServer supplement')
    value = dbserver.load_json(manifest, 2 * 1024 * 1024)
    require(value.get('format') == 1 and value.get('role') in
            ('manual_atlas_dbserver_startup_supplement', STARTUP_BUNDLE_ROLE, LEVELUP_UI_REPAIR_ROLE,
             EXTERNAL_MAPS_ROLE)
            and dbserver.COMMIT.fullmatch(value.get('repository_commit', ''))
            and value.get('source_commit') == package['source_commit']
            and value.get('base_package_manifest_sha256') == dbserver.DEVICE_PACKAGE_MANIFEST
            and value.get('replacement_scope') == 'fresh_owned_manual_atlas_runtime_DbServer.exe_only'
            and value.get('base_package_archive_changed') is False
            and value.get('architecture') == 'Win32' and value.get('configuration') == 'OptDebug'
            and value.get('postgresql_persistence_fixture') is False
            and value.get('android_execution_validated') is False and value.get('gameplay_validated') is False,
            'Manual Atlas DbServer provenance or build mode differs')
    original = package['variants']['normal']
    retained = {name: record for name, record in original['files'].items() if name != 'DbServer.exe'}
    require(value.get('retained_normal_files') == retained
            and value.get('base_normal_executable') == original['files']['DbServer.exe']
            and value.get('base_normal_cmake_cache_sha256') == original['cmake_cache_sha256'],
            'Manual Atlas DbServer changed the accepted dependency closure')
    build_input = value.get('build_input', {})
    require(build_input.get('format') == 1
            and build_input.get('build_role') == 'manual_atlas_dbserver_startup_supplement'
            and build_input.get('source_commit') == package['source_commit']
            and build_input.get('base_wine_build_input') == package['wine_build_input']
            and build_input.get('base_wine_build_input_canonical_sha256') == digest_json(package['wine_build_input'])
            and dbserver.exact_contract(build_input.get('launcher_wait'), manual_atlas_wait_contract())
            and build_input.get('built_target') == 'DbServer'
            and build_input.get('postgresql_persistence_fixture') is False,
            'Manual Atlas DbServer source or native wait contract differs')
    require(set(build_input.get('patched_sha256', {})) == {'DBServer/CMakeLists.txt', 'DBServer/src/dbinit.c'}
            and build_input.get('source_sha256') == {name: package['wine_build_input']['patched_sha256'][name]
                for name in ('DBServer/CMakeLists.txt', 'DBServer/src/dbinit.c')}
            and build_input.get('patch') == 'patches/startup-dbserver/0001-manual-atlas-launcher-wait.patch'
            and set(build_input.get('overlay_sha256', {})) == {'DBServer/src/wine_manual_atlas.c',
                                                              'DBServer/src/wine_manual_atlas.h'}
            and all(isinstance(digest, str) and re.fullmatch(r'[a-f0-9]{64}', digest)
                    for digest in [build_input.get('patch_sha256'),
                                   *build_input['patched_sha256'].values(),
                                   *build_input['overlay_sha256'].values()]),
            'Manual Atlas DbServer source hashes differ')
    layered = (STARTUP_BUNDLE_ROLE, LEVELUP_UI_REPAIR_ROLE, EXTERNAL_MAPS_ROLE)
    reading = (LEVELUP_UI_REPAIR_ROLE, EXTERNAL_MAPS_ROLE)
    if value['role'] in layered:
        require(value.get('base_startup_executable') == STARTUP_BUNDLE_BASE_EXECUTABLE
                and dbserver.exact_contract(value.get('startup_bundle_build_input'),
                    startup_bundle_build_input(build_input)),
                'Startup bundle save layer or retained executable differs')
    else:
        require('startup_bundle_build_input' not in value,
                'Legacy manual Atlas supplement contains an unqualified save layer')
    if value['role'] in reading:
        require(value.get('base_startup_bundle_executable') == LEVELUP_UI_REPAIR_BASE_EXECUTABLE
                and dbserver.exact_contract(value.get('levelup_ui_repair_build_input'),
                    levelup_ui_repair_build_input(build_input, value['startup_bundle_build_input'])),
                'Level-up read repair layer or retained executable differs')
    else:
        require('levelup_ui_repair_build_input' not in value
                and 'base_startup_bundle_executable' not in value,
                'Legacy manual Atlas supplement contains an unqualified read layer')
    if value['role'] == EXTERNAL_MAPS_ROLE:
        require(value.get('base_levelup_ui_repair_executable') == EXTERNAL_MAPS_BASE_EXECUTABLE
                and dbserver.exact_contract(value.get('external_maps_build_input'), external_maps_build_input(
                    build_input, value['startup_bundle_build_input'], value['levelup_ui_repair_build_input'],
                    value.get('external_maps_build_input'))),
                'External map layer or retained executable differs')
    else:
        require('external_maps_build_input' not in value and 'base_levelup_ui_repair_executable' not in value,
                'Manual Atlas supplement contains an unqualified external map layer')
    files = value.get('files', {})
    require(set(files) == {'DbServer.exe'}, 'Manual Atlas supplement contains another native target')
    record = files['DbServer.exe']
    require(type(record.get('bytes')) is int and 0 < record['bytes'] <= 200 * 1024 * 1024
            and binary.stat().st_size == record['bytes'] and base.file_hash(binary) == record.get('sha256')
            and record['sha256'] != original['files']['DbServer.exe']['sha256']
            and value.get('dependency_report', {}).get('unresolved') == [],
            'Manual Atlas executable bytes or imports differ')
    if value['role'] in layered:
        require(record['sha256'] != STARTUP_BUNDLE_BASE_EXECUTABLE['sha256'],
                'Startup bundle executable is unchanged from the retained startup supplement')
    if value['role'] in reading:
        require(record['sha256'] != LEVELUP_UI_REPAIR_BASE_EXECUTABLE['sha256'],
                'Level-up read executable is unchanged from the retained startup bundle')
    if value['role'] == EXTERNAL_MAPS_ROLE:
        require(record['sha256'] != EXTERNAL_MAPS_BASE_EXECUTABLE['sha256'],
                'External map executable is unchanged from the shipped level-up DbServer')
    require(set(value.get('odbc_imports', [])) >= {'SQLDriverConnect', 'SQLExecDirect', 'SQLPrepare',
            'SQLGetDiagRecA', 'SQLGetInfoW', 'SQLColumnsW', 'SQLTablesW', 'SQLForeignKeysW'}
            and not set(value['odbc_imports']).intersection({'SQLDriverConnectA', 'SQLExecDirectA',
                'SQLPrepareA', 'SQLGetInfo', 'SQLGetInfoA', 'SQLColumns', 'SQLColumnsA',
                'SQLTables', 'SQLTablesA', 'SQLForeignKeys', 'SQLForeignKeysA'}),
            'Manual Atlas executable lost accepted ODBC imports')
    base.verify_pe32(binary)
    target = runtime / 'DbServer.exe'
    require(target.is_file() and not target.is_symlink()
            and base.file_hash(target) == original['files']['DbServer.exe']['sha256'],
            'Manual Atlas replacement requires the fresh accepted DbServer')
    for name, retained_record in retained.items():
        path = runtime / name
        require(path.is_file() and not path.is_symlink() and base.file_hash(path) == retained_record['sha256'],
                'Manual Atlas retained runtime library differs: ' + name)
    shutil.copyfile(binary, target)
    require(base.file_hash(target) == record['sha256'], 'Installed manual Atlas executable differs')
    installed = {'enabled': True, 'native_ack_observed': False,
        'manifest_sha256': base.file_hash(manifest), 'executable_sha256': record['sha256'],
        'repository_commit': value['repository_commit'], 'contract': build_input['launcher_wait'],
        'base_package_archive_changed': False, 'other_native_targets_changed': False,
        'ordinary_fixed_inputs_loopback_dispatch_and_map_readiness_required': True}
    if value['role'] in layered:
        installed['startup_bundle_save'] = value['startup_bundle_build_input']['save_contract']
        installed['startup_bundle_build_input_sha256'] = digest_json(value['startup_bundle_build_input'])
    if value['role'] == EXTERNAL_MAPS_ROLE:
        # Present but inert: requests are published only when the supervisor sets
        # COH_WINE_DB_EXTERNAL_MAPS=1; otherwise this is the level-up DbServer.
        installed['external_maps'] = {'build_input_sha256': digest_json(value['external_maps_build_input']),
                                      'request_contract': value['external_maps_build_input']['request_contract'],
                                      # 14.0.18: the layer's wait for the network while nothing is pending.
                                      'idle_wait_contract': value['external_maps_build_input'].get('idle_wait_contract'),
                                      # 14.0.19: the layer's own auction house.
                                      'local_market_contract': value['external_maps_build_input'].get('local_market_contract'),
                                      # 14.0.20: five database connections where the stock server opens 65.
                                      'sql_connections_contract': value['external_maps_build_input'].get('sql_connections_contract'),
                                      'enabled': False}
    if value['role'] in reading:
        installed['levelup_ui_repair_save'] = value['levelup_ui_repair_build_input']['save_contract']
        installed['startup_thread_name'] = value['levelup_ui_repair_build_input']['startup_thread_name_contract']
        installed['levelup_ui_repair_build_input_sha256'] = digest_json(value['levelup_ui_repair_build_input'])
    return installed


def above_native_fall_floor(y):
    return NATIVE_FALL_FLOOR_Y + FALL_FLOOR_CLEARANCE < y < 10000


def digest_json(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def read_logout_delivery(path, session, client_pid, character_id, ready_utc_ms, now_utc_ms, *,
                         action='quittologin', max_age_ms=LOGOUT_MAX_AGE_MS):
    """Read the input sender's receipt; this is not a network-packet receipt."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and info.st_nlink == 1 and 0 < info.st_size <= LOGOUT_RECEIPT_LIMIT,
                'Invalid character logout delivery file')
        with os.fdopen(fd, 'rb', closefd=False) as source:
            raw = source.read(LOGOUT_RECEIPT_LIMIT + 1)
        after = os.fstat(fd)
        require(len(raw) == info.st_size and len(raw) <= LOGOUT_RECEIPT_LIMIT
                and (after.st_size, after.st_mtime_ns, after.st_nlink)
                    == (info.st_size, info.st_mtime_ns, info.st_nlink),
                'Character logout delivery changed or exceeded bound')
    finally:
        os.close(fd)
    value = json.loads(raw.decode('utf-8'))
    require(isinstance(value, dict) and set(value) == {
                'format', 'session_id', 'client_pid', 'character_id', 'action', 'sent_utc_ms'}
            and type(value['format']) is int and value['format'] == 1
            and isinstance(value['session_id'], str) and re.fullmatch(r'[0-9a-f]{32}', value['session_id'])
            and value['session_id'] == session
            and type(value['client_pid']) is int and value['client_pid'] > 0 and value['client_pid'] == client_pid
            and type(value['character_id']) is int and value['character_id'] > 0
            and value['character_id'] == character_id and value['action'] == action
            and type(value['sent_utc_ms']) is int and type(ready_utc_ms) is int
            and ready_utc_ms <= value['sent_utc_ms']
            and 0 <= now_utc_ms - value['sent_utc_ms'] <= max_age_ms,
            'Character logout delivery does not match this ready client or its save window')
    return value


def native_position_records(logs):
    """Read current owned Atlas entity physics observations, including bad Y."""
    number = r'-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?'
    pattern = re.compile('^' + entity_name_prefix() + r' -?\d+ PeriodicInfo pos=<('
        + number + '),(' + number + '),(' + number + r')> [^\r\n]+$')
    result = {}
    for message, record in entity_records(logs):
        match = pattern.fullmatch(message)
        if match is None:
            continue
        coordinates = [float(value) for value in match.groups()]
        require(all(math.isfinite(value) and abs(value) <= 1000000 for value in coordinates),
                'Native character position is nonfinite or out of bounds')
        utc_ms = int(time.mktime(time.strptime(record['log_timestamp'], '%y%m%d %H:%M:%S')) * 1000)
        value = dict(record, position=coordinates, utc_ms=utc_ms, account=ACCOUNT, name=CHARACTER,
            source='current_owned_mapserver_periodic_entity_physics_position')
        # A local logger and embedded logserver can retain the same observation.
        # They must agree, and two routes never count as two physical samples.
        require(utc_ms not in result or result[utc_ms]['position'] == coordinates,
                'Ambiguous native character positions at one timestamp')
        result[utc_ms] = value
    return [result[key] for key in sorted(result)]


def stable_ground_evidence(logs, delivery, now_utc_ms, *, max_age_ms=180000, positions=None):
    values = [value for value in (native_position_records(logs) if positions is None else positions)
              if value['utc_ms'] >= delivery['sent_utc_ms']]
    if len(values) < 2:
        return None
    before, after = values[-2:]
    elapsed = after['utc_ms'] - before['utc_ms']
    if not (25000 <= elapsed <= 90000 and 0 <= now_utc_ms - after['utc_ms'] <= max_age_ms):
        return None
    first, last = before['position'], after['position']
    if not (all(abs(value[0]) <= 100000 and abs(value[2]) <= 100000 and above_native_fall_floor(value[1])
                for value in (first, last))
            and abs(first[1] - last[1]) <= .5
            and math.hypot(first[0] - last[0], first[2] - last[2]) <= 2):
        return None
    return {'verified': True, 'samples': [before, after], 'elapsed_ms': elapsed,
        'position': last, 'ordinary_command': 'stuck',
        'scope': 'two_current_native_physics_positions_stable_above_fall_boundary_after_ordinary_stuck',
        'full_collision_geometry_verified': False}


def logout_follows_delivery(logout, delivery):
    # The original logger uses FileTimeToLocalFileTime and one-second precision.
    try:
        timestamp = int(time.mktime(time.strptime(logout['log_timestamp'], '%y%m%d %H:%M:%S')) * 1000)
    except (KeyError, OverflowError, ValueError):
        return False
    return -999 <= timestamp - delivery['sent_utc_ms'] <= LOGOUT_MAX_AGE_MS


def entity_records(logs, *, map_id=1):
    """Yield IMPORTANT records from the two stock owned-server log routes.

    The embedded DbServer log server adds the Atlas map instance/host/DbServer
    prefix. If its connection fails, UtilitiesLib writes locally with level 0.
    """
    require(type(map_id) is int and map_id in (1, 5), 'Unsupported native entity log map')
    instance = 'City_01_01' if map_id == 1 else 'City_01_02'
    pattern = re.compile(r'^(?P<timestamp>\d{6} \d{2}:\d{2}:\d{2}) '
        r'(?:(?P<local_level>0)|(?P<map_instance>(?i:' + instance + r')_1):127\.0\.0\.1:127\.0\.0\.1) +'
        r'(?P<message>[^\r\n]+)$')
    for name, text in logs:
        path = Path(name)
        if path.parts[:1] == ('map-' + str(map_id),):
            path = Path(*path.parts[1:])
        if path.parent == Path('logs/mapserver') and path.name == 'entity.log':
            route = 'local_mapserver'
        elif (path.parent == Path('logs/dbserver')
                and re.fullmatch(r'entity_[0-9][0-9_-]*\.log', path.name)):
            route = 'embedded_dbserver_logserver'
        else:
            continue
        for line in text[:text.rfind('\n') + 1].splitlines():
            match = pattern.fullmatch(line)
            if match is None or (match['local_level'] is not None) != (route == 'local_mapserver'):
                continue
            yield match['message'], {'path': name, 'line_sha256': hashlib.sha256(line.encode()).hexdigest(),
                'log_timestamp': match['timestamp'], 'log_route': route,
                'map_instance': match['map_instance']}


def logout_record(logs, *, map_id=1):
    """Record the owned entity's live logout timer, not its underlying cause.

    A normal CLIENT_DISCONNECT and a still-linked stalled client can both take
    this timer path. Explicit command delivery must be bound separately.
    """
    pattern = re.compile('^' + entity_name_prefix() + r' -?\d+ \[Disconnect:Logout timer expired\] [^\r\n]+$')
    for message, record in entity_records(logs, map_id=map_id):
        if pattern.fullmatch(message):
            return dict(record, reason='Logout timer expired', account=ACCOUNT, name=CHARACTER,
                source='current_owned_server_entity_log_live_client_logout_timer')
    return None


STOCK_ARRIVAL_SOURCES = ('zone_console', 'stock_entity_log', 'stock_occupied_probe', 'dbserver_character_status')


def stock_arrival_binds(proof, ready, map_id, now_utc_ms):
    """The hero travelled on by the game's own travel after the ready record's zone.

    0.13.86: Thor 0.13.85 (20261126-014613) slotted an enhancement, took a tunnel and saved;
    the session's ready record was the first zone's (72) and the saved map the second (71), so
    this binding was refused and the enhancement record failed the launch. The zoning server
    records each arrival it accepted (character_zoning._stock_arrival); the latest one, of the
    current travel epoch, binds the map the hero is in now.
    """
    arrival = proof.get('stock_arrival') if type(proof) is dict else None
    return (type(arrival) is dict and type(arrival.get('map_id')) is int and arrival['map_id'] == map_id
            and type(ready.get('utc_ms')) is int and type(arrival.get('observed_utc_ms')) is int
            and ready['utc_ms'] <= arrival['observed_utc_ms'] <= now_utc_ms
            and arrival.get('source') in STOCK_ARRIVAL_SOURCES
            and type(arrival.get('epoch')) is int and arrival['epoch'] >= 1
            and proof.get('zoning_epoch') == arrival['epoch'])


def stock_zone_binding(proof, ready, session, client_pid, now_utc_ms):
    """The same binding for a reopen connected in a zone the game's own travel started.

    0.13.62: Thor 0.13.61 played Mercy Island; a reopen there that gains
    experience has to be able to save, and accept_gameplay_progress needs this
    binding. The ready record is that zone's own stock CLIENT_READY line
    (character_zoning.stock_ready) on its embedded log route, which the zoning
    server accepted only with the owned zone process, the DbServer's character
    status and the current travel epoch. It recognizes no new readiness itself.
    """
    import stationary_contact_evidence as contact
    map_id = proof.get('map_id') if type(proof) is dict else None
    if not (type(session) is str and re.fullmatch(r'[0-9a-f]{32}', session)
            and contact.positive_int(client_pid) and type(now_utc_ms) is int and now_utc_ms > 0
            and proof.get('session_id') == session and type(proof.get('client_pid')) is int
            and proof['client_pid'] == client_pid and type(proof.get('character_id')) is int
            and proof['character_id'] == HERO_ID and type(map_id) is int and 1 <= map_id <= 999
            and contact.positive_int(proof.get('auth_id'))
            and proof.get('name') == CHARACTER and proof.get('account') == ACCOUNT
            and all(proof.get(key) is True for key in ('connected_on_atlas', 'connected_on_supported_map',
                'zoning_enabled', 'stock_travel', 'existing_character_verified',
                'preserved_existing_identity', 'reopen_verified', 'native_client_ready_observed'))
            and type(proof.get('client_ready_observed_utc_ms')) is int
            and 0 < proof['client_ready_observed_utc_ms'] <= now_utc_ms
            and type(ready) is dict and ready.get('loaded_world_assets') is True
            and ready.get('name') == CHARACTER and ready.get('account') == ACCOUNT
            and ready.get('log_route') in ('embedded_dbserver_logserver', 'owned_zone_server_console')
            and type(ready.get('map_id')) is int
            and (ready['map_id'] == map_id or stock_arrival_binds(proof, ready, map_id, now_utc_ms))
            and type(ready.get('utc_ms')) is int
            and 0 < ready['utc_ms'] <= proof['client_ready_observed_utc_ms']
            and re.fullmatch(r'[0-9a-f]{64}', str(ready.get('line_sha256', '')))):
        return None
    return {'session_id': session, 'client_pid': client_pid, 'character_id': HERO_ID,
            'auth_id': proof['auth_id'], 'map_id': map_id, 'name': CHARACTER, 'account': ACCOUNT,
            'client_ready_observed_utc_ms': proof['client_ready_observed_utc_ms'],
            'scope': 'previously_validated_current_session_stock_zone_connection',
            'native_log_contains_character_db_id': False,
            'native_log_contains_session_or_client_pid': False}


def reopen_connection_binding(proof, session, client_pid, now_utc_ms):
    """Bind the existing native/DbServer proof, including the owned monorail lane.

    This recognizes no new readiness by itself. The bridge record must already
    have passed native process/sequence and independent DbServer status checks.
    Legacy Atlas producers retain their original contact binding contract.
    """
    import stationary_contact_evidence as contact
    ready = proof.get('client_ready_evidence') if type(proof) is dict else None
    if type(ready) is dict and ready.get('source') == 'current_target_stock_CLIENT_READY_resumeCharacter_success':
        return stock_zone_binding(proof, ready, session, client_pid, now_utc_ms)
    if type(ready) is not dict or ready.get('source') != 'current_owned_mapserver_monorail_ready':
        return contact.binding(proof, session, client_pid, now_utc_ms)
    if not (type(session) is str and re.fullmatch(r'[0-9a-f]{32}', session)
            and contact.positive_int(client_pid) and type(now_utc_ms) is int
            and proof.get('session_id') == session and type(proof.get('client_pid')) is int
            and proof['client_pid'] == client_pid and type(proof.get('character_id')) is int
            and proof['character_id'] == HERO_ID and type(proof.get('map_id')) is int
            and proof['map_id'] in (1, 5) and contact.positive_int(proof.get('auth_id'))
            and proof.get('name') == CHARACTER and proof.get('account') == ACCOUNT
            and all(proof.get(key) is True for key in ('existing_character_verified',
                'preserved_existing_identity', 'reopen_verified', 'native_client_ready_observed',
                'connected_on_supported_map', 'db_map_assignment_observed', 'monorail_enabled'))
            and type(proof.get('mapserver_producer')) is dict
            and native_producer_matches(proof['mapserver_producer'])
            and type(proof.get('character_progress_guard')) is dict
            and proof['character_progress_guard'].get('passed') is True
            and type(proof.get('client_ready_observed_utc_ms')) is int
            and 0 < proof['client_ready_observed_utc_ms'] <= now_utc_ms
            and ready.get('kind') == 'ready' and ready.get('session_id') == session
            and ready.get('loaded_world_assets') is True and ready.get('name') == CHARACTER
            and ready.get('account') == ACCOUNT and ready.get('log_route') == 'immediate_owned_mapserver_console'
            and type(ready.get('db_id')) is int and ready['db_id'] == HERO_ID
            and type(ready.get('auth_id')) is int and ready['auth_id'] == proof['auth_id']
            and type(ready.get('map_id')) is int and ready['map_id'] == proof['map_id']
            and contact.positive_int(ready.get('windows_pid')) and type(ready.get('pid')) is int
            and ready['pid'] == ready['windows_pid']
            and contact.positive_int(ready.get('main_thread_id')) and type(ready.get('tid')) is int
            and ready['tid'] == ready['main_thread_id']
            and contact.positive_int(ready.get('sequence'))
            and type(ready.get('port')) is int and 0 < ready['port'] <= 65535
            and type(ready.get('request')) is int and ready['request'] == 0
            and type(ready.get('target')) is int and ready['target'] == 0
            and type(ready.get('position')) is list and len(ready['position']) == 3
            and all(type(value) in (int, float) and value == 0 for value in ready['position'])
            and type(ready.get('utc_ms')) is int
            and 0 < ready['utc_ms'] <= proof['client_ready_observed_utc_ms']
            and re.fullmatch(r'[0-9a-f]{64}', str(ready.get('line_sha256', '')))):
        return None
    return {'session_id': session, 'client_pid': client_pid, 'character_id': HERO_ID,
        'auth_id': proof['auth_id'], 'map_id': proof['map_id'], 'name': CHARACTER, 'account': ACCOUNT,
        'client_ready_observed_utc_ms': proof['client_ready_observed_utc_ms'],
        'scope': 'previously_validated_current_session_monorail_and_dbserver_connection',
        'native_log_contains_character_db_id': False, 'native_log_contains_session_or_client_pid': False,
        'native_ready_line_sha256': ready['line_sha256']}


def native_reward_windows(proof, current, logout_ms, *, session, client_pid, now_utc_ms):
    history = proof.get('reward_connection_history')
    if history is None:
        return [(current, logout_ms)]
    transfers = proof.get('reward_connection_transfers')
    if not (type(history) is list and 1 <= len(history) <= 5 and type(transfers) is list
            and len(transfers) == len(history) - 1):
        return None
    connections = [reopen_connection_binding(item, session, client_pid, now_utc_ms) for item in history]
    if (any(item is None or item['auth_id'] != current['auth_id'] for item in connections)
            or connections[-1] != current):
        return None
    windows = []
    for index, leg in enumerate(transfers):
        prior, following = connections[index:index + 2]
        if type(leg) is not dict:
            return None
        delivery = leg.get('delivery')
        depart = delivery.get('native_station_departure') if type(delivery) is dict else None
        before_ready = history[index]['client_ready_evidence']
        after_ready = history[index + 1]['client_ready_evidence']
        if not (leg.get('arrival_native_verified') is True and type(leg.get('same_client_pid')) is int
                and leg['same_client_pid'] == client_pid
                and (leg.get('from_map_id'), leg.get('to_map_id')) == (prior['map_id'], following['map_id'])
                and prior['map_id'] != following['map_id']
                and type(delivery) is dict and delivery.get('session_id') == session
                and type(delivery.get('client_pid')) is int and delivery['client_pid'] == client_pid
                and type(delivery.get('character_id')) is int and delivery['character_id'] == HERO_ID
                and (delivery.get('from_map_id'), delivery.get('to_map_id')) == (prior['map_id'], following['map_id'])
                and type(delivery.get('sent_utc_ms')) is int
                and prior['client_ready_observed_utc_ms'] <= delivery['sent_utc_ms']
                < following['client_ready_observed_utc_ms'] <= logout_ms
                and type(depart) is dict and depart.get('source') == 'current_owned_mapserver_monorail_station_departure'
                and depart.get('kind') == 'station_departure' and depart.get('session_id') == session
                and depart.get('name') == CHARACTER and depart.get('account') == ACCOUNT
                and type(depart.get('db_id')) is int and depart['db_id'] == HERO_ID
                and type(depart.get('auth_id')) is int and depart['auth_id'] == current['auth_id']
                and type(depart.get('pid')) is int and depart['pid'] == before_ready['windows_pid']
                and type(depart.get('tid')) is int and depart['tid'] == before_ready['main_thread_id']
                and type(depart.get('sequence')) is int and depart['sequence'] > before_ready['sequence']
                and type(depart.get('request')) is int and 0 < depart['request'] < depart['sequence']
                and type(depart.get('utc_ms')) is int and depart['utc_ms'] == delivery['sent_utc_ms']
                and (depart.get('map_id'), depart.get('target')) == (prior['map_id'], following['map_id'])
                and re.fullmatch(r'[0-9a-f]{64}', str(depart.get('line_sha256', '')))
                and evidence._same(leg.get('native_ready'), after_ready)):
            return None
        windows.append((prior, delivery['sent_utc_ms']))
    windows.append((current, logout_ms))
    return windows


def native_reward_credit_evidence(logs, proof, delivery, logout, *, session, client_pid, now_utc_ms):
    """Bind exact stock point credits to the already validated owned connection.

    Native reward lines have neither a character DB ID nor a session/PID. Their
    Name:COHLOCAL identity and owned Atlas route are bound through the prior
    reopen/ready proof. This reads evidence only; it never awards game points.
    """
    import stationary_contact_evidence as contact
    import task_gate_evidence as task
    identity = reopen_connection_binding(proof, session, client_pid, now_utc_ms)
    if (identity is None or type(delivery) is not dict
            or delivery.get('session_id') != session or delivery.get('client_pid') != client_pid
            or type(delivery.get('client_pid')) is not int or delivery.get('character_id') != HERO_ID
            or type(delivery.get('character_id')) is not int or delivery.get('action') != 'quittologin'
            or type(delivery.get('sent_utc_ms')) is not int
            or not identity['client_ready_observed_utc_ms'] <= delivery['sent_utc_ms'] <= now_utc_ms
            or logout is None or not logout_follows_delivery(logout, delivery)):
        return None
    try:
        end_ms = int(time.mktime(time.strptime(logout['log_timestamp'], '%y%m%d %H:%M:%S')) * 1000)
    except (KeyError, ValueError, OverflowError):
        return None
    if not identity['client_ready_observed_utc_ms'] <= end_ms <= now_utc_ms:
        return None
    windows = native_reward_windows(proof, identity, end_ms, session=session,
        client_pid=client_pid, now_utc_ms=now_utc_ms)
    if windows is None:
        return None
    credits, seen, candidate_count = [], set(), 0
    for identity, end_ms in windows:
        ready_ms = identity['client_ready_observed_utc_ms']
        values = task.records(logs, ready_ms, end_ms, map_id=identity['map_id'])
        if values is None:
            return None  # An over-bound/truncated inventory is never credit proof.
        credits.extend(value for value in values if value['kind'] == 'reward')
        # The retained task parser deduplicates logger routes. For point changes,
        # refuse repeated positive credits instead of guessing whether two identical
        # records represent one mirrored award or two real awards in one second.
        instance = 'City_01_01' if identity['map_id'] == 1 else 'City_01_02'
        route_pattern = re.compile(r'^(?P<timestamp>\d{6} \d{2}:\d{2}:\d{2}) '
            r'(?:(?P<local_level>[02])|(?P<map_instance>(?i:' + instance + r')_1):127\.0\.0\.1:127\.0\.0\.1) +'
            r'(?P<message>[^\r\n]+)$')
        for name, text in logs:
            path = Path(name)
            if path.parts[:1] == ('map-' + str(identity['map_id']),):
                path = Path(*path.parts[1:])
            local = path.parent == Path('logs/mapserver') and path.name == 'rewards.log'
            embedded = (path.parent == Path('logs/dbserver')
                and re.fullmatch(r'rewards_[0-9][0-9_-]*\.log', path.name))
            if not local and not embedded:
                continue
            tail = text[text.rfind('\n') + 1:]
            if re.search(entity_name_prefix() + r' -?\d+ \[Tbl\]:Rcv:Points(?: |$)', tail):
                return None  # A pending award line is not a complete credit inventory.
            for line in text[:text.rfind('\n') + 1].splitlines():
                parsed = route_pattern.fullmatch(line)
                if parsed is None or (parsed['local_level'] is not None) != local:
                    continue
                message = parsed['message']
                if not re.match(contact.prefix() + r'\[Tbl\]:Rcv:Points(?: |$)', message):
                    continue
                try:
                    stamp = int(time.mktime(time.strptime(parsed['timestamp'], '%y%m%d %H:%M:%S')) * 1000)
                except (ValueError, OverflowError):
                    return None
                if not ready_ms <= stamp <= end_ms:
                    continue
                candidate_count += 1
                match = task.patterns()['reward'].fullmatch(message)
                if (candidate_count > task.RECORD_LIMIT or match is None or len(message) > 2048
                        or parsed['local_level'] == '2'
                        or task._int(int(match['teamup']), -0x80000000) is None):
                    return None
                if int(match['xp']) or int(match['influence']):
                    key = (identity['map_id'], stamp, message)
                    if key in seen:
                        return None
                    seen.add(key)
    xp, influence = 0, 0
    positive = []
    for credit in credits:
        fields = credit['fields']
        points = {key: task._int(int(fields[key]))
                  for key in ('xp', 'influence', 'debt', 'prestige', 'supergroup')}
        if any(value is None for value in points.values()) or any(
                points[key] != 0 for key in ('debt', 'prestige', 'supergroup')):
            return None
        xp += points['xp']; influence += points['influence']
        if xp > 0x7fffffff or influence > 0x7fffffff:
            return None
        if points['xp'] or points['influence']:
            positive.append(credit)
    if not positive or len(positive) != len(seen):
        return None  # No native award permits no reward-field serialization drift.
    return {'format': 1, 'verified': True,
        'scope': 'owned_supported_map_exact_native_point_credits_before_ordinary_logout',
        'connection': identity, 'ready_utc_ms': ready_ms, 'logout_utc_ms': end_ms,
        'reward_connection_windows': [{'connection': connection, 'end_utc_ms': end}
                                      for connection, end in windows],
        'logout_timer_evidence': logout, 'logout_delivery': delivery,
        'native_log_timestamp_precision_ms': 1000,
        'duplicate_positive_credit_policy': 'reject_even_mirrored_logger_routes',
        'record_limit': task.RECORD_LIMIT, 'candidate_count': candidate_count,
        'parsed_reward_count': len(credits), 'positive_credit_count': len(positive),
        'experiencepoints_delta': xp, 'influencepoints_delta': influence,
        'records': credits, 'sql_game_mutations_performed': False,
        'combat_defeat_verified': False, 'reward_source_classification_verified': False}


def native_logout_position(logs, delivery, ready_utc_ms, now_utc_ms):
    """Read the terminal position paired with this ordinary logout timer.

    The stock 30-second PeriodicInfo observation can precede the player's last
    movement. The stock logout location instead records the entity being saved.
    Keep the same owned routes/identity and require the timer and location in
    order in one route at the same native timestamp. Duplicate logger routes
    must agree; this observation alone never proves SQL commit or connection.
    """
    number = character_events.NUMBER
    timer_pattern = re.compile('^' + entity_name_prefix() + r' -?\d+ '
        r'\[Disconnect:Logout timer expired\] [^\r\n]+$')
    position_pattern = re.compile('^' + entity_name_prefix() + r' -?\d+ '
        r'Logout location : map (?P<map_id>[1-9][0-9]*) '
        r'\((?P<x>' + number + r') (?P<y>' + number + r') (?P<z>' + number + r')\) [^\r\n]+$')
    observations = []
    for path, text in logs:
        timer = None
        for message, route in entity_records([(path, text)]):
            if timer_pattern.fullmatch(message):
                timer = route
                continue
            match = position_pattern.fullmatch(message)
            if match is None or timer is None or match['map_id'] != '1':
                continue
            if route['log_timestamp'] != timer['log_timestamp']:
                continue
            utc_ms = int(time.mktime(time.strptime(route['log_timestamp'], '%y%m%d %H:%M:%S')) * 1000)
            if not (ready_utc_ms <= utc_ms <= now_utc_ms
                    and -999 <= utc_ms - delivery['sent_utc_ms'] <= LOGOUT_MAX_AGE_MS):
                continue
            coordinates = [float(match[key]) for key in ('x', 'y', 'z')]
            require(all(math.isfinite(value) and abs(value) <= 1000000 for value in coordinates)
                    and above_native_fall_floor(coordinates[1]),
                    'Native logout position is nonfinite, out of bounds or at the fall floor')
            observations.append(dict(route, utc_ms=utc_ms, position=coordinates,
                map_id=1, account=ACCOUNT, name=CHARACTER, logout_timer_evidence=timer,
                source='current_owned_server_entity_log_ordinary_logout_position'))
    if not observations:
        return None
    first = observations[0]
    require(all(value['utc_ms'] == first['utc_ms'] and value['position'] == first['position']
                for value in observations), 'Ambiguous native character logout positions')
    return first


def ready_record(logs):
    """CLIENT_READY runs after the graphical client loads its world assets.

    The earlier DbServer connected flag only records map assignment. This
    current-session marker is emitted after resumeCharacter accepts CLIENT_READY.
    """
    pattern = re.compile('^' + entity_name_prefix() + r' -?\d+ Connection:ResumeCharacter from '
        r'127\.0\.0\.1:(?P<port>[1-9][0-9]{0,4}) AuthName "COHLOCAL"(?: [^\r\n]*)?$')
    for message, record in entity_records(logs):
        match = pattern.fullmatch(message)
        if match and int(match['port']) <= 65535:
            return dict(record, account=ACCOUNT, name=CHARACTER,
                source='current_owned_mapserver_CLIENT_READY_resumeCharacter_success', loaded_world_assets=True)
    return None


# 0.13.61: the row a new character keeps when its first zone never started.
# At Enter Game the DbServer writes the created character to SQL
# (handlePlayerContainerLoaded -> updateAuthUserData -> containerUpdate(..., TRUE)
# clears just_created) before setNewMap asks for its zone. When that start
# fails, doneWaitingChoosePlayerFailed therefore unloads it instead of deleting
# it (Thor 0.13.59, Mercy Island: "Someone unloaded a player during map
# transfer"), and the row stays: name, account and start zone, LoginCount NULL,
# no class, origin, powers or costume. Only a MapServer writes those, so that
# character never entered the game. Resume first character creation removes
# exactly that row; anything else in the inventory is still refused.
ENTS_TEMPLATE = 'data/server/db/templates/ents.template'
UNENTERED_NULL_FIELDS = {
    'ents': ('class', 'origin', 'level', 'experiencepoints', 'influencepoints',
             'description', 'motto', 'datecreated', 'logincount'),
    'ents2': ('curbuild', 'originalprimary', 'originalsecondary')}
UNENTERED_RECORD_FIELDS = {
    'ents': ('containerid', 'staticmapid', 'mapid', 'playertype', 'accesslevel', 'active'),
    'ents2': ('containerid', 'subid', 'influencetype', 'praetorianprogress', 'playersubtype')}
UNENTERED_REOPEN = ('{name} was created but never entered the game (its first zone did not start), so there is '
                    'nothing to reopen. Use Resume first character creation: it removes that unfinished character '
                    'so you can create it again.')
STATION_TRAVEL_NAME = ("Station travel (Game's own zone travel off) follows only a character named THORHERO. "
                       "Turn Game's own zone travel back on to play {name}.")


def ents_family_tables(template, expected_tables):
    """Every table of the DbServer's Ents template, Ents first (what sqlDeleteContainer clears)."""
    require(isinstance(template, str) and len(template) <= 4 * 1024 * 1024 and isinstance(expected_tables, dict),
            'Ents template is unreadable')
    children = sorted({name.lower() for name in
                       re.findall(r'^[ \t]*([A-Za-z_][A-Za-z0-9_]*)\[[^\]\r\n]+\]\.', template, re.M)})
    tables = ('ents',) + tuple(children)
    require('ents' not in children and {'ents2', 'powers', 'costumeparts'} <= set(children) and len(tables) <= 128
            and all(dbserver.IDENTIFIER.fullmatch(table) and isinstance(expected_tables.get(table), list)
                    and expected_tables[table][:2] == ['containerid', 'active' if table == 'ents' else 'subid']
                    for table in tables),
            'Ents template tables differ from the schema contract')
    return tables


def validate_character_rows(rows, baseline, inventory, attributes, auth_id, *,
                            existing_identity=None, expected_login_count=1, name=None):
    """Reject provisional rows and bind every child to the observed player."""
    require(isinstance(rows, dict) and set(rows) == set(evidence.SELECTED), 'Character snapshot tables differ')
    evidence.validate_attributes(attributes)
    require(type(auth_id) is int and auth_id > 0, 'Character account identity is missing')
    parents = rows['ents']
    if not parents: return None
    require(len(parents) == 1, 'Character name is ambiguous')
    parent = parents[0]
    identifier = parent.get('containerid')
    require(type(identifier) is int and identifier > 0, 'Character ID is invalid')
    if existing_identity is None:
        require(identifier not in {r['containerid'] for r in baseline},
                'Character was present before this graphical session')
    else:
        require(evidence._same({key: parent[key] for key in evidence.IDENTITY_FIELDS}, existing_identity)
                and sum(evidence._same(row, existing_identity) for row in baseline) == 1,
                'Existing character identity differs from the preserved baseline')
    require(parent.get('name') == (CHARACTER if name is None else name) and parent.get('authname') == ACCOUNT
            and parent.get('authid') == auth_id, 'Character/account SQL identity differs')
    if not parent.get('class') or not parent.get('origin') or not parent.get('logincount'):
        return None
    require(type(expected_login_count) is int and 0 < expected_login_count < 2**31
            and type(parent['logincount']) is int and parent['logincount'] == expected_login_count,
            'Character LoginCount differs from the required graphical session')
    known = {row['id'] for row in attributes['attributes']}
    for table, selected in evidence.SELECTED.items():
        fields = set(selected) | ({'logincount'} if table == 'ents' else set())
        values = rows[table]
        if not values: return None
        require(isinstance(values, list) and all(isinstance(row, dict) and set(row) == fields for row in values),
                'Character snapshot fields differ: ' + table)
        require(all(type(row['containerid']) is int and row['containerid'] == identifier for row in values),
                'Character child references another parent: ' + table)
        if table in ('ents', 'ents2'):
            require(len(values) == 1, 'Expected one character parent/extension row')
        if table != 'ents':
            keys = [row['subid'] for row in values]
            require(all(type(key) is int and key >= 0 for key in keys) and keys == sorted(set(keys)),
                    'Duplicate, unordered or invalid character child keys')
            require(table != 'ents2' or keys == [0], 'Character extension must have subid zero')
        for row in values:
            for field in evidence.ATTRIBUTE_FIELDS.get(table, ()):
                value = row[field]
                require((table == 'costumeparts' and (value is None or type(value) is int and value == 0))
                        or type(value) is int and value > 0 and value in known,
                        'Character attribute is absent from the accepted mapping: ' + table + '.' + field)
    new_identity = {key: parent[key] for key in evidence.IDENTITY_FIELDS}
    if existing_identity is None:
        current = [row for row in inventory if row['containerid'] != identifier]
        require(current == baseline and inventory == sorted(baseline + [new_identity], key=lambda r: r['containerid']),
                'Existing character identities changed or unexpected characters were created')
    else:
        require(evidence._same(inventory, baseline),
                'Character inventory changed while reopening the preserved character')
    return {'identity': new_identity, 'login_count': expected_login_count, 'rows': rows}


ANIMATION_COUNTER_LINE = re.compile(rb'^COH_ANIM_CERT_V1 schema=1 pack=([0-9a-f]{64}) '
    rb'opened=(\d{1,20}) certified=(\d{1,20}) fallback=(\d{1,20}) crypto_failed=(\d{1,20}) raw_bytes=(\d{1,20}) '
    rb'hash_us=(\d{1,20}) stock_us=(\d{1,20}) skipped_rot_keys=(\d{1,20}) skipped_pos_keys=(\d{1,20}) '
    rb'scanned_rot_keys=(\d{1,20}) scanned_pos_keys=(\d{1,20})$')
ANIMATION_COUNTER_KEYS = ('opened', 'certified', 'fallback', 'crypto_failed', 'raw_bytes',
    'hash_us', 'stock_us', 'skipped_rot_keys', 'skipped_pos_keys', 'scanned_rot_keys', 'scanned_pos_keys')


def observe_animation_counter_bytes(state, output):
    """Observe complete source-pinned rows from this owned console only.

    A missing/partial/malformed row is unknown evidence, never activation or
    readiness. Scan append bytes once and retain at most one bounded partial row.
    """
    import native_map_startup_contract as startup
    size, offset = len(output), state.get('offset', 0)
    if size < offset:
        state['observation'] = {'status': 'unknown_console_truncated', 'observed': False}
        state['offset'], state['tail'] = size, b''
        return True
    raw = state.get('tail', b'') + bytes(output[offset:size])
    lines = raw.split(b'\n')
    state['offset'], state['tail'] = size, lines.pop()[-4096:]
    changed = False
    for line in lines:
        match = ANIMATION_COUNTER_LINE.fullmatch(line.rstrip(b'\r'))
        if match is None or match[1].decode() != startup.PACK_SHA256:
            continue
        values = {name: int(match[index + 2]) for index, name in enumerate(ANIMATION_COUNTER_KEYS)}
        if (any(value > 2**64 - 1 for value in values.values())
                or values['certified'] + values['fallback'] > values['opened']):
            continue
        rows = state.get('rows', 0)
        if rows >= 64:
            continue
        state['rows'] = rows + 1
        state['observation'] = {'status': 'actual_owned_native_console_counter', 'observed': True,
            'pack_sha256': match[1].decode(), 'counter_rows_observed': state['rows'], **values}
        changed = True
    return changed


def observe_owned_launch_memory(child, proc_root=Path('/proc')):
    """Once-only kernel memory observation for the exact owned Linux child.

    VmHWM is this launch process's lifetime peak through this status read. Wine
    or FEX workers, DbServer and client processes are neither scanned nor added.
    """
    result = {'status': 'unavailable', 'observed': False,
        'scope': 'owned_linux_launch_process_only_at_first_native_ready',
        'peak_scope': 'kernel_VmHWM_for_this_process_lifetime_to_status_read',
        'includes_other_wine_fex_workers': False, 'includes_dbserver_or_client': False,
        'aggregate_mapserver_peak_measured': False, 'pss_measured': False,
        'linux_pid': None, 'process_starttime_ticks': None,
        'kernel_vm_hwm_bytes': None, 'vm_rss_bytes': None}
    try:
        process = getattr(child, 'process', None)
        pid, poll = getattr(process, 'pid', None), getattr(process, 'poll', None)
        if type(pid) is not int or pid <= 0 or not callable(poll):
            raise ValueError('Owned launch process interface unavailable')
        result['linux_pid'] = pid
        if poll() is not None:
            raise ValueError('Owned launch leader already exited')
        if base.WineProcessOwner.process_stat(Path(proc_root) / 'self')['pid'] != os.getpid():
            raise ValueError('Direct owned-launch PID view unavailable; no alternate process guessed')
        path = Path(proc_root) / str(pid)
        before = base.WineProcessOwner.process_stat(path)
        if before['pid'] != pid or before['state'] == 'Z' or before['starttime'] <= 0:
            raise ValueError('Owned launch process identity unavailable')
        with (path / 'status').open('rb') as source:
            raw = source.read(64 * 1024 + 1)
        if len(raw) > 64 * 1024:
            raise ValueError('Owned launch status exceeded bound')
        fields = {}
        for line in raw.splitlines():
            name, separator, value = line.partition(b':')
            if separator and name in (b'Pid', b'VmHWM', b'VmRSS'):
                tokens = value.split()
                if (name in fields or len(tokens) != (1 if name == b'Pid' else 2)
                        or not tokens[0].isdigit() or len(tokens[0]) > 20
                        or name != b'Pid' and tokens[1] != b'kB'):
                    raise ValueError('Owned launch status fields malformed')
                fields[name] = int(tokens[0])
        if (set(fields) != {b'Pid', b'VmHWM', b'VmRSS'} or fields[b'Pid'] != pid
                or not 0 < fields[b'VmRSS'] <= fields[b'VmHWM'] <= (2**63 - 1) // 1024):
            raise ValueError('Owned launch memory fields unavailable or inconsistent')
        after = base.WineProcessOwner.process_stat(path)
        if (after['pid'] != pid or after['starttime'] != before['starttime']
                or after['state'] == 'Z' or poll() is not None):
            raise ValueError('Owned launch process exited or changed identity')
        result.update(status='observed_owned_linux_launch_process', observed=True,
            process_starttime_ticks=before['starttime'], kernel_vm_hwm_bytes=fields[b'VmHWM'] * 1024,
            vm_rss_bytes=fields[b'VmRSS'] * 1024)
    except (OSError, ValueError, KeyError, IndexError) as failure:
        result['reason'] = str(failure)[:200]
    return result


def native_bin_writes(runtime, since_utc_ms, limit=48):
    """Diagnostic: .bin files this MapServer wrote while starting (text re-parse).

    A development-mode MapServer rewrites a .bin after parsing its source text
    because the prepared .bin was missing or judged stale. Bounded; never gates.
    """
    if runtime is None or type(since_utc_ms) is not int:
        return None
    names, total = [], 0
    for relative in ('data/bin', 'data/server/bin'):
        try:
            entries = list(os.scandir(Path(runtime) / relative))
        except OSError:
            continue
        for entry in entries[:4096]:
            if not entry.name.lower().endswith('.bin'):
                continue
            try:
                info = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode) and info.st_mtime_ns // 1000000 >= since_utc_ms:
                total += 1
                if len(names) < limit:
                    names.append(relative[5:] + '/' + entry.name)
    return {'format': 1, 'count': total, 'names': sorted(names), 'limit': limit,
            'since_utc_ms': since_utc_ms}


def observe_ready_fx_provider(runtime, prepared_runtime_identity, prepared_payload):
    """Once-only optional private FX byte observation after native readiness.

    Reads one bounded no-follow descriptor, retaining provider/ancestor ownership
    and before/after identity. This observes remaining cache bytes, not which
    provider the native loader opened. Failure is an explicit unknown receipt.
    """
    started, total = time.monotonic(), 0
    result = {'status': 'unknown', 'observed': False, 'actual_payload': None,
        'payload_bytes_hashed': 0, 'hash_elapsed_seconds': None,
        'native_provider_open_observed': False,
        'native_provider_open_status': 'unknown_without_native_io_trace',
        'projected_payload_present': None, 'full_original_payload_present': None,
        'matches_preparation_payload': None}
    descriptor = None
    try:
        if runtime is None:
            raise ValueError('Owned runtime path unavailable')
        runtime = Path(runtime)
        root = runtime.lstat()
        actual_root = {'device': root.st_dev, 'inode': root.st_ino, 'uid': root.st_uid,
                       'mode': stat.S_IMODE(root.st_mode)}
        if not stat.S_ISDIR(root.st_mode) or actual_root != prepared_runtime_identity:
            raise ValueError('Prepared private runtime identity changed')
        ancestors = {}
        for directory in (runtime, runtime / 'data', runtime / 'data/bin'):
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != root.st_uid:
                raise ValueError('Private FX ancestor changed or is linked')
            ancestors[directory] = server_fx_catalog._unchanged_leaf(info)
        provider = runtime / server_fx_catalog.TARGET
        descriptor = os.open(provider, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != root.st_uid
                or not 0 < info.st_size <= server_cache_package.MAX_FILE):
            raise ValueError('FX provider is not a bounded owned single-link regular file')
        before = server_fx_catalog._unchanged_leaf(info)
        if server_fx_catalog._unchanged_leaf(provider.lstat()) != before:
            raise ValueError('FX descriptor/path provider differs')
        digest = hashlib.sha256()
        with os.fdopen(descriptor, 'rb', closefd=False) as source:
            for raw in iter(lambda: source.read(1024 * 1024), b''):
                total += len(raw)
                if total > info.st_size:
                    raise ValueError('Private FX provider grew during observation')
                digest.update(raw)
        if (total != info.st_size or server_fx_catalog._unchanged_leaf(os.fstat(descriptor)) != before
                or server_fx_catalog._unchanged_leaf(provider.lstat()) != before
                or any(server_fx_catalog._unchanged_leaf(directory.lstat()) != old
                       for directory, old in ancestors.items())):
            raise ValueError('Private FX provider/ancestor changed during observation')
        pin = {'bytes': total, 'sha256': digest.hexdigest()}
        result.update(status='actual_owned_private_fx_bytes_after_native_ready', observed=True,
            actual_payload=pin, projected_payload_present=pin == server_fx_catalog.PROJECTED,
            full_original_payload_present=pin == server_fx_catalog.BASE,
            matches_preparation_payload=pin == prepared_payload)
    except (OSError, ValueError) as failure:
        result.update(status='unknown_optional_fx_observation_failed', reason=str(failure)[:200])
    finally:
        if descriptor is not None: os.close(descriptor)
        result.update(payload_bytes_hashed=total,
                      hash_elapsed_seconds=round(time.monotonic() - started, 6))
    return result


# Wine leader/worker ownership sampling (health()). One observation reads the state of every
# process and thread; CI run 43808003132 at 3 s still spent 328,000 of the supervisor's 464,000
# file calls of a reopen session on these reads (527,000 unthrottled), so a scan costs about a
# thousand calls and ran once in 2.6 s before.
LINEAGE_OBSERVATION_SECONDS = 15


def zone_tree_collision(missions):
    """(names, data cache identity fields, mission leaf count) of the shared zone tree's collision leaves.

    0.13.84, test option (COH_MISSION_MAPS=1): the mission maps' own leaves beside the zones'. A
    tree with them has its own data cache identity, so the tree without them is kept as it is
    and each is prepared once.
    """
    import zone_index
    names = zone_index.COLLISION_FILES
    identity = {'zone_collision_sha256': zone_index.COLLISION_FILES_SHA256}
    if not missions:
        return names, identity, 0
    import mission_index
    require(not set(mission_index.COLLISION_FILES) & set(names) and len(set(mission_index.COLLISION_FILES))
            == len(mission_index.COLLISION_FILES), 'Mission collision leaves repeat zone leaves')
    identity['mission_collision_sha256'] = mission_index.COLLISION_FILES_SHA256
    return names + mission_index.COLLISION_FILES, identity, len(mission_index.COLLISION_FILES)


class LocalCharacterServer(login.LocalLoginServer):
    require_empty_account = False
    requires_saved_character = False
    REPORT_KEY = 'character_creation'
    # Maps this flow starts itself; external requests for them are left alone.
    EXTERNAL_SESSION_MAPS = frozenset({1})
    def __init__(self, owner):
        request_at, request_utc_ms = time.monotonic(), int(time.time() * 1000)
        reset_character()
        super().__init__(owner)
        self.map_process = None
        self.map_previous = None
        self.map_progress_next = 0
        self.character_next = 0
        self.query_count = 0
        self.baseline = None
        self.snapshot = None
        self.auth_id = None
        self.manual_atlas_startup = None
        self.zone_travel_decided = False
        self.external_maps = None
        self.external_maps_query = None
        self.external_maps_next = 0
        self.creation_report = {'session_id': owner.args.session_id, 'account': ACCOUNT,
            'name': CHARACTER, 'map_id': 1, 'verified': False, 'connected_on_atlas': False,
            'committed_sql_verified': False, 'requested_logout_observed': False, 'logout_timer_observed': False,
            'disconnected_before_sql': False, 'forced_stop_before_save': False,
            'reopen_verified': False, 'gameplay_verified': False, 'map_samples': [], 'character_samples': []}
        self.ctx.report[self.REPORT_KEY] = self.creation_report
        self.initial_startup_timing = self.begin_startup_timing(
            'initial_guest_service_request', now=request_at, utc_ms=request_utc_ms)

    def bind_session_character(self, identity):
        """Name this session's character from its verified SQL row (bind_character).

        The caller has already proved the row is this session's: the preserved
        ID 1 (Reopen) or the account's newly created character (creation).
        """
        require(type(identity) is dict and type(identity.get('containerid')) is int
                and identity['containerid'] > 0 and identity.get('authname') == ACCOUNT,
                'The local character is not one of the COHLOCAL account; preserve all data and export the report')
        name = bind_hero(identity.get('name'), identity['containerid'])
        self.creation_report['name'] = name
        events = self.creation_report.get('immediate_native_events')
        if name != LEGACY_CHARACTER and isinstance(events, dict):
            events.update(used=False, legacy_sorted_logs_used_for_ready_or_ground=True,
                          reason='The native console producer reports only THORHERO; '
                                 'this character is observed through the stock entity logs')
        self.require_station_travel_name()
        return name

    def require_station_travel_name(self):
        """Station travel (Game's own zone travel off) follows only THORHERO.

        The native monorail producer reports only THORHERO. Which travel this
        session uses is known once prepare_runtime has installed the DbServer
        layer (the game's own travel needs the external-maps layer). Thor
        0.13.62: Reopen binds the name in its baseline, before that layer;
        asking then read "no layer" as station travel and refused Ralakar
        with Game's own zone travel on.
        """
        if (CHARACTER_BOUND and CHARACTER != LEGACY_CHARACTER
                and getattr(self, 'zone_travel_decided', False) is True
                and getattr(self, 'monorail_enabled', lambda: False)()):
            raise base.DiagnosticError(STATION_TRAVEL_NAME.format(name=CHARACTER))

    def decide_zone_travel(self):
        """The DbServer layer is installed: station or the game's own travel is fixed for this session."""
        self.zone_travel_decided = True
        self.require_station_travel_name()

    def begin_startup_timing(self, kind, *, map_id=None, epoch=None, resident=False, now=None, utc_ms=None):
        """Observe the existing lifecycle without granting readiness or a budget.

        The initial clock starts when the guest constructs this requested
        service, before its initialize/PG/Wine/ODBC/preparation work. Android
        tap-to-guest transport and work before construction are not measured.
        A zoning clock starts when this supervisor accepts the request, before
        its baseline protocol query and destination preparation.
        """
        row = {'format': 1, 'kind': kind, 'map_id': map_id, 'epoch': epoch,
            'destination_already_resident': resident, 'status': 'readiness_not_observed',
            'clock': 'guest_monotonic_seconds', 'clock_valid': True, 'points': {},
            'request_boundary_observed': True,
            'android_tap_boundary_measured': False,
            'dependency_state_at_request': 'already_running_for_zoning' if epoch is not None else 'not_observed',
            'baseline_destination_not_started': False,
            'readiness_proof': None, 'client_world_ready_observed': False,
            'movement_readiness_measured': False, 'physical_60_second_acceptance_validated': False}
        self.creation_report.setdefault('map_startup_timing', []).append(row)
        self.mark_startup_timing(row, 'request', now=now, utc_ms=utc_ms)
        return row

    def mark_startup_timing(self, row, phase, *, now=None, utc_ms=None):
        """Clock failures are diagnostics only; never alter lifecycle checks."""
        if row is None or phase in row['points']:
            return
        pairs = {'request_to_map_ready_seconds': ('request', 'map_ready_observed'),
            'process_spawn_to_map_ready_seconds': ('map_spawn_requested', 'map_ready_observed'),
            'request_to_process_spawn_seconds': ('request', 'map_spawn_requested'),
            'dependency_start_seconds': ('dependencies_start', 'dependencies_ready'),
            'runtime_database_route_seconds': ('runtime_database_route_start', 'dependencies_ready'),
            'request_to_client_world_ready_seconds': ('request', 'client_world_ready_observed')}
        try:
            now = time.monotonic() if now is None else now
            utc_ms = int(time.time() * 1000) if utc_ms is None else utc_ms
        except (OSError, ValueError, OverflowError):
            row.update(clock_valid=False, clock_error='clock_unavailable')
            row.update({name: None for name in pairs})
            return
        valid = type(now) in (int, float) and math.isfinite(now)
        previous = list(row['points'].values())
        if not valid or previous and now < previous[-1]['monotonic_seconds']:
            row.update(clock_valid=False, clock_error='nonfinite_or_reversed_monotonic_observation')
            row.update({name: None for name in pairs})
            return
        row['points'][phase] = {'monotonic_seconds': now, 'utc_ms': utc_ms}
        for name, (start, end) in pairs.items():
            points = row['points']
            row[name] = (round(points[end]['monotonic_seconds'] - points[start]['monotonic_seconds'], 6)
                if row['clock_valid'] and start in points and end in points else None)
        if phase == 'map_ready_observed':
            row.update(status='map_readiness_observed',
                readiness_proof='existing_owned_completed_tick_and_DbServer_endpoint_status',
                timing_scope='sampled_upper_bound_including_protocol_observer_delay')
            # Android timestamps receipt on its own monotonic clock. This
            # reports the existing readiness proof; it grants no lifecycle
            # transition and never combines the guest and Android clocks.
            if (row.get('kind') == 'initial_guest_service_request' and row.get('epoch') is None
                    and row.get('destination_already_resident') is False
                    and type(row.get('map_id')) is int and row['map_id'] in (1, 5)
                    and row.get('clock_valid') is True and row.get('request_boundary_observed') is True
                    and row.get('baseline_destination_not_started') is True
                    and 'request' in row['points'] and 'map_spawn_requested' in row['points']):
                event = getattr(self.ctx, 'event', None)
                if not callable(event):
                    row['map_server_ready_event_error'] = 'event_unavailable'
                else:
                    try:
                        event('map_server_ready_observed', format=1, session_id=self.owner.args.session_id,
                            request_kind='initial_guest_service_request', epoch=None, destination_already_resident=False,
                            map_id=row['map_id'], readiness_proof=row['readiness_proof'],
                            process_spawn_observed=True, native_ready_observed=True)
                    except OSError as failure:
                        row['map_server_ready_event_error'] = type(failure).__name__
        if phase == 'client_world_ready_observed':
            row['client_world_ready_observed'] = True

    def map_startup_timing(self, map_id):
        pending = getattr(self, 'pending', None)
        if pending is None:
            row = getattr(self, 'initial_startup_timing', None)
            if row is None:
                # Older retained callers/host fixtures can construct the
                # object without __init__. Never invent their earlier clock.
                row = self.initial_startup_timing = self.begin_startup_timing('initial_boundary_unavailable')
                row['points'].pop('request', None)
                row['request_boundary_observed'] = False
        else:
            row = pending.get('startup_timing')
            if row is None:
                row = pending['startup_timing'] = self.begin_startup_timing('zoning_supervisor_request',
                    map_id=map_id, epoch=pending.get('epoch'),
                    resident=map_id in getattr(self, 'maps', {}),
                    now=pending.get('preparation_started_monotonic'),
                    utc_ms=pending.get('preparation_started_utc_ms'))
        row['map_id'] = map_id
        return row

    def initialize(self):
        """Check the requested operation against SQL before starting Wine.

        An initialized PostgreSQL profile is not evidence that native creation
        ever saved a character. Resuming that first creation is explicit and
        never removes or replaces the persistent profile; the only row it
        removes is a character that never entered the game (unentered_creation,
        0.13.61; any name since 0.13.62), and the report keeps that row.
        """
        timing = getattr(self, 'initial_startup_timing', None)
        if (timing is not None and timing.get('kind') == 'initial_guest_service_request'
                and timing.get('request_boundary_observed') is True and 'request' in timing['points']):
            timing['runtime_database_route_scope'] = (
                'guest private-profile/PostgreSQL initialization through Wine/init and intervening display/setup '
                'to ODBC/private DbServer preparation and DbServer readiness/schema snapshot; '
                'contiguous wall-clock route, not exclusive dependency CPU time')
            self.mark_startup_timing(timing, 'runtime_database_route_start')
        resume = getattr(self.owner.args, 'resume_empty_profile', False)
        require(type(resume) is bool, 'Invalid first-creation resume request')
        self.creation_report['resume_first_creation_requested'] = resume
        require(not (self.requires_saved_character and resume),
                'First-creation resume is separate from saved-character reopen')
        if not self.requires_saved_character:
            if resume:
                require(self.profile.is_dir() and not self.profile.is_symlink()
                        and login.profile_record(self.profile / 'profile.json')['initialized'] is True,
                        'Resume first character creation requires the existing initialized profile; preserve all data')
            else:
                require(not self.profile.exists() and not self.profile.is_symlink(),
                        'Character profile already exists; use Resume first character creation only if it has no characters')
        super().initialize()
        reused = self.report.get('profile_reused') is True
        require(self.requires_saved_character or reused is resume,
                'First-creation request does not match persistent profile reuse; preserve all data')
        presence = self.sql("SELECT CASE WHEN to_regclass('dbo.ents') IS NULL THEN 'missing' ELSE 'present' END;", game=True)
        require(presence in ('missing', 'present'), 'Character inventory table identity is unreadable; preserve all data')
        inventory = self.inventory() if presence == 'present' else []
        require(type(inventory) is list, 'Character inventory is unreadable; preserve all data')
        eligibility = {'format': 1, 'checked_before_wine': True,
            'operation': 'reopen_saved_character' if self.requires_saved_character else
                'resume_first_creation' if resume else 'fresh_first_creation',
            'resume_first_creation_requested': resume, 'profile_reused': reused,
            'inventory_table_present': presence == 'present', 'character_count': len(inventory),
            'empty_inventory_verified': not inventory, 'sql_game_mutations_performed': False,
            'committed_character_rows_verified': False, 'eligible': False}
        self.creation_report['profile_eligibility'] = eligibility
        self.ctx.report['character_profile_eligibility'] = eligibility
        if self.requires_saved_character:
            require(inventory,
                    'No saved character exists in this preserved profile. Use Resume first character creation, then save normally before Reopen.')
            require(all(type(row) is dict and set(row) == set(evidence.IDENTITY_FIELDS)
                        and type(row.get('name')) is str and type(row.get('authname')) is str
                        and type(row.get('containerid')) is int and row['containerid'] > 0
                        and type(row.get('authid')) is int and 0 < row['authid'] <= 4294967295
                        for row in inventory),
                    'Character inventory contains incomplete or invalid identities; preserve all data and export the report')
            # 0.13.87: the account's heroes, whatever their names and IDs. The launch expects the one
            # played last (hero_order); the player chooses in the game's own character list.
            auth_ids = {row.get('authid') for row in inventory}
            require(all(row.get('authname') == ACCOUNT for row in inventory) and len(auth_ids) == 1,
                    'The saved game holds a character of another account than COHLOCAL; preserve all characters')
            auth_id = inventory[0]['authid']
            require(len({row['name'] for row in inventory}) == len(inventory)
                    and len({row['containerid'] for row in inventory}) == len(inventory),
                    'Two characters of the saved game share a name or an ID; preserve all characters')
            # 0.13.88: a saved game that knows the Primalist class may hold a Primalist; its class
            # name joins the expected names here, before the heroes' rows are checked against them
            # (prepare_runtime, which adds it to this session's server tree, runs later).
            eligibility['primalist_class_number'] = self.accept_stored_primalist()
            all_rows = self.heroes_rows([row['containerid'] for row in inventory])
            committed, unfinished = [], []
            for identity in inventory:
                rows = all_rows[identity['containerid']]
                parents = rows.get('ents', [])
                if (len(parents) == 1 and type(parents[0].get('logincount')) is int
                        and 0 < parents[0]['logincount'] < 2**31 - 1):
                    committed.append((identity, rows, parents[0]['logincount']))
                else:
                    unfinished.append((identity, rows))
            if not committed and len(inventory) == 1:
                # Thor 0.13.60: the row a failed first zone left was reported as
                # an unexplained missing baseline. Nothing is changed here.
                name = self.bind_session_character(inventory[0])
                require(self.unentered_creation(inventory, all_rows[inventory[0]['containerid']]) is None,
                        UNENTERED_REOPEN.format(name=name))
                require(False, 'Saved ' + name + ' has no committed login baseline; preserve all data and export the report')
            require(committed, 'No hero of this saved game has a committed login baseline; preserve all data and export the report')
            eligibility['unfinished_characters'] = []
            for identity, rows in unfinished:
                # A hero created from the character list whose first zone never started: the game
                # cannot enter it (it has no class or costume), so it is removed like the first one.
                record = self.unfinished_hero(identity, rows)
                require(record is not None, 'Saved ' + str(identity.get('name'))[:20] + ' has no committed login '
                        'baseline and is not an unfinished creation; preserve all data and export the report')
                eligibility['unfinished_characters'].append(self.remove_unfinished_hero(record))
                eligibility['sql_game_mutations_performed'] = True
            if unfinished:
                inventory = self.inventory()
                require(inventory == [identity for identity, _, _ in committed],
                        'The saved game changed while an unfinished character was removed; export this report')
                eligibility['character_count'] = len(inventory)
            for identity, rows, count in committed:
                require(valid_character_name(identity.get('name')),
                        'A saved hero has a name the game does not accept; preserve all data and export the report')
            order = self.hero_order([identity for identity, _, _ in committed])
            identity, rows, count = next(item for item in committed if item[0]['containerid'] == order[0])
            name = self.bind_session_character(identity)
            eligibility.update(character_name=name, hero_count=len(committed),
                               expected_character_id=identity['containerid'])
            for other, other_rows, other_count in committed:
                snapshot = validate_character_rows(other_rows, inventory, inventory,
                    self.schema['expected_attributes'], auth_id,
                    existing_identity=other, expected_login_count=other_count,
                    name=other['name'])
                require(snapshot is not None,
                        'Saved ' + other['name'] + "'s powers or costume are incomplete; preserve all data and export the report")
            eligibility['committed_character_rows_verified'] = True
        else:
            unentered = self.unentered_creation(inventory) if inventory and resume else None
            if unentered is not None:
                eligibility['unentered_character'] = dict(unentered, removed=False)
                eligibility['unentered_character'] = self.remove_unentered_creation(unentered)
                eligibility['sql_game_mutations_performed'] = True
                inventory = self.inventory()
                eligibility.update(character_count=len(inventory), empty_inventory_verified=not inventory)
            require(not inventory,
                    'First character creation requires a completely empty inventory. Existing characters were preserved; use Reopen for your saved character.')
            high_water = self.sql("SELECT dbo.coh_container_high_water('dbo.ents'::regclass);", game=True) if presence == 'present' else '0'
            require(high_water == '0',
                    'This empty profile has already allocated character IDs. Creation ID 1 cannot be qualified; preserve all data and export the report instead of resetting it.')
            eligibility.update(character_id_high_water=0, supported_first_character_id=1)
        eligibility['eligible'] = True

    def payloads(self):
        super().payloads()
        receipt_path = self.owner.args.assets / 'native-responsiveness.json'
        candidate_receipt = dbserver.load_json(receipt_path, 4 * 1024 * 1024) if receipt_path.exists() else None
        archive, metrics, option = self.select_game_archive(self.owner.args.assets, os.environ)
        if option is not None:
            self.creation_report['server_option'] = option
        if metrics:
            import armport_server_metrics_contract as observer
            observer.verify_archive(archive)
        payload_key = base.file_hash(archive) if candidate_receipt is not None or metrics else device.MAP_PROGRESS_PACKAGE_SHA256
        destination = self.owner.root / ('character-map-payload-' + payload_key[:16])
        require(not destination.is_symlink(), 'Linked Atlas payload refused')
        if not destination.exists():
            pending = self.owner.root / ('character-map-pending-' + base.secrets.token_hex(8))
            try:
                login.extract_regular(archive, pending)
                self.verify_map_payload(pending, candidate_receipt)
                pending.rename(destination)
            finally:
                if pending.exists(): shutil.rmtree(pending)
        self.map_package = self.verify_map_payload(destination, candidate_receipt)
        self.map_package_dir = destination
        self.map_manifest_sha256 = base.file_hash(destination / 'game-package.json')
        self.map_contract = game.mapserver_progress_contract(self.map_package, destination / 'MapServer.exe')
        self.creation_report['mapserver_producer'] = self.map_contract['producer']

    @staticmethod
    def select_game_archive(assets, environ):
        """Return (archive, metrics, option report) for this runtime inventory.

        0.13.52: an APK may carry the admitted metrics server as a second archive
        (armport_server_option). Without the launch option the unchanged
        device-proven game-package.tar.gz runs and no metrics path is taken.
        """
        archive = assets / 'game-package.tar.gz'
        metrics = (assets / 'armport-server-metrics-binding.json').exists()
        runtime_manifest = assets / 'runtime-manifest.json'
        inventory = dbserver.load_json(runtime_manifest) if runtime_manifest.is_file() else {}
        require(metrics == ('armport_server_metrics' in inventory),
                'Metrics admission and runtime inventory must be installed together')
        if 'armport_server_option' not in inventory:
            return archive, metrics, None
        import armport_server_metrics_contract as observer
        option = observer.admitted_archive_name(inventory)
        require(metrics, 'Server option requires its runtime binding')
        requested = environ.get(observer.OPTION_REQUEST) == '1'
        if requested:
            archive = assets / option
        return archive, requested, {'format': 1, 'offered': True, 'requested': requested,
            'archive': archive.name, 'default_archive': observer.GAME_ARCHIVE}

    @staticmethod
    def verify_map_payload(directory, candidate_receipt=None):
        path = directory / 'game-package.json'
        require(path.is_file() and not path.is_symlink(), 'Missing or linked Atlas package receipt')
        package = dbserver.load_json(path)
        dbserver.verify_inventory(directory, package['files'], manifest='game-package.json', binary=True)
        for name in package['files']: base.verify_pe32(directory / name)
        previous, metrics = package, None
        if 'armport_server_metrics' in package:
            import armport_server_metrics_contract as observer
            previous, metrics = observer.verified_previous(directory / 'MapServer.exe', package)
        candidate = 'native_responsiveness' in previous
        if candidate:
            import native_responsiveness_contract as native_candidate
            require(candidate_receipt is not None
                    and native_candidate.embedded_receipt(previous) == native_candidate.validate_receipt(candidate_receipt),
                    'Atlas candidate differs from the installed source receipt')
        else:
            require(candidate_receipt is None
                    and (metrics is not None or base.file_hash(path) == device.MAP_PROGRESS_PACKAGE_SHA256)
                    and previous.get('repository_commit') == device.MAP_PROGRESS_COMMIT,
                    'Atlas package differs from the device-qualified progress donor')
        require(package.get('source_commit') == device.SOURCE_COMMIT
                and package.get('data_commit') == device.DATA_COMMIT
                and package.get('postgresql_persistence_fixture') is False,
                'Atlas package provenance or fixture mode differs')
        game.game_loopback_contract(previous)
        game.game_listener_contract(previous)
        contract = game.mapserver_progress_contract(package, directory / 'MapServer.exe')
        require(candidate or metrics is not None or contract['producer'] == device.MAP_PROGRESS_PRODUCER,
                'Atlas progress producer differs')
        return package

    def prepare_runtime(self):
        prepared_at = time.monotonic()
        phase_at, phases = prepared_at, {}
        self.creation_report['server_preparation_phase_seconds'] = phases
        self.map_startup_timing(None)['preparation_phase_seconds'] = phases

        def checkpoint(name):
            nonlocal phase_at
            now = time.monotonic()
            phases[name], phase_at = round(now - phase_at, 6), now

        super().prepare_runtime()
        # 0.13.85: the Primalist's definition files, used when the archetype is on for this saved game.
        import single_player_content
        self.single_player_content = None
        if getattr(self, 'primalist', False):
            self.single_player_content = single_player_content.load(self.owner.args.assets)
            require(self.single_player_content is not None, 'This app carries no Primalist content')
            self.creation_report['single_player_content'] = self.single_player_content.summary()
            self.ctx.report['single_player_content'] = self.creation_report['single_player_content']
        checkpoint('base_schema_and_native_runtime')
        # 0.13.67, read-only: what earlier sessions left in the private state folder
        # (Thor 0.13.66: 13.2 GB of state; zone sessions never returned their data tree).
        try:
            self.ctx.report['state_inventory'] = state_inventory(self.owner.root)
        except OSError as failure:
            self.ctx.report['state_inventory'] = {'error': type(failure).__name__}
        source = self.owner.work / 'data'
        require(source.is_dir() and not source.is_symlink(), 'Verified private client data is missing')
        receipt = self.ctx.report.get('client_worktree', {})
        require(receipt.get('imported_inputs_readonly') is True,
                'Atlas requires the already protected private client worktree')
        import zone_asset_package
        self.zone_asset_document = None
        self.zone_asset_exclusions = set()
        if zone_asset_package.present(self.owner.args.assets):
            self.zone_asset_document = zone_asset_package.package(self.owner.args.assets)
            self.zone_asset_exclusions = {name[5:] for name in self.zone_asset_document['files']}
            import kings_row_beacon_package
            _, kings_lock = kings_row_beacon_package.read_manifest(
                self.owner.args.assets / kings_row_beacon_package.MANIFEST,
                self.owner.args.assets / kings_row_beacon_package.LOCK)
            self.kings_row_beacon_lock = kings_lock
            self.kings_row_beacon_graph = {'verified': True, 'map_id': 5,
                'installation_deferred': True, 'native_graph_readback_qualified': True,
                'physical_zoning_verified': False, 'manifest_sha256': kings_lock['manifest']['sha256']}
            self.creation_report['kings_row_beacon_graph'] = self.kings_row_beacon_graph
            self.ctx.report['kings_row_beacon_graph'] = self.kings_row_beacon_graph
        if zone_asset_package.present(self.owner.args.assets, audio=True):
            audio_document = zone_asset_package.package(self.owner.args.assets, audio=True)
            self.zone_asset_exclusions.update(name[5:] for name in audio_document['files'])
        required_geometry = None
        if (self.owner.args.assets / 'atlas-beacons.zip').exists() or (self.owner.args.assets / 'atlas-beacon-manifest.json').exists():
            import atlas_beacon_package
            geometry_preparation = atlas_beacon_package.ensure_required_geometry(
                self.owner.work, self.owner.args.assets, self.ctx)
            required_geometry = geometry_preparation['identity']
            self.creation_report['atlas_required_geometry'] = geometry_preparation
            self.ctx.report['atlas_required_geometry'] = geometry_preparation
        checkpoint('required_original_geometry')
        # Wine FolderCache does not enumerate directory symlinks as directories.
        # Mirror actual directories as the accepted client worktree does, then
        # link individual immutable files. Keep caches/configuration private.
        source_info = source.stat()
        cache_native_package = self.data_cache_native_package()
        identity = {'format': 2, 'source_data': str(source.resolve(strict=True)),
            'source_device': source_info.st_dev, 'source_inode': source_info.st_ino,
            'source_roots': [{'path': str(root.resolve(strict=True)),
                              'identity': server_data_cache.fingerprint(root.resolve(strict=True), directory=True)}
                             for root in (self.owner.work, self.owner.args.game_data)],
            'client_inputs': {key: receipt[key] for key in ('import', 'cache_archive_sha256',
                'prerequisites_archive_sha256', 'prerequisites_manifest_sha256', 'normalized_mtime_epoch')},
            'world_manifest_sha256': world.MANIFEST_SHA256, 'world_archive_sha256': world.ARCHIVE_SHA256,
            'avatar_manifest_sha256': avatar.MANIFEST_SHA256, 'avatar_archive_sha256': avatar.ARCHIVE_SHA256,
            'schema_manifest_sha256': dbserver.DEVICE_SCHEMA_MANIFEST,
            'server_cache_compatibility_sha256': hashlib.sha256(
                server_data_cache.canonical(server_cache_package.compatibility_identity())).hexdigest(),
            'native_closure_sha256': hashlib.sha256(server_data_cache.canonical({
                'source_commit': cache_native_package.get('source_commit', device.SOURCE_COMMIT),
                'data_commit': cache_native_package.get('data_commit', device.DATA_COMMIT),
                'files': cache_native_package['files']})).hexdigest()}
        if required_geometry is not None:
            identity['required_geometry'] = required_geometry
        if getattr(self, 'single_player_content', None) is not None:
            # Trees with and without the replaced definition files never serve each other.
            identity['single_player_content'] = self.single_player_content.identity
        selection = shared_server_selection(source)
        if selection is not None:
            # A generation without these folders must never serve a private-only start.
            identity['shared_server_data'] = selection
        projection = server_input_projection(self.map_package, self.map_package_dir / 'MapServer.exe')
        if projection is not None:
            identity['server_input_projection'] = {key: value for key, value in projection.items()
                if key not in ('armport_server_metrics', 'retained_native_source_sha256')}
            if 'armport_server_metrics' in projection:
                # Cache identity describes the authenticated unchanged input
                # projection; the separate report names the actual new PE.
                identity['server_input_projection'].update(native_consumer_sha256=SERVER_TEXTURE_EXCLUSION_MAP,
                    native_source_sha256=SERVER_TEXTURE_EXCLUSION_SOURCE, native_bytes_changed=False)
            self.creation_report['server_input_projection'] = dict(projection)
        self.server_data_identity = identity
        self.server_data_receipt = receipt
        initial_map = self.initial_map_preparation()
        for name, record in self.map_package['files'].items():
            target = self.runtime / name
            if target.exists():
                require(not target.is_symlink() and base.file_hash(target) == record['sha256'],
                        'Atlas and local DbServer dependency closures differ: ' + name)
            else:
                shutil.copyfile(self.map_package_dir / name, target)
                target.chmod(0o400)
        self.manual_atlas_startup = install_manual_atlas_dbserver(self.owner.args.assets, self.runtime, self.package)
        if self.manual_atlas_startup is not None:
            self.creation_report['manual_atlas_startup'] = self.manual_atlas_startup
        self.decide_zone_travel()
        checkpoint('native_dependencies_and_manual_atlas')
        if initial_map is None or initial_map == 5 or (initial_map == 1 and self.requires_saved_character
                and getattr(self, 'overlap_client_initialization', False) is True):
            # The saved location is authoritative before native startup. Both
            # supported saved worlds use the authenticated minimal DbServer
            # layout and their own map runtime. Atlas reuses the same cache
            # generation as an earlier real return trip; the live DbServer's
            # schema/configuration is never moved under the running process.
            # None: no zone before Enter Game (the game's own travel); Atlas
            # Park is prepared only if the game asks for it.
            self.atlas_preparation_deferred = True
            self.atlas_layout_decided = True        # 14.0.16: see character_zoning.shared_route_possible
            self.creation_report['atlas_preparation_deferred'] = {
                'reason': ('character_zone_started_at_enter_game' if initial_map is None else
                           'saved_character_starts_in_kings_row' if initial_map == 5 else
                           'saved_atlas_owned_map_client_initialization'), 'map_id': initial_map,
                'dbserver_layout': 'authenticated_minimal_private_runtime',
                'atlas_native_started': False, 'atlas_data_mirror_started': False,
                'atlas_graph_prepared': False, 'sql_game_mutations_performed': False}
            return
        self.atlas_layout_decided = True            # Atlas Park's own tree is this session's layout
        self.prepare_atlas_data(self.runtime, identity, receipt, prepared_at, phases, checkpoint)

    def accept_added_temporary_powers(self, before, after):
        """ARM64 option: accept a reopen whose only power change is a server grant.

        Ordinary play can receive a temporary power (Thor 0.13.39 reopen:
        temporary_powers.temporary_powers.brawl_tranq). The existing delta
        resolver must show every prior power preserved by uniqueid with all
        semantic fields, contiguous native indexes, nothing deleted or changed,
        and only added rows resolving under temporary_powers. The x86 client
        keeps the original strict comparison unchanged.
        """
        if os.environ.get('COH_CLIENT_ARCH', 'x86') != 'arm64':
            return False
        delta = stock_power_delta(before['rows']['powers'], after['rows']['powers'],
            self.schema['expected_attributes']['attributes'])
        added = delta.get('added_powers') or []
        accepted = (delta.get('prior_powers_preserved_by_uniqueid') is True
            and delta.get('all_prior_semantic_fields_preserved') is True
            and delta.get('current_native_indexes_contiguous') is True
            and delta.get('deleted_uniqueids') == [] and delta.get('changed_prior_powers') == []
            and delta.get('after_power_count') == delta.get('before_power_count', -1) + len(added)
            and len(added) > 0 and all(isinstance(item.get('resolved_power'), str)
                and item['resolved_power'].startswith('temporary_powers.') for item in added))
        if accepted:
            self.creation_report['accepted_temporary_power_grants'] = {'format': 1,
                'policy': 'arm64_added_temporary_powers_only', 'power_delta': delta,
                'sql_game_mutations_performed': False}
        return accepted

    def initial_map_preparation(self):
        """Creation and the legacy Atlas reopen retain their qualified layout."""
        return 1

    def prepare_atlas_data(self, runtime, identity, receipt, prepared_at, phases, checkpoint):
        """Prepare exactly one private Atlas provider, on initial use or demand."""
        source = self.owner.work / 'data'
        self.data_cache = server_data_cache.ServerDataCache(self.owner.root, identity,
            self.owner.args.session_id, self.ctx,
            legacy_identity_validator=lambda old: self.legacy_data_identity_matches(old, identity, receipt))
        reused = self.data_cache.checkout(runtime / 'data')
        checkpoint('server_data_cache_checkout')
        if reused:
            for name in self.schema['files']:
                server_data_cache.ServerDataCache.restore_schema(self.schema_dir / name,
                                                                  runtime / name, runtime)
            staged = dict(self.data_cache.record['stats'], linked_immutable_files=0,
                          copied_private_files=0, preserved_schema_files=len(self.schema['files']))
            checkpoint('warm_schema_restore')
        else:
            probe_roots = identity['shared_server_data']['shared_top_level'] if 'shared_server_data' in identity else ()
            staged = self.stage_map_data(source, runtime / 'data', cache_recorder=self.data_cache,
                                         skip_top_level=probe_roots)
            checkpoint('cold_server_data_mirror')
            self.data_cache.seal(runtime / 'data', staged)
            checkpoint('cold_server_data_receipt_seal')
        if 'shared_server_data' in identity:
            self.creation_report['shared_server_data'] = self.link_shared_server_data(runtime, identity)
            self.ctx.report['shared_server_data'] = self.creation_report['shared_server_data']
            checkpoint('shared_server_data_link')
        if self.map_package.get('native_monorail') is not None:
            # A reviewed MapServer-only bridge must retain the exact parser and
            # schema ancestry before donor caches can accelerate a fresh install.
            # Fail closed on an unproved binary instead of quietly parsing cold.
            self.creation_report['server_cache_native_compatibility'] = server_cache_package.verify_mapserver_compatibility(
                runtime / 'MapServer.exe', self.map_package)
        try:
            donor_identity = server_cache_package.build_expected_identity(runtime / 'data',
                runtime / 'MapServer.exe', mapserver_package=self.map_package)
            self.creation_report['prepared_server_caches'] = server_cache_package.install(
                self.owner.args.assets / server_cache_package.ARCHIVE, runtime / 'data',
                donor_identity, context=self.ctx)
        except (ValueError, OSError) as failure:
            # Derived caches are optional. Exact native/source mismatches leave
            # existing generated bins and the ordinary loader fully in charge.
            self.creation_report['prepared_server_caches'] = {'format': 1,
                'status': 'skipped_native_fallback', 'reason': str(failure)[:300], 'installed_files': 0}
        self.drop_single_player_stale_bins(runtime / 'data', self.creation_report['prepared_server_caches'],
                                           self.creation_report)
        checkpoint('prepared_server_definition_caches')
        self.creation_report['server_fx_catalog'] = server_fx_catalog.install(
            self.owner.args.assets, runtime, context=self.ctx,
            mapserver_package=self.map_package)
        self.ctx.report['server_fx_catalog'] = self.creation_report['server_fx_catalog']
        checkpoint('server_fx_catalog')
        # The stock Pig reader can consume unchanged animation bytes without
        # moving or invalidating the preserved server data/cache generation.
        # An invalid present package fails preparation; never launch a bad pig.
        animation = self.owner.args.assets / 'server-animations.pigg'
        animation_manifest = self.owner.args.assets / 'server-animation-manifest.json'
        if animation.exists() or animation_manifest.exists():
            import server_animation_package
            installed = server_animation_package.install(animation, animation_manifest,
                runtime, context=self.ctx, mapserver_package=self.map_package)
            self.creation_report['server_animation_pack'] = installed
            self.ctx.report['server_animation_pack'] = installed
        checkpoint('server_animation_pack')
        beacon_archive = self.owner.args.assets / 'atlas-beacons.zip'
        beacon_manifest = self.owner.args.assets / 'atlas-beacon-manifest.json'
        if beacon_archive.exists() or beacon_manifest.exists():
            import atlas_beacon_package
            installed = atlas_beacon_package.install(beacon_archive, beacon_manifest,
                runtime, context=self.ctx,
                imported_inputs_readonly=receipt.get('imported_inputs_readonly'),
                mapserver_package=self.map_package,
                input_proof_sink=lambda proof: setattr(self, 'atlas_collision_input_proof', proof),
                source_cache_identity=self.data_cache.identity, owner_root=self.owner.root,
                source_input_proof=getattr(self, 'kings_collision_input_proof', None),
                source_input_manifest_sha256=getattr(self, 'kings_row_beacon_lock', {}).get('manifest', {}).get('sha256'))
            self.creation_report['atlas_beacon_graph'] = installed
            self.ctx.report['atlas_beacon_graph'] = installed
        checkpoint('atlas_beacon_graph')
        self.creation_report['private_map_data'] = {'source_worktree': self.owner.work.name,
            'imported_inputs_readonly': True, 'private_server_config': True,
            'private_cache_roots': ['bin', 'geobin', 'server/bin'],
            'directory_layout': 'real_directories_with_individual_immutable_file_links',
            'preparation_elapsed_seconds': round(time.monotonic() - prepared_at, 6),
            'preparation_phase_seconds': dict(phases),
            'server_data_cache': self.data_cache.summary, **staged}
        self.record_startup_preparation(1, runtime,
            self.creation_report.get('server_fx_catalog', {}),
            self.creation_report.get('server_animation_pack', {}),
            self.creation_report.get('atlas_beacon_graph', {}),
            self.creation_report['private_map_data']['preparation_elapsed_seconds'], phases)
        # A collision certificate is useful only until the other supported
        # world has its own durable proof. Do not retain both 8,000-leaf Python
        # inventories for the gameplay lifetime once both runtimes exist.
        self.kings_collision_input_proof = None
        if getattr(self, 'kings_row_prepared', None) is not None:
            self.atlas_collision_input_proof = None

    def prepare_atlas_runtime(self):
        """Build Atlas for its selected saved startup or actual native transfer.

        The live DbServer keeps its original schema and credential paths. The
        new Atlas process receives its own data/cache/config tree; no mutable
        directory is renamed under a running native service.
        """
        if not getattr(self, 'atlas_preparation_deferred', False):
            return self.runtime
        if getattr(self, 'atlas_map_runtime', None) is not None:
            # Name the first failure: on the Thor (20261127-035141) the reason was in one
            # early-start field only and both later attempts said just "did not complete".
            first = getattr(self, 'atlas_preparation_failure', None)
            require(getattr(self, 'atlas_runtime_prepared', False),
                    'Earlier Atlas preparation did not complete' + (' (' + first + ')' if first else '')
                    + '; preserve data and export')
            return self.atlas_map_runtime
        try:
            return self.prepare_atlas_runtime_once()
        except Exception as failure:
            if getattr(self, 'atlas_map_runtime', None) is not None:
                self.atlas_preparation_failure = str(failure)[:300]
            raise

    def prepare_atlas_runtime_once(self):
        target = self.runtime.with_name(self.runtime.name + '-atlas-park')
        require(not target.exists() and not target.is_symlink(), 'Atlas session runtime already exists')
        target.mkdir(mode=0o700)
        (target / 'data').mkdir(mode=0o700)
        (target / 'tools').mkdir(mode=0o700)
        # Record ownership immediately so failed preparation remains attributable
        # and only proved cleanup can return a checked-out cache generation.
        self.atlas_map_runtime = target
        for name in self.schema['files']:
            destination = target / name
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            server_data_cache.ServerDataCache.restore_schema(self.schema_dir / name, destination, target)
        self.copy_kings_native_dependencies(target)
        started = phase_at = time.monotonic()
        phases = {}
        def checkpoint(name):
            nonlocal phase_at
            now = time.monotonic()
            phases[name], phase_at = round(now - phase_at, 6), now
        self.prepare_atlas_data(target, self.server_data_identity, self.server_data_receipt,
                                started, phases, checkpoint)
        config = target / 'data/server/db/servers.cfg'
        server_data_cache.ServerDataCache.restore_schema(self.runtime / 'data/server/db/servers.cfg', config, target)
        self.atlas_runtime_prepared = True
        self.creation_report['atlas_preparation_deferred'].update(
            atlas_data_mirror_started=True, atlas_graph_prepared=True,
            completed_on_demand=True, runtime=target.name)
        return target

    def persist_startup_observation(self):
        """Retain bounded activation evidence even before character acceptance."""
        rows = self.creation_report.get('map_startup_observation') or {}
        timings = self.creation_report.get('map_startup_timing') or []
        if not rows and not timings:
            return
        self.ctx.report['map_startup_observation'] = rows
        state = getattr(self.ctx, 'state', None)
        if state is None:  # Isolated host fixtures have no report state directory.
            return
        value = {'format': 1, 'session_id': self.owner.args.session_id,
            'status': 'observations_only', 'physical_startup_gain_validated': False,
            'maps': rows, 'map_startup_timing': timings}
        try:
            raw = json.dumps(base.redacted_value(value, self.ctx.secrets), indent=2) + '\n'
            require(len(raw.encode()) <= 256 * 1024, 'Startup observation exceeded bounded receipt')
            base.private_write(Path(state) / 'map-startup-observation.json', raw)
            # Recovery already carries this normal state file. Never upgrade
            # running/failed character acceptance because observations exist.
            base.private_write(Path(state) / 'latest-report.json', base.report_document(self.ctx.report, self.ctx.secrets))
        except (OSError, base.DiagnosticError) as failure:
            self.creation_report['map_startup_observation_write_failure'] = str(failure)[:200]

    def record_startup_preparation(self, map_id, runtime, fx, animation, graph, elapsed, phases):
        runtime = Path(runtime)
        actual_map = server_cache_package.file_pin(runtime / 'MapServer.exe')
        declared_map = self.map_package['files']['MapServer.exe']
        require(actual_map['sha256'] == declared_map['sha256']
                and (declared_map.get('bytes', declared_map.get('size')) in (None, actual_map['bytes'])),
                'Startup observation found a different installed MapServer')
        provider = runtime / server_fx_catalog.TARGET
        fx_observation = {'status': fx.get('status', 'unknown'),
            'logical_provider': server_fx_catalog.TARGET, 'actual_payload': None,
            'private_owned_regular_provider': False, 'projected_payload_present': False,
            'native_provider_open_observed': False, 'native_provider_open_status': 'unknown_without_native_io_trace'}
        if os.path.lexists(provider):
            info = provider.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == runtime.lstat().st_uid:
                fx_observation['actual_payload'] = server_cache_package.file_pin(provider)
                fx_observation['private_owned_regular_provider'] = True
                fx_observation['projected_payload_present'] = fx_observation['actual_payload'] == server_fx_catalog.PROJECTED
        root_info = runtime.lstat()
        row = {'format': 1, 'map_id': map_id, 'runtime': runtime.name,
            'private_runtime_identity': {'device': root_info.st_dev, 'inode': root_info.st_ino,
                'uid': root_info.st_uid, 'mode': stat.S_IMODE(root_info.st_mode)},
            'preparation_finished_utc_ms': int(time.time() * 1000), 'preparation_elapsed_seconds': elapsed,
            'preparation_phase_seconds': dict(phases), 'actual_installed_mapserver': actual_map,
            'source_package_mapserver_pin_equal': True, 'launched': False, 'launcher_pid': None,
            'native_ready_verified': False, 'native_ready_elapsed_seconds': None,
            'server_fx_provider': fx_observation,
            'animation_storage': {'installed': animation.get('installed', False), 'payload': animation.get('pigg'),
                'native_certificate': {'status': 'unknown_until_actual_owned_console_counter', 'observed': False}},
            'collision_input_proof': {key: graph.get(key) for key in ('status', 'input_validation',
                'input_files_checked', 'input_payload_bytes_hashed', 'input_full_byte_proof_reused_files',
                'input_full_byte_proof_reused_bytes', 'input_full_byte_proof_reuse_policy',
                'input_validation_basis', 'input_full_byte_proof_reuse_basis', 'same_process_shared_certificate_exported')},
            'gameplay_or_collision_parity_certified_by_observation': False}
        self.creation_report.setdefault('map_startup_observation', {})[str(map_id)] = row
        self.persist_startup_observation()

    def sample_startup_observation(self, *, force=False):
        rows = getattr(self, 'creation_report', {}).get('map_startup_observation', {})
        if not rows:
            return
        now = time.monotonic()
        if not force and now < getattr(self, '_startup_observation_next', 0):
            return
        self._startup_observation_next = now + 10
        maps = dict(getattr(self, 'maps', {}))
        if self.map_process is not None and not maps:
            maps[1] = {'process': self.map_process, 'ready': self.creation_report.get('map_ready') is True}
        scans = getattr(self, '_startup_observation_scans', None)
        if scans is None:
            scans = self._startup_observation_scans = {}
        changed = False
        for map_id, owned in maps.items():
            row, child = rows.get(str(map_id)), owned.get('process')
            if row is None or child is None:
                continue
            runtime = (getattr(self, 'kings_row_runtime', None) if map_id == 5
                       else getattr(self, 'atlas_map_runtime', getattr(self, 'runtime', None)))
            if row['launcher_pid'] is None:
                if runtime is not None:
                    actual = server_cache_package.file_pin(Path(runtime) / 'MapServer.exe')
                    require(actual == row['actual_installed_mapserver'],
                            'Owned launched MapServer differs from the prepared byte proof')
                    row['actual_launched_mapserver'] = actual
                    arguments = getattr(child.process, 'args', None)
                    row['launch_path_binding_observed'] = (isinstance(arguments, (list, tuple))
                        and base.windows_path(Path(runtime) / 'MapServer.exe') in arguments
                        and '--chdir=' + str(runtime) in arguments)
                row.update(launched=True, launcher_pid=child.process.pid,
                    launch_utc_ms=owned.get('launch_utc_ms', getattr(self, 'map_launch_utc_ms', None)),
                    native_process_launch_binding='exact_owned_ctx_start_child_for_this_private_runtime')
                changed = True
            scan = scans.setdefault(child, {})
            if observe_animation_counter_bytes(scan, getattr(child, 'output', b'')):
                row['animation_storage']['native_certificate'] = scan['observation']
                changed = True
            if owned.get('ready') is True and row['native_ready_verified'] is False:
                row.update(native_ready_verified=True,
                    native_ready_elapsed_seconds=round(now - child.started, 6),
                    native_ready_time_scope='sampled_upper_bound_after_owned_existing_protocol_tick_gate; observer_delay_not_bounded')
                row['owned_launch_memory_at_first_native_ready'] = observe_owned_launch_memory(child)
                row['native_bin_writes'] = native_bin_writes(runtime, row.get('launch_utc_ms'))
                if getattr(self, 'single_player_content', None) is not None:
                    # The server has loaded its definitions: the class list it used (rebuilt when
                    # the stale one was dropped) must hold the Primalist.
                    import single_player_content
                    row['single_player_class_compiled'] = single_player_content.class_compiled(Path(runtime) / 'data')
                    row['single_player_bins_kept'] = self.keep_single_player_bins(
                        Path(runtime) / 'data', row['single_player_class_compiled'])
                row['server_fx_provider']['post_native_ready'] = observe_ready_fx_provider(
                    runtime, row['private_runtime_identity'], row['server_fx_provider']['actual_payload'])
                changed = True
        if changed or force:
            self.persist_startup_observation()

    def dbserver_environment(self, environment):
        environment = super().dbserver_environment(environment)
        environment.pop(external_maps.DB_ENVIRONMENT, None)
        environment.pop(external_maps.DB_DIRECTORY_ENVIRONMENT, None)
        if self.manual_atlas_startup is not None:
            environment[MANUAL_ATLAS_ENVIRONMENT] = '1'
            self.external_maps_environment(environment)
        self.dbserver_idle_wait_environment(environment)
        self.dbserver_local_market_environment(environment)
        return environment

    def dbserver_local_market_environment(self, environment):
        """14.0.19: the DbServer answers the auction house itself (the device runs no AuctionServer).

        Only with the app's "Auction house" option (COH_LOCAL_MARKET=1), a DbServer whose layer
        says it knows the three variables, and the app's price table as pinned. The slots of the
        saved game are one file in its own folder, beside its database: the app moves, keeps and
        replaces the two together. Without all of that the DbServer is given nothing and answers
        "auctionhouse not connected" as before.
        """
        for name in (DBSERVER_MARKET_ENVIRONMENT, DBSERVER_MARKET_PRICES_ENVIRONMENT, DBSERVER_MARKET_STATE_ENVIRONMENT):
            environment.pop(name, None)
        requested = os.environ.get(LOCAL_MARKET_ENV) == '1'
        contract = ((self.manual_atlas_startup or {}).get('external_maps') or {}).get('local_market_contract')
        supported = (isinstance(contract, dict) and contract.get('environment_variable') == DBSERVER_MARKET_ENVIRONMENT
                     and contract.get('price_table_variable') == DBSERVER_MARKET_PRICES_ENVIRONMENT
                     and contract.get('slots_file_variable') == DBSERVER_MARKET_STATE_ENVIRONMENT
                     and contract.get('acknowledgement') == DBSERVER_MARKET_ACK)
        record = {'format': 1, 'requested': requested, 'supported_by_the_dbserver': supported, 'enabled': False,
                  'reason': None, 'price_table': None, 'slots_file': None, 'acknowledged': None, 'ready': None,
                  'off': None, 'lines': {}, 'unlock_all_requested': os.environ.get('COH_UNLOCK_ALL') == '1'}
        if requested and supported:
            try:
                table = self.owner.args.assets / LOCAL_MARKET_PRICES['name']
                slots = self.profile / LOCAL_MARKET_SLOTS_NAME
                paths = (base.windows_path(table), base.windows_path(slots))
                if not (table.is_file() and not table.is_symlink()
                        and table.stat().st_size == LOCAL_MARKET_PRICES['bytes']
                        and base.file_hash(table) == LOCAL_MARKET_PRICES['sha256']):
                    record['reason'] = 'price_table_missing_or_different'
                elif slots.is_symlink() or (slots.exists() and not slots.is_file()) or not self.profile.is_dir():
                    record['reason'] = 'slots_file_is_not_a_private_file'
                elif any(len(path) > LOCAL_MARKET_PATH_LIMIT or '"' in path for path in paths):
                    record['reason'] = 'path_too_long'
                else:
                    environment[DBSERVER_MARKET_ENVIRONMENT] = '1'
                    environment[DBSERVER_MARKET_PRICES_ENVIRONMENT], environment[DBSERVER_MARKET_STATE_ENVIRONMENT] = paths
                    record.update(enabled=True, price_table=dict(LOCAL_MARKET_PRICES),
                                  slots_file={'name': LOCAL_MARKET_SLOTS_NAME, 'present_at_start': slots.is_file(),
                                              'bytes_at_start': slots.stat().st_size if slots.is_file() else 0})
            except (OSError, AttributeError, TypeError) as error:
                record['reason'] = 'not_checked: ' + type(error).__name__
        else:
            record['reason'] = 'not_requested' if not requested else 'dbserver_without_the_market'
        report = getattr(self, 'creation_report', None)
        if isinstance(report, dict):
            report['local_market'] = record
        try:
            self.ctx.report['local_market'] = record
        except (AttributeError, TypeError):
            pass
        self.market_scanned = 0
        return record

    def tick_local_market(self, now=False):
        """Every ten seconds of the session, and when asked: the market's new console lines."""
        try:
            moment = time.monotonic()
            if not now and moment < getattr(self, 'market_look_next', 0):
                return None
            self.market_look_next = moment + 10
            return self.note_local_market(self.process.output)
        except base.Cancelled:
            raise
        except Exception:
            return None

    def note_local_market(self, output):
        """What the DbServer's market said on its console since the last look (bytes; read in place).

        The acknowledgement, what it loaded, why it is off if it is, and how many lines of each kind
        it printed (login, inventory, run, commit, abort, npc_sold, npc_bought, hero_saved, ...).
        Evidence for the report only; nothing is decided here.
        """
        record = (getattr(self, 'creation_report', None) or {}).get('local_market')
        if not isinstance(record, dict) or not record.get('enabled'):
            return record
        if record.get('acknowledged') is not True:
            record['acknowledged'] = output.find(DBSERVER_MARKET_ACK.encode()) >= 0
        prefix, start = DBSERVER_MARKET_LINE.encode(), getattr(self, 'market_scanned', 0)
        for _ in range(4096):
            at = output.find(prefix, start)
            end = output.find(b'\n', at) if at >= 0 else -1
            if end < 0:
                break                   # none, or a line still being written: next time
            words = bytes(output[at + len(prefix):min(end, at + len(prefix) + 240)]).decode('ascii', 'replace').split()
            start = end + 1
            if not words:
                continue
            kind = words[0][:32]
            record['lines'][kind] = record['lines'].get(kind, 0) + 1
            fields = dict(word.split('=', 1) for word in words[1:] if '=' in word)
            if kind == 'ready':
                record['ready'] = {key: fields.get(key) for key in ('heroes', 'slots', 'put_back')}
            elif kind == 'off':
                record['off'] = ' '.join(words[1:])[:120]
            elif kind in ('prices', 'inventory') and len(record['lines']) <= 64:
                record['last_' + kind] = {key: value[:24] for key, value in list(fields.items())[:6]}
            elif kind == 'slots' and words[1:2] == ['written']:
                # 14.0.21: the market says so at each write of the slots file.
                record['slots_written'] = record.get('slots_written', 0) + 1
                record['last_slots_written'] = {key: fields.get(key, '')[:12] for key in ('heroes', 'slots')}
            elif kind == 'untraded':
                # 14.0.21: a listing or a bid for an item no trader deals in, refused.
                record['untraded_refused'] = record.get('untraded_refused', 0) + 1
                rest = ' '.join(words[2:])          # "item=<type> <name> <level>": the identifier has spaces
                record['last_untraded'] = rest[5:125] if rest.startswith('item=') else ''
        self.market_scanned = start
        # 14.0.21 (Thor, 2026-12-23: the report had the slots file only as it was at the start):
        # the file as it is at this look; the last look of a session is its end.
        try:
            slots = self.profile / LOCAL_MARKET_SLOTS_NAME
            if isinstance(record.get('slots_file'), dict) and not slots.is_symlink():
                record['slots_file'].update(present_at_last_look=slots.is_file(),
                                            bytes_at_last_look=slots.stat().st_size if slots.is_file() else 0)
        except (OSError, AttributeError, TypeError):
            pass
        return record

    def dbserver_idle_wait_environment(self, environment):
        """14.0.18: the DbServer's main loop waits for the network while nothing is pending.

        Thor 14.0.16: the DbServer used 20 % of a processor core through the whole session, 14 of
        them in system calls: its loop woke every millisecond with nothing to do. The on-demand
        zone layer now waits up to DBSERVER_IDLE_WAIT_MS instead (a packet still ends the wait at
        once; 1 ms while SQL is in flight). Only with the app's "servers rest while idle" option
        (COH_SERVER_IDLE_REST=1) and a DbServer whose layer says it knows the variable.
        """
        environment.pop(DBSERVER_IDLE_WAIT_ENVIRONMENT, None)
        requested = os.environ.get(SERVER_IDLE_REST_ENV) == '1'
        contract = ((self.manual_atlas_startup or {}).get('external_maps') or {}).get('idle_wait_contract')
        supported = (isinstance(contract, dict) and contract.get('environment_variable') == DBSERVER_IDLE_WAIT_ENVIRONMENT
                     and contract.get('whole_milliseconds') == [2, 50])
        record = {'format': 1, 'requested': requested, 'supported_by_the_dbserver': supported,
                  'environment_variable': DBSERVER_IDLE_WAIT_ENVIRONMENT,
                  'milliseconds': DBSERVER_IDLE_WAIT_MS if requested and supported else None,
                  'acknowledged': None, 'physical_saving_measured': False}
        if requested and supported:
            environment[DBSERVER_IDLE_WAIT_ENVIRONMENT] = str(DBSERVER_IDLE_WAIT_MS)
        report = getattr(self, 'creation_report', None)
        if isinstance(report, dict):
            report['dbserver_idle_wait'] = record
        try:
            self.ctx.report['dbserver_idle_wait'] = record
        except (AttributeError, TypeError):
            pass
        return record

    def note_dbserver_acknowledgements(self, text):
        """Whether the DbServer printed that its idle wait is on (the line of wine_external_maps.c)."""
        record = (getattr(self, 'creation_report', None) or {}).get('dbserver_idle_wait')
        if isinstance(record, dict) and record.get('milliseconds') is not None:
            record['acknowledged'] = (DBSERVER_IDLE_WAIT_ENVIRONMENT + ' active: the main loop waits for the network while '
                                      'nothing is pending, at most ms=' + str(record['milliseconds'])) in str(text)
        # 14.0.19: and its market (the same console, read in place; the session looks again while it runs).
        self.tick_local_market(now=True)

    def external_maps_environment(self, environment):
        """On-demand zone requests (launch option), only with the exact DbServer layer.

        Off unless COH_EXTERNAL_MAPS=1 and the installed DbServer is the
        external-maps layer; otherwise the DbServer behaves as before.
        """
        report = getattr(self, 'creation_report', None)
        if getattr(self, 'external_maps', None) is not None:
            # One supervisor per DbServer process; a relaunch keeps Launcher behaviour.
            report['external_maps']['later_dbserver_launch_without_requests'] = True
            return
        requested = os.environ.get(external_maps.ENABLE_ENVIRONMENT) == '1'
        layer = (self.manual_atlas_startup or {}).get('external_maps')
        record = {'format': 1, 'requested': requested, 'enabled': False,
                  'dbserver_layer': None if layer is None else layer.get('build_input_sha256')}
        if isinstance(report, dict):
            report['external_maps'] = record
        if not requested or layer is None or not isinstance(report, dict):
            record['reason'] = ('not_requested' if not requested else 'dbserver_without_external_maps_layer'
                                if layer is None else 'no_session_report')
            return
        parent = self.owner.args.state
        name = 'external-map-requests-' + self.owner.args.session_id
        windows = base.windows_path(parent / name)
        if len(windows) > external_maps.DIRECTORY_LIMIT or '"' in windows:
            record['reason'] = 'request_directory_path_too_long'
            return
        self.external_maps = external_maps.ExternalMapSupervisor.create(
            parent, name, **self.external_maps_options())
        environment[external_maps.DB_ENVIRONMENT] = '1'
        environment[external_maps.DB_DIRECTORY_ENVIRONMENT] = windows
        record.update(enabled=True, reason=None, supervisor=self.external_maps.report(),
                      weekly_tf_config=self.write_weekly_tf_config())

    def session_map_options(self):
        """Extra arguments for every MapServer this session owns; none by default."""
        return []

    def write_weekly_tf_config(self):
        """The one config every DbServer map start reads; absent from the pinned data."""
        path = self.runtime / WEEKLY_TF_CONFIG_PATH
        require(path.parent.is_dir() and not path.parent.is_symlink(), 'DbServer config folder is missing')
        existing = path.exists() or path.is_symlink()
        if not existing:
            base.private_write(path, WEEKLY_TF_CONFIG)
        require(path.is_file() and not path.is_symlink(), 'Weekly task force config is not a private file')
        return {'path': WEEKLY_TF_CONFIG_PATH, 'written': not existing, 'sha256': base.file_hash(path)}

    def external_maps_options(self):
        """Supervisor options: the maps this flow starts itself; the zoning flow may add a start policy."""
        return {'session_maps': self.EXTERNAL_SESSION_MAPS}

    def serve_external_maps(self, supervisor):
        """Start served requests and follow them (the game's own zone travel); nothing by default."""

    def tick_travel_requests(self):
        """Between the session's five-second inspections: take a new zone start request at once.

        0.13.81. The session inspected its evidence, and with it the DbServer's zone start
        requests, every five seconds (client_interactive_diagnostic.PROGRESS_POLL_SECONDS). A
        trip's request therefore waited up to five seconds before a spare was handed the zone
        or a server was started, and every measured "request to map ready" was a multiple of
        five seconds: 10.1 and 15.1 s in CI, 20.2, 20.3 and 25.3 s on the Thor. Twice a second
        this lists the request directory; only when it holds a request not decided yet, or a
        started zone is not ready yet, the ordinary tick runs now (it still limits itself to
        one run a second). The spare's idle work keeps the five-second cadence.
        """
        supervisor = getattr(self, 'external_maps', None)
        if supervisor is None or getattr(self, 'process', None) is None:
            return False
        now = time.monotonic()
        if now < getattr(self, 'travel_requests_next', 0):
            return False
        self.travel_requests_next = now + TRAVEL_REQUEST_SECONDS
        unseen = supervisor.unseen_request()
        if not unseen and not getattr(self, 'stock_starts', None):
            return False
        if unseen:
            self.external_maps_next = 0
        self.travel_tick_between_inspections = True
        try:
            self.tick_external_maps()
        finally:
            self.travel_tick_between_inspections = False
        counts = self.creation_report.setdefault('travel_request_ticks', {'format': 1, 'for_new_request': 0,
                                                                         'while_starting': 0})
        counts['for_new_request' if unseen else 'while_starting'] += 1
        return True

    def tick_external_maps(self):
        """Read new map requests; serve or delink them (one delink query at a time)."""
        supervisor = getattr(self, 'external_maps', None)
        if supervisor is None or getattr(self, 'process', None) is None:
            return
        now = time.monotonic()
        if now < self.external_maps_next:
            return
        self.external_maps_next = now + 1
        query = self.external_maps_query
        if query is not None:
            entry, child, deadline = query
            if child.process.poll() is None or child.reader.is_alive():
                if now < deadline:
                    return
                supervisor.delink_finished(entry, exit_code=None, timed_out=True,
                                           elapsed_seconds=now - child.started)
            else:
                supervisor.delink_finished(entry, exit_code=child.process.poll(),
                                           elapsed_seconds=now - child.started)
                self.ctx.record(child)
            self.external_maps_query = None
        supervisor.poll(self.process.text(), now)
        self.serve_external_maps(supervisor)
        entry = supervisor.next_delink()
        if entry is not None:
            self.query_count += 1
            require(self.query_count <= 160, 'Character protocol query budget exceeded')
            child = self.ctx.start('external-map-delink-' + str(entry['map_id']), ['/usr/bin/env',
                '--chdir=' + str(self.runtime), self.owner.args.wine, base.windows_path(self.runtime / 'MapServer.exe'),
                '-nogui', '-db', '127.0.0.1', '-dbquery', '-timeout', '10000', '-delink', str(entry['map_id'])],
                env=self.owner.wine_env)
            self.external_maps_query = (entry, child, now + external_maps.DELINK_SECONDS)
        self.creation_report['external_maps']['supervisor'] = supervisor.report()

    def cleanup_external_maps(self):
        supervisor = getattr(self, 'external_maps', None)
        if supervisor is None:
            return
        try:
            names = sorted(os.listdir(supervisor.directory))
            if all(external_maps.FILE_NAME.match(name) or external_maps.TEMPORARY_NAME.match(name)
                   for name in names) and len(names) <= external_maps.MAX_ENTRIES:
                for name in names:
                    (supervisor.directory / name).unlink()
                supervisor.directory.rmdir()
        except OSError:
            pass

    def dbserver_startup_policy_ready(self, console):
        if self.manual_atlas_startup is None:
            return True
        complete_lines = console[:console.rfind('\n') + 1].splitlines()
        count = complete_lines.count(MANUAL_ATLAS_ACK)
        require(count <= 1, 'Repeated manual Atlas native acknowledgement')
        require('Waiting for launchers to link up...' not in console,
                'Manual Atlas DbServer entered the unused Launcher wait')
        self.manual_atlas_startup['native_ack_observed'] = count == 1
        return count == 1

    def data_cache_native_package(self):
        """Retain an authenticated data generation across this narrow overlay.

        The native startup contract proves the unchanged directory, parser,
        schema and dependency ancestry. Actual candidate bytes are checked
        independently; cache ownership and source validation still run in full.
        """
        package = self.map_package
        if 'armport_server_metrics' in package:
            import armport_server_metrics_contract as observer
            package, _ = observer.verified_previous(self.map_package_dir / 'MapServer.exe', package)
        if 'native_map_startup' not in package:
            return package
        import native_map_startup_contract as startup
        proof = startup.verify_current_map(self.map_package_dir / 'MapServer.exe', self.map_package)
        self.creation_report['server_data_cache_native_consumer'] = dict(proof,
            cache_identity_policy='retain_authenticated_station_donor_data_generation')
        return startup.previous_package(package)

    def legacy_data_identity_matches(self, previous, current, receipt):
        """Qualify wrapper-only legacy keys without moving their source root.

        A legacy key contained the complete client/MapServer wrapper receipts.
        Bind its old client receipt to the fully checked worktree lineage, and
        prove the old native closure rather than trusting wrapper equivalence.
        The cache's normal closed-owner/immutable/private checks run afterward.
        """
        if not isinstance(previous, dict):
            return False
        if 'server_input_projection' in current and 'server_input_projection' not in previous:
            # Retain a fully authenticated closed full-tree generation. Extra
            # immutable client textures are harmless to this exact native
            # consumer, and need not force another costly cold mirror.
            current = dict(current)
            current.pop('server_input_projection')
            if previous == current:
                return True
        added = {'native_closure_sha256', 'server_cache_compatibility_sha256'}
        expected = set(current) - added
        expected.update(('client_work_receipt_sha256', 'map_manifest_sha256'))
        if set(previous) != expected or type(previous.get('format')) is not int or previous['format'] != 1:
            return False
        if any(previous.get(key) != value for key, value in current.items()
               if key not in added | {'format'}):
            return False
        known = receipt.get('verified_legacy_receipts', [])
        if not isinstance(known, list) or len(known) > 16 or any(
                not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value) for value in known):
            return False
        known = set(known) | {base.file_hash(self.owner.work / 'client-work.json')}
        if previous.get('client_work_receipt_sha256') not in known:
            return False
        old_manifest = previous.get('map_manifest_sha256')
        if not isinstance(old_manifest, str) or not re.fullmatch('[0-9a-f]{64}', old_manifest):
            return False
        if old_manifest == getattr(self, 'map_manifest_sha256', device.MAP_PROGRESS_PACKAGE_SHA256):
            return True  # The current payload has already passed its full pins.
        candidates = []
        for path in self.owner.root.iterdir():
            if re.fullmatch('character-map-payload-[0-9a-f]{16}', path.name):
                candidates.append(path)
                if len(candidates) > 16:
                    return False
        for path in candidates:
            self.ctx.check()
            try:
                if server_data_cache.fingerprint(path, directory=True)['uid'] != self.owner.root.stat().st_uid:
                    continue
                marker = path / 'game-package.json'
                if server_data_cache.fingerprint(marker)['bytes'] > 4 * 1024**2 or base.file_hash(marker) != old_manifest:
                    continue
                package = dbserver.load_json(marker, 4 * 1024**2)
                native = {'source_commit': package.get('source_commit'),
                          'data_commit': package.get('data_commit'), 'files': package.get('files')}
                if hashlib.sha256(server_data_cache.canonical(native)).hexdigest() != current['native_closure_sha256']:
                    continue
                dbserver.verify_inventory(path, package['files'], manifest='game-package.json', binary=True)
                return True
            except base.Cancelled:
                raise
            except (base.DiagnosticError, OSError, ValueError, TypeError, KeyError):
                continue
        return False

    def cleanup_config(self):
        super().cleanup_config()
        self.cleanup_external_maps()
        if hasattr(self, 'data_cache'):
            self.data_cache.release(getattr(self, 'atlas_map_runtime', self.runtime) / 'data', self.owner.cleanup_status)
        if hasattr(self, 'kings_row_data_cache'):
            self.kings_row_data_cache.release(self.kings_row_runtime / 'data', self.owner.cleanup_status)
        if hasattr(self, 'zone_data_cache') and getattr(self, 'zone_tree_prepared', None) is not None:
            # Thor 0.13.61-0.13.66: the shared zone tree's data was never returned, so
            # every session mirrored it again (75 s) and left one more stranded copy.
            # A refused return costs only the next session's mirror, as before.
            try:
                self.zone_data_cache.release(self.zone_runtime / 'data', self.owner.cleanup_status)
            except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
                self.zone_data_cache.summary['return_refused'] = str(failure)[:300]

    def copy_kings_native_dependencies(self, target):
        """Keep Atlas's qualified DbServer replacement scoped to Atlas only."""
        dependencies = {}
        manual = getattr(self, 'manual_atlas_startup', None)
        for name, pin in self.map_package['files'].items():
            source = self.runtime / name
            origin = 'owned_atlas_runtime'
            if name == 'DbServer.exe' and manual is not None:
                manifest = self.owner.args.assets / 'startup-dbserver-manifest.json'
                require(type(manual) is dict and manual.get('enabled') is True
                        and manual.get('base_package_archive_changed') is False
                        and manual.get('other_native_targets_changed') is False
                        and manifest.is_file() and not manifest.is_symlink()
                        and base.file_hash(manifest) == manual.get('manifest_sha256'),
                        'Kings preparation requires the verified Atlas-only DbServer supplement')
                document = dbserver.load_json(manifest, 2 * 1024 * 1024)
                replacement = document.get('files', {}).get(name, {})
                require(document.get('replacement_scope') == 'fresh_owned_manual_atlas_runtime_DbServer.exe_only'
                        and document.get('base_normal_executable') == pin
                        and replacement.get('sha256') == manual.get('executable_sha256')
                        and source.is_file() and not source.is_symlink()
                        and source.stat().st_size == replacement.get('bytes')
                        and base.file_hash(source) == replacement.get('sha256'),
                        'Installed Atlas manual DbServer differs from its qualified supplement')
                # Kings starts only its MapServer. Its unused DbServer member
                # retains the stock game-package closure; Atlas remains the
                # sole running DbServer with the qualified save/read repair.
                source = self.map_package_dir / name
                origin = 'verified_original_game_package'
            require(source.is_file() and not source.is_symlink()
                    and source.stat().st_size == pin['bytes'] and base.file_hash(source) == pin['sha256'],
                    'Kings native dependency differs from its qualified source: ' + name)
            destination = target / name
            require(not destination.exists() and not destination.is_symlink(), 'Kings native dependency already exists')
            shutil.copyfile(source, destination); destination.chmod(0o400)
            require(destination.stat().st_size == pin['bytes'] and base.file_hash(destination) == pin['sha256'],
                    'Copied Kings native dependency differs: ' + name)
            dependencies[name] = {'source': origin, 'bytes': pin['bytes'], 'sha256': pin['sha256']}
        return dependencies

    def prepare_kings_row_runtime(self):
        """One owned Map 5 tree, prepared on first native station request only.

        Immutable baseline inputs are linked, private caches/configuration copied,
        and precisely the 52 additional collision leaves overlaid. The full
        client supplement never enters either server's collision inventory.
        """
        if getattr(self, 'kings_row_prepared', None) is not None:
            return self.kings_row_prepared
        import zone_asset_package
        import kings_row_beacon_package
        require(getattr(self, 'zone_asset_document', None) is not None
                and getattr(self, 'kings_row_beacon_graph', {}).get('verified') is True,
                'Kings Row package and native graph qualification are required')
        started = time.monotonic()
        phase_at, phases = started, {}
        self.creation_report['kings_row_preparation_phase_seconds'] = phases

        def checkpoint(name):
            nonlocal phase_at
            now = time.monotonic()
            phases[name], phase_at = round(now - phase_at, 6), now

        target = self.runtime.with_name(self.runtime.name + '-kings-row')
        require(not target.exists() and not target.is_symlink(), 'Kings Row session runtime already exists')
        target.mkdir(mode=0o700); (target / 'data').mkdir(mode=0o700)
        self.kings_row_runtime = target
        source_identity = (self.server_data_identity if hasattr(self, 'server_data_identity')
                           else self.data_cache.identity)
        shared_selection = source_identity.get('shared_server_data')
        shared_folders = tuple(shared_selection['shared_top_level']) if shared_selection else ()
        if shared_folders:
            # The engine searches serverdata/ only when both data/ and tools/ exist.
            (target / 'tools').mkdir(mode=0o700)
            overlay_roots = {name.split('/')[1].casefold() for name in self.zone_asset_document['kings_row_collision_files']
                             if name.startswith('data/') and name.count('/') >= 2}
            require(not overlay_roots & {name.casefold() for name in shared_folders},
                    'Kings Row collision overlay would land in a shared server folder')
        identity = dict(source_identity,
            map_id=5, kings_collision_sha256=self.zone_asset_document['kings_row_collision_files_sha256'],
            kings_graph_manifest=self.kings_row_beacon_lock['manifest'])
        receipt = getattr(self, 'server_data_receipt', self.ctx.report.get('client_worktree', {}))
        cache = server_data_cache.ServerDataCache(self.owner.root, identity,
            self.owner.args.session_id, self.ctx,
            legacy_identity_validator=lambda old: self.legacy_data_identity_matches(old, identity, receipt))
        self.kings_row_data_cache = cache
        reused = cache.checkout(target / 'data')
        checkpoint('server_data_cache_checkout')
        for name in self.schema['files']:
            destination = target / name
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            server_data_cache.ServerDataCache.restore_schema(self.schema_dir / name, destination, target)
        if reused:
            staged = dict(cache.record['stats'], linked_immutable_files=0, copied_private_files=0)
        else:
            staged = self.stage_map_data(self.owner.work / 'data', target / 'data', cache_recorder=cache,
                                         skip_top_level=shared_folders)
        checkpoint('warm_schema_restore' if reused else 'cold_server_data_mirror')
        geometry = zone_asset_package.install(target, self.owner.args.assets, self.ctx, collision_only=True)
        checkpoint('required_original_collision_geometry')
        if not reused:
            known = set(cache.directory_names)
            targets = world.resolve_targets(target, self.zone_asset_document['kings_row_collision_files'], self.ctx)
            for leaf in targets.values():
                relative = leaf.relative_to(target / 'data')
                for parent in reversed(relative.parents):
                    name = '' if parent == Path('.') else parent.as_posix()
                    if name not in known:
                        cache.observe(parent, target / 'data' / parent, None, False); known.add(name)
                        staged['directories'] += 1
                # This finite overlay is owned regular data, not an immutable
                # link to the imported source; retain the strict cache validator.
                cache.private_names.append(relative.as_posix())
            staged['files'] += len(targets)
            staged['bytes'] += sum(pin['bytes'] for pin in self.zone_asset_document['kings_row_collision_files'].values())
            staged['copied_private_files'] += len(targets)
            cache.seal(target / 'data', staged)
        checkpoint('server_data_receipt_seal')
        shared_link = None
        if shared_folders:
            # Same tree as Atlas: keyed by the Atlas source identity.
            shared_link = self.link_shared_server_data(target, source_identity, map_label='Kings Row')
            checkpoint('shared_server_data_link')
        dependencies = self.copy_kings_native_dependencies(target)
        # Preserve the current private DbServer connection, including its stock
        # logging policy. Never reuse a cached session's credential file.
        config = target / 'data/server/db/servers.cfg'
        server_data_cache.ServerDataCache.restore_schema(self.runtime / 'data/server/db/servers.cfg', config, target)
        checkpoint('native_dependencies_and_session_configuration')
        cache_compatibility = server_cache_package.verify_mapserver_compatibility(target / 'MapServer.exe', self.map_package)
        donor = server_cache_package.build_expected_identity(target / 'data', target / 'MapServer.exe',
            mapserver_package=self.map_package)
        prepared_caches = server_cache_package.install(self.owner.args.assets / server_cache_package.ARCHIVE,
            target / 'data', donor, context=self.ctx)
        stale_bins = self.drop_single_player_stale_bins(target / 'data', prepared_caches)
        checkpoint('prepared_server_definition_caches')
        fx_catalog = server_fx_catalog.install(self.owner.args.assets, target, context=self.ctx,
            mapserver_package=self.map_package)
        checkpoint('server_fx_catalog')
        import server_animation_package
        animation = server_animation_package.install(self.owner.args.assets / 'server-animations.pigg',
            self.owner.args.assets / 'server-animation-manifest.json', target, context=self.ctx,
            mapserver_package=self.map_package)
        checkpoint('server_animation_pack')
        graph = kings_row_beacon_package.install(self.owner.args.assets / kings_row_beacon_package.ARCHIVE,
            self.owner.args.assets / kings_row_beacon_package.MANIFEST, target, context=self.ctx,
            imported_inputs_readonly=True, lock_path=self.owner.args.assets / kings_row_beacon_package.LOCK,
            source_input_proof=getattr(self, 'atlas_collision_input_proof', None),
            source_cache_identity=source_identity, owner_root=self.owner.root,
            input_proof_sink=lambda proof: setattr(self, 'kings_collision_input_proof', proof))
        checkpoint('kings_row_beacon_graph')
        self.kings_row_beacon_graph = graph
        report = {'runtime': target.name, 'geometry': geometry, 'graph': graph,
            'native_dependencies': dependencies,
            'server_data_cache': cache.summary, 'prepared_server_caches': prepared_caches,
            'single_player_stale_bins': stale_bins,
            'shared_server_data': shared_link,
            'server_cache_native_compatibility': cache_compatibility,
            'animation': animation, 'server_fx_catalog': fx_catalog,
            'phase_seconds': dict(phases), 'elapsed_seconds': round(time.monotonic() - started, 6)}
        self.creation_report['kings_row_preparation'] = report
        self.creation_report['kings_row_beacon_graph'] = graph
        self.ctx.report['kings_row_preparation'] = report
        self.record_startup_preparation(5, target, fx_catalog, animation, graph, report['elapsed_seconds'], phases)
        self.kings_row_prepared = {'runtime': target, 'graph': graph, 'preparation': report}
        # The owned Map 5 tree now keeps its own complete durable graph proof.
        # A successful same-process preparation cannot need the Atlas leaf
        # certificate again; failure/cancellation above deliberately retains it.
        self.atlas_collision_input_proof = None
        if self.creation_report.get('atlas_beacon_graph', {}).get('status') in (
                'installed_verified_graph', 'reused_verified_graph'):
            self.kings_collision_input_proof = None
        return self.kings_row_prepared

    def prepare_zone_runtime(self):
        """One owned tree for every static zone other than Atlas and King's Row.

        Built like King's Row's (the same mirror, schema, prepared caches, FX
        catalog, animation pack and shared server folders), with the union of
        every zone's extra collision leaves (zone_index.py) from the pinned
        zone archive and no beacon graph yet: NPCs there do not path until
        their graphs are generated. Each zone writes its own geobin/maps/<world>.
        """
        if getattr(self, 'zone_tree_prepared', None) is not None:
            return self.zone_tree_prepared
        earlier = getattr(self, 'zone_tree_failure', None)
        if earlier is not None:
            # Its partial tree stays where its data cache receipt expects it.
            raise base.DiagnosticError('The shared zone tree could not be prepared earlier in this session ('
                                       + earlier + '); finish this session and start it again')
        try:
            return self._prepare_zone_runtime()
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
            self.zone_tree_failure = str(failure)[:200]
            raise

    def _prepare_zone_runtime(self):
        import zone_asset_package
        import zone_index
        require(getattr(self, 'zone_asset_document', None) is not None,
                'The shared zone tree requires the pinned all-zone package')
        started = time.monotonic()
        phase_at, phases = started, {}

        def checkpoint(name):
            nonlocal phase_at
            now = time.monotonic()
            phases[name], phase_at = round(now - phase_at, 6), now

        target = self.runtime.with_name(self.runtime.name + '-zones')
        require(not target.exists() and not target.is_symlink(), 'Shared zone runtime already exists')
        target.mkdir(mode=0o700); (target / 'data').mkdir(mode=0o700)
        self.zone_runtime = target
        source_identity = (self.server_data_identity if hasattr(self, 'server_data_identity')
                           else self.data_cache.identity)
        shared_selection = source_identity.get('shared_server_data')
        shared_folders = tuple(shared_selection['shared_top_level']) if shared_selection else ()
        # A supergroup base's pieces are among the mission maps' leaves (0.13.95).
        missions = os.environ.get('COH_MISSION_MAPS') == '1' or os.environ.get('COH_SUPERGROUP_BASES') == '1'
        collision_names, collision_identity, mission_leaves = zone_tree_collision(missions)
        leaves = {name: self.zone_asset_document['files'][name] for name in collision_names}
        if shared_folders:
            (target / 'tools').mkdir(mode=0o700)
            overlay_roots = {name.split('/')[1].casefold() for name in leaves if name.count('/') >= 2}
            require(not overlay_roots & {name.casefold() for name in shared_folders},
                    'Shared zone collision overlay would land in a shared server folder')
        identity = dict(source_identity, map_scope='shared_static_zones_v1', **collision_identity)
        receipt = getattr(self, 'server_data_receipt', self.ctx.report.get('client_worktree', {}))
        cache = server_data_cache.ServerDataCache(self.owner.root, identity,
            self.owner.args.session_id, self.ctx,
            legacy_identity_validator=lambda old: self.legacy_data_identity_matches(old, identity, receipt))
        self.zone_data_cache = cache
        reused = cache.checkout(target / 'data')
        checkpoint('server_data_cache_checkout')
        for name in self.schema['files']:
            destination = target / name
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            server_data_cache.ServerDataCache.restore_schema(self.schema_dir / name, destination, target)
        if reused:
            staged = dict(cache.record['stats'], linked_immutable_files=0, copied_private_files=0)
        else:
            staged = self.stage_map_data(self.owner.work / 'data', target / 'data', cache_recorder=cache,
                                         skip_top_level=shared_folders)
        checkpoint('warm_schema_restore' if reused else 'cold_server_data_mirror')
        geometry = zone_asset_package.install(target, self.owner.args.assets, self.ctx,
                                              collision_names=collision_names)
        checkpoint('shared_zone_collision_geometry')
        if not reused:
            known = set(cache.directory_names)
            targets = world.resolve_targets(target, leaves, self.ctx)
            for leaf in targets.values():
                relative = leaf.relative_to(target / 'data')
                for parent in reversed(relative.parents):
                    name = '' if parent == Path('.') else parent.as_posix()
                    if name not in known:
                        cache.observe(parent, target / 'data' / parent, None, False); known.add(name)
                        staged['directories'] += 1
                cache.private_names.append(relative.as_posix())
            staged['files'] += len(targets)
            staged['bytes'] += sum(pin['bytes'] for pin in leaves.values())
            staged['copied_private_files'] += len(targets)
            cache.seal(target / 'data', staged)
        checkpoint('server_data_receipt_seal')
        shared_link = None
        if shared_folders:
            shared_link = self.link_shared_server_data(target, source_identity, map_label='shared zones')
            checkpoint('shared_server_data_link')
        dependencies = self.copy_kings_native_dependencies(target)
        config = target / 'data/server/db/servers.cfg'
        server_data_cache.ServerDataCache.restore_schema(self.runtime / 'data/server/db/servers.cfg', config, target)
        checkpoint('native_dependencies_and_session_configuration')
        cache_compatibility = server_cache_package.verify_mapserver_compatibility(target / 'MapServer.exe', self.map_package)
        donor = server_cache_package.build_expected_identity(target / 'data', target / 'MapServer.exe',
            mapserver_package=self.map_package)
        prepared_caches = server_cache_package.install(self.owner.args.assets / server_cache_package.ARCHIVE,
            target / 'data', donor, context=self.ctx)
        stale_bins = self.drop_single_player_stale_bins(target / 'data', prepared_caches)
        checkpoint('prepared_server_definition_caches')
        fx_catalog = server_fx_catalog.install(self.owner.args.assets, target, context=self.ctx,
            mapserver_package=self.map_package)
        checkpoint('server_fx_catalog')
        import server_animation_package
        animation = server_animation_package.install(self.owner.args.assets / 'server-animations.pigg',
            self.owner.args.assets / 'server-animation-manifest.json', target, context=self.ctx,
            mapserver_package=self.map_package)
        checkpoint('server_animation_pack')
        # Each zone's graph is installed when that zone starts (install_zone_beacon_graph): with a
        # graph for every zone (navigation map pack), checking all of them here would delay the first.
        report = {'runtime': target.name, 'geometry': geometry, 'beacon_graph': {},
            'native_dependencies': dependencies, 'server_data_cache': cache.summary,
            'prepared_server_caches': prepared_caches, 'shared_server_data': shared_link,
            'single_player_stale_bins': stale_bins,
            'server_cache_native_compatibility': cache_compatibility,
            'animation': animation, 'server_fx_catalog': fx_catalog,
            'zone_index_sha256': zone_index.SOURCE_SHA256, 'collision_files': len(leaves),
            'mission_collision_files': mission_leaves,
            'phase_seconds': dict(phases), 'elapsed_seconds': round(time.monotonic() - started, 6)}
        self.creation_report['zone_tree_preparation'] = report
        self.ctx.report['zone_tree_preparation'] = report
        # 14.0.17 (Thor 14.0.16, review): into the live log, with what it took and why it was made.
        # The export of a session Android closed showed 34,629 files being prepared and no reason;
        # the reason is the design: this tree belongs to one session (its name carries the session)
        # and is made again by every session that needs it. Nothing was refused or found stale.
        try:
            cache = report.get('server_data_cache') if isinstance(report.get('server_data_cache'), dict) else {}
            self.ctx.event('zone_tree_prepared', format=1, session_id=self.owner.args.session_id, is_success_proof=False,
                           why='made_once_per_session_by_design', elapsed_seconds=report['elapsed_seconds'],
                           phase_seconds={key: round(value, 3) for key, value in list(phases.items())[:24]},
                           collision_files=len(leaves), server_data_cache_reused=cache.get('reused'),
                           server_data_cache_reason=str(cache.get('reason'))[:120] if cache.get('reason') is not None else None)
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
        self.zone_tree_prepared = {'runtime': target, 'preparation': report}
        return self.zone_tree_prepared

    def zone_graph_order(self, near):
        """Every zone that has a navigation graph, in the order the check ahead takes them (0.13.80).

        First the zones with a stored launch receipt (this install has started them before),
        newest receipt first; then the rest by the distance of their map id from `near` (the
        zone the hero is in: the Rogue Isles and Paragon City are numbered in the order a
        character meets them). Names and one source listing: no input is read here.
        """
        import zone_beacon_package
        navigation = os.environ.get('COH_NAVIGATION_MAPS')
        require(navigation in (None, zone_beacon_package.NAVIGATION_ROOT), 'Unexpected navigation map location')
        available = set(zone_beacon_package.sources(self.owner.args.assets, navigation))
        found = []
        try:
            with os.scandir(self.owner.root / 'launch-receipts') as entries:
                for entry in entries:
                    match = re.fullmatch(r'zone_graph_([1-9][0-9]{0,4})\.json', entry.name)
                    if match and int(match.group(1)) in available:
                        found.append((entry.stat(follow_symlinks=False).st_mtime_ns, int(match.group(1))))
        except OSError:
            found = []
        known = [map_id for _, map_id in sorted(found, reverse=True)]
        rest = sorted(available.difference(known), key=lambda map_id: (abs(map_id - near), map_id))
        return known + rest

    def install_zone_beacon_graph(self, map_id, target, context=None, rows=None):
        """This zone's navigation graph, verified against the shared zone tree before its MapServer starts.

        Thor 0.13.63, Mercy Island: "Beacon file not loaded for map: ...", so pets and NPCs
        could not walk to a target. Every zone's graph comes from the imported navigation map
        pack (or, as in 0.13.65, from the APK). A graph that does not match the tree is not
        installed: its zone still starts as before, without pathing. Once per zone and session;
        collision inputs another zone already proved in this session are not hashed again.

        `context` and `rows` (0.13.80) are the check ahead's (character_zoning._check_graph_ahead):
        a context whose check() stops the work for a zone request, and the directory rows its
        pass has already read.
        """
        import zone_beacon_package
        prepared = getattr(self, 'zone_tree_prepared', None)
        require(prepared is not None and Path(target) == prepared['runtime'], 'Zone graph outside the prepared shared zone tree')
        graphs = prepared['preparation'].setdefault('beacon_graph', {})
        key = str(map_id)
        if map_id == 5 and key not in graphs:
            graphs[key] = self.install_kings_graph_on_zone_tree(target, context)
        if map_id == 1 and key not in graphs:
            graphs[key] = self.install_atlas_graph_on_zone_tree(target, context)
        if key in graphs or map_id not in zone_beacon_package.WORLDS:
            return graphs.get(key)
        started = time.monotonic()
        navigation = os.environ.get('COH_NAVIGATION_MAPS')
        try:
            require(navigation in (None, zone_beacon_package.NAVIGATION_ROOT), 'Unexpected navigation map location')
            found = zone_beacon_package.sources(self.owner.args.assets, navigation)
            if map_id in found:
                result = self.zone_graph_with_receipt(zone_beacon_package, found[map_id], target, map_id, context, rows)
            else:
                result = {'format': 1, 'verified': False, 'map_id': map_id, 'status': 'no_graph'}
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as failure:
            result = {'format': 1, 'verified': False, 'map_id': map_id,
                      'status': 'not_installed', 'error': str(failure)[:300]}
        result['navigation_map_pack'] = 'bound' if navigation else 'not_imported'
        result['elapsed_seconds'] = round(time.monotonic() - started, 6)
        graphs[key] = result
        return result

    def install_kings_graph_on_zone_tree(self, target, context=None):
        """King's Row's own verified graph, written into the shared zone tree (14.0.12).

        Thor 14.0.11 (2026-12-17): a trip to King's Row took 249 s, 122 s of them making its own
        server tree (a 64 s data mirror and 50 s of graph proof) before its MapServer started,
        and 57 s more parsing powers its tree had no prepared copy of; no spare can serve another
        tree. The shared zone tree already holds King's Row's 52 collision leaves (all of them
        are among zone_index.COLLISION_FILES, pinned by the zone asset pack) and its map files.

        The graph is the pack King's Row always used. Every one of its declared inputs must be in
        the shared tree and is hashed in full against the manifest, as in its own tree; the only
        difference is that the shared object library may also hold the other zones' and the
        missions' pinned leaves, which King's Row's map does not name. The date file's CRC is the
        manifest's; the MapServer compares it with the world it loads, and character_zoning reads
        its console for "Beacon file not loaded" (then the shared route is off, see there).
        Not verified here means: King's Row starts from its own tree, as before.
        """
        import kings_row_beacon_package
        import mission_index
        import zone_index
        started = time.monotonic()
        try:
            require(getattr(self, 'kings_row_beacon_lock', None) is not None
                    and getattr(self, 'zone_asset_document', None) is not None,
                    "King's Row graph pack or zone assets are not qualified")
            assets = self.owner.args.assets
            result = kings_row_beacon_package.install(assets / kings_row_beacon_package.ARCHIVE,
                assets / kings_row_beacon_package.MANIFEST, target, context=self.ctx if context is None else context,
                imported_inputs_readonly=True, lock_path=assets / kings_row_beacon_package.LOCK,
                allowed_extra_any=(*zone_index.COLLISION_FILES, *mission_index.COLLISION_FILES))
            result = dict(result, tree='zones')
        except base.Cancelled:
            raise
        except Exception as failure:                 # 14.0.13: any failure is "not verified", never the session's end
            result = {'format': 1, 'verified': False, 'map_id': 5, 'tree': 'zones', 'status': 'not_installed',
                      'error_type': type(failure).__name__, 'error': str(failure)[:300]}
        result['elapsed_seconds'] = round(time.monotonic() - started, 6)
        self.ctx.report['kings_row_shared_tree_graph'] = result
        return result

    def install_atlas_graph_on_zone_tree(self, target, context=None):
        """Atlas Park's own verified graph, written into the shared zone tree (14.0.15).

        Thor 14.0.14 (2026-12-18): Skyway City to Atlas Park took 249.3 s on the client's clock:
        118 s making Atlas's own server tree (68 s mirror, 43 s graph proof), then 120 s of a cold
        server (57 s parsing powers); the spare, on the shared tree, was thrown away. The same
        arrangement as King's Row before 14.0.12, and the same answer: Atlas's own graph pack,
        every declared input and required geometry file present in the shared tree and hashed
        against the manifest by Atlas's own installer; only the other zones' and the missions'
        pinned collision leaves are tolerated beside them. The installer also checks that the
        tree's MapServer is the one the graph was qualified for. Not verified means: Atlas
        starts from its own tree, as before. The MapServer's own "Beacon file not loaded" is
        watched for by character_zoning.note_shared_beacons.
        """
        import atlas_beacon_package
        import mission_index
        import zone_index
        started = time.monotonic()
        try:
            require(getattr(self, 'zone_asset_document', None) is not None, 'Zone assets are not qualified')
            assets = self.owner.args.assets
            result = atlas_beacon_package.install(assets / atlas_beacon_package.ARCHIVE,
                assets / atlas_beacon_package.MANIFEST, target, context=self.ctx if context is None else context,
                imported_inputs_readonly=True, mapserver_package=self.map_package,
                allowed_extra_any=(*zone_index.COLLISION_FILES, *mission_index.COLLISION_FILES))
            result = dict(result, tree='zones', map_id=1,
                          verified=result.get('status') in ('installed_verified_graph', 'reused_verified_graph')
                          and result.get('map') == atlas_beacon_package.MAP)
        except base.Cancelled:
            raise
        except Exception as failure:                 # any failure is "not verified", never the session's end
            result = {'format': 1, 'verified': False, 'map_id': 1, 'tree': 'zones', 'status': 'not_installed',
                      'error_type': type(failure).__name__, 'error': str(failure)[:300]}
        result['elapsed_seconds'] = round(time.monotonic() - started, 6)
        self.ctx.report['atlas_shared_tree_graph'] = result
        return result

    def zone_graph_with_receipt(self, package, source, target, map_id, context=None, rows=None):
        """One zone's graph, or its last full result while its launch receipt holds (0.13.70).

        Thor 0.13.69 (20261113-015905): every start of Mercy Island's server re-read the state
        of its 8,711 unchanged collision inputs (16.2 s, "reused_verified_graph"), and the first
        start of Port Oakes spent 56.6 s on its 8,704. A receipt (launch_receipts.py) records
        the directories that hold those inputs and the graph; a later start reads those
        directories and no input. Anything a receipt cannot vouch for runs the step in full.

        Thor 0.13.79 (20261121-202117, -203001): installing Cap au Diable's graph wrote its
        marker into `data/server`, a directory every zone's receipt listed because its own
        marker is there, so the next launch answered "directory_changed: server" for Mercy
        Island and Port Oakes and ran both in full (11.0 s and 14.6 s, the second before a
        trip). From 0.13.80 the marker is not one of the receipt's leaves: the receipt lists
        the directories of the inputs and of the zone's own graph files, which another zone's
        install does not touch. The marker stays what install() itself reuses.
        """
        import launch_receipts
        context = self.ctx if context is None else context
        step, store, started = 'zone_graph_%d' % map_id, self.owner.root / 'launch-receipts', time.monotonic()
        record = {'status': 'ran_in_full', 'reason': None}
        self.ctx.report.setdefault('launch_receipts', {})[step] = record
        identity = None
        try:
            identity = package.receipt_identity(source, target, map_id)
            # Rows start at the tree's `data`: `target` itself is new in every session (0.13.73).
            root = package.receipt_root(target)
            result, record['reason'] = launch_receipts.reusable(store, step, identity, root, context, rows=rows)
            if result is not None and result.get('verified') is True and result.get('map_id') == map_id:
                elapsed = time.monotonic() - started
                record.update(status='reused', elapsed_seconds=round(elapsed, 6))
                return dict(launch_receipts.as_reused(result, elapsed), status='reused_verified_graph',
                            input_validation='unchanged_directory_receipt', input_payload_bytes_hashed=0,
                            preparation_elapsed_seconds=round(elapsed, 6))
        except base.Cancelled:
            self.ctx.report['launch_receipts'].pop(step, None)
            raise
        except (launch_receipts.ReceiptError, base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
            record['reason'], identity = str(failure)[:200], None
        leaves = []
        try:
            result = package.install(source, target, map_id, context=context, imported_inputs_readonly=True,
                                     proofs=self.owner.root / 'zone-collision-input-proofs.json', leaves=leaves,
                                     shared_store=store)
        except base.Cancelled:
            self.ctx.report['launch_receipts'].pop(step, None)
            raise
        record['elapsed_seconds'] = round(time.monotonic() - started, 6)
        if identity is not None and result.get('verified') is True:
            try:
                marker = Path(package.names(map_id)['marker']).name
                record['directories'] = launch_receipts.record(store, step, identity, package.receipt_root(target),
                    [leaf for leaf in leaves if Path(leaf).name != marker], result, context)
                record['recorded'] = True
            except base.Cancelled:
                raise
            except (launch_receipts.ReceiptError, base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
                # A receipt only saves time; without one the step runs in full next time.
                record.update(recorded=False, record_error=str(failure)[:200])
        return result

    def drop_single_player_stale_bins(self, data, prepared_caches, report=None):
        """After the prepared caches are seeded: remove bins compiled from text the content replaced.

        The server parses the text again for a missing bin (also when it trusts its bins) and
        writes the new one, once per data tree. Returns the record, or None without content.
        """
        content = getattr(self, 'single_player_content', None)
        if content is None:
            return None
        import single_player_content
        installed = prepared_caches.get('installed_paths', ()) if isinstance(prepared_caches, dict) else ()
        record = single_player_content.drop_stale_bins(content, data, installed)
        if record.get('pass') == 'every_bin' and record.get('dropped'):
            # 14.0.18: a fresh tree gets the bins an earlier tree's server compiled for this content
            # (57 to 77 s of the first zone start otherwise). Never this preparation's failure.
            try:
                record['kept_bins'] = single_player_content.seed_kept_bins(
                    content, data, self.owner.root, self.ctx.report.get('import_identity'), record['dropped'],
                    self.single_player_server_program())
            except (OSError, ValueError, AttributeError, TypeError) as failure:
                record['kept_bins'] = {'format': 1, 'status': 'failed', 'seeded': [],
                                       'error': (type(failure).__name__ + ': ' + str(failure))[:160]}
        if report is not None:
            report['single_player_stale_bins'] = record
        return record

    def keep_single_player_bins(self, data, class_compiled):
        """A zone server is ready in this tree: keep the bins it compiled for the content (14.0.18)."""
        content = getattr(self, 'single_player_content', None)
        if content is None or class_compiled is not True:
            return None
        import single_player_content
        try:
            return single_player_content.keep_compiled_bins(
                content, data, self.owner.root, self.ctx.report.get('import_identity'),
                single_player_content.dropped_bins(data), self.single_player_server_program())
        except (OSError, ValueError, AttributeError, TypeError) as failure:
            return {'format': 1, 'status': 'failed', 'error': (type(failure).__name__ + ': ' + str(failure))[:160]}

    def single_player_server_program(self):
        """SHA-256 of the zone server program of this session's payload (it compiles the bins), or None.

        From the payload's own contract (set when the payload is verified, before any data tree
        is prepared); the session's report carries the same record.
        """
        contract, report = getattr(self, 'map_contract', None), getattr(self, 'creation_report', None)
        for producer in (contract.get('producer') if isinstance(contract, dict) else None,
                         report.get('mapserver_producer') if isinstance(report, dict) else None):
            value = producer.get('mapserver_sha256') if isinstance(producer, dict) else None
            if isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value):
                return value
        return None

    def copy_private_data(self, source, target):
        return self.stage_map_data(source, target, force_private=True)

    def stage_map_data(self, source, target, *, force_private=False, cache_recorder=None,
                       skip_top_level=(), only_top_level=None):
        """Mirror bounded verified inputs without directory links or source writes.

        The client worktree has real directories and immutable per-file links.
        Resolve those links only within its two verified roots; each writable
        cache, server file and dbidmap receives an independent regular copy.
        skip_top_level/only_top_level (casefolded names) split the mirror for the
        CI-only serverdata probe; both are empty for every normal start.
        """
        skip = {name.casefold() for name in skip_top_level}
        only = None if only_top_level is None else {name.casefold() for name in only_top_level}
        roots = (self.owner.work.resolve(strict=True), self.owner.args.game_data.resolve(strict=True))
        source, target = Path(source), Path(target)
        resolver = server_data_cache.CheckedInputResolver(roots, self.ctx)
        # Imported inputs and generated caches retain their accepted allowance.
        # The verified missing-only supplements are additional immutable files,
        # not generated cache entries; budget their exact pinned inventories too.
        import client_visual_assets as visual
        max_files = device.DATA_COUNT + 4096 + world.FILE_COUNT + len(avatar.ALLOWED) + visual.FILE_COUNT
        max_bytes = device.DATA_BYTES + 1024**3 + world.PAYLOAD_BYTES + avatar.PAYLOAD_BYTES + visual.PAYLOAD_BYTES
        result = {'files': 0, 'bytes': 0, 'directories': 0, 'linked_immutable_files': 0,
                  'copied_private_files': 0, 'preserved_schema_files': 0}
        # 0.13.85: only the mirror of the imported game text takes the single-player content.
        content = getattr(self, 'single_player_content', None)
        if content is not None and source != self.owner.work / 'data':
            content = None
        overlay = content.selected(skip, only) if content is not None else {}
        if content is not None:
            import single_player_content
            result['single_player_files'] = 0
        projection = server_input_projection(getattr(self, 'map_package', None),
            getattr(self, 'map_package_dir', Path('.')) / 'MapServer.exe')
        excluded = set(projection['excluded_top_level_directories']) if projection else set()
        if projection is not None:
            self.creation_report['server_input_projection'] = dict(projection)
        pending = [(source, target)]
        next_message = time.monotonic() + 5
        next_memory = time.monotonic() + 2
        while pending:
            self.ctx.check()
            current, destination = pending.pop()
            info = current.lstat()
            relative = current.relative_to(source)
            if len(relative.parts) == 1 and (relative.parts[0].casefold() in skip
                    or only is not None and relative.parts[0].casefold() not in only):
                continue
            if len(relative.parts) == 1 and relative.parts[0].casefold() in excluded:
                require(stat.S_ISDIR(info.st_mode), 'Native-excluded input is not a real directory')
                # No leaf enumeration, hashing, copies or links for a folder
                # this exact MapServer excludes from its own FolderCache.
                continue
            if relative.as_posix().casefold() in getattr(self, 'zone_asset_exclusions', set()):
                # This same client tree may already contain all-zone visuals
                # from an earlier session. Atlas's strict graph proof must stay
                # identical on cold and warm starts; Map 5 overlays only its 52.
                continue
            private = force_private or bool(relative.parts and relative.parts[0] in ('server', 'bin', 'geobin'))
            if stat.S_ISDIR(info.st_mode):
                resolved = resolver.directory(current)
                require(any(root == resolved or root in resolved.parents for root in roots),
                        'Map data directory escaped verified roots')
                # The fresh child is created atomically. Only the bounded
                # schema parents already present need a destination stat;
                # avoid repeated exists/is_dir/recursive mkdir per directory.
                try:
                    if relative.parts:
                        destination.mkdir(mode=0o700)
                    else:
                        destination.mkdir(parents=True, mode=0o700)
                except FileExistsError:
                    destination_info = destination.lstat()
                    require(not stat.S_ISLNK(destination_info.st_mode), 'Linked private destination refused')
                    require(stat.S_ISDIR(destination_info.st_mode), 'Invalid private data directory')
                if cache_recorder is not None:
                    cache_recorder.observe(relative, destination, None, private)
                result['directories'] += 1
                require(result['directories'] <= max_files, 'Map directory count exceeded bound')
                with os.scandir(current) as entries:
                    pending.extend((Path(entry.path), destination / entry.name) for entry in entries)
            else:
                require(stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode), 'Nonregular map input refused')
                resolved, resolved_info = resolver.observed_leaf(current, info)
                result['files'] += 1; result['bytes'] += resolved_info.st_size
                # Include accepted prerequisites/prepared caches and bounded
                # generated client caches in addition to the imported inputs.
                require(result['files'] <= max_files and result['bytes'] <= max_bytes,
                        'Private map data exceeded bound: files=' + str(result['files']) + '/' + str(max_files)
                        + ', bytes=' + str(result['bytes']) + '/' + str(max_bytes))
                private = private or current.suffix.casefold() == '.dbidmap' or bool(resolved_info.st_mode & 0o222)
                replacement = overlay.get(relative.as_posix().casefold())
                if replacement is not None:
                    # A private copy of the content's file in place of the link to the import. In
                    # the shared read-only tree (no recorder) it is read-only like its folders.
                    require(not replacement['new'], 'Single-player content adds a file the import has')
                    if cache_recorder is not None:
                        cache_recorder.observe(relative, destination, resolved, True)
                    single_player_content.write_copy(destination, replacement['data'],
                                                     read_only=cache_recorder is None and not force_private)
                    result['single_player_files'] += 1
                    continue
                if cache_recorder is not None:
                    cache_recorder.observe(relative, destination, resolved, private)
                try:
                    destination_info = destination.lstat()
                except FileNotFoundError:
                    destination_info = None
                if destination_info is not None:
                    require(not stat.S_ISLNK(destination_info.st_mode), 'Linked private destination refused')
                    require(stat.S_ISREG(destination_info.st_mode), 'Invalid staged schema file')
                    require(private or base.file_hash(destination) == base.file_hash(resolved),
                            'Immutable map input conflicts with staged schema')
                    result['preserved_schema_files'] += 1
                elif private:
                    shutil.copyfile(resolved, destination)
                    destination.chmod(0o600)
                    os.utime(destination, ns=(resolved_info.st_atime_ns, resolved_info.st_mtime_ns))
                    result['copied_private_files'] += 1
                else:
                    destination.symlink_to(resolved)
                    result['linked_immutable_files'] += 1
            if time.monotonic() >= next_memory:
                # 0.13.91: this loop runs for up to two minutes on the Thor when the chosen hero's
                # zone is not the prepared one, and nothing else of the guest runs meanwhile.
                next_memory = time.monotonic() + 2
                sample = getattr(self, 'tick_memory_trace', None)
                if callable(sample):
                    try:
                        sample(time.monotonic(), busy='map_data_directories')
                    except (AttributeError, KeyError, TypeError, OSError, ValueError):
                        pass                                    # evidence only; the layout goes on
            if time.monotonic() >= next_message:
                self.ctx.event('stage', status='running', message='Preparing private map data directories', files=result['files'])
                next_message = time.monotonic() + 5
        if content is not None:
            added = single_player_content.install_new(content, target, skip=skip, only=only,
                                                      read_only=cache_recorder is None and not force_private)
            if cache_recorder is not None:
                cache_recorder.private_names.extend(added)
            result['single_player_files'] += len(added)
            require(result['single_player_files'] == len(overlay),
                    'Single-player content file not found in the imported game text')
        # The helper is also used by isolated staging callers without a server
        # session report. Integrity verification still runs unconditionally.
        resolution = resolver.verify()
        getattr(self, 'creation_report', {})['cold_mirror_input_resolution'] = resolution
        return result

    def link_shared_server_data(self, runtime, identity, *, map_label='Atlas'):
        """Serve the selected folders from one shared read-only tree via runtime/serverdata.

        The tree is keyed by the Atlas source identity, so Atlas and King's Row
        share it. It is built once (real directories, per-file links, like the
        private mirror), sealed with read-only directories and a marker, and
        reused by later sessions. A tree left without its marker (a stopped
        build) holds only directories and links and is rebuilt; trees of other
        sources are removed when a new one is built (shared_tree_plan says which
        trees serve one source with and without the content). runtime/serverdata is a
        real directory holding one directory link per shared folder (and, from
        0.13.52, links to the private bin, geobin and server folders); Wine
        follows each link as a path component.
        """
        started = time.monotonic()
        roots = list(identity['shared_server_data']['shared_top_level'])
        removed = {'unsealed_trees': 0, 'other_identity_trees': 0}
        self.restore_shared_seals(removed)
        plan = self.shared_tree_plan(identity, roots)
        providers, trees, stats, reused = {}, [], None, True
        for group in plan['groups']:
            shared, group_reused, group_stats = self.shared_tree(group, plan['known'], removed)
            reused = reused and group_reused
            trees.append({'tree': shared.name, 'roots': len(group['roots']), 'reused': group_reused,
                          'kind': group['kind'], 'files': group_stats.get('files')})
            stats = group_stats if stats is None else {
                key: (stats.get(key) or 0) + (group_stats.get(key) or 0) for key in ('files', 'directories')}
            for name in group.get('use', group['roots']):
                providers[name] = shared
        for name in roots:
            shared = providers[name]
            info = shared.lstat()
            require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o500
                    and info.st_uid == os.getuid(), 'Shared server data tree is not owned and read-only')
            require(not (runtime / 'data' / name).exists() and not (runtime / 'data' / name).is_symlink(),
                    map_label + ' private data still holds a shared folder: ' + name)
            require((shared / name).is_dir() and not (shared / name).is_symlink(),
                    'Shared server data folder is missing: ' + name)
        link = runtime / 'serverdata'
        require(not link.exists() and not link.is_symlink(), map_label + ' runtime already has serverdata')
        require((runtime / 'data').is_dir() and (runtime / 'tools').is_dir(),
                'serverdata needs the data/ and tools/ layout')
        # A real directory of folder links; Wine follows each as a path component.
        link.mkdir()
        for name in roots:
            (link / name).symlink_to(providers[name] / name, target_is_directory=True)
        first_lookup = []
        if serverdata_first_lookup_enabled():
            shared_names = {name.casefold() for name in roots}
            private = {child.name.casefold(): child for child in (runtime / 'data').iterdir()}
            for name in SERVERDATA_FIRST_LOOKUP_FOLDERS:
                child = private.get(name)
                if child is None or child.is_symlink() or not child.is_dir():
                    continue
                require(name not in shared_names, 'A first-lookup folder is also shared: ' + child.name)
                # Relative, on-disk spelling: the link resolves inside this runtime only.
                (link / child.name).symlink_to(Path('..') / 'data' / child.name, target_is_directory=True)
                first_lookup.append(child.name)
        return {'format': 2, 'policy': 'shared_readonly_serverdata_folder_links_v2',
            'first_lookup_private_folders': first_lookup,
            'selection': identity['shared_server_data'].get('selection'),
            'level': identity['shared_server_data'].get('level'), 'shared_top_level': roots,
            'shared_tree': trees[0]['tree'], 'shared_trees': trees, 'reused_shared_tree': reused, 'removed': removed,
            'shared_files': stats.get('files'), 'shared_directories': stats.get('directories'),
            'directories_read_only': True, 'private_copy_absent': True,
            'engine_search_order': ['localdata', 'serverdata', 'data'],
            'link_seconds': round(time.monotonic() - started, 6),
            'native_resolution_verified': False, 'physical_gain_validated': False}

    def shared_content_archive(self):
        """The single-player content the APK carries (None when it carries none), whatever the options."""
        if not hasattr(self, '_shared_content_archive'):
            import single_player_content
            active = getattr(self, 'single_player_content', None)
            try:
                self._shared_content_archive = active or single_player_content.load(self.owner.args.assets)
            except (base.DiagnosticError, OSError, ValueError, KeyError, AttributeError, TypeError):
                self._shared_content_archive = None
        return self._shared_content_archive

    def shared_tree_plan(self, identity, roots):
        """Which shared tree serves which folder (0.13.86).

        The Primalist content touches two of the fifteen shared folders (menu, texts: 10,700 of
        128,765 files). Until 0.13.85 a session with the content built a whole second tree and
        removed the other one: 335 s of file links on the Thor (export 20261126-035051), and
        again on the way back. Now the folders the content does not touch come from whichever
        sealed tree already has them, with or without the content, and only the touched folders
        get a tree of their own. A tree of all folders keeps its old name, so trees made by
        earlier versions are used as they are.
        """
        def full(value):
            return hashlib.sha256(server_data_cache.canonical(value)).hexdigest()[:24]

        def part(value, names):
            return hashlib.sha256(server_data_cache.canonical(
                {'format': 1, 'identity': value, 'roots': names})).hexdigest()[:24]

        def sealed(key):
            return (self.owner.root / (SHARED_TREE_PREFIX + key + '.json')).is_file()

        archive = self.shared_content_archive()
        folded = {name.casefold() for name in roots}
        touched = sorted({archive.top_level(name) for name in archive.files} & folded) if archive is not None else []
        touched = [name for name in roots if name.casefold() in touched]
        untouched = [name for name in roots if name not in touched]
        plain = {key: value for key, value in identity.items() if key != 'single_player_content'}
        with_content = None if archive is None else dict(plain, single_player_content=archive.identity)
        active = 'single_player_content' in identity
        if active:
            require(with_content is not None and identity['single_player_content'] == archive.identity,
                    'The single-player content of this session is not the packaged one')
        whole = {'key': full(identity), 'roots': roots, 'kind': 'all_folders'}
        if not touched or not untouched:
            return {'groups': [whole], 'known': {whole['key']}}
        mine = with_content if active else plain
        known = {full(plain), full(with_content), part(plain, touched), part(plain, untouched),
                 part(with_content, touched)}
        if sealed(whole['key']):
            return {'groups': [whole], 'known': known}
        other_whole = full(plain if active else with_content)
        # A tree of all folders made with an earlier version's content (0.13.89): an update that
        # changes the content must not cost the 118,000 file links of the folders it never touched.
        import single_player_content
        earlier = next((key for key in (full(dict(plain, single_player_content=value))
                                        for value in reversed(single_player_content.IDENTITY_HISTORY)
                                        if value != archive.identity) if sealed(key)), None)
        any_tree = any(sealed(key) for key in known) or earlier is not None
        if not active and not any_tree:
            return {'groups': [whole], 'known': known}        # nothing kept yet: one tree, as before
        if sealed(full(plain)):
            rest = {'key': full(plain), 'roots': roots, 'kind': 'all_folders_without_content', 'use': untouched}
        elif sealed(other_whole):
            rest = {'key': other_whole, 'roots': roots, 'kind': 'all_folders_other_content_state', 'use': untouched}
        elif earlier is not None:
            rest = {'key': earlier, 'roots': roots, 'kind': 'all_folders_earlier_content', 'use': untouched}
            known = known | {earlier}
        else:
            rest = {'key': part(plain, untouched), 'roots': untouched, 'kind': 'untouched_folders'}
        own = {'key': part(mine, touched), 'roots': touched,
               'kind': 'content_folders' if active else 'content_folders_without_content'}
        return {'groups': [own, rest], 'known': known}

    def shared_tree(self, group, known, removed):
        """One sealed shared tree (built when missing): (path, reused, stats)."""
        key, roots = group['key'], group['roots']
        shared = self.owner.root / (SHARED_TREE_PREFIX + key)
        marker = self.owner.root / (shared.name + '.json')
        reused = marker.exists() or marker.is_symlink()
        if reused:
            info = marker.lstat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 4096,
                    'Invalid shared server data marker')
            record = json.loads(marker.read_text())
            require(isinstance(record, dict) and record.get('key') == key and record.get('roots') == roots
                    and isinstance(record.get('stats'), dict), 'Shared server data marker differs')
            stats = record['stats']
        else:
            if shared.exists() or shared.is_symlink():
                self.remove_shared_tree(shared)
                removed['unsealed_trees'] += 1
            for other in sorted(self.owner.root.iterdir()):
                if not other.name.startswith(SHARED_TREE_PREFIX) or other in (shared, marker):
                    continue
                if other.name.endswith('.json'):
                    # A marker whose tree is gone (or another identity's) carries no data.
                    if not (self.owner.root / other.name[:-len('.json')]).exists():
                        other.unlink(missing_ok=True)
                    continue
                if other.is_symlink() or not other.is_dir():
                    continue                      # never ours; leave it alone
                if (other.name[len(SHARED_TREE_PREFIX):] in known
                        and (self.owner.root / (other.name + '.json')).is_file()):
                    continue                      # the same source with or without the content: kept
                self.remove_shared_tree(other)
                (self.owner.root / (other.name + '.json')).unlink(missing_ok=True)
                removed['other_identity_trees'] += 1
            report = getattr(self, 'creation_report', {})
            previous = report.get('cold_mirror_input_resolution')
            stats = self.stage_map_data(self.owner.work / 'data', shared, only_top_level=roots)
            stats = dict(stats, input_resolution=report.pop('cold_mirror_input_resolution', None))
            if previous is not None:
                report['cold_mirror_input_resolution'] = previous
            require(stats['copied_private_files'] == 0, 'Shared server data tree needs private copies')
            for current, _directories, _files in os.walk(shared, followlinks=False):
                os.chmod(current, 0o500)
            base.private_write(marker, json.dumps({'format': 1, 'key': key, 'roots': roots,
                'stats': stats}, sort_keys=True) + '\n')
        return shared, reused, stats

    def inspect_shared_tree(self, root):
        """Count a shared tree's folders, links and content files; refuse anything else. Changes nothing."""
        import single_player_content
        counts, folders = {'directories': 0, 'links': 0, 'content_files': 0}, []
        for current, directories, files in os.walk(root, followlinks=False):
            self.ctx.check()
            info = os.lstat(current)
            require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid(),
                    'Shared server data tree holds a folder that is not ours')
            folders.append(current)
            counts['directories'] += 1
            for name in files:
                leaf = os.path.join(current, name)
                info = os.lstat(leaf)
                if stat.S_ISLNK(info.st_mode):
                    counts['links'] += 1
                else:
                    # The content's files are regular files (0.13.85). remove_shared_tree refused
                    # them until 0.13.88, so the first update that changed the content could not
                    # replace the tree and no zone started (Thor export 20261127-035141).
                    require(single_player_content.own_copy(name, info),
                            'Shared server data tree holds a regular file: ' + leaf)
                    counts['content_files'] += 1
            for name in directories:
                require(not os.path.islink(os.path.join(current, name)),
                        'Shared server data tree holds a linked folder')
        return counts, folders

    def restore_shared_seals(self, removed):
        """Before the trees are chosen: a marker stands only beside a tree that can be used.

        A marker whose tree was opened and cannot be sealed again (or is gone) is removed, so
        the plan does not count on that tree: it is then an unsealed tree like one from a
        stopped build, removed when the next tree is built.
        """
        for marker in sorted(self.owner.root.glob(SHARED_TREE_PREFIX + '*.json')):
            tree = marker.with_name(marker.name[:-len('.json')])
            try:
                info = marker.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 4096:
                    continue                    # shared_tree refuses it if it is ever asked for
                record = json.loads(marker.read_text())
                stats = record.get('stats') if isinstance(record, dict) else None
            except (OSError, ValueError):
                continue
            if tree.is_symlink() or (tree.exists() and not tree.is_dir()):
                continue                        # never ours; leave it alone
            if not isinstance(stats, dict) or not self.shared_tree_sealed(tree, stats, removed):
                marker.unlink()

    def shared_tree_sealed(self, shared, stats, removed):
        """Whether a marked tree can be used as it is, or after its folders are made read-only again.

        A sealed tree's folders are read-only. A removal that was stopped half-way (0.13.88 on a
        tree with content files) leaves some of them writable and everything else as it was:
        when the tree still holds exactly what its marker counted, it is sealed again.
        """
        try:
            info = shared.lstat()
        except FileNotFoundError:
            return False
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid(),
                'Shared server data tree is not an owned directory')
        if stat.S_IMODE(info.st_mode) == 0o500:
            return True
        counts, folders = self.inspect_shared_tree(shared)
        if not (counts['directories'] == stats.get('directories')
                and counts['links'] == stats.get('linked_immutable_files')
                and counts['content_files'] == (stats.get('single_player_files') or 0)):
            return False
        for folder in folders:
            os.chmod(folder, 0o500)
        removed['opened_trees_sealed_again'] = removed.get('opened_trees_sealed_again', 0) + 1
        return True

    def remove_shared_tree(self, path):
        """Remove a shared tree: owned folders, links and the content's own files, never data.

        Everything is checked before anything is changed, so a refused tree stays as it was.
        """
        root = Path(path)
        info = root.lstat()
        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
                and root.parent == self.owner.root and root.name.startswith(SHARED_TREE_PREFIX),
                'Refusing to remove an unexpected shared server data path')
        _counts, folders = self.inspect_shared_tree(root)
        for folder in folders:
            os.chmod(folder, 0o700)
        shutil.rmtree(root)

    def start(self):
        timing = self.map_startup_timing(None)
        timing['dependency_start_scope'] = ('local_server_start: ODBC installation/probe, private runtime '
            'preparation, DbServer launch/readiness and schema snapshot; earlier PostgreSQL/Wine '
            'initialization remains included in request_to_map_ready_seconds')
        self.mark_startup_timing(timing, 'dependencies_start')
        try:
            super().start()
            self.mark_startup_timing(timing, 'dependencies_ready')
            timing['dbserver_startup_timing'] = dict(self.report.get('startup_timing', {}))
            self.capture_baseline()
            self.start_map()
        except BaseException as failure:
            timing.update(status='failed_before_map_readiness', failure_type=type(failure).__name__)
            raise

    def capture_baseline(self):
        self.baseline = self.inventory()
        require(not self.baseline,
                'First character creation requires an empty inventory; every existing character was preserved. Export this report instead of deleting it.')
        require(self.sql("SELECT dbo.coh_container_high_water('dbo.ents'::regclass);", game=True) == '0',
                'Character IDs changed before creation; preserve the profile and export the report')
        self.creation_report.update(baseline_character_count=len(self.baseline),
                                    baseline_identity_sha256=digest_json(self.baseline))

    def map_metrics_environment(self, environment, runtime):
        environment = dict(environment)
        environment.pop('ARMPORT_SERVER_METRICS', None)
        environment.pop('ARMPORT_TRUSTED_BINS', None)
        environment.pop(PHYSX_CACHE_VARIABLE, None)
        environment.pop(DEFER_ZONE_LOADS_VARIABLE, None)
        for name in ('ARMPORT_UNLOCK_ALL', 'ARMPORT_PRIMALIST', 'ARMPORT_CREATION_SETS', 'ARMPORT_POWER_VENDOR', 'ARMPORT_VENDOR_SELFTEST', 'ARMPORT_LEVEL_COMMAND',
                     'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',
                     'ARMPORT_ACCOLADE_POWERS', 'ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_RESPAWN_WAIT', 'ARMPORT_RESPAWN_SELFTEST',
                     'ARMPORT_UNEARNED_GIFT'):
            environment.pop(name, None)
        unlock = {'format': 1, 'unlock_all_requested': os.environ.get('COH_UNLOCK_ALL') == '1',
                  'primalist_active': bool(getattr(self, 'primalist', False)),
                  'applied': [], 'reason': None, 'scope': 'zone_servers'}
        # 14.0.4 (owner, 2026-12-08: "Powersets at character creation should always be unlocked"): the
        # products that open a power set, a power pool or an archetype are owned whenever the server
        # has the switch (the same patch as the two above); the game client gets the same word.
        try:
            if 'armport_server_metrics' in self.map_package:
                import armport_server_metrics_contract as unlock_contract
                if unlock_contract.account_unlock_available():
                    environment['ARMPORT_CREATION_SETS'] = '1'; unlock['applied'].append('ARMPORT_CREATION_SETS')
                    # 14.0.7 (owner, 2026-12-12): the store and veteran powers come from the VIP Vendor
                    # (the Merit Vendors of Atlas Park and Mercy Island), not by themselves; a hero's
                    # are removed once. COH_VENDOR_SELFTEST=1 (CI) lets the server try a take and a give back.
                    environment['ARMPORT_POWER_VENDOR'] = '1'; unlock['applied'].append('ARMPORT_POWER_VENDOR')
                    self.power_vendor_applied = True
                    # 14.0.8 (owner, 2026-12-13): the hero may type /levelup_xp <level> (Commands tab).
                    environment['ARMPORT_LEVEL_COMMAND'] = '1'; unlock['applied'].append('ARMPORT_LEVEL_COMMAND')
                    if os.environ.get('COH_VENDOR_SELFTEST') == '1':
                        environment['ARMPORT_VENDOR_SELFTEST'] = '1'; unlock['applied'].append('ARMPORT_VENDOR_SELFTEST')
        except (OSError, ValueError, KeyError, TypeError, AttributeError, base.DiagnosticError) as error:
            # Never a reason to stop a start: a server without the switch keeps these locks.
            if isinstance(error, base.Cancelled):
                raise
            unlock['creation_sets_error'] = type(error).__name__
        solo = solo_play_environment(environment, getattr(self, 'map_package', None),
                                     vendor='ARMPORT_POWER_VENDOR' in unlock['applied'])
        emulation = apply_server_emulation(environment)
        deferred = {'format': 1, 'requested': defer_zone_loads_requested(), 'applied': False,
                    'environment_variable': DEFER_ZONE_LOADS_VARIABLE, 'scope': 'zone_servers_only',
                    'reason': None if defer_zone_loads_requested() else 'not_requested', 'is_success_proof': False}
        enabled = 'armport_server_metrics' in self.map_package
        requested = os.environ.get('COH_TRUSTED_BINS') == '1'
        trusted = False
        cooked = {'format': 1, 'requested': physx_cache_requested(), 'applied': False,
                  'environment_variable': PHYSX_CACHE_VARIABLE, 'file': None, 'bytes_before_start': None,
                  'reason': None if physx_cache_requested() else 'not_requested'}
        if enabled:
            import armport_server_metrics_contract as metrics
            metrics.verify_current_map(Path(runtime) / 'MapServer.exe', self.map_package)
            environment['ARMPORT_SERVER_METRICS'] = '1'
            # Opt-in: a CRC-matching prepared .bin skips the source tree scan
            # and date check (patch 0120). Off unless requested and present.
            trusted = requested and metrics.trusted_bins_available()
            if trusted:
                environment['ARMPORT_TRUSTED_BINS'] = '1'
            if cooked['requested']:
                # Never a reason to stop a start: without the file the server cooks as before.
                try:
                    if not metrics.physx_cache_available():
                        cooked['reason'] = 'switch_not_in_admitted_build'
                    else:
                        path = physx_cache_file(self.owner.root, self.map_package['files']['MapServer.exe']['sha256'])
                        environment[PHYSX_CACHE_VARIABLE] = base.windows_path(path)
                        cooked.update(applied=True, file=path.name,
                                      bytes_before_start=path.stat().st_size if path.exists() else 0)
                except (OSError, ValueError, KeyError, TypeError, base.DiagnosticError) as error:
                    cooked['reason'] = 'error'
                    cooked['error_type'] = type(error).__name__
        elif cooked['requested']:
            cooked['reason'] = 'no_metrics_mapserver'
        if deferred['requested']:
            # Never a reason to stop a start: without the switch the server loads as it always did.
            try:
                if not enabled:
                    deferred['reason'] = 'no_metrics_mapserver'
                elif not metrics.deferred_load_available():
                    deferred['reason'] = 'switch_not_in_admitted_build'
                else:
                    environment[DEFER_ZONE_LOADS_VARIABLE] = '1'
                    deferred['applied'] = True
            except (OSError, ValueError, KeyError, TypeError, base.DiagnosticError) as error:
                deferred['reason'] = 'error'
                deferred['error_type'] = type(error).__name__
        if unlock['unlock_all_requested'] or unlock['primalist_active']:
            # Never a reason to stop a start: a server without the switches keeps every lock.
            try:
                if not enabled:
                    unlock['reason'] = 'no_metrics_mapserver'
                elif not metrics.account_unlock_available():
                    unlock['reason'] = 'switch_not_in_admitted_build'
                else:
                    if unlock['unlock_all_requested']:
                        environment['ARMPORT_UNLOCK_ALL'] = '1'; unlock['applied'].append('ARMPORT_UNLOCK_ALL')
                    if unlock['primalist_active']:
                        environment['ARMPORT_PRIMALIST'] = '1'; unlock['applied'].append('ARMPORT_PRIMALIST')
            except (OSError, ValueError, KeyError, TypeError, base.DiagnosticError) as error:
                unlock['reason'] = 'error'
                unlock['error_type'] = type(error).__name__
        else:
            unlock['reason'] = 'not_requested'
        self.server_metrics_enabled = enabled
        report = getattr(self, 'creation_report', None)
        if report is None and getattr(self, 'ctx', None) is not None:
            report = self.ctx.report
        if report is not None:
            report['trusted_bins'] = {'format': 1,
                'requested': requested, 'applied': trusted,
                'environment_variable': 'ARMPORT_TRUSTED_BINS',
                'reason': None if trusted or not requested else
                    ('no_metrics_mapserver' if not enabled else 'switch_not_in_admitted_build')}
            report['physx_cache'] = cooked
            report['server_emulation'] = emulation
            report['deferred_zone_load'] = deferred
            report['account_unlock'] = unlock
            report['solo_play'] = solo
        return environment

    def start_map(self):
        timing = self.map_startup_timing(1)
        self.mark_startup_timing(timing, 'map_baseline_check_started')
        self.ctx.stage('local_atlas_startup')
        game.check_game_port(7001, socket.SOCK_DGRAM)
        baseline = evidence.parse_map_status(self.query(['-getstatus', '1', '1'], 'atlas-baseline'), allow_missing=True)
        require(not baseline.get('ready'), 'Atlas was already running before this owned launch')
        timing['baseline_destination_not_started'] = (baseline.get('not_started') is True
            or baseline.get('missing') is True)
        self.map_progress_path = self.runtime / 'character-atlas-progress.bin'
        require(not self.map_progress_path.exists(), 'Stale Atlas progress file')
        environment = dict(self.owner.wine_env, **{evidence.GAME_LOOPBACK_ENV: '1',
            progress.ENVIRONMENT: base.windows_path(self.map_progress_path)})
        event_contract = self.immediate_event_contract()
        if event_contract is not None:
            character_events.validate_contract(event_contract)
            environment[character_events.ENVIRONMENT] = self.owner.args.session_id
            self.creation_report['immediate_native_events'] = {'enabled': True,
                'contract': event_contract, 'legacy_sorted_logs_used_for_ready_or_ground': False}
        environment = self.map_metrics_environment(environment, self.runtime)
        self.map_launch_utc_ms = int(time.time() * 1000)
        self.persist_startup_observation()
        self.mark_startup_timing(timing, 'map_spawn_requested')
        self.map_process = self.ctx.start('local-character-atlas', ['/usr/bin/env', '--chdir=' + str(self.runtime),
            self.owner.args.wine, base.windows_path(self.runtime / 'MapServer.exe'),
            '-nogui', '-db', '127.0.0.1', *mapserver_memory_arguments(), '-nostats', '-udp', '7001', '-tcp', '0',
            '-map_id', '1', '-donotautogroup', *LOCAL_CLIENT_LINK_OPTIONS(), *self.session_map_options(),
            *mapserver_quick_start_arguments(self.runtime)],
            env=environment)
        self.creation_report['server_quick_start'] = server_quick_start_record()
        self.creation_report['shared_heap'] = {'format': 1, 'requested': shared_heap_requested(),
            'environment_variable': SHARED_HEAP_ENVIRONMENT, 'native_option_omitted': shared_heap_requested()}
        # Use the native production grouping policy. The stock world packet
        # delivers this same flag to the client before it loads Atlas; geometry,
        # collision initialization and CLIENT_READY validation remain required.
        self.creation_report['map_autogroup_policy'] = {'native_option': '-donotautogroup',
            'configured_do_not_auto_group': True, 'policy_basis': 'native_production_default'}
        self.report['mapserver_started'] = self.ctx.report['mapserver_started'] = True
        self.sample_startup_observation(force=True)
        deadline = min(self.ctx.deadline, time.monotonic() + MAP_STARTUP_SECONDS)
        next_query = next_message = 0
        while True:
            self.ctx.check(); self.health()
            now = time.monotonic()
            require(now < deadline, 'Atlas startup timed out; export this report without another boot')
            self.sample_progress()
            bindings = evidence.game_listener_bindings(self.map_process.text(), 'atlas', pending=True)
            if bindings and now >= next_query:
                next_query = now + 60
                before = self.sample_progress(force=True)
                if not self.live_progress(before):
                    next_query = now + 5
                    continue
                sample = evidence.parse_map_status(self.query(['-getstatus', '1', '1'], 'atlas-ready'))
                after = self.sample_progress(force=True)
                guard = {'before': before, 'after': after, 'protocol': sample,
                         'requires_completed_tick_before_protocol': True}
                self.creation_report['map_startup_guard'] = guard
                self.creation_report['map_samples'].append(sample)
                if self.live_progress(after) and evidence.map_ready_current(sample):
                    progress.compare_records(after, before)
                    guard['passed'] = True
                    self.creation_report.update(map_ready=True, map_listener=bindings)
                    self.mark_startup_timing(timing, 'map_ready_observed')
                    self.sample_startup_observation(force=True)
                    self.ctx.passed(atlas_ready=True, map=sample, loopback_only=True)
                    return
            if now >= next_message:
                self.ctx.event('stage', status='running', message='Preparing Atlas Park for the character session')
                next_message = now + 5
            time.sleep(.2)

    @staticmethod
    def live_progress(value):
        return (isinstance(value, dict) and value.get('available') is True
                and type(value.get('tick_completed')) is int and value['tick_completed'] > 0
                and type(value.get('unchanged_seconds')) in (int, float) and value['unchanged_seconds'] <= 20)

    def sample_progress(self, *, force=False):
        now = time.monotonic()
        if not force and now < self.map_progress_next or self.map_process is None: return None
        self.map_progress_next = now + 5
        try:
            self.map_previous = progress.read_record(self.map_progress_path, self.map_previous)
            self.creation_report['map_progress_latest'] = self.map_previous
            return self.map_previous
        except (FileNotFoundError, progress.PublicationPending):
            return

    def map_crash_observation(self):
        console = self.map_process.text()
        crash = re.search(r'Program crash detected|Exception caught: EXCEPTION_[A-Z_]+', console)
        if crash is not None:
            return {'marker': crash.group(), 'console_offset': crash.start(),
                'context': console[max(0, crash.start() - 1000):crash.end() + 1000],
                'console_sha256': hashlib.sha256(console.encode()).hexdigest()}

    def health(self):
        super().health()
        self.sample_startup_observation()
        # Capture exact live leader/worker ownership while the Wine leader is
        # still readable. Android can deny the worker environment after that
        # leader exits; cleanup may then use only a previously authenticated,
        # unchanged worker identity. Sampling is bounded and observational.
        wine_owner = getattr(self.owner, 'wine_owner', None)
        observe = getattr(wine_owner, 'observe_live_lineage', None)
        # 0.13.72: at most once in LINEAGE_OBSERVATION_SECONDS. This ran on every health() call
        # and reads /proc files of every process and thread each time: CI run 43401783716 counted
        # 404,000 of the supervisor's 527,000 file calls of a reopen session in these readers.
        now = time.monotonic()
        if observe is not None and now >= getattr(self, 'next_lineage_observation', 0.0):
            self.next_lineage_observation = now + LINEAGE_OBSERVATION_SECONDS
            observe(min(self.ctx.deadline, now + 1),
                    prefix=self.owner.wine_env.get('WINEPREFIX'))
        if self.map_process is not None:
            crash = self.map_crash_observation()
            if crash is not None:
                self.creation_report['mapserver_crash'] = crash
                require(False, 'Atlas crashed: ' + crash['marker'] + '; export the server console and report')
            if self.map_process.process.poll() is not None:
                self.map_process_exited()
            require(not self.map_process.overflow, 'Atlas console exceeded capture bound')

    def map_process_exited(self):
        """The server of the map the hero is in has ended (character_zoning knows one case that is no failure)."""
        require(False, 'Atlas exited during character creation')

    def query(self, arguments, label):
        self.query_count += 1
        require(self.query_count <= 160, 'Character protocol query budget exceeded')
        result = self.ctx.run('character-' + label, ['/usr/bin/env', '--chdir=' + str(self.runtime),
            self.owner.args.wine, base.windows_path(self.runtime / 'MapServer.exe'), '-nogui',
            '-db', '127.0.0.1', '-dbquery', '-timeout', '10000', *arguments],
            timeout=90, env=self.owner.wine_env)
        require(result['exit_code'] == 0, 'Character protocol query failed')
        return self.ctx.children[-1].text()

    def sql_rows(self, table, fields, keys, where='TRUE'):
        require(table in self.schema['expected_tables'] and all(field in self.schema['expected_tables'][table]
                and dbserver.IDENTIFIER.fullmatch(field) for field in fields), 'Character schema contract differs')
        self.sql("SELECT coalesce(json_agg(x ORDER BY " + ','.join(keys) + "),'[]'::json) FROM (SELECT "
                 + ','.join(fields) + ' FROM dbo.' + table + ' WHERE ' + where + ') x;', game=True)
        output = self.ctx.children[-1].text().strip()
        require(len(output.encode()) <= SNAPSHOT_LIMIT, 'Character SQL evidence exceeded bound')
        values = json.loads(output)
        require(isinstance(values, list) and len(values) <= 10000, 'Malformed character SQL evidence')
        return values

    def inventory(self):
        return self.sql_rows('ents', evidence.IDENTITY_FIELDS, ('containerid',))

    def login_evidence(self):
        proof = super().login_evidence()
        if proof is not None:
            self.auth_id = proof['auth_id']
        return proof

    def session_identity(self, inventory):
        """The row of the character this session created: the one that was not there at its start."""
        known = {row['containerid'] for row in self.baseline}
        created = [row for row in inventory if row.get('containerid') not in known]
        if not created: return None
        require(len(created) == 1 and len(inventory) == len(self.baseline) + 1,
                'More than one character exists; preserve all characters and export the report')
        return created[0]

    def observe_chosen_hero(self):
        """Only a session that reopens saved heroes follows the player's choice (LocalCharacterReopenServer)."""
        return False

    def verify_current_identity(self, identity, inventory):
        identifier = identity['containerid']
        require(type(identifier) is int and identifier > 0 and identity.get('authname') == ACCOUNT
                and identity.get('authid') == self.auth_id
                and identifier not in {row['containerid'] for row in self.baseline},
                'Created character identity differs from this graphical session')

    def character_rows(self, identifier):
        return {table: self.sql_rows(table, tuple(fields) + (('logincount',) if table == 'ents' else ()),
                evidence.ROW_KEYS[table], 'containerid=' + str(identifier))
                for table, fields in evidence.SELECTED.items()}

    def heroes_rows(self, identifiers):
        """The selected rows of each of the account's heroes, by container ID (read-only)."""
        identifiers = sorted(set(identifiers))
        require(identifiers and len(identifiers) <= HERO_LIMIT and all(hero_id(value) for value in identifiers),
                'The saved game holds more characters than this app follows; preserve all data and export the report')
        return {identifier: self.character_rows(identifier) for identifier in identifiers}

    def hero_order(self, identities):
        """Container IDs, the hero played last first (ents.LastActive), then by ID.

        The launch expects the first one: its zone is the one started beside the client. The
        player's choice in the game's character list decides which hero the session follows.
        """
        identifiers = sorted(row['containerid'] for row in identities)
        require(identifiers and all(hero_id(value) for value in identifiers), 'Invalid saved hero identities')
        seen = {}
        if len(identifiers) > 1 and 'lastactive' in self.schema.get('expected_tables', {}).get('ents', ()):
            rows = self.sql_rows('ents', ('containerid', 'lastactive'), ('containerid',),
                                 'containerid IN (' + ','.join(str(value) for value in identifiers) + ')')
            seen = {row.get('containerid'): row.get('lastactive') for row in rows
                    if type(row) is dict and type(row.get('lastactive')) is str and len(row['lastactive']) <= 64}
        return sorted(identifiers, key=lambda value: (value not in seen, [-ord(c) for c in seen.get(value, '')], value))

    def unfinished_hero(self, identity, rows):
        """A hero of the account whose first zone never started, beside saved heroes, or None (read-only).

        The same row unentered_creation describes (name, account and start zone; every field a
        MapServer writes still NULL; rows only in Ents and Ents2[0]), under any container ID.
        """
        if not (type(identity) is dict and set(identity) == set(evidence.IDENTITY_FIELDS)
                and hero_id(identity.get('containerid')) and valid_character_name(identity.get('name'))
                and identity.get('authname') == ACCOUNT and hero_id(identity.get('authid'))):
            return None
        identifier = identity['containerid']
        ents, ents2 = rows.get('ents'), rows.get('ents2')
        if not (type(ents) is list and len(ents) == 1 and type(ents[0]) is dict
                and all(ents[0].get(field) is None for field in UNENTERED_NULL_FIELDS['ents'])
                and {key: ents[0].get(key) for key in evidence.IDENTITY_FIELDS} == identity
                and type(ents2) is list and len(ents2) <= 1
                and all(type(row) is dict and row.get('subid') == 0
                        and all(row.get(field) is None for field in UNENTERED_NULL_FIELDS['ents2']) for row in ents2)
                and rows.get('powers') == [] and rows.get('costumeparts') == []):
            return None
        tables = self.ents_tables()
        counts = self.container_row_counts(tables, identifier)
        if not (counts['ents'] == 1 and counts['ents2'] == len(ents2)
                and all(count == 0 for table, count in counts.items() if table not in ('ents', 'ents2'))):
            return None
        kept = {table: self.sql_rows(table, fields, evidence.ROW_KEYS[table], 'containerid=' + str(identifier))
                for table, fields in UNENTERED_RECORD_FIELDS.items()}
        return {'format': 1, 'policy': 'unfinished_hero_beside_saved_heroes_v1', 'identity': dict(identity),
                'row_counts': {table: count for table, count in counts.items() if count},
                'tables_checked': len(tables), 'rows': kept,
                'start_map_id': kept['ents'][0].get('staticmapid') if len(kept['ents']) == 1 else None}

    def remove_unfinished_hero(self, record):
        """Delete exactly that hero's two rows in one statement (it rolls back whole); its ID stays used."""
        tables = self.ents_tables()
        identity = record['identity']
        identifier, auth_id, name = identity['containerid'], identity['authid'], identity.get('name')
        ents2_rows = record['row_counts'].get('ents2', 0)
        require(hero_id(identifier) and hero_id(auth_id) and ents2_rows in (0, 1) and valid_character_name(name),
                'Invalid unfinished character record')
        where = ' WHERE containerid=' + str(identifier)
        others = ''.join(' OR EXISTS (SELECT 1 FROM dbo.' + table + where + ')'
                         for table in tables if table not in ('ents', 'ents2'))
        self.ctx.event('stage', status='running', message=(
            'Removing the unfinished ' + name + ': it was created, but its first zone never started, so it never '
            'entered the game. The report keeps a copy of its rows.'))
        statement = (
            'DO $$DECLARE removed_ents integer; removed_ents2 integer; BEGIN '
            'DELETE FROM dbo.ents2' + where + ' AND subid=0'
            + ''.join(' AND ' + field + ' IS NULL' for field in UNENTERED_NULL_FIELDS['ents2']) + '; '
            'GET DIAGNOSTICS removed_ents2 = ROW_COUNT; '
            # The player chose the name, so it enters SQL only as its digest.
            'DELETE FROM dbo.ents' + where + " AND md5(name)='" + hashlib.md5(name.encode()).hexdigest()
            + "' AND authname='" + ACCOUNT + "' AND authid=" + str(auth_id)
            + ''.join(' AND ' + field + ' IS NULL' for field in UNENTERED_NULL_FIELDS['ents']) + '; '
            'GET DIAGNOSTICS removed_ents = ROW_COUNT; '
            'IF removed_ents <> 1 OR removed_ents2 <> ' + str(ents2_rows) + ' OR EXISTS (SELECT 1 FROM dbo.ents'
            + where + ')' + others + " THEN RAISE EXCEPTION 'The unfinished character rows changed'; END IF; END$$;")
        try:
            output = self.sql(statement, game=True)
        except base.DiagnosticError as failure:
            raise base.DiagnosticError('The unfinished ' + name + ' could not be removed and nothing was changed ('
                                       + str(failure)[-300:] + '); export this report') from failure
        require(output == 'DO', 'Unexpected result removing the unfinished ' + name + '; export this report')
        return dict(record, removed=True)

    def ents_tables(self):
        path = Path(self.schema_dir) / ENTS_TEMPLATE
        require(ENTS_TEMPLATE in self.schema['files'] and path.is_file() and not path.is_symlink(),
                'The verified schema has no Ents template')
        return ents_family_tables(path.read_text(encoding='utf-8'), self.schema['expected_tables'])

    def container_row_counts(self, tables, identifier):
        require(type(identifier) is int and identifier > 0 and tables and all(
            dbserver.IDENTIFIER.fullmatch(table) for table in tables), 'Invalid character row count request')
        union = ' UNION ALL '.join("SELECT '" + table + "' AS t, count(*)::integer AS n FROM dbo." + table
                                   + ' WHERE containerid=' + str(identifier) for table in tables)
        counts = json.loads(self.sql("SELECT coalesce(json_object_agg(t, n),'{}'::json) FROM (" + union + ') x;',
                                     game=True))
        require(isinstance(counts, dict) and set(counts) == set(tables)
                and all(type(count) is int and count >= 0 for count in counts.values()),
                'Character row counts are unreadable')
        return counts

    def unentered_creation(self, inventory, rows=None):
        """The row of a character whose first zone never started, or None (read-only).

        Its identity is the accepted local one (ID 1, any name the game accepts
        since 0.13.62), its rows exist only in Ents and Ents2[0], every field a
        MapServer writes is still NULL (LoginCount included), it has no powers or
        costume, and ID 1 is the only ID ever allocated. Any other inventory is a
        character this never touches.
        """
        if not (type(inventory) is list and len(inventory) == 1 and type(inventory[0]) is dict):
            return None
        identity = inventory[0]
        if not (set(identity) == set(evidence.IDENTITY_FIELDS) and type(identity.get('containerid')) is int
                and identity['containerid'] == 1 and valid_character_name(identity.get('name'))
                and identity.get('authname') == ACCOUNT and type(identity.get('authid')) is int
                and 0 < identity['authid'] <= 2147483647):
            return None
        rows = self.character_rows(1) if rows is None else rows
        ents, ents2 = rows.get('ents'), rows.get('ents2')
        if not (type(ents) is list and len(ents) == 1 and type(ents[0]) is dict
                and all(ents[0].get(field) is None for field in UNENTERED_NULL_FIELDS['ents'])
                and {key: ents[0].get(key) for key in evidence.IDENTITY_FIELDS} == identity
                and type(ents2) is list and len(ents2) <= 1
                and all(type(row) is dict and row.get('subid') == 0
                        and all(row.get(field) is None for field in UNENTERED_NULL_FIELDS['ents2']) for row in ents2)
                and rows.get('powers') == [] and rows.get('costumeparts') == []):
            return None
        tables = self.ents_tables()
        counts = self.container_row_counts(tables, 1)
        if not (counts['ents'] == 1 and counts['ents2'] == len(ents2)
                and all(count == 0 for table, count in counts.items() if table not in ('ents', 'ents2'))):
            return None
        if self.sql("SELECT dbo.coh_container_high_water('dbo.ents'::regclass);", game=True) != '1':
            return None
        kept = {table: self.sql_rows(table, fields, evidence.ROW_KEYS[table], 'containerid=1')
                for table, fields in UNENTERED_RECORD_FIELDS.items()}
        return {'format': 1, 'policy': 'unentered_first_creation_row_v1', 'identity': dict(identity),
                'row_counts': {table: count for table, count in counts.items() if count},
                'tables_checked': len(tables), 'character_id_high_water': 1, 'rows': kept,
                'start_map_id': kept['ents'][0].get('staticmapid') if len(kept['ents']) == 1 else None}

    def remove_unentered_creation(self, unentered):
        """Delete that row and give ID 1 back in one statement (it rolls back whole)."""
        tables = self.ents_tables()
        auth_id = unentered['identity']['authid']
        name = unentered['identity'].get('name')
        ents2_rows = unentered['row_counts'].get('ents2', 0)
        require(type(auth_id) is int and 0 < auth_id <= 2147483647 and ents2_rows in (0, 1)
                and valid_character_name(name), 'Invalid unfinished character record')
        others = ''.join(' OR EXISTS (SELECT 1 FROM dbo.' + table + ' WHERE containerid=1)'
                         for table in tables if table not in ('ents', 'ents2'))
        self.ctx.event('stage', status='running', message=(
            'Removing the unfinished ' + name + ': it was created, but its first zone never started, so it never '
            'entered the game. The report keeps a copy of its rows.'))
        statement = (
            'DO $$DECLARE removed_ents integer; removed_ents2 integer; BEGIN '
            'DELETE FROM dbo.ents2 WHERE containerid=1 AND subid=0'
            + ''.join(' AND ' + field + ' IS NULL' for field in UNENTERED_NULL_FIELDS['ents2']) + '; '
            'GET DIAGNOSTICS removed_ents2 = ROW_COUNT; '
            # The player chose the name (0.13.62), so it enters SQL only as its digest.
            "DELETE FROM dbo.ents WHERE containerid=1 AND md5(name)='" + hashlib.md5(name.encode()).hexdigest()
            + "' AND authname='" + ACCOUNT + "' AND authid=" + str(auth_id)
            + ''.join(' AND ' + field + ' IS NULL' for field in UNENTERED_NULL_FIELDS['ents']) + '; '
            'GET DIAGNOSTICS removed_ents = ROW_COUNT; '
            'IF removed_ents <> 1 OR removed_ents2 <> ' + str(ents2_rows) + ' OR EXISTS (SELECT 1 FROM dbo.ents)'
            + others + " THEN RAISE EXCEPTION 'The unfinished character rows changed'; END IF; "
            # setval is not transactional (001-coh-compat.sql); it runs only after every check passed.
            "PERFORM setval(pg_get_serial_sequence('dbo.ents', 'containerid'), 1, false); "
            "IF dbo.coh_container_high_water('dbo.ents'::regclass) <> 0 THEN "
            "RAISE EXCEPTION 'Character ID 1 stayed allocated'; END IF; END$$;")
        try:
            output = self.sql(statement, game=True)
        except base.DiagnosticError as failure:
            raise base.DiagnosticError('The unfinished ' + name + ' could not be removed and nothing was changed ('
                                       + str(failure)[-300:] + '); export this report') from failure
        require(output == 'DO', 'Unexpected result removing the unfinished ' + name + '; export this report')
        require(self.inventory() == [] and self.sql("SELECT dbo.coh_container_high_water('dbo.ents'::regclass);",
                                                     game=True) == '0',
                'The unfinished ' + name + ' is still present after its removal; export this report')
        return dict(unentered, removed=True, character_id_high_water_after=0)

    def validate_saved_rows(self, rows, inventory):
        # logins_in_session (0.13.99): one, and one more for each time the hero came back from the
        # game's character list (character_zoning._poll_reentry).
        return validate_character_rows(rows, self.baseline, inventory,
                                       self.schema['expected_attributes'], self.auth_id,
                                       expected_login_count=self.creation_report.get('logins_in_session', 1))

    def connection_metadata(self):
        return {}

    def saved_metadata(self, snapshot):
        return {}

    def observe_connected_character(self):
        pass

    def connected_status(self, sample):
        return evidence.connected_on_atlas(sample)

    def native_logout_record(self):
        return logout_record(self.current_logs())

    def native_positions(self):
        values = self.current_native_events()
        return (native_position_records(self.current_logs()) if values is None
                else character_events.positions_after_ready(values))

    def native_terminal_position(self, delivery, ready_utc_ms, now_utc_ms):
        return native_logout_position(self.current_logs(), delivery, ready_utc_ms, now_utc_ms)

    def immediate_event_contract(self):
        if CHARACTER != LEGACY_CHARACTER:
            # The native producer (wine_character_events.c) reports only THORHERO;
            # any other name is read from the stock entity logs (0.13.62).
            return None
        package = getattr(self, 'map_package', {})
        return package.get('inputs', {}).get('mapserver_progress', {}).get('events_contract')

    def current_native_events(self):
        if self.immediate_event_contract() is None:
            return None  # Retained legacy donors keep their existing proof path.
        current = self.sample_progress(force=True)
        if not self.live_progress(current):
            return []
        require(self.map_process is not None and self.map_process.process.poll() is None,
                'Immediate native event producer is no longer owned and running')
        values = character_events.records(self.map_process.text(), session=self.owner.args.session_id,
            progress=current, launch_utc_ms=self.map_launch_utc_ms,
            now_utc_ms=int(time.time() * 1000), db_id=self.creation_report['character_id'],
            auth_id=self.auth_id)
        self.creation_report['immediate_native_events'].update(event_count=len(values),
            latest_event=values[-1] if values else None, observed_utc_ms=int(time.time() * 1000))
        return values

    def native_ready_record(self):
        values = self.current_native_events()
        return (ready_record(self.current_logs()) if values is None
                else character_events.latest_ready(values))

    def native_ground_evidence(self, delivery, *, max_age_ms=180000):
        values = self.current_native_events()
        return stable_ground_evidence(self.current_logs() if values is None else [], delivery,
            int(time.time() * 1000), max_age_ms=max_age_ms,
            positions=None if values is None else character_events.positions_after_ready(values))

    def note_save_wait(self, pending, delivery=None):
        """14.0.16, measurement only: which condition the save check is waiting on after a logout was sent.

        Thor 14.0.15: 75.8 s passed between the logout's delivery and the answer, over five polls,
        and the exports could not say which condition each poll waited for. Per condition: the
        first and last time it was the one pending, and how often; the time the check was
        satisfied. Nothing here changes what is accepted or when. Always returns None.
        """
        try:
            if pending is None:
                return None
            now_ms = int(time.time() * 1000)
            sent = delivery.get('sent_utc_ms') if type(delivery) is dict else None
            if 'save_wait' not in self.creation_report and sent is None:
                if not (self.owner.args.state / 'character-logout.json').is_file():
                    return None                      # ordinary play: no logout was asked for
            wait = self.creation_report.setdefault('save_wait', {'format': 1, 'is_success_proof': False, 'conditions': {}})
            if type(sent) is int:
                wait.setdefault('delivery_sent_utc_ms', sent)
            row = wait['conditions'].setdefault(pending, {'first_utc_ms': now_ms, 'polls': 0})
            row['polls'] += 1
            row['last_utc_ms'] = now_ms
            if pending == 'satisfied' and type(wait.get('delivery_sent_utc_ms')) is int:
                wait['seconds_from_delivery'] = round((now_ms - wait['delivery_sent_utc_ms']) / 1000, 3)
        except Exception:
            pass
        return None

    def character_evidence(self):
        self.tick_external_maps()
        if self.creation_report['verified']: return self.creation_report
        now = time.monotonic()
        if now < self.character_next: return None
        self.character_next = now + POLL_SECONDS
        self.health(); self.sample_progress()
        if self.auth_id is None: return None
        if (getattr(self.owner, 'MANUAL_SESSION', False) and self.requires_saved_character
                and not self.creation_report['connected_on_atlas']):
            # 0.13.87: the player may enter with another saved hero than the launch expected, or
            # with one made in the character list (observe_chosen_hero follows that choice; a
            # created hero turns this session into a creation and leaves this branch).
            # Baseline SQL already authenticated the existing identity. Waiting
            # at character selection must not repeatedly spawn translated status
            # probes until their operation-count limit expires. A current native
            # READY record only triggers the unchanged full SQL/protocol proof;
            # it never grants character connection by itself.
            baseline = self.creation_report.get('baseline', {})
            require(self.creation_report.get('existing_character_verified') is True
                    and type(baseline.get('character_id')) is int
                    and baseline['character_id'] == self.CHARACTER_ID
                    and type(baseline.get('auth_id')) is int and baseline['auth_id'] == self.auth_id,
                    'Manual connection wait lacks the verified saved character identity')
            self.creation_report['character_id'] = baseline['character_id']
            if self.native_ready_record() is None and not self.observe_chosen_hero():
                policy = self.ctx.report.setdefault('character_observer_metrics', {}).setdefault(
                    'manual_login_wait', {'policy': 'native_ready_triggers_full_sql_and_protocol_proof',
                        'translated_status_probes_skipped': 0, 'sql_inventory_reads_skipped': 0,
                        'baseline_identity_verified': True, 'connection_claimed': False})
                policy['translated_status_probes_skipped'] += 1
                policy['sql_inventory_reads_skipped'] += 1
                return None
        # After this session's native Atlas connection has been proved, neither
        # SQL inventory nor another translated MapServer.exe -getstatus process
        # adds gameplay liveness: owned service/process checks and current native
        # progress continue independently. Keep optional recovery/task observers
        # active, and require a valid current logout delivery before beginning
        # the unchanged full disconnected/SQL/native-position save proof below.
        # This is a phase transition, never a cached successful save result.
        if self.creation_report['connected_on_atlas']:
            current = self.sample_progress(force=True)
            if not self.live_progress(current): return None
            client_pid = self.creation_report.get('client_pid')
            if type(client_pid) is not int or client_pid <= 0: return None
            delivery = read_logout_delivery(self.owner.args.state / 'character-logout.json',
                self.owner.args.session_id, client_pid, self.creation_report['character_id'],
                self.creation_report.get('client_ready_observed_utc_ms'), int(time.time() * 1000))
            if delivery is None:
                # Retain complete current native event identity/sequence guards,
                # including late malformed or foreign lines. These owned pipe
                # reads (or retained legacy logger reads) are inexpensive; only
                # the competing translated protocol/SQL probes are omitted.
                self.native_ready_record()
                self.observe_connected_character()
                policy = self.ctx.report.setdefault('character_observer_metrics', {}).setdefault(
                    'steady_state_policy', {'policy': 'native_connection_then_delivery_triggered_save',
                        'translated_status_probes_skipped': 0, 'sql_inventory_reads_skipped': 0,
                        'current_native_progress_required': True, 'optional_action_observers_preserved': True,
                        'current_native_event_identity_checks_preserved': True,
                        'fresh_full_save_proof_required': True})
                policy['translated_status_probes_skipped'] += 1
                policy['sql_inventory_reads_skipped'] += 1
                return None
        before = self.sample_progress(force=True)
        if not self.live_progress(before): return None
        inventory = self.inventory()
        # 0.13.62: the session's character is the account's one row under
        # whatever name the player gave it in the creator (the DbServer inserts
        # it at Enter Game); verify_current_identity checks it is this session's
        # (new, or the preserved ID 1), and its name binds the session.
        identity = self.session_identity(inventory)
        if identity is None: return None
        identifier = identity['containerid']
        self.verify_current_identity(identity, inventory)
        self.bind_session_character(identity)
        sample = evidence.parse_character_status(self.query(['-getstatus', '3', str(identifier)], 'player-status'),
            identifier, CHARACTER, ACCOUNT, allow_missing=True)
        after = self.sample_progress(force=True)
        if not self.live_progress(after): return None
        progress.compare_records(after, before)
        self.creation_report['character_progress_guard'] = {'before': before, 'after': after, 'passed': True}
        self.creation_report['character_samples'].append(sample)
        self.creation_report.update(character_id=identifier, auth_id=self.auth_id)
        if self.connected_status(sample):
            self.creation_report['db_map_assignment_observed'] = True
            ready = self.native_ready_record()
            if ready is not None and not self.creation_report['connected_on_atlas']:
                self.creation_report.update(connected_on_atlas=True, client_ready_evidence=ready,
                    client_ready_observed_utc=base.utc(), client_ready_observed_utc_ms=int(time.time() * 1000),
                    **self.connection_metadata())
                self.mark_startup_timing(self.initial_startup_timing, 'client_world_ready_observed')
            if self.creation_report['connected_on_atlas']:
                self.observe_connected_character()
            return None
        if not self.creation_report['connected_on_atlas'] or sample.get('connected') or sample.get('in_map_transfer'):
            return self.note_save_wait('player_still_connected_or_in_transfer' if self.creation_report['connected_on_atlas'] else None)
        client_pid = self.creation_report.get('client_pid')
        if type(client_pid) is not int or client_pid <= 0: return None
        delivery = read_logout_delivery(self.owner.args.state / 'character-logout.json',
            self.owner.args.session_id, client_pid, identifier,
            self.creation_report.get('client_ready_observed_utc_ms'), int(time.time() * 1000))
        if delivery is None: return self.note_save_wait('no_logout_delivery_for_this_hero')
        logout = self.native_logout_record()
        if logout is None or not logout_follows_delivery(logout, delivery):
            return self.note_save_wait('no_native_logout_record_after_the_delivery', delivery)
        self.creation_report.update(disconnected_before_sql=True, requested_logout_observed=True,
            logout_timer_observed=True, logout_delivery=delivery, logout_timer_evidence=logout)
        rows = self.character_rows(identifier)
        snapshot = self.validate_saved_rows(rows, inventory)
        if snapshot is None: return self.note_save_wait('saved_rows_not_valid_yet', delivery)
        final_progress = self.sample_progress(force=True)
        if not self.live_progress(final_progress): return self.note_save_wait('map_progress_not_live', delivery)
        self.note_save_wait('satisfied', delivery)
        # SQL reads can take time; recheck the bounded receipt at the save point.
        final_delivery = read_logout_delivery(self.owner.args.state / 'character-logout.json',
            self.owner.args.session_id, client_pid, identifier,
            self.creation_report.get('client_ready_observed_utc_ms'), int(time.time() * 1000))
        require(final_delivery == delivery, 'Character logout delivery changed during save verification')
        self.snapshot = snapshot
        self.creation_report.update(verified=True, committed_sql_verified=True, disconnected_before_sql=True,
            requested_logout_observed=True, logout_timer_observed=True, forced_stop_before_save=False,
            logout_delivery=delivery, logout_timer_evidence=logout, map_progress_at_save=final_progress,
            saved_utc=base.utc(), snapshot_sha256=digest_json(snapshot),
            table_sha256={name: digest_json(value) for name, value in rows.items()},
            row_counts={name: len(value) for name, value in rows.items()},
            evidence_scope='fresh_graphical_character_ready_on_atlas_then_requested_logout_timer_and_committed_full_character_rows')
        self.creation_report.update(self.saved_metadata(snapshot))
        self.creation_report['class_name'] = self.saved_class_name(rows)
        return self.creation_report

    def saved_class_name(self, rows):
        """The saved hero's archetype as the database names it (0.13.88; for the report only)."""
        try:
            number = rows['ents'][0]['class']
            return next((row['name'] for row in self.schema['expected_attributes']['attributes']
                         if row['id'] == number), None)
        except (KeyError, IndexError, TypeError):
            return None

    def collect(self, target):
        self.sample_startup_observation(force=True)
        startup = self.creation_report.get('map_startup_observation') or {}
        timings = self.creation_report.get('map_startup_timing') or []
        if startup or timings:
            base.private_write(target / 'map-startup-observation.json',
                json.dumps(base.redacted_value({'format': 1, 'session_id': self.owner.args.session_id,
                    'maps': startup, 'map_startup_timing': timings,
                    'physical_startup_gain_validated': False}, self.ctx.secrets), indent=2) + '\n')
        # Atlas has substantially more diagnostics than the login-only mode.
        # Keep its bounded complete logs in one member of the outer support ZIP.
        # Do not widen the accepted login-only collector's two-MiB limit.
        if self.process is not None:
            text = base.redact(self.process.text(), self.ctx.secrets)
            require(len(text.encode()) <= 2 * 1024 * 1024, 'Server console evidence exceeded bound')
            base.private_write(target / 'local-dbserver-console.txt', text)
        if self.map_process is not None:
            raw = base.redact(self.map_process.text(), self.ctx.secrets).encode()
            require(len(raw) <= 16 * 1024 * 1024, 'Atlas console evidence exceeded export bound')
            base.private_write(target / 'character-atlas-console.txt', raw.decode())
            heap = self.creation_report.setdefault('shared_heap', {'format': 1, 'requested': shared_heap_requested()})
            heap['active_console'] = shared_heap_console(raw.decode())
        if self.snapshot is not None:
            base.private_write(target / 'character-saved-snapshot.json', json.dumps(self.snapshot, indent=2) + '\n')
        self.collect_server_logs(target)

    def server_log_roots(self):
        """Only runtimes created by this server session may supply native logs."""
        roots = [(self.runtime, '')] if self.runtime is not None else []
        for attribute, label in (('atlas_map_runtime', 'map-1'), ('kings_row_runtime', 'map-5')):
            path = getattr(self, attribute, None)
            if path is not None and path != self.runtime:
                require(path.parent == self.runtime.parent,
                        'Character map log runtime escaped the owned session root')
                roots.append((path, label))
        return roots

    def server_log_location(self, path):
        matches = [(root, prefix) for root, prefix in self.server_log_roots() if root in path.parents]
        require(len(matches) == 1, 'Server log path escaped its owned runtime')
        root, prefix = matches[0]
        relative = path.relative_to(root).as_posix()
        return root, (prefix + '/' + relative if prefix else relative)

    def server_log_paths(self):
        """Enumerate the owned logger tree, never the immutable game data tree.

        Both native services write below logs/. Root-level logs are retained
        too, but traversing data/ to find them made a readiness poll visit about
        177,000 unrelated files on the accepted physical 0.11.3 run.
        """
        if self.runtime is None:
            return [], {'directories': 0, 'entries': 0}
        require(not self.runtime.is_symlink(), 'Linked server log runtime refused')
        if not self.runtime.exists():
            return [], {'directories': 0, 'entries': 0}
        paths, counts = [], {'directories': 0, 'entries': 0}
        pending = []
        for root, _ in self.server_log_roots():
            require(not root.is_symlink(), 'Linked server log runtime refused')
            if root.exists():
                pending.append((root, False))
        while pending:
            directory, recursive = pending.pop()
            descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                info = os.fstat(descriptor)
                require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid(),
                        'Invalid or foreign character server log directory')
                counts['directories'] += 1
                require(counts['directories'] <= SERVER_LOG_COUNT_LIMIT,
                        'Character server log directory count exceeded bound')
                with os.scandir(descriptor) as entries:
                    for entry in entries:
                        counts['entries'] += 1
                        require(counts['entries'] <= 4096,
                                'Character server log directory entries exceeded bound')
                        path = directory / entry.name
                        if entry.name.endswith('.log'):
                            paths.append(path)
                            require(len(paths) <= SERVER_LOG_COUNT_LIMIT,
                                    'Character server log count exceeded bound')
                        elif recursive or entry.name == 'logs':
                            require(not entry.is_symlink(), 'Linked server log directory refused')
                            if entry.is_dir(follow_symlinks=False):
                                pending.append((path, True))
            finally:
                os.close(descriptor)
        return sorted(paths), counts

    def current_logs(self):
        """Read bounded snapshots from the current owned native logger tree."""
        started = time.monotonic()
        paths, counts = self.server_log_paths()
        total, records = 0, []
        for path in paths:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                before = os.fstat(descriptor)
                require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                        and before.st_uid == os.geteuid() and before.st_size <= SERVER_LOG_FILE_LIMIT,
                        'Invalid or oversized character server log')
                total += before.st_size
                require(total <= SERVER_LOG_TOTAL_LIMIT, 'Character server logs exceeded bound')
                with os.fdopen(descriptor, 'rb', closefd=False) as source:
                    raw = source.read(before.st_size)
                after = os.fstat(descriptor)
                require(after.st_nlink == 1 and after.st_uid == before.st_uid
                        and len(raw) == before.st_size <= after.st_size <= SERVER_LOG_FILE_LIMIT,
                        'Character server log changed or exceeded bound while reading')
            finally:
                os.close(descriptor)
            records.append((self.server_log_location(path)[1], raw.decode('utf-8', errors='replace')))
        metrics = self.ctx.report.setdefault('character_observer_metrics', {}).setdefault('native_log_reads',
            {'scope': 'owned_runtime_root_and_complete_logs_subtree', 'reads': 0, 'total_ms': 0, 'max_ms': 0})
        elapsed_ms = round((time.monotonic() - started) * 1000, 3)
        metrics.update(reads=metrics['reads'] + 1, last_ms=elapsed_ms,
            total_ms=round(metrics['total_ms'] + elapsed_ms, 3), max_ms=max(metrics['max_ms'], elapsed_ms),
            last_files=len(paths), last_bytes=total, last_directories=counts['directories'],
            last_entries=counts['entries'])
        return records

    def collect_server_logs(self, target):
        require(target.is_dir() and not target.is_symlink(), 'Linked server evidence directory refused')
        paths, _ = self.server_log_paths()
        destination = target / 'character-server-logs.zip'
        require(not destination.is_symlink(), 'Linked server log archive refused')
        temporary = target / ('character-server-logs.tmp-' + base.secrets.token_hex(8))
        closed_sources = all(child is None or child.process.poll() is not None
                             for child in (self.process, self.map_process))
        manifest = {'format': 1, 'scope': 'current_owned_character_server_logs',
            'session_id': self.owner.args.session_id, 'truncated': False, 'files': {},
            'collection_phase': 'closed_server_logs' if closed_sources else 'live_snapshot'}
        source_total = exported_total = after_total = 0
        try:
            with temporary.open('xb') as output:
                os.chmod(temporary, 0o600)
                with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                    for path in paths:
                        # current_logs() already rejects linked leaves; preserve
                        # that protection and also reject linked parents/owners.
                        log_root, name = self.server_log_location(path)
                        current = path.parent
                        while True:
                            require(current.is_dir() and not current.is_symlink(), 'Linked server log directory refused')
                            if current == log_root: break
                            require(log_root in current.parents, 'Server log path escaped its owned runtime')
                            current = current.parent
                        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                        try:
                            before = os.fstat(descriptor)
                            require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                                    and before.st_uid == os.geteuid() and before.st_size <= SERVER_LOG_FILE_LIMIT,
                                    'Invalid or oversized character server log')
                            with os.fdopen(descriptor, 'rb', closefd=False) as source:
                                raw = source.read(before.st_size)
                            after = os.fstat(descriptor)
                            require(after.st_nlink == 1 and after.st_uid == before.st_uid
                                    and len(raw) == before.st_size <= after.st_size <= SERVER_LOG_FILE_LIMIT
                                    and (not closed_sources or after.st_size == before.st_size),
                                    'Character server log changed or exceeded bound while reading')
                        finally:
                            os.close(descriptor)
                        # Preserve every non-secret byte, including non-UTF8
                        # legacy log text. Redaction is the only transformation.
                        redacted = base.redact(raw.decode('utf-8', errors='surrogateescape'),
                            self.ctx.secrets).encode('utf-8', errors='surrogateescape')
                        source_total += len(raw); exported_total += len(redacted); after_total += after.st_size
                        require(source_total <= SERVER_LOG_TOTAL_LIMIT
                                and after_total <= SERVER_LOG_TOTAL_LIMIT
                                and exported_total <= SERVER_LOG_TOTAL_LIMIT
                                and len(redacted) <= SERVER_LOG_FILE_LIMIT,
                                'Character server logs exceeded export bound')
                        manifest['files'][name] = {'source_bytes': len(raw),
                            'source_sha256': hashlib.sha256(raw).hexdigest(), 'exported_bytes': len(redacted),
                            'exported_sha256': hashlib.sha256(redacted).hexdigest(),
                            'source_bytes_after_read': after.st_size,
                            'appended_bytes_after_snapshot': after.st_size - before.st_size,
                            'redacted': raw != redacted, 'truncated': False}
                        archive.writestr(name, redacted)
                    manifest.update(file_count=len(paths), source_bytes=source_total,
                                    source_bytes_after_read=after_total, exported_bytes=exported_total)
                    document = json.dumps(manifest, indent=2) + '\n'
                    require(len(document.encode()) <= 128 * 1024, 'Server log manifest exceeded bound')
                    archive.writestr('manifest.json', document)
                output.flush(); os.fsync(output.fileno())
            require(temporary.stat().st_size <= SERVER_LOG_TOTAL_LIMIT + 1024 * 1024,
                    'Character server log archive exceeded bound')
            os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        self.ctx.report['character_server_logs'] = {'path': destination.name,
            'bytes': destination.stat().st_size, 'sha256': base.file_hash(destination),
            'manifest_sha256': hashlib.sha256(document.encode()).hexdigest(),
            'file_count': len(paths), 'source_bytes': source_total, 'exported_bytes': exported_total,
            'source_bytes_after_read': after_total, 'collection_phase': manifest['collection_phase'],
            'truncated': False, 'redacted_files': sum(item['redacted'] for item in manifest['files'].values())}


class LocalCharacterReopenServer(LocalCharacterServer):
    """Reopen one preserved real player; SQL is evidence and never a game input."""
    REPORT_KEY = 'character_reopen'
    requires_saved_character = True
    CHARACTER_ID = 1

    def __init__(self, owner):
        super().__init__(owner)
        self.baseline_snapshot = None
        self.failed_after_snapshot = None
        self.baseline_enhancements = None
        self.creation_report.update(before_character_id=self.CHARACTER_ID,
            baseline_character_id=self.CHARACTER_ID, existing_character_verified=False,
            preserved_existing_identity=False, powers_preserved=False, costume_preserved=False,
            native_client_ready_observed=False, ordinary_stuck_observed=False,
            on_atlas_safe_position=False, stable_ground_verified=False,
            recovery_requested=False, recovery_verified=False,
            committed_native_position_verified=False, committed_safe_position_verified=False,
            operation='reopen_existing_character')

    def initialize(self):
        # Refuse a missing or interrupted profile before the parent can create
        # its cluster, role, compatibility schema, or marker. Creation remains
        # an explicit separate entry point and is never a reopen fallback.
        marker = self.profile / 'profile.json'
        require(not self.profile.is_symlink() and self.profile.is_dir(),
                'Existing character profile is missing; do not create a replacement')
        record = login.profile_record(marker)
        require(record['initialized'] is True and (self.profile / 'pgdata' / 'PG_VERSION').is_file()
                and not (self.profile / 'pgdata').is_symlink()
                and (self.profile / 'credentials.json').is_file()
                and not (self.profile / 'credentials.json').is_symlink(),
                'Existing character profile is incomplete; preserve it and export the report')
        super().initialize()
        require(self.report.get('profile_reused') is True,
                'Character reopen requires the reused persistent profile')

    def prepare_runtime(self):
        super().prepare_runtime()
        # The current reader repair enables a stock, read-only native purchase
        # witness. DbServer transmits this category level to its owned MapServer.
        # Retained runtime producers keep their original logging configuration.
        if (isinstance(self.manual_atlas_startup, dict)
                and self.manual_atlas_startup.get('levelup_ui_repair_save') is not None):
            config = self.runtime / 'data/server/db/servers.cfg'
            text = re.sub(r'(?im)^\s*SetLogLevel\s+entity\s+[^\r\n]*\r?\n?', '', config.read_text())
            base.private_write(config, text.rstrip() + '\nSetLogLevel entity 1\n')
            self.creation_report['native_training_logging'] = {
                'entity': 1, 'stock_purchase_records': True,
                'current_reader_repair_only': True, 'other_categories_changed': False,
                'native_dbserver_manifest_sha256': self.manual_atlas_startup['manifest_sha256']}

    def capture_baseline(self, *, switch_to=None, entered_map_id=None):
        """Read every saved hero before the client can log in; the one played last is expected.

        switch_to (14.0.4): read them all again while the client is at the game's character
        list between two heroes, and make that saved hero the session's (switch_hero).
        """
        self.baseline = self.inventory()
        heroes = [row for row in self.baseline if row.get('authname') == ACCOUNT]
        require(heroes and heroes == self.baseline and len({row.get('authid') for row in heroes}) == 1
                and all(hero_id(row.get('containerid')) for row in heroes),
                'Reopen requires the saved heroes of the one COHLOCAL account; preserve all characters')
        auth_id = heroes[0].get('authid')
        require(type(auth_id) is int and 0 < auth_id <= 4294967295
                and len({row.get('name') for row in heroes}) == len(heroes)
                and len({row['containerid'] for row in heroes}) == len(heroes),
                'Preserved character identity differs from the accepted local account (COHLOCAL)')
        account = self.sql("SELECT containerid || '|' || authname FROM dbo.shardaccounts "
            "WHERE lower(authname)=lower('COHLOCAL') ORDER BY containerid;", game=True)
        require(account == str(auth_id) + '|' + ACCOUNT, 'Preserved character account differs from SQL')
        order = self.hero_order(heroes)
        # 14.0.21: the player's own choice comes before the hero played last (the first read only:
        # a switch between heroes in the game's list follows the game).
        choice = expected_hero_choice() if switch_to is None else None
        picked = choice is not None and choice in order
        if picked:
            order = [choice] + [value for value in order if value != choice]
        all_rows = self.heroes_rows(order)
        enhancements = native_producer_matches(self.creation_report.get('mapserver_producer', {}))
        self.hero_baselines = {}
        for identity in heroes:
            identifier = identity['containerid']
            rows = all_rows[identifier]
            parents = rows.get('ents', [])
            require(len(parents) == 1 and type(parents[0].get('logincount')) is int
                    and 0 < parents[0]['logincount'] < 2**31 - 1,
                    'Existing character has no accepted committed login baseline')
            count = parents[0]['logincount']
            snapshot = validate_character_rows(rows, self.baseline, self.baseline,
                self.schema['expected_attributes'], auth_id, existing_identity=identity,
                expected_login_count=count, name=identity.get('name'))
            require(snapshot is not None, 'Existing character powers/costume are incomplete; do not synthesize them')
            entry = {'identity': identity, 'rows': rows, 'snapshot': snapshot, 'login_count': count,
                     'saved_position': self.saved_position_row(identifier)}
            if enhancements:
                entry['boosts'] = self.sql_rows('boosts', BOOST_FIELDS, ('containerid', 'subid'),
                                                'containerid=' + str(identifier))
            self.hero_baselines[identifier] = entry
        if switch_to is not None:
            require(switch_to in self.hero_baselines, 'The hero that entered is not a saved hero of this account; '
                                                      'preserve all data and export the report')
            record = self.creation_report.setdefault('heroes', {'format': 1})
            record.update(count=len(heroes), order=order, sql_game_mutations_performed=False)
            self.use_hero_baseline(switch_to, chosen=True, switched=True, entered_map_id=entered_map_id)
            return
        # Every saved hero is read before the client can log in; the one played last is expected.
        self.creation_report['heroes'] = {'format': 1, 'count': len(heroes), 'order': order,
            'expected_character_id': order[0], 'chosen_character_id': None, 'choice': None,
            # 14.0.21: why that hero is the expected one, and what the Play tab asked for (None: nothing).
            'expected_by': 'player_choice' if picked else 'last_played', 'player_choice': choice,
            'policy': 'the_hero_that_enters_the_game_is_the_session_hero_v1',
            'sql_game_mutations_performed': False}
        self.use_hero_baseline(order[0])
        if self.stock_power_diagnostics_enabled():
            self.creation_report['stock_power_lifecycle_before_login'] = self.stock_power_lifecycle(
                self.hero_baselines[order[0]]['rows'])
        self.ctx.event('existing_character_ready', session_id=self.owner.args.session_id,
            character_id=self.CHARACTER_ID, auth_id=auth_id, account=ACCOUNT, name=CHARACTER,
            existing_character_verified=True, before_login_count=self.baseline_snapshot['login_count'],
            hero_count=len(heroes))
        # 14.0.21: the saved heroes by name, for the app's "hero to get ready" (in the order above).
        names = {row['containerid']: row.get('name') for row in heroes}
        self.ctx.event('saved_heroes', session_id=self.owner.args.session_id,
            heroes=[{'id': identifier, 'name': names[identifier]} for identifier in order if type(names.get(identifier)) is str][:48],
            expected_character_id=order[0], expected_by='player_choice' if picked else 'last_played')

    def inventory(self):
        rows = super().inventory()
        if getattr(self, 'hero_baselines', None) and isinstance(self.baseline, list):
            rows = self.set_aside_new_heroes(rows)
            self.accept_deleted_heroes(rows)
        return rows

    def set_aside_new_heroes(self, rows):
        """14.0.9: heroes made in the character list after one has played (client patch 0149).

        Their rows are not the session's until one of them has entered the game and its first
        save is in the database (character_zoning.switch_hero). Until then every check sees the
        heroes of the launch, as before; what is set aside is recorded. Only with the hero
        switch on, and never in a session that began with a hero made in the creator.
        """
        if (os.environ.get('COH_HERO_SWITCH') != '1' or not self.creation_report.get('connected_on_atlas')
                or getattr(self, 'created_in_session', False)):
            return rows
        known = {row['containerid'] for row in self.baseline}
        extra = [row for row in rows if type(row) is dict and row.get('containerid') not in known]
        if not extra:
            return rows
        require(len(extra) <= 8 and all(hero_id(row.get('containerid')) and row.get('authname') == ACCOUNT
                and row.get('authid') == self.baseline[0].get('authid') and valid_character_name(row.get('name'))
                and row['containerid'] > max(known) for row in extra),
                'An unexpected character appeared in the database; preserve all characters and export the report')
        pending = self.__dict__.setdefault('new_heroes', {})
        for row in extra:
            if row['containerid'] not in pending:
                pending[row['containerid']] = row
                self.ctx.event('hero_made_in_session', format=1, session_id=self.owner.args.session_id,
                               character_id=row['containerid'], name=row['name'], account=ACCOUNT)
        self.creation_report.setdefault('heroes', {'format': 1})['made_in_session'] = [
            {'character_id': key, 'name': value['name']} for key, value in sorted(pending.items())]
        return [row for row in rows if row not in extra]

    def accept_deleted_heroes(self, inventory):
        """Saved heroes the player deleted in the game's character list leave the baseline (0.13.94).

        Only before a hero has entered the game, only with the DbServer's own delete line for
        that ID and name, and never the last one (the client's list refuses that: patch 0137).
        The other heroes' rows and identities are checked as before, against the baseline
        without the deleted ones. A deleted hero that the launch expected stays the session's
        name until another enters (nobody can enter under it), so the entrant is followed as a
        choice. Nothing is written to the database here.
        """
        present = {row.get('containerid') for row in inventory if type(row) is dict}
        missing = [row for row in self.baseline if row['containerid'] not in present]
        if not missing:
            return []
        require(not self.creation_report.get('connected_on_atlas'),
                'A saved hero disappeared after the session\'s hero entered the game; preserve all data and export the report')
        require(len(missing) < len(self.baseline),
                'Every saved hero is gone; preserve all data and export the report')
        wanted = {(row['containerid'], row['name']) for row in missing}
        deadline = time.monotonic() + DELETE_RECORD_SECONDS
        while True:
            # The log is buffered: the line can be a moment behind the rows.
            records = set(delete_records(self.current_logs()))
            if wanted <= records or time.monotonic() >= deadline:
                break
            time.sleep(0.5)
        require(wanted <= records,
                'A saved hero is gone without the DbServer\'s record of its deletion; preserve all data and export the report')
        gone = {row['containerid'] for row in missing}
        self.baseline = [row for row in self.baseline if row['containerid'] not in gone]
        for identifier in gone:
            self.hero_baselines.pop(identifier, None)
        heroes = self.creation_report['heroes']
        deleted = heroes.setdefault('deleted', [])
        deleted += [{'character_id': row['containerid'], 'name': row['name'],
                     'was_the_expected_hero': row['containerid'] == heroes.get('expected_character_id')}
                    for row in missing]
        heroes.update(count=len(self.baseline), order=[item for item in heroes['order'] if item not in gone],
                      deleted_policy=DELETED_HEROES_POLICY)
        self.creation_report.update(baseline_character_count=len(self.baseline),
                                    baseline_identity_sha256=digest_json(self.baseline))
        for row in missing:
            self.ctx.event('hero_deleted', format=1, session_id=self.owner.args.session_id,
                           character_id=row['containerid'], name=row['name'], account=ACCOUNT,
                           saved_heroes_left=len(self.baseline))
        return missing

    def saved_position_row(self, identifier):
        values = self.sql_rows('ents', ('containerid', 'mapid', 'staticmapid', 'posx', 'posy', 'posz'),
                               ('containerid',), 'containerid=' + str(identifier))
        require(len(values) == 1 and set(values[0]) == {'containerid', 'mapid', 'staticmapid', 'posx', 'posy', 'posz'},
                'Existing character position snapshot differs')
        return values[0]

    def use_hero_baseline(self, identifier, *, chosen=False, switched=False, entered_map_id=None):
        """Make one saved hero the session's: its ID, name and the rows read before login.

        chosen: the player entered with another hero than the launch expected. That is only
        possible before the first connection, and nothing about the first hero was changed.
        switched (14.0.4): the session's hero went to the game's character list and the player
        entered with this one; its rows were read again after the first hero's logout (switch_hero).
        """
        entry = self.hero_baselines[identifier]
        identity, rows, snapshot, count = entry['identity'], entry['rows'], entry['snapshot'], entry['login_count']
        require(not chosen or switched or not self.creation_report.get('connected_on_atlas'),
                'The hero cannot change after it entered the game; preserve all data and export the report')
        self.CHARACTER_ID = identifier
        if chosen:
            self.creation_report['name'] = bind_hero(identity.get('name'), identifier, replace=True)
            self.require_station_travel_name()
        else:
            self.bind_session_character(identity)
        self.baseline_snapshot = snapshot
        position = self.character_position(allow_unassigned_active_map=True, value=dict(entry['saved_position']),
                                           activate=not chosen, entered_map_id=entered_map_id if switched else None)
        self.creation_report.update(existing_character_verified=True,
            before_character_id=identifier, baseline_character_id=identifier,
            baseline_character_count=len(self.baseline), baseline_identity_sha256=digest_json(self.baseline),
            before_login_count=count,
            baseline={'character_id': identifier, 'auth_id': identity['authid'],
                'identity_sha256': digest_json(identity), 'snapshot_sha256': digest_json(snapshot),
                'table_sha256': {name: digest_json(value) for name, value in rows.items()},
                'row_counts': {name: len(value) for name, value in rows.items()},
                'login_count': count, 'captured_utc': base.utc(), 'saved_position': position},
            sql_game_mutations_performed=False)
        self.baseline_enhancements = None
        self.creation_report.pop('enhancement_baseline', None)
        if 'boosts' in entry:
            boosts = entry['boosts']
            semantic = enhancement_semantics(boosts, rows['powers'], self.schema['expected_attributes']['attributes'])
            self.baseline_enhancements = {'rows': boosts, 'semantic': semantic}
            self.creation_report['enhancement_baseline'] = {'row_count': len(boosts),
                'rows_sha256': digest_json(boosts), 'semantic_sha256': digest_json(semantic),
                'attachment_identity': 'native_PowerID_resolved_to_stable_power_UniqueID',
                'sql_game_mutations_performed': False}
        if chosen:
            self.creation_report.pop('stock_power_lifecycle_before_login', None)
        return entry

    def entered_heroes(self):
        """(name, map) of heroes of the account that resumed on an owned zone server (the zoning server reads them)."""
        return []

    def created_hero_supported(self):
        return False

    def observe_chosen_hero(self):
        """Follow the player's choice in the game's character list (before the first connection).

        The launch expected the hero played last. A resume line under another name is another
        saved hero of the account (its rows were read before login: use_hero_baseline), or a
        hero made in the character list (adopt_created_hero). Returns True when the session's
        hero changed, so the ordinary full inspection runs now.
        """
        if (getattr(self, 'hero_baselines', None) is None or self.creation_report.get('connected_on_atlas')
                or getattr(self, 'created_in_session', False)):
            return False
        entered = {name: map_id for name, map_id in self.entered_heroes() if name != CHARACTER}
        names = sorted(entered)
        if not names:
            return False
        require(len(names) == 1 and valid_character_name(names[0]),
                'Two heroes entered the game in one session; preserve all data and export the report')
        inventory = self.inventory()
        rows = [row for row in inventory if row.get('name') == names[0] and row.get('authname') == ACCOUNT]
        require(len(rows) == 1 and hero_id(rows[0].get('containerid'))
                and rows[0].get('authid') == self.baseline_snapshot['identity']['authid'],
                'The hero that entered the game is not one of the COHLOCAL account; preserve all data and export')
        identity = rows[0]
        heroes = self.creation_report['heroes']
        if identity['containerid'] in self.hero_baselines:
            require(evidence._same(identity, self.hero_baselines[identity['containerid']]['identity'])
                    and evidence._same(inventory, self.baseline),
                    'A saved hero changed before it entered the game; preserve all data and export the report')
            self.use_hero_baseline(identity['containerid'], chosen=True, entered_map_id=entered[names[0]])
            heroes.update(chosen_character_id=identity['containerid'], choice='another_saved_hero')
        else:
            require(identity['containerid'] not in {row['containerid'] for row in self.baseline}
                    and self.created_hero_supported(),
                    'More than one character exists; preserve all characters and export the report')
            self.adopt_created_hero(identity, inventory, entered[names[0]])
            heroes.update(chosen_character_id=identity['containerid'], choice='created_in_the_character_list')
        self.ctx.event('session_hero', format=1, session_id=self.owner.args.session_id,
            character_id=identity['containerid'], name=CHARACTER, account=ACCOUNT,
            created_in_session=heroes['choice'] == 'created_in_the_character_list',
            expected_character_id=heroes['expected_character_id'])
        return True

    def adopt_created_hero(self, identity, inventory, entered_map_id=None):
        raise base.DiagnosticError('More than one character exists; preserve all characters and export the report')

    def session_identity(self, inventory):
        """The session's saved hero among the account's heroes."""
        rows = [row for row in inventory if row.get('containerid') == self.CHARACTER_ID]
        require(len(rows) == 1 and len(inventory) == len(self.baseline),
                'More than one character exists; preserve all characters and export the report')
        return rows[0]

    def stock_power_diagnostics_enabled(self):
        """Supplemental reads belong only to the fully verified new Game lane."""
        if getattr(self.owner, 'client_renderer_attribution', False) is not True:
            return False
        producer = self.ctx.report.get('client_renderer_attribution')
        return (type(producer) is dict and producer.get('verified') is True
            and re.fullmatch(r'[0-9a-f]{64}', str(getattr(self.owner, 'client_executable_sha256', ''))) is not None
            and producer.get('client_executable_sha256') == self.owner.client_executable_sha256
            and re.fullmatch(r'[0-9a-f]{64}', str(producer.get('manifest_sha256', ''))) is not None
            and re.fullmatch(r'[0-9a-f]{40}', str(producer.get('repository_commit', ''))) is not None
            and producer.get('source_freshness_preserved') is True
            and producer.get('renderer_changed') is False)

    def stock_power_lifecycle(self, rows):
        """Optional finite SQL observations; no DayJob eligibility or save pass."""
        result = {'format': 1, 'optional': True, 'status': 'unavailable',
            'dayjob_grant_verified': False, 'login_eligibility_verified': False,
            'spatial_predicates_verified': False, 'sql_game_mutations_performed': False}
        if not self.stock_power_diagnostics_enabled():
            return dict(result, reason='Current typed renderer diagnostic producer is disabled')
        try:
            require(type(rows.get('powers')) is list and 0 < len(rows['powers']) <= POWER_DELTA_LIMIT,
                    'Stock lifecycle power count exceeds finite scope')
            where = 'containerid=' + str(self.CHARACTER_ID)
            parent = self.sql_rows('ents', ('containerid', 'lastactive'), ('containerid',), where)
            extension = self.sql_rows('ents2', ('containerid', 'subid', 'lastdayjobsstart'),
                                      ('containerid', 'subid'), where)
            fields = ('containerid', 'subid', 'uniqueid', 'numcharges', 'usagetime', 'availabletime', 'creationtime')
            powers = self.sql_rows('powers', fields, ('containerid', 'subid'), where)
            require(len(parent) == 1 and set(parent[0]) == {'containerid', 'lastactive'}
                    and type(parent[0]['containerid']) is int and parent[0]['containerid'] == self.CHARACTER_ID
                    and len(extension) == 1 and set(extension[0]) == {'containerid', 'subid', 'lastdayjobsstart'}
                    and type(extension[0]['containerid']) is int and extension[0]['containerid'] == self.CHARACTER_ID
                    and type(extension[0]['subid']) is int and extension[0]['subid'] == 0,
                    'Stock lifecycle parent identity differs')
            timestamps = {'lastactive': parent[0]['lastactive'], 'lastdayjobsstart': extension[0]['lastdayjobsstart']}
            require(all(value is None or type(value) is str and len(value) <= 64
                    and re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}:[0-9]{2}'
                                     r'(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}(?::[0-9]{2})?)?', value)
                    for value in timestamps.values()), 'Stock lifecycle timestamp differs')
            require(len(powers) == len(rows['powers']) and all(type(row) is dict and set(row) == set(fields)
                    for row in powers), 'Stock lifecycle selected columns or count differ')
            for selected, observed in zip(rows['powers'], powers):
                require(all(evidence._same(selected[key], observed[key])
                        for key in ('containerid', 'subid', 'uniqueid'))
                        and all(observed[key] is None or type(observed[key]) is int
                                and 0 <= observed[key] <= 0xffffffff for key in ('numcharges', 'creationtime'))
                        and all(observed[key] is None or type(observed[key]) in (int, float)
                                and math.isfinite(observed[key]) and abs(observed[key]) <= 0x7fffffff
                                for key in ('usagetime', 'availabletime')),
                        'Stock lifecycle power identity or typed values differ')
            result.update(status='observed', timestamps=timestamps, powers=powers,
                lifecycle_rows_sha256=digest_json(powers), selected_power_rows_sha256=digest_json(rows['powers']),
                native_last_time_column='ents.lastactive', last_day_jobs_start_column='ents2.lastdayjobsstart',
                observation_only=True)
        except Exception as error:
            result['reason'] = 'Optional bounded lifecycle observation unavailable: ' + type(error).__name__
        return result

    def login_evidence(self):
        proof = super().login_evidence()
        if (proof is not None and getattr(self, 'hero_baselines', None)
                and proof['character_count'] < len(self.baseline)):
            self.inventory()                # a hero deleted in the character list (0.13.94)
            proof = super().login_evidence()
        if proof is not None:
            require(self.baseline_snapshot is not None
                    and proof['auth_id'] == self.baseline_snapshot['identity']['authid']
                    and proof['character_count'] == len(self.baseline),
                    'Current graphical login differs from the preserved character account')
        return proof

    def verify_current_identity(self, identity, inventory):
        require(self.baseline_snapshot is not None
                and evidence._same(identity, self.baseline_snapshot['identity'])
                and evidence._same(inventory, self.baseline)
                and self.auth_id == identity['authid'],
                'Reopened character or inventory differs from its preserved baseline')

    def connection_metadata(self):
        require(self.baseline_snapshot is not None and self.creation_report['existing_character_verified'] is True,
                'Reopened connection lacks a committed existing character baseline')
        return {'reopen_verified': True, 'existing_character_verified': True,
                'preserved_existing_identity': True, 'native_client_ready_observed': True}

    def character_position(self, *, allow_unassigned_active_map=False, value=None, activate=True, entered_map_id=None):
        # value: the row read before login (capture_baseline reads every saved hero's).
        # entered_map_id: used by the zoning server (a hero chosen after another had played).
        value = self.saved_position_row(self.CHARACTER_ID) if value is None else value
        # Before login, MapId is an active assignment and may be SQL NULL.
        # StaticMapId retains the saved Atlas destination. Only the read-only
        # baseline accepts that unassigned state; connected save still needs 1.
        assigned_to_atlas = type(value['mapid']) is int and value['mapid'] == 1
        require(type(value['containerid']) is int and value['containerid'] == self.CHARACTER_ID
                and (assigned_to_atlas or allow_unassigned_active_map and value['mapid'] is None)
                and type(value['staticmapid']) is int and value['staticmapid'] == 1
                and all(type(value[key]) in (int, float) and math.isfinite(value[key])
                        and abs(value[key]) <= 1000000 for key in ('posx', 'posy', 'posz')),
                'Existing character map or position differs from Atlas')
        return value

    def relocation_delivery(self):
        client_pid = self.creation_report.get('client_pid')
        if type(client_pid) is not int or client_pid <= 0:
            return None
        return read_logout_delivery(self.owner.args.state / 'character-relocation.json',
            self.owner.args.session_id, client_pid, self.CHARACTER_ID,
            self.creation_report.get('client_ready_observed_utc_ms'), int(time.time() * 1000),
            action='stuck', max_age_ms=RELOCATION_MAX_AGE_MS)

    def remember_reward_connection(self):
        proof = self.creation_report
        now_ms = int(time.time() * 1000)
        identity = reopen_connection_binding(proof, self.owner.args.session_id,
            proof.get('client_pid'), now_ms)
        if identity is None or proof.get('monorail_enabled') is not True:
            return
        history = proof.setdefault('reward_connection_history', [])
        if history and history[-1]['client_ready_evidence'] == proof['client_ready_evidence']:
            return
        require(len(history) < 5, 'Reward connection history exceeds the supported native zoning bound')
        keys = ('session_id', 'client_pid', 'character_id', 'auth_id', 'map_id', 'name', 'account',
            'existing_character_verified', 'preserved_existing_identity', 'reopen_verified',
            'native_client_ready_observed', 'connected_on_supported_map', 'db_map_assignment_observed',
            'monorail_enabled', 'mapserver_producer', 'character_progress_guard',
            'client_ready_observed_utc_ms', 'client_ready_evidence', 'connected_on_atlas')
        history.append(json.loads(json.dumps({key: proof[key] for key in keys})))

    def observe_connected_character(self):
        self.remember_reward_connection()
        delivery = self.relocation_delivery()
        if delivery is None:
            return
        previous = self.creation_report.get('relocation_delivery')
        require(previous is None or previous == delivery,
                'Ordinary recovery delivery changed after request')
        self.creation_report.update(recovery_requested=True, relocation_delivery=delivery)
        ground = self.native_ground_evidence(delivery)
        if ground is None:
            return
        self.creation_report.update(recovery_verified=True, ordinary_stuck_observed=True, on_atlas_safe_position=True,
            stable_ground_verified=True, relocation_delivery=delivery, ground_evidence=ground)
        if 'ground_observed_utc_ms' not in self.creation_report:
            self.creation_report.update(ground_observed_utc=base.utc(),
                                        ground_observed_utc_ms=int(time.time() * 1000))

    def validate_saved_rows(self, rows, inventory):
        require(self.baseline_snapshot is not None, 'Existing character baseline is missing')
        self.native_reward_credit = None
        self.native_training_save = None
        self.native_power_load_normalization = None
        self.native_stock_power_preservation = None
        before = self.baseline_snapshot
        after = validate_character_rows(rows, self.baseline, inventory,
            self.schema['expected_attributes'], self.auth_id,
            existing_identity=before['identity'],
            expected_login_count=before['login_count'] + self.creation_report.get('logins_in_session', 1))
        if after is None:
            return None
        location = self.observe_saved_location()
        if self.baseline_enhancements is not None:
            boosts = self.sql_rows('boosts', BOOST_FIELDS, ('containerid', 'subid'),
                                   'containerid=' + str(self.CHARACTER_ID))
            comparison = {'verified': False, 'status': 'incomplete',
                'before_rows': self.baseline_enhancements['rows'], 'saved_rows': boosts,
                'before_semantic_sha256': digest_json(self.baseline_enhancements['semantic']),
                'sql_game_mutations_performed': False, 'native_save_failure_proven': False,
                'native_gameplay_inventory_change_independently_verified': False,
                'attachment_identity': 'native_PowerID_resolved_to_stable_power_UniqueID',
                'scope': 'unchanged_enhancement_payload_and_stable_power_attachment',
                'numeric_default_equivalence': 'native_PACKTYPE_INT_FLOAT_NULL_equals_zero_only',
                'numeric_default_source_sha256': BOOST_ZERO_DEFAULT_SOURCE.copy(),
                'reason': 'Saved enhancement rows require typed attachment validation'}
            self.creation_report['enhancement_preservation'] = comparison
            semantic = enhancement_semantics(boosts, after['rows']['powers'], self.schema['expected_attributes']['attributes'])
            equal = evidence._same(self.baseline_enhancements['semantic'], semantic)
            additive = None if equal else self.accept_added_inventory_enhancements(semantic)
            accepted = equal or additive is not None
            comparison.update(verified=accepted, status='verified' if accepted else 'incomplete',
                saved_semantic_sha256=digest_json(semantic), reason=('Enhancement payload and attachment preserved'
                if equal else 'Every prior enhancement preserved; bounded additions verified in committed inventory'
                if additive is not None else 'Observed enhancement change exceeds the bounded additive inventory policy; '
                    'ordinary logout and saved-location evidence are retained separately'))
            if additive is not None:
                comparison.update(scope='prior_enhancements_preserved_with_bounded_inventory_additions',
                                  additive_inventory=additive)
            if not accepted and self.enhancement_change_in_ordinary_play():
                # 0.13.83. Thor 0.13.82, export 20261124-181441: two enhancements dropped in play; the
                # definition look-up raised FileNotFoundError in a shared zone tree and the launch was
                # marked failed, although its logout, disconnect and saved location were all verified.
                # A played character gains, slots, combines and sells enhancements; the comparison is
                # kept as a record and no longer decides the launch.
                comparison.update(status='changed_in_play', play_change_recorded=True,
                    reason='Enhancements changed during ordinary play; recorded, not judged')
            else:
                require(accepted, 'Character diagnostic incomplete: saved enhancements changed outside the '
                        'verified preservation policy. This does not establish a failed native save.')
        if self.stock_power_diagnostics_enabled():
            self.creation_report['stock_power_lifecycle_after_logout'] = self.stock_power_lifecycle(rows)
        # Only the typed current reader repair permits the finite first-training
        # transition or exact stock level-2 auto-set load normalization. It
        # observes stock native success and committed SQL; it
        # supplies no character input and never changes database rows. The
        # authored task profile retains its original strict level/power guards.
        if (isinstance(self.manual_atlas_startup, dict)
                and self.manual_atlas_startup.get('levelup_ui_repair_save') is not None
                and self.creation_report.get('task_gate_required') is not True
                and (not evidence._same(before['rows']['ents'][0]['level'], after['rows']['ents'][0]['level'])
                    or not evidence._same(before['rows']['powers'], after['rows']['powers']))):
            import native_training_save
            now_ms = int(time.time() * 1000)
            receipt = read_logout_delivery(self.owner.args.state / 'character-logout.json',
                self.owner.args.session_id, self.creation_report.get('client_pid'), self.CHARACTER_ID,
                self.creation_report.get('client_ready_observed_utc_ms'), now_ms)
            logs = self.current_logs()
            if not evidence._same(before['rows']['ents'][0]['level'], after['rows']['ents'][0]['level']):
                self.native_training_save = native_training_save.verify(logs, self.creation_report,
                    receipt, logout_record(logs), before['rows'], after['rows'],
                    self.schema['expected_attributes']['attributes'], session=self.owner.args.session_id,
                    client_pid=self.creation_report.get('client_pid'), now_utc_ms=now_ms)
            else:
                self.native_power_load_normalization = native_training_save.verify_reopen_normalization(
                    logs, self.creation_report, receipt, logout_record(logs), before['rows'], after['rows'],
                    self.schema['expected_attributes']['attributes'], session=self.owner.args.session_id,
                    client_pid=self.creation_report.get('client_pid'), now_utc_ms=now_ms)
        if not evidence._same(before['rows']['powers'], after['rows']['powers']):
            self.native_stock_power_preservation = self.stock_power_preservation_evidence(before, after)
            # 14.0.22: which powers this save no longer has and which are new (recorded for every
            # policy below; the host judges it where a session was to take powers from the hero).
            self.creation_report['saved_power_changes'] = saved_power_changes(before['rows']['powers'],
                after['rows']['powers'], self.schema['expected_attributes']['attributes'])
        else:
            self.creation_report.pop('saved_power_changes', None)
        progress = False
        for table in evidence.SELECTED:
            previous = before['rows'][table]
            current = after['rows'][table]
            if table == 'ents':
                previous = [{key: value for key, value in row.items() if key != 'logincount'} for row in previous]
                current = [{key: value for key, value in row.items() if key != 'logincount'} for row in current]
            if (table == 'powers' and not self.saved_selected_rows_match(table, previous, current)
                    and self.accept_added_temporary_powers(before, after)):
                continue
            if table in ('ents', 'powers') and not self.saved_selected_rows_match(table, previous, current):
                if progress is False:   # evaluated once, for both tables together
                    progress = self.accept_gameplay_progress(before, after)
                if progress:
                    continue
            if (not self.saved_selected_rows_match(table, previous, current)
                    and self.unlock_all_change_recorded(table)):
                continue
            if (table == 'powers' and not self.saved_selected_rows_match(table, previous, current)
                    and self.vip_vendor_change_recorded()):
                continue
            if not self.saved_selected_rows_match(table, previous, current):
                # A typed SQL snapshot after logout is evidence of the observed
                # difference, not a successful persistence proof. Preserve it
                # even when strict selected-row comparison stops verification.
                delta = stock_power_delta(before['rows']['powers'], after['rows']['powers'],
                    self.schema['expected_attributes']['attributes'])
                failure = {'format': 1, 'status': 'failed', 'failed_table': table,
                    'save_verified': False, 'save_acceptance_changed': False,
                    'after_snapshot_sha256': digest_json(after), 'power_delta': delta}
                self.creation_report['save_comparison_failure'] = failure
                observed = {'format': 1, 'status': 'failed', 'save_verified': False,
                    'failed_table': table, 'snapshot': json.loads(json.dumps(after)),
                    'snapshot_sha256': digest_json(after),
                    'evidence_scope': 'typed_after_logout_SQL_observation_strict_save_comparison_failed'}
                if len((json.dumps(observed, indent=2) + '\n').encode()) <= SNAPSHOT_LIMIT:
                    self.failed_after_snapshot = observed
                    failure['after_snapshot_export_status'] = 'available'
                else:
                    failure['after_snapshot_export_status'] = 'exceeded_bounded_export_scope'
                require(False, 'Committed existing character rows changed after reopen: ' + table)
        self.creation_report.update(saved_position=location['saved_position'],
            saved_native_position_evidence=location['native_position_evidence'],
            committed_native_position_verified=True,
            committed_safe_position_verified=location['requested_recovery_verified'])
        return after

    def vip_vendor_change_recorded(self):
        """14.0.7, the VIP Vendor: the server itself takes a hero's catalogue powers off once.

        With ARMPORT_POWER_VENDOR applied to the zone servers the map server removes those powers
        at a hero's first login (and gives or removes what the hero chooses at the vendor). The
        saved power rows then differ across a reopen (run 48998147121: "Committed existing character
        rows changed after reopen: powers" after the reset and the server's own trial). These are
        the game's own saves; the powers table is recorded and not judged, as for "Unlock all
        content". Other tables are judged as before.
        """
        if not getattr(self, 'power_vendor_applied', False):
            return False
        self.creation_report.setdefault('vip_vendor_changes', {
            'format': 1, 'status': 'powers_changed_with_vip_vendor', 'tables': ['powers'],
            'save_comparison_skipped': True, 'sql_game_mutations_performed': False})
        return True

    def unlock_all_change_recorded(self, table):
        """0.13.85, "Unlock all content": the game itself grants what the account now owns.

        At login the map server awards store and veteran badges and their powers, and the
        DbServer writes the granted account bits into the character. These are the game's own
        saves, not ordinary play the progress policy knows, so with the option on (and the same
        preconditions as that policy) a changed table is recorded and not judged.
        """
        if os.environ.get('COH_UNLOCK_ALL') != '1' or not self.enhancement_change_in_ordinary_play():
            return False
        record = self.creation_report.setdefault('unlock_all_changes', {
            'format': 1, 'status': 'changed_with_unlock_all', 'tables': [],
            'save_comparison_skipped': True, 'sql_game_mutations_performed': False})
        if table not in record['tables']:
            record['tables'].append(table)
        return True

    def enhancement_change_in_ordinary_play(self):
        """The preconditions of the inventory and progress policies: ARM64 client, no task
        profile, an ordinary logout observed, the disconnect before the SQL read, no forced stop."""
        proof = self.creation_report
        if (os.environ.get('COH_CLIENT_ARCH', 'x86') != 'arm64'
                or proof.get('task_gate_required') is True
                or not all(proof.get(key) is True for key in
                           ('disconnected_before_sql', 'requested_logout_observed', 'logout_timer_observed'))
                or proof.get('forced_stop_before_save') is not False):
            return False
        return reopen_connection_binding(proof, self.owner.args.session_id, proof.get('client_pid'),
                                         int(time.time() * 1000)) is not None

    def accept_gameplay_progress(self, before, after):
        """ARM64: accept a reopen whose saved changes are only ordinary native play.

        Same preconditions as the inventory policy (ordinary logout observed,
        disconnect before the SQL read, no forced stop, no task profile). The
        result is recorded either way; only an accepted one changes the outcome.
        """
        proof = self.creation_report
        if (os.environ.get('COH_CLIENT_ARCH', 'x86') != 'arm64'
                or proof.get('task_gate_required') is True
                or not all(proof.get(key) is True for key in
                    ('disconnected_before_sql', 'requested_logout_observed', 'logout_timer_observed'))
                or proof.get('forced_stop_before_save') is not False):
            return None
        now_ms = int(time.time() * 1000)
        binding = reopen_connection_binding(proof, self.owner.args.session_id, proof.get('client_pid'), now_ms)
        if binding is None:
            return None
        import native_training_save
        start = proof.get('client_ready_observed_utc_ms')
        purchases = (native_training_save.session_purchases(self.current_logs(), start, now_ms)
                     if type(start) is int else None)
        result = gameplay_progress(before['rows'], after['rows'],
                                   self.schema['expected_attributes']['attributes'], purchases)
        result['connection'] = binding
        proof['gameplay_progress'] = result
        return result if result['accepted'] else None

    def accept_added_inventory_enhancements(self, semantic):
        """ARM64: accept committed additions without asserting their loot cause.

        Called only after the ordinary save's identity, logout/disconnect and
        SQL-location checks. All other selected SQL fields still pass their
        existing comparators before the caller marks the complete save verified.
        """
        proof = self.creation_report
        if (os.environ.get('COH_CLIENT_ARCH', 'x86') != 'arm64'
                or proof.get('task_gate_required') is True
                or self.baseline_enhancements is None
                or not all(proof.get(key) is True for key in
                    ('disconnected_before_sql', 'requested_logout_observed', 'logout_timer_observed'))
                or proof.get('forced_stop_before_save') is not False):
            return None
        binding = reopen_connection_binding(proof, self.owner.args.session_id,
            proof.get('client_pid'), int(time.time() * 1000))
        if binding is None:
            return None
        additions = additive_inventory_enhancements(self.baseline_enhancements['semantic'], semantic,
            self.schema['expected_attributes']['attributes'])
        if additions is None:
            return None
        try:
            definitions = observed_inventory_boost_definitions(self, additions, binding['map_id'])
        except (OSError, UnicodeError, base.DiagnosticError) as exc:
            proof['enhancement_preservation']['definition_check_error_type'] = type(exc).__name__
            return None
        return {'format': 1, 'policy': 'arm64_preserve_prior_and_allow_new_inventory_only_v1',
            'connection': binding, 'prior_enhancement_rows_preserved': True,
            'added_inventory_count': len(additions), 'additions': additions,
            'current_readonly_definitions': definitions,
            'definition_identity_during_observation_verified': True,
            'definition_identity_since_preparation_verified': False,
            'native_effect_verified': False,
            'native_award_causality_verified': False, 'combat_defeat_verified': False,
            'sql_game_mutations_performed': False}

    def observe_saved_location(self):
        """Capture SQL/native location even when another diagnostic fails later."""
        delivery = self.relocation_delivery()
        requested = self.creation_report.get('recovery_requested') is True or delivery is not None
        self.creation_report['recovery_requested'] = requested
        ground = None
        ready_ms = self.creation_report['client_ready_observed_utc_ms']
        if requested:
            require(self.creation_report.get('recovery_verified') is True
                    and self.creation_report.get('stable_ground_verified') is True,
                    'Existing character was not observed stable after requested ordinary recovery')
            require(delivery is not None and delivery == self.creation_report.get('relocation_delivery'),
                    'Ordinary recovery delivery changed before save')
            ground = self.native_ground_evidence(delivery, max_age_ms=300000)
            require(ground is not None, 'Native character position fell or became stale before save')
            ready_ms = self.creation_report['ground_observed_utc_ms']
        logout = read_logout_delivery(self.owner.args.state / 'character-logout.json',
            self.owner.args.session_id, self.creation_report['client_pid'], self.CHARACTER_ID,
            ready_ms, int(time.time() * 1000))
        require(logout is not None, 'Save was not requested after the current native connection or optional recovery')
        positions = self.native_positions()
        # This proves the native position committed by ordinary logout, not
        # stable ground or collision geometry. No recovery command is needed.
        positions = [value for value in positions
                     if self.creation_report['client_ready_observed_utc_ms'] <= value['utc_ms']
                     <= logout['sent_utc_ms'] + 999]
        native = positions[-1] if positions else None
        require(native is not None and -999 <= logout['sent_utc_ms'] - native['utc_ms'] <= 180000
                and all(type(value) in (int, float) and math.isfinite(value)
                        and abs(value) <= 1000000 for value in native['position'])
                and above_native_fall_floor(native['position'][1]),
                'No fresh valid native Atlas position before ordinary logout')
        position = self.character_position()
        current_position = [position[key] for key in ('posx', 'posy', 'posz')]
        # Retain the fresh periodic/native producer gate above. Prefer the
        # actual stock logout location when it is present: it includes final
        # movement between the 30-second sample and ordinary logout. A stale
        # SQL position matching the earlier sample must still be refused.
        # Retained donors lacking that stock line keep the prior proof path.
        terminal = self.native_terminal_position(logout,
            self.creation_report['client_ready_observed_utc_ms'], int(time.time() * 1000))
        if terminal is not None:
            terminal.update(session_id=self.owner.args.session_id,
                db_id=self.CHARACTER_ID, auth_id=self.auth_id,
                client_pid=self.creation_report['client_pid'],
                connection_binding='previously_validated_current_session_reopen_connection',
                native_log_contains_character_db_id=False,
                native_log_contains_session_or_client_pid=False,
                prior_native_position_evidence=native)
            native = terminal
        require(above_native_fall_floor(position['posy'])
                and all(abs(a-b) <= 2 for a, b in zip(current_position, native['position'])),
                'Committed character position differs from the current native Atlas observation')
        if requested:
            require(all(abs(a-b) <= 2 for a, b in zip(current_position, ground['position'])),
                    'Committed character position differs from the stable native recovery')
            self.creation_report.update(ground_evidence=ground)
        observation = {'format': 1, 'saved_position': position, 'native_position_evidence': native,
            'sql_location_matches_native_logout': True, 'requested_recovery_verified': requested,
            'complete_character_save_verified': False, 'sql_game_mutations_performed': False}
        self.creation_report['post_logout_location_observation'] = observation
        return observation

    def stock_power_preservation_evidence(self, before, after):
        now_ms = int(time.time() * 1000)
        binding = reopen_connection_binding(self.creation_report, self.owner.args.session_id,
            self.creation_report.get('client_pid'), now_ms)
        if (binding is None or self.creation_report.get('task_gate_required') is True
                or self.baseline_enhancements is None
                or self.creation_report.get('enhancement_preservation', {}).get('verified') is not True):
            return None
        producer = self.creation_report.get('mapserver_producer', {})
        if not native_producer_matches(producer):
            return None
        runtime = (getattr(self, 'kings_row_runtime', None) if binding['map_id'] == 5
                   else getattr(self, 'atlas_map_runtime', None) or self.runtime)
        if runtime is None:
            return None
        hashes = {}
        try:
            for name, expected in STOCK_DAYJOB_DATA_INPUTS.items():
                path = runtime / name
                observations = {}

                def parents(leaf, root):
                    parent = leaf.parent
                    while True:
                        info = parent.lstat()
                        require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid(),
                                'Stock lifecycle definition parent is not owned and real')
                        observations[parent] = server_fx_catalog._unchanged_leaf(info)
                        if parent == root:
                            break
                        require(root in parent.parents, 'Stock lifecycle definition escaped its authenticated root')
                        parent = parent.parent

                parents(path, runtime)
                original = path.lstat()
                observations[path] = server_fx_catalog._unchanged_leaf(original)
                resolved = path
                if stat.S_ISLNK(original.st_mode):
                    # Production mirrors immutable leaves into real runtime
                    # directories. Permit exactly that direct link shape, not
                    # arbitrary link resolution or another source authority.
                    require(self.ctx.report.get('client_worktree', {}).get('imported_inputs_readonly') is True,
                            'Stock lifecycle linked source has no protected input receipt')
                    roots = (self.owner.work.resolve(strict=True), self.owner.args.game_data.resolve(strict=True))
                    saved_roots = getattr(self, 'server_data_identity', {}).get('source_roots')
                    require(saved_roots == [{'path': str(root),
                        'identity': server_data_cache.fingerprint(root, directory=True)} for root in roots],
                        'Stock lifecycle input root identity changed after preparation')
                    resolved = Path(os.readlink(path))
                    require(resolved.is_absolute() and '..' not in resolved.parts,
                            'Stock lifecycle source link is not the prepared absolute leaf')
                    root = next((root for root in roots if root in resolved.parents), None)
                    require(root is not None, 'Stock lifecycle source escaped the authenticated input roots')
                    parents(resolved, root)
                    leaf = resolved.lstat()
                    require(stat.S_ISREG(leaf.st_mode) and not leaf.st_mode & 0o222,
                            'Stock lifecycle source must be a readonly regular leaf')
                    observations[resolved] = server_fx_catalog._unchanged_leaf(leaf)
                else:
                    require(stat.S_ISREG(original.st_mode), 'Stock lifecycle definition is not a regular leaf')
                fd = os.open(resolved, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                try:
                    info = os.fstat(fd)
                    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                        and 0 < info.st_size <= 2 * 1024 * 1024
                        and server_fx_catalog._unchanged_leaf(info) == observations[resolved],
                        'Stock lifecycle definition is unowned, replaced or oversized')
                    with os.fdopen(fd, 'rb', closefd=False) as source:
                        raw = source.read(info.st_size + 1)
                    final = os.fstat(fd)
                    require(server_fx_catalog._unchanged_leaf(info) == server_fx_catalog._unchanged_leaf(final)
                        and len(raw) == info.st_size
                        and all(server_fx_catalog._unchanged_leaf(item.lstat()) == observed
                                for item, observed in observations.items()),
                        'Stock lifecycle definition or input path changed while reading')
                    hashes[name] = hashlib.sha256(raw).hexdigest()
                    require(hashes[name] == expected, 'Stock lifecycle definition differs from accepted native inputs')
                finally:
                    os.close(fd)
        except (OSError, base.DiagnosticError):
            return None
        value = stock_power_preservation(before['rows']['powers'], after['rows']['powers'],
            self.schema['expected_attributes']['attributes'],
            native_sha256=producer['mapserver_sha256'], data_sha256=hashes, native_producer=producer)
        if value is not None:
            value['connection'] = binding
            if 'armport_server_metrics' in producer:
                value['armport_server_metrics'] = producer['armport_server_metrics']
        return value

    def saved_selected_rows_match(self, table, previous, current):
        """Permit exact awards, first training and finite auto-set normalization."""
        if evidence._same(previous, current):
            return True
        stock = getattr(self, 'native_stock_power_preservation', None)
        if table == 'powers' and isinstance(stock, dict) and stock.get('verified') is True:
            return (digest_json(previous) == stock['before_power_rows_sha256']
                    and digest_json(current) == stock['saved_power_rows_sha256'])
        normalization = getattr(self, 'native_power_load_normalization', None)
        if (table == 'powers' and isinstance(normalization, dict) and normalization.get('verified') is True):
            return (digest_json(previous) == normalization['before_power_rows_sha256']
                    and digest_json(current) == normalization['saved_power_rows_sha256'])
        training = getattr(self, 'native_training_save', None)
        if isinstance(training, dict) and training.get('verified') is True:
            if table == 'powers':
                return (digest_json(previous) == training['before_power_rows_sha256']
                        and digest_json(current) == training['saved_power_rows_sha256'])
            if (table == 'ents' and len(previous) == 1 and len(current) == 1
                    and (previous[0].get('level') is None or type(previous[0].get('level')) is int
                         and previous[0]['level'] == training['before_internal_level'])
                    and type(current[0].get('level')) is int
                    and current[0]['level'] == training['saved_internal_level']):
                previous = [{key: value for key, value in previous[0].items() if key != 'level'}]
                current = [{key: value for key, value in current[0].items() if key != 'level'}]
                if evidence._same(previous, current):
                    return True
        if table != 'ents' or len(previous) != 1 or len(current) != 1:
            return False
        fields = ('experiencepoints', 'influencepoints')
        if not evidence._same(
                [{key: value for key, value in previous[0].items() if key not in fields}],
                [{key: value for key, value in current[0].items() if key not in fields}]):
            return False
        values = []
        for row in (previous[0], current[0]):
            if any(key not in row or row[key] is not None
                    and (type(row[key]) is not int or not 0 <= row[key] <= 0x7fffffff)
                    for key in fields):
                return False
            values.append({key: 0 if row[key] is None else row[key] for key in fields})
        self.remember_reward_connection()
        proof = self.creation_report
        if 'reward_connection_history' in proof:
            proof['reward_connection_transfers'] = json.loads(json.dumps(
                getattr(self, 'zoning_report', {}).get('transfers', [])))
        if (previous[0].get('containerid') != self.CHARACTER_ID
                or type(previous[0].get('containerid')) is not int
                or previous[0].get('authid') != proof.get('auth_id')
                or type(previous[0].get('authid')) is not int):
            return False
        now_ms = int(time.time() * 1000)
        delivery = read_logout_delivery(self.owner.args.state / 'character-logout.json',
            self.owner.args.session_id, proof.get('client_pid'), self.CHARACTER_ID,
            proof.get('client_ready_observed_utc_ms'), now_ms)
        if delivery is None:
            return False
        logs = self.current_logs()
        credit = native_reward_credit_evidence(logs, proof, delivery, self.native_logout_record(),
            session=self.owner.args.session_id, client_pid=proof.get('client_pid'), now_utc_ms=now_ms)
        if credit is None or any(values[1][key] != values[0][key] + credit[key + '_delta']
                                 for key in fields):
            return False
        credit['before_reward_values'] = values[0]
        credit['expected_saved_reward_values'] = values[1]
        self.native_reward_credit = credit
        return True

    def saved_metadata(self, snapshot):
        result = {'preserved_existing_identity': True, 'powers_preserved': True, 'costume_preserved': True,
            'selected_rows_preserved': True, 'login_count': snapshot['login_count'],
            'before_login_count': self.baseline_snapshot['login_count'],
            'logins_in_session': self.creation_report.get('logins_in_session', 1),
            **({'hero_made_in_session': True} if self.creation_report.get('hero_made_in_session') is True else {}),
            'evidence_scope': 'existing_committed_character_native_ready_then_requested_logout_and_preserved_committed_rows'}
        credit = getattr(self, 'native_reward_credit', None)
        if credit is not None:
            result.update(selected_rows_preservation_policy='strict_baseline_except_login_count_and_exact_native_point_credits',
                selected_non_reward_rows_preserved=True, native_reward_values_committed_verified=True,
                native_reward_credit_evidence=credit)
        training = getattr(self, 'native_training_save', None)
        if training is not None:
            result.update(selected_rows_preservation_policy='strict_baseline_except_login_count_exact_native_point_credits_and_first_trained_purchase',
                selected_non_reward_rows_preserved=False,
                native_training_values_committed_verified=True,
                native_training_save_evidence=training, saved_internal_level=1,
                saved_displayed_level=2, newly_purchased_power=training['purchased_power'])
        normalization = getattr(self, 'native_power_load_normalization', None)
        if normalization is not None:
            result.update(selected_rows_preservation_policy='strict_baseline_except_login_count_exact_native_point_credits_and_level2_auto_set_load_normalization',
                selected_non_reward_rows_preserved=False,
                native_power_load_normalization_verified=True,
                native_power_load_normalization_evidence=normalization)
        if self.creation_report.get('enhancement_preservation', {}).get('verified') is True:
            result['enhancements_preserved'] = True
        stock = getattr(self, 'native_stock_power_preservation', None)
        if stock is not None:
            result.update(selected_rows_preservation_policy='stable_permanent_power_identity_with_exact_native_rewards_and_stock_temporary_lifecycle',
                native_stock_power_preservation=stock, permanent_powers_preserved=True,
                temporary_power_lifecycle_observed=stock['temporary_lifecycle'],
                dayjob_grant_independently_verified=False)
        return result

    def collect(self, target):
        super().collect(target)
        if self.baseline_snapshot is not None:
            base.private_write(target / 'character-reopen-before-snapshot.json',
                               json.dumps(self.baseline_snapshot, indent=2) + '\n')
        if self.failed_after_snapshot is not None:
            raw = json.dumps(self.failed_after_snapshot, indent=2) + '\n'
            require(len(raw.encode()) <= SNAPSHOT_LIMIT, 'Failed character SQL snapshot exceeded export bound')
            base.private_write(target / 'character-reopen-failed-after-snapshot.json', raw)
        # Export-only optional diagnostics. No extra readiness polling, SQL
        # queries or native inputs are introduced by stationary contact proof.
        try:
            import stationary_contact_evidence as contact_evidence
            contact = contact_evidence.collect(self.current_logs(), self.creation_report,
                session=self.owner.args.session_id, client_pid=self.creation_report.get('client_pid'),
                now_utc_ms=int(time.time() * 1000))
        except Exception as error:
            contact = {'format': 1, 'optional': True, 'status': 'unavailable', 'records': [],
                'native_initiation_observed': False, 'native_response_observed': False,
                'dialogue_visual_verified': False,
                'reason': 'Optional contact collection unavailable: ' + type(error).__name__}
        contact['collection_phase'] = self.ctx.report.get('character_server_logs', {}).get(
            'collection_phase', 'unavailable')
        self.ctx.report['stationary_contact'] = contact


class LocalCharacterTaskReopenServer(LocalCharacterReopenServer):
    """One authored manual task; stock command effect and SQL are separate proof."""

    def __init__(self, owner):
        super().__init__(owner)
        import task_gate_evidence
        self.task_evidence = task_gate_evidence
        self.task_baseline = None
        self.task_accepted = None
        self.task_completed = None
        self.task_sql_next = 0
        self.task_sql_reads = 0
        self.task_saved = None
        self.creation_report['task_gate_required'] = True
        self.ctx.report['task_gate'] = task_gate_evidence._result('pending')

    def prepare_runtime(self):
        super().prepare_runtime()
        # Stock DbServer distributes these category levels to its MapServer.
        # Only entity's deprecated Storyarc:Add supplies the runtime arc handle.
        # Preserve the existing logging policy in every retained entry point.
        config = self.runtime / 'data/server/db/servers.cfg'
        text = config.read_text()
        text = re.sub(r'(?im)^\s*SetLogLevel\s+(?:entity|rewards|admin)\s+[^\r\n]*\r?\n?', '', text)
        base.private_write(config, text.rstrip() + '\nSetLogLevel entity 2\n'
            'SetLogLevel rewards 0\nSetLogLevel admin 0\n')
        self.ctx.report['task_gate']['native_logging'] = {
            'entity': 2, 'rewards': 0, 'admin': 0, 'task_profile_only': True}

    def task_rows(self):
        self.task_sql_reads += 1
        require(self.task_sql_reads <= 40, 'Task SQL observation exceeded its bounded read budget')
        return {table: self.sql_rows(table, fields,
                    ('containerid',) if table == 'ents' else ('containerid', 'subid'),
                    'containerid=' + str(self.CHARACTER_ID))
                for table, fields in self.task_evidence.SELECTED.items()}

    def capture_baseline(self):
        super().capture_baseline()
        self.task_baseline = self.task_rows()
        require(not self.task_baseline['tasks'],
            'Existing tasks were preserved; the one-task diagnostic requires an empty task journal')
        level = self.baseline_snapshot['rows']['ents'][0]['level']
        require(level is None or type(level) is int and 0 <= level <= 9,
            'The authored diagnostic contact requires the preserved level 1-10 Hero')
        self.ctx.report['task_gate'].update(baseline_task_count=0,
            baseline_sql=self.task_baseline, baseline_sql_sha256=digest_json(self.task_baseline),
            sql_game_mutations_performed=False)

    def observe_connected_character(self):
        super().observe_connected_character()
        proof = self.creation_report
        pid = proof.get('client_pid')
        if type(pid) is not int or pid <= 0 or self.task_completed is not None:
            return
        now = time.monotonic()
        if now < self.task_sql_next:
            return
        module = self.task_evidence
        identity = dict(session=self.owner.args.session_id, client_pid=pid,
                        now_utc_ms=int(time.time() * 1000))
        accepted = self.task_accepted
        receipt_path = self.owner.args.state / ('character-task-contact.json' if accepted is None
                                                else 'character-task-completion.json')
        receipt = module.read_delivery(receipt_path, proof, accepted=accepted, **identity)
        if receipt is None:
            return
        logs = self.current_logs()
        # Avoid four extra SQL subprocesses on every ordinary movement poll.
        # Query only after this session's stock native task action is visible.
        native = module.records(logs, proof['client_ready_observed_utc_ms'], identity['now_utc_ms'])
        needed = 'add' if accepted is None else 'success'
        if native is None or not any(row['kind'] == needed for row in native):
            return
        self.task_sql_next = now + POLL_SECONDS
        before = self.sample_progress(force=True)
        if not self.live_progress(before):
            return
        rows = self.task_rows()
        self.ctx.check(); self.health()
        after = self.sample_progress(force=True)
        if not self.live_progress(after):
            return
        progress.compare_records(after, before)
        identity['now_utc_ms'] = int(time.time() * 1000)
        require(module.read_delivery(receipt_path, proof, accepted=accepted, **identity) == receipt,
            'Task helper delivery changed during SQL observation')
        if accepted is None:
            observed = module.observe_acceptance(logs, proof, rows,
                baseline_rows=self.task_baseline, attributes=self.schema['expected_attributes']['attributes'],
                setup_receipt=receipt, **identity)
            if observed.get('task_accepted_verified') is True:
                self.task_accepted = observed
        else:
            observed = module.observe_completion(logs, proof, accepted, receipt, rows, **identity)
            if observed.get('task_completed_verified') is True:
                self.task_completed = observed
        self.ctx.report['task_gate'].update(observed,
            accepted=self.task_accepted, completed=self.task_completed,
            sql_observation_batches=self.task_sql_reads)

    def saved_selected_rows_match(self, table, previous, current):
        if table != 'ents':
            return super().saved_selected_rows_match(table, previous, current)
        completed = self.task_completed
        if not (isinstance(completed, dict) and completed.get('reward_credit_verified') is True
                and completed.get('task_completed_verified') is True):
            # The task profile keeps its authored exact-credit proof contract;
            # it must never fall back to the ordinary reopen reward exception.
            return evidence._same(previous, current)
        if len(previous) != 1 or len(current) != 1:
            return False
        expected = completed['expected_saved_reward_values']
        reward_fields = ('experiencepoints', 'influencepoints')
        # NULL is the stock serialization of zero. Every other selected field,
        # including level/class/origin, powers and costume, retains strict proof.
        if any(field not in current[0] or current[0][field] is not None
                and type(current[0][field]) is not int
                or (current[0].get(field) or 0) != expected[field] for field in reward_fields):
            return False
        return evidence._same(
            [{key: value for key, value in previous[0].items() if key not in reward_fields}],
            [{key: value for key, value in current[0].items() if key not in reward_fields}])

    def validate_saved_rows(self, rows, inventory):
        require(self.task_accepted is not None and self.task_completed is not None,
            'Accept and command-complete the authored task before ordinary Save')
        return super().validate_saved_rows(rows, inventory)

    def character_evidence(self):
        proof = super().character_evidence()
        if proof is None:
            return None
        if self.task_saved is None:
            rows = self.task_rows()
            saved = self.task_evidence.verify_saved(self.current_logs(), proof,
                self.task_accepted, self.task_completed, rows,
                session=self.owner.args.session_id, client_pid=proof['client_pid'],
                now_utc_ms=int(time.time() * 1000), ordinary_save_verified=proof['verified'] is True)
            self.ctx.report['task_gate'].update(saved, accepted=self.task_accepted,
                completed=self.task_completed, sql_observation_batches=self.task_sql_reads)
            require(saved.get('verified') is True,
                'Completed task was not verified in the ordinary committed save: ' + saved.get('reason', 'missing proof'))
            self.task_saved = saved
        proof['task_gate_verified'] = True
        return proof
