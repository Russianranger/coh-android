"""Wine: two private Windows folders, one for the servers (no screen at all) and one for the game."""
import os
import re
import shutil
import time

from .common import PREFIXES, WINE, Problem, clean_environment, note, require
from .process import run

PROGRAM = WINE / 'bin' / 'wine'
SERVER_PROGRAM = WINE / 'bin' / 'wineserver'


def windows_path(path):
    return 'Z:' + str(path).replace('/', '\\')


class Prefix:
    def __init__(self, name, *, screen):
        self.name = name
        self.path = PREFIXES / name
        self.screen = screen

    def environment(self, **extra):
        value = clean_environment()
        # No menu entries on the Deck's desktop, no .NET or browser downloads, no debugger window.
        off = 'winemenubuilder.exe,mscoree,mshtml=;winedbg.exe='
        if self.screen:
            # Controllers come through SDL. It hides the one Steam makes for a game unless this says not to; Steam may
            # say so itself, but without it there is no controller. And it would take the Deck's own controls as a
            # second one, on the desktop beside the mouse and the keys Steam makes of them there.
            value.update(SDL_GAMECONTROLLER_ALLOW_STEAM_VIRTUAL_GAMEPAD='1', SDL_JOYSTICK_HIDAPI_STEAMDECK='0')
        else:
            off += ';winebus.sys='  # the servers leave the controllers alone
            for name in ('DISPLAY', 'WAYLAND_DISPLAY'):
                value.pop(name, None)
        value.update(WINEPREFIX=str(self.path), WINEARCH='win64', WINEDEBUG='err+all,fixme-all', WINEDLLOVERRIDES=off)
        value.update({name: str(text) for name, text in extra.items()})
        return value

    def run(self, arguments, *, timeout=120, check=True, log=None, **extra):
        return run([PROGRAM, *arguments], env=self.environment(**extra), cwd=self.path.parent,
                   timeout=timeout, check=check, log=log)

    def registry(self, key, name, text, kind='REG_SZ', log=None):
        self.run(['reg', 'add', key, '/v', name, '/t', kind, '/d', text, '/f'], log=log)

    def create(self, log):
        """A fresh Windows folder. An interrupted one is thrown away, never repaired."""
        PREFIXES.mkdir(parents=True, exist_ok=True)
        os.chmod(PREFIXES, 0o700)
        ready = self.path / '.coh-ready'
        if ready.exists():
            return False
        self.end()
        if self.path.exists():
            shutil.rmtree(self.path)
        self.path.mkdir()
        # The first run makes the registry; without a screen it needs the driver that has none.
        self.run(['wineboot', '-i'], timeout=600, log=log, check=False)
        self.wait(180)
        require((self.path / 'drive_c' / 'windows' / 'syswow64' / 'msiexec.exe').is_file(),
                f'Wine could not set up its Windows folder. The log is {log}.')
        if not self.screen:
            self.registry(r'HKCU\Software\Wine\Drivers', 'Graphics', 'null', log=log)
            self.registry(r'HKCU\Software\Wine\Drivers', 'Audio', '', log=log)
        self.wait(60)
        ready.write_text('1\n')
        return True

    def wait(self, timeout):
        """Until every Windows program of this folder has ended."""
        run([SERVER_PROGRAM, '-w'], env=self.environment(), timeout=timeout, check=False)

    def end(self):
        """End every Windows program of this folder; quick when there is none."""
        if not self.path.exists():
            return True
        run([SERVER_PROGRAM, '-k'], env=self.environment(), timeout=20, check=False)
        try:
            run([SERVER_PROGRAM, '-w'], env=self.environment(), timeout=20, check=False)
        except Exception as error:  # a hung program: take the hard way
            note(f'{self.name}: {error}')
            run([SERVER_PROGRAM, '-k9'], env=self.environment(), timeout=20, check=False)
            time.sleep(1)
            return False
        return True


def server_prefix():
    return Prefix('servers', screen=False)


def client_prefix():
    return Prefix('client', screen=True)


def install_database_driver(prefix, parts, log):
    """The 32-bit driver the original server speaks to PostgreSQL with. Returns its name."""
    name = driver_name(prefix, parts, log)
    if name is None:
        # 32-bit msiexec writes the 32-bit registry, where the 32-bit server looks.
        prefix.run([r'C:\windows\syswow64\msiexec.exe', '/i', windows_path(parts / 'psqlodbc_x86.msi'),
                    '/qn', '/norestart'], timeout=300, log=log, check=False)
        prefix.wait(60)
        name = driver_name(prefix, parts, log)
    require(name is not None, f'The database driver could not be installed. The log is {log}.')
    return name


def driver_name(prefix, parts, log):
    _, text = prefix.run([windows_path(parts / 'runtime-probe.exe'), '--odbc-driver'], timeout=90, check=False, log=log)
    names = re.findall(r'(?m)^COH_ODBC_DRIVER_V1 NAME (PostgreSQL Unicode(?:\(x86\))?)\s*$', text)
    if len(names) == 1 and re.search(r'(?m)^COH_ODBC_DRIVER_V1 PASS bits=32\s*$', text):
        return names[0]
    return None


def version():
    try:
        return run([PROGRAM, '--version'], env=clean_environment(), timeout=30)[1].strip()
    except Exception as error:
        raise Problem(f'Wine does not run on this system: {error}') from error
