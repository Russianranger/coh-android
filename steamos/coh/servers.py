"""The game's own servers, as released for the Thor: DbServer, and how a zone server is started and asked.

Which zone servers run, and when, is decided in coh/zones.py.
"""
import lzma
import re
import shlex
import socket
import time

from . import options
from .common import APP, HOME, RUN, SAVES, SERVER, Problem, note, progress, read_json, require, write_private
from .process import Child, run
from .unpack import spelled
from .wine import PROGRAM, windows_path

DB_PORT = 6997
REQUESTS = RUN / 'maps'  # where DbServer leaves a file for each map it needs
ENDED = RUN / 'ended'    # a file named after its port for every zone server that has ended
CONFIG = SERVER / 'data' / 'server' / 'db' / 'servers.cfg'
CONFIG_ORIGINAL = SERVER / 'servers.cfg.original'
QUICK_START = SERVER / 'coh-server-start.txt'
SCHEMA = SERVER / 'coh-schema.json'

# What the Thor app puts in the same file (android/guest/game_diagnostic.py, game_config).
SETTINGS = ('AdvertisedIp 127.0.0.1', 'UseFakeAuth 1', 'UseQueueServer 0', 'DefaultAccessLevel 9',
            'BlockFreePlayersIfNoAccountServer 0', 'AssertMode Exit', 'NoStats 1', 'DoNotLaunchBeaconMasterServer 1',
            'DoNotLaunchBeaconClients 1', 'DoNotLaunchMapServerTSR 1', 'DisableContainerBackups 1')
# DbServer looks up this week's task force for every map it starts and ends when the file has no
# entry; the original data has no such file. The Thor app writes the same one.
WEEKLY = SERVER / 'data' / 'server' / 'db' / 'weeklyTF.cfg'
WEEKLY_TEXT = 'WeeklyTF\n{\n\tEpochStartTime "2012-01-03" "00:00:00"\n}\n'
# DbServer learns the doors of a zone when that zone runs. From this list it knows the mission doors and the
# contacts of all zones, so a mission can lie where nobody has been yet. Not all 24,795 doors: DbServer sends
# its whole list to every zone and base, and what a busy one cannot take at once (about 250 KB) arrives broken.
DOORS = APP / 'server' / 'doors.db.xz'
# DbServer answers the auction house itself (database/external-maps, wine_local_market.c): prices from the released
# app's table, the heroes' offers in a file beside the database. It refuses a path of 200 characters.
PRICES = HOME / 'game' / 'market-prices.txt'
OFFERS = SAVES / 'local-market.txt'
MARKET = re.compile(r'(?m)^COH_LOCAL_MARKET_V1 (.+?)\r?$')


def config_text(original, database, connection, rights=()):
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
    return '\n'.join([*kept, *SETTINGS, *(f'OverrideAuthBit {name}' for name in rights), 'SqlDbProvider postgresql',
                      f'SqlDbName {database}', f'SqlLogin "{login}"']) + '\n'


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


def hero_place(text, identifier):
    """(map, on the way to another one) of a hero in the servers' memory, 'gone' when it is not
    there, None without an answer."""
    if any(line.strip() == 'invalid container request' for line in text.splitlines()):
        return 'gone'
    match = re.search(rf'(?m)^\s*{identifier}\s+Name\s.*?\sMapId\s+(\d+)\s+SmapId\s+\d+(.*)$', text)
    return (int(match[1]), 'InMapXfer' in match[2]) if match else None


def hero_status(text, identifier):
    """'gone' when the hero is saved and out of the servers' memory, else 'loaded'; None without an answer."""
    if any(line.strip() == 'invalid container request' for line in text.splitlines()):
        return 'gone'
    return 'loaded' if re.search(rf'(?m)^\s*{identifier}\s+Name\s', text) else None


class Servers:
    def __init__(self, prefix, database, logs):
        self.prefix, self.database, self.logs = prefix, database, logs
        self.db = None
        self.options = options.load()

    def environment(self, **extra):
        return self.prefix.environment(**extra)

    def command(self, program, *arguments):
        return [PROGRAM, windows_path(SERVER / program), *arguments]

    def write_config(self, driver):
        write_private(CONFIG, config_text(CONFIG_ORIGINAL.read_text(encoding='utf-8'), 'coh',
                                          self.database.connection(driver),
                                          options.RIGHTS if self.options['unlock'] else ()))
        # Two stock switches the Thor app uses too: no search for changed files, animations on first use.
        write_private(QUICK_START, 'nofilechangecheck_server 1\nquickLoadAnims 1\n')
        write_private(WEEKLY, WEEKLY_TEXT)
        spelled(SERVER, 'data/server/db/Doors.db').write_bytes(lzma.decompress(DOORS.read_bytes()))

    def query(self, *arguments, timeout=30):
        """Ask DbServer through the server program's own query mode."""
        code, text = run(self.command('MapServer.exe', '-nogui', '-db', '127.0.0.1', '-dbquery',
                                      '-timeout', '10000', *arguments),
                         env=self.environment(COH_GAME_LOOPBACK_ONLY=1), cwd=SERVER, timeout=timeout, check=False,
                         log=self.logs / 'queries.txt')
        return text if code == 0 else ''

    def hero_place(self, identifier):
        return hero_place(self.query('-getstatus', '3', str(identifier)), identifier)

    def healthy(self):
        """DbServer and the database carry everything; a zone server may come and go (coh/zones.py)."""
        if self.db is not None and not self.db.alive():
            raise Problem(ended('The database server', self.db))
        require(self.database.server is None or self.database.server.alive(), 'The database ended by itself.')

    def market(self):
        """DbServer's switches for the auction house; none when it is off or cannot be."""
        paths = [windows_path(path) for path in (PRICES, OFFERS)]
        if not self.options['market'] or not PRICES.is_file() or max(map(len, paths)) >= 200:
            note(f'no auction house: switched {"on" if self.options["market"] else "off"}, prices {PRICES.is_file()}')
            return {}
        return dict(zip(('COH_WINE_DB_LOCAL_MARKET', 'COH_WINE_DB_LOCAL_MARKET_PRICES', 'COH_WINE_DB_LOCAL_MARKET_STATE'),
                        (1, *paths)))

    def market_said(self):
        """What the auction house wrote in DbServer's log, without the running business."""
        return [line for line in MARKET.findall(self.db.text()) if line.split()[0] in ('ready', 'off')] if self.db else []

    def start_db(self, patience=600, meanwhile=lambda: None):
        require(port_free(DB_PORT, socket.SOCK_STREAM), f'Something else on this Deck uses port {DB_PORT}, which the '
                                                        'game needs. Restart the Deck and try again.')
        self.db = Child('DbServer', self.command('DbServer.exe', '-start', '0'),
                        env=self.environment(COH_WINE_DB_FIXED_INPUTS=1, COH_WINE_DB_LOOPBACK_ONLY=1,
                                             # No Launcher program: a file per map in REQUESTS instead.
                                             COH_WINE_DB_MANUAL_ATLAS=1, COH_WINE_DB_EXTERNAL_MAPS=1,
                                             COH_WINE_DB_EXTERNAL_MAPS_DIR=windows_path(REQUESTS),
                                             # It waits for the network up to 15 ms at a time, not 1 ms (as the app).
                                             COH_WINE_DB_IDLE_WAIT_MS=15, **self.market()),
                        cwd=SERVER, log=self.logs / 'dbserver.txt')
        expected = read_json(SCHEMA)['columns']
        began = time.monotonic()
        while True:
            self.healthy()
            meanwhile()
            waited = time.monotonic() - began
            require(waited < patience, 'The database server did not become ready in time. '
                                       'The report has the details.')
            if answers(DB_PORT) and self.database.columns() == expected \
                    and map_status(self.query('-getstatus', '1', '1')) == 'stopped':
                return
            progress(f'  database server ... {int(waited)} s')
            time.sleep(0.5)

    def port_is_free(self, port):
        return port_free(port, socket.SOCK_DGRAM)

    def start_map(self, label, log, port, arguments, **extra):
        """One zone server. Its map, or the file that will name it, is in `arguments` or `extra`."""
        cooked = SERVER / 'physx'
        cooked.mkdir(exist_ok=True)
        return Child(label, self.command('MapServer.exe', '-nogui', '-db', '127.0.0.1', '-nosharedmemory', '-nostats',
                         '-udp', str(port), '-tcp', '0', *arguments, '-idleExitTimeout', '0', '-donotautogroup',
                         # The loading screen comes at once at a gate, not after the next zone has opened.
                         '-notimeout', '-notwostagemapxfer', '-svrconfig', windows_path(QUICK_START),
                         # A base asks for a path map, five times, from a computer Cryptic had. Looking up that
                         # name stops the base for 25 s; nobody at this address refuses at once.
                         '-beaconusemasterserver', '127.0.0.1'),
                     env=self.environment(COH_GAME_LOOPBACK_ONLY=1, ARMPORT_SERVER_METRICS=1, ARMPORT_TRUSTED_BINS=1,
                                          ARMPORT_CREATION_SETS=1, ARMPORT_POWER_VENDOR=1, ARMPORT_LEVEL_COMMAND=1,
                                          # Path maps and ragdolls are read while the game draws its loading screen.
                                          ARMPORT_DEFER_ZONE_LOADS=1,
                                          # A failed development check is reported and survived, as on a live server.
                                          ARMPORT_SOFT_DEVASSERT=1,
                                          # One file for all zones; servers may add to it at the same time.
                                          ARMPORT_PHYSX_CACHE=windows_path(cooked / 'meshes.bin'),
                                          **options.for_zone_servers(self.options), **extra),
                     cwd=SERVER, log=self.logs / log)

    def wait_until_saved(self, zones, patience=120):
        """Until no hero is in the servers' memory any more; then every one is in the database."""
        began = time.monotonic()
        left = [number for number, _, _ in self.database.heroes()]
        while left and time.monotonic() - began < patience:
            if not any(child.alive() for child in zones.running()):
                break
            left = [number for number in left if hero_status(self.query('-getstatus', '3', str(number)), number) != 'gone']
            if left:
                progress(f'  saving your hero ... {int(time.monotonic() - began)} s')
                time.sleep(1)
        note(f'saved after {time.monotonic() - began:.1f} s; still loaded: {left}')
        return not left

    def stop(self):
        clean = self.prefix.end()
        if self.db is not None:
            self.db.stop()
        self.db = None
        return clean


def ended(name, child):
    """One sentence for the person; what the program said last goes into the log."""
    note(f'{name}: exit code {child.process.returncode}; last words: {last_words(child)}')
    return f'{name} ended by itself (exit code {child.process.returncode}). The report has the details.'


def last_words(child, lines=6):
    text = [line.strip() for line in child.text(32768).splitlines()
            if line.strip() and 'METRICS' not in line and ':fixme:' not in line]
    return ' / '.join(text[-lines:])[-700:] or '(none)'
