"""Finite native station travel with read-only SQL and exact owned evidence.

Legacy Atlas 1/101 retains its stock logger route and original producer contract.
The separately qualified MapServer adds a distinct immediate stream for the
actual Atlas/Kings Row station route; Game and DbServer bytes are unchanged.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import struct
import threading
import time
from types import MappingProxyType
import zipfile

import local_character_server as character
import character_session_budget as session_budget
import character_zoning_scheduler as scheduler
import native_monorail_events as monorail_events
import native_monorail_contract as monorail_contract
import zone_travel
import zone_index

base, require = character.base, character.require
MAPS = {1: {'name': 'Atlas Park', 'port': 7001, 'instance': 1, 'world': 'City_01_01'},
        101: {'name': 'Atlas Park instance 2', 'port': 7002, 'instance': 2, 'world': 'City_01_01'},
        5: {'name': "King's Row", 'port': 7003, 'instance': 1, 'world': 'City_01_02'}}
MAX_EPOCHS = 4
PREPARE_SECONDS = 600
WARM_PREPARE_SECONDS = 90
# Cold Kings preparation and native startup are distinct bounded phases. The
# .31 Thor run completed both but its single 600-second clock expired first.
# These are lifecycle allowances, not a measured loading-speed improvement.
KINGS_PYTHON_PREPARE_SECONDS = 420
KINGS_NATIVE_READY_SECONDS = 360
KINGS_TOTAL_PREPARE_SECONDS = 720
TRANSFER_SECONDS = 180
REQUEST_AGE_MS = 120000
NUMBER = character.character_events.NUMBER
# Optional background start of the next zone (King's Row) beside Atlas Park.
PRESTART_ENV = 'COH_PRESTART_NEXT_ZONE'
PRESTART_MAP_ID = 5
PRESTART_DELAY_SECONDS = 20
PRESTART_OBSERVE_SECONDS = 5
PRESTART_JOIN_SECONDS = 120
PRESTART_THREAD_NICE = 10
# King's Row preparation peaked at 1772 MiB RSS on Thor (.44); keep headroom.
PRESTART_MIN_AVAILABLE_MIB = 3072
# Idle priority for a resident MapServer the player is not on (launch option).
IDLE_ENV = 'COH_IDLE_RESIDENT_MAPS'
# 0.13.73: bursts of thread-wait samples in the world (start_wait_sampler).
WAIT_SAMPLER_PERIOD_SECONDS = 30
WAIT_SAMPLER_LIMIT = 60
PRIORITY_SAMPLES = 12
PRIORITY_INTERVAL_SECONDS = 120
# 0.13.69: the same read-only sample while a zone server loads before the character is in the
# world (Thor 0.13.67: the MapServer's main thread had used about 92 s of CPU in a 232 s start).
LOADING_PRIORITY_SAMPLES = 8
LOADING_PRIORITY_INTERVAL_SECONDS = 45
MEMORY_TRACE_SAMPLES = 360
MEMORY_TRACE_INTERVAL_SECONDS = 10
# 0.13.91: while the guest lays out a zone's files (it does nothing else then), every 2 s, as output
# lines only. Both times Android ended the app, and both of its memory warnings on 0.13.90, fell
# into such a stretch, where no figure was taken at all.
MEMORY_TRACE_BUSY_INTERVAL_SECONDS = 2
MEMORY_TRACE_ARRIVAL_SECONDS = 45   # 14.0.15: the busy cadence after every arrival
# 14.0.17 (Thor 14.0.16): a sample at once on a warning, a zone request, a zone ready, an arrival and
# a stop, then about one a second for a short window. The two-second cadence above is only a minimum
# between samples; the sampler was called every ten seconds, and the last full figures were 6.4 s old
# when Android closed the app 5 s after an arrival.
MEMORY_WINDOW_SECONDS = 20
MEMORY_WINDOW_INTERVAL_SECONDS = 1.0
MEMORY_WINDOW_SLOW_MS = 200          # a sample slower than this doubles the window's interval
MEMORY_WINDOW_LINE_KEYS = ('utc_ms', 'MemAvailable', 'MemFree', 'SwapFree', 'Cached', 'zone_servers', 'zone_processes',
                           'memory_pressure', 'largest', 'largest_detail', 'reclaim')
CLIENT_MARKER_PREFIXES = ('ArmPort zone:', 'ARMPORT_MAP_LOAD', 'ARMPORT_GROUP_LOAD', 'ArmPort dialog:', 'xfer.')
CLIENT_MARKER_READ_BYTES = 32768
CLIENT_MARKER_LINES = 12
# The game's own travel: a third zone asks the DbServer where the hero is (one
# -getstatus process); keep the rest of the 160-query budget for the save proof.
STOCK_PROBE_QUERY_LIMIT = 140
# The game's own travel (ARM64 client): no zone server runs before Enter Game.
# The zone the character is in, or a new character's starting zone, is started
# when the DbServer asks for it (dynamic_initial_requested); no other zone is
# admitted before the character first enters the world (owner, 2026-11-07:
# "Under no circumstances should characters be transported to Atlas Park
# unless they exist in that zone already").
DYNAMIC_INITIAL_POLICY = 'character_zone_started_by_dbserver_request_at_enter_game_v2'
# 0.13.68: the saved character's own zone may start while the client starts (one zone
# server, never two; never another zone). Thor 0.13.66: the zone took 113 s to prepare
# and 227 s to start, all of it after Enter Game.
EARLY_ZONE_ENV = 'COH_EARLY_ZONE'
EARLY_ZONE_POLICY = 'saved_zone_started_beside_the_client_single_zone_server_v1'
EARLY_ZONE_MIN_AVAILABLE_MIB = PRESTART_MIN_AVAILABLE_MIB
# 0.13.69: one zone server that has loaded everything zones share and waits for its
# zone (patches/mapserver-zone-travel, ARMPORT_SPARE_FILE). Owner, 2026-11-05: the current
# zone and one spare. Thor 0.13.66: 174 s of a zone's 227 s start is shared.
SPARE_ZONE_ENV = 'COH_SPARE_ZONE'
SPARE_ZONE_POLICY = 'one_preloaded_zone_server_beside_the_current_zone_v1'
SPARE_FILE_ENVIRONMENT = 'ARMPORT_SPARE_FILE'
SPARE_WAITING = b'ARMPORT_SPARE_V1 status=waiting'
SPARE_MIN_AVAILABLE_MIB = PRESTART_MIN_AVAILABLE_MIB
SPARE_SETTLE_SECONDS = 30          # in the zone this long before a spare starts or a resident zone gives way
SPARE_TICK_SECONDS = 5
SPARE_ROOM_PROBE_SECONDS = 120     # the DbServer is asked where the hero is at most this often
# 14.0.11 (review of 14.0.10): a stop request is followed to the exit, and a memory warning is answered.
KINGS_SHARED_ENV = 'COH_KINGS_ROW_SHARED_TREE'   # 14.0.12: '0' keeps King's Row on its own tree
KINGS_SHARED_FILE = 'kings-row-shared-tree.json'
KINGS_SHARED_POLICY = 'kings_row_graph_verified_in_the_shared_zone_tree_else_its_own_tree_v1'
ATLAS_SHARED_ENV = 'COH_ATLAS_SHARED_TREE'          # 14.0.15: '0' keeps Atlas Park on its own tree
ATLAS_SHARED_FILE = 'atlas-shared-tree.json'
SHARED_ROUTES = {
    5: {'own': 'kings_row', 'state': 'kings_shared', 'report': 'kings_row_tree', 'beacons_event': 'kings_row_beacons',
        'file': KINGS_SHARED_FILE, 'env': KINGS_SHARED_ENV, 'policy': KINGS_SHARED_POLICY},
    1: {'own': 'atlas', 'state': 'atlas_shared', 'report': 'atlas_tree', 'beacons_event': 'atlas_beacons',
        'file': ATLAS_SHARED_FILE, 'env': ATLAS_SHARED_ENV,
        'policy': 'atlas_graph_verified_in_the_shared_zone_tree_else_its_own_tree_v1'}}
STOP_WAIT_SECONDS = 25             # 14.0.12: a trip waits this long for the zone it displaces to exit
STOP_WAIT_KILL_SECONDS = 8         # ... and kills a process that ignored the request for this long
STOP_WAIT_POLL_SECONDS = 0.1
STOP_RETRY_SECONDS = 10            # a zone server asked to stop and still there is asked again after this long
STOP_RETRIES = 3                   # ... this many times; the last one kills
PRESSURE_LOW_LEVEL = 10            # Android's TRIM_MEMORY_RUNNING_LOW
PRESSURE_CRITICAL_LEVEL = 15       # Android's TRIM_MEMORY_RUNNING_CRITICAL (and the stronger levels above it)
PRESSURE_CRITICAL_MIB = 1024       # available memory under this is treated as a critical warning
PRESSURE_QUIET_SECONDS = 60        # no preloading for this long after a warning
# 14.0.14: a warning from Android is acted on only with less than this available. Android closed the
# app on 2026-12-14 and 2026-12-15 with 4.9-5.7 GB "available" here, so the bound is well above that;
# the warning that was ignored-worthy on 2026-12-17 came with 7,983 MiB.
PRESSURE_CRITICAL_ROOMY_MIB = 7168
# 14.0.17 (Thor 14.0.16, 2026-12-19): a critical warning stays attached to the hero for this long and is
# answered at the next safe moment inside a supergroup base (tick_pressure_handoff).
PRESSURE_HANDOFF_SECONDS = 180
PRESSURE_HANDOFF_ENV = 'COH_PRESSURE_HANDOFF'        # "0" turns the handoff off
PRESSURE_HANDOFF_PROBE_SECONDS = 5                   # between two questions to the DbServer for one arrival
PRESSURE_HANDOFF_PROBES = 4                          # questions per arrival, at most
PRESSURE_HANDOFF_POLICY = 'previous_zone_retired_once_the_hero_is_verified_inside_a_base_under_critical_pressure_v1'
PRESSURE_LOW_ROOMY_MIB = 7168
# Navigation graphs ahead of a trip, while a warm spare waits and no zone is starting.
# 0.13.79: Thor 0.13.78 (20261121-053448), first trip to Port Oakes: the hand-over waited 2.27 s
# for that zone's graph receipt check; 0.13.79 did the check ahead for zones with a receipt.
# 0.13.80: Thor 0.13.79 (20261121-202117): the first visit to Cap au Diable waited 37.4 s for
# its graph to be installed before the spare could take the trip (67.7 s to connect against
# 30.7 s and 25.6 s for known zones). Now every zone that has a graph is done ahead, in
# local_character_server.zone_graph_order: receipt checks first (one pass shares the directory
# rows), then full installs, each stopped at once by a zone request or a save request
# (GraphsAheadContext) and followed by a pause of twice its own length.
# 14.0.20: not every zone any more. Thor 14.0.18 (20261222-230011): 42 zones, 40 of them in full,
# 231 s of processor time and 493 s of work for three zones visited (a new app version has a
# new server data folder, so no stored result carried over). Now the zones a hero is likely to
# travel to (zone_travel.likely_zones: the last zones this install's heroes entered, then the
# zones one step from where the hero is), worked out again when the hero is in another zone.
SPARE_GRAPHS_AHEAD_ROWS_SECONDS = 60      # how long one pass's directory rows are reused
SPARE_GRAPHS_AHEAD_YIELD_SECONDS = 0.25   # how often the work asks whether it must stop
SPARE_GRAPHS_AHEAD_RETRY_SECONDS = 20     # after it was stopped
SPARE_GRAPHS_AHEAD_REPORT = 80


class GraphsAheadStopped(base.Cancelled):
    """The check ahead gave way to a zone request or a save request; never an error."""


class GraphsAheadContext:
    """The session's context, with a check() that also stops the work ahead when it must yield."""

    def __init__(self, context, must_yield):
        self._context, self._must_yield, self._next = context, must_yield, 0.0

    def check(self):
        self._context.check()
        now = time.monotonic()
        if now >= self._next:
            self._next = now + SPARE_GRAPHS_AHEAD_YIELD_SECONDS
            if self._must_yield():
                raise GraphsAheadStopped('Navigation graphs ahead: stopped for a request')

    def __getattr__(self, name):
        return getattr(self._context, name)
SPARE_START_LIMIT = 48        # per session (12 until 0.13.84: three trips an hour for four hours)
# The game options the DbServer adds to every zone it asks for (launchercomm.c builds them from
# its configuration, the same for a whole session; Thor 0.13.66: -maxLevel 50 -aggrocap 17
# -targetcapmode 1). A spare starts with the last ones seen and serves only an equal request.
SPARE_OPTIONS_FILE = 'zone-request-options.json'
SPARE_OPTION_TOKEN = re.compile(r'-?[A-Za-z0-9_.]{1,32}')
# Display names for the static zones the shared zone tree serves (zone_index).
ZONE_DISPLAY_NAMES = {
    1: 'Atlas Park', 3: 'Cimerora', 4: 'Midnighter Club', 5: "King's Row", 6: 'Steel Canyon',
    7: 'Skyway City', 8: 'Talos Island', 9: 'Independence Port', 10: "Founders' Falls",
    11: 'Brickstown', 12: 'Perez Park', 13: 'Boomtown', 14: 'Dark Astoria (old)', 15: "Crey's Folly",
    16: 'Ouroboros', 17: 'Ouroboros', 18: 'Abandoned Sewer Network', 19: 'Faultline (old)',
    20: 'Terra Volta', 21: 'Eden', 22: 'The Hive', 23: 'Sewer Network', 24: 'Outbreak',
    29: 'Galaxy City', 36: 'Nova Praetoria', 37: 'Imperial City', 38: 'Neutropolis',
    39: 'Underground Nova', 40: 'Precinct Five', 41: 'Destroyed Galaxy City', 42: 'Underground Imperial',
    43: 'Dark Astoria', 49: 'First Ward', 51: 'Underground Neutropolis', 52: 'Night Ward',
    60: 'Rikti Crash Site', 61: 'Peregrine Island', 62: 'The Hollows', 65: 'Cascade Archipelago',
    66: 'The Chantry', 67: 'The Storm Palace', 68: 'Paragon Dance Party', 69: 'Striga Isle',
    70: 'Breakout', 71: 'Mercy Island', 72: 'Port Oakes', 73: 'Cap au Diable', 74: 'Sharkhead Isle',
    75: 'Nerva Archipelago', 76: 'St. Martial', 77: 'Grandville', 82: 'Croatoa', 83: 'Pocket D',
    84: 'Faultline', 85: 'Rikti War Zone', 86: 'The Abyss', 87: 'Monster Island', 626: 'Echo: Galaxy City'}
# ARM64 client (patch 0121): the frame cap while the player waits for a
# destination to be prepared. Input is held during that wait, and the 0.13.50
# Thor test drew Atlas at 30-60 FPS through a 9-minute King's Row preparation.
STATION_FPS_CAP = 10
STATION_FPS_CAP_PHASES = ('baseline', 'map_ready')
# 14.0.18: one writer keeps the lowest cap any reason asks for (scheduler.FrameCap).
# COH_FRAME_CAP is the player's own choice (40: three refreshes of the Thor's 120 Hz screen).
# While the app is not on screen the game is held at 10, the rate it keeps in its own menus (and
# the station wait's since 0.13.51): nothing lowered its rate there, because its window is always
# in front for the game.
#
# A hold while the game waits for a zone is built and OFF on the device. It was meant for the 26 s
# Atlas Park took on 2026-12-20 "beside a client drawing 60 frames": that wait was at the
# character list, where the client's own lines show 10 FPS (its menu cap); the two waits in the
# world that day were 2.2 s and 0.5 s. No wait in the world has been measured against it, and a
# lower rate there is seen by the player. CI names a cap (COH_TRIP_FPS_CAP=8, with 9 as the
# player's cap, both below the 10 its software client runs at), so that the whole exchange with
# the real client (written, applied, taken away, restored, written again) runs in every CI trip.
TRIP_FPS_CAP_SECONDS = 120          # a wait that never ends does not hold the cap for ever
BACKGROUND_FPS_CAP = 10
TRIP_FPS_CAP_ENV = 'COH_TRIP_FPS_CAP'


def trip_fps_cap():
    """The cap while the game waits for a zone: the whole number 5 to 59 that is named, else None (no hold)."""
    text = os.environ.get(TRIP_FPS_CAP_ENV, '')
    if text.isdecimal() and len(text) <= 2 and scheduler.FRAME_CAP_MIN <= int(text) < scheduler.FRAME_CAP_MAX:
        return int(text)
    return None
FRAME_CAP_ENV = 'COH_FRAME_CAP'
PROGRAM_CPU_INTERVAL_SECONDS = 30
PROGRAM_CPU_SAMPLES = 240
# 14.0.18: the definitions a zone server compiled are kept this long after its zone is ready (the
# copy takes about a second; the player is arriving in the zone just then).
KEEP_COMPILED_BINS_AFTER_SECONDS = 20
KEEP_COMPILED_BINS_TREES = 8


def program_cpu_sample(instance, now):
    """Every 30 s: CPU ticks so far of every program the app can see, into the report (read-only).

    A function of the instance, not a method: the memory trace is also run on plain test objects.
    """
    report = (getattr(instance, 'zoning_report', None) or {}).get('program_cpu')
    if not isinstance(report, dict) or now < getattr(instance, 'program_cpu_next', 0.0):
        return None
    instance.program_cpu_next = now + PROGRAM_CPU_INTERVAL_SECONDS
    try:
        programs = scheduler.program_cpu()
    except (OSError, ValueError):
        programs = None
    if programs is None:
        return None
    sample = {'utc_ms': int(time.time() * 1000), 'programs': programs}
    if len(report['samples']) < PROGRAM_CPU_SAMPLES:
        report['samples'].append(sample)
    else:
        # Two hours are listed; after that the newest is kept, so the whole session's use is
        # still the difference between the first sample and this one.
        report['truncated'] = True
        report['latest'] = sample
    return sample
# Read-only tick timing of the occupied MapServer (shipping binaries report no
# tick durations). NPCs and cars are simulated and sent only every 15th tick
# (2 per second) and drawn 0.6 s in the past; a long tick there, or any tick
# over 2/30 s (lost game time), makes them stop and jump. 0.13.50 King's Row.
TICK_PROBE_INTERVAL_SECONDS = 30
TICK_PROBE_SECONDS = 4.0
TICK_PROBE_PERIOD_SECONDS = 0.02
TICK_PROBE_LIMIT = 120
TICK_PROBE_JOIN_SECONDS = 8


def tick_gap_probe(path, *, seconds=TICK_PROBE_SECONDS, period=TICK_PROBE_PERIOD_SECONDS,
                   clock=time.monotonic, sleep=time.sleep, read=None):
    """Sample one MapServer progress record at ~50 Hz and summarise completed-tick gaps.

    A gap is the time between two observed changes of tick_completed. With
    33 ms ticks and 20 ms sampling, normal gaps are 20-40 ms; a gap over
    67 ms is a tick that overran 2/30 s. Bounded, read-only, never a proof.
    """
    read = read or character.progress.read_record
    previous = last_tick = last_change = None
    gaps, reads, errors = [], 0, 0
    started = clock()
    end = started + seconds
    while clock() < end:
        try:
            previous = read(path, previous)
            reads += 1
        except (character.progress.PublicationPending, OSError):
            errors += 1
            sleep(period)
            continue
        now, tick = clock(), previous.get('tick_completed')
        if type(tick) is int:
            if last_tick is None or tick < last_tick:
                last_tick, last_change = tick, now
            elif tick != last_tick:
                gaps.append(((now - last_change) * 1000, tick - last_tick))
                last_tick, last_change = tick, now
        sleep(period)
    durations = sorted(gap for gap, _count in gaps)
    def over(limit):
        return sum(1 for gap in durations if gap > limit)
    return {'reads': reads, 'read_errors': errors, 'window_seconds': round(clock() - started, 3),
            'ticks': sum(count for _gap, count in gaps), 'gaps': len(durations),
            'max_gap_ms': round(durations[-1], 1) if durations else None,
            'p90_gap_ms': round(durations[int(len(durations) * .9)], 1) if durations else None,
            'gaps_over_67ms': over(1000 * 2 / 30), 'gaps_over_150ms': over(150), 'gaps_over_300ms': over(300)}


def available_memory_mib(path=Path('/proc/meminfo')):
    """MemAvailable in MiB, or None when the kernel does not report it."""
    try:
        for line in path.read_text().splitlines()[:64]:
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None
PREPARATION_FIELDS = (
    'requested_utc_ms', 'preparation_started_utc_ms', 'preparation_ready_utc_ms',
    'preparation_elapsed_ms', 'preparation_kind', 'preparation_budget_seconds',
    'python_preparation_budget_seconds', 'native_ready_budget_seconds',
    'preparation_budget_policy', 'preparation_phase', 'preparation_deadline_utc_ms',
    'preparation_absolute_cap_basis', 'preparation_request_age_ms',
    'python_preparation_started_utc_ms', 'python_preparation_finished_utc_ms',
    'python_preparation_elapsed_ms', 'runtime_preparation_elapsed_ms', 'python_preparation_completed',
    'python_preparation_deadline_utc_ms', 'native_ready_started_utc_ms',
    'native_ready_finished_utc_ms', 'native_ready_elapsed_ms', 'native_ready_deadline_utc_ms',
    'departure_deadline_utc_ms', 'session_deadline_utc_ms', 'session_budget_extended', 'manual_session')


def travel_window(deadline, now, now_ms, preparation_seconds, *, manual=False):
    """Reserve arrival, neutral wait and ordinary save within the existing cap."""
    if manual:
        return {'preparation_budget_seconds': preparation_seconds,
            'transfer_budget_seconds': TRANSFER_SECONDS,
            'departure_deadline_utc_ms': 0, 'session_deadline_utc_ms': 0,
            'session_budget_extended': False, 'manual_session': True}
    require(type(deadline) in (int, float) and math.isfinite(deadline),
            'Zoning requires the existing connected session budget')
    movement_end = deadline - (session_budget.NEUTRAL_RESERVE_MS
                              + session_budget.SAVE_PROOF_RESERVE_MS) / 1000
    departure = movement_end - TRANSFER_SECONDS
    require(now + preparation_seconds < departure,
            'Not enough session time for preparation, arrival and ordinary save; save and reopen')
    return {'preparation_budget_seconds': preparation_seconds,
        'transfer_budget_seconds': TRANSFER_SECONDS,
        'departure_deadline_utc_ms': now_ms + int((departure - now) * 1000),
        'session_deadline_utc_ms': now_ms + int((deadline - now) * 1000),
        'session_budget_extended': False}


def preparation_budgets(map_id, resident):
    require(supported(map_id) and type(resident) is bool, 'Invalid zoning preparation identity')
    python_seconds = KINGS_PYTHON_PREPARE_SECONDS if map_id == 5 and not resident else 0
    native_seconds = (WARM_PREPARE_SECONDS if resident else
                      KINGS_NATIVE_READY_SECONDS if map_id == 5 else PREPARE_SECONDS)
    return {'python_preparation_budget_seconds': python_seconds,
            'native_ready_budget_seconds': native_seconds,
            'preparation_budget_seconds': (KINGS_TOTAL_PREPARE_SECONDS if python_seconds
                                           else native_seconds),
            'preparation_budget_policy': 'bounded_python_then_native_ready_v1'}


def prestarted_loading_budgets(map_id):
    """A prestarted destination already finished Python preparation; only native readiness remains."""
    budgets = preparation_budgets(map_id, False)
    native = budgets['native_ready_budget_seconds']
    return dict(budgets, python_preparation_budget_seconds=0, preparation_budget_seconds=native,
                preparation_budget_policy='prestarted_native_ready_v1')


def scan_new_console(owned):
    """Scan each appended byte once, retaining overlap for split crash markers."""
    output = owned['process'].output
    offset, size = owned.get('crash_scan_offset', 0), len(output)
    require(size >= offset, 'Owned zoning console was truncated')
    # Pattern has one bounded fixed prefix and an uppercase suffix. Its exact
    # failure prefix alone is decisive, including when split across writes.
    chunk = bytes(output[max(0, offset - 64):size])
    require(re.search(rb'Program crash detected|Exception caught: EXCEPTION_[A-Z_]+', chunk) is None,
            'Owned zoning MapServer crashed')
    owned['crash_scan_offset'] = size
    owned['console_bytes_scanned'] = owned.get('console_bytes_scanned', 0) + len(chunk)


def supported(map_id):
    return type(map_id) is int and map_id in MAPS


def zone_name(map_id):
    if map_id in MAPS:
        return MAPS[map_id]['name']
    return ZONE_DISPLAY_NAMES.get(map_id, 'Zone %s' % map_id)


def register_zone(map_id):
    """A static zone served from the shared zone tree, known for this session.

    Atlas (1, 101) and King's Row (5) keep their fixed entries; every other
    static map in zone_index gets instance 1 and a port at its first launch.
    """
    if map_id in MAPS:
        return MAPS[map_id]
    require(type(map_id) is int and map_id in zone_index.ZONES, 'Unknown static zone')
    key, world, _ = zone_index.ZONES[map_id]
    MAPS[map_id] = {'name': ZONE_DISPLAY_NAMES.get(map_id, key), 'port': None, 'instance': 1, 'world': world,
                    'shared_zone_tree': True}
    return MAPS[map_id]


def zone_world(map_id):
    """The world a static map shows (Atlas Park's two instances share City_01_01)."""
    if type(map_id) is not int:
        return None
    if map_id in MAPS:
        return MAPS[map_id]['world'].casefold()
    if map_id in zone_index.ZONES:
        return zone_index.ZONES[map_id][1].casefold()
    return None


def same_zone(first, second):
    """One zone: the same map, or another instance of its world (Atlas Park 1 and 101)."""
    world = zone_world(first)
    return (type(first) is int and type(second) is int
            and (first == second or world is not None and world == zone_world(second)))


def free_zone_port(used):
    for port in range(zone_travel.FIRST_FREE_PORT, zone_travel.LAST_PORT + 1):
        if port not in used:
            return port
    raise base.DiagnosticError('No free zone server port')


def connected(sample, map_id):
    return (supported(map_id) and type(sample) is dict
        and sample.get('loaded') is True and sample.get('connected') is True
        and sample.get('in_map_transfer') is False and type(sample.get('map_id')) is int
        and sample['map_id'] == map_id and type(sample.get('static_map_id')) is int
        # In a mission the static map is the zone the hero entered from.
        and (sample['static_map_id'] == map_id or mission_map(map_id)) and sample.get('address') == '127.0.0.1')


def parse_map_status(text, map_id, *, allow_missing=False):
    require(supported(map_id), 'Unsupported zoning destination')
    require(not character.evidence.diagnostic_failures(text), 'Zoning map status failed')
    missing = [line for line in text.splitlines() if line.strip() == 'invalid container request']
    rows = [m.groups() for line in text.splitlines()
            if (m := re.fullmatch(r'\s*(\d+)\s+(\S+)\s+((?:NotReady|S:).*)', line))]
    if missing:
        require(allow_missing and len(missing) == 1 and not rows, 'Ambiguous zoning map status')
        return {'map_id': map_id, 'ready': False, 'missing': True}
    require(len(rows) == 1 and int(rows[0][0]) == map_id,
            'Zoning status lacks exact destination container')
    _, name, fields = rows[0]
    # A base has no map file: its container carries the DbServer's own name for it.
    expected = (MAPS[map_id]['map_name'] if base_map(map_id) else MAPS[map_id]['world'] + '.txt').casefold()
    require(name.replace('\\', '/').split('/')[-1].casefold() == expected,
            'Zoning destination uses unreviewed world assets')
    not_ready = re.findall(r'\bNotReady\s+(\S+)', fields)
    require(not not_ready or not_ready == ['1'], 'Unknown zoning map not-ready flag')
    if fields.startswith('NotReady'):
        require(re.fullmatch(r'NotReady 1 \(Not started\) Info(?: .*)?', fields) is not None,
                'Unexpected zoning map not-ready response')
        return {'map_id': map_id, 'ready': False, 'not_started': True}
    match = re.match(r'S:\s*(\d+)\s*/\s*(\d+)\s+Ip:\s*([0-9.]+):(\d+)\s+Mem:', fields)
    require(match is not None, 'Malformed zoning map endpoint')
    network, stats, address, port = match.groups()
    require(address == '127.0.0.1' and int(port) == MAPS[map_id]['port'],
            'Zoning destination is not the owned loopback endpoint')
    return {'map_id': map_id, 'ready': not not_ready, 'address': address, 'port': int(port),
            'network_age_seconds': int(network), 'stats_age_seconds': int(stats)}


def ready(sample, map_id):
    return (supported(map_id) and isinstance(sample, dict) and sample.get('ready') is True
        and type(sample.get('map_id')) is int and sample['map_id'] == map_id
        and sample.get('address') == '127.0.0.1' and type(sample.get('port')) is int
        and sample['port'] == MAPS[map_id]['port']
        and all(type(sample.get(k)) is int and 0 <= sample[k] <= 20
                for k in ('network_age_seconds', 'stats_age_seconds')))


def read_request(path):
    """Read one atomic bounded private receipt, including replacement races."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_uid == os.geteuid()
                and before.st_nlink == 1 and 0 < before.st_size <= 2048,
                'Invalid zoning request file')
        with os.fdopen(fd, 'rb', closefd=False) as stream:
            raw = stream.read(2049)
        after = os.fstat(fd)
        require(len(raw) == before.st_size and
                (before.st_ino, before.st_size, before.st_mtime_ns, before.st_nlink) ==
                (after.st_ino, after.st_size, after.st_mtime_ns, after.st_nlink),
                'Zoning request changed while reading')
    finally:
        os.close(fd)
    value = json.loads(raw)
    require(type(value) is dict, 'Malformed zoning request')
    return value


def validate_request(value, *, session, client_pid, epoch, origin, action, now_ms):
    clock = 'requested_utc_ms' if action == 'prepare' else 'sent_utc_ms'
    fields = {'format', 'session_id', 'client_pid', 'character_id', 'epoch', 'action',
              'from_map_id', 'to_map_id', clock}
    require(type(value) is dict and set(value) == fields and value.get('format') == 1
        and type(value['format']) is int and value['session_id'] == session
        and type(value['client_pid']) is int and value['client_pid'] == client_pid and client_pid > 0
        and type(value['character_id']) is int and value['character_id'] == character.HERO_ID
        and type(value['epoch']) is int and value['epoch'] == epoch and 1 <= epoch <= MAX_EPOCHS
        and value['action'] == action and supported(value['from_map_id'])
        and value['from_map_id'] == origin and supported(value['to_map_id'])
        and value['to_map_id'] != origin and type(value[clock]) is int
        and 0 <= now_ms - value[clock] <= REQUEST_AGE_MS,
        'Zoning request is stale, foreign, duplicated or outside the supported route')
    return value


def entity_records(logs, map_id, *, minimum_ms=0, now_ms=None):
    """Only the stock embedded logger's exact map-instance route is authoritative.

    Shared unprefixed mapserver/entity.log lines cannot identify a destination.
    The fixed maps.db order and native StaticMapInfo assign instances 1 and 2.
    """
    require(supported(map_id), 'Unreviewed zoning log route')
    route = MAPS[map_id]['world'] + '_' + str(MAPS[map_id]['instance'])
    pattern = re.compile(r'^(?P<time>\d{6} \d{2}:\d{2}:\d{2}) '
        + re.escape(route) + r':127\.0\.0\.1:127\.0\.0\.1 +(?P<message>[^\r\n]+)$', re.I)
    seen = set()
    for name, text in logs:
        path = Path(name)
        if path.parent != Path('logs/dbserver') or not re.fullmatch(r'entity_[0-9][0-9_-]*\.log', path.name):
            continue
        for ordinal, line in enumerate(text[:text.rfind('\n') + 1].splitlines()):
            match = pattern.fullmatch(line)
            if match is None:
                continue
            utc_ms = int(time.mktime(time.strptime(match['time'], '%y%m%d %H:%M:%S')) * 1000)
            if utc_ms < minimum_ms or now_ms is not None and utc_ms > now_ms + 999:
                continue
            digest = hashlib.sha256(line.encode()).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            yield match['message'], {'path': name, 'line_sha256': digest, 'line_ordinal': ordinal,
                'log_timestamp': match['time'], 'utc_ms': utc_ms, 'map_id': map_id,
                'map_instance': route, 'log_route': 'embedded_dbserver_logserver',
                'native_log_contains_session_or_client_pid': False,
                'native_log_contains_character_db_id': False,
                'connection_binding': 'owned_map_progress_exact_dbserver_character_status_and_current_epoch'}


def stock_ready(logs, map_id, minimum_ms, now_ms):
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ Connection:ResumeCharacter from '
                         r'127\.0\.0\.1:([1-9][0-9]{0,4}) AuthName "COHLOCAL"(?: [^\r\n]*)?$')
    result = []
    for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms):
        match = pattern.fullmatch(message)
        if match is not None and int(match[1]) <= 65535:
            result.append(dict(record, account=character.ACCOUNT, name=character.CHARACTER,
                port=int(match[1]), loaded_world_assets=True,
                source='current_target_stock_CLIENT_READY_resumeCharacter_success'))
    return max(result, key=lambda r: (r['utc_ms'], r['line_ordinal'])) if result else None


# 0.13.82: the zone server's own console line for the same event (patches/mapserver-single-player).
# The entity log line reaches its file 60-90 s after the character resumed (the map server
# batches log messages for 30 s, the log server holds them 60 s to sort them): Thor 0.13.81
# learned that the player was in the world 73 and 74 s late, and of one arrival 45 s late.
CONSOLE_READY = re.compile(rb'^ARMPORT_CLIENT_READY_V1 utc_ms=([1-9][0-9]{12}) map_id=([1-9][0-9]{0,4}) '
                           rb'port=([1-9][0-9]{0,4}) name="([^"\r\n]{1,63})" auth="([^"\r\n]{1,31})"\r?$', re.M)
CONSOLE_READY_ROUTE = 'owned_zone_server_console'
# 0.13.92 (patches/mapserver-single-player/0003): the zone server's line for a player who logged
# in still flagged "entering a mission" (the mission map is gone) and was returned to where they
# stood at the mission door. Evidence only; the launch history reports it per zone server.
MISSION_GONE = re.compile(rb'^ARMPORT_MISSION_GONE_V1 map_id=([1-9][0-9]{0,4}) name="[^"\r\n]{1,63}" '
                          rb'pos=(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9])\r?$', re.M)
MISSION_GONE_ROWS = 4
# 0.13.93 (patches/mapserver-single-player/0004): the zone server's line for each of its first 64
# answers to a client's waypoint request (the mission marker, the contact marker). "same_cluster=0
# path=1" is an answer that is a door on the way, not the place asked for: on the Thor's 0.13.91
# that was the lobby door beside the hero instead of his mission door. Evidence only.
WAYPOINT = re.compile(rb'^ARMPORT_WAYPOINT_V1 map_id=([1-9][0-9]{0,4})'
                      rb' from=(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9])'
                      rb' to=(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9])'
                      rb' same_cluster=([01]) path=([01])'
                      rb' answer=(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9]),(-?[0-9]{1,7}\.[0-9])\r?$', re.M)
WAYPOINT_ROWS = 8


def waypoint_answers(output):
    """Count a zone server's waypoint answers and keep the last few, and the last few sent to a door."""
    found = [match.groups() for match in WAYPOINT.finditer(output)]

    def row(groups):
        return {'map_id': int(groups[0]), 'from': [float(v) for v in groups[1:4]],
                'to': [float(v) for v in groups[4:7]], 'same_cluster': groups[7] == b'1',
                'path': groups[8] == b'1', 'answer': [float(v) for v in groups[9:12]]}
    doors = [groups for groups in found if groups[7] == b'0' and groups[8] == b'1']
    return {'count': len(found), 'is_success_proof': False, 'lines_per_map_process': 64,
            'to_a_door_on_the_way': len(doors),
            'no_path': sum(1 for groups in found if groups[7] == b'0' and groups[8] == b'0'),
            'last': [row(groups) for groups in found[-WAYPOINT_ROWS:]],
            'last_to_a_door': [row(groups) for groups in doors[-WAYPOINT_ROWS:]]}


# 14.0.20 (patches/mapserver-single-player/0005): a zone server's line for every teammate it makes,
# its one self-test line (CI), and its line for an auction request it refused because it stored
# nothing (the request that ended Atlas Park's server on the Thor, 2026-12-23). Evidence only.
TEAMMATE_MADE = re.compile(rb'^ARMPORT_TEAMMATE_V1 made db_id=([1-9][0-9]{0,9}) role=(Tank|Melee|Ranged|Support)'
                           rb' level=([1-9][0-9]?) def=(Generic(?:Heroes|Villains)_[A-Za-z0-9_-]{1,64})'
                           rb' made=([0-9]{1,6}) removed=([0-9]{1,6})\r?$', re.M)
TEAMMATE_SELFTEST = re.compile(rb'^ARMPORT_TEAMMATE_V1 selftest db_id=([1-9][0-9]{0,9}) roster=([0-9]{1,2})'
                               rb' level=([1-9][0-9]?) villain=([01])\r?$', re.M)
AUCTION_REFUSED = re.compile(rb'^ARMPORT_AUCTION_REQUEST_V1 refused inf=(-?[0-9]{1,10}) items=(-?[0-9]{1,10})'
                             rb' price=(-?[0-9]{1,10}) other=(-?[0-9]{1,10}) from_server=([01])\r?$', re.M)
# 14.0.21: the store's accolades (server patch 0005, armportAccoladeLogin).
ACCOLADES_SELFTEST = re.compile(rb'^ARMPORT_ACCOLADES_V1 selftest db_id=([1-9][0-9]{0,9}) badge=(StoreBought[A-Za-z]{1,40}) known=([01])'
                                rb' badge_owned=([01]) power_owned=([01]) earned_owned=([01])\r?$', re.M)
ACCOLADES_REMOVED = re.compile(rb'^ARMPORT_ACCOLADES_V1 removed db_id=([1-9][0-9]{0,9}) badges=([0-9]{1,2}) powers=([0-9]{1,2})'
                               rb' earned_kept=([0-9]{1,2})\r?$', re.M)
ACCOLADES_AFTER = re.compile(rb'^ARMPORT_ACCOLADES_V1 after db_id=([1-9][0-9]{0,9}) badge_owned=([01]) power_owned=([01])\r?$', re.M)
ACCOLADES_GIVEN = re.compile(rb'^ARMPORT_ACCOLADES_V1 given db_id=([1-9][0-9]{0,9}) veteran=([0-9]{1,3})\r?$', re.M)
# 14.0.21, CI's self-test of the vendor's picture pages: every page built for a hero on the real server, none sent.
VENDOR_PAGES = re.compile(rb'^ARMPORT_VIP_VENDOR_V1 pages built=([0-9]{1,3}) longest=([0-9]{1,6}) room=([0-9]{1,6}) powers=([0-9]{1,3})'
                          rb' without_icon=([0-9]{1,3}) responses_most=([0-9]{1,2})\r?$', re.M)
# 14.0.22 (server patch 0005): powers that came with the account taken at login (armportUnearnedLogin), the
# vendor's second removal for a hero of an earlier version, and the wait before a defeated group comes back.
UNEARNED_SELFTEST = re.compile(rb'^ARMPORT_UNEARNED_V1 selftest db_id=([1-9][0-9]{0,9}) power=([A-Za-z0-9_.:-]{1,80}) known=([01])'
                               rb' owned=([01]) unearned=([01])\r?$', re.M)
UNEARNED_REMOVED = re.compile(rb'^ARMPORT_UNEARNED_V1 removed db_id=([1-9][0-9]{0,9}) powers=([0-9]{1,2})'
                              rb' first=([A-Za-z0-9_.:-]{1,80})\r?$', re.M)
UNEARNED_AFTER = re.compile(rb'^ARMPORT_UNEARNED_V1 after db_id=([1-9][0-9]{0,9}) owned=([01])\r?$', re.M)
UNEARNED_GIFT = re.compile(rb'^ARMPORT_UNEARNED_V1 gift db_id=([1-9][0-9]{0,9}) power=([A-Za-z0-9_.:-]{1,80}) owned=([01]) given=([01])\r?$', re.M)
VENDOR_SWEPT = re.compile(rb'^ARMPORT_VIP_VENDOR_V1 swept db_id=([1-9][0-9]{0,9}) removed=([0-9]{1,3})\r?$', re.M)
RESPAWN_WAIT = re.compile(rb'^ARMPORT_RESPAWN_V1 wait=([0-9]{1,5}) groups=([0-9]{1,6}) city=([01])\r?$', re.M)
RESPAWN_HELD = re.compile(rb'^ARMPORT_RESPAWN_V1 held=([0-9]{1,6}) wait=([0-9]{1,5})\r?$', re.M)
RESPAWN_SELFTEST = re.compile(rb'^ARMPORT_RESPAWN_V1 selftest wait=([0-9]{1,5}) group=(-?[0-9]{1,6}) held=([01]) released=([01])\r?$', re.M)
SOLO_PLAY_ROWS = 8


def solo_play_lines(output):
    """What one zone server's console says of teammates and refused auction requests (bounded)."""
    made = [match.groups() for match in TEAMMATE_MADE.finditer(output)]
    tests = [match.groups() for match in TEAMMATE_SELFTEST.finditer(output)]
    refused = [match.groups() for match in AUCTION_REFUSED.finditer(output)]
    tried = [match.groups() for match in ACCOLADES_SELFTEST.finditer(output)]
    removed = [match.groups() for match in ACCOLADES_REMOVED.finditer(output)]
    after = [match.groups() for match in ACCOLADES_AFTER.finditer(output)]
    given = [match.groups() for match in ACCOLADES_GIVEN.finditer(output)]
    pages = [match.groups() for match in VENDOR_PAGES.finditer(output)]
    unearned_tried = [match.groups() for match in UNEARNED_SELFTEST.finditer(output)]
    unearned = [match.groups() for match in UNEARNED_REMOVED.finditer(output)]
    unearned_after = [match.groups() for match in UNEARNED_AFTER.finditer(output)]
    gifts = [match.groups() for match in UNEARNED_GIFT.finditer(output)]
    swept = [match.groups() for match in VENDOR_SWEPT.finditer(output)]
    waits = [match.groups() for match in RESPAWN_WAIT.finditer(output)]
    held = [int(match.group(1)) for match in RESPAWN_HELD.finditer(output)]
    respawn_tests = [match.groups() for match in RESPAWN_SELFTEST.finditer(output)]
    roles = {}
    for groups in made:
        roles[groups[1].decode()] = roles.get(groups[1].decode(), 0) + 1
    return {'is_success_proof': False,
            'teammates_made': len(made), 'teammates_made_by_role': roles,
            'teammates_removed': int(made[-1][5]) if made else 0,
            'teammates_last': [{'db_id': int(g[0]), 'role': g[1].decode(), 'level': int(g[2]), 'definition': g[3].decode()}
                               for g in made[-SOLO_PLAY_ROWS:]],
            'teammate_selftests': [{'db_id': int(g[0]), 'roster': int(g[1]), 'level': int(g[2]), 'villain': g[3] == b'1'}
                                   for g in tests[:SOLO_PLAY_ROWS]],
            'auction_requests_refused': len(refused),
            'auction_requests_refused_last': [{'inf': int(g[0]), 'items': int(g[1]), 'price': int(g[2]), 'other': int(g[3]),
                                               'from_server': g[4] == b'1'} for g in refused[-SOLO_PLAY_ROWS:]],
            # 14.0.21: store accolades taken from heroes at login, and CI's self-test of that.
            'accolade_removals': len(removed),
            'accolade_removals_last': [{'db_id': int(g[0]), 'badges': int(g[1]), 'powers': int(g[2]), 'earned_kept': int(g[3])}
                                       for g in removed[-SOLO_PLAY_ROWS:]],
            'accolade_selftests': [{'db_id': int(g[0]), 'badge': g[1].decode(), 'known': g[2] == b'1', 'badge_owned': g[3] == b'1',
                                    'power_owned': g[4] == b'1', 'earned_owned': g[5] == b'1'} for g in tried[:SOLO_PLAY_ROWS]],
            'accolade_selftests_after': [{'db_id': int(g[0]), 'badge_owned': g[1] == b'1', 'power_owned': g[2] == b'1'}
                                         for g in after[:SOLO_PLAY_ROWS]],
            'veteran_powers_given': sum(int(g[1]) for g in given),
            'vendor_pages': [{'built': int(g[0]), 'longest': int(g[1]), 'room': int(g[2]), 'powers': int(g[3]), 'without_icon': int(g[4]),
                              'responses_most': int(g[5])} for g in pages[:SOLO_PLAY_ROWS]],
            # 14.0.22: powers that came with the account, taken at login; CI's self-test of that.
            'unearned_removals': len(unearned), 'unearned_powers_removed': sum(int(g[1]) for g in unearned),
            'unearned_removals_last': [{'db_id': int(g[0]), 'powers': int(g[1]), 'first': g[2].decode()}
                                       for g in unearned[-SOLO_PLAY_ROWS:]],
            'unearned_selftests': [{'db_id': int(g[0]), 'power': g[1].decode(), 'known': g[2] == b'1', 'owned': g[3] == b'1',
                                    'unearned': g[4] == b'1'} for g in unearned_tried[:SOLO_PLAY_ROWS]],
            'unearned_selftests_after': [{'db_id': int(g[0]), 'owned': g[1] == b'1'} for g in unearned_after[:SOLO_PLAY_ROWS]],
            # CI's gift (the session that makes the hero): the hero keeps the power for the next session's pass to take.
            'unearned_gifts': len(gifts), 'unearned_gifts_given': sum(g[3] == b'1' for g in gifts),
            'unearned_gifts_last': [{'db_id': int(g[0]), 'power': g[1].decode(), 'owned': g[2] == b'1', 'given': g[3] == b'1'}
                                    for g in gifts[-SOLO_PLAY_ROWS:]],
            # 14.0.22: the VIP Vendor's powers removed once more from a hero of an earlier version.
            'vendor_sweeps': len(swept), 'vendor_powers_swept': sum(int(g[1]) for g in swept),
            'vendor_sweeps_last': [{'db_id': int(g[0]), 'removed': int(g[1])} for g in swept[-SOLO_PLAY_ROWS:]],
            # 14.0.22: the wait before a defeated group comes back: what the server runs with, how many
            # groups it held at its last and at its highest count, and CI's self-test.
            'respawn_wait_seconds': int(waits[0][0]) if waits else None,
            'respawn_groups': int(waits[0][1]) if waits else None,
            'respawn_city_rules': (waits[0][2] == b'1') if waits else None,
            'respawn_held_last': held[-1] if held else None, 'respawn_held_most': max(held) if held else None,
            'respawn_selftests': [{'wait': int(g[0]), 'group': int(g[1]), 'held': g[2] == b'1', 'released': g[3] == b'1'}
                                  for g in respawn_tests[:SOLO_PLAY_ROWS]]}


CONSOLE_READY_PREFIX = b'ARMPORT_CLIENT_READY_V1 utc_ms='
# Extra inspections one session may run for new resume lines (a trip prints one; 256 trips).
READY_PEEK_LIMIT = 256
# How long the new hero's row may be behind the game's request for its zone (other_hero_zone):
# the DbServer queues its SQL writes. Only a request for a zone no saved hero is in waits.
NEW_HERO_ROW_SECONDS = 10
READY_PEEK_SECONDS = 0.5
READY_LOG_ROUTES = ('embedded_dbserver_logserver', CONSOLE_READY_ROUTE)
KEEP_PREVIOUS_ZONE_ENV = 'COH_KEEP_PREVIOUS_ZONE'
# 0.13.84, test option: a mission door's map (teamStartMap: a non-static map container with
# MapName and MissionInfo) is started in the shared zone tree instead of being delinked.
MISSION_MAPS_ENV = 'COH_MISSION_MAPS'
MISSION_MAPS_POLICY = 'mission_map_started_in_the_shared_zone_tree_v1'
MISSION_MAP_NAME = re.compile(r'maps/missions/(?:[a-z0-9_][a-z0-9_.-]{0,63}/){1,8}[a-z0-9_][a-z0-9_.-]{0,95}\.txt')
MISSION_MAP_ID_LIMIT = 99999          # the zone servers' console line carries at most five digits
# CI only: its guest has no zone asset pack, so the probe starts the mission map in the Atlas
# tree (some of the map's collision geometry is then missing; the start path is the same).
MISSION_TREE_ENV = 'COH_MISSION_MAPS_TREE'
MISSION_START_LIMIT = 96       # per session
# Thor 0.13.97 (2026-12-02, export 20261202-211306): the owner finished Operative Kuzmin's mission
# and left; the session ended with "Atlas exited during character creation" and the app was back at
# its menu. A mission that is over is shut down by its server the moment the last player leaves
# (console: "Mission Completed", "0 players in map", "Quitting:", exit code 0, 21:12:41.2); the hero
# was already being loaded by the zone ("Reading player.txt", 21:12:41.4), and the session, which had
# not yet seen that arrival, read the exit of "the map the hero is in" as a failure (21:12:42.9).
# CI had only left missions that were not over, whose server stays. Now: a mission's server that
# ends with exit code 0 while the hero is still counted in it is waited out for this long; the
# arrival in the zone ends the wait. Any other exit of an occupied map's server fails as before.
# CI probe 46974448234 (stock MapServer without the ready records, so the arrival is read from the
# entity log) saw the arrival 79.6 s after the mission's server had left; with the instrumented
# server, as on the Thor, an arrival is seen within seconds. The time a zone the game asked for
# is still starting does not count (its start has its own limit).
MISSION_RETURN_SECONDS = 300
# 0.13.99 (owner, 2026-12-03: "if i switch heroes mid session by using the in game log out to
# character screen, will there be any issues?"). The session follows one hero. That hero may
# go to the game's character list and come back (each time is one more login; the save check
# expects the saved LoginCount to have risen by as many). Another hero is refused by the list
# itself (client patch 0141, ARMPORT_ONE_HERO=1). More returns than this are not followed.
MAX_LOGINS = 64
REENTRY_LOGOUT_SECONDS = 150
# 14.0.4 (owner, 2026-12-08, 14.0.3 on the Thor: "we need the ability to log out to character screen
# and play a different character, I'm still blocked there"). With COH_HERO_SWITCH=1 (set for the
# ARM64 client beside ARMPORT_HERO_SWITCH, client patch 0147) the session follows another SAVED
# hero that enters from the game's character list after the first one played (switch_hero): the
# hero that was left is read as the game saved it (identity, powers and costume complete, and its
# LoginCount risen by the logins of this session; not the full save proof of a logout the app
# asked for, which needs that request), every saved hero is read again as at a launch, and the
# hero that entered becomes the session's: its ID and name, its saved rows as the baseline of the
# final save check, its zone as the occupied one. Its zone is started by the game's own request
# like a trip's destination, so no hero is put anywhere but where it was saved. Not followed: a
# hero made in this launch (the client refuses the next one, patch 0147).
HERO_SWITCH_ENV = 'COH_HERO_SWITCH'
HERO_SWITCH_POLICY = 'another_saved_hero_entered_from_the_character_list_v1'
HERO_SWITCH_SAVE_SECONDS = 20
MAX_HERO_SWITCHES = 32
MISSION_REPORT_ROWS = 16
# 0.13.95, test option: a supergroup's base. The DbServer asks for it like a mission map
# (mapxfer.c startInstancedMap): a non-static container named "Base(supergroupid=N,userid=0)" with
# the info "B:N:0". Its server loads no map file: it builds the base from the database, or a
# default plot for a new supergroup (groupnetdb.c), under the name "supergroupid=N,userid=0".
# Its pieces are in the shared zone tree with the mission maps' leaves (256 geometry files: 243
# in the base data, 7 among the zones' leaves, 6 among the missions'; computed from the source
# definitions, 2026-11-29). Everything a mission map is to this module a base is too
# (MAPS[...]['mission']); 'base' marks the differences. Personal bases (userid) are not served.
BASE_MAPS_ENV = 'COH_SUPERGROUP_BASES'
BASE_MAPS_POLICY = 'supergroup_base_started_like_a_mission_map_v1'
BASE_MAP_NAME = re.compile(r'Base\(supergroupid=([1-9][0-9]{0,8}),userid=0\)')
BASE_MAP_INFO = re.compile(r'B:([1-9][0-9]{0,8}):0')


def mission_map_name(value):
    """A mission map's file name as this runtime serves it (forward slashes, lower case), or None."""
    if type(value) is not str or len(value) > 260:
        return None
    name = value.replace('\\', '/').casefold().lstrip('/')
    return name if MISSION_MAP_NAME.fullmatch(name) is not None and '..' not in name else None


def mission_map(map_id):
    return MAPS.get(map_id, {}).get('mission') is True


def base_supergroup(map_name, mission_info):
    """The supergroup whose base a non-static request names, or None when it is not a base's."""
    if type(map_name) is not str or type(mission_info) is not str:
        return None
    name, info = BASE_MAP_NAME.fullmatch(map_name), BASE_MAP_INFO.fullmatch(mission_info)
    return int(name[1]) if name and info and name[1] == info[1] else None


def base_map(map_id):
    return MAPS.get(map_id, {}).get('base') is True


def register_base(map_id, supergroup_id, *, shared_zone_tree=True):
    """A supergroup base of this session: an instance map like a mission's, without a map file.

    'world' is the name its server logs under and the client's window shows
    (SGBaseSetInfoString); 'map_name' is the DbServer's name for its container.
    """
    require(type(map_id) is int and 0 < map_id <= MISSION_MAP_ID_LIMIT and map_id not in zone_index.ZONES
            and (map_id not in MAPS or mission_map(map_id))
            and type(supergroup_id) is int and 0 < supergroup_id < 10 ** 9,
            'Not a base map this runtime can start')
    world = 'supergroupid=%d,userid=0' % supergroup_id
    MAPS[map_id] = {'name': 'Supergroup base', 'port': None, 'instance': 0, 'world': world,
                    'shared_zone_tree': shared_zone_tree, 'mission': True, 'base': True,
                    'supergroup_id': supergroup_id, 'map_name': 'Base(' + world + ')'}
    return MAPS[map_id]


def register_mission(map_id, name, *, shared_zone_tree=True):
    """A mission map of this session, served from the shared zone tree like a zone.

    The DbServer gives it the next free map container id; it has no navigation
    graph and no entry in zone_index. A later mission may reuse the id of one
    that has ended.
    """
    require(type(map_id) is int and 0 < map_id <= MISSION_MAP_ID_LIMIT and map_id not in zone_index.ZONES
            and (map_id not in MAPS or mission_map(map_id)) and mission_map_name(name) == name,
            'Not a mission map this runtime can start')
    # Instance 0: a map that is not in maps.db logs as "<file name>_0" (staticMapInfo.c sets
    # db_state.instance_id 0; logcomm.c s_getInstNameForLogging). CI probe 45503799391 started map
    # 915, the game loaded it, and the arrival was never read from the entity log under "_1".
    MAPS[map_id] = {'name': 'Mission', 'port': None, 'instance': 0, 'world': name.rsplit('/', 1)[1][:-4],
                    'shared_zone_tree': shared_zone_tree, 'mission': True, 'map_name': name}
    return MAPS[map_id]


def console_ready(output, map_id, minimum_ms, now_ms):
    """The newest console line an owned zone server printed when this character resumed, or None.

    The same shape as stock_ready's record, so every check that binds a connection reads it
    alike; its route says where it was read. The time is the server's own clock in milliseconds.
    """
    require(supported(map_id), 'Unreviewed zoning console route')
    route = MAPS[map_id]['world'] + '_' + str(MAPS[map_id]['instance'])
    name, account = character.CHARACTER.encode(), character.ACCOUNT.encode()
    newest = None
    for ordinal, match in enumerate(CONSOLE_READY.finditer(bytes(output))):
        utc_ms, port = int(match[1]), int(match[3])
        if (int(match[2]) != map_id or match[4] != name or match[5] != account or port > 65535
                or utc_ms < minimum_ms or now_ms is not None and utc_ms > now_ms + 999):
            continue
        if newest is None or (utc_ms, ordinal) >= (newest['utc_ms'], newest['line_ordinal']):
            line = match[0].rstrip(b'\r')
            newest = {'path': 'console/zone-%d' % map_id, 'line_sha256': hashlib.sha256(line).hexdigest(),
                      'line_ordinal': ordinal,
                      'log_timestamp': time.strftime('%y%m%d %H:%M:%S', time.localtime(utc_ms // 1000)),
                      'utc_ms': utc_ms, 'map_id': map_id, 'map_instance': route, 'log_route': CONSOLE_READY_ROUTE,
                      'native_log_contains_session_or_client_pid': False,
                      'native_log_contains_character_db_id': False,
                      'connection_binding': 'owned_map_progress_exact_dbserver_character_status_and_current_epoch',
                      'account': character.ACCOUNT, 'name': character.CHARACTER, 'port': port,
                      'loaded_world_assets': True,
                      'source': 'current_target_stock_CLIENT_READY_resumeCharacter_success'}
    return newest


def console_ready_names(output, minimum_ms):
    """Hero names of the local account on an owned zone server's resume lines, oldest first."""
    account = character.ACCOUNT.encode()
    names = []
    for match in CONSOLE_READY.finditer(bytes(output)):
        if int(match[1]) >= minimum_ms and match[5] == account and int(match[3]) <= 65535:
            try:
                names.append(match[4].decode('ascii'))
            except UnicodeDecodeError:
                continue
    return names


ENTITY_READY_NAME = re.compile(r'^"([^":\r\n]{3,20}):COHLOCAL" -?\d+ Connection:ResumeCharacter from '
                               r'127\.0\.0\.1:[1-9][0-9]{0,4} AuthName "COHLOCAL"(?: [^\r\n]*)?$')


def entity_ready_names(logs, map_id, minimum_ms, now_ms):
    """The same names from the stock entity log of one zone (a server without the console line)."""
    names = []
    for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms):
        match = ENTITY_READY_NAME.fullmatch(message)
        if match is not None:
            names.append(match[1])
    return names


def legacy_ready(logs, minimum_ms, now_ms):
    """Atlas CLIENT_READY from either stock log route of a legacy MapServer, newest first.

    character.ready_record returns the first match without a time; a zoning
    session needs the one after the current launch (second-resolution log time).
    """
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ Connection:ResumeCharacter from '
                         r'127\.0\.0\.1:([1-9][0-9]{0,4}) AuthName "COHLOCAL"(?: [^\r\n]*)?$')
    result = []
    for ordinal, (message, record) in enumerate(character.entity_records(logs, map_id=1)):
        match = pattern.fullmatch(message)
        if match is None or int(match[1]) > 65535:
            continue
        utc_ms = int(time.mktime(time.strptime(record['log_timestamp'], '%y%m%d %H:%M:%S')) * 1000)
        if utc_ms < minimum_ms or utc_ms > now_ms + 999:
            continue
        result.append(dict(record, utc_ms=utc_ms, line_ordinal=ordinal, map_id=1, port=int(match[1]),
                           account=character.ACCOUNT, name=character.CHARACTER, loaded_world_assets=True,
                           source='current_owned_mapserver_CLIENT_READY_resumeCharacter_success'))
    return max(result, key=lambda r: (r['utc_ms'], r['line_ordinal'])) if result else None


def stock_transfers_begun(logs, map_id, minimum_ms, now_ms):
    """dbmapxfer.c "Step 1: Ent <name> moving to map N" on map_id's own route."""
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ Step 1: Ent ' + re.escape(character.CHARACTER)
                         + r' moving to map ([1-9][0-9]{0,4})[, ][^\r\n]*$')
    rows = []
    for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms):
        match = pattern.fullmatch(message)
        if match is not None:
            rows.append({'utc_ms': record['utc_ms'], 'from_map_id': map_id, 'to_map_id': int(match[1]),
                         'line_sha256': record['line_sha256']})
    return rows


def stock_positions(logs, map_id, minimum_ms, now_ms):
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ PeriodicInfo pos=<('
                         + NUMBER + '),(' + NUMBER + '),(' + NUMBER + r')> [^\r\n]+$')
    result = {}
    for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms):
        match = pattern.fullmatch(message)
        if match is None:
            continue
        position = list(map(float, match.groups()))
        require(all(math.isfinite(v) and abs(v) <= 1000000 for v in position),
                'Invalid zoning native position')
        value = dict(record, position=position, account=character.ACCOUNT, name=character.CHARACTER,
                     source='current_target_stock_PeriodicInfo_position')
        require(record['utc_ms'] not in result or result[record['utc_ms']]['position'] == position,
                'Conflicting zoning native positions')
        result[record['utc_ms']] = value
    return [result[key] for key in sorted(result)]


def stock_logout(logs, map_id, minimum_ms, now_ms):
    rows = [dict(record, reason='Logout timer expired', account=character.ACCOUNT,
                 name=character.CHARACTER, source='current_target_stock_logout_timer')
        for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms)
        if re.fullmatch('^' + character.entity_name_prefix() + r' -?\d+ \[Disconnect:Logout timer expired\] [^\r\n]+$', message)]
    return max(rows, key=lambda r: (r['utc_ms'], r['line_ordinal'])) if rows else None


def stock_disconnects(logs, map_id, minimum_ms, now_ms, logout_only=False):
    """Times (UTC ms) of this character's disconnect lines in one map's stock entity log.

    Every departure writes one: "NetLink was closed" for a trip to another map and for a lost
    connection, "Logout timer expired" (and then "NetLink was closed") for the game's own logout.
    Thor 0.13.98, export 20261203-060353: both kinds, on a zone's route and on a mission's.
    """
    reason = 'Logout timer expired' if logout_only else r'[^\]\r\n]{1,80}'
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ \[Disconnect:' + reason + r'\](?: [^\r\n]*)?$')
    return [record['utc_ms'] for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms)
            if pattern.fullmatch(message)]


def terminal_position(logs, map_id, delivery, minimum_ms, now_ms):
    timer = None
    matches = []
    pattern = re.compile('^' + character.entity_name_prefix() + r' -?\d+ Logout location : map (\d+) '
                        r'\((' + NUMBER + ') (' + NUMBER + ') (' + NUMBER + r')\) [^\r\n]+$')
    for message, record in entity_records(logs, map_id, minimum_ms=minimum_ms, now_ms=now_ms):
        if re.fullmatch('^' + character.entity_name_prefix() + r' -?\d+ \[Disconnect:Logout timer expired\] [^\r\n]+$', message):
            timer = record
            continue
        match = pattern.fullmatch(message)
        if match is None or timer is None or int(match[1]) != map_id:
            continue
        if record['path'] != timer['path'] or record['utc_ms'] != timer['utc_ms']:
            continue
        if not character.logout_follows_delivery(timer, delivery):
            continue
        position = [float(match[i]) for i in (2, 3, 4)]
        require(all(math.isfinite(v) and abs(v) <= 1000000 for v in position)
                and character.above_native_fall_floor(position[1]), 'Invalid zoning logout position')
        matches.append(dict(record, position=position, logout_timer_evidence=timer,
                            source='current_target_stock_ordinary_logout_position'))
    require(not matches or all(row['position'] == matches[0]['position'] for row in matches),
            'Conflicting zoning logout positions')
    return matches[-1] if matches else None


class MapLaunchHistory:
    """Bounded observations of launches; never ownership or shutdown authority.

    Native progress and the existing process owner remain authoritative. A
    resident map keeps its generation when the player returns; only a different
    owned launcher reference may produce another immutable launch descriptor.
    """
    LIMIT = MAX_EPOCHS + 1
    CONSOLE_BYTES = 256 * 1024

    def __init__(self, session):
        self.session, self._launches = session, ()
        self.errors, self.omitted = {}, 0
        # 14.0.20: the tails this history wrote itself, path -> identity_of(). A session collects its
        # evidence twice (when the diagnostic saves it, and again once the servers have stopped), and
        # the second collection found the first one's files and refused every tail: Thor, every report
        # since 10-27 reads console available false, reason DiagnosticError, for all generations.
        self._exported = {}

    def unavailable(self, reason):
        self.errors[reason] = min(self.errors.get(reason, 0) + 1, 65535)

    @staticmethod
    def identity_of(info):
        # The inode alone is not enough: a file system hands a freed number to the next file made.
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)

    def observe(self, map_id, owned, epoch):
        try:
            process, path, launch = owned['process'], owned['progress_path'], owned['launch_utc_ms']
            child = getattr(process, 'process', None)
            capture = getattr(process, 'output', None)
            require(supported(map_id) and isinstance(path, Path) and process is not None
                    and isinstance(capture, (bytes, bytearray))
                    and type(launch) is int and launch > 0
                    and type(epoch) is int and 0 <= epoch <= MAX_EPOCHS,
                    'Incomplete launch observation')
            for record, previous, previous_path, previous_child, previous_capture in self._launches:
                if previous is process:
                    require(record['map_id'] == map_id and previous_path == path
                            and previous_child is child and record['launch_utc_ms'] == launch,
                            'Launch observation changed')
                    require(previous_capture is capture, 'Launch capture changed')
                    return record
            if len(self._launches) >= self.LIMIT:
                self.omitted = min(self.omitted + 1, 65535)
                return None
            number = len(self._launches) + 1
            pid = getattr(child, 'pid', None)
            record = MappingProxyType({'generation': number, 'map_id': map_id,
                'observed_at_epoch': epoch, 'launch_utc_ms': launch,
                'launcher_pid': pid if type(pid) is int and pid > 0 else None,
                'progress_member': path.name,
                'console_member': 'character-zoning-generation-' + str(number)
                    + '-map-' + str(map_id) + '-console-tail.txt'})
            self._launches += ((record, process, path, child, capture),)
            return record
        except Exception:
            # Optional evidence must not alter the launch/readiness/save path.
            self.unavailable('invalid_or_changed_launch_observation')
            return None

    def collect(self, target, maps, active_process, secrets):
        report = {'format': 1, 'session_id': self.session, 'retirement_enabled': False,
            'is_success_proof': False, 'identity_scope': 'owned_launcher_reference_only',
            'native_process_identity_verified': False, 'generation_limit': self.LIMIT,
            'console_tail_bytes_per_generation': self.CONSOLE_BYTES,
            'omitted_launch_observations': self.omitted, 'observation_errors': dict(self.errors),
            'generations': []}
        for record, process, _, child, capture in self._launches:
            resident = maps.get(record['map_id'], {})
            row = {'launch': dict(record), 'current_resident': resident.get('process') is process,
                'active_process_reference': active_process is process, 'console': {'available': False}}
            report['generations'].append(row)
            try:
                # The whole capture is searched in place (no copy): the line is printed at a
                # login, which a long session's tail no longer holds.
                gone = [match.groups() for match in MISSION_GONE.finditer(process.output)]
                row['mission_gone'] = {'count': len(gone), 'is_success_proof': False,
                                       'returns': [{'map_id': int(found[0]), 'pos': [float(v) for v in found[1:]]}
                                                   for found in gone[:MISSION_GONE_ROWS]]}
            except Exception as error:
                row['mission_gone'] = {'count': None, 'reason': type(error).__name__}
            try:
                row['waypoints'] = waypoint_answers(process.output)
            except Exception as error:
                row['waypoints'] = {'count': None, 'reason': type(error).__name__}
            try:
                row['solo_play'] = solo_play_lines(process.output)      # 14.0.20
            except Exception as error:
                row['solo_play'] = {'teammates_made': None, 'reason': type(error).__name__}
            try:
                output = process.output
                require(getattr(process, 'process', None) is child and output is capture,
                        'Launch process or capture was replaced')
                # A multiline secret could straddle a complete-line tail edge.
                # The legacy full console remains available with its ordinary
                # redaction; omit this optional tail rather than export a part.
                require(not any('\n' in secret or '\r' in secret for secret in secrets if secret),
                        'Multiline secrets require full-console redaction')
                size = len(output)
                start = max(0, size - self.CONSOLE_BYTES)
                # Copy at most one small tail, not process.text()'s full log.
                chunk = bytes(output[start:size])
                first = chunk.find(b'\n') + 1 if start else 0
                if start and not first:
                    first = len(chunk)
                end = chunk.rfind(b'\n') + 1
                tail = chunk[first:max(first, end)]
                text = base.redact(tail.decode('utf-8', 'replace'), secrets)
                require(len(text.encode()) <= self.CONSOLE_BYTES, 'Redacted console tail exceeds bound')
                path = target / record['console_member']
                # A file already there is refused, as before, unless it is the very file this history
                # wrote at an earlier collection: that one is replaced, so the tail in the report is the
                # later one and holds the server's last lines.
                earlier = self._exported.get(str(path))
                if earlier is None:
                    require(not path.exists() and not path.is_symlink(), 'Existing generation export refused')
                else:
                    info = path.lstat()
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                            and self.identity_of(info) == earlier, 'Existing generation export refused')
                base.private_write(path, text)
                self._exported[str(path)] = self.identity_of(path.lstat())
                row['console'] = {'available': True, 'capture_bytes': size, 'replaced_earlier_export': earlier is not None,
                    'exported_bytes': len(text.encode()), 'retained_source_bytes': len(tail),
                    'omitted_source_bytes': size - len(tail), 'complete_lines_only': True,
                    'overflow': getattr(process, 'overflow', False) is True,
                    'complete': start == 0 and first == 0 and end == len(chunk)
                        and getattr(process, 'overflow', False) is False}
            except Exception as error:
                row['console'] = {'available': False, 'reason': type(error).__name__}
        report['available'] = bool(report['generations'])
        report['complete'] = (report['available'] and not self.errors and not self.omitted
            and all(row['console'].get('complete') is True for row in report['generations']))
        return report


class LocalCharacterZoningServer(character.LocalCharacterReopenServer):
    """At most two owned static map processes, started only when requested."""
    # Atlas, its second instance and King's Row are started by this flow.
    EXTERNAL_SESSION_MAPS = frozenset(MAPS)
    def __init__(self, owner):
        super().__init__(owner)
        self.active_map_id = 1
        self.maps = {}
        self.map_launch_history = MapLaunchHistory(owner.args.session_id)
        self.ready_floor_ms = 0
        self.zoning_next = 0
        self.zoning_query = None
        self.pending = None
        self.epoch = 0
        self.enabled_announced = False
        self.native_station_seen = {}
        self.request_history = {}
        self.delivery_history = {}
        self.zoning_report = {'format': 1, 'scope': 'native_station_or_Atlas_instance_handoff',
            'supported_maps': MAPS, 'events': [], 'transfers': [], 'epoch_limit': MAX_EPOCHS,
            'new_city_asset_coverage': False, 'sql_game_mutations_performed': False,
            'target_seconds': 30, 'physical_zoning_validated': False}
        self.zoning_report.update(preparations=[], native_build_reused=True,
            total_travel_includes_preparation=True, preparation_overlap_with_gameplay=True,
            cold_definition='destination_process_not_resident_filesystem_cache_unknown',
            finite_process_limit=2, preparation_stage_observations=[], preparation_schedulers=[],
            preparation_phase_observations=[])
        self.ctx.report['character_zoning'] = self.zoning_report
        self.creation_report.update(zoning_enabled=True, connected_on_supported_map=False)
        self.prestart = None
        self.zoning_report['background_prestart'] = {'format': 1,
            'requested': os.environ.get(PRESTART_ENV) == '1', 'map_id': PRESTART_MAP_ID,
            'status': 'not_started', 'policy': 'prepare_then_start_next_zone_beside_current_v1',
            'preparation_thread_nice': PRESTART_THREAD_NICE, 'mapserver_priority_lowered': False}
        self.idle_capability = None
        self.zoning_report['idle_resident_maps'] = {'format': 1,
            'requested': os.environ.get(IDLE_ENV) == '1',
            'policy': 'resident_map_not_occupied_plus_10_nice_restored_before_return_v1',
            'nice_increment': scheduler.IDLE_NICE_INCREMENT, 'periods': [],
            'physical_performance_gain_verified': False}
        self.station_fps_cap = {'format': 1, 'policy': 'client_cap_while_trip_is_prepared_v1',
            'cap': STATION_FPS_CAP, 'client_supported': False, 'applied': 0, 'removed': 0, 'error': None}
        self.zoning_report['station_fps_cap'] = self.station_fps_cap
        self.frame_cap = None
        self.frame_cap_trip = None
        self.compiled_bins_trees = {}
        self.zoning_report['program_cpu'] = {'format': 1, 'policy': 'read_only_cpu_ticks_by_program_v1',
            'interval_seconds': PROGRAM_CPU_INTERVAL_SECONDS, 'limit': PROGRAM_CPU_SAMPLES, 'samples': [],
            'is_success_proof': False}
        self.tick_probe = None
        self.active_since_monotonic = None
        self.zoning_report['tick_probe'] = {'format': 1,
            'policy': 'read_only_occupied_map_completed_tick_gaps_v1',
            'interval_seconds': TICK_PROBE_INTERVAL_SECONDS, 'window_seconds': TICK_PROBE_SECONDS,
            'sample_period_seconds': TICK_PROBE_PERIOD_SECONDS, 'limit': TICK_PROBE_LIMIT,
            'samples': [], 'skipped_busy': 0, 'error': None, 'is_success_proof': False}
        self.stock = {'format': 1, 'requested': zone_travel.requested(), 'enabled': False,
            'policy': 'stock_doors_tunnels_monorail_two_zone_servers_v1',
            'capacity': zone_travel.MAX_ZONE_SERVERS, 'start_budget_seconds': zone_travel.START_SECONDS,
            'starts': [], 'evictions': [], 'arrivals': 0, 'transfer_wait_observed': 0, 'decisions': [],
            'transfers_begun': [], 'arrival_source': None}
        # 0.13.82, owner's option (off by default): the zone the hero just left stays loaded beside
        # the current zone and the spare, so the way back is a trip to a running zone. One more
        # zone server (about 1.2 GB on the Thor); only with the spare, whose memory floor still holds.
        self.keep_previous_zone = (os.environ.get(KEEP_PREVIOUS_ZONE_ENV) == '1'
                                   and os.environ.get(SPARE_ZONE_ENV) == '1')
        self.stock['keep_previous_zone'] = {'format': 1,
            'requested': os.environ.get(KEEP_PREVIOUS_ZONE_ENV) == '1', 'applied': self.keep_previous_zone,
            'reason': None if self.keep_previous_zone else
                      ('not_requested' if os.environ.get(KEEP_PREVIOUS_ZONE_ENV) != '1' else 'needs_the_spare_zone_server'),
            'kept': 0}
        if self.keep_previous_zone:
            self.stock['capacity'] = zone_travel.MAX_ZONE_SERVERS + 1
        self.mission_maps = os.environ.get(MISSION_MAPS_ENV) == '1'
        self.base_maps = os.environ.get(BASE_MAPS_ENV) == '1'
        self.missions = self.stock['mission_maps'] = {'format': 1, 'policy': MISSION_MAPS_POLICY,
            'requested': self.mission_maps, 'started': 0, 'starts': [], 'refused': [], 'ended': [],
            # 0.13.98: missions whose server ended (the mission was over) before the hero's arrival
            # back in the zone was seen: {map_id, utc_ms, returned, seconds_until_arrival}.
            'server_left_first': [],
            'arrivals': 0, 'returns': 0,
            'bases': {'policy': BASE_MAPS_POLICY, 'requested': self.base_maps, 'started': 0, 'arrivals': 0},
            # 0.13.96: a mission map's navigation graph (mission_beacon_package), by install result,
            # and what the mission's server then printed about its beacon file.
            'navigation': {'installed': 0, 'reused': 0, 'no_graph': 0, 'not_installed': 0,
                           'beacons_loaded': 0, 'beacons_not_loaded': 0}}
        self.stock_starts = {}
        self.spare = None
        self.spare_next = self.spare_room_next = 0
        self.spare_report = self.zoning_report['spare_zone'] = {'format': 1, 'policy': SPARE_ZONE_POLICY,
            'requested': os.environ.get(SPARE_ZONE_ENV) == '1', 'layer_available': None, 'starts': [],
            'waiting_reason': None, 'minimum_available_memory_mib': SPARE_MIN_AVAILABLE_MIB}
        self.stock_log_next = 0
        self.stock_last_arrival_ms = None
        self.zoning_report['stock_travel'] = self.stock
        # The zone the character first enters, started at Enter Game (begin_initial_zone).
        self.initial_zone = None
        self.priority_next = 0
        self.memory_trace_next = 0
        self.zoning_report['memory_trace'] = {'format': 1, 'policy': 'read_only_meminfo_and_pressure_v1',
            'unit': 'MiB', 'interval_seconds': MEMORY_TRACE_INTERVAL_SECONDS,
            'sample_limit': MEMORY_TRACE_SAMPLES, 'samples': []}
        self.zoning_report['wine_priorities'] = {'format': 1,
            'policy': 'read_only_thread_nice_by_wine_program_v1', 'samples': [],
            'sample_limit': PRIORITY_SAMPLES, 'interval_seconds': PRIORITY_INTERVAL_SECONDS,
            'priorities_changed': False, 'loading_samples': [],
            'loading_sample_limit': LOADING_PRIORITY_SAMPLES,
            'loading_interval_seconds': LOADING_PRIORITY_INTERVAL_SECONDS}
        self.loading_priority_next = 0

    def start_tick_probe(self):
        """One daemon thread; it only reads the occupied map's progress file."""
        report = (getattr(self, 'zoning_report', None) or {}).get('tick_probe')
        if report is None or getattr(self, 'tick_probe', None) is not None:
            return
        if getattr(self, 'active_since_monotonic', None) is None:
            self.active_since_monotonic = time.monotonic()
        stop = threading.Event()

        def run():
            try:
                while not stop.wait(TICK_PROBE_INTERVAL_SECONDS) and len(report['samples']) < TICK_PROBE_LIMIT:
                    map_id, path = self.active_map_id, getattr(self, 'map_progress_path', None)
                    since = self.active_since_monotonic
                    if self.pending is not None or path is None:
                        report['skipped_busy'] += 1
                        continue
                    started_utc_ms = int(time.time() * 1000)
                    sample = tick_gap_probe(path)
                    if (self.pending is not None or self.active_map_id != map_id
                            or self.active_since_monotonic != since):
                        report['skipped_busy'] += 1
                        continue
                    sample.update(map_id=map_id, started_utc_ms=started_utc_ms,
                                  seconds_since_map_active=round(time.monotonic() - since, 1) if since else None)
                    report['samples'].append(sample)
            except Exception as error:   # observation only; never affects zoning
                report['error'] = type(error).__name__ + ': ' + str(error)[:160]

        thread = threading.Thread(target=run, name='coh-tick-probe', daemon=True)
        self.tick_probe = {'stop': stop, 'thread': thread}
        thread.start()

    def start_wait_sampler(self):
        """0.13.73: one daemon thread; every WAIT_SAMPLER_PERIOD_SECONDS in the world it reads, in a
        two-second burst, what the client's threads and the display server wait on.

        Thor 0.13.72: 22 frames a second in one direction with the client under one core in
        total. Read-only (character_zoning_scheduler.thread_wait_burst); never affects zoning.
        """
        if getattr(self, 'wait_sampler', None) is not None or getattr(self, 'zoning_report', None) is None:
            return
        report = self.zoning_report['thread_waits'] = {
            'format': 1, 'policy': 'read_only_thread_state_and_system_call_bursts_v1',
            'period_seconds': WAIT_SAMPLER_PERIOD_SECONDS, 'rounds': scheduler.WAIT_ROUNDS,
            'gap_seconds': scheduler.WAIT_GAP_SECONDS, 'limit': WAIT_SAMPLER_LIMIT, 'bursts': [],
            'skipped_not_in_world': 0, 'error': None, 'is_success_proof': False}
        stop = threading.Event()

        def run():
            try:
                targets = {}
                while not stop.wait(WAIT_SAMPLER_PERIOD_SECONDS) and len(report['bursts']) < WAIT_SAMPLER_LIMIT:
                    if self.pending is not None or not self.creation_report.get('connected_on_atlas'):
                        report['skipped_not_in_world'] += 1
                        continue
                    if set(targets) != {label for label, _ in scheduler.WAIT_PROGRAMS} or not all(
                            os.path.isdir('/proc/%d' % pid) for pid in targets.values()):
                        targets = scheduler.thread_wait_targets()
                    burst = scheduler.thread_wait_burst(targets, sleep=lambda seconds: stop.wait(seconds))
                    burst.update(active_map_id=self.active_map_id)
                    report['bursts'].append(burst)
            except Exception as error:   # observation only; never affects zoning
                report['error'] = type(error).__name__ + ': ' + str(error)[:160]

        thread = threading.Thread(target=run, name='coh-wait-sampler', daemon=True)
        self.wait_sampler = {'stop': stop, 'thread': thread}
        thread.start()

    def stop_wait_sampler(self, timeout=TICK_PROBE_JOIN_SECONDS):
        sampler = getattr(self, 'wait_sampler', None)
        if sampler is None:
            return True
        sampler['stop'].set()
        sampler['thread'].join(timeout)
        alive = sampler['thread'].is_alive()
        self.zoning_report['thread_waits']['thread_joined'] = not alive
        return not alive

    def stop_tick_probe(self, timeout=TICK_PROBE_JOIN_SECONDS):
        probe = getattr(self, 'tick_probe', None)
        if probe is None:
            return True
        probe['stop'].set()
        probe['thread'].join(timeout)
        alive = probe['thread'].is_alive()
        self.zoning_report['tick_probe']['thread_joined'] = not alive
        return not alive

    def tick_memory_trace(self, now, busy=None):
        """Read-only: free memory, swap and memory pressure every 10 s through the session.

        Thor 0.13.57: Android's low-memory killer closed the app while a zone start
        overlapped the client's own start, and no memory figure was on record. The
        spare zone server needs these numbers before it may load beside the client.
        """
        report = (getattr(self, 'zoning_report', None) or {}).get('memory_trace')
        if report is None or now < getattr(self, 'memory_trace_next', 0):
            return
        # 14.0.15: also every two seconds for the first 45 s after the hero arrives in a zone. The
        # app was closed 10 s after an arrival on 2026-12-15 and on 2026-12-18; at one sample in ten
        # seconds the last figures were 2.2 s old and the client's growth (1.1 to 2.0 GB) was three points.
        arrived = getattr(self, 'active_since_monotonic', None)
        recent = type(arrived) in (int, float) and 0 <= now - arrived < MEMORY_TRACE_ARRIVAL_SECONDS
        # 14.0.17: inside a window opened by memory_mark, one short line about every second.
        window = now < getattr(self, 'memory_window_until', 0.0)
        full_due = now >= getattr(self, 'memory_full_next', 0.0)
        if window and not full_due and busy is None:
            busy = 'window'
        if window:
            self.memory_trace_next = now + getattr(self, 'memory_window_interval', MEMORY_WINDOW_INTERVAL_SECONDS)
        else:
            self.memory_trace_next = now + (MEMORY_TRACE_BUSY_INTERVAL_SECONDS if busy or recent else MEMORY_TRACE_INTERVAL_SECONDS)
        if not busy:
            self.memory_full_next = now + MEMORY_TRACE_INTERVAL_SECONDS
        began = time.monotonic()
        sample = scheduler.memory_snapshot()
        sample.update(utc_ms=int(time.time() * 1000), zone_servers=sorted(self.maps),
                      client_connected=bool(self.creation_report.get('connected_on_atlas')))
        # 14.0.11 (review, evidence): every zone process by its part, with its pid, so the largest
        # processes of the same line can be told apart; the spare and those on their way out too.
        try:
            roles = [['occupied' if map_id == getattr(self, 'active_map_id', None) else
                      'starting' if owned.get('ready') is not True else 'loaded', map_id,
                      getattr(owned['process'].process, 'pid', None)] for map_id, owned in sorted(self.maps.items())]
            spare = getattr(self, 'spare', None)
            if spare is not None:
                roles.append(['spare_warm' if spare.get('warm') else 'spare_loading', None,
                              getattr(spare['process'].process, 'pid', None)])
            roles.extend(['stopping_' + item['role'], item['map_id'], getattr(item['owned']['process'].process, 'pid', None)]
                         for item in self.stopping_alive())
            sample['zone_processes'] = roles
            sample['memory_pressure'] = getattr(self, 'pressure', {}).get('kind') if getattr(self, 'pressure', {}).get('until', 0) > time.monotonic() else None
        except (AttributeError, KeyError, TypeError):
            pass
        # The report keeps the ten-second samples up to its bound; the busy ones and the
        # samples after the bound are output lines only.
        if not busy and len(report['samples']) < MEMORY_TRACE_SAMPLES:
            report['samples'].append(sample)
        # 0.13.90: the same sample as an output line. The report is only written at the end and when a
        # zone becomes ready; the app writes every line to its log as it arrives, so a launch that
        # Android ends leaves its memory figures behind (Thor 0.13.89: the app was ended twenty
        # seconds after the last figure the recovered report held).
        try:
            line = dict(sample, **scheduler.memory_detail())
            if busy:
                line['busy'] = str(busy)[:48]
            if window and busy:
                # A window's lines are short: the operation log is a rolling megabyte.
                line = {key: line[key] for key in (*MEMORY_WINDOW_LINE_KEYS, 'busy') if key in line}
            else:
                line['temperatures'] = scheduler.cpu_temperatures()      # None when Android hides them
                cpu = program_cpu_sample(self, now)                      # 14.0.18: every 30 s
                if cpu is not None:
                    line['program_cpu'] = cpu['programs']
            line['sample_ms'] = round((time.monotonic() - began) * 1000, 1)
            if window:
                self.memory_window_interval = (MEMORY_WINDOW_INTERVAL_SECONDS * 2 if line['sample_ms'] > MEMORY_WINDOW_SLOW_MS
                                               else MEMORY_WINDOW_INTERVAL_SECONDS)
            self.ctx.event('guest_memory_sample', format=1, session_id=self.owner.args.session_id,
                           is_success_proof=False, **line)
        except (AttributeError, OSError, ValueError):
            pass
        try:
            self.tick_client_markers()
        except AttributeError:
            pass

    def memory_mark(self, reason):
        """14.0.17: a memory sample now, and about one a second for MEMORY_WINDOW_SECONDS after it.

        Called at a memory warning, a zone request, a zone becoming ready, an arrival and a stop.
        Read-only; a failure here is nobody's failure.
        """
        try:
            now = time.monotonic()
            self.memory_window_until = now + MEMORY_WINDOW_SECONDS
            self.memory_trace_next = 0
            marks = (getattr(self, 'zoning_report', None) or {}).get('memory_trace')
            if isinstance(marks, dict):
                rows = marks.setdefault('marks', [])
                rows.append({'utc_ms': int(time.time() * 1000), 'reason': str(reason)[:48]})
                del rows[:-64]
            self.tick_memory_trace(now, busy='mark:' + str(reason)[:40])
        except base.Cancelled:
            raise
        except Exception:
            pass

    def tick_client_markers(self):
        """14.0.17: the client's own loading lines, as they are written, into the live log.

        The client writes them to a file that reaches an export only when a session ends in the
        ordinary way; the session Android closed on 2026-12-19 left none. Each tick reads what is
        new (at most CLIENT_MARKER_READ_BYTES) and passes on the lines that mark a zone load or a
        dialog, at most CLIENT_MARKER_LINES of them. Read-only; absent file, nothing happens.
        """
        try:
            work = getattr(self.owner, 'armport_work', None)
            if work is None:
                return
            path = Path(work) / 'armport_stdio.txt'
            size = path.stat().st_size
            offset = getattr(self, 'client_marker_offset', 0)
            if size < offset:
                offset = 0                                   # a new client attempt began the file again
            if size == offset:
                return
            with open(path, 'rb') as handle:
                handle.seek(max(offset, size - CLIENT_MARKER_READ_BYTES))
                data = handle.read(CLIENT_MARKER_READ_BYTES)
            end = data.rfind(b'\n')
            if end < 0:
                return
            self.client_marker_offset = max(offset, size - CLIENT_MARKER_READ_BYTES) + end + 1
            lines = [text[:160] for text in data[:end].decode('utf-8', 'replace').splitlines()
                     if text.startswith(CLIENT_MARKER_PREFIXES)]
            if not lines:
                return
            skipped = max(0, len(lines) - CLIENT_MARKER_LINES)
            self.ctx.event('client_markers', format=1, session_id=self.owner.args.session_id, is_success_proof=False,
                           lines=lines[-CLIENT_MARKER_LINES:], earlier_lines_not_shown=skipped)
        except (OSError, AttributeError, TypeError, ValueError):
            pass

    def tick_priorities(self, now):
        """A few read-only samples in play: does Wine run the client at a higher nice?"""
        report = (getattr(self, 'zoning_report', None) or {}).get('wine_priorities')
        if report is None or len(report['samples']) >= PRIORITY_SAMPLES or now < self.priority_next:
            return
        self.priority_next = now + PRIORITY_INTERVAL_SECONDS
        try:
            sample = scheduler.wine_priority_snapshot()
        except (OSError, base.DiagnosticError) as error:
            sample = {'error_type': type(error).__name__, 'error': str(error)[:200]}
        sample.update(utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                      active_map_id=self.active_map_id, resident_maps=sorted(self.maps))
        report['samples'].append(sample)

    def tick_loading_priorities(self, now):
        """The same sample while a zone server loads and the character is not in the world yet:
        which core the MapServer's main thread last ran on and how much CPU it has used."""
        report = (getattr(self, 'zoning_report', None) or {}).get('wine_priorities')
        if (report is None or not self.maps or self.creation_report.get('connected_on_atlas')
                or len(report['loading_samples']) >= LOADING_PRIORITY_SAMPLES
                or now < getattr(self, 'loading_priority_next', 0)):
            return
        self.loading_priority_next = now + LOADING_PRIORITY_INTERVAL_SECONDS
        try:
            sample = scheduler.wine_priority_snapshot()
        except (OSError, base.DiagnosticError) as error:
            sample = {'error_type': type(error).__name__, 'error': str(error)[:200]}
        sample.update(utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), zone_servers=sorted(self.maps))
        report['loading_samples'].append(sample)

    # Background start of the next zone ------------------------------------
    def prestart_eligible(self):
        return (self.pending is None and self.active_map_id == 1 and self.monorail_enabled()
                and PRESTART_MAP_ID not in self.maps and len(self.maps) == 1
                and getattr(self, 'kings_row_prepared', None) is None)

    def start_background_prestart(self, now):
        """Run the King's Row Python preparation on a low-priority thread.

        The thread's ctx.check also honours a private stop flag, and its
        'stage' progress events are dropped so the foreground stage and the
        Android overlay stay on the live session. Other events are serialized.
        """
        report = self.zoning_report['background_prestart']
        state = {'phase': 'preparing', 'started_monotonic': now, 'cancel': False, 'error': None,
                 'thread': None}
        original_check, original_event, lock = self.ctx.check, self.ctx.event, threading.Lock()

        def check():
            original_check()
            if threading.current_thread() is state['thread'] and state['cancel']:
                raise base.Cancelled("Background King's Row preparation stopped")

        def event(kind, **fields):
            if threading.current_thread() is state['thread'] and kind == 'stage':
                return
            with lock:
                original_event(kind, **fields)

        def run():
            try:
                try:
                    os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), PRESTART_THREAD_NICE)
                    report['preparation_thread_niced'] = True
                except (AttributeError, OSError):
                    report['preparation_thread_niced'] = False
                self.prepare_kings_row_runtime()
            except BaseException as error:   # reported by the supervisor thread
                state['error'] = error
            finally:
                state['finished_monotonic'] = time.monotonic()

        self.ctx.check, self.ctx.event = check, event
        state['thread'] = threading.Thread(target=run, name='kings-row-prestart', daemon=True)
        self.prestart = state
        self.prestart_timing = self.begin_startup_timing('background_prestart', map_id=PRESTART_MAP_ID,
                                                         now=now, utc_ms=int(time.time() * 1000))
        report.update(status='preparing', started_utc_ms=int(time.time() * 1000))
        state['thread'].start()

    def wait_background_prestart(self):
        """A zoning request during background preparation waits for, then reuses, its result."""
        state = getattr(self, 'prestart', None)
        if state is None or state['thread'] is None or state['phase'] != 'preparing':
            return
        while state['thread'].is_alive():
            state['thread'].join(.25)
            self.ctx.check()
        self.zoning_report['background_prestart']['joined_by_zoning_request'] = True
        if state['error'] is not None:
            raise state['error']

    def discard_prestarted_map(self, failure):
        owned = self.maps.pop(PRESTART_MAP_ID, None)
        report = self.zoning_report['background_prestart']
        report.update(status='failed', failure_phase='native_loading',
                      failure=str(failure)[:300], failure_type=type(failure).__name__)
        if owned is None:
            return
        self._stop_and_follow('zone', PRESTART_MAP_ID, owned, 'prestart_failed')          # 14.0.15: tracked
        path = owned['progress_path']
        if path.exists() or path.is_symlink():
            # A later cold zoning spawn requires a fresh progress file.
            path.rename(path.with_name(path.name + '.prestart-failed'))

    # Idle priority for resident maps --------------------------------------
    def idle_token(self):
        """Only a requested idle policy adds a launch token; the default launch is unchanged."""
        report = getattr(self, 'zoning_report', {}).get('idle_resident_maps')
        if not isinstance(report, dict) or report.get('requested') is not True:
            return None
        token = secrets.token_hex(32)
        self.ctx.secrets.append(token)
        return token

    def idle_lower(self, map_id, reason):
        """Weight a ready resident map the player is not on; never fails zoning."""
        report = self.zoning_report.get('idle_resident_maps')
        owned = self.maps.get(map_id)
        if (not isinstance(report, dict) or report.get('requested') is not True or owned is None or map_id == self.active_map_id
                or owned.get('idle') is not None or not owned.get('idle_token')
                or len(report['periods']) >= 16):
            return
        period = {'map_id': map_id, 'reason': reason, 'lowered_utc_ms': int(time.time() * 1000)}
        report['periods'].append(period)
        try:
            idle = scheduler.PreparationScheduler(self.owner, map_id, probe=self.idle_capability,
                token=owned['idle_token'], environment_name=scheduler.IDLE_ENVIRONMENT,
                increment=scheduler.IDLE_NICE_INCREMENT, policy='idle_resident_plus_10_nice',
                sample_limit=scheduler.IDLE_SAMPLE_LIMIT)
            self.idle_capability = idle.capability
            period['scheduler'] = idle.report
            owned['idle'] = idle
            idle.sample()
            period['changed_threads'] = idle.report['changed_threads']
        except (base.DiagnosticError, OSError, ValueError) as failure:
            period.update(status='lower_failed', failure=str(failure)[:300], failure_type=type(failure).__name__)

    def idle_restore(self, map_id, reason):
        """Restore before the player returns (or cleanup); a failure is reported, not hidden."""
        owned = self.maps.get(map_id)
        idle = None if owned is None else owned.get('idle')
        if idle is None:
            return True
        owned['idle'] = None
        period = next((row for row in reversed(self.zoning_report.get('idle_resident_maps', {}).get('periods', []))
                       if row.get('map_id') == map_id and 'restored_utc_ms' not in row), {})
        try:
            idle.restore()
            period.update(status='restored', restored_utc_ms=int(time.time() * 1000), restore_reason=reason,
                          restored_threads=idle.report['restored_threads'])
            return True
        except (base.DiagnosticError, OSError, ValueError) as failure:
            period.update(status='restore_failed', restored_utc_ms=int(time.time() * 1000), restore_reason=reason,
                          failure=str(failure)[:300], failure_type=type(failure).__name__)
            return False

    def tick_idle(self):
        for map_id, owned in list(self.maps.items()):
            idle = owned.get('idle')
            if idle is None:
                continue
            if map_id == self.active_map_id:
                self.idle_restore(map_id, 'became_active')
                continue
            try:
                idle.sample()   # bounded: every 5 s, discovers new threads every 15 s
            except (base.DiagnosticError, OSError, ValueError):
                self.idle_restore(map_id, 'observation_error')

    def restore_idle_maps(self, reason):
        return all([self.idle_restore(map_id, reason) for map_id in list(self.maps)])

    def tick_prestart(self, now):
        report = self.zoning_report.get('background_prestart')
        if not isinstance(report, dict) or report.get('requested') is not True:
            return
        state = getattr(self, 'prestart', None)
        try:
            if state is None:
                if report['status'] != 'not_started' or not self.prestart_eligible():
                    return
                eligible = report.setdefault('eligible_monotonic', now + PRESTART_DELAY_SECONDS)
                if now < eligible:
                    return
                available = available_memory_mib()
                report.update(available_memory_mib_at_start=available,
                              minimum_available_memory_mib=PRESTART_MIN_AVAILABLE_MIB)
                if available is None or available < PRESTART_MIN_AVAILABLE_MIB:
                    report['status'] = 'skipped_low_memory'
                    return
                self.start_background_prestart(now)
                return
            if state['phase'] == 'preparing':
                if state['thread'].is_alive():
                    return
                state['phase'] = 'prepared'
                report['preparation_seconds'] = round(state.get('finished_monotonic', now) - state['started_monotonic'], 3)
                if state['error'] is not None:
                    if isinstance(state['error'], base.Cancelled) and self.ctx.cancelled():
                        raise state['error']
                    state['phase'] = 'done'
                    report.update(status='failed', failure_phase='preparing', failure=str(state['error'])[:300],
                                  failure_type=type(state['error']).__name__)
                    return
            if state['phase'] == 'prepared':
                if self.pending is not None or PRESTART_MAP_ID in self.maps or self.active_map_id != 1:
                    state['phase'] = 'done'
                    report['status'] = 'prepared_then_used_by_zoning'
                    return
                self._spawn_map(PRESTART_MAP_ID)   # reuses the prepared runtime
                self.maps[PRESTART_MAP_ID]['prestarted'] = True
                self.mark_startup_timing(self.prestart_timing, 'map_spawn_requested')
                state.update(phase='loading', next_observation=now + PRESTART_OBSERVE_SECONDS)
                report.update(status='native_loading', native_spawn_seconds=round(now - state['started_monotonic'], 3))
                return
            if state['phase'] == 'loading':
                owned = self.maps.get(PRESTART_MAP_ID)
                if owned is None or self.pending is not None:
                    state['phase'] = 'done'
                    report['status'] = 'loading_handed_to_zoning'
                    return
                if now < state['next_observation']:
                    return
                state['next_observation'] = now + PRESTART_OBSERVE_SECONDS
                try:
                    current = self._map_progress(PRESTART_MAP_ID)
                except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
                    state['phase'] = 'done'
                    self.discard_prestarted_map(failure)
                    return
                if self.live_progress(current):
                    owned['native_ticking'] = True
                    self.mark_startup_timing(self.prestart_timing, 'first_completed_tick_observed')
                    state['phase'] = 'done'
                    report.update(status='native_ticking',
                                  native_ticking_seconds=round(now - state['started_monotonic'], 3))
                    self.idle_lower(PRESTART_MAP_ID, 'prestarted_ready')
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
            # Background work never disables foreground zoning.
            if state is not None:
                state['phase'] = 'done'
            report.update(status='failed', failure=str(failure)[:300], failure_type=type(failure).__name__)

    def stop_background_prestart(self, timeout=PRESTART_JOIN_SECONDS):
        """Cleanup stops and joins the preparation thread before any cache return."""
        state = getattr(self, 'prestart', None)
        if state is None or state['thread'] is None:
            return True
        state['cancel'] = True
        state['thread'].join(timeout)
        alive = state['thread'].is_alive()
        self.zoning_report['background_prestart'].update(stopped_for_cleanup=True, thread_joined=not alive)
        if alive and hasattr(self, 'kings_row_data_cache'):
            # Never return a data tree another thread may still be writing.
            del self.kings_row_data_cache
        return not alive

    def cleanup_config(self):
        # The preparation thread starts no processes; join it before the
        # inherited cache return so no tree is returned while being written.
        self.stop_background_prestart()
        self.stop_tick_probe()
        self.stop_wait_sampler()
        path = getattr(self.owner, 'armport_fps_cap_file', None)
        if getattr(self, 'frame_cap', None) is not None:
            self.frame_cap.close()
        if getattr(self, 'station_fps_cap', None) is not None and path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self.restore_idle_maps('cleanup')
        if getattr(self, 'spare', None) is not None:
            self._drop_spare('session_end')
        super().cleanup_config()

    def map_startup_timing(self, map_id):
        row = getattr(self, 'prestart_timing', None)
        if row is not None and self.pending is None and map_id == PRESTART_MAP_ID:
            return row
        # A trip's start has its own row; the first zone's start keeps the initial one.
        row = getattr(self, 'stock_spawn_timing', None)
        if row is not None and self.pending is None:
            row['map_id'] = map_id
            return row
        return super().map_startup_timing(map_id)

    def monorail_enabled(self):
        """The station queue; off when the game's own zone travel is active."""
        return getattr(self, 'monorail_qualified', False) is True and not self.stock_travel_active()

    def session_map_options(self):
        """The game's own zone travel: the loading screen comes at once (owner, 2026-11-05).

        The stock MapServer defaults to a two-stage transfer (dbmapxfer.c,
        s_UseTwoStageMapXfer): the hero stays in the world, targetable, until the
        destination has started, which takes minutes here. -notwostagemapxfer
        (svr_init.c) sends SERVER_MAP_XFER_WAIT immediately: frozen,
        untargetable, invincible, loading screen; then the transfer completes
        when the DbServer reports the destination ready, or is undone.
        """
        return ['-notwostagemapxfer'] if self.stock_travel_active() else []

    def stock_travel_active(self):
        """COH_STOCK_TRAVEL=1 with the external-maps DbServer layer installed."""
        stock = getattr(self, 'stock', None)
        layer = (getattr(self, 'manual_atlas_startup', None) or {}).get('external_maps')
        return isinstance(stock, dict) and stock['requested'] is True and layer is not None

    def capture_baseline(self):
        # The inherited baseline checks the complete accepted identity and
        # selected SQL rows before character_position selects the saved map.
        # This event is observational: it cannot authorize relocation or login.
        super().capture_baseline()
        saved = self.active_map_id
        require(saved == getattr(self, 'startup_saved_map_id', saved),
                'Saved destination changed during startup; preserve data and export')
        self.startup_saved_map_id = saved
        dynamic = self.dynamic_initial_requested()
        if dynamic:
            # No zone server before Enter Game: the saved zone is started when
            # the DbServer asks for it, and only that zone is admitted.
            require(self.zone_tree_for(saved) is not None,
                    character.CHARACTER + ' is saved in ' + zone_name(saved) + ', which this runtime cannot start; '
                    'preserve data and export')
            self.monorail_requires_reopen = False
            self.begin_initial_zone(saved)
        else:
            prepared = getattr(self, 'startup_preparation_map_id', self.active_map_id)
            require(self.active_map_id == prepared,
                    'Saved destination changed during startup; preserve data and export')
        destination = MAPS[saved]
        port = None if dynamic else destination['port']
        position = self.creation_report['baseline']['saved_position']
        self.zoning_report['saved_startup'] = {
            'map_id': saved, 'name': destination['name'],
            'world': destination['world'], 'port': port,
            'saved_position': dict(position), 'authority': 'preserved_postgresql_ents_staticmapid',
            'sql_game_mutations_performed': False, 'native_ready_verified': False,
            'character_world_entry_verified': False}
        if dynamic:
            self.zoning_report['saved_startup']['dynamic_start'] = self.initial_zone
        self.ctx.event('saved_character_destination', session_id=self.owner.args.session_id,
            character_id=self.CHARACTER_ID, auth_id=self.baseline_snapshot['identity']['authid'],
            name=character.CHARACTER, account=character.ACCOUNT, map_id=saved,
            map_name=destination['name'], world=destination['world'], port=port,
            existing_character_verified=True, saved_location_verified=True,
            sql_game_mutations_performed=False, dynamic_start=dynamic,
            hero_count=len(getattr(self, 'hero_baselines', None) or [None]))
        self.persist_startup_observation()

    def use_hero_baseline(self, identifier, *, chosen=False, switched=False, entered_map_id=None):
        if switched:
            # 14.0.4: the zone is settled by switch_hero (an arrival like a trip's); the launch's records stay.
            # 14.0.5: the hero's own zone goes with it (the check of its saved zone is against the zone it
            # entered, not the one the hero that was left is in).
            return super().use_hero_baseline(identifier, chosen=True, switched=True, entered_map_id=entered_map_id)
        if chosen:
            self.enter_chosen_zone(entered_map_id)
        entry = super().use_hero_baseline(identifier, chosen=chosen)
        if chosen:
            # The zone is the one the game asked for and this hero entered; the records of the
            # launch's expected hero now describe the chosen one.
            saved = entry['saved_position']['staticmapid']
            self.startup_saved_map_id = saved
            self.zoning_report['saved_destination_map_id'] = saved
            startup = self.zoning_report.get('saved_startup')
            if startup is not None:
                startup.update(map_id=saved, name=zone_name(saved), world=MAPS[saved]['world'],
                               saved_position=dict(entry['saved_position']),
                               hero_chosen_in_the_character_list=True)
            initial = self.dynamic_initial()
            if initial is not None:
                initial['expected_map_id'] = saved
        return entry

    def entered_heroes(self):
        """(name, map) of each resume line of the owned zone servers since this session's first zone launch."""
        maps = list(getattr(self, 'maps', {}).items())
        floor = min([owned.get('launch_utc_ms', 0) - 999 for _, owned in maps if type(owned.get('launch_utc_ms')) is int]
                    or [getattr(self, 'ready_floor_ms', 0)])
        heroes = []
        for map_id, owned in maps:
            try:
                heroes.extend((name, map_id) for name in console_ready_names(owned['process'].output, floor))
            except (KeyError, AttributeError, TypeError, ValueError):
                continue
        now = time.monotonic()
        if not heroes and self.map_process is not None and now >= getattr(self, 'entity_names_next', 0):
            # Zone servers without the console line: the stock entity log (60-90 s later), read
            # at most twice a minute here (the ordinary inspection reads it for the expected hero).
            self.entity_names_next = now + 30
            logs, now_ms = self.current_logs(), int(time.time() * 1000)
            for map_id, owned in maps:
                if supported(map_id):
                    heroes.extend((name, map_id) for name in entity_ready_names(logs, map_id, floor, now_ms))
        return heroes

    def enter_chosen_zone(self, map_id):
        """The chosen hero resumed on another owned zone server than the one the launch made active.

        That happens when the expected hero's zone, started beside the client, was already
        loaded: the game then started the chosen hero's zone like a trip's destination.
        """
        if map_id is None or map_id == self.active_map_id:
            return
        owned = self.maps.get(map_id)
        require(owned is not None and owned.get('ready') is True and not self.creation_report.get('connected_on_atlas'),
                'The hero entered a zone this session did not start; preserve data and export')
        previous = self.active_map_id
        self._activate(map_id)
        owned['last_occupied'] = time.monotonic()
        self.ready_floor_ms = owned['launch_utc_ms'] - 999
        initial = self.dynamic_initial()
        if initial is not None:
            initial.update(map_id=map_id, map_name=zone_name(map_id), left_loaded_zone_map_id=previous)
        # 14.0.12 (second review, Thor 14.0.11): the zone started beside the client was the hero's
        # the launch expected (Skyway City); the player entered with another (Nova Praetoria), and
        # the unused server stayed loaded, 1.7 GB, until the spare's cleanup two minutes later.
        # The game never asked for it and nobody is in it: it goes now, unless the owner keeps a
        # zone left behind. A request for it later starts it like any zone (from the spare).
        try:
            left = self.maps.get(previous)
            if (left is not None and left.get('early') is True and left.get('early_requested_monotonic') is None
                    and previous not in self.stock_starts and not getattr(self, 'keep_previous_zone', False)
                    and hasattr(self, 'stock')):
                stopped = self._evict_map(previous, 'the_player_chose_a_hero_in_another_zone')
                if initial is not None:
                    initial['unused_early_zone_stopped'] = bool(stopped)
        except (base.DiagnosticError, OSError, KeyError, AttributeError, TypeError):
            pass

    def created_hero_supported(self):
        return self.dynamic_initial() is not None and self.stock_travel_active()

    def adopt_created_hero(self, identity, inventory, entered_map_id=None):
        """The player made a hero in the game's character list: this session becomes its creation.

        The game started the new hero's starting zone and the hero entered it. From here the
        session proves what a creation proves (the new row, its committed rows at save, every
        other hero's identity unchanged); nothing of a reopen is claimed for it.
        """
        initial = self.dynamic_initial()
        require(initial is not None and self.created_hero_supported() and not self.creation_report.get('connected_on_atlas'),
                'More than one character exists; preserve all characters and export the report')
        require(sorted(self.baseline + [identity], key=lambda row: row['containerid']) == inventory,
                'Existing character identities changed or unexpected characters were created')
        self.enter_chosen_zone(entered_map_id)
        initial['map_id'] = self.active_map_id
        self.CHARACTER_ID = identity['containerid']
        self.creation_report['name'] = character.bind_hero(identity.get('name'), identity['containerid'], replace=True)
        self.created_in_session = True
        for key in LocalCharacterZoningCreationServer.REOPEN_FIELDS:
            self.creation_report.pop(key, None)
        for key in ('baseline', 'before_login_count', 'enhancement_baseline', 'stock_power_lifecycle_before_login'):
            self.creation_report.pop(key, None)
        self.baseline_enhancements = None
        self.creation_report.update(created_in_session=True, operation='hero_created_in_the_character_list',
                                    saved_heroes_at_start=len(self.baseline))
        initial['expected_map_id'] = None
        self.zoning_report['scope'] = 'stock_travel_hero_created_in_the_character_list'
        # The same object, now with a creation's checks (the class only overrides methods).
        self.__class__ = LocalCharacterZoningCreatedHeroServer

    def dynamic_initial_requested(self):
        """No zone server before Enter Game (the game's own travel, ARM64 client).

        The character reaches its zone the way the game itself does it: at
        Enter Game the DbServer finds the character's static map not running
        and asks for it (handleChoosePlayer -> setNewMap -> startMapIfStatic;
        a new character's starting zone comes from determineStartMapId: Atlas
        Park, Mercy Island, Nova Praetoria or a tutorial). The supervisor starts
        it like any trip, and the client waits up to 900 s for the answer
        (patch 0126). Thor 0.13.57: starting King's Row while the client
        started ended with Android's low-memory killer closing the app; 0.13.58
        started Atlas Park first (owner, 2026-11-07: no Atlas Park unless the
        character is there). The zone now starts while the client waits at its
        character list, like the destination of a trip.
        """
        return (getattr(self, 'stock', {}).get('requested') is True
                and os.environ.get('COH_CLIENT_ARCH', 'x86') == 'arm64')

    def begin_initial_zone(self, expected):
        """The record of the first zone; expected is the saved map (None: a new character)."""
        if self.initial_zone is None:
            self.initial_zone = {'format': 2, 'policy': DYNAMIC_INITIAL_POLICY,
                'expected_map_id': expected, 'map_id': expected, 'zone_servers_before_enter_game': 0,
                'requested': False, 'started': False, 'ready': False, 'activated': False,
                'attempts': [], 'refused_requests': [], 'sql_game_mutations_performed': False,
                'available_memory_mib_at_baseline': available_memory_mib()}
            self.zoning_report['initial_zone'] = self.initial_zone
        require(self.initial_zone['expected_map_id'] == expected,
                'Saved destination changed during startup; preserve data and export')
        return self.initial_zone

    def dynamic_initial(self):
        value = getattr(self, 'initial_zone', None)
        return value if isinstance(value, dict) else None

    def initial_zone_pending(self):
        initial = self.dynamic_initial()
        return (initial is not None and initial['activated'] is not True
                and not self.creation_report.get('connected_on_atlas'))

    def admit_zone_request(self, map_id):
        """Before the character first enters the world, only its own zone may start.

        The DbServer asks for the saved zone at Enter Game (or a new character's
        starting zone). Any other request then, or a second one while the first
        is starting, is refused: the game reports that the map failed and the
        character stays at the character list. Nothing is moved.
        """
        initial = self.dynamic_initial()
        if initial is None or self.creation_report.get('connected_on_atlas'):
            return None
        if initial['activated'] is True:
            # The expected hero's zone, started beside the client, is loaded and nobody is in it
            # yet. 0.13.87: the player may still enter with another hero; only such a hero's own
            # zone starts beside it (enter_chosen_zone makes it the session's zone when the hero
            # resumes there).
            expected = initial['expected_map_id']
            if expected is None or same_zone(map_id, expected):
                return None
            choice = self.other_hero_zone(map_id)
            if choice is None:
                initial['refused_requests'].append({'map_id': map_id, 'reason': 'not_the_saved_zone',
                                                    'utc_ms': int(time.time() * 1000)})
                del initial['refused_requests'][:-8]
                return 'not_the_saved_zone'
            initial.setdefault('launch_expected_map_id', expected)
            initial.update(zone_choice=choice, chosen_zone_map_id=map_id)
            return None
        reason = choice = None
        expected = initial['expected_map_id']
        others = [other for other in self.maps if other != map_id]
        different = expected is not None and not same_zone(map_id, expected)
        # 0.13.87: the player may enter with another saved hero, or with one made in the character
        # list. Only such a hero's own zone starts (other_hero_zone); anything else stays refused.
        # The expected hero's zone, started beside the client and never asked for, makes way.
        if others:
            if different and self.early_zone_unrequested(others):
                choice = self.other_hero_zone(map_id)
            if choice is None:
                reason = 'initial_zone_already_starting'
            else:
                self.stop_unrequested_early_zone(map_id)
        elif different:
            choice = self.other_hero_zone(map_id)
            if choice is None:
                reason = 'not_the_saved_zone'
        if reason is None and choice is not None:
            initial.setdefault('launch_expected_map_id', expected)
            initial.update(expected_map_id=map_id, map_id=map_id, zone_choice=choice)
        if reason is not None:
            initial['refused_requests'].append({'map_id': map_id, 'reason': reason,
                                                'utc_ms': int(time.time() * 1000)})
            del initial['refused_requests'][:-8]
        return reason

    def other_hero_zone(self, map_id):
        """Why the game may ask for a zone other than the expected hero's, or None.

        'another_saved_hero': a hero read before login is saved there. 'new_hero': the account
        has a row that was not there at the start (the DbServer writes it at Enter Game, before
        it asks for the zone) whose start zone this is. The row can be a moment behind the
        request, so it is looked for up to NEW_HERO_ROW_SECONDS.
        """
        baselines = getattr(self, 'hero_baselines', None)
        if baselines is None:
            return None
        if any(same_zone(map_id, entry['saved_position'].get('staticmapid')) for entry in baselines.values()
               if type(entry['saved_position'].get('staticmapid')) is int):
            return 'another_saved_hero'
        if not self.created_hero_supported():
            return None
        known = {row['containerid'] for row in self.baseline}
        deadline = time.monotonic() + NEW_HERO_ROW_SECONDS
        while True:
            try:
                rows = self.sql_rows('ents', ('containerid', 'authname', 'staticmapid'), ('containerid',))
            except base.Cancelled:
                raise
            except (base.DiagnosticError, OSError, ValueError):
                rows = []
            created = [row for row in rows if type(row) is dict and row.get('containerid') not in known
                       and row.get('authname') == character.ACCOUNT]
            if len(created) == 1 and type(created[0].get('staticmapid')) is int:
                return 'new_hero' if same_zone(map_id, created[0]['staticmapid']) else None
            if created or time.monotonic() >= deadline:
                return None
            time.sleep(0.5)

    def early_zone_unrequested(self, others):
        """Whether the only other zone server is the one started beside the client that the game never asked for."""
        initial = self.dynamic_initial()
        record = None if initial is None else initial.get('early_start')
        if record is None or record.get('started') is not True or record.get('ended') is True or len(others) != 1:
            return False
        owned = self.maps.get(record['map_id'])
        return (others[0] == record['map_id'] and owned is not None and owned.get('early') is True
                and owned.get('early_requested_monotonic') is None)

    def stop_unrequested_early_zone(self, requested_map_id):
        """The zone started beside the client was the expected hero's; the game asked for another hero's.

        It is stopped only if the game never asked for it. One zone loads at a time before the
        first connection (0.13.57: two beside the client ended with Android closing the app).
        """
        initial = self.dynamic_initial()
        record = None if initial is None else initial.get('early_start')
        if record is None or record.get('started') is not True or record.get('ended') is True:
            return False
        map_id = record['map_id']
        owned = self.maps.get(map_id)
        if (owned is None or owned.get('early') is not True or owned.get('early_requested_monotonic') is not None
                or same_zone(map_id, requested_map_id)):
            return False
        self.maps.pop(map_id, None)
        # 14.0.13 (review of 14.0.12): this server was marked ended while its process could still be
        # alive, so the chosen hero's zone started beside it unseen. It is followed to its exit like
        # every stopped zone, also when the request raises; the chosen zone's start waits for it.
        self._stop_and_follow('zone', map_id, owned, 'the_player_chose_a_hero_in_another_zone')
        path = owned['progress_path']
        if path.exists() or path.is_symlink():
            path.rename(path.with_name(path.name + '.early-stopped'))
        if self.map_process is owned['process']:
            self.map_process = None
        record.update(ended=True, stopped_for_map_id=requested_map_id, was_ready=owned.get('ready') is True,
                      stopped_reason='the_player_chose_a_hero_in_another_zone',
                      stopped_utc_ms=int(time.time() * 1000))
        initial['zone_servers_before_enter_game'] = 0
        return True

    def initial_zone_wait_seconds(self, now=None):
        """Seconds spent waiting for the first zone after the game asked for it (bounded)."""
        initial = self.dynamic_initial()
        if initial is None:
            return 0
        now = time.monotonic() if now is None else now
        total = 0.0
        for attempt in initial['attempts']:
            started = attempt.get('started_monotonic')
            if type(started) in (int, float):
                ended = attempt.get('ended_monotonic', now)
                total += max(0.0, min(ended, now) - started)
        return min(total, 2 * zone_travel.START_SECONDS)

    def tick_dynamic_initial(self):
        """Before the first connection, follow the zone the DbServer asked for and activate it."""
        initial = self.dynamic_initial()
        if initial is None or not self.initial_zone_pending():
            return
        now, now_ms = time.monotonic(), int(time.time() * 1000)
        attempts = initial['attempts']
        if attempts and 'ended_monotonic' not in attempts[-1] and attempts[-1]['map_id'] not in self.maps:
            # The start failed or ran out of time; the game told the client.
            attempts[-1].update(ended_monotonic=now, ended_utc_ms=now_ms, outcome='not_ready')
            self.initial_zone_event('not_ready', attempts[-1]['map_id'])
        target = next((map_id for map_id, owned in self.maps.items()
                       if owned.get('stock') or owned.get('early')), None)
        if target is None:
            return
        owned = self.maps[target]
        early = owned.get('early') is True
        asked = owned.get('early_requested_monotonic')
        if early and asked is None and owned.get('ready') is not True:
            # Loading beside the client; the game has not asked for it yet.
            return
        require(initial['expected_map_id'] is None or same_zone(target, initial['expected_map_id']),
                'The game started ' + zone_name(target) + ' for ' + character.character_label() + ', not the saved '
                + zone_name(initial['expected_map_id']) + '; nothing was moved; export this report')
        launch = [target, owned.get('cookie'), owned.get('launch_utc_ms')]
        if attempts and 'ended_monotonic' not in attempts[-1] and attempts[-1]['launch'] != launch:
            attempts[-1].update(ended_monotonic=now, ended_utc_ms=now_ms, outcome='replaced')
        if not attempts or 'ended_monotonic' in attempts[-1]:
            row = self._latest_stock_start(target)
            # The wait counts from the game's request: the zone's preparation came first.
            # An early start is waited for only from the moment the game asked (if it has).
            waited_from = ((now if asked is None else asked) if early else
                           owned.get('stock_started_monotonic', owned.get('launch_monotonic', now)))
            attempts.append({'map_id': target, 'launch': launch, 'launch_utc_ms': owned.get('launch_utc_ms'),
                             'started_monotonic': waited_from,
                             'requested_utc_ms': (owned.get('early_requested_utc_ms') if early
                                                  else None if row is None else row.get('requested_utc_ms'))})
            del attempts[:-8]
            initial.update(requested=not early or asked is not None, started=True, map_id=target,
                           map_name=zone_name(target), started_utc_ms=owned.get('launch_utc_ms'))
            self.report['mapserver_started'] = self.ctx.report['mapserver_started'] = True
        if owned.get('ready') is not True:
            return
        self._activate(target)
        owned['last_occupied'] = now
        # The character's CLIENT_READY on this zone's route comes after its launch.
        self.ready_floor_ms = owned['launch_utc_ms'] - 999
        attempts[-1].update(ended_monotonic=now, ended_utc_ms=now_ms, outcome='ready')
        initial.update(ready=True, activated=True, activated_utc_ms=now_ms,
                       zone_servers_at_ready=sorted(self.maps),
                       available_memory_mib_at_ready=available_memory_mib())
        row = self._latest_stock_start(target)
        if row is not None:
            row['initial_login'] = True
            initial['request_to_ready_ms'] = (now_ms - row['requested_utc_ms']
                                              if type(row.get('requested_utc_ms')) is int else None)
        timing = getattr(self, 'initial_startup_timing', None)
        if timing is not None:
            timing.update(map_id=target, initial_zone_started_by_dbserver_request=True)
            self.mark_startup_timing(timing, 'map_ready_observed', now=now, utc_ms=now_ms)
        self.creation_report['map_ready'] = True
        startup = self.zoning_report.get('saved_startup')
        if startup is not None:
            startup.update(native_ready_verified=True, native_maps_started=sorted(self.maps))
        self.initial_zone_event('ready', target, key='ready_early' if early and asked is None else None)
        self.sample_startup_observation(force=True)

    INITIAL_ZONE_MESSAGES = {
        'starting': 'Starting {zone} for {who}. The game screen can stay still for a few minutes until it is ready.',
        'ready': '{zone} is ready; {who} is entering it.',
        'ready_early': '{zone} is ready for {who}; Enter Game goes straight in.',
        'early_failed': '{zone} could not be started ahead of time ({reason}); it starts at Enter Game instead.',
        'not_ready': '{zone} did not start in time and the game reported it. Press Enter Game again, or export the report.',
        'failed': '{zone} could not be started ({reason}). The game reported it and nothing was moved; '
                  'export this report.',
        # 0.13.61: the DbServer keeps a new character whose first zone failed
        # (unloaded, not deleted); Resume removes that row so it can be created again.
        'failed_creation': '{zone} could not be started ({reason}). The game reported it; export this report. '
                           'The new character never entered the game: Resume first character creation removes '
                           'it so you can create it again.'}

    def initial_zone_event(self, status, map_id, *, failure=None, key=None):
        """The app shows this while the client waits for the zone (its screen does not move).

        A start that failed is sent as not_ready (the app then clears the
        starting line and returns the wait to the creator) with its reason.
        """
        if key is None:
            key = status if failure is None else 'failed' if getattr(self, 'requires_saved_character', True) else 'failed_creation'
        fields = {} if failure is None else {'failure': failure}
        self.ctx.event('character_initial_zone', format=1, session_id=self.owner.args.session_id, status=status,
                       map_id=map_id, map_name=zone_name(map_id), generated_utc_ms=int(time.time() * 1000),
                       message=self.INITIAL_ZONE_MESSAGES[key].format(zone=zone_name(map_id), reason=failure,
                                                                      who=character.character_label()),
                       **fields)

    def initial_zone_start_failed(self, entry, failure):
        """The first zone's start failed before its server ran (its preparation stopped).

        Thor 0.13.59: a new villain's Mercy Island preparation stopped and the
        report's initial_zone still said nothing had been requested. The game
        already told the client (the start is delinked); nothing was moved, and
        Enter Game may ask again.
        """
        map_id = entry.get('map_id')
        if self.dynamic_initial() is None or not self.initial_zone_pending() or map_id in self.maps:
            return
        initial = self.dynamic_initial()
        now, now_ms = time.monotonic(), int(time.time() * 1000)
        began = getattr(self, 'stock_start_began', None)
        reason = str(failure)[:200]
        attempts = initial['attempts']
        attempts.append({'map_id': map_id, 'launch': [map_id, entry.get('cookie'), None], 'launch_utc_ms': None,
                         'started_monotonic': began if type(began) in (int, float) else now,
                         'requested_utc_ms': entry.get('seen_utc_ms'),
                         'ended_monotonic': now, 'ended_utc_ms': now_ms, 'outcome': 'failed', 'failure': reason})
        del attempts[:-8]
        initial.update(requested=True, map_id=map_id, map_name=zone_name(map_id))
        self.initial_zone_event('not_ready', map_id, failure=reason)

    def _latest_stock_start(self, map_id):
        return next((row for row in reversed(self.stock['starts']) if row['map_id'] == map_id), None)

    def qualify_monorail_preparation(self):
        if 'native_monorail' not in self.map_package:
            return
        monorail_contract.current_receipt(self.map_package_dir / 'MapServer.exe', self.map_package)
        graph = self.creation_report.get('kings_row_beacon_graph', {})
        require(graph.get('verified') is True and graph.get('map_id') == 5,
                'Kings Row native collision/beacon package is not verified')
        self.monorail_qualified = True
        self.creation_report['monorail_enabled'] = True
        self.zoning_report.update(monorail_enabled=True, new_city_asset_coverage=True,
            station_line='ParagonCityMonorail', station_maps=[1, 5],
            readiness_transport='immediate_owned_native_console')

    def initial_map_preparation(self):
        # The persistent cluster is already open and eligibility checked. Bind
        # its full identity and saved position before deciding which expensive
        # native world provider to prepare; no SQL writes or default relocation.
        self.qualify_monorail_preparation()
        self.capture_baseline()
        # None: no zone is prepared before Enter Game (the DbServer asks for it).
        self.startup_preparation_map_id = None if self.dynamic_initial() is not None else self.active_map_id
        return self.startup_preparation_map_id

    def prepare_runtime(self):
        super().prepare_runtime()
        self.qualify_monorail_preparation()

    def monorail_environment(self, map_id):
        return {monorail_events.ENVIRONMENT: self.owner.args.session_id,
            monorail_events.REPLY_ENVIRONMENT: base.windows_path(
                self.runtime / ('monorail-' + str(map_id) + '-reply.txt'))}

    def map_native_events(self, map_id):
        owned = self.maps[map_id]
        current = self._map_progress(map_id)
        if not self.live_progress(current):
            return []
        values = monorail_events.records(monorail_events.console_events(owned), session=self.owner.args.session_id,
            progress=current, launch_utc_ms=owned['launch_utc_ms'], now_utc_ms=int(time.time()*1000),
            db_id=self.creation_report['character_id'], auth_id=self.auth_id, map_id=map_id)
        self.zoning_report.setdefault('native_event_observations', {})[str(map_id)] = {
            'event_count': len(values), 'latest_event': values[-1] if values else None,
            'console_bytes_scanned': owned.get('monorail_scan_offset', 0),
            'observed_utc_ms': int(time.time()*1000)}
        return values

    def _authorize_station(self, record):
        path = self.runtime / ('monorail-' + str(record['map_id']) + '-reply.txt')
        require(not path.is_symlink(), 'Linked monorail reply refused')
        temporary = path.with_suffix('.pending')
        require(not temporary.exists() and not temporary.is_symlink(), 'Stale monorail reply staging file')
        require(self.pending is not None and self.pending.get('phase') == 'ready'
                and not (self.owner.args.state / 'character-logout.json').exists(),
                'Monorail authorization cancelled for ordinary save')
        self._check_preparation_deadline()
        base.private_write(temporary, monorail_events.reply(record))
        self._check_preparation_deadline()
        # After publishing, native departure can race the next observer tick.
        # Any failure from here is an uncertain handoff and must stop gameplay.
        self.pending['native_authorization_issued'] = True
        os.replace(temporary, path)

    def _observe_station(self, now_ms):
        for record in self.map_native_events(self.active_map_id):
            if record['kind'] not in ('station_request', 'station_departure'):
                continue
            key = (self.active_map_id, record['sequence'])
            seen = getattr(self, 'native_station_seen', {})
            if key in seen:
                require(seen[key] == record['line_sha256'], 'Native station request history changed')
                continue
            self.native_station_seen[key] = record['line_sha256']
            if record['kind'] == 'station_request':
                require(not getattr(self, 'monorail_requires_reopen', False),
                    'After returning from the old Atlas instance, save, Finish and reopen for Kings Row')
                request = dict(format=1, session_id=self.owner.args.session_id,
                    client_pid=self.creation_report['client_pid'], character_id=self.CHARACTER_ID,
                    epoch=self.epoch + 1, action='prepare', from_map_id=self.active_map_id,
                    to_map_id=record['target'], requested_utc_ms=record['utc_ms'])
                # Set these before the first preparing event reaches Android.
                self.station_accepting = record
                try:
                    self._accept_prepare(request, now_ms)
                finally:
                    self.station_accepting = None
            else:
                require(self.pending is not None and self.pending.get('native_station_request_verified')
                    and record['request'] == self.pending['native_request_sequence']
                    and record['pid'] == self.pending['native_station_pid']
                    and record['target'] == self.pending['to_map_id'],
                    'Native station departure does not match prepared request')
                value = dict(format=1, session_id=self.owner.args.session_id,
                    client_pid=self.creation_report['client_pid'], character_id=self.CHARACTER_ID, epoch=self.epoch,
                    action='mapmove', from_map_id=self.active_map_id, to_map_id=record['target'],
                    sent_utc_ms=record['utc_ms'])
                self._accept_delivery(value, now_ms)
                self.pending['delivery']['native_station_departure'] = record

    def character_position(self, *, allow_unassigned_active_map=False, value=None, activate=True, entered_map_id=None):
        # value: the row read before login (capture_baseline reads every saved hero's). activate=False:
        # the player chose this hero in the game, which has already started and entered its zone.
        # entered_map_id (14.0.5): the zone a hero chosen from the character list after another had played
        # resumed on (switch_hero). Until then the session's active zone is still the one of the hero that
        # was left: 14.0.4 compared the new hero's saved zone with that one and ended the session ("The
        # game started Mercy Island for Prima, who is saved in Atlas Park", Thor export 20261210-045439).
        if value is None:
            values = self.sql_rows('ents', ('containerid', 'mapid', 'staticmapid', 'posx', 'posy', 'posz'),
                                   ('containerid',), 'containerid=' + str(self.CHARACTER_ID))
            require(len(values) == 1, 'Zoning character position fields differ')
            value = values[0]
        require(type(value) is dict and set(value) == {'containerid', 'mapid', 'staticmapid', 'posx', 'posy', 'posz'},
                'Zoning character position fields differ')
        if (type(value.get('staticmapid')) is int and value['staticmapid'] not in MAPS
                and value['staticmapid'] in zone_index.ZONES
                and getattr(self, 'zone_asset_document', None) is not None):
            register_zone(value['staticmapid'])   # saved in a zone served by the shared tree
        # 0.13.84: a hero last saved inside a mission (or whose session ended there) has the mission
        # map's id in mapid and the zone they entered from in staticmapid. The DbServer logs such a
        # hero in on the static map (clientcomm.c: findBestMapByBaseId(static_map_id)), so the
        # reopen follows staticmapid; before this the reopen was refused and the hero locked out.
        instance = (type(value['mapid']) is int and type(value['staticmapid']) is int
                    and value['mapid'] != value['staticmapid'] and 0 < value['mapid'] <= MISSION_MAP_ID_LIMIT
                    and value['mapid'] not in zone_index.ZONES and value['mapid'] not in (1, 5, 101))
        inside = (instance and not allow_unassigned_active_map and mission_map(self.active_map_id)
                  and value['mapid'] == self.active_map_id)
        require(type(value['containerid']) is int and value['containerid'] == self.CHARACTER_ID
            and supported(value['staticmapid'])
            and (type(value['mapid']) is int and value['mapid'] == value['staticmapid']
                 or allow_unassigned_active_map and (value['mapid'] is None or instance) or inside)
            and all(type(value[k]) in (int, float) and math.isfinite(value[k]) and abs(value[k]) <= 1000000
                    for k in ('posx', 'posy', 'posz')), 'Saved character is outside the supported local zones')
        require(value['staticmapid'] != 5 or getattr(self, 'monorail_qualified', False) is True,
                'Saved Kings Row character requires the verified monorail/zone package')
        if allow_unassigned_active_map and not activate:
            started = self.active_map_id if entered_map_id is None else entered_map_id
            require(same_zone(started, value['staticmapid']),
                    'The game started ' + zone_name(started) + ' for ' + character.character_label()
                    + ', who is saved in ' + zone_name(value['staticmapid']) + '; nothing was moved; export this report')
        elif allow_unassigned_active_map:
            self.active_map_id = value['staticmapid']
            self._note_zone_visit(self.active_map_id)
            self.monorail_requires_reopen = self.active_map_id == 101
            self.creation_report['map_id'] = self.active_map_id
            self.zoning_report['saved_destination_map_id'] = self.active_map_id
            if instance:
                self.zoning_report['saved_inside_instance_map_id'] = value['mapid']
        elif inside:
            # Saved inside a mission: the next session opens in the zone the hero entered from.
            self.zoning_report['saved_inside_mission'] = {'map_id': value['mapid'],
                                                          'returns_to_map_id': value['staticmapid']}
        else:
            require(value['staticmapid'] == self.active_map_id,
                    'Committed character destination changed during ordinary save')
        return value

    def connected_status(self, sample):
        self._observe_stock_move(sample)
        if sample.get('loaded') and not sample.get('in_map_transfer'):
            require(type(sample.get('map_id')) is int and sample['map_id'] == self.active_map_id
                    and type(sample.get('static_map_id')) is int
                    and (sample['static_map_id'] == self.active_map_id or mission_map(self.active_map_id)),
                    'Character moved outside the verified zoning epoch')
        return connected(sample, self.active_map_id)

    def connection_metadata(self):
        metadata = super().connection_metadata()
        startup = self.zoning_report.get('saved_startup')
        initial = self.dynamic_initial()
        if initial is not None:
            saved = self.creation_report['baseline']['saved_position'].get('staticmapid')
            require(type(saved) is int and same_zone(self.active_map_id, saved),
                    'The game started ' + zone_name(self.active_map_id) + ' for ' + character.character_label()
                    + ', not the saved zone; nothing was moved; export this report')
            self.verify_initial_connection(initial)
            if startup is not None:
                startup['character_world_entry_verified'] = True
        elif startup is not None:
            require(startup['map_id'] == self.active_map_id,
                    'Initial character connection differs from the saved destination')
            startup['character_world_entry_verified'] = True
        return dict(metadata, connected_on_supported_map=True, zoning_enabled=True,
                    monorail_enabled=self.monorail_enabled(),
                    stock_travel=getattr(self, 'stock', {}).get('enabled') is True)

    def verify_initial_connection(self, initial):
        """The first connection is on the zone the game started: the saved zone, or a new character's start."""
        require(initial['activated'] is True and self.active_map_id == initial['map_id']
                and (initial['expected_map_id'] is None or same_zone(self.active_map_id, initial['expected_map_id'])),
                'Initial character connection differs from the zone the game started; preserve data and export')
        initial['connected_map_id'] = self.active_map_id
        initial['connected_utc_ms'] = int(time.time() * 1000)

    def _remember_active(self):
        self.maps[self.active_map_id] = {'process': self.map_process, 'progress_path': self.map_progress_path,
            'previous': self.map_previous, 'launch_utc_ms': self.map_launch_utc_ms, 'ready': True,
            'server_metrics_enabled': getattr(self, 'server_metrics_enabled', False)}
        self.map_launch_history.observe(self.active_map_id, self.maps[self.active_map_id], self.epoch)

    def _activate(self, map_id):
        if self.map_process is not None and self.active_map_id in self.maps:
            self.maps[self.active_map_id]['previous'] = self.map_previous
        self.active_map_id = map_id
        self.active_since_monotonic = time.monotonic()
        self._note_zone_visit(map_id)
        owned = self.maps[map_id]
        self.map_process, self.map_progress_path = owned['process'], owned['progress_path']
        self.map_previous, self.map_launch_utc_ms = owned.get('previous'), owned['launch_utc_ms']
        self.map_progress_next = 0
        self.creation_report['map_id'] = map_id
        self.map_launch_history.observe(map_id, owned, self.epoch)

    def start_map(self):
        if self.dynamic_initial() is not None:
            self.defer_initial_zone()
            return
        if self.active_map_id == 1 and getattr(self, 'overlap_client_initialization', False) is not True:
            original = self.owner.wine_env
            initial_idle_token = self.idle_token()
            if initial_idle_token is not None:
                self.owner.wine_env = dict(original, **{scheduler.IDLE_ENVIRONMENT: initial_idle_token})
            if self.monorail_enabled():
                self.owner.wine_env = dict(self.owner.wine_env, **self.monorail_environment(1))
            try:
                super().start_map()
            finally:
                self.owner.wine_env = original
                if self.map_process is not None:
                    # Capture an actual launch even if inherited readiness
                    # raises. This does not insert it into the ready maps set.
                    self.map_launch_history.observe(1, {'process': self.map_process,
                        'progress_path': getattr(self, 'map_progress_path', None),
                        'launch_utc_ms': getattr(self, 'map_launch_utc_ms', None)}, self.epoch)
            self._remember_active()
            self.maps[self.active_map_id]['idle_token'] = initial_idle_token
        else:
            # Retain the accepted stage identifier while displaying the exact
            # PostgreSQL-selected destination and independently proving it.
            timing = self.map_startup_timing(self.active_map_id)
            self.mark_startup_timing(timing, 'map_baseline_check_started')
            self.ctx.stage('local_atlas_startup')
            target = self.active_map_id
            destination = MAPS[target]
            self.ctx.event('stage', status='running',
                message='Preparing ' + destination['name'] + ' for saved ' + character.CHARACTER,
                map_id=target, map_name=destination['name'], world=destination['world'],
                port=destination['port'])
            baseline = parse_map_status(self.query(['-getstatus', '1', str(target)], 'zoning-reopen-baseline'),
                                        target, allow_missing=True)
            require(baseline.get('not_started') is True, 'Saved destination already has an unowned MapServer')
            timing['baseline_destination_not_started'] = True
            self._spawn_map(target)
            launched = self.maps[target]
            self.creation_report['map_ready'] = False
            self.report['mapserver_started'] = self.ctx.report['mapserver_started'] = True
            started = launched.get('launch_monotonic', time.monotonic())
            self.initial_map_startup = {'map_id': target, 'ready': False,
                'deadline': min(self.ctx.deadline, started + character.MAP_STARTUP_SECONDS),
                'started_monotonic': started, 'next_query': 0, 'next_message': 0, 'next_observation': 0,
                'overlap_enabled': target in (1, 5) and getattr(self, 'overlap_client_initialization', False) is True}
            rows = self.ctx.report.get('stages', [])
            self.initial_map_stage = rows[-1] if rows and rows[-1].get('stage') == 'local_atlas_startup' else None
            if self.initial_map_startup['overlap_enabled']:
                self._activate(target)
                self.ready_floor_ms = self.map_launch_utc_ms - 999
                self.creation_report['startup_overlap'] = {
                    'format': 1, 'policy': 'owned_saved_map_and_client_initialization_v2',
                    'map_id': target, 'native_map_launch_utc_ms': self.map_launch_utc_ms,
                    'native_map_launch_monotonic': started,
                    'client_preparation_overlap_started_monotonic': time.monotonic(),
                    'private_map_preparation_complete': True,
                    'native_map_ready_verified': False, 'client_input_admitted': False,
                    'native_processes_share_mutable_data': False,
                    'initializing_progress_observations': [],
                    'physical_loading_gain_validated': False,
                    'peak_memory_effect_measured': False}
                self.sample_startup_observation(force=True)
                return
            while not self.poll_initial_map_startup():
                time.sleep(.2)
        startup = self.zoning_report.get('saved_startup')
        if startup is not None:
            startup.update(native_ready_verified=True, native_maps_started=sorted(self.maps))
        self.ready_floor_ms = self.map_launch_utc_ms - 999

    def defer_initial_zone(self):
        """No zone server before Enter Game; the DbServer asks for the character's zone then.

        The stage keeps its accepted identifier (the app's stage contract) and
        records that no MapServer was started for it.
        """
        initial = self.dynamic_initial()
        expected = initial['expected_map_id']
        require(self.stock_travel_active() and self.stock.get('enabled') is True,
                (character.CHARACTER + ' is saved in ' + zone_name(expected) + '; starting it' if expected is not None
                 else "Starting the new character's zone") + " needs the game's own zone travel, which this "
                'runtime lacks; preserve data and export')
        self.ctx.stage('local_atlas_startup')
        self.initial_map_startup = None
        self.creation_report['map_ready'] = False
        initial['deferred_utc_ms'] = int(time.time() * 1000)
        startup = self.zoning_report.get('saved_startup')
        if startup is not None:
            startup['native_maps_started'] = []
        if expected is not None:
            message = (zone_name(expected) + ' starts when ' + character.CHARACTER + ' enters the game (Enter Game); '
                       'the game screen can stay still for a few minutes while it loads')
        else:
            message = ("The new character's starting zone starts after the character creator (Enter Game); "
                       'the game screen can stay still for a few minutes while it loads')
        self.ctx.event('stage', status='running', message=message, map_id=expected,
                       map_name=None if expected is None else zone_name(expected))
        self.ctx.passed(map_ready=False, map_id=expected, zone_servers_started=0,
                        initial_zone='started_by_the_game_at_enter_game', policy=DYNAMIC_INITIAL_POLICY)
        self.sample_startup_observation(force=True)

    def start_early_zone(self):
        """Called once, when the client's own inputs are installed and before the client starts.

        Thor 0.13.66: the map stage (local_atlas_startup) runs before the client's install
        steps (client_visual_assets, client_all_zone_assets, client_all_zone_audio), and the
        shared zone tree mirrors the client worktree those steps complete. A zone tree that
        cannot be prepared is latched for the session, so nothing is prepared before them.
        """
        initial = self.dynamic_initial()
        if initial is None or 'early_start' in initial or not self.initial_zone_pending():
            return None
        expected = initial['expected_map_id']
        record = self.begin_early_zone(expected)
        if record['started'] is True:
            startup = self.zoning_report.get('saved_startup')
            if startup is not None:
                startup['native_maps_started'] = [expected]
            self.ctx.event('stage', status='running', map_id=expected, map_name=zone_name(expected),
                           message=zone_name(expected) + ' is starting for ' + character.CHARACTER
                           + ' while the game starts')
            self.sample_startup_observation(force=True)
        return record

    def begin_early_zone(self, expected):
        """Start the saved character's own zone now, beside the client's start (COH_EARLY_ZONE=1).

        Thor 0.13.66: Ralakar's Mercy Island took 113 s to prepare and 227 s to start, all after
        Enter Game, while the client's own start and the login had taken longer than that. The
        zone server registers with the DbServer without a cookie, as a server started by hand
        does (registerDbClient accepts cookie 0 for a static map); a request the game makes
        while it loads is the session's own (external_map_supervisor: session_flow).

        Only the saved zone, only one zone server, and only with enough free memory: 0.13.57
        started a second zone beside the client and Android's low-memory killer closed the app.
        Anything that stops the early start leaves the 0.13.59 path: the zone starts at Enter Game.
        """
        initial = self.dynamic_initial()
        record = initial['early_start'] = {'format': 1, 'policy': EARLY_ZONE_POLICY, 'map_id': expected,
            'requested': os.environ.get(EARLY_ZONE_ENV) == '1', 'started': False, 'reason': None,
            'available_memory_mib': available_memory_mib(),
            'minimum_available_memory_mib': EARLY_ZONE_MIN_AVAILABLE_MIB}
        reason = None
        if record['requested'] is not True:
            reason = 'not_requested'
        elif expected is None:
            reason = 'new_character_zone_unknown'
        elif self.maps:
            reason = 'a_zone_server_is_already_running'
        elif any(other < expected and same_zone(other, expected) for other in set(MAPS) | set(zone_index.ZONES)):
            # Atlas Park 101: the game picks the instance at Enter Game (it may ask for 1).
            reason = 'instance_chosen_by_the_game'
        elif self.zone_tree_for(expected) is None:
            reason = 'zone_not_served'
        elif record['available_memory_mib'] is None:
            reason = 'available_memory_unknown'
        elif record['available_memory_mib'] < EARLY_ZONE_MIN_AVAILABLE_MIB:
            reason = 'low_memory'
        if reason is not None:
            record['reason'] = reason
            return record
        started = time.monotonic()
        try:
            if self.zone_tree_for(expected) == 'zones':
                register_zone(expected)
            self._spawn_map(expected)
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError) as failure:
            owned = self.maps.pop(expected, None)
            if owned is not None:
                self._stop_and_follow('zone', expected, owned, 'early_start_failed')     # 14.0.15: tracked
            record.update(reason='start_failed', failure=str(failure)[:200],
                          preparation_seconds=round(time.monotonic() - started, 3))
            return record
        owned = self.maps[expected]
        owned.update(early=True, port=MAPS[expected]['port'], early_requested_monotonic=None)
        record.update(started=True, started_utc_ms=owned['launch_utc_ms'], port=owned['port'],
                      preparation_seconds=round(owned['launch_monotonic'] - started, 3),
                      started_monotonic=owned['launch_monotonic'],
                      deadline=owned['launch_monotonic'] + zone_travel.START_SECONDS, ready=False)
        initial['zone_servers_before_enter_game'] = 1
        return record

    def _tick_early_zone(self, supervisor):
        """Follow the early zone server: the game's request for it, its first tick, or its failure."""
        initial = self.dynamic_initial()
        record = None if initial is None else initial.get('early_start')
        if record is None or record.get('started') is not True or record.get('ended') is True:
            return
        map_id = record['map_id']
        owned = self.maps.get(map_id)
        if owned is None or owned.get('early') is not True:
            record['ended'] = True
            return
        now, now_ms = time.monotonic(), int(time.time() * 1000)
        asked = [(key, entry) for key, entry in supervisor.requests.items()
                 if key[0] == map_id and entry.get('decision') == 'session_flow']
        if asked and owned.get('early_requested_monotonic') is None:
            kept = (asked[0][1].get('options') or {}).get('kept')
            if isinstance(kept, list):
                self._remember_request_options(tuple(kept))
            owned.update(early_requested_monotonic=now, early_requested_utc_ms=asked[0][1].get('seen_utc_ms', now_ms))
            record.update(requested_by_the_game_utc_ms=owned['early_requested_utc_ms'],
                          requested_after_seconds=round(now - record['started_monotonic'], 3))
            if owned.get('ready') is not True:
                self.initial_zone_event('starting', map_id)
                # 14.0.18: the game waits for this zone from now (a hold only when a cap is
                # named: trip_fps_cap; the client is at its menu's 10 FPS here in any case).
                self.frame_cap_trip = {'map_id': map_id, 'since': now}
        if owned.get('ready') is True:
            if self.initial_zone_pending() is not True:
                record['ended'] = True
            return
        failure = None
        try:
            if self.live_progress(self._map_progress(map_id)):
                owned['ready'] = True
                record.update(ready=True, ready_utc_ms=now_ms, ready_seconds=round(now - record['started_monotonic'], 3),
                              ready_before_the_game_asked=owned.get('early_requested_monotonic') is None,
                              available_memory_mib_at_ready=available_memory_mib())
                return
            if now >= record['deadline']:
                failure = 'not ready within %d s' % zone_travel.START_SECONDS
        except base.DiagnosticError as error:
            if isinstance(error, base.Cancelled):
                raise
            failure = str(error)
        if failure is None:
            return
        # The early server is gone: the game is told about any request it made for it, and the
        # next Enter Game starts the zone the ordinary way.
        self.maps.pop(map_id, None)
        self._stop_and_follow('zone', map_id, owned, 'the_early_zone_failed')
        path = owned['progress_path']
        if path.exists() or path.is_symlink():
            path.rename(path.with_name(path.name + '.early-stopped'))
        for key, entry in asked:
            if 'delink' not in entry:
                supervisor.schedule_delink(key, entry, 'early_zone_failed')
        record.update(ended=True, ready=False, failure=failure[:200],
                      failed_seconds=round(now - record['started_monotonic'], 3))
        initial['zone_servers_before_enter_game'] = 0
        self.initial_zone_event('not_ready', map_id, failure=failure[:200],
                                key='failed' if asked else 'early_failed')

    def client_startup_assets_allowed(self):
        """Only a completely prepared owned world can overlap client loading."""
        if self.dynamic_initial() is not None and getattr(self, 'initial_map_startup', None) is None:
            # No zone server before Enter Game: nothing for client loading to overlap or seal.
            return True
        startup = getattr(self, 'initial_map_startup', None)
        if not startup or startup['ready'] or startup['overlap_enabled'] is not True:
            return False
        target = startup['map_id']
        owned = self.maps.get(target)
        if target == 5:
            expected_runtime = getattr(self, 'kings_row_runtime', None)
            graph = self.creation_report.get('kings_row_beacon_graph', {})
            graph_ready = graph.get('verified') is True and graph.get('map_id') == 5
        else:
            expected_runtime = getattr(self, 'atlas_map_runtime', None) or self.runtime
            graph = self.creation_report.get('atlas_beacon_graph', {})
            graph_ready = (graph.get('status') in ('installed_verified_graph', 'reused_verified_graph')
                and graph.get('map') == 'maps/city_zones/city_01_01/city_01_01.txt'
                and (not getattr(self, 'atlas_preparation_deferred', False)
                     or getattr(self, 'atlas_runtime_prepared', False) is True))
        require(target in (1, 5) and target == self.active_map_id == self.startup_preparation_map_id
                and expected_runtime is not None and owned is not None
                and owned.get('runtime') == expected_runtime and graph_ready
                and owned['process'].process.poll() is None and not owned['process'].overflow,
                'Client overlap lacks the prepared owned saved destination process')
        return True

    def poll_initial_map_startup(self):
        self.tick_memory_trace(time.monotonic())
        self.tick_loading_priorities(time.monotonic())
        try:
            return self._poll_initial_map_startup()
        except BaseException as failure:
            # Overlapped client initialization joins this method after start()
            # returned. Preserve that failed attempt without swallowing or
            # reclassifying its existing lifecycle exception.
            timing = self.map_startup_timing((getattr(self, 'initial_map_startup', None) or {}).get('map_id'))
            if timing['status'] != 'map_readiness_observed':
                timing.update(status='failed_before_map_readiness', failure_type=type(failure).__name__)
            raise

    def _poll_initial_map_startup(self):
        """Main-thread readiness join; never grant entry from process launch alone."""
        startup = getattr(self, 'initial_map_startup', None)
        if startup is None:
            # A dynamic start has no zone to wait for before the client's input:
            # the character list and the creator need only the DbServer.
            return self.creation_report.get('map_ready') is True or self.dynamic_initial() is not None
        if startup['ready']:
            return True
        self.ctx.check()
        now = time.monotonic()
        target = startup['map_id']; destination = MAPS[target]
        require(now < startup['deadline'],
                'Saved ' + destination['name'] + ' startup timed out; preserve data and export')
        current = self._map_progress(target)
        self.observe_initial_map_progress(current, now)
        if self.live_progress(current) and now >= startup['next_query']:
            startup['next_query'] = now + 15
            sample = parse_map_status(self.query(['-getstatus', '1', str(target)], 'zoning-reopen-ready'), target)
            after = self._map_progress(target)
            if ready(sample, target) and self.live_progress(after):
                character.progress.compare_records(after, current)
                self.maps[target]['ready'] = True
                self._activate(target)
                self.creation_report.update(map_ready=True, map_startup_guard={'passed': True,
                    'protocol': sample, 'before': current, 'after': after,
                    'requires_completed_tick_before_protocol': True})
                startup['ready'] = True
                completed = time.monotonic()
                self.mark_startup_timing(self.map_startup_timing(target), 'map_ready_observed', now=completed)
                saved = self.zoning_report.get('saved_startup')
                if saved is not None:
                    saved.update(native_ready_verified=True, native_map=sample,
                        native_maps_started=sorted(self.maps))
                overlap = self.creation_report.get('startup_overlap')
                if overlap is not None:
                    client = getattr(self.owner, 'client', None)
                    client_started = getattr(client, 'started', None)
                    overlap.update(native_map_ready_verified=True,
                        native_map_ready_utc_ms=int(time.time() * 1000),
                        native_map_ready_monotonic=completed,
                        native_map_ready_seconds=round(completed - startup['started_monotonic'], 6),
                        native_ready_timing_is_sampled_upper_bound=True,
                        native_client_launch_monotonic=client_started,
                        observed_native_process_overlap_seconds=(round(max(0, completed
                            - max(client_started, startup['started_monotonic'])), 6)
                            if type(client_started) in (int, float) else 0),
                        observed_client_preparation_overlap_seconds=round(max(0, completed
                            - overlap['client_preparation_overlap_started_monotonic']), 6),
                        observed_native_initialization_overlap_lower_bound_seconds=(round(max(0,
                            overlap.get('last_initializing_progress_observed_monotonic', client_started)
                            - client_started), 6) if type(client_started) in (int, float) else 0),
                        overlap_scope='owned_process_residency_until_sampled_readiness; '
                                      'initialization_overlap_requires_zero_tick_progress_witness; '
                                      'not_an_isolated_cpu_speedup_measurement')
                    # Complete the map's original stage record. The current
                    # stage belongs to client loading and must not be marked
                    # passed by an independent MapServer readiness observation.
                    stage = getattr(self, 'initial_map_stage', None)
                    if stage is not None:
                        stage.update(status='passed', finished_utc=base.utc(), map_ready=True,
                            map_id=target, map=sample, readiness_completed_during_client_initialization=True)
                    self.ctx.event('saved_map_native_ready', session_id=self.owner.args.session_id,
                        map_id=target, map_name=destination['name'], world=destination['world'],
                        port=destination['port'], native_ready_verified=True,
                        elapsed_seconds=overlap['native_map_ready_seconds'])
                else:
                    self.ctx.passed(atlas_ready=True, map=sample, loopback_only=True)
                self.sample_startup_observation(force=True)
                return True
        if now >= startup['next_message']:
            self.ctx.event('stage', status='running',
                message='Starting ' + destination['name'] + (' and City of Heroes' if startup['overlap_enabled']
                                                             else ' for saved ' + character.CHARACTER),
                map_id=target, map_name=destination['name'], world=destination['world'], port=destination['port'])
            startup['next_message'] = now + 5
        return False

    def observe_initial_map_progress(self, sample, now):
        overlap = self.creation_report.get('startup_overlap')
        if overlap is None or not isinstance(sample, dict) or sample.get('available') is not True:
            return
        if type(sample.get('tick_completed')) is int and sample['tick_completed'] == 0:
            overlap['last_initializing_progress_observed_monotonic'] = now
            stages = overlap['initializing_progress_observations']
            if (not stages or stages[-1]['stage'] != sample.get('stage')) and len(stages) < 64:
                stages.append({'stage': sample.get('stage'), 'observed_monotonic': now,
                    'observed_utc_ms': int(time.time() * 1000), 'completed_ticks': 0})
        elif self.live_progress(sample) and 'first_completed_tick_observed_monotonic' not in overlap:
            overlap.update(first_completed_tick_observed_monotonic=now,
                first_completed_tick_observed_utc_ms=int(time.time() * 1000),
                first_completed_tick_observed_seconds=round(now - self.initial_map_startup['started_monotonic'], 6),
                first_tick_observation_is_sampled_upper_bound=True,
                first_tick_alone_grants_readiness=False)

    def _spawn_map(self, map_id, *, cookie=None, port=None, options=()):
        require(supported(map_id) and map_id not in self.maps
                and self.loaded_zone_count() < 2 + (1 if getattr(self, 'keep_previous_zone', False) else 0),
                'Duplicate or unreviewed zoning MapServer launch')
        require(cookie is None or type(cookie) is int and 0 < cookie < 2 ** 31, 'Invalid map start cookie')
        if map_id in SHARED_ROUTES and hasattr(self, 'stock'):
            self._route_shared(map_id)                  # 14.0.12 / 14.0.15: sets MAPS[map_id] for one tree or the other
        if port is None:
            port = MAPS[map_id]['port'] or free_zone_port({owned.get('port', MAPS.get(other, {}).get('port'))
                                                          for other, owned in self.maps.items()})
        if MAPS[map_id].get('shared_zone_tree') or mission_map(map_id):
            MAPS[map_id]['port'] = port
        timing = self.map_startup_timing(map_id)
        def prepare_destination():
            if MAPS[map_id].get('shared_zone_tree'):
                runtime = self.prepare_zone_runtime()['runtime']
                # Its navigation graph, before its MapServer loads the map (pets and NPCs path).
                self.install_zone_beacon_graph(map_id, runtime)
                self.install_mission_beacon_graph(map_id, runtime)
                return runtime
            if map_id != 5:
                runtime = self.prepare_atlas_runtime()
                self.install_mission_beacon_graph(map_id, runtime)     # CI's mission probe (Atlas tree)
                return runtime
            self.wait_background_prestart()
            prepared = self.prepare_kings_row_runtime()
            require(prepared.get('graph', {}).get('verified') is True
                    and prepared['graph'].get('map_id') == 5, 'Kings Row native graph installation failed')
            return prepared['runtime']

        bounded = (self.pending is not None and self.pending['to_map_id'] == map_id
                   and (map_id == 5 or getattr(self, 'atlas_preparation_deferred', False)))
        if bounded:
            self._check_preparation_deadline()
            runtime_started = time.monotonic()
            if map_id != 5:
                # Deferred Atlas consumes its existing shared preparation
                # allowance; this does not increase the native bridge timeout.
                self.pending.update(preparation_phase='python_inputs',
                    python_preparation_started_utc_ms=int(time.time() * 1000),
                    python_preparation_deadline_utc_ms=self.pending['preparation_deadline_utc_ms'])
            original_check = self.ctx.check
            def check_python_preparation():
                original_check()
                self._check_preparation_deadline()
                require(not (self.owner.args.state / 'character-logout.json').exists(),
                        'Preparation cancelled for the requested ordinary save')
            self.ctx.check = check_python_preparation
            try:
                self.ctx.check()
                map_runtime = prepare_destination()
            finally:
                self.ctx.check = original_check
                now = time.monotonic()
                self.pending.update(python_preparation_finished_utc_ms=int(time.time() * 1000),
                    python_preparation_elapsed_ms=round((now - self.pending['preparation_started_monotonic']) * 1000),
                    runtime_preparation_elapsed_ms=round((now - runtime_started) * 1000),
                    python_preparation_completed=False)
            now = time.monotonic()
            now_ms = int(time.time() * 1000)
            pending = self.pending
            self._check_preparation_deadline()
            require(not (self.owner.args.state / 'character-logout.json').exists(),
                    'Preparation cancelled for the requested ordinary save')
            pending.update(python_preparation_completed=True,
                           preparation_phase='native_readiness', native_ready_started_utc_ms=now_ms,
                           native_ready_started_monotonic=now)
            pending['deadline'] = min(now + pending['native_ready_budget_seconds'],
                pending['preparation_overall_deadline'], pending['departure_deadline_monotonic'])
            pending['native_ready_deadline_utc_ms'] = now_ms + int((pending['deadline'] - now) * 1000)
            self._preparation_observation()
            self._check_preparation_deadline()
        else:
            map_runtime = prepare_destination()
        character.game.check_game_port(port, socket.SOCK_DGRAM)
        path = self.runtime / ('character-zoning-' + str(map_id) + '-progress.bin')
        require(not path.exists() and not path.is_symlink(), 'Stale zoning map progress file')
        environment = dict(self.owner.wine_env, **{character.evidence.GAME_LOOPBACK_ENV: '1',
            character.progress.ENVIRONMENT: base.windows_path(path)})
        idle_token = self.idle_token()
        if idle_token is not None:
            environment[scheduler.IDLE_ENVIRONMENT] = idle_token
        pacing = None
        if self.pending is not None:
            pacing = scheduler.PreparationScheduler(self.owner, map_id)
            environment.update(pacing.environment)
            self.zoning_report['preparation_schedulers'].append(pacing.report)
            self._scheduler_observation('capability', pacing)
        if map_id == 1 and self.immediate_event_contract() is not None:
            character.character_events.validate_contract(self.immediate_event_contract())
            environment[character.character_events.ENVIRONMENT] = self.owner.args.session_id
            self.creation_report.setdefault('immediate_native_events', {'enabled': True,
                'contract': self.immediate_event_contract(), 'legacy_sorted_logs_used_for_ready_or_ground': False})
        if self.monorail_enabled():
            environment.update(self.monorail_environment(map_id))
        if self.pending is not None:
            self._check_preparation_deadline()
        environment = self.map_metrics_environment(environment, map_runtime)
        launch_ms = int(time.time() * 1000)
        launch_monotonic = time.monotonic()
        self.mark_startup_timing(timing, 'map_spawn_requested', now=launch_monotonic, utc_ms=launch_ms)
        process = self.ctx.start('local-character-zoning-' + str(map_id), ['/usr/bin/env', '--chdir=' + str(map_runtime),
            self.owner.args.wine, base.windows_path(map_runtime / 'MapServer.exe'), '-nogui', '-db', '127.0.0.1',
            *character.mapserver_memory_arguments(), '-nostats', '-udp', str(port), '-tcp', '0',
            '-map_id', str(map_id), *(('-cookie', str(cookie)) if cookie is not None else ()),
            '-idleExitTimeout', '0', '-donotautogroup', *character.LOCAL_CLIENT_LINK_OPTIONS(),
            *self.session_map_options(), *character.mapserver_quick_start_arguments(self.runtime), *options],
            env=environment)
        self.zoning_report.setdefault('server_quick_start', character.server_quick_start_record())
        self.maps[map_id] = {'process': process, 'progress_path': path, 'previous': None,
                             'launch_utc_ms': launch_ms, 'ready': False, 'scheduler': pacing,
                             'idle_token': idle_token,
                             'runtime': map_runtime, 'launch_monotonic': launch_monotonic,
                             'server_metrics_enabled': self.server_metrics_enabled}
        self.map_launch_history.observe(map_id, self.maps[map_id], self.epoch)

    def _check_preparation_deadline(self):
        """Read fresh clocks; phase allowances cannot extend the connected cap."""
        now = time.monotonic()
        pending = self.pending
        require(pending is not None, 'Zoning preparation has no current request')
        phase = pending.get('preparation_phase', 'native_readiness')
        destination = 'Kings Row' if pending.get('to_map_id') == 5 else 'Atlas Park'
        message = (destination + ' Python preparation timed out before native startup; preserve the current map and export'
                   if phase == 'python_inputs' else
                   'Zoning native readiness timed out before departure; save on the current map and export')
        if pending.get('phase') == 'arrival':
            message = 'Zoning arrival timed out; preserve the profile and export this report'
        require(now < pending['deadline'], message)
        # Arrival has already passed the station departure gate. Its separate
        # existing bound still ends before the neutral/save reserves.
        if pending.get('phase') != 'arrival' and 'departure_deadline_monotonic' in pending:
            require(now < pending['departure_deadline_monotonic'],
                    'Preparation exhausted the reserved arrival and ordinary-save budget')
        return now

    def _preparation_observation(self):
        """Phase diagnostics leave the strict station request state unchanged."""
        pending = self.pending
        value = {'epoch': self.epoch, 'map_id': pending['to_map_id'],
            'observation_kind': 'phase_budget', 'observed_utc_ms': int(time.time() * 1000),
            'observed_monotonic_ms': int(time.monotonic() * 1000),
            'native_arrival_verified': False, 'physical_performance_gain_verified': False,
            **{key: pending[key] for key in PREPARATION_FIELDS if key in pending}}
        self.zoning_report.setdefault('preparation_phase_observations', []).append(value)
        self.ctx.event('character_zoning_preparation', session_id=self.owner.args.session_id,
            client_pid=self.creation_report['client_pid'], character_id=self.CHARACTER_ID, **value)

    def _scheduler_observation(self, phase, pacing):
        report = pacing.report
        if not isinstance(report, dict):
            return
        self.ctx.event('character_zoning_preparation', session_id=self.owner.args.session_id,
            client_pid=self.creation_report['client_pid'], character_id=self.CHARACTER_ID, epoch=self.epoch,
            map_id=report['map_id'], observation_kind='scheduler', scheduler_phase=phase,
            observed_utc_ms=int(time.time() * 1000), observed_monotonic_ms=int(time.monotonic()*1000),
            capability=report['capability'], changed_threads=report['changed_threads'],
            restored_threads=report['restored_threads'], exited_threads=report['exited_threads'],
            restore_complete=report['restore_complete'], exact_destination_only=True,
            physical_performance_gain_verified=False)

    def _restore_preparation(self, pacing):
        previously_restored = pacing.restored
        pacing.restore()
        if not previously_restored:
            self._scheduler_observation('restored', pacing)

    def _map_progress(self, map_id):
        owned = self.maps[map_id]
        require(owned['process'].process.poll() is None and not owned['process'].overflow,
                'Owned zoning MapServer exited or overflowed')
        scan_new_console(owned)
        try:
            owned['previous'] = character.progress.read_record(owned['progress_path'], owned.get('previous'))
        except (FileNotFoundError, character.progress.PublicationPending):
            return None
        if map_id == self.active_map_id:
            self.map_previous = owned['previous']
        if self.pending is not None and map_id == self.pending['to_map_id']:
            sample = owned['previous']
            stage = sample['stage'] if sample['tick_completed'] == 0 else 'COMPLETED_TICK'
            if stage != owned.get('last_observed_stage'):
                owned['last_observed_stage'] = stage
                rows = self.zoning_report['preparation_stage_observations']
                if len(rows) < 128:
                    observation = {'epoch': self.epoch, 'map_id': map_id,
                        'observed_utc_ms': int(time.time() * 1000),
                        'observed_monotonic_ms': int(time.monotonic() * 1000),
                        'stage': stage, 'windows_pid': sample['windows_pid'],
                        'tick_completed': sample['tick_completed'],
                        'native_stage_duration_measured': False}
                    rows.append(observation)
                    self.ctx.event('character_zoning_preparation', session_id=self.owner.args.session_id,
                        client_pid=self.creation_report['client_pid'], character_id=self.CHARACTER_ID, **observation)
        return owned['previous']

    def health(self):
        super().health()
        startup = getattr(self, 'initial_map_startup', None)
        if startup is not None and not startup['ready']:
            now = time.monotonic()
            require(now < startup['deadline'],
                    'Saved map native startup timed out; preserve data and export')
            if now >= startup['next_observation']:
                startup['next_observation'] = now + 5
                # No process launch or ctx.check recursion in health. This
                # small native record also distinguishes initialization from
                # an already-ready MapServer resident beside the client.
                self.observe_initial_map_progress(self._map_progress(startup['map_id']), now)
        # Read-only health checks never spawn a process or recurse through ctx.check.
        for map_id, owned in self.maps.items():
            if map_id == self.active_map_id:
                continue
            require(not owned['process'].overflow, 'Zoning MapServer console overflowed')
            if owned.get('ready') and not mission_map(map_id):
                # A mission map the hero has left ends by itself (_tick_missions forgets it).
                require(owned['process'].process.poll() is None, 'Ready zoning destination exited; export the report')
        if any(mission_map(map_id) and map_id != self.active_map_id for map_id in self.maps):
            # 0.13.98: forgotten as soon as it has ended, so the report's `ended` rows do not wait
            # for the next request (no process is started here; a progress file is renamed).
            self._tick_missions()

    def map_process_exited(self):
        """The occupied map's server has ended: no failure when a finished mission's server left first.

        See MISSION_RETURN_SECONDS. The mission's map stays the occupied one until the arrival in
        the zone is observed (_stock_arrival); _tick_missions then forgets it like any mission map
        that ended.
        """
        map_id, code = self.active_map_id, self.map_process.process.returncode
        if not mission_map(map_id):
            return super().map_process_exited()
        require(code == 0, "The mission's server ended with exit code %s while the hero was in it; "
                           'export the report' % (code,))
        now = time.monotonic()
        pending = getattr(self, 'mission_server_left', None)
        if pending is None or pending['map_id'] != map_id:
            row = {'map_id': map_id, 'utc_ms': int(time.time() * 1000), 'returned': False}
            pending = self.mission_server_left = {'map_id': map_id, 'monotonic': now, 'waiting_since': now, 'row': row}
            self.missions['server_left_first'].append(row)
            del self.missions['server_left_first'][:-MISSION_REPORT_ROWS]
            self.ctx.event('mission_server_left', format=1, session_id=self.owner.args.session_id, map_id=map_id,
                           exit_code=0, wait_seconds=MISSION_RETURN_SECONDS)
        if getattr(self, 'stock_starts', None):
            # The zone to return to is being started (its own start has its own time limit).
            pending['waiting_since'] = now
            pending['row']['zone_was_starting'] = True
        elif self.hero_at_the_character_list(map_id):
            # The hero logged out inside the mission ("Quit to character select") and is at the
            # game's character list: there is no arrival to wait for until the player enters again.
            pending['waiting_since'] = now
            pending['row']['hero_at_the_character_list'] = True
        require(now - pending['waiting_since'] <= MISSION_RETURN_SECONDS,
                "The mission was over and its server left, but the hero's arrival back in a zone was not seen "
                'within %d s; export the report' % MISSION_RETURN_SECONDS)

    def map_crash_observation(self):
        scans = getattr(self, '_active_console_scans', None)
        if scans is None:
            scans = self._active_console_scans = {}
        owned = scans.setdefault(self.map_process, {'process': self.map_process})
        try:
            scan_new_console(owned)
        except base.DiagnosticError:
            # Decode/hash the complete console only upon the unchanged native
            # crash marker; retained rich failure evidence stays identical.
            crash = super().map_crash_observation()
            require(crash is not None, 'Owned zoning console history changed')
            return crash
        return None

    def current_native_events(self):
        if self.monorail_enabled():
            return self.map_native_events(self.active_map_id)
        return super().current_native_events() if self.active_map_id == 1 else None

    def native_ready_record(self):
        if self.initial_zone_pending() and self.map_process is None:
            return None   # no zone server yet: the game starts it at Enter Game
        if self.monorail_enabled():
            value = monorail_events.latest_ready(self.current_native_events())
            return value if value is not None and value['utc_ms'] >= self.ready_floor_ms else None
        if self.active_map_id == 1:
            if self.immediate_event_contract() is None:
                now_ms = int(time.time() * 1000)
                # 14.0.1. Thor 0.13.100 (export 20261207-060612): Prima entered Atlas Park at
                # 06:02:19; its zone server printed the resume line at once, and the session read
                # the entity log instead, which the DbServer's log service wrote about a minute
                # later (native_ready_to_observation_ms 67479). Until then the app had no hero in
                # the world: no /bind_load, no mouse look, FPS buttons grey. Atlas Park's server
                # under the game's own zone travel is an owned zone server like any other: read
                # its console first, as stock_ready_now does for every other zone.
                record = self.owned_console_ready(1, self.ready_floor_ms, now_ms)
                if record is not None:
                    return record
                # Retained legacy MapServer (the CI donor): its first log match
                # has no time; take the newest CLIENT_READY after this launch.
                return legacy_ready(self.current_logs(), self.ready_floor_ms, now_ms)
            value = super().native_ready_record()
            if value is not None and value.get('utc_ms', 0) >= self.ready_floor_ms:
                return value
            return None
        return self.stock_ready_now(self.active_map_id, self.ready_floor_ms, int(time.time() * 1000))

    def ready_line_peek(self):
        """0.13.83: whether an owned zone server has printed a resume line since the last look.

        Thor 0.13.82 (exports 20261124-181441, -182926): the console line is read at once, but
        only when the session next inspects the character: every 15 s for the first connection
        (character.POLL_SECONDS) and for arrivals (_poll_stock_logs), inside a five-second loop.
        The FPS buttons came alive 9.4 s and 11.3 s after the hero was in the world, and one
        arrival was recorded 9.7 s late. This looks for the line's prefix in each owned console
        (one bytearray search, no copy) and, when a new one is there, makes both inspections
        due now. The caller then runs the ordinary inspection; nothing is decided here.
        """
        now = time.monotonic()
        if now < getattr(self, 'ready_peek_next', 0):
            return False
        self.ready_peek_next = now + READY_PEEK_SECONDS
        self.tick_frame_cap()                 # 14.0.18: never raises but for a cancelled session
        self.tick_compiled_bins(now)
        self.tick_dbserver_acknowledgement()
        if now < getattr(self, 'memory_window_until', 0.0):
            # 14.0.17: this half-second hook is the only caller often enough for a one-second window.
            try:
                self.tick_memory_trace(now)
            except base.Cancelled:
                raise
            except Exception:
                pass
        seen = self.__dict__.setdefault('ready_peek_offsets', {})
        owned_keys, fresh = set(), False
        for map_id, owned in list(getattr(self, 'maps', {}).items()):
            try:
                key = (map_id, owned.get('launch_utc_ms'))
                at = owned['process'].output.rfind(CONSOLE_READY_PREFIX)
            except (KeyError, AttributeError, TypeError, ValueError):
                continue
            owned_keys.add(key)
            if at >= 0 and at > seen.get(key, -1):
                seen[key] = at
                fresh = True
        for key in [key for key in seen if key not in owned_keys]:
            del seen[key]
        if fresh:
            # The DbServer may not show the hero as connected in the same instant: look again twice.
            self.ready_peek_retries, self.ready_peek_retry_at = 2, now + 2
        elif (getattr(self, 'ready_peek_retries', 0) > 0 and now >= self.ready_peek_retry_at
              and not self.creation_report.get('connected_on_atlas')):
            self.ready_peek_retries -= 1
            self.ready_peek_retry_at = now + 2
        else:
            return False
        self.character_next = 0
        self.stock_log_next = 0
        counts = self.__dict__.setdefault('zoning_report', {}).setdefault('ready_peeks', {'format': 1, 'count': 0})
        counts['count'] += 1
        return counts['count'] <= READY_PEEK_LIMIT

    def owned_console_ready(self, map_id, minimum_ms, now_ms):
        """The resume line on the console of this session's own server for a zone, or None."""
        owned = getattr(self, 'maps', {}).get(map_id)
        if owned is None:
            return None
        try:
            record = console_ready(owned['process'].output, map_id, minimum_ms, now_ms)
        except (KeyError, AttributeError, TypeError, ValueError, base.DiagnosticError):
            return None
        if record is not None:
            counts = self.__dict__.setdefault('zoning_report', {}).setdefault(
                'ready_records', {'format': 1, 'from_console': 0, 'from_entity_log': 0})
            counts['from_console'] += 1
        return record

    def stock_ready_now(self, map_id, minimum_ms, now_ms, logs=None):
        """This character's resume on a zone: its server's console line when it prints one, else the entity log."""
        record = self.owned_console_ready(map_id, minimum_ms, now_ms)
        counts = self.__dict__.setdefault('zoning_report', {}).setdefault(
            'ready_records', {'format': 1, 'from_console': 0, 'from_entity_log': 0})
        if record is not None:
            return record
        record = stock_ready(self.current_logs() if logs is None else logs, map_id, minimum_ms, now_ms)
        if record is not None:
            counts['from_entity_log'] += 1
        return record

    def native_positions(self):
        if self.monorail_enabled():
            return [row for row in monorail_events.positions_after_ready(self.current_native_events())
                    if row['utc_ms'] >= self.ready_floor_ms]
        if self.active_map_id == 1:
            return [p for p in super().native_positions() if p['utc_ms'] >= self.ready_floor_ms]
        return stock_positions(self.current_logs(), self.active_map_id, self.ready_floor_ms, int(time.time() * 1000))

    def native_ground_evidence(self, delivery, *, max_age_ms=180000):
        return character.stable_ground_evidence([], delivery, int(time.time() * 1000),
            max_age_ms=max_age_ms, positions=self.native_positions())

    def native_logout_record(self):
        return stock_logout(self.current_logs(), self.active_map_id, self.ready_floor_ms, int(time.time() * 1000))

    def native_terminal_position(self, delivery, ready_utc_ms, now_utc_ms):
        return terminal_position(self.current_logs(), self.active_map_id, delivery, ready_utc_ms, now_utc_ms)

    def _emit(self, status, **fields):
        stock = getattr(self, 'stock', {}).get('enabled') is True
        target = self.pending['to_map_id'] if self.pending else self.active_map_id if stock else (
            (5 if self.monorail_enabled() else 101) if self.active_map_id == 1 else 1)
        value = {'format': 1, 'session_id': self.owner.args.session_id,
            'client_pid': self.creation_report['client_pid'], 'character_id': self.CHARACTER_ID,
            'epoch': self.epoch, 'status': status, 'current_map_id': self.active_map_id,
            'target_map_id': target, 'current_map_name': zone_name(self.active_map_id),
            'target_map_name': zone_name(target), 'generated_utc_ms': int(time.time() * 1000),
            'epoch_limit': 0 if stock else MAX_EPOCHS, **fields}
        value.update(monorail_enabled=self.monorail_enabled(),
            travel_method='stock_travel' if stock else 'stock_monorail' if self.monorail_enabled()
                and self.active_map_id != 101 and not getattr(self, 'monorail_requires_reopen', False) else 'mapmove',
            monorail_requires_reopen=getattr(self, 'monorail_requires_reopen', False))
        if self.pending is not None:
            for key in ('native_request_sequence', 'native_station_pid', 'native_station_request_verified',
                        *PREPARATION_FIELDS):
                if key in self.pending:
                    value[key] = self.pending[key]
        self.zoning_report['events'].append(value)
        self.zoning_report['status'] = status
        self.ctx.event('character_zoning', **value)
        return value

    def _query_start(self, arguments, label):
        require(self.zoning_query is None, 'Concurrent zoning protocol query refused')
        self.query_count += 1
        require(self.query_count <= 160, 'Character protocol query budget exceeded')
        child = self.ctx.start('zoning-' + label, ['/usr/bin/env', '--chdir=' + str(self.runtime),
            self.owner.args.wine, base.windows_path(self.runtime / 'MapServer.exe'), '-nogui',
            '-db', '127.0.0.1', '-dbquery', '-timeout', '10000', *arguments], env=self.owner.wine_env)
        self.zoning_query = (label, child, time.monotonic() + 90)

    def _query_poll(self):
        if self.zoning_query is None:
            return None
        label, child, deadline = self.zoning_query
        require(time.monotonic() < deadline, 'Zoning protocol query timed out')
        if child.process.poll() is None or child.reader.is_alive():
            return None
        require(child.process.poll() == 0 and not child.overflow, 'Zoning protocol query failed')
        child.completion = {'policy': 'leader_exit_and_output_eof', 'leader_exit_code': 0,
            'output_capture_open': False, 'elapsed_seconds': round(time.monotonic() - child.started, 3)}
        self.ctx.record(child)
        self.zoning_query = None
        return label, child.text()

    def _accept_prepare(self, value, now_ms):
        request_observed_at, request_observed_utc_ms = time.monotonic(), int(time.time() * 1000)
        validate_request(value, session=self.owner.args.session_id, client_pid=self.creation_report['client_pid'],
            epoch=self.epoch + 1, origin=self.active_map_id, action='prepare', now_ms=now_ms)
        require(self.pending is None and self.creation_report.get('verified') is not True,
                'Zoning preparation overlaps another transfer or completed save')
        require(not (self.owner.args.state / 'character-logout.json').exists(), 'Zoning requested after logout')
        require(self.creation_report.get('recovery_requested') is False
                and not (self.owner.args.state / 'character-relocation.json').exists(),
                'Finish the current recovery/save session before testing zoning')
        target = value['to_map_id']
        require(target != 5 or self.monorail_enabled(), 'Kings Row assets/native route are not qualified')
        self.idle_restore(target, 'travel_requested')
        resident = target in self.maps
        loading = (resident and self.maps[target].get('prestarted') is True
                   and self.maps[target].get('native_ticking') is not True)
        budgets = prestarted_loading_budgets(target) if loading else preparation_budgets(target, resident)
        now = time.monotonic()
        window = travel_window(getattr(getattr(self.owner, 'session_budget', None), 'deadline', None),
            now, now_ms, budgets['preparation_budget_seconds'],
            manual=getattr(self.owner, 'MANUAL_SESSION', False))
        initial_seconds = budgets['python_preparation_budget_seconds'] or budgets['native_ready_budget_seconds']
        # The native bridge starts its own clock when it emits the station
        # request, before the guest can observe it. Never grant that unseen
        # observation delay again as extra cold Kings preparation lifetime.
        request_age_ms = now_ms - value['requested_utc_ms']
        absolute_seconds = budgets['preparation_budget_seconds'] - (
            request_age_ms / 1000 if budgets['python_preparation_budget_seconds'] else 0)
        require(absolute_seconds > 0, 'Native station request exhausted its preparation budget')
        initial_seconds = min(initial_seconds, absolute_seconds)
        self.epoch += 1
        self.request_history[self.epoch] = dict(value)
        self.pending = dict(value, phase='baseline',
            deadline=now + initial_seconds, **window,
            next_query=0, transfer_requested=False, preparation_started_utc_ms=now_ms,
            preparation_started_monotonic=now,
            preparation_overall_deadline=now + absolute_seconds,
            preparation_deadline_utc_ms=now_ms + round(absolute_seconds * 1000),
            preparation_absolute_cap_basis=('validated_request_utc_ms' if budgets['python_preparation_budget_seconds']
                                            else 'accepted_preparation_clock'),
            preparation_request_age_ms=request_age_ms,
            departure_deadline_monotonic=(float('inf') if window.get('manual_session') else
                now + (window['departure_deadline_utc_ms'] - now_ms) / 1000),
            preparation_kind='prestarted_loading' if loading else 'resident_warm' if resident else 'cold',
            preparation_phase='python_inputs' if budgets['python_preparation_budget_seconds'] else 'native_readiness')
        self.pending.update(budgets)
        self.pending['startup_timing'] = self.begin_startup_timing('zoning_supervisor_request',
            map_id=target, epoch=self.epoch, resident=resident,
            now=request_observed_at, utc_ms=request_observed_utc_ms)
        if budgets['python_preparation_budget_seconds']:
            self.pending.update(python_preparation_started_utc_ms=now_ms,
                python_preparation_deadline_utc_ms=now_ms + round(initial_seconds * 1000))
        else:
            self.pending.update(native_ready_started_utc_ms=now_ms, native_ready_started_monotonic=now,
                native_ready_deadline_utc_ms=now_ms + round(initial_seconds * 1000))
        native = getattr(self, 'station_accepting', None)
        if native is not None:
            self.pending.update(native_station_request=native, native_request_sequence=native['request'],
                native_station_pid=native['pid'], native_station_request_verified=True)
        self._emit('preparing', current_map_verified=True, destination_ready=False)
        self._preparation_observation()
        if target in self.maps:
            self.pending['phase'] = 'map_ready'
        else:
            self.mark_startup_timing(self.pending['startup_timing'], 'map_baseline_check_started', now=now, utc_ms=now_ms)
            self._query_start(['-getstatus', '1', str(target)], 'baseline')

    def _accept_delivery(self, value, now_ms):
        require(self.pending is not None and self.pending['phase'] == 'ready',
                'Zoning command lacks a prepared destination')
        validate_request(value, session=self.owner.args.session_id, client_pid=self.creation_report['client_pid'],
            epoch=self.epoch, origin=self.active_map_id, action='mapmove', now_ms=now_ms)
        require(value['to_map_id'] == self.pending['to_map_id']
                and value['sent_utc_ms'] >= self.pending['ready_utc_ms'],
                'Zoning command preceded destination readiness')
        require(self.pending.get('manual_session') or now_ms < self.pending['departure_deadline_utc_ms']
                and value['sent_utc_ms'] < self.pending['departure_deadline_utc_ms'],
                'Zoning command exceeded the reserved arrival and ordinary-save budget')
        require(self.live_progress(self._map_progress(value['to_map_id'])), 'Prepared destination became stale')
        now = self._check_preparation_deadline()
        self.delivery_history[self.epoch] = dict(value)
        self.pending.update(phase='arrival', delivery=dict(value), transfer_requested=True,
                            deadline=now + TRANSFER_SECONDS, next_query=0)
        self._emit('transferring', current_map_verified=False, transfer_requested=True,
                   sent_utc_ms=value['sent_utc_ms'],
                   native_station_departure_verified=self.pending.get('native_station_request_verified') is True)

    def _observe_arrival(self, result, now_ms):
        pending = self.pending
        target = pending['to_map_id']
        if result is not None and result[0] == 'arrival_character':
            sample = character.evidence.parse_character_status(result[1], self.CHARACTER_ID, character.CHARACTER,
                                                               character.ACCOUNT)
            pending['arrival_character'] = sample
            if not connected(sample, target):
                pending['observed_transition'] = True
                pending['next_query'] = time.monotonic() + 3
                return
            self._query_start(['-getstatus', '1', str(target)], 'arrival_map')
            return
        if result is not None and result[0] == 'arrival_map':
            sample = parse_map_status(result[1], target)
            current = self._map_progress(target)
            if not ready(sample, target) or not self.live_progress(current):
                pending['next_query'] = time.monotonic() + 3
                return
            # Fresh native CLIENT_READY follows world loading. An assigned
            # DbServer container alone cannot satisfy arrival.
            minimum = pending['delivery']['sent_utc_ms'] - (0 if self.monorail_enabled() else 999)
            native = (monorail_events.latest_ready(self.map_native_events(target))
                      if self.monorail_enabled() else stock_ready(self.current_logs(), target, minimum, now_ms))
            if native is not None and native['utc_ms'] < minimum:
                native = None
            if native is None or native['line_sha256'] in pending.get('prior_ready_hashes', []):
                pending['next_query'] = time.monotonic() + 3
                return
            pending.update(arrival_map=sample, arrival_native=native)
            self._query_start(['-getstatus', '3', str(self.CHARACTER_ID)], 'arrival_final_character')
            return
        if result is not None and result[0] == 'arrival_final_character':
            sample = character.evidence.parse_character_status(result[1], self.CHARACTER_ID, character.CHARACTER,
                                                               character.ACCOUNT)
            current = self._map_progress(target)
            if not connected(sample, target) or not self.live_progress(current):
                pending['observed_transition'] = True
                pending['next_query'] = time.monotonic() + 3
                return
            require(self.ctx.report.get('client_launch', {}).get('pid') == self.creation_report['client_pid']
                    and self.owner.client.process.poll() is None,
                    'Graphical client process changed during native zoning')
            native = pending['arrival_native']
            require(native['utc_ms'] >= pending['delivery']['sent_utc_ms'] - 999,
                    'Zoning native readiness became stale')
            origin = self.active_map_id
            self._activate(target)
            self.ready_floor_ms = native['utc_ms']
            self.creation_report.update(client_ready_evidence=native, client_ready_observed_utc=base.utc(),
                client_ready_observed_utc_ms=native['utc_ms'], connected_on_supported_map=True,
                connected_on_atlas=True, map_id=target, zoning_epoch=self.epoch,
                monorail_enabled=self.monorail_enabled(),
                recovery_requested=False, recovery_verified=False, ordinary_stuck_observed=False,
                on_atlas_safe_position=False, stable_ground_verified=False, committed_safe_position_verified=False)
            leg = {'epoch': self.epoch, 'from_map_id': origin, 'to_map_id': target,
                'delivery': pending['delivery'], 'native_ready': native,
                'character_status': sample, 'initial_character_status': pending.get('arrival_character', sample),
                'map_status': pending['arrival_map'], 'owned_progress': current,
                'elapsed_ms': now_ms - pending['delivery']['sent_utc_ms'],
                'native_timestamp_precision_ms': 1 if self.monorail_enabled() else 1000, 'same_client_pid': self.creation_report['client_pid'],
                'observed_transfer_flag_or_disconnected': pending.get('observed_transition', False),
                'arrival_native_verified': True, 'sql_transfer_commit_acknowledged': False}
            leg.update({key: pending[key] for key in PREPARATION_FIELDS
                if key in pending})
            leg.update(travel_method='stock_monorail' if pending.get('native_station_request_verified') else 'mapmove',
                native_transfer_observed_ms=leg['elapsed_ms'],
                total_to_native_arrival_ms=now_ms - pending.get('requested_utc_ms',
                    pending['delivery']['sent_utc_ms']),
                native_ready_after_send_lower_bound_ms=max(0, native['utc_ms'] - pending['delivery']['sent_utc_ms']),
                native_ready_after_send_upper_bound_ms=max(0, native['utc_ms'] + (0 if self.monorail_enabled() else 999) - pending['delivery']['sent_utc_ms']),
                observer_queries_included=True, fresh_android_display_included=False)
            self.zoning_report['transfers'].append(leg)
            self._emit('arrived', current_map_verified=True, destination_ready=True,
                arrival_native_verified=True, mapserver_pid=current['windows_pid'],
                elapsed_ms=leg['elapsed_ms'], exact_destination_endpoint_verified=True,
                character_identity_preserved=True, native_ready_utc_ms=native['utc_ms'],
                native_transfer_observed_ms=leg['native_transfer_observed_ms'],
                total_to_native_arrival_ms=leg['total_to_native_arrival_ms'])
            self.mark_startup_timing(pending.get('startup_timing'), 'client_world_ready_observed', utc_ms=now_ms)
            self.pending = None
            self.idle_lower(pending.get('from_map_id'), 'player_left')
            return
        if self.zoning_query is None and time.monotonic() >= pending['next_query']:
            if self.monorail_enabled():
                # The .27 report showed five-second translated status helpers
                # competing with loading while waiting for buffered stock logs.
                # Wait on the immediate current-process CLIENT_READY first;
                # then retain fresh endpoint and final exact character queries.
                native = monorail_events.latest_ready(self.map_native_events(target))
                if (native is None or native['utc_ms'] < pending['delivery']['sent_utc_ms']
                        or native['line_sha256'] in pending.get('prior_ready_hashes', [])):
                    return
                pending['arrival_native'] = native
                self._query_start(['-getstatus', '1', str(target)], 'arrival_map')
            else:
                self._query_start(['-getstatus', '3', str(self.CHARACTER_ID)], 'arrival_character')

    def tick_zoning(self):
        if not self.creation_report.get('connected_on_atlas') or not self.creation_report.get('client_pid'):
            return
        now = time.monotonic()
        if now < self.zoning_next:
            return
        self.zoning_next = now + 1
        if not self.enabled_announced:
            self.enabled_announced = True
            self._emit('enabled', current_map_verified=True, zoning_enabled=True)
            self.start_tick_probe()
            self.start_wait_sampler()
        # A corrupt/foreign post-send receipt cannot be treated as proof that
        # no command was sent. Only a fully parsed, unchanged historical receipt
        # can clear this conservative uncertainty flag.
        delivery_path = self.owner.args.state / 'character-zoning-delivery.json'
        unseen_delivery = delivery_path.exists() or delivery_path.is_symlink()
        try:
            now_ms = int(time.time() * 1000)
            if self.monorail_enabled():
                self._observe_station(now_ms)
            delivery = read_request(delivery_path)
            if delivery is not None and delivery == self.delivery_history.get(delivery.get('epoch')):
                unseen_delivery = False
            request = read_request(self.owner.args.state / 'character-zoning-request.json')
            if request is not None:
                old = self.request_history.get(request.get('epoch'))
                if old is not None:
                    require(request == old, 'Accepted zoning preparation receipt changed')
                else:
                    self._accept_prepare(request, now_ms)
            # Before this tick can block in the destination's Python preparation.
            self._sync_station_fps_cap()
            if delivery is not None:
                old = self.delivery_history.get(delivery.get('epoch'))
                if old is not None:
                    require(delivery == old, 'Accepted zoning delivery receipt changed')
                else:
                    unseen_delivery = True
                    self._accept_delivery(delivery, now_ms)
            self.tick_prestart(time.monotonic())
            self.tick_idle()
            self.tick_priorities(time.monotonic())
            if self.pending is None:
                return
            pending, target = self.pending, self.pending['to_map_id']
            now = self._check_preparation_deadline()
            now_ms = int(time.time() * 1000)
            require(pending.get('transfer_requested') or pending.get('native_authorization_issued') or
                    not (self.owner.args.state / 'character-logout.json').exists(),
                    'Preparation cancelled for the requested ordinary save')
            result = self._query_poll()
            now = self._check_preparation_deadline()
            now_ms = int(time.time() * 1000)
            if pending['phase'] == 'arrival':
                self._observe_arrival(result, now_ms)
                return
            if result is not None and result[0] == 'baseline':
                baseline = parse_map_status(result[1], target, allow_missing=True)
                require(baseline.get('not_started') is True, 'Zoning destination already belongs to another process')
                self.map_startup_timing(target)['baseline_destination_not_started'] = True
                pending['baseline'] = baseline
                self._spawn_map(target)
                now = self._check_preparation_deadline()
                now_ms = int(time.time() * 1000)
                pending['phase'] = 'map_ready'
            if pending['phase'] == 'map_ready':
                pacing = self.maps[target].get('scheduler')
                current = self._map_progress(target)
                if pacing is not None and current is not None:
                    pacing.sample()
                    if (isinstance(pacing.report, dict) and pacing.report['changed_threads']
                            and not pacing.report.get('weighted_checkpoint_emitted')):
                        pacing.report['weighted_checkpoint_emitted'] = True
                        self._scheduler_observation('restored' if pacing.restored else 'weighted', pacing)
                if result is not None and result[0] == 'prepared_map':
                    sample = parse_map_status(result[1], target)
                    if ready(sample, target) and self.live_progress(current):
                        if pacing is not None:
                            self._restore_preparation(pacing)
                        logs = self.current_logs()
                        ready_now_ms = int(time.time() * 1000)
                        prior = (monorail_events.latest_ready(self.map_native_events(target))
                                 if self.monorail_enabled() else stock_ready(logs, target, 0, ready_now_ms))
                        current = self._map_progress(target)
                        require(self.live_progress(current), 'Destination progress became stale before readiness')
                        ready_now = self._check_preparation_deadline()
                        ready_now_ms = int(time.time() * 1000)
                        self.mark_startup_timing(self.map_startup_timing(target), 'map_ready_observed',
                            now=ready_now, utc_ms=ready_now_ms)
                        self.maps[target]['ready'] = True
                        pending.update(phase='ready', ready_utc_ms=ready_now_ms, destination_status=sample,
                            prior_ready_hashes=[prior['line_sha256']] if prior else [],
                            preparation_ready_utc_ms=ready_now_ms,
                            preparation_elapsed_ms=ready_now_ms - pending['requested_utc_ms'],
                            native_ready_finished_utc_ms=ready_now_ms,
                            native_ready_elapsed_ms=round((ready_now - pending['native_ready_started_monotonic']) * 1000))
                        self.zoning_report.setdefault('preparations', []).append({key: pending[key]
                            for key in ('epoch', 'from_map_id', 'to_map_id', *PREPARATION_FIELDS)
                            if key in pending})
                        self._emit('ready', current_map_verified=True, destination_ready=True,
                                   mapserver_pid=current['windows_pid'])
                        if pending.get('native_station_request_verified'):
                            self._authorize_station(pending['native_station_request'])
                        return
                now = self._check_preparation_deadline()
                if self.zoning_query is None and self.live_progress(current) and now >= pending['next_query']:
                    pending['next_query'] = now + 10
                    self._query_start(['-getstatus', '1', str(target)], 'prepared_map')
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
            if self.pending is not None:
                pacing = self.maps.get(self.pending['to_map_id'], {}).get('scheduler')
                if pacing is not None:
                    # Restoration failure deliberately escapes this recoverable
                    # preparation branch: never publish ready for weighted tasks.
                    self._restore_preparation(pacing)
            if isinstance(failure, base.Cancelled):
                # Abort is an operation-wide request, not a recoverable cold
                # destination timeout that permits continued gameplay/save.
                raise
            uncertain = unseen_delivery or bool(self.pending and (self.pending.get('transfer_requested')
                or self.pending.get('native_authorization_issued')))
            self.zoning_report['failure'] = {'message': str(failure)[:300], 'transfer_requested': uncertain}
            if self.pending is not None:
                failed_now = time.monotonic()
                timing = self.pending.get('startup_timing')
                if timing is not None and timing['status'] != 'map_readiness_observed':
                    timing.update(status='failed_before_map_readiness', failure_type=type(failure).__name__)
                self.zoning_report['failure'].update(
                    preparation_phase=self.pending.get('preparation_phase', 'native_readiness'),
                    elapsed_since_preparation_started_ms=max(0, round((failed_now
                        - self.pending.get('preparation_started_monotonic', failed_now)) * 1000)),
                    session_budget_extended=False)
            self._emit('failed', message=str(failure)[:300], transfer_requested=uncertain,
                       current_map_verified=not uncertain)
            # Do not continue playing or report an ordinary save after an
            # uncertain handoff. Cleanup preserves the real committed profile.
            if uncertain:
                raise
            self.zoning_report['preparation_failed'] = True
            self.pending = None
            self.zoning_next = float('inf')
        finally:
            # Ready, arrival, failure or a cancelled request lifts the cap.
            self._sync_station_fps_cap()

    def _sync_station_fps_cap(self):
        """Hold the ARM64 client at STATION_FPS_CAP while a trip is prepared.

        The client polls the file once a second (patch 0121) and restores its
        previous cap when the file is gone, unless /maxfps changed it meanwhile.
        A failure here never affects zoning; it is reported and the cap is lifted.
        14.0.18: the file has one writer (frame_cap_writer); this is one of its reasons.
        """
        path = getattr(self.owner, 'armport_fps_cap_file', None)
        record = getattr(self, 'station_fps_cap', None)
        if record is None:
            return
        # Only the ARM64 client (armport_interactive) carries patch 0121.
        record['client_supported'] = path is not None
        if path is None:
            return
        pending = self.pending
        want = (record['error'] is None and pending is not None
                and pending.get('phase') in STATION_FPS_CAP_PHASES and not pending.get('transfer_requested'))
        writer = self.frame_cap_writer()
        if writer is None:
            return
        held = 'station' in writer.wants
        writer.want('station', STATION_FPS_CAP if want else None)
        self.tick_frame_cap()
        if writer.record['error'] is not None and record['error'] is None:
            record['error'] = writer.record['error']         # reported; the station's cap is not asked for again
            writer.want('station', None)
        elif want and not held:
            record['applied'] += 1
        elif held and not want:
            record['removed'] += 1

    # ---- the client's frame cap: one writer, several reasons (14.0.18) ------------------------
    def frame_cap_writer(self):
        """The session's scheduler.FrameCap, made when the ARM64 client's cap file is known; else None."""
        writer = getattr(self, 'frame_cap', None)
        if writer is not None:
            return writer
        path = getattr(self.owner, 'armport_fps_cap_file', None)
        if path is None:
            return None
        work = getattr(self.owner, 'armport_work', None)
        gameplay = getattr(self.ctx, 'report', {}).get('armport_gameplay_fps') or {}
        writer = scheduler.FrameCap(path, None if work is None else Path(work) / 'armport_stdio.txt',
                                    gameplay.get('requested_cap'))
        self.frame_cap = writer
        report = getattr(self, 'zoning_report', None)
        if isinstance(report, dict):
            report['frame_cap'] = writer.record
        choice = os.environ.get(FRAME_CAP_ENV, '')
        if choice.isdecimal() and scheduler.FRAME_CAP_MIN <= int(choice) < scheduler.FRAME_CAP_MAX:
            writer.want('choice', int(choice))
        writer.record['choice'] = writer.wants.get('choice')
        return writer

    def tick_dbserver_acknowledgement(self):
        """The DbServer's own line that its idle wait is on, read again while it has not been seen.

        It is read once when the DbServer is ready (local_login_server); the line is printed at
        the first pass of the main loop, so a few later looks (at most 20, half a second apart)
        make the record independent of which came first. Evidence only.
        """
        try:
            record = (getattr(self, 'creation_report', None) or {}).get('dbserver_idle_wait')
            tries = getattr(self, 'dbserver_ack_tries', 0)
            if (not isinstance(record, dict) or record.get('milliseconds') is None
                    or record.get('acknowledged') is True or tries >= 20):
                return None
            self.dbserver_ack_tries = tries + 1
            self.note_dbserver_acknowledgements(self.process.text())
            return record.get('acknowledged')
        except base.Cancelled:
            raise
        except Exception:
            return None

    def tick_compiled_bins(self, now=None):
        """Once for each data tree with a ready zone server: keep the bins it compiled (14.0.18).

        The Thor's reports hold no startup observation rows for the zone servers the game itself
        asks for (2026-12-20: none), which is where the base class keeps them, so every way a zone
        becomes ready is covered here: 20 s after any zone of a tree is seen ready, that tree's
        compiled definitions are copied beside the trees (keep_single_player_bins). A tree taken
        again from an earlier session is kept from as well. Never the session's failure.
        """
        if getattr(self, 'single_player_content', None) is None:
            return None
        try:
            now = time.monotonic() if now is None else now
            trees = getattr(self, 'compiled_bins_trees', None)
            if trees is None:
                trees = self.compiled_bins_trees = {}
            done = None
            for map_id, owned in list(self.maps.items()):
                runtime = owned.get('runtime') if isinstance(owned, dict) else None
                if runtime is None or owned.get('ready') is not True:
                    continue
                key = Path(runtime).name
                state = trees.get(key)
                if state is None:
                    if len(trees) >= KEEP_COMPILED_BINS_TREES:
                        continue
                    state = trees[key] = {'map_id': map_id, 'ready_seen': now, 'kept': None}
                if state['kept'] is not None or now - state['ready_seen'] < KEEP_COMPILED_BINS_AFTER_SECONDS:
                    continue
                import single_player_content
                data = Path(runtime) / 'data'
                compiled = single_player_content.class_compiled(data)
                started = time.monotonic()
                record = self.keep_single_player_bins(data, compiled)
                state['kept'] = record if record is not None else {'format': 1, 'status': 'class_not_compiled'}
                row = {'map_id': map_id, 'class_compiled': compiled, 'seconds': round(time.monotonic() - started, 3),
                       'record': state['kept']}
                report = getattr(self, 'zoning_report', None)
                if isinstance(report, dict):
                    report.setdefault('compiled_bins_kept', {})[key] = row
                done = row
            return done
        except base.Cancelled:
            raise
        except Exception:
            return None

    def read_app_visibility(self):
        """False when the app has said it is not on screen (app-visibility.json); True otherwise.

        The app writes the file from its own stop and start (ClientRuntime.setUiVisible), as it
        writes memory-pressure.json. A missing, foreign or unreadable file means visible.
        """
        try:
            path = self.owner.args.state / 'app-visibility.json'
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024:
                return True
            data = json.loads(path.read_text())
            if (type(data) is dict and data.get('format') == 1 and data.get('session_id') == self.owner.args.session_id
                    and data.get('visible') is False):
                return False
        except (OSError, ValueError, AttributeError):
            pass
        return True

    def trip_cap_wanted(self, now):
        """Whether the client waits for a zone server that is still loading (a request the game made)."""
        trip = getattr(self, 'frame_cap_trip', None)
        if trip is None:
            return False
        owned = self.maps.get(trip['map_id'])
        # Not launched yet (the start first makes room for it): the client waits already. A start
        # that fails takes the trip away itself (serve_external_maps).
        if (now - trip['since'] > TRIP_FPS_CAP_SECONDS
                or (owned is not None and (owned.get('ready') is True or owned['process'].process.poll() is not None))):
            self.frame_cap_trip = None
            return False
        return True

    def tick_frame_cap(self):
        """Every half second: the lowest cap any reason asks for goes to the client's cap file.

        Reasons: the player's own choice (COH_FRAME_CAP), a trip that is being prepared at a
        station, the app being in the background, and, only when a cap is named for it
        (trip_fps_cap, CI), a zone the game asked for that is still loading. Never the
        session's failure.
        """
        try:
            writer = self.frame_cap_writer()
            if writer is None:
                return None
            now = time.monotonic()
            waiting, trip = self.trip_cap_wanted(now), trip_fps_cap()
            writer.want('trip', trip if waiting and trip is not None else None)
            writer.want('background', None if self.read_app_visibility() else BACKGROUND_FPS_CAP)
            before = writer.file_value
            value = writer.sync()
            if value != before:
                self.ctx.event('frame_cap', format=1, session_id=self.owner.args.session_id, is_success_proof=False,
                               cap=value, reasons=sorted(writer.wants), client_cap=writer.base)
            return value
        except base.Cancelled:
            raise
        except Exception:
            return None

    # The game's own zone travel (COH_STOCK_TRAVEL=1) -------------------------
    def external_maps_options(self):
        if not self.stock_travel_active():
            return super().external_maps_options()
        self.zone_policy = zone_travel.ZoneTravelPolicy(tree_for=self.zone_tree_for,
            running=self.zone_servers, occupied=self.stock_occupied, admit=self.admit_zone_request,
            mission=self.admit_mission_request if (getattr(self, 'mission_maps', False)
                                                   or getattr(self, 'base_maps', False)) else None,
            mission_tree=self.mission_tree,
            capacity=zone_travel.MAX_ZONE_SERVERS + (1 if getattr(self, 'keep_previous_zone', False) else 0))
        self.stock['enabled'] = True
        # Maps this flow owns (started at session start or for a request) are
        # never delinked; every other request goes through the policy.
        return {'session_maps': self.owns_requested_map, 'policy': self.zone_policy}

    def zone_tree_for(self, map_id):
        if map_id == 1 and self.shared_route_possible(1):
            return 'zones'                          # 14.0.15; verified at the start (_route_shared)
        if map_id in (1, 101):
            return 'atlas'
        if map_id == 5:
            if self.kings_row_shared_possible():
                return 'zones'                      # 14.0.12; verified at the start (_route_kings_row)
            return 'kings_row' if getattr(self, 'monorail_qualified', False) is True else None
        if map_id in zone_index.ZONES and getattr(self, 'zone_asset_document', None) is not None:
            return 'zones'
        return None

    # ---- King's Row (14.0.12) and Atlas Park (14.0.15) from the shared zone tree ------------------
    # Both had a server tree of their own, made when first asked for, which no spare can serve:
    # King's Row took 249 s on the Thor on 14.0.11, Atlas Park 249 s on 14.0.14 (118 s making the
    # tree, 120 s of a cold server reading powers the shared tree has prepared). Each keeps its own
    # graph pack; the pack is verified in the shared tree, file by file, before the zone is routed
    # there, and its own tree stays the fallback.
    def _shared_manifest_sha256(self, map_id):
        try:
            if map_id == 5:
                return self.kings_row_beacon_lock['manifest']['sha256']
            import atlas_beacon_package
            assets = self.owner.args.assets
            if (assets / atlas_beacon_package.ARCHIVE).is_file() and (assets / atlas_beacon_package.MANIFEST).is_file():
                return atlas_beacon_package.MANIFEST_SHA256
        except (AttributeError, KeyError, TypeError, OSError, ImportError):
            pass
        return None

    def _kings_refusal_path(self):
        return self.owner.root / KINGS_SHARED_FILE

    def _kings_manifest_sha256(self):
        return self._shared_manifest_sha256(5)

    def shared_route_possible(self, map_id):
        """Whether this own-tree zone may be tried from the shared zone tree. Cheap: names and one small file.

        Not while it runs from its own tree, not after a failed try in this session, and not
        after a MapServer on the shared tree refused its graph (a file kept across sessions,
        for this graph pack). Decided once per session until one of those happens. Atlas Park
        also only where its tree is made on demand: a session that starts on Atlas's own tree
        (CI, and a launch without the game's own travel) keeps it.
        """
        route = SHARED_ROUTES[map_id]
        state = self.__dict__.setdefault(route['state'], {'possible': None, 'reason': None, 'route': None})
        if state['possible'] is False:
            return False
        own = self.maps.get(map_id)
        if own is not None and not MAPS[map_id].get('shared_zone_tree'):
            return False
        if state['possible'] is None:
            reason = None
            try:
                if os.environ.get(route['env'], '1') != '1':
                    reason = 'switched_off'
                elif getattr(self, 'zone_asset_document', None) is None:
                    reason = 'no_zone_assets'
                elif not (isinstance(getattr(self, 'stock', None), dict) and self.stock.get('requested') is True):
                    # 14.0.14 (Thor 14.0.13): asked for, not yet "active". A hero saved in King's Row
                    # has its zone started beside the client, before the DbServer layer of the
                    # game's own travel is installed; "not active yet" was taken as "off" and kept
                    # for the session, so that login used King's Row's own tree (72-103 s).
                    reason = 'needs_the_games_own_zone_travel'
                elif map_id == 1 and getattr(self, 'atlas_layout_decided', False) is not True:
                    # 14.0.16 (Thor 14.0.15, review): asked before the session's layout is known. A hero
                    # saved in Atlas Park has its zone looked up while the saved destination is read
                    # (initial_map_preparation -> zone_tree_for), which is BEFORE the runtime decides
                    # whether Atlas Park's own tree is made at all. That early "no" was kept for the
                    # session, so on the Thor Atlas Park never used the shared tree for Prima, in
                    # either session. Undecided is not an answer: nothing is kept, nothing reported.
                    return False
                elif map_id == 1 and getattr(self, 'atlas_preparation_deferred', False) is not True:
                    reason = 'atlas_is_this_sessions_own_tree'
                elif map_id == 1 and getattr(self, 'atlas_map_runtime', None) is not None:
                    return False                       # its own tree is already made (not kept: it may be unmade)
                elif self._shared_manifest_sha256(map_id) is None:
                    reason = 'graph_pack_not_qualified'
                else:
                    path = self.owner.root / route['file']
                    if path.is_file() and not path.is_symlink() and path.stat().st_size <= 4096:
                        earlier = json.loads(path.read_text())
                        if (type(earlier) is dict and earlier.get('format') == 1 and earlier.get('refused') is True
                                and earlier.get('manifest_sha256') == self._shared_manifest_sha256(map_id)):
                            reason = 'refused_by_a_zone_server_earlier'
            except (OSError, ValueError, AttributeError, TypeError):
                reason = 'state_unreadable'
            state.update(possible=reason is None, reason=reason)
            self._shared_report(map_id)
        return state['possible']

    def kings_row_shared_possible(self):
        return self.shared_route_possible(5)

    def _shared_report(self, map_id, **more):
        route = SHARED_ROUTES[map_id]
        state = getattr(self, route['state'])
        state.update(more)
        row = {'format': 1, 'policy': route['policy'], **state}
        try:
            self.stock[route['report']] = row
        except (AttributeError, TypeError):
            pass

    def _kings_report(self, **more):
        self._shared_report(5, **more)

    def _route_shared(self, map_id):
        """'zones' when this zone's graph is verified in the shared zone tree, else its own tree's name.

        The work a start needs anyway: the shared tree (made once per session) and the graph
        (hashed in full the first time, read back from its marker after that; the check ahead
        does it while a spare waits). MAPS[map_id] follows: a shared zone takes the port of its launch.
        """
        route = SHARED_ROUTES[map_id]
        if map_id in self.maps or map_id in self.stock_starts:
            return 'zones' if MAPS[map_id].get('shared_zone_tree') else route['own']
        chosen, reason, graph = route['own'], None, None
        if self.shared_route_possible(map_id):
            started = time.monotonic()
            state = getattr(self, route['state'])
            try:
                runtime = self.prepare_zone_runtime()['runtime']
                graph = self.install_zone_beacon_graph(map_id, runtime)
                if isinstance(graph, dict) and graph.get('verified') is True and graph.get('map_id') == map_id:
                    chosen = 'zones'
                else:
                    reason = 'graph_not_verified'
            except base.Cancelled:
                raise
            except Exception as failure:
                # Anything at all (14.0.12: an UnboundLocalError in the installer ended the session):
                # the zone then starts from its own tree, and the report says why.
                reason = 'shared_tree_failed: %s: %s' % (type(failure).__name__, str(failure)[:160])
            if chosen != 'zones':
                state['possible'] = False                   # its own tree for the rest of the session
            self._shared_report(map_id, route=chosen, reason=reason, route_seconds=round(time.monotonic() - started, 3),
                                graph=None if not isinstance(graph, dict) else
                                {k: graph.get(k) for k in ('status', 'verified', 'input_files_checked',
                                                           'input_payload_bytes_hashed', 'elapsed_seconds', 'error')})
            try:
                self.ctx.event(route['report'], format=1, session_id=self.owner.args.session_id, route=chosen,
                               reason=reason, seconds=state.get('route_seconds'),
                               graph_status=(graph or {}).get('status') if isinstance(graph, dict) else None)
            except (AttributeError, TypeError):
                pass
        if chosen == 'zones':
            MAPS[map_id]['shared_zone_tree'] = True
        else:
            MAPS[map_id].pop('shared_zone_tree', None)
            MAPS[map_id]['port'] = zone_travel.FIXED_PORTS[map_id]
        return chosen

    def _route_kings_row(self):
        return self._route_shared(5)

    def note_shared_beacons(self, map_id):
        """What this zone's server on the shared tree said about its graph, once per launch.

        "Beacon file not loaded": the world it built is not the one the graph was made for.
        Pets and NPCs do not path on this visit; the shared route is switched off for this
        graph pack (a small file), so the next start uses the zone's own tree again.
        """
        route = SHARED_ROUTES[map_id]
        state = getattr(self, route['state'], None)
        owned = self.maps.get(map_id)
        # 14.0.13: once per launch, not once per session: a second King's Row server that refuses
        # the graph was reported as "loaded" by the first one's verdict (review of 14.0.12).
        if (state is None or owned is None or not MAPS[map_id].get('shared_zone_tree')
                or state.get('beacons_launch_utc_ms') == owned.get('launch_utc_ms', 0)):
            return
        try:
            text = bytes(owned['process'].output[-262144:])
        except (AttributeError, TypeError, KeyError):
            return
        if b'Beacon file not loaded for map' in text:
            verdict = 'not_loaded'
        elif re.search(rb'loading beacons\.\. *done', text) is not None:
            verdict = 'loaded'
        else:
            return
        self._shared_report(map_id, beacons=verdict, beacons_launch_utc_ms=owned.get('launch_utc_ms', 0),
                            beacons_verdicts=state.get('beacons_verdicts', 0) + 1)
        if verdict == 'not_loaded':
            state['possible'] = False
            try:
                path = self.owner.root / route['file']
                temporary = path.with_name(path.name + '.new')
                temporary.write_text(json.dumps({'format': 1, 'refused': True, 'reason': 'beacon_file_not_loaded',
                    'manifest_sha256': self._shared_manifest_sha256(map_id), 'utc_ms': int(time.time() * 1000)}))
                os.replace(temporary, path)
            except OSError:
                pass
        try:
            self.ctx.event(route['beacons_event'], format=1, session_id=self.owner.args.session_id, beacons=verdict)
        except (AttributeError, TypeError):
            pass

    def note_kings_beacons(self):
        for map_id in SHARED_ROUTES:
            self.note_shared_beacons(map_id)

    def stock_occupied(self):
        """The zone the hero is on, asked of the DbServer when a request needs room.

        The stock entity log reaches the guest 30-60 s late (the MapServer
        resends logs every 30 s; Thor 0.13.56: ResumeCharacter in King's Row at
        15:18:33 was read at 15:19:40), so active_map_id can still name the zone
        the hero just left; stopping the "idle" one would then drop the hero.
        One -getstatus 3 probe (only for a third zone) gives the DbServer's own
        answer: during the request the hero is still on the origin map
        (InMapXfer). An owned, ready map other than active_map_id is recorded as
        the arrival it is. None (unknown) makes the policy delink: the game
        says the map failed and the hero stays where they are.
        """
        if self.query_count >= STOCK_PROBE_QUERY_LIMIT:
            return None
        try:
            sample = character.evidence.parse_character_status(
                self.query(['-getstatus', '3', str(self.CHARACTER_ID)], 'stock-occupied'), self.CHARACTER_ID,
                character.CHARACTER, character.ACCOUNT,
                allow_missing=True)
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError):
            return None
        self.stock['occupied_probes'] = self.stock.get('occupied_probes', 0) + 1
        map_id = sample.get('map_id')
        # In a mission the DbServer still names the zone the hero came from as the static map.
        if (sample.get('loaded') is not True or sample.get('connected') is not True or type(map_id) is not int
                or sample.get('static_map_id') != map_id and not mission_map(map_id) or map_id not in self.maps
                or self.maps[map_id].get('ready') is not True):
            return None
        if map_id != self.active_map_id:
            self._stock_arrival(map_id, {'source': 'stock_occupied_probe', 'map_id': map_id,
                                         'in_map_transfer': sample.get('in_map_transfer') is True})
            # Older log lines (this zone's own resume among them) are not a later arrival.
            self.stock_last_arrival_ms = int(time.time() * 1000)
        return map_id

    def zone_servers(self):
        return {map_id: {'ready': owned.get('ready') is True,
                         'port': owned.get('port', MAPS.get(map_id, {}).get('port')),
                         'last_occupied': owned.get('last_occupied', 0), 'mission': mission_map(map_id)}
                for map_id, owned in self.maps.items()}

    # ---- mission maps (0.13.84, test option) --------------------------------------------------

    def admit_mission_request(self, record):
        """None when this non-static request is a mission map that can be started now.

        Otherwise the reason: the request is delinked, the game says the map
        failed and the hero stays where they are. A file under maps/missions
        with mission info is a mission (COH_MISSION_MAPS); a supergroup's base
        is admitted the same way under its own option (COH_SUPERGROUP_BASES,
        0.13.95); arenas, personal bases and other instances are not served.
        """
        reason = None
        name = mission_map_name(record.get('map_name'))
        map_id = record.get('map_id')
        # 0.13.95: a supergroup base is admitted like a mission map, under its own option.
        base_id = base_supergroup(record.get('map_name'), record.get('mission_info'))
        if base_id is not None and not getattr(self, 'base_maps', False):
            reason = 'supergroup_bases_not_enabled'
        elif base_id is None and name is None:
            reason = 'not_a_mission_map'
        elif base_id is None and not self.mission_maps:
            reason = 'mission_maps_not_enabled'
        elif not record.get('mission_info'):
            reason = 'no_mission_info'
        elif (type(map_id) is not int or not 0 < map_id <= MISSION_MAP_ID_LIMIT or map_id in zone_index.ZONES
              or map_id in MAPS and not mission_map(map_id)):
            reason = 'map_id_is_a_zone'
        elif self.initial_zone_pending() or not self.creation_report.get('connected_on_atlas'):
            reason = 'character_not_in_the_world'
        elif self.mission_tree() is None:
            reason = 'zone_assets_not_imported'
        elif mission_map(self.active_map_id):
            reason = 'already_in_a_mission'
        elif self.missions['started'] >= MISSION_START_LIMIT:
            reason = 'mission_start_limit'
        elif (self.owner.args.state / 'character-logout.json').exists():
            reason = 'saving'
        if reason is not None:
            self.missions['refused'].append({'map_id': map_id if type(map_id) is int else None, 'reason': reason,
                'map_name': str(record.get('map_name'))[-120:], 'utc_ms': int(time.time() * 1000)})
            del self.missions['refused'][:-16]
        return reason

    def mission_tree(self):
        """The tree a mission map starts in: the shared zone tree, which holds its geometry."""
        if getattr(self, 'zone_asset_document', None) is not None:
            return zone_travel.MISSION_TREE
        return 'atlas' if os.environ.get(MISSION_TREE_ENV) == 'atlas' else None

    def install_mission_beacon_graph(self, map_id, runtime):
        """A mission map's navigation graph, written into its server's tree before the server loads the map.

        Thor 0.13.95 (20261201-005827): "Beacon file not loaded for map: MAPS/MISSIONS/UNIQUE/
        I21_UNIQUE_MAPS/MERCY_ISLAND/OPERATIVE_KUZMIN/HIDDEN_LONGBOW_BASE.TXT"; owner, 2026-11-30:
        "The mission maps are missing beacon data". The graph comes from the imported navigation
        map pack and is installed only when the tree's map files are the ones it was made from.
        Anything else leaves the mission as before: it starts, without pathing. A supergroup base
        has no map file and no graph. The result is the mission's 'navigation' in the report.
        """
        if not mission_map(map_id) or base_map(map_id):
            return None
        import mission_beacon_package
        started = time.monotonic()
        name = MAPS[map_id]['map_name']
        navigation = os.environ.get('COH_NAVIGATION_MAPS')
        try:
            require(navigation in (None, mission_beacon_package.NAVIGATION_ROOT), 'Unexpected navigation map location')
            found = mission_beacon_package.source(self.owner.args.assets, navigation, name)
            if found['status'] == 'found':
                result = mission_beacon_package.install(found, runtime, name, context=self.ctx)
            else:
                result = {'format': 1, 'verified': False, 'map': name, 'status': found['status'],
                          **{key: found[key] for key in ('version', 'bucket', 'series') if key in found}}
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError, ImportError, struct.error,
                zipfile.BadZipFile) as failure:
            # Never the mission's failure: it starts without pathing, as before 0.13.96.
            result = {'format': 1, 'verified': False, 'map': name, 'status': 'not_installed',
                      'error': (type(failure).__name__ + ': ' + str(failure))[:300]}
        result['elapsed_seconds'] = round(time.monotonic() - started, 6)
        counters = self.missions.setdefault('navigation', {})
        key = {'installed_verified_graph': 'installed', 'reused_verified_graph': 'reused',
               'not_installed': 'not_installed'}.get(result['status'], 'no_graph')
        counters[key] = counters.get(key, 0) + 1
        for row in reversed(self.missions['starts']):
            if row['map_id'] == map_id and 'navigation' not in row:
                row['navigation'] = {k: v for k, v in result.items() if k not in ('format', 'policy', 'map')}
                break
        return result

    def note_mission_beacons(self, map_id):
        """What a mission's server printed about its beacon file, once it is known (report only)."""
        owned = self.maps.get(map_id)
        row = next((r for r in reversed(self.missions['starts']) if r['map_id'] == map_id), None)
        if owned is None or row is None or row.get('base') or 'beacons' in row:
            return
        try:
            text = bytes(owned['process'].output[-262144:])
        except (AttributeError, TypeError, KeyError):
            return
        if b'Beacon file not loaded for map' in text:
            row['beacons'] = 'not_loaded'
        elif re.search(rb'loading beacons\.\. *done', text) is not None:
            row['beacons'] = 'loaded'
        else:
            return
        counters = self.missions.setdefault('navigation', {})
        counters['beacons_' + row['beacons']] = counters.get('beacons_' + row['beacons'], 0) + 1

    def owns_requested_map(self, map_id):
        """Whether a requested map is one this flow runs or is starting (never delinked, never started twice).

        A mission map that has ended is forgotten first: the DbServer may give its id to the next mission.
        """
        if map_id in self.maps and mission_map(map_id):
            self._tick_missions()
        return map_id in self.maps

    def _tick_missions(self):
        """A mission map the hero is not in may end by itself (the mission is over); it is forgotten.

        Never the occupied map: the session's own health check answers for that one.
        """
        for map_id, owned in list(self.maps.items()):
            if (not mission_map(map_id) or map_id == self.active_map_id or map_id in self.stock_starts
                    or owned['process'].process.poll() is None):
                continue
            del self.maps[map_id]
            path = owned['progress_path']
            try:
                if path.exists() or path.is_symlink():
                    path.rename(path.with_name(path.name + '.ended-' + str(len(self.missions['ended']) + 1)))
            except OSError:
                pass
            self.missions['ended'].append({'map_id': map_id, 'exit_code': owned['process'].process.returncode,
                                           'utc_ms': int(time.time() * 1000)})
            del self.missions['ended'][:-32]

    def serve_external_maps(self, supervisor):
        if not self.stock['enabled']:
            return
        self.stock['decisions'] = self.zone_policy.report()['decisions']
        self._tick_early_zone(supervisor)
        entry = supervisor.next_start()
        while entry is not None:
            try:
                self._start_stock_map(supervisor, entry)
            except (base.DiagnosticError, OSError, ValueError, KeyError) as failure:
                if isinstance(failure, base.Cancelled):
                    raise
                supervisor.start_failed(entry, failure)
                self._stock_row(entry)['failure'] = str(failure)[:200]
                self.initial_zone_start_failed(entry, failure)
                trip = getattr(self, 'frame_cap_trip', None)
                if trip is not None and trip.get('map_id') == entry.get('map_id'):
                    self.frame_cap_trip = None          # 14.0.18: no zone is coming; the game is told so
            entry = supervisor.next_start()
        self._tick_stock_starts(supervisor)
        self._tick_missions()
        self.tick_stopping()
        if not getattr(self, 'travel_tick_between_inspections', False):
            self.tick_spare()       # the spare's idle work keeps the five-second cadence (0.13.81)

    def _stock_row(self, entry):
        key = (entry['map_id'], entry['cookie'])
        for row in self.stock['starts']:
            if (row['map_id'], row['cookie']) == key:
                return row
        row = {'map_id': key[0], 'cookie': key[1], 'map_name': entry.get('map_name'),
               'requested_utc_ms': entry.get('seen_utc_ms')}
        self.stock['starts'].append(row)
        del self.stock['starts'][:-32]
        return row

    def _evict_map(self, map_id, reason):
        """Ask a loaded zone server to stop. True when it was asked (or had already exited).

        14.0.11 (review of 14.0.10, finding 2): a request is not an exit. A zone that refuses the
        request stays in self.maps, visible and counted; one that took it moves to self.stopping and
        counts against the room for zone servers until its process has really gone (tick_stopping).
        """
        require(map_id != self.active_map_id and map_id not in self.stock_starts,
                'Refusing to stop the occupied or a starting zone')
        owned = self.maps[map_id]
        now_ms = int(time.time() * 1000)
        try:
            if owned['process'].process.poll() is None:
                owned['process'].process.terminate()
        except OSError as failure:
            self._stopping_event('zone_stop_refused', map_id, owned, reason, error=type(failure).__name__)
            self.stock['evictions'].append({'map_id': map_id, 'reason': reason, 'utc_ms': now_ms,
                                            'refused': type(failure).__name__})
            del self.stock['evictions'][:-32]
            return False
        del self.maps[map_id]
        self.__dict__.setdefault('stopping', []).append({
            'role': 'zone', 'map_id': map_id, 'owned': owned, 'reason': reason, 'requested': time.monotonic(),
            'requested_utc_ms': now_ms, 'retried': 0})
        self._stopping_event('zone_stop_requested', map_id, owned, reason)
        self.memory_mark('zone_stop_%d' % map_id)
        path = owned['progress_path']
        if path.exists() or path.is_symlink():
            # A later start of this zone needs a fresh progress file.
            path.rename(path.with_name(path.name + '.stopped-' + str(len(self.stock['evictions']) + 1)))
        self.stock['evictions'].append({'map_id': map_id, 'reason': reason, 'utc_ms': now_ms})
        del self.stock['evictions'][:-32]
        return True

    def _wait_for_room(self, map_id):
        """Wait, bounded, until every process asked to stop has exited. Seconds waited, or None.

        A request the policy admitted is kept, with its cookie, while the process it displaces
        goes away: the stop was asked once (_evict_map); this follows it (tick_stopping), kills a
        process that ignores the request after STOP_WAIT_KILL_SECONDS and gives up, with a reason
        of its own, at STOP_WAIT_SECONDS. Nothing else starts meanwhile: the loop is here.
        """
        if not self.stopping_alive():
            self.tick_stopping()
            return None
        began = time.monotonic()
        killed = False
        while True:
            self.tick_stopping()
            alive = self.stopping_alive()
            waited = time.monotonic() - began
            if not alive:
                break
            if waited >= STOP_WAIT_SECONDS:
                self._stopping_event('zone_start_waited_in_vain', map_id, alive[0]['owned'], alive[0]['reason'],
                                     waited_seconds=round(waited, 1), still_alive=len(alive))
                raise base.DiagnosticError('A zone server asked to stop has not exited; the new zone was not started')
            if waited >= STOP_WAIT_KILL_SECONDS and not killed:
                killed = True
                for item in alive:
                    try:
                        process = item['owned']['process'].process
                        (process.kill if hasattr(process, 'kill') else process.terminate)()
                        item['retried'] += 1
                    except (OSError, AttributeError, KeyError, TypeError):
                        pass
            if getattr(self.ctx, 'cancelled', lambda: False)() is True:
                raise base.Cancelled('Stopped while a zone server was exiting')
            time.sleep(STOP_WAIT_POLL_SECONDS)
        waited = round(waited, 3)
        try:
            self.ctx.event('zone_start_waited_for_room', format=1, session_id=self.owner.args.session_id,
                           map_id=map_id, waited_seconds=waited, killed=killed)
        except (AttributeError, TypeError):
            pass
        return waited

    def _stop_and_follow(self, role, map_id, owned, reason):
        """Ask a process this session owns to stop and follow it to its exit. The refusal's name, or None.

        For the stops that are not _evict_map's (a spare, a zone started beside the client): asked
        once here; tick_stopping asks again and kills; stopping_alive counts it until it has gone,
        whether or not this first request went through. Never an error.
        """
        try:
            process = owned['process'].process
            if process.poll() is not None:
                return None
            refused = None
            try:
                process.terminate()
            except OSError as failure:
                refused = type(failure).__name__
            self.__dict__.setdefault('stopping', []).append({
                'role': role, 'map_id': map_id, 'owned': owned, 'reason': reason, 'requested': time.monotonic(),
                'requested_utc_ms': int(time.time() * 1000), 'retried': 0})
            self._stopping_event(role + ('_stop_refused' if refused else '_stop_requested'), map_id, owned, reason,
                                 **({'error': refused} if refused else {}))
            return refused
        except (AttributeError, KeyError, TypeError):
            return None

    def _stopping_event(self, name, map_id, owned, reason, **more):
        try:
            self.ctx.event(name, format=1, session_id=self.owner.args.session_id, map_id=map_id,
                           launch_utc_ms=owned.get('launch_utc_ms'), pid=getattr(owned['process'].process, 'pid', None),
                           reason=str(reason)[:80], **more)
        except (AttributeError, KeyError, TypeError):
            pass

    def stopping_alive(self):
        """Zone servers and spares that were asked to stop and whose process has not exited yet."""
        alive = []
        for item in getattr(self, 'stopping', ()) or ():
            try:
                if item['owned']['process'].process.poll() is None:
                    alive.append(item)
            except (AttributeError, KeyError, TypeError):
                continue
        return alive

    def loaded_zone_count(self):
        """Zone servers that hold memory now: the loaded ones and those still on their way out."""
        return len(self.maps) + len([item for item in self.stopping_alive() if item.get('role') == 'zone'])

    def tick_stopping(self):
        """Follow every stop request to the process's real exit; ask again when it lingers. Never an error."""
        items = getattr(self, 'stopping', None)
        if not items:
            return
        now = time.monotonic()
        for item in list(items):
            try:
                process = item['owned']['process'].process
                code = process.poll()
                if code is not None:
                    items.remove(item)
                    self._stopping_event(item['role'] + '_stopped', item['map_id'], item['owned'], item['reason'],
                                         exit_code=code, seconds=round(now - item['requested'], 1), retried=item['retried'])
                    continue
                if now - item['requested'] >= STOP_RETRY_SECONDS * (item['retried'] + 1) and item['retried'] < STOP_RETRIES:
                    item['retried'] += 1
                    try:
                        (process.kill if item['retried'] >= STOP_RETRIES and hasattr(process, 'kill') else process.terminate)()
                        error = None
                    except OSError as failure:
                        error = type(failure).__name__
                    self._stopping_event(item['role'] + '_stop_repeated', item['map_id'], item['owned'], item['reason'],
                                         retried=item['retried'], error=error)
            except (AttributeError, KeyError, TypeError):
                continue

    def tick_zone_cleanup(self):
        """After every confirmed arrival the zone left behind gives way, with or without a spare.

        14.0.11 (review, finding 3): this used to be a step of starting a spare, so with the spare
        off, or with no prepared tree for the destination, both zones stayed loaded. The same
        conditions as before: the hero settled in a ready zone, nothing starting, no save asked
        for, not inside a mission or base (its way out is the zone left), and the DbServer's own
        answer about where the hero is (_make_room_for_spare).
        """
        try:
            if not self.stock_travel_active() or self.stock.get('enabled') is not True:
                return None
            now = time.monotonic()
            if (not self.creation_report.get('connected_on_atlas') or self.initial_zone_pending()
                    or self.pending is not None or self.stock_starts
                    or (self.owner.args.state / 'character-logout.json').exists() or mission_map(self.active_map_id)):
                return None
            active = self.maps.get(self.active_map_id)
            since = getattr(self, 'active_since_monotonic', None)
            if active is None or active.get('ready') is not True or since is None or now - since < SPARE_SETTLE_SECONDS:
                return None
            if len(self.maps) <= 1 + (1 if getattr(self, 'keep_previous_zone', False) else 0):
                return None
            result = self._make_room_for_spare(now)
            self.stock['last_cleanup'] = {'utc_ms': int(time.time() * 1000), 'result': result}
            return result
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, AttributeError, KeyError, TypeError):
            return None

    # ---- memory pressure: the zone left behind during a base visit (14.0.17) -------------------
    def arm_pressure_handoff(self, warning_utc_ms, available_mib):
        """A critical warning that was acted on is remembered for the hero that plays now."""
        try:
            if os.environ.get(PRESSURE_HANDOFF_ENV) == '0':
                return
            self.pressure_handoff = {'warning_utc_ms': warning_utc_ms, 'available_mib': available_mib,
                                     'armed_monotonic': time.monotonic(), 'character_id': self.CHARACTER_ID,
                                     'arrival': None, 'probes': 0, 'next_probe': 0.0}
        except (AttributeError, TypeError):
            pass

    def _pressure_handoff_row(self, result, **fields):
        row = {'utc_ms': int(time.time() * 1000), 'result': result, **fields}
        try:
            rows = self.stock.setdefault('pressure_handoff', {'format': 1, 'policy': PRESSURE_HANDOFF_POLICY,
                                                              'is_success_proof': False, 'rows': []})['rows']
            if not rows or rows[-1].get('result') != result or rows[-1].get('active_map_id') != fields.get('active_map_id'):
                rows.append(row)
                del rows[:-16]
                self.ctx.event('pressure_handoff', format=1, session_id=self.owner.args.session_id, **row)
        except (AttributeError, KeyError, TypeError):
            pass
        return result

    def tick_pressure_handoff(self, now=None):
        """Under critical memory pressure, the zone left for a supergroup base gives way at once.

        Thor 14.0.16 (2026-12-19 02:36-02:37 UTC) and its review. Android said "memory critical"
        20 s after Ralakar connected in Mercy Island. 67 s later he arrived in his base; Mercy
        Island's server (1.8 GB) stayed, as it always does during a base or mission visit (its way
        out is that zone), the base's server had grown to 1.1 GB, and 5 s after the arrival Android
        closed the app. The answer to a warning then was "release the spare": there was none. The
        60 s hold had run out 7 s before the arrival and nothing looked at the warning again.

        Now a critical warning that was acted on stays armed for PRESSURE_HANDOFF_SECONDS, bound to
        the hero. At an arrival, and at every tick after it, the zone left is asked to stop when ALL
        of this holds: the hero is in a supergroup base (ordinary missions are not included yet);
        the base's server is ready; no transfer, zone start, save or logout is under way; exactly
        one other zone is loaded, it is a ready static zone and "keep the previous zone" is off; and
        the DbServer itself says, now, that this hero is connected on the base, not in a transfer,
        with that very zone as the place to return to. The stop is the tracked one (_evict_map):
        the process is counted until it has gone and nothing starts in its place meanwhile. Leaving
        the base then starts the zone again like any zone that is not loaded (a spare, once the
        pressure hold is over, makes that quick).

        Expired, another hero, or done: disarmed. Any doubt: nothing is stopped. Returns the
        result's name, or None when not armed. Never raises except for a cancelled session.
        """
        armed = getattr(self, 'pressure_handoff', None)
        if armed is None:
            return None
        try:
            now = time.monotonic() if now is None else now
            if now - armed['armed_monotonic'] > PRESSURE_HANDOFF_SECONDS:
                self.pressure_handoff = None
                return self._pressure_handoff_row('expired_without_a_base_visit')
            if armed['character_id'] != self.CHARACTER_ID:
                self.pressure_handoff = None
                return self._pressure_handoff_row('disarmed_another_hero_plays')
            if not self.stock_travel_active() or self.stock.get('enabled') is not True:
                return None
            active_id = self.active_map_id
            if not base_map(active_id):
                return None                                         # still armed: the base may come
            active = self.maps.get(active_id)
            others = [map_id for map_id in self.maps if map_id != active_id]
            if (active is None or active.get('ready') is not True or not self.creation_report.get('connected_on_atlas')
                    or self.initial_zone_pending() or self.pending is not None or self.stock_starts
                    or (self.owner.args.state / 'character-logout.json').exists()):
                return 'waiting_for_a_settled_base'
            if not others:
                self.pressure_handoff = None
                return self._pressure_handoff_row('nothing_left_behind', active_map_id=active_id)
            if getattr(self, 'keep_previous_zone', False):
                self.pressure_handoff = None
                return self._pressure_handoff_row('keep_previous_zone_is_on', active_map_id=active_id)
            if (len(others) != 1 or mission_map(others[0]) or self.maps[others[0]].get('ready') is not True):
                return self._pressure_handoff_row('not_exactly_one_ready_static_zone_behind', active_map_id=active_id,
                                                  others=sorted(others)[:4])
            source = others[0]
            arrival = getattr(self, 'active_since_monotonic', None)
            if armed['arrival'] != arrival:
                armed.update(arrival=arrival, probes=0, next_probe=0.0)
            if now < armed['next_probe']:
                return 'waiting_for_the_next_question'
            if armed['probes'] >= PRESSURE_HANDOFF_PROBES or self.query_count >= STOCK_PROBE_QUERY_LIMIT:
                self.pressure_handoff = None
                return self._pressure_handoff_row('hero_not_verified_inside_the_base', active_map_id=active_id,
                                                  source_map_id=source, probes=armed['probes'])
            armed['probes'] += 1
            armed['next_probe'] = now + PRESSURE_HANDOFF_PROBE_SECONDS
            try:
                sample = character.evidence.parse_character_status(
                    self.query(['-getstatus', '3', str(self.CHARACTER_ID)], 'pressure-handoff'), self.CHARACTER_ID,
                    character.CHARACTER, character.ACCOUNT, allow_missing=True)
            except base.Cancelled:
                raise
            except (base.DiagnosticError, OSError, ValueError):
                return 'dbserver_gave_no_answer'
            if not (sample.get('loaded') is True and sample.get('connected') is True
                    and sample.get('in_map_transfer') is False and sample.get('map_id') == active_id
                    and sample.get('static_map_id') == source):
                return 'dbserver_does_not_show_the_hero_settled_in_the_base'
            # Looked at again after the question (it took time): nothing may have begun meanwhile.
            if (self.active_map_id != active_id or self.pending is not None or self.stock_starts
                    or source not in self.maps or (self.owner.args.state / 'character-logout.json').exists()):
                return 'state_changed_during_the_question'
            owned = self.maps[source]
            resident = None
            try:
                resident = scheduler.resident_mib(owned['process'].process.pid)
            except (AttributeError, KeyError, TypeError, OSError, ValueError):
                pass
            stopped = self._evict_map(source, 'memory_pressure_handoff')
            self.pressure_handoff = None
            return self._pressure_handoff_row(
                'previous_zone_asked_to_stop' if stopped else 'previous_zone_refused_the_stop', active_map_id=active_id,
                source_map_id=source, source_resident_mib=resident, probes=armed['probes'],
                seconds_after_arrival=round(now - arrival, 3) if type(arrival) in (int, float) else None,
                seconds_after_warning=round(now - armed['armed_monotonic'], 3),
                warning_available_mib=armed.get('available_mib'))
        except base.Cancelled:
            raise
        except Exception as failure:      # measurement and relief only: never the session's failure
            self.pressure_handoff = None
            return self._pressure_handoff_row('failed_' + type(failure).__name__)

    # ---- memory pressure (14.0.11; review of 14.0.10, finding 4) ------------------------------
    def read_memory_pressure(self):
        """The app's last memory warning for this session, or None: {'level', 'utc_ms'}.

        The app writes memory-pressure.json into the session's state folder from Android's
        onTrimMemory (running low 10, running critical 15, and the stronger levels above).
        """
        try:
            path = self.owner.args.state / 'memory-pressure.json'
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 1024:
                return None
            data = json.loads(path.read_text())
            if (type(data) is dict and data.get('format') == 1 and data.get('session_id') == self.owner.args.session_id
                    and type(data.get('level')) is int and type(data.get('utc_ms')) is int):
                return {'level': data['level'], 'utc_ms': data['utc_ms']}
        except (OSError, ValueError, AttributeError):
            pass
        return None

    def memory_pressure_state(self):
        """'critical', 'low', 'recovering' or None; and what was done about a new critical warning.

        Critical (level 15 or above, or available memory under PRESSURE_CRITICAL_MIB): optional
        work stops and an unassigned spare is released. Preloading waits for PRESSURE_QUIET_SECONDS
        without a new warning. Active play, saves and a zone the game asked for are never touched.
        """
        now = time.monotonic()
        state = self.__dict__.setdefault('pressure', {'seen_utc_ms': 0, 'until': 0.0, 'level': None, 'events': 0})
        warning = self.read_memory_pressure()
        fresh = warning is not None and warning['utc_ms'] > state['seen_utc_ms']
        if fresh:
            state['seen_utc_ms'], state['level'] = warning['utc_ms'], warning['level']
        # Read at every tick of the spare (five seconds apart): one short read of /proc/meminfo.
        available = available_memory_mib()
        state['available_mib'] = available
        # 14.0.14 (Thor 14.0.13): Android said "running critical" (15) with 7,983 MiB available. Its
        # warning is about the device as Android counts it, not about what the game side can still
        # use. A warning is acted on only when available memory is also under a bound (unknown counts
        # as low); otherwise it is recorded as "ignored" and nothing is given up.
        #
        # 14.0.15 (review of 14.0.14): "keep the spare there is" and "start new work" are two
        # decisions. 14.0.14 forgot a warning the moment it found memory roomy: a spare could start
        # on that very tick, the graph check ahead went on, and the same warning was not looked at
        # again when memory then fell (7,983 -> 7,167 -> 5,193 in the review's sequence). Now a fresh
        # warning always holds new work for PRESSURE_QUIET_SECONDS, and a critical one stays
        # pending for that long: every tick compares available memory with the bound again, and an
        # unassigned spare is released the moment it is crossed, without another warning.
        roomy_for_critical = available is not None and available >= PRESSURE_CRITICAL_ROOMY_MIB
        roomy_for_low = available is not None and available >= PRESSURE_LOW_ROOMY_MIB
        if fresh:
            state['until'] = now + PRESSURE_QUIET_SECONDS           # no new spare, no check ahead
            if warning['level'] >= PRESSURE_CRITICAL_LEVEL:
                state['pending_critical_until'] = now + PRESSURE_QUIET_SECONDS
        pending_critical = now < state.get('pending_critical_until', 0.0)
        critical = ((pending_critical and not roomy_for_critical)
                    or (available is not None and available < PRESSURE_CRITICAL_MIB))
        if critical and pending_critical and not fresh and state.get('pending_acted') == state.get('pending_critical_until'):
            critical = available is not None and available < PRESSURE_CRITICAL_MIB    # this warning was answered already
        low = (fresh and warning['level'] >= PRESSURE_LOW_LEVEL and not critical and not roomy_for_low)
        if critical and pending_critical:
            state['pending_acted'] = state.get('pending_critical_until')
        if fresh and not critical and not low:
            state['watching'] = state.get('watching', 0) + 1
            report = getattr(self, 'spare_report', None)
            if isinstance(report, dict):
                rows = report.setdefault('memory_pressure', [])
                rows.append({'utc_ms': int(time.time() * 1000), 'kind': 'watching', 'level': warning['level'],
                             'available_mib': available, 'spare_released': None,
                             'new_work_held_seconds': PRESSURE_QUIET_SECONDS})
                del rows[:-16]
        if critical or low:
            state['until'] = now + PRESSURE_QUIET_SECONDS
            state['events'] += 1
            state['kind'] = 'critical' if critical else 'low'
            released = None
            if critical and self.spare is not None and self.spare.get('assigned') is None and self.pending is None:
                released = True
                self._drop_spare('memory_pressure')
            if critical:
                # 14.0.17: remembered through a transfer the player asks for (tick_pressure_handoff).
                self.arm_pressure_handoff(state.get('seen_utc_ms'), available)
            if fresh:
                self.memory_mark('warning_level_%s' % state.get('level'))
            try:
                self.ctx.event('memory_pressure_response', format=1, session_id=self.owner.args.session_id,
                               # 14.0.16: was "kind=", the event method's own parameter name: a TypeError, caught
                               # below, so this event was never written since 14.0.11 (the report rows were).
                               response=state['kind'], level=state['level'] if fresh else None, available_mib=state.get('available_mib'),
                               spare_released=released, quiet_seconds=PRESSURE_QUIET_SECONDS, events=state['events'])
            except (AttributeError, TypeError):
                pass
            report = getattr(self, 'spare_report', None)
            if isinstance(report, dict):
                rows = report.setdefault('memory_pressure', [])
                rows.append({'utc_ms': int(time.time() * 1000), 'kind': state['kind'], 'level': state['level'] if fresh else None,
                             'available_mib': state.get('available_mib'), 'spare_released': released})
                del rows[:-16]
            return state['kind']
        if now < state['until']:
            return 'recovering'
        return None

    def _start_stock_map(self, supervisor, entry):
        plan = entry['plan']
        map_id = entry['map_id']
        row = self._stock_row(entry)
        self.stock_start_began = None
        received = time.monotonic()
        self.memory_mark('zone_request_%d' % map_id)
        # 14.0.18: the game waits for this zone from now until it is ready (a hold only when a cap
        # is named: trip_fps_cap). The file is written here when no other cap is in it (nothing
        # below looks at it until the launch); with the player's own cap held, the change begins
        # at the next half-second look.
        self.frame_cap_trip = {'map_id': map_id, 'since': received}
        if getattr(getattr(self, 'frame_cap', None), 'file_value', None) is None:
            self.tick_frame_cap()
        # 14.0.13 (review of 14.0.12): the idle zone is asked to stop first, so it goes while King's
        # Row's graph is checked; and what happens before the launch is timed, not hidden: the
        # start's `ready_seconds` began after the check and the wait (5.0 reported for 58.3 elapsed).
        for other in plan['evict']:
            self._evict_map(other, 'room_for_' + str(map_id))
        if map_id in SHARED_ROUTES and plan['tree'] == 'zones':
            # The shared tree only with the graph verified there; else its own tree, as before.
            plan['tree'] = self._route_shared(map_id)
            row['kings_row_route_seconds' if map_id == 5 else 'shared_route_seconds'] = round(time.monotonic() - received, 3)
        # 14.0.12 (Thor 14.0.11, 2026-12-17 01:38:41 UTC): the base asked to stop for King's Row
        # still counted 5 ms later, the launch was refused ("Map failed to start") and the trip was
        # lost; the base had gone 3.3 s after. The trip now waits here for the real exit.
        waited = self._wait_for_room(map_id)
        if waited is not None:
            row['waited_for_room_seconds'] = waited
        started = self.stock_start_began = time.monotonic()
        row['before_launch_seconds'] = round(started - received, 3)
        if plan.get('mission'):
            # The policy admitted it (admit_mission_request); the name is the DbServer's own.
            base_id = base_supergroup(entry.get('mission_map_name'), entry.get('mission_info'))
            if base_id is not None:
                register_base(map_id, base_id, shared_zone_tree=plan['tree'] == zone_travel.MISSION_TREE)
                self.missions['bases']['started'] += 1
            else:
                register_mission(map_id, mission_map_name(entry.get('mission_map_name')),
                                 shared_zone_tree=plan['tree'] == zone_travel.MISSION_TREE)
            row['mission'] = True
            self.missions['starts'].append({'map_id': map_id, 'cookie': entry['cookie'],
                'map_name': MAPS[map_id]['map_name'][-160:], 'mission_info': str(entry.get('mission_info'))[:240],
                'from_map_id': self.active_map_id, 'tree': plan['tree'],
                'requested_utc_ms': entry.get('seen_utc_ms'), **({'base': True} if base_id is not None else {})})
            self.missions['started'] += 1
            del self.missions['starts'][:-MISSION_REPORT_ROWS]
        elif plan['tree'] == 'zones':
            register_zone(map_id)
        # Before 0.13.59 a trip's spawn relabelled the session's initial timing
        # row (its map_id became the trip's; its times stayed the first zone's).
        initial = self.initial_zone_pending()
        timing = (None if initial else self.begin_startup_timing('stock_travel_request',
                  map_id=map_id, epoch=self.epoch + 1, now=started))
        if initial:
            # Announced before the zone's preparation, which runs here and can take minutes.
            self.initial_zone_event('starting', map_id)
        self.stock_spawn_timing = timing
        options = tuple(entry.get('options', {}).get('kept', ()))
        self._remember_request_options(options)
        port, spare = plan['port'], None
        try:
            if self._spare_serves(plan['tree'], options):
                spare = self._assign_spare(map_id, entry['cookie'])
                port = spare['port']
            else:
                if getattr(self, 'spare', None) is not None:
                    # A spare of another tree cannot take this zone; its memory goes to the start.
                    # CI run 43394425425: an Atlas-tree spare, warm after 100.8 s, was dropped here
                    # for a request for map 101, whose tree is also 'atlas'. Record which of the
                    # two conditions (tree, start options) did not hold.
                    try:
                        self._spare_row(self.spare, refused_request={
                            'map_id': map_id, 'tree': plan['tree'],
                            'tree_matches': self.spare['tree'] == plan['tree'],
                            'options_match': self._spare_option_key(options) is not None and
                                self._spare_option_key(self.spare['options']) == self._spare_option_key(options),
                            'requested_options': [str(item)[:32] for item in options[:16]],
                            'spare_options': [str(item)[:32] for item in self.spare['options'][:16]],
                            'spare_alive': self.spare['process'].process.poll() is None})
                    except (KeyError, TypeError, AttributeError):
                        pass
                    self._drop_spare('request_for_another_tree')
                    self._wait_for_room(map_id)               # its memory really back before the start
                self._spawn_map(map_id, cookie=entry['cookie'], port=port, options=options)
        finally:
            self.stock_spawn_timing = None
        owned = self.maps[map_id]
        owned.update(stock=True, cookie=entry['cookie'], port=port, startup_timing=timing,
                     stock_started_monotonic=started)
        self.stock_starts[map_id] = {'entry': entry, 'started': started,
                                     'deadline': started + plan['budget_seconds']}
        supervisor.start_launched(entry, port=port, tree=plan['tree'], evicted=list(plan['evict']))
        row.update(tree=plan['tree'], port=port, evicted=list(plan['evict']),
                   launched_utc_ms=int(time.time() * 1000))
        if spare is not None:
            row['spare'] = {'ordinal': spare['ordinal'], 'warm': spare['warm'],
                            'loaded_seconds_before_request': spare['loaded_seconds'],
                            'loaded_seconds_at_assignment': spare.get('loaded_seconds_at_assignment'),
                            'assignment_graph_seconds': spare.get('assignment_graph_seconds')}

    # ---- the spare zone server (0.13.69) ---------------------------------------------------

    def _spare_tree(self):
        """(tree, runtime) a spare can load now without preparing anything, else (None, reason).

        The shared zone tree, once a zone of it has started in this session (64 of the 67 zones
        live there); for a hero in Atlas Park without it, the Atlas tree (its other instance).
        """
        prepared = getattr(self, 'zone_tree_prepared', None)
        if prepared is not None:
            return 'zones', prepared['runtime']
        active = self.maps.get(self.active_map_id)
        if self.active_map_id in (1, 101) and active is not None and self.zone_tree_for(self.active_map_id) == 'atlas':
            return 'atlas', active['runtime']
        return None, 'no_prepared_tree'

    @staticmethod
    def _spare_option_key(options):
        """The start options that must be equal for a spare to take a request.

        -transient is left out: the server reads it in one place (svr_player.c:473), together with
        an idle exit timeout above zero or -preloadtransient, and every zone server here starts
        with -idleExitTimeout 0. The DbServer adds it for some requests and not for others (Thor
        0.13.75: the trip to map 72 carried it; the zone at Enter Game is started without a
        request), so a spare started from one kind could never serve the other. A request with
        -preloadtransient is never given to a spare.
        """
        options = tuple(options)
        if '-preloadtransient' in options:
            return None
        return tuple(token for token in options if token != '-transient')

    def _spare_serves(self, tree, options):
        spare = getattr(self, 'spare', None)
        key = self._spare_option_key(options)
        return (spare is not None and spare['tree'] == tree and key is not None
                and self._spare_option_key(spare['options']) == key
                and spare['process'].process.poll() is None)

    def _request_options(self):
        """The options of the last zone request (this session's, else an earlier session's), or None."""
        known = getattr(self, 'stock_request_options', None)
        if known is None and not getattr(self, 'stock_request_options_loaded', False):
            self.stock_request_options_loaded = True
            try:
                path = self.owner.root / SPARE_OPTIONS_FILE
                info = os.lstat(path)
                require(stat.S_ISREG(info.st_mode) and info.st_size <= 4096, 'Zone request options file refused')
                value = json.loads(path.read_bytes())
                kept = value['kept']
                require(value.get('format') == 1 and isinstance(kept, list) and len(kept) <= 32
                        and all(isinstance(token, str) and SPARE_OPTION_TOKEN.fullmatch(token) for token in kept),
                        'Zone request options file refused')
                known = self.stock_request_options = tuple(kept)
            except (OSError, ValueError, KeyError, TypeError, AttributeError, base.DiagnosticError):
                known = None
        return known

    def _remember_request_options(self, options):
        if getattr(self, 'stock_request_options', None) == options:
            return
        self.stock_request_options = options
        self.stock_request_options_loaded = True
        try:
            if all(SPARE_OPTION_TOKEN.fullmatch(token) for token in options) and len(options) <= 32:
                path = self.owner.root / SPARE_OPTIONS_FILE
                temporary = path.with_name(path.name + '.new')
                temporary.write_text(json.dumps({'format': 1, 'kept': list(options)}) + '\n')
                os.chmod(temporary, 0o600)
                os.replace(temporary, path)
        except (OSError, AttributeError):
            pass                       # only the next session's first spare waits for a request

    def _spare_row(self, spare, **fields):
        row = next(row for row in self.spare_report['starts'] if row['ordinal'] == spare['ordinal'])
        row.update(fields)
        return row

    def _spare_event(self, status, spare, **fields):
        """For the app's log and CI's trip (which waits for a warm spare before it travels)."""
        self.ctx.event('character_spare_zone', format=1, session_id=self.owner.args.session_id, status=status,
                       ordinal=spare['ordinal'], tree=spare['tree'], generated_utc_ms=int(time.time() * 1000),
                       **fields)

    def _drop_spare(self, reason):
        spare, self.spare = self.spare, None
        # 14.0.13 (review of 14.0.12): a spare whose stop request raised was forgotten while alive,
        # reported as dropped, and a replacement could start beside it: three live servers. It is
        # followed like any stopped process whether the request went through or not; while it lives
        # no spare starts (_spare_wait_reason) and a trip waits for it (_wait_for_room).
        refused = self._stop_and_follow('spare', spare.get('assigned'), spare, reason)
        for path in (spare['progress_path'], spare['assign_path']):
            try:
                if path.exists() or path.is_symlink():
                    path.rename(path.with_name(path.name + '.dropped'))
            except OSError:
                pass
        self._spare_row(spare, outcome='dropped', reason=reason, ended_utc_ms=int(time.time() * 1000),
                        **({'stop_refused': refused} if refused else {}))
        self._spare_event('dropped', spare, reason=reason)

    def _spawn_spare(self, tree, runtime):
        """A zone server that loads everything zones share, then waits for its map id and cookie."""
        ordinal = self.spare_report.get('started', 0) + 1
        options = tuple(self._request_options())
        used = {owned.get('port', MAPS.get(other, {}).get('port')) for other, owned in self.maps.items()}
        if tree == 'atlas':
            # The Atlas tree's spare can only become Atlas Park's other instance: its fixed port.
            port = MAPS[101 if self.active_map_id == 1 else 1]['port']
            require(port not in used, 'Atlas Park instance port is in use')
        else:
            # From the top of the range: the start policy hands out ports from the bottom and does
            # not know the spare's.
            port = next((candidate for candidate in range(zone_travel.LAST_PORT, zone_travel.FIRST_FREE_PORT - 1, -1)
                         if candidate not in used), None)
            require(port is not None, 'No free zone server port')
        character.game.check_game_port(port, socket.SOCK_DGRAM)
        progress = self.runtime / ('character-zoning-spare-%d-progress.bin' % ordinal)
        assign = self.runtime / ('character-zoning-spare-%d-assign.txt' % ordinal)
        for path in (progress, assign):
            require(not path.exists() and not path.is_symlink(), 'Stale spare zone server file')
        environment = dict(self.owner.wine_env, **{character.evidence.GAME_LOOPBACK_ENV: '1',
            character.progress.ENVIRONMENT: base.windows_path(progress)})
        environment = self.map_metrics_environment(environment, runtime)
        environment[SPARE_FILE_ENVIRONMENT] = base.windows_path(assign)
        launch_ms, launch = int(time.time() * 1000), time.monotonic()
        # -map_id 0: not a local (editing) server, and no zone yet. Nothing before the wait reads
        # the map id except the base-map lookup, which the assignment repeats.
        process = self.ctx.start('local-character-zoning-spare-' + str(ordinal), ['/usr/bin/env',
            '--chdir=' + str(runtime), self.owner.args.wine, base.windows_path(runtime / 'MapServer.exe'), '-nogui',
            '-db', '127.0.0.1', *character.mapserver_memory_arguments(), '-nostats', '-udp', str(port), '-tcp', '0',
            '-map_id', '0', '-idleExitTimeout', '0', '-donotautogroup', *character.LOCAL_CLIENT_LINK_OPTIONS(),
            *self.session_map_options(), *character.mapserver_quick_start_arguments(self.runtime), *options],
            env=environment)
        self.spare_report.setdefault('server_quick_start', character.server_quick_start_record())
        self.spare = {'process': process, 'progress_path': progress, 'assign_path': assign, 'tree': tree,
                      'options': options,
                      'runtime': runtime, 'port': port, 'ordinal': ordinal, 'launch_utc_ms': launch_ms,
                      'launch_monotonic': launch, 'warm': False, 'waiting_scan_offset': 0,
                      'server_metrics_enabled': self.server_metrics_enabled}
        self.spare_report['started'] = ordinal
        self.spare_report['starts'].append({'ordinal': ordinal, 'tree': tree, 'port': port,
            'launch_utc_ms': launch_ms, 'beside_map_id': self.active_map_id,
            'available_memory_mib': available_memory_mib(), 'warm': False, 'outcome': None})
        del self.spare_report['starts'][:-12]
        self._spare_event('loading', self.spare)

    def _assign_spare(self, map_id, cookie):
        """Give the spare its zone: its navigation graph, then the assignment the server waits for."""
        spare = self.spare
        require(supported(map_id) and map_id not in self.maps
                and self.loaded_zone_count() < 2 + (1 if getattr(self, 'keep_previous_zone', False) else 0)
                and type(cookie) is int and 0 < cookie < 2 ** 31, 'Invalid spare zone assignment')
        runtime = spare['runtime']
        # 14.0.16 (review of the Thor's 14.0.15): "loaded before the request" was measured after the
        # graph work below (20.6 s for Talos Island), so a spare 1.1 s old read as 21.7 s. Now the
        # age when the request reached it, the age at the assignment, and the graph work between.
        asked = time.monotonic()
        if MAPS[map_id].get('shared_zone_tree'):
            # Before its MapServer loads the map (pets and NPCs path), as _spawn_map does.
            self.install_zone_beacon_graph(map_id, runtime)
            self.install_mission_beacon_graph(map_id, runtime)
            MAPS[map_id]['port'] = spare['port']
        elif mission_map(map_id):
            self.install_mission_beacon_graph(map_id, runtime)
            MAPS[map_id]['port'] = spare['port']       # CI's mission probe in the Atlas tree
        else:
            require(MAPS[map_id]['port'] == spare['port'], 'Spare zone server port differs from its zone')
        now, now_ms = time.monotonic(), int(time.time() * 1000)
        self.mark_startup_timing(self.map_startup_timing(map_id), 'map_spawn_requested', now=now, utc_ms=now_ms)
        temporary = spare['assign_path'].with_name(spare['assign_path'].name + '.new')
        temporary.write_text('ARMPORT_SPARE_ASSIGN_V1 map_id=%d cookie=%d\n' % (map_id, cookie), newline='\n')
        os.replace(temporary, spare['assign_path'])
        self.spare = None
        spare['loaded_seconds'] = round(asked - spare['launch_monotonic'], 3)
        spare['loaded_seconds_at_assignment'] = round(now - spare['launch_monotonic'], 3)
        spare['assignment_graph_seconds'] = round(now - asked, 3)
        self.maps[map_id] = {'process': spare['process'], 'progress_path': spare['progress_path'], 'previous': None,
                             # The character's route into this zone begins at the assignment.
                             'launch_utc_ms': now_ms, 'ready': False, 'scheduler': None, 'idle_token': None,
                             'runtime': runtime, 'launch_monotonic': now,
                             'server_metrics_enabled': spare['server_metrics_enabled'],
                             'crash_scan_offset': spare.get('crash_scan_offset', 0),
                             'spare_ordinal': spare['ordinal']}
        self.map_launch_history.observe(map_id, self.maps[map_id], self.epoch)
        self._spare_row(spare, outcome='assigned', map_id=map_id, assigned_utc_ms=now_ms,
                        loaded_seconds_before_request=spare['loaded_seconds'],
                        loaded_seconds_at_assignment=spare['loaded_seconds_at_assignment'],
                        assignment_graph_seconds=spare['assignment_graph_seconds'], warm=spare['warm'])
        self._spare_event('assigned', spare, map_id=map_id, warm=spare['warm'])
        return spare

    def _spare_layer_available(self):
        if self.spare_report['layer_available'] is None:
            available = False
            if getattr(self, 'server_metrics_enabled', False) is True:
                import armport_server_metrics_contract as metrics
                available = metrics.spare_server_available()
            self.spare_report['layer_available'] = available
        return self.spare_report['layer_available']

    def tick_spare(self):
        """Keep one spare beside the current zone: follow it, or start it when the session allows."""
        report = getattr(self, 'spare_report', None)
        now = time.monotonic()
        if report is None or now < self.spare_next:
            return
        self.spare_next = now + SPARE_TICK_SECONDS
        # 14.0.11 (review, findings 3 and 4): the zone left behind gives way and a memory warning is
        # answered whether or not a spare is wanted.
        self.tick_stopping()
        self.note_kings_beacons()
        pressure = self.memory_pressure_state()
        self.tick_pressure_handoff(now)
        cleanup = self.tick_zone_cleanup()
        if report['requested'] is not True:
            return
        report['memory_pressure_state'] = pressure
        if cleanup is not None:
            # The step that used to be part of asking for a spare has just run; its answer stands
            # for this tick (the DbServer is asked where the hero is once, not twice).
            report['waiting_reason'] = cleanup
            return
        spare = self.spare
        if spare is not None:
            try:
                require(spare['process'].process.poll() is None and not spare['process'].overflow,
                        'Spare zone server exited or overflowed')
                scan_new_console(spare)
            except base.DiagnosticError as failure:
                if isinstance(failure, base.Cancelled):
                    raise
                self._drop_spare(str(failure)[:160])
                return
            if not spare['warm']:
                output = spare['process'].output
                start = max(0, spare['waiting_scan_offset'] - len(SPARE_WAITING))
                if SPARE_WAITING in bytes(output[start:]):
                    spare['warm'] = True
                    self._spare_row(spare, warm=True, warm_seconds=round(now - spare['launch_monotonic'], 3),
                                    available_memory_mib_when_warm=available_memory_mib())
                    self._spare_event('warm', spare, warm_seconds=round(now - spare['launch_monotonic'], 3))
                spare['waiting_scan_offset'] = len(output)
            elif pressure is None:
                # Optional work: not during a memory warning or its quiet period.
                self._check_graph_ahead(spare)
            return
        reason = self._spare_wait_reason(now)
        report['waiting_reason'] = reason
        if reason is not None:
            return
        tree, runtime = self._spare_tree()
        try:
            self._spawn_spare(tree, runtime)
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError) as failure:
            report['waiting_reason'] = 'start_failed: ' + str(failure)[:160]
            self.spare_next = now + 10 * SPARE_TICK_SECONDS

    def _graphs_ahead_must_yield(self):
        """A zone request the DbServer has written and the session has not taken yet, or a save request."""
        try:
            if (self.owner.args.state / 'character-logout.json').exists():
                return True
            # 14.0.15 (review of 14.0.14): a memory warning that arrived since the last look also
            # ends the check (57.5 s of hashing on the Thor); the next tick answers the warning.
            warning = self.read_memory_pressure()
            if warning is not None and warning['utc_ms'] > getattr(self, 'pressure', {}).get('seen_utc_ms', 0):
                return True
            supervisor = getattr(self, 'external_maps', None)
            if supervisor is None:
                return False
            for name in os.listdir(supervisor.directory):
                match = character.external_maps.FILE_NAME.match(name)
                if match and (int(match.group(1)), int(match.group(2))) not in supervisor.requests:
                    return True
        except (OSError, AttributeError):
            pass
        return False

    def _check_graph_ahead(self, spare):
        """One zone's navigation graph, made ready while the warm spare waits (0.13.79, 0.13.80).

        The result is the one a trip to that zone would compute first, and
        install_zone_beacon_graph remembers it for the session as it does between two trips. A
        result that is not a verified graph is forgotten again, so the trip decides for itself.
        Never while a zone is starting or a save is asked for; never an error.
        """
        report = self.spare_report.setdefault('graphs_checked_ahead', [])
        state = self.__dict__.setdefault('graphs_ahead', {'tried': set(), 'next': 0.0, 'order': None, 'rows': None,
                                                          'rows_until': 0.0, 'stopped': 0, 'near': None,
                                                          'failed': False})
        prepared = getattr(self, 'zone_tree_prepared', None)
        now = time.monotonic()
        if state['order'] is not None and not state.get('failed') and state.get('near') != self.active_map_id:
            state['order'] = None                   # 14.0.20: the hero is in another zone; its neighbours now
        if (state['order'] == [] or now < state['next'] or self.pending is not None or self.stock_starts
                or prepared is None or Path(spare['runtime']) != prepared['runtime']
                or self._graphs_ahead_must_yield()):
            return
        known = prepared.get('preparation', {}).get('beacon_graph', {})
        try:
            if state['order'] is None:
                state['near'] = self.active_map_id
                state['order'] = self.graphs_ahead_order(self.active_map_id)
                self.spare_report['graphs_ahead_zones'] = {'near': state['near'], 'zones': list(state['order'])[:32]}
                for own_tree_zone in SHARED_ROUTES:         # 14.0.12 / 14.0.15: their graphs in the shared tree
                    if self.shared_route_possible(own_tree_zone) and own_tree_zone not in self.maps:
                        state['order'].insert(0, own_tree_zone)
            if state['rows'] is None or now >= state['rows_until']:
                state['rows'], state['rows_until'] = {}, now + SPARE_GRAPHS_AHEAD_ROWS_SECONDS
            while state['order']:
                map_id = state['order'][0]
                if map_id in state['tried'] or str(map_id) in known or map_id in self.maps:
                    state['order'].pop(0)
                    continue
                context = GraphsAheadContext(self.ctx, self._graphs_ahead_must_yield)
                cpu = time.process_time()
                try:
                    result = self.install_zone_beacon_graph(map_id, spare['runtime'], context=context, rows=state['rows'])
                except GraphsAheadStopped:
                    self._graphs_ahead_cost(time.monotonic() - now, time.process_time() - cpu, stopped=True)
                    state['stopped'] += 1
                    state['next'] = time.monotonic() + SPARE_GRAPHS_AHEAD_RETRY_SECONDS
                    self.spare_report['graphs_ahead_stopped'] = state['stopped']
                    return
                state['order'].pop(0)
                state['tried'].add(map_id)
                seconds = time.monotonic() - now
                status = (result or {}).get('status')
                if not (isinstance(result, dict) and result.get('verified') is True):
                    known.pop(str(map_id), None)                # the trip itself tries again
                if status != 'reused_verified_graph' or (result or {}).get('input_validation') != 'unchanged_directory_receipt':
                    state['rows'] = None                        # an install wrote into the tree
                    state['next'] = time.monotonic() + 2 * seconds
                cpu_seconds = time.process_time() - cpu
                self._graphs_ahead_cost(seconds, cpu_seconds, installed=status == 'installed_verified_graph')
                if len(report) < SPARE_GRAPHS_AHEAD_REPORT:
                    report.append({'map_id': map_id, 'status': status, 'seconds': round(seconds, 3),
                                   'cpu_seconds': round(cpu_seconds, 3)})
                self.spare_report['graphs_ahead_done'] = len(state['tried'])
                return
        except base.Cancelled:
            raise
        except Exception as failure:
            # Optional work never ends a session (14.0.13): whatever went wrong is recorded and
            # nothing more is checked ahead in this session. A stop or a cancel still passes above.
            if len(report) < SPARE_GRAPHS_AHEAD_REPORT:
                report.append({'map_id': None, 'status': 'error', 'error_type': type(failure).__name__,
                               'error': str(failure)[:160]})
            state['order'] = []                                 # stop trying in this session
            state['failed'] = True

    def graphs_ahead_order(self, near):
        """The zones whose graphs are made ready ahead for a hero in `near` (14.0.20), most likely first.

        zone_travel.likely_zones of the zones that have a graph: the last zones this install's
        heroes entered, then the zones one step from `near`. COH_GRAPHS_AHEAD=all: every zone, in
        zone_graph_order, as 0.13.80 to 14.0.19 did.
        """
        every = self.zone_graph_order(near)
        if os.environ.get(zone_travel.GRAPHS_AHEAD_ENVIRONMENT) == 'all':
            return every
        return zone_travel.likely_zones(near, zone_travel.load_visits(self.owner.root), set(every))

    def _note_zone_visit(self, map_id):
        """14.0.20: a hero is in this city zone now; remembered for later sessions' work ahead. Never an error."""
        try:
            if type(map_id) is int and map_id in zone_index.ZONES:
                zone_travel.note_visit(self.owner.root, map_id)
        except Exception:
            pass

    def _graphs_ahead_cost(self, seconds, cpu_seconds, *, installed=False, stopped=False):
        """14.0.16, measurement only: what the checks ahead cost in this session.

        Thor 14.0.15: 18 checks, 191 s of elapsed work, 11 installs, 2 of the zones visited. Elapsed
        time is not CPU time; this adds this process's own CPU seconds (the hashing runs here) so a
        shorter priority list can be compared on the same route. No policy change.
        """
        try:
            cost = self.spare_report.setdefault('graphs_ahead_cost', {'format': 1, 'checks': 0, 'installs': 0, 'stopped': 0,
                                                                      'elapsed_seconds': 0.0, 'cpu_seconds': 0.0})
            cost['checks'] += 0 if stopped else 1
            cost['installs'] += 1 if installed else 0
            cost['stopped'] += 1 if stopped else 0
            cost['elapsed_seconds'] = round(cost['elapsed_seconds'] + seconds, 3)
            cost['cpu_seconds'] = round(cost['cpu_seconds'] + cpu_seconds, 3)
            visited = sorted({row.get('map_id') for row in self.stock.get('starts', []) if type(row.get('map_id')) is int})
            cost['zones_started_so_far'] = visited[:64]
        except Exception:
            pass

    def _spare_wait_reason(self, now):
        """None when a spare may start now; else why not (recorded, never an error)."""
        if not self.stock_travel_active() or self.stock.get('enabled') is not True:
            return 'needs_the_games_own_zone_travel'
        if self.spare_report.get('started', 0) >= SPARE_START_LIMIT:
            return 'start_limit'
        if self._request_options() is None:
            return 'request_options_unknown'
        if not self.creation_report.get('connected_on_atlas') or self.initial_zone_pending():
            return 'character_not_in_the_world'
        if self.pending is not None or self.stock_starts:
            return 'a_zone_is_starting'
        if self.stopping_alive():
            return 'a_zone_is_stopping'
        if getattr(self, 'pressure', {}).get('until', 0) > now:
            return 'memory_pressure'
        if (self.owner.args.state / 'character-logout.json').exists():
            return 'saving'
        if mission_map(self.active_map_id):
            # The zone the hero came from stays for the way out; a spare would take its place.
            return 'in_a_mission'
        active = self.maps.get(self.active_map_id)
        since = getattr(self, 'active_since_monotonic', None)
        if active is None or active.get('ready') is not True or since is None or now - since < SPARE_SETTLE_SECONDS:
            return 'settling_in_the_zone'
        if not self._spare_layer_available():
            return 'server_without_the_spare_layer'
        if self._spare_tree()[0] is None:
            return 'no_prepared_tree'
        if self.loaded_zone_count() > 1 + (1 if getattr(self, 'keep_previous_zone', False) else 0):
            return self._make_room_for_spare(now) if len(self.maps) > 1 + (1 if getattr(self, 'keep_previous_zone', False) else 0) else 'a_zone_is_stopping'
        memory = available_memory_mib()
        if memory is None or memory < SPARE_MIN_AVAILABLE_MIB:
            return 'low_memory'
        return None

    def _make_room_for_spare(self, now):
        """Two zone servers run: the zone the hero left gives way to the spare (owner: current + spare).

        The DbServer says where the hero is (stock_occupied: the entity log lags by up to a
        minute); only a ready zone the hero is not on is stopped, and never without that answer.
        """
        # 14.0.12 (second review, Thor 14.0.11): the wait between two questions belonged to no
        # arrival, so a hero who arrived within 120 s of the last question kept both zones loaded
        # (Skyway City and King's Row, 1.7 GB each, at the end of that session). Every arrival
        # gets one question of its own once it has settled; repeats for it stay 120 s apart.
        arrival = getattr(self, 'active_since_monotonic', None)
        if arrival != getattr(self, 'spare_room_arrival', None):
            self.spare_room_arrival = arrival
        elif now < self.spare_room_next:
            return 'resident_zone_still_running'
        self.spare_room_next = now + SPARE_ROOM_PROBE_SECONDS
        before = self.active_map_id
        current = self.stock_occupied()
        if current is None:
            return 'hero_zone_unconfirmed'
        if current != before:
            # The probe itself recorded an arrival the entity log had not shown yet: settle first.
            return 'hero_zone_changed'
        idle = [other for other, owned in self.maps.items()
                if other != current and owned.get('ready') is True and other not in self.stock_starts]
        if len(idle) != len(self.maps) - 1:
            return 'another_zone_is_starting'
        if getattr(self, 'keep_previous_zone', False):
            # The zone left last stays (keep_previous_zone); only older ones give way.
            idle.sort(key=lambda other: (self.maps[other].get('last_occupied', 0), other), reverse=True)
            idle = idle[1:]
            self.stock['keep_previous_zone']['kept'] += 1
        for other in idle:
            self._evict_map(other, 'room_for_the_spare')
        return 'made_room'

    def _tick_stock_starts(self, supervisor):
        for map_id, state in list(self.stock_starts.items()):
            entry, now = state['entry'], time.monotonic()
            row = self._stock_row(entry)
            failure = None
            try:
                current = self._map_progress(map_id)
                if self.live_progress(current):
                    self.maps[map_id]['ready'] = True
                    del self.stock_starts[map_id]
                    self.memory_mark('zone_ready_%d' % map_id)
                    self.mark_startup_timing(self.maps[map_id].get('startup_timing'), 'map_ready_observed', now=now)
                    supervisor.start_ready(entry, elapsed_seconds=now - state['started'])
                    row.update(ready=True, ready_seconds=round(now - state['started'], 3))
                    # From the game's request (as the supervisor saw the DbServer's line) to ready.
                    if type(row.get('requested_utc_ms')) is int:
                        row['ready_since_request_seconds'] = round((int(time.time() * 1000) - row['requested_utc_ms']) / 1000, 3)
                    continue
                if now >= state['deadline']:
                    failure = 'not ready within %d s' % zone_travel.START_SECONDS
            except base.DiagnosticError as error:
                if isinstance(error, base.Cancelled):
                    raise
                failure = str(error)
            if failure is not None:
                del self.stock_starts[map_id]
                owned = self.maps.pop(map_id, None)
                # 14.0.15 (review of 14.0.14): this stop was a bare terminate(). A server that lived on
                # was no longer counted, and a spare could start beside it and the hero's zone: three.
                # A refused request raised before the game was told its start had failed. It is
                # followed to its exit like every other stop, and the request is failed once, here.
                if owned is not None:
                    self._stop_and_follow('zone', map_id, owned, 'start_failed')
                supervisor.start_failed(entry, failure, elapsed_seconds=now - state['started'])
                row.update(ready=False, failure=failure[:200], failed_seconds=round(now - state['started'], 3))

    def _observe_stock_move(self, sample):
        """The game's own travel: the character connected on another owned, ready zone."""
        if not getattr(self, 'stock', {}).get('enabled'):
            return
        if self.dynamic_initial() is not None and not self.creation_report.get('connected_on_atlas'):
            # The first connection after a dynamic start is not a trip.
            self.tick_dynamic_initial()
            return
        if sample.get('loaded') is True and sample.get('connected') is True and sample.get('in_map_transfer') is False:
            moved = sample.get('map_id')
            if (type(moved) is int and moved != self.active_map_id and moved in self.maps
                    and (sample.get('static_map_id') == moved or mission_map(moved))
                    and self.maps[moved].get('ready') is True):
                self._stock_arrival(moved, sample)
        elif sample.get('in_map_transfer') is True:
            self.stock['transfer_wait_observed'] += 1

    def _poll_stock_logs(self, now=None):
        """The game's own travel, read from the stock entity log (every POLL_SECONDS).

        Once the connection is proved the base flow stops its translated status
        probes (steady-state policy), so a zone change must be read where the
        game writes it: "Step 1: Ent ... moving to map N" on the current map's
        route, then CLIENT_READY (resumeCharacter) on another owned, ready map's
        route, newer than the last arrival. CI r56z4: the hero reached map 101
        (City_01_01_2 ResumeCharacter) while the samples still said map 1.
        """
        stock = getattr(self, 'stock', {})
        if (not stock.get('enabled') or self.creation_report.get('verified')
                or not self.creation_report.get('connected_on_atlas')):
            return None
        now = time.monotonic() if now is None else now
        if now < self.stock_log_next:
            return None
        self.stock_log_next = now + character.POLL_SECONDS
        now_ms = int(time.time() * 1000)
        if self.stock_last_arrival_ms is None:
            self.stock_last_arrival_ms = self.creation_report.get('client_ready_observed_utc_ms') or now_ms
        logs = self.current_logs()
        if self._poll_hero_switch(logs, now_ms):
            return None
        begun = stock_transfers_begun(logs, self.active_map_id, self.stock_last_arrival_ms, now_ms)
        known = {(row['utc_ms'], row['to_map_id']) for row in stock['transfers_begun']}
        for row in begun:
            if (row['utc_ms'], row['to_map_id']) not in known:
                stock['transfers_begun'].append(row)
                stock['transfer_wait_observed'] += 1
        del stock['transfers_begun'][:-16]
        arrivals = []
        for map_id, owned in self.maps.items():
            if map_id == self.active_map_id or owned.get('ready') is not True or not supported(map_id):
                continue
            floor = max(self.stock_last_arrival_ms + 1, owned['launch_utc_ms'] - 999)
            record = self.stock_ready_now(map_id, floor, now_ms, logs)
            if record is not None:
                arrivals.append(record)
        if not arrivals:
            # No trip: the hero may be back from the game's character list on the zone it left.
            self._poll_reentry(logs, now_ms)
            self._settle_resumes(logs, now_ms)
            return None
        record = max(arrivals, key=lambda r: (r['utc_ms'], r['line_ordinal']))
        # A hero that logged out and came back where its map no longer runs (a mission that ended
        # meanwhile) arrives like a trip; the logout line of the map it left tells the two apart.
        self._note_resume(self.active_map_id, self.stock_last_arrival_ms, record, arrival=True)
        self._settle_resumes(logs, now_ms)
        self.stock_last_arrival_ms = record['utc_ms']
        console = record['log_route'] == CONSOLE_READY_ROUTE
        stock['arrival_source'] = 'zone_console_resume_character' if console else 'stock_entity_log_resume_character'
        self._stock_arrival(record['map_id'], {'source': 'zone_console' if console else 'stock_entity_log',
                                               'map_id': record['map_id'],
                                               'resume_utc_ms': record['utc_ms'], 'log_route': record['log_route'],
                                               'line_sha256': record['line_sha256']})
        return record

    def _other_hero_resume(self, logs, now_ms):
        """(utc_ms, name, map_id) of the newest resume line of another hero of the account since the last arrival, or None."""
        floor = (getattr(self, 'stock_last_arrival_ms', None) or 0) + 1
        account = character.ACCOUNT.encode()
        # Each console is read once: only what a server printed since the last poll (and a line's
        # length before it), every POLL_SECONDS of a session that may last hours.
        # 14.0.11 (review of 14.0.10, finding 1): a read position belongs to one launch of a zone
        # server, not to a map number. A zone that was stopped and started again prints into a new,
        # shorter console; the position kept for the old one hid the returning hero's line.
        scanned = self.__dict__.setdefault('switch_scanned', {})
        found = self.__dict__.setdefault('switch_found', [])
        printed = self.__dict__.setdefault('switch_console_launches', set())
        owned_keys = set()
        for map_id, owned in self.maps.items():
            if owned.get('ready') is not True:
                continue
            try:
                key = (map_id, owned.get('launch_utc_ms'))
                owned_keys.add(key)
                output = owned['process'].output
                start, end = max(0, scanned.get(key, 0) - 256), len(output)
                if end <= scanned.get(key, 0):
                    continue
                for match in CONSOLE_READY.finditer(bytes(output[start:end])):
                    if int(match[2]) == map_id and match[5] == account and int(match[3]) <= 65535:
                        entry = (int(match[1]), match[4].decode('ascii', 'replace'), map_id)
                        printed.add(key)
                        if entry not in found:
                            found.append(entry)
                scanned[key] = end
            except (KeyError, AttributeError, TypeError, ValueError):
                continue
        for key in [key for key in scanned if key not in owned_keys]:
            del scanned[key]
        printed.intersection_update(owned_keys)
        del found[:-16]
        seen = [entry for entry in found if floor <= entry[0] <= now_ms + 999 and entry[1] != character.CHARACTER]
        now = time.monotonic()
        if not seen and not printed and now >= getattr(self, 'switch_names_next', 0):
            # Zone servers without the console line (none of the loaded ones has printed one): the
            # stock entity log, read twice a minute here.
            self.switch_names_next = now + 30
            for map_id, owned in self.maps.items():
                if owned.get('ready') is True and supported(map_id):
                    try:
                        seen.extend((now_ms, name, map_id) for name in entity_ready_names(logs, map_id, floor, now_ms)
                                    if name != character.CHARACTER)
                    except (base.DiagnosticError, OSError, KeyError, AttributeError, TypeError, ValueError) as error:
                        if isinstance(error, base.Cancelled):
                            raise
        return max(seen) if seen else None

    def _poll_hero_switch(self, logs, now_ms):
        """Another saved hero entered from the game's character list: the session follows it. True when it did."""
        if (os.environ.get(HERO_SWITCH_ENV) != '1' or getattr(self, 'hero_baselines', None) is None
                or getattr(self, 'created_in_session', False) or self.pending is not None):
            return False
        entered = self._other_hero_resume(logs, now_ms)
        if entered is None:
            self.switch_waiting = None
            return False
        return self.switch_hero(entered[1], entered[2], entered[0], logs, now_ms)

    def read_back_after_client_quit(self, exit_code):
        """The player closed the game from its own menu: read the hero back before the servers stop.

        Thor 14.0.11 (second review): "Quit" in the game ended the session as a failure ("client
        exited") with the hero's last save, and a supergroup base's new room, never read back.
        The game's own quit logs the hero out; the zone server hands it to the DbServer, which
        writes it a moment later. Here the hero's rows are asked for until they show that logout
        (identity, powers, costume and LoginCount, as at a hero switch), for at most
        HERO_SWITCH_SAVE_SECONDS. The session still ends as "the client exited": this is evidence
        about the save, recorded and reported, not a Save / Finish proof. Never an error.
        """
        record = {'format': 1, 'policy': 'hero_rows_read_back_after_the_games_own_quit_v1',
                  'client_exit_code': exit_code, 'rows_verified': None, 'reason': None}
        started = time.monotonic()
        try:
            if exit_code != 0:
                record['reason'] = 'the_client_did_not_exit_cleanly'
            elif not self.creation_report.get('connected_on_atlas'):
                record['reason'] = 'no_hero_was_in_the_world'
            elif getattr(self, 'created_in_session', False) or getattr(self, 'baseline_snapshot', None) is None:
                record['reason'] = 'a_hero_made_in_this_session_has_no_earlier_rows_to_compare'
            else:
                hero, before = self.CHARACTER_ID, self.baseline_snapshot
                logins = self.creation_report.get('logins_in_session', 1)
                record.update(character_id=hero, map_id=self.active_map_id,
                              expected_login_count=before['login_count'] + logins)
                problem = None
                while True:
                    try:
                        saved = character.validate_character_rows(self.character_rows(hero), self.baseline, self.inventory(),
                            self.schema['expected_attributes'], self.auth_id, existing_identity=before['identity'],
                            expected_login_count=before['login_count'] + logins)
                        if saved is not None:
                            record.update(rows_verified=True, login_count=saved['login_count'])
                            break
                        problem = 'rows_incomplete'             # 14.0.13: not there yet; asked again
                    except base.Cancelled:
                        raise
                    except base.DiagnosticError as error:
                        problem = str(error)[:200]
                    if time.monotonic() - started >= HERO_SWITCH_SAVE_SECONDS:
                        record.update(rows_verified=False, reason='rows_did_not_show_the_logout_in_time', problem=problem)
                        break
                    time.sleep(1)
        except base.Cancelled:
            raise
        except Exception as failure:                              # evidence only: the session is ending anyway
            record.update(rows_verified=False, reason='read_back_failed', error_type=type(failure).__name__,
                          problem=str(failure)[:200])
        record['seconds'] = round(time.monotonic() - started, 3)
        self.creation_report['client_quit_save'] = record
        try:
            self.ctx.report['client_quit_save'] = record
            self.ctx.event('client_quit_save', session_id=self.owner.args.session_id, **record)
        except (AttributeError, TypeError):
            pass
        return record

    def switch_hero(self, name, map_id, resume_ms, logs, now_ms):
        """See HERO_SWITCH_ENV. Returns False while the hero that was left is not yet committed (asked again next poll)."""
        left_id, left_name, left_map = self.CHARACTER_ID, character.CHARACTER, self.active_map_id
        record = self.creation_report.setdefault('heroes', {'format': 1})
        switches = record.setdefault('switches', [])
        require(character.valid_character_name(name) and len(switches) < MAX_HERO_SWITCHES,
                'More heroes entered in one launch than a session follows (%d); use Save character / log out, '
                'then Finish and Play' % MAX_HERO_SWITCHES)
        # Returns of the hero that was left, still waiting for their logout line, are counted first.
        self._poll_reentry(logs, now_ms)
        self._settle_resumes(logs, now_ms, settle=True)
        inventory = self.inventory()
        target = [row for row in inventory if row.get('name') == name and row.get('authname') == character.ACCOUNT]
        # 14.0.9 (owner, 2026-12-13): a hero made in the character list after one has played. Its row
        # was set aside (set_aside_new_heroes); it becomes a hero of the launch, and the session's,
        # once its first save is in the database (LoginCount 1: the zone server saves every hero
        # it holds, a short while after it entered). Until then this is asked again every poll.
        made = [row for row in getattr(self, 'new_heroes', {}).values() if row.get('name') == name] if not target else []
        if made:
            require(len(made) == 1 and len(inventory) == len(self.baseline),
                    'The hero that entered the game is not a hero of this launch; preserve all data and export the report')
            first = self.character_rows(made[0]['containerid']).get('ents', [])
            if not (len(first) == 1 and type(first[0].get('logincount')) is int and first[0]['logincount'] > 0):
                waiting_new = self.__dict__.setdefault('new_hero_waiting', {})
                if name not in waiting_new:
                    waiting_new[name] = time.monotonic()
                    self.ctx.event('hero_made_in_session_waiting_for_first_save', format=1,
                                   session_id=self.owner.args.session_id, character_id=made[0]['containerid'], name=name)
                return False
            target = made
        require(len(target) == 1 and (made or target[0].get('containerid') in self.hero_baselines)
                and target[0]['containerid'] != left_id and len(inventory) == len(self.baseline),
                'The hero that entered the game is not a saved hero of this launch; preserve all data and export the report')
        target_id = target[0]['containerid']
        before, logins = self.baseline_snapshot, self.creation_report.get('logins_in_session', 1)
        waiting = getattr(self, 'switch_waiting', None)
        if waiting is None or waiting['name'] != name:
            waiting = self.switch_waiting = {'name': name, 'since': time.monotonic()}
        # The DbServer writes the hero's logout to SQL a moment after the list shows: rows that are not
        # there yet (or still carry the old LoginCount) are asked for again, for HERO_SWITCH_SAVE_SECONDS.
        # A hero that was left is never a reason to end the session of the one that plays: the result
        # is reported (from_rows_verified).
        saved, problem = None, None
        try:
            saved = character.validate_character_rows(self.character_rows(left_id), self.baseline, inventory,
                self.schema['expected_attributes'], self.auth_id, existing_identity=before['identity'],
                expected_login_count=before['login_count'] + logins)
        except base.Cancelled:
            raise
        except base.DiagnosticError as error:
            problem = str(error)[:200]
        if saved is None and time.monotonic() - waiting['since'] < HERO_SWITCH_SAVE_SECONDS:
            return False
        self.switch_waiting = None
        # The LoginCount each hero had before its next login, as far as this session knows it: the
        # hero that entered is read while it is already in the world, and a save of its zone in that
        # moment would show its new count as if it were the old one.
        counts = self.__dict__.setdefault('hero_login_counts',
                                          {key: value['login_count'] for key, value in self.hero_baselines.items()})
        counts[left_id] = saved['login_count'] if saved is not None else before['login_count'] + logins
        if made:
            # From here it is a hero of the launch like the others; it had no login before this one.
            fresh = [item for item in character.LocalCharacterServer.inventory(self) if item.get('containerid') == target_id]
            require(len(fresh) == 1 and fresh[0].get('name') == name and fresh[0].get('authname') == character.ACCOUNT,
                    'The hero made in this session changed its identity; preserve all data and export the report')
            self.baseline = sorted(self.baseline + fresh, key=lambda item: item['containerid'])
            self.new_heroes.pop(target_id, None)
            counts[target_id] = 0
        known = counts.get(target_id)
        row = {'from_character_id': left_id, 'from_name': left_name, 'from_map_id': left_map,
               'from_logins_in_session': logins, 'from_before_login_count': before['login_count'],
               'from_rows_verified': saved is not None,
               'from_rows_scope': 'identity_powers_costume_and_login_count_as_saved_by_the_games_own_logout',
               'to_character_id': target_id, 'to_name': name, 'to_map_id': map_id, 'resume_utc_ms': resume_ms,
               'observed_utc_ms': now_ms}
        if saved is not None:
            row['from_login_count'] = saved['login_count']
        elif problem is not None:
            row['from_rows_problem'] = problem
        # Every saved hero as it is now, like at a launch; the hero that entered becomes the session's.
        character.LocalCharacterReopenServer.capture_baseline(self, switch_to=target_id, entered_map_id=map_id)
        read = self.baseline_snapshot['login_count']
        if type(known) is int and read == known + 1:
            # Already saved once since it entered: the count before this login is the known one.
            self.baseline_snapshot = dict(self.baseline_snapshot, login_count=known)
            self.creation_report['before_login_count'] = known
            self.creation_report['baseline']['login_count'] = known
            row['to_login_count_read_after_a_save'] = True
        for key, value in self.hero_baselines.items():
            counts.setdefault(key, value['login_count'])
        counts[target_id] = self.baseline_snapshot['login_count']
        row['to_before_login_count'] = self.baseline_snapshot['login_count']
        if made:
            row['to_made_in_session'] = True
            self.creation_report['hero_made_in_session'] = True
        else:
            self.creation_report.pop('hero_made_in_session', None)
        # The entry of this hero is the session's ready record from here on (the save check binds the
        # logout the app asks for to it: local_character_server.stock_zone_binding).
        ready = None
        try:
            ready = console_ready(self.maps[map_id]['process'].output, map_id, resume_ms, now_ms)
            if ready is None and supported(map_id):
                ready = stock_ready(logs, map_id, (getattr(self, 'stock_last_arrival_ms', None) or 0) + 1, now_ms)
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, KeyError, AttributeError, TypeError, ValueError):
            ready = None
        require(ready is not None, 'The entry of the hero that was chosen could not be read again; preserve data and export')
        self.creation_report.update(character_id=target_id, logins_in_session=1, hero_switches=len(switches) + 1,
            client_ready_evidence=ready, client_ready_observed_utc=base.utc(),
            client_ready_observed_utc_ms=max(now_ms, ready['utc_ms']))
        self.resumes_pending = []
        self._at_list_check = None
        self.stock_own_line_due = None
        self.mission_server_left = None
        if map_id != self.active_map_id:
            require(map_id in self.maps and self.maps[map_id].get('ready') is True,
                    'The hero entered a zone this session did not start; preserve data and export')
        # 14.0.16 (Thor 14.0.15): the switch is announced before the arrival it causes, and it is the
        # one record both sides adopt the new hero from. Until now the arrival (already under the new
        # hero's ID) went out first: the app's zone tracker still held the first hero, refused it and
        # every later arrival (a gap in the sequence), and kept "Prima in Atlas Park" for a session
        # that ended as Ralakar in Mercy Island. The guest's own final comparison used the first
        # connection too, so Save character / log out after a switch failed and Finish never came.
        # Everything above is checked by now: the account's saved hero, its rows read again, its
        # entry read from its zone server, and that zone a ready server of this session.
        self.verified_hero_id = target_id
        self.ctx.event('hero_switch_verified', format=1, session_id=self.owner.args.session_id,
                       client_pid=self.creation_report.get('client_pid'),
                       character_id=target_id, name=character.CHARACTER, account=character.ACCOUNT,
                       map_id=map_id, map_name=zone_name(map_id), from_character_id=left_id,
                       from_map_id=self.active_map_id, same_map=map_id == self.active_map_id,
                       baseline_character_id=self.creation_report.get('baseline_character_id'),
                       created_in_session=self.creation_report.get('created_in_session') is True,
                       made_in_session=bool(made), from_rows_verified=saved is not None,
                       switches=len(switches) + 1, entry_utc_ms=resume_ms, next_epoch=getattr(self, 'epoch', 0) + (map_id != self.active_map_id),
                       generated_utc_ms=int(time.time() * 1000))
        if map_id != self.active_map_id:
            self._stock_arrival(map_id, {'source': 'zone_console', 'map_id': map_id, 'resume_utc_ms': resume_ms,
                                         'log_route': CONSOLE_READY_ROUTE, 'hero_switch': True})
        self.stock_last_arrival_ms = max(self.stock_last_arrival_ms or 0, resume_ms)
        self.maps[self.active_map_id]['last_occupied'] = time.monotonic()
        switches.append(row)
        record.update(switch_policy=HERO_SWITCH_POLICY, chosen_character_id=target_id, choice='switched_in_the_character_list')
        # 14.0.10 (Thor, 2026-12-15): Android ended the app as "low memory" eight seconds after a hero made in
        # the session entered Nova Praetoria, with Atlas Park's server (the hero left behind) still loaded
        # beside it. A zone the new hero is not in gives its memory back now; it starts again when asked.
        # 14.0.11 (review, finding 2): only when the hero left behind was read back saved. Otherwise its
        # zone stays until the ordinary cleanup has the DbServer's answer (tick_zone_cleanup).
        if saved is not None:
            row['zones_stop_requested'] = self.stop_zones_left_behind('hero_switched_to_' + str(self.active_map_id))
        else:
            row['zones_stop_deferred'] = 'the_hero_left_was_not_read_back_saved'
        self.ctx.event('hero_switched', format=1, session_id=self.owner.args.session_id,
                       character_id=target_id, name=character.CHARACTER, account=character.ACCOUNT,
                       map_id=self.active_map_id, from_character_id=left_id, from_rows_verified=saved is not None,
                       switches=len(switches), zones_stop_requested=row.get('zones_stop_requested'),
                       zones_stop_deferred=row.get('zones_stop_deferred'))
        return True

    def stop_zones_left_behind(self, reason):
        """Stop every loaded zone server but the occupied one and those still starting; the stopped map IDs.

        Never the spare (it is not in self.maps) and never a failure of the session: a zone that will
        not stop is left as it is.
        """
        stopped = []
        if getattr(self, 'stock', None) is None:
            return stopped
        for other in sorted(set(self.maps) - {self.active_map_id} - set(getattr(self, 'stock_starts', ()) or ())):
            try:
                if self._evict_map(other, reason):
                    stopped.append(other)
            except (base.DiagnosticError, OSError, KeyError, AttributeError):
                continue
        return stopped

    def _poll_reentry(self, logs, now_ms):
        """A resume line of the session's hero on the zone it is already in, later than the last arrival there.

        The game puts a hero that comes back from its character list ("Quit to character
        select") on the map it left. A server that prints the line on its console is read
        there; the stock entity log tells of a server that does not, never of one that does:
        the log repeats the console's line a minute later with another time. Whether the resume
        is a login is decided by _settle_resumes.
        """
        map_id = self.active_map_id
        owned = self.maps.get(map_id)
        if owned is None or owned.get('ready') is not True or getattr(self, 'stock_last_arrival_ms', None) is None:
            return None
        floor = self.stock_last_arrival_ms + 1
        try:
            output, launch = owned['process'].output, owned['launch_utc_ms'] - 999
            if console_ready(output, map_id, launch, now_ms) is not None:
                record = console_ready(output, map_id, floor, now_ms)
            else:
                record = stock_ready(logs, map_id, floor, now_ms) if supported(map_id) else None
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, KeyError, AttributeError, TypeError, ValueError):
            return None
        if record is None:
            return None
        # An arrival read from the DbServer's status comes before the zone's own resume line
        # (CI 47081651651: 0.9 s): the first line after it is the arrival's, unless the hero
        # logged out of this zone since. Such a line leaves no record when it is no login.
        own_line = getattr(self, 'stock_own_line_due', None) == map_id
        self.stock_own_line_due = None
        self._note_resume(map_id, self.stock_last_arrival_ms, record, arrival=own_line)
        self.stock_last_arrival_ms = record['utc_ms']
        owned['last_occupied'] = time.monotonic()
        return record

    def _note_resume(self, left_map_id, floor_ms, record, *, arrival):
        """A resume that is a login if the hero had logged out of left_map_id since floor_ms."""
        pending = self.__dict__.setdefault('resumes_pending', [])
        pending.append({'left_map_id': left_map_id, 'floor_ms': floor_ms // 1000 * 1000,
                        'resume_utc_ms': record['utc_ms'], 'map_id': record['map_id'],
                        'log_route': record['log_route'], 'arrival': arrival, 'seen': time.monotonic()})
        del pending[:-8]

    def _settle_resumes(self, logs, now_ms, settle=False):
        """Count the resumes that followed the game's own logout: each is one more login.

        Every way out of the world to the game's login screen or character list writes
        "[Disconnect:Logout timer expired]" for the hero in the stock entity log of the map it
        was on; a trip to another map writes only "NetLink was closed" (Thor 0.13.98, export
        20261203-060353). That log is up to a minute late, so a resume waits for the line
        (REENTRY_LOGOUT_SECONDS, or until the save check settles it). The saved LoginCount rises
        once for each login, and the save check expects exactly that.
        """
        for item in list(getattr(self, 'resumes_pending', [])):
            left = []
            try:
                if supported(item['left_map_id']):
                    left = [value for value in stock_disconnects(logs, item['left_map_id'], item['floor_ms'], now_ms,
                                                                logout_only=True) if value <= item['resume_utc_ms'] + 999]
            except base.Cancelled:
                raise
            except (base.DiagnosticError, OSError, KeyError, AttributeError, TypeError, ValueError):
                left = []
            if not left and not settle and time.monotonic() - item['seen'] < REENTRY_LOGOUT_SECONDS:
                continue
            self.resumes_pending.remove(item)
            if not left and item['arrival']:
                continue                        # an ordinary trip: nothing to record
            rows = self.zoning_report.setdefault('reentries', [])
            row = {'map_id': item['map_id'], 'resume_utc_ms': item['resume_utc_ms'], 'log_route': item['log_route'],
                   'observed_utc_ms': now_ms, 'counted': bool(left)}
            if item['arrival']:
                row['left_map_id'] = item['left_map_id']
            rows.append(row)
            del rows[:-16]
            if not left:
                row['reason'] = 'no_logout_line_before_this_resume'
                continue
            logins = self.creation_report.get('logins_in_session', 1) + 1
            require(type(logins) is int and logins <= MAX_LOGINS,
                    'The hero came back from the character list more often than a session follows (%d times); '
                    'use Save character / log out, then Play' % MAX_LOGINS)
            self.creation_report['logins_in_session'] = logins
            row.update(logins_in_session=logins, left_utc_ms=max(left))
            self.ctx.event('hero_reentered', format=1, session_id=self.owner.args.session_id,
                           character_id=self.CHARACTER_ID, name=character.CHARACTER, account=character.ACCOUNT,
                           map_id=item['map_id'], logins_in_session=logins)

    def settle_reentry(self):
        """Before the save check: a resume still waiting for its logout line is decided now."""
        if getattr(self, 'stock', {}).get('enabled') and self.creation_report.get('connected_on_atlas'):
            logs, now_ms = self.current_logs(), int(time.time() * 1000)
            self._poll_reentry(logs, now_ms)
            self._settle_resumes(logs, now_ms, settle=True)

    def validate_saved_rows(self, rows, inventory):
        self.settle_reentry()
        return super().validate_saved_rows(rows, inventory)

    def hero_at_the_character_list(self, map_id):
        """Whether the hero left this map by the game's own logout and no arrival has been seen since.

        Read from the stock entity log (it reaches the guest up to a minute late), at most once in
        five seconds.
        """
        now = time.monotonic()
        cached = getattr(self, '_at_list_check', None)
        if cached is not None and cached[0] == map_id and now < cached[1]:
            return cached[2]
        result = False
        try:
            floor = getattr(self, 'stock_last_arrival_ms', None)
            floor = getattr(self, 'ready_floor_ms', 0) if floor is None else floor
            result = stock_logout(self.current_logs(), map_id, floor, int(time.time() * 1000)) is not None
        except base.Cancelled:
            raise
        except (base.DiagnosticError, OSError, ValueError, KeyError, TypeError, AttributeError):
            result = False
        self._at_list_check = (map_id, now + 5, result)
        return result

    def _stock_arrival(self, target, sample):
        now, now_ms = time.monotonic(), int(time.time() * 1000)
        origin = self.active_map_id
        # No resume line of the new zone that is as old as this arrival is a later return from the
        # character list (_poll_reentry); an arrival read without its line counts from now.
        resume = sample.get('resume_utc_ms') if isinstance(sample, dict) else None
        if type(resume) is int:
            self.stock_own_line_due = None
        else:
            # Read without its line (the DbServer's status): the hero may have logged out of the
            # map it left (a mission that ended meanwhile), and this zone's line is still to come.
            floor = getattr(self, 'stock_last_arrival_ms', None)
            if floor is not None:
                source = sample.get('source') if isinstance(sample, dict) else None
                self._note_resume(origin, floor, {'utc_ms': now_ms, 'map_id': target,
                                                  'log_route': source if type(source) is str else 'dbserver_status'},
                                  arrival=True)
            self.stock_own_line_due = target
        self.stock_last_arrival_ms = max(getattr(self, 'stock_last_arrival_ms', None) or 0,
                                         resume if type(resume) is int else now_ms)
        self.maps[origin]['last_occupied'] = now
        self._activate(target)
        self.maps[target]['last_occupied'] = now
        self.epoch += 1
        self.stock['arrivals'] += 1
        # The session budget and the app accept a mission map only by this mark.
        self.creation_report.pop('mission_map', None)
        self.creation_report.pop('supergroup_base', None)
        if mission_map(target):
            self.creation_report['mission_map'] = True
            self.missions['arrivals'] += 1
            if base_map(target):
                self.creation_report['supergroup_base'] = True
                self.missions['bases']['arrivals'] += 1
            for started in reversed(self.missions['starts']):
                if started['map_id'] == target and 'arrived_utc_ms' not in started:
                    started['arrived_utc_ms'] = now_ms
                    break
            self.note_mission_beacons(target)
        elif mission_map(origin):
            self.missions['returns'] += 1
            self.note_mission_beacons(origin)      # if its server had not loaded them at the arrival
        pending = getattr(self, 'mission_server_left', None)
        if pending is not None:
            # The finished mission's server had left before this arrival was seen (map_process_exited).
            if pending['map_id'] == origin:
                pending['row'].update(returned=True, to_map_id=target,
                                      seconds_until_arrival=round(now - pending['monotonic'], 3))
            self.mission_server_left = None
        self.creation_report.update(connected_on_supported_map=True, map_id=target, zoning_epoch=self.epoch,
            monorail_enabled=False, recovery_requested=False, recovery_verified=False,
            ordinary_stuck_observed=False, on_atlas_safe_position=False, stable_ground_verified=False,
            committed_safe_position_verified=False)
        # This accepted arrival binds the map the hero is in from now on
        # (local_character_server.stock_arrival_binds); the session's first ready record stays.
        self.creation_report['stock_arrival'] = {
            'map_id': target, 'observed_utc_ms': now_ms, 'epoch': self.epoch,
            'source': sample.get('source') if isinstance(sample, dict) and isinstance(sample.get('source'), str)
            else 'dbserver_character_status'}
        # The first zone's own start (initial_login) is not a trip's destination start.
        start = next((row for row in reversed(self.stock['starts'])
                      if row['map_id'] == target and row.get('ready') and not row.get('initial_login')), None)
        leg = {'epoch': self.epoch, 'from_map_id': origin, 'to_map_id': target, 'travel_method': 'stock_travel',
               'character_status': sample, 'arrival_observed_utc_ms': now_ms,
               **({'mission': True} if mission_map(target) or mission_map(origin) else {}),
               'destination_started_for_request': start is not None and start.get('arrived_utc_ms') is None,
               'request_to_arrival_ms': (now_ms - start['requested_utc_ms']
                                         if start is not None and start.get('arrived_utc_ms') is None
                                         and type(start.get('requested_utc_ms')) is int else None)}
        if start is not None and start.get('arrived_utc_ms') is None:
            start['arrived_utc_ms'] = now_ms
            self.mark_startup_timing(self.maps[target].get('startup_timing'), 'client_world_ready_observed',
                                     now=now, utc_ms=now_ms)
        self.zoning_report['transfers'].append(leg)
        del self.zoning_report['transfers'][:-32]
        self._emit('arrived', current_map_verified=True, destination_ready=True, travel_method='stock_travel',
                   arrival_native_verified=False, character_identity_preserved=True,
                   from_map_id=origin, **({'mission_map': True} if mission_map(target) else {}),
                   **({'from_mission_map': True} if mission_map(origin) else {}))
        # 14.0.17: figures at the arrival itself, and a pending critical warning answered now, not at
        # the next five-second tick (Android closed the app 5 s after an arrival on 2026-12-19).
        self.memory_mark('arrival_%d' % target)
        self.tick_pressure_handoff()

    def character_evidence(self):
        self.tick_memory_trace(time.monotonic())
        self.tick_loading_priorities(time.monotonic())
        self.remember_reward_connection()
        self.tick_zoning()
        self.tick_external_maps()
        self.tick_dynamic_initial()
        self._poll_stock_logs()
        if self.pending is not None and (self.pending.get('transfer_requested')
                or self.pending.get('native_authorization_issued')):
            return None
        # The ordinary Atlas save path is retained, with only map-scoped native
        # witnesses and read-only finite-map position validation overridden.
        return super().character_evidence()

    def saved_metadata(self, snapshot):
        return dict(super().saved_metadata(snapshot), **self.zoning_saved_metadata())

    def zoning_saved_metadata(self):
        return dict(zoning_enabled=True, connected_on_supported_map=True, map_id=self.active_map_id,
            monorail_enabled=self.monorail_enabled(), zoning_epoch=self.epoch, ordinary_save_after_native_zoning=True)

    def collect_character(self, target):
        """The character flow's own evidence (the reopen's; creation overrides it)."""
        super().collect(target)

    def collect(self, target):
        # Keep the retained archive member for older readers, but identify its
        # actual owning map rather than attributing a Kings console to Atlas.
        if self.map_process is not None:
            self.zoning_report['active_console'] = {'archive_member': 'character-atlas-console.txt',
                'retained_member_name': True, 'map_id': self.active_map_id,
                'map_name': MAPS[self.active_map_id]['name'], 'world': MAPS[self.active_map_id]['world'],
                'port': MAPS[self.active_map_id]['port'], 'session_id': self.owner.args.session_id,
                'launch_utc_ms': self.map_launch_utc_ms}
        self.collect_character(target)
        self.zoning_report['console_scan_work'] = {
            'destination_bytes': sum(row.get('console_bytes_scanned', 0) for row in self.maps.values()),
            'active_bytes': sum(row.get('console_bytes_scanned', 0)
                for row in getattr(self, '_active_console_scans', {}).values()),
            'retained_overlap_bytes_per_sample': 64, 'full_decode_only_on_crash_or_export': True}
        for map_id, owned in self.maps.items():
            if owned['process'] is self.map_process:
                continue
            raw = base.redact(owned['process'].text(), self.ctx.secrets)
            require(len(raw.encode()) <= 16 * 1024 * 1024, 'Zoning server console export exceeded bound')
            base.private_write(target / ('character-zoning-map-' + str(map_id) + '-console.txt'), raw)
            self.zoning_report.setdefault('shared_heap_consoles', {})[str(map_id)] = character.shared_heap_console(raw)
        try:
            self.zoning_report['launch_history'] = self.map_launch_history.collect(
                target, self.maps, self.map_process, self.ctx.secrets)
        except Exception as error:
            self.zoning_report['launch_history'] = {'format': 1, 'available': False,
                'complete': False, 'is_success_proof': False, 'retirement_enabled': False,
                'reason': type(error).__name__[:80]}
        base.private_write(target / 'character-zoning.json', json.dumps(self.zoning_report, indent=2) + '\n')


class LocalCharacterZoningCreationServer(LocalCharacterZoningServer):
    """Character creation with the game's own zone travel (ARM64 client).

    No zone server runs before Enter Game. After the creator, the DbServer asks
    for the new character's starting zone (determineStartMapId: Atlas Park for
    a Primal hero, Mercy Island for a villain, Nova Praetoria for a Praetorian,
    or that side's tutorial); the zone policy starts it, the character enters
    it, and the ordinary creation save is proved there. The creation identity
    (empty account, character ID 1 under any name, committed rows) is the base creation's.
    """
    REPORT_KEY = 'character_creation'
    requires_saved_character = False
    # Set by the reopen constructor; a creation report never carries them.
    REOPEN_FIELDS = ('before_character_id', 'baseline_character_id', 'existing_character_verified',
        'preserved_existing_identity', 'powers_preserved', 'costume_preserved', 'native_client_ready_observed',
        'ordinary_stuck_observed', 'on_atlas_safe_position', 'stable_ground_verified', 'recovery_requested',
        'recovery_verified', 'committed_native_position_verified', 'committed_safe_position_verified', 'operation')

    def __init__(self, owner):
        super().__init__(owner)
        for key in self.REOPEN_FIELDS:
            self.creation_report.pop(key, None)
        # Unknown until the DbServer asks for the starting zone.
        self.active_map_id = None
        self.creation_report['map_id'] = None
        self.zoning_report['scope'] = 'stock_travel_character_creation_starting_zone'

    def initialize(self):
        character.LocalCharacterServer.initialize(self)

    def initial_map_preparation(self):
        self.qualify_monorail_preparation()
        require(self.dynamic_initial_requested(),
                "Creating a character with the game's own zone travel needs the ARM64 client")
        self.begin_initial_zone(None)
        self.startup_preparation_map_id = None
        return None

    def capture_baseline(self):
        character.LocalCharacterServer.capture_baseline(self)

    def login_evidence(self):
        return character.LocalCharacterServer.login_evidence(self)

    def verify_current_identity(self, identity, inventory):
        return character.LocalCharacterServer.verify_current_identity(self, identity, inventory)

    def validate_saved_rows(self, rows, inventory):
        self.settle_reentry()
        return character.LocalCharacterServer.validate_saved_rows(self, rows, inventory)

    def remember_reward_connection(self):
        pass

    def session_identity(self, inventory):
        # The one row that was not there at the start (heroes probe 45784712557: the reopen
        # class's rule, a saved hero among an unchanged inventory, refused the first creation).
        return character.LocalCharacterServer.session_identity(self, inventory)

    def observe_chosen_hero(self):
        return False

    def observe_connected_character(self):
        pass

    def connection_metadata(self):
        initial = self.dynamic_initial()
        require(initial is not None, 'New character connection lacks its starting zone')
        self.verify_initial_connection(initial)
        return {'connected_on_supported_map': True, 'zoning_enabled': True, 'monorail_enabled': False,
                'stock_travel': self.stock.get('enabled') is True, 'starting_zone_map_id': initial['map_id']}

    def saved_metadata(self, snapshot):
        return dict(self.zoning_saved_metadata(), stock_travel=self.stock.get('enabled') is True)

    def collect_character(self, target):
        character.LocalCharacterServer.collect(self, target)


class LocalCharacterZoningCreatedHeroServer(LocalCharacterZoningCreationServer):
    """A Play session whose player made a new hero in the game's character list (0.13.87).

    LocalCharacterZoningServer.adopt_created_hero turns the running session into this class
    when the new hero resumes in its starting zone. The saved heroes were read before login
    and stay the baseline: the new row must be the only change to the account's inventory.
    The report keeps the session's key; the proof says created_in_session.
    """
    REPORT_KEY = 'character_reopen'

    def connection_metadata(self):
        return dict(super().connection_metadata(), created_in_session=True)

    def saved_metadata(self, snapshot):
        return dict(super().saved_metadata(snapshot), created_in_session=True,
                    saved_heroes_unchanged=len(self.baseline))


def creation_identity(proof, session):
    """A new character connected in the starting zone the game started (stock travel)."""
    return (isinstance(proof, dict) and proof.get('session_id') == session
        and character.valid_character_name(proof.get('name')) and proof.get('name') == character.CHARACTER
        and proof.get('account') == 'COHLOCAL'
        and type(proof.get('character_id')) is int and proof['character_id'] == character.HERO_ID
        and type(proof.get('auth_id')) is int and 0 < proof['auth_id'] <= 4294967295
        and type(proof.get('map_id')) is int and 1 <= proof['map_id'] <= 999 and supported(proof['map_id'])
        and all(proof.get(key) is True for key in ('connected_on_atlas', 'connected_on_supported_map',
                                                   'zoning_enabled', 'stock_travel')))


def creation_save_verified(proof, session):
    return (creation_identity(proof, session) and proof.get('verified') is True
        and proof.get('committed_sql_verified') is True and proof.get('requested_logout_observed') is True
        and proof.get('logout_timer_observed') is True
        and proof.get('disconnected_before_sql') is True and proof.get('forced_stop_before_save') is False)


def character_identity(proof, session):
    return (isinstance(proof, dict) and proof.get('session_id') == session
        and character.valid_character_name(proof.get('name')) and proof.get('name') == character.CHARACTER
        and proof.get('account') == 'COHLOCAL'
        and type(proof.get('character_id')) is int and proof['character_id'] == character.HERO_ID
        and type(proof.get('auth_id')) is int and proof['auth_id'] > 0 and supported(proof.get('map_id'))
        # King's Row needs its verified package: the station monorail, or the
        # game's own travel, whose supervisor starts it only from that package
        # (zone_tree_for). Thor 0.13.56: arrival by stock monorail ended here.
        and (proof['map_id'] != 5 or proof.get('monorail_enabled') is True or proof.get('stock_travel') is True)
        and type(proof.get('before_character_id')) is int and proof['before_character_id'] == character.HERO_ID
        and type(proof.get('baseline_character_id')) is int and proof['baseline_character_id'] == character.HERO_ID
        and all(proof.get(k) is True for k in ('zoning_enabled', 'connected_on_atlas',
            'connected_on_supported_map', 'existing_character_verified', 'reopen_verified',
            'preserved_existing_identity', 'native_client_ready_observed')))


def save_verified(proof, session):
    if not character_identity(proof, session):
        return False
    required = ('verified', 'committed_sql_verified', 'requested_logout_observed', 'logout_timer_observed',
        'disconnected_before_sql', 'powers_preserved', 'costume_preserved', 'selected_rows_preserved',
        'committed_native_position_verified')
    if not all(proof.get(k) is True for k in required) or proof.get('forced_stop_before_save') is not False:
        return False
    if type(proof.get('recovery_requested')) is not bool:
        return False
    recovery = ('recovery_verified', 'ordinary_stuck_observed', 'on_atlas_safe_position',
                'stable_ground_verified', 'committed_safe_position_verified')
    if not all(proof.get(k) is proof['recovery_requested'] for k in recovery):
        return False
    before, after, logins = proof.get('before_login_count'), proof.get('login_count'), proof.get('logins_in_session', 1)
    # 14.0.9: a hero made in the character list after another had played had no login before this one.
    floor = 0 if proof.get('hero_made_in_session') is True else 1
    return (type(before) is int and floor <= before < 2**31 - 1 and type(logins) is int and 1 <= logins <= MAX_LOGINS
            and type(after) is int and after == before + logins)
