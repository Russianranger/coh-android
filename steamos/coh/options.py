"""What the player can switch beyond the game's own settings. Kept beside the saved heroes.

The Thor app has the same switches. They are on here where its owner had them on there.
"""
import json
import os
import shutil
import subprocess
import sys

from .common import SAVES, Problem, clean_environment, note, read_json, require, say, write_private

FILE = SAVES / 'options.json'
PRIMALIST = SAVES / 'primalist'  # there while a saved hero is one (written by remember)
KNOWN = (  # name, as it is until the player changes it, what it does
    ('unlock', True, 'Unlock all power sets and costume pieces (the auction house needs this)'),
    ('primalist', True, 'The Primalist, an archetype the original game never released'),
    ('market', True, 'Auction house, with two traders in place of other players'),
    ('teammates', True, 'Teammates to recruit at the VIP Vendor in Atlas Park and Mercy Island'),
    ('taskforces', True, 'Task forces for one hero alone'),
    ('architect', True, 'Mission Architect: publish stories of your own and play them'),
    ('accolades', False, 'Accolade and veteran powers for every hero, without earning them'),
    ('effects', False, 'Water, shadows, bloom and the other graphics effects'),
)
TITLE, HEAD = 'City of Heroes: settings', 'What should be on from the next start?'

# Account rights the DbServer gives the one local account with "unlock" (OverrideAuthBit in servers.cfg): packs,
# promotions, archetypes. The Thor app's list (android/guest/game_diagnostic.py, UNLOCK_AUTH_BITS); a name the
# DbServer does not know ends it.
RIGHTS = (
    'HeroAccess', 'VillainAccess', 'RogueAccess', 'Kheldian', 'ArachnosAccess', 'IsRetailAccount',
    'RogueCompleteBox', 'DVDSpecialEdition', 'CovSpecialEdition',
    'CovPreorder1', 'CovPreorder2', 'CovPreorder3', 'CovPreorder4',
    'GRPreOrderSyndicateTechniques', 'GRPreOrderResistanceTactics', 'GRPreOrderMightOfTheEmpire',
    'GRPreOrderClockworkEfficiency', 'GRPreOrderWillOfTheSeers',
    'MagicPack', 'SupersciencePack', 'MartialArtsPack', 'CyborgPack', 'MacPack', 'WeddingPack',
    'MutantPack', 'RecreationPack', 'HolidayPack', 'AuraPack', 'VanguardPack', 'AnimalPack', 'SteamPunk',
    'Facepalm', 'PocketDVIP', 'JumpPack', 'JetPack', 'Valentine2006',
    'GhoulCostume', 'PraetoriaPDCostume', 'RiktiCostume', 'VahzilokMeatDocCostume', 'CoralaxBossCostume',
    'TargetPromo', 'PaxPromo', 'GenConPromo', 'ComiconPromo',
    'Con2009Bit1', 'Con2009Bit2', 'Con2009Bit3', 'Con2009Bit4', 'Con2009Bit5',
    'Promo2011A', 'Promo2011B', 'Promo2011C', 'Promo2011D', 'Promo2011E',
    'Promo2012A', 'Promo2012B', 'Promo2012C', 'Promo2012D', 'Promo2012E',
    'AceInHoleA', 'AceInHoleB', 'AceInHoleC', 'AceInHoleD', 'AceInHoleE')


def load():
    """Every switch with its value; what the file does not say, or says wrongly, is as it was made."""
    try:
        kept = read_json(FILE, {})
    except Problem:         # damaged: a setting is no reason not to play
        kept = {}
    kept = kept if isinstance(kept, dict) else {}
    values = {name: kept[name] if isinstance(kept.get(name), bool) else value for name, value, _ in KNOWN}
    # The game locks a hero in its list whose archetype is not there for new ones: with one saved it stays.
    values['primalist'] = values['primalist'] or PRIMALIST.exists()
    return values


def save(values):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    write_private(FILE, json.dumps({name: values[name] for name, _, _ in KNOWN}, indent=1) + '\n')


def remember(primalist_saved):
    """At the end of a session: whether one of the heroes is a Primalist."""
    if primalist_saved:
        PRIMALIST.touch()
    else:
        PRIMALIST.unlink(missing_ok=True)


def for_client(values):
    names = {'unlock': 'ARMPORT_UNLOCK_ALL', 'primalist': 'ARMPORT_PRIMALIST'}
    return {variable: 1 for name, variable in names.items() if values[name]}


def for_zone_servers(values):
    """The zone servers' switches (patches/mapserver-single-player). All of them belong to the VIP Vendor's."""
    names = {'teammates': 'ARMPORT_TEAMMATES', 'taskforces': 'ARMPORT_SOLO_TASK_FORCES',
             'accolades': 'ARMPORT_ACCOLADE_POWERS'}
    return for_client(values) | {variable: 1 for name, variable in names.items() if values[name]}


def in_words(values):
    return ', '.join(name for name, _, _ in KNOWN if values[name]) or 'none'


def ask_in_a_window(values):
    """The list in a window with boxes to tick. None when it was closed, False when no window can be shown."""
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        return False
    for program, words in (
            ('kdialog', ['--title', TITLE, '--separate-output', '--checklist', HEAD]
             + [part for name, _, text in KNOWN for part in (name, text, 'on' if values[name] else 'off')]),
            ('zenity', ['--list', '--checklist', '--title', TITLE, '--text', HEAD, '--width', '760', '--height', '420',
                        '--column', '', '--column', 'name', '--column', 'Setting', '--hide-column', '2', '--print-column', '2',
                        '--separator', '\n']
             + [part for name, _, text in KNOWN for part in ('TRUE' if values[name] else 'FALSE', name, text)])):
        path = shutil.which(program)
        if path is None:
            continue
        result = subprocess.run([path, *words], env=clean_environment(), stdin=subprocess.DEVNULL, capture_output=True, text=True)
        note(f'{program}: {result.returncode} {result.stdout.split()}')
        if result.returncode == 0:
            ticked = set(result.stdout.replace('"', ' ').split())
            return {name: name in ticked for name in values}
        if result.returncode == 1:
            return None
    return False


def ask_in_the_terminal(values):
    values = dict(values)
    while True:
        say(HEAD)
        for number, (name, _, text) in enumerate(KNOWN, 1):
            say(f'  {number}  [{"x" if values[name] else " "}]  {text}')
        answer = input('A number switches one, Enter keeps it like this: ').strip()
        if not answer:
            return values
        if answer.isdigit() and 1 <= int(answer) <= len(KNOWN):
            name = KNOWN[int(answer) - 1][0]
            values[name] = not values[name]
        say()


def change(words):
    """`coh options`: without words it asks, with "unlock=off market=on" it does as told."""
    values = load()
    if words:
        for word in words:
            name, _, value = word.partition('=')
            require(name in values and value in ('on', 'off'), f'"{word}" is not like one of these: '
                    + ', '.join(f'{known}=on' for known, _, _ in KNOWN) + ', or =off.')
            values[name] = value == 'on'
    else:
        answer = ask_in_a_window(values)
        if answer is False:
            require(sys.stdin.isatty(), 'There is no window and no terminal to ask in.')
            answer = ask_in_the_terminal(values)
        if answer is None:
            say('Nothing was changed.')
            return
        values = answer
    save(values)
    asked, values = values, load()
    for name, _, text in KNOWN:
        say(f'  [{"x" if values[name] else " "}]  {text}')
    if values['primalist'] and not asked['primalist']:
        say('The Primalist stays as long as one of your heroes is one: the game would not let you play that hero.')
    say('This counts from the next start of the game.')
