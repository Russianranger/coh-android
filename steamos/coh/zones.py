"""The zone servers: one for every map a hero is in, opened when the game asks and closed when left behind.

DbServer writes a small file for each map it needs: at the hero list, at a gate or a tram, at a
mission's door (patches/external-maps). The hero sees the loading screen until that map's server
is ready. So that this takes seconds, one server always waits with everything loaded that all
maps share (a "spare", patches/mapserver-zone-travel) and only has to be told which map it is.

A zone the hero has left is closed. The zone outside a mission stays, it is the way out; and an
unfinished mission stays for a while, because a defeated hero wakes up in the hospital and goes back.
"""
import json
import re
import time

from . import paths
from .common import RUN, SERVER, note, progress, remove_tree, say, seconds, write_private
from .measure import available_memory
from .servers import ENDED, REQUESTS, last_words
from .unpack import spelled
from .wine import windows_path

PORTS = range(7001, 7100)
OPENING = 300                 # seconds a map may take to open
AHEAD = 8                     # seconds of quiet after an arrival before the next server is loaded: the game loads too
SETTLED = 20                  # seconds of quiet before a server is closed
STRANDED = 8                  # so long after a map ended a hero on the way into it should be back
UNFINISHED = 15 * 60          # an unfinished mission waits this long for the hero
AT_MOST = 3                   # servers at once, the spare among them; each holds up to 2 GB
ROOM = 3_500_000_000          # this much memory must be free before one is loaded ahead
SCARCE = 1_200_000_000        # with less than this only the hero's own maps stay

FILE = re.compile(r'map-([1-9]\d*)-([1-9]\d*)\.json')
MISSION = re.compile(r'maps/missions/(?:[^/]+/)+[^/]+\.txt')
BASE = re.compile(r'Base\(supergroupid=[1-9]\d*,userid=0\)', re.I)
ARRIVED = re.compile(r'^ARMPORT_CLIENT_READY_V1 utc_ms=(\d+) map_id=(\d+) port=\d+ name="([^"]*)"')
NAME_LINE = re.compile(r'(?mi)^"(maps/city_zones/[^"]+\.txt)"\s*,?\s*"([^"]+)"')

# What DbServer adds to a map's command and a map's server should hear. The rest of the command is
# for a server farm; the package sets its own (Servers.start_map).
WITH_VALUE = {'-aggrocap', '-targetcapmode', '-clientlogouttime', '-maxLevel', '-maxCoHLevel', '-maxCoVLevel', '-xpscale',
              '-influencescale', '-prestigescale', '-aescale', '-aeinfluencescale', '-aeprestigescale', '-ticketscale',
              '-blockedmapkeys', '-WeeklyTFTokens'}
WITHOUT_VALUE = {'-completebrokentasks'}
VALUE = re.compile(r'[-A-Za-z0-9_.,:]{1,200}')
USUAL = ('-maxLevel', '50', '-aggrocap', '17', '-targetcapmode', '1')  # what the shipped servers.cfg makes of it


def options_of(command):
    words, kept = command.split(), []
    for at, word in enumerate(words):
        if word in WITHOUT_VALUE:
            kept.append(word)
        elif word in WITH_VALUE and at + 1 < len(words) and VALUE.fullmatch(words[at + 1]):
            kept += [word, words[at + 1]]
    return tuple(kept)


def read_request(path):
    """What DbServer asks for, or None when the file is not a request of its making."""
    try:
        value = json.loads(path.read_text(encoding='ascii'))
        number, cookie = (int(part) for part in FILE.fullmatch(path.name).groups())
        if value['format'] != 1 or (value['map_id'], value['cookie']) != (number, cookie):
            raise ValueError('it names another map')
        return {'number': number, 'cookie': cookie, 'order': int(value['sequence']), 'name': str(value['map_name']),
                'fixed': value['is_static'] == 1, 'ahead': value['preload_transient'] == 1,
                'info': str(value['mission_info']), 'options': options_of(value['command'])}
    except (OSError, ValueError, KeyError, TypeError) as error:
        note(f'request {path.name}: {type(error).__name__}: {error}')
        return None


def kind_of(request):
    """'zone', 'mission' or 'base'; None for a map this package does not open: an arena, or the base of a hero without a
    supergroup, which the game's makers left unfinished (no room can be joined to its entrance)."""
    if request['ahead']:
        return None
    if request['fixed']:
        return 'zone'
    if MISSION.fullmatch(paths.map_key(request['name'])) and request['info']:
        return 'mission'
    return 'base' if BASE.fullmatch(request['name']) else None


_names = None


def title_of(name, kind='zone'):
    """What the game itself calls this map."""
    global _names
    if kind != 'zone':
        return {'mission': 'a mission', 'base': 'the supergroup base'}[kind]
    if _names is None:
        try:
            text = spelled(SERVER, 'data/texts/english/menumessages.ms').read_text(encoding='utf-8', errors='replace')
        except OSError:
            text = ''
        _names = {paths.map_key(file): shown.strip("'") for file, shown in NAME_LINE.findall(text)}
    return _names.get(paths.map_key(name)) or re.sub(r'(?i).*[\\/]|\.txt$', '', name)


class MapServer:
    """One zone server program. A spare has no map yet."""

    def __init__(self, child, port, options, assignment=None):
        self.child, self.port, self.options, self.assignment = child, port, options, assignment
        self.number = self.name = self.kind = None
        self.title = 'a server loaded ahead'
        self.asked = self.opened = self.left = None
        self.patience = OPENING
        self.loaded = False      # a spare: everything is loaded, it waits for its map
        self.was_spare = False   # it was waiting, loaded, when its map was asked for
        self.paths = None        # None: this map has no path map; else 'installed', 'loaded' or 'refused'
        self.finished = False    # it has also read what it leaves for after the opening (ARMPORT_DEFER_ZONE_LOADS)

    def becomes(self, number, name, kind, has_paths):
        self.number, self.name, self.kind, self.title = number, name, kind, title_of(name, kind)
        self.paths = 'installed' if has_paths else None


class Zones:
    def __init__(self, servers, database):
        self.servers, self.database = servers, database
        self.maps, self.spare = {}, None      # map number -> MapServer
        self.here, self.newest = None, 0      # the hero's map, and the time stamp of the line that said so
        self.stirred = 0.0                    # the last time anything was asked for, opened or entered
        self.zone, self.hero = None, None     # the last zone (not mission) the hero was in, and the name
        self.options = USUAL
        self.started, self.next_tidy = 0, 0.0
        self.last_port = PORTS.start - 1
        self.awaited, self.lost = None, None  # the map the hero is on the way to; when it ended too early, and which
        self.history, self.trouble = [], []

    # ---- what the session calls ----

    def prepare(self):
        """Before DbServer starts: it wants an empty folder for its requests."""
        for folder in (REQUESTS, ENDED):
            remove_tree(folder)
            folder.mkdir(parents=True)

    def tick(self):
        """A few times a second: news from the servers, then requests, then what can wait."""
        for server in list(self.maps.values()):
            self.look(server)
        self.look_at_spare()
        for request in self.requests():
            self.serve(request)
        self.rescue()
        self.tidy()

    def rehearse(self, number, name, patience=900):
        """Open one zone without anybody asking, so that its server writes its caches; then close it."""
        began = time.monotonic()
        self.serve({'number': number, 'cookie': 0, 'order': 0, 'name': name, 'fixed': True, 'ahead': False, 'info': '',
                    'options': self.options}, patience)
        server = self.maps.get(number)
        while server is not None and not server.finished and time.monotonic() - began < patience:
            self.servers.healthy()
            self.look(server)
            server = self.maps.get(number)
            progress(f'  {title_of(name)} ... {int(time.monotonic() - began)} s')
            time.sleep(0.2)
        if server is not None:
            self.close(server, 'rehearsed')
        return server is not None

    def running(self):
        return [server.child for server in (*self.maps.values(), self.spare) if server is not None]

    def forget(self):
        """After the servers' Windows folder has ended: collect what is left of every program."""
        for child in self.running():
            child.stop()
        self.maps, self.spare = {}, None

    def summary(self):
        """For the report: every map that was opened, in order."""
        return [{key: value for key, value in row.items() if key != 'server'} | {'paths': row['server'].paths}
                for row in self.history]

    # ---- requests ----

    def requests(self):
        """New requests in the order DbServer made them. Each file is read once and removed."""
        found = []
        for path in REQUESTS.glob('map-*.json') if REQUESTS.is_dir() else ():
            request = read_request(path)
            path.unlink(missing_ok=True)
            if request is not None:
                found.append(request)
        return sorted(found, key=lambda request: request['order'])

    def serve(self, request, patience=OPENING):
        number, name, kind = request['number'], request['name'], kind_of(request)
        note(f'the game asks for map {number}: {name} {request["info"]} {" ".join(request["options"])}'.rstrip())
        if number in self.maps:  # DbServer asks only for a map without a server: this one is on its way out
            self.close(self.maps[number], 'asked for again')
        if kind is None or (kind != 'base' and not spelled(SERVER, 'data/' + paths.map_key(name)).is_file()):
            self.refuse(number, name)
            return
        asked = self.stirred = time.monotonic()
        has_paths = kind != 'base' and paths.install(name)
        self.options = request['options']
        if self.spare is not None and (self.spare.options != self.options or number > 99999 or not self.spare.child.alive()):
            self.close(self.spare, 'of no use for this map')
        self.make_room()
        if self.spare is not None:
            server, self.spare = self.spare, None
            write_private(server.assignment, f'ARMPORT_SPARE_ASSIGN_V1 map_id={number} cookie={request["cookie"]}\n')
            server.was_spare = server.loaded
        else:
            server = self.launch('-map_id', str(number), *(('-cookie', str(request['cookie'])) if request['cookie'] else ()))
        server.becomes(number, name, kind, has_paths)
        server.asked, server.patience = asked, patience
        self.maps[number] = self.awaited = server
        self.lost = None
        server.child.rename(f'{server.child.log.stem}-{number}.txt')
        note(f'{server.child.label} opens map {number}, {server.title}, on port {server.port}'
             f'{", loaded ahead" if server.was_spare else ""}; path map: {server.paths}')

    def refuse(self, number, name):
        note(f'map {number} ({name}) is refused')
        say('  The game asked for a place this version cannot open yet. Your hero stays where it is.')
        self.release(number)

    def release(self, number):
        """Tell DbServer that this map will not open: a waiting hero goes back, and it may be asked for again."""
        self.servers.query('-delink', str(number))

    def make_room(self):
        """Before one more server is started: at most so many at once, and none when memory is short."""
        if self.spare is not None:
            return  # it takes the new map; no program is added
        while True:
            free = available_memory()
            idle = [server for server in self.maps.values() if server.number != self.here and server.opened is not None]
            if not idle or (len(self.maps) < AT_MOST and (free is None or free > 2 * SCARCE)):
                return
            # A zone left behind goes first, then the mission; the way out of a mission last.
            idle.sort(key=lambda server: (server.number == self.zone, server.kind != 'zone', server.left or 0))
            self.close(idle[0], 'room for the next map')

    # ---- the programs ----

    def launch(self, *map_arguments, **environment):
        self.started += 1
        used = {server.port for server in self.maps.values()}
        # In turn, not the lowest free one: a game that has lost its server looks whether that port's has ended.
        order = (*range(self.last_port + 1, PORTS.stop), *range(PORTS.start, self.last_port + 1))
        port = self.last_port = next(port for port in order if port not in used and self.servers.port_is_free(port))
        (ENDED / str(port)).unlink(missing_ok=True)
        child = self.servers.start_map(f'zone server {self.started}', f'zone-{self.started:02d}.txt', port,
                                       [*map_arguments, *self.options], **environment)
        return MapServer(child, port, self.options)

    def load_ahead(self):
        """Start the server that waits for the next map."""
        assignment = RUN / 'next-map.txt'
        assignment.unlink(missing_ok=True)
        self.spare = self.launch('-map_id', '0', ARMPORT_SPARE_FILE=windows_path(assignment))
        self.spare.assignment = assignment

    def close(self, server, why):
        note(f'closing {server.title} ({server.child.label}): {why}')
        if server is self.spare:
            self.spare = None
        elif self.maps.get(server.number) is server:
            del self.maps[server.number]
        server.child.stop()
        self.tell_the_game(server)

    def tell_the_game(self, server):
        """The game looks for this file when its server falls silent (client patch 0004), and need not wait a minute."""
        (ENDED / str(server.port)).touch()
        if server is self.awaited:
            self.awaited, self.lost = None, (time.monotonic(), server)

    # ---- news ----

    def look(self, server):
        for line in server.child.fresh_lines():
            if 'phase=ready_published' in line:
                self.is_open(server)
            elif match := ARRIVED.match(line):
                self.hero_arrived(server, int(match[1]), match[3])
            elif 'Beacon file not loaded' in line:
                server.paths = server.paths and 'refused'
                note(f'{server.title}: its path map was not loaded')
            elif 'loading beacons..' in line and 'done' in line:
                server.paths = server.paths and 'loaded'
            elif line.startswith('ARMPORT_DEFERRED_LOAD_V1'):
                server.finished = True
            elif 'Assertion failed' in line:
                note(f'{server.title}: {line.strip()[:200]}')
        if not server.child.alive():
            self.has_ended(server)
        elif server.opened is None and time.monotonic() - server.asked > server.patience:
            self.failed(server, f'it was not ready after {seconds(server.patience)}')

    def is_open(self, server):
        if server.opened is None and server.asked is not None:
            server.opened = self.stirred = time.monotonic()
            took = round(server.opened - server.asked, 1)
            self.history.append({'number': server.number, 'title': server.title, 'kind': server.kind, 'seconds': took,
                                 'ahead': server.was_spare, 'arrivals': 0, 'server': server})
            note(f'{server.title} is open after {took} s')

    def hero_arrived(self, server, stamp, name):
        if stamp < self.newest:
            return
        self.newest, before = stamp, self.maps.get(self.here)
        if before is not None and before is not server:
            before.left = time.monotonic()
        self.here, self.hero, server.left, self.stirred = server.number, name, None, time.monotonic()
        self.awaited = self.lost = None
        if server.kind == 'zone':
            self.zone = server.number
        for row in reversed(self.history):
            if row['server'] is server:
                row['arrivals'] += 1
                say(f'  {time.strftime("%H:%M")}  {server.title}' + (
                    f', open after {row["seconds"]:g} s' if row['arrivals'] == 1 else ''))
                break
        note(f'{name} is in map {server.number}, {server.title}')

    def has_ended(self, server):
        code = server.child.process.returncode
        if server.opened is None:
            self.failed(server, f'its server ended with exit code {code}')
            return
        self.maps.pop(server.number, None)
        self.tell_the_game(server)
        if server.kind != 'zone' and code == 0:
            note(f'{server.title} (map {server.number}) is over; its server has ended')
            return
        self.trouble.append(f'The server of {server.title} ended by itself (exit code {code}).')
        note(f'{self.trouble[-1]} Last words: {last_words(server.child)}')
        if server.number == self.here:
            say(f'  The server of {server.title} ended by itself. The game goes back to your list of heroes: '
                'choose yours again. The report has the details.')

    def rescue(self):
        """A map ended while the hero was on the way into it. DbServer has dropped the hero then, but the game waits
        on its loading screen for ever, because the zone the hero comes from is still there. Without that zone it goes
        back to the list of heroes."""
        if self.lost is None or time.monotonic() - self.lost[0] < STRANDED:
            return
        lost, self.lost = self.lost[1], None
        if self.here in self.maps and self.hero_place() == 'gone':
            self.trouble.append(f'{lost.title[0].upper()}{lost.title[1:]} closed before the hero was inside.')
            note(f'{self.trouble[-1]} Last words: {last_words(lost.child)}')
            self.close(self.maps[self.here], 'the game would wait for ever')
            say(f'  {self.trouble[-1]} The game goes back to your list of heroes: choose yours again.')

    def failed(self, server, why):
        """A map that did not open: the waiting hero is told so by the game and stays where it was."""
        self.close(server, why)
        title = server.title[0].upper() + server.title[1:]
        self.trouble.append(f'{title} did not open: {why}.')
        note(f'{self.trouble[-1]} Last words: {last_words(server.child)}')
        say(f'  {title} did not open. The report has the details.')
        self.release(server.number)

    def look_at_spare(self):
        spare = self.spare
        if spare is None:
            return
        for line in spare.child.fresh_lines():
            if line.startswith('ARMPORT_SPARE_V1 status=waiting'):
                spare.loaded = True
                note(f'{spare.child.label} is loaded and waits for its map, '
                     f'after {time.monotonic() - spare.child.started:.1f} s')
        if not spare.child.alive():
            note(f'{spare.child.label} ended while it waited: {last_words(spare.child)}')
            self.spare, self.next_tidy = None, time.monotonic() + 60

    # ---- what can wait ----

    def wanted(self, now, scarce):
        """The maps that stay open."""
        keep = {self.here}
        here = self.maps.get(self.here)
        if here is None or here.kind != 'zone':
            keep.add(self.zone)
        elif not scarce:
            unfinished = [server for server in self.maps.values() if server.kind != 'zone' and server.left is not None
                          and now - server.left < UNFINISHED]
            keep.update(server.number for server in sorted(unfinished, key=lambda server: server.left)[-1:])
        return keep

    def tidy(self):
        now = time.monotonic()
        quiet = now - self.stirred
        if now < self.next_tidy or quiet < AHEAD or any(server.opened is None for server in self.maps.values()):
            return
        self.next_tidy = now + 5
        free = available_memory()
        scarce = free is not None and free < SCARCE
        if self.here is not None and quiet >= SETTLED:
            left = [server for server in self.maps.values() if server.number not in self.wanted(now, scarce)]
            if left and not self.elsewhere({server.number for server in left}):
                return  # the hero is on the way: ask again in five seconds
            for server in left:
                self.close(server, 'nobody is there any more')
            if left:
                return
        here = self.maps.get(self.here)
        if self.spare is not None:
            if scarce:
                self.close(self.spare, 'memory is short')
                self.next_tidy = now + 120
        elif (here is None or here.kind == 'zone') and len(self.maps) < AT_MOST and (free is None or free > ROOM):
            self.load_ahead()

    def hero_place(self):
        """DbServer's own word where the hero is (coh/servers.py), None when it is not known."""
        known = {name: number for number, name, _ in self.database.heroes()}
        return self.servers.hero_place(known[self.hero]) if self.hero in known else None

    def elsewhere(self, numbers):
        """Whether the hero is certainly in none of these maps, nor between two."""
        place = self.hero_place()
        return place == 'gone' or (place is not None and not place[1] and place[0] not in numbers)
