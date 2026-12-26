"""One ready-made hero, so that the first test needs no character creator.

The original TestClient makes it, as the repository's own server tests do: it
connects like a player, creates a random level 1 hero and enters Atlas Park.
"""
import json
import shutil
import time

from .common import RUN, SERVER, Problem, note, progress, require
from .process import Child
from .servers import ended
from .wine import PROGRAM, windows_path

ACCOUNT = 'COHLOCAL'  # the account the game's quick login uses
VERSION = 'coh-persistence-diagnostic'  # the released server package's client_version


class TestClient:
    def __init__(self, servers, logs):
        self.folder = RUN / 'testclient'
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir()
        self.commands = 0
        self.child = Child('test client', [PROGRAM, windows_path(SERVER / 'TestClientBridge.exe'),
            '--output', windows_path(self.folder), '--version', VERSION, '--timeout', '900', '--',
            windows_path(SERVER / 'TestClientCreate.exe'), '-db', '127.0.0.1', '-fakeauth', '-authname', ACCOUNT,
            '-dontpause', '-nosharedmemory', '-nolevel', '-TEAMACCEPT', '-FOLLOW', '-SUPERGROUPACCEPT', '-LEAGUEACCEPT'],
            env=servers.environment(COH_GAME_LOOPBACK_ONLY=1), cwd=SERVER, log=logs / 'testclient.txt')

    def events(self):
        try:
            raw = (self.folder / 'events.jsonl').read_bytes()
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in raw.split(b'\n')[:-1]]

    def send(self, command):
        self.commands += 1
        path = self.folder / f'command-{self.commands:06d}.txt'
        pending = path.with_suffix('.new')
        pending.write_text(command)
        pending.rename(path)

    def stop(self):
        (self.folder / 'stop').write_text('stop\n')
        deadline = time.monotonic() + 20
        while self.child.alive() and time.monotonic() < deadline:
            time.sleep(0.2)
        self.child.stop()


def make(servers, database, logs, patience=420):
    """Returns the new hero's name, once it is saved. Nothing happens when there is a hero already."""
    heroes = database.heroes()
    if heroes:
        return heroes[0][1]
    client = TestClient(servers, logs)
    began = time.monotonic()
    try:
        entered = False
        while not entered:
            servers.healthy()
            if not client.child.alive():
                raise Problem(ended('The test client', client.child))
            require(time.monotonic() - began < patience, 'The ready-made hero did not reach Atlas Park in time.')
            heroes = database.heroes()
            if heroes:
                text = servers.query('-getstatus', '3', str(heroes[0][0]))
                entered = ' MapId 1 ' in ' '.join(text.split()) and 'InMapXfer' not in text and 'NoConnect' not in text
            progress(f'  a ready-made hero ... {int(time.monotonic() - began)} s')
            time.sleep(1)
        client.send('CMD quit')
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and not any(e.get('kind') == 'QuitNow' for e in client.events()):
            time.sleep(0.5)
        require(servers.wait_until_saved(), 'The ready-made hero was not saved.')
    except Problem as error:
        note(f'ready-made hero: {error}')
        raise
    finally:
        client.stop()
    return heroes[0][1]
