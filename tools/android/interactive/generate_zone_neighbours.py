"""Which zones a hero most likely travels to next from each zone, from the game's own map files.

14.0.20. `zone_travel.NEIGHBOURS` is this tool's output; test_zone_neighbours regenerates it
where the game data is checked out and compares. Read from every text layer of a zone's map
folder (upstream/i24/data/maps/city_zones/<world>/):

  a door names its destination with the property GotoMap ("City_02_01.txt");
  a station names its line with MonorailLine ("ParagonCityMonorail", or with a platform after a
  dot: "ParagonCityMonorail.SteelCanyonNorth"); every zone with a station of a line is one step
  from the others of it. Only the lines in TRANSIT count: the tunnel, Ouroboros and Vanguard
  teleporters reach a dozen far zones each and say little about where a hero goes next.

Only zones the app serves (zone_index.ZONES) are listed. The order is a door, a line zone, a
door, a line zone, ... (each kind by map id), so the first few hold both kinds.

    python3 tools/android/interactive/generate_zone_neighbours.py            # prints the table
"""
from itertools import zip_longest
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'android/guest'))
import zone_index

MAPS = ROOT / 'upstream/i24/data/maps/city_zones'
PROPERTY = re.compile(rb'^\s*Property\s+"(GotoMap|MonorailLine)"\s+"([^"\r\n]{1,128})"', re.M | re.I)
TRANSIT = ('paragoncitymonorail', 'rogueislesferry', 'blackhelicopter', 'smugglersferry',
           'coletransitauthority', 'undergroundtransit')


def links(maps=MAPS):
    """{map id: ([door destination ids], [line names])} for every served zone whose folder is there."""
    by_world = {world.casefold(): map_id for map_id, (_, world, _) in zone_index.ZONES.items()}
    found = {}
    for map_id, (_, world, _) in sorted(zone_index.ZONES.items()):
        folder = maps / world
        if not folder.is_dir():
            continue
        doors, lines = set(), set()
        for path in sorted(folder.glob('*.txt')):
            for kind, value in PROPERTY.findall(path.read_bytes()):
                text = value.decode('latin-1')
                if kind.lower() == b'gotomap':
                    target = by_world.get(Path(text.replace('\\', '/')).stem.casefold())
                    if target is not None and target != map_id:
                        doors.add(target)
                elif text.split('.')[0].casefold() in TRANSIT:
                    lines.add(text.split('.')[0].casefold())
        found[map_id] = (sorted(doors), sorted(lines))
    return found


def neighbours(found):
    """{map id: (ids one step away, doors and line zones in turn)}; zones with none are left out."""
    on_line = {}
    for map_id, (_, lines) in found.items():
        for line in lines:
            on_line.setdefault(line, set()).add(map_id)
    table = {}
    for map_id, (doors, lines) in sorted(found.items()):
        by_line = sorted(set().union(*(on_line[line] for line in lines)) - {map_id} - set(doors)) if lines else []
        mixed = [value for pair in zip_longest(doors, by_line) for value in pair if value is not None]
        if mixed:
            table[map_id] = tuple(mixed)
    return table


def render(table):
    rows = ['NEIGHBOURS = {']
    for map_id, near in sorted(table.items()):
        rows.append('    %d: (%s),' % (map_id, ', '.join(map(str, near)) + (',' if len(near) == 1 else '')))
    rows.append('}')
    return '\n'.join(rows) + '\n'


if __name__ == '__main__':
    if not MAPS.is_dir():
        sys.exit('The game data is not checked out: ' + str(MAPS))
    found = links()
    sys.stdout.write(render(neighbours(found)))
    lines = {}
    for map_id, (_, names) in found.items():
        for name in names:
            lines.setdefault(name, []).append(map_id)
    for name, members in sorted(lines.items()):
        sys.stderr.write('# line %s: %s\n' % (name, ' '.join(zone_index.ZONES[m][0] for m in sorted(members))))
