"""A start from Steam: the entry in its library, and messages in a window where there is no terminal."""
import os
import shutil
import subprocess

from .common import clean_environment, note, require, say

NAME = 'City of Heroes'


def entry():
    return os.path.expanduser('~/.local/share/applications/coh-steamos.desktop')


def add():
    """Ask Steam to take the game into its library. SteamOS has a program for that; it needs Steam running."""
    require(os.path.isfile(entry()), 'City of Heroes is not set up yet. Run the installer first.')
    program = shutil.which('steamos-add-to-steam')
    require(program, 'This system has no program that adds a game to Steam. Do it by hand: in Steam choose Games, "Add a '
                     f'Non-Steam Game to My Library", tick "{NAME}" and press "Add Selected Programs".')
    result = subprocess.run([program, entry()], env=clean_environment(), capture_output=True, text=True, timeout=60)
    note(f'{program}: {result.returncode} {result.stdout.strip()} {result.stderr.strip()}')
    require(result.returncode == 0, f'Steam did not take the game: {(result.stderr or result.stdout).strip() or "no reason given"}. '
                                    'Is Steam running?')
    say(f'"{NAME}" is in your Steam library now, under Non-Steam.')
    say('Go back to Gaming Mode and start it there.')
    say('If the buttons do not do what the screen says: Steam button, the controller picture beside "Play", and there the '
        'template "Gamepad With Mouse Trackpad".')


def show(text, patience=300, programs=('kdialog', 'zenity', 'xmessage')):
    """An error message in a window of its own, for a start without a terminal."""
    words = {'kdialog': ['--title', NAME, '--error', text], 'zenity': ['--error', '--title', NAME, '--no-markup', '--text', text],
             'xmessage': ['-center', '-title', NAME, text]}
    for name in programs:
        program = shutil.which(name)
        if program is None:
            continue
        try:
            subprocess.run([program, *words[name]], env=clean_environment(), timeout=patience, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except (OSError, subprocess.TimeoutExpired) as error:
            note(f'{name}: {error}')
