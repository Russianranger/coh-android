"""The installer: fetch, unpack, and start everything once, so that the first evening begins quickly."""
import ctypes
import hashlib
import io
import json
import os
import platform
import shutil
import sys
import tarfile
import time
import zipfile
from pathlib import Path

from . import VERSION, architect, fetch, files, hero, paths, primalist, servers, unpack
from .common import (APP, CLIENT, HOME, LOGS, PGSQL, RUN, SERVER, WINE, OnlyOne, State, log_to, note, pins, progress,
                     remove_tree, require, say, seconds, size)
from .session import Backstage, Clock, Interrupted, Signals, desktop_folder
from .wine import client_prefix, install_database_driver, server_prefix, version as wine_version

# DbServer gives a zone's connection 1 MB of buffer and any other map's 64 KB. A supergroup base is sent the list
# of doors like a zone, more than that holds, and the game's network code cannot take a packet that the system
# accepts only in part, as Linux does: it sends all of it again, the stream is broken, the base closes at once.
# So bases and missions get what zones get: the number in "mov eax, 10000h" between "test bl, bl" and
# "cmove esi, eax" (registerDbClient in DBServer/src/dbinit.c).
SMALL_BUFFER, LARGE_BUFFER = (bytes.fromhex(f'84db b80000{size}00 8b9d90feffff 0f44f0') for size in ('01', '10'))

LAYOUT = 2  # raise when the folders are laid out differently from the same downloads
PARTS = HOME / 'runtime' / 'parts'
GAME_PACKS = ('base', 'reference', 'zones', 'audio')
PATH_PACKS = ('paths-1', 'paths-2', 'paths-3')
ATLAS_PARK = 'maps/City_Zones/City_01_01/City_01_01.txt'

# 64-bit system libraries Wine loads for the window, the picture and the sound.
NEEDED = {'libX11.so.6': 'windows', 'libXext.so.6': 'windows', 'libfreetype.so.6': 'text', 'libGL.so.1': 'the picture',
          'libEGL.so.1': 'the picture'}
WELCOME = {'libfontconfig.so.1': 'text', 'libXrandr.so.2': 'the screen size', 'libXcursor.so.1': 'the pointer',
           'libXi.so.6': 'the mouse', 'libXrender.so.1': 'the pointer', 'libpulse.so.0': 'sound',
           'libvulkan.so.1': 'the picture'}


def widened(program):
    require(program.count(SMALL_BUFFER) == 1, 'This DbServer is not the one this package was made for.')
    return program.replace(SMALL_BUFFER, LARGE_BUFFER)


def key(*parts):
    return hashlib.sha256(json.dumps([LAYOUT, *parts], sort_keys=True).encode()).hexdigest()


def library(name):
    try:
        ctypes.CDLL(name)
        return True
    except OSError:
        return False


def taken(folder):
    """Bytes a folder holds on the disk; a file with two names counts once."""
    known, total = set(), 0
    for place, _, names in os.walk(folder):
        for name in names:
            info = os.lstat(os.path.join(place, name))
            if info.st_ino not in known:
                known.add(info.st_ino)
                total += info.st_blocks * 512
    return total


def preflight(missing_bytes, unpacked):
    require(os.getuid() != 0, 'Run this as the normal user (deck), without sudo.')
    require(platform.machine() == 'x86_64', 'This package is for 64-bit PCs such as the Steam Deck.')
    require(sys.version_info >= (3, 9), f'Python 3.9 or newer is needed; this is {platform.python_version()}.')
    require(len(str(RUN)) < 80 and all(32 < ord(c) < 127 and c not in '"\'\\%' for c in str(HOME)),
            f'The folder name {HOME} has spaces or unusual letters, or is too long. Choose another folder.')
    require(unpack.hard_links_work(HOME), f'{HOME} is on a disk that cannot hold the game (for example an SD card '
                                          'formatted for Windows). Use the Deck’s own storage.')
    absent = [f'{name} ({use})' for name, use in NEEDED.items() if not library(name)]
    require(not absent, 'This system lacks ' + ', '.join(absent) + '.')
    for name, use in WELCOME.items():
        if not library(name):
            note(f'not on this system: {name} ({use})')
    free = shutil.disk_usage(HOME).free
    needed = missing_bytes + unpacked + 2_000_000_000
    require(free >= needed, f'The game needs {size(needed)} of free space; {size(free)} is free.')


def extract_tar(source, target, *, strip=0, only=lambda name: True):
    """Unpack a tar beside its place and move it in when whole."""
    pending = target.with_name(target.name + '.new')
    remove_tree(pending)
    pending.mkdir(parents=True)
    with tarfile.open(source) if not hasattr(source, 'read') else tarfile.open(fileobj=source) as archive:
        members = []
        for member in archive:
            parts = member.name.split('/')
            if len(parts) <= strip or not only(member.name):
                continue
            member.name = '/'.join(parts[strip:])
            if member.islnk():
                member.linkname = '/'.join(member.linkname.split('/')[strip:])
            members.append(member)
        options = {'filter': 'data'} if hasattr(tarfile, 'data_filter') else {}
        archive.extractall(pending, members=members, **options)
    remove_tree(target)
    pending.rename(target)


def step(state, name, value, work):
    if state.done(name, value):
        return False
    state.forget(name)
    work()
    state.finish(name, value)
    return True


def install_wine(pin):
    progress('  Wine ...')
    extract_tar(fetch.path_of(pin), WINE, strip=1)
    progress('  ' + wine_version(), last=True)


def install_postgres(pin):
    progress('  PostgreSQL ...')
    extract_tar(fetch.path_of(pin), PGSQL, strip=2, only=lambda name: name.startswith('package/native/'))
    # The npm registry drops symbolic links; the package lists them instead.
    for link in json.loads((PGSQL / 'pg-symlinks.json').read_text()):
        source, target = (PGSQL / link[side].removeprefix('native/') for side in ('source', 'target'))
        require(PGSQL in source.parents and PGSQL in target.parents and source.is_file(), 'PostgreSQL is incomplete.')
        if not os.path.lexists(target):
            target.symlink_to(os.path.relpath(source, target.parent))
    from .pg import environment, tool
    from .process import run
    progress('  ' + run([tool('postgres'), '--version'], env=environment())[1].strip(), last=True)


def install_programs(chosen):
    """The original servers and the database driver, out of the released app."""
    remove_tree(PARTS)
    PARTS.mkdir(parents=True)
    with zipfile.ZipFile(fetch.path_of(chosen['app'])) as app:
        for name in ('psqlodbc_x86.msi', 'runtime-probe.exe', '001-coh-compat.sql', 'THIRD_PARTY_NOTICES.md',
                     'game-package-trusted.tar.gz', 'dbserver-schema.tar.gz', 'startup-dbserver.exe'):
            with app.open('assets/runtime/' + name) as source, open(PARTS / name, 'wb') as out:
                shutil.copyfileobj(source, out)
    progress('  the servers', last=True)


def install_market(chosen):
    """The price table of the auction house, out of the released app (armport/server/local_market_prices.py)."""
    with zipfile.ZipFile(fetch.path_of(chosen['app'])) as app:
        raw = app.read('assets/runtime/market-prices.txt')
    require(raw.startswith(b'COH_LOCAL_MARKET_PRICES_V1'), 'The app holds another price table than expected.')
    servers.PRICES.write_bytes(raw)
    progress('  the prices of the auction house', last=True)


def install_client(chosen):
    """The PC client from this branch, on its own: a new one needs nothing else unpacked again."""
    fresh = PARTS / 'client'
    extract_tar(fetch.path_of(chosen['client']), fresh)
    for path in fresh.iterdir():
        pending = CLIENT / (path.name + '.new')
        shutil.copyfile(path, pending)
        os.replace(pending, CLIENT / path.name)
    progress('  the PC client', last=True)


def install_data(chosen):
    """The two folder trees. Files both programs need exist once and are linked."""
    files.gather()
    files.keep()
    for folder in (CLIENT, SERVER):
        remove_tree(folder)
        folder.mkdir(parents=True)
    for folder in (CLIENT / 'tools', CLIENT / 'data', SERVER / 'tools', SERVER / 'data', SERVER / 'piggs'):
        folder.mkdir(exist_ok=True)
    client, server = unpack.Tree(CLIENT), unpack.Tree(SERVER)
    everything = lambda name: True
    # The client never opens the server's own folders (ARMPORT_FOLDER_CACHE_SKIP names the same two).
    for_client = lambda name: not name.casefold().startswith(('data/server/', 'data/scripts.loc/'))
    # The servers want the shapes of the other zones and the missions, not their pictures and sounds.
    for_server = lambda name: not name.casefold().startswith(('data/texture_library/', 'data/sound/'))
    data_only = lambda name: name.startswith('data/')

    # The programs, and what they may change themselves.
    with tarfile.open(PARTS / 'game-package-trusted.tar.gz') as archive:
        for member in archive:
            if member.isfile():
                (SERVER / unpack.safe_name(member.name)[-1]).write_bytes(archive.extractfile(member).read())
    # The DbServer that asks for its maps by file (patches/external-maps); the package above has the older one.
    (SERVER / 'DbServer.exe').write_bytes(widened((PARTS / 'startup-dbserver.exe').read_bytes()))
    with tarfile.open(PARTS / 'dbserver-schema.tar.gz') as archive:
        for member in archive:
            if not member.isfile():
                continue
            raw = archive.extractfile(member).read()
            if member.name == 'schema-manifest.json':
                tables = json.loads(raw)['expected_tables']
                (SERVER / 'coh-schema.json').write_text(json.dumps(
                    {'tables': len(tables), 'columns': sum(map(len, tables.values()))}) + '\n')
            else:
                with open(server.place(member.name), 'wb') as out:
                    out.write(raw)
    shutil.copyfile(SERVER / 'data' / 'server' / 'db' / 'servers.cfg', SERVER / 'servers.cfg.original')

    app, base = fetch.path_of(chosen['app']), fetch.path_of(chosen['base'])
    unpack.layer(unpack.inner_zip(app, 'assets/runtime/armport-client.zip'), [(client, everything)],
                 'game settings', only=lambda name: name.startswith(('armport_cg/', 'data/')), mode=0o600)
    both = [(server, everything), (client, for_client)]
    unpack.layer(unpack.inner_zip(base, 'payloads/atlas/atlas-text.zip'), both, 'game rules and texts', only=data_only)
    unpack.layer(unpack.inner_zip(fetch.path_of(chosen['reference']), 'payloads/atlas/atlas-assets.zip'), both,
                 'maps and models', only=lambda name: name.startswith('assets/'),
                 rename=lambda name: 'data/' + name.removeprefix('assets/'))
    unpack.layer(unpack.inner_zip(base, 'payloads/runtime/atlas-world-supplement.zip'), both, 'Atlas Park', only=data_only)
    unpack.layer(unpack.inner_zip(base, 'payloads/runtime/server-caches.zip'), [(server, everything)],
                 'prepared server files', only=data_only, mode=0o600)
    only_client = [(client, everything)]
    # Some shapes in here are walls and furniture: the servers need them to know where one can walk.
    unpack.layer(unpack.inner_zip(base, 'payloads/runtime/client-visual-assets.zip'),
                 [(client, everything), (server, lambda name: name.casefold().endswith('.geo'))],
                 'costumes and effects', only=data_only)
    unpack.layer(unpack.inner_zip(base, 'payloads/runtime/character-avatar-defaults.zip'), only_client,
                 'hero models', only=data_only)
    unpack.layer(unpack.inner_zip(fetch.path_of(chosen['zones']), 'payloads/runtime/zones-world-supplement.zip'),
                 [(client, everything), (server, for_server)], 'all other zones and the missions', only=data_only)
    unpack.layer(unpack.inner_zip(fetch.path_of(chosen['audio']), 'payloads/runtime/zones-audio-supplement.zip'),
                 only_client, 'sounds and music', only=data_only)
    window = unpack.inner_zip(base, 'payloads/runtime/server-animations.pigg')
    with open(SERVER / 'piggs' / 'server-animations.pigg', 'wb') as out:
        shutil.copyfileobj(io.BufferedReader(Raw(window), 1024 * 1024), out)


def install_primalist(chosen):
    count = primalist.install(fetch.path_of(chosen['app']))
    progress(f'  the Primalist: {count} files', last=True)


def teach_the_servers(chosen):
    primalist.teach(fetch.path_of(chosen['app']))


def install_architect(chosen):
    fresh = PARTS / 'architect'
    extract_tar(fetch.path_of(chosen['architect']), fresh)
    architect.install(fresh / architect.PROGRAM)
    progress('  the server of the Mission Architect', last=True)


def install_paths(chosen):
    """Atlas Park's and Kings Row's path maps are in the game data, all others in packs of their own."""
    count = paths.build([fetch.path_of(chosen[name]) for name in ('base', 'zones', *PATH_PACKS)])
    progress(f'  paths for villains, citizens and pets: {count:,} maps', last=True)


class Raw(io.RawIOBase):
    def __init__(self, window):
        self.window = window

    def readable(self):
        return True

    def readinto(self, buffer):
        data = self.window.read(len(buffer))
        buffer[:len(data)] = data
        return len(data)


def first_start(state):
    """Make the database, the Windows folders and one hero; let the zone server write its caches."""
    logs = LOGS / 'setup'
    logs.mkdir(parents=True, exist_ok=True)
    back, clock = Backstage(logs), Clock()
    with Signals():
        try:
            fresh = back.database.create()
            say('  a new database for your heroes' if fresh else '  your saved heroes are still here')
            back.windows.create(logs / 'wine.txt')
            driver = install_database_driver(back.windows, PARTS, logs / 'wine.txt')
            state.finish('driver', driver)
            client_prefix().create(logs / 'wine.txt')
            client_prefix().end()
            back.windows.end()
            clock.lap('Windows folders')
            back.database.start()
            back.database.prepare((PARTS / '001-coh-compat.sql').read_text())
            clock.lap('database')
            back.servers.write_config(driver)
            back.zones.prepare()
            back.servers.start_db()
            clock.lap('database server, first time')
            back.zones.load_ahead()
            if back.database.heroes():
                require(back.zones.rehearse(1, ATLAS_PARK), 'Atlas Park did not open. The log is in ' + str(logs))
                clock.lap('Atlas Park, first time')
            else:
                name = hero.make(back, logs)
                clock.lap(f'Atlas Park, first time, and a ready-made hero, {name}')
            require(primalist.compiled(), 'The zone server did not take the Primalist in. The log is in ' + str(logs))
        except Interrupted:
            raise KeyboardInterrupt from None
        finally:
            back.stop(save=False)


def icons():
    """The start and the settings on the desktop and in the menu, and the start for Steam in the menu only."""
    program = HOME / 'coh'
    write_program(program)
    picture = APP / 'icon.png'
    made = []
    menu, desktop = os.path.expanduser('~/.local/share/applications'), str(desktop_folder())
    for slug, title, command, terminal, folders, about in (
            ('coh-steamos-test', 'City of Heroes (test)', 'start --hold', 'true', (menu, desktop),
             'Offline; the result is shown afterwards'),
            ('coh-steamos-options', 'City of Heroes settings', 'options', 'false', (menu, desktop),
             'Auction house, teammates, task forces alone and more'),
            ('coh-steamos', 'City of Heroes', 'start --steam', 'false', (menu,), 'Offline, for Steam and Gaming Mode')):
        text = '\n'.join(['[Desktop Entry]', 'Type=Application', f'Name={title}', f'Comment={about}',
                          f'Exec={program} {command}', f'Path={HOME}', f'Terminal={terminal}',
                          f'Icon={picture if picture.is_file() else "applications-games"}',
                          'Categories=Game;', 'StartupNotify=false', ''])
        for folder in folders:
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, slug + '.desktop')
            with open(path, 'w', encoding='utf-8') as out:
                out.write(text)
            os.chmod(path, 0o755)
            made.append(path)
    for folder in (menu, desktop):  # of test 2; the settings have the effects now
        Path(folder, 'coh-steamos-test-effects.desktop').unlink(missing_ok=True)
    return made


def write_program(path):
    text = ('#!/bin/sh\n'
            '# City of Heroes for SteamOS. "coh" alone lists what it can do.\n'
            f'cd "{HOME}" || exit 1\n'
            'unset LD_PRELOAD LD_LIBRARY_PATH PYTHONHOME PYTHONPATH\n'
            f'COH_HOME="{HOME}" PYTHONDONTWRITEBYTECODE=1 exec /usr/bin/env python3 "{APP}/run.py" "$@"\n')
    with open(path, 'w', encoding='utf-8') as out:
        out.write(text)
    os.chmod(path, 0o755)


def install():
    lock = OnlyOne()
    log_to(LOGS / 'setup' / 'setup.txt')
    began = time.monotonic()
    plan = pins()
    chosen = plan['downloads']
    say(f'City of Heroes for SteamOS, {VERSION}. Folder: {HOME}')
    say()
    state = State()
    data_key = key(*(chosen[name]['sha256'] for name in ('app', *GAME_PACKS)))
    paths_key = key(*(chosen[name]['sha256'] for name in ('base', 'zones', *PATH_PACKS)))
    # A newer version unpacks the game again; what the old one takes is given back first.
    unpacked = 0 if state.done('data', data_key) else max(0, plan['unpacked_bytes'] - taken(HOME / 'game'))
    preflight(fetch.total_missing(chosen.values()), unpacked)
    fetch.announce(chosen.values())
    for pin in chosen.values():
        fetch.get(pin, pin['label'])
    say()
    say('Unpacking:')
    step(state, 'wine', key(chosen['wine']['sha256']), lambda: install_wine(chosen['wine']))
    step(state, 'postgres', key(chosen['postgres']['sha256']), lambda: install_postgres(chosen['postgres']))
    step(state, 'programs', key(chosen['app']['sha256']), lambda: install_programs(chosen))
    if step(state, 'data', data_key, lambda: install_data(chosen)):
        state.forget('primalist', 'words', 'client', 'architect', 'first start')
    if step(state, 'primalist', key(chosen['app']['sha256']), lambda: install_primalist(chosen)):
        state.forget('first start')     # the lists it is in are made there
    step(state, 'words', key(chosen['app']['sha256']), lambda: teach_the_servers(chosen))
    step(state, 'paths', paths_key, lambda: install_paths(chosen))
    step(state, 'market', key(chosen['app']['sha256']), lambda: install_market(chosen))
    step(state, 'client', key(chosen['client']['sha256']), lambda: install_client(chosen))
    step(state, 'architect', key(chosen['architect']['sha256']), lambda: install_architect(chosen))
    files.give(architect.READY_MADE)
    say()
    say('Starting everything once. This makes the database and takes a few minutes:')
    if not step(state, 'first start', key(data_key, chosen['wine']['sha256'], chosen['postgres']['sha256']),
                lambda: first_start(state)):
        say('  done already')
    icons()
    lock.release()
    say()
    say(f'Ready after {seconds(time.monotonic() - began)}. "City of Heroes (test)" and its settings are on your desktop now.')
    say(f'For Gaming Mode and the controller, add it to Steam once with this line:  {HOME}/coh steam')


def remove():
    """Everything this package made, the saved heroes included."""
    lock = OnlyOne()
    for prefix in (server_prefix(), client_prefix()):
        prefix.end()
    for folder in (os.path.expanduser('~/.local/share/applications'), str(desktop_folder())):
        for slug in ('coh-steamos-test', 'coh-steamos-test-effects', 'coh-steamos-options', 'coh-steamos'):
            path = os.path.join(folder, slug + '.desktop')
            if os.path.isfile(path):
                os.unlink(path)
    lock.release()
    for folder in ('game', 'runtime', 'prefixes', 'run', 'logs', 'downloads', 'saves', 'app'):
        remove_tree(HOME / folder)
    for name in ('state.json', 'coh'):
        (HOME / name).unlink(missing_ok=True)
    say(f'City of Heroes is removed from {HOME}.')
