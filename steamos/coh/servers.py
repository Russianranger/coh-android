"""The game's own two servers, as released for the Thor: DbServer and the zone server for Atlas Park."""
import re
import shlex
import socket
import time

from .common import SERVER, Problem, note, progress, read_json, require, write_private
from .process import Child, run
from .wine import PROGRAM, windows_path

DB_PORT = 6997
ZONE_PORT = 7001
CONFIG = SERVER / 'data' / 'server' / 'db' / 'servers.cfg'
CONFIG_ORIGINAL = SERVER / 'servers.cfg.original'
QUICK_START = SERVER / 'coh-server-start.txt'
SCHEMA = SERVER / 'coh-schema.json'

# What the Thor app puts in the same file (android/guest/game_diagnostic.py, game_config).
SETTINGS = ('AdvertisedIp 127.0.0.1', 'UseFakeAuth 1', 'UseQueueServer 0', 'DefaultAccessLevel 9',
            'BlockFreePlayersIfNoAccountServer 0', 'AssertMode Exit', 'NoStats 1', 'DoNotLaunchBeaconMasterServer 1',
            'DoNotLaunchBeaconClients 1', 'DoNotLaunchMapServerTSR 1', 'DisableContainerBackups 1')


def config_text(original, database, connection):
    """servers.cfg with the private database and without a single outside service."""
    replaced = {line.split()[0].lower() for line in SETTINGS} | {
        'overrideauthbit', 'sqldbprovider', 'sqldbname', 'sqllogin', 'sqlinit'}
    kept = [line for line in original.splitlines()
            if not line.split() or line.split()[0].lower() not in replaced]
    settings = {}
    for line in kept:
        if line.strip() and not line.lstrip().startswith(('//', '#')):
            words = shlex.split(line)
            if len(words) >= 2:
                settings[words[0].lower()] = words[1]
    require(settings.get('uselogserver', '0') == '0' and settings.get('sqlallowddl') == '1'
            and 'logserver' not in settings and 'authserver' not in settings,
            'The server configuration asks for an outside service.')
    login = connection.replace(f'Database={database};', '')
    require('"' not in login and '\n' not in login and 'Database=' not in login, 'The database login is malformed.')
    return '\n'.join([*kept, *SETTINGS, 'SqlDbProvider postgresql', f'SqlDbName {database}',
                      f'SqlLogin "{login}"']) + '\n'


def port_free(port, kind):
    """Nobody listens on this port. Closed connections of the last session, which the system
    remembers for a minute, do not count."""
    with socket.socket(socket.AF_INET, kind) as probe:
        if kind == socket.SOCK_STREAM:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(('127.0.0.1', port))
            return True
        except OSError:
            return False


def answers(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(('127.0.0.1', port)) == 0


def map_status(text):
    """What DbServer says of map 1: 'ready', 'starting', 'stopped', or None when it did not answer."""
    for line in text.splitlines():
        match = re.fullmatch(r'\s*1\s+(\S+)\s+(.+?)\s*', line)
        if match and match[1].replace('\\', '/').lower().endswith('city_01_01.txt'):
            if match[2].startswith('NotReady 1 (Not started)'):
                return 'stopped'
            return 'starting' if re.search(r'\bNotReady\b', match[2]) else 'ready'
    return None


def hero_status(text, identifier):
    """'gone' when the hero is saved and out of the servers' memory, else 'loaded'; None without an answer."""
    if any(line.strip() == 'invalid container request' for line in text.splitlines()):
        return 'gone'
    return 'loaded' if re.search(rf'(?m)^\s*{identifier}\s+Name\s', text) else None


class Servers:
    def __init__(self, prefix, database, logs):
        self.prefix, self.database, self.logs = prefix, database, logs
        self.db = self.zone = None

    def environment(self, **extra):
        return self.prefix.environment(**extra)

    def command(self, program, *arguments):
        return [PROGRAM, windows_path(SERVER / program), *arguments]

    def write_config(self, driver):
        write_private(CONFIG, config_text(CONFIG_ORIGINAL.read_text(encoding='utf-8'), 'coh',
                                          self.database.connection(driver)))
        # Two stock switches the Thor app uses too: no search for changed files, animations on first use.
        write_private(QUICK_START, 'nofilechangecheck_server 1\nquickLoadAnims 1\n')

    def query(self, *arguments, timeout=30):
        """Ask DbServer through the server program's own query mode."""
        code, text = run(self.command('MapServer.exe', '-nogui', '-db', '127.0.0.1', '-dbquery',
                                      '-timeout', '10000', *arguments),
                         env=self.environment(COH_GAME_LOOPBACK_ONLY=1), cwd=SERVER, timeout=timeout, check=False,
                         log=self.logs / 'queries.txt')
        return text if code == 0 else ''

    def healthy(self):
        for child, name in ((self.db, 'The database server'), (self.zone, 'The Atlas Park server')):
            if child is not None and not child.alive():
                raise Problem(ended(name, child))
        require(self.database.server is None or self.database.server.alive(), 'The database ended by itself.')

    def start_db(self, patience=600):
        for port, kind in ((DB_PORT, socket.SOCK_STREAM), (ZONE_PORT, socket.SOCK_DGRAM)):
            require(port_free(port, kind), f'Something else on this Deck uses port {port}, which the game needs. '
                                           'Restart the Deck and try again.')
        self.db = Child('DbServer', self.command('DbServer.exe', '-start', '0'),
                        env=self.environment(COH_WINE_DB_FIXED_INPUTS=1, COH_WINE_DB_LOOPBACK_ONLY=1),
                        cwd=SERVER, log=self.logs / 'dbserver.txt')
        expected = read_json(SCHEMA)['columns']
        began = time.monotonic()
        while True:
            self.healthy()
            waited = time.monotonic() - began
            require(waited < patience, 'The database server did not become ready in time. '
                                       'The report has the details.')
            if answers(DB_PORT) and self.database.columns() == expected \
                    and map_status(self.query('-getstatus', '1', '1')) == 'stopped':
                return
            progress(f'  database server ... {int(waited)} s')
            time.sleep(0.5)

    def start_zone(self, patience=900):
        cooked = SERVER / 'physx'
        cooked.mkdir(exist_ok=True)
        self.zone = Child('Atlas Park server', self.command('MapServer.exe', '-nogui', '-db', '127.0.0.1',
                              '-nosharedmemory', '-nostats', '-udp', str(ZONE_PORT), '-tcp', '0', '-map_id', '1',
                              '-donotautogroup', '-notimeout', '-svrconfig', windows_path(QUICK_START)),
                          env=self.environment(COH_GAME_LOOPBACK_ONLY=1, ARMPORT_SERVER_METRICS=1,
                                               ARMPORT_TRUSTED_BINS=1, ARMPORT_CREATION_SETS=1, ARMPORT_POWER_VENDOR=1,
                                               ARMPORT_LEVEL_COMMAND=1,
                                               ARMPORT_PHYSX_CACHE=windows_path(cooked / 'meshes.bin')),
                          cwd=SERVER, log=self.logs / 'atlas-park.txt')
        began = time.monotonic()
        while True:
            self.healthy()
            waited = time.monotonic() - began
            require(waited < patience, 'The Atlas Park server did not become ready in time. '
                                       'The report has the details.')
            # Its measurements begin with its first turn of the main loop; then DbServer must agree.
            if 'ARMPORT_SERVER_METRICS_V1' in self.zone.text(65536) \
                    and map_status(self.query('-getstatus', '1', '1')) == 'ready':
                return
            progress(f'  Atlas Park ... {int(waited)} s')
            time.sleep(0.5)

    def wait_until_saved(self, patience=120):
        """Until no hero is in the servers' memory any more; then every one is in the database."""
        began = time.monotonic()
        left = [number for number, _, _ in self.database.heroes()]
        while left and time.monotonic() - began < patience:
            if self.zone is None or not self.zone.alive():
                break
            left = [number for number in left if hero_status(self.query('-getstatus', '3', str(number)), number) != 'gone']
            if left:
                progress(f'  saving your hero ... {int(time.monotonic() - began)} s')
                time.sleep(1)
        note(f'saved after {time.monotonic() - began:.1f} s; still loaded: {left}')
        return not left

    def stop(self):
        clean = self.prefix.end()
        for child in (self.zone, self.db):
            if child is not None:
                child.stop()
        self.zone = self.db = None
        return clean


def ended(name, child):
    """One sentence for the person; what the program said last goes into the log."""
    note(f'{name}: exit code {child.process.returncode}; last words: {last_words(child)}')
    return f'{name} ended by itself (exit code {child.process.returncode}). The report has the details.'


def last_words(child, lines=6):
    text = [line.strip() for line in child.text(32768).splitlines()
            if line.strip() and 'METRICS' not in line and ':fixme:' not in line]
    return ' / '.join(text[-lines:])[-700:] or '(none)'
