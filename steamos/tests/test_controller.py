"""The controller layer without the game: python3 -m unittest discover -s steamos/tests

Compiles steamos/controller (all but the game's side) with this system's C compiler and plays it
through tests/controller_probe.c. Skipped where there is no compiler.
"""
import json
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
           'LOOK_TOGGLE', 'CHAT_CLOSE', 'UP', 'DOWN', 'LEFT', 'RIGHT', 'CLOSE', 'YES']


@unittest.skipUnless(COMPILER, 'no C compiler here')
class Controller(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.probe = Path(cls.folder.name) / 'probe'
        subprocess.run([COMPILER, '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-missing-field-initializers', '-O1', '-o', cls.probe,
                        HERE / 'controller_probe.c', *(SOURCES / f'cohpad_{name}.c' for name in ('scheme', 'input', 'spots', 'shapes')),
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
        self.assertEqual(self.shown('LT+VIEW')['hint'], 'Nothing on LT + View yet')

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

    def test_the_icons_are_the_thors(self):
        if not JAVA.is_dir():
            self.skipTest('the Thor app is not checked out here')
        shapes = (SOURCES / 'cohpad_shapes.c').read_text()
        for name, path in re.findall(r'm\.put\("([^"]+)","([^"]+)"\)', (JAVA / 'CpIcons.java').read_text()):
            self.assertIn(f'{{ "{name}", "{path}" }}', shapes)


if __name__ == '__main__':
    unittest.main()
