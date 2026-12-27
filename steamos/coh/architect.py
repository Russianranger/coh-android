"""The Mission Architect: stories a player makes, publishes and plays.

Its editor and the test of a story are in the game and the zone server. What is published lives with a server of its
own, the original MissionServer, built from the same source as the client (steamos/build_client.sh). It is a small
32-bit program beside the others: it calls DbServer on this Deck, answers what the Architect's window asks, and writes
every change at once to files among the saved heroes.
"""
import os
import shutil
from pathlib import Path

from .common import RUN, SAVES, SERVER, note
from .process import Child
from .servers import last_words
from .unpack import spelled
from .wine import windows_path

STORIES = SAVES / 'architect'    # what is published, and by whom
READY_MADE = Path(__file__).resolve().parent.parent / 'stories'
PROGRAM = 'MissionServer.exe'
END = RUN / 'architect-ends'     # when this file is there it writes everything out and ends
AGAIN = 3                        # so often it is started once more in one evening when it ends by itself
# The zone servers check a story against the editor's own template. They look for it where Cryptic's people had it.
TEMPLATE, WANTED = (f'data/{folder}/player_created/uitemplate.scrollset' for folder in ('scripts.loc', 'scripts'))


def install(program):
    """`program` is the unpacked MissionServer.exe."""
    pending = SERVER / (PROGRAM + '.new')
    shutil.copyfile(program, pending)
    os.replace(pending, SERVER / PROGRAM)
    target = spelled(SERVER, WANTED)
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_name(target.name + '.new')
    shutil.copyfile(spelled(SERVER, TEMPLATE), pending)
    os.chmod(pending, 0o644)
    os.replace(pending, target)


class Architect:
    """Without it the game says that its servers are being maintained; that is no reason not to play."""

    def __init__(self, servers):
        self.servers = servers
        self.child, self.starts, self.trouble = None, 0, []

    def start(self):
        """As soon as DbServer listens; before that it would try again only after 15 seconds."""
        if not self.servers.options['architect']:
            return
        END.unlink(missing_ok=True)
        STORIES.mkdir(parents=True, exist_ok=True)
        self.starts += 1
        self.child = Child('MissionServer', self.servers.command(PROGRAM),
                           env=self.servers.environment(COH_GAME_LOOPBACK_ONLY=1, COH_MISSION_SERVER_DIR=windows_path(STORIES),
                                                        COH_MISSION_SERVER_END=windows_path(END)),
                           cwd=SERVER, log=self.servers.logs / 'architect.txt')

    def look(self):
        """A few times a second as long as somebody plays."""
        if self.child is None or self.child.alive():
            return
        words = last_words(self.child)
        note(f'the Architect’s server ended with code {self.child.process.returncode}: {words}')
        self.child = None
        if self.starts <= AGAIN:
            self.start()
        else:
            self.trouble.append(f'the Mission Architect’s server ended {self.starts} times: {words}')

    def stop(self, patience=10):
        """Returns whether it wrote everything out. Even without that nothing published is lost: see above."""
        child, self.child = self.child, None
        if child is None or not child.alive():
            return True
        END.touch()
        try:
            child.process.wait(timeout=patience)
        except Exception as error:
            note(f'the Architect’s server: {type(error).__name__}')
            child.stop()
            return False
        note('the Architect’s server has written everything out')
        return True
