"""What a player makes in the game and the game keeps beside its program: stories, saved costumes, pictures.

The folder of the game is made anew when its data change. So these are links to folders among the saved heroes, and
the few single files of the kind ("save as default" in the options) are copied there after each session.
"""
import os
import shutil

from .common import CLIENT, SAVES, note

MINE = SAVES / 'files'
FOLDERS = ('Missions', 'Custom_Critter', 'CustomVillainGroup', 'costumes', 'PowerCust', 'screenshots', 'client_demos',
           'COHLOCAL')  # the last one: notes about other players
SINGLE = ('options.txt', 'keybinds.txt', 'wdw.txt', 'chat.txt')


def as_named(folder, name):
    """The entry of this name whatever its capitals: a Windows program does not distinguish them."""
    for entry in folder.iterdir() if folder.is_dir() else ():
        if entry.name.casefold() == name.casefold():
            return entry
    return folder / name


def move_in(source, target):
    """The contents of one folder into another; what is there already under the same name keeps it."""
    target.mkdir(parents=True, exist_ok=True)
    for entry in sorted(source.iterdir()):
        place = target / entry.name
        if entry.is_dir() and not entry.is_symlink():
            move_in(entry, place)
            continue
        number = 1
        while os.path.lexists(place):
            if place.is_file() and entry.is_file() and place.read_bytes() == entry.read_bytes():
                break
            number += 1
            place = target / f'{entry.stem} ({number}){entry.suffix}'
        os.replace(entry, place)
    source.rmdir()


def gather():
    """Before the game starts, and before its folder is made anew."""
    if not CLIENT.is_dir():
        return
    for name in FOLDERS:
        home = MINE / name
        home.mkdir(parents=True, exist_ok=True)
        place = as_named(CLIENT, name)
        if place.is_symlink():
            if os.path.realpath(place) == os.path.realpath(home):
                continue
            place.unlink()
        elif place.is_dir():
            move_in(place, home)
            note(f'{name}: now among the saved heroes')
        (CLIENT / name).symlink_to(os.path.relpath(home, CLIENT))
    for name in SINGLE:
        kept, place = MINE / name, as_named(CLIENT, name)
        if kept.is_file() and not place.exists():
            shutil.copyfile(kept, place)


def give(stories):
    """The stories that come with the package go to the player's own, each once: who deletes one does not get it back."""
    home, record = MINE / 'Missions', MINE / 'stories-given.txt'
    given = record.read_text(encoding='utf-8').splitlines() if record.is_file() else []
    home.mkdir(parents=True, exist_ok=True)
    for story in sorted(stories.glob('*.storyarc')):
        if story.name not in given:
            if not as_named(home, story.name).exists():
                shutil.copyfile(story, home / story.name)
            given.append(story.name)
    record.write_text(''.join(name + '\n' for name in given), encoding='utf-8')


def keep():
    """After a session, and before the game's folder is made anew."""
    for name in SINGLE:
        place, kept = as_named(CLIENT, name), MINE / name
        if place.is_file() and (not kept.is_file() or kept.read_bytes() != place.read_bytes()):
            MINE.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(place, kept)
