"""The Primalist: an archetype that lies unfinished in the game's data, finished for the Thor app.

The released app carries its texts (armport/content/single-player, since 0.13.85): the class, its powers, how they
look and a few lines to read, most of them in place of the game's own. The PC client has them compiled in. The servers
get copies of their own here; the two lists that were compiled from the old texts are taken away, and the first zone
server makes them again, once, in about a minute. The database knows classes by name: this one comes after the last
name it has, so nothing it has saved changes its number.
"""
import hashlib
import io
import json
import os
import zipfile

from .common import SERVER, require
from .unpack import safe_name, spelled

ARCHIVE = 'assets/runtime/single-player-content.zip'
CLASS = 'Class_Primalist'
LISTS = 'data/server/bin'
COMPILED = ('classes.bin', 'powers.bin')  # the lists that name a text this replaces
NAMES = 'data/server/db/templates/vars.attribute'


def put(name, raw):
    """A file of the servers' own: the client keeps the one it had, which may be the same one until now."""
    path = spelled(SERVER, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.new')
    pending.unlink(missing_ok=True)
    pending.write_bytes(raw)
    os.chmod(pending, 0o644)
    os.replace(pending, path)


def with_class(names):
    """The database's list of names (number, name; a line each) with the class at its end."""
    if f'"{CLASS}"'.encode() in names:
        return names
    require(names.endswith(b'\r\n'), 'The list of names for the database is not as expected.')
    last = int(names[:-2].rsplit(b'\n', 1)[-1].split(b' ', 1)[0])
    return names + f'{last + 1} "{CLASS}"\r\n'.encode()


def install(app):
    """Returns how many texts the servers have got."""
    with zipfile.ZipFile(app) as outer:
        packed = io.BytesIO(outer.read(ARCHIVE))
    with zipfile.ZipFile(packed) as archive:
        listed = json.loads(archive.read('manifest.json'))['files']
        for name, known in listed.items():
            safe_name(name)
            raw = archive.read('data/' + name)
            require(hashlib.sha256(raw).hexdigest() == known['sha256'], 'The Primalist’s files are damaged: ' + name)
            require('replaces' not in known or spelled(SERVER, 'data/' + name).is_file(),
                    'The game data has no ' + name + ', which the Primalist changes.')
            put('data/' + name, raw)
    put(NAMES, with_class(spelled(SERVER, NAMES).read_bytes()))
    for name in COMPILED:
        spelled(SERVER, f'{LISTS}/{name}').unlink(missing_ok=True)
    return len(listed)


def compiled():
    """Whether a zone server has made the lists again, with the Primalist in them."""
    paths = [spelled(SERVER, f'{LISTS}/{name}') for name in COMPILED]
    return all(path.is_file() for path in paths) and CLASS.encode() in paths[0].read_bytes()
