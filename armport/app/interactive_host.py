#!/usr/bin/env python3
"""Exercise the selected ARM64 creation/reopen guest with retained app assets."""
import argparse
import copy
import datetime
import filecmp
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import struct
import subprocess
import time
import zipfile

import mapserver_phases
import retained_assets
import stage_app_assets
import runtime_host
import server_pipeline
import trap_sampler

ROOT = Path(__file__).resolve().parents[2]
import sys
sys.path.insert(0, str(ROOT / 'armport/audio'))
import audio_receiver
spec = importlib.util.spec_from_file_location('armport_existing_reopen_host',
    ROOT / 'tools/android/interactive/character_reopen_host_smoke.py')
reopen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reopen)
character, require = reopen.character, reopen.require


# Creator transition checks for the ARM64 lane (Astra review 5672637914, OCR
# evidence in PR #8 comment 6451908706). The shared host driver clicks fixed
# positions; a primary power click that did not register left the creator on
# the Powers page ("Choose Primary Power set and Power to continue") and later
# steps failed far downstream ("Rendered No button not found").
PRIMARY_HINT_REGION = (480, 530, 780, 565)
PRIMARY_RETRIES = 2
COSTUME_TOKENS = {'head', 'weapons', 'colors'}
# 20 since 0.13.85: with every costume piece unlocked the page was not up within 5 checks (run 45582592008).
COSTUME_ATTEMPTS = 20
# After this many checks without the costume page the Next click of the Body page is sent again:
# in runs 45582592008 and 45595038618 the creator stayed on the Body page (its words: Body, HUGE
# read as HIDE, the hero's name) while the same script went through in three other runs.
COSTUME_RECLICK_AT = (3, 8)


def ocr_words(tsv):
    """Level-5 OCR words with confidence of at least 20, casefolded."""
    import csv, io
    words = set()
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        try:
            if int(row['level']) == 5 and float(row['conf']) >= 20:
                text = (row.get('text') or '').strip().strip('.,:;!?[](){}<>|').casefold()
                if text: words.add(text)
        except (KeyError, TypeError, ValueError):
            continue
    return words


def primary_selection_pending(tsv):
    words = ocr_words(tsv)
    return 'choose' in words and 'primary' in words


def costume_page_shown(tsv):
    return bool(ocr_words(tsv) & COSTUME_TOKENS)


def screen_words(tsv, limit=90, width=20):
    """The OCR words of a frame in reading order, bounded, for a failure notice."""
    import csv, io
    words = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter='\t'):
        try:
            if int(row['level']) == 5 and float(row['conf']) >= 20:
                text = ''.join(c for c in (row.get('text') or '').strip() if c.isalnum() or c in "-'/")
                if len(text) > 1: words.append(text[:width])
        except (KeyError, TypeError, ValueError):
            continue
    return words[:limit]


def armport_creation_actions():
    actions = list(character.creation_actions())
    names = [action[2] for action in actions]
    actions.insert(names.index('select_primary_power') + 1,
                   ('verify_primary', None, 'verify_primary_power_selected'))
    names = [action[2] for action in actions]
    actions.insert(names.index('body_next') + 1, ('verify_costume', None, 'verify_costume_page'))
    return tuple(actions)


# 0.13.88: the single-player probe makes a Primalist (Thor 0.13.87: a saved Primalist could not be
# reopened, and no CI hero had ever been one). uiPlaystyle.c draws the play styles 57 units apart
# from y 130 of its 1024x768 layout (Melee is the second: y 146 at 800x600); the archetype bars
# start at y 103, 54 units each, 400 wide from x 66. The bar is found by its rendered name.
MELEE_PLAYSTYLE = (170, 146)
ARCHETYPE_LIST_REGION = (30, 70, 400, 390)
PRIMALIST_CLASS = 'class_primalist'


def primalist_creation_actions():
    actions = list(armport_creation_actions())
    names = [action[2] for action in actions]
    first = names.index('preposition_select_ranged_playstyle')
    actions[first:first + 2] = character.click_steps('select_melee_playstyle', *MELEE_PLAYSTYLE)
    names = [action[2] for action in actions]
    first = names.index('preposition_select_blaster')
    actions[first:first + 2] = [('move', (600, 300), 'clear_cursor_before_select_primalist'),
                                ('ocr_move', ('Primalist', ARCHETYPE_LIST_REGION), 'preposition_select_primalist'),
                                ('ocr_click', None, 'select_primalist')]
    return tuple(actions)


def primalist_creation_requested():
    """The probe's creation session makes a Primalist (not the heroes probe, whose script is its own)."""
    return (single_player_probe_requested() and 'COH_PRIMALIST=1' in single_player_probe_options()
            and not heroes_probe_requested())


def hero_class_check(report, key):
    """With the Primalist probe both sessions must have saved a Primalist; the notice names the class."""
    proof = report.get(key) if isinstance(report, dict) else None
    name = proof.get('class_name') if isinstance(proof, dict) else None
    print('ARMPORT_HERO_CLASS_V1 ' + json.dumps({'session': key, 'class_name': name if isinstance(name, str) else None},
                                                separators=(',', ':'))[:200], flush=True)
    if primalist_creation_requested():
        require(isinstance(name, str) and name.casefold() == PRIMALIST_CLASS,
                'Primalist probe: the saved hero is not a Primalist (' + str(name)[:40] + ')')
    return name


class ArmPortCharacterInteraction(character.CharacterInteraction):
    """The shared creation script plus page-transition proof before later clicks."""
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + armport_creation_actions()

    def __init__(self, session, evidence, finish_path):
        super().__init__(session, evidence, finish_path)
        self.result['armport_transition_checks'] = []
        self.primary_retries = 0
        self.costume_attempts = 0

    def custom_action(self, kind, value, name, connection, frame, events, sequence, now):
        if kind not in ('verify_primary', 'verify_costume'):
            return super().custom_action(kind, value, name, connection, frame, events, sequence, now)
        if kind == 'verify_primary':
            tsv, stem = character.read_ocr(frame, self.evidence, name, self.primary_retries + 1, PRIMARY_HINT_REGION)
            pending = primary_selection_pending(tsv)
            self.result['armport_transition_checks'].append({'check': name, 'retry': self.primary_retries,
                'primary_selection_pending': pending, 'evidence': stem, 'frame_sequence': sequence})
            if pending:
                require(self.primary_retries < PRIMARY_RETRIES,
                        'Primary power selection did not register after %d retries; the creator is still on '
                        'the Powers page ("Choose Primary Power set and Power to continue")' % PRIMARY_RETRIES)
                self.primary_retries += 1
                # Replay the set and power selection; on_frame then advances to it.
                self.action = next(index for index, action in enumerate(self.ACTIONS)
                                   if action[2] == 'preposition_select_primary_set') - 1
            return True
        tsv, stem = character.read_ocr(frame, self.evidence, name, self.costume_attempts + 1, (0, 0, 800, 600))
        shown = costume_page_shown(tsv)
        self.costume_attempts += 1
        self.result['armport_transition_checks'].append({'check': name, 'attempt': self.costume_attempts,
            'costume_page_shown': shown, 'evidence': stem, 'frame_sequence': sequence})
        # What the screen says, shown or not (read from the job log; frames are not downloadable).
        self.result['armport_transition_checks'][-1]['words'] = screen_words(tsv)
        if not shown:
            require(self.costume_attempts < COSTUME_ATTEMPTS,
                    'Costume page (HEAD/WEAPONS/Colors) not reached after body_next; inspect retained creator frames')
            if self.costume_attempts in COSTUME_RECLICK_AT:
                # The Next click did not register: move there and click again, then check again.
                self.result['armport_transition_checks'][-1]['reclick'] = True
                self.action = next(index for index, action in enumerate(self.ACTIONS)
                                   if action[2] == 'preposition_body_next') - 1
            else:
                # Stay on this check: wait for later frames before trying again.
                self.action -= 1
        return True


# 0.13.87 (CI only): several heroes in the one account. After the two ordinary sessions a third
# makes a second hero from the game's character list during a reopen ("Play"), and a fourth enters
# with the first hero while the second, played last, is the one the launch expects.
HEROES_PROBE_ENV = 'COH_HEROES_PROBE'
SECOND_HERO = 'HEROTWO'
# The second slot of the character list: uiLogin.c draws 13 slots in 660 units of its 1024x768
# layout (LINE_HEIGHT), 39.7 pixels each at 800x600; the first is clicked at (200, 72).
SECOND_SLOT = (200, 112)
CREATOR_ATTEMPTS = 12
HEROES_PROBE_SECONDS = 3000


UPDATE_PROBE_ENV = 'COH_UPDATE_PROBE'
EARLIER_CONTENT_EDIT = ('defs/classes/pc_primalist.def', b'"archetypeicon_primalist.tga"',
                        b'"archetypeicon_primalist.texture"',
                        'Primalist zip localdata/Defs/classes/PC_Primalist.def')


def update_probe_requested():
    """0.13.89: the first session runs with the content the previous app version shipped.

    An update that changes the single-player content meets data trees made with the old one. No
    CI run had ever done that; on the Thor 0.13.88 could not replace the old tree and no zone
    started (export 20261127-035141). The probe makes and saves a Primalist with the earlier
    content and reopens it with this version's, on the same kept state.
    """
    value = os.environ.get(UPDATE_PROBE_ENV, '')
    require(value in ('', '0', '1'), UPDATE_PROBE_ENV + ' must be empty, 0 or 1')
    return value == '1'


def earlier_content_folder(target, source=None):
    """Write the content folder as the previous version shipped it; returns both identities.

    The versions differ in one line of one file (EARLIER_CONTENT_EDIT), so the earlier folder is
    this one with that line and its manifest record put back; the result must be exactly the
    identity that version shipped (single_player_content.IDENTITY_HISTORY), or the probe stops.
    """
    source = Path(source or stage_app_assets.SINGLE_PLAYER_CONTENT)
    sys.path.insert(0, str(ROOT / 'android/guest'))
    try:
        import single_player_content
    finally:
        sys.path.pop(0)
    history = single_player_content.IDENTITY_HISTORY
    manifest = json.loads((source / 'manifest.json').read_text())
    require(len(history) >= 2 and manifest.get('files_sha256') == history[-1],
            'Update probe: this content is not the last of the identity history')
    name, new, old, origin = EARLIER_CONTENT_EDIT
    require(not Path(target).exists(), 'Update probe: the earlier content folder already exists')
    shutil.copytree(source, target)
    path = Path(target) / 'data' / name
    data = path.read_bytes()
    require(data.count(new) == 1, 'Update probe: the changed line is not in this content')
    data = data.replace(new, old)
    path.write_bytes(data)
    record = manifest['files'][name]
    record.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), origin=origin)
    manifest['files_sha256'] = hashlib.sha256(json.dumps(manifest['files'], sort_keys=True,
                                                         separators=(',', ':')).encode()).hexdigest()
    require(manifest['files_sha256'] == history[-2],
            'Update probe: the rebuilt folder is not the content the previous version shipped')
    (Path(target) / 'manifest.json').write_text(json.dumps(manifest, indent=1, sort_keys=True) + '\n')
    return {'earlier': history[-2], 'current': history[-1]}


def exchange_staged_files(assets, other):
    """Exchange, by rename, every file whose bytes differ between two staged folders; returns their names.

    The update probe's first session must see the earlier version's content, and every other
    file must stay the very file the reopen sees: several guest steps key their reuse on a
    source file's inode and time. With a second folder bound instead (run 45947520586) the
    reopen verified the world archive again, a state the retained host checks do not know.
    Calling it again with the same folders puts everything back.
    """
    assets, other = Path(assets), Path(other)
    def listed(root):
        return {path.relative_to(root).as_posix() for path in root.rglob('*')
                if path.is_file() and not path.is_symlink()}
    # A file only one folder holds (something a later step added to the first) is left alone.
    differing = [name for name in sorted(listed(assets) & listed(other))
                 if not filecmp.cmp(assets / name, other / name, shallow=False)]
    for name in differing:
        aside = other / (name + '.exchange')
        require(not os.path.lexists(aside), 'Update probe: an exchange was left unfinished')
        os.replace(assets / name, aside)
        os.replace(other / name, assets / name)
        os.replace(aside, other / name)
    return differing


def shared_tree_records(report, limit=16):
    """Every shared server data record of a session report (each zone tree has one)."""
    found, pending = [], [report]
    while pending and len(found) < limit:
        value = pending.pop()
        if isinstance(value, dict):
            if isinstance(value.get('shared_trees'), list) and isinstance(value.get('removed'), dict):
                found.append(value)
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value[:64])
    return found


def update_probe_validate(created, reopened, identities):
    """The reopen ran with the new content over the old session's trees, and replaced the old content's tree."""
    def content(report):
        value = report.get('single_player_content')
        return value.get('identity') if isinstance(value, dict) else None
    require(content(created) == identities['earlier'],
            'Update probe: the first session did not run with the earlier content')
    require(content(reopened) == identities['current'],
            'Update probe: the reopen did not run with this version\'s content')
    def rows(report):
        return [{'trees': [(row.get('kind'), row.get('reused'), row.get('files')) for row in record['shared_trees']
                           if isinstance(row, dict)][:4],
                 'removed': record['removed'], 'link_seconds': record.get('link_seconds')}
                for record in shared_tree_records(report)]
    before, after = rows(created), rows(reopened)
    summary = {'format': 1, 'content': identities, 'creation': before[:3], 'reopen': after[:3]}
    # Printed before the checks: a refused probe shows what the sessions reported.
    print('ARMPORT_UPDATE_PROBE_V1 ' + json.dumps(summary, separators=(',', ':'))[:3800], flush=True)
    require(any(kind == 'content_folders' for row in before for kind, _reused, _files in row['trees']),
            'Update probe: the first session made no content tree')
    replaced = [row for row in after
                if row['removed'].get('other_identity_trees', 0) >= 1
                and ('content_folders', False) in [(kind, reused) for kind, reused, _files in row['trees']]]
    require(replaced, 'Update probe: the reopen did not replace the earlier content\'s tree')
    require(all(any(kind == 'untouched_folders' and reused for kind, reused, _files in row['trees'])
                for row in replaced), 'Update probe: the untouched folders were linked again')
    return summary


def heroes_probe_requested():
    value = os.environ.get(HEROES_PROBE_ENV, '')
    require(value in ('', '0', '1'), HEROES_PROBE_ENV + ' must be empty, 0 or 1')
    # The account probe (0.13.94) is the heroes probe with another last session.
    return value == '1' or os.environ.get('COH_ACCOUNT_PROBE') == '1'


def creator_opened(tsv, listed=None):
    """The creator's first page: it names Primal Earth and Praetorian Earth, and the character
    list (with the first hero's name, which the reopen script finds by the same reading) is gone.
    None: neither is certain on this frame."""
    words = {word.casefold() for word in screen_words(tsv, limit=200)}
    if words & {'primal', 'praetorian', 'praetoria'}:
        return True
    if listed is not None and listed.casefold() in words:
        return False
    return None


def second_hero_actions(name):
    creation = list(armport_creation_actions())
    names = [action[2] for action in creation]
    body = [('text', name, action[2]) if action[2] == 'enter_character_name' else action
            for action in creation[names.index('preposition_select_primal_earth'):]]
    actions = [('login', None, 'wait_existing_character_list'),
               ('move', (600, 100), 'clear_cursor_before_second_slot')]
    actions += character.click_steps('open_second_character_creator', *SECOND_SLOT)
    actions += [('verify_creator', None, 'verify_creator_opened')]
    return tuple(actions + body)


class SecondHeroInteraction(ArmPortCharacterInteraction):
    """A reopen session in which the script makes a new hero in the second slot of the character list."""
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + second_hero_actions(SECOND_HERO)
    FIRST_HERO = None      # the name on the character list (set by the probe before the session)

    def __init__(self, session, evidence, finish_path):
        super().__init__(session, evidence, finish_path)
        self.creator_attempts = self.creator_unsure = 0
        self.result['character_name'] = SECOND_HERO

    def custom_action(self, kind, value, name, connection, frame, events, sequence, now):
        if kind != 'verify_creator':
            return super().custom_action(kind, value, name, connection, frame, events, sequence, now)
        tsv, stem = character.read_ocr(frame, self.evidence, name, self.creator_attempts + 1, (0, 0, 800, 600))
        shown = creator_opened(tsv, self.FIRST_HERO)
        self.creator_attempts += 1
        self.creator_unsure = self.creator_unsure + 1 if shown is None else 0
        self.result['armport_transition_checks'].append({'check': name, 'attempt': self.creator_attempts,
            'creator_opened': shown, 'evidence': stem, 'frame_sequence': sequence, 'words': screen_words(tsv)})
        # Two frames in a row without the character list count as the creator (its page words
        # are small print); a frame that still shows the list is a click that did not register.
        if shown is True or self.creator_unsure >= 2:
            return True
        require(self.creator_attempts < CREATOR_ATTEMPTS,
                'The character creator did not open from the second slot of the character list')
        if shown is False and self.creator_attempts in (4, 8):
            self.result['armport_transition_checks'][-1]['reclick'] = True
            self.action = next(index for index, action in enumerate(self.ACTIONS)
                               if action[2] == 'preposition_open_second_character_creator') - 1
        else:
            self.action -= 1
        return True


# 0.13.94 (CI only): the launcher's own login, quick login and a hero deleted in the character
# list. With the heroes probe: the session that makes the second hero logs in through the
# client's own check (patch 0137), and a last session, started by quick login, deletes that
# hero in the character list and enters with the first one. The second hero was played last,
# so it is the hero the launch expects: its deletion is the harder case for the guest.
ACCOUNT_PROBE_ENV = 'COH_ACCOUNT_PROBE'
# CI's launcher login is the local account's own name with the fixture password: the shared
# login script types what it always types (its account check reads COHLOCAL), and what the
# session proves is the client's check itself, by the line the client prints. A refused login
# is run on the host only (armport/tests/test_single_player_login.py).
PROBE_LOGIN = ('COHLOCAL', 'offline', '0123456789abcdef0123456789abcdef')
# uiLogin.c draws the delete button at (900, 31) of its 1024x768 layout.
DELETE_BUTTON = (703, 24)
DELETE_DIALOG_REGION = (150, 180, 650, 480)
DELETE_ATTEMPTS = 10


def account_probe_requested():
    value = os.environ.get(ACCOUNT_PROBE_ENV, '')
    require(value in ('', '0', '1'), ACCOUNT_PROBE_ENV + ' must be empty, 0 or 1')
    return value == '1'


def probe_login_settings():
    name, password, salt = PROBE_LOGIN
    key = hashlib.pbkdf2_hmac('sha512', password.encode(), bytes.fromhex(salt), 10000, 64).hex()
    return ['COH_LOGIN_NAME=' + name, 'COH_LOGIN_SALT=' + salt, 'COH_LOGIN_KEY=' + key]


# The login script's place for the one server of the list (login_host_smoke: select_local_server).
SERVER_ENTRY = (644, 219)
QUICK_SERVER_ACTION = ('quick_server', None, 'choose_server_if_shown')
QUICK_SERVER_CHECKS = 14
SERVER_HEADING_REGION = (540, 175, 760, 205)


def delete_hero_actions(name):
    actions = [QUICK_SERVER_ACTION, ('login', None, 'wait_existing_character_list'),
               ('move', (600, 100), 'clear_cursor_before_second_hero')]
    actions += character.click_steps('select_second_hero', *SECOND_SLOT)
    actions += character.click_steps('open_delete_dialog', *DELETE_BUTTON)
    actions += [('command', name, 'type_deleted_hero_name'),
                ('move', (600, 100), 'clear_cursor_before_delete_ok'),
                ('delete_ok_move', None, 'find_delete_ok'),
                ('delete_ok_click', None, 'confirm_delete'),
                ('move', (600, 100), 'clear_cursor_after_delete'),
                ('verify_deleted', name, 'verify_second_hero_deleted')]
    # Then the ordinary reopen with the first hero (found by its rendered name), /stuck and logout.
    return tuple(actions) + tuple(reopen.reopen_actions()[1:])


class DeleteHeroInteraction(reopen.ReopenInteraction):
    """A session opened by quick login: the second hero is deleted in the character list, the first enters."""
    # The client submits its login screen itself: nothing is typed. A client built before the
    # quick login chose the server too (build 46326544279) stops at "Select a server"; the
    # script then clicks the one entry, and with a later client it finds nothing to click.
    LOGIN_ACTIONS = (QUICK_SERVER_ACTION,)
    ACTIONS = delete_hero_actions(SECOND_HERO)

    def __init__(self, session, evidence, finish_path):
        super().__init__(session, evidence, finish_path)
        self.delete_attempts = self.deleted_checks = 0
        self.server_checks = self.server_clicks = 0
        self.server_pointer = False
        self.result['server_checks'] = []
        self.delete_ok = None
        self.result['delete_checks'] = []

    def fixture_text(self, connection, value):
        if value == SECOND_HERO:
            # The dialog's field has the keyboard; the name must match letter for letter.
            for letter in value:
                character.key(connection, ord(letter))
        else:
            super().fixture_text(connection, value)

    def custom_action(self, kind, value, name, connection, frame, events, sequence, now):
        if kind == 'quick_server':
            if self.server_pointer:
                reopen.host.pointer_click(connection, *SERVER_ENTRY)
                self.server_pointer = False
                self.server_clicks += 1
                self.action -= 1
                return True
            self.server_checks += 1
            # The heading "SELECT A SERVER", read as one line (run 46345102781: the whole frame's
            # words did not hold it; this row of that run's frame reads SELECT A SERVER).
            tsv, stem = character.read_ocr(frame, self.evidence, name, self.server_checks, SERVER_HEADING_REGION,
                                           single_line=True)
            words = {word.casefold() for word in screen_words(tsv, limit=20)}
            listed = 'server' in words and self.server_clicks < 3
            past = self.server_clicks > 0
            self.result['server_checks'].append({'attempt': self.server_checks, 'server_list_shown': listed,
                'words': sorted(words)[:8], 'evidence': stem, 'frame_sequence': sequence})
            if listed:
                reopen.host.pointer_move(connection, *SERVER_ENTRY)
                self.server_pointer = True
            if listed or not (past or self.server_checks >= QUICK_SERVER_CHECKS):
                self.action -= 1               # look again on a later frame
            return True
        if kind == 'delete_ok_move':
            self.delete_attempts += 1
            match, stem = character.read_button(frame, self.evidence, 'OK', name, self.delete_attempts,
                                                DELETE_DIALOG_REGION)
            self.result['delete_checks'].append({'check': name, 'attempt': self.delete_attempts,
                'found': match is not None, 'evidence': stem, 'frame_sequence': sequence})
            if match is None:
                tsv, _ = character.read_ocr(frame, self.evidence, name + '-screen', self.delete_attempts, (0, 0, 800, 600))
                self.result['delete_checks'][-1]['words'] = screen_words(tsv)
                require(self.delete_attempts < DELETE_ATTEMPTS,
                        "The delete dialog's OK button was not found: "
                        + ' '.join(self.result['delete_checks'][-1]['words'])[:300])
                self.action -= 1               # look again on a later frame
                return True
            self.delete_ok = match[:2]
            reopen.host.pointer_move(connection, *self.delete_ok)
            return True
        if kind == 'delete_ok_click':
            require(self.delete_ok is not None, 'Missing delete dialog button location')
            reopen.host.pointer_click(connection, *self.delete_ok)
            return True
        if kind == 'verify_deleted':
            self.deleted_checks += 1
            tsv, stem = character.read_ocr(frame, self.evidence, name, self.deleted_checks, (0, 0, 800, 600))
            words = screen_words(tsv, limit=200)
            shown = value.casefold() in {word.casefold() for word in words}
            self.result['delete_checks'].append({'check': name, 'attempt': self.deleted_checks,
                'name_still_shown': shown, 'evidence': stem, 'frame_sequence': sequence, 'words': words[:90]})
            if shown:
                # The dialog (which names the hero) or the list still shows it: wait, at most ten frames.
                require(self.deleted_checks < DELETE_ATTEMPTS,
                        'The deleted hero is still on the screen: ' + ' '.join(words)[:300])
                self.action -= 1
            return True
        return super().custom_action(kind, value, name, connection, frame, events, sequence, now)


def account_probe_validate(report, *, label):
    """What the account probe's two sessions add to the heroes probe's own checks."""
    require(isinstance(report, dict), 'Account probe: no report')
    login = report.get('client_login')
    lines = login.get('client') if isinstance(login, dict) else None
    require(isinstance(lines, dict), 'Account probe: the session has no record of the client login: '
            + json.dumps(login)[:300])
    if label == 'second-hero':
        require(login.get('launcher_login') is True and login.get('quick_login') is False
                and lines.get('launcher_login_set') == 1 and lines.get('launcher_login_accepted', 0) >= 1
                and lines.get('launcher_login_refused') == 0 and lines.get('launcher_login_malformed') == 0,
                'Account probe: the client did not accept the launcher login: ' + json.dumps(login)[:400])
        return {'launcher_login': True, 'client': lines}
    proof = report.get('character_reopen')
    require(isinstance(proof, dict) and report.get('passed') is True and proof.get('verified') is True,
            'Account probe: the session after the deletion did not end with a verified save')
    heroes = proof.get('heroes') if isinstance(proof.get('heroes'), dict) else {}
    deleted = heroes.get('deleted')
    require(isinstance(deleted, list) and len(deleted) == 1 and deleted[0].get('name') == SECOND_HERO
            and type(deleted[0].get('character_id')) is int and deleted[0]['character_id'] > 1
            and deleted[0].get('was_the_expected_hero') is True
            and heroes.get('count') == 1 and heroes.get('order') == [1]
            and heroes.get('expected_character_id') == deleted[0]['character_id']
            and heroes.get('chosen_character_id') == 1 and heroes.get('choice') == 'another_saved_hero'
            and proof.get('character_id') == 1 and proof.get('baseline_character_id') == 1
            and proof.get('created_in_session') is not True
            and proof.get('login_count') == proof.get('before_login_count', -2) + 1,
            'Account probe: the deletion was not followed, or the first hero was not saved: '
            + json.dumps({key: proof.get(key) for key in ('character_id', 'baseline_character_id', 'heroes',
                                                           'login_count', 'before_login_count')})[:700])
    require(login.get('quick_login') is True and login.get('launcher_login') is False
            and lines.get('quick_login_submitted') == 1 and lines.get('quick_login_chose_server') == 1,
            'Account probe: the deletion was followed and the first hero saved, but the client did not log in and choose the server by itself: ' + json.dumps(login)[:400])
    return {'quick_login': True, 'client': lines, 'heroes': heroes, 'character_id': proof['character_id'],
            'name': proof.get('name'), 'map_id': proof.get('map_id')}


class PrimalistCharacterInteraction(ArmPortCharacterInteraction):
    """The creation script with the Melee play style and the Primalist bar (0.13.88)."""
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + primalist_creation_actions()


def heroes_probe_validate(report, *, created):
    """What the two extra sessions must show (the guest has already proved each save itself)."""
    proof = report.get('character_reopen') if isinstance(report, dict) else None
    require(isinstance(proof, dict) and report.get('passed') is True and proof.get('verified') is True,
            'Heroes probe: the session did not end with a verified save')
    heroes = proof.get('heroes')
    require(isinstance(heroes, dict), 'Heroes probe: the session has no record of the account\'s heroes')
    if created:
        require(proof.get('created_in_session') is True and proof.get('name') == SECOND_HERO
                and type(proof.get('character_id')) is int and proof['character_id'] > 1
                and heroes.get('count') == 1 and heroes.get('expected_character_id') == 1
                and heroes.get('chosen_character_id') == proof['character_id']
                and heroes.get('choice') == 'created_in_the_character_list'
                and 'baseline_character_id' not in proof and proof.get('saved_heroes_at_start') == 1,
                'Heroes probe: the second hero was not followed as a hero made in the character list: '
                + json.dumps({key: proof.get(key) for key in ('created_in_session', 'name', 'character_id',
                                                               'heroes', 'operation')})[:600])
    else:
        logins = proof.get('logins_in_session', 1)
        require(proof.get('created_in_session') is not True and proof.get('character_id') == 1
                and proof.get('baseline_character_id') == 1 and proof.get('before_character_id') == 1
                and heroes.get('count') == 2 and type(heroes.get('expected_character_id')) is int
                and heroes['expected_character_id'] > 1 and heroes.get('chosen_character_id') == 1
                and heroes.get('choice') == 'another_saved_hero'
                # One login for each time the hero entered: two with a return from the character list.
                and type(logins) is int and logins >= 1
                and proof.get('login_count') == proof.get('before_login_count', -2 - logins) + logins,
                'Heroes probe: the first hero was not followed as another saved hero: '
                + json.dumps({key: proof.get(key) for key in ('character_id', 'baseline_character_id',
                                                               'heroes', 'login_count', 'before_login_count',
                                                               'logins_in_session')})[:600])
    return {'character_id': proof['character_id'], 'name': proof.get('name'), 'heroes': heroes,
            'created_in_session': proof.get('created_in_session') is True, 'map_id': proof.get('map_id')}


def switch_probe_validate(report):
    """14.0.4: the first hero, the other saved hero from the character list, the first hero again, and its save.

    The guest has proved the final save itself (the session ended with it). Required here: two
    switches in order (1 to the second hero, back to 1), each hero that was left read as saved
    with one login more than before; the first hero's final LoginCount two above the one before
    the launch (one login before the switch, one after), with the second login counted from the
    count it was left with; the client let the other hero in and refused nobody.
    """
    proof = report.get('character_reopen') if isinstance(report, dict) else None
    require(isinstance(proof, dict) and report.get('passed') is True and proof.get('verified') is True,
            'Switch probe: the session did not end with a verified save')
    heroes = proof.get('heroes') if isinstance(proof.get('heroes'), dict) else {}
    rows = [row for row in heroes.get('switches', []) if isinstance(row, dict)]
    one = report.get('one_hero_per_launch') if isinstance(report.get('one_hero_per_launch'), dict) else {}
    client = one.get('client') if isinstance(one.get('client'), dict) else {}
    print('HERO_SWITCH_V1 ' + json.dumps({'switches': rows[:4], 'character_id': proof.get('character_id'), 'name': proof.get('name'),
          'logins_in_session': proof.get('logins_in_session'), 'before_login_count': proof.get('before_login_count'),
          'login_count': proof.get('login_count'), 'policy': heroes.get('switch_policy'), 'client': client},
          sort_keys=True)[:1800], flush=True)
    require(len(rows) == 2 and heroes.get('switch_policy') == 'another_saved_hero_entered_from_the_character_list_v1'
            and rows[0].get('from_character_id') == 1 and type(rows[0].get('to_character_id')) is int
            and rows[0]['to_character_id'] > 1 and rows[0].get('to_name') == SECOND_HERO
            and rows[1].get('from_character_id') == rows[0]['to_character_id'] and rows[1].get('to_character_id') == 1,
            'Switch probe: the guest did not follow the other hero and then the first one: ' + json.dumps(rows[:3])[:500])
    for row in rows:
        require(row.get('from_rows_verified') is True and row.get('from_logins_in_session') == 1
                and type(row.get('from_before_login_count')) is int
                and row.get('from_login_count') == row['from_before_login_count'] + 1,
                'Switch probe: a hero that was left was not read as saved with one more login: ' + json.dumps(row)[:400])
    require(proof.get('character_id') == 1 and proof.get('baseline_character_id') == 1 and proof.get('logins_in_session') == 1
            and proof.get('hero_switches') == 2 and heroes.get('choice') == 'switched_in_the_character_list'
            and proof.get('before_login_count') == rows[0]['from_login_count'] == rows[1].get('to_before_login_count')
            and proof.get('login_count') == rows[0]['from_before_login_count'] + 2,
            'Switch probe: the first hero\'s save does not count its two logins: '
            + json.dumps({key: proof.get(key) for key in ('character_id', 'baseline_character_id', 'logins_in_session',
                                                           'hero_switches', 'before_login_count', 'login_count')})[:400])
    require(client.get('hero_switch_on', 0) >= 1 and client.get('other_hero_entered', 0) >= 1
            and client.get('other_hero_refused', 0) == 0,
            'Switch probe: the character list did not let the other saved hero in: ' + json.dumps(client)[:300])
    return {'character_id': proof['character_id'], 'name': proof.get('name'), 'heroes': heroes,
            'created_in_session': False, 'map_id': proof.get('map_id')}


PRIMALIST_STEPS = (('preposition_select_melee_playstyle', 'preposition_select_ranged_playstyle'),
                   ('select_melee_playstyle', 'select_ranged_playstyle'),
                   ('clear_cursor_before_select_primalist', None),
                   ('preposition_select_primalist', 'preposition_select_blaster'),
                   ('select_primalist', 'select_blaster'))


def primalist_projection(script):
    """The shared validator knows the first hero's creator script only. The Primalist's own steps
    (already compared with its script, in order) take the place of the play style and archetype
    steps there; its bar must have been found once, by name, inside the archetype list."""
    buttons = script.get('ocr_buttons', [])
    found = [item for item in buttons if isinstance(item, dict) and item.get('label') == 'Primalist']
    left, top, right, bottom = ARCHETYPE_LIST_REGION
    require(len(found) == 1 and all(type(found[0].get(key)) in (int, float) for key in ('x', 'y'))
            and left <= found[0]['x'] <= right and top <= found[0]['y'] <= bottom,
            'Primalist probe: the Primalist bar was not found once inside the archetype list')
    script['ocr_buttons'] = [item for item in buttons if item is not found[0]]
    stands_for, steps = dict(PRIMALIST_STEPS), []
    for step in script['steps']:
        name = step.get('action')
        if name in stands_for:
            if stands_for[name] is None:
                continue
            step = dict(step, action=stands_for[name], primalist_probe_action=name)
        steps.append(step)
    script['steps'] = steps


def armport_validate_observer(observer, report, interaction=None):
    """Prove the transition checks and their replays, then run the shared checks
    on the shared step sequence (one pass through each replayed segment)."""
    interaction = interaction or ArmPortCharacterInteraction
    script = observer.get('interaction_script', {})
    checks = script.get('armport_transition_checks', [])
    primary = [c for c in checks if c.get('check') == 'verify_primary_power_selected']
    costume = [c for c in checks if c.get('check') == 'verify_costume_page']
    require(len(primary) + len(costume) == len(checks)
            and 1 <= len(primary) <= PRIMARY_RETRIES + 1
            and [c.get('retry') for c in primary] == list(range(len(primary)))
            and all(c.get('primary_selection_pending') is True for c in primary[:-1])
            and primary[-1].get('primary_selection_pending') is False
            and 1 <= len(costume) <= COSTUME_ATTEMPTS
            and [c.get('attempt') for c in costume] == list(range(1, len(costume) + 1))
            and all(c.get('costume_page_shown') is False for c in costume[:-1])
            and costume[-1].get('costume_page_shown') is True
            and all((c.get('reclick') is True) == (c['attempt'] in COSTUME_RECLICK_AT) for c in costume[:-1])
            and 'reclick' not in costume[-1]
            and all(isinstance(c.get('evidence'), str) and c['evidence'] for c in checks),
            'Missing creator transition evidence (primary power selection, costume page)')
    names = [action[2] for action in interaction.ACTIONS]
    retry_start, account_check = names.index('preposition_account'), names.index('verify_rendered_account')
    accounts = len(script.get('account_entry_checks', []))
    replay_start = names.index('preposition_select_primary_set')
    primary_check, costume_check = names.index('verify_primary_power_selected'), names.index('verify_costume_page')
    head = (names[:retry_start] + names[retry_start:account_check] * accounts
            + names[account_check:replay_start] + names[replay_start:primary_check + 1] * len(primary)
            + names[primary_check + 1:costume_check])
    # Each costume check, followed by the replayed Next click (move, click) where one was sent.
    tail, tail_kept = [], []
    for check in costume:
        again = names[costume_check - 2:costume_check] if check.get('reclick') else []
        tail += [names[costume_check]] + again
        tail_kept += [False] * (1 + len(again))
    tail += names[costume_check + 1:]
    tail_kept += [True] * len(names[costume_check + 1:])
    expected = head + tail
    steps = script.get('steps', [])
    require([step.get('action') for step in steps] == expected,
            'Graphical creator script did not finish (ARM64 transition-checked sequence)')
    # Keep the account replays (the shared validator checks them), the final
    # primary pass, and drop the ARM64-only check steps.
    before = len(names[:retry_start]) + len(names[retry_start:account_check]) * accounts + len(names[account_check:replay_start])
    segment = primary_check + 1 - replay_start
    final_pass = before + segment * (len(primary) - 1)
    keep = steps[:before] + steps[final_pass:len(head)] + [step for step, kept in zip(steps[len(head):], tail_kept)
                                                           if kept]
    projected = copy.deepcopy(observer)
    projected['interaction_script']['steps'] = [copy.deepcopy(step) for step in keep
        if step.get('action') not in ('verify_primary_power_selected', 'verify_costume_page')]
    if interaction is PrimalistCharacterInteraction:
        primalist_projection(projected['interaction_script'])
    character.validate_observer(projected, report)


def legacy_report(report, runtime_manifest, client_manifest):
    """Validate the ARM64 additions before using the existing persistence checks."""
    server_pipeline.guest_admission(report, runtime_manifest)
    expected = runtime_manifest['armport_client']
    observed = report.get('armport_client', {})
    require(observed.get('machine') == 'ARM64' and observed.get('x86_bins_reused') is False
            and all(observed.get(key) == expected[key] for key in
                    ('archive_sha256', 'executable_sha256', 'client_run_id', 'data_run_id')),
            'Selected ARM64 client identity differs')
    require(report.get('asset_sha256') == {name: pin['sha256']
            for name, pin in client_manifest['files'].items()}, 'Complete ARM64 guest input hashes differ')
    stages = report.get('stages', [])
    found = [(i, item) for i, item in enumerate(stages) if item.get('stage') == 'armport_client_data']
    require(len(found) == 1 and found[0][0] == len(stages) - 4
            and found[0][1].get('status') == 'passed'
            and found[0][1].get('machine') == 'ARM64'
            and found[0][1].get('x86_bins_reused') is False
            and found[0][1].get('executable_sha256') == expected['executable_sha256'],
            'ARM64 preparation was missing, failed, misordered or for another executable')
    result = copy.deepcopy(report)
    result['stages'].pop(found[0][0])
    # The current installer reports legacy-link repair counters; the retained
    # host validator predates them. Only a proven no-repair receipt is eligible
    # for projection. All original pins, counts and preservation checks remain
    # in character.validate_report; unexpected fields still fail there.
    avatar = result.get('character_avatar_supplement', {})
    counters = ('legacy_repaired_files', 'legacy_backing_files_removed')
    if any(name in avatar for name in counters):
        require(all(type(avatar.get(name)) is int and avatar[name] == 0
                    for name in counters), 'Avatar legacy repair requires separate qualification')
        for name in counters:
            del avatar[name]
    world = result.get('atlas_world_supplement', {})
    metrics = ('reuse_validation', 'archive_read_bytes', 'decoded_files',
               'decoded_payload_bytes', 'preparation_elapsed_seconds')
    if any(name in world for name in metrics):
        contract = runtime_manifest.get('armport_world_contract') or character.host.assets_tool.world_tools().bundle_contract()
        fresh = world.get('reuse_validation') == 'pinned_content_verification'
        reused = world.get('reuse_validation') == 'unchanged_filesystem_receipt'
        require(fresh or reused, 'Unknown world verification method')
        expected_metrics = dict(archive_read_bytes=contract['archive_pin']['bytes'] if fresh else 0,
            decoded_files=contract['file_count'] if fresh else 0,
            decoded_payload_bytes=contract['payload_bytes'] if fresh else 0)
        require(all(type(world.get(k)) is int and world[k] == v for k, v in expected_metrics.items())
                and world.get('installed_files') == expected_metrics['decoded_files']
                and world.get('reused_files') == (0 if fresh else contract['file_count']),
                'World preparation metrics differ from complete fresh/reused staging')
        elapsed = world.get('preparation_elapsed_seconds')
        require(type(elapsed) in (int, float) and math.isfinite(elapsed) and elapsed >= 0,
                'Invalid world preparation timing')
        for name in metrics:
            del world[name]
    result['asset_sha256'] = {name: report['asset_sha256'][name]
                             for name in character.host.assets_tool.PROBE_FILES}
    return result



def validation_manifest(report, runtime_manifest):
    """Compute the current worktree identity from host-verified native inputs."""
    native = runtime_manifest['armport_server_native_closure']
    work = report['client_worktree']
    require(work['package_sha256'] == runtime_manifest['files']['client-runtime.zip']['sha256'],
            'Server data worktree package differs')
    for field, name in (('cache_archive_sha256', 'client-caches.zip'),
                        ('prerequisites_archive_sha256', 'client-prerequisites.zip')):
        require(work[field] == runtime_manifest['files'][name]['sha256'], 'Server data archive differs')
    data = {k: work[k] for k in ('format', 'source_data', 'import', 'cache_archive_sha256',
        'prerequisites_archive_sha256', 'prerequisites_manifest_sha256', 'normalized_mtime_epoch')}
    digest = hashlib.sha256(json.dumps({'data': data, 'native': native},
        sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    key = 'client-work-' + digest[:24]
    require(work.get('content_identity_sha256') == digest and work.get('worktree_key') == key,
            'Server data content identity differs')
    return dict(runtime_manifest, armport_expected_worktree_key=key)


def guest_failure_summary(evidence):
    """Bounded diagnostic only; never changes ownership/cleanup validation."""
    result = {}
    try:
        path = evidence / 'latest-report.json'
        if path.is_file() and path.stat().st_size <= 16 * 1024 * 1024:
            report = json.loads(path.read_text())
            result['failures'] = [str(item)[:400] for item in report.get('failures', [])[:6]]
            result['failed_stages'] = [item.get('stage') for item in report.get('stages', [])
                                       if item.get('status') == 'failed'][:8]
            if result['failures']:
                # 0.13.94: what the client's window was called when the guest last looked. Only
                # beside a failure: a qualified session's summary stays the three empty lists
                # (server_pipeline.qualification compares it whole).
                result['window_titles'] = [str(row.get('title'))[:160] for row in report.get('observed_windows', [])
                                           if isinstance(row, dict)][:8]
        path = evidence / 'report.zip'
        if path.is_file():
            with zipfile.ZipFile(path) as archive:
                info = archive.getinfo('client-evidence/client-console.log')
                if info.file_size <= 8 * 1024 * 1024:
                    lines = archive.read(info).decode('utf-8', errors='replace').splitlines()
                    result['client_faults'] = [line[:500] for line in lines
                        if 'Unhandled' in line or 'unhandled exception' in line.lower()
                        or 'page fault' in line.lower()][:3]
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        result['evidence_read_error'] = str(error)[:300]
    return result


FAILURE_AUDIO_LINE = re.compile(r'(?i)alsa|dsound|winealsa|mmdevapi|audio')
FAILURE_LOGOUT_LINE = re.compile(r'(?i)logout|quit|disconnect|saving|saved')


def dbserver_sql_failure(lines):
    """The DbServer's first real SQL error (not a NOTICE) with the lines around it, bounded."""
    first = next((i for i, l in enumerate(lines) if 'SQLERROR' in l and ' NOTICE' not in l), None)
    if first is None:
        return {}
    return {'dbserver_first_sql_error': [l[:2400] for l in lines[max(0, first - 3):first + 5]]}


FAILURE_FRAME_MARK = 'ARMPORT_FAILURE_FRAME_V1 '


def creator_costume_line(observer):
    """One log line on the creator's costume page checks: how many, and the words of the last."""
    script = observer.get('interaction_script') if isinstance(observer, dict) else None
    checks = script.get('armport_transition_checks') if isinstance(script, dict) else None
    costume = [c for c in checks or [] if isinstance(c, dict) and c.get('check') == 'verify_costume_page']
    if not costume:
        return None
    last = costume[-1]
    return 'ARMPORT_CREATOR_COSTUME_V1 ' + json.dumps({
        'attempts': len(costume), 'shown': last.get('costume_page_shown'),
        'words': [str(word)[:20] for word in (last.get('words') or [])[:90]]}, separators=(',', ':'))


def failure_frame_lines(evidence, limit=160000, name=None):
    """The newest retained frame of a failed session as text lines for the job log.

    Evidence archives cannot always be fetched; a 32-colour PNG of the last frame the host kept
    (base64, in parts; half size when the full one is too large) shows which screen the client
    was on. Empty when there is none.
    """
    import base64, io
    try:
        frames = sorted((p for p in evidence.glob('*.png') if p.is_file() and not p.is_symlink()),
                        key=lambda p: (p.stat().st_mtime_ns, p.name))
        # The frame of the last screen check when there is one: the final frame is taken after the stop.
        frames = [p for p in frames if '-ocr-' in p.name] or frames
        if name is not None:        # one named frame (14.0.2: what the screen size dialog check read)
            frames = [p for p in frames if p.name == name]
        if not frames:
            return []
        from PIL import Image
        text = None
        with Image.open(frames[-1]) as image:
            image = image.convert('RGB')
            for divisor in (1, 2):  # full size when it fits, else half size
                small = image if divisor == 1 else image.resize(
                    (max(1, image.width // divisor), max(1, image.height // divisor)), Image.Resampling.LANCZOS)
                raw = io.BytesIO()
                small.quantize(32).save(raw, format='PNG', optimize=True)
                text = base64.b64encode(raw.getvalue()).decode('ascii')
                if len(text) <= limit:
                    break
        if text is None or len(text) > limit:
            return []
        parts = [text[i:i + 3000] for i in range(0, len(text), 3000)]
        return ['%sname=%s part=%d/%d %s' % (FAILURE_FRAME_MARK, frames[-1].name[:80], index, len(parts), part)
                for index, part in enumerate(parts, 1)]
    except (OSError, ValueError, ImportError) as error:
        return [FAILURE_FRAME_MARK + 'error=' + str(error)[:160].replace('\n', ' ')]


PRIMALIST_FRAME_MARK = 'ARMPORT_PRIMALIST_FRAME_V1 '
PRIMALIST_FRAME_REGION = (0, 50, 420, 410)


def primalist_frame_lines(evidence, observer, limit=120000):
    """The creator's archetype list in the frame in which the Primalist bar was found, as log lines.

    The owner twice saw the bar without its icon (Thor 0.13.85 and 0.13.87) and the evidence
    archive cannot always be fetched: the list, cut from the retained frame at full size
    (64-colour PNG, base64, in parts), shows what the client drew. Empty when no bar was found.
    """
    import base64, io
    script = observer.get('interaction_script') if isinstance(observer, dict) else None
    buttons = script.get('ocr_buttons') if isinstance(script, dict) else None
    stems = [item.get('evidence') for item in buttons or [] if isinstance(item, dict) and item.get('label') == 'Primalist']
    if not stems or not isinstance(stems[-1], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', stems[-1]):
        return []
    try:
        path = evidence / (stems[-1] + '.png')
        if path.is_symlink() or not path.is_file():
            return []
        from PIL import Image
        with Image.open(path) as image:
            left, top, right, bottom = PRIMALIST_FRAME_REGION
            cut = image.convert('RGB').crop((left, top, min(right, image.width), min(bottom, image.height)))
            for colours in (64, 32):
                raw = io.BytesIO()
                cut.quantize(colours).save(raw, format='PNG', optimize=True)
                text = base64.b64encode(raw.getvalue()).decode('ascii')
                if len(text) <= limit:
                    break
        if len(text) > limit:
            return []
        parts = [text[i:i + 3000] for i in range(0, len(text), 3000)]
        return ['%sname=%s part=%d/%d %s' % (PRIMALIST_FRAME_MARK, stems[-1], index, len(parts), part)
                for index, part in enumerate(parts, 1)]
    except (OSError, ValueError, ImportError) as error:
        return [PRIMALIST_FRAME_MARK + 'error=' + str(error)[:160].replace('\n', ' ')]


def failure_detail(evidence, work, observer):
    """Failed sessions only: what the client, Atlas and the host input did last.

    A separate notice (never part of host-report.json, whose guest_failures
    schema is qualified): the client's last frame-rate windows and output, its
    audio lines, the logout request against the time of this summary, and the
    Atlas MapServer's last logout/save lines. Every field is bounded.
    """
    def tail(lines, count, width=240):
        return [line[:width] for line in lines if line.strip()][-count:]
    result = {'summary_utc_ms': int(time.time() * 1000)}
    try:
        path = work / 'state/character-logout.json'
        if path.is_file() and not path.is_symlink() and path.stat().st_size <= 2048:
            result['logout_request'] = json.loads(path.read_text())
        if isinstance(observer, dict):
            script = observer.get('interaction_script') if isinstance(observer.get('interaction_script'), dict) else {}
            steps = script.get('steps', observer.get('steps'))
            result['observer_last_steps'] = [str(step)[:300] for step in steps[-4:]] if isinstance(steps, list) else None
            checks = script.get('armport_transition_checks')
            if isinstance(checks, list) and any(isinstance(c, dict) and 'words' in c for c in checks):
                seen = [c for c in checks if isinstance(c, dict) and isinstance(c.get('words'), list)]
                result['creator_screen_words'] = {'checks': len(checks), 'first': seen[0]['words'][:90],
                                                  'last': seen[-1]['words'][:90]}
            arrivals = script.get('stock_travel_arrivals')
            if isinstance(arrivals, list):
                result['stock_travel_arrivals'] = [str(item)[:300] for item in arrivals[:4]]
            resends = script.get('stock_travel_resends')
            if isinstance(resends, list) and resends:
                result['stock_travel_resends'] = [str(item)[:160] for item in resends[:4]]
        path = evidence / 'report.zip'
        if path.is_file():
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
                def text(member):
                    if member in names and archive.getinfo(member).file_size <= 16 * 1024 * 1024:
                        return archive.read(member).decode('utf-8', errors='replace').splitlines()
                    return None
                stdio = text('client-evidence/armport_stdio.txt')
                if stdio is not None:
                    result['client_fps_tail'] = tail([l for l in stdio if l.startswith('ARMPORT_FRAME_RATE_V1')], 3)
                    # 14.0.22 (runs 52705008836 and 52712463827: the client stopped for seven minutes at its first
                    # frame in the world and the zone server dropped it): the frame-rate windows that were not
                    # ordinary ones (longer than 8 s, or under 3 FPS), each with its place among all of them, and
                    # the client's own words just before it found its connection gone.
                    # Each with the processor time the client used in it (its worker line, patch 0116): a client
                    # that computes for minutes and one that waits for minutes are different faults.
                    places = [i for i, l in enumerate(stdio) if l.startswith('ARMPORT_FRAME_RATE_V1')]
                    windows = [FAILURE_FRAME_WINDOW.search(stdio[i]) for i in places]
                    slow, inside = [], []
                    for index, (place, m) in enumerate(zip(places, windows)):
                        if m and (float(m.group(2)) > 8 or float(m.group(1)) < 3):
                            used = next((w for w in (FAILURE_WORKER_TIME.search(l) for l in stdio[place + 1:place + 4]) if w), None)
                            slow.append([index, float(m.group(1)), float(m.group(2))]
                                        + ([int(used.group(3)), int(used.group(4)), int(used.group(1)), int(used.group(2))]
                                           if used else [None, None, None, None]))
                            if float(m.group(2)) > 30 and len(inside) < 2:
                                # What the client wrote in a window of more than half a minute, other than its
                                # periodic lines: its last words before the frame that did not end, and its first after.
                                words = [l for i, l in enumerate(stdio[(places[index - 1] if index else -1) + 1:place])
                                         if not l.startswith(('ARMPORT_WORKER_V1', 'ArmPort dialog:', 'ARMPORT_STUCK_'))]
                                inside.append({'window': index, 'lines': len(words), 'first': [l[:150] for l in words[:6]],
                                               'last': [l[:150] for l in words[6:][-6:]]})
                    # Each row: place, FPS, seconds, processor time (user, kernel: ms) and the worker threads'
                    # sleeps and spin hits (patch 0116): a main thread that waits on a worker spins with it.
                    result['client_slow_windows'] = {'windows': len(windows), 'slow': len(slow), 'first': slow[:8]}
                    if inside:
                        result['client_stdio_in_slow_windows'] = inside
                    # 14.0.22 (client patch 0154): where the main thread was while no frame ended, by the
                    # game's own timer marks (ARMPORT_STUCK_V1, every ten seconds), and when frames came back.
                    stuck = [l for l in stdio if l.startswith('ARMPORT_STUCK_V1 ') and not l.startswith('ARMPORT_STUCK_V1 on=')]
                    result['client_stuck'] = {'asked': any(l.startswith('ARMPORT_STUCK_V1 on=1') for l in stdio),
                                              'lines': len(stuck), 'first': [l[:760] for l in stuck[:6]],
                                              'last': [l[:760] for l in stuck[6:][-3:]]}
                    # Run 52835468230: the main thread waited 222 s for the thread that draws. Where that
                    # thread was in the longest such time (its command, its marks, its places, its registers).
                    result['client_stuck'].update(stuck_drawing(stdio))
                    lost = next((i for i, l in enumerate(stdio) if 'Lost connection to server' in l), None)
                    if lost is not None:
                        # Without its periodic lines (run 52787763885: the ten lines were the same dialog's).
                        before = [l for l in stdio[max(0, lost - 400):lost]
                                  if not l.startswith(('ARMPORT_FRAME_RATE_V1', 'ARMPORT_WORKER_V1', 'ARMPORT_STUCK_',
                                                       'ArmPort dialog:'))]
                        result['client_stdio_before_lost'] = tail(before, 10, 150)
                    unique = [l for i, l in enumerate(stdio) if not l.startswith('ARMPORT_FRAME_RATE_V1')
                              and (i == 0 or l != stdio[i - 1])]
                    result['client_stdio_tail'] = tail(unique, 6, 160)
                    dialogs = [l for l in stdio if l.startswith('ArmPort dialog:')]
                    result['client_dialogs'] = {'count': len(dialogs), 'last': [l[:120] for l in dialogs[-3:]]}
                    # 0.13.96 (runs 46487856366 and 46560073691 ended at the logout with six lines to go on):
                    # the client's last 60 lines other than its periodic ones, and each dialog text with its count.
                    periodic = ('ARMPORT_FRAME_RATE_V1', 'ARMPORT_WORKER_V1', 'ArmPort dialog:')
                    history = [l for i, l in enumerate(stdio) if not l.startswith(periodic) and (i == 0 or l != stdio[i - 1])]
                    result['client_stdio_history'] = tail(history, 60, 170)
                    texts = {}
                    for line in dialogs:
                        texts[line[16:96]] = texts.get(line[16:96], 0) + 1
                    result['client_dialog_texts'] = dict(sorted(texts.items(), key=lambda item: -item[1])[:8])
                    result['client_logout_keys'] = client_logout_keys('\n'.join(stdio))
                console = text('client-evidence/client-console.log')
                if console is not None:
                    audio = [line for line in console if FAILURE_AUDIO_LINE.search(line)]
                    result['client_console_audio'] = {'count': len(audio), 'first': [l[:240] for l in audio[:4]],
                                                      'last': tail(audio, 2)}
                    result['client_console_tail'] = tail(console, 6)
                atlas = text('client-evidence/character-atlas-console.txt')
                if atlas is not None:
                    result['atlas_logout_lines'] = tail([l for l in atlas if FAILURE_LOGOUT_LINE.search(l)], 6)
                    result['atlas_console_tail'] = tail(atlas, 4)
                    result['atlas_console_history'] = tail([l for l in atlas if '[DEBUG]' not in l
                                                            and 'ARMPORT_SERVER_METRICS_V1' not in l], 40, 170)
                dbserver = text('client-evidence/local-dbserver-console.txt')
                if dbserver is not None:
                    # Skip the connect retries and Wine object dumps; keep its own last words.
                    result['dbserver_console_tail'] = tail([l for l in dbserver if "Can't connect to dbserver" not in l
                                                            and not l.startswith('0x')], 8)
                    result.update(dbserver_sql_failure(dbserver))
                zones = sorted(name for name in names if re.fullmatch(
                    r'client-evidence/character-zoning-generation-\d+-map-\d+-console-tail\.txt', name))
                result['zone_console_tails'] = {name.split('/')[-1][:80]: tail(text(name) or [], 3) for name in zones[-4:]}
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        result['evidence_read_error'] = str(error)[:300]
    return result


FAILURE_WORKER_TIME = re.compile(r'^ARMPORT_WORKER_V1 seconds=[0-9.]{1,12} worker_sleeps=(-?[0-9]{1,12}) worker_spin_hits=(-?[0-9]{1,12})'
                                 r' cpu_user_ms=([0-9]{1,12}) cpu_kernel_ms=([0-9]{1,12})')
FAILURE_FRAME_WINDOW = re.compile(r'^ARMPORT_FRAME_RATE_V1 fps=([0-9]{1,4}(?:\.[0-9]{1,3})?) frames=[0-9]{1,6} seconds=([0-9]{1,6}(?:\.[0-9]{1,3})?)')
ZONE_NOISE = re.compile(r"Can't connect to dbserver|^0x[0-9a-f]+:|\[DEBUG\]|ARMPORT_SERVER_METRICS_V1|^\s*$")
ZONE_SIGNAL = re.compile(r'xfer|map ?ready|cookie|delink|MapFailed|MapNotRunning|Sending char|starting|'
                         r'connect|assert|error|\b101\b|Step [0-9]', re.I)
ZONE_LOG_NOISE = re.compile(r'SQLERROR|COMMAND:|StackWalk|Heap is NOT|Pigg Error|No windows SYSTEM')


def zone_diagnostics(evidence, limit=3800, parts=3):
    """Failed stock-travel sessions: what the DbServer, the zone servers and their logs said.

    Separate notices (each GitHub annotation keeps about 4 KB): the DbServer
    console's own last lines, every zone server console's last and signal lines,
    Atlas's transfer lines, and the exported server logs' transfer lines.
    """
    def clip(lines, count, width=170):
        return [line.strip()[:width] for line in lines][-count:]
    sections = []
    try:
        with zipfile.ZipFile(evidence / 'report.zip') as archive:
            names = set(archive.namelist())
            def text(member):
                if member in names and archive.getinfo(member).file_size <= 32 * 1024 * 1024:
                    return archive.read(member).decode('utf-8', errors='replace').splitlines()
                return []
            quiet = lambda lines: [line for line in lines if not ZONE_NOISE.search(line)]
            sections.append(('dbserver_console', clip(quiet(text('client-evidence/local-dbserver-console.txt')), 12)))
            atlas = quiet(text('client-evidence/character-atlas-console.txt'))
            sections.append(('atlas_signal', clip([l for l in atlas if ZONE_SIGNAL.search(l)], 8)))
            for name in sorted(n for n in names if re.fullmatch(
                    r'client-evidence/character-zoning-map-\d+-console\.txt', n))[:3]:
                lines = quiet(text(name))
                label = name.split('/')[-1][:-len('-console.txt')]
                sections.append((label + '_last', clip(lines, 6)))
                sections.append((label + '_signal', clip([l for l in lines if ZONE_SIGNAL.search(l)], 8)))
            logs = 'client-evidence/character-server-logs.zip'
            if logs in names and archive.getinfo(logs).file_size <= 32 * 1024 * 1024:
                import io
                with zipfile.ZipFile(io.BytesIO(archive.read(logs))) as inner:
                    rows = []
                    for member in sorted(inner.namelist()):
                        if member.endswith('.log') and inner.getinfo(member).file_size <= 32 * 1024 * 1024:
                            for line in inner.read(member).decode('utf-8', errors='replace').splitlines():
                                if ZONE_SIGNAL.search(line) and not ZONE_LOG_NOISE.search(line):
                                    rows.append(member.split('/')[-1].split('_')[0] + ': ' + line)
                    sections.append(('server_logs_signal', clip(rows, 16)))
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        sections.append(('read_error', [str(error)[:300]]))
    result, current = [], {}
    for key, lines in sections:
        if len(json.dumps(dict(current, **{key: lines}))) > limit and current:
            result.append(current)
            current = {}
        while lines and len(json.dumps({key: lines})) > limit:
            lines = lines[1:]
        current[key] = lines
    if current:
        result.append(current)
    return result[:parts]


def stage_timeline(report, limit=24):
    """[stage, start offset s, duration s] from the guest's own UTC stage stamps; bounded."""
    rows, first = [], None
    for item in report.get('stages', []) if isinstance(report.get('stages'), list) else []:
        try:
            started = datetime.datetime.fromisoformat(item['started_utc'])
            finished = (datetime.datetime.fromisoformat(item['finished_utc'])
                        if item.get('finished_utc') else None)
        except (KeyError, TypeError, ValueError):
            continue
        first = started if first is None else first
        rows.append([str(item.get('stage'))[:48], round((started - first).total_seconds(), 1),
                     round((finished - started).total_seconds(), 1) if finished else None])
    return rows[:limit]


def client_folder_cache(text, limit=8):
    """The client's ARMPORT_FOLDER_CACHE_V1 phase lines (scan, hash, piggs), bounded."""
    return [line.split('ARMPORT_FOLDER_CACHE_V1 ', 1)[1][:160] for line in text.splitlines()
            if 'ARMPORT_FOLDER_CACHE_V1 ' in line][:limit]


SOUND_SCRIPT_MARKER = 'ARMPORT_SOUND_SCRIPT_ERRORS_V1'


def client_sound_scripts(text, limit=2):
    """Patch 0124: sound script errors the client logged instead of a modal dialog (bounded)."""
    lines = [line[:160] for line in text.splitlines() if line.startswith(SOUND_SCRIPT_MARKER)]
    return {'reports': len(lines), 'first': lines[:limit], 'modal_dialog_text': 'Sound Script Errors' in text}


LOGOUT_KEY_MARKER = 'ARMPORT_LOGOUT_KEY_V1'
IMMEDIATE_QUIT_MARKERS = ('ARMPORT_QUIT_V1 ', 'ARMPORT_WINDOWS_V1 ')


def client_logout_keys(text, limit=2):
    """Patch 0127: keys pressed before the client's own quit request that it no
    longer lets cancel the logout, and the stock cancellations, bounded."""
    lines = text.splitlines()
    kept = [line[:120] for line in lines if line.startswith(LOGOUT_KEY_MARKER)]
    aborted = [line[:40] for line in lines if line.startswith('aborted by key: ')]
    result = {'kept': len(kept), 'aborted': len(aborted), 'kept_last': kept[-limit:], 'aborted_last': aborted[-limit:]}
    # Patch 0138: a quit taken at once because the map server link was silent, and the window
    # loop stopped behind it. Present only when the client printed either line.
    immediate = [line[:120] for line in lines if line.startswith(IMMEDIATE_QUIT_MARKERS)]
    if immediate:
        result['immediate_quit'] = immediate[-2 * limit:]
    return result


ZONE_LINE = re.compile(r'ArmPort zone: (\d+) (\S+) (.*?) ?tid=\d+$')
ZONE_LOAD_STAGES = ('groups.files.done', 'groups.refs.done', 'map.finish.done', 'collision.done', 'groups.done',
                    'allents.wait.done', 'textures.done', 'ready.sent')
GROUP_LOAD_MARKER = 'ARMPORT_GROUP_LOAD_V1 '


STUCK_LINE = re.compile(r'^ARMPORT_STUCK_V1 seconds=([0-9]{1,6}) depth=([0-9]{1,6}) skipped=([0-9]{1,2}) phases=(\S{1,760})\s*$')
STUCK_ENDED = re.compile(r'^ARMPORT_STUCK_V1 ended seconds=([0-9]{1,6})\s*$')
# The thread that draws, at the same times (the sixth build of 14.0.22): its command and what its
# commands took, where it is, and its registers.
STUCK_RENDER = re.compile(r'^ARMPORT_STUCK_RT_V1 seconds=([0-9]{1,6}) (command=[0-9]{1,6} for_ms=[0-9]{1,12} done=[0-9]{1,12} cpu_ms=[0-9]{1,12} '
                          r'main_ms=[0-9]{1,12} render_ms=[0-9]{1,12} busy=[0-9:,]{1,120} depth=[0-9]{1,6} skipped=[0-9]{1,2} phases=\S{1,760})\s*$')
STUCK_PLACES = re.compile(r'^ARMPORT_STUCK_PC_V1 seconds=([0-9]{1,6}) thread=(render|main|other) places=([0-9]{1,2}) stack=([A-Za-z0-9_.+,-]{1,900})\s*$')
STUCK_REGISTERS = re.compile(r'^ARMPORT_STUCK_REG_V1 seconds=([0-9]{1,6}) (thread=(?:render|other) sp=[0-9a-f]{1,16} x=[0-9a-f,]{1,560})\s*$')
# What on a thread's stack points into the client's own code (the client keeps no frame records).
STUCK_SCAN = re.compile(r'^ARMPORT_STUCK_SCAN_V1 seconds=([0-9]{1,6}) thread=(render|main|other) words=([0-9]{1,4}) stack=([a-z0-9+,-]{1,400})\s*$')
# Every thread Windows knows of the client, by processor time (run 52873362039: neither the main
# thread nor the drawing thread used the processor the client used).
STUCK_THREADS = re.compile(r'^ARMPORT_STUCK_THREADS_V1 seconds=([0-9]{1,6}) (threads=[0-9]{1,3} all_ms=[0-9]{1,12} main=[0-9]{1,10} render=[0-9]{1,10} '
                           r'busy=[0-9:,]{1,120})\s*$')


def stuck_drawing(lines, shown=(4, 2)):
    """The drawing thread's lines of the longest time without a frame: {} when the client wrote none.

    `render`: what it was at and what its commands took, `render_stack` and `main_stack`: where the
    two threads were (module and offset, innermost first), `render_scan` and `main_scan`: what on
    their stacks pointed into the client's code, `registers`: the drawing thread's, the first three
    times, `threads`: the client's threads by processor time, `other_stack` and `other_scan`: a third
    thread that used a processor. Of each the first four and the last two, as the client wrote them."""
    episodes, current = [], None
    for line in lines:
        if not line.startswith('ARMPORT_STUCK_') or line.startswith('ARMPORT_STUCK_V1 on='):
            continue
        if STUCK_ENDED.match(line):
            current = None
            continue
        match = STUCK_LINE.match(line)
        if match and current is None:
            current = {'seconds': 0, 'render': [], 'render_stack': [], 'main_stack': [], 'registers': [], 'render_scan': [], 'main_scan': [],
                       'threads': [], 'other_stack': [], 'other_scan': []}
            episodes.append(current)
        if current is None:
            continue
        if match:
            current['seconds'] = max(current['seconds'], int(match.group(1)))
        elif STUCK_RENDER.match(line):
            current['render'].append(line[len('ARMPORT_STUCK_RT_V1 '):].strip())
        elif STUCK_PLACES.match(line):
            match = STUCK_PLACES.match(line)
            current[match.group(2) + '_stack'].append('seconds=%s %s' % (match.group(1), match.group(4)))
        elif STUCK_REGISTERS.match(line):
            current['registers'].append(line[len('ARMPORT_STUCK_REG_V1 '):].strip())
        elif STUCK_SCAN.match(line):
            match = STUCK_SCAN.match(line)
            current[match.group(2) + '_scan'].append('seconds=%s %s' % (match.group(1), match.group(4)))
        elif STUCK_THREADS.match(line):
            current['threads'].append(line[len('ARMPORT_STUCK_THREADS_V1 '):].strip())
    told = [row for row in episodes if row['render'] or row['render_stack'] or row['main_stack'] or row['registers']]
    if not told:
        return {}
    longest = max(told, key=lambda row: row['seconds'])
    first, last = shown

    def cut(rows, width):
        return [row[:width] for row in rows[:first]] + [row[:width] for row in rows[first:][-last:]]
    return {'drawing_in_longest': {'seconds': longest['seconds'], 'render': cut(longest['render'], 1000),
                                   'render_stack': cut(longest['render_stack'], 800), 'main_stack': cut(longest['main_stack'], 800),
                                   'render_scan': cut(longest['render_scan'], 420), 'main_scan': cut(longest['main_scan'], 420),
                                   'threads': cut(longest['threads'], 260), 'other_stack': cut(longest['other_stack'], 800),
                                   'other_scan': cut(longest['other_scan'], 420),
                                   'registers': [row[:700] for row in longest['registers'][:6]]}}


def client_stuck(text, episode_limit=4):
    """14.0.22 (client patch 0154, ARMPORT_STUCK_LOG=1): the frames that did not end for ten seconds.

    The client's watchdog writes the timer marks its main thread is inside, outermost first, every
    ten seconds without a counted frame, and one "ended" line when frames are counted again. Here:
    whether the client said it watches, how many such episodes there were, the longest in seconds,
    and for the first few the marks at the first and at the last line of the episode."""
    asked, episodes, current = False, [], None
    for line in text.splitlines():
        if line.startswith('ARMPORT_STUCK_V1 on=1'):
            asked = True
            continue
        match = STUCK_LINE.match(line)
        if match:
            if current is None:
                current = {'seconds': 0, 'lines': 0, 'depth': int(match.group(2)), 'phases': match.group(4)[:420], 'ended': False}
                episodes.append(current)
            current['seconds'] = max(current['seconds'], int(match.group(1)))
            current['lines'] += 1
            if match.group(4)[:420] != current['phases']:
                current['phases_last'] = match.group(4)[:420]
            continue
        match = STUCK_ENDED.match(line)
        if match and current is not None:
            current['seconds'] = max(current['seconds'], int(match.group(1)))
            current['ended'] = True
            current = None
            continue
        if current is None:
            continue
        # The thread that draws, at the episode's first line and at its latest.
        match = STUCK_RENDER.match(line)
        if match:
            current['render_last' if 'render' in current else 'render'] = 'seconds=%s %s' % (match.group(1), match.group(2)[:600])
            continue
        match = STUCK_PLACES.match(line) or STUCK_SCAN.match(line)
        if match:
            key = match.group(2) + ('_scan' if line.startswith('ARMPORT_STUCK_SCAN_V1') else '_stack')
            current[key + '_last' if key in current else key] = 'seconds=%s %s' % (match.group(1), match.group(4)[:600])
            continue
        match = STUCK_THREADS.match(line)
        if match:
            current['threads_last' if 'threads' in current else 'threads'] = 'seconds=%s %s' % (match.group(1), match.group(2))
    return {'format': 1, 'asked': asked, 'episodes': len(episodes),
            'longest_seconds': max((row['seconds'] for row in episodes), default=0), 'first': episodes[:episode_limit]}


def client_frame_caps(text, cap_limit=24, run_limit=32):
    """14.0.18: what the client itself printed about its frame cap, in order.

    `cap_lines`: each ARMPORT_FPS_CAP_V1 line as [line number, text, glued], glued when it follows
    unfinished output on the same line. `maxfps_runs`: the cap its frame-rate lines name (one
    every five seconds of frames), as [maxfps, lines, first line number, last line number] for
    each run of equal values. CI run 51012103939 left it open whether the client went back to
    its own cap after a zone's wait; these two lists answer that from the client's own words.
    """
    caps, runs, lines = [], [], 0
    for number, line in enumerate(text.splitlines(), 1):
        position = line.find('ARMPORT_FPS_CAP_V1 ')
        if position >= 0:
            lines += 1
            if len(caps) < cap_limit:
                caps.append([number, line[position + 19:position + 99], position > 0])
            continue
        position = line.find('ARMPORT_FRAME_RATE_V1 ')
        match = re.search(r'\bmaxfps=(\d{1,3})\b', line[position:]) if position >= 0 else None
        if match:
            value = int(match.group(1))
            if runs and runs[-1][0] == value:
                runs[-1][1] += 1
                runs[-1][3] = number
            elif len(runs) < run_limit:
                runs.append([value, 1, number, number])
    if not caps and not runs:
        return None
    return {'format': 1, 'cap_line_count': lines, 'cap_lines': caps, 'maxfps_runs': runs}


def client_zone_loads(text, limit=3):
    """0.13.80 (client patch 0131): the client's last zone loads, each counted from "map.start".

    `ms`: milliseconds to each boundary of the load; `group_load`: the client's own totals for
    the group files (Thor 0.13.79: 5.5-6.8 s of every load, with nothing recorded inside it);
    `map_files`: the map file's and its layers' load records (stage, file, ms);
    `transfer_ms_before`: a trip's "xfer." boundaries (client patch 0135), each as milliseconds
    before this load's "map.start". Evidence only.
    """
    loads, current, transfer = [], None, {}
    for line in text.splitlines():
        if line.startswith(GROUP_LOAD_MARKER):
            if current is not None:
                current['group_load'] = line[len(GROUP_LOAD_MARKER):][:420]
            continue
        match = ZONE_LINE.match(line)
        if match is None:
            continue
        tick, stage, detail = int(match.group(1)), match.group(2), match.group(3)
        if stage.startswith('xfer.'):
            if stage == 'xfer.wait':
                current, transfer = None, {}        # a trip begins: the last load is over
            if len(transfer) < 8:
                transfer.setdefault(stage[len('xfer.'):][:20], tick)
        elif stage == 'map.start':
            current = {'map': detail.replace('\\', '/').rsplit('/', 1)[-1][:60], 'began': tick, 'ms': {}, 'map_files': []}
            if transfer:
                current['transfer_ms_before'] = {name: (tick - began) & 0xffffffff for name, began in transfer.items()}
                transfer = {}
            loads.append(current)
        elif current is not None:
            elapsed = (tick - current['began']) & 0xffffffff
            if stage in ZONE_LOAD_STAGES:
                current['ms'].setdefault(stage, elapsed)
            elif stage.startswith('library.') and len(current['map_files']) < 12:
                current['map_files'].append([stage[len('library.'):][:20],
                                             detail.replace('\\', '/').rsplit('/', 1)[-1][:40], elapsed])
            if stage == 'ready.sent':
                current = None
    return [{key: value for key, value in load.items() if key != 'began'} for load in loads[-limit:]]


ZONE_CONSOLE = re.compile(r'client-evidence/character-(atlas-console|zoning-[a-z0-9-]{1,60}-console(?:-tail)?)\.txt')


def zone_server_loads(archive, names, limit=8):
    """0.13.81: every zone server console of the session, in a few numbers each.

    The Atlas console had its own summary; the consoles of zones travelled to (and of the
    spare that took a trip) had none in CI. `deferred`: the steps a zone start left until
    after "Server ready" (patches/mapserver-deferred-load). Evidence only.
    """
    rows = []
    for name in sorted(name for name in names if ZONE_CONSOLE.fullmatch(name))[:limit]:
        if archive.getinfo(name).file_size > 16 * 1024 * 1024:
            continue
        phases = mapserver_phases.summary(archive.read(name).decode('utf-8', errors='replace'), top=4)
        profile = phases.get('map_load_profile') or {}
        rows.append({'console': ZONE_CONSOLE.fullmatch(name).group(1)[:48],
                     'stamped_span_seconds': phases.get('stamped_span_seconds'),
                     'slowest': phases.get('slowest_self_timed'),
                     'map_load_ms': profile.get('total_ms'),
                     'deferred': phases.get('deferred_load')})
    return rows


TIMING_FIELDS = ('kind', 'map_id', 'request_to_map_ready_seconds', 'process_spawn_to_map_ready_seconds',
                 'dependency_start_seconds', 'request_to_client_world_ready_seconds')


def trusted_bins_requested():
    """CI A/B switch for the metrics MapServer's opt-in trusted-bin path."""
    value = os.environ.get('COH_TRUSTED_BINS', '')
    require(value in ('', '0', '1'), 'COH_TRUSTED_BINS must be empty, 0 or 1')
    return value == '1'


def client_group_bins_requested():
    """CI A/B input (0.13.81, client patch 0133): the client keeps prepared group files."""
    value = os.environ.get('COH_CLIENT_GROUP_BINS', '')
    require(value in ('', '0', '1'), 'COH_CLIENT_GROUP_BINS must be empty, 0 or 1')
    return value == '1'


def client_library_bounds_requested():
    """CI A/B input (0.13.81, client patch 0132): the client keeps object library bounds."""
    value = os.environ.get('COH_CLIENT_LIBRARY_BOUNDS', '')
    require(value in ('', '0', '1'), 'COH_CLIENT_LIBRARY_BOUNDS must be empty, 0 or 1')
    return value == '1'


def defer_zone_loads_requested():
    """CI A/B input (0.13.81): zone servers read beacons and start PhysX after they are ready."""
    value = os.environ.get('COH_DEFER_ZONE_LOADS', '')
    require(value in ('', '0', '1'), 'COH_DEFER_ZONE_LOADS must be empty, 0 or 1')
    return value == '1'


def server_emulation_requested():
    """CI A/B input (0.13.79): emulator settings for the zone servers, e.g. `tso`, `x87` or `tso,x87`.

    Passed to the guest as COH_SERVER_EMULATION in both sessions; the guest knows the names
    (local_character_server.SERVER_EMULATION_SETTINGS) and records what it set.
    """
    value = os.environ.get('COH_SERVER_EMULATION', '')
    require(re.fullmatch(r'[a-z0-9]{1,12}(,[a-z0-9]{1,12}){0,3}|', value) is not None,
            'COH_SERVER_EMULATION must be empty or up to four comma-separated names')
    return value


def shared_heap_requested():
    """Experiment (app default off): MapServers run without -nosharedmemory."""
    value = os.environ.get('COH_SHARED_HEAP', '')
    require(value in ('', '0', '1'), 'COH_SHARED_HEAP must be empty, 0 or 1')
    return value == '1'


def stock_travel_requested():
    """The game's own zone travel: needs the external-maps DbServer; the reopen runs the zoning flow."""
    value = os.environ.get('COH_STOCK_TRAVEL', '')
    require(value in ('', '0', '1'), 'COH_STOCK_TRAVEL must be empty, 0 or 1')
    return value == '1'


def early_zone_requested():
    """0.13.68: the reopened character's saved zone starts beside the client (needs stock travel)."""
    value = os.environ.get('COH_EARLY_ZONE', '')
    require(value in ('', '0', '1'), 'COH_EARLY_ZONE must be empty, 0 or 1')
    return value == '1'


def require_early_zone_decision(report):
    """With the early_zone input, the reopened session must have decided on an early start.

    0.13.68's chain (run 42955090151) passed with the input on while the guest never reached
    the call: its report held no `early_start` record. Memory is the only refusal a CI runner
    may meet; anything else, or no record, fails the run.
    """
    if not early_zone_requested():
        return
    zoning = report.get('character_zoning')
    early = (zoning.get('initial_zone') or {}).get('early_start') if isinstance(zoning, dict) else None
    require(isinstance(early, dict), 'The early zone start was requested but the guest never decided on it')
    require(early.get('started') is True or early.get('reason') in ('low_memory', 'available_memory_unknown'),
            'The early zone start was requested but not made: ' + str(early.get('reason'))[:120])
    if early.get('started') is True:
        require(early.get('failure') is None, 'The early zone start failed: ' + str(early.get('failure'))[:120])


NAVIGATION_PROBE_ENV = 'COH_NAVIGATION_PROBE'      # set by this host when it binds navigation map objects


def navigation_objects(descriptor_folder, parts, output):
    """The pack's mission parts as the app keeps them after an import: objects named by SHA-256.

    0.13.96 (owner, 2026-11-30: "The mission maps are missing beacon data"): CI's mission probe
    binds them at /opt/coh-navigation, so the guest installs the probe mission's graph and the
    mission's server loads it. Every member is checked against the descriptor the guest pins.
    """
    descriptor = json.loads((Path(descriptor_folder) / 'navigation-maps-manifest.json').read_bytes())
    output = Path(output); output.mkdir(mode=0o700)
    count = 0
    for path in sorted(Path(parts).glob('*.zip')):
        with zipfile.ZipFile(path) as archive:
            require(json.loads(archive.read('asset-pack-manifest.json')) == descriptor,
                    'A navigation map part carries another descriptor: ' + path.name)
            for entry in archive.infolist():
                if entry.filename == 'asset-pack-manifest.json':
                    continue
                require(entry.filename.startswith('payloads/') and entry.filename[9:] in descriptor['files'],
                        'A navigation map part holds an unlisted member')
                expected = descriptor['files'][entry.filename[9:]]
                digest = hashlib.sha256(); size = 0
                target = output / expected['sha256']
                with archive.open(entry) as source, target.open('wb') as stream:
                    while block := source.read(1024 * 1024):
                        size += len(block); digest.update(block); stream.write(block)
                require({'bytes': size, 'sha256': digest.hexdigest()} == expected, 'A navigation map part member differs')
                target.chmod(0o400); count += 1
    require(count > 0, 'No navigation map part to bind')
    return {'objects': count, 'version': descriptor['version']}


def require_mission_navigation(report):
    """With bound navigation maps, the probe's mission must have had its graph installed and loaded.

    The guest installs the graph before the mission's server gets its map; the server's own
    console line ("loading beacons.. done", not "Beacon file not loaded for map") is the proof
    that the x86 MapServer found and read it.
    """
    if os.environ.get(NAVIGATION_PROBE_ENV) != '1' or not mission_probe_requested():
        return
    zoning = report.get('character_zoning')
    missions = ((zoning.get('stock_travel') or {}).get('mission_maps') or {}) if isinstance(zoning, dict) else {}
    starts = [row for row in missions.get('starts', []) if isinstance(row, dict) and not row.get('base')]
    require(starts, 'Navigation maps were bound but the probe started no mission')
    navigation = starts[-1].get('navigation') or {}
    print('MISSION_NAVIGATION_V1 ' + json.dumps({'map': starts[-1].get('map_name'), 'navigation': navigation,
          'beacons': starts[-1].get('beacons'), 'counters': missions.get('navigation')}, sort_keys=True), flush=True)
    require(navigation.get('status') in ('installed_verified_graph', 'reused_verified_graph') and navigation.get('verified') is True,
            'The mission\'s navigation graph was not installed: ' + str(navigation.get('status'))[:60]
            + ' ' + str(navigation.get('error'))[:160])
    require(starts[-1].get('beacons') == 'loaded',
            'The mission\'s server did not load its beacon file: ' + str(starts[-1].get('beacons')))


def require_finished_mission(report):
    """The probe's mission was finished before the hero left, and the session went on (0.13.98).

    Thor 0.13.97, 2026-12-02: the owner finished a mission and left; its server quit at once and
    the session ended with "Atlas exited during character creation". The probe now types
    "/completemission" before "/exitmission", so the mission's server leaves as the hero does.
    Required: that server ended with exit code 0 (`ended`), and the hero's return was counted.
    `server_left_first` says whether the server was gone before the session saw the arrival in
    the zone (the Thor's order); either order passes.
    """
    if not mission_probe_requested():
        return
    zoning = report.get('character_zoning')
    missions = ((zoning.get('stock_travel') or {}).get('mission_maps') or {}) if isinstance(zoning, dict) else {}
    ended = [row for row in missions.get('ended', []) if isinstance(row, dict)]
    left = [row for row in missions.get('server_left_first', []) if isinstance(row, dict)]
    print('MISSION_FINISHED_V1 ' + json.dumps({'ended': ended[:4], 'server_left_first': left[:4],
          'arrivals': missions.get('arrivals'), 'returns': missions.get('returns')}, sort_keys=True), flush=True)
    require(any(row.get('exit_code') == 0 for row in ended),
            "The probe's finished mission did not end its server: " + json.dumps(ended[:2])[:160])
    require(missions.get('returns') == 1 and all(row.get('returned') is True for row in left),
            "The hero's return from the finished mission was not counted")


def require_controller_probe(report, observer):
    """The controller layer's path into the game, with the script in the app's place (0.13.99).

    Required: the guest linked the game's keybinds.txt to the bind file and asked for the state
    file; each of the five chords (one of each kind of the app's pool, typed after "/bind_load")
    ran its bind, which the client's log answers with one ARMPORT_INTERACT_V1 line each; and the
    state file read while the hero was in the world is fresh and names the hero and its tray.
    Not shown here: the Android classes (controller events, the HUD), which CI does not run.

    0.13.100: the pictures (patch 0142): the state names one for a slot, and every picture it
    names is a whole file as the app reads it; one is printed (CONTROLLER_PICTURE_V1, base64) so
    a person can look at it. The stick's mouse look (patch 0143): the state says look 1 after the
    look-on chord, look 0 after the look-off chord, and look 0 again after a second look that was
    left without a pointer event; the client counted a turn to the right for the first (the
    pointer was held at the full reach) and ended the second by itself ("silent").

    14.0.1 (patch 0144, COH_CONSOLEPORT_LOOK): the game loaded the bind file itself when the hero
    entered the world (nothing was typed: the five chords and the look chords answer only then),
    named that hero in the state's "binds" line and the hero's side in its "side" line, and
    started one stick look by itself. That look comes first in the client's list: the script
    either found it on, kept it alive with the app's beat, turned and ended it with the look-off
    chord ("command", with a turn), or found it over, ended by the game ("silent").
    """
    if not reopen.probe_requested(reopen.CONTROLLER_PROBE_ENV):
        return
    record = report.get('controller_consoleport') if isinstance(report.get('controller_consoleport'), dict) else {}
    script = (observer.get('interaction_script') or {}).get('controller_probe') or {}
    client = record.get('client') if isinstance(record.get('client'), dict) else {}
    state = script.get('state') if isinstance(script.get('state'), dict) else {}
    answers = client.get('interact_found', 0) + client.get('interact_nothing', 0)
    print('CONTROLLER_PROBE_V1 ' + json.dumps({'guest': {key: record.get(key) for key in ('binds_linked', 'hud_requested', 'error_type')},
          'client': client, 'chords': len(script.get('chords', [])), 'state': state}, sort_keys=True)[:2400], flush=True)
    looks = {name: (script.get(name) or {}).get('look') for name in ('look_on', 'look_off', 'look_silent')}
    print('CONTROLLER_LOOK_V1 ' + json.dumps({'state_look': looks, 'waits': script.get('waits'), 'script': script.get('looks'),
                                              'client': client.get('looks')}, sort_keys=True)[:2400], flush=True)
    entry = script.get('entry') if isinstance(script.get('entry'), dict) else {}
    print('CONTROLLER_ENTRY_V1 ' + json.dumps({'script': entry, 'guest_entry_look': record.get('entry_look'),
          'client': {key: client.get(key) for key in ('entry_on', 'entry_binds', 'entry_looks')}}, sort_keys=True)[:1200], flush=True)
    picture = script.get('picture') if isinstance(script.get('picture'), dict) else {}
    encoded = picture.get('base64') if type(picture.get('base64')) is str else ''
    parts = [encoded[at:at + 4000] for at in range(0, len(encoded), 4000)]
    for number, part in enumerate(parts):
        print('CONTROLLER_PICTURE_V1 key=%s width=%s height=%s part=%d/%d %s' % (
            picture.get('key'), picture.get('width'), picture.get('height'), number + 1, len(parts), part), flush=True)
    require(record.get('binds_linked') is True and record.get('hud_requested') is True,
            'The guest did not link the bind file or name the state file')
    # 14.0.3 (patch 0146): the bind file replaced as the app's Save replaces it, and nothing typed. The game
    # named the first file at the hero's entry and the second one afterwards, loaded each once, and ran the
    # moved chord's command where the second file has it: one answer more, and none for the chord that lost it.
    follow = script.get('follow') if isinstance(script.get('follow'), dict) else {}
    files = client.get('binds_files') if isinstance(client.get('binds_files'), list) else []
    chat = script.get('chat_open') if isinstance(script.get('chat_open'), dict) else {}
    print('CONTROLLER_FOLLOW_V1 ' + json.dumps({'first': script.get('binds_sum'), 'follow': follow, 'client': files,
          'follow_chords': len(script.get('follow_chords', [])), 'answers': answers,
          'chat': {'open': chat.get('chat'), 'after': state.get('chat')}, 'state_bindsfile': state.get('bindsfile')}, sort_keys=True)[:1600], flush=True)
    require(len(script.get('chords', [])) == len(reopen.CONTROLLER_CHORDS) and len(script.get('follow_chords', [])) == len(reopen.FOLLOW_CHORDS)
            and answers == len(reopen.CONTROLLER_CHORDS) + 1,
            'The game answered %d controller chords; %d of the first bind file and one of the second were expected'
            % (answers, len(reopen.CONTROLLER_CHORDS)))
    require(type(script.get('binds_sum')) is str and follow.get('before') == script['binds_sum'] and follow.get('written') != script['binds_sum']
            and follow.get('reported') == follow.get('written') and state.get('bindsfile') == follow.get('written'),
            'The game did not follow the replaced bind file: ' + json.dumps({'first': script.get('binds_sum'), 'follow': follow,
                                                                              'state': state.get('bindsfile')})[:300])
    require([(item.get('sum'), item.get('reloads')) for item in files if isinstance(item, dict)]
            == [(script['binds_sum'], 0), (follow['written'], 1)],
            'The client did not load each bind file once: ' + json.dumps(files)[:300])
    require(chat.get('chat') == '1' and state.get('chat') == '0',
            'The state file did not follow the chat line: ' + json.dumps({'open': chat.get('chat'), 'after': state.get('chat')}))
    require(state.get('game') == [1, 1] and type(state.get('slots')) is int and state['slots'] >= 1
            and type(state.get('age_seconds')) in (int, float) and state['age_seconds'] < 15 and state.get('trays'),
            'The controller state file does not show the hero in the world with its tray: ' + json.dumps(state)[:200])
    pictures = state.get('pictures') if isinstance(state.get('pictures'), dict) else {}
    require(type(state.get('icons')) is int and state['icons'] >= 1 and type(pictures.get('keys')) is int
            and pictures['keys'] >= 1 and pictures.get('valid') == pictures['keys']
            and type(client.get('icons_written')) is int and client['icons_written'] >= pictures['keys'],
            'The pictures of the tray are not all there: ' + json.dumps({'state': {key: state.get(key) for key in (
                'icons', 'powers', 'insps', 'pictures')}, 'client': {key: client.get(key) for key in ('icons_written', 'icons_refused')}})[:300])
    require(picture.get('key') == pictures.get('first') and encoded, 'No picture of the first slot was read')
    turned = client.get('looks') if isinstance(client.get('looks'), list) else []
    # 14.0.1: the game's own work at the hero's entry.
    entered = entry.get('state') if isinstance(entry.get('state'), dict) else {}
    require(record.get('entry_look') == reopen.LOOK_SPEED and client.get('entry_on') == 1 and client.get('entry_binds') == 1
            and client.get('entry_looks') == 1,
            'The game did not load the binds and start the look when the hero entered: ' + json.dumps(
                {'guest': record.get('entry_look'), 'client': {key: client.get(key) for key in ('entry_on', 'entry_binds', 'entry_looks')}})[:300])
    require(entered.get('game') == [1, 1] and entered.get('binds') == 1 and entered.get('side') == '0'
            and state.get('binds') == 1 and state.get('side') == '0',
            'The state file does not name the hero whose binds were loaded, or its side: ' + json.dumps({'entry': entered, 'state': {
                key: state.get(key) for key in ('game', 'binds', 'side')}})[:300])
    require(looks == {'look_on': '1', 'look_off': '0', 'look_silent': '0'} and client.get('look_on') == 3
            and client.get('look_off') == 3 and len(turned) == 3,
            'The stick look did not follow its chords: ' + json.dumps({'state_look': looks, 'client': client})[:300])
    first, turned = turned[0], turned[1:]
    if entry.get('taken_over') is True:
        require(first.get('why') == 'command' and type(first.get('yaw_degrees')) is int and first['yaw_degrees'] >= 10
                and first.get('pitch_degrees') == 0 and entry.get('look_after_off') == '0',
                'The look the game started at entry was held by the beat but did not turn, or did not end by its chord: '
                + json.dumps({'client': first, 'script': entry})[:300])
    else:
        require(first.get('why') == 'silent' and first.get('yaw_degrees') == 0,
                'The look the game started at entry, which nothing held, did not end by itself: ' + json.dumps({'client': first, 'script': entry})[:300])
    # The pointer was held at the full reach for four seconds: 720 degrees at any frame rate above ten a second,
    # 18 degrees for every frame below that. One frame is the least that shows the path.
    require(turned[0].get('why') == 'command' and type(turned[0].get('yaw_degrees')) is int and turned[0]['yaw_degrees'] >= 10
            and turned[0].get('pitch_degrees') == 0 and type(turned[0].get('frames')) is int and turned[0]['frames'] >= 1,
            'The camera did not turn right with the pointer at the full reach: ' + json.dumps(turned)[:300])
    require(turned[1].get('why') == 'silent', 'The game did not end a stick look it heard nothing from: ' + json.dumps(turned)[:300])
    # 14.0.2 (client patch 0145): asked for another screen size while it ran, the game kept its size
    # (the script's later steps only run on an 800x600 frame), printed the request and said so.
    asked = script.get('screen') if isinstance(script.get('screen'), dict) else {}
    kept = report.get('client_screen') if isinstance(report.get('client_screen'), dict) else {}
    print('SCREEN_FIXED_V1 ' + json.dumps({'script': asked, 'guest': kept}, separators=(',', ':'))[:1200], flush=True)
    shown, gone = (asked.get(name) if isinstance(asked.get(name), dict) else {} for name in ('shown', 'gone'))
    game = kept.get('game') if isinstance(kept.get('game'), dict) else {}
    require({key: game.get(key) for key in ('fixed', 'asks', 'last', 'offered', 'created')}
            == {'fixed': 1, 'asks': 1, 'last': '1280x720', 'offered': True, 'created': '800x600'}
            and (kept.get('width'), kept.get('height')) == (800, 600),
            'The game did not report the screen size it was created at, asked for and kept: ' + json.dumps(kept)[:300])
    # The script's steps after the request run only on an 800x600 frame: the display kept its size.
    require(shown.get('frame') == [800, 600] and gone.get('frame') == [800, 600],
            'The display did not keep its size after the screen size request: ' + json.dumps(asked)[:400])
    # The dialog's button is read from the picture (printed above as a frame): reported, not required. In
    # runs 47984060425 and 47996182255 a new hero's "Welcome!" dialog was in front of it; the script
    # answers that one first now ("welcome").
    welcome = asked.get('welcome') if isinstance(asked.get('welcome'), dict) else {}
    print('SCREEN_DIALOG_V1 ' + json.dumps({'welcome_answered': welcome.get('found'), 'shown': shown.get('found'),
                                           'gone_after_click': gone.get('found') is False}, separators=(',', ':')), flush=True)


# 14.0.2: the launch at another screen size than 800x600. Every scripted step reads an 800x600
# screen at fixed places, so this is a launch of its own, after the two sessions: the client is
# started at SCREEN_LAUNCH as the app's "Game screen size for next launch" does it, its picture is
# measured at the login screen, and the guest is stopped. Thor 14.0.1 (2026-12-07): a size chosen
# in the running game left the game's 800x600 window in a corner of a 1280x720 desktop.
SCREEN_LAUNCH = (1280, 720)
SCREEN_LAUNCH_SECONDS = 1500
SCREEN_LAUNCH_SETTLE_SECONDS = 15
SCREEN_LAUNCH_ENV = 'COH_SCREEN_LAUNCH_PROBE'


def screen_launch_requested():
    value = os.environ.get(SCREEN_LAUNCH_ENV, '')
    require(value in ('', '0', '1'), SCREEN_LAUNCH_ENV + ' must be empty, 0 or 1')
    return value == '1' or (value == '' and reopen.probe_requested(reopen.CONTROLLER_PROBE_ENV))


def content_box(pixels, width, height, floor=24):
    """Where a BGRX frame is not black: [left, top, right, bottom] (inclusive), or None; and how many
    of its pixels right of x=800 and below y=600 are not black."""
    require(len(pixels) == width * height * 4, 'Frame size differs from its pixels')
    left, top, right, bottom, beyond, below = width, height, -1, -1, 0, 0
    for y in range(height):
        row = bytes(pixels[y * width * 4:(y + 1) * width * 4])
        lit = bytearray(width)
        for channel in range(3):
            part = row[channel::4]
            if max(part) > floor:
                for x, value in enumerate(part):
                    if value > floor:
                        lit[x] = 1
        if not any(lit):
            continue
        first, last = lit.index(1), width - 1 - lit[::-1].index(1)
        left, right = min(left, first), max(right, last)
        top, bottom = min(top, y), y
        count = sum(lit[800:]) if width > 800 else 0
        beyond += count
        if y >= 600:
            below += sum(lit)
    return {'box': None if right < 0 else [left, top, right, bottom], 'beyond_800': beyond, 'below_600': below}


def screen_launch_handshake(connection):
    """The private display's RFB greeting, as the shared transport's, but for the size the launch asked."""
    transport = reopen.host.transport
    banner = transport.recv_exact(connection, 12)
    require(banner in (b'RFB 003.003\n', b'RFB 003.007\n', b'RFB 003.008\n'), 'Unsupported RFB protocol')
    connection.sendall(banner)
    if banner == b'RFB 003.003\n':
        require(struct.unpack('!I', transport.recv_exact(connection, 4))[0] == 1, 'Expected private RFB None security')
    else:
        count = transport.recv_exact(connection, 1)[0]
        require(0 < count <= 32, 'Invalid RFB security list')
        require(1 in transport.recv_exact(connection, count), 'Private RFB None security unavailable')
        connection.sendall(b'\x01')
        if banner == b'RFB 003.008\n':
            require(transport.recv_exact(connection, 4) == b'\0' * 4, 'RFB security failed')
    connection.sendall(b'\x01')
    init = transport.recv_exact(connection, 24)
    width, height = struct.unpack_from('!HH', init)
    name_size = struct.unpack_from('!I', init, 20)[0]
    require(name_size <= 4096, 'Oversized RFB desktop name')
    transport.recv_exact(connection, name_size)
    require(0 < width <= 1920 and 0 < height <= 1200, 'RFB framebuffer size exceeds bounds')
    connection.sendall(b'\x00\0\0\0' + struct.pack('!BBBBHHHBBBxxx', 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
    connection.sendall(struct.pack('!BBHii', 2, 0, 2, 0, -223))         # raw, and the desktop size
    return width, height


def measure_launch_screen(connection, process, deadline, evidence, log_path, session):
    """Frames until SCREEN_LAUNCH_SETTLE_SECONDS after the guest says the client is ready; the last one measured."""
    host = reopen.host
    transport = host.transport
    width, height = screen_launch_handshake(connection)
    frame = host.ClientFramebuffer()
    frame.resize(width, height)
    record = {'desktop': [width, height], 'sizes': [[width, height]], 'updates': 0}
    started, ready_at, offset, pending = time.monotonic(), None, 0, False
    while ready_at is None or time.monotonic() - ready_at < SCREEN_LAUNCH_SETTLE_SECONDS:
        require(process.poll() is None, 'The guest ended before its client was ready at %dx%d' % SCREEN_LAUNCH)
        require(time.monotonic() < deadline, 'The client was not ready at %dx%d within %d seconds'
                % (SCREEN_LAUNCH + (SCREEN_LAUNCH_SECONDS,)))
        if ready_at is None:
            with log_path.open('rb') as source:
                source.seek(offset)
                data = source.read(1 << 20)
            cut = data.rfind(b'\n') + 1
            offset += cut
            for line in data[:cut].split(b'\n'):
                if b'"client_interaction_ready"' in line and session.encode() in line:
                    ready_at = time.monotonic()
                    record['seconds_to_ready'] = round(ready_at - started, 1)
        if not pending:
            connection.sendall(struct.pack('!BBHHHH', 3, 0 if not frame.fresh else 1, 0, 0, frame.width, frame.height))
            pending = True
        try:
            kind = transport.recv_exact(connection, 1)[0]
        except socket.timeout:
            pending = False
            continue
        if kind == 2:
            continue
        if kind == 3:
            size = struct.unpack_from('!I', transport.recv_exact(connection, 7), 3)[0]
            require(size <= 4096, 'Oversized cut text')
            transport.recv_exact(connection, size)
            continue
        require(kind == 0, 'Unexpected RFB message')
        changed, resized = frame.read_update(connection)
        pending = False
        if resized and [frame.width, frame.height] != record['sizes'][-1] and len(record['sizes']) < 16:
            record['sizes'].append([frame.width, frame.height])
        if changed:
            record['updates'] += 1
        time.sleep(.2)
    record['frame'] = [frame.width, frame.height]
    record.update(content_box(frame.pixels, frame.width, frame.height))
    host.save_png(evidence / (evidence.name + '.png'), frame.pixels, frame.width, frame.height)
    return record


def set_stopped_launch_aside(state, session):
    """A launch stopped at the login screen: whatever report it left is moved out of the next session's way."""
    aside = state / 'completed-session-reports' / session
    aside.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name in ('latest-report.json', 'report.zip'):
        source = state / name
        if source.is_file() and not source.is_symlink():
            source.rename(aside / name)


def screen_launches(command, first, previous, args):
    """The launch at SCREEN_LAUNCH with the X window tree recorded (the caller requires "fills")."""
    result = {}
    try:
        result['screen_launch'] = screen_launch_probe(command, first, previous, args)
    except Exception as error:
        result['screen_launch'] = {'error': {'type': type(error).__name__, 'message': str(error)[:400]}}
    return result, result['screen_launch'].get('session_id')


def screen_launch_probe(command, first, previous, args, label='created', options=('COH_SCREEN_PROBE_MODE=tree',)):
    """One launch at SCREEN_LAUNCH, measured at the login screen, then stopped. Returns the record ("fills",
    "error"). The session before it (previous) completed: its reports are archived as before a reopen."""
    session = secrets.token_hex(16)
    reopen.archive_completed_reports(args.work / 'state', previous)
    reopen.reset_session_requests(args.work / 'state')
    probe = reopen.reopen_command(command, first, session)
    probe.insert(probe.index('/usr/bin/python3'), 'COH_ARMPORT_GRAPHICS_PROFILE=effects_off')
    probe.insert(probe.index('/usr/bin/python3'), 'COH_CLIENT_SCREEN=%dx%d' % SCREEN_LAUNCH)
    for option in options:
        probe.insert(probe.index('/usr/bin/python3'), option)
    if stock_travel_requested():
        probe.insert(probe.index('/opt/coh/character_reopen_diagnostic.py') + 1, '--zoning')
    evidence = args.evidence / ('screen-launch' if label == 'created' else 'screen-launch-' + label)
    evidence.mkdir(parents=True)
    isolated, environment, _ = runtime_host.runtime.isolate_command(probe, evidence=evidence, proot=args.proot, work=args.work)
    (args.work / STOP_COUNTS_NAME).unlink(missing_ok=True)
    deadline = time.monotonic() + SCREEN_LAUNCH_SECONDS
    record, process = {'asked': list(SCREEN_LAUNCH), 'variant': label}, None
    with (evidence / 'host-client.log').open('w') as log:
        try:
            process = subprocess.Popen(isolated, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            endpoint = args.work / 'socket/view.sock'
            while not endpoint.exists():
                require(process.poll() is None and time.monotonic() < deadline,
                        'ARM64 guest exited or timed out before its private display (screen launch)')
                time.sleep(.1)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(30)
                connection.connect(str(endpoint))
                record.update(measure_launch_screen(connection, process, deadline, evidence, evidence / 'host-client.log', session))
        except Exception as error:
            record['error'] = {'type': type(error).__name__, 'message': str(error)[:300]}
        finally:
            stopped = character.stop_guest(process, args.work / 'state')
            record['stopped'] = {key: stopped.get(key) for key in ('stop_requested', 'forced_quit', 'forced_kill')}
    record['session_id'] = session
    print('SCREEN_LAUNCH_V1 ' + json.dumps(record, separators=(',', ':'))[:1500], flush=True)
    try:        # what the guest saw of the X windows (and of Wine's lines), from the stopped session's report
        seen = json.loads((args.work / 'state' / 'latest-report.json').read_text()).get('client_screen_probe') or {}
        trace = seen.pop('wine_trace', None)
        text = json.dumps(seen, separators=(',', ':'))
        for index in range(0, min(len(text), 12000), 3000):
            print('SCREEN_TREE_V1 %s %d %s' % (label, index // 3000, text[index:index + 3000]), flush=True)
        if isinstance(trace, dict):
            print('SCREEN_TRACE_V1 %s lines=%s bytes=%s' % (label, trace.get('lines'), trace.get('bytes')), flush=True)
            for line in (trace.get('first') or []) + ['...'] + (trace.get('last') or []):
                print('SCREEN_TRACE_V1 ' + str(line)[:230], flush=True)
    except Exception as error:
        print('SCREEN_TREE_V1 %s unavailable %s: %s' % (label, type(error).__name__, str(error)[:200]), flush=True)
    for line in failure_frame_lines(evidence):      # the measured frame (or the last one kept), for the job log
        print(line, flush=True)
    # The login screen's picture is as high as the screen and 4:3 wide, in the middle: 160 to 1119 of 1280.
    # "fills": the display has the asked size and the picture is not confined to an 800x600 corner.
    box = record.get('box') or [0, 0, -1, -1]
    record['fills'] = bool('error' not in record and record.get('frame') == list(SCREEN_LAUNCH) and box[2] >= 1000 and box[3] >= 700
                           and box[1] <= 20 and record.get('beyond_800', 0) >= 20000 and record.get('below_600', 0) >= 20000)
    return record


def require_relog_probe(report, observer):
    """The hero went to the game's character list and came back in the same launch (0.13.99).

    Required: one return counted (the hero's logout line before its resume), two logins in the
    proof and a saved LoginCount two above the one before the launch; the client named the hero
    of the launch when it left the world. With another hero in the account the script asked for
    that one first: the list must have refused it and shown its message.
    """
    if not reopen.probe_requested(reopen.RELOG_PROBE_ENV):
        return
    proof = report.get('character_reopen') if isinstance(report.get('character_reopen'), dict) else {}
    zoning = report.get('character_zoning') if isinstance(report.get('character_zoning'), dict) else {}
    rows = [row for row in zoning.get('reentries', []) if isinstance(row, dict)]
    one = report.get('one_hero_per_launch') if isinstance(report.get('one_hero_per_launch'), dict) else {}
    client = one.get('client') if isinstance(one.get('client'), dict) else {}
    script = (observer.get('interaction_script') or {}).get('relog_probe') or {}
    print('RELOG_PROBE_V1 ' + json.dumps({'reentries': rows[:4], 'logins_in_session': proof.get('logins_in_session'),
          'before_login_count': proof.get('before_login_count'), 'login_count': proof.get('login_count'),
          'client': client, 'other_hero_asked': script.get('other_hero_asked'),
          'message_found': any(check.get('found') for check in script.get('message_checks', []))},
          sort_keys=True)[:1500], flush=True)
    # A resume without a logout line before it is reported and is no login (run 47081651651: the
    # zone's own line after an arrival read from the DbServer's status; 0.13.99 leaves no row for it).
    counted = [row for row in rows if row.get('counted') is True]
    require(len(counted) == 1 and counted[0].get('logins_in_session') == 2,
            "The hero's return from the character list was not counted once: " + json.dumps(rows[:3])[:200])
    require(proof.get('logins_in_session') == 2 and type(proof.get('before_login_count')) is int
            and proof.get('login_count') == proof['before_login_count'] + 2,
            'The saved login count is not two above the one before the launch')
    require(client.get('switch_on', 0) >= 1 and client.get('hero_remembered', 0) >= 1,
            'The client did not name the hero of this launch when it left the world')
    if script.get('other_hero_asked'):
        require(client.get('other_hero_refused', 0) >= 1
                and any(check.get('found') for check in script.get('message_checks', [])),
                'The character list did not refuse the other hero with its message')
    else:
        require(client.get('other_hero_refused', 0) == 0, 'The character list refused a hero nobody asked for')


NETLINK_DESCRIPTOR_FLOOR = 960      # SOCKET_FD_FLOOR in PRoot patch 0007 (socket_fd_filter.h)


def require_proot_ioctl_filter(report):
    """With the proot_ioctl_filter input the guest's own probe must show the filter at work.

    0.13.69: `armport_proot_ioctl` times an ioctl PRoot does not act on and one it does. With
    patch 0004 and PROOT_IOCTL_COMMANDS_ONLY=1 only the second stops in the tracer. A run that
    asked for the filter and shows anything else (no stops: the switch never reached PRoot;
    every ioctl stops: the filter was not installed) fails.
    """
    if not runtime_host.runtime.proot_ioctl_filter_requested():
        return
    probe = report.get('armport_proot_ioctl')
    require(isinstance(probe, dict), 'The ioctl filter was requested but the guest made no ioctl probe')
    require(probe.get('reading') == 'listed_commands_only' and probe.get('requested') is True,
            'The ioctl filter was requested but the probe reads: ' + str(probe.get('reading'))[:60])
    # 0.13.70 (patch 0005): the same launch sets PROOT_GETSOCKOPT_PEERCRED_ONLY=1.
    require(probe.get('getsockopt_stops') is False,
            'The call filter was requested but getsockopt still stops in PRoot')
    # 0.13.73 (patch 0007): the same launch sets PROOT_NETLINK_HIGH_FDS=1. An ordinary send and
    # receive must not stop, and a rtnetlink socket must sit where its calls still do.
    require(probe.get('socket_filter_requested') is True and probe.get('socket_stops') is False,
            'The call filter was requested but socket sends and receives still stop in PRoot')
    descriptor = probe.get('netlink_descriptor')
    require(descriptor is None or (type(descriptor) is int and descriptor >= NETLINK_DESCRIPTOR_FLOOR),
            'The call filter was requested but a rtnetlink socket got descriptor ' + str(descriptor)[:12])


STOP_COUNTS_NAME = 'proot-stop-counts.txt'      # run_isolated_network.STOP_COUNTS_NAME
def launch_receipts_line(report, session):
    """One log line with what each launch receipt decided in this session (0.13.73).

    Thor 0.13.72: the zone graph receipt answered "inputs_changed" on every launch, and
    no log said so. Evidence only; a receipt saves time and never gates.
    """
    steps = {}
    found = report.get('launch_receipts') if isinstance(report, dict) else None
    for step, record in sorted(found.items(), key=lambda item: str(item[0])) if isinstance(found, dict) else ():
        if isinstance(step, str) and isinstance(record, dict):
            steps[step[:48]] = [str(record.get('status'))[:24],
                                None if record.get('reason') is None else str(record.get('reason'))[:80],
                                record.get('elapsed_seconds') if type(record.get('elapsed_seconds')) in (int, float) else None]
        if len(steps) >= 32:
            break
    return 'LAUNCH_RECEIPTS_V1 ' + json.dumps({'format': 1, 'session': session, 'steps': steps}, separators=(',', ':'))


def thread_waits_line(report, session):
    """One log line: the guest's last burst of thread-wait samples in the world (0.13.73).

    The sampler exists for the phone's frame rate (Thor 0.13.72: 22 frames a second with the
    client under one core). CI shows that it runs and what it can read there. Evidence only.
    """
    zoning = report.get('character_zoning') if isinstance(report, dict) else None
    waits = zoning.get('thread_waits') if isinstance(zoning, dict) else None
    value = {'format': 1, 'session': session, 'bursts': None}
    if isinstance(waits, dict) and isinstance(waits.get('bursts'), list):
        bursts = [burst for burst in waits['bursts'] if isinstance(burst, dict)]
        value.update(bursts=len(bursts), skipped_not_in_world=waits.get('skipped_not_in_world'),
                     error=None if waits.get('error') is None else str(waits.get('error'))[:120])
        if bursts:
            last = bursts[-1]
            value['last'] = {key: last.get(key) for key in ('utc', 'rounds', 'seconds', 'call_files', 'wchan_files',
                                                             'unreadable')}
            programs = last.get('programs') if isinstance(last.get('programs'), dict) else {}
            value['last']['programs'] = {
                str(label)[:16]: {'threads': program.get('threads'), 'cpu_percent': program.get('cpu_percent'),
                                  'busiest': [[row.get('name'), row.get('cpu_percent'), row.get('running'),
                                               row.get('stopped_in_proot'), (row.get('waits') or [None])[0]]
                                              for row in (program.get('busiest') or [])[:4] if isinstance(row, dict)]}
                for label, program in sorted(programs.items())[:4] if isinstance(program, dict)}
    return 'THREAD_WAITS_V1 ' + json.dumps(value, separators=(',', ':'))[:6000]


def travel_input_line(observer, session):
    """One log line: the CI trips' travel commands that had to be typed again (0.13.79).

    Spare run 44732475821 lost a typed "/mapmove 1" (the server never logged it), so the host script
    asks again after 300 s and 450 s (character_reopen_host_smoke.STOCK_TRAVEL_RESEND_SECONDS). A
    passing run with a resend says the input was lost, not the trip. Evidence only.
    """
    script = observer.get('interaction_script') if isinstance(observer, dict) else None
    script = script if isinstance(script, dict) else {}
    resends, arrivals = script.get('stock_travel_resends'), script.get('stock_travel_arrivals')
    value = {'format': 1, 'session': session,
             'resends': [{key: item.get(key) for key in ('map_id', 'keys', 'seconds_after_submit')}
                         for item in resends[:4] if isinstance(item, dict)] if isinstance(resends, list) else None,
             'arrival_seconds': [item.get('host_seconds') for item in arrivals[:4] if isinstance(item, dict)]
                                if isinstance(arrivals, list) else None}
    return 'TRAVEL_INPUT_V1 ' + json.dumps(value, separators=(',', ':'))


def start_options_line(report, session):
    """One log line: the two start options of 0.13.74 as the guest recorded them.

    `server_quick_start` (the zone servers' config: animations attached on first use, no
    source-file date checks) and `wineserver_path_cache` (the realpath cache library and its
    own counters). Evidence only; neither gates a session.
    """
    value = {'format': 1, 'session': session, 'server_quick_start': None, 'wineserver_path_cache': None,
             'physx_cache': None, 'server_emulation': None, 'deferred_zone_load': None,
             'client_library_bounds': None, 'client_group_bins': None, 'keep_previous_zone': None,
             'ready_records': None}
    if isinstance(report, dict):
        for section in [report, *report.values()]:
            # 0.13.82: the owner's third zone server, and where the session read "the hero is in the zone".
            zoning = section.get('character_zoning') if isinstance(section, dict) else None
            if isinstance(zoning, dict):
                kept = (zoning.get('stock_travel') or {}).get('keep_previous_zone')
                if isinstance(kept, dict):
                    value['keep_previous_zone'] = {key: kept.get(key) for key in ('requested', 'applied', 'kept')}
                counts = zoning.get('ready_records')
                if isinstance(counts, dict):
                    value['ready_records'] = {key: counts.get(key) for key in ('from_console', 'from_entity_log')}
                break
        for section in [report, *report.values()]:
            bins = section.get('client_group_bins') if isinstance(section, dict) else None
            if isinstance(bins, dict):
                # 0.13.81: the folder the client keeps prepared group files in (patch 0133).
                value['client_group_bins'] = {key: bins.get(key) for key in (
                    'requested', 'applied', 'present_before_launch', 'error')}
                break
        for section in [report, *report.values()]:
            kept = section.get('client_library_bounds') if isinstance(section, dict) else None
            if isinstance(kept, dict):
                # 0.13.81: the file the client keeps object library bounds in (patch 0132).
                value['client_library_bounds'] = {key: kept.get(key) for key in (
                    'requested', 'applied', 'bytes_before_launch', 'error')}
                break
        for section in [report, *report.values()]:
            deferred = section.get('deferred_zone_load') if isinstance(section, dict) else None
            if isinstance(deferred, dict):
                # 0.13.81: whether the zone servers were told to finish their load after "Server ready".
                value['deferred_zone_load'] = {key: deferred.get(key) for key in ('requested', 'applied', 'reason')}
                break
        for section in [report, *report.values()]:
            emulation = section.get('server_emulation') if isinstance(section, dict) else None
            if isinstance(emulation, dict):
                # 0.13.79: the emulator variables the guest set for the zone servers.
                value['server_emulation'] = {key: emulation.get(key) for key in ('requested', 'ignored', 'environment')}
                break
        for section in [report, *report.values()]:
            cooked = section.get('physx_cache') if isinstance(section, dict) else None
            if isinstance(cooked, dict):
                # 0.13.75: the guest's record of the cooked mesh file it named for the zone servers.
                value['physx_cache'] = {key: cooked.get(key) for key in (
                    'requested', 'applied', 'reason', 'bytes_before_start')}
                break
        for section in report.values():
            quick = section.get('server_quick_start') if isinstance(section, dict) else None
            if isinstance(quick, dict):
                value['server_quick_start'] = {'requested': quick.get('requested'),
                                               'commands': [str(item)[:40] for item in (quick.get('commands') or [])[:4]]}
                break
        cache = report.get('wineserver_path_cache')
        if isinstance(cache, dict):
            value['wineserver_path_cache'] = {key: cache.get(key) for key in (
                'requested', 'installed', 'reason', 'error_type', 'servers', 'counters')}
    return 'START_OPTIONS_V1 ' + json.dumps(value, separators=(',', ':'))[:1500]


def start_options_sessions():
    """Which CI sessions run with the two start options of 0.13.74.

    The stock-travel run (the phone's flow: creation, a trip, reopen) uses them in both
    sessions. The other runs keep the creation session as it was, so one run shows the same
    Atlas server start with and without them (its `sequencer_info_done` phase).
    """
    return ('creation', 'reopen') if stock_travel_requested() else ('reopen',)


START_OPTIONS = ('COH_SERVER_QUICK_START=1', 'COH_WINESERVER_PATH_CACHE=1')
# 0.13.75: the cooked mesh file is asked for in both sessions of every run, so that the reopen
# session's Atlas start reads what the creation session's cooked. Only a server built with
# patches/mapserver-physx-cache uses it (the trusted run's); elsewhere the guest records why not.
# COH_STUCK_LOG (14.0.22, client patch 0154): the client says where its main thread is when a frame
# does not end for ten seconds. CI only for now: with it every timer mark of the client costs a call.
BOTH_SESSION_OPTIONS = ('COH_PHYSX_CACHE=1', 'COH_STUCK_LOG=1')


STOP_COUNTS_MARK = 'PROOT_STOP_COUNTS_V1 '


def proot_stop_counts(work, top=48):
    """PRoot's own count of the stops it served per call number (patch 0005), or None.

    CI's trap sampler counts time spent stopped; this is the number of stops. PRoot rewrites
    the file about every ten seconds and at exit, so it is complete once the guest has ended.
    """
    try:
        lines = (Path(work) / STOP_COUNTS_NAME).read_text(errors='replace')[:262144].splitlines()
    except OSError:
        return None
    head = lines[0].split() if lines else []
    if not head or head[0] != STOP_COUNTS_MARK.strip():
        return {'format': 1, 'valid': False}
    fields = dict(part.split('=', 1) for part in head[1:] if '=' in part)
    rows = [[int(part) for part in line.split()] for line in lines[1:]
            if len(line.split()) == 3 and all(part.isdigit() for part in line.split())]
    rows.sort(key=lambda row: (-(row[1] + row[2]), row[0]))
    number = lambda key: int(fields[key]) if fields.get(key, '').isdigit() else None
    # 0.13.71 (patch 0006): "P <thread name> <call number> <stops>" rows say whose stops they are.
    programs = [[parts[1][:16], int(parts[2]), int(parts[3])] for parts in (line.split() for line in lines[1:])
                if len(parts) == 4 and parts[0] == 'P' and parts[2].isdigit() and parts[3].isdigit()]
    programs.sort(key=lambda row: (-row[2], row[0], row[1]))
    # 0.13.73 (patch 0007): stat calls on a descriptor (no path to translate), and rtnetlink
    # sockets moved to a high descriptor number or refused one. None from an older PRoot.
    extra = {key: number(key) for key in ('fd_stats', 'moved_netlink_fds', 'failed_netlink_moves')}
    # 0.13.75 (patch 0008): missing path components of Wine's programs replaced by the entry in
    # another letter case, those with no such entry, and directories read for it.
    extra.update({key: number(key) for key in ('casefold_replaced', 'casefold_absent', 'casefold_listed')})
    return {'format': 1, 'valid': True, 'seconds': number('seconds'), 'stops': number('stops'), **extra,
            'columns': ['call_number', 'enter_stops', 'exit_stops'], 'calls': rows[:top],
            'other_stops': sum(row[1] + row[2] for row in rows[top:]),
            'program_columns': ['thread_name', 'call_number', 'stops'], 'programs': programs[:top]}


def require_proot_stop_counts(counts):
    """With the call filter the patched PRoot must also have written its stop counts."""
    if not runtime_host.runtime.proot_ioctl_filter_requested():
        return
    require(isinstance(counts, dict) and counts.get('valid') is True and (counts.get('stops') or 0) > 0
            and counts.get('calls'), 'The call filter was requested but PRoot wrote no stop counts')


def spare_zone_requested():
    """0.13.69: one pre-loaded zone server beside the current zone (needs stock travel and trusted bins' server)."""
    value = os.environ.get('COH_SPARE_ZONE', '')
    require(value in ('', '0', '1'), 'COH_SPARE_ZONE must be empty, 0 or 1')
    return value == '1'


def keep_previous_zone_requested():
    """0.13.82, owner's option: the zone the hero just left stays loaded (needs the spare zone server)."""
    value = os.environ.get('COH_KEEP_PREVIOUS_ZONE', '')
    require(value in ('', '0', '1'), 'COH_KEEP_PREVIOUS_ZONE must be empty, 0 or 1')
    return value == '1'


def mission_probe_requested():
    """0.13.84: CI's two trips are a mission, with the guest's mission maps on (Atlas tree: no zone pack in CI)."""
    value = os.environ.get('COH_MISSION_PROBE', '')
    require(value in ('', '0', '1'), 'COH_MISSION_PROBE must be empty, 0 or 1')
    return value == '1'


def base_probe_requested():
    """0.13.95: CI's two trips are a supergroup base, with the guest's base maps on (Atlas tree, as the mission probe)."""
    value = os.environ.get('COH_BASE_PROBE', '')
    require(value in ('', '0', '1'), 'COH_BASE_PROBE must be empty, 0 or 1')
    return value == '1'


def single_player_probe_requested():
    """0.13.85: both CI sessions run with the Primalist archetype and "Unlock all content" on."""
    value = os.environ.get('COH_SINGLE_PLAYER_PROBE', '')
    require(value in ('', '0', '1'), 'COH_SINGLE_PLAYER_PROBE must be empty, 0 or 1')
    return value == '1'


def single_player_probe_options():
    """The guest switches of the probe; COH_SINGLE_PLAYER_PROBE_PART narrows it to one of the two."""
    part = os.environ.get('COH_SINGLE_PLAYER_PROBE_PART', '') or 'both'
    require(part in ('both', 'unlock', 'primalist'), 'COH_SINGLE_PLAYER_PROBE_PART must be both, unlock or primalist')
    return [name for name, wanted in (('COH_PRIMALIST=1', part != 'unlock'), ('COH_UNLOCK_ALL=1', part != 'primalist'))
            if wanted]


def local_market_requested():
    """14.0.19: the sessions CI runs with the app's "Auction house" option (the DbServer answers the
    auction house itself): the single-player probe's whenever it has "Unlock all content" (the game
    lets an account trade only with it), and the mission probe's (the Test options together, as the
    owner plays).
    14.0.20: the option is on by default in the app, so every session of the game's own zone travel
    runs with it too, as a new install does."""
    return (stock_travel_requested()
            or (single_player_probe_requested() and 'COH_UNLOCK_ALL=1' in single_player_probe_options())
            or mission_probe_requested())


# 14.0.22: the wait before a defeated group comes back, as the app's option gives it (600 seconds, on by default).
RESPAWN_WAIT_SECONDS = 600
RESPAWN_WAIT_OPTION, RESPAWN_WAIT_SWITCH = 'COH_RESPAWN_WAIT=%d' % RESPAWN_WAIT_SECONDS, 'ARMPORT_RESPAWN_WAIT'
VENDOR_POWERS = 110          # 14.0.22: the VIP Vendor's catalogue, with Image of the Well Pet
SOLO_PLAY_OPTIONS = ('COH_SOLO_TASK_FORCES=1', 'COH_TEAMMATES=1', 'COH_TEAMMATES_SELFTEST=1', 'COH_ACCOLADES_SELFTEST=1',
                     RESPAWN_WAIT_OPTION)
SOLO_PLAY_SWITCHES = ('ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_ACCOLADES_SELFTEST',
                      RESPAWN_WAIT_SWITCH)
SOFT_CHECKS_OPTION, SOFT_CHECKS_SWITCH = 'COH_SOFT_SERVER_CHECKS=1', 'ARMPORT_SOFT_DEVASSERT'
# 14.0.22: only the session that makes the hero. Its zone servers try the respawn wait on one of their
# groups, and they give the hero one power that came with the account, which it keeps: the hero is
# saved with it, and the next session's login pass, without this, takes it from a saved hero, as an
# update takes the seventeen from a hero of 14.0.21.
UNEARNED_GIFT_OPTION, UNEARNED_GIFT_SWITCH = 'COH_UNEARNED_GIFT=1', 'ARMPORT_UNEARNED_GIFT'
# The power that session gives (ARMPORT_UNEARNED_SELFTEST_POWER of server patch 0005): the next
# session's login pass takes it, and that session's saved powers differ by exactly this one.
UNEARNED_GIFT_POWER = 'Inherent.Inherent.Event_Ghoul'
FIRST_SESSION_OPTIONS = ('COH_RESPAWN_SELFTEST=1', UNEARNED_GIFT_OPTION)
FIRST_SESSION_SWITCHES = ('ARMPORT_RESPAWN_SELFTEST', UNEARNED_GIFT_SWITCH)
# An option the guest gives its zone servers only with another one.
PROBE_OPTION_NEEDS = {'COH_TEAMMATES_SELFTEST': 'COH_TEAMMATES', 'COH_RESPAWN_SELFTEST': 'COH_RESPAWN_WAIT',
                      'COH_UNEARNED_GIFT': 'COH_ACCOLADES_SELFTEST'}
# 14.0.22, diagnosis only (workflow choices true-plain, true-team, true-trial, true-nogift): the probe
# with some of its options left out of one session, to find which of them a failing session needs
# without another build. Three probe runs of the first 14.0.22 build lost their client at a saved
# hero's entry (52705008836, 52712463827, 52724224853) and nothing on that build could tell the
# options apart. A chain's own stage runs the whole probe ('').
PROBE_VARIANT_ENV = 'COH_PROBE_VARIANT'
PROBE_VARIANTS = {
    '': {'creation': (), 'reopen': ()},
    # The saved hero's session as one without the probe: its login pass takes the given power, nothing else is tried.
    'plain': {'creation': (), 'reopen': ('COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_ACCOLADES_SELFTEST')},
    # ... with task forces and teammates, without the accolade trial.
    'team': {'creation': (), 'reopen': ('COH_ACCOLADES_SELFTEST',)},
    # ... with the accolade trial, without task forces and teammates.
    'trial': {'creation': (), 'reopen': ('COH_SOLO_TASK_FORCES', 'COH_TEAMMATES')},
    # No power is given, so the saved hero's login pass has nothing to take; that session as one without the probe.
    'nogift': {'creation': ('COH_UNEARNED_GIFT',), 'reopen': ('COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_ACCOLADES_SELFTEST')},
}
TEAMMATE_ROLES = ('Tank', 'Melee', 'Ranged', 'Support')


def probe_omissions():
    """The probe's options left out of each session (PROBE_VARIANTS), each with the options that need it."""
    value = os.environ.get(PROBE_VARIANT_ENV, '')
    require(value in PROBE_VARIANTS, PROBE_VARIANT_ENV + ' must be empty or one of ' + ', '.join(sorted(filter(None, PROBE_VARIANTS))))
    result = {}
    for session, names in PROBE_VARIANTS[value].items():
        left_out = set(names)
        left_out.update(option for option, needed in PROBE_OPTION_NEEDS.items() if needed in left_out)
        result[session] = frozenset(left_out)
    return result


def without_options(command, left_out):
    """The command without the environment options named (NAME of NAME=value)."""
    return [word for word in command if not (isinstance(word, str) and '=' in word and word.split('=', 1)[0] in left_out)]


def probe_session_switches(first_login, left_out=()):
    """The zone-server switches a probe session must have been given, and those it must not have."""
    options = SOLO_PLAY_OPTIONS + (FIRST_SESSION_OPTIONS if first_login else ())
    switches = SOLO_PLAY_SWITCHES + (FIRST_SESSION_SWITCHES if first_login else ())
    given = [switch for option, switch in zip(options, switches) if option.split('=', 1)[0] not in left_out]
    return given, sorted(set(SOLO_PLAY_SWITCHES + FIRST_SESSION_SWITCHES) - set(given))


def solo_play_requested():
    """14.0.20: the sessions CI runs with the app's two test options of server patch 0005 (solo task
    forces, teammates) and the teammates' self-test: the single-player probe's, whose hero logs in
    with the VIP Vendor on. The other stages run as a new install does: without the two, and with
    the zone servers surviving their own checks (SOFT_CHECKS_OPTION, on by default in the app).
    14.0.22: the probe's zone servers also try the respawn wait on one of their groups and the
    removal of a power that came with the account; the other stages run with the wait alone
    (RESPAWN_WAIT_OPTION, on by default in the app)."""
    return single_player_probe_requested()


def solo_play_record(report):
    """The guest's record of those switches, wherever the session kept it."""
    if not isinstance(report, dict):
        return None
    record = report.get('solo_play')
    if not isinstance(record, dict):
        record = next((section['solo_play'] for section in (report.get('character_creation'), report.get('character_reopen'))
                       if isinstance(section, dict) and isinstance(section.get('solo_play'), dict)), None)
    return record


def solo_play_lines(report):
    """What the session's zone servers said on their consoles, added up (None: this session kept no zone history)."""
    history = ((report or {}).get('character_zoning') or {}).get('launch_history') if isinstance(report, dict) else None
    rows = history.get('generations') if isinstance(history, dict) else None
    if not isinstance(rows, list) or not rows:
        return None
    total = {'zone_servers': 0, 'teammates_made': 0, 'by_role': {}, 'selftests': [], 'auction_requests_refused': 0, 'last': [],
             'accolade_removals': 0, 'accolade_selftests': [], 'accolade_selftests_after': [], 'accolade_removals_last': [],
             'vendor_pages': [],
             # 14.0.22 (a 14.0.21 report has none of these keys)
             'unearned_removals': 0, 'unearned_selftests': [], 'unearned_selftests_after': [], 'unearned_removals_last': [],
             'unearned_gifts': 0, 'unearned_gifts_given': 0, 'unearned_gifts_last': [],
             'vendor_sweeps': 0, 'respawn_waits': [], 'respawn_selftests': [], 'respawn_held_most': 0}
    for row in rows:
        lines = row.get('solo_play') if isinstance(row, dict) else None
        if not isinstance(lines, dict) or type(lines.get('teammates_made')) is not int:
            continue
        total['zone_servers'] += 1
        total['teammates_made'] += lines['teammates_made']
        for role, count in (lines.get('teammates_made_by_role') or {}).items():
            total['by_role'][role] = total['by_role'].get(role, 0) + count
        total['selftests'] += [test for test in (lines.get('teammate_selftests') or []) if isinstance(test, dict)][:4]
        total['auction_requests_refused'] += lines.get('auction_requests_refused') or 0
        total['last'] = (lines.get('teammates_last') or [])[-4:] or total['last']
        # 14.0.21: the store's accolades (a 14.0.20 report has none of these keys).
        total['accolade_removals'] += lines.get('accolade_removals') or 0
        for key in ('accolade_selftests', 'accolade_selftests_after', 'accolade_removals_last', 'vendor_pages',
                    'unearned_selftests', 'unearned_selftests_after', 'unearned_removals_last', 'unearned_gifts_last',
                    'respawn_selftests'):
            total[key] = (total[key] + [row for row in (lines.get(key) or []) if isinstance(row, dict)][:2])[:4]
        # 14.0.22: powers that came with the account, the vendor's second removal, the respawn wait.
        total['unearned_removals'] += lines.get('unearned_removals') or 0
        total['unearned_gifts'] += lines.get('unearned_gifts') or 0
        total['unearned_gifts_given'] += lines.get('unearned_gifts_given') or 0
        total['vendor_sweeps'] += lines.get('vendor_sweeps') or 0
        if type(lines.get('respawn_wait_seconds')) is int and lines['respawn_wait_seconds'] not in total['respawn_waits']:
            total['respawn_waits'] = (total['respawn_waits'] + [lines['respawn_wait_seconds']])[:4]
        if type(lines.get('respawn_held_most')) is int:
            total['respawn_held_most'] = max(total['respawn_held_most'], lines['respawn_held_most'])
    total['selftests'] = total['selftests'][:8]
    return total


def solo_play_summary(report):
    """Bounded view for one notice: asked for, given, and what the zone servers made."""
    record = solo_play_record(report)
    if not isinstance(record, dict):
        return None
    result = {key: record.get(key) for key in ('supported_by_the_server', 'applied', 'reason', 'solo_task_forces_requested',
                                               'teammates_requested', 'soft_checks_requested', 'teammates_reason', 'error_type',
                                               'respawn_wait_seconds_requested')
              if record.get(key) is not None}
    lines = solo_play_lines(report)
    if lines is not None:
        result['zone_servers'] = lines
    return result


def require_solo_play(report, wanted=False, lines_required=False, first_login=False, left_out=(), saved_with_gift=True):
    """A session CI runs with the probe's options must have given its zone servers all their switches,
    and where it kept its zone servers' consoles (lines_required) the self-test must have recruited
    all four roles for a hero and each must have been made: character_CreateArenaPet with a
    definition of the game data, on the real server, for a real hero.
    first_login: the session in which the hero is made (FIRST_SESSION_OPTIONS). There the hero is
    given a power that came with the account and keeps it; in a later session the login pass must
    have taken it from the saved hero (14.0.22), unless no power was given (saved_with_gift).
    left_out: the options a diagnosis run leaves out of this session (probe_omissions); nothing is
    required of them, and their switches must not have reached a zone server."""
    record = solo_play_record(report)
    if isinstance(record, dict) and record.get('soft_checks_requested') and record.get('supported_by_the_server'):
        # Every session of the zoning flow asks for it, as the app does by default.
        require(SOFT_CHECKS_SWITCH in (record.get('applied') or []),
                'A zone server that knows ARMPORT_SOFT_DEVASSERT was not given it: ' + json.dumps(record)[:300])
    if isinstance(record, dict) and record.get('respawn_wait_seconds_requested') and record.get('supported_by_the_server'):
        # 14.0.22: every session of the zoning flow asks for the wait, as the app does by default; and
        # no zone server that said what it runs with may have said another number.
        require(RESPAWN_WAIT_SWITCH in (record.get('applied') or []),
                'A zone server that knows ARMPORT_RESPAWN_WAIT was not given it: ' + json.dumps(record)[:300])
        said = solo_play_lines(report)
        require(said is None or set(said.get('respawn_waits') or []) <= {record['respawn_wait_seconds_requested']},
                'A zone server ran with another respawn wait than asked for: '
                + json.dumps([record['respawn_wait_seconds_requested'], (said or {}).get('respawn_waits')]))
    if not wanted:
        return record
    left_out = frozenset(left_out)
    given, never = probe_session_switches(first_login, left_out)
    applied = set(record.get('applied') or []) if isinstance(record, dict) else set()
    require(isinstance(record, dict) and record.get('supported_by_the_server') is True
            and set(given) <= applied and not (set(never) & applied),
            'This session was to run with solo task forces and teammates and its zone servers were not given the switches: '
            + json.dumps({key: (record or {}).get(key) for key in ('supported_by_the_server', 'applied', 'reason',
                                                                    'teammates_reason', 'error_type')})[:400]
            + ' expected ' + json.dumps(given) + ' and none of ' + json.dumps(never))
    lines = solo_play_lines(report)
    if lines_required or lines is not None:
        require(isinstance(lines, dict), 'No zone server said anything of the probe: ' + json.dumps(lines)[:200])
        if 'COH_TEAMMATES_SELFTEST' not in left_out:
            require(any(test.get('roster') == 15 for test in lines['selftests']),
                    'No zone server recruited the four teammates for a hero (ARMPORT_TEAMMATE_V1 selftest): ' + json.dumps(lines)[:400])
            require(lines['teammates_made'] >= len(TEAMMATE_ROLES) and set(lines['by_role']) == set(TEAMMATE_ROLES),
                    'The zone servers did not make a teammate of every role: ' + json.dumps(lines)[:400])
        if 'COH_ACCOLADES_SELFTEST' not in left_out:
            # 14.0.21: a hero was given a store accolade as an old version gave it (the badge and its
            # power), and the login pass took both away again, on the real server.
            require(any(test.get('known') and test.get('badge_owned') and test.get('power_owned') and not test.get('earned_owned')
                        for test in lines['accolade_selftests'])
                    and any(row.get('badges', 0) >= 1 and row.get('powers', 0) >= 1 for row in lines['accolade_removals_last'])
                    and lines['accolade_selftests_after']
                    and not any(row.get('badge_owned') or row.get('power_owned') for row in lines['accolade_selftests_after']),
                    'No zone server took a store accolade from a hero (ARMPORT_ACCOLADES_V1): ' + json.dumps(
                        {key: lines[key] for key in ('accolade_removals', 'accolade_selftests', 'accolade_selftests_after',
                                                     'accolade_removals_last')})[:500])
            # 14.0.21: every picture page of the VIP Vendor was built for a hero from the server's own
            # powers: the home page, the teammates' and each list's (at least five lists), each inside the
            # dialog's text and its eleven lines. How many powers have no icon of their own is reported, not required.
            require(any(row.get('built', 0) >= 7 and 0 < row.get('longest', 0) < row.get('room', 0) <= 20000
                        and row.get('powers', 0) >= VENDOR_POWERS and 0 < row.get('responses_most', 0) <= 11
                        for row in lines['vendor_pages']),
                    "No zone server built the VIP Vendor's pages (ARMPORT_VIP_VENDOR_V1 pages): " + json.dumps(lines['vendor_pages'])[:400])
            # 14.0.22: the server knew an inherent costume power, whose condition asks for an account
            # flag this account does not have, for a power that came with the account.
            require(any(test.get('known') and test.get('unearned') for test in lines['unearned_selftests'])
                    and all(test.get('known') and test.get('unearned') for test in lines['unearned_selftests']),
                    'No zone server tried the rule for powers that came with the account (ARMPORT_UNEARNED_V1): ' + json.dumps(
                        {key: lines[key] for key in ('unearned_selftests', 'unearned_selftests_after')})[:500])
            gift = first_login and 'COH_UNEARNED_GIFT' not in left_out
            if gift:
                # The session that makes the hero leaves it holding that power, as a hero of 14.0.21
                # holds the seventeen: given once, held after every login pass, and nothing taken.
                require(lines['unearned_gifts'] >= 1 and lines['unearned_gifts_given'] >= 1 and lines['unearned_gifts_last']
                        and lines['unearned_gifts_last'][-1].get('owned') is True
                        and lines['unearned_removals'] == 0 and not lines['unearned_selftests_after'],
                        "The hero was not left holding CI's power that came with the account (ARMPORT_UNEARNED_V1 gift): "
                        + json.dumps({key: lines[key] for key in ('unearned_gifts', 'unearned_gifts_given', 'unearned_gifts_last',
                                                                  'unearned_removals', 'unearned_selftests_after')})[:400])
            else:
                # Any other session gives nothing, and no hero holds the power right after a login pass.
                require(lines['unearned_gifts'] == 0 and lines['unearned_selftests_after']
                        and not any(row.get('owned') for row in lines['unearned_selftests_after']),
                        'A hero held a power that came with the account after its login pass (ARMPORT_UNEARNED_V1): ' + json.dumps(
                            {key: lines[key] for key in ('unearned_gifts', 'unearned_selftests', 'unearned_selftests_after')})[:500])
        if not first_login and saved_with_gift:
            # The saved hero came with the power, and the login pass took it: on the real server, with
            # the real client playing on. (The pass says so with or without the self-test.)
            require(any(row.get('powers', 0) >= 1 for row in lines['unearned_removals_last'])
                    and ('COH_ACCOLADES_SELFTEST' in left_out or any(test.get('owned') for test in lines['unearned_selftests'])),
                    'No zone server took a power that came with the account from a saved hero (ARMPORT_UNEARNED_V1): ' + json.dumps(
                        {key: lines[key] for key in ('unearned_removals', 'unearned_selftests', 'unearned_removals_last')})[:500])
        if 'COH_RESPAWN_WAIT' not in left_out:
            # 14.0.22: a zone server ran with the wait asked for ...
            require(lines['respawn_waits'] == [RESPAWN_WAIT_SECONDS],
                    'No zone server ran with the respawn wait (ARMPORT_RESPAWN_V1): ' + json.dumps(
                        {key: lines[key] for key in ('respawn_waits', 'respawn_selftests', 'respawn_held_most')})[:400])
        if first_login and 'COH_RESPAWN_SELFTEST' not in left_out:
            # ... and, in the session that makes the hero, the game's own check left a group that was
            # defeated just now alone and made the same group ready once its wait was over.
            require(any(test.get('wait') == RESPAWN_WAIT_SECONDS and test.get('group', -1) >= 0 and test.get('held')
                        and test.get('released') for test in lines['respawn_selftests']),
                    'No zone server held a defeated group for the respawn wait (ARMPORT_RESPAWN_V1): ' + json.dumps(
                        {key: lines[key] for key in ('respawn_waits', 'respawn_selftests', 'respawn_held_most')})[:400])
    return record


def single_player_summary(report):
    """Bounded view of the Primalist content and the account unlock in a session report."""
    result = {key: report.get(key) for key in ('primalist', 'unlock_all', 'client_account_unlock',
                                                'single_player_database')
              if isinstance(report.get(key), dict)}
    if 'single_player_database' in result:
        # Bounded again: this summary is one notice (4 KiB); the report keeps the longer text.
        result['single_player_database'] = {key: (value[:500] if isinstance(value, str) else value)
                                            for key, value in result['single_player_database'].items()}
    content = report.get('single_player_content')
    if isinstance(content, dict):
        result['content'] = {key: content.get(key) for key in ('identity', 'files', 'replaced', 'added')}
    for key in ('character_creation', 'character_reopen'):
        section = report.get(key)
        if not isinstance(section, dict):
            continue
        for name in ('single_player_stale_bins', 'account_unlock'):
            if isinstance(section.get(name), dict):
                result[name] = section[name]
        observation = section.get('map_startup_observation') or report.get('map_startup_observation')
        if isinstance(observation, dict):
            compiled = {str(map_id): row.get('single_player_class_compiled') for map_id, row in observation.items()
                        if isinstance(row, dict) and 'single_player_class_compiled' in row}
            if compiled:
                result['class_compiled'] = compiled
        # Was the kept zone data taken again (and its compiled files with it), or prepared anew?
        trees = {}
        for label, holder in (('atlas', section.get('private_map_data')),
                              ('zones', (report.get('zone_tree_preparation') or section.get('zone_tree_preparation')))):
            cache = holder.get('server_data_cache') if isinstance(holder, dict) else None
            if isinstance(cache, dict):
                trees[label] = {'reused': cache.get('reused'),
                                'reuse_refused': str(cache.get('reuse_refused'))[:120] if cache.get('reuse_refused') else None}
            stale = holder.get('single_player_stale_bins') if isinstance(holder, dict) else None
            if isinstance(stale, dict) and 'single_player_stale_bins' not in result:
                result['single_player_stale_bins'] = stale
        if trees:
            result['kept_data_trees'] = trees
        changes = section.get('unlock_all_changes')
        if changes is not None:
            result['unlock_all_changes'] = changes if not isinstance(changes, (list, dict)) else (
                list(changes)[:24] if isinstance(changes, list) else {str(k): v for k, v in list(changes.items())[:24]})
    return result or None


def local_market_record(report):
    """The guest's record of the DbServer's own auction house (14.0.19), wherever the session kept it."""
    if not isinstance(report, dict):
        return None
    record = report.get('local_market')
    if not isinstance(record, dict):
        record = next((section['local_market'] for section in (report.get('character_creation'), report.get('character_reopen'))
                       if isinstance(section, dict) and isinstance(section.get('local_market'), dict)), None)
    return record


def market_summary(report):
    """Bounded view of that record for one notice: asked for, on, acknowledged, and its console lines by kind."""
    record = local_market_record(report)
    if not isinstance(record, dict) or not record.get('requested'):
        return None
    result = {key: record.get(key) for key in ('requested', 'supported_by_the_dbserver', 'enabled', 'reason', 'acknowledged',
                                              'ready', 'off', 'unlock_all_requested', 'last_prices', 'last_inventory')
              if record.get(key) is not None}
    lines = record.get('lines')
    if isinstance(lines, dict):
        result['lines'] = {str(kind)[:24]: count for kind, count in list(sorted(lines.items()))[:24]}
    for key in ('price_table', 'slots_file'):
        value = record.get(key)
        if isinstance(value, dict):
            result[key] = {name: (item[:16] if isinstance(item, str) and len(item) == 64 else item)
                           for name, item in value.items()}
    return result


def require_local_market(report, wanted=False):
    """A DbServer that was given the market must say that it is on, and must have answered the
    question every client asks at login (auc_loginupdate) at least once. A session CI runs with
    the option (wanted) must have been given it: a guest that leaves it off for any reason (a
    DbServer without the market, a price table that is not the pinned one) fails the stage."""
    record = local_market_record(report)
    if wanted:
        require(isinstance(record, dict) and record.get('enabled') is True,
                'This session was to run with the local market and the guest left it off: '
                + json.dumps({key: (record or {}).get(key) for key in
                              ('requested', 'supported_by_the_dbserver', 'enabled', 'reason')})[:300])
    if isinstance(record, dict) and record.get('enabled'):
        lines = record.get('lines') if isinstance(record.get('lines'), dict) else {}
        require(record.get('acknowledged') is True and isinstance(record.get('ready'), dict) and not record.get('off'),
                'The DbServer was given COH_WINE_DB_LOCAL_MARKET and did not come up with it: '
                + json.dumps({key: record.get(key) for key in ('acknowledged', 'ready', 'off')})[:300])
        require(lines.get('login', 0) >= 1,
                'The local market did not see a login: ' + json.dumps(lines)[:300])
    return record


def power_summary(report):
    """14.0.18: bounded view of what the session did to use less: the DbServer's idle wait, the
    frame cap file, the display server's frames, CPU by program, the kept compiled bins."""
    result = {}
    for key in ('dbserver_idle_wait', 'display_frame_comparison'):
        if isinstance(report.get(key), dict):
            result[key] = report[key]
    zoning = report.get('character_zoning')
    if isinstance(zoning, dict):
        cap = zoning.get('frame_cap')
        if isinstance(cap, dict):
            result['frame_cap'] = {key: cap.get(key) for key in ('client_cap', 'choice', 'written', 'removed',
                'client_applied', 'client_restored', 'waited_for_client', 'reasons', 'error',
                'frame_rate_lines', 'client_maxfps', 'applied_seen_in_frame_rate',
                'released_seen_in_frame_rate', 'lower_cap_let_go', 'current')}
            recent = cap.get('recent')
            if isinstance(recent, list):
                result['frame_cap']['recent'] = recent[-24:]
        if isinstance(zoning.get('compiled_bins_kept'), dict):
            result['compiled_bins_kept_by_tree'] = {str(key)[-24:]: row for key, row in
                                                    list(zoning['compiled_bins_kept'].items())[:8]}
        samples = (zoning.get('program_cpu') or {}).get('samples')
        if isinstance(samples, list) and len(samples) >= 2:
            latest = (zoning.get('program_cpu') or {}).get('latest')
            first, last = samples[0], latest if isinstance(latest, dict) else samples[-1]
            seconds = (last.get('utc_ms', 0) - first.get('utc_ms', 0)) / 1000
            ticks = (last.get('programs') or {}).get('ticks_per_second') or 100
            if seconds > 0:
                percent = {}
                for name, row in (last.get('programs') or {}).items():
                    before = (first.get('programs') or {}).get(name)
                    if isinstance(row, list) and isinstance(before, list):
                        percent[name] = round((row[1] - before[1]) / ticks / seconds * 100, 1)
                result['program_cpu'] = {'seconds': round(seconds, 1), 'samples': len(samples),
                                         'percent_of_one_core': percent, 'processes': {
                                             name: row[0] for name, row in (last.get('programs') or {}).items()
                                             if isinstance(row, list)}}
    for key in ('character_creation', 'character_reopen'):
        section = report.get(key)
        observation = (section or {}).get('map_startup_observation') if isinstance(section, dict) else None
        if isinstance(observation, dict):
            kept = {str(map_id): row.get('single_player_bins_kept') for map_id, row in observation.items()
                    if isinstance(row, dict) and row.get('single_player_bins_kept') is not None}
            if kept:
                result['compiled_bins_kept'] = kept
    return result or None


POSTGRES_PROCESS_LIMIT = 24


def sql_connections_contract(report):
    """The installed DbServer layer's own word on its database connections (14.0.20), or None."""
    for key in ('character_creation', 'character_reopen'):
        section = report.get(key) if isinstance(report, dict) else None
        manual = section.get('manual_atlas_startup') if isinstance(section, dict) else None
        layer = manual.get('external_maps') if isinstance(manual, dict) else None
        if isinstance(layer, dict) and isinstance(layer.get('sql_connections_contract'), dict):
            return layer['sql_connections_contract']
    return None


def require_few_database_processes(report):
    """14.0.20: a DbServer whose layer says it opens four worker connections and one more must not have
    PostgreSQL running a process for each of the stock server's 65. Thor, 2026-12-22: 74 PostgreSQL
    processes for one player. Measured by the session itself (program_cpu, every 30 s): the
    database's own half dozen and one for each connection. Sessions without that record, or with
    another DbServer, are not judged."""
    contract = sql_connections_contract(report)
    samples = (((report or {}).get('character_zoning') or {}).get('program_cpu') or {}).get('samples') if isinstance(report, dict) else None
    counts = [row['programs']['postgres'][0] for row in (samples or [])
              if isinstance(row, dict) and isinstance((row.get('programs') or {}).get('postgres'), list)
              and type(row['programs']['postgres'][0]) is int]
    result = {'contract_workers': (contract or {}).get('workers'), 'samples': len(counts),
              'postgres_processes_most': max(counts) if counts else None}
    if isinstance(contract, dict) and contract.get('workers') == 4 and counts:
        require(max(counts) <= POSTGRES_PROCESS_LIMIT,
                'The DbServer says it opens five database connections and PostgreSQL ran %d processes' % max(counts))
    return result


def require_idle_wait_acknowledged(report):
    """A DbServer that was given its idle wait must have printed that it is on (its own line)."""
    record = report.get('dbserver_idle_wait') if isinstance(report, dict) else None
    if record is None and isinstance(report, dict):
        record = next((section['dbserver_idle_wait'] for section in
                       (report.get('character_creation'), report.get('character_reopen'))
                       if isinstance(section, dict) and isinstance(section.get('dbserver_idle_wait'), dict)), None)
    if isinstance(record, dict) and record.get('milliseconds') is not None:
        require(record.get('acknowledged') is True,
                'The DbServer was given COH_WINE_DB_IDLE_WAIT_MS and did not acknowledge it')
    return record


def serverdata_probe_requested():
    """CI-only probe level: 1 serves scripts.loc, 2 every folder no guest proof reads,
    through a linked shared read-only runtime/serverdata tree. 0 is off."""
    value = os.environ.get('COH_SERVERDATA_PROBE', '')
    require(value in ('', '0', '1', '2'), 'COH_SERVERDATA_PROBE must be empty, 0, 1 or 2')
    return int(value or 0)


def client_audio_requested():
    """Game audio (app default on): the guest plays through the plugin to a protocol sink.

    CI has no audio device; audio_receiver models the Android bridge with a
    real-time playback head. It is not evidence of audible Thor playback.
    """
    value = os.environ.get('COH_CLIENT_AUDIO', '')
    require(value in ('', '0', '1'), 'COH_CLIENT_AUDIO must be empty, 0 or 1')
    return value == '1'


# The guest's cleanup kills the client mid-stream (wineserver -k, then signals),
# so the sink's reply can meet a closed peer. That is teardown, not a protocol fault.
AUDIO_TEARDOWN = re.compile(r'\[Errno (32|104)\]')


def audio_summary(snapshot):
    streams = snapshot['streams']
    teardown = [error for error in snapshot['errors'] if AUDIO_TEARDOWN.match(error)]
    return {'format': 1, 'scope': 'ci_protocol_sink_not_audible_playback', 'streams': len(streams),
            'frames': sum(s['frames'] for s in streams),
            'nonzero_samples': sum(s['nonzero_samples'] for s in streams),
            'stereo_streams': sum(1 for s in streams if s['left_nonzero'] and s['right_nonzero']),
            'starts': sum(s['starts'] for s in streams), 'teardown_disconnects': len(teardown),
            'errors': [error for error in snapshot['errors'] if not AUDIO_TEARDOWN.match(error)]}


def shared_server_requested():
    """App default (on): both zone servers read the shared folders through runtime/serverdata."""
    value = os.environ.get('COH_SHARED_SERVER_DATA', '')
    require(value in ('', '0', '1'), 'COH_SHARED_SERVER_DATA must be empty, 0 or 1')
    return value == '1'


STORY_ARC_COUNTS = re.compile(r'(?m)^(\d+) arcs, (\d+) contacts, (\d+) tasks\b')


def story_arc_counts(text, limit=4):
    """MapServer story arc totals, e.g. Thor 0.13.x Atlas: 470 arcs, 957 contacts, 3528 tasks."""
    return [[int(value) for value in match.groups()] for match in STORY_ARC_COUNTS.finditer(text)][:limit]


EXTERNAL_MAPS_WORKFLOW = stage_app_assets.EXTERNAL_MAPS_WORKFLOW


def external_maps_build_run(run_json, directory):
    """The package comes from one successful run of its own workflow at its own commit."""
    return stage_app_assets.external_maps_build_run(run_json, directory)


def stock_travel_summary(report):
    """Bounded view of the game's own zone travel in the zoning report."""
    zoning = report.get('character_zoning')
    stock = zoning.get('stock_travel') if isinstance(zoning, dict) else None
    if not isinstance(stock, dict):
        return None
    keep = ('map_id', 'tree', 'port', 'evicted', 'ready', 'ready_seconds', 'failure', 'failed_seconds')
    return {'requested': stock.get('requested'), 'enabled': stock.get('enabled'),
            'arrivals': stock.get('arrivals'), 'transfer_wait_observed': stock.get('transfer_wait_observed'),
            'starts': [{key: row.get(key) for key in keep if key in row}
                       for row in stock.get('starts', [])[:6] if isinstance(row, dict)],
            'evictions': [row for row in stock.get('evictions', [])[:4] if isinstance(row, dict)],
            'decisions': [row for row in stock.get('decisions', [])[:6] if isinstance(row, dict)],
            'zone_tree_seconds': (report.get('zone_tree_preparation') or {}).get('elapsed_seconds'),
            # 0.13.84: mission maps (requested, started, refused, ended; in and out).
            'mission_maps': ({key: (value[:4] if isinstance(value, list) else value)
                              for key, value in stock['mission_maps'].items()}
                             if isinstance(stock.get('mission_maps'), dict) else None),
            # Which log route proved readiness, and where the DbServer last placed the hero.
            'ready_route': ((report.get('character_reopen') or {}).get('client_ready_evidence') or {}).get('log_route'),
            'last_samples': [{key: sample.get(key) for key in ('map_id', 'static_map_id', 'connected', 'loaded',
                                                                'in_map_transfer') if key in sample}
                             for sample in ((report.get('character_reopen') or {}).get('character_samples') or [])[-3:]
                             if isinstance(sample, dict)]}


def external_maps_summary(section):
    """Bounded view of the supervisor report and the installed DbServer layer."""
    record = section.get('external_maps')
    if not isinstance(record, dict):
        return None
    summary = {key: record.get(key) for key in ('requested', 'enabled', 'reason', 'dbserver_layer', 'weekly_tf_config')}
    supervisor = record.get('supervisor')
    if isinstance(supervisor, dict):
        summary.update({key: supervisor.get(key) for key in ('acknowledgement_observed', 'stopped', 'counts',
                                                             'session_maps', 'map_starts_executed')})
        requests = supervisor.get('requests') if isinstance(supervisor.get('requests'), list) else []
        summary['requests'] = [{key: item.get(key) for key in ('map_id', 'is_static', 'decision', 'reason',
                                                               'refused_option')}
                               | {'delink_passed': (item.get('delink') or {}).get('passed')}
                               for item in requests[:6] if isinstance(item, dict)]
        anomalies = supervisor.get('anomalies') if isinstance(supervisor.get('anomalies'), list) else []
        summary['anomalies'] = [str(item)[:160] for item in anomalies[:4]]
    manual = section.get('manual_atlas_startup')
    if isinstance(manual, dict):
        summary['manual_atlas_ack'] = manual.get('native_ack_observed')
    return summary


def guest_timing_summary(evidence):
    """Bounded A/B diagnostic (PRoot mode, map startup, preparation phases); never gates."""
    result = {}
    try:
        path = evidence / 'latest-report.json'
        if path.is_file() and path.stat().st_size <= 16 * 1024 * 1024:
            report = json.loads(path.read_text())
            result['proot_mode'] = report.get('proot_mode')
            probe = report.get('armport_proot_ioctl')
            if isinstance(probe, dict):
                result['proot_ioctl'] = {key: probe.get(key) for key in (
                    'reading', 'requested', 'microseconds_per_call', 'getsockopt_stops', 'error_type',
                    'socket_filter_requested', 'socket_stops', 'netlink_descriptor', 'netlink_error_type')
                    if probe.get(key) is not None}
            result['shared_server_data'] = next((section.get('shared_server_data') for section in
                (report.get('character_creation'), report.get('character_reopen'))
                if isinstance(section, dict) and section.get('shared_server_data') is not None),
                report.get('shared_server_data'))
            result['stage_timeline'] = stage_timeline(report)
            result['trusted_bins'] = next((section.get('trusted_bins') for section in
                (report.get('character_creation'), report.get('character_reopen'))
                if isinstance(section, dict) and section.get('trusted_bins') is not None), None)
            zoning = report.get('character_zoning')
            early = ((zoning.get('initial_zone') or {}).get('early_start') if isinstance(zoning, dict) else None)
            if isinstance(early, dict):
                result['early_zone'] = {key: early.get(key) for key in (
                    'requested', 'started', 'reason', 'failure', 'preparation_seconds', 'ready', 'ready_seconds',
                    'ready_before_the_game_asked', 'requested_after_seconds', 'available_memory_mib',
                    'available_memory_mib_at_ready') if early.get(key) is not None}
            spare = zoning.get('spare_zone') if isinstance(zoning, dict) else None
            if isinstance(spare, dict) and spare.get('requested') is True:
                result['spare_zone'] = {'layer_available': spare.get('layer_available'),
                    'waiting_reason': spare.get('waiting_reason'),
                    'starts': [{key: row.get(key) for key in ('ordinal', 'tree', 'warm', 'warm_seconds', 'outcome',
                                'reason', 'map_id', 'loaded_seconds_before_request', 'refused_request',
                                'available_memory_mib', 'available_memory_mib_when_warm') if row.get(key) is not None}
                               for row in (spare.get('starts') or [])[:4]]}
                ahead = spare.get('graphs_checked_ahead')
                if isinstance(ahead, list) and ahead:
                    # 0.13.79, 0.13.80: navigation graphs made ready while the warm spare waited.
                    result['spare_zone']['graphs_checked_ahead'] = [
                        {key: row.get(key) for key in ('map_id', 'status', 'seconds', 'error')
                         if row.get(key) is not None} for row in ahead[:8] if isinstance(row, dict)]
                    result['spare_zone']['graphs_ahead'] = {key: spare.get(key) for key in
                                                            ('graphs_ahead_done', 'graphs_ahead_stopped')}
            result['shared_heap'] = next((section.get('shared_heap') for section in
                (report.get('character_creation'), report.get('character_reopen'))
                if isinstance(section, dict) and section.get('shared_heap') is not None), None)
            result['external_maps'] = next((external_maps_summary(section) for section in
                (report.get('character_creation'), report.get('character_reopen'))
                if isinstance(section, dict) and section.get('external_maps') is not None), None)
            result['stock_travel'] = stock_travel_summary(report)
            result['single_player'] = single_player_summary(report)
            result['power'] = power_summary(report)
            result['market'] = market_summary(report)      # 14.0.19
            result['solo_play'] = solo_play_summary(report)    # 14.0.20
            for key in ('character_creation', 'character_reopen'):
                section = report.get(key)
                if not isinstance(section, dict):
                    continue
                rows = [row for row in section.get('map_startup_timing', []) if isinstance(row, dict)][:4]
                observed = section.get('map_startup_observation')
                caches = section.get('prepared_server_caches')
                result[key] = {'map_startup': [{name: row.get(name) for name in TIMING_FIELDS} for row in rows],
                               'preparation_phase_seconds': section.get('server_preparation_phase_seconds'),
                               'prepared_server_caches': {name: (str(caches.get(name))[:200] if name == 'reason'
                                   else caches.get(name)) for name in ('status', 'reason', 'installed_files',
                                   'preserved_existing_files')} if isinstance(caches, dict) else None,
                               'native_bin_writes': {map_id: (value or {}).get('native_bin_writes')
                                   for map_id, value in list(observed.items())[:4]}
                                   if isinstance(observed, dict) else None}
        path = evidence / 'report.zip'
        if path.is_file():
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
                # The ARM64 client writes its phase lines to armport_stdio.txt.
                for client in ('client-evidence/armport_stdio.txt', 'client-evidence/client-console.log'):
                    if client in names and archive.getinfo(client).file_size <= 16 * 1024 * 1024:
                        lines = client_folder_cache(archive.read(client).decode('utf-8', errors='replace'))
                        if lines:
                            result['client_folder_cache'] = lines
                            break
                member = 'client-evidence/armport_stdio.txt'
                if member in names and archive.getinfo(member).file_size <= 16 * 1024 * 1024:
                    stdio = archive.read(member).decode('utf-8', errors='replace')
                    result['client_sound_scripts'] = client_sound_scripts(stdio)
                    result['client_logout_keys'] = client_logout_keys(stdio)
                    result['client_zone_loads'] = client_zone_loads(stdio)
                    result['client_frame_caps'] = client_frame_caps(stdio)
                    result['client_stuck'] = client_stuck(stdio)     # 14.0.22
                member = 'client-evidence/character-atlas-console.txt'
                if member in names and archive.getinfo(member).file_size <= 16 * 1024 * 1024:
                    console = archive.read(member).decode('utf-8', errors='replace')
                    result['atlas_mapserver_phases'] = mapserver_phases.summary(console, top=6)
                    result['story_arc_counts'] = story_arc_counts(console)
                result['zone_server_loads'] = zone_server_loads(archive, names)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as error:
        result['evidence_read_error'] = str(error)[:300]
    return result


def timing_notices(timings, proot_seccomp, trusted_bins):
    """Per session: a timings notice, then detail notices (stage timeline and client
    folder-cache phases; rewritten bins; zone servers: shared heap decision and
    on-demand map requests). Each stays under the 4 KiB annotation limit."""
    lines = []
    for name, original in timings.items():
        summary, writes = {}, {}
        detail = {key: original[key] for key in ('stage_timeline', 'client_folder_cache', 'client_sound_scripts',
                                                 'client_logout_keys') if original.get(key)}
        servers = {key: original[key] for key in ('shared_heap', 'external_maps', 'stock_travel')
                   if original.get(key)}
        single_player = original.get('single_player')
        power = original.get('power')
        market = original.get('market')
        solo_play = original.get('solo_play')
        frame_caps = original.get('client_frame_caps')
        stuck = original.get('client_stuck')
        loads = original.get('client_zone_loads')
        zone_loads = original.get('zone_server_loads')
        for key, value in original.items():
            if key in detail or key in servers or key in ('client_zone_loads', 'zone_server_loads', 'single_player', 'power',
                                                          'client_frame_caps', 'market', 'solo_play', 'client_stuck'):
                continue
            if key in ('character_creation', 'character_reopen') and isinstance(value, dict):
                value = dict(value)
                writes[key] = value.pop('native_bin_writes', None)
            summary[key] = value
        lines.append(ci_notice(dict(summary, session=name, proot_seccomp=proot_seccomp, trusted_bins_requested=trusted_bins))
                     .replace('interactive result', 'guest timings ' + name, 1))
        if any(value for value in writes.values()):
            lines.append(ci_notice({'session': name, 'native_bin_writes': writes})
                         .replace('interactive result', 'bin writes ' + name, 1))
        if detail:
            lines.append(ci_notice(dict(detail, session=name))
                         .replace('interactive result', 'startup detail ' + name, 1))
        if servers:
            lines.append(ci_notice(dict(servers, session=name))
                         .replace('interactive result', 'zone servers ' + name, 1))
        if single_player:
            # Its own notice: beside the zone server fields it was cut off at the 4 KiB limit.
            lines.append(ci_notice({'session': name, 'single_player': single_player})
                         .replace('interactive result', 'single player ' + name, 1))
        if power:
            lines.append(ci_notice({'session': name, 'power': power})
                         .replace('interactive result', 'power ' + name, 1))
        if market:
            lines.append(ci_notice({'session': name, 'market': market})
                         .replace('interactive result', 'local market ' + name, 1))
        if solo_play and (solo_play.get('applied') or solo_play.get('zone_servers')):
            # 14.0.20: the three test switches and what the zone servers made (teammates, refused auction requests).
            lines.append(ci_notice({'session': name, 'solo_play': solo_play})
                         .replace('interactive result', 'solo play ' + name, 1))
        if frame_caps:
            # Its own notice (the power notice is near the 4 KiB limit with the writer's record).
            lines.append(ci_notice({'session': name, 'client_frame_caps': frame_caps})
                         .replace('interactive result', 'client frame caps ' + name, 1))
        if stuck and (stuck.get('asked') or stuck.get('episodes')):
            # 14.0.22: frames that did not end for ten seconds, with the timer marks the main thread was inside.
            lines.append(ci_notice({'session': name, 'client_stuck': stuck})
                         .replace('interactive result', 'client stuck ' + name, 1))
        if loads:
            lines.append(ci_notice({'session': name, 'client_zone_loads': loads})
                         .replace('interactive result', 'client zone loads ' + name, 1))
        if zone_loads:
            lines.append(ci_notice({'session': name, 'zone_server_loads': zone_loads})
                         .replace('interactive result', 'zone server loads ' + name, 1))
    return lines


def ci_notice(result):
    text = json.dumps(result, separators=(',', ':'))
    text = text.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
    return '::notice title=ArmPort M4 interactive result::' + text


def run_session(command, work, evidence, proot, session, runtime_manifest, client_manifest,
                deadline, reopening=False, second_hero=False, heroes=1, custom=None, powers_taken=()):
    evidence.mkdir(parents=True)
    isolated, environment, expected_network = runtime_host.runtime.isolate_command(
        command, evidence=evidence, proot=proot, work=work)
    process = observer = failure = report = sampler = None
    (work / STOP_COUNTS_NAME).unlink(missing_ok=True)
    with (evidence / 'host-client.log').open('w') as log:
        try:
            process = subprocess.Popen(isolated, env=environment, stdout=log,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            if trap_sampler.requested():
                # 0.13.69, CI only: which guest tasks wait on PRoot and at which system call.
                # Read as root where CI allows it: Wine's own processes are not below this one.
                sampler = trap_sampler.start(process.pid, 'reopen' if reopening else 'creation',
                                             work / 'trap-sampler.stop')
            endpoint = work / 'socket/view.sock'
            while not endpoint.exists():
                require(process.poll() is None and time.monotonic() < deadline,
                        'ARM64 guest exited or timed out before its private display')
                time.sleep(.1)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(90)
                connection.connect(str(endpoint))
                travel = reopening and stock_travel_requested()
                observer = character.observe_rfb(connection, session, process, deadline, evidence,
                    evidence / 'host-client.log', work / 'state/interaction-finish.json',
                    custom[0] if custom is not None else SecondHeroInteraction if second_hero else
                    (reopen.StockTravelReopenInteraction if travel else reopen.ReopenInteraction)
                    if reopening else PrimalistCharacterInteraction if primalist_creation_requested()
                    else ArmPortCharacterInteraction,
                    custom[1] if custom is not None else None if second_hero else
                    (reopen.StockTravelReopenEvents if travel else reopen.ReopenEvents) if reopening else None)
            require(observer.get('failure') is None, observer.get('failure') or 'ARM64 RFB observer failed')
            require(process.wait(timeout=max(1, deadline - time.monotonic())) == 0,
                    'ARM64 interactive guest exited unsuccessfully')
            report = json.loads((work / 'state/latest-report.json').read_text())
            if isinstance(report.get('python_call_profile'), dict):
                print('PYTHON_CALL_PROFILE_V1 ' + json.dumps(dict(report['python_call_profile'],
                      session='reopen' if reopening else 'creation'), separators=(',', ':')), flush=True)
            print('ARMPORT_GRAPHICS_PROFILE_V1 ' + json.dumps(dict(
                report.get('armport_graphics_profile') if isinstance(report.get('armport_graphics_profile'), dict)
                else {'requested': None}, session='reopen' if reopening else 'creation'), separators=(',', ':'))[:400],
                flush=True)
            print(launch_receipts_line(report, 'reopen' if reopening else 'creation'), flush=True)
            print(thread_waits_line(report, 'reopen' if reopening else 'creation'), flush=True)
            print(start_options_line(report, 'reopen' if reopening else 'creation'), flush=True)
            projected = legacy_report(report, runtime_manifest, client_manifest)
            checked_manifest = validation_manifest(report, runtime_manifest)
            require(time.monotonic() <= deadline, 'ARM64 interactive host deadline exceeded')
            if not second_hero and custom is None:
                hero_class_check(report, 'character_reopen' if reopening else 'character_creation')
            if second_hero or custom is not None:
                # The script is a creation's inside a reopen session: neither session's fixed
                # report shape applies; heroes_probe_validate reads the guest's own proof.
                require(not endpoint.exists(), 'Private display survived guest cleanup')
                return report
            if reopening:
                finish_request = observer.get('interaction_script', {}).get('finish_request')
                require(finish_request is not None, 'Missing host explicit-finish request')
                # powers_taken (14.0.22): what this session's server was to take from the saved hero.
                reopen.validate_report(projected, session, checked_manifest, finish_request=finish_request,
                                       heroes=heroes, powers_taken=powers_taken)
            else:
                character.validate_report(projected, session, checked_manifest)
            if not reopening:
                reopen.validate_world_supplement(projected, checked_manifest)
            if reopening:
                reopen.validate_observer(observer, report, reopen.StockTravelReopenInteraction
                                         if stock_travel_requested() else reopen.ReopenInteraction)
                if stock_travel_requested():
                    print(travel_input_line(observer, 'reopen'), flush=True)
                require_early_zone_decision(report)
                require_mission_navigation(report)
                require_finished_mission(report)
                for name in ('check_screen_size_dialog-ocr-01.png', 'verify_screen_size_dialog_gone-ocr-01.png'):
                    for line in failure_frame_lines(evidence, name=name):
                        print(line, flush=True)
                require_controller_probe(report, observer)
                require_relog_probe(report, observer)
            else:
                armport_validate_observer(observer, report, PrimalistCharacterInteraction
                                          if primalist_creation_requested() else None)
            require_proot_ioctl_filter(report)
            require_proot_stop_counts(proot_stop_counts(work))
            require(not endpoint.exists(), 'Private display survived guest cleanup')
            runtime_host.runtime.validate_network_receipt(
                json.loads((evidence / 'network-isolation.json').read_text()), expected_network)
        except Exception as error:
            failure = {'type': type(error).__name__, 'message': str(error)}
            raise
        finally:
            sampled = sampler.finish() if sampler is not None else None
            cleanup = character.stop_guest(process, work / 'state')
            counts = proot_stop_counts(work)
            if counts is not None:
                print(STOP_COUNTS_MARK + json.dumps(dict(counts, session='reopen' if reopening else 'creation'),
                                                    separators=(',', ':')), flush=True)
            exported = character.export_guest_evidence(work / 'state', evidence, session)
            (evidence / 'host-session-report.json').write_text(json.dumps({
                'scope': 'arm64_app_guest_reopen' if reopening else 'arm64_app_guest_creation',
                'session_id': session, 'passed': failure is None, 'failure': failure,
                'external_observer': observer, 'host_cleanup': cleanup, 'trap_sampler': sampled,
                'proot_stop_counts': counts,
                'guest_evidence_export': exported, 'guest_failure': guest_failure_summary(evidence)}, indent=2) + '\n')
            costume = creator_costume_line(observer)
            if costume:
                print(costume, flush=True)
            for line in primalist_frame_lines(evidence, observer):
                print(line, flush=True)
            if failure is not None:
                detail = failure_detail(evidence, work, observer)
                (evidence / 'failure-detail.json').write_text(json.dumps(detail, indent=2) + '\n')
                # Wide fields first, as plain lines: a notice is cut at 4096 characters.
                wide = {key: detail.pop(key) for key in ('dbserver_first_sql_error', 'creator_screen_words')
                        if key in detail}
                if wide:
                    print('ARMPORT_FAILURE_WIDE_V1 ' + json.dumps(wide, separators=(',', ':')), flush=True)
                for key in ('client_stdio_history', 'atlas_console_history', 'client_dialog_texts',
                            'client_slow_windows', 'client_stdio_before_lost',        # 14.0.22: these and the next
                            'client_stuck', 'client_stdio_in_slow_windows'):
                    if key in detail:
                        print('ARMPORT_FAILURE_HISTORY_V1 ' + json.dumps({key: detail.pop(key)}, separators=(',', ':')),
                              flush=True)
                for line in failure_frame_lines(evidence):
                    print(line, flush=True)
                print(ci_notice(dict(detail, session='reopen' if reopening else 'creation'))
                      .replace('interactive result', 'failure detail', 1), flush=True)
                if stock_travel_requested():
                    for index, part in enumerate(zone_diagnostics(evidence), 1):
                        print(ci_notice(part).replace('interactive result', 'zone diagnostics %d' % index, 1),
                              flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('apk', 'build-report', 'armport', 'archive', 'proot', 'work', 'evidence'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--repository-commit', required=True)
    parser.add_argument('--server-archive', type=Path)
    parser.add_argument('--server-run-id', type=int)
    parser.add_argument('--baseline-root', type=Path)
    parser.add_argument('--external-maps-dbserver', type=Path,
                        help='armport-external-maps-dbserver package: added to the CI donor and enabled')
    parser.add_argument('--external-maps-run-json', type=Path,
                        help='GitHub API record of the run that built --external-maps-dbserver')
    parser.add_argument('--navigation-maps', type=Path,
                        help='A pack run\'s coh-navigation-maps artifact (descriptor and build report)')
    parser.add_argument('--navigation-maps-run-json', type=Path, help='GitHub API record of that pack run')
    parser.add_argument('--navigation-parts', type=Path,
                        help='Folder of that pack\'s mission part ZIP(s); their objects are bound for the guest')
    args = parser.parse_args()
    require((args.navigation_maps is None) == (args.navigation_maps_run_json is None) == (args.navigation_parts is None),
            'Navigation map descriptor, pack run and parts must be provided together')
    require((args.server_archive is None) == (args.server_run_id is None) == (args.baseline_root is None),
            'Server archive, exact build run and pinned baseline must be provided together')
    require((args.external_maps_dbserver is None) == (args.external_maps_run_json is None),
            'External map DbServer package and its build run must be provided together')
    if args.external_maps_dbserver is not None:
        external_maps_build_run(args.external_maps_run_json, args.external_maps_dbserver)
    for name, value in vars(args).items():
        if isinstance(value, Path): setattr(args, name, value.resolve())
    baseline = server_pipeline.native.baseline_root(args.baseline_root) if args.server_archive else ROOT
    require(platform.machine().lower() in ('aarch64', 'arm64'), 'Native ARM64 runner required')
    require(shutil.which('tesseract') is not None, 'Existing RFB driver requires tesseract')
    require(not args.work.exists() and not args.evidence.exists(), 'Fresh private work/evidence required')
    args.work.mkdir(mode=0o700)
    args.evidence.mkdir(parents=True)
    result = {'scope': 'arm64_app_guest_creation_and_reopen', 'passed': False,
              'm4_complete': False, 'apk_built': False, 'android_surface_validated': False,
              'repository_commit': args.repository_commit}
    started = time.monotonic()
    receiver = None
    try:
        donor = args.work / 'donor-assets'
        result['donor'] = retained_assets.extract(args.apk, args.build_report, donor)
        assets = args.work / 'armport-assets'
        result['armport_client'] = stage_app_assets.stage(donor / 'runtime', args.armport,
            assets, args.repository_commit, server_archive=args.server_archive,
            server_variant='retained_progress' if args.server_archive else None,
            server_run_id=args.server_run_id, upstream_root=baseline,
            dbserver=args.external_maps_dbserver, dbserver_ci_runtime=args.external_maps_dbserver is not None,
            navigation=((args.navigation_maps, args.navigation_maps_run_json) if args.navigation_maps else None),
            zoning=stock_travel_requested())
        def staged_manifests(assets):
            """The staged folder's manifests with the host's own records added."""
            runtime_manifest = json.loads((assets / 'runtime-manifest.json').read_text())
            client_manifest = json.loads((assets / 'client-manifest.json').read_text())
            if args.server_archive:
                binding = json.loads((assets / 'armport-server-metrics-binding.json').read_text())
                runtime_manifest['armport_server_metrics_build'] = json.loads(binding['build_manifest_utf8'])
            # stage() verified this archive against the retained donor's exact hash.
            with zipfile.ZipFile(assets / 'client-runtime.zip') as archive:
                native = json.loads(archive.read('client-package.json'))
            runtime_manifest['armport_server_native_closure'] = {
                key: native[key] for key in ('source_commit', 'data_commit', 'files')}
            world_tool = character.host.assets_tool.world_tools()
            world = json.loads((assets / world_tool.MANIFEST).read_text())
            runtime_manifest['armport_world_manifest'] = world
            runtime_manifest['armport_world_contract'] = dict(
                scope=world['scope'], manifest_pin=runtime_manifest['files'][world_tool.MANIFEST],
                archive_pin=runtime_manifest['files'][world_tool.ARCHIVE],
                file_count=world['file_count'], payload_bytes=world['payload_bytes'],
                files_sha256=hashlib.sha256(json.dumps(world['files'], sort_keys=True,
                    separators=(',', ':')).encode()).hexdigest())
            return runtime_manifest, client_manifest
        runtime_manifest, client_manifest = staged_manifests(assets)
        if args.external_maps_dbserver is not None:
            result['external_maps_dbserver'] = runtime_manifest[stage_app_assets.EXTERNAL_MAPS_KEY]
        if args.server_archive:
            result['armport_server_metrics'] = runtime_manifest['armport_server_metrics']
        first_manifests, earlier_assets, update_identities = (runtime_manifest, client_manifest), None, None
        if update_probe_requested():
            require(primalist_creation_requested() and shared_server_requested(),
                    'The update probe needs the Primalist probe and the shared server data')
            update_identities = earlier_content_folder(args.work / 'earlier-content')
            earlier_assets = args.work / 'armport-assets-earlier'
            stage_app_assets.stage(donor / 'runtime', args.armport,
                earlier_assets, args.repository_commit, server_archive=args.server_archive,
                server_variant='retained_progress' if args.server_archive else None,
                server_run_id=args.server_run_id, upstream_root=baseline,
                dbserver=args.external_maps_dbserver, dbserver_ci_runtime=args.external_maps_dbserver is not None,
                zoning=stock_travel_requested(), content_root=args.work / 'earlier-content')
            first_manifests = staged_manifests(earlier_assets)
        # The imported data uses the existing Java importer and exact donor contract.
        data = character.host.import_game_data(donor / 'atlas', args.archive, args.work, args.evidence)
        first, second = secrets.token_hex(16), secrets.token_hex(16)
        require(first != second, 'Distinct session identities required')
        command, _ = character.make_command(args.work, assets, args.proot, first, data, 900)
        if client_audio_requested():
            # The guest's /presentation-socket is work/socket (0700, created above).
            receiver = audio_receiver.Receiver(args.work / 'socket/audio.sock')
            command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_AUDIO=1')
            command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_AUDIO_SOCKET=/presentation-socket/audio.sock')
        command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_ARCH=arm64')
        command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_GRAPHICS_PROFILE=standard')
        if runtime_host.runtime.proot_seccomp_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_PROOT_FAST_MODE=1')
        if runtime_host.runtime.proot_ioctl_filter_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_PROOT_IOCTL_FILTER=1')
            command.insert(command.index('/usr/bin/python3'), 'COH_PROOT_SOCKET_FILTER=1')
        if trap_sampler.requested():        # the same CI input also counts the supervisor's own calls
            command.insert(command.index('/usr/bin/python3'), 'COH_CALL_PROFILE=1')
        if trusted_bins_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_TRUSTED_BINS=1')
        if shared_heap_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_SHARED_HEAP=1')
        if server_emulation_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_SERVER_EMULATION=' + server_emulation_requested())
        if defer_zone_loads_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_DEFER_ZONE_LOADS=1')
        if client_library_bounds_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_LIBRARY_BOUNDS=1')
        if client_group_bins_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_CLIENT_GROUP_BINS=1')
        if args.external_maps_dbserver is not None:
            # The supervisor observes the DbServer's map requests and delinks
            # the ones this flow does not start itself (milestone 1).
            command.insert(command.index('/usr/bin/python3'), 'COH_EXTERNAL_MAPS=1')
        if stock_travel_requested():
            require(args.external_maps_dbserver is not None, 'Stock travel needs the external-maps DbServer')
            command.insert(command.index('/usr/bin/python3'), 'COH_STOCK_TRAVEL=1')
            # 14.0.4: as the app (ClientRuntime): another saved hero may enter from the character list
            # and the session follows it (client patch 0147, character_zoning.switch_hero).
            command.insert(command.index('/usr/bin/python3'), 'COH_HERO_SWITCH=1')
            # 14.0.7: the server tries the VIP Vendor's take and give back at a hero's first login.
            command.insert(command.index('/usr/bin/python3'), 'COH_VENDOR_SELFTEST=1')
            # 14.0.18: as the app by default: the DbServer waits for the network while nothing is
            # pending (only a DbServer whose layer names the variable is given it; see
            # require_idle_wait_acknowledged). Every trip of this session runs with it.
            command.insert(command.index('/usr/bin/python3'), 'COH_SERVER_IDLE_REST=1')
            # 14.0.20: as the app by default: a zone server reports a failed development check and goes
            # on (only a server whose build names the switch is given it; require_solo_play).
            command.insert(command.index('/usr/bin/python3'), SOFT_CHECKS_OPTION)
            # 14.0.22: as the app by default: a defeated group stays away ten minutes (the probe of
            # SOLO_PLAY_OPTIONS brings the option itself; its first session has the zone servers' self-test).
            if not solo_play_requested():
                command.insert(command.index('/usr/bin/python3'), RESPAWN_WAIT_OPTION)
            # 14.0.18: the client's frame cap file with the real client. CI's client runs at 10 FPS
            # (software), below which the app's holds (40, 10, 10) never are; so CI asks for 9 as the
            # player's cap and 8 while a zone loads: written, applied by the client, taken away,
            # restored, written again. The counts are in the "power" notice (frame_cap).
            command.insert(command.index('/usr/bin/python3'), 'COH_FRAME_CAP=9')
            command.insert(command.index('/usr/bin/python3'), 'COH_TRIP_FPS_CAP=8')
        if early_zone_requested():
            require(stock_travel_requested(), "The early zone start needs the game's own zone travel")
            command.insert(command.index('/usr/bin/python3'), 'COH_EARLY_ZONE=1')
        if spare_zone_requested():
            require(stock_travel_requested(), "The spare zone server needs the game's own zone travel")
            command.insert(command.index('/usr/bin/python3'), 'COH_SPARE_ZONE=1')
        if keep_previous_zone_requested():
            require(spare_zone_requested(), 'Keeping the previous zone needs the spare zone server')
            command.insert(command.index('/usr/bin/python3'), 'COH_KEEP_PREVIOUS_ZONE=1')
        if mission_probe_requested():
            require(stock_travel_requested(), "The mission probe needs the game's own zone travel")
            command.insert(command.index('/usr/bin/python3'), 'COH_MISSION_MAPS=1')
            command.insert(command.index('/usr/bin/python3'), 'COH_MISSION_MAPS_TREE=atlas')
        if args.navigation_parts is not None:
            # As the app does for an imported pack (ClientRuntime): the objects, read-only, and their place.
            result['navigation_maps'] = navigation_objects(args.navigation_maps, args.navigation_parts,
                                                           args.work / 'navigation-objects')
            command[command.index('-w'):command.index('-w')] = ['-b', str(args.work / 'navigation-objects') + ':/opt/coh-navigation']
            command.insert(command.index('/usr/bin/python3'), 'COH_NAVIGATION_MAPS=/opt/coh-navigation')
            os.environ[NAVIGATION_PROBE_ENV] = '1'
        if base_probe_requested():
            require(stock_travel_requested() and not mission_probe_requested(),
                    "The base probe needs the game's own zone travel and cannot run with the mission probe")
            command.insert(command.index('/usr/bin/python3'), 'COH_SUPERGROUP_BASES=1')
            command.insert(command.index('/usr/bin/python3'), 'COH_MISSION_MAPS_TREE=atlas')
        if single_player_probe_requested():
            for option in single_player_probe_options():
                command.insert(command.index('/usr/bin/python3'), option)
        if local_market_requested():
            require(args.external_maps_dbserver is not None, 'The local market needs the external-maps DbServer')
            command.insert(command.index('/usr/bin/python3'), 'COH_LOCAL_MARKET=1')
        if solo_play_requested():
            # 14.0.20: as the app's three test options, and the zone servers' teammate self-test.
            for option in SOLO_PLAY_OPTIONS:
                command.insert(command.index('/usr/bin/python3'), option)
        if reopen.probe_requested(reopen.CONTROLLER_PROBE_ENV):
            # As the app's "ConsolePort-style controller" option: the client writes its state file.
            command.insert(command.index('/usr/bin/python3'), 'COH_CONSOLEPORT=1')
            # 14.0.1 (patch 0144): as the app with its default scheme: binds and the stick look at the hero's entry.
            command.insert(command.index('/usr/bin/python3'), 'COH_CONSOLEPORT_LOOK=%d' % reopen.LOOK_SPEED)
        if shared_server_requested():
            command.insert(command.index('/usr/bin/python3'), 'COH_SHARED_SERVER_DATA=1')
        if serverdata_probe_requested():
            command.insert(command.index('/usr/bin/python3'),
                           'COH_SERVERDATA_PROBE=' + str(serverdata_probe_requested()))
        for option in BOTH_SESSION_OPTIONS:
            command.insert(command.index('/usr/bin/python3'), option)
        deadline = time.monotonic() + character.OVERALL_SECONDS
        first_command = list(command)
        left_out = probe_omissions()
        if solo_play_requested():
            # 14.0.22: only this session tries the respawn wait on a group, and its hero is saved
            # holding one power that came with the account (FIRST_SESSION_OPTIONS).
            for option in FIRST_SESSION_OPTIONS:
                first_command.insert(first_command.index('/usr/bin/python3'), option)
            first_command = without_options(first_command, left_out['creation'])
            if any(left_out.values()):
                result['probe_left_out'] = {session: sorted(names) for session, names in left_out.items()}
        else:
            require(not any(left_out.values()), PROBE_VARIANT_ENV + ' needs the single-player probe')
        if 'creation' in start_options_sessions():
            for option in START_OPTIONS:
                first_command.insert(first_command.index('/usr/bin/python3'), option)
        exchanged = None
        if earlier_assets is not None:
            # The first session's guest sees the earlier app's content archive and the manifest that
            # pins it, in the same folder; every other file is the one the reopen will see.
            exchanged = exchange_staged_files(assets, earlier_assets)
            print('ARMPORT_UPDATE_FILES_V1 ' + json.dumps(exchanged[:16], separators=(',', ':')), flush=True)
            require({stage_app_assets.SINGLE_PLAYER_ARCHIVE, 'runtime-manifest.json'} <= set(exchanged)
                    and len(exchanged) <= 8, 'Update probe: the staged folders differ in other files than the content')
        created = run_session(first_command, args.work, args.evidence / 'creation', args.proot,
                              first, first_manifests[0], first_manifests[1], deadline)
        idle_wait = {'creation': require_idle_wait_acknowledged(created)}       # 14.0.18
        require_local_market(created, local_market_requested())                 # 14.0.19
        require_solo_play(created, solo_play_requested(), first_login=True, left_out=left_out['creation'])    # 14.0.20
        database = {'creation': require_few_database_processes(created)}
        if earlier_assets is not None:
            require(exchange_staged_files(assets, earlier_assets) == exchanged,
                    'Update probe: the staged folders changed during the first session')
        screens = None
        if screen_launch_requested() and not heroes_probe_requested():
            # 14.0.2: the two launches at another screen size come here, right after the session that
            # saved the hero: nothing in the long reopen session can keep them from running.
            screens, stopped = screen_launches(command, first, first, args)
            result.update(screens)
            if stopped is not None:
                set_stopped_launch_aside(args.work / 'state', stopped)
        before = reopen.persistent_profile_identity(args.work)
        if screens is None:
            reopen.archive_completed_reports(args.work / 'state', first)
        reopen.reset_session_requests(args.work / 'state')
        next_command = reopen.reopen_command(command, first, second)
        if solo_play_requested():
            next_command = without_options(next_command, left_out['reopen'])
        # 0.13.73 (ArmPort patch 0129): the reopen session, the one the phone plays, runs with the
        # app's default graphics profile for the ARM64 client; creation keeps `standard`.
        next_command.insert(next_command.index('/usr/bin/python3'), 'COH_ARMPORT_GRAPHICS_PROFILE=effects_off')
        if 'reopen' in start_options_sessions():
            for option in START_OPTIONS:
                next_command.insert(next_command.index('/usr/bin/python3'), option)
        if stock_travel_requested():
            # The device's reopen: the zoning flow with the supervisor's start policy.
            next_command.insert(next_command.index('/opt/coh/character_reopen_diagnostic.py') + 1, '--zoning')
        # 14.0.22: the probe's hero was saved holding one power that came with the account (unless a
        # diagnosis run left the gift out), and this session's login pass takes it: its saved powers
        # are the baseline's without that one (reopen.require_powers_taken).
        saved_with_gift = solo_play_requested() and not ({'COH_UNEARNED_GIFT', 'COH_ACCOLADES_SELFTEST'} & left_out['creation'])
        reopened = run_session(next_command, args.work, args.evidence / 'reopen', args.proot,
                               second, runtime_manifest, client_manifest, deadline, reopening=True,
                               powers_taken=(UNEARNED_GIFT_POWER,) if saved_with_gift else ())
        idle_wait['reopen'] = require_idle_wait_acknowledged(reopened)
        require_local_market(reopened, local_market_requested())
        require_solo_play(reopened, solo_play_requested(), lines_required=stock_travel_requested(), left_out=left_out['reopen'],
                          saved_with_gift=saved_with_gift)
        database['reopen'] = require_few_database_processes(reopened)
        if any(row.get('samples') for row in database.values()):
            result['database_processes'] = database
        if any(idle_wait.values()):
            result['dbserver_idle_wait'] = idle_wait
        after = reopen.persistent_profile_identity(args.work)
        reopen.validate_continuity(created, reopened, before, after)
        if update_identities is not None:
            result['update_probe'] = update_probe_validate(created, reopened, update_identities)
        if heroes_probe_requested():
            require(stock_travel_requested(), "The heroes probe needs the game's own zone travel")
            first_hero = character.CHARACTER
            previous, summary = second, {}
            # Two more sessions: their own bound (the job's timeout covers all four).
            deadline = time.monotonic() + HEROES_PROBE_SECONDS
            account = account_probe_requested()
            for label, made in (('second-hero', True), ('delete-hero' if account else 'first-hero', False)):
                session = secrets.token_hex(16)
                reopen.archive_completed_reports(args.work / 'state', previous)
                reopen.reset_session_requests(args.work / 'state')
                probe_command = reopen.reopen_command(command, first, session)
                probe_command.insert(probe_command.index('/usr/bin/python3'), 'COH_ARMPORT_GRAPHICS_PROFILE=effects_off')
                probe_command.insert(probe_command.index('/opt/coh/character_reopen_diagnostic.py') + 1, '--zoning')
                if account:
                    # The launcher login where the script types one; quick login where it types none.
                    for setting in (probe_login_settings() if made else ['COH_QUICK_LOGIN=1']):
                        probe_command.insert(probe_command.index('/usr/bin/python3'), setting)
                # The driver's checks follow one name: the new hero's while it is made.
                character.CHARACTER = SECOND_HERO if made else first_hero
                SecondHeroInteraction.FIRST_HERO = first_hero
                # 14.0.4, with the relog probe ("switch"): from the character list the script enters with
                # the other hero (the second slot), then with the first one again; the guest must follow both
                # (until 14.0.3 the list had to refuse the other hero).
                reopen.ReopenInteraction.OTHER_HERO_SLOT = None if made else SECOND_SLOT
                switching = not made and not account and reopen.probe_requested(reopen.RELOG_PROBE_ENV)
                try:
                    probe_report = run_session(probe_command, args.work, args.evidence / label, args.proot,
                                               session, runtime_manifest, client_manifest, deadline,
                                               reopening=True, second_hero=made, heroes=1 if made else 2,
                                               custom=(DeleteHeroInteraction, reopen.ReopenEvents)
                                               if account and not made else
                                               (reopen.SwitchInteraction, reopen.ReopenEvents)
                                               if switching else None)
                finally:
                    character.CHARACTER = first_hero
                    reopen.ReopenInteraction.OTHER_HERO_SLOT = None
                if account and not made:
                    summary[label] = account_probe_validate(probe_report, label=label)
                elif switching:
                    summary[label] = switch_probe_validate(probe_report)
                else:
                    summary[label] = heroes_probe_validate(probe_report, created=made)
                    if account:
                        summary[label]['login'] = account_probe_validate(probe_report, label=label)
                previous = session
            result['heroes_probe'] = summary
            if account:
                result['account_probe'] = True
            print('::notice title=ArmPort heroes probe::' + json.dumps(summary, separators=(',', ':'))[:3800],
                  flush=True)
        if screens is not None:
            require(screens['screen_launch'].get('fills') is True,
                    'The game\'s picture does not fill a %dx%d display: ' % SCREEN_LAUNCH + json.dumps(screens['screen_launch'])[:400])
        if receiver is not None:
            audio = audio_summary(receiver.snapshot())
            (args.evidence / 'audio-report.json').write_text(json.dumps(audio, indent=2) + '\n')
            # A connected stream without protocol faults proves Wine, ALSA and the plugin;
            # non-zero samples (reported) depend on what the scripted screens play.
            require(not audio['errors'] and audio['streams'] >= 1,
                    'Game audio reached no protocol sink: ' + json.dumps(audio))
        if args.server_archive:
            result['server_metrics_native_execution'] = {
                'creation': server_pipeline.guest_admission(created, first_manifests[0]),
                'reopen': server_pipeline.guest_admission(reopened, runtime_manifest)}
        result.update(passed=True, same_persistent_profile=True, same_character_id=True,
                      creation_session_id=first, reopen_session_id=second)
    except Exception as error:
        result['error'] = {'type': type(error).__name__, 'message': str(error)}
    finally:
        if receiver is not None:
            if not (args.evidence / 'audio-report.json').exists():
                (args.evidence / 'audio-report.json').write_text(
                    json.dumps(audio_summary(receiver.snapshot()), indent=2) + '\n')
            receiver.close()
            print('::notice title=ArmPort game audio (CI protocol sink)::'
                  + (args.evidence / 'audio-report.json').read_text().replace('\n', ' '), flush=True)
        result['elapsed_seconds'] = round(time.monotonic() - started, 3)
        result['guest_failures'] = {name: guest_failure_summary(args.evidence / name)
                                    for name in ('creation', 'reopen', 'second-hero', 'first-hero')
                                    if (args.evidence / name).exists()}
        (args.evidence / 'host-report.json').write_text(json.dumps(result, indent=2) + '\n')
        print(ci_notice({key: result.get(key) for key in
            ('passed', 'm4_complete', 'elapsed_seconds', 'error', 'guest_failures')}), flush=True)
        # Separate notice; host-report.json keeps its qualified schema.
        timings = {name: guest_timing_summary(args.evidence / name) for name in ('creation', 'reopen')
                   if (args.evidence / name).exists()}
        for line in timing_notices(timings, runtime_host.runtime.proot_seccomp_requested(),
                                   trusted_bins_requested()):
            print(line, flush=True)
        print(json.dumps(result), flush=True)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
