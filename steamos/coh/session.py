"""One evening of City of Heroes: database, servers, game, and everything saved and stopped again."""
import signal
import subprocess
import time
from pathlib import Path

from . import VERSION, client, files, measure, options, primalist, report
from .architect import Architect
from .common import HOME, LOGS, RUN, OnlyOne, Problem, State, log_to, note, progress, require, say, seconds
from .pg import Database
from .servers import Servers
from .wine import client_prefix, server_prefix
from .zones import Zones


READY = RUN / 'servers-ready'  # the game's login waits for this file (client patch 0006)


class Interrupted(BaseException):
    """The window was closed, or Ctrl+C: save and stop, do not just die."""


class Signals:
    """The first signal ends the play, later ones do not disturb the saving."""

    NAMES = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)

    def __enter__(self):
        self.armed = True
        self.old = {number: signal.signal(number, self.arrived) for number in self.NAMES}
        return self

    def arrived(self, number, _frame):
        note(f'signal {signal.Signals(number).name}')
        if self.armed:
            self.armed = False
            raise Interrupted()

    def __exit__(self, *_):
        for number, handler in self.old.items():
            signal.signal(number, handler)


def desktop_folder():
    try:
        text = subprocess.run(['xdg-user-dir', 'DESKTOP'], capture_output=True, text=True, timeout=10).stdout.strip()
        if text and Path(text).is_dir():
            return Path(text)
    except (OSError, subprocess.TimeoutExpired):
        pass
    folder = Path.home() / 'Desktop'
    return folder if folder.is_dir() else HOME


class Clock:
    """How long each part of the start took."""

    def __init__(self):
        self.parts = {}
        self.began = self.since = time.monotonic()

    def mark(self, name):
        """How long after the start this was."""
        self.parts[name] = round(time.monotonic() - self.began, 1)
        progress(f'  {name} after {seconds(self.parts[name])}', last=True)

    def lap(self, name):
        """How long this took since the last one."""
        now = time.monotonic()
        self.parts[name] = round(now - self.since, 1)
        self.since = now
        progress(f'  {name}: {seconds(self.parts[name])}', last=True)


def installed():
    steps = State().steps
    return all(name in steps for name in ('wine', 'postgres', 'programs', 'data', 'primalist', 'paths', 'market', 'client', 'architect',
                                       'first start'))


class Backstage:
    """The database, DbServer, the zone servers and the Architect's."""

    def __init__(self, logs):
        self.logs = logs
        self.database = Database(logs)
        self.windows = server_prefix()
        self.servers = Servers(self.windows, self.database, logs)
        self.zones = Zones(self.servers, self.database)
        self.architect = Architect(self.servers)

    def start(self, driver, clock, game):
        """Everything but a zone: the game asks for that when a hero enters. One is loaded ahead meanwhile.
        `game` is called while this waits; it raises when the game is no longer there to wait for."""
        self.windows.end()  # leftovers of a session that was killed
        self.database.start()
        clock.mark('database')
        self.servers.write_config(driver)
        self.zones.prepare()
        self.servers.start_db(meanwhile=game)
        clock.mark('servers')
        self.architect.start()
        self.zones.load_ahead()

    def tick(self):
        """To be called a few times a second as long as somebody plays."""
        self.servers.healthy()
        self.zones.tick()
        self.architect.look()

    def stop(self, save=True):
        """Returns whether every hero is known to be saved and the database closed properly."""
        saved = True
        if save and self.servers.db is not None and self.database.server is not None:
            try:
                saved = self.servers.wait_until_saved(self.zones)
            except Exception as error:
                note(f'waiting for the save: {type(error).__name__}: {error}')
                saved = False
        for step in (self.architect.stop, self.servers.stop, self.zones.forget, self.database.stop):
            try:
                saved = step() is not False and saved
            except Exception as error:
                note(f'stopping: {type(error).__name__}: {error}')
                saved = False
        return saved


def play(*, effects=False, fps_cap=0, vsync=False, windowed=False, screen=None, limit=None):
    """Runs the whole session; returns what went wrong, None when nothing did. `limit` ends the game after so many
    seconds (tests)."""
    lock = OnlyOne()
    require(installed(), 'City of Heroes is not set up yet. Run the installer first.')
    stamp = time.strftime('%Y%m%d-%H%M%S')
    logs = LOGS / stamp
    logs.mkdir(parents=True, exist_ok=True)
    log_to(logs / 'session.txt')
    say(f'City of Heroes for SteamOS, {VERSION}. Everything runs on this Deck; no network is needed.')
    say()
    width, height, full = client.choose_screen(screen, windowed, client.desktop_size())
    chosen = options.load()
    chosen['effects'] = chosen['effects'] or effects
    settings = {'effects': chosen['effects'], 'fps_cap': fps_cap, 'vsync': vsync, 'screen': f'{width}x{height}',
                'full_screen': full, 'extras': [name for name in chosen if chosen[name] and name != 'effects']}
    note(f'settings {settings}')
    back, game = Backstage(logs), client.Game(client_prefix(), logs)
    sampler, clock, problem, heroes, saved, entered = None, Clock(), None, [], False, None
    with Signals():
        try:
            game.prefix.end()  # a game left over from a session that was killed
            say('Starting the game, and its servers behind it. The first time takes longer.')
            READY.unlink(missing_ok=True)
            sampler = measure.Sampler(logs / 'load.csv')
            sampler.start()
            game.start(width, height, full, ready=READY, chosen=chosen, fps_cap=fps_cap, vsync=vsync)
            back.start(State().steps['driver'], clock, game.must_run)
            READY.touch()
            entered = watch(game, back, clock, limit)
        except Interrupted:
            say()
            say('Stopping. Your hero is saved first; please wait.')
        except client.Closed:
            note('the game was closed before the list of heroes')
        except Problem as error:
            problem = str(error)
            say()
            say('Problem: ' + problem)
        except Exception as error:
            problem = f'{type(error).__name__}: {error}'
            say()
            say('Unexpected problem: ' + problem)
        text = game.text()
        game.stop()
        game.keep_log()
        files.keep()
        rows = sampler.finish() if sampler else []
        try:
            heroes = [f'{name}, level {level}' for _, name, level in back.database.heroes()]
            options.remember(back.database.has_class(primalist.CLASS))
        except Exception as error:
            note(f'reading the heroes: {error}')
        saved = back.stop()
        progress('  saved and stopped' if saved else '  stopped', last=True)
        found, limit = report.windows(text), report.SYNCED if vsync or fps_cap else report.FREE
        result = {'version': 1, 'time': stamp, 'frames': report.frame_summary(found, limit),
                  'places': report.places(found, limit), 'zones': back.zones.summary(),
                  'asleep': report.naps(text),
                  'trouble': back.zones.trouble + back.architect.trouble + [f'the game said: {words}' for words in report.alerts(text)],
                  'use': report.loads(rows), 'start': clock.parts, 'options': settings,
                  'saved': saved,
                  'heroes': heroes, 'problem': problem, 'machine': report.machine(),
                  'pad': report.pad(text), 'controllers': report.controllers(), 'market': back.servers.market_said(),
                  'renderer': report.renderer(text), 'entered_zone': entered}
        target = report.bundle(logs, result, desktop_folder())
        report.tidy(LOGS, desktop_folder())
    lock.release()
    say()
    say(report.compose(result))
    say(f'The report and the logs are in this file: {target}')
    return problem


def watch(game, back, clock, limit):
    """Until the game ends. Returns whether a hero reached the zone."""
    login, entered = False, False
    while game.running():
        back.tick()
        game.keyboard()
        text = '' if login and entered else game.text(200000)
        if not login and 'ArmPort login: stage 6' in text:
            login = True
            clock.mark('hero list')
            say('  Choose a hero and press Next. Quit from the game’s menu when you are done.')
            say('  This window then shows the result.')
        if not entered and 'COH_FRAME_TIMES_V1 world=1' in text:
            entered = True
            note('the game draws a zone')
        if limit is not None and time.monotonic() - clock.began > limit:
            note('time limit reached')
            break
        time.sleep(0.25)
    if not login and limit is None:
        game.must_run()
    code = game.child.process.returncode
    if code is not None:
        note(f'the game ended with code {code}')
        require(code == 0, f'The game ended by itself (code {code}). Please send the report.')
    return entered
