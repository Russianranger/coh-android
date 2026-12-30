#!/usr/bin/env python3
"""Create and save through the UI, fully restart, then reopen the same character."""
from __future__ import annotations
import argparse
import base64
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import subprocess
import time

spec = importlib.util.spec_from_file_location('character_reopen_shared_host', Path(__file__).with_name('character_host_smoke.py'))
character = importlib.util.module_from_spec(spec)
spec.loader.exec_module(character)
host, require = character.host, character.require
INTERACTION_SECONDS = character.INTERACTION_SECONDS
OVERALL_SECONDS = character.OVERALL_SECONDS
# Pinned Hybrid UI's first selected name row at 800x600. The actual click still
# comes only from exact recognized character-name bounds, never from a fixed point.
CHARACTER_REGION = (100, 60, 330, 83)
ATLAS_HELP_REGION = (345, 270, 680, 490)
WORLD_CACHE_POLICY = 'once_per_world_manifest_private_atlas_geobin_and_supplemented_object_library_only'


# The game's own zone travel (COH_STOCK_TRAVEL=1 with the external-maps DbServer):
# /mapmove asks the DbServer for Atlas Park instance 2 (the Atlas tree, one more
# MapServer start), which publishes the start to the zoning supervisor exactly
# like a door, tunnel or monorail does; then back to the still-running Atlas.
STOCK_TRAVEL_MAPS = ((101, 'instance_2'), (1, 'atlas'))
STOCK_TRAVEL_SECONDS = 900
# 0.13.69, COH_SPARE_ZONE=1: the first trip waits (bounded) for the guest's spare zone server to
# be warm, so the run measures a zone started from the spare. Without one it travels anyway.
SPARE_WARM_SECONDS = 480
# Spare run 44732475821 (0.13.78): the return "/mapmove 1" was typed 25 s after the arrival on
# map 101 and never reached a server (its command log holds "mapmove 101" only); the client stayed
# in that zone at about 1.5 FPS until the 900 s bound. A trip that has not arrived is therefore
# asked for again, whatever the chat line holds by then: after the first delay Enter alone (a typed
# line whose Enter was lost is sent; a closed line opens empty), after the second the command and
# Enter ("/" opens a closed chat line with the slash already in it). Recorded, never hidden.
STOCK_TRAVEL_RESEND_SECONDS = (300, 450)
# 0.13.84, COH_MISSION_PROBE=1 (with COH_MISSION_MAPS=1 in the guest): the two trips are a mission
# instead. "/startmission <task> *" assigns the task and enters its mission (door.c StartMission:
# teamStartMap creates the mission's map container, the DbServer asks for its server exactly as
# for a mission door); "/exitmission" leaves it for the zone. The task is a level 1 office
# mission (scripts.loc/contacts/level_1/tasks/clockwork_primary_1.taskset). The mission map's id
# is the DbServer's choice, so its arrival is known by the guest's mission_map mark.
# 0.13.98: "/completemission" (cmdserver.c SCMD_MISSION_COMPLETE, the same access level as
# "/exitmission") is typed inside the mission first. A mission that is over is shut down by its
# server the moment the last player leaves, which is how the owner's session ended on the Thor
# (0.13.97, 2026-12-02); a mission that is not over keeps its server, which is all CI had done.
MISSION_PROBE_ENV = 'COH_MISSION_PROBE'
MISSION_PROBE_TASK = 'L1_P_Clockwork_Mission1'
MISSION = 'mission'
COMPLETE_MISSION = '/completemission'
# 0.13.94, COH_BASE_PROBE=1 (with COH_SUPERGROUP_BASES=1 in the guest): the two trips are a
# supergroup base. "/sgcreate <name>" makes the hero's own supergroup (cmdchat.c
# CMD_SUPERGROUP_DEBUG_CREATE: no level or registrar; CI's account has access level 9, as the
# Thor's), "/enterbase" enters its base (cmdserver.c SCMD_BASE_DEBUGENTER -> SGBaseEnter: the
# DbServer asks for the base's server exactly as for a base portal), and "/exitbase" leaves it
# (SCMD_MISSION_DEBUGEXIT -> leaveMission, as "/exitmission": back to the hero's zone, which is
# what the test sheet tells the owner to type; until run 46353574165 the script left with
# "/mapmove 1", which only suits a hero from Atlas Park). A new supergroup has no base yet: its server builds the default plot. The
# base's map id is the DbServer's choice, so its arrival is known like a mission's.
BASE_PROBE_ENV = 'COH_BASE_PROBE'
BASE_PROBE_GROUP = 'ArmPortProbe'


# 0.13.99, COH_CONTROLLER_PROBE=1 (with COH_CONSOLEPORT=1 in the guest): the controller layer's path
# from the app to the game, with this script in the app's place. It writes the bind file the app
# writes for the default scheme into the shared folder (the guest links the game's keybinds.txt to
# it), types "/bind_load" as the app does, and presses one chord of each kind of the app's pool.
# Each is bound to interact_nearest (patch 0139), whose answer is in the client's log. Then it
# reads the state file the client writes for the HUD (patch 0140).
CONTROLLER_PROBE_ENV = 'COH_CONTROLLER_PROBE'
CONTROLLER_BINDS = Path(__file__).resolve().parents[3] / 'armport/app/consoleport-default-keybinds.txt'
CONTROLLER_BINDS_NAME = 'consoleport-keybinds.txt'
CONTROLLER_HUD_NAME = 'consoleport-hud.txt'
# (label, the bind file's key, modifier keysym, key keysym as ControllerBridge sends it: a Shift
# letter is the upper-case keysym, a Ctrl letter the lower-case one).
CONTROLLER_CHORDS = (('ctrl_f3', 'CTRL+F3', 0xffe3, 0xffc0), ('shift_f12', 'SHIFT+F12', 0xffe1, 0xffc9),
                     ('ctrl_0', 'CTRL+0', 0xffe3, 0x30), ('ctrl_y', 'CTRL+Y', 0xffe3, 0x79),
                     ('shift_z', 'SHIFT+Z', 0xffe1, 0x5a))
CONTROLLER_COMMAND = 'interact_nearest'
# 0.13.100: the pictures of what the trays hold (patch 0142), read as the app reads them, and the
# stick's mouse look (patch 0143) with the script in the app's place: the look-on chord, the
# pointer parked at the middle and offset to the right by the full reach with the beat in the
# lowest bits (CpLook), the state file's look line, the look-off chord; then on again and
# silence, which the game must end by itself. The waits follow the state file: the game counts
# quiet time in frames, and CI's frame rate is not known here. The whole sequence is one action
# that keeps its own time: the beat must not pause for longer than the game's watch allows
# (1.5 s of frames), and this script's actions are several screen updates apart, which took
# seconds in CI (run 47225104159: both looks ended "silent" before the turn began).
CONTROLLER_ICON_PREFIX, CONTROLLER_ICON_SUFFIX, CONTROLLER_ICON_HEAD = 'consoleport-icon-', '.rgba', 16
CONTROLLER_ICON_KEY = re.compile(r'[a-z0-9_-]{1,40}')
LOOK_CHORDS = {'on': (0xffe3, 0xffc8, 'CTRL+F11 "stick_look 180"'), 'off': (0xffe3, 0xffc9, 'CTRL+F12 "stick_look 0"')}
LOOK_SPEED = 180
LOOK_TURN_SECONDS, LOOK_REPORT_SECONDS, LOOK_SILENT_SECONDS = 4, 20, 90
# 14.0.1 (client patch 0144, the guest's COH_CONSOLEPORT_LOOK): the game itself loads the bind file
# when the hero enters the world and starts the stick look there. The script no longer types
# "/bind_load": its five chords answer only if the game loaded the file. Right after the hero is
# connected, before anything needs the cursor, one action looks at the state file: with the look
# on it does what the app does (the beat at the middle, a turn to the right, the look-off chord,
# which is a bind and so shows the binds too); with the look already over (the game gives a look
# it started four seconds of counted frames to hear from the app) it records that.
ENTRY_STATE_SECONDS, ENTRY_BEAT_SECONDS, ENTRY_TURN_SECONDS = 30, 2, 2
# 14.0.3 (client patch 0146; owner, 2026-12-08, after Save in the app's HUD arranger: "the controls mess
# up ... the chat box continuously gets typed into, its like thw controls shift"): the game follows the
# bind file by itself. After the five chords the script does what the app's Save does: it replaces the
# bind file in one rename with another layout's (CTRL+F3 does nothing now, CTRL+F5 has its command) and
# types nothing. The state file must name the new file's sum within BINDS_FOLLOW_SECONDS; then CTRL+F5
# must answer and CTRL+F3 must not. The chat line: the state read with the hero in the world says
# "chat 0", and the one read while the screen size request's line is open says "chat 1".
BINDS_FOLLOW_SECONDS = 30
FOLLOW_CHORDS = (('moved_ctrl_f5', 'CTRL+F5', 0xffe3, 0xffc2), ('old_ctrl_f3', 'CTRL+F3', 0xffe3, 0xffc0))
# 0.13.99, COH_RELOG_PROBE=1: the hero goes to the game's character list ("/quittocharacterselect",
# the Quit menu's "Quit to character select") and comes back. The guest must count one more login
# and the save check must pass with it.
# 14.0.4 (client patch 0147, the guest's switch_hero; owner, 2026-12-08: "we need the ability to log
# out to character screen and play a different character"): with two heroes (the heroes probe sets
# OTHER_HERO_SLOT and runs SwitchInteraction) the script enters with the other hero from the list,
# waits for the guest to follow it (hero_switched), goes to the list again and enters with the
# first hero, which the guest must follow back; the first hero is then saved as in any reopen.
# Until 14.0.3 the list had to refuse the other hero (patch 0141).
RELOG_PROBE_ENV = 'COH_RELOG_PROBE'
QUIT_TO_LIST = '/quittocharacterselect'
LOGOUT_TIMER_SECONDS = 40
REENTRY_SECONDS = 900
MESSAGE_REGION = (200, 150, 600, 470)


def probe_requested(name):
    value = os.environ.get(name, '')
    require(value in ('', '0', '1'), name + ' must be empty, 0 or 1')
    return value == '1'


def controller_probe_binds():
    """The app's default bind file with one chord of each kind bound to the command that answers in the log."""
    lines = CONTROLLER_BINDS.read_text().splitlines()
    keys = [line.split(' ', 1)[0] for line in lines]
    require(len(lines) == 73 and len(set(keys)) == 73 and lines[2] == 'CTRL+F3 "%s"' % CONTROLLER_COMMAND
            and lines[-1] == 'LCTRL "nop"', 'The default controller bind file differs from the one this probe knows')
    require(lines[10] == LOOK_CHORDS['on'][2] and lines[11] == LOOK_CHORDS['off'][2],
            'The default controller bind file has other mouse look chords than this probe presses')
    for _, key, _, _ in CONTROLLER_CHORDS:
        lines[keys.index(key)] = '%s "%s"' % (key, CONTROLLER_COMMAND)
    require(sum(line.endswith('"%s"' % CONTROLLER_COMMAND) for line in lines) == len(CONTROLLER_CHORDS),
            'The controller probe binds differ')
    return ''.join(line + '\n' for line in lines)


def binds_sum(data):
    """FNV-1a over the bind file's bytes, never 0, as eight hex digits: CpBindFile.hash and the client's armportHudBindsHash."""
    value = 0x811c9dc5
    for byte in data:
        value = ((value ^ byte) * 16777619) & 0xffffffff
    return '%08x' % (value or 1)


def controller_follow_binds():
    """The probe's bind file after a Save that moved a command: CTRL+F3 does nothing, CTRL+F5 answers."""
    lines = controller_probe_binds().splitlines()
    keys = [line.split(' ', 1)[0] for line in lines]
    old, new = FOLLOW_CHORDS[1][1], FOLLOW_CHORDS[0][1]
    require(lines[keys.index(old)] == '%s "%s"' % (old, CONTROLLER_COMMAND) and not lines[keys.index(new)].endswith('"%s"' % CONTROLLER_COMMAND),
            'The controller probe binds do not leave the moved chord free')
    lines[keys.index(old)], lines[keys.index(new)] = '%s "nop"' % old, '%s "%s"' % (new, CONTROLLER_COMMAND)
    return ''.join(line + '\n' for line in lines)


def controller_probe_actions():
    # 14.0.1: nothing is typed. The game loaded the bind file when the hero entered the world.
    actions = [('pause', 1, 'settle_before_chords')]
    for label, _, modifier, key in CONTROLLER_CHORDS:
        actions += [('chord', (modifier, key), 'chord_' + label), ('pause', 1, 'settle_chord_' + label)]
    # 14.0.3: another layout's bind file, followed by the game without a typed line; the chat line in the state.
    actions += [('binds_follow', None, 'second_bind_file_followed')]
    for label, _, modifier, key in FOLLOW_CHORDS:
        actions += [('follow_chord', (modifier, key), 'chord_' + label), ('pause', 1, 'settle_chord_' + label)]
    return actions + [('pause', 4, 'wait_controller_pictures'), ('hud_state', None, 'read_controller_state'),
                      ('look_probe', None, 'stick_look_on_turn_off_and_silence'),
                      ('move', (600, 100), 'pointer_back_after_look')] + screen_ask_actions()


# 14.0.2 (client patch 0145): the game is asked for another screen size while it runs, as its options
# window does. It must keep its size (these actions only run on an 800x600 frame), print the request
# and show a dialog, which is read and dismissed by its button.
SCREEN_ASK = '/screen 1280 720'


def screen_ask_actions():
    # A new hero's "Welcome!" dialog (Help Me! / None / Helper) stays up in CI, and the game shows one dialog
    # at a time (run 47996182255: the screen size dialog was not there while it was). It is answered first.
    return [('screen_dialog', 'welcome', 'check_welcome_dialog'), ('optional_ocr_click', None, 'dismiss_welcome_dialog'),
            ('pause', 2, 'settle_after_welcome_dialog'),
            ('key', 0xff0d, 'open_screen_size_chat'),
            # 14.0.3 (patch 0146): the state says that the chat line is open.
            ('pause', 2, 'settle_chat_line_open'), ('hud_state', 'chat_open', 'read_state_with_chat_line_open'),
            ('command', SCREEN_ASK, 'type_screen_size'),
            ('key', 0xff0d, 'submit_screen_size'), ('pause', 3, 'settle_after_screen_size'),
            ('screen_dialog', 'shown', 'check_screen_size_dialog'), ('optional_ocr_click', None, 'dismiss_screen_size_dialog'),
            ('pause', 2, 'settle_after_screen_size_dialog'), ('screen_dialog', 'gone', 'verify_screen_size_dialog_gone'),
            ('move', (600, 100), 'pointer_back_after_screen_size')]


def relog_probe_actions(switch=False):
    actions = [('key', 0xff0d, 'open_quit_chat'), ('command', QUIT_TO_LIST, 'type_quit_to_character_list'),
               ('key', 0xff0d, 'submit_quit_to_character_list'), ('pause', LOGOUT_TIMER_SECONDS, 'wait_logout_timer'),
               ('move', (600, 100), 'clear_cursor_before_character_list')]
    if switch:
        # 14.0.4: the other saved hero enters and is followed; then the list again.
        actions += [('other_hero', 'select', 'select_other_hero'), ('pause', 2, 'settle_other_hero'),
                    ('other_hero', 'play', 'play_other_hero'),
                    ('switched', 1, 'wait_other_hero_entered'), ('pause', 8, 'settle_other_hero_in_the_world'),
                    ('move', (600, 100), 'clear_cursor_after_other_hero'),
                    ('optional_ocr_move', None, 'check_reentry_help_other_hero'),
                    ('optional_ocr_click', None, 'dismiss_reentry_help_other_hero'),
                    ('key', 0xff0d, 'open_second_quit_chat'), ('command', QUIT_TO_LIST, 'type_second_quit_to_character_list'),
                    ('key', 0xff0d, 'submit_second_quit_to_character_list'),
                    ('pause', LOGOUT_TIMER_SECONDS, 'wait_second_logout_timer'),
                    ('move', (600, 100), 'clear_cursor_before_character_list_again')]
    # The other hero may be the selected one, and an unselected row's name is too faint to read
    # (run 47088145838: 21 attempts): the hero's own slot is clicked before its name is read.
    actions += [('other_hero', 'own_slot', 'select_own_slot_again'), ('pause', 2, 'settle_own_slot'),
                ('ocr_move', (character.CHARACTER, CHARACTER_REGION), 'preposition_existing_character_again'),
                ('ocr_click', None, 'select_existing_character_again')]
    actions += character.click_steps('play_existing_character_again', 757, 579)
    # The zone may greet the returning hero with a help window again; it would take the next command.
    return actions + [('switched', 2, 'wait_first_hero_entered') if switch else ('reentered', None, 'wait_hero_reentered'),
                      ('pause', 5, 'settle_after_reentry'),
                      ('move', (600, 100), 'clear_cursor_after_reentry'),
                      ('optional_ocr_move', None, 'check_reentry_help'),
                      ('optional_ocr_click', None, 'dismiss_reentry_help')]


def market_probe_requested():
    """14.0.19: CI's single-player probe runs with "Unlock all content" (unless it is narrowed to the
    Primalist) and, with it, the app's "Auction house" option: the hero may then use /ah anywhere."""
    return (os.environ.get('COH_SINGLE_PLAYER_PROBE') == '1'
            and (os.environ.get('COH_SINGLE_PLAYER_PROBE_PART') or 'both') in ('both', 'unlock'))


MARKET_PROBE_COMMANDS = ('/auc_getinv', '/ah')


def market_probe_actions():
    """The auction house as far as typed commands reach it: the hero's slots asked for by command,
    then the window opened (the client asks the DbServer for the slots and the item counts) and
    closed again. A bid or a listing needs the window's own buttons; CI places none."""
    slots, window = MARKET_PROBE_COMMANDS
    return [('key', 0xff0d, 'open_market_slots_chat'), ('command', slots, 'type_market_slots'),
            ('key', 0xff0d, 'submit_market_slots'), ('pause', 3, 'settle_market_slots'),
            ('key', 0xff0d, 'open_auction_house_chat'), ('command', window, 'type_open_auction_house'),
            ('key', 0xff0d, 'submit_open_auction_house'), ('pause', 8, 'settle_auction_house_open'),
            ('key', 0xff0d, 'open_close_auction_house_chat'), ('command', window, 'type_close_auction_house'),
            ('key', 0xff0d, 'submit_close_auction_house'), ('pause', 3, 'settle_auction_house_closed'),
            ('move', (600, 100), 'pointer_back_after_auction_house')]


def travel_trips():
    """(expected map id or MISSION, label, typed command) for each CI trip."""
    if os.environ.get(MISSION_PROBE_ENV) == '1':
        return ((MISSION, 'mission', '/startmission %s *' % MISSION_PROBE_TASK), (1, 'atlas', '/exitmission'))
    if os.environ.get(BASE_PROBE_ENV) == '1':
        return ((MISSION, 'base', '/enterbase'), (1, 'atlas', '/exitbase'))
    return tuple((map_id, label, '/mapmove %d' % map_id) for map_id, label in STOCK_TRAVEL_MAPS)


def trip_arrived(trip, event):
    """Whether a guest arrival event is this trip's destination."""
    if trip[0] == MISSION:
        return (event.get('mission_map') is True and type(event.get('current_map_id')) is int
                and event['current_map_id'] not in (1, 5, 101))
    return event.get('current_map_id') == trip[0] and event.get('mission_map') is not True


def stock_travel_actions():
    actions = []
    if market_probe_requested():
        # In Atlas Park, before the first trip (the window does not open on a mission map).
        actions += market_probe_actions()
    if os.environ.get(BASE_PROBE_ENV) == '1' and os.environ.get(MISSION_PROBE_ENV) != '1':
        # The hero's own supergroup first; the game answers in the chat window only.
        actions += [('key', 0xff0d, 'open_supergroup_chat'),
                    ('command', '/sgcreate ' + BASE_PROBE_GROUP, 'type_create_supergroup'),
                    ('key', 0xff0d, 'submit_create_supergroup')]
    for map_id, label, command in travel_trips():
        actions += [('key', 0xff0d, 'open_travel_chat_'+label),
                    ('command', command, 'type_stock_travel_'+label),
                    ('key', 0xff0d, 'submit_stock_travel_'+label),
                    ('arrived', map_id, 'wait_stock_arrival_'+label),
                    ('move', (600, 100), 'clear_cursor_after_'+label),
                    ('optional_ocr_move', None, 'check_travel_help_'+label),
                    ('optional_ocr_click', None, 'dismiss_travel_help_'+label)]
        if label == 'mission':
            actions += [('key', 0xff0d, 'open_complete_mission_chat'),
                        ('command', COMPLETE_MISSION, 'type_complete_mission'),
                        ('key', 0xff0d, 'submit_complete_mission')]
    return actions


def reopen_actions(stock_travel=False, switch=False):
    actions = [('login', None, 'wait_existing_character_list'),
        ('move', (600, 100), 'clear_cursor_before_existing_character'),
        ('ocr_move', (character.CHARACTER, CHARACTER_REGION), 'preposition_existing_character'),
        ('ocr_click', None, 'select_existing_character')]
    actions += character.click_steps('play_existing_character', 757, 579)
    actions += [('connected', None, 'wait_reopened_atlas_connection')]
    if probe_requested(CONTROLLER_PROBE_ENV):
        actions += [('look_entry', None, 'entry_look_taken_over_or_over')]
    actions += [('move', (600, 100), 'clear_cursor_before_atlas_help')]
    for index in range(1, 4):
        actions += [('optional_ocr_move', None, 'check_atlas_help_'+str(index)),
                    ('optional_ocr_click', None, 'dismiss_atlas_help_'+str(index))]
    actions += [('modal_clear', None, 'verify_atlas_help_dismissed')]
    if probe_requested(CONTROLLER_PROBE_ENV):
        actions += controller_probe_actions()
    if stock_travel:
        actions += stock_travel_actions()
    if probe_requested(RELOG_PROBE_ENV):
        actions += relog_probe_actions(switch)
    actions += [('key', 0xff0d, 'open_stuck_chat'), ('command', '/stuck', 'type_ordinary_stuck'),
        ('key', 0xff0d, 'submit_ordinary_stuck'),
        ('relocated', None, 'wait_world_after_stuck'),
        ('key', 0xff0d, 'open_chat'), ('command', '/quittologin', 'type_ordinary_logout'),
        ('key', 0xff0d, 'submit_ordinary_logout'), ('saved', None, 'wait_committed_save')]
    return tuple(actions)


def write_stuck_request(path, session, client_pid, character_id):
    # Same atomic private delivery receipt contract as ordinary logout. This
    # proves input delivery only; authoritative position remains guest evidence.
    require(re.fullmatch(r'[0-9a-f]{32}', session) and type(client_pid) is int and client_pid > 0
            and type(character_id) is int and character_id > 0, 'Stuck request identity differs')
    require(path.parent.is_dir() and not path.parent.is_symlink() and not path.exists() and not path.is_symlink(),
            'Stuck request destination is not fresh and private')
    value = {'format': 1, 'session_id': session, 'client_pid': client_pid, 'character_id': character_id,
             'action': 'stuck', 'sent_utc_ms': int(time.time()*1000)}
    payload = (json.dumps(value, sort_keys=True)+'\n').encode()
    temporary = path.with_name(path.name+'.tmp-'+secrets.token_hex(8))
    try:
        with temporary.open('xb') as output:
            os.chmod(temporary, 0o600)
            output.write(payload); output.flush(); os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    return value


class ReopenInteraction(character.CharacterInteraction):
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + reopen_actions()

    def __init__(self, session, evidence, finish_path):
        super().__init__(session, evidence, finish_path)
        self.result.update(scope='host_graphical_existing_character_reopen_and_ordinary_logout',
            character_reopen_visual_validated=False, atlas_scene_visual_validated=False,
            collision_validated=False, world_after_stuck_captures=[], atlas_help_checks=[])
        self.stuck_delivered_at = None
        self.modal_position = None
        self.pause_started = self.reentry_wait_started = None
        self.message_attempts, self.message_ocr_at, self.message_position = 0, 0.0, None
        if probe_requested(CONTROLLER_PROBE_ENV):
            # As the app: its generated bind file in the shared folder (mode 0700, made by the host).
            folder = self.finish_path.parent.parent / 'socket'
            require(folder.is_dir() and not folder.is_symlink(), 'The shared socket folder is missing')
            (folder / CONTROLLER_BINDS_NAME).write_text(controller_probe_binds())
            self.result['controller_probe'] = {'binds_sha256': hashlib.sha256(controller_probe_binds().encode()).hexdigest(),
                                               'chords': [], 'state': None, 'looks': [], 'picture': None, 'waits': [],
                                               'binds_sum': binds_sum(controller_probe_binds().encode()), 'follow': None, 'follow_chords': [],
                                               'screen': {'asked': SCREEN_ASK}}
        self.look_beat = 0
        if probe_requested(RELOG_PROBE_ENV):
            self.result['relog_probe'] = {'other_hero_asked': False, 'message_checks': [], 'reentries': [],
                                          'help_checks': [], 'switches': []}
        self.switch_wait_started = None

    # The second slot of the character list when the account holds another hero (set by the heroes probe).
    OTHER_HERO_SLOT = None
    HERO_SLOT = (200, 72)               # the first row of the character list (run 47088145838)

    def fixture_text(self, connection, value):
        # 14.0.19: the two commands of the market probe. The first chain's Primalist stage (run
        # 51180749106) ended at "/auc_getinv" with "Unexpected graphical fixture text": the probe
        # listed them and this list did not (armport/tests/test_local_market.py now types every
        # listed command through this method).
        if value in ('/stuck', '/enterbase', '/exitbase', COMPLETE_MISSION, '/bind_load', QUIT_TO_LIST, SCREEN_ASK) or value.startswith(('/mapmove ', '/startmission ', '/exitmission',
                                                                  '/sgcreate ')) or value in MARKET_PROBE_COMMANDS:
            for letter in value: character.key(connection, ord(letter))
        else:
            super().fixture_text(connection, value)

    def custom_action(self, kind, value, name, connection, frame, events, sequence, now):
        if kind in ('optional_ocr_move', 'modal_clear'):
            checks = (self.result['relog_probe']['help_checks'] if name.startswith('check_reentry_help') else
                      self.result['travel_help_checks' if name.startswith('check_travel_help') else 'atlas_help_checks'])
            match, stem = character.read_button(frame, self.evidence, 'OK', name,
                len(checks)+1, ATLAS_HELP_REGION)
            checks.append({'action': name, 'found': match is not None,
                'label': 'OK', 'evidence': stem, 'frame_sequence': sequence,
                'frame_generation': frame.generation, 'session_id': self.session, 'client_pid': events.client_pid})
            if kind == 'modal_clear':
                require(match is None, 'Atlas help dialog remained after three bounded rendered-button dismissals')
            elif match is not None:
                self.modal_position = match[:2]
                host.pointer_move(connection, *self.modal_position)
            else:
                self.modal_position = None
            return True
        if kind == 'screen_dialog':
            # The game's answer to a size it does not switch to: a dialog with one button in the middle.
            screen = self.result['controller_probe']['screen']
            match, stem = character.read_button(frame, self.evidence, 'None' if value == 'welcome' else 'OK', name, 1, MESSAGE_REGION)
            screen[value] = {'action': name, 'found': match is not None, 'evidence': stem, 'frame_sequence': sequence,
                             'frame': [frame.width, frame.height], 'position': list(match[:2]) if match is not None else None}
            self.modal_position = match[:2] if match is not None and value in ('welcome', 'shown') else None
            if self.modal_position is not None:
                host.pointer_move(connection, *self.modal_position)
            return True
        if kind == 'optional_ocr_click':
            if self.modal_position is not None:
                host.pointer_click(connection, *self.modal_position)
            self.modal_position = None
            return True
        if kind == 'pause':                     # on_frame held this action until its seconds had passed
            return True
        if kind == 'chord':
            # Modifier first and last, as ControllerBridge sends a chord.
            modifier, key = value
            for code, down in ((modifier, 1), (key, 1), (key, 0), (modifier, 0)):
                connection.sendall(character.struct.pack('!BBHI', 4, down, 0, code))
                time.sleep(character.KEY_SETTLE_SECONDS)
            self.result['controller_probe']['chords'].append({'action': name, 'modifier': modifier, 'key': key,
                                                               'frame_sequence': sequence})
            return True
        if kind == 'follow_chord':
            modifier, key = value
            for code, down in ((modifier, 1), (key, 1), (key, 0), (modifier, 0)):
                connection.sendall(character.struct.pack('!BBHI', 4, down, 0, code))
                time.sleep(character.KEY_SETTLE_SECONDS)
            self.result['controller_probe']['follow_chords'].append({'action': name, 'modifier': modifier, 'key': key,
                                                                      'frame_sequence': sequence})
            return True
        if kind == 'binds_follow':
            # As the app's Save: a temporary file beside it, then one rename. Nothing is typed.
            folder = self.finish_path.parent.parent / 'socket'
            text = controller_follow_binds().encode()
            before = self.look_state()
            temporary = folder / (CONTROLLER_BINDS_NAME + '.tmp')
            temporary.write_bytes(text)
            os.replace(temporary, folder / CONTROLLER_BINDS_NAME)
            started, reported = time.monotonic(), None
            while time.monotonic() - started < BINDS_FOLLOW_SECONDS:
                state = self.look_state()
                reported = None if state is None else state['bindsfile']
                if reported == binds_sum(text):
                    break
                time.sleep(.2)
            self.result['controller_probe']['follow'] = {'action': name, 'written': binds_sum(text),
                'before': None if before is None else before['bindsfile'], 'reported': reported,
                'seconds': round(time.monotonic() - started, 3)}
            return True
        if kind == 'hud_state':
            folder = self.finish_path.parent.parent / 'socket'
            state = read_controller_state(folder / CONTROLLER_HUD_NAME)
            self.result['controller_probe'][value or 'state'] = state
            if value is None and state['pictures']['first']:
                # One picture goes into the result whole (base64), so a person can look at it.
                picture = read_controller_picture(folder, state['pictures']['first'])
                if picture is not None and len(picture['data']) <= 24 * 1024:
                    picture['base64'] = base64.b64encode(picture.pop('data')).decode('ascii')
                    self.result['controller_probe']['picture'] = picture
            return True
        if kind == 'look_entry':
            # 14.0.1: what the game did by itself when the hero entered (see ENTRY_STATE_SECONDS).
            probe = self.result['controller_probe']
            started, state = time.monotonic(), None
            while time.monotonic() - started < ENTRY_STATE_SECONDS:
                state = self.look_state()
                if state is not None and state['game'] is not None and state['game'][0] == 1:
                    break
                time.sleep(.2)
            entry = {'action': name, 'frame_sequence': sequence, 'waited_seconds': round(time.monotonic() - started, 3),
                     'state': None if state is None else {key: state.get(key) for key in ('game', 'look', 'binds', 'side', 'ui', 'seq')},
                     'taken_over': False}
            probe['entry'] = entry
            if state is not None and state.get('look') == '1':
                reach = (host.HEIGHT * 2 // 5) & ~1
                self.look_hold(connection, 'entry_look_beat_at_the_middle', None, 0, at_least=ENTRY_BEAT_SECONDS)
                self.look_hold(connection, 'entry_look_turn_right', None, 0, offset=reach, at_least=ENTRY_TURN_SECONDS)
                self.look_beat_event(connection)
                entry['look_while_held'] = self.look_reported()
                self.look_chord(connection, 'off')              # a bind: it ends the look only if the game loaded the file
                self.look_hold(connection, 'entry_look_reported_off', '0', LOOK_REPORT_SECONDS)
                entry.update(taken_over=entry['look_while_held'] == '1', look_after_off=self.look_reported())
            return True
        if kind == 'look_probe':
            # One action on its own clock (see the comment at LOOK_CHORDS). The reach is two fifths of the
            # height (even); the turn is full deflection to the right, as CpLook parks the pointer.
            probe = self.result['controller_probe']
            reach = (host.HEIGHT * 2 // 5) & ~1
            self.look_chord(connection, 'on')
            self.look_hold(connection, 'wait_look_reported_on', '1', LOOK_REPORT_SECONDS)
            self.look_hold(connection, 'stick_look_turn_right', None, 0, offset=reach, at_least=LOOK_TURN_SECONDS)
            self.look_beat_event(connection)                    # at rest, at the middle
            probe['look_on'] = self.look_state()
            self.look_chord(connection, 'off')
            self.look_hold(connection, 'wait_look_reported_off', '0', LOOK_REPORT_SECONDS)
            probe['look_off'] = self.look_state()
            self.look_chord(connection, 'on')
            self.look_hold(connection, 'wait_look_reported_on_again', '1', LOOK_REPORT_SECONDS)
            # Not a pointer event from here: the game ends a look it hears nothing from.
            self.look_hold(connection, 'say_nothing_to_the_game', '0', LOOK_SILENT_SECONDS, beat=False)
            probe['look_silent'] = self.look_state()
            probe['looks'].append({'action': name, 'frame_sequence': sequence, 'offset': reach})
            return True
        if kind == 'other_hero':
            if self.OTHER_HERO_SLOT is None:
                return True                     # one hero in the account: its own slot is the selected one
            if value == 'select':
                host.pointer_click(connection, *self.OTHER_HERO_SLOT)
                self.result['relog_probe']['other_hero_asked'] = True
            elif value == 'play':
                host.pointer_click(connection, 757, 579)
            elif value == 'own_slot':
                host.pointer_click(connection, *self.HERO_SLOT)
            else:
                host.pointer_click(connection, *self.message_position)
            return True
        if kind == 'reentered':
            self.result['relog_probe']['reentries'].append(dict(events.reentries[-1], frame_sequence=sequence))
            return True
        if kind == 'switched':
            self.result['relog_probe']['switches'].append(dict(events.switches[value - 1], frame_sequence=sequence))
            return True
        return False

    def proof_frames(self, name, event_generation, request_generation, frame, events, sequence, now):
        if self.ACTIONS[self.action][2] == 'wait_world_after_stuck':
            name = 'world_after_stuck_captures'
        return super().proof_frames(name, event_generation, request_generation, frame, events, sequence, now)

    def look_state(self):
        """The state file as read now, or None while it is not there or not whole."""
        try:
            return read_controller_state(self.finish_path.parent.parent / 'socket' / CONTROLLER_HUD_NAME)
        except (OSError, ValueError, IndexError):
            return None

    def look_reported(self):
        """The state file's look line now ('0', '1'), or None."""
        state = self.look_state()
        return None if state is None else state['look']

    def look_beat_event(self, connection, offset=0):
        """One pointer event of the app's beat (CpLook): the lowest bits of both offsets count 0 to 3."""
        self.look_beat = (self.look_beat + 1) % 4
        host.pointer_move(connection, host.WIDTH // 2 + offset + (self.look_beat & 1), host.HEIGHT // 2 + (self.look_beat >> 1))

    def look_chord(self, connection, value):
        """As CpInput: the pointer at the middle before look-on, then the chord (modifier first and last)."""
        modifier, key, _ = LOOK_CHORDS[value]
        if value == 'on':
            host.pointer_move(connection, host.WIDTH // 2, host.HEIGHT // 2)
        for code, down in ((modifier, 1), (key, 1), (key, 0), (modifier, 0)):
            connection.sendall(character.struct.pack('!BBHI', 4, down, 0, code))
            time.sleep(character.KEY_SETTLE_SECONDS)

    def look_hold(self, connection, name, expected, bound, *, offset=0, beat=True, at_least=0.0):
        """Ten times a second: one beat (unless silent), until the state says what is expected or the bound.

        at_least: keep going that long whatever the state says (the turn). Returns what was seen last.
        """
        started, events_sent, seen = time.monotonic(), 0, None
        while True:
            if beat:
                self.look_beat_event(connection, offset)
                events_sent += 1
            time.sleep(.1)
            waited = round(time.monotonic() - started, 3)
            seen = self.look_reported()
            if waited >= at_least and (expected is None or seen == expected or waited >= bound):
                break
        self.result['controller_probe']['waits'].append({'action': name, 'expected': expected, 'seen': seen, 'offset': offset,
                                                          'seconds': round(time.monotonic() - started, 3), 'pointer_events': events_sent})
        return seen

    def probe_wait(self, frame, events, sequence, now):
        """True while the current probe action must still wait (nothing is recorded for a waiting frame)."""
        if self.action >= len(self.ACTIONS):
            return False
        kind, value, name = self.ACTIONS[self.action]
        if kind == 'pause':
            if self.pause_started is None:
                self.pause_started = now
            if now - self.pause_started < value:
                return True
            self.pause_started = None
        elif kind == 'reentered':
            if self.reentry_wait_started is None:
                self.reentry_wait_started = now
            if not getattr(events, 'reentries', None):
                require(now - self.reentry_wait_started < REENTRY_SECONDS,
                        'The hero did not come back from the character list within %d seconds' % REENTRY_SECONDS)
                return True
        elif kind == 'switched':
            # 14.0.4: the guest follows the hero that entered from the character list (hero_switched).
            if self.switch_wait_started is None:
                self.switch_wait_started = now
            if len(getattr(events, 'switches', [])) < value:
                require(now - self.switch_wait_started < REENTRY_SECONDS,
                        'The guest did not follow the hero that entered from the character list within %d seconds' % REENTRY_SECONDS)
                return True
            self.switch_wait_started = None
        elif kind == 'other_hero' and value == 'dismiss' and self.OTHER_HERO_SLOT is not None:
            # The list must have answered with its message: find its OK button.
            if now - self.message_ocr_at < 2:
                return True
            self.message_ocr_at = now
            self.message_attempts += 1
            match, stem = character.read_button(frame, self.evidence, 'OK', name, self.message_attempts, MESSAGE_REGION)
            self.result['relog_probe']['message_checks'].append({'attempt': self.message_attempts,
                'found': match is not None, 'evidence': stem, 'frame_sequence': sequence})
            if match is None:
                require(self.message_attempts < 15, 'The character list showed no message after another hero was asked for')
                return True
            self.message_position = match[:2]
        return False

    def on_frame(self, connection, frame, events, sequence, captures, now):
        if self.probe_wait(frame, events, sequence, now):
            return
        if self.ACTIONS[min(self.action, len(self.ACTIONS)-1)][0] == 'relocated' and events.relocated_generation == 0:
            require(self.stuck_delivered_at is not None and now-self.stuck_delivered_at < 180,
                    'Ordinary stuck recovery lacked native stable-position proof within 180 seconds')
        before = self.action
        super().on_frame(connection, frame, events, sequence, captures, now)
        if self.action != before and self.ACTIONS[before][2] == 'submit_ordinary_stuck':
            self.result['stuck_request'] = write_stuck_request(self.finish_path.parent/'character-relocation.json',
                self.session, events.client_pid, events.character_id)
            self.stuck_delivered_at = time.monotonic()


class StockTravelReopenInteraction(ReopenInteraction):
    """The reopen with one CI trip through the DbServer's own zone start, then back."""
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + reopen_actions(stock_travel=True)

    def __init__(self, session, evidence, finish_path):
        super().__init__(session, evidence, finish_path)
        self.result.update(stock_travel_arrivals=[], travel_help_checks=[], stock_travel_resends=[])
        self.travel_sent_at = None
        self.spare_wait_started = None
        self.spare_wait = (None if os.environ.get('COH_SPARE_ZONE') != '1' else
                           {'waited_seconds': None, 'status_at_travel': None, 'bound_seconds': SPARE_WARM_SECONDS})
        if self.spare_wait is not None:
            self.result['spare_zone_wait'] = self.spare_wait

    def holding_for_spare(self, events, now):
        """True while the first trip should still wait for a warm spare zone server."""
        wait = self.spare_wait
        if (wait is None or wait['waited_seconds'] is not None or self.action >= len(self.ACTIONS)
                or self.ACTIONS[self.action][2] != 'open_travel_chat_' + travel_trips()[0][1]):
            return False
        if self.spare_wait_started is None:
            self.spare_wait_started = now
        status = getattr(events, 'spare_status', None)
        if status != 'warm' and now - self.spare_wait_started < SPARE_WARM_SECONDS:
            return True
        wait.update(waited_seconds=round(now - self.spare_wait_started, 3), status_at_travel=status)
        return False

    def resend_travel(self, connection, now):
        """Ask again for a trip that has not arrived (STOCK_TRAVEL_RESEND_SECONDS); at most twice a trip."""
        map_id = self.ACTIONS[self.action][1]
        resends = self.result['stock_travel_resends']
        sent = sum(1 for item in resends if item['map_id'] == map_id)
        if (sent >= len(STOCK_TRAVEL_RESEND_SECONDS)
                or now - self.travel_sent_at < STOCK_TRAVEL_RESEND_SECONDS[sent]):
            return
        if sent:
            self.fixture_text(connection, next(trip[2] for trip in travel_trips() if trip[0] == map_id))
        character.key(connection, 0xff0d)
        resends.append({'map_id': map_id, 'keys': 'command_and_enter' if sent else 'enter',
                        'seconds_after_submit': round(now - self.travel_sent_at, 3)})

    def arrivals_needed(self):
        return sum(1 for action in self.ACTIONS[:self.action+1] if action[0] == 'arrived')

    def on_frame(self, connection, frame, events, sequence, captures, now):
        if (self.action < len(self.ACTIONS) and self.ACTIONS[self.action][0] == 'arrived'
                and len(events.arrivals) < self.arrivals_needed()):
            require(self.travel_sent_at is not None and now-self.travel_sent_at < STOCK_TRAVEL_SECONDS,
                    'Zone travel to map %s did not arrive within %d seconds'
                    % (self.ACTIONS[self.action][1], STOCK_TRAVEL_SECONDS))
            require(now-self.ready_at-character.initial_zone_seconds(events, now) < INTERACTION_SECONDS,
                    'Host character creation exceeded twenty-minute interaction bound')
            self.resend_travel(connection, now)
            return
        if self.holding_for_spare(events, now):
            require(now-self.ready_at-character.initial_zone_seconds(events, now) < INTERACTION_SECONDS,
                    'Host character creation exceeded twenty-minute interaction bound')
            return
        before = self.action
        super().on_frame(connection, frame, events, sequence, captures, now)
        if self.action != before and self.ACTIONS[before][2].startswith('submit_stock_travel_'):
            self.travel_sent_at = time.monotonic()

    def custom_action(self, kind, value, name, connection, frame, events, sequence, now):
        if kind == 'arrived':
            arrival = events.arrivals[self.arrivals_needed()-1]
            require(trip_arrived((value,), arrival), 'Zone travel arrived on another map')
            self.result['stock_travel_arrivals'].append(dict(arrival, frame_sequence=sequence,
                host_seconds=round(now-self.travel_sent_at, 3)))
            return True
        return super().custom_action(kind, value, name, connection, frame, events, sequence, now)


def read_controller_state(path):
    """The client's state file for the controller HUD (patch 0140), as the app reads it: a summary."""
    require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 16 * 1024,
            'The client wrote no controller state file')
    lines = path.read_bytes().decode('ascii', errors='replace').replace('\r\n', '\n').split('\n')
    require(lines[0] == 'COHHUD 1' and lines[-2:] == ['end', ''], 'The controller state file is not whole')
    fields = [line.split(' ') for line in lines[1:-2]]
    game = next((row for row in fields if row[0] == 'game' and len(row) == 3), None)
    slots = [row for row in fields if row[0] == 'slot' and len(row) >= 6]
    # 0.13.100: the pictures the state names (slots, the hero's powers, inspirations) and the look line.
    icons = [row for row in fields if row[0] == 'icon' and len(row) == 4]
    named = [row for row in fields if row[0] in ('power', 'insp') and len(row) >= 3]
    keys = sorted({row[3] for row in icons} | {row[1] for row in named})
    pictures = [read_controller_picture(path.parent, key) for key in keys]
    return {'look': next((row[1] for row in fields if row[0] == 'look' and len(row) == 2), None),
            # 14.0.1 (patch 0144): the hero whose binds the game loaded itself, and the hero's side.
            'binds': next((int(row[1]) for row in fields if row[0] == 'binds' and len(row) == 2 and row[1].isdigit()), None),
            'side': next((row[1] for row in fields if row[0] == 'side' and len(row) == 2), None),
            # 14.0.3 (patch 0146): the sum of the bind file the game loaded last, and whether its chat line is open.
            'bindsfile': next((row[1] for row in fields if row[0] == 'bindsfile' and len(row) == 2), None),
            'chat': next((row[1] for row in fields if row[0] == 'chat' and len(row) == 2), None),
            'icons': len(icons), 'powers': sum(row[0] == 'power' for row in named), 'insps': sum(row[0] == 'insp' for row in named),
            'pictures': {'keys': len(keys), 'valid': sum(item is not None for item in pictures),
                         'sizes': sorted({'%dx%d' % (item['width'], item['height']) for item in pictures if item is not None}),
                         'first': icons[0][3] if icons else None},
            'bytes': path.stat().st_size, 'age_seconds': round(time.time() - path.stat().st_mtime, 3),
            'seq': next((int(row[1]) for row in fields if row[0] == 'seq' and len(row) == 2 and row[1].isdigit()), None),
            'game': None if game is None else [int(game[1]), int(game[2])],
            'ui': next((row[1] for row in fields if row[0] == 'ui' and len(row) == 2), None),
            'trays': sorted(row[1] + ':' + row[2] for row in fields if row[0] == 'tray' and len(row) == 3),
            'slots': len(slots), 'first_slot': ' '.join(slots[0])[:80] if slots else None}


def read_controller_picture(folder, key):
    """One picture file of the client (patch 0142) as the app's CpIconStore reads it, or None."""
    if not CONTROLLER_ICON_KEY.fullmatch(key):
        return None
    path = folder / (CONTROLLER_ICON_PREFIX + key + CONTROLLER_ICON_SUFFIX)
    if not path.is_file() or path.is_symlink() or not CONTROLLER_ICON_HEAD + 4 <= path.stat().st_size <= CONTROLLER_ICON_HEAD + 128 * 128 * 4:
        return None
    data = path.read_bytes()
    width, height = int.from_bytes(data[8:10], 'little'), int.from_bytes(data[10:12], 'little')
    if (data[:8] != b'COHICON1' or data[12:16] != bytes(4) or not 1 <= width <= 128 or not 1 <= height <= 128
            or len(data) != CONTROLLER_ICON_HEAD + width * height * 4):
        return None
    pixels = data[CONTROLLER_ICON_HEAD:]
    return {'key': key, 'width': width, 'height': height, 'sha256': hashlib.sha256(data).hexdigest(),
            'opaque_pixels': sum(1 for at in range(3, len(pixels), 4) if pixels[at] == 255),
            'clear_pixels': sum(1 for at in range(3, len(pixels), 4) if pixels[at] == 0),
            'colours': len({pixels[at:at + 3] for at in range(0, len(pixels), 4)}), 'data': data}


class ReopenEvents(character.CharacterEvents):
    def __init__(self, path, session):
        super().__init__(path, session)
        self.relocated_generation = 0
        self.reentries = []
        self.switches = []

    def consume(self, event):
        if event.get('session_id') == self.session and event.get('type') == 'hero_switch_verified':
            # 14.0.16: the one record the app adopts the hero from; it comes before the arrival it
            # causes and before hero_switched, and names a baseline for the hero that entered.
            verified = self.__dict__.setdefault('switches_verified', [])
            require(self.active and event.get('format') == 1 and event.get('account') == 'COHLOCAL'
                    and type(event.get('character_id')) is int and event['character_id'] > 0
                    and type(event.get('from_character_id')) is int and event['from_character_id'] != event['character_id']
                    and event.get('switches') == len(verified) + 1 == len(self.switches) + 1
                    and type(event.get('client_pid')) is int and type(event.get('map_id')) is int
                    and type(event.get('same_map')) is bool and type(event.get('created_in_session')) is bool
                    and (event['created_in_session'] or event.get('baseline_character_id') == event['character_id']),
                    'The verified hero switch is foreign, incomplete or out of order')
            verified.append(event['character_id'])
            return
        if event.get('session_id') == self.session and event.get('type') == 'hero_switched':
            # 14.0.4: another saved hero entered from the game's character list and the guest follows it.
            require(len(self.__dict__.get('switches_verified', [])) == len(self.switches) + 1
                    and self.switches_verified[-1] == event.get('character_id'),
                    'The hero switch was not announced as verified first')
            require(self.active and self.connected_generation == 1 and self.saved_generation == 0
                    and event.get('account') == 'COHLOCAL' and type(event.get('character_id')) is int
                    and event['character_id'] > 0 and type(event.get('from_character_id')) is int
                    and event['from_character_id'] != event['character_id'] and type(event.get('map_id')) is int
                    and type(event.get('name')) is str and 3 <= len(event['name']) <= 20
                    and event.get('switches') == len(self.switches) + 1,
                    'The hero switch is foreign or out of order')
            self.switches.append({key: event.get(key) for key in ('character_id', 'name', 'map_id', 'from_character_id',
                                                                  'from_rows_verified', 'switches')})
            return
        if event.get('session_id') == self.session and event.get('type') == 'hero_reentered':
            # 0.13.99: the session's hero came back from the game's character list.
            require(self.active and self.connected_generation == 1 and self.saved_generation == 0
                    and event.get('character_id') == self.character_id == 1 and event.get('name') == character.CHARACTER
                    and event.get('account') == 'COHLOCAL' and type(event.get('map_id')) is int
                    and event.get('logins_in_session') == len(self.reentries) + 2,
                    'The return from the character list is foreign or out of order')
            self.reentries.append({key: event[key] for key in ('map_id', 'logins_in_session')})
            return
        if event.get('session_id') == self.session:
            if event.get('type') == 'character_connected':
                require(event.get('character_id') == 1 and type(event.get('baseline_character_id')) is int
                        and event['baseline_character_id'] == 1
                        and event.get('reopen_verified') is True and event.get('existing_character_verified') is True,
                        'Connected character differs from the persistent character baseline')
            elif event.get('type') == 'character_relocated':
                require(self.active and self.connected_generation == 1 and self.saved_generation == 0
                        and self.relocated_generation == 0 and type(event.get('client_pid')) is int
                        and event['client_pid'] == self.client_pid and event.get('character_id') == self.character_id == 1
                        and event.get('name') == character.CHARACTER and event.get('account') == 'COHLOCAL'
                        and type(event.get('map_id')) is int and event['map_id'] == 1
                        and all(event.get(name) is True for name in ('ordinary_stuck_observed',
                            'on_atlas_safe_position', 'stable_ground_verified')),
                        'Relocation event lacks current owned native stable-position evidence')
                self.relocated_generation = 1
                return
            elif event.get('type') == 'character_saved':
                require(self.relocated_generation == 1, 'Reopened character save preceded stable native relocation')
        super().consume(event)


class SwitchInteraction(StockTravelReopenInteraction):
    """14.0.4: the first hero, the other saved hero from the character list, and the first hero again (no trips)."""
    ACTIONS = character.CharacterInteraction.LOGIN_ACTIONS + reopen_actions(switch=True)


class StockTravelReopenEvents(ReopenEvents):
    """Follow the guest's stock_travel arrivals; the save must come after the round trip."""
    def __init__(self, path, session):
        super().__init__(path, session)
        self.arrivals = []
        self.spare_status = None

    def consume(self, event):
        if event.get('session_id') == self.session and event.get('type') == 'character_spare_zone':
            if event.get('status') in ('loading', 'warm', 'assigned', 'dropped'):
                self.spare_status = event['status']
            return
        if (event.get('session_id') == self.session and event.get('type') == 'character_zoning'
                and event.get('status') == 'arrived'):
            trips = travel_trips()
            expected = trips[len(self.arrivals)] if len(self.arrivals) < len(trips) else None
            origin = 1 if not self.arrivals else self.arrivals[-1]['current_map_id']
            require(self.active and self.connected_generation == 1 and self.saved_generation == 0
                    and self.relocated_generation == 0 and expected is not None
                    and event.get('travel_method') == 'stock_travel'
                    and type(event.get('client_pid')) is int and event['client_pid'] == self.client_pid
                    and event.get('character_id') == 1 and event.get('epoch') == len(self.arrivals)+1
                    and trip_arrived(expected, event)
                    and event.get('target_map_id') == event.get('current_map_id')
                    and event.get('from_map_id') == origin
                    and event.get('current_map_verified') is True
                    and event.get('character_identity_preserved') is True,
                    'Zone travel arrival is foreign, out of order or unverified')
            self.arrivals.append({key: event[key] for key in ('epoch', 'current_map_id', 'from_map_id',
                                                               'generated_utc_ms')})
            if event.get('mission_map') is True:
                self.arrivals[-1]['mission_map'] = True
            return
        if event.get('session_id') == self.session and event.get('type') == 'character_relocated':
            require(len(self.arrivals) == len(travel_trips()), 'Stuck recovery preceded the zone travel round trip')
        super().consume(event)


def validate_world_supplement(report, manifest):
    world = host.assets_tool.world_tools()
    contract = manifest.get('armport_world_contract') or world.bundle_contract()
    require(all(manifest.get('files', {}).get(name) == pin for name, pin in
            ((world.ARCHIVE, contract['archive_pin']), (world.MANIFEST, contract['manifest_pin']))),
            'World inputs differ from the reviewed exact APK package')
    # extract_apk_assets already verifies the complete world archive extracted
    # from this exact APK. Runtime checkouts only retain its committed metadata;
    # do not require a second copy of the ignored 200 MB source archive.
    pinned = manifest.get('armport_world_manifest') or world.read_manifest(host.ROOT/'assets'/world.MANIFEST)
    receipt = report.get('atlas_world_supplement')
    expected = {'format': 1, 'scope': contract['scope'],
        'manifest_sha256': contract['manifest_pin']['sha256'], 'archive_sha256': contract['archive_pin']['sha256'],
        'file_count': contract['file_count'], 'payload_bytes': contract['payload_bytes'],
        'verified_file_count': contract['file_count'], 'files_sha256': contract['files_sha256'],
        'normalized_mtime_epoch': 1767225600, 'imported_files_modified': False,
        'worktree_identity_modified': False, 'accepted_cache_archive_modified': False, 'runtime_visual_validated': False,
        'visual_scope': pinned['visual_scope']}
    require(isinstance(receipt, dict) and set(receipt) == set(expected) | {'installed_files', 'reused_files', 'worktree', 'cache_refresh'}
            and all(type(receipt.get(name)) is type(value) and receipt[name] == value for name, value in expected.items()),
            'Missing world installation identity or preservation receipt')
    require(all(type(receipt[name]) is int and 0 <= receipt[name] <= contract['file_count']
                for name in ('installed_files', 'reused_files'))
            and receipt['installed_files']+receipt['reused_files'] == contract['file_count'],
            'World installation count differs')
    worktree = report.get('client_worktree', {})
    identities = [worktree.get('import', {}).get('receipt_sha256'), worktree.get('package_sha256'),
                  worktree.get('cache_archive_sha256'), worktree.get('prerequisites_archive_sha256')]
    require(all(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) for value in identities)
            and worktree.get('normalized_mtime_epoch') == expected['normalized_mtime_epoch'],
            'World supplement lost the accepted worktree input identity')
    key = hashlib.sha256((''.join(identities)+str(expected['normalized_mtime_epoch'])).encode()).hexdigest()[:24]
    expected_key = manifest.get('armport_expected_worktree_key', 'client-work-'+key)
    require(isinstance(expected_key, str) and re.fullmatch(r'client-work-[0-9a-f]{24}', expected_key),
            'Invalid host-verified worktree identity')
    require(receipt['worktree'] == expected_key, 'World supplement was installed into another private tree')
    proof = report.get('character_reopen', report.get('character_creation', {}))
    require(proof.get('private_map_data', {}).get('source_worktree') == receipt['worktree']
            and proof['private_map_data'].get('imported_inputs_readonly') is True,
            'Owned MapServer did not mirror the supplemented private client tree')
    refresh = receipt['cache_refresh']
    require(isinstance(refresh, dict) and set(refresh) == {'policy', 'performed', 'removed_files', 'removed_bytes',
                'removed_inventory_sha256', 'accepted_cache_archive_modified'}
            and refresh.get('policy') == WORLD_CACHE_POLICY and refresh.get('accepted_cache_archive_modified') is False
            and type(refresh.get('performed')) is bool
            and type(refresh.get('removed_files')) is int and 0 <= refresh['removed_files'] <= 20000
            and type(refresh.get('removed_bytes')) is int and 0 <= refresh['removed_bytes'] <= 512*1024**2
            and isinstance(refresh.get('removed_inventory_sha256'), str)
            and re.fullmatch('[0-9a-f]{64}', refresh['removed_inventory_sha256']),
            'World private-cache refresh receipt is incomplete or unbounded')


def require_powers_taken(proof, baseline, powers_taken):
    """14.0.22: the save of a session whose server was to take these powers from the saved hero.

    CI's hero is made holding one power that came with the account; the next session's login pass
    takes it, so that save's power rows differ from the baseline. The save must have exactly these
    powers fewer and every other power as it was: the guest's saved_power_changes (a power is one
    whole selected row without its packing indexes), bound to the baseline's and the save's own
    rows by their hashes and counts."""
    wanted = sorted(name.casefold() for name in powers_taken)
    changes = proof.get('saved_power_changes')
    hashes = [section.get('table_sha256', {}).get('powers') for section in (baseline, proof)]
    counts = [section.get('row_counts', {}).get('powers') for section in (baseline, proof)]
    require(isinstance(changes, dict) and changes.get('format') == 1
            and all(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) for value in hashes)
            and hashes[0] != hashes[1]
            and [changes.get('before_sha256'), changes.get('after_sha256')] == hashes
            and all(type(value) is int for value in counts) and counts[1] == counts[0] - len(wanted) > 0
            and [changes.get('rows_before'), changes.get('rows_after')] == counts
            and type(changes.get('removed_count')) is int and changes['removed_count'] == len(wanted)
            and type(changes.get('added_count')) is int and changes['added_count'] == 0 and changes.get('added') == []
            and isinstance(changes.get('removed'), list)
            and sorted(str(name).casefold() for name in changes['removed']) == wanted,
            'Saved powers differ from the pre-reopen baseline by more or less than the powers this session was to take: '
            + json.dumps({'to_take': wanted, 'row_counts': counts, 'changes': changes}, sort_keys=True)[:700])


def validate_report(report, session, manifest, *, finish_request=None, heroes=1, powers_taken=()):
    # heroes (0.13.87): how many heroes the account held at the start; the session follows one of them.
    # powers_taken (14.0.22): the full names of the powers this session's server was to take from
    # the saved hero; its saved power rows then differ by exactly these (require_powers_taken).
    require(type(heroes) is int and 1 <= heroes <= 36, 'Invalid expected hero count')
    require(report.get('scope') == 'actual_character_reopen_guest'
            and report.get('diagnostic_mode') == 'actual_character_reopen', 'Wrong reopen report scope')
    # Retain every creation-mode startup, current-client, ordinary logout,
    # committed SQL, owned process and asset identity check before adding reuse.
    common = copy.deepcopy(report)
    common.update(scope='actual_character_creation_guest', diagnostic_mode='actual_character_creation',
                  character_creation=report.get('character_reopen'))
    character.validate_report(common, session, manifest, finish_request=finish_request)
    validate_world_supplement(report, manifest)
    local = report['local_login']
    proof = report['character_reopen']
    baseline = proof.get('baseline', {})
    require(local.get('profile_reused') is True and local.get('character_count') == heroes,
            'Reopening did not reuse the saved one-character profile')
    require(proof.get('character_id') == 1
            and all(type(proof.get(name)) is int and proof[name] == 1
                    for name in ('before_character_id', 'baseline_character_id'))
            and type(proof.get('baseline_character_count')) is int and proof['baseline_character_count'] == heroes
            and type(baseline.get('character_id')) is int and baseline['character_id'] == 1
            and type(baseline.get('auth_id')) is int and baseline['auth_id'] == proof.get('auth_id')
            and all(proof.get(name) is True for name in ('reopen_verified', 'existing_character_verified',
                'preserved_existing_identity', 'native_client_ready_observed', 'powers_preserved', 'costume_preserved',
                'selected_rows_preserved', 'ordinary_stuck_observed', 'on_atlas_safe_position',
                'stable_ground_verified', 'committed_safe_position_verified')),
            'Reopening lost the original character identity, powers, costume or native CLIENT_READY')
    require(type(baseline.get('login_count')) is int and baseline['login_count'] >= 1
            and type(proof.get('before_login_count')) is int and proof['before_login_count'] == baseline['login_count']
            and type(proof.get('login_count')) is int
            and proof.get('logins_in_session', 1) == (2 if probe_requested(RELOG_PROBE_ENV) else 1)
            and proof['login_count'] == baseline['login_count'] + proof.get('logins_in_session', 1),
            'Character reopening did not increment the existing ordinary login count once for each login')
    for name in ('snapshot_sha256', 'identity_sha256'):
        require(isinstance(baseline.get(name), str) and re.fullmatch('[0-9a-f]{64}', baseline[name]),
                'Missing saved baseline identity: '+name)
    for table in ('powers', 'costumeparts'):
        if table == 'powers' and powers_taken:
            require_powers_taken(proof, baseline, powers_taken)
            continue
        require(proof.get('table_sha256', {}).get(table) == baseline.get('table_sha256', {}).get(table)
                and proof.get('row_counts', {}).get(table) == baseline.get('row_counts', {}).get(table),
                'Saved '+table+' differ from the pre-reopen baseline')


def validate_observer(observer, report, interaction=None):
    interaction = interaction or ReopenInteraction
    require(observer.get('failure') is None and observer.get('terminal_event_observed') is True
            and observer.get('client_pid') == report['client_launch']['pid'], 'Reopen observer did not complete')
    script = observer['interaction_script']
    checks = script.get('account_entry_checks', [])
    require(1 <= len(checks) <= character.ACCOUNT_ENTRY_ATTEMPTS
            and all(check.get('accepted') is False for check in checks[:-1])
            and checks[-1].get('accepted') is True
            and all(check.get('attempt') == index+1 and check.get('expected_account') == 'COHLOCAL'
                    and check.get('session_id') == report['session_id']
                    and check.get('client_pid') == observer['client_pid'] for index, check in enumerate(checks)),
            'Reopen login lacks exact rendered COHLOCAL evidence')
    names = [action[2] for action in interaction.ACTIONS]
    retry_start, account_check = names.index('preposition_account'), names.index('verify_rendered_account')
    expected = names[:retry_start]+names[retry_start:account_check]*len(checks)+names[account_check:]
    require(script.get('script_completed') is True and [step['action'] for step in script['steps']] == expected
            and script.get('finish_request', {}).get('client_pid') == observer['client_pid']
            and len(script.get('ocr_buttons', [])) == (2 if probe_requested(RELOG_PROBE_ENV) else 1)
            and all(button.get('label') == character.CHARACTER for button in script['ocr_buttons']),
            'Existing-character UI script did not finish')
    modal = script.get('atlas_help_checks', [])
    require(len(modal) == 4 and modal[-1].get('found') is False
            and [check.get('action') for check in modal] == ['check_atlas_help_1', 'check_atlas_help_2',
                'check_atlas_help_3', 'verify_atlas_help_dismissed']
            and all(type(check.get('found')) is bool and check.get('session_id') == report['session_id']
                    and check.get('client_pid') == observer['client_pid'] and check.get('label') == 'OK' for check in modal),
            'Atlas help popup dismissal lacks bounded fresh rendered-button evidence')
    for field, action in (('stuck_request', 'stuck'), ('logout_request', 'quittologin')):
        receipt = script.get(field, {})
        require(set(receipt) == {'format', 'session_id', 'client_pid', 'character_id', 'action', 'sent_utc_ms'}
                and receipt['format'] == 1 and receipt['session_id'] == report['session_id']
                and receipt['client_pid'] == observer['client_pid'] and receipt['character_id'] == 1
                and receipt['action'] == action and type(receipt['sent_utc_ms']) is int and receipt['sent_utc_ms'] > 0,
                'Missing exact ordinary '+action+' delivery receipt')
    require(script['logout_request']['sent_utc_ms'] > script['stuck_request']['sent_utc_ms'],
            'Logout preceded ordinary stuck recovery delivery')
    for name in ('post_login_captures', 'connected_captures', 'world_after_stuck_captures', 'post_save_captures'):
        captures = script.get(name, [])
        require(len(captures) == 3 and len({item['frame_sequence'] for item in captures}) == 3
                and all(item['session_id'] == report['session_id'] and item['client_pid'] == observer['client_pid']
                        and item['proof_event_generation'] == 1 and item['width'] == 800 and item['height'] == 600
                        and item['frame_generation'] == captures[0]['frame_generation'] for item in captures)
                and captures[-1]['elapsed_since_ready']-captures[0]['elapsed_since_ready'] >= 2,
                'Missing fresh current-client reopen proof images: '+name)
    if interaction is StockTravelReopenInteraction:
        arrivals = script.get('stock_travel_arrivals', [])
        trips = travel_trips()
        require(len(arrivals) == len(trips) and all(trip_arrived(trip, item) for trip, item in zip(trips, arrivals))
                and [item.get('epoch') for item in arrivals] == list(range(1, len(trips)+1))
                and all(type(item.get('host_seconds')) is float and 0 <= item['host_seconds'] < STOCK_TRAVEL_SECONDS
                        for item in arrivals),
                'Zone travel round trip lacks its guest arrivals')
        resends = script.get('stock_travel_resends', [])
        require(isinstance(resends, list) and len(resends) <= len(trips) * len(STOCK_TRAVEL_RESEND_SECONDS)
                and all(isinstance(item, dict) and item.get('map_id') in [trip[0] for trip in trips]
                        and item.get('keys') in ('enter', 'command_and_enter')
                        and type(item.get('seconds_after_submit')) is float
                        and STOCK_TRAVEL_RESEND_SECONDS[0] <= item['seconds_after_submit'] < STOCK_TRAVEL_SECONDS
                        for item in resends),
                'Zone travel resend record is malformed')
        travel = script.get('travel_help_checks', [])
        require(len(travel) == len(trips) and all(type(check.get('found')) is bool for check in travel),
                'Zone travel help checks are incomplete')
    stuck = next(step['after_frame_sequence'] for step in script['steps'] if step['action'] == 'submit_ordinary_stuck')
    require(min(item['frame_sequence'] for item in script['world_after_stuck_captures']) > stuck,
            'World images preceded ordinary stuck command delivery')


def persistent_profile_identity(work):
    root = work/'state/diagnostic'
    directories = ('android-local-login', 'android-local-login/pgdata', 'wine')
    files = ('android-local-login/profile.json', 'android-local-login/pgdata/PG_VERSION', 'wine/.coh-wine-ready.json')
    result = {'directories': {}, 'files': {}}
    for name in directories:
        path = root/name
        require(path.is_dir() and not path.is_symlink(), 'Persistent restart directory is absent or linked')
        info = path.stat()
        result['directories'][name] = {'device': info.st_dev, 'inode': info.st_ino}
    for name in files:
        path = root/name
        require(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= 4096,
                'Persistent restart identity file is absent, linked or oversized')
        result['files'][name] = {'bytes': path.stat().st_size, 'sha256': host.digest(path)}
    require(json.loads((root/'android-local-login/profile.json').read_text()).get('initialized') is True,
            'Persistent restart profile was not initialized')
    require(not (root/'android-local-login/pgdata/postmaster.pid').exists(), 'PostgreSQL survived first-session cleanup')
    require(not (work/'socket/view.sock').exists(), 'First-session graphical display survived cleanup')
    return result


def reopen_command(command, previous_session, session):
    result = list(command)
    require(result.count('/opt/coh/character_creation_diagnostic.py') == 1
            and result.count(previous_session) == 1 and previous_session != session,
            'Reopen command does not describe exactly the prior guest session')
    result[result.index('/opt/coh/character_creation_diagnostic.py')] = '/opt/coh/character_reopen_diagnostic.py'
    result[result.index(previous_session)] = session
    return result


def reset_session_requests(state):
    # Remove only the successfully completed session's small delivery receipts.
    # Persistent profiles, game worktrees, SQL, reports and caches remain intact.
    removed = []
    for name in ('interaction-finish.json', 'character-logout.json', 'character-relocation.json', 'stop-request'):
        path = state/name
        require(not path.is_symlink(), 'Linked prior-session request refused')
        if path.exists():
            require(path.is_file() and path.stat().st_size <= 4096, 'Oversized prior-session request refused')
            path.unlink(); removed.append(name)
    return removed


def archive_completed_reports(state, session):
    destination = state/'completed-session-reports'/session
    require(not destination.exists() and not destination.is_symlink(), 'Completed-session archive is not fresh')
    destination.mkdir(mode=0o700, parents=True)
    for name, limit in (('latest-report.json', 2*1024*1024), ('report.zip', character.CHARACTER_EVIDENCE_LIMIT+4*1024*1024)):
        source = state/name
        require(source.is_file() and not source.is_symlink() and source.stat().st_size <= limit,
                'Completed creation report is absent, linked or oversized')
        if name == 'latest-report.json':
            require(json.loads(source.read_text()).get('session_id') == session,
                    'Completed creation report belongs to another session')
        source.rename(destination/name)
    return destination.relative_to(state).as_posix()


def validate_continuity(created, reopened, before, after):
    require(created['session_id'] != reopened['session_id'], 'Reopening reused the creation session identity')
    require(before == after, 'Persistent PostgreSQL or Wine profile was replaced between real sessions')
    saved = created['character_creation']
    proof = reopened['character_reopen']
    baseline = proof['baseline']
    require(saved['character_id'] == baseline['character_id'] == proof['character_id'] == 1
            and saved['auth_id'] == baseline['auth_id'] == proof['auth_id'],
            'Reopening did not select the character saved by the first graphical session')
    require(baseline['snapshot_sha256'] == saved['snapshot_sha256']
            and baseline['table_sha256'] == saved['table_sha256'] and baseline['row_counts'] == saved['row_counts'],
            'Pre-reopen SQL baseline differs from the real first-session committed save')
    require(created['cleanup_complete'] is True and all(created['cleanup'].values())
            and reopened['local_login']['profile_reused'] is True,
            'Reopening preceded owned first-session cleanup or replaced its profile')


def run_session(command, environment, work, evidence, session, manifest, deadline, reopening=False):
    evidence.mkdir(parents=True)
    process = observer = failure = report = None
    started = time.monotonic()
    with (evidence/'host-client.log').open('w') as log:
        try:
            process = subprocess.Popen(command, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            socket_path = work/'socket/view.sock'
            while not socket_path.exists():
                require(process.poll() is None and time.monotonic() < deadline, 'Guest exited before restart display socket')
                time.sleep(.1)
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
                connection.settimeout(90); connection.connect(str(socket_path))
                observer = character.observe_rfb(connection, session, process, deadline, evidence,
                    evidence/'host-client.log', work/'state/interaction-finish.json',
                    ReopenInteraction if reopening else None, ReopenEvents if reopening else None)
            if reopening:
                observer['scope'] = 'host_external_unix_rfb_graphical_character_reopen'
            require(observer.get('failure') is None, observer.get('failure') or 'Graphical restart observer failed')
            require(process.wait(timeout=max(1, deadline-time.monotonic())) == 0, 'Restart guest exited unsuccessfully')
            report = json.loads((work/'state/latest-report.json').read_text())
            (validate_report if reopening else character.validate_report)(report, session, manifest)
            if not reopening:
                validate_world_supplement(report, manifest)
            (validate_observer if reopening else character.validate_observer)(observer, report)
            require(not socket_path.exists(), 'Private restart display socket survived cleanup')
        except Exception as error:
            failure = {'type': type(error).__name__, 'message': str(error)}
            raise
        finally:
            cleanup = character.stop_guest(process, work/'state')
            export = character.export_guest_evidence(work/'state', evidence, session)
            result = {'format': 1, 'status': 'failed' if failure else 'passed', 'session_id': session,
                'scope': 'host_existing_character_reopen' if reopening else 'host_graphical_character_creation_seed',
                'external_observer': observer, 'failure': failure, 'host_cleanup': cleanup,
                'guest_evidence_export': export, 'elapsed_seconds': round(time.monotonic()-started, 3)}
            (evidence/'host-session-report.json').write_text(json.dumps(result, indent=2)+'\n')
    return report, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('apk', 'build-report', 'proot', 'work', 'evidence', 'archive'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--repository-commit', required=True)
    parser.add_argument('--startup-timeout-seconds', type=int, default=900, choices=range(120, 901))
    parser.add_argument('--interaction-seconds', type=int, default=INTERACTION_SECONDS, choices=(INTERACTION_SECONDS,))
    parser.add_argument('--timeout-seconds', type=int, default=OVERALL_SECONDS, choices=(OVERALL_SECONDS,))
    args = parser.parse_args()
    require(platform.machine().lower() in ('aarch64', 'arm64'), 'Native ARM64 Linux required')
    require(shutil.which('tesseract') is not None, 'Hosted graphical driver requires tesseract-ocr')
    require(not args.work.exists() and not args.work.is_symlink(), 'Fresh private restart work required')
    args.work = args.work.resolve(); args.proot = args.proot.resolve(); args.evidence = args.evidence.resolve()
    args.work.mkdir(parents=True); args.evidence.mkdir(parents=True, exist_ok=True)
    start = time.monotonic(); deadline = start+OVERALL_SECONDS
    sessions = []; failure = continuity = manifest = assets = None
    first_session, next_session = secrets.token_hex(16), secrets.token_hex(16)
    require(first_session != next_session, 'Fresh distinct restart sessions required')
    try:
        manifest, assets, imports = host.extract_apk_assets(args.apk, args.work/'apk-assets', args.build_report, args.repository_commit)
        data = host.import_game_data(imports, args.archive.resolve(), args.work, args.evidence)
        command, environment = character.make_command(args.work, assets, args.proot, first_session, data, args.startup_timeout_seconds)
        created, seed_result = run_session(command, environment, args.work, args.evidence/'creation', first_session, manifest, deadline)
        sessions.append(seed_result)
        before = persistent_profile_identity(args.work)
        prior_report_archive = archive_completed_reports(args.work/'state', first_session)
        removed = reset_session_requests(args.work/'state')
        require(time.monotonic() < deadline, 'Hosted qualification budget expired before reopening')
        restarted = reopen_command(command, first_session, next_session)
        reopened, reopen_result = run_session(restarted, environment, args.work, args.evidence/'reopen', next_session,
                                             manifest, deadline, reopening=True)
        sessions.append(reopen_result)
        after = persistent_profile_identity(args.work)
        validate_continuity(created, reopened, before, after)
        continuity = {'same_persistent_profile': True, 'fully_stopped_between_sessions': True,
            'same_character_id': 1, 'same_auth_id': created['character_creation']['auth_id'],
            'created_snapshot_sha256': created['character_creation']['snapshot_sha256'],
            'reopen_baseline_snapshot_sha256': reopened['character_reopen']['baseline']['snapshot_sha256'],
            'existing_powers_and_costume_preserved': True, 'prior_requests_removed': removed,
            'prior_report_archive': prior_report_archive,
            'profile_identity_before': before, 'profile_identity_after': after,
            'synthetic_character_rows': False, 'new_creation_requested_during_reopen': False}
    except Exception as error:
        failure = {'type': type(error).__name__, 'message': str(error)}
        raise
    finally:
        result = {'format': 1, 'status': 'failed' if failure else 'passed',
            'scope': 'exact_apk_graphical_character_reopen_native_arm64', 'repository_commit': args.repository_commit,
            'apk_sha256': host.digest(args.apk),
            'runtime_manifest_sha256': host.digest(assets/'runtime-manifest.json') if assets else None,
            'creation_session_id': first_session, 'session_id': next_session, 'sessions': sessions,
            'persistent_reopen_continuity': continuity, 'failure': failure,
            'elapsed_seconds': round(time.monotonic()-start, 3), 'overall_timeout_seconds': OVERALL_SECONDS,
            'android_execution_validated': False, 'android_surface_validated': False,
            'character_reopen_visual_validated': False, 'atlas_scene_visual_validated': False,
            'collision_validated': False, 'gameplay_validated': False}
        (args.evidence/'host-client-report.json').write_text(json.dumps(result, indent=2)+'\n')


if __name__ == '__main__':
    main()
