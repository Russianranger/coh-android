"""What is set up, without starting or changing anything but the database for a moment."""
import tempfile
from pathlib import Path

from . import VERSION
from .common import HOME, OnlyOne, State, say
from .pg import CLUSTER, Database
from .session import installed


def show():
    say(f'City of Heroes for SteamOS, {VERSION}, in {HOME}')
    say('Set up: ' + ('yes' if installed() else 'not finished (steps done: '
                      + (', '.join(State().steps) or 'none') + ')'))
    if not CLUSTER.exists():
        return
    lock = OnlyOne()
    with tempfile.TemporaryDirectory(prefix='coh-status-') as folder:
        database = Database(Path(folder))
        database.start()
        try:
            for _, name, level in database.heroes():
                say(f'Hero: {name}, level {level}')
        finally:
            database.stop()
    lock.release()
