"""0.13.100: the game's own pictures on the controller HUD, and mouse look on the right stick.

Owner, 2026-12-03, after 0.13.99 on the Thor: "The implementation of the controls is great, but
we need to tweak it a bit. I would like powers to maintain the graphics you would see normally. I
also need a way to alternate the cursor from a mouselook mode and a free cursor mode. I know with
other controls that utilize mouse look, the cursor needs to pin itself in the middle and hide
itself while in mouselook mode, so implement something similar here".

The Java side runs in test_consoleport_java.py (CpInput's look, CpLook, CpIconStore,
CpHudState, the HUD). Here: the two client patches and that both sides use the same numbers and
names, the guest's record, CI's check, and the wiring in the app.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
ICONS = ROOT / 'armport/patches/0142-armport-controller-hud-icons.patch'
LOOK = ROOT / 'armport/patches/0143-armport-stick-look.patch'
sys.path[:0] = [str(Path(__file__).parent), str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]


PACKAGE = 'io.github.russianranger.cohclientinteractive'
# The real ClientSurface on a desktop JDK (the stand-ins of test_client_surface_capture): the parked pointer.
SURFACE_LOOK_HOST = r'''
package io.github.russianranger.cohclientinteractive;
import android.content.*;import android.os.*;import android.view.*;import java.util.*;
public class SurfaceLookHost {
 static void need(boolean value,String why){if(!value)throw new AssertionError(why);}
 public static void main(String[] args){
  final List<String> out=new ArrayList<>();final boolean[] cursor={false};final int[] touched={0};
  ClientSurface surface=new ClientSurface(new Context());
  surface.setSession("0123456789abcdef0123456789abcdef");surface.surfaceCreated(surface.getHolder());Handler.drain();
  surface.setInputListener(new ClientSurface.InputListener(){
   public void onPointer(String s,int x,int y,int b){out.add(x+","+y+"/"+b);}
   public void onReleaseAll(String s){}
   public void onCursor(float x,float y,boolean v){cursor[0]=v;}
   public void onWheel(String s,int x,int y,boolean up){}
  });
  surface.setLookTouchListener(()->touched[0]++);
  surface.setInputEnabled(true);surface.movePointer(100,-50);
  need(out.equals(Arrays.asList("500,250/0"))&&cursor[0],"the free cursor: "+out);out.clear();
  // Parked: the pointer goes to the middle of the 800x600 game and the cursor is no longer drawn.
  surface.setLookParked(true);
  need(out.equals(Arrays.asList("400,300/0"))&&!cursor[0],"parked at the middle, cursor hidden: "+out);out.clear();
  surface.setLookParked(true);need(out.isEmpty(),"parked twice: nothing");
  // The stick: the full reach to the right is 240 pixels; a beat is one pixel; an unchanged aim sends nothing.
  surface.lookAim(1f,0f,0);surface.lookAim(1f,0f,0);surface.lookAim(1f,0f,1);surface.lookAim(1f,0f,2);surface.lookAim(0f,-1f,0);surface.lookAim(-.5f,.5f,3);
  need(out.equals(Arrays.asList("640,300/0","641,300/0","640,301/0","400,60/0","269,433/0")),"aimed: "+out);out.clear();
  // The stick's own cursor motion is dropped while parked.
  surface.movePointer(30,30);need(out.isEmpty(),"no cursor motion while parked");
  // A finger on the game asks for the cursor and is not sent.
  need(surface.onTouchEvent(new MotionEvent())&&touched[0]==1&&out.isEmpty(),"a touch while parked: the listener, no click");
  // Input closes (a command is typed, the menu opens): the pointer rests at the middle, still parked.
  surface.setInputEnabled(false);
  need(out.equals(Arrays.asList("400,300/0"))&&!cursor[0],"input closed: at rest: "+out);out.clear();
  surface.lookAim(1f,0f,0);need(out.equals(Arrays.asList("640,300/0")),"the look's pointer does not wait for the input gate: "+out);out.clear();
  // Free: the cursor is at the middle, where it was held, and drawn again once input is open.
  surface.setLookParked(false);
  need(out.equals(Arrays.asList("400,300/0"))&&!cursor[0],"free: the cursor at the middle: "+out);out.clear();
  surface.lookAim(1f,0f,0);need(out.isEmpty(),"no aim when free");
  surface.setInputEnabled(true);need(cursor[0],"the cursor is drawn again");
  surface.movePointer(-10,0);need(out.equals(Arrays.asList("390,300/0")),"the stick moves the cursor again: "+out);
  System.out.println("PASS");
 }
}
'''


def added(text, path):
    part = text.split('diff --git a/' + path + ' ')[1].split('\ndiff --git ')[0]
    return '\n'.join(line[1:] for line in part.splitlines() if line.startswith('+') and not line.startswith('+++'))


def java(name):
    return (JAVA / (name + '.java')).read_text()


class ClientPatches(unittest.TestCase):
    def test_series_and_files(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(series[141:143], [ICONS.name, LOOK.name])              # the 142nd and 143rd patch; later ones follow
        files = lambda path: [line[6:] for line in path.read_text().splitlines() if line.startswith('+++ b/')]
        self.assertEqual(files(ICONS), ['Game/src/UI/uiTray.c', 'Game/src/graphics/textureatlas.c', 'Game/src/graphics/textureatlas.h'])
        self.assertEqual(files(LOOK), ['Game/src/UI/uiTray.c', 'Game/src/cmdparse/cmdgame.c', 'Game/src/win/input.c', 'Game/src/win/input.h'])

    def test_pictures_are_loaded_as_the_atlas_loads_them_and_written_as_the_app_reads_them(self):
        text = ICONS.read_text()
        atlas = added(text, 'Game/src/graphics/textureatlas.c')
        # The atlas's own sequence (atlasDemandLoadTexture), on a copy: find, raw load, uncompress, unload.
        order = [atlas.index(mark) for mark in ('header = texFind(name);', 'texLoadRawData(name, TEX_LOAD_NOW_CALLED_FROM_MAIN_THREAD, TEX_FOR_UI);',
                                                 'uncompressRawTexInfo(raw);', 'memcpy(copy, raw->data, bytes);', 'texUnloadRawData(header);')]
        self.assertEqual(order, sorted(order))
        self.assertIn('tex == white_tex_atlas', atlas)
        self.assertIn('tex->data->is_gentex', atlas)
        self.assertIn('header->texWord', atlas)
        self.assertIn('tex->width > max_side || tex->height > max_side', atlas)
        self.assertIn('#if defined(__aarch64__) && defined(__MINGW32__)', atlas)
        tray = added(text, 'Game/src/UI/uiTray.c')
        # The file the app's CpIconStore reads: name, magic, sizes, limits.
        store = java('CpIconStore')
        self.assertIn('static const char prefix[] = "consoleport-icon-";', tray)
        self.assertIn('armportHudAppend(path, MAX_PATH, &at, ".rgba");', tray)
        self.assertIn('return "consoleport-icon-"+key+".rgba";', store)
        self.assertIn("unsigned char head[16] = { 'C', 'O', 'H', 'I', 'C', 'O', 'N', '1', 0, 0, 0, 0, 0, 0, 0, 0 };", tray)
        self.assertIn("MAGIC={'C','O','H','I','C','O','N','1'}", store)
        self.assertIn('#define ARMPORT_HUD_ICON_KEY 40', tray)
        self.assertIn('#define ARMPORT_HUD_ICON_SIDE 128', tray)
        self.assertIn('MAX_SIDE=128,HEAD=16,KEY_MAX=40', store)
        self.assertIn('MoveFileExA(tmp, path, MOVEFILE_REPLACE_EXISTING)', tray)
        # Keys: lower case letters, digits, _ and -; the app refuses anything else.
        self.assertIn("(c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '_' || c == '-') ? c : '_';", tray)
        self.assertIn("if(!(c>='a'&&c<='z'||c>='0'&&c<='9'||c=='_'||c=='-'))return false;", store)
        # At most two files a poll; a line names a picture only once its file is there.
        self.assertIn('armport_hud_icons.budget = 2;', tray)
        self.assertIn("return icons->state[i] == 1 ? icons->key[i] : NULL;", tray)
        self.assertIn('icon = armportHudIcon(tray_GetIcon(to, e));', tray)
        self.assertIn('ARMPORT_HUD_ICON_V1 key=%s width=%d height=%d written=%d total=%d refused=%d', tray)
        # Slots hold powers, inspirations and macros (0.13.99 listed powers only); the hero's powers and inspirations by name.
        for mark in ('if (to->type == kTrayItemType_Power) {', '} else if (to->type == kTrayItemType_Inspiration) {',
                     '} else if (IS_TRAY_MACRO(to->type)) {', 'name = to->shortName[0] ? to->shortName : "Macro";',
                     'armportHudNamed(b, size, &at, "power ", icon, textStd(power->ppowBase->pchDisplayName));',
                     'armportHudNamed(b, size, &at, "insp ", icon, textStd(insp->pchDisplayName));',
                     'power->ppowBase->eType != kPowerType_Click && power->ppowBase->eType != kPowerType_Toggle'):
            self.assertIn(mark, tray)
        # The state grew: the client's buffer and the app's limit.
        self.assertIn('#define ARMPORT_HUD_MAX 12288', tray)
        self.assertIn('MAX_BYTES=16*1024', java('CpHudState'))
        state = java('CpHudState')
        for word in ('"icon"', '"power"', '"insp"', '"look"'):
            self.assertIn('case ' + word, state)

    def test_the_stick_look_reads_the_turn_from_the_parked_pointer(self):
        text = LOOK.read_text()
        code = added(text, 'Game/src/win/input.c')
        look = java('CpLook')
        # The same reach and rest on both sides, the beat bit left out, the turn in place of the mouse's motion.
        self.assertIn('reach = client.bottom * 2 / 5;\n    if (reach < 40)\n        reach = 40;\n    rest = reach / 10;', code)
        self.assertIn('static int reach(int height){return Math.max(40,height*2/5);}', look)
        self.assertIn('static int rest(int height){return reach(height)/10;}', look)
        self.assertIn('offset[0] = (cursor.x - origin.x - client.right / 2) & ~1;', code)
        self.assertIn('offset[1] = (cursor.y - origin.y - client.bottom / 2) & ~1;', code)
        self.assertIn('static final int BEATS=4;', look)
        self.assertIn('+(beat&1),py=height/2+even(offset(y,height))+(beat>>1&1);', look)
        self.assertIn('deflection = (float)(size - rest) / (float)(reach - rest);', code)
        self.assertIn('if (size <= rest)', code)
        self.assertIn('mouse_dx = 0;\n    mouse_dy = 0;', code)
        self.assertIn("degrees = deflection * (float)armport_stick_look.speed * (axis ? 0.6f : 1.f) * seconds;", code)
        self.assertIn('pixels = degrees * (3.14159265f / 180.f) * 500.f / speed + armport_stick_look.rest[axis];', code)
        self.assertIn('speed = optionGetf(kUO_MouseSpeed);', code)
        self.assertIn('armportStickLookFrame();    // ArmPort (patch 0143)', code)
        # The game's own end of a mouse look, and the watch on the app: nothing turns from a pointer that has
        # not changed for 400 ms of frames, and the look ends after 1500 ms; the app's beat is far inside both.
        # Quiet time is counted in frames of at most a tenth of a second: a frame the game took long over is
        # not silence of the app.
        self.assertIn('armport_stick_look.quiet += (int)(seconds * 1000.f);', code)
        self.assertIn('if (seconds > 0.1f)\n        seconds = 0.1f;', code)
        self.assertIn('armport_stick_look.quiet = 0;', code)
        self.assertIn('if (!control_state.canlook)\n    {\n        armportStickLookEnd("game");', code)
        stale = int(re.search(r'#define ARMPORT_STICK_LOOK_STALE (\d+)', code).group(1))
        silent = int(re.search(r'#define ARMPORT_STICK_LOOK_SILENT (\d+)', code).group(1))
        beat = int(re.search(r'LOOK_BEAT_MS=(\d+)', java('CpInput')).group(1))
        vary = int(re.search(r'LOOK_BEAT_VARY_MS=(\d+)', java('CpInput')).group(1))
        self.assertEqual((stale, silent, beat, vary), (400, 1500, 120, 32))
        self.assertLess((beat + vary) * 2, stale)
        self.assertIn('armportStickLookEnd("silent");\n        control_state.canlook = 0;', code)
        # The app frees a pointer of a layer that was switched off only after the game's watch has ended the look.
        self.assertGreater(int(re.search(r'LOOK_FREE_MS=(\d+)', java('CpController')).group(1)), silent)
        # The command, its limits and its bind lines.
        command = added(text, 'Game/src/cmdparse/cmdgame.c')
        self.assertIn('{ 0, "stick_look", CMD_STICK_LOOK, {{ CMDINT(tmp_int) }}, CMDF_HIDEVARS,', command)
        self.assertIn('inpArmportStickLookSet(tmp_int);', command)
        self.assertIn('degrees_per_second <= 0 ? 0 : degrees_per_second < 30 ? 30 : degrees_per_second > 720 ? 720 : degrees_per_second;', code)
        binds = java('CpBindFile')
        self.assertIn('LOOK_ON="ControlLeft+F11",LOOK_OFF="ControlLeft+F12",LOOK_COMMAND="stick_look "', binds)
        scheme = java('CpScheme')
        self.assertIn('MIN_LOOK_SPEED=60,MAX_LOOK_SPEED=360,DEFAULT_LOOK_SPEED=180', scheme)
        # The state file says whether the look is on; the app's report line.
        self.assertIn('armportHudInt(b, size, &at, in_game && inpArmportStickLook() ? 1 : 0);', added(text, 'Game/src/UI/uiTray.c'))
        self.assertIn('return armport_stick_look.speed > 0 && mouse_lock;', code)
        self.assertIn('ARMPORT_STICK_LOOK_V1 on=0 why=%s frames=%d yaw=%d pitch=%d', code)
        self.assertIn('ARMPORT_STICK_LOOK_V1 on=1 speed=%d', code)

    def test_the_ci_probe_holds_the_pointer_where_the_app_would(self):
        import character_reopen_host_smoke as reopen
        import host_smoke as host
        # 800x600: the middle, the full reach to the right (even), the look chords of the default bind file.
        self.assertEqual((host.WIDTH // 2, host.HEIGHT // 2, (host.HEIGHT * 2 // 5) & ~1), (400, 300, 240))
        default = reopen.CONTROLLER_BINDS.read_text().splitlines()
        self.assertEqual((default[10], default[11]), (reopen.LOOK_CHORDS['on'][2], reopen.LOOK_CHORDS['off'][2]))
        self.assertEqual(reopen.LOOK_CHORDS['on'][:2], (0xffe3, 0xffbe + 10))     # Left Ctrl, F11
        self.assertEqual(reopen.LOOK_CHORDS['off'][:2], (0xffe3, 0xffbe + 11))    # Left Ctrl, F12
        self.assertEqual(reopen.LOOK_SPEED, 180)


class GuestRecord(unittest.TestCase):
    def test_the_guest_counts_pictures_and_looks_and_removes_old_picture_files(self):
        import armport_interactive as armport
        captured = (b'ARMPORT_INTERACT_V1 found=0\n'
                    b'ARMPORT_HUD_ICON_V1 key=archery_snapshot width=32 height=32 written=1 total=1 refused=0\r\n'
                    b'ARMPORT_HUD_ICON_V1 key=odd_one width=0 height=0 written=0 total=1 refused=1\n'
                    b'ARMPORT_HUD_ICON_V1 key=inherent_sprint width=64 height=64 written=1 total=2 refused=1\n'
                    b'ARMPORT_HUD_ICON_V1 key=Bad.Key width=32 height=32 written=1 total=3 refused=1\n'
                    b'ARMPORT_STICK_LOOK_V1 on=1 speed=180\n'
                    b'ARMPORT_STICK_LOOK_V1 on=0 why=command frames=64 yaw=212 pitch=0\n'
                    b'ARMPORT_STICK_LOOK_V1 on=1 speed=180\n'
                    b'ARMPORT_STICK_LOOK_V1 on=0 why=silent frames=20 yaw=-31 pitch=4\n')
        record = armport.controller_client_record(captured)
        self.assertEqual(record, {'interact_found': 0, 'interact_nothing': 1, 'look_on': 2, 'look_off': 2,
                                  'entry_on': 0, 'entry_binds': 0, 'entry_looks': 0,          # 14.0.1, patch 0144
                                  'binds_files': [],                                          # 14.0.3, patch 0146
                                  'icons_written': 2, 'icons_refused': 1,
                                  'looks': [{'why': 'command', 'frames': 64, 'yaw_degrees': 212, 'pitch_degrees': 0},
                                            {'why': 'silent', 'frames': 20, 'yaw_degrees': -31, 'pitch_degrees': 4}]})
        self.assertEqual(armport.controller_client_record(b''), {'interact_found': 0, 'interact_nothing': 0, 'look_on': 0,
                                                                  'look_off': 0, 'entry_on': 0, 'entry_binds': 0, 'entry_looks': 0,
                                                                  'binds_files': [], 'icons_written': 0, 'icons_refused': 0, 'looks': []})
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'work').mkdir()
            (root / 'socket').mkdir()
            client = armport.ArmPortClient.__new__(armport.ArmPortClient)
            client.armport_work = root / 'work'
            client.args = SimpleNamespace(socket_dir=root / 'socket')
            client.ctx = SimpleNamespace(report={})
            for name in ('consoleport-icon-a.rgba', 'consoleport-icon-b_2.rgba', 'consoleport-keybinds.txt', 'other.rgba'):
                (root / 'socket' / name).write_text('x')
            (root / 'socket/consoleport-icon-folder.rgba').mkdir()
            with mock.patch.dict(os.environ, {'COH_CONSOLEPORT': '1'}):
                client.controller_environment({})
            self.assertEqual(sorted(path.name for path in (root / 'socket').iterdir()),
                             ['consoleport-icon-folder.rgba', 'consoleport-keybinds.txt', 'other.rgba'])
            self.assertEqual(client.ctx.report['controller_consoleport'], {'format': 1, 'binds_linked': True, 'hud_requested': True, 'entry_look': None})


class HostCheck(unittest.TestCase):
    """armport/app/interactive_host.py require_controller_probe, with a script's result made up here."""

    def probe(self, **changes):
        state = {'game': [1, 1], 'slots': 5, 'age_seconds': 0.4, 'trays': ['0:1', '1:1', '2:1'], 'look': '0', 'icons': 5, 'powers': 6, 'insps': 0,
                 'binds': 1, 'side': '0', 'bindsfile': 'bbbb0002', 'chat': '0',          # 14.0.3, patch 0146
                 'pictures': {'keys': 9, 'valid': 9, 'sizes': ['32x32'], 'first': 'archery_snapshot'}}
        # 14.0.1 (patch 0144): the look the game started at the hero's entry comes first; here the script took it over.
        entry = {'state': {'game': [1, 1], 'look': '1', 'binds': 1, 'side': '0'}, 'taken_over': True, 'look_while_held': '1', 'look_after_off': '0'}
        script = {'chords': [{}] * 5, 'state': state, 'look_on': {'look': '1'}, 'look_off': {'look': '0'}, 'look_silent': {'look': '0'},
                  'looks': [], 'entry': entry, 'picture': {'key': 'archery_snapshot', 'width': 32, 'height': 32, 'base64': 'Q09ISUNPTjE='},
                  # 14.0.3 (patch 0146): the bind file was replaced and nothing typed; the game named the new one, and its open chat line.
                  'binds_sum': 'aaaa0001', 'follow': {'before': 'aaaa0001', 'written': 'bbbb0002', 'reported': 'bbbb0002', 'seconds': 0.6},
                  'follow_chords': [{}] * 2, 'chat_open': {'chat': '1'},
                  # 14.0.2 (patch 0145): asked for 1280x720 while it ran, the game kept 800x600 and said so in a dialog.
                  'screen': {'asked': '/screen 1280 720', 'shown': {'found': True, 'frame': [800, 600], 'position': [400, 330]},
                             'gone': {'found': False, 'frame': [800, 600], 'position': None}}}
        kept = {'format': 1, 'width': 800, 'height': 600, 'asked': '', 'game': {'fixed': 1, 'asks': 1, 'last': '1280x720', 'offered': True, 'created': '800x600'}}
        client = {'interact_found': 0, 'interact_nothing': 6, 'look_on': 3, 'look_off': 3, 'icons_written': 9, 'icons_refused': 0,
                  'binds_files': [{'hero': 1, 'sum': 'aaaa0001', 'reloads': 0}, {'hero': 1, 'sum': 'bbbb0002', 'reloads': 1}],
                  'entry_on': 1, 'entry_binds': 1, 'entry_looks': 1,
                  'looks': [{'why': 'command', 'frames': 22, 'yaw_degrees': 90, 'pitch_degrees': 0},
                            {'why': 'command', 'frames': 40, 'yaw_degrees': 150, 'pitch_degrees': 0},
                            {'why': 'silent', 'frames': 12, 'yaw_degrees': 40, 'pitch_degrees': 0}]}
        record = {'binds_linked': True, 'hud_requested': True, 'entry_look': 180, 'client': client}
        for path, value in changes.items():
            target, parts = {'script': script, 'client': client, 'state': state, 'entry': entry, 'record': record, 'kept': kept}, path.split('.')
            for part in parts[:-1]:
                target = target[int(part)] if isinstance(target, list) else target[part]
            if isinstance(target, list):
                target[int(parts[-1])] = value
            else:
                target[parts[-1]] = value
        return {'controller_consoleport': record, 'client_screen': kept}, {'interaction_script': {'controller_probe': script}}

    def test_pictures_and_both_looks_are_required(self):
        import interactive_host as host
        with mock.patch.dict(os.environ, {host.reopen.CONTROLLER_PROBE_ENV: '1'}), mock.patch('builtins.print') as printed:
            host.require_controller_probe(*self.probe())
            lines = [call.args[0] for call in printed.call_args_list]
            self.assertTrue(lines[0].startswith('CONTROLLER_PROBE_V1 {'))
            look = json.loads(lines[1][len('CONTROLLER_LOOK_V1 '):])
            self.assertEqual(look['state_look'], {'look_on': '1', 'look_off': '0', 'look_silent': '0'})
            entered = json.loads(lines[2][len('CONTROLLER_ENTRY_V1 '):])
            self.assertEqual((entered['guest_entry_look'], entered['client'], entered['script']['taken_over']),
                             (180, {'entry_on': 1, 'entry_binds': 1, 'entry_looks': 1}, True))
            self.assertEqual(lines[3], 'CONTROLLER_PICTURE_V1 key=archery_snapshot width=32 height=32 part=1/1 Q09ISUNPTjE=')
            # 14.0.3 (patch 0146): the replaced bind file, followed without a typed line.
            followed = json.loads(lines[4][len('CONTROLLER_FOLLOW_V1 '):])
            self.assertEqual((followed['first'], followed['follow']['reported'], followed['answers'], followed['chat']),
                             ('aaaa0001', 'bbbb0002', 6, {'open': '1', 'after': '0'}))
            fixed = json.loads(lines[5][len('SCREEN_FIXED_V1 '):])
            self.assertEqual((fixed['guest']['game']['last'], fixed['script']['shown']['found'], fixed['script']['gone']['found']),
                             ('1280x720', True, False))
            # 14.0.2: the size must have stayed, the request must be in the guest's report, and the dialog must have been there and gone.
            self.assertEqual(json.loads(lines[6][len('SCREEN_DIALOG_V1 '):]), {'welcome_answered': None, 'shown': True, 'gone_after_click': True})
            for change in ({'kept.game.fixed': 0}, {'kept.game.asks': 0}, {'kept.game.asks': 2}, {'kept.game.last': None}, {'kept.game.last': '800x600'},
                           {'kept.game.offered': False}, {'kept.game': None}, {'kept.width': 1280}, {'kept.height': 720},
                           {'kept.game.created': None}, {'kept.game.created': '1280x720'},
                           {'script.screen.shown.frame': [1280, 720]}, {'script.screen.gone.frame': [1280, 720]}, {'script.screen.gone': None},
                           {'script.screen': None}):
                with self.subTest(screen=change), self.assertRaises(Exception):
                    host.require_controller_probe(*self.probe(**change))
            # The dialog's button not read (run 47984060425): reported, and no reason to fail while that is open.
            host.require_controller_probe(*self.probe(**{'script.screen.shown.found': False}))
            # The look the game started may also be over before the script looks: then the game ended it, without a turn.
            over = {'entry.taken_over': False, 'client.looks.0': {'why': 'silent', 'frames': 40, 'yaw_degrees': 0, 'pitch_degrees': 0}}
            host.require_controller_probe(*self.probe(**over))
            for change in ({'record.entry_look': None}, {'record.entry_look': 0}, {'client.entry_on': 0}, {'client.entry_binds': 0}, {'client.entry_binds': 2},
                           {'client.entry_looks': 0}, {'state.binds': 0}, {'state.binds': None}, {'state.side': '1'}, {'state.side': None},
                           {'entry.state': {'game': [1, 1], 'look': '1', 'binds': 0, 'side': '0'}}, {'entry.state': None},
                           # Taken over: it must have turned right, not up or down, and ended by its chord.
                           {'client.looks.0.yaw_degrees': 0}, {'client.looks.0.pitch_degrees': -7}, {'client.looks.0.why': 'silent'}, {'entry.look_after_off': '1'},
                           # Not taken over: the game must have ended it, and nothing may have turned.
                           dict(over, **{'client.looks.0': {'why': 'command', 'frames': 40, 'yaw_degrees': 0, 'pitch_degrees': 0}}),
                           dict(over, **{'client.looks.0': {'why': 'silent', 'frames': 40, 'yaw_degrees': 33, 'pitch_degrees': 0}})):
                with self.subTest(entry=change), self.assertRaises(Exception):
                    host.require_controller_probe(*self.probe(**change))
            # A long picture is printed in parts of 4000 characters.
            printed.reset_mock()
            host.require_controller_probe(*self.probe(**{'script.picture': {'key': 'archery_snapshot', 'width': 64, 'height': 64, 'base64': 'A' * 9000}}))
            parts = [call.args[0] for call in printed.call_args_list if call.args[0].startswith('CONTROLLER_PICTURE_V1 ')]
            self.assertEqual([part.split(' ')[4] for part in parts], ['part=1/3', 'part=2/3', 'part=3/3'])
            self.assertEqual(''.join(part.split(' ')[5] for part in parts), 'A' * 9000)
            for change in ({'state.icons': 0}, {'state.pictures': {'keys': 9, 'valid': 8, 'sizes': [], 'first': 'archery_snapshot'}},
                           {'state.pictures': {'keys': 0, 'valid': 0, 'sizes': [], 'first': None}}, {'client.icons_written': 8},
                           {'script.picture': None}, {'script.picture': {'key': 'other', 'width': 32, 'height': 32, 'base64': 'QQ=='}},
                           {'script.look_on': {'look': '0'}}, {'script.look_off': {'look': '1'}}, {'script.look_silent': {'look': '1'}},
                           {'client.look_on': 2}, {'client.look_off': 4}, {'client.looks.1.yaw_degrees': 5}, {'client.looks.1.yaw_degrees': -150},
                           {'client.looks.1.pitch_degrees': 3}, {'client.looks.1.frames': 0}, {'client.looks.1.why': 'silent'},
                           {'client.looks.2.why': 'command'}, {'client.looks': []}):
                with self.subTest(change=change), self.assertRaises(Exception):
                    host.require_controller_probe(*self.probe(**change))
        # Without the probe nothing is asked.
        with mock.patch.dict(os.environ, {host.reopen.CONTROLLER_PROBE_ENV: ''}):
            host.require_controller_probe({}, {})


class AppWiring(unittest.TestCase):
    def test_the_manager_gives_the_right_stick_to_the_look_and_leaves_the_left_stick_alone(self):
        manager = java('ControllerManager')
        self.assertIn('this.profileFile=profileFile;input=new ControllerInput(sink);', manager)
        self.assertNotIn('KeyQ', manager)
        self.assertIn('boolean look=consolePort!=null&&consolePort.look(rightX,rightY,input.deadzone);', manager)
        self.assertIn('boolean taken=ring||look;', manager)
        self.assertIn('input.axis("RightUp","RightDown",taken?0:rightY);', manager)
        self.assertIn('input.axis("RightLeft","RightRight",taken?0:rightX);', manager)
        self.assertIn('if(consolePort!=null&&!taken&&Math.hypot(rightX,rightY)>input.deadzone)consolePort.pointerActivity();', manager)
        # The look's ticks are the manager's 16 ms tick.
        self.assertIn('if(consolePort!=null)consolePort.tick();', manager)

    def test_the_surface_parks_hides_and_restores_the_pointer(self):
        surface = java('ClientSurface')
        parked = surface.split('public void setLookParked(boolean parked) {')[1].split('\n    }\n')[0]
        self.assertIn('pointerX = inputWidth / 2; pointerY = inputHeight / 2;', parked)
        self.assertIn('if (ready) sendPointer(); else updateCursor();', parked)
        aim = surface.split('public void lookAim(float x, float y, int beat) {')[1].split('\n    }\n')[0]
        self.assertIn('if (!lookParked || !ready) return;', aim)
        self.assertIn('int[] point = CpLook.pointer(x, y, beat, inputWidth, inputHeight);', aim)
        self.assertIn('public void lookAim(float x, float y, int beat) {', surface)
        self.assertIn('if (point[0] == (int) pointerX && point[1] == (int) pointerY) return;', aim)
        # The cursor is not drawn while parked; the stick's own cursor motion is dropped; a closed input rests the pointer.
        self.assertIn('inputEnabled && ready && !lookParked);', surface)
        self.assertIn('public void movePointer(float dx, float dy) {\n        if (lookParked) return;', surface)
        self.assertIn('if (lookParked) lookAim(0, 0, 0);\n            releaseInput();', surface)
        # A finger on the game while parked asks for the cursor and is not sent as a click.
        touch = surface.split('@Override public boolean onTouchEvent(MotionEvent event) {')[1].split('if (action == MotionEvent.ACTION_DOWN) {')[0]
        self.assertIn('if (action == MotionEvent.ACTION_DOWN && lookParked) {', touch)
        self.assertIn('if (lookTouchListener != null) lookTouchListener.run();\n            return true;', touch)

    @unittest.skipUnless(shutil.which('java'), 'no JDK here')
    def test_the_real_surface_parks_aims_and_frees_the_pointer(self):
        import test_client_surface_capture as surface
        with tempfile.TemporaryDirectory(prefix='coh-surface-look-') as folder:
            output = Path(folder)
            sources = []
            for name, content in surface.STUBS.items():
                path = output / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
                sources.append(str(path))
            host = output / 'SurfaceLookHost.java'
            host.write_text(SURFACE_LOOK_HOST)
            sources += [str(JAVA / 'ClientSurface.java'), str(JAVA / 'ClientInput.java'), str(JAVA / 'CpLook.java'), str(host)]
            built = subprocess.run(['java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-d', folder, *sources],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            result = subprocess.run(['java', '-cp', folder, PACKAGE + '.SurfaceLookHost'], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.strip(), 'PASS')

    def test_the_activity_and_the_controller_pass_the_look_on(self):
        activity = java('ClientActivity')
        self.assertIn('display.setLookTouchListener(()->{if(consolePort!=null)consolePort.touched();});', activity)
        self.assertIn('@Override public void lookParked(boolean parked){display.setLookParked(parked);}', activity)
        self.assertIn('@Override public void lookAim(float x,float y,int beat){display.lookAim(x,y,beat);}', activity)
        controller = java('CpController')
        self.assertIn('@Override public void parked(boolean parked){host.lookParked(parked);}', controller)
        self.assertIn('@Override public void aim(float x,float y,int beat){host.lookAim(x,y,beat);}', controller)
        # The look chords are binds: they wait for this hero's binds: for the game's word that it has this scheme's
        # file (14.0.3, client patch 0146) or, with a game that does not say, for /bind_load to be typed out.
        self.assertIn('input.setLookReady(follows?matched:enabled&&inGame&&!session.isEmpty()&&!bindsDirty&&hero.equals(loadedFor)&&uptime-loadedAt>=LOOK_AFTER_LOAD_MS);', controller)
        self.assertIn('if(host.loadBinds()){loadedFor=key;bindsDirty=false;loadedAt=now;}', controller)
        self.assertIn('input.setLookReport(game.lookKnown,game.look);', controller)
        # Another session: its pictures are read anew and nothing is known of its look.
        self.assertIn('hud.clearPictures();picturesLoading.clear();pictureFailures.clear();input.lookReset();', controller)
        self.assertIn('final CpIconStore.Icon icon=CpIconStore.read(socketDir,key);', controller)
        self.assertIn('if(!session.equals(seenSession))return;', controller)
        # The layer switched off while parked: the pointer is freed after the game's watch has ended the look.
        self.assertIn('if(input.lookParked())main.postDelayed(()->{if(!enabled)input.lookReset();},LOOK_FREE_MS);', controller)
        # The editor has the two settings.
        dialog = java('CpBindingsDialog')
        for mark in ('draft.look=on;', 'draft.lookSpeed=Math.round(Float.parseFloat(lookSpeed.getText().toString().trim()));'):
            self.assertIn(mark, dialog)

    def test_the_build_lists_the_new_sources(self):
        build = (ROOT / 'armport/app/build_thor_apk.py').read_text()
        for name in ('CpIconStore', 'CpLook'):
            self.assertIn("cohclientinteractive/%s.java'," % name, build)
            self.assertTrue((JAVA / (name + '.java')).is_file())


if __name__ == '__main__':
    unittest.main()
