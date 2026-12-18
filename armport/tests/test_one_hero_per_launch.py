"""0.13.99: one hero in the world per launch (client patch 0141), and the hero's own return.

Owner, 2026-12-03: "if i switch heroes mid session by using the in game log out to character
screen, will there be any issues? If so, please rectify that." The session follows one hero on
both sides (the guest's save check and zone servers, the app's buttons). The same hero may go to
the game's character list and come back (android/guest/character_zoning.py _poll_reentry counts
the login); another hero is refused by the list itself until the launch ends.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]
PATCH = ROOT / 'armport/patches/0141-armport-one-hero-per-launch.patch'


def added(text, path):
    part = text.split('diff --git a/' + path + ' ')[1].split('\ndiff --git ')[0]
    return part, [line[1:].strip() for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')]


class OneHeroPerLaunch(unittest.TestCase):
    def test_series_and_files(self):
        text = PATCH.read_text()
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[140], PATCH.name)   # the 141st patch
        self.assertEqual([line[6:] for line in text.splitlines() if line.startswith('+++ b/')],
                         ['Game/src/UI/uiLogin.c', 'Game/src/UI/uiLogin.h', 'Game/src/UI/uiQuit.c'])

    def test_the_hero_is_named_when_the_game_leaves_the_world_and_only_with_the_switch(self):
        text = PATCH.read_text()
        part, lines = added(text, 'Game/src/UI/uiQuit.c')
        self.assertIn('void quitToLogin(void * data)', part)       # quitToCharacterSelect calls it too
        self.assertEqual([line for line in lines if line and not line.startswith('//')],
                         ['if (e->db_id > 0 && e->pchar)', 'armportRememberLaunchHero(e->name);'])
        _, login = added(text, 'Game/src/UI/uiLogin.c')
        code = '\n'.join(login)
        self.assertIn('const char *value = getenv("ARMPORT_ONE_HERO");', code)
        self.assertIn("asked = value && value[0] == '1' && !value[1];", code)
        # Without the switch, without a name, or once a hero is named: nothing changes.
        self.assertIn('if (!asked || !name || !name[0] || armportLaunchHero[0])\nreturn;', code)
        self.assertIn('strncpyt(armportLaunchHero, name, sizeof(armportLaunchHero));', code)
        self.assertIn('void armportRememberLaunchHero(const char *name);', text)

    def test_the_list_refuses_entering_making_and_deleting_another_hero(self):
        text = PATCH.read_text()
        part, lines = added(text, 'Game/src/UI/uiLogin.c')
        code = '\n'.join(lines)
        self.assertIn('return armportLaunchHero[0] && (!name || stricmp(name, armportLaunchHero) != 0);', code)
        # Enter: the other hero gets the message; the launch's hero takes the stock path unchanged.
        self.assertRegex(part, r'\+ +if \(bLegalCharacterSelected && armportOtherHero\(slot->name\)\)\n\+ +\{\n'
                               r'\+ +armportSayOneHero\(\);[^\n]*\n\+ +\}\n\+ +else if \(bLegalCharacterSelected\)\n'
                               r' +\{\n +LWC_STAGE required_stage')
        # Create: refused at the one function both the Create button and an empty slot call.
        self.assertRegex(part, r' static void createCharacterAndStuff\(int slot\)\n \{\n +int i;\n'
                               r'\+ +if \(armportLaunchHero\[0\]\)[^\n]*\n\+ +\{\n\+ +armportSayOneHero\(\);\n\+ +return;\n\+ +\}')
        # Delete: the button is off once a hero has played.
        self.assertIn('&& !armportLaunchHero[0];', code)
        self.assertIn('printf("ArmPort heroes: another hero was refused\\n");', code)
        self.assertIn('dialogStd(DIALOG_OK, text, NULL, NULL, NULL, NULL, 0);', code)
        message = re.search(r'"This launch is playing %s\. ([^"]*)"\n"([^"]*)"', code)
        self.assertEqual(message.group(1) + message.group(2),
                         'To play, make or delete another hero, enter with %s and use Save character / log out '
                         'in the app, then Finish and Play.')

    def test_the_guest_sets_the_switch_and_reports_what_the_client_printed(self):
        source = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("environment['ARMPORT_ONE_HERO'] = '1'", source)
        for line in ('ArmPort heroes: one hero per launch on', 'ArmPort heroes: this launch plays one hero from here on',
                     'ArmPort heroes: another hero was refused'):
            self.assertIn("b'%s'" % line, source)
            self.assertIn('"%s' % line.replace('launch on', 'launch %s'), PATCH.read_text())
        self.assertIn("self.ctx.report['one_hero_per_launch'] = {", source)

    def test_ci_asks_for_the_return_and_for_the_other_hero_by_one_existing_input(self):
        # The workflow is at GitHub's limit of 25 inputs: the probes are values of single_player_probe.
        workflow = (ROOT / '.github/workflows/armport-app-runtime.yml').read_text()
        self.assertIn("COH_CONTROLLER_PROBE: ${{ inputs.single_player_probe == 'controller' && '1' || '' }}", workflow)
        self.assertIn("COH_RELOG_PROBE: ${{ (inputs.single_player_probe == 'controller' || inputs.single_player_probe == 'switch') && '1' || '' }}", workflow)
        self.assertIn("COH_HEROES_PROBE: ${{ (inputs.single_player_probe == 'heroes' || inputs.single_player_probe == 'switch') && '1' || '' }}", workflow)
        host = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn('require_controller_probe(report, observer)\n                require_relog_probe(report, observer)', host)
        self.assertIn("command.insert(command.index('/usr/bin/python3'), 'COH_CONSOLEPORT=1')", host)
        self.assertIn('reopen.ReopenInteraction.OTHER_HERO_SLOT = None if made else SECOND_SLOT', host)


if __name__ == '__main__':
    unittest.main()
