"""The game itself: the 64-bit PC client, full screen on whatever desktop started it."""
import os
import re
import shutil
import subprocess
import time

from . import files, options
from .common import CLIENT, RUN, SAVES, clean_environment, note, require
from .process import Child
from .servers import ENDED
from .wine import PROGRAM, windows_path

STDIO = CLIENT / 'armport_stdio.txt'
LAYOUTS = SAVES / 'controller'  # consoleport.json, as the Thor app has it, and one for each hero that has its own
KEYBOARD = RUN / 'keyboard'     # the game makes this file when somebody wants to type
REGISTRY = RUN / 'game.reg'
# What is in the registry at every start. Two questions the game does not have to ask: whether to go into its "safe
# mode", when the last start did not finish, and, once, whether to use its heaviest graphics; "yes" there would undo what
# the launcher sets. And Wine takes every controller through SDL, as one the game knows, none of them raw.
AT_START = (b'REGEDIT4\r\n\r\n[HKEY_CURRENT_USER\\Software\\Cryptic\\CoH]\r\n'
            b'"GameProgress"=-\r\n"ShowLoginDialog"="1"\r\n\r\n'
            b'[HKEY_LOCAL_MACHINE\\System\\CurrentControlSet\\Services\\winebus]\r\n'
            b'"DisableHidraw"=dword:00000001\r\n')
NATIVE = (1280, 800)
SIZES = ((800, 600), (1024, 768), (1280, 720), (1280, 800), (1280, 960), (1600, 900), (1920, 1080), (1920, 1200))


def desktop_size():
    """The size of the screen the game will open on, or None when it cannot be asked."""
    program = shutil.which('xrandr')
    if program is None or not os.environ.get('DISPLAY'):
        return None
    try:
        text = subprocess.run([program, '--current'], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    # Of several screens the primary one; a plain "current" is all of them together.
    match = (re.search(r'(?m)^\S+ connected primary (\d+)x(\d+)\+', text)
             or re.search(r'(?m)^\S+ connected (\d+)x(\d+)\+', text)
             or re.search(r'current (\d+) x (\d+)', text))
    return (int(match[1]), int(match[2])) if match else None


def choose_screen(asked=None, windowed=False, desktop=None):
    """(width, height, full screen). Full screen only at the desktop's own size: no mode is changed."""
    if asked:
        return asked[0], asked[1], not windowed and desktop in (None, asked)
    if windowed or desktop is None:
        return NATIVE[0], NATIVE[1], not windowed
    if desktop in SIZES:
        return desktop[0], desktop[1], True
    fitting = [size for size in SIZES if size[0] <= desktop[0] and size[1] <= desktop[1]]
    require(fitting, f'The screen is too small ({desktop[0]} x {desktop[1]}).')
    return (*(NATIVE if NATIVE in fitting else fitting[-1]), False)


def gaming_mode():
    """Whether gamescope shows the game: then its window is the only one."""
    return ('gamescope' in os.environ.get('XDG_CURRENT_DESKTOP', '').split(':')
            or 'GAMESCOPE_WAYLAND_DISPLAY' in os.environ)


class Closed(Exception):
    """The player closed the game before the list of heroes was there."""


class Game:
    def __init__(self, prefix, logs):
        self.prefix, self.logs = prefix, logs
        self.child = None

    def environment(self, width, height, full_screen, *, ready, chosen, vsync):
        value = self.prefix.environment(
            # What the Thor app gives its client (armport/app/armport_interactive.py).
            ARMPORT_LOOSE_DATA=1, ARMPORT_NO_VERSION_CHECK=1, ARMPORT_STDIO_LOG=STDIO.name, ARMPORT_TRACE_QUIET=1,
            ARMPORT_FIXED_DATA=1, ARMPORT_FPS_LOG=1, ARMPORT_FOLDER_CACHE_SKIP='scripts.loc,server',
            ARMPORT_CREATION_SETS=1, ARMPORT_POWER_VENDOR=1, ARMPORT_QUICK_LOGIN=1,
            # New with the PC client: how long single frames took (steamos/patches/0003), and where to look
            # whether the server of the hero's place has ended (0004).
            COH_FRAME_TIMES_LOG=1, COH_ENDED_SERVERS=windows_path(ENDED),
            # The game and its servers start at the same time; the login waits for this file (0006).
            COH_SERVERS_FILE=windows_path(ready),
            # The controller layer (steamos/controller): where its layouts are, and how it asks for the keyboard.
            COH_PAD_DIR=windows_path(LAYOUTS), COH_KEYBOARD_FILE=windows_path(KEYBOARD))
        if full_screen:
            # The size stays what it was at the start (client patch 0145). A window has a frame and may be resized.
            value.update(ARMPORT_SCREEN_FIXED=f'{width}x{height}',
                         ARMPORT_SCREEN_SIZES=','.join(f'{w}x{h}' for w, h in sorted({*SIZES, (width, height)})))
        value.update({name: str(part) for name, part in options.for_client(chosen).items()})
        if not chosen['effects']:
            value['ARMPORT_GRAPHICS_PROFILE'] = 'effects_off'
        # Mesa: always wait for the screen, or never, whatever the game asks. Without waiting, the Deck's frame limit
        # would hide pictures the game has drawn, not save their power.
        value['vblank_mode'] = '3' if vsync else '0'
        if gaming_mode():
            value['COH_PAD_ALONE'] = '1'  # the only window: when it has no focus it asks for it
        return value

    def start(self, width, height, full_screen, *, ready, chosen, fps_cap=0, vsync=False):
        require(os.environ.get('DISPLAY'), 'There is no screen to open the game on. Start it from Desktop Mode or Steam.')
        STDIO.unlink(missing_ok=True)
        KEYBOARD.unlink(missing_ok=True)
        LAYOUTS.mkdir(parents=True, exist_ok=True)
        files.gather()
        REGISTRY.write_bytes(AT_START)
        self.prefix.run(['reg', 'import', windows_path(REGISTRY), '/reg:64'], check=False, timeout=60)
        self.child = Child('game', [PROGRAM, './CityOfHeroes.exe', '-fullscreen', '1' if full_screen else '0',
                                    '-screen', str(width), str(height), '-showfps', '1', '-verbose', '1', '-maxfps', str(fps_cap),
                                    # Heroes here have the highest access level, and then every flaw in the
                                    # game's data opens a window. It goes to the log instead.
                                    '-db', '127.0.0.1', '-nopopups'],
                           env=self.environment(width, height, full_screen, ready=ready, chosen=chosen, vsync=vsync),
                           cwd=CLIENT,
                           log=self.logs / 'game-wine.txt')

    def text(self, limit=8 * 1024 * 1024):
        try:
            with open(STDIO, 'rb') as source:
                source.seek(0, os.SEEK_END)
                source.seek(max(0, source.tell() - limit))
                return source.read().decode('utf-8', 'replace')
        except FileNotFoundError:
            return ''

    def running(self):
        return self.child is not None and self.child.alive()

    def must_run(self):
        """While the start needs it: a game that is gone before its list of heroes failed, or the player closed it."""
        if not self.running():
            code = self.child.process.returncode
            require(code == 0, f'The game ended by itself before it was ready (code {code}). The report has the details.')
            raise Closed

    def keyboard(self):
        """Open Steam's keyboard when the game asked for it since the last look."""
        try:
            KEYBOARD.unlink()
        except FileNotFoundError:
            return
        program = shutil.which('steam')
        note('the keyboard is wanted' + ('' if program else ', but there is no Steam here'))
        if program:
            subprocess.Popen([program, '-ifrunning', 'steam://open/keyboard'], env=clean_environment(), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def close(self, patience=20):
        """Ask the game to close, as its window's X does: it then tells the server, which saves at once."""
        if not self.running():
            return True
        self.prefix.run(['taskkill', '/IM', 'CityOfHeroes.exe'], check=False, timeout=30)
        deadline = time.monotonic() + patience
        while self.running() and time.monotonic() < deadline:
            time.sleep(0.2)
        note('the game closed when asked' if not self.running() else 'the game did not close when asked')
        return not self.running()

    def stop(self):
        if self.child is not None:
            self.close()
            self.prefix.end()
            self.child.stop()

    def keep_log(self):
        try:
            shutil.copyfile(STDIO, self.logs / 'game.txt')
        except OSError as error:
            note(f'game log: {error}')
