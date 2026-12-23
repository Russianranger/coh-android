"""The game's own zone travel on the device: which requested zones to start.

With `COH_STOCK_TRAVEL=1` the station wait is gone. Doors, zone tunnels and the
monorail take the stock path: the MapServer freezes the player (untargetable,
invincible), the client shows its loading screen at once, and the DbServer
asks for the destination (external-maps layer). `ExternalMapSupervisor` reads
that request; this policy decides whether the zoning server starts it with the
request's cookie or delinks it, in which case the player is told the map failed
and stays where they were (dbUndoMapXfer).

Memory (owner's choice, 2026-11-05): at most two zone servers, the player's
current zone and one more. A third request first stops the resident zone the
player is not on (the least recently occupied); the current zone and a zone
still starting are never stopped for it.

No zone runs before Enter Game (0.13.59): the first request is the zone the
character is in, or a new character's starting zone, and the owner's admit
hook refuses any other zone until the character has entered that one.
"""
import json
import os
import tempfile
import time

ENABLE_ENVIRONMENT = 'COH_STOCK_TRAVEL'
FORMAT = 1
MAX_ZONE_SERVERS = 2
# The session flow's fixed ports; other zones take the first free port above.
FIXED_PORTS = {1: 7001, 101: 7002, 5: 7003}
FIRST_FREE_PORT = 7004
LAST_PORT = 7099
# Cold start on the Thor: King's Row 191 s with Atlas running (0.13.54), Atlas
# 174 s; a cold tree adds its one-time preparation. Generous, then delink.
START_SECONDS = 900
# A mission map is served from the shared zone tree (its geometry is installed there).
MISSION_TREE = 'zones'


# 14.0.20: the zones worth making ready ahead of a trip ------------------------------------------
# Thor, 2026-12-22 (14.0.18's first session): while the spare zone server waited, the session
# made the navigation graph of every zone ready, 42 zones, 40 of them in full (each new app
# version has a new server data folder, and a stored result does not carry over to it): 231 s of
# processor time and 493 s of work for three zones visited. From 14.0.20 only the zones a hero
# is likely to travel to are done ahead: the last LIKELY_HISTORY zones this install's heroes
# entered, then the first LIKELY_NEIGHBOURS zones one step from the zone the hero is in. Any
# other zone has its graph made when the trip asks for it, as before 0.13.80 (about 12 s on the
# Thor, once per zone and app version).
#
# One step: a door to that zone, or a station of the same monorail, ferry, helicopter or transit
# line. Generated from the game's map files by tools/android/interactive/
# generate_zone_neighbours.py (a door, a line zone, a door, ...); test_zone_neighbours compares.
NEIGHBOURS = {
    1: (6, 5, 7, 8, 12, 9, 23, 10, 55, 11, 62, 82, 81, 85),
    3: (4,),
    4: (3, 6, 10, 73, 82),
    5: (7, 1, 9, 6, 23, 8, 80, 10, 83, 11, 82),
    6: (1, 5, 4, 7, 9, 8, 12, 10, 13, 11, 23, 82, 79),
    7: (1, 6, 5, 9, 8, 10, 12, 11, 23, 82, 62, 78, 84),
    8: (7, 1, 10, 5, 42, 6, 61, 9, 83, 11, 69, 82),
    9: (5, 1, 6, 7, 11, 8, 20, 10, 74, 69, 82),
    10: (4, 1, 8, 5, 21, 6, 83, 7, 85, 9, 11, 82),
    11: (9, 1, 15, 5, 6, 7, 8, 10, 82),
    12: (1, 6, 7),
    13: (6, 23),
    15: (11,),
    18: (23,),
    19: (7,),
    20: (9,),
    21: (10, 22),
    22: (21,),
    23: (1, 5, 6, 7, 13, 18),
    29: (5, 12),
    36: (37, 38, 39),
    37: (36, 38, 42, 83),
    38: (37, 36, 51),
    39: (36, 51, 42),
    41: (1, 71),
    42: (8, 37, 39, 49, 51, 73),
    49: (42, 52),
    51: (38, 39, 42),
    55: (1, 6, 7, 8, 9, 10, 11),
    56: (73, 74, 76, 77),
    60: (15, 61),
    61: (8, 43, 64, 85),
    62: (1, 7, 63),
    63: (62,),
    64: (61, 65, 66, 67),
    65: (64, 66),
    66: (64, 65, 67),
    67: (64, 66),
    68: (6, 8, 9),
    69: (8, 9),
    71: (72, 73, 74, 75, 76, 77),
    72: (83, 71, 73, 74, 75, 76, 77),
    73: (4, 71, 42, 72, 56, 74, 78, 75, 85, 76, 77),
    74: (9, 71, 79, 72, 83, 73, 75, 76, 77),
    75: (71, 72, 73, 74, 76, 77),
    76: (80, 71, 83, 72, 85, 73, 74, 75, 77),
    77: (43, 71, 81, 72, 85, 73, 86, 74, 87, 75, 76),
    78: (7, 73),
    79: (6, 74),
    80: (5, 76),
    81: (1, 77),
    82: (4, 1, 5, 6, 7, 8, 9, 10, 11),
    83: (5, 8, 10, 37, 72, 74, 76, 84),
    84: (7, 83),
    86: (77,),
    87: (77,),
    626: (5, 12),
}
LIKELY_HISTORY = 6
LIKELY_NEIGHBOURS = 8
GRAPHS_AHEAD_ENVIRONMENT = 'COH_GRAPHS_AHEAD'      # "all": every zone, as 0.13.80 to 14.0.19 did
VISITS_FILE = 'zone-visits.json'
VISITS_KEPT = 32


def load_visits(root):
    """{map id: when a hero of this install last entered it (UTC seconds)}; {} when there is no usable file."""
    try:
        path = os.path.join(str(root), VISITS_FILE)
        info = os.lstat(path)
        if not (os.path.isfile(path) and not os.path.islink(path) and 0 < info.st_size <= 65536
                and info.st_uid == os.geteuid()):
            return {}
        with open(path, 'rb') as source:
            value = json.loads(source.read(65537))
        rows = value['visits']
        if value.get('format') != 1 or not isinstance(rows, dict) or len(rows) > 4 * VISITS_KEPT:
            return {}
        visits = {}
        for name, when in rows.items():
            if not (isinstance(name, str) and name.isdecimal() and len(name) <= 5 and type(when) in (int, float)
                    and 0 < when < 1 << 40):
                return {}
            visits[int(name)] = when
        return visits
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def note_visit(root, map_id, now=None):
    """Remember that a hero entered this zone. Best effort: a session never depends on it."""
    try:
        if type(map_id) is not int or not 0 < map_id < 100000:
            return False
        visits = load_visits(root)
        visits[map_id] = int(time.time() if now is None else now)
        newest = sorted(visits.items(), key=lambda row: (-row[1], row[0]))[:VISITS_KEPT]
        raw = json.dumps({'format': 1, 'visits': {str(key): when for key, when in sorted(newest)}},
                         sort_keys=True, separators=(',', ':')).encode()
        descriptor, name = tempfile.mkstemp(prefix='.zone-visits-', dir=str(root))
        try:
            with os.fdopen(descriptor, 'wb') as output:
                output.write(raw)
            os.chmod(name, 0o600)
            os.replace(name, os.path.join(str(root), VISITS_FILE))
        finally:
            if os.path.lexists(name):
                os.unlink(name)
        return True
    except (OSError, ValueError, TypeError):
        return False


def likely_zones(near, visits, available):
    """The zones to make ready ahead for a hero in `near`, most likely first (see above).

    `available`: the zones that have a navigation graph. `near` itself is never listed (its
    server runs).
    """
    order = []
    recent = sorted(((when, map_id) for map_id, when in visits.items()), key=lambda row: (-row[0], row[1]))
    for _, map_id in recent:
        if len(order) >= LIKELY_HISTORY:
            break
        if map_id in available and map_id != near and map_id not in order:
            order.append(map_id)
    added = 0
    for map_id in NEIGHBOURS.get(near, ()):
        if added >= LIKELY_NEIGHBOURS:
            break
        if map_id in available and map_id != near and map_id not in order:
            order.append(map_id)
            added += 1
    return order


def requested():
    return os.environ.get(ENABLE_ENVIRONMENT) == '1'


class ZoneTravelPolicy:
    """policy(record, options) for ExternalMapSupervisor.

    tree_for(map_id) -> a tree label the owner can prepare, or None;
    running() -> {map_id: {'ready': bool, 'port': int, 'last_occupied': float}};
    occupied() -> the map id the player is on, or None when unknown;
    admit(map_id) -> None, or the reason a request is refused before anything
    else is checked (the zone a character first enters: only its own);
    mission(record) -> None when this non-static request is a mission map the
    owner can start, else the reason it is refused; mission_tree() -> the tree
    it starts in (the shared zone tree, where its geometry is installed).
    Without the hook every non-static request is delinked, as before 0.13.84.
    """

    def __init__(self, *, tree_for, running, occupied, capacity=MAX_ZONE_SERVERS, admit=None, mission=None,
                 mission_tree=None):
        if type(capacity) is not int or capacity < 1:
            raise ValueError('Invalid zone server capacity')
        self.tree_for = tree_for
        self.running = running
        self.occupied = occupied
        self.admit = admit
        self.mission = mission
        self.mission_tree = mission_tree
        self.capacity = capacity
        self.decisions = []

    def port(self, map_id, maps):
        used = {state.get('port') for state in maps.values()}
        if map_id in FIXED_PORTS:
            return FIXED_PORTS[map_id] if FIXED_PORTS[map_id] not in used else None
        for port in range(FIRST_FREE_PORT, LAST_PORT + 1):
            if port not in used:
                return port
        return None

    def __call__(self, record, options):
        decision = self.decide(record)
        self.decisions.append({'map_id': record['map_id'], 'cookie': record['cookie'],
                               'decision': decision[0],
                               'detail': decision[1] if decision[0] == 'delink' else dict(decision[1])})
        del self.decisions[:-16]
        return decision

    def decide(self, record):
        map_id = record['map_id']
        mission = record['is_static'] != 1
        if mission:
            if self.mission is None:
                return 'delink', 'not_static'      # other instances (bases, arenas): not served
            refused = self.mission(record)
            if refused is not None:
                return 'delink', refused
            tree = MISSION_TREE if self.mission_tree is None else self.mission_tree()
        else:
            refused = self.admit(map_id) if self.admit is not None else None
            if refused is not None:
                return 'delink', refused
            tree = self.tree_for(map_id)
            if tree is None:
                return 'delink', 'zone_not_served'
        maps = self.running()
        if map_id in maps:
            return 'delink', 'already_running'     # the DbServer asks only for maps it lacks
        evict = []
        if len(maps) >= self.capacity:
            current = self.occupied()
            if current is None:
                return 'delink', 'player_zone_unknown'
            # A mission map the hero has left goes first; then the zone left longest ago.
            idle = sorted((other for other, state in maps.items() if other != current and state.get('ready')),
                          key=lambda other: (not maps[other].get('mission'), maps[other].get('last_occupied', 0), other))
            need = len(maps) - self.capacity + 1
            if len(idle) < need:
                return 'delink', 'capacity'
            evict = idle[:need]
        remaining = {other: state for other, state in maps.items() if other not in evict}
        port = self.port(map_id, remaining)
        if port is None:
            return 'delink', 'no_port'
        plan = {'tree': tree, 'evict': evict, 'port': port, 'budget_seconds': START_SECONDS}
        if mission:
            plan['mission'] = True
        return 'start', plan

    def report(self):
        return {'format': FORMAT, 'capacity': self.capacity, 'decisions': list(self.decisions)}
