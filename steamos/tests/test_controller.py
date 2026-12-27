"""The controller layer without the game: python3 -m unittest discover -s steamos/tests

Compiles steamos/controller (all but the game's side) with this system's C compiler and plays it
through tests/controller_probe.c. Skipped where there is no compiler.
"""
import json
import lzma
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCES = HERE.parent / 'controller'
JAVA = HERE.parents[1] / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
COMPILER = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')

UP, DOWN, LEFT, RIGHT, MENU, VIEW, L3, R3, LB, RB = 'DUP', 'DDOWN', 'DLEFT', 'DRIGHT', 'START', 'VIEW', 'L3', 'R3', 'LB', 'RB'
ORDER = ['DUP', 'DLEFT', 'DRIGHT', 'DDOWN', 'A', 'B', 'X', 'Y', 'LB', 'RB', 'L3', 'R3', 'VIEW', 'START']
NATIVES = ['MOUSE_LEFT', 'MOUSE_RIGHT', 'ESCAPE', 'TAB', 'ENTER', 'CHAT', 'KEYBOARD', 'MENU', 'WHEEL_UP', 'WHEEL_DOWN',
           'LOOK_TOGGLE', 'CHAT_CLOSE', 'UP', 'DOWN', 'LEFT', 'RIGHT', 'CLOSE', 'YES', 'PLACES']


@unittest.skipUnless(COMPILER, 'no C compiler here')
class Controller(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.probe = Path(cls.folder.name) / 'probe'
        subprocess.run([COMPILER, '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-missing-field-initializers', '-O1', '-o', cls.probe,
                        HERE / 'controller_probe.c', *(SOURCES / f'cohpad_{name}.c' for name in ('scheme', 'input', 'spots', 'shapes', 'hud', 'edit')),
                        '-lm'], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def ask(self, *words):
        return subprocess.run([self.probe, *words], capture_output=True, text=True, check=True).stdout

    def play(self, *steps):
        """Each step is a line for the probe, or buttons to press together: 'A', 'LT+A'. Returns what came out."""
        lines = ['run 16']      # the controller is there before anything is pressed
        for step in steps:
            if re.fullmatch(r'[A-Z0-9+]+', step):
                names = step.split('+')
                lines += [self.held(*(n for n in names[:-1])), 'run 32', self.held(*names), 'run 96', self.held(*names[:-1]), 'run 32', self.held()]
            else:
                lines.append(step)
        lines.append('run 16')
        text = subprocess.run([self.probe], input='\n'.join(lines) + '\n', capture_output=True, text=True, check=True).stdout
        return [re.sub(r'native (\d+) (\d)', lambda m: f'{NATIVES[int(m[1])]} {"down" if m[2] == "1" else "up"}', line)
                for line in text.splitlines()]

    @staticmethod
    def held(*names):
        bits = sum(1 << ORDER.index(name) for name in names if name in ORDER)
        return f'buttons {bits:x}\ntriggers {int("LT" in names)} {int("RT" in names)}'

    def shown(self, *steps):
        line = [line for line in self.play(*steps, 'run 16', 'show') if line.startswith('set ')][-1]
        words = line.split(' hint ')
        values = words[0].split()
        state = dict(zip(values[0:16:2], values[1:16:2]), hint=words[1])
        state['cursor'] = tuple(int(v) for v in re.search(r'cursor (-?\d+) (-?\d+)', line).groups())
        return state

    def layout(self, change):
        data = json.loads(self.ask('default'))
        change(data)
        path = Path(self.folder.name) / 'layout.json'
        path.write_text(json.dumps(data))
        return f'layout {path}'

    # ---- layouts ----

    def test_the_default_layout_is_the_thors(self):
        data = json.loads(self.ask('default'))
        self.assertEqual(data['buttons']['A'], ['jump', 'slot:1', 'altslot:1', 'alt2slot:1'])
        self.assertEqual(data['buttons']['DpadLeft'], ['ring:insp', 'slot:8', 'altslot:8', 'alt2slot:8'])
        self.assertEqual(data['buttons']['R3'], ['native:LookToggle', 'target_enemy_near', None, None])
        if not JAVA.is_dir():
            self.skipTest('the Thor app is not checked out here')
        java = (JAVA / 'CpScheme.java').read_text()
        for name, sets in re.findall(r'd\.set\("(\w+)",(.*?)\);', java):
            wanted = [None if w == 'null' else 'native:LookToggle' if w == 'LOOK_TOGGLE' else w.strip('"') for w in sets.split(',')]
            self.assertEqual(data['buttons'][name], wanted, name)
        for name, slices in re.findall(r'd\.ring\("(travel|pets|windows)",(.*?)\);', java):
            self.assertEqual(data['rings'][name], [s.strip('"') for s in slices.split(',')], name)

    def test_every_action_has_a_command_and_an_icon(self):
        rows = [row.split('|') for row in self.ask('catalog').splitlines()]
        self.assertEqual(len(rows), 84)
        self.assertEqual(len({row[0] for row in rows}), len(rows))
        for ident, label, kind, command, icon, known in rows:
            self.assertTrue(label, ident)
            self.assertEqual(bool(command), kind == '1', ident)
            self.assertTrue(icon in ('slot', 'star') or known == '1', f'{ident}: {icon}')
        if JAVA.is_dir():
            java = (JAVA / 'CpAction.java').read_text()
            for ident, command in re.findall(r'command\("([a-z_]+)","[^"]+","\w+","\w+",\w+,"([^"]+)"\)', java):
                self.assertIn([ident, command], [[row[0], row[3]] for row in rows])

    def test_a_layout_file_is_taken_or_refused_whole(self):
        def swap(data):
            data['buttons']['A'][0], data['buttons']['Y'][0] = data['buttons']['Y'][0], data['buttons']['A'][0]
            data['buttons']['X'][1] = 'power:Fire Blast'
        out = self.play(self.layout(swap), 'A', 'LT+X')
        self.assertEqual(out[0], 'layout taken')
        self.assertEqual(out[1:], ['run follow', 'run powexec_name Fire Blast'])
        for change, word in (
                (lambda d: d['buttons'].pop('B'), 'missing'),
                (lambda d: d['settings'].update(scale=3), 'out of range'),
                (lambda d: d['settings'].update(colour='red'), 'does not know'),
                (lambda d: d['buttons']['A'].__setitem__(0, 'quit'), 'does not know'),
                (lambda d: d['buttons']['A'].__setitem__(0, 'power:Fly$$quit'), 'does not know'),
                (lambda d: d['rings']['pets'].__setitem__(0, 'ring:travel'), 'another ring'),
                (lambda d: d.update(format=2), 'another format')):
            out = self.play(self.layout(change), 'A')
            self.assertIn(word, out[0])
            self.assertEqual(out[1:], ['run +up', 'end +up'], 'the layout before it stays')

    # ---- buttons ----

    def test_the_triggers_choose_the_set(self):
        self.assertEqual(self.play('A', 'LT+A', 'RT+A', 'LT+RT+A'),
                         ['run +up', 'end +up', 'run powexec_slot 1', 'run powexec_altslot 1', 'run powexec_alt2slot 1'])

    def test_a_held_command_ends_even_when_the_set_changed(self):
        self.assertEqual(self.play(self.held('A'), 'run 100', self.held('A', 'LT'), 'run 100', self.held('LT'), 'run 32'),
                         ['run +up', 'end +up'])

    def test_a_trigger_does_not_flutter(self):
        out = self.play('triggers 0.4 0', 'run 16', 'triggers 0.25 0', 'run 16', 'show', 'triggers 0.1 0', 'run 16', 'show')
        self.assertEqual([line.split(' ring')[0] for line in out if line.startswith('set')], ['set 1', 'set 0'])

    def test_an_empty_button_says_so(self):
        self.assertEqual(self.shown('LT+VIEW')['hint'], 'Nothing on LT + View yet (Menu: Controller Buttons)')

    def test_the_left_stick_walks(self):
        out = self.play('sticks 0 -1 0 0', 'run 50', 'sticks 0.9 -0.9 0 0', 'run 50', 'sticks 0 0 0 0', 'run 50')
        self.assertEqual(out, ['run +forward', 'run +right', 'end +forward', 'end +right'])

    def test_everything_is_let_go_when_the_controller_goes(self):
        out = self.play('sticks 0 -1 0 0', self.held('A'), 'run 50', 'connected 0', 'run 50')
        self.assertEqual(sorted(out), ['end +forward', 'end +up', 'run +forward', 'run +up'])

    def test_a_button_held_while_the_zone_loads_means_nothing_after(self):
        out = self.play('world 0 0 0', 'run 50', self.held('A'), 'run 50', 'world 1 0 0', 'run 50', self.held(), 'run 50')
        self.assertEqual(out, ['MOUSE_LEFT down', 'MOUSE_LEFT up'])

    # ---- rings ----

    def test_a_ring_press_point_let_go(self):
        out = self.play(self.held('DUP'), 'run 200', 'sticks 0 0 1 0', 'run 200', 'show', self.held(), 'run 50')
        self.assertIn('ring 0 slice 2', out[0])
        self.assertEqual(out[1:], ['run powexec_name Fly'])

    def test_a_short_press_leaves_the_ring_open(self):
        self.assertEqual(self.shown('DDOWN')['stays'], '1')
        self.assertEqual(self.play('DDOWN', 'DRIGHT', 'A'), ['run toggle enhancements'])
        self.assertEqual(self.shown('DDOWN', 'B')['ring'], '-1')
        self.assertEqual(self.shown('DDOWN', 'DDOWN')['ring'], '-1')

    def test_a_long_press_without_a_choice_uses_nothing(self):
        self.assertEqual(self.play(self.held('DUP'), 'run 600', self.held(), 'run 50'), [])

    def test_the_stick_that_chose_a_slice_does_not_turn_the_camera(self):
        steps = [self.held('DUP'), 'run 200', 'sticks 0 0 1 0', 'run 200', self.held(), 'run 50']
        self.assertEqual(self.shown(*steps)['yaw'], '0.0')
        self.assertEqual(self.shown(*steps, 'sticks 0 0 0 0', 'run 50', 'sticks 0 0 1 0')['yaw'], '180.0')

    # ---- the right stick and the cursor ----

    def test_the_right_stick_turns_or_moves_the_cursor(self):
        self.assertEqual(self.shown('sticks 0 0 1 0', 'run 100')['yaw'], '180.0')
        free = self.shown('R3', 'sticks 0 0 1 0', 'run 500')
        self.assertEqual((free['look'], free['yaw'], free['pointer']), ('0', '0.0', '1'))
        self.assertAlmostEqual(free['cursor'][0], 450, delta=40)        # 1.1 screen heights a second

    def test_the_dead_zone(self):
        state = self.shown('R3', 'sticks 0.1 0.1 0.12 0.12', 'run 500')
        self.assertEqual((state['cursor'], state['pointer']), ((0, 0), '0'))

    def test_the_cursors_buttons_last_four_seconds(self):
        moved = ['R3', 'sticks 0 0 1 0', 'run 100', 'sticks 0 0 0 0']
        self.assertEqual(self.play(*moved, 'A', 'X', 'B'),
                         ['MOUSE_LEFT down', 'MOUSE_LEFT up', 'MOUSE_RIGHT down', 'MOUSE_RIGHT up', 'ESCAPE down', 'ESCAPE up'])
        self.assertEqual(self.play(*moved, 'run 4100', 'A'), ['run +up', 'end +up'])

    def test_a_window_gets_the_cursor(self):
        state = self.shown('world 1 1 0', 'sticks 0 0 1 0', 'run 100')
        self.assertEqual((state['look'], state['pointer']), ('0', '1'))
        self.assertEqual(self.play('world 1 1 0', 'A', 'LB', 'RB'), ['MOUSE_LEFT down', 'MOUSE_LEFT up', 'WHEEL_UP down', 'WHEEL_DOWN down'])

    def test_the_wheel_turns_as_long_as_its_button_is_held(self):
        held = self.play('world 1 1 0', self.held('RB'), 'run 700', self.held(), 'run 200')
        self.assertEqual(set(held), {'WHEEL_DOWN down'})
        self.assertTrue(7 <= len(held) <= 11, len(held))

    def test_the_d_pad_steps_through_a_window_and_opens_rings_outside(self):
        self.assertEqual(self.play('world 1 1 0', 'DUP', 'DRIGHT', 'LT+DUP'), ['UP down', 'RIGHT down', 'run powexec_slot 5'])
        held = self.play('world 1 1 0', self.held('DDOWN'), 'run 700', self.held(), 'run 300')
        self.assertEqual(set(held), {'DOWN down'})
        self.assertTrue(3 <= len(held) <= 5, len(held))
        self.assertEqual(self.shown(self.held('DDOWN'), 'run 32')['ring'], '3')

    def test_b_closes_and_y_says_yes(self):
        self.assertEqual(self.play('world 1 1 0', 'B', 'Y'), ['CLOSE down', 'run follow'])
        self.assertEqual(self.play('world 1 1 0 1', 'B', 'Y', 'LT+Y'), ['CLOSE down', 'YES down', 'run powexec_slot 4'])

    def test_a_window_opened_by_hand_frees_the_cursor_until_it_is_closed(self):
        opened = 'world 1 0 0 0 1'
        state = self.shown(opened)
        self.assertEqual((state['look'], state['pointer']), ('0', '1'))
        self.assertEqual(self.play(opened, 'A', 'B'), ['MOUSE_LEFT down', 'MOUSE_LEFT up', 'CLOSE down'])
        self.assertEqual(self.shown(opened, 'run 32', 'world 1 0 0 0 0')['look'], '1')
        # The look toggle plays on beside the open window; the next window frees the cursor again.
        self.assertEqual(self.play(opened, 'R3', 'A'), ['run +up', 'end +up'])
        self.assertEqual(self.shown(opened, 'R3', 'world 1 0 0 0 2')['look'], '0')
        self.assertEqual(self.shown(opened, 'R3', 'world 1 0 0 0 0')['look'], '1')
        # Who looked with a free cursor before has it after.
        self.assertEqual(self.shown('R3', opened, 'run 32', 'world 1 0 0 0 0')['look'], '0')

    def test_the_chat_line(self):
        self.assertEqual(self.play('world 1 0 1', 'A', 'B', 'Y'), ['ENTER down', 'CHAT_CLOSE down', 'KEYBOARD down'])
        self.assertEqual(self.play('world 1 1 1 1', 'A', 'B'), ['ENTER down', 'CHAT_CLOSE down'])     # before a window's question
        self.assertEqual(self.shown('world 1 0 1')['look'], '0')

    def test_the_menu_button(self):
        self.assertEqual(self.play('START'), ['MENU down'])
        self.assertEqual(self.play('LT+START', 'RT+START'), ['PLACES down'] * 2)
        self.assertEqual(self.play('world 0 0 0', 'LT+START'), ['ENTER down'])      # no hero, no places

    def test_a_base_is_built_with_the_pointer(self):
        # Its windows free the pointer; the display makes room for the list of rooms and says what the buttons do.
        out = self.play('world 1 0 0 0 3 1', 'run 32', 'A', 'X', LB, 'hud')
        self.assertEqual(out[:5], ['MOUSE_LEFT down', 'MOUSE_LEFT up', 'MOUSE_RIGHT down', 'MOUSE_RIGHT up', 'WHEEL_UP down'])
        self.assertEqual(len(self.texts(out)), 1)
        self.assertIn('A: choose, place', self.texts(out)[0])
        self.assertIn('Right stick: look around', self.texts(self.play('world 1 0 0 0 3 1', 'run 32', R3, 'run 2000', 'hud'))[0])
        self.assertGreater(len(self.texts(self.play('world 1 0 0 0 3', 'run 32', 'hud'))), 10)      # other windows: the buttons stay

    def test_a_question_with_answers_of_its_own(self):
        self.assertEqual(self.play('world 0 0 0 1', 'run 32', 'X', 'B'), ['YES down', 'CLOSE down'])
        self.assertEqual(self.play('world 0 0 0 2', 'run 32', 'X', 'B', MENU, 'A'), ['MOUSE_LEFT down', 'MOUSE_LEFT up'])
        self.assertEqual(self.play('world 1 1 0 1', 'run 32', 'Y', 'B'), ['YES down', 'CLOSE down'])
        self.assertNotIn('YES down', self.play('world 1 1 0 2', 'run 32', 'Y'))

    def test_menus_without_a_hero(self):
        self.assertEqual(self.play('world 0 0 0', 'A', 'X', 'Y', 'DDOWN', 'LB', 'LT+A'),
                         ['MOUSE_LEFT down', 'MOUSE_LEFT up', 'ENTER down', 'KEYBOARD down', 'DOWN down', 'WHEEL_UP down',
                          'MOUSE_LEFT down', 'MOUSE_LEFT up'])
        self.assertLess(self.shown('world 0 0 0', 'sticks -1 0 0 0', 'run 200')['cursor'][0], -100)
        self.assertEqual(self.play('world 0 0 0 1', 'X', 'B'), ['YES down', 'CLOSE down'])      # a question is open

    # The D-pad in menus and windows. The numbers are the hero list's at 1280 x 800: long rows, three buttons below.
    ROWS = [f'spot -1 95 {83 + 52 * row} 480 {109 + 52 * row}' for row in range(8)]
    BUTTONS = ['spot -1 350 716 378 742', 'spot -1 690 680 722 714', 'spot -1 1014 680 1048 714', 'spot -1 1175 760 1250 784']

    def test_steps_from_one_thing_to_the_next(self):
        steps = self.play(*self.ROWS, *self.BUTTONS, 'pointer 1211 771', 'next -1 -1 0', 'next -1 -1 0', 'next -1 -1 0', 'next -1 0 -1', 'next -1 0 1')
        self.assertEqual(steps, ['10 at 1031 697', '9 at 706 697', '8 at 364 729', '7 at 364 460', '8 at 364 729'])

    def test_a_long_row_is_not_beside_its_neighbour(self):
        self.assertEqual(self.play(*self.ROWS, 'pointer 364 460', 'next -1 -1 0', 'next -1 1 0', 'next -1 0 -1'),
                         ['-1 at 364 460', '-1 at 364 460', '6 at 364 408'])

    def test_a_small_button_on_a_row(self):
        cross = 'spot -1 450 85 470 105'
        self.assertEqual(self.play(*self.ROWS, cross, 'pointer 288 96', 'next -1 1 0', 'next -1 0 1', 'pointer 460 95', 'next -1 -1 0'),
                         ['8 at 460 95', '1 at 460 148', '0 at 288 96'])

    def test_to_the_side_the_buttons_of_a_row_come_first(self):
        # The Architect's list: an open row with its four buttons, and the tabs above it, which are nearer.
        row = ['spot 0 277 329 1002 508', *(f'spot 0 848 {333 + 40 * i} 988 {362 + 40 * i}' for i in range(4)),
               'spot 0 281 214 422 234', 'spot 0 430 214 606 234', 'spot 0 612 214 749 234']
        self.assertEqual(self.play(*row, 'pointer 376 359', 'next 0 1 0', 'next 0 0 1', 'next 0 -1 0'),
                         ['1 at 918 348', '2 at 918 388', '0 at 640 418'])

    def test_a_small_link_on_a_row_does_not_lead_astray(self):
        # What is published: rows with Play and the author's name, which is a link; the lower one with a mark beside it.
        page = [f'spot 0 {box}' for box in ('277 232 1002 290', '277 295 1002 353', '296 252 346 266', '296 315 346 329',
                                            '848 237 988 267', '848 300 988 330', '400 297 418 315', '288 180 455 200')]
        self.assertEqual(self.play(*page, 'pointer 347 190', 'next 0 0 1', 'next 0 1 0', 'next 0 -1 0', 'next 0 -1 0', 'next 0 1 0'),
                         ['0 at 347 261', '4 at 918 252', '0 at 640 261', '2 at 321 259', '4 at 918 252'])
        self.assertEqual(self.play(*page, 'pointer 375 325', 'next 0 1 0', 'next 0 1 0', 'next 0 -1 0'),
                         ['6 at 409 306', '5 at 918 315', '1 at 640 324'])

    def test_steps_stay_in_their_window(self):
        spots = ['spot 26 340 480 500 495', 'spot 26 340 500 500 515', 'spot 26 340 565 380 580', 'spot 7 300 770 330 790']
        self.assertEqual(self.play(*spots, 'pointer 360 572', 'next 26 0 1', 'next -4 0 1', 'first 26', 'pointer 900 100', 'nearest 26'),
                         ['-1 at 360 572', '3 at 315 780', '0 at 420 488', '0 at 420 488'])

    def test_a_menu_goes_round(self):
        spots = [f'spot -2 1140 {30 + 20 * row} 1270 {48 + 20 * row}' for row in range(5)]
        self.assertEqual(self.play(*spots, 'pointer 1206 39', 'next -2 0 -1', 'round -2 -1', 'round -2 1'),
                         ['-1 at 1206 39', '4 at 1205 119', '0 at 1205 39'])

    def test_steps_in_a_part_that_scrolls(self):
        self.assertEqual(self.play(*self.ROWS, *self.BUTTONS, 'pointer 364 460', 'next -1 0 1 80 70 500 480', 'next -1 0 1'),
                         ['-1 at 364 460', '8 at 364 729'])
        # A row went out of sight under the pointer: the last one that is left, not the button below the list.
        self.assertEqual(self.play(*self.ROWS[:7], *self.BUTTONS, 'pointer 364 640', 'nearest -1 80 70 500 480', 'pointer 364 640', 'nearest -1'),
                         ['6 at 288 408', '7 at 364 729'])

    def test_after_a_page_was_turned(self):
        page = ['spot -1 505 80 882 145', 'spot -1 1088 93 1121 126', 'spot -1 161 180 630 216', 'spot -1 161 224 630 259']
        self.assertEqual(self.play(*page, 'pointer 886 198', 'nearest -1'), ['2 at 396 198'])

    def test_the_first_is_where_reading_begins(self):
        self.assertEqual(self.play('spot 3 700 50 710 60', 'spot 3 500 104 560 120', 'spot 3 300 100 360 116', 'spot 3 300 140 360 156', 'first 3'),
                         ['2 at 330 108'])
        self.assertEqual(self.play('spot 3 700 50 710 60', 'first 3', 'first 4', 'nearest 4'), ['-1 at 0 0'] * 3)

    # ---- the button editor ----

    HERO = ('power Fire Blast|Flares', 'power Fire Blast|Fire Blast', 'power Fire Blast|Fire Blast', 'power Fire Blast|Aim (stronger)',
            'power Devices|Caltrops', 'insp Dramatic Improvement', 'insp Luck')

    def edited(self, *steps, own=0):
        """Opens the editor and plays the steps; returns the last page's state and lines, and everything before it."""
        out = self.play(*self.HERO, f'edit Ember {own}', 'run 16', *steps, 'run 16', 'page')
        at = max(i for i, line in enumerate(out) if line.startswith('page '))
        found = re.fullmatch(r'page (\d) row (\d+) first (\d+) group (.*) set (\d) open (\d)', out[at]).groups()
        state = dict(zip(('page', 'row', 'first', 'group', 'set', 'open'), found))
        return state, out[at + 1:], out[:at]

    @staticmethod
    def texts(lines):
        return [line.split(' ', 6)[6] for line in lines if line.startswith('text ')]

    def saved(self, *steps, **kind):
        state, _, out = self.edited(*steps, **kind)
        self.assertEqual(state['open'], '0')
        at = next(i for i, line in enumerate(out) if line.startswith('saved '))
        return out[at], json.loads('\n'.join(out[at + 1:out.index('end')])), out[out.index('end') + 1:]

    def test_the_editor_changes_what_was_pressed(self):
        state, lines, _ = self.edited('LT+X')
        self.assertEqual((state['page'], state['group'], state['row']), ('1', 'First tray', '2'))      # where it is now
        self.assertIn('What should LT + X do?', self.texts(lines))
        self.assertIn('Fire Blast', self.texts(lines))      # what is in the slot
        # Three groups on is the first power set, its second entry; then the menu, whose first row saves.
        said, layout, _ = self.saved('LT+X', RB, RB, RB, DOWN, 'A', MENU, 'A')
        self.assertEqual(said, 'saved 0')
        self.assertEqual(layout['buttons']['X'], ['interact', 'power:Fire Blast', 'altslot:3', 'alt2slot:3'])
        self.assertEqual(layout['buttons']['A'], ['jump', 'slot:1', 'altslot:1', 'alt2slot:1'])

    def test_nothing_reaches_the_game_from_the_editor(self):
        steps = ['A', 'B', 'LT+A', UP, 'A', MENU, DOWN, DOWN, 'A']
        state, _, out = self.edited(*steps)
        self.assertEqual((state['open'], [line for line in out if not line.startswith('page')]), ('0', []))
        # And the button that closed it is not a jump; the next press is.
        _, _, out = self.edited(MENU, self.held('A'), 'run 200', self.held(), 'run 32', 'A')
        self.assertEqual(out, ['run +up', 'end +up'])

    def test_the_button_that_opened_it_does_not_count(self):
        out = self.play(self.held('A'), 'run 32', 'edit Ember 0', 'run 500', 'page', self.held(), 'run 32', 'A', 'page')
        self.assertEqual([line[:6] for line in out if line.startswith('page ')], ['page 0', 'page 1'])

    def test_a_button_can_be_empty(self):
        _, layout, _ = self.saved('RT+' + LB, 'Y', MENU, 'A')
        self.assertEqual(layout['buttons']['L1'], ['target_enemy_prev', 'target_friend_prev', None, None])

    def test_the_list_has_what_the_hero_has(self):
        groups = [self.edited('LT+A', *[RB] * turns)[0]['group'] for turns in range(13)]
        self.assertEqual(groups, ['First tray', 'Second tray', 'Third tray', 'Fire Blast', 'Devices', 'Inspirations', 'Rings', 'Movement',
                                  'Targeting', 'Windows', 'Pets and bots', 'Controller and mouse', 'First tray'])
        rows = lambda *steps: [line.split(' ', 6)[6] for line in self.edited(*steps)[1] if line.startswith('text 496 ')]
        self.assertEqual(rows('LT+A', RB, RB, RB), ['Flares', 'Fire Blast'])        # once each; not the one a file cannot carry
        self.assertTrue(any(text.endswith('whatever is in the trays.') for text in self.texts(self.edited('LT+A', RB, RB, RB)[1])))
        self.assertEqual(rows('LT+A', *[RB] * 5)[-2:], ['Awaken', 'Dramatic Improvement'])     # and no second Luck

    def test_a_held_direction_goes_on_but_not_from_page_to_page(self):
        state, _, _ = self.edited('RT+A', self.held(DOWN), 'run 1000')
        self.assertGreater(int(state['row']), 6)
        state, _, _ = self.edited(self.held(DOWN), 'run 1500')      # it chose the button, and that is all
        self.assertEqual((state['page'], state['group'], state['row']), ('1', 'Rings', '3'))

    def test_a_stick_that_pointed_does_not_run_through_the_list(self):
        down = 'sticks 0 1 0 0'
        state, _, _ = self.edited(MENU, DOWN, DOWN, 'A', down, 'run 200', 'A', 'run 1000')
        self.assertEqual((state['page'], state['group'], state['row']), ('1', 'First tray', '0'))       # this hero has no such power
        state, _, _ = self.edited(MENU, DOWN, DOWN, 'A', down, 'run 200', 'A', 'run 200', 'sticks 0 0 0 0', 'run 100', down, 'run 100')
        self.assertEqual(state['row'], '1')

    def test_rings(self):
        to_rings = (MENU, DOWN, DOWN, 'A')
        state, _, _ = self.edited(*to_rings, 'sticks 1 0 0 0', 'run 16', 'sticks 0 0 0 0')
        self.assertEqual((state['page'], state['row']), ('4', '2'))
        state, lines, _ = self.edited(*to_rings, 'sticks 1 0 0 0', 'run 16', 'sticks 0 0 0 0', 'A')
        self.assertIn('Travel ring, right: what should be there?', self.texts(lines))
        self.assertNotIn('Rings', self.texts(lines))        # none in a ring
        said, layout, _ = self.saved(*to_rings, RB, DOWN, 'Y', DOWN, 'A', UP, 'A', MENU, DOWN, 'A')
        self.assertEqual((said, layout['rings']['insp'][:4]), ('saved 1', ['insp:Respite', None, 'insp:Catch a Breath', 'insp:Enrage']))

    def test_the_display_and_the_settings(self):
        shown = (MENU, DOWN, DOWN, DOWN, 'A')
        said, layout, _ = self.saved(*shown, DOWN, RIGHT, RIGHT, DOWN, LEFT, DOWN, RIGHT, DOWN, LEFT, DOWN, LEFT, 'B',
                                     DOWN, DOWN, DOWN, RIGHT, DOWN, DOWN, DOWN, LEFT, UP, UP, UP, UP, UP, UP, UP, UP, UP, UP, UP, 'A')
        self.assertEqual(said, 'saved 0')
        self.assertEqual(layout['settings'], {'hud': True, 'swap': True, 'petals': True, 'hold': False, 'pointerWake': True, 'scale': 1.1,
                                              'opacity': 0.8, 'look': True, 'lookSpeed': 160, 'x': -0.01, 'y': -0.01, 'theme': 'villain'})
        state, _, _ = self.edited(*shown, DOWN, self.held(RIGHT), 'run 5000')      # it stops at what a file may hold
        self.assertEqual(self.play(self.layout(lambda d: d['settings'].update(scale=1.4)))[0], 'layout taken')

    def test_another_heros_buttons(self):
        path = self.layout(lambda d: d['buttons']['B'].__setitem__(0, 'assist')).split()[1]
        to_others = (MENU, *[DOWN] * 4, 'A')
        state, lines, _ = self.edited(*to_others)
        self.assertEqual((state['page'], state['row']), ('5', '0'))
        self.assertIn('No other hero has buttons of its own yet.', self.texts(lines))
        _, layout, _ = self.saved(f'hero Frost {path}', *to_others, 'A', MENU, 'A')
        self.assertEqual(layout['buttons']['B'][0], 'assist')
        state, lines, _ = self.edited('hero Nobody /nowhere', *to_others, 'A')
        self.assertIn('That layout cannot be read.', self.texts(lines))

    def test_when_it_cannot_be_saved_it_says_so_and_stays(self):
        state, lines, _ = self.edited('fails 1', 'A', 'Y', MENU, 'A')
        self.assertEqual((state['page'], state['open']), ('2', '1'))
        self.assertTrue(any('could not be saved' in text for text in self.texts(lines)))

    def test_a_finger(self):
        state, _, _ = self.edited('page', 'click 1000 110', 'page', 'click 900 430')     # LT and RT, then the button A
        self.assertEqual((state['page'], state['group'], state['row'], state['set']), ('1', 'Third tray', '0', '3'))
        _, layout, _ = self.saved('page', 'click 1000 110', 'page', 'click 900 430', 'page', 'click 200 420', 'page', 'click 700 190',
                                  'page', 'click 900 690', 'page', 'click 640 130')
        self.assertEqual(layout['buttons']['A'][3], 'autorun')
        self.assertEqual(self.edited('escape', 'escape')[0]['open'], '0')     # nothing changed: out by the menu
        self.assertEqual(self.edited('A', 'Y', 'escape', 'escape')[0]['open'], '1')

    def test_the_set_that_was_changed_shows_for_a_moment(self):
        steps = (self.held('LT'), 'run 32', self.held('LT', 'X'), 'run 32', self.held(), 'run 32', 'Y')
        self.assertEqual(self.edited(*steps)[0]['set'], '1')
        self.assertEqual(self.edited(*steps, 'run 2000')[0]['set'], '0')
        self.assertIn('What should X do?', self.texts(self.edited(*steps, 'X')[1]))     # without a trigger it is the button alone

    def test_no_page_runs_over(self):
        many = [f'power Set {i // 12}|A Power With A Rather Long Name {i:02}' for i in range(150)]
        wide = [f'entry City|{"Name " * 11}|{"Note " * 19}|{value}|0' for value in ['-'] * 11 + ['1000']]
        for name, steps in (('buttons', ()), ('list', ('LT+X',)), ('long list', (*many, 'LT+X', *[RB] * 7, DOWN)), ('menu', (MENU,)),
                            ('display', (MENU, DOWN, DOWN, DOWN, 'A')), ('rings', (MENU, DOWN, DOWN, 'A')),
                            ('others', (*(f'hero Hero{i} /x' for i in range(20)), MENU, *[DOWN] * 4, 'A', *[DOWN] * 15)),
                            ('places', (*wide, 'go Ember', 'run 16', UP))):
            state, lines, _ = self.edited(*steps)
            boxes = []
            for line in lines:
                if line.startswith('text '):
                    x, y, width, size, color = line.split()[1:6]
                    boxes.append((float(x), float(y), float(width), float(size), line.split(' ', 6)[6]))
                elif line.startswith('place '):
                    left, top, right, bottom = (float(v) for v in line.split()[1:5])
                    self.assertTrue(0 <= left < right <= 1280 and 0 <= top < bottom <= 800, (name, line))
            self.assertGreater(len(boxes), 5, name)
            for i, (x, y, width, size, words) in enumerate(boxes):
                self.assertTrue(0 <= x and x + width <= 1280 and 0 <= y and y + size <= 800, (name, words))
                for x2, y2, width2, size2, other in boxes[:i] if name != 'display' else ():
                    self.assertFalse(x < x2 + width2 and x2 < x + width and y < y2 + size2 and y2 < y + size, (name, words, other))
            if name == 'long list':
                self.assertEqual((state['group'], state['row']), ('Set 2', '1'))

    # ---- the page of places and commands ----

    ENTRIES = (*(f'entry City|Zone {i}|From level {i}|-|0' for i in range(14)), 'entry Base|Closed|Not now|-|1', 'entry Base|Stay|-|-|0',
               'entry Hero|Level|A note|7|0', 'entry Hero|Train|-|-|0')

    def went(self, *steps):
        out = self.play(*self.ENTRIES, 'go Ember', 'run 16', *steps, 'run 16', 'page')
        at = max(i for i, line in enumerate(out) if line.startswith('page '))
        found = re.fullmatch(r'page (\d) row (\d+) first (\d+) group (.*) set (\d) open (\d)', out[at]).groups()
        return dict(zip(('page', 'row', 'first', 'group', 'set', 'open'), found)), out[at + 1:], out[:at]

    def test_a_place_is_chosen(self):
        state, lines, out = self.went(DOWN, DOWN, 'A')
        self.assertEqual((state['open'], out), ('0', ['use Zone 2']))
        state, lines, out = self.went('page')
        self.assertEqual([text for text in self.texts(lines) if text.startswith('Zone')], [f'Zone {i}' for i in range(10)])
        self.assertEqual((state['page'], state['group'], state['open']), ('6', 'City', '1'))
        state, lines, _ = self.went(UP)     # round to the last one
        self.assertEqual((state['row'], state['first']), ('13', '4'))
        self.assertEqual(self.went('B')[0]['open'], '0')
        self.assertEqual(self.went(MENU)[0]['open'], '0')
        self.assertEqual(self.went('escape')[0]['open'], '0')

    def test_what_cannot_be_done_now_does_nothing(self):
        state, _, out = self.went(RIGHT, 'A')
        self.assertEqual((state['group'], state['open'], out), ('Base', '1', []))
        state, _, out = self.went(RB, DOWN, 'A')
        self.assertEqual((state['open'], out), ('1', ['use Stay']))

    def test_left_and_right_change_a_value(self):
        state, lines, _ = self.went(LB, RIGHT, RIGHT, LEFT)
        self.assertEqual(state['group'], 'Hero')
        self.assertIn('8', self.texts(lines))
        self.assertEqual(self.went(LB, RIGHT, LB)[0]['group'], 'Base')      # the shoulder buttons always turn the group
        self.assertEqual(self.went(LB, DOWN, LEFT)[0]['group'], 'Base')     # and a row without a value leaves it to the D-pad too
        state, lines, _ = self.went(LB, self.held(RIGHT), 'run 1000', self.held())
        self.assertGreater(int(next(text for text in self.texts(lines) if text.isdigit())), 12)

    def test_the_page_opens_where_it_was_left(self):
        state, _, _ = self.went(LB, DOWN, 'B', 'go Ember', 'run 16')
        self.assertEqual((state['group'], state['row'], state['open']), ('Hero', '1', '1'))

    def test_a_finger_on_the_places(self):
        state, _, out = self.went('page', 'click 200 180', 'page', 'click 700 210')     # the second group, its second row
        self.assertEqual((state['group'], out[-1]), ('Base', 'use Stay'))
        state, lines, _ = self.went(LB, 'page', 'click 1180 150')
        self.assertIn('8', self.texts(lines))
        self.assertEqual(self.went('page', 'wheel 0', 'wheel 0', 'page')[0]['first'], '4')

    def test_the_games_own_list_of_places(self):
        # Each zone once in a group, numbers that a map has, and names that the game's command can carry.
        source = (SOURCES / 'cohpad_places.c').read_text(encoding='utf-8')
        rows = re.findall(r'\{ "([^"]+)", ([A-Z]+), (\d+), (\d+), (\d+)(?:, (\d+))?(?:, "([^"]+)")?(?:, "([^"]+)")? \}', source)
        self.assertEqual(len(rows), source.count('", PARAGON, ') + source.count('", TRIALS, ') + source.count('", ISLES, ')
                         + source.count('", BOTH, ') + source.count('", PRAETORIA, '))
        self.assertGreater(len(rows), 50)
        self.assertEqual(len({row[2] for row in rows}), len(rows))
        for name, _, number, least, most, gate, place, other in rows:
            self.assertTrue(0 < int(number) < 1000 and int(least) <= 50 and (int(most) == 0 or int(least) < int(most) <= 50), name)
            self.assertLessEqual(len(name), 40)
            for word in (place, other):
                self.assertRegex(word, r'^\w*$')

    def test_the_architects_studios(self):
        # One light in each zone that has a studio, where the package's list of doors says.
        source = (SOURCES / 'cohpad_places.c').read_text(encoding='utf-8')
        number = r'(-?[\d.]+)f?'
        rows = re.findall(rf'\{{ (\d+), {number}, {number}, {number}, {number} \}}', source)
        table = {int(row[0]): [float(value) for value in row[1:]] for row in rows}
        zones = {int(zone) for zone in re.findall(r'\{ "[^"]+", [A-Z]+, (\d+), ', source)}
        doors = lzma.decompress((HERE.parent / 'server' / 'doors.db.xz').read_bytes()).decode('latin-1')
        lights = {}
        for entry in doors.split('ContainerEnd'):
            said = dict(re.findall(r'^(\w+) (.*)$', entry, re.M))
            if said.get('DoorType') == 'MissionLocation' and said.get('Name') == '"Architect"':
                lights[int(said['MapId'])] = [float(said[name]) for name in ('PosX', 'PosY', 'PosZ', 'RotY')]
        self.assertEqual(set(table), set(lights) & zones)
        self.assertEqual(len(table), 17)
        for zone, place in table.items():
            for ours, theirs in zip(place[:3], lights[zone]):
                self.assertAlmostEqual(ours, theirs, delta=0.02, msg=zone)
            turned = (place[3] - lights[zone][3]) % math.tau
            self.assertLess(min(turned, math.tau - turned), 0.001, zone)

    def test_the_icons_are_the_thors(self):
        if not JAVA.is_dir():
            self.skipTest('the Thor app is not checked out here')
        shapes = (SOURCES / 'cohpad_shapes.c').read_text()
        for name, path in re.findall(r'm\.put\("([^"]+)","([^"]+)"\)', (JAVA / 'CpIcons.java').read_text()):
            self.assertIn(f'{{ "{name}", "{path}" }}', shapes)


if __name__ == '__main__':
    unittest.main()
