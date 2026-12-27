#!/usr/bin/env python3
"""A tour without a screen: the original headless player travels through zones and missions.

Runs on a machine with the package installed (it needs a saved hero with a name of one word and
changes where that hero stands). Everything but the game's own client takes part: DbServer's
requests, the servers loaded ahead, the path maps, closing what was left.

  COH_HOME=~/coh-steamos python3 steamos/tests/tour.py zones [number ...]       all zones, or these;
                                                              then the list of all doors DbServer knows
  COH_HOME=~/coh-steamos python3 steamos/tests/tour.py missions [map file ...]  a mission on each map
  COH_HOME=~/coh-steamos python3 steamos/tests/tour.py places [number ...]      every zone of the game's page of places and
                                                              commands: is there a place to arrive at by that name?

The hero must not be in a supergroup and not be a Primalist: this player knows neither and crashes.
"""
import json
import lzma
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

from coh import hero, paths, zones  # noqa: E402
from coh.common import LOGS, SERVER, OnlyOne, State, log_to  # noqa: E402
from coh.session import Backstage, Clock  # noqa: E402

TASK = 'L1_P_Clockwork_Mission1'


def all_zones():
    """Every zone of the game's own list (maps.db) that has a path map: number -> title."""
    text = (SERVER / 'data/server/db/maps.db').read_text(encoding='latin-1')
    known = {}
    for number, name in re.findall(r'(?m)^Container (\d+)\s*\n\s*MapName "([^"]+)"', text):
        if paths.map_key(name) + paths.ENDING in paths.index():
            known[int(number)] = zones.title_of(name)
    return known


def places():
    """What the page of places and commands offers: (zone, title, the name of the place to arrive at)."""
    source = (HERE / 'controller/cohpad_places.c').read_text(encoding='utf-8')
    rows = re.findall(r'\{ "([^"]+)", [A-Z]+, (\d+), \d+, \d+(?:, \d+)?(?:, "([^"]+)")?(?:, "([^"]+)")? \}', source)
    return [(int(number), title, place) for title, number, hero_place, villain_place in rows
            for place in (hero_place or 'BaseTeleportSpawn', villain_place) if place]


def pack_doors(source, target):
    """The list as the package carries it (steamos/server/doors.db.xz): the doors other zones ask for
    (why no more: coh/servers.py, DOORS), by zone, numbered from 1."""
    text = Path(source).read_text(encoding='latin-1')
    rows = [body for _, body in re.findall(r'(?ms)^Container (\d+)\n(.*?)ContainerEnd\n', text)
            if re.search(r'(?m)^DoorType (?:MissionLocation|PersistentNPC)$', body)]
    zone = lambda body: int(re.match(r'MapId (\d+)\n', body)[1])
    rows.sort(key=zone)
    text = ''.join(f'Container {number}\n{body}ContainerEnd\n\n' for number, body in enumerate(rows, 1))
    Path(target).write_bytes(lzma.compress(text.encode('latin-1'), preset=9 | lzma.PRESET_EXTREME))
    return len(rows), len(set(map(zone, rows)))


class Tour:
    def __init__(self):
        self.lock = OnlyOne()
        self.logs = LOGS / ('tour-' + time.strftime('%Y%m%d-%H%M%S'))
        self.logs.mkdir(parents=True)
        log_to(self.logs / 'session.txt')
        self.back = Backstage(self.logs)
        self.rows = []

    def start(self):
        self.back.start(State().steps['driver'], Clock(), lambda: None)
        self.hero, name, _ = self.back.database.heroes()[0]
        self.bot = hero.TestClient(self.back.servers, self.logs, hero=name)
        assert self.until(lambda: self.zones.here is not None, 300), 'the hero did not enter'
        print(f'{name} is in {self.zones.maps[self.zones.here].title}', flush=True)

    @property
    def zones(self):
        return self.back.zones

    def until(self, true, patience):
        deadline = time.monotonic() + patience
        while not true():
            if time.monotonic() > deadline or not self.bot.child.alive():
                return False
            self.back.tick()
            time.sleep(0.1)
        return True

    def go(self, label, command, arrived, patience=240):
        """Send a command and wait until the hero has arrived where `arrived` says."""
        trouble, began = len(self.zones.trouble), time.monotonic()
        self.bot.send('CMD ' + command)
        there = self.until(lambda: arrived() or len(self.zones.trouble) > trouble, patience) and arrived()
        row = {'place': label, 'arrived': there, 'seconds': round(time.monotonic() - began, 1)}
        server = self.zones.maps.get(self.zones.here)
        if there and server is not None:
            self.until(lambda: server.finished or server.paths in ('loaded', 'refused'), 40)
            opened = next((r for r in reversed(self.zones.history) if r['server'] is server), {})
            row.update(opened=opened.get('seconds'), ahead=opened.get('ahead'), paths=server.paths)
        row['trouble'] = self.zones.trouble[trouble:]
        self.rows.append(row)
        print(json.dumps(row), flush=True)
        return there

    def stands(self, zone, not_at=None):
        """Where the hero is, as saved; None when that is still `not_at` after a while. A hero for whom there is no place to
        arrive at keeps the position he had in the zone before, but for the height: he falls."""
        for turn in range(6):
            if turn % 3 == 0:           # the headless player takes 128 commands and no more
                self.bot.send('CMD entsave')
            self.until(lambda: False, 1.5)
            with self.back.database.admin() as sql:
                row = sql.query(f'SELECT mapid, posx, posy, posz FROM dbo.ents WHERE containerid={self.hero}')[0]
            at = tuple(round(float(value or 0), 1) for value in row[1:])
            if int(row[0]) == zone and (not_at is None or abs(at[0] - not_at[0]) + abs(at[2] - not_at[2]) > 12):
                return at
        self.rows[-1]['trouble'].append(f'saved at {at} of map {row[0]}')
        return None

    def visit(self, zone, title, place, before):
        there = self.go(f'{title}, {place}', f'mapmovespawn {zone} {place}', lambda: self.zones.here == zone)
        at = self.stands(zone, before) if there else None
        print('    ', at or self.rows[-1]['trouble'], flush=True)
        return at or before

    def keep_doors(self):
        """Have DbServer write down every door it was told of (server/db/Doors.db) and copy the file here."""
        written = SERVER / 'data/server/db/Doors.db'
        before = written.stat().st_mtime_ns if written.exists() else 0
        self.bot.send('CMD entsave')
        if self.until(lambda: written.exists() and written.stat().st_mtime_ns != before, 30):
            self.until(lambda: False, 2)
            count, places = pack_doors(written, self.logs / 'doors.db.xz')
            print(f'doors: {count} in {places} zones, in {self.logs / "doors.db.xz"}', flush=True)

    def finish(self):
        self.bot.send('CMD quit')
        self.until(lambda: False, 3)
        saved = self.back.stop()
        self.bot.stop()
        self.lock.release()
        bad = [row for row in self.rows if not row['arrived'] or row['paths'] not in ('loaded', None) or row['trouble']]
        print(f'{len(self.rows)} places, {len(self.rows) - len(bad)} in order; saved: {saved}')
        for row in bad:
            print('  ', json.dumps(row))
        (self.logs / 'tour.json').write_text(json.dumps(self.rows, indent=1) + '\n')
        return 1 if bad or not saved else 0


def main(kind, chosen):
    tour = Tour()
    try:
        tour.start()
        if kind == 'zones':
            known = all_zones()
            for number in [int(n) for n in chosen] or [n for n in known if n != tour.zones.here]:
                tour.go(known.get(number, str(number)), f'mapmove {number}', lambda: tour.zones.here == number)
            tour.keep_doors()
        elif kind == 'places':
            at = tour.stands(tour.zones.here)
            for number, title, place in places():
                if not chosen or str(number) in chosen:
                    if tour.zones.here == number:       # it has to be a way from another zone
                        at = tour.visit(83, 'elsewhere', 'BaseTeleportSpawn', at) if number != 83 else tour.visit(1, 'elsewhere', 'NewPlayer', at)
                    at = tour.visit(number, title, place, at)
        else:
            for name in chosen:
                home = tour.zones.zone
                inside = lambda: tour.zones.here in tour.zones.maps and tour.zones.maps[tour.zones.here].kind == 'mission'
                if tour.go(name, f'startmission {TASK} {name}', inside):
                    tour.go('back in the zone', 'exitmission', lambda: tour.zones.here == home)
    finally:
        code = tour.finish()
    return code


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('zones', 'missions', 'places'):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2:]))
