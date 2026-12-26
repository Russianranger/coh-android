"""Folders, messages and small helpers every part of the package uses."""
import fcntl
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get('COH_HOME') or APP.parent).absolute()

DOWNLOADS = HOME / 'downloads'
WINE = HOME / 'runtime' / 'wine'
PGSQL = HOME / 'runtime' / 'pgsql'
CLIENT = HOME / 'game' / 'client'
SERVER = HOME / 'game' / 'server'
SAVES = HOME / 'saves'
PREFIXES = HOME / 'prefixes'
RUN = HOME / 'run'
LOGS = HOME / 'logs'
STATE = HOME / 'state.json'


class Problem(Exception):
    """Something the person at the Deck should read; everything else is a bug."""


def require(condition, message):
    if not condition:
        raise Problem(message)


_log = None


def log_to(path):
    global _log
    path.parent.mkdir(parents=True, exist_ok=True)
    _log = open(path, 'a', encoding='utf-8', buffering=1)


def note(text):
    """One line for the log only."""
    if _log is not None:
        _log.write(time.strftime('%H:%M:%S ') + text + '\n')


def say(text=''):
    """One line for the person, kept in the log too."""
    try:
        print(text, flush=True)
    except OSError:
        pass  # the terminal is gone; the work goes on
    if text:
        note(text)


_progress_at = 0.0
_progress_open = False


def progress(text, last=False):
    """A line that is written over while something long runs."""
    global _progress_at, _progress_open
    now = time.monotonic()
    if not last and now - _progress_at < 0.25:
        return
    if sys.stdout.isatty():
        width = shutil.get_terminal_size((80, 24)).columns - 1
        line = text[:width]
        try:
            sys.stdout.write('\r' + line + ' ' * (width - len(line)) + ('\n' if last else ''))
            sys.stdout.flush()
        except OSError:
            pass
        _progress_at = now
    elif last or now - _progress_at >= 15:
        print(text, flush=True)
        _progress_at = now
    _progress_open = not last
    if last:
        note(text)


def size(count):
    for unit, step in (('GB', 1e9), ('MB', 1e6), ('KB', 1e3)):
        if count >= step:
            return f'{count / step:.1f} {unit}'
    return f'{count} bytes'


def seconds(value):
    value = int(round(value))
    return f'{value} s' if value < 90 else f'{value // 60} min {value % 60:02d} s'


def sha256(path, tick=None):
    digest = hashlib.sha256()
    done = 0
    with open(path, 'rb') as source:
        while block := source.read(4 * 1024 * 1024):
            digest.update(block)
            done += len(block)
            if tick:
                tick(done)
    return digest.hexdigest()


def write_private(path, text):
    """Write a small file that only this user may read, whole or not at all."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.new')
    with open(os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w', encoding='utf-8') as out:
        out.write(text)
        out.flush()
        os.fsync(out.fileno())
    os.replace(pending, path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as error:
        raise Problem(f'{path} cannot be read ({error}).') from error


def pins():
    return read_json(APP / 'pins.json')


class State:
    """Which steps of the setup are done, and from which files."""

    def __init__(self):
        value = read_json(STATE, {})
        self.steps = value.get('steps', {}) if isinstance(value, dict) else {}

    def done(self, step, key):
        return self.steps.get(step) == key

    def finish(self, step, key):
        self.steps[step] = key
        write_private(STATE, json.dumps({'format': 1, 'steps': self.steps}, indent=1) + '\n')

    def forget(self, *steps):
        for step in steps:
            self.steps.pop(step, None)
        write_private(STATE, json.dumps({'format': 1, 'steps': self.steps}, indent=1) + '\n')


class OnlyOne:
    """Held while the game or the setup runs; a second start is refused, not queued."""

    def __init__(self):
        RUN.mkdir(parents=True, exist_ok=True)
        os.chmod(RUN, 0o700)
        self.file = open(RUN / 'lock', 'a+')
        try:
            fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Problem('City of Heroes is already running or being set up. '
                          'Close that window first.') from None

    def release(self):
        self.file.close()


def remove_tree(path):
    path = Path(path)
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def clean_environment():
    """This process's environment without what Steam adds for its own programs.

    Started from Steam, a program inherits LD_PRELOAD (the overlay) and
    LD_LIBRARY_PATH (Steam's old copies of system libraries); PostgreSQL and
    Wine must see the system's libraries.
    """
    environment = dict(os.environ)
    for name in ('LD_PRELOAD', 'LD_LIBRARY_PATH', 'PYTHONHOME', 'PYTHONPATH', 'WINEPREFIX', 'WINEARCH',
                 'WINEDLLOVERRIDES', 'WINEDEBUG', 'WINESERVER', 'WINELOADER', 'WINEDLLPATH'):
        environment.pop(name, None)
    for name in [n for n in environment if n.startswith(('PG', 'ARMPORT_', 'COH_WINE_', 'COH_GAME_'))]:
        environment.pop(name)
    return environment
