"""The Primalist: an archetype that lies unfinished in the game's data, finished for the Thor app.

The released app carries its texts (armport/content/single-player, since 0.13.85): the class, its powers, how they
look and a few lines to read, most of them in place of the game's own. The PC client has them compiled in. The servers
get copies of their own here; the two lists that were compiled from the old texts are taken away, and the first zone
server makes them again, once, in about a minute. The database knows classes by name: this one comes after the last
name it has, so nothing it has saved changes its number. What the servers say themselves they take from a list alone,
never from a text file; the lines about the Primalist are added to it, or he would be a "P297054078".
"""
import hashlib
import io
import json
import os
import re
import struct
import zipfile

from .common import SERVER, require
from .unpack import safe_name, spelled

ARCHIVE = 'assets/runtime/single-player-content.zip'
CLASS = 'Class_Primalist'
LISTS = 'data/server/bin'
COMPILED = ('classes.bin', 'powers.bin')  # the lists that name a text this replaces
NAMES = 'data/server/db/templates/vars.attribute'
WORDS = LISTS + '/messages-en.bin'
SAID = re.compile(r'^"(P\d+)"\s+"([^"]*)"\s*$', re.M)  # a line of a .ms file: the text's number, the text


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


def words_of(raw):
    """The list of everything the servers say (msWriteBin in MessageStore.c): the number of its form, the texts, the names
    of variables in them, and for each message its number and where its text and its help are. Returns where the names and
    the messages begin, and which messages there are."""
    def number(at):
        return struct.unpack_from('<I', raw, at)[0]

    try:
        names = 12 + number(8)
        messages = names + 8 + number(names + 4)
        known, at = set(), messages + 4
        for _ in range(number(messages)):
            length = number(at)
            known.add(raw[at + 4:at + 4 + length].lower())
            at += 4 + length + 12 + 4 * number(at + 4 + length + 8)
        whole = number(0) == 20090521 and at == len(raw)
    except struct.error:
        whole = False
    require(whole, 'The servers’ list of texts is not as expected.')
    return names, messages, known


def with_words(raw, texts):
    """That list with the texts it lacks."""
    names, messages, known = words_of(raw)
    lacking = [(name.encode(), text.encode()) for name, text in texts.items() if name.lower().encode() not in known]
    form, count, size = struct.unpack_from('<III', raw)
    more = b''.join(text + b'\0\0' for _, text in lacking)       # each with an empty help
    entries = b''.join(struct.pack('<I', len(name)) + name + struct.pack('<III', count + 2 * i, count + 2 * i + 1, 0)
                       for i, (name, _) in enumerate(lacking))
    return b''.join((struct.pack('<III', form, count + 2 * len(lacking), size + len(more)), raw[12:names], more,
                     raw[names:messages], struct.pack('<I', len(known) + len(lacking)), raw[messages + 4:], entries))


def content(app):
    """The Primalist's files, an archive in the app's."""
    with zipfile.ZipFile(app) as outer:
        return zipfile.ZipFile(io.BytesIO(outer.read(ARCHIVE)))


def teach(app):
    """The servers learn to say his name. Returns how many texts they lacked."""
    texts = {}
    with content(app) as archive:
        for name in archive.namelist():
            if name.endswith('.ms'):
                texts.update(SAID.findall(archive.read(name).decode('utf-8-sig')))
    raw = spelled(SERVER, WORDS).read_bytes()
    changed = with_words(raw, texts)
    if changed != raw:
        put(WORDS, changed)
    return len(words_of(changed)[2]) - len(words_of(raw)[2])


def install(app):
    """Returns how many texts the servers have got."""
    with content(app) as archive:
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
