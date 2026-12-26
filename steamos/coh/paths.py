"""Path maps: where villains, citizens and pets can walk.

The packs hold one for every zone and for 2,520 mission maps, 7 GB when unpacked. So the
setup only notes where each lies inside its pack, and a map's server gets its own when the
map opens (coh/zones.py), once; after that it stays.
"""
import json
import os
import re
import struct
import zipfile
import zlib

from .common import CLIENT, DOWNLOADS, SERVER, Problem, note, read_json, require, write_private
from .unpack import inner_zip, spelled, write_member

INDEX = CLIENT.parent / 'paths.json'
PACKED = re.compile(r'.*/(?:zone|mission|atlas|kings-row)-beacons(?:-b)?(?:-\d+)?\.zip')
FOLDER, ENDING = 'data/server/', '.v8.bcn'
EXPECTED = 2500  # maps; far fewer means that the packs are not the ones this code knows


def map_key(name):
    """A map's file name as the packs write it: forward slashes, small letters."""
    return name.replace('\\', '/').lstrip('/').casefold()


def build(packs, expected=EXPECTED):
    """Note every path map of these packs. A later pack's map replaces an earlier one's."""
    found = {}
    for pack in packs:
        with zipfile.ZipFile(pack) as outer:
            inside = [name for name in outer.namelist() if PACKED.fullmatch(name)]
        require(inside, f'{pack.name} holds no path maps.')
        for name in inside:
            window = inner_zip(pack, name)
            with zipfile.ZipFile(window) as archive:
                for info in archive.infolist():
                    member = info.filename.casefold()
                    if member.startswith(FOLDER + 'maps/') and member.endswith((ENDING, ENDING + '.date')):
                        found[member[len(FOLDER):]] = [pack.name, window.start + info.header_offset, info.compress_size,
                                                       info.file_size, info.CRC, info.compress_type]
            window.close()
    count = sum(name.endswith(ENDING) and name + '.date' in found for name in found)
    require(count >= expected, f'The packs hold only {count} path maps.')
    write_private(INDEX, json.dumps({'format': 1, 'maps': found}, separators=(',', ':')) + '\n')
    return count


_known = None


def index():
    global _known
    if _known is None:
        _known = (read_json(INDEX, {}) or {}).get('maps', {})
    return _known


def install(map_name):
    """Put a map's path map where its server looks for it. Returns whether it has one there now."""
    name = map_key(map_name) + ENDING
    rows = [(part, index().get(part)) for part in (name, name + '.date')]
    if not all(row for _, row in rows):
        return False
    folder = spelled(SERVER, FOLDER + name.rsplit('/', 1)[0])
    folder.mkdir(parents=True, exist_ok=True)
    for part, (pack, header, packed, size, crc, method) in rows:
        target = spelled(folder, part.rsplit('/', 1)[1])
        if target.is_file() and target.stat().st_size == size:
            continue
        pending = target.with_name(target.name + '.new')
        pending.unlink(missing_ok=True)
        try:
            source = os.open(DOWNLOADS / pack, os.O_RDONLY)
        except FileNotFoundError:
            note(f'no path map for {map_name}: {pack} is no longer in the downloads folder')
            return False
        try:
            write_member(source, (header, packed, size, crc, method, [str(pending)], 0o444))
            os.replace(pending, target)
        except (Problem, OSError, zlib.error, struct.error) as error:
            note(f'no path map for {map_name}: {error}')
            pending.unlink(missing_ok=True)
            return False
        finally:
            os.close(source)
    return True
