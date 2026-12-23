"""14.0.20: solo task forces, teammates, and two crash guards (patches/mapserver-single-player/0005), server only.

Text checks of the patch and its claim, the teammate definitions against the game's own data,
and the teammate upkeep itself: the functions the patch adds to pnpc.c are compiled here as
they stand in the patch, against stand-ins for the engine calls they make, and run through a
hero's day (recruit, defeat, dismiss, level, leave and return). The MapServer build compiles
them against the real engine; a CI stage runs them (ARMPORT_TEAMMATES_SELFTEST).
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/scripts'), str(ROOT / 'android/guest'), str(ROOT / 'armport/app'),
                str(ROOT / 'tools/android/interactive')]
import armport_server_metrics_contract as contract
import prepare_server_metrics_source as producer
# At collection, as the other guest tests do: the producer's own tests later put an older tree's
# guest folder on the path (ARMPORT_SERVER_BASELINE_ROOT), and a first import then would find that one.
import local_character_server as guest_server  # noqa: E402

PATCH = ROOT / producer.SOLO_PLAY_PATCH
DEFS = ROOT / 'upstream/i24/data/defs/villains'


def sections(text):
    """{file: its part of the patch}"""
    found = {}
    for part in text.split('\ndiff --git ')[0:]:
        name = re.search(r'^\+\+\+ b/(\S+)$', part, re.M)
        if name:
            found[name.group(1)] = part
    return found


def added(text):
    return '\n'.join(line[1:] for line in text.splitlines() if line.startswith('+') and not line.startswith('+++'))


class ThePatch(unittest.TestCase):
    def setUp(self):
        self.text = PATCH.read_text()
        self.parts = sections(self.text)
        self.added = added(self.text)

    def test_six_server_files_nothing_removed_and_no_client_patch(self):
        self.assertEqual([line[6:] for line in self.text.splitlines() if line.startswith('+++ b/')],
                         ['Common/auction/AuctionClient.c', 'MapServer/src/dbcomm/dbcomm.c',
                          'MapServer/src/storyarc/contactDialog.c', 'MapServer/src/storyarc/pnpc.c',
                          'MapServer/src/taskforce.c', 'libs/UtilitiesLib/src/utils/SuperAssert.c'])
        # Nothing is removed: with both switches unset every function runs its original lines.
        self.assertEqual([line for line in self.text.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        # The game client is not rebuilt for this: no patch of its series touches these two files or names the switches.
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(len(series), 151)
        for name in series:
            client = (ROOT / 'armport/patches' / name).read_text(errors='replace')
            self.assertNotIn('ARMPORT_SOLO_TASK_FORCES', client, name)
            self.assertNotIn('ARMPORT_TEAMMATES', client, name)
            self.assertNotIn('ARMPORT_SOFT_DEVASSERT', client, name)
            self.assertNotIn('+++ b/Common/auction/AuctionClient.c', client, name)
        # The unlock patch (0002, the same as the client's 0136) is as it was.
        self.assertEqual(producer.digest(producer.unlock_patch_bytes()), contract.UNLOCK_PATCH)
        self.assertEqual((ROOT / 'armport/patches/0136-armport-single-player-unlock.patch').read_text(),
                         (ROOT / producer.UNLOCK_PATCH).read_text())

    def test_four_switches_read_once_each_and_off_when_unset(self):
        self.assertEqual(self.added.count('getenv('), 4)
        for name in ('ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT'):
            self.assertEqual(self.added.count('getenv("' + name + '")'), 1, name)
        self.assertEqual(self.added.count("(value && value[0] == '1' && value[1] == 0) ? 1 : 0;"), 4)
        # Every caller asks the switch before anything else.
        tick = self.added[self.added.index('void armportTeammatesTick(void)'):]
        self.assertLess(tick.index('if (!armport_teammates())\n        return;'), tick.index('dbSecondsSince2000()'))
        self.assertIn('    if (armport_teammates())\n    {\n        snprintf(line, sizeof(line), "Teammates (%d with you)"', self.added)
        self.assertIn('else if (kind == ARMPORT_VENDOR_LINK_TEAM && armport_teammates())', self.added)

    def test_one_hero_may_start_a_task_force_and_every_task_force_scales(self):
        dialog = added(self.parts['MapServer/src/storyarc/contactDialog.c'])
        self.assertIn('int armport_solo_task_forces(void)', dialog)
        self.assertIn('        if (armport_solo_task_forces() && teamsize < contact->minTaskForceSize)\n'
                      '            teamsize = contact->minTaskForceSize;', dialog)
        # In the game's own lines: after the team is counted, before the size is compared.
        part = self.parts['MapServer/src/storyarc/contactDialog.c']
        self.assertLess(part.index('             teamsize = player->teamup->members.count;'),
                        part.index('+        if (armport_solo_task_forces() && teamsize < contact->minTaskForceSize)'))
        self.assertLess(part.index('+        if (armport_solo_task_forces() && teamsize < contact->minTaskForceSize)'),
                        part.index('         if ( teamsize < contact->minTaskForceSize && '))
        force = added(self.parts['MapServer/src/taskforce.c'])
        self.assertIn('extern int armport_solo_task_forces(void);', force)
        self.assertIn('if (armport_solo_task_forces() && PlayerInTaskForceMode(player) && player->taskforce)\n            retval = true;', force)
        self.assertIn(' int TaskForceIsScalable(Entity *player)', self.parts['MapServer/src/taskforce.c'])
        upstream = ROOT / 'upstream/ouroboros/MapServer/src'
        if (upstream / 'taskforce.c').is_file():
            # The three places that ask it: a mission's own flag, the difficulty a task force runs at, a task's difficulty.
            users = {path.name for path in upstream.rglob('*.c') if 'TaskForceIsScalable(' in path.read_text(errors='replace')}
            self.assertEqual(users, {'taskforce.c', 'mission.c', 'notoriety.c', 'task.c'})
            notoriety = (upstream / 'storyarc/notoriety.c').read_text(errors='replace')
            self.assertIn('if (!player->taskforce || onFB ||  onAE || tfScalable ) ', notoriety)
            self.assertIn('difficultyCopy( pDifficulty, &player->storyInfo->difficulty);', notoriety)

    def test_an_auction_request_that_stores_nothing_is_refused_before_the_check_that_ended_the_server(self):
        # Thor, 2026-12-23 06:38:17 (14.0.19, Atlas Park): "Assertion failed ... AuctionClient.c Line: 1060
        # Expression: !!itm->infStored ^ !!itm->amtStored", and the session ended with "Atlas exited".
        part = self.parts['Common/auction/AuctionClient.c']
        guard = part.index('+    if(!(!!itm->infStored ^ !!itm->amtStored))')
        check = part.index('     if(!devassert(!!itm->infStored ^ !!itm->amtStored))')
        self.assertLess(guard, check)
        self.assertEqual(part.count('\n@@ '), 1)                         # one place, in VerifyAddInvItem
        self.assertIn('static bool VerifyAddInvItem(', part.split('\n@@ ')[1].splitlines()[0])
        body = added(part)
        self.assertIn('        return false;', body)
        self.assertLess(body.index('acLog("AuctionClient:Put", e, cmd, itm, NULL, "Refused: AuctionAddInv stores %s"'), body.index('return false;'))
        # A plain sentence, sent as it is (no message key is looked up for it).
        self.assertIn('if(e && !cmd)\n            sendInfoBoxAlreadyTranslated(e, INFO_AUCTION, "The auction house needs a price and a count of at least 1.");', body)
        self.assertIn('printf("ARMPORT_AUCTION_REQUEST_V1 refused inf=%d items=%d price=%d other=%d from_server=%d\\n",', body)
        # No switch: nothing is read from the environment in this file, and a good request passes as before.
        self.assertNotIn('getenv', body)
        upstream = ROOT / 'upstream/ouroboros/Common/auction/AuctionClient.c'
        if upstream.is_file():
            source = upstream.read_text(errors='replace')
            line = source.splitlines()[1059]
            self.assertIn('if(!devassert(!!itm->infStored ^ !!itm->amtStored))', line)     # line 1060 of the report
            # Both callers act on "false": the request is dropped, the answer to the auction server is "no".
            self.assertIn('    if(!VerifyAddInvItem(e,NULL,&itm,pItem,infStoredOverflowCheat))\n    {\n        if(e->pchar)\n'
                          '            e->pchar->auctionInvUpdated = true;\n        return;\n    }', source)
            self.assertIn('                                if(!VerifyAddInvItem(e,cmd,itm,pItem,0))\n                                    break;', source)
            # A bid's stored influence is its count times its price: a price or a count of 0 stores nothing.
            self.assertIn('            itm.infStored = amt * price;', source)

    def test_the_soft_switch_makes_a_failed_development_check_take_its_live_server_branch(self):
        part = self.parts['libs/UtilitiesLib/src/utils/SuperAssert.c']
        body = added(part)
        self.assertIn('const char *value = getenv("ARMPORT_SOFT_DEVASSERT");', body)
        self.assertIn('        if (soft)\n            return 0;', body)
        self.assertLess(part.index('+            return 0;'), part.index('     return isDevelopmentMode();'))
        self.assertIn(' int assertIsDevelopmentMode(void)', part)
        header = ROOT / 'upstream/ouroboros/libs/UtilitiesLib/include/utilitieslib/utils/SuperAssert.h'
        if header.is_file():
            # The one user of the function: devassert. Development mode ends the process; otherwise it reports and goes on.
            text = header.read_text(errors='replace')
            self.assertIn('((exp) || (assertIsDevelopmentMode() ? \\\n\t failmsgf(exp, msg, ##__VA_ARGS__) : \\\n\t (AssertErrorf(__FILE__, __LINE__,', text)
            users = [path.name for path in (ROOT / 'upstream/ouroboros/libs/UtilitiesLib').rglob('*.[ch]')
                     if 'assertIsDevelopmentMode' in path.read_text(errors='replace')]
            self.assertEqual(sorted(users), ['SuperAssert.c', 'SuperAssert.h'])

    def test_the_upkeep_is_called_once_a_tick_on_a_map_server_only(self):
        part = self.parts['MapServer/src/dbcomm/dbcomm.c']
        call = part.index('+        armportTeammatesTick();')
        self.assertLess(part.index(' #if !defined AUX_SERVER_DEFINE && !defined DBQUERY'), call)
        self.assertLess(call, part.index(' #endif', call))
        self.assertIn('@@ void dbComm()', part.replace('@@ -437,6 +437,11 ', ''))
        self.assertIn('void armportTeammatesTick(void)', self.added)
        self.assertIn('next = now + 1;', self.added)

    def test_the_roster_is_in_the_vendors_token_and_console_lines_use_the_games_stream(self):
        self.assertIn('return token ? (token->val >> 8) & ((1 << ARMPORT_TEAM_ROLES) - 1) : 0;', self.added)
        self.assertIn('setRewardToken(e, ARMPORT_VENDOR_TOKEN, (token->val & 255) | ((roster & ((1 << ARMPORT_TEAM_ROLES) - 1)) << 8));', self.added)
        unlock = (ROOT / producer.UNLOCK_PATCH).read_text()
        self.assertIn('#define ARMPORT_VENDOR_TOKEN "TestToken"', unlock)
        self.assertIn('if (getRewardToken(e, ARMPORT_VENDOR_TOKEN))\n+        return;', unlock)       # presence only: the value is free
        # A value is stored with its token (the game's own table of a hero's tokens).
        container = ROOT / 'upstream/ouroboros/MapServer/src/container/containerloadsave.c'
        if container.is_file():
            self.assertIn('"RewardValue", OFFSET(RewardToken, val)', container.read_text(errors='replace'))
        # Never the C runtime's stdout in a map server file that includes the game's file.h.
        self.assertEqual(self.added.count('fflush(fileGetStdout());'), 3)
        self.assertNotIn('fflush(stdout)', self.added)
        self.assertEqual(self.added.count('printf("ARMPORT_TEAMMATE_V1 '), 2)
        # The auction file does not include file.h (there fflush and FILE are the C runtime's): its
        # line is flushed by a function of the vendor's file, which does. Without a flush the line
        # would wait in the stream's buffer for another one, and be lost with a server that is ended.
        self.assertIn('void armportConsoleFlush(void)\n{\n    fflush(fileGetStdout());\n}', self.added)
        self.assertEqual(self.added.count('extern void armportConsoleFlush(void);'), 1)
        self.assertEqual(self.added.count('armportConsoleFlush();'), 1)
        self.assertIn('void armportConsoleFlush(void)', self.parts[producer.PNPC])
        self.assertIn('armportConsoleFlush();', self.parts[producer.AUCTIONCLIENT])
        stock = ROOT / 'upstream/ouroboros'
        if (stock / producer.AUCTIONCLIENT).is_file():
            self.assertNotIn('utils/file.h', (stock / producer.AUCTIONCLIENT).read_text(errors='replace'))
            self.assertIn('../Common/auction/AuctionClient.c', (stock / 'MapServer/CMakeLists.txt').read_text(errors='replace'))
            # The engine's printf writes to the same stream and flushes it only for another platform.
            timing = (stock / 'libs/UtilitiesLib/src/utils/timing.c').read_text(errors='replace')
            self.assertIn('result = vfprintf(fileGetStdout(), format, argptr);', timing)

    def test_every_checked_string_call_is_given_an_array(self):
        # snprintf, strcpy, strncpy, strcat (and sprintf, strncat, vsnprintf) are the server's macros
        # over the size of their first argument: a char * there is a compile error (TheUpkeep has the
        # compiler's word for the teammates' functions; this reads every added line of every file).
        arrays = {'line': r'char line\[LEN_CONTACT_RESPONSE\];', 'note': r'char note\[256\];', 'name': r'char name\[128\];',
                  'response.dialog': None, 'pet->name': None}
        calls = re.findall(r'\b(snprintf|sprintf|vsnprintf|vsprintf|strcpy|strncpy|strcat|strncat|strcatf)\(\s*([^,()]+?)\s*,', self.added)
        self.assertGreaterEqual(len(calls), 12)
        self.assertEqual({target for _, target in calls} - set(arrays), set())
        pnpc = self.parts[producer.PNPC]
        unlock = (ROOT / producer.UNLOCK_PATCH).read_text()
        for target, declaration in arrays.items():
            if declaration:
                self.assertTrue(re.search(declaration, pnpc) or re.search(declaration, unlock), target)
        # The two members: arrays in the engine's own headers.
        stock = ROOT / 'upstream/ouroboros'
        if (stock / 'Common/entity/entity.h').is_file():
            self.assertRegex((stock / 'Common/entity/entity.h').read_text(errors='replace'), r'char\s+name\[MAX_NAME_LEN\];')
            dialog = (stock / 'Common/storyarc/contactCommon.h').read_text(errors='replace')
            self.assertRegex(dialog, r'char\s+dialog\[LEN_CONTACT_DIALOG\];')
        # No function of the patch takes a buffer to print into.
        self.assertNotRegex(self.added, r'\(\s*[^)]*char \*name, int size\)')
        self.assertNotIn('armportTeamDefName', self.added)
        self.assertIn('static const char *armportTeamBand(int role, int villain, int level)', self.added)

    def test_every_declaration_is_at_the_start_of_its_block(self):
        # The server is built as C by a compiler that takes declarations only there. The teammate
        # functions are also compiled that way below (TheUpkeep); this reads every added line.
        typed = re.compile(r'^\s+(?:static |const )*(?:int|char|U32|Entity|ArmportTeamState|RewardToken|ContactResponse|'
                           r'ArmportTeamBand|ArmportTeamRole) [*\w]')
        lines, inside_type = self.added.splitlines(), False
        for index, line in enumerate(lines):
            if line.startswith('typedef struct'):
                inside_type = '}' not in line
            elif inside_type and line.startswith('}'):
                inside_type = False
            if inside_type or not typed.match(line) or line.rstrip().endswith(')'):
                continue
            before = index - 1
            while before >= 0 and (typed.match(lines[before]) or not lines[before].strip() or lines[before].strip().startswith('//')):
                before -= 1
            self.assertTrue(lines[before].strip().endswith('{'), 'declaration after a statement: ' + line.strip())
        self.assertGreater(sum(1 for line in lines if typed.match(line)), 25)


class TheClaim(unittest.TestCase):
    def test_the_producer_and_the_guest_name_the_same_patch_files_and_switches(self):
        self.assertEqual(producer.digest(producer.solo_play_patch_bytes()), contract.SOLO_PLAY_PATCH)
        self.assertEqual(tuple(producer.SOLO_PLAY_SOURCES), contract.SOLO_PLAY_SOURCES)
        entry = producer.CONTRACT['solo_play']
        self.assertEqual(entry['environment_variables'], [contract.SOLO_TASK_FORCES_ENV, contract.TEAMMATES_ENV, contract.SOFT_DEVASSERT_ENV])
        self.assertEqual(entry['auction_request']['record_prefix'], contract.AUCTION_REQUEST_PREFIX)
        self.assertEqual(entry['teammates']['roles'], list(contract.TEAMMATE_ROLES))
        source = (ROOT / 'armport/scripts/prepare_server_metrics_source.py').read_text()
        # Applied last, after the unlock patch whose pnpc.c and dbcomm.c it changes again.
        self.assertLess(source.index('apply_patch(stage, unlock_patch_bytes())'), source.index('apply_patch(stage, solo_play_patch_bytes())'))
        self.assertLess(source.index('apply_patch(stage, waypoint_patch_bytes())'), source.index('apply_patch(stage, solo_play_patch_bytes())'))
        for name in producer.SOLO_PLAY_SOURCES:
            self.assertIn(name, producer.FILES)
        self.assertEqual(re.findall(r'\{ "(\w+)", \{ "Generic', added(PATCH.read_text())), list(contract.TEAMMATE_ROLES))

    def build(self):
        build = {'build_input': {'patched_sha256': {}, 'contract': {}}}
        for name in contract.UNLOCK_SOURCES:
            build['build_input']['patched_sha256'][name] = '0' * 64
        build['build_input'].update(account_unlock_patch={'path': producer.UNLOCK_PATCH, 'sha256': contract.UNLOCK_PATCH})
        build['build_input']['contract']['account_unlock'] = json.loads(json.dumps(producer.CONTRACT['account_unlock']))
        return build

    def test_a_build_is_accepted_only_with_the_exact_patch_and_claim(self):
        build = self.build()
        self.assertFalse(contract.solo_play_changed(build))                 # 14.0.19's server: no claim, no change
        for name in contract.SOLO_PLAY_SOURCES:
            build['build_input']['patched_sha256'][name] = '0' * 64
        build['build_input'].update(solo_play_patch={'path': producer.SOLO_PLAY_PATCH, 'sha256': contract.SOLO_PLAY_PATCH})
        build['build_input']['contract']['solo_play'] = json.loads(json.dumps(producer.CONTRACT['solo_play']))
        self.assertTrue(contract.solo_play_changed(build))
        solo = lambda b: b['contract']['solo_play']
        for change in (lambda b: b['solo_play_patch'].update(sha256='1' * 64),
                       lambda b: b.pop('solo_play_patch'),
                       lambda b: b['contract'].pop('solo_play'),
                       lambda b: solo(b).update(disabled_by_default=False),
                       lambda b: solo(b).update(client_changed=True),
                       lambda b: solo(b).update(environment_variables=['ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES']),
                       lambda b: solo(b)['soft_development_checks'].update(other_assertions_changed=True),
                       lambda b: solo(b).pop('soft_development_checks'),
                       lambda b: solo(b)['auction_request'].update(accepted_requests_changed=True),
                       lambda b: solo(b)['auction_request'].update(function='ent_AddAuctionInvItemXact'),
                       lambda b: solo(b).pop('auction_request'),
                       lambda b: solo(b).update(gameplay_decisions_changed_when_unset=True),
                       lambda b: solo(b)['solo_task_forces']['team_size'].update(other_requirements_changed=True),
                       lambda b: solo(b)['solo_task_forces']['scaling'].update(function='MissionNumHeroes'),
                       lambda b: solo(b)['teammates'].update(made_by='a_new_entity_type'),
                       lambda b: solo(b)['teammates'].update(data_files_changed=True),
                       lambda b: solo(b)['teammates'].update(roles=['Tank']),
                       lambda b: solo(b)['teammates'].update(record_prefix='OTHER'),
                       lambda b: solo(b)['teammates']['upkeep'].update(called_from='svrTick'),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[0]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[1]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[2]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[3]),
                       lambda b: b.pop('account_unlock_patch')):               # pnpc.c carries both patches
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
                contract.solo_play_changed(changed)
        # Any one of the four files changed without the claim: refused.
        for name in contract.SOLO_PLAY_SOURCES:
            silent = self.build()
            silent['build_input']['patched_sha256'][name] = '0' * 64
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'outside the reviewed solo play patch'):
                contract.solo_play_changed(silent)

    def test_the_guest_checks_the_claim_with_the_others(self):
        source = (ROOT / 'android/guest/armport_server_metrics_contract.py').read_text()
        authenticate = source[source.index('def _authenticate(path, package):'):source.index('def _proof(')]
        self.assertIn('    waypoint_changed(build)\n    solo_play_changed(build)\n', authenticate)
        self.assertIn('def solo_play_available():', source)


class GuestAndCi(unittest.TestCase):
    """The switches reach a zone server only when the app's option asks and its build knows them."""
    PACKAGE = {'armport_server_metrics': {}}

    def environment(self, options, *, vendor=True, available=True, package=PACKAGE, inherited=None):
        server = guest_server
        from unittest.mock import patch
        names = ('COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_TEAMMATES_SELFTEST', 'COH_SOFT_SERVER_CHECKS')
        clean = {name: options.get(name, '') for name in names}
        environment = dict(inherited or {})
        with patch.dict(os.environ, clean), patch.object(contract, 'solo_play_available', return_value=available):
            record = server.solo_play_environment(environment, package, vendor=vendor)
        return environment, record

    def test_each_option_gives_its_own_switch_and_nothing_else(self):
        environment, record = self.environment({})
        self.assertEqual((environment, record['applied'], record['reason'], record['supported_by_the_server']), ({}, [], 'not_requested', True))
        environment, record = self.environment({'COH_SOLO_TASK_FORCES': '1'})
        self.assertEqual(environment, {'ARMPORT_SOLO_TASK_FORCES': '1'})
        environment, record = self.environment({'COH_SOFT_SERVER_CHECKS': '1'})
        self.assertEqual((environment, record['applied']), ({'ARMPORT_SOFT_DEVASSERT': '1'}, ['ARMPORT_SOFT_DEVASSERT']))
        environment, record = self.environment({'COH_TEAMMATES': '1'})
        self.assertEqual(environment, {'ARMPORT_TEAMMATES': '1'})
        environment, record = self.environment({'COH_TEAMMATES_SELFTEST': '1'})            # the self-test alone asks for nothing
        self.assertEqual(environment, {})
        everything = {'COH_SOLO_TASK_FORCES': '1', 'COH_TEAMMATES': '1', 'COH_TEAMMATES_SELFTEST': '1', 'COH_SOFT_SERVER_CHECKS': '1'}
        environment, record = self.environment(everything)
        self.assertEqual(environment, {'ARMPORT_SOLO_TASK_FORCES': '1', 'ARMPORT_TEAMMATES': '1', 'ARMPORT_TEAMMATES_SELFTEST': '1',
                                       'ARMPORT_SOFT_DEVASSERT': '1'})
        self.assertEqual(record['applied'], ['ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT'])
        for value in ('0', 'yes', '11', ''):
            environment, _ = self.environment({name: value for name in everything})
            self.assertEqual(environment, {}, value)

    def test_teammates_need_the_vendor_and_every_switch_needs_a_server_that_knows_it(self):
        everything = {'COH_SOLO_TASK_FORCES': '1', 'COH_TEAMMATES': '1', 'COH_TEAMMATES_SELFTEST': '1', 'COH_SOFT_SERVER_CHECKS': '1'}
        environment, record = self.environment(everything, vendor=False)
        self.assertEqual(environment, {'ARMPORT_SOLO_TASK_FORCES': '1', 'ARMPORT_SOFT_DEVASSERT': '1'})
        self.assertEqual(record['teammates_reason'], 'the_vip_vendor_is_not_on')
        environment, record = self.environment(everything, available=False)
        self.assertEqual((environment, record['applied'], record['reason'], record['supported_by_the_server']),
                         ({}, [], 'switches_not_in_admitted_build', False))
        for package in ({}, None, {'other': 1}):                                         # the 0.13.36 server
            environment, record = self.environment(everything, package=package)
            self.assertEqual((environment, record['reason']), ({}, 'no_metrics_mapserver'))

    def test_a_failure_gives_nothing_and_never_stops_a_start(self):
        server = guest_server
        from unittest.mock import patch
        environment = {'KEEP': '1'}
        with patch.dict(os.environ, {'COH_SOLO_TASK_FORCES': '1', 'COH_TEAMMATES': '1', 'COH_SOFT_SERVER_CHECKS': '1'}), \
                patch.object(contract, 'solo_play_available', side_effect=[True, ValueError('claim differs')]):
            first = server.solo_play_environment(environment, self.PACKAGE, vendor=True)
            self.assertEqual(len(first['applied']), 3)
            second = server.solo_play_environment(environment, self.PACKAGE, vendor=True)
        self.assertEqual((second['applied'], second['reason'], second['error_type']), ([], 'error', 'ValueError'))
        self.assertEqual(environment, {'KEEP': '1'})                                    # what the first call set is taken back
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        metrics = source[source.index('    def map_metrics_environment(self, environment, runtime):'):source.index('    def start_map(self):')]
        # An inherited switch never reaches a zone server: all four are dropped before anything is decided.
        self.assertIn("'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT'):\n"
                      "            environment.pop(name, None)", metrics)
        self.assertIn("solo = solo_play_environment(environment, getattr(self, 'map_package', None),\n"
                      "                                     vendor='ARMPORT_POWER_VENDOR' in unlock['applied'])", metrics)
        self.assertIn("            report['solo_play'] = solo\n", metrics)

    def test_the_report_counts_each_zone_servers_lines(self):
        import character_zoning as zoning
        console = bytearray(
            b'Server ready.\r\nARMPORT_TEAMMATE_V1 selftest db_id=7 roster=15 level=12 villain=1\r\n'
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=GenericVillains_Brute_SS_11-20 made=1 removed=0\r\n'
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Melee level=12 def=GenericVillains_Stalker_MA_11-15_Female made=2 removed=0\n'
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=13 def=GenericVillains_Brute_SS_11-20 made=3 removed=1\n'
            b'ARMPORT_AUCTION_REQUEST_V1 refused inf=0 items=0 price=0 other=1 from_server=0\n'
            b' ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=GenericHeroes_x made=9 removed=9\n'      # not at a line start
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Healer level=12 def=GenericHeroes_x made=9 removed=9\n'      # no such role
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=Other_x made=9 removed=9\n')               # not a generic critter
        lines = zoning.solo_play_lines(console)
        self.assertEqual((lines['teammates_made'], lines['teammates_made_by_role'], lines['teammates_removed']), (3, {'Tank': 2, 'Melee': 1}, 1))
        self.assertEqual(lines['teammate_selftests'], [{'db_id': 7, 'roster': 15, 'level': 12, 'villain': True}])
        self.assertEqual((lines['auction_requests_refused'], lines['auction_requests_refused_last']),
                         (1, [{'inf': 0, 'items': 0, 'price': 0, 'other': 1, 'from_server': False}]))
        self.assertFalse(lines['is_success_proof'])
        self.assertEqual(zoning.solo_play_lines(bytearray(b'nothing\n'))['teammates_made'], 0)
        many = bytearray(b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=GenericHeroes_SS_Tanker_11-20 made=1 removed=0\n' * 40)
        self.assertEqual((zoning.solo_play_lines(many)['teammates_made'], len(zoning.solo_play_lines(many)['teammates_last'])), (40, zoning.SOLO_PLAY_ROWS))
        # Every line the patch prints is one this reads: the two prefixes and their fields.
        text = added(PATCH.read_text())
        for prefix in ('ARMPORT_TEAMMATE_V1 made db_id=%d role=%s level=%d def=%s made=%d removed=%d',
                       'ARMPORT_TEAMMATE_V1 selftest db_id=%d roster=%d level=%d villain=%d',
                       'ARMPORT_AUCTION_REQUEST_V1 refused inf=%d items=%d price=%d other=%d from_server=%d'):
            self.assertIn('printf("' + prefix + '\\n"', text)
        collect = (ROOT / 'android/guest/character_zoning.py').read_text()
        self.assertIn("row['solo_play'] = solo_play_lines(process.output)", collect)

    def test_ci_runs_the_single_player_probe_with_the_options_and_requires_the_teammates(self):
        import interactive_host as host
        from unittest.mock import patch
        clean = {'COH_SINGLE_PLAYER_PROBE': '', 'COH_SINGLE_PLAYER_PROBE_PART': '', 'COH_STOCK_TRAVEL': ''}
        with patch.dict(os.environ, clean):
            self.assertFalse(host.solo_play_requested())
        with patch.dict(os.environ, dict(clean, COH_SINGLE_PLAYER_PROBE='1')):
            self.assertTrue(host.solo_play_requested())
        self.assertEqual(host.SOLO_PLAY_OPTIONS, ('COH_SOLO_TASK_FORCES=1', 'COH_TEAMMATES=1', 'COH_TEAMMATES_SELFTEST=1'))
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        if solo_play_requested():\n            # 14.0.20: as the app's three test options, and the zone servers' teammate self-test.\n"
                      "            for option in SOLO_PLAY_OPTIONS:\n                command.insert(command.index('/usr/bin/python3'), option)\n", source)
        # Every session of the zoning flow asks for the zone servers to survive their checks, as the app does by default.
        travel = source[source.index("        if stock_travel_requested():\n            require(args.external_maps_dbserver is not None, 'Stock travel needs"):]
        self.assertIn("command.insert(command.index('/usr/bin/python3'), SOFT_CHECKS_OPTION)", travel[:travel.index('        if early_zone_requested():')])
        self.assertIn('        require_solo_play(created, solo_play_requested())', source)
        self.assertIn('        require_solo_play(reopened, solo_play_requested(), lines_required=stock_travel_requested())', source)
        self.assertIn(".replace('interactive result', 'solo play ' + name, 1))", source)
        roles = {role: 1 for role in host.TEAMMATE_ROLES}
        good = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True,
                                                   'applied': list(host.SOLO_PLAY_SWITCHES) + [host.SOFT_CHECKS_SWITCH]}},
                'character_zoning': {'launch_history': {'generations': [
                    {'solo_play': {'teammates_made': 4, 'teammates_made_by_role': roles, 'teammate_selftests': [{'db_id': 3, 'roster': 15}],
                                   'auction_requests_refused': 0, 'teammates_last': []}},
                    {'solo_play': {'teammates_made': None, 'reason': 'TypeError'}}]}}}
        self.assertEqual(host.require_solo_play(good, True, True)['supported_by_the_server'], True)
        self.assertEqual(host.solo_play_summary(good)['zone_servers']['by_role'], roles)
        import copy
        def changed(change):
            value = copy.deepcopy(good); change(value); return value
        lines = lambda value: value['character_zoning']['launch_history']['generations'][0]['solo_play']
        for report, message in (
                (changed(lambda v: v['character_reopen']['solo_play'].update(supported_by_the_server=False)), 'were not given the switches'),
                (changed(lambda v: v['character_reopen']['solo_play']['applied'].remove('ARMPORT_TEAMMATES')), 'were not given the switches'),
                (changed(lambda v: v['character_reopen']['solo_play']['applied'].remove('ARMPORT_SOFT_DEVASSERT')), 'was not given it'),
                (changed(lambda v: lines(v).update(teammate_selftests=[])), 'No zone server recruited'),
                (changed(lambda v: lines(v).update(teammate_selftests=[{'db_id': 3, 'roster': 7}])), 'No zone server recruited'),
                (changed(lambda v: lines(v).update(teammates_made=3, teammates_made_by_role={'Tank': 3})), 'did not make a teammate of every role'),
                (changed(lambda v: v.pop('character_zoning')), 'No zone server recruited'),
                ({}, 'were not given the switches')):
            with self.subTest(message=message), self.assertRaisesRegex(Exception, message):
                host.require_solo_play(report, True, True)
        # A session without the two test options: nothing is required of teammates; the default-on switch still is.
        plain = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'applied': ['ARMPORT_SOFT_DEVASSERT']}}}
        self.assertEqual(host.require_solo_play(plain, False)['applied'], ['ARMPORT_SOFT_DEVASSERT'])
        with self.assertRaisesRegex(Exception, 'was not given it'):
            host.require_solo_play({'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'applied': []}}}, False)
        self.assertIsNone(host.require_solo_play({}, False))
        # A server that does not know the switches (the 0.13.36 one): nothing is required.
        old = {'character_reopen': {'solo_play': {'supported_by_the_server': False, 'soft_checks_requested': True, 'applied': [], 'reason': 'no_metrics_mapserver'}}}
        self.assertEqual(host.require_solo_play(old, False)['reason'], 'no_metrics_mapserver')


HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
typedef unsigned int U32;
typedef long long S64;
typedef S64 EntityRef;
#define MAX_NAME_LEN 32
#define strnicmp strncasecmp
#define SAFE_FREE(p) do { free(p); (p) = NULL; } while (0)
#define ARMPORT_VENDOR_TOKEN "TestToken"
#define LOG_ENTITY 0
#define LOG_LEVEL_IMPORTANT 0
#define LOG_ENT(e, a, b, c, ...) logged++
typedef struct CharacterAttributes { float fHitPoints; } CharacterAttributes;
typedef struct Character { CharacterAttributes attrCur; int combat_level; } Character;
typedef struct VillainDef { const char *name; } VillainDef;
typedef struct RewardToken { const char *reward; int val; U32 timer; } RewardToken;
typedef struct AIVars { void *base; } AIVars;
typedef struct EntPlayer { int villain; RewardToken *token; } EntPlayer;
typedef struct Entity
{
    int type, db_id;
    EntityRef ref, erOwner, erCreator;
    EntPlayer *pl; Character *pchar; const VillainDef *villainDef; AIVars *ai;
    EntityRef *petList; int petList_size;
    unsigned commandablePet : 1;
    char name[MAX_NAME_LEN]; char *petName;
    int level_made, stance;
} Entity;
#define ENTTYPE_PLAYER 1
#define ENTTYPE(e) ((e)->type)
#define ENT_IS_VILLAIN(e) (((e) && (e)->pl) ? (e)->pl->villain : 0)
#define ENTAI(e) ((e)->ai)
typedef struct { int count, max; Entity **ents; } PlayerEnts;
enum { PLAYER_ENTS_ACTIVE, PLAYER_ENTTYPE_COUNT };
static PlayerEnts player_ents[PLAYER_ENTTYPE_COUNT];
static Entity *world[64];
static EntityRef next_ref = 100;
static U32 now_seconds = 1000;
static int logged, behavior_ready = 1, created, destroyed, known_only;
static AIVars shared_ai;
static FILE *fileGetStdout(void) { return stdout; }
static U32 dbSecondsSince2000(void) { return now_seconds; }
static EntityRef erGetRef(Entity *e) { return e ? e->ref : 0; }
static Entity *erGetEnt(EntityRef ref)
{
    int i;
    for (i = 0; i < 64; i++) if (world[i] && world[i]->ref == ref) return world[i];
    return NULL;
}
static RewardToken *getRewardToken(Entity *e, const char *name) { (void)name; return e->pl->token; }
static RewardToken *setRewardToken(Entity *e, const char *name, int val) { (void)name; e->pl->token->val = val; return e->pl->token; }
static int character_GetCombatLevelExtern(Character *p) { return p->combat_level; }
static const char *known[400]; static int known_count;
static const VillainDef *villainFindByName(const char *name)
{
    static VillainDef any = { "any" };
    int i;
    if (!known_only) return &any;
    for (i = 0; i < known_count; i++) if (strcmp(known[i], name) == 0) return &any;
    return NULL;
}
static void unlist(Entity *owner, Entity *pet)
{
    int i;
    for (i = owner->petList_size - 1; i >= 0; i--)
        if (owner->petList[i] == pet->ref) { owner->petList[i] = owner->petList[owner->petList_size - 1]; owner->petList_size--; }
}
static void vanish(Entity *pet)        /* the entity is freed; its reference stays in the owner's list, as in the engine */
{
    int i;
    for (i = 0; i < 64; i++) if (world[i] == pet) world[i] = NULL;
}
static void character_DestroyPetByEnt(Entity *owner, Entity *pet) { unlist(owner, pet); vanish(pet); destroyed++; }
static Entity *character_CreateArenaPet(Entity *owner, char *def, int level)
{
    Entity *pet = calloc(1, sizeof(Entity));
    VillainDef *villain = calloc(1, sizeof(VillainDef));
    int i;
    villain->name = strdup(def);
    pet->ref = ++next_ref; pet->erOwner = pet->erCreator = owner->ref;
    pet->pchar = calloc(1, sizeof(Character)); pet->pchar->attrCur.fHitPoints = 100; pet->pchar->combat_level = level;
    pet->villainDef = villain; pet->ai = &shared_ai; pet->commandablePet = 1; pet->level_made = level;
    strcpy(pet->name, "Longbow"); pet->petName = strdup("Longbow");
    owner->petList = realloc(owner->petList, sizeof(EntityRef) * (owner->petList_size + 1));
    owner->petList[owner->petList_size++] = pet->ref;
    for (i = 0; i < 64; i++) if (!world[i]) { world[i] = pet; break; }
    created++;
    return pet;
}
static int aiBehaviorGetTopBehaviorByName(Entity *e, void *base, const char *name) { (void)e; (void)base; return behavior_ready && strcmp(name, "Pet") == 0 ? 7 : 0; }
static void aiBehaviorAddFlag(Entity *e, void *base, int handle, const char *flag) { (void)base; if (handle == 7 && strcmp(flag, "StanceDefensive") == 0) e->stance++; }

@CHECKED_STRINGS@
@BLOCK@
#undef snprintf
#undef strncpy
#undef strcpy
#undef strcat

static int failures;
#define CHECK(condition) do { if (!(condition)) { failures++; printf("FAIL line %d: %s\n", __LINE__, #condition); } } while (0)
static Entity *hero(int db_id, int level, int villain, int token)
{
    Entity *e = calloc(1, sizeof(Entity));
    e->type = ENTTYPE_PLAYER; e->db_id = db_id; e->ref = ++next_ref;
    e->pl = calloc(1, sizeof(EntPlayer)); e->pl->villain = villain;
    if (token) { e->pl->token = calloc(1, sizeof(RewardToken)); e->pl->token->val = 1; }
    e->pchar = calloc(1, sizeof(Character)); e->pchar->attrCur.fHitPoints = 500; e->pchar->combat_level = level;
    return e;
}
static Entity *one[1];
static void enter(Entity *e) { one[0] = e; player_ents[PLAYER_ENTS_ACTIVE].ents = one; player_ents[PLAYER_ENTS_ACTIVE].count = 1; }
static void tick(int seconds) { int i; for (i = 0; i < seconds; i++) { now_seconds++; armportTeammatesTick(); } }
static Entity *mate(Entity *e, int role) { return armportTeamFind(e, role); }
static int here(Entity *e) { int role, n = 0; for (role = 0; role < ARMPORT_TEAM_ROLES; role++) n += mate(e, role) != NULL; return n; }

int main(int argc, char **argv)
{
    Entity *e, *pet, *again;
    int side, role, level;
    if (argc > 1 && strcmp(argv[1], "names") == 0)
    {
        /* Every name the upkeep itself would ask the engine for: a hero of each side and level recruits all four. */
        freopen("/dev/null", "w", stdout);
        for (side = 0; side < 2; side++) for (level = 1; level <= 54; level++)
        {
            e = hero(1000 + side * 100 + level, level, side, 1); e->pl->token->val = 1 | (15 << 8); enter(e);
            tick(1);
            for (role = 0; role < ARMPORT_TEAM_ROLES; role++)
            {
                pet = mate(e, role);
                if (!pet) { fprintf(stderr, "no teammate for side %d role %d level %d\n", side, role, level); return 1; }
                fprintf(stderr, "%d %s %d %s\n", side, armport_team_roles[role].label, level, pet->villainDef->name);
                character_DestroyPetByEnt(e, pet);
            }
        }
        return 0;
    }
    if (argc > 1 && strcmp(argv[1], "off") == 0)
    {
        e = hero(7, 30, 0, 1); e->pl->token->val = 1 | (15 << 8); enter(e);
        tick(5);
        CHECK(created == 0 && here(e) == 0);                       /* the switch is unset: nothing at all */
        printf(failures ? "FAILED\n" : "OK off\n");
        return failures != 0;
    }
    if (argc > 1 && strcmp(argv[1], "selftest") == 0)
    {
        e = hero(7, 12, 1, 0); enter(e);
        tick(3);
        CHECK(created == 0);                                       /* no vendor token yet: nothing, and it asks again */
        e->pl->token = calloc(1, sizeof(RewardToken)); e->pl->token->val = 1;
        tick(2);
        CHECK(armportTeamRoster(e) == 15 && e->pl->token->val == (1 | (15 << 8)) && created == 4);
        again = hero(8, 12, 0, 1); enter(again);
        tick(3);
        CHECK(armportTeamRoster(again) == 0 && created == 4);      /* the first hero only */
        printf(failures ? "FAILED\n" : "OK selftest\n");
        return failures != 0;
    }
    /* a hero's day */
    e = hero(7, 30, 0, 1); enter(e);
    tick(3);
    CHECK(created == 0 && armportTeamRoster(e) == 0 && armportTeamCount(e) == 0);
    CHECK(armportTeamSetRoster(e, 1 | 4) == 1 && armportTeamRoster(e) == 5 && armportTeamCount(e) == 2);
    CHECK((e->pl->token->val & 255) == 1);                         /* the vendor's own mark is untouched */
    behavior_ready = 0;
    tick(1);
    CHECK(created == 2 && here(e) == 2);
    pet = mate(e, 0);
    CHECK(pet && strcmp(pet->villainDef->name, "GenericHeroes_SS_Tanker_21-30") == 0 && pet->level_made == 30);
    CHECK(pet && strcmp(pet->name, "Tank") == 0 && strcmp(pet->petName, "Tank") == 0);
    pet = mate(e, 2);
    CHECK(pet && strcmp(pet->villainDef->name, "GenericHeroes_Energy_Blaster_20-25") == 0 && pet->level_made == 30);
    CHECK(mate(e, 1) == NULL && mate(e, 3) == NULL);
    tick(3);
    CHECK(created == 2 && mate(e, 0)->stance == 0);                /* its behaviour is not running yet: asked again */
    behavior_ready = 1;
    tick(5);
    CHECK(created == 2 && mate(e, 0)->stance == 1 && mate(e, 2)->stance == 1);    /* the first stance, once */
    /* defeated: the body is seen, goes, and the teammate is back after the rest */
    pet = mate(e, 0); pet->pchar->attrCur.fHitPoints = 0;
    tick(2);
    CHECK(created == 2 && mate(e, 0) == pet);
    vanish(pet);
    tick(1);
    CHECK(created == 2 && mate(e, 0) == NULL);
    tick(ARMPORT_TEAM_REST_SECONDS - 2);
    CHECK(created == 2);
    tick(3);
    CHECK(created == 3 && mate(e, 0) && mate(e, 0)->pchar->attrCur.fHitPoints > 0);
    /* sent away while standing (the pet window's Dismiss): not made again on this map */
    vanish(mate(e, 2));
    tick(90);
    CHECK(created == 3 && mate(e, 2) == NULL && mate(e, 0) != NULL);
    /* the hero gains a level: the one made for 30 is replaced; the one sent away stays away */
    e->pchar->combat_level = 31;
    tick(1);
    CHECK(destroyed == 1 && mate(e, 0) == NULL);
    tick(1);
    CHECK(created == 4 && mate(e, 0) && mate(e, 0)->level_made == 31 && mate(e, 2) == NULL);
    CHECK(strcmp(mate(e, 0)->villainDef->name, "GenericHeroes_SS_Tanker_31-40") == 0);
    /* a hero who is down gets nobody new */
    e->pchar->attrCur.fHitPoints = 0;
    armportTeamSetRoster(e, 1 | 2 | 4);
    tick(5);
    CHECK(created == 4);
    e->pchar->attrCur.fHitPoints = 500;
    tick(1);
    CHECK(created == 5 && mate(e, 1) && mate(e, 2) == NULL);      /* the new recruit; the one sent away is still away */
    /* let go at the vendor: removed at the next look */
    armportTeamSetRoster(e, 1 | 4);
    tick(1);
    CHECK(mate(e, 1) == NULL && mate(e, 0) != NULL && destroyed == 2);
    /* the hero leaves the map (its pets go with it) and comes back: all of the roster is made again */
    while (e->petList_size) { pet = erGetEnt(e->petList[0]); if (pet) vanish(pet); e->petList[0] = e->petList[--e->petList_size]; }
    again = hero(7, 31, 0, 1); again->pl->token->val = e->pl->token->val; enter(again);
    created = 0;
    tick(1);
    CHECK(created == 2 && mate(again, 0) && mate(again, 2));      /* also the one that was sent away there */
    /* a definition the data do not have: nobody is made, nothing fails */
    known_only = 1; known_count = 0;
    vanish(mate(again, 0)); again->pchar->combat_level = 40;
    tick(3);
    CHECK(here(again) == 0);
    known_only = 0;
    tick(1);
    CHECK(here(again) == 2 && mate(again, 0)->level_made == 40 && mate(again, 2)->level_made == 40);
    /* a villain gets the villains' definitions; no token, no roster */
    e = hero(9, 8, 1, 1); enter(e); armportTeamSetRoster(e, 15);
    tick(1);
    CHECK(strcmp(mate(e, 0)->villainDef->name, "GenericVillains_Brute_SS_11-20") == 0 && mate(e, 0)->level_made == 8);
    CHECK(strcmp(mate(e, 1)->villainDef->name, "GenericVillains_Stalker_MA_6-10_Female") == 0);
    CHECK(strcmp(mate(e, 2)->villainDef->name, "GenericVillains_Corruptor_Fire_01-10") == 0);
    CHECK(strcmp(mate(e, 3)->villainDef->name, "GenericVillains_Corruptor_Radiation_21-30_Female") == 0);
    e = hero(10, 20, 0, 0); enter(e);
    CHECK(armportTeamSetRoster(e, 15) == 0 && armportTeamRoster(e) == 0);
    /* more heroes than slots on one map server: the last slot is used again, nothing is written outside */
    for (level = 0; level < 20; level++) { e = hero(100 + level, 25, 0, 1); enter(e); armportTeamSetRoster(e, 1); tick(1); CHECK(here(e) == 1); }
    printf(failures ? "FAILED\n" : "OK day\n");
    return failures != 0;
}
'''


# The server's own string calls (libs/UtilitiesLib/include/utilitieslib/stdtypes.h): snprintf, strcpy,
# strncpy and strcat are macros that take the size of their first argument and do not compile for
# a pointer ("divide or mod by zero": build run 51287001776 stopped at a helper that was handed
# its buffer as char *). The harness compiles the patch's code under the same rule; "== 4" is the
# server's pointer size, "sizeof(void*)" this machine's.
CHECKED_STRINGS = r'''
#include <stdarg.h>
#define ARRAY_SIZE_CHECKED(n) (sizeof(n) / ((sizeof(n)==sizeof(void*) || sizeof(n)==4 || sizeof(n)==0)?0:sizeof((n)[0])))
static int engine_snprintf(char *buffer, size_t buf_size, size_t maxlen, const char *format, ...)
{
    va_list ap; int written;
    va_start(ap, format); written = vsnprintf(buffer, buf_size < maxlen ? buf_size : maxlen, format, ap); va_end(ap);
    return written;
}
static char *engine_strncpy(char *dst, size_t size, const char *src, size_t count)
{
    size_t length = strlen(src);
    if (length > count) length = count;
    if (length > size - 1) length = size - 1;
    memcpy(dst, src, length); dst[length] = 0;
    return dst;
}
static char *engine_strcpy(char *dst, size_t size, const char *src) { return engine_strncpy(dst, size, src, size - 1); }
static char *engine_strcat(char *dst, size_t size, const char *src) { size_t used = strlen(dst); engine_strncpy(dst + used, size - used, src, size - used - 1); return dst; }
#define snprintf(buffer, maxlen, ...) engine_snprintf(buffer, ARRAY_SIZE_CHECKED(buffer), maxlen, __VA_ARGS__)
#define strncpy(dst, src, count) engine_strncpy(dst, ARRAY_SIZE_CHECKED(dst), src, count)
#define strcpy(dst, src) engine_strcpy(dst, ARRAY_SIZE_CHECKED(dst), src)
#define strcat(dst, src) engine_strcat(dst, ARRAY_SIZE_CHECKED(dst), src)
'''
COMPILER = ['cc', '-std=gnu89', '-Wall', '-Wextra', '-Werror=declaration-after-statement', '-Werror=implicit-function-declaration',
            '-Werror=div-by-zero', '-Wno-unused-parameter', '-Wno-unused-function', '-g', '-fsanitize=address,undefined',
            '-fno-sanitize-recover=undefined']


def teammate_block():
    """The functions the patch adds to pnpc.c, from their banner to the vendor's first page function."""
    part = sections(PATCH.read_text())['MapServer/src/storyarc/pnpc.c']
    lines = [line[1:] for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')]
    text = '\n'.join(lines)
    start = text.index('// ---- ArmPort 14.0.20: teammates')
    end = text.index('    if (armport_teammates())\n    {\n        snprintf(line, sizeof(line), "Teammates (%d with you)"')
    return text[start:end]


@unittest.skipUnless(shutil.which('cc'), 'no C compiler here')
class TheUpkeep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix='coh-teammates-')
        root = Path(cls.folder.name)
        for name in ('svr/svr_player.h', 'entity/character_pet.h', 'entity/character_level.h', 'gameComm/VillainDef.h'):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text('/* the stand-ins are in the harness */\n')
        block = teammate_block()
        cls.block = block
        cls.root = root
        (root / 'harness.c').write_text(HARNESS.replace('@CHECKED_STRINGS@', CHECKED_STRINGS).replace('@BLOCK@', block))
        cls.binary = root / 'harness'
        # A declaration after a statement, and a pointer handed to a checked string call, are errors here as in the server's build.
        done = subprocess.run(COMPILER + ['-I', str(root), '-o', str(cls.binary), str(root / 'harness.c')], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-4000:]
        cls.warnings = done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_harness(self, mode, **environment):
        env = {key: value for key, value in os.environ.items() if not key.startswith('ARMPORT_')}
        env.update(environment, ASAN_OPTIONS='detect_leaks=0')
        return subprocess.run([str(self.binary), mode], capture_output=True, text=True, timeout=120, env=env)

    def test_the_block_holds_every_function_the_tick_uses_and_compiles_without_a_warning(self):
        for name in ('static int armport_teammates(void)', 'static int armportTeamRoster(Entity *e)', 'static int armportTeamSetRoster(Entity *e, int roster)',
                     'static Entity *armportTeamFind(Entity *e, int role)', 'static void armportTeamUpkeep(Entity *e, U32 now)',
                     'void armportTeammatesTick(void)'):
            self.assertIn(name, self.block)
        self.assertEqual(self.warnings.strip(), '')

    def test_a_pointer_handed_to_a_checked_string_call_does_not_compile_here_either(self):
        # Build run 51287001776: "pnpc.c(645,5): error C2124: divide or mod by zero" at
        # snprintf(name, size, ...) with name a char * parameter. The stand-in for the engine's
        # snprintf was the C library's then, so this harness compiled what the server's build refused.
        sample = '''
#include <stdio.h>
#include <string.h>
%s
static void by_pointer(char *name, int size) { %s }
static void by_array(void) { char name[128]; snprintf(name, sizeof(name), "%%s", "x"); strcpy(name, "y"); strcat(name, "z"); strncpy(name, "w", sizeof(name) - 1); (void)name; }
int main(void) { char buffer[64]; by_pointer(buffer, sizeof(buffer)); by_array(); return 0; }
'''
        cases = {'snprintf(name, size, "%s", "x");': False, 'strcpy(name, "x"); (void)size;': False, 'strcat(name, "x"); (void)size;': False,
                 'strncpy(name, "x", size - 1);': False, '(void)name; (void)size;': True}
        for index, (body, compiles) in enumerate(cases.items()):
            with self.subTest(body=body):
                source = self.root / ('pointer%d.c' % index)
                source.write_text(sample % (CHECKED_STRINGS, body))
                done = subprocess.run(COMPILER + ['-o', str(self.root / ('pointer%d' % index)), str(source)], capture_output=True, text=True)
                self.assertEqual(done.returncode == 0, compiles, done.stderr[-600:])
                if not compiles:
                    self.assertIn('division by zero', done.stderr)
        # The rule is the server's own: these are its definitions.
        header = ROOT / 'upstream/ouroboros/libs/UtilitiesLib/include/utilitieslib/stdtypes.h'
        if header.is_file():
            text = header.read_text(errors='replace')
            self.assertIn('#define ARRAY_SIZE_CHECKED(n)                    (sizeof(n) / ((sizeof(n)==sizeof(void*) || sizeof(n)==0)?0:sizeof((n)[0])))', text)
            self.assertIn('#define snprintf(buffer, maxlen, ...) \\\n\tsnprintf_s(buffer, ARRAY_SIZE_CHECKED(buffer), maxlen, __VA_ARGS__)', text)
            for name in ('strcpy(dst, src) strcpy_s(dst, ARRAY_SIZE_CHECKED(dst), src)', 'strncpy(dst, src, count) strncpy_s(dst, ARRAY_SIZE_CHECKED(dst), src, count)',
                         'strcat(dst, src) strcat_s(dst, ARRAY_SIZE_CHECKED(dst), src)'):
                self.assertIn('#    define ' + name, text)

    def test_a_heros_day_with_teammates(self):
        done = self.run_harness('day', ARMPORT_TEAMMATES='1')
        self.assertEqual((done.returncode, [line for line in done.stdout.splitlines() if line.startswith('FAIL')]), (0, []), done.stdout[-3000:] + done.stderr[-3000:])
        self.assertIn('OK day', done.stdout)
        made = [line for line in done.stdout.splitlines() if line.startswith('ARMPORT_TEAMMATE_V1 made ')]
        self.assertRegex(made[0], r'^ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=30 def=GenericHeroes_SS_Tanker_21-30 made=1 removed=0$')
        self.assertTrue(all(re.fullmatch(r'ARMPORT_TEAMMATE_V1 made db_id=\d+ role=(Tank|Melee|Ranged|Support) level=\d+ def=Generic\w+?_[\d-]+(_Female)? made=\d+ removed=\d+', line)
                            for line in made), made[:3])

    def test_without_the_switch_nothing_is_made_and_any_other_value_is_off(self):
        for environment in ({}, {'ARMPORT_TEAMMATES': '0'}, {'ARMPORT_TEAMMATES': '11'}, {'ARMPORT_TEAMMATES': 'yes'}, {'ARMPORT_TEAMMATES': ''}):
            with self.subTest(environment=environment):
                done = self.run_harness('off', **environment)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr[-2000:])
                self.assertEqual(done.stdout.strip(), 'OK off')

    def test_the_self_test_recruits_all_four_for_the_first_hero_with_the_vendors_token(self):
        done = self.run_harness('selftest', ARMPORT_TEAMMATES='1', ARMPORT_TEAMMATES_SELFTEST='1')
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-2000:])
        lines = done.stdout.splitlines()
        self.assertEqual([line for line in lines if line.startswith('ARMPORT_TEAMMATE_V1 selftest')],
                         ['ARMPORT_TEAMMATE_V1 selftest db_id=7 roster=15 level=12 villain=1'])
        self.assertEqual(len([line for line in lines if line.startswith('ARMPORT_TEAMMATE_V1 made ')]), 4)
        done = self.run_harness('selftest', ARMPORT_TEAMMATES='1')          # without the variable the harness's own checks fail
        self.assertNotEqual(done.returncode, 0)

    def names(self):
        done = self.run_harness('names', ARMPORT_TEAMMATES='1')
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        rows = [line.split() for line in done.stderr.splitlines()]      # the upkeep's own lines went to /dev/null
        self.assertEqual(len(rows), 2 * 4 * 54)
        return [(int(side), role, int(level), name) for side, role, level, name in rows]

    def test_the_band_is_the_one_that_holds_the_level_or_the_nearest(self):
        rows = self.names()
        for side, role, level, name in rows:
            low, high = map(int, re.search(r'_(\d+)-(\d+)(?:_Female)?$', name).groups())
            with self.subTest(name=name, level=level):
                bands = sorted({tuple(map(int, re.search(r'_(\d+)-(\d+)(?:_Female)?$', other).groups()))
                                for s, r, _l, other in rows if (s, r) == (side, role)})
                if any(a <= level <= b for a, b in bands):
                    self.assertTrue(low <= level <= high)
                elif level < bands[0][0]:
                    self.assertEqual((low, high), bands[0])
                else:
                    self.assertEqual((low, high), bands[-1])
        by_side = {side: {name.split('_')[0] for s, _r, _l, name in rows if s == side} for side in (0, 1)}
        self.assertEqual(by_side, {0: {'GenericHeroes'}, 1: {'GenericVillains'}})

    @unittest.skipUnless((DEFS / 'genericheroes.villain').is_file(), 'the game definitions are not checked out here')
    def test_every_definition_a_teammate_can_be_is_in_the_games_data_with_its_levels(self):
        data = {}
        for name in ('genericheroes.villain', 'genericvillains.villain'):
            parts = re.split(r'(?m)^VillainDef\s+"([^"]+)"', (DEFS / name).read_text(errors='replace'))
            for index in range(1, len(parts), 2):
                body = parts[index + 1]
                data[parts[index]] = {'levels': sorted({int(level) for level in re.findall(r'(?m)^\s*Level\s+(\d+)', body)}),
                                      'class': re.search(r'Class\s+"([^"]+)"', body).group(1), 'rank': re.search(r'Rank\s+(\S+)', body).group(1)}
        used = {}
        for _side, role, level, name in self.names():
            used.setdefault(name, []).append((role, level))
        self.assertEqual(sorted(set(used) - set(data)), [])
        self.assertEqual(len(used), 4 + 8 + 4 + 3 + 4 + 8 + 6 + 3)
        for name, wanted in used.items():
            with self.subTest(name=name):
                self.assertEqual((data[name]['class'], data[name]['rank']), ('Class_Boss_Grunt', 'Boss'))
                low, high = map(int, re.search(r'_(\d+)-(\d+)(?:_Female)?$', name).groups())
                self.assertEqual((data[name]['levels'][0], data[name]['levels'][-1]), (low, high))
        # A band's first level in the patch is the first level its definition has.
        block = teammate_block()
        for low, band in re.findall(r'\{ (\d+), "([\d-]+)" \}', block):
            self.assertEqual(int(low), int(band.split('-')[0]))


if __name__ == '__main__':
    unittest.main()
