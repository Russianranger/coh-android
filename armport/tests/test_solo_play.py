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

    def test_eleven_server_files_only_the_vendors_lines_are_replaced_and_the_client_has_the_shared_lines(self):
        self.assertEqual([line[6:] for line in self.text.splitlines() if line.startswith('+++ b/')],
                         ['Common/account/AccountData.c', 'Common/auction/AuctionClient.c', 'Common/entity/character_base.c',
                          'MapServer/src/TeamReward.c', 'MapServer/src/dbcomm/dbcomm.c', 'MapServer/src/generator/encounter.c',
                          'MapServer/src/generator/encounterPrivate.h', 'MapServer/src/storyarc/contactDialog.c',
                          'MapServer/src/storyarc/pnpc.c', 'MapServer/src/taskforce.c', 'libs/UtilitiesLib/src/utils/SuperAssert.c'])
        # Nothing of the game's own is removed: with the switches unset every one of its functions runs
        # its original lines. 14.0.21 replaces lines of one file only, and all of them are the unlock
        # patch's own (the vendor's text pages, which are pictures now).
        removed = {name: [line[1:] for line in part.splitlines() if line.startswith('-') and not line.startswith('---')]
                   for name, part in self.parts.items()}
        self.assertEqual([name for name, lines in removed.items() if lines], ['MapServer/src/storyarc/pnpc.c'])
        unlock_added = set(added((ROOT / producer.UNLOCK_PATCH).read_text()).splitlines())
        self.assertEqual([line for line in removed['MapServer/src/storyarc/pnpc.c'] if line not in unlock_added], [])
        # 14.0.22: the game client has the patch's lines of the two files it shares with the server
        # (its own copy of a hero is given automatic powers by the same function), as patch 0153,
        # byte for byte. No other client patch touches the patch's files or names a switch, and the
        # client names none of the switches that only a zone server reads. (0154, the last one, is
        # the client's own stuck-frame log: test_client_stuck_log.)
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(len(series), 154)
        self.assertEqual(series[152], Path(producer.SOLO_PLAY_CLIENT_PATCH).name)
        shared = (ROOT / producer.SOLO_PLAY_CLIENT_PATCH).read_text()
        self.assertEqual(sorted(sections(shared)), sorted(producer.SOLO_PLAY_CLIENT_SOURCES))
        self.assertEqual(shared, ''.join('diff --git ' + part if index else part for index, part in enumerate(
            part if part.endswith('\n') else part + '\n' for part in self.text.split('\ndiff --git ')
            if re.search(r'^\+\+\+ b/(\S+)$', part, re.M).group(1) in producer.SOLO_PLAY_CLIENT_SOURCES)))
        self.assertEqual(contract.SOLO_PLAY_CLIENT_PATCH, producer.SOLO_PLAY_CLIENT_PATCH)
        for name in series:
            client = (ROOT / 'armport/patches' / name).read_text(errors='replace')
            self.assertNotIn('ARMPORT_SOLO_TASK_FORCES', client, name)
            self.assertNotIn('ARMPORT_TEAMMATES', client, name)
            self.assertNotIn('ARMPORT_SOFT_DEVASSERT', client, name)
            self.assertNotIn('ARMPORT_ACCOLADES_SELFTEST', client, name)
            self.assertNotIn('ARMPORT_RESPAWN', client, name)
            self.assertEqual('ARMPORT_ACCOLADE' in client, name == series[152], name)
            self.assertNotIn('+++ b/Common/auction/AuctionClient.c', client, name)
        # The unlock patch (0002, the same as the client's 0136) is as it was.
        self.assertEqual(producer.digest(producer.unlock_patch_bytes()), contract.UNLOCK_PATCH)
        self.assertEqual((ROOT / 'armport/patches/0136-armport-single-player-unlock.patch').read_text(),
                         (ROOT / producer.UNLOCK_PATCH).read_text())

    def test_nine_switches_read_once_each_and_off_when_unset(self):
        self.assertEqual(self.added.count('getenv('), 8)
        for name in ('ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',
                     'ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_RESPAWN_WAIT', 'ARMPORT_RESPAWN_SELFTEST', 'ARMPORT_UNEARNED_GIFT'):
            self.assertEqual(self.added.count('getenv("' + name + '")'), 1, name)
        self.assertEqual(self.added.count("(value && value[0] == '1' && value[1] == 0) ? 1 : 0;"), 7)
        # 14.0.22: the one switch whose value is a number: all digits, 1 to 86400 seconds, else off.
        self.assertIn("wait = (value && digits > 0 && value[digits] == 0 && seconds >= 1 && seconds <= 86400) ? seconds : 0;", self.added)
        # ... and the accolades' self-test switch has one reader, which both login passes ask.
        self.assertEqual(self.added.count('armportAccoladesSelftest()'), 2)
        self.assertIn('static int armportAccoladesSelftest(void)\n{\n    static int selftest = -1;\n    if (selftest < 0)\n    {\n'
                      '        const char *value = getenv("ARMPORT_ACCOLADES_SELFTEST");', self.added)
        # 14.0.21: the sixth is read by the unlock patch's own reader (one getenv, kept in a static).
        account = added(self.parts['Common/account/AccountData.c'])
        self.assertIn('int armport_accolade_powers(void)\n{\n    static int state = -1;\n    return armport_switch("ARMPORT_ACCOLADE_POWERS", &state);\n}', account)
        self.assertEqual(self.added.count('"ARMPORT_ACCOLADE_POWERS"'), 1)
        # Every caller asks the switch before anything else.
        tick = self.added[self.added.index('void armportTeammatesTick(void)'):]
        self.assertLess(tick.index('if (!armport_teammates())\n        return;'), tick.index('dbSecondsSince2000()'))
        self.assertIn('    if (armport_teammates())\n    {\n        int with = armportTeamCount(e);\n        snprintf(under, sizeof(under), "%d with you", with);', self.added)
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
        self.assertEqual(part.count('\n@@ '), 2)                         # VerifyAddInvItem, and (14.0.21) the end of a transaction
        self.assertIn('static bool VerifyAddInvItem(', part.split('\n@@ ')[1].splitlines()[0])
        self.assertIn('static void MapHandleXactAuctionFinalize(', part.split('\n@@ ')[2].splitlines()[0])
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

    def test_an_item_no_trader_deals_in_is_refused_with_a_word_to_the_player(self):
        # Thor, 2026-12-23 (14.0.20): a bid for base salvage was taken and held 1,000 inf for good. The
        # local market now answers such a request with an Abort that never ran; the map server tells the player.
        part = self.parts['Common/auction/AuctionClient.c']
        second = part.split('\n@@ ')[2]
        self.assertLess(second.index('                 sendDialog(e,localizedPrintf(e,"AuctionInventoryFull"));'),
                        second.index('+            else if(e && e->pchar && cmd->res == kXactCmdRes_Waiting)'))
        self.assertIn('+                sendDialog(e, "No trader here deals in that item, so nothing was listed and nothing was taken from you.");', second)
        market = (ROOT / 'database/external-maps/overlay/DBServer/src/wine_local_market.c').read_text()
        refusal = market[market.index('        if (pricesReady() && !findPrice(request->identifier)) {'):]
        refusal = refusal[:refusal.index('        if (!hero && (hero = addHero(ident)) == NULL)')]
        self.assertIn('fillCommand(command, ident, COH_MARKET_ABORT, g_next_xid++, type, COH_MARKET_WAITING, &context);', refusal)
        self.assertIn('context.delete_me = 1;', refusal)
        self.assertIn('return COH_MARKET_REQUEST_REFUSED;', refusal)
        # Full slots keep their own answer (result No), which the map server reads first.
        self.assertIn('fillCommand(command, ident, COH_MARKET_ABORT, g_next_xid++, type, COH_MARKET_NO, &context);', market)
        glue = (ROOT / 'database/external-maps/overlay/DBServer/src/wine_local_market_db.c').read_text()
        self.assertIn('kXactCmdRes_Waiting == COH_MARKET_WAITING', glue)
        self.assertIn('    cmd->res = command->res;', glue)
        stock = ROOT / 'upstream/ouroboros/Common/auction/AuctionClient.c'
        if stock.is_file():
            # The game's own code never reads the result of a command it is told to abort.
            source = stock.read_text(errors='replace')
            final = source[source.index('static void MapHandleXactAuctionFinalize('):source.index('void MapHandleXactFail(')]
            self.assertNotIn('cmd->res', final)
            # The line the patch follows is the game's answer to an aborted "put this in".
            self.assertRegex(final, r'if\(update_type == kXactUpdateType_Abort\)\s*\{\s*if\(cmd->type == XactCmdType_AddInvItem\)\s*\{[^}]*AuctionInventoryFull')

    def test_teammates_take_a_tenth_each_of_a_defeat_and_half_at_the_most(self):
        # Owner, 2026-12-24: "I think they should take 10% per teammate in the party, up to 50% max."
        part = self.parts['MapServer/src/TeamReward.c']
        body = added(part)
        self.assertEqual(body.count('extern int armportTeammateKeepPercent(Entity *e);'), 1)
        self.assertIn('        if (source == REWARDSOURCE_DROP && armportTeammateKeepPercent(e) < 100)\n        {\n'
                      '            fTempScale = fTempScale * armportTeammateKeepPercent(e) / 100.0f;', body)
        # After the game's own scale is worked out, before experience and influence are multiplied by it.
        self.assertLess(part.index('         fTempScale = fPercent * fSizeBonusPercent * fTeamPercent * fBonus * fRewardScale;'),
                        part.index('+            fTempScale = fTempScale * armportTeammateKeepPercent(e) / 100.0f;'))
        self.assertLess(part.index('+            fTempScale = fTempScale * armportTeammateKeepPercent(e) / 100.0f;'),
                        part.index('         accum.experience = ceil(accum.experience * fTempScale);'))
        self.assertIn('         accum.influence = ceil(accum.influence * fTempScale);', part)
        self.assertIn('+            if (source == REWARDSOURCE_DROP && armportTeammateKeepPercent(e) < 100)\n'
                      '+                accum.prestige = ceil(accum.prestige * armportTeammateKeepPercent(e) / 100.0f);', part)
        self.assertEqual([line for line in part.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        self.assertIn('bool rewardTeamMember(', part)
        keep = self.added[self.added.index('int armportTeammateKeepPercent(Entity *e)'):]
        keep = keep[:keep.index('static void armportTeamUpkeep(')]
        self.assertIn("if (!armport_teammates() || !e || !e->pl || !e->pchar || ENTTYPE(e) != ENTTYPE_PLAYER)\n        return 100;", keep)
        self.assertIn('return 100 - 10 * (with > 5 ? 5 : with);', keep)
        stock = ROOT / 'upstream/ouroboros/MapServer/src/TeamReward.c'
        if stock.is_file():
            # Only a defeat is a "drop": missions, badges, scripts and the rest have sources of their own.
            source = stock.read_text(errors='replace')
            self.assertEqual(source.count('REWARDSOURCE_DROP'), 1)
            self.assertIn('(flags&LOG_GROUP_DEBUG_INFO)?REWARDSOURCE_DEBUG:REWARDSOURCE_DROP,', source)

    def test_the_store_accolades_follow_their_own_switch_and_are_taken_from_heroes_without_it(self):
        # Owner, 2026-12-23: "I still have all accolade powers ... characters don't start out earning all these
        # powers just by existing, but instead have to earn them."
        account = self.parts['Common/account/AccountData.c']
        self.assertIn('+    if (armport_accolade_sku(sku_id.c) && (armport_accolade_powers() || armport_unlock_all()))\n'
                      '+        return armport_accolade_powers() != 0;\n     if (armport_unlock_all())', account)
        self.assertEqual([line for line in account.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        login = self.added[self.added.index('static void armportAccoladeLogin(Entity *e)'):]
        login = login[:login.index('    armportAccoladeLogin(e);')]
        self.assertIn('        if (!badge_OwnsBadge(e, row->bought))\n            continue;\n        badge_Revoke(e, row->bought);', login)
        self.assertLess(login.index('if (badge_OwnsBadge(e, row->earned))'), login.index('character_RemoveBasePower(e->pchar, base);'))
        self.assertIn("armport_vendor_powers[i].list == 3 && armportVendorBase(i) && !armportVendorHas(e, i) && armportVendorTake(e, i)", login)
        # At every login where the vendor is on: the first one (after the catalogue's removal), the
        # one with the second removal (14.0.22) and each later one; each after the pass that takes the
        # powers that came with the account.
        self.assertEqual(self.added.count('armportAccoladeLogin(e);'), 3)
        self.assertEqual(len(re.findall(r'armportUnearnedLogin\(e\);[^\n]*\n\s+armportAccoladeLogin\(e\);', self.added)), 3)
        pnpc = self.parts[producer.PNPC]
        self.assertIn('+    token = getRewardToken(e, ARMPORT_VENDOR_TOKEN);\n+    if (token && (token->val & ARMPORT_VENDOR_SWEPT))\n+    {\n'
                      '+        armportUnearnedLogin(e);            // 14.0.22: at every login\n'
                      '+        armportAccoladeLogin(e);            // 14.0.21: at every login\n', pnpc)
        rows = re.findall(r'\{ "(StoreBought\w+)", "(\w+)", "(Temporary_Powers\.Accolades\.[\w-]+)" \},', self.added)
        self.assertEqual(len(rows), contract.STORE_ACCOLADES)
        self.assertTrue(all(bought == 'StoreBought' + earned for bought, earned, _ in rows))
        self.assertIn('printf("ARMPORT_VIP_VENDOR_V1 pages built=%d longest=%d room=%d powers=%d without_icon=%d responses_most=%d\\n"', self.added)
        for prefix in ('ARMPORT_ACCOLADES_V1 selftest db_id=%d badge=%s known=%d badge_owned=%d power_owned=%d earned_owned=%d',
                       'ARMPORT_ACCOLADES_V1 removed db_id=%d badges=%d powers=%d earned_kept=%d',
                       'ARMPORT_ACCOLADES_V1 after db_id=%d badge_owned=%d power_owned=%d',
                       'ARMPORT_ACCOLADES_V1 given db_id=%d veteran=%d'):
            self.assertIn('printf("' + prefix + '\\n"', self.added)
        badges = ROOT / 'upstream/i24/data/defs/badges'
        if (badges / 'badges_update2500.def').is_file():
            # The table against the game's definitions: the badge the store gave, the one a hero earns
            # with the same reward, and the power that reward gives.
            defs = {}
            for path in sorted(badges.glob('*.def')):
                for body in re.findall(r'(?ms)^Badge\s*\{(.*?)^\}', path.read_text(errors='replace')):
                    name = re.search(r'(?m)^\s*Name\s+(\S+)', body)
                    if name:
                        defs[name.group(1)] = (re.findall(r'(?m)^\s*Reward\s+(\S+)', body), (re.search(r'(?m)^\s*Requires\s+(.*)$', body) or [None, ''])[1])
            sets = dict(re.findall(r'(?ms)^ItemSetDef\s+(\S+)\s*\{\s*Power\s+(\S+\s+\S+\s+\S+)', (ROOT / 'upstream/i24/data/defs/reward/tables.itemset').read_text(errors='replace')))
            store = sorted(name for name in defs if name.startswith('StoreBought'))
            self.assertEqual(sorted(bought for bought, _, _ in rows), store)
            for bought, earned, power in rows:
                with self.subTest(badge=bought):
                    reward, requires = defs[bought]
                    self.assertRegex(requires, r'^ctpsac\w\w Productowned\? ')
                    self.assertEqual(defs[earned][0], reward)
                    self.assertEqual(len(reward), 1)
                    table = (ROOT / 'upstream/i24/data/defs/reward' / (reward[0].lower() + '.reward')).read_text(errors='replace')
                    names = set(re.findall(r'ItemSetName\s+PL\.(\S+)', table))
                    self.assertEqual(len(names), 1)
                    self.assertEqual('.'.join(sets[names.pop()].split()), power)

    def test_the_vendors_pages_are_tables_of_pictures_that_are_links(self):
        # Owner, 2026-12-23: "more GUI based rather than text based, where there are icons for the powers to buy".
        self.assertIn('#define ARMPORT_VENDOR_COLUMNS 4\n#define ARMPORT_VENDOR_GRID 12', self.added)
        tile = self.added[self.added.index('static void armportPageTile('):self.added.index('static void armportPageEnd(')]
        self.assertIn('<a href=%d><img src=%.80s width=40 height=40 border=2 highlight=2></a><BR>', tile)
        self.assertIn('<link %s><a href=%d>%.60s</a></link>', tile)
        self.assertIn('return base && base->pchIconName && base->pchIconName[0] ? base->pchIconName : "white.tga";', self.added)
        # Nothing is written past the dialog's text: every piece goes through one bounded append.
        self.assertIn('    if (used + more + 1 <= sizeof(response->dialog))\n        memcpy(response->dialog + used, piece, more + 1);', self.added)
        pages = self.added[self.added.index('static void armportPageBegin('):self.added.index('// ---- ArmPort 14.0.21: the store')]
        self.assertNotRegex(pages, r'str(cat|cpy)\(response')
        # The old text pages are gone, with the page that only offered "all".
        self.assertNotIn('armportVendorAllPage', self.added)
        removed = [line[1:] for line in self.parts[producer.PNPC].splitlines() if line.startswith('-') and not line.startswith('---')]
        self.assertIn('static void armportVendorAllPage(Entity *e, int list)', removed)
        for icon in ('archetypeicon_Tanker.tga', 'archetypeicon_brute.tga', 'archetypeicon_Scrapper.tga', 'archetypeicon_stalker.tga',
                     'archetypeicon_Blaster.tga', 'archetypeicon_corruptor.tga', 'archetypeicon_Defender.tga'):
            self.assertIn('"' + icon + '"', self.added)
        client = ROOT / 'upstream/ouroboros/Game/src'
        if (client / 'UI/uiContactDialog.c').is_file():
            # The client's side of it: a link in the dialog's text is answered with its number, an
            # image is drawn from a texture's name, and a table's cells take their widths as shares.
            dialog = (client / 'UI/uiContactDialog.c').read_text(errors='replace')
            self.assertIn('        int value = StaticDefineIntGetInt(ParseContactLink, pch);\n        if (value < 0) \n            value = atoi(pch);\n\n'
                          '        cdMaster->responseCode(value, cdMaster->data);', dialog.replace('\r', ''))
            render = (client / 'formatter/smf_render.c').read_text(errors='replace')
            self.assertIn('        ptex = atlasLoadTexture(pchTexName);', render)
            parse = (client / 'formatter/smf_parse.c').read_text(errors='replace')
            for tag in ('"table"', '"tr"', '"td"', '"img"', '"a"', '"link"', '"/link"', '"linkhover"', '"linkhoverbg"', '"color"'):
                self.assertIn('{ ' + tag + ',', parse)
            self.assertIn('{ "highlight", "0" }, { "color", "white" }}', parse)
        definitions = sorted((ROOT / 'upstream/i24/data/defs/classes').glob('*.def'))
        if definitions:
            # The archetype pictures are the ones the game's own class definitions name.
            classes = '\n'.join(path.read_text(errors='replace') for path in definitions)
            for icon in ('archetypeicon_Tanker.tga', 'archetypeicon_brute.tga', 'archetypeicon_Scrapper.tga', 'archetypeicon_stalker.tga',
                         'archetypeicon_Blaster.tga', 'archetypeicon_corruptor.tga', 'archetypeicon_Defender.tga'):
                self.assertIn(icon.lower(), classes.lower())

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
        # 14.0.22: bit 12 of the same value marks the second removal, and the roster's writer keeps it.
        self.assertIn('setRewardToken(e, ARMPORT_VENDOR_TOKEN, (token->val & (255 | ARMPORT_VENDOR_SWEPT)) | ((roster & ((1 << ARMPORT_TEAM_ROLES) - 1)) << 8));', self.added)
        self.assertIn('#define ARMPORT_VENDOR_SWEPT 0x1000', self.added)
        self.assertEqual(self.added.count('setRewardToken(e, ARMPORT_VENDOR_TOKEN, token->val | ARMPORT_VENDOR_SWEPT);'), 2)
        unlock = (ROOT / producer.UNLOCK_PATCH).read_text()
        self.assertIn('#define ARMPORT_VENDOR_TOKEN "TestToken"', unlock)
        self.assertIn('if (getRewardToken(e, ARMPORT_VENDOR_TOKEN))\n+        return;', unlock)       # presence only: the value is free
        # A value is stored with its token (the game's own table of a hero's tokens).
        container = ROOT / 'upstream/ouroboros/MapServer/src/container/containerloadsave.c'
        if container.is_file():
            self.assertIn('"RewardValue", OFFSET(RewardToken, val)', container.read_text(errors='replace'))
        # Never the C runtime's stdout in a map server file that includes the game's file.h.
        self.assertEqual(self.added.count('fflush(fileGetStdout());'), 5)
        self.assertNotIn('fflush(stdout)', self.added)
        self.assertEqual(self.added.count('printf("ARMPORT_TEAMMATE_V1 '), 2)
        # The auction file does not include file.h (there fflush and FILE are the C runtime's): its
        # line is flushed by a function of the vendor's file, which does. Without a flush the line
        # would wait in the stream's buffer for another one, and be lost with a server that is ended.
        self.assertIn('void armportConsoleFlush(void)\n{\n    fflush(fileGetStdout());\n}', self.added)
        self.assertEqual(self.added.count('extern void armportConsoleFlush(void);'), 2)
        self.assertEqual(self.added.count('armportConsoleFlush();'), 4)
        self.assertIn('void armportConsoleFlush(void)', self.parts[producer.PNPC])
        self.assertIn('armportConsoleFlush();', self.parts[producer.AUCTIONCLIENT])
        # 14.0.22: the encounter file's three lines go out the same way (it prints as the game's own lines there do).
        self.assertEqual(self.parts[producer.ENCOUNTER].count('+    armportConsoleFlush();') + self.parts[producer.ENCOUNTER].count('+        armportConsoleFlush();'), 3)
        self.assertNotIn('fflush(', self.parts[producer.ENCOUNTER])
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
        arrays = {'line': r'char line\[LEN_CONTACT_RESPONSE\]', 'note': r'char note\[256\];', 'name': r'char name\[128\];',
                  'piece': r'char piece\[(700|80)\];', 'under': r'char under\[80\];', 'title': r'char line\[LEN_CONTACT_RESPONSE\], title\[160\];',
                  'pet->name': None}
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
                           r'ArmportTeamBand|ArmportTeamRole|size_t|float|BasePower|BadgeDef|ArmportStoreAccolade|'
                           r'PowerSet|Power|AccessLevel|EncounterGroup\*?) [*\w]')      # 14.0.22: the last four
        # 14.0.21 rewrites functions of the unlock patch, so pnpc.c is read whole (the vendor's and the
        # teammates' part of the patched file) and the other files by their added lines.
        texts = [added(part) for name, part in self.parts.items() if name != producer.PNPC]
        whole = patched_pnpc()
        if whole is None:
            self.skipTest('the server source is not here')
        texts.append(whole[whole.index('// ArmPort 14.0.7: the VIP Vendor (owner, 2026-12-12'):whole.index('void PNPCTouched(ClientLink* client, Entity* npc)')])
        lines, inside_type = '\n'.join(texts).splitlines(), False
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
        self.assertGreater(sum(1 for line in lines if typed.match(line)), 60)
        for line in ('    const BasePower *found[ARMPORT_UNEARNED_MOST];', '                AccessLevel kept = e->access_level;',
                     '        EncounterGroup* candidate = g_encountergroups.storage[i];', '        PowerSet *pset = e->pchar->ppPowerSets[i];'):
            self.assertTrue(typed.match(line) and line in lines, line)


class TheClaim(unittest.TestCase):
    def test_the_producer_and_the_guest_name_the_same_patch_files_and_switches(self):
        self.assertEqual(producer.digest(producer.solo_play_patch_bytes()), contract.SOLO_PLAY_PATCH)
        self.assertEqual(tuple(producer.SOLO_PLAY_SOURCES), contract.SOLO_PLAY_SOURCES)
        entry = producer.CONTRACT['solo_play']
        self.assertEqual(entry['environment_variables'], [contract.SOLO_TASK_FORCES_ENV, contract.TEAMMATES_ENV, contract.SOFT_DEVASSERT_ENV,
                                                          contract.ACCOLADE_POWERS_ENV, contract.RESPAWN_WAIT_ENV])
        # 14.0.22: the respawn wait, the powers that came with the account, the vendor's second removal, the client's patch.
        self.assertEqual((entry['respawn_wait']['variable'], entry['respawn_wait']['record_prefix'], entry['respawn_wait']['selftest_variable']),
                         (contract.RESPAWN_WAIT_ENV, contract.RESPAWN_PREFIX, contract.RESPAWN_SELFTEST_ENV))
        self.assertEqual((entry['unearned_powers']['operands'], entry['unearned_powers']['record_prefix'], entry['unearned_powers']['lifted_by']),
                         (list(contract.ACCOUNT_OPERANDS), contract.UNEARNED_PREFIX, contract.ACCOLADE_POWERS_ENV))
        self.assertEqual(entry['vendor_second_removal']['catalogue_powers'], contract.VENDOR_POWERS)
        self.assertEqual((entry['client_changed'], entry['client_patch']), (True, {'path': contract.SOLO_PLAY_CLIENT_PATCH,
                                                                                 'same_lines_of': list(producer.SOLO_PLAY_CLIENT_SOURCES)}))
        self.assertEqual(len(producer.SOLO_PLAY_SOURCES), 7)
        self.assertEqual((entry['store_accolades']['badges'], entry['store_accolades']['record_prefix'], entry['store_accolades']['selftest_variable']),
                         (contract.STORE_ACCOLADES, contract.ACCOLADES_PREFIX, contract.ACCOLADES_SELFTEST_ENV))
        self.assertEqual(entry['auction_request']['record_prefix'], contract.AUCTION_REQUEST_PREFIX)
        self.assertEqual(entry['teammates']['roles'], list(contract.TEAMMATE_ROLES))
        source = (ROOT / 'armport/scripts/prepare_server_metrics_source.py').read_text()
        # Applied last, after the unlock patch whose pnpc.c and dbcomm.c it changes again.
        self.assertLess(source.index('apply_patch(stage, unlock_patch_bytes())'), source.index('apply_patch(stage, solo_play_patch_bytes())'))
        self.assertLess(source.index('apply_patch(stage, waypoint_patch_bytes())'), source.index('apply_patch(stage, solo_play_patch_bytes())'))
        for name in producer.SOLO_PLAY_SOURCES:
            self.assertIn(name, producer.FILES)
        self.assertEqual(re.findall(r'\{ "(\w+)", \{ "archetypeicon_\w+\.tga", "archetypeicon_\w+\.tga" \}, \{ "Generic', added(PATCH.read_text())),
                         list(contract.TEAMMATE_ROLES))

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
                       lambda b: solo(b).update(client_changed=False),
                       lambda b: solo(b).pop('client_patch'),
                       lambda b: solo(b)['client_patch'].update(path='armport/patches/0152-armport-merit-vendor-click-box.patch'),
                       lambda b: solo(b)['respawn_wait'].update(value='1'),
                       lambda b: solo(b)['respawn_wait'].update(counted_from='EncounterClose'),
                       lambda b: solo(b)['respawn_wait']['not_touched'].remove('mission_maps'),
                       lambda b: solo(b).pop('respawn_wait'),
                       lambda b: solo(b)['unearned_powers']['operands'].remove('isVIP?'),
                       lambda b: solo(b)['unearned_powers'].update(lifted_by='ARMPORT_UNLOCK_ALL'),
                       lambda b: solo(b)['unearned_powers'].update(taken='once'),
                       lambda b: solo(b)['unearned_powers'].update(selftest_gives_one='at_every_login'),
                       lambda b: solo(b)['respawn_wait'].update(counted_from='EncounterComplete_with_success'),
                       lambda b: solo(b)['respawn_wait']['not_touched'].remove('groups_of_bystanders'),
                       lambda b: solo(b).pop('unearned_powers'),
                       lambda b: solo(b)['vendor_second_removal'].update(catalogue_powers=109),
                       lambda b: solo(b).pop('vendor_second_removal'),
                       lambda b: solo(b).update(environment_variables=['ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_SOFT_DEVASSERT',
                                                                      'ARMPORT_ACCOLADE_POWERS']),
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
                       lambda b: solo(b)['teammates']['share_of_a_defeat'].update(percent_each=25),
                       lambda b: solo(b)['teammates']['share_of_a_defeat'].update(most_percent=100),
                       lambda b: solo(b)['teammates'].pop('share_of_a_defeat'),
                       lambda b: solo(b)['store_accolades'].update(badges=17),
                       lambda b: solo(b)['store_accolades'].update(earned_accolades_kept=False),
                       lambda b: solo(b)['store_accolades'].update(without_the_switch='kept'),
                       lambda b: solo(b).pop('store_accolades'),
                       lambda b: solo(b).update(vendor_pages={'form': 'text'}),
                       lambda b: solo(b)['auction_request']['untraded_abort'].update(result='kXactCmdRes_No'),
                       lambda b: solo(b)['auction_request'].pop('untraded_abort'),
                       lambda b: solo(b).update(environment_variables=['ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_SOFT_DEVASSERT']),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[0]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[1]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[2]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[3]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[4]),
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[5]),     # 14.0.22: encounter.c
                       lambda b: b['patched_sha256'].pop(contract.SOLO_PLAY_SOURCES[6]),     # ... and its header
                       lambda b: b.pop('account_unlock_patch')):               # pnpc.c carries both patches
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
                contract.solo_play_changed(changed)
        # Any one of the seven files changed without the claim: refused.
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
        names = ('COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_TEAMMATES_SELFTEST', 'COH_SOFT_SERVER_CHECKS', 'COH_ACCOLADE_POWERS',
                 'COH_ACCOLADES_SELFTEST', 'COH_RESPAWN_WAIT', 'COH_RESPAWN_SELFTEST', 'COH_UNEARNED_GIFT')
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
        # 14.0.21: the experimental option, and CI's self-test of the removal a server makes without it.
        environment, record = self.environment({'COH_ACCOLADE_POWERS': '1'})
        self.assertEqual((environment, record['applied']), ({'ARMPORT_ACCOLADE_POWERS': '1'}, ['ARMPORT_ACCOLADE_POWERS']))
        environment, record = self.environment({'COH_ACCOLADES_SELFTEST': '1'})
        self.assertEqual((environment, record['applied']), ({'ARMPORT_ACCOLADES_SELFTEST': '1'}, ['ARMPORT_ACCOLADES_SELFTEST']))
        environment, record = self.environment({'COH_ACCOLADE_POWERS': '1', 'COH_ACCOLADES_SELFTEST': '1'})    # nothing to remove with the option on
        self.assertEqual(environment, {'ARMPORT_ACCOLADE_POWERS': '1'})
        for options in ({'COH_ACCOLADE_POWERS': '1'}, {'COH_ACCOLADES_SELFTEST': '1'}):
            environment, record = self.environment(options, vendor=False)                # both live in the vendor's login pass
            self.assertEqual(environment, {})
        self.assertEqual(self.environment({'COH_ACCOLADE_POWERS': '1'}, vendor=False)[1]['accolade_powers_reason'], 'the_vip_vendor_is_not_on')
        for value in ('0', 'yes', '11', ''):
            self.assertEqual(self.environment({'COH_ACCOLADE_POWERS': value, 'COH_ACCOLADES_SELFTEST': value})[0], {}, value)
        # 14.0.22: CI's gift goes with the self-test only (the session that makes the hero), never alone,
        # never with the experimental option and never without the vendor.
        environment, record = self.environment({'COH_ACCOLADES_SELFTEST': '1', 'COH_UNEARNED_GIFT': '1'})
        self.assertEqual((environment, record['applied'], record['unearned_gift_requested']),
                         ({'ARMPORT_ACCOLADES_SELFTEST': '1', 'ARMPORT_UNEARNED_GIFT': '1'}, ['ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_UNEARNED_GIFT'], True))
        self.assertEqual(self.environment({'COH_UNEARNED_GIFT': '1'})[0], {})
        self.assertEqual(self.environment({'COH_ACCOLADE_POWERS': '1', 'COH_ACCOLADES_SELFTEST': '1', 'COH_UNEARNED_GIFT': '1'})[0], {'ARMPORT_ACCOLADE_POWERS': '1'})
        self.assertEqual(self.environment({'COH_ACCOLADES_SELFTEST': '1', 'COH_UNEARNED_GIFT': '1'}, vendor=False)[0], {})
        for value in ('0', 'yes', '11', ''):
            environment, record = self.environment({'COH_ACCOLADES_SELFTEST': '1', 'COH_UNEARNED_GIFT': value})
            self.assertEqual((environment, record['unearned_gift_requested']), ({'ARMPORT_ACCOLADES_SELFTEST': '1'}, False), value)
        self.assertEqual(contract.UNEARNED_GIFT_ENV, 'ARMPORT_UNEARNED_GIFT')
        # 14.0.22: the respawn wait is a number of seconds (the app gives 600 or 0); CI's self-test goes with it only.
        environment, record = self.environment({'COH_RESPAWN_WAIT': '600'})
        self.assertEqual((environment, record['applied'], record['respawn_wait_seconds_requested']),
                         ({'ARMPORT_RESPAWN_WAIT': '600'}, ['ARMPORT_RESPAWN_WAIT'], 600))
        environment, record = self.environment({'COH_RESPAWN_WAIT': '600', 'COH_RESPAWN_SELFTEST': '1'}, vendor=False)   # no need of the vendor
        self.assertEqual(environment, {'ARMPORT_RESPAWN_WAIT': '600', 'ARMPORT_RESPAWN_SELFTEST': '1'})
        self.assertEqual(self.environment({'COH_RESPAWN_WAIT': '86400'})[0], {'ARMPORT_RESPAWN_WAIT': '86400'})
        for value in ('0', '', '86401', '0600', '600s', '-600', '6e2', ' 600', '1234567', 'yes'):
            environment, record = self.environment({'COH_RESPAWN_WAIT': value, 'COH_RESPAWN_SELFTEST': '1'})
            self.assertEqual((environment, record['respawn_wait_seconds_requested'], record['reason']), ({}, 0, 'not_requested'), value)
        self.assertEqual(self.environment({'COH_RESPAWN_WAIT': '600'}, available=False)[0], {})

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
        # An inherited switch never reaches a zone server: all nine are dropped before anything is decided.
        self.assertIn("'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',\n"
                      "                     'ARMPORT_ACCOLADE_POWERS', 'ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_RESPAWN_WAIT', 'ARMPORT_RESPAWN_SELFTEST',\n"
                      "                     'ARMPORT_UNEARNED_GIFT'):\n"
                      "            environment.pop(name, None)", metrics)
        inherited = {'ARMPORT_RESPAWN_WAIT': '5', 'ARMPORT_RESPAWN_SELFTEST': '1', 'ARMPORT_UNEARNED_GIFT': '1', 'KEEP': '1'}
        with patch.dict(os.environ, {'COH_RESPAWN_WAIT': '600'}), patch.object(contract, 'solo_play_available', side_effect=ValueError('claim differs')):
            server.solo_play_environment(inherited, self.PACKAGE, vendor=True)
        self.assertEqual(inherited, {'KEEP': '1'})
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
            b'ARMPORT_ACCOLADES_V1 selftest db_id=7 badge=StoreBoughtMarshal known=1 badge_owned=1 power_owned=1 earned_owned=0\r\n'
            b'ARMPORT_ACCOLADES_V1 removed db_id=7 badges=1 powers=1 earned_kept=0\r\n'
            b'ARMPORT_ACCOLADES_V1 after db_id=7 badge_owned=0 power_owned=0\n'
            b'ARMPORT_ACCOLADES_V1 removed db_id=9 badges=10 powers=9 earned_kept=1\n'
            b'ARMPORT_ACCOLADES_V1 given db_id=8 veteran=31\n'
            b'ARMPORT_VIP_VENDOR_V1 pages built=14 longest=4321 room=20000 powers=131 without_icon=2 responses_most=5\r\n'
            b'ARMPORT_ACCOLADES_V1 removed db_id=9 badges=100 powers=9 earned_kept=1\n'                       # more badges than the store sold
            b' ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=GenericHeroes_x made=9 removed=9\n'      # not at a line start
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Healer level=12 def=GenericHeroes_x made=9 removed=9\n'      # no such role
            b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=Other_x made=9 removed=9\n')               # not a generic critter
        lines = zoning.solo_play_lines(console)
        self.assertEqual((lines['teammates_made'], lines['teammates_made_by_role'], lines['teammates_removed']), (3, {'Tank': 2, 'Melee': 1}, 1))
        self.assertEqual(lines['teammate_selftests'], [{'db_id': 7, 'roster': 15, 'level': 12, 'villain': True}])
        self.assertEqual((lines['auction_requests_refused'], lines['auction_requests_refused_last']),
                         (1, [{'inf': 0, 'items': 0, 'price': 0, 'other': 1, 'from_server': False}]))
        self.assertFalse(lines['is_success_proof'])
        self.assertEqual((lines['accolade_removals'], lines['accolade_removals_last']),
                         (2, [{'db_id': 7, 'badges': 1, 'powers': 1, 'earned_kept': 0}, {'db_id': 9, 'badges': 10, 'powers': 9, 'earned_kept': 1}]))
        self.assertEqual(lines['accolade_selftests'], [{'db_id': 7, 'badge': 'StoreBoughtMarshal', 'known': True, 'badge_owned': True,
                                                        'power_owned': True, 'earned_owned': False}])
        self.assertEqual((lines['accolade_selftests_after'], lines['veteran_powers_given']), ([{'db_id': 7, 'badge_owned': False, 'power_owned': False}], 31))
        self.assertEqual(zoning.solo_play_lines(bytearray(b'nothing\n'))['teammates_made'], 0)
        self.assertEqual(zoning.solo_play_lines(bytearray(b'nothing\n'))['accolade_removals'], 0)
        self.assertEqual(lines['vendor_pages'], [{'built': 14, 'longest': 4321, 'room': 20000, 'powers': 131, 'without_icon': 2, 'responses_most': 5}])
        self.assertEqual(zoning.solo_play_lines(bytearray(b'nothing\n'))['vendor_pages'], [])
        many = bytearray(b'ARMPORT_TEAMMATE_V1 made db_id=7 role=Tank level=12 def=GenericHeroes_SS_Tanker_11-20 made=1 removed=0\n' * 40)
        self.assertEqual((zoning.solo_play_lines(many)['teammates_made'], len(zoning.solo_play_lines(many)['teammates_last'])), (40, zoning.SOLO_PLAY_ROWS))
        # Every line the patch prints is one this reads: the two prefixes and their fields.
        text = added(PATCH.read_text())
        for prefix in ('ARMPORT_TEAMMATE_V1 made db_id=%d role=%s level=%d def=%s made=%d removed=%d',
                       'ARMPORT_TEAMMATE_V1 selftest db_id=%d roster=%d level=%d villain=%d',
                       'ARMPORT_AUCTION_REQUEST_V1 refused inf=%d items=%d price=%d other=%d from_server=%d',
                       # 14.0.22
                       'ARMPORT_UNEARNED_V1 selftest db_id=%d power=%s known=%d owned=%d unearned=%d',
                       'ARMPORT_UNEARNED_V1 removed db_id=%d powers=%d first=%s', 'ARMPORT_UNEARNED_V1 after db_id=%d owned=%d',
                       'ARMPORT_UNEARNED_V1 gift db_id=%d power=%s owned=%d given=%d',
                       'ARMPORT_VIP_VENDOR_V1 swept db_id=%d removed=%d', 'ARMPORT_RESPAWN_V1 wait=%d groups=%d city=%d',
                       'ARMPORT_RESPAWN_V1 held=%d wait=%d', 'ARMPORT_RESPAWN_V1 selftest wait=%d group=%d held=%d released=%d'):
            self.assertIn('printf("' + prefix + '\\n"', text)
        self.assertEqual(len(re.findall(r'printf\("ARMPORT_(?:UNEARNED|RESPAWN)_V1 ', text)), 7)
        # CI's gift: every line counted, the ones that gave, and the last rows as they were said.
        gifts = zoning.solo_play_lines(bytearray(
            b'ARMPORT_UNEARNED_V1 gift db_id=4 power=Inherent.Inherent.Event_Ghoul owned=1 given=1\r\n'
            b'ARMPORT_UNEARNED_V1 gift db_id=4 power=Inherent.Inherent.Event_Ghoul owned=1 given=0\n'
            b'ARMPORT_UNEARNED_V1 gift db_id=4 power=Inherent.Inherent.Event_Ghoul owned=1\n'                # the form without "given": not counted
            b'ARMPORT_UNEARNED_V1 gift db_id=0 power=Inherent.Inherent.Event_Ghoul owned=1 given=1\n'        # no hero
            b' ARMPORT_UNEARNED_V1 gift db_id=4 power=Inherent.Inherent.Event_Ghoul owned=1 given=1\n'))     # not at a line start
        self.assertEqual((gifts['unearned_gifts'], gifts['unearned_gifts_given'], gifts['unearned_gifts_last']),
                         (2, 1, [{'db_id': 4, 'power': 'Inherent.Inherent.Event_Ghoul', 'owned': True, 'given': True},
                                 {'db_id': 4, 'power': 'Inherent.Inherent.Event_Ghoul', 'owned': True, 'given': False}]))
        self.assertEqual((lines['unearned_gifts'], lines['unearned_gifts_given'], lines['unearned_gifts_last']), (0, 0, []))
        # 14.0.22: the vendor's second removal, and a server that said nothing of the new lines.
        swept = zoning.solo_play_lines(bytearray(b'ARMPORT_VIP_VENDOR_V1 swept db_id=2 removed=12\r\nARMPORT_VIP_VENDOR_V1 swept db_id=5 removed=0\n'
                                                 b'ARMPORT_VIP_VENDOR_V1 swept db_id=0 removed=1\nARMPORT_VIP_VENDOR_V1 swept db_id=6 removed=1234\n'))
        self.assertEqual((swept['vendor_sweeps'], swept['vendor_powers_swept'], swept['vendor_sweeps_last']),
                         (2, 12, [{'db_id': 2, 'removed': 12}, {'db_id': 5, 'removed': 0}]))
        for key, value in (('unearned_removals', 0), ('unearned_selftests', []), ('vendor_sweeps', 0), ('respawn_wait_seconds', None),
                           ('respawn_held_most', None), ('respawn_selftests', [])):
            self.assertEqual(lines[key], value, key)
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
        self.assertEqual(host.SOLO_PLAY_OPTIONS, ('COH_SOLO_TASK_FORCES=1', 'COH_TEAMMATES=1', 'COH_TEAMMATES_SELFTEST=1', 'COH_ACCOLADES_SELFTEST=1',
                                                  'COH_RESPAWN_WAIT=600'))
        # 14.0.22: only the session that makes the hero tries the wait on a group and gives CI's power.
        self.assertEqual((host.FIRST_SESSION_OPTIONS, host.FIRST_SESSION_SWITCHES),
                         (('COH_RESPAWN_SELFTEST=1', 'COH_UNEARNED_GIFT=1'), ('ARMPORT_RESPAWN_SELFTEST', 'ARMPORT_UNEARNED_GIFT')))
        self.assertEqual(len(host.SOLO_PLAY_OPTIONS), len(host.SOLO_PLAY_SWITCHES))
        self.assertEqual((host.RESPAWN_WAIT_OPTION, host.RESPAWN_WAIT_SECONDS, host.VENDOR_POWERS), ('COH_RESPAWN_WAIT=600', 600, contract.VENDOR_POWERS))
        # The app gives the same number of seconds.
        runtime = (ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive/ClientRuntime.java').read_text()
        self.assertIn('public static final int RESPAWN_WAIT_SECONDS=600;', runtime)
        self.assertIn('"COH_RESPAWN_WAIT="+(respawnWaitRequested?RESPAWN_WAIT_SECONDS:0),', runtime)
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        if solo_play_requested():\n            # 14.0.20: as the app's three test options, and the zone servers' teammate self-test.\n"
                      "            for option in SOLO_PLAY_OPTIONS:\n                command.insert(command.index('/usr/bin/python3'), option)\n", source)
        # Every session of the zoning flow asks for the zone servers to survive their checks, as the app does by default.
        travel = source[source.index("        if stock_travel_requested():\n            require(args.external_maps_dbserver is not None, 'Stock travel needs"):]
        self.assertIn("command.insert(command.index('/usr/bin/python3'), SOFT_CHECKS_OPTION)", travel[:travel.index('        if early_zone_requested():')])
        # 14.0.22: ... and for the respawn wait (the probe brings it itself, with its self-test).
        self.assertIn("            if not solo_play_requested():\n                command.insert(command.index('/usr/bin/python3'), RESPAWN_WAIT_OPTION)\n",
                      travel[:travel.index('        if early_zone_requested():')])
        self.assertIn("        first_command = list(command)\n        left_out = probe_omissions()\n        if solo_play_requested():\n", source)
        self.assertIn("            for option in FIRST_SESSION_OPTIONS:\n                first_command.insert(first_command.index('/usr/bin/python3'), option)\n"
                      "            first_command = without_options(first_command, left_out['creation'])\n", source)
        self.assertIn("        require_solo_play(created, solo_play_requested(), first_login=True, left_out=left_out['creation'])", source)
        self.assertIn("        next_command = reopen.reopen_command(command, first, second)\n        if solo_play_requested():\n"
                      "            next_command = without_options(next_command, left_out['reopen'])\n", source)
        self.assertIn("        saved_with_gift = solo_play_requested() and not ({'COH_UNEARNED_GIFT', 'COH_ACCOLADES_SELFTEST'} & left_out['creation'])\n"
                      "        reopened = run_session(next_command, args.work, args.evidence / 'reopen', args.proot,\n"
                      "                               second, runtime_manifest, client_manifest, deadline, reopening=True,\n"
                      "                               powers_taken=(UNEARNED_GIFT_POWER,) if saved_with_gift else ())\n", source)
        self.assertIn("        require_solo_play(reopened, solo_play_requested(), lines_required=stock_travel_requested(), left_out=left_out['reopen'],\n"
                      "                          saved_with_gift=saved_with_gift)", source)
        # The reopen's saved powers are judged with what that session was to take (and no other session's are).
        self.assertIn("                reopen.validate_report(projected, session, checked_manifest, finish_request=finish_request,\n"
                      "                                       heroes=heroes, powers_taken=powers_taken)\n", source)
        self.assertEqual(source.count('powers_taken='), 3)
        # The power is the one the server gives and tries (server patch 0005).
        self.assertEqual(host.UNEARNED_GIFT_POWER, 'Inherent.Inherent.Event_Ghoul')
        self.assertIn('+#define ARMPORT_UNEARNED_SELFTEST_POWER "%s"\n' % host.UNEARNED_GIFT_POWER,
                      (ROOT / 'patches/mapserver-single-player/0005-solo-play-and-auction-request.patch').read_text())
        self.assertIn(".replace('interactive result', 'solo play ' + name, 1))", source)
        import copy
        roles = {role: 1 for role in host.TEAMMATE_ROLES}
        ghoul = 'Inherent.Inherent.Event_Ghoul'
        # made: the session in which the hero is made. CI's power is given once and held; nothing is taken.
        made = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True,
                                                   'respawn_wait_seconds_requested': 600,
                                                   'applied': list(host.SOLO_PLAY_SWITCHES + host.FIRST_SESSION_SWITCHES) + [host.SOFT_CHECKS_SWITCH]}},
                'character_zoning': {'launch_history': {'generations': [
                    {'solo_play': {'teammates_made': 4, 'teammates_made_by_role': roles, 'teammate_selftests': [{'db_id': 3, 'roster': 15}],
                                   'auction_requests_refused': 0, 'teammates_last': [], 'accolade_removals': 1,
                                   'accolade_removals_last': [{'db_id': 3, 'badges': 1, 'powers': 1, 'earned_kept': 0}],
                                   'accolade_selftests': [{'db_id': 3, 'badge': 'StoreBoughtAtlasSet', 'known': True, 'badge_owned': True,
                                                           'power_owned': True, 'earned_owned': False}],
                                   'accolade_selftests_after': [{'db_id': 3, 'badge_owned': False, 'power_owned': False}],
                                   'vendor_pages': [{'built': 14, 'longest': 4321, 'room': 20000, 'powers': 110, 'without_icon': 2, 'responses_most': 5}],
                                   # 14.0.22
                                   'unearned_removals': 0, 'unearned_removals_last': [],
                                   'unearned_selftests': [{'db_id': 3, 'power': ghoul, 'known': True, 'owned': False, 'unearned': True},
                                                          {'db_id': 3, 'power': ghoul, 'known': True, 'owned': True, 'unearned': True}],
                                   'unearned_selftests_after': [], 'unearned_gifts': 2, 'unearned_gifts_given': 1,
                                   'unearned_gifts_last': [{'db_id': 3, 'power': ghoul, 'owned': True, 'given': True},
                                                           {'db_id': 3, 'power': ghoul, 'owned': True, 'given': False}],
                                   'vendor_sweeps': 0,
                                   'respawn_wait_seconds': 600, 'respawn_groups': 1900, 'respawn_city_rules': True, 'respawn_held_most': 0,
                                   'respawn_selftests': [{'wait': 600, 'group': 12, 'held': True, 'released': True}]}},
                    {'solo_play': {'teammates_made': None, 'reason': 'TypeError'}}]}}}
        self.assertEqual(host.require_solo_play(made, True, True, first_login=True)['supported_by_the_server'], True)
        lines = lambda value: value['character_zoning']['launch_history']['generations'][0]['solo_play']
        record = lambda value: value['character_reopen']['solo_play']
        def changed(change, report=None):
            value = copy.deepcopy(made if report is None else report); change(value); return value
        changed_plain = lambda report, change: changed(change, report)
        # saved: the next session. No gift, no self-test of the wait; the login pass takes the power the hero came with.
        saved = changed(lambda v: (record(v).update(applied=list(host.SOLO_PLAY_SWITCHES) + [host.SOFT_CHECKS_SWITCH]),
                                   lines(v).update(unearned_removals=1, unearned_removals_last=[{'db_id': 3, 'powers': 1, 'first': ghoul}],
                                                   unearned_selftests=[{'db_id': 3, 'power': ghoul, 'known': True, 'owned': True, 'unearned': True},
                                                                       {'db_id': 3, 'power': ghoul, 'known': True, 'owned': False, 'unearned': True}],
                                                   unearned_selftests_after=[{'db_id': 3, 'owned': False}, {'db_id': 3, 'owned': False}],
                                                   unearned_gifts=0, unearned_gifts_given=0, unearned_gifts_last=[], respawn_selftests=[],
                                                   respawn_held_most=37)))
        self.assertEqual(host.require_solo_play(saved, True, True)['supported_by_the_server'], True)
        # Each session's report fails the other session's check: the switches differ.
        with self.assertRaisesRegex(Exception, 'were not given the switches'):
            host.require_solo_play(saved, True, True, first_login=True)
        with self.assertRaisesRegex(Exception, 'were not given the switches'):
            host.require_solo_play(made, True, True)
        self.assertEqual(host.probe_session_switches(True), (list(host.SOLO_PLAY_SWITCHES + host.FIRST_SESSION_SWITCHES), []))
        self.assertEqual(host.probe_session_switches(False), (list(host.SOLO_PLAY_SWITCHES), ['ARMPORT_RESPAWN_SELFTEST', 'ARMPORT_UNEARNED_GIFT']))
        self.assertEqual(host.solo_play_summary(made)['zone_servers']['by_role'], roles)
        self.assertEqual((host.solo_play_lines(made)['unearned_gifts'], host.solo_play_lines(made)['unearned_gifts_given']), (2, 1))
        for report, message in (
                (changed(lambda v: record(v).update(supported_by_the_server=False)), 'were not given the switches'),
                (changed(lambda v: record(v)['applied'].remove('ARMPORT_TEAMMATES')), 'were not given the switches'),
                (changed(lambda v: record(v)['applied'].remove('ARMPORT_SOFT_DEVASSERT')), 'was not given it'),
                (changed(lambda v: lines(v).update(teammate_selftests=[])), 'No zone server recruited'),
                (changed(lambda v: lines(v).update(teammate_selftests=[{'db_id': 3, 'roster': 7}])), 'No zone server recruited'),
                (changed(lambda v: lines(v).update(teammates_made=3, teammates_made_by_role={'Tank': 3})), 'did not make a teammate of every role'),
                (changed(lambda v: lines(v).update(accolade_selftests=[])), 'took a store accolade'),
                (changed(lambda v: lines(v)['accolade_selftests'][0].update(power_owned=False)), 'took a store accolade'),
                (changed(lambda v: lines(v)['accolade_selftests'][0].update(known=False)), 'took a store accolade'),
                (changed(lambda v: lines(v).update(accolade_removals_last=[])), 'took a store accolade'),
                (changed(lambda v: lines(v)['accolade_removals_last'][0].update(powers=0)), 'took a store accolade'),
                (changed(lambda v: lines(v).update(accolade_selftests_after=[])), 'took a store accolade'),
                (changed(lambda v: lines(v)['accolade_selftests_after'][0].update(badge_owned=True)), 'took a store accolade'),
                (changed(lambda v: lines(v)['accolade_selftests_after'][0].update(power_owned=True)), 'took a store accolade'),
                (changed(lambda v: lines(v).update(vendor_pages=[])), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(built=2)), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(longest=20000)), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(longest=0)), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(responses_most=12)), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(powers=3)), "built the VIP Vendor's pages"),
                (changed(lambda v: lines(v)['vendor_pages'][0].update(powers=109)), "built the VIP Vendor's pages"),     # without the pet
                (changed(lambda v: record(v)['applied'].remove('ARMPORT_RESPAWN_WAIT')), 'was not given it'),
                (changed(lambda v: record(v)['applied'].remove('ARMPORT_RESPAWN_SELFTEST')), 'were not given the switches'),
                (changed(lambda v: record(v)['applied'].remove('ARMPORT_UNEARNED_GIFT')), 'were not given the switches'),
                (changed(lambda v: lines(v).update(unearned_selftests=[])), 'tried the rule for powers that came with the account'),
                (changed(lambda v: lines(v)['unearned_selftests'][0].update(unearned=False)), 'tried the rule for powers that came with the account'),
                (changed(lambda v: lines(v)['unearned_selftests'][1].update(known=False)), 'tried the rule for powers that came with the account'),
                (changed(lambda v: lines(v).update(unearned_gifts=0, unearned_gifts_given=0, unearned_gifts_last=[])), 'was not left holding'),
                (changed(lambda v: lines(v).update(unearned_gifts_given=0)), 'was not left holding'),
                (changed(lambda v: lines(v)['unearned_gifts_last'][-1].update(owned=False)), 'was not left holding'),
                (changed(lambda v: lines(v).update(unearned_removals=1)), 'was not left holding'),                           # nothing is taken in that session
                (changed(lambda v: lines(v).update(unearned_selftests_after=[{'db_id': 3, 'owned': False}])), 'was not left holding'),
                (changed(lambda v: lines(v).update(respawn_selftests=[])), 'held a defeated group'),
                (changed(lambda v: lines(v)['respawn_selftests'][0].update(held=False)), 'held a defeated group'),
                (changed(lambda v: lines(v)['respawn_selftests'][0].update(released=False)), 'held a defeated group'),
                (changed(lambda v: lines(v)['respawn_selftests'][0].update(group=-1)), 'held a defeated group'),
                (changed(lambda v: lines(v)['respawn_selftests'][0].update(wait=60)), 'held a defeated group'),
                (changed(lambda v: lines(v).update(respawn_wait_seconds=None)), 'ran with the respawn wait'),
                (changed(lambda v: lines(v).update(respawn_wait_seconds=60)), 'another respawn wait'),
                (changed(lambda v: v.pop('character_zoning')), 'said anything of the probe'),
                ({}, 'were not given the switches')):
            with self.subTest(message=message), self.assertRaisesRegex(Exception, message):
                host.require_solo_play(report, True, True, first_login=True)
        # The saved hero's session.
        for report, message in (
                (changed(lambda v: record(v)['applied'].append('ARMPORT_UNEARNED_GIFT'), saved), 'were not given the switches'),      # never at a saved hero's login
                (changed(lambda v: record(v)['applied'].append('ARMPORT_RESPAWN_SELFTEST'), saved), 'were not given the switches'),
                (changed(lambda v: lines(v).update(unearned_gifts=1), saved), 'held a power that came with the account after'),
                (changed(lambda v: lines(v).update(unearned_selftests_after=[]), saved), 'held a power that came with the account after'),
                (changed(lambda v: lines(v)['unearned_selftests_after'][1].update(owned=True), saved), 'held a power that came with the account after'),
                (changed(lambda v: lines(v).update(unearned_removals_last=[]), saved), 'took a power that came with the account from a saved hero'),
                (changed(lambda v: lines(v)['unearned_removals_last'][0].update(powers=0), saved), 'took a power that came with the account from a saved hero'),
                (changed(lambda v: lines(v)['unearned_selftests'][0].update(owned=False), saved), 'took a power that came with the account from a saved hero'),
                (changed(lambda v: lines(v).update(unearned_selftests=[]), saved), 'tried the rule for powers that came with the account'),
                (changed(lambda v: lines(v).update(teammate_selftests=[]), saved), 'No zone server recruited'),
                (changed(lambda v: lines(v).update(accolade_selftests=[]), saved), 'took a store accolade'),
                (changed(lambda v: lines(v).update(respawn_wait_seconds=None), saved), 'ran with the respawn wait')):
            with self.subTest(saved=message), self.assertRaisesRegex(Exception, message):
                host.require_solo_play(report, True, True)
        # A saved hero that was given nothing has nothing to lose, and that is said to the check.
        bare = changed(lambda v: lines(v).update(unearned_removals=0, unearned_removals_last=[],
                                                 unearned_selftests=[{'db_id': 3, 'power': ghoul, 'known': True, 'owned': False, 'unearned': True}]), saved)
        self.assertEqual(host.require_solo_play(bare, True, True, saved_with_gift=False)['supported_by_the_server'], True)
        with self.assertRaisesRegex(Exception, 'took a power that came with the account from a saved hero'):
            host.require_solo_play(bare, True, True)
        # A session without the two test options: nothing is required of teammates; the default-on switch still is.
        plain = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'applied': ['ARMPORT_SOFT_DEVASSERT']}}}
        self.assertEqual(host.require_solo_play(plain, False)['applied'], ['ARMPORT_SOFT_DEVASSERT'])
        # 14.0.22: ... and so is the respawn wait, wherever the session asked for it (as the app by default).
        waited = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'respawn_wait_seconds_requested': 600,
                                                     'applied': ['ARMPORT_SOFT_DEVASSERT', 'ARMPORT_RESPAWN_WAIT']}},
                  'character_zoning': {'launch_history': {'generations': [{'solo_play': {'teammates_made': 0, 'respawn_wait_seconds': 600, 'respawn_held_most': 3}}]}}}
        self.assertEqual(host.require_solo_play(waited, False)['applied'], ['ARMPORT_SOFT_DEVASSERT', 'ARMPORT_RESPAWN_WAIT'])
        self.assertEqual((host.solo_play_summary(waited)['zone_servers']['respawn_waits'], host.solo_play_summary(waited)['zone_servers']['respawn_held_most'],
                          host.solo_play_summary(waited)['respawn_wait_seconds_requested']), ([600], 3, 600))
        with self.assertRaisesRegex(Exception, 'knows ARMPORT_RESPAWN_WAIT was not given it'):
            host.require_solo_play(changed_plain(waited, lambda v: v['character_reopen']['solo_play']['applied'].remove('ARMPORT_RESPAWN_WAIT')), False)
        with self.assertRaisesRegex(Exception, 'another respawn wait'):
            host.require_solo_play(changed_plain(waited, lambda v: v['character_zoning']['launch_history']['generations'][0]['solo_play'].update(respawn_wait_seconds=20)), False)
        with self.assertRaisesRegex(Exception, 'was not given it'):
            host.require_solo_play({'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'applied': []}}}, False)
        self.assertIsNone(host.require_solo_play({}, False))
        # A server that does not know the switches (the 0.13.36 one): nothing is required.
        old = {'character_reopen': {'solo_play': {'supported_by_the_server': False, 'soft_checks_requested': True, 'applied': [], 'reason': 'no_metrics_mapserver'}}}
        self.assertEqual(host.require_solo_play(old, False)['reason'], 'no_metrics_mapserver')


    def test_a_diagnosis_run_leaves_options_out_of_one_session_and_requires_the_rest(self):
        # 14.0.22: three probe runs of the first build lost their client at a saved hero's entry and no
        # input of that build could tell the probe's options apart. The variants are choices of the
        # workflow's single_player_probe (it is at GitHub's limit of 25 inputs).
        import interactive_host as host
        from unittest.mock import patch
        workflow = (ROOT / '.github/workflows/armport-app-runtime.yml').read_text()
        self.assertIn("options: ['false', 'true', unlock, primalist, heroes, account, update, controller, switch, true-plain, true-team, true-trial, true-nogift]", workflow)
        self.assertIn("  COH_SINGLE_PLAYER_PROBE: ${{ (inputs.single_player_probe == 'true' || startsWith(inputs.single_player_probe, 'true-') || "
                      "inputs.single_player_probe == 'unlock' || inputs.single_player_probe == 'primalist' || inputs.single_player_probe == 'update') && '1' || '' }}\n", workflow)
        self.assertIn("  COH_PROBE_VARIANT: ${{ inputs.single_player_probe == 'true-plain' && 'plain' || inputs.single_player_probe == 'true-team' && 'team' || "
                      "inputs.single_player_probe == 'true-trial' && 'trial' || inputs.single_player_probe == 'true-nogift' && 'nogift' || '' }}\n", workflow)
        self.assertEqual(sorted(host.PROBE_VARIANTS), ['', 'nogift', 'plain', 'team', 'trial'])
        known = {option.split('=', 1)[0] for option in host.SOLO_PLAY_OPTIONS + host.FIRST_SESSION_OPTIONS}
        for name, sessions in host.PROBE_VARIANTS.items():
            self.assertEqual(sorted(sessions), ['creation', 'reopen'], name)
            self.assertLessEqual(set(sessions['creation']) | set(sessions['reopen']), known, name)
            self.assertNotIn('COH_RESPAWN_WAIT', sessions['creation'] + sessions['reopen'], name)      # as the app by default, in every variant
        self.assertLessEqual(set(host.PROBE_OPTION_NEEDS) | set(host.PROBE_OPTION_NEEDS.values()), known)
        with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: ''}):
            self.assertEqual(host.probe_omissions(), {'creation': frozenset(), 'reopen': frozenset()})     # a chain's own stage: the whole probe
        with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: 'plain'}):
            plain = host.probe_omissions()
        # An option goes with the option the guest needs for it.
        self.assertEqual(plain, {'creation': frozenset(), 'reopen': frozenset({'COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_TEAMMATES_SELFTEST',
                                                                               'COH_ACCOLADES_SELFTEST', 'COH_UNEARNED_GIFT'})})
        with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: 'nogift'}):
            self.assertEqual(host.probe_omissions()['creation'], frozenset({'COH_UNEARNED_GIFT'}))
        with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: 'team'}):
            self.assertEqual(host.probe_omissions()['reopen'], frozenset({'COH_ACCOLADES_SELFTEST', 'COH_UNEARNED_GIFT'}))
        with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: 'trial'}):
            self.assertEqual(host.probe_omissions()['reopen'], frozenset({'COH_SOLO_TASK_FORCES', 'COH_TEAMMATES', 'COH_TEAMMATES_SELFTEST'}))
        for value in ('Plain', 'all', 'plain,team', '1'):
            with patch.dict(os.environ, {host.PROBE_VARIANT_ENV: value}), self.assertRaisesRegex(Exception, 'COH_PROBE_VARIANT must be empty or one of'):
                host.probe_omissions()
        # The named options leave a command; every other word stays where it was.
        command = ['proot', '-b', '/a=b:/c', 'COH_SOFT_SERVER_CHECKS=1', 'COH_TEAMMATES=1', 'COH_TEAMMATES_SELFTEST=1', 'COH_RESPAWN_WAIT=600',
                   'COH_ACCOLADES_SELFTEST=1', 'COH_SOLO_TASK_FORCES=1', '/usr/bin/python3', '/opt/coh/x.py', '--name=COH_TEAMMATES']
        self.assertEqual(host.without_options(command, plain['reopen']),
                         ['proot', '-b', '/a=b:/c', 'COH_SOFT_SERVER_CHECKS=1', 'COH_RESPAWN_WAIT=600', '/usr/bin/python3', '/opt/coh/x.py', '--name=COH_TEAMMATES'])
        self.assertEqual(host.without_options(command, frozenset()), command)
        self.assertEqual(host.probe_session_switches(False, plain['reopen']),
                         (['ARMPORT_RESPAWN_WAIT'], ['ARMPORT_ACCOLADES_SELFTEST', 'ARMPORT_RESPAWN_SELFTEST', 'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES',
                                                     'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_UNEARNED_GIFT']))
        self.assertEqual(host.probe_session_switches(True, frozenset({'COH_UNEARNED_GIFT'})),
                         (list(host.SOLO_PLAY_SWITCHES) + ['ARMPORT_RESPAWN_SELFTEST'], ['ARMPORT_UNEARNED_GIFT']))
        # A plain saved-hero session: only the wait reached the zone servers, nothing was tried, and the
        # login pass still took the power the hero came with (the pass says so without the self-test).
        ghoul = 'Inherent.Inherent.Event_Ghoul'
        session = {'character_reopen': {'solo_play': {'supported_by_the_server': True, 'soft_checks_requested': True, 'respawn_wait_seconds_requested': 600,
                                                      'applied': ['ARMPORT_SOFT_DEVASSERT', 'ARMPORT_RESPAWN_WAIT']}},
                   'character_zoning': {'launch_history': {'generations': [
                       {'solo_play': {'teammates_made': 0, 'respawn_wait_seconds': 600, 'respawn_held_most': 37, 'unearned_removals': 1,
                                      'unearned_removals_last': [{'db_id': 3, 'powers': 1, 'first': ghoul}]}}]}}}
        self.assertEqual(host.require_solo_play(session, True, True, left_out=plain['reopen'])['supported_by_the_server'], True)
        import copy
        for change, message in ((lambda v: v['character_reopen']['solo_play']['applied'].append('ARMPORT_TEAMMATES'), 'were not given the switches'),
                                (lambda v: v['character_reopen']['solo_play']['applied'].remove('ARMPORT_RESPAWN_WAIT'), 'was not given it'),
                                (lambda v: v['character_zoning']['launch_history']['generations'][0]['solo_play'].update(unearned_removals_last=[]),
                                 'took a power that came with the account from a saved hero'),
                                (lambda v: v['character_zoning']['launch_history']['generations'][0]['solo_play'].update(respawn_wait_seconds=None),
                                 'ran with the respawn wait')):
            other = copy.deepcopy(session); change(other)
            with self.subTest(message=message), self.assertRaisesRegex(Exception, message):
                host.require_solo_play(other, True, True, left_out=plain['reopen'])
        nothing_given = copy.deepcopy(session)
        nothing_given['character_zoning']['launch_history']['generations'][0]['solo_play'].update(unearned_removals=0, unearned_removals_last=[])
        self.assertEqual(host.require_solo_play(nothing_given, True, True, left_out=plain['reopen'], saved_with_gift=False)['applied'],
                         ['ARMPORT_SOFT_DEVASSERT', 'ARMPORT_RESPAWN_WAIT'])
        # Only the single-player probe has variants.
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        else:\n            require(not any(left_out.values()), PROBE_VARIANT_ENV + ' needs the single-player probe')\n", source)
        self.assertIn("            if any(left_out.values()):\n                result['probe_left_out'] = {session: sorted(names) for session, names in left_out.items()}\n", source)

    def test_the_guest_names_the_powers_a_save_no_longer_has(self):
        # 14.0.22 (run 52762746331): the session after the one that made the hero took CI's power, and
        # the host's old check of the saved rows (same hash, same count) stopped the run. The guest now
        # says which powers the save no longer has and which are new; the host judges that.
        columns = ('subid', 'powerid', 'categoryname', 'powersetname', 'powername', 'powerlevelbought',
                   'powernumboostsbought', 'powersetlevelbought', 'buildnum', 'uniqueid')
        names = {10: 'Inherent', 11: 'Brawl', 12: 'Sprint', 13: 'Event_Ghoul', 14: 'Primal_Energy_Meter', 20: 'Primalist_Melee',
                 21: 'Feral_Might', 22: 'Savage_Strike', 30: 'Temporary_Powers', 31: 'Jump_Pack'}
        attributes = [{'id': key, 'name': value} for key, value in names.items()]

        def rows(entries):
            return [dict(zip(columns, entry), containerid=1) for entry in entries]

        saved = rows([(0, 1, 10, 10, 11, None, None, None, None, 501), (1, 2, 10, 10, 12, None, None, None, None, 502),
                      (2, 3, 10, 10, 13, None, None, None, None, 977), (3, 4, 10, 10, 14, None, None, None, None, 503),
                      (4, 5, 20, 21, 22, None, None, None, None, 504), (5, 6, 10, 10, 11, None, None, None, 1, 601)])
        # The pass took the third row; the server numbered the rows after it anew.
        taken = rows([(0, 1, 10, 10, 11, None, None, None, None, 501), (1, 2, 10, 10, 12, None, None, None, None, 502),
                      (2, 3, 10, 10, 14, None, None, None, None, 503), (3, 4, 20, 21, 22, None, None, None, None, 504),
                      (4, 5, 10, 10, 11, None, None, None, 1, 601)])
        changes = guest_server.saved_power_changes(saved, taken, attributes)
        self.assertEqual(changes, {'format': 1, 'rows_before': 6, 'rows_after': 5,
                                   'before_sha256': guest_server.digest_json(saved), 'after_sha256': guest_server.digest_json(taken),
                                   'removed_count': 1, 'removed': ['Inherent.Inherent.Event_Ghoul'], 'added_count': 0, 'added': [],
                                   'a_power_is': 'one_selected_row_without_its_packing_indexes_subid_and_powerid',
                                   'sql_game_mutations_performed': False})
        # The other build's Brawl is its own power: without it the same name is counted once more.
        self.assertEqual(guest_server.saved_power_changes(saved, taken[:-1], attributes)['removed'],
                         ['Inherent.Inherent.Brawl', 'Inherent.Inherent.Event_Ghoul'])
        # Rows that were only numbered anew are no change at all.
        moved = [dict(row, subid=row['subid'] + 3, powerid=row['powerid'] + 3) for row in saved]
        self.assertEqual([guest_server.saved_power_changes(saved, moved, attributes)[key] for key in ('removed_count', 'added_count')], [0, 0])
        # A power whose unique ID, level or build changed is one gone and one new: the host accepts neither.
        for field, value in (('uniqueid', 9999), ('powerlevelbought', 3), ('powersetlevelbought', 1), ('buildnum', 2)):
            other = [dict(row, **({field: value} if row['uniqueid'] == 504 else {})) for row in taken]
            changes = guest_server.saved_power_changes(saved, other, attributes)
            self.assertEqual((changes['removed'], changes['added']),
                             (['Inherent.Inherent.Event_Ghoul', 'Primalist_Melee.Feral_Might.Savage_Strike'],
                              ['Primalist_Melee.Feral_Might.Savage_Strike']), field)
        # A new power is named, and one the mapping does not know by its number.
        more = taken + rows([(5, 6, 30, 30, 31, 1, None, None, None, 700), (6, 7, 30, 30, 99, 1, None, None, None, 701)])
        changes = guest_server.saved_power_changes(saved, more, attributes)
        self.assertEqual((changes['added_count'], changes['added']), (2, ['Temporary_Powers.Temporary_Powers.99', 'Temporary_Powers.Temporary_Powers.Jump_Pack']))
        # Each list holds twenty-four names at the most; the counts are whole.
        many = saved + rows([(6 + index, 7 + index, 30, 30, 31, None, None, None, None, 800 + index) for index in range(30)])
        changes = guest_server.saved_power_changes(many, taken, attributes)
        self.assertEqual((changes['removed_count'], len(changes['removed']), changes['rows_before']), (31, 24, 36))
        self.assertEqual(guest_server.SAVED_POWER_CHANGES_LISTED, 24)
        # The record is written where a reopened hero's save is read, before any policy decides on the
        # difference, and taken away again when a later read finds the powers as they were.
        source = (ROOT / 'android/guest/local_character_server.py').read_text()
        block = ("        if not evidence._same(before['rows']['powers'], after['rows']['powers']):\n"
                 "            self.native_stock_power_preservation = self.stock_power_preservation_evidence(before, after)\n")
        self.assertEqual(source.count(block), 1)
        rest = source[source.index(block) + len(block):]
        self.assertTrue(rest.lstrip().startswith('# 14.0.22: which powers this save no longer has and which are new'))
        self.assertIn("            self.creation_report['saved_power_changes'] = saved_power_changes(before['rows']['powers'],\n"
                      "                after['rows']['powers'], self.schema['expected_attributes']['attributes'])\n"
                      "        else:\n            self.creation_report.pop('saved_power_changes', None)\n        progress = False\n", rest[:700])
        # Those are the very rows whose hashes and counts the report gives for the baseline and for the save.
        self.assertIn("            snapshot = validate_character_rows(rows, self.baseline, self.baseline,", source)
        self.assertIn("            entry = {'identity': identity, 'rows': rows, 'snapshot': snapshot, 'login_count': count,", source)
        self.assertIn("    return {'identity': new_identity, 'login_count': expected_login_count, 'rows': rows}\n", source)
        self.assertIn("        rows = self.character_rows(identifier)\n        snapshot = self.validate_saved_rows(rows, inventory)\n", source)
        self.assertEqual(source.count("table_sha256={name: digest_json(value) for name, value in rows.items()},"), 1)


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
#define ARMPORT_VENDOR_SWEPT 0x1000
#define LOG_ENTITY 0
#define LOG_LEVEL_IMPORTANT 0
#define LOG_ENT(e, a, b, c, ...) logged++
#define BADGE_ENT_MAX_BADGES 64
#define BADGE_ENT_BITFIELD_SIZE 2
#define BADGE_FULL_OWNERSHIP 0x0f
#define BADGE_CHANGED_MASK 0x10000000
typedef struct CharacterAttributes { float fHitPoints; } CharacterAttributes;
typedef struct Character { CharacterAttributes attrCur; int combat_level; const void *owned[64]; int owned_count; } Character;
typedef struct VillainDef { const char *name; } VillainDef;
typedef struct RewardToken { const char *reward; int val; U32 timer; } RewardToken;
typedef struct AIVars { void *base; } AIVars;
typedef struct EntPlayer { int villain; RewardToken *token; U32 aiBadges[BADGE_ENT_MAX_BADGES]; U32 aiBadgesOwned[BADGE_ENT_BITFIELD_SIZE]; } EntPlayer;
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


BASELINE = Path(os.environ.get('ARMPORT_SERVER_BASELINE_ROOT', ROOT)) / 'upstream/ouroboros'
_PATCHED = {}


def patched_file(name=None):
    """A file as the server's build compiles it: the game's file with the unlock patch and this one (None without the source)."""
    name = name or producer.PNPC
    if name not in _PATCHED:
        text = None
        if (BASELINE / name).is_file() and shutil.which('git'):
            with tempfile.TemporaryDirectory(prefix='coh-pnpc-') as folder:
                target = Path(folder) / name
                target.parent.mkdir(parents=True)
                target.write_bytes((BASELINE / name).read_bytes().replace(b'\r\n', b'\n'))
                for data in (producer.unlock_patch_bytes(), producer.solo_play_patch_bytes()):
                    if ('+++ b/' + name + '\n').encode() in data:
                        subprocess.run(['git', 'apply', '--include=' + name, '-'], input=data, cwd=folder, check=True)
                text = target.read_text(encoding='latin-1')
        _PATCHED[name] = text
    return _PATCHED[name]


def patched_pnpc():
    return patched_file(producer.PNPC)


def block_between(start, end, name=None):
    text = patched_file(name)
    first = text.index(start)
    return text[first:text.index(end, first)]


def teammate_block():
    """The teammates' functions of the patched pnpc.c, from their banner to the vendor's own functions."""
    return block_between('// ---- ArmPort 14.0.20: teammates', 'static void armportVendorSend(')


def pages_block():
    return block_between("// ---- ArmPort 14.0.21: the vendor's pages are pictures", '// A click on a persistent NPC')


def accolades_block():
    return block_between("// ---- ArmPort 14.0.21: the store's accolades", '// ---- ArmPort 14.0.22: powers that came with the account')


def unearned_block():
    """14.0.22: the login pass that takes the powers that came with the account, with the one reader of its self-test's switch."""
    return (block_between('static int armportAccoladesSelftest(void)', 'static void armportAccoladeLogin(Entity *e)')
            + block_between('// 14.0.22: after a login pass took powers from a hero.', 'static const char *armportVendorLabel(Entity *e, int index)')
            + block_between('// ---- ArmPort 14.0.22: powers that came with the account', '// Once for a hero, at a login'))


def respawn_blocks():
    """14.0.22: the respawn wait's functions of the patched encounter.c, and the two functions of the game that ask them."""
    return (block_between('// ---- ArmPort 14.0.22: a defeated group stays away', '// call often, spawns new encounters', producer.ENCOUNTER),
            block_between('// Starts all the auto-spawn encounters', '// EncounterProcess is called in the main map loop.', producer.ENCOUNTER))


# 14.0.21: the vendor's pages and the store's accolades, compiled with the teammates' functions under
# the same rule. What the engine gives them is stood in for here.
PAGES_HARNESS_MIDDLE = r'''
/* ---- what the vendor's pages use ---- */
#define LEN_CONTACT_RESPONSE 100
#define LEN_CONTACT_DIALOG 20000
#define MAX_CONTACT_RESPONSES 11
#define CONTACTLINK_BYE 3
typedef struct ContactResponseOption { char responsetext[LEN_CONTACT_RESPONSE]; int link; } ContactResponseOption;
typedef struct ContactResponse { char dialog[LEN_CONTACT_DIALOG]; ContactResponseOption responses[MAX_CONTACT_RESPONSES]; int responsesFilled; } ContactResponse;
typedef struct BasePower { const char *pchIconName; const char *pchDisplayName; } BasePower;
typedef struct ArmportVendorPower { int list; const char *name; } ArmportVendorPower;
#define ARMPORT_VENDOR_LISTS 5
#define ARMPORT_VENDOR_LINK_HOME   0x41500000
#define ARMPORT_VENDOR_LINK_LIST   0x41510000
#define ARMPORT_VENDOR_LINK_POWER  0x41520000
#define ARMPORT_VENDOR_LINK_ALL    0x41530000
#define ARMPORT_VENDOR_LINK_NONE   0x41540000
#define ARMPORT_VENDOR_LINK_TEAM   0x41550000
static const char *armport_vendor_list_names[ARMPORT_VENDOR_LISTS] = { "Costume powers", "Travel powers", "Pets", "Veteran powers", "Other powers" };
#define ARMPORT_VENDOR_COUNT 45
static ArmportVendorPower armport_vendor_powers[ARMPORT_VENDOR_COUNT];
static BasePower test_base[ARMPORT_VENDOR_COUNT];
static char test_names[ARMPORT_VENDOR_COUNT][100], test_icons[ARMPORT_VENDOR_COUNT][100];
static int test_has[ARMPORT_VENDOR_COUNT], test_unknown = -1, overflow, sends;
static ContactResponse sent;
static const BasePower *armportVendorBase(int index) { return index == test_unknown ? NULL : &test_base[index]; }
static int armportVendorHas(Entity *e, int index) { (void)e; return test_has[index]; }
static int armportVendorTake(Entity *e, int index) { (void)e; test_has[index] = 1; return 1; }
static const char *armportVendorLabel(Entity *e, int index) { (void)e; return test_names[index]; }
static void AddResponse(ContactResponse *response, const char *text, int link)
{
    if (response->responsesFilled >= MAX_CONTACT_RESPONSES || strlen(text) >= LEN_CONTACT_RESPONSE) { overflow++; return; }
    strcpy(response->responses[response->responsesFilled].responsetext, text);
    response->responses[response->responsesFilled++].link = link;
}
static void armportVendorSend(Entity *e, ContactResponse *response) { (void)e; sent = *response; sends++; }
'''
ACCOLADES_HARNESS_MIDDLE = r'''
/* ---- what the store's accolades use ---- */
typedef struct BadgeDef { int iIdx; } BadgeDef;
static const BadgeDef *badge_GetBadgeByName(const char *name);
static int badge_OwnsBadge(Entity *e, const char *name);
static int badge_Revoke(Entity *e, const char *name);
static void BitFieldSet(U32 *field, int size, int bit, U32 value)
{
    (void)size;
    if (value) field[bit / 32] |= 1u << (bit % 32); else field[bit / 32] &= ~(1u << (bit % 32));
}
static int g_PowerDictionary, accolade_switch, revoked;
#define false 0
static const BasePower *powerdict_GetBasePowerByFullNameEx(int *dictionary, const char *name, int flag);
static const void *character_OwnsPower(Character *p, const BasePower *base)
{
    int i;
    for (i = 0; i < p->owned_count; i++) if (p->owned[i] == base) return base;
    return NULL;
}
static void character_RemoveBasePower(Character *p, const BasePower *base)
{
    int i;
    for (i = 0; i < p->owned_count; i++) if (p->owned[i] == base) p->owned[i] = p->owned[--p->owned_count];
}
static void *character_AddRewardPower(Character *p, const BasePower *base) { p->owned[p->owned_count++] = base; return p; }
int armport_accolade_powers(void) { return accolade_switch; }
'''
PAGES_HARNESS_END = r'''
#undef snprintf
#undef strncpy
#undef strcpy
#undef strcat

static BadgeDef badge_defs[2 * 18 + 2];
static BasePower accolade_base[18];
static const BadgeDef *badge_GetBadgeByName(const char *name)
{
    int i;
    for (i = 0; i < ARMPORT_STORE_ACCOLADES; i++)
    {
        if (strcmp(name, armport_store_accolades[i].bought) == 0) { badge_defs[1 + i].iIdx = 1 + i; return &badge_defs[1 + i]; }
        if (strcmp(name, armport_store_accolades[i].earned) == 0) { badge_defs[19 + i].iIdx = 19 + i; return &badge_defs[19 + i]; }
    }
    return NULL;
}
static int badge_OwnsBadge(Entity *e, const char *name)
{
    const BadgeDef *def = badge_GetBadgeByName(name);
    return def ? (e->pl->aiBadgesOwned[def->iIdx / 32] >> (def->iIdx % 32)) & 1 : 0;
}
static int badge_Revoke(Entity *e, const char *name)
{
    const BadgeDef *def = badge_GetBadgeByName(name);
    if (!def) return 0;
    BitFieldSet(e->pl->aiBadgesOwned, BADGE_ENT_BITFIELD_SIZE, def->iIdx, 0);
    revoked++;
    return 1;
}
static const BasePower *powerdict_GetBasePowerByFullNameEx(int *dictionary, const char *name, int flag)
{
    int i;
    (void)dictionary; (void)flag;
    for (i = 0; i < ARMPORT_STORE_ACCOLADES; i++) if (strcmp(name, armport_store_accolades[i].power) == 0) return &accolade_base[i];
    return NULL;
}
static void own(Entity *e, const char *badge) { BitFieldSet(e->pl->aiBadgesOwned, BADGE_ENT_BITFIELD_SIZE, badge_GetBadgeByName(badge)->iIdx, 1); }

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
static void catalogue(int long_names)
{
    int i;
    for (i = 0; i < ARMPORT_VENDOR_COUNT; i++)
    {
        armport_vendor_powers[i].list = i < 26 ? 0 : i < 31 ? 1 : i < 32 ? 2 : i < 44 ? 3 : 4;
        armport_vendor_powers[i].name = test_names[i];
        if (long_names)
        {
            sprintf(test_names[i], "A power with a name that is as long as a name of the game gets, number %02d, and longer still", i);
            sprintf(test_icons[i], "An_icon_with_a_texture_name_that_is_far_longer_than_any_texture_of_the_game_has_number_%02d.tga", i);
        }
        else
        {
            sprintf(test_names[i], "Power %02d", i);
            sprintf(test_icons[i], "Icon_%02d.tga", i);
        }
        test_base[i].pchIconName = i == 44 ? "" : test_icons[i];
        test_base[i].pchDisplayName = test_names[i];
        test_has[i] = long_names || i % 5 == 0;
    }
}
static void show(const char *name)
{
    int i;
    printf("PAGE %s length=%d responses=%d overflow=%d sends=%d\n%s\n", name, (int)strlen(sent.dialog), sent.responsesFilled, overflow, sends, sent.dialog);
    for (i = 0; i < sent.responsesFilled; i++) printf("RESPONSE %d %s\n", sent.responses[i].link, sent.responses[i].responsetext);
    printf("END %s\n", name);
}

int main(int argc, char **argv)
{
    Entity *e, *other;
    int i, role;
    const char *mode = argc > 1 ? argv[1] : "";
    if (strcmp(mode, "pages") == 0)
    {
        catalogue(0);
        e = hero(7, 30, 0, 1); enter(e);
        armportVendorHome(e, NULL); show("home");
        armportVendorList(e, 0, 0, "A note."); show("list0p0");
        armportVendorList(e, 0, 2, NULL); show("list0p2");
        armportVendorList(e, 3, 0, NULL); show("list3");
        armportVendorList(e, 4, 0, NULL); show("list4");
        armportVendorList(e, 0, 9, NULL); show("list0p9");
        armportVendorList(e, 9, 0, NULL); show("list9");
        test_unknown = 5; armportVendorList(e, 0, 2, NULL); show("unknown"); test_unknown = -1;
        armportTeamSetRoster(e, 1 | 4);
        armportVendorTeam(e, "Tank joins you in a moment."); show("team");
        other = hero(8, 30, 1, 1); enter(other);
        armportVendorTeam(other, NULL); show("team-villain");
        catalogue(1);
        armportVendorList(e, 0, 0, "A note that is as long as a note gets, and then some more words so that it is longer than any the vendor writes itself."); show("long");
        armportVendorHome(e, NULL); show("long-home");
        return overflow != 0;
    }
    if (strcmp(mode, "accolades") == 0)
    {
        catalogue(0);
        /* a villain an older version gave two store accolades; one of them it has also earned */
        e = hero(7, 5, 1, 1);
        own(e, "StoreBoughtMarshal"); character_AddRewardPower(e->pchar, &accolade_base[1]);
        own(e, "StoreBoughtDemonic"); own(e, "Demonic"); character_AddRewardPower(e->pchar, &accolade_base[9]);
        armportAccoladeLogin(e);
        CHECK(!badge_OwnsBadge(e, "StoreBoughtMarshal") && !character_OwnsPower(e->pchar, &accolade_base[1]));
        CHECK(!badge_OwnsBadge(e, "StoreBoughtDemonic") && badge_OwnsBadge(e, "Demonic") && character_OwnsPower(e->pchar, &accolade_base[9]));
        CHECK(revoked == 2 && e->pchar->owned_count == 1);
        armportAccoladeLogin(e);                                   /* again: nothing left to take, no line */
        CHECK(revoked == 2 && e->pchar->owned_count == 1);
        /* a hero who has only earned one keeps it */
        other = hero(8, 50, 0, 1);
        own(other, "AtlasSet"); character_AddRewardPower(other->pchar, &accolade_base[0]);
        armportAccoladeLogin(other);
        CHECK(revoked == 2 && badge_OwnsBadge(other, "AtlasSet") && other->pchar->owned_count == 1);
        /* with the experimental option nothing is taken and the catalogue's veteran powers are given, once */
        accolade_switch = 1;
        other = hero(9, 5, 0, 1);
        own(other, "StoreBoughtAtlasSet"); character_AddRewardPower(other->pchar, &accolade_base[0]);
        for (i = 0; i < ARMPORT_VENDOR_COUNT; i++) test_has[i] = 0;
        armportAccoladeLogin(other);
        CHECK(revoked == 2 && badge_OwnsBadge(other, "StoreBoughtAtlasSet") && other->pchar->owned_count == 1);
        for (i = 0; i < ARMPORT_VENDOR_COUNT; i++) CHECK(test_has[i] == (armport_vendor_powers[i].list == 3));
        armportAccoladeLogin(other);
        printf(failures ? "FAILED\n" : "OK accolades\n");
        return failures != 0;
    }
    if (strcmp(mode, "accolades-selftest") == 0)
    {
        catalogue(0);
        e = hero(7, 1, 0, 1);
        armportAccoladeLogin(e);
        CHECK(!badge_OwnsBadge(e, "StoreBoughtAtlasSet") && e->pchar->owned_count == 0 && revoked == 1);
        other = hero(8, 1, 1, 1);
        armportAccoladeLogin(other);
        CHECK(!badge_OwnsBadge(other, "StoreBoughtMarshal") && other->pchar->owned_count == 0 && revoked == 2);
        printf(failures ? "FAILED\n" : "OK accolades-selftest\n");
        return failures != 0;
    }
    if (strcmp(mode, "share") == 0)
    {
        e = hero(7, 30, 0, 1); enter(e);
        CHECK(armportTeammateKeepPercent(e) == 100 && armportTeammateKeepPercent(NULL) == 100);
        for (role = 0; role < ARMPORT_TEAM_ROLES; role++)
        {
            armportTeamSetRoster(e, (2 << role) - 1);
            CHECK(armportTeammateKeepPercent(e) == 100 - 10 * role);       /* recruited, not here yet: no share */
            tick(1);
            CHECK(armportTeammateKeepPercent(e) == 90 - 10 * role);
        }
        printf("KEEP four=%d\n", armportTeammateKeepPercent(e));
        vanish(armportTeamFind(e, 0));                              /* a defeated teammate that has gone takes nothing */
        CHECK(armportTeammateKeepPercent(e) == 70);
        other = armportTeamFind(e, 1);
        CHECK(other && armportTeammateKeepPercent(other) == 100);  /* a teammate itself is not a player */
        printf(failures ? "FAILED\n" : "OK share\n");
        return failures != 0;
    }
    if (strcmp(mode, "share-off") == 0)
    {
        e = hero(7, 30, 0, 1); enter(e); armportTeamSetRoster(e, 15);
        character_CreateArenaPet(e, "GenericHeroes_SS_Tanker_21-30", 30);    /* even with one standing there */
        CHECK(armportTeammateKeepPercent(e) == 100);
        printf(failures ? "FAILED\n" : "OK share-off\n");
        return failures != 0;
    }
    return 2;
}
'''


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


@unittest.skipUnless(shutil.which('cc') and patched_pnpc(), 'no C compiler or no server source here')
class ThePagesAndTheAccolades(unittest.TestCase):
    """14.0.21: the vendor's picture pages, the store accolades' login pass and the teammates' share,
    compiled as the server's build compiles them and run against stand-ins of the engine."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix='coh-vendor-pages-')
        root = Path(cls.folder.name)
        for name in ('svr/svr_player.h', 'entity/character_pet.h', 'entity/character_level.h', 'gameComm/VillainDef.h',
                     'player/badges.h', 'player/badges_server.h', 'utilitieslib/components/bitfield.h'):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text('/* the stand-ins are in the harness */\n')
        top = HARNESS[:HARNESS.index('@BLOCK@')].replace('@CHECKED_STRINGS@', CHECKED_STRINGS)
        cls.pages = pages_block()
        cls.accolades = accolades_block()
        (root / 'harness.c').write_text(top + teammate_block() + PAGES_HARNESS_MIDDLE + cls.pages + ACCOLADES_HARNESS_MIDDLE
                                        + cls.accolades + PAGES_HARNESS_END)
        cls.binary = root / 'harness'
        done = subprocess.run(COMPILER + ['-I', str(root), '-o', str(cls.binary), str(root / 'harness.c')], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-6000:]
        cls.warnings = done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_harness(self, mode, **environment):
        env = {key: value for key, value in os.environ.items() if not key.startswith('ARMPORT_')}
        env.update(environment, ASAN_OPTIONS='detect_leaks=0')
        return subprocess.run([str(self.binary), mode], capture_output=True, text=True, timeout=120, env=env)

    def shown(self):
        done = self.run_harness('pages', ARMPORT_TEAMMATES='1')
        self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-3000:])
        pages = {}
        for name, length, responses, overflow, body in re.findall(
                r'(?ms)^PAGE (\S+) length=(\d+) responses=(\d+) overflow=(\d+) sends=\d+\n(.*?)^END \1$', done.stdout):
            dialog = body.partition('\nRESPONSE ')[0]
            answers = [(int(link), text) for link, text in re.findall(r'(?m)^RESPONSE (\d+) (.*)$', body)]
            self.assertEqual((int(length), int(responses), int(overflow)), (len(dialog.rstrip('\n')), len(answers), 0), name)
            pages[name] = (dialog.rstrip('\n'), answers)
        return pages

    def test_the_blocks_compile_without_a_warning_under_the_servers_string_rule(self):
        self.assertEqual(self.warnings.strip(), '')
        for name in ('static void armportPageAppend(ContactResponse *response, const char *piece)', 'static void armportVendorHome(Entity *e, const char *note)',
                     'static void armportVendorTeam(Entity *e, const char *note)', 'static void armportVendorList(Entity *e, int list, int page, const char *note)'):
            self.assertIn(name, self.pages)
        self.assertIn('static void armportAccoladeLogin(Entity *e)', self.accolades)
        # A page is built by one function and sent by another, so that the self-test can build them all and send none.
        for name in ('armportVendorHomePage(e, note, &response);\n    armportVendorSend(e, &response);',
                     'armportVendorTeamPage(e, note, &response);\n    armportVendorSend(e, &response);',
                     'static int armportVendorListPage(Entity *e, int list, int page, const char *note, ContactResponse *response)',
                     'static void armportVendorPagesSelftest(Entity *e)'):
            self.assertIn(name, self.pages)
        selftest = self.pages[self.pages.index('static void armportVendorPagesSelftest(Entity *e)'):]
        self.assertNotIn('armportVendorSend', selftest)

    def test_every_page_is_a_whole_table_of_linked_pictures(self):
        pages = self.shown()
        self.assertEqual(sorted(pages), sorted(['home', 'list0p0', 'list0p2', 'list3', 'list4', 'list0p9', 'list9', 'unknown', 'team', 'team-villain',
                                                'long', 'long-home']))
        for name, (dialog, answers) in pages.items():
            with self.subTest(page=name):
                columns = 3 if name in ('home', 'list9', 'long-home') else 4
                self.assertLess(len(dialog), 20000 - 1)
                self.assertEqual(dialog.count('<table>'), 1)
                self.assertTrue(dialog.endswith('</table>'))
                for opened, closed, extra in (('<a href=', '</a>', 0), ('<td ', '</td>', 0), ('<tr ', '</tr>', 0), ('<color ', '</color>', 0),
                                              ('<link ', '</link>', 1)):          # the page's own "<link white>" stays open
                    self.assertEqual(dialog.count(opened), dialog.count(closed) + extra, opened)
                rows = dialog.split('<tr highlight=0 border=0>')[1:]
                self.assertTrue(rows and all(row.count('<td ') == columns for row in rows), [row.count('<td ') for row in rows])
                self.assertTrue(all('width=%d ' % (100 // columns) in cell for row in rows for cell in row.split('<td ')[1:]))
                links = [int(value) for value in re.findall(r'<a href=(\d+)>', dialog)]
                self.assertTrue(links and all(0x41500000 <= link <= 0x4155ffff for link in links))
                # A picture and a name for each tile, both the same link.
                self.assertEqual(dialog.count('<img src='), len(links) // 2)
                self.assertEqual(links[0::2], links[1::2])
                self.assertEqual(len(re.findall(r'<img src=[A-Za-z0-9_.]+ width=40 height=40 border=2 highlight=2>', dialog)), dialog.count('<img src='))
                self.assertTrue(all(len(text) < 100 for _, text in answers) and len(answers) <= 11)
                self.assertEqual(answers[-1], (3, 'Leave'))

    def test_the_home_page_has_a_tile_for_each_list_and_for_the_teammates(self):
        dialog, answers = self.shown()['home']
        self.assertTrue(dialog.startswith('<b>VIP Vendor</b><BR>Everything here is free.'))
        for index, name in enumerate(('Costume powers', 'Travel powers', 'Pets', 'Veteran powers', 'Other powers')):
            link = 0x41510000 + index * 256
            self.assertEqual(dialog.count('<a href=%d>' % link), 2)
            self.assertIn('<a href=%d>%s</a>' % (link, name), dialog)
        self.assertIn('<a href=%d><img src=Icon_00.tga ' % 0x41510000, dialog)              # a list shows its first power's icon
        self.assertIn('<a href=%d><img src=Icon_26.tga ' % (0x41510000 + 256), dialog)
        self.assertIn('<color #7dff7a>6 of 26 yours</color>', dialog)
        self.assertIn('<color #9fb4c8>0 of 1 yours</color>', dialog)
        self.assertIn('<a href=%d><img src=archetypeicon_Tanker.tga ' % 0x41550000, dialog)
        self.assertIn('<a href=%d>Teammates</a></link><BR><color #9fb4c8>0 with you</color>' % 0x41550000, dialog)
        self.assertEqual((dialog.count('<td '), dialog.count('<tr ')), (6, 2))
        self.assertEqual(answers, [(3, 'Leave')])
        self.assertEqual(self.shown()['list9'], (dialog, answers))                       # a list that does not exist: the home page
        # Without the Teammates option the sixth tile is an empty cell.
        done = self.run_harness('pages')
        home = done.stdout[done.stdout.index('PAGE home '):done.stdout.index('END home')]
        self.assertNotIn('Teammates', home)
        self.assertEqual((home.count('<td '), home.count('<img src='), home.count('<tr ')), (6, 5, 2))

    def test_a_list_shows_twelve_powers_a_page_and_what_is_yours(self):
        pages = self.shown()
        dialog, answers = pages['list0p0']
        self.assertTrue(dialog.startswith('<b>VIP Vendor: Costume powers (page 1 of 3)</b><BR><color #ffd83a>A note.</color><BR>Tap a picture'))
        self.assertEqual((dialog.count('<td '), dialog.count('<tr '), dialog.count('<img src=')), (12, 3, 12))
        for index in range(12):
            link = 0x41520000 + index * 256
            mine = index % 5 == 0
            self.assertIn('<a href=%d><img src=Icon_%02d.tga width=40 height=40 border=2 highlight=2></a><BR><link %s><a href=%d>Power %02d</a></link>%s</td>'
                          % (link, index, '#7dff7a' if mine else 'white', link, index, '<BR><color #7dff7a>yours</color>' if mine else ''), dialog)
        self.assertEqual(answers, [(0x41510000 + 1, 'Next page (2 of 3)'), (0x41530000, 'Take all in this list'),
                                   (0x41540000, 'Give back all in this list'), (0x41500000, 'Back to the lists'), (3, 'Leave')])
        self.assertEqual(pages['list0p9'][0], dialog.replace('<color #ffd83a>A note.</color><BR>', ''))      # a page past the end: the first
        last, answers = pages['list0p2']
        self.assertIn('(page 3 of 3)', last)
        self.assertEqual((last.count('<td '), last.count('<tr '), last.count('<img src=')), (4, 1, 2))
        self.assertIn('Power 24', last)
        self.assertIn('Power 25', last)
        self.assertEqual(answers[:2], [(0x41510000, 'Next page (1 of 3)'), (0x41530000 + 2, 'Take all in this list')])   # the page is kept
        only, answers = pages['list3']
        self.assertIn('VIP Vendor: Veteran powers (page 1 of 1)', only)
        self.assertEqual((only.count('<img src='), [text for _, text in answers]),
                         (12, ['Take all in this list', 'Give back all in this list', 'Back to the lists', 'Leave']))
        self.assertEqual(answers[0][0], 0x41530000 + 3 * 256)
        blank, _ = pages['list4']
        self.assertIn('<img src=white.tga ', blank)                                                          # a power without an icon of its own
        self.assertEqual((blank.count('<td '), blank.count('<img src=')), (4, 1))
        unknown, _ = pages['unknown']                                                                        # a power this server's data do not have
        self.assertEqual((unknown.count('<img src='), 'Power 25' in unknown, 'Power 24' in unknown), (1, True, False))

    def test_the_longest_names_fit_the_dialog_and_are_cut_not_run_on(self):
        dialog, _ = self.shown()['long']
        self.assertLess(len(dialog), 8000)
        self.assertNotIn('and longer still', dialog)                         # a name is cut at 60 characters
        self.assertNotIn('.tga', dialog)                                     # an icon name at 80
        self.assertEqual(dialog.count('<img src='), 12)
        self.assertIn('and then some more words', dialog)
        self.assertLess(len(self.shown()['long-home'][0]), 4000)

    def test_the_teammates_page_recruits_and_lets_go_by_picture(self):
        pages = self.shown()
        dialog, answers = pages['team']
        self.assertTrue(dialog.startswith('<b>VIP Vendor: Teammates</b><BR><color #ffd83a>Tank joins you in a moment.</color><BR>Tap a teammate'))
        self.assertIn('takes a tenth of the experience and influence of every defeat, half at the most', dialog)
        for role, (label, icon, mine) in enumerate((('Tank', 'archetypeicon_Tanker.tga', True), ('Melee', 'archetypeicon_Scrapper.tga', False),
                                                    ('Ranged', 'archetypeicon_Blaster.tga', True), ('Support', 'archetypeicon_Defender.tga', False))):
            link = 0x41550000 + (role + 1) * 256
            self.assertIn('<a href=%d><img src=%s width=40 height=40 border=2 highlight=2></a><BR><link %s><a href=%d>%s</a></link><BR><color %s>%s</color></td>'
                          % (link, icon, '#7dff7a' if mine else 'white', link, label, '#7dff7a' if mine else '#9fb4c8', 'with you' if mine else 'recruit'), dialog)
        self.assertEqual(answers, [(0x41550000 + 5 * 256, 'Recruit all four'), (0x41550000 + 6 * 256, 'Let all go'),
                                   (0x41500000, 'Back to the lists'), (3, 'Leave')])
        villain, _ = pages['team-villain']
        self.assertEqual(re.findall(r'<img src=(\S+) ', villain), ['archetypeicon_brute.tga', 'archetypeicon_stalker.tga', 'archetypeicon_corruptor.tga',
                                                                 'archetypeicon_corruptor.tga'])
        self.assertEqual(villain.count('>recruit<'), 4)

    def test_a_heros_store_accolades_are_taken_and_an_earned_one_stays(self):
        done = self.run_harness('accolades')
        self.assertEqual((done.returncode, [line for line in done.stdout.splitlines() if line.startswith('FAIL')]), (0, []), done.stdout[-3000:] + done.stderr[-3000:])
        lines = [line for line in done.stdout.splitlines() if line.startswith('ARMPORT_ACCOLADES_V1')]
        self.assertEqual(lines, ['ARMPORT_ACCOLADES_V1 removed db_id=7 badges=2 powers=1 earned_kept=1', 'ARMPORT_ACCOLADES_V1 given db_id=9 veteran=12'])
        self.assertIn('OK accolades', done.stdout)

    def test_the_self_test_gives_one_and_the_pass_takes_it_and_the_report_reads_the_lines(self):
        import character_zoning as zoning
        done = self.run_harness('accolades-selftest', ARMPORT_ACCOLADES_SELFTEST='1')
        self.assertEqual(done.returncode, 0, done.stdout[-3000:] + done.stderr[-3000:])
        lines = [line for line in done.stdout.splitlines() if line.startswith('ARMPORT_ACCOLADES_V1')]
        self.assertEqual(lines, ['ARMPORT_ACCOLADES_V1 selftest db_id=7 badge=StoreBoughtAtlasSet known=1 badge_owned=1 power_owned=1 earned_owned=0',
                                 'ARMPORT_ACCOLADES_V1 removed db_id=7 badges=1 powers=1 earned_kept=0',
                                 'ARMPORT_ACCOLADES_V1 after db_id=7 badge_owned=0 power_owned=0',
                                 'ARMPORT_ACCOLADES_V1 selftest db_id=8 badge=StoreBoughtMarshal known=1 badge_owned=1 power_owned=1 earned_owned=0',
                                 'ARMPORT_ACCOLADES_V1 removed db_id=8 badges=1 powers=1 earned_kept=0',
                                 'ARMPORT_ACCOLADES_V1 after db_id=8 badge_owned=0 power_owned=0'])
        # The same switch builds every page of the vendor for each hero, and sends none.
        pages = [line for line in done.stdout.splitlines() if line.startswith('ARMPORT_VIP_VENDOR_V1 pages ')]
        self.assertEqual(len(pages), 2)
        self.assertRegex(pages[0], r'^ARMPORT_VIP_VENDOR_V1 pages built=9 longest=\d{4} room=20000 powers=45 without_icon=1 responses_most=5$')
        self.assertNotIn('PAGE ', done.stdout)
        read = zoning.solo_play_lines(bytearray(done.stdout.encode()))
        self.assertEqual((read['vendor_pages'][0]['built'], read['vendor_pages'][0]['powers'], read['vendor_pages'][0]['without_icon']), (9, 45, 1))
        self.assertEqual((read['accolade_removals'], len(read['accolade_selftests']), len(read['accolade_selftests_after'])), (2, 2, 2))
        self.assertTrue(all(test['known'] and test['badge_owned'] and test['power_owned'] and not test['earned_owned'] for test in read['accolade_selftests']))
        self.assertFalse(any(row['badge_owned'] or row['power_owned'] for row in read['accolade_selftests_after']))
        # Without the variable nothing is given, so there is nothing to take: the harness's own checks say so.
        done = self.run_harness('accolades-selftest')
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual([line for line in done.stdout.splitlines() if line.startswith('ARMPORT_ACCOLADES_V1')], [])
        for value in ('0', '11', 'yes'):
            self.assertNotEqual(self.run_harness('accolades-selftest', ARMPORT_ACCOLADES_SELFTEST=value).returncode, 0, value)

    def test_each_teammate_at_the_heros_side_takes_a_tenth(self):
        done = self.run_harness('share', ARMPORT_TEAMMATES='1')
        self.assertEqual((done.returncode, [line for line in done.stdout.splitlines() if line.startswith('FAIL')]), (0, []), done.stdout[-3000:] + done.stderr[-3000:])
        self.assertIn('KEEP four=60', done.stdout)
        self.assertIn('OK share', done.stdout)
        done = self.run_harness('share-off')
        self.assertEqual(done.stdout.strip().splitlines()[-1], 'OK share-off', done.stdout + done.stderr[-2000:])
        # The roles there are make four teammates; the rule's own limit is five (half).
        self.assertIn('return 100 - 10 * (with > 5 ? 5 : with);', teammate_block())


# 14.0.22: the pass that takes the powers that came with the account, with the two functions of the
# shared files that say which powers those are. What the engine gives them is stood in for here; a
# purchase follows the engine's own rule (character_BuyPowerEx): a player without an access level
# is sold a power only when its name begins with "prestige" or its own condition holds.
UNEARNED_HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#define stricmp strcasecmp
#define strnicmp strncasecmp
#define false 0
#define LOG_ENTITY 0
#define LOG_LEVEL_IMPORTANT 0
#define LOG_ENT(e, a, b, c, ...) logged++
typedef enum AccessLevel { ACCESS_USER = 0, ACCESS_VENDORS = 1, ACCESS_DEBUG = 9 } AccessLevel;
typedef struct BasePowerSet { const char *name; } BasePowerSet;
typedef struct BasePower { const char *pchFullName; const char *pchName; int bAutoIssue; const char **ppchBuyRequires; const BasePowerSet *psetParent; } BasePower;
typedef struct Power { const BasePower *ppowBase; int finalized; } Power;
typedef struct PowerSet { const BasePowerSet *psetBase; Power **ppPowers; } PowerSet;
typedef struct PowerRef { int build; Power *power; } PowerRef;
typedef struct Character { PowerSet **ppPowerSets; struct Entity *entParent; int iCurBuild; } Character;
typedef struct Entity { int db_id; AccessLevel access_level; Character *pchar; PowerRef **powerDefChange; } Entity;
static int logged, accolade_switch, vendor_switch = 1, flag_granted, levels_seen[8], levels_count, g_PowerDictionary;
static int ea_size(void **array) { int n = 0; while (array && array[n]) n++; return n; }
#define eaSize(handle) ea_size((void **)*(handle))
static void **ea_push(void **array, void *item)
{
    int n = ea_size(array);
    array = realloc(array, sizeof(void *) * (n + 2));
    array[n] = item; array[n + 1] = NULL;
    return array;
}
/* the queue of power changes the server sends its client: one entry tells the client of a power */
#define eaPush(handle, item) (*(void ***)(handle) = ea_push(*(void ***)(handle), (item)))
static PowerRef *powerRef_CreateFromPower(int build, Power *power)
{
    PowerRef *made = calloc(1, sizeof(PowerRef));
    made->build = build; made->power = power;
    return made;
}
static FILE *fileGetStdout(void) { return stdout; }
int armport_accolade_powers(void) { return accolade_switch; }
int armport_power_vendor(void) { return vendor_switch; }
/* the VIP Vendor's list, as far as this harness needs it (as the real one: nothing without the vendor's switch) */
int armport_vendor_power(const char *full_name)
{
    return vendor_switch && (strstr(full_name, "prestige_Wellemental_Pet") || strstr(full_name, "Alt_Costume") || strstr(full_name, "prestige_Fairy_Pet"));
}
static const BasePowerSet inherent = { "Inherent.Inherent" }, temporary = { "Temporary_Powers.Temporary_Powers" }, primary = { "Blaster_Ranged.Fire_Blast" };
static const char *ghoul_requires[] = { "GhoulCostume", "auth>", NULL }, *promo_requires[] = { "PROMO2011A", "AUTH>", NULL };
static const char *pet_requires[] = { "Promo2012C", "auth>", NULL }, *token_requires[] = { "TokenVLightFaePet", "TokenOwned?", NULL };
static const char *alt_requires[] = { "ctcsalte", "ProductOwned?", NULL }, *loyal_requires[] = { "PowerSomething", "LoyaltyOwned?", NULL };
static const char *vip_requires[] = { "isVIP?", NULL }, *plain_requires[] = { "char>", "Level", "10", ">=", "Inherent.Inherent.Sprint", "owned?", "&&", NULL };
static const char *nodes_requires[] = { "LoyaltyNodesBought>", "9", ">=", NULL }, *tier_requires[] = { "Bronze", "loyaltytierowned?", NULL };
static const char *level_requires[] = { "Level2", "LoyaltyLevelOwned?", NULL }, *points_requires[] = { "LoyaltyPointsEarned>", "30", ">=", NULL };
static const BasePower catalogue[] = {
    { "Inherent.Inherent.Event_Ghoul", "Event_Ghoul", 1, ghoul_requires, &inherent },                    /* 0 */
    { "Inherent.Inherent.Event_Olympian", "Event_Olympian", 1, promo_requires, &inherent },              /* 1 */
    { "Inherent.Inherent.prestige_Wellemental_Pet", "prestige_Wellemental_Pet", 1, pet_requires, &inherent },   /* 2: the vendor's */
    { "Inherent.Inherent.prestige_Fairy_Pet", "prestige_Fairy_Pet", 1, token_requires, &inherent },      /* 3: the vendor's, a hero's own token */
    { "Temporary_Powers.Temporary_Powers.Alt_Costume", "Alt_Costume", 1, alt_requires, &temporary },     /* 4: the vendor's */
    { "Inherent.Inherent.Sprint", "Sprint", 1, NULL, &inherent },                                         /* 5: no condition */
    { "Inherent.Inherent.Rest", "Rest", 1, plain_requires, &inherent },                                   /* 6: asks the hero, not the account */
    { "Blaster_Ranged.Fire_Blast.Flares", "Flares", 0, vip_requires, &primary },                          /* 7: not given by itself */
    { "Inherent.Inherent.Loyal", "Loyal", 1, loyal_requires, &inherent },                                 /* 8 */
    { "Inherent.Inherent.Vip", "Vip", 1, vip_requires, &inherent },                                       /* 9 */
    { "Inherent.Inherent.Nodes", "Nodes", 1, nodes_requires, &inherent },                                 /* 10 */
    { "Inherent.Inherent.Tier", "Tier", 1, tier_requires, &inherent },                                    /* 11 */
    { "Inherent.Inherent.Level", "Level", 1, level_requires, &inherent },                                 /* 12 */
    { "Inherent.Inherent.Points", "Points", 1, points_requires, &inherent },                              /* 13 */
};
#define CATALOGUE ((int)(sizeof(catalogue) / sizeof(catalogue[0])))
static const BasePower *powerdict_GetBasePowerByFullNameEx(int *dictionary, const char *name, int flag)
{
    int i;
    (void)dictionary; (void)flag;
    for (i = 0; i < CATALOGUE; i++) if (strcmp(catalogue[i].pchFullName, name) == 0) return &catalogue[i];
    return NULL;
}
static Power *character_OwnsPower(Character *p, const BasePower *base)
{
    int i, j;
    for (i = 0; i < eaSize(&p->ppPowerSets); i++)
        for (j = 0; j < eaSize(&p->ppPowerSets[i]->ppPowers); j++)
            if (p->ppPowerSets[i]->ppPowers[j]->ppowBase == base) return p->ppPowerSets[i]->ppPowers[j];
    return NULL;
}
static PowerSet *character_BuyPowerSet(Character *p, const BasePowerSet *base)
{
    int i;
    PowerSet *made;
    for (i = 0; i < eaSize(&p->ppPowerSets); i++) if (p->ppPowerSets[i]->psetBase == base) return p->ppPowerSets[i];
    made = calloc(1, sizeof(PowerSet)); made->psetBase = base;
    p->ppPowerSets = (PowerSet **)ea_push((void **)p->ppPowerSets, made);
    return made;
}
static Power *give(Character *p, const BasePower *base)
{
    PowerSet *set = character_BuyPowerSet(p, base->psetParent);
    Power *made = calloc(1, sizeof(Power)); made->ppowBase = base;
    set->ppPowers = (Power **)ea_push((void **)set->ppPowers, made);
    return made;
}
static Power *character_BuyPower(Character *p, PowerSet *set, const BasePower *base, int unique)
{
    (void)set; (void)unique;
    levels_seen[levels_count++ & 7] = p->entParent->access_level;
    if (p->entParent->access_level == 0 && strnicmp(base->pchName, "prestige", 8) != 0 && base->ppchBuyRequires && !flag_granted)
        return NULL;                                             /* "CHEAT: Invalid power bought" */
    return give(p, base);
}
static void power_LevelFinalize(Power *power) { power->finalized = 1; }
static void character_RemoveBasePower(Character *p, const BasePower *base)
{
    int i, j, k;
    for (i = 0; i < eaSize(&p->ppPowerSets); i++)
        for (j = eaSize(&p->ppPowerSets[i]->ppPowers) - 1; j >= 0; j--)
            if (p->ppPowerSets[i]->ppPowers[j]->ppowBase == base)
                for (k = j; p->ppPowerSets[i]->ppPowers[k]; k++) p->ppPowerSets[i]->ppPowers[k] = p->ppPowerSets[i]->ppPowers[k + 1];
}
@SHARED@
@BLOCK@
static int failures;
#define CHECK(condition) do { if (!(condition)) { failures++; printf("FAIL line %d: %s\n", __LINE__, #condition); } } while (0)
static Entity *hero(int db_id)
{
    Entity *e = calloc(1, sizeof(Entity));
    e->db_id = db_id; e->pchar = calloc(1, sizeof(Character)); e->pchar->entParent = e;
    return e;
}
static int held(Entity *e) { int i, n = 0; for (i = 0; i < CATALOGUE; i++) n += character_OwnsPower(e->pchar, &catalogue[i]) != NULL; return n; }
int main(int argc, char **argv)
{
    const char *mode = argc > 1 ? argv[1] : "";
    Entity *e;
    int i;
    if (strcmp(mode, "rule") == 0)
    {
        /* which powers came with the account: given by itself, a condition that asks the account, not the vendor's */
        static const int expected[CATALOGUE] = { 1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1 };
        for (i = 0; i < CATALOGUE; i++)
        {
            printf("RULE %s %d\n", catalogue[i].pchFullName, armport_unearned_power(&catalogue[i]));
            CHECK(armport_unearned_power(&catalogue[i]) == expected[i]);
        }
        CHECK(!armport_unearned_power(NULL));
        CHECK(armport_account_requires(ghoul_requires, 2) && !armport_account_requires(ghoul_requires, 1) && !armport_account_requires(NULL, 3));
        CHECK(!armport_account_requires(plain_requires, 7) && !armport_account_requires(token_requires, 2));
        accolade_switch = 1;                                    /* the experimental option lifts the rule */
        for (i = 0; i < CATALOGUE; i++) CHECK(!armport_unearned_power(&catalogue[i]));
        accolade_switch = 0; vendor_switch = 0;                 /* without the vendor's switch the game runs its own lines */
        for (i = 0; i < CATALOGUE; i++) CHECK(!armport_unearned_power(&catalogue[i]));
        printf(failures ? "FAILED\n" : "OK rule\n");
        return failures != 0;
    }
    if (strcmp(mode, "login") == 0)
    {
        /* a hero of 14.0.21: every power of the catalogue, the account's flags gone */
        e = hero(7);
        for (i = 0; i < CATALOGUE; i++) give(e->pchar, &catalogue[i]);
        armportUnearnedLogin(e);
        for (i = 0; i < CATALOGUE; i++)
            CHECK((character_OwnsPower(e->pchar, &catalogue[i]) != NULL) == !(i == 0 || i == 1 || i >= 8));
        CHECK(held(e) == 6 && logged == 1 && levels_count == 0 && e->access_level == ACCESS_USER);
        /* the client is told to build its copy of the hero's powers again: one full redefine, as the game asks for it */
        CHECK(eaSize(&e->powerDefChange) == 1 && e->powerDefChange[0] == (PowerRef *)-1);
        armportUnearnedLogin(e);                              /* again: nothing left to take, no line, no redefine */
        CHECK(held(e) == 6 && logged == 1 && eaSize(&e->powerDefChange) == 1);
        /* a hero with none of them: nothing happens */
        e = hero(8); give(e->pchar, &catalogue[5]);
        armportUnearnedLogin(e);
        CHECK(held(e) == 1 && logged == 1 && eaSize(&e->powerDefChange) == 0);
        /* a hero with no power set at all, at its first login */
        e = hero(9);
        armportUnearnedLogin(e);
        CHECK(held(e) == 0 && logged == 1);
        /* with the experimental option nothing is taken */
        accolade_switch = 1;
        e = hero(10);
        for (i = 0; i < CATALOGUE; i++) give(e->pchar, &catalogue[i]);
        armportUnearnedLogin(e);
        CHECK(held(e) == CATALOGUE && logged == 1 && eaSize(&e->powerDefChange) == 0);
        printf(failures ? "FAILED\n" : "OK login\n");
        return failures != 0;
    }
    if (strcmp(mode, "selftest") == 0)
    {
        /* As CI plays it. With ARMPORT_UNEARNED_GIFT=1 (the session that makes the hero): the first login
           pass gives the power, the client is told, and no pass of that session takes anything. Without it
           (the next session): nothing is given, and a hero that comes with the power loses it. */
        int gift = getenv("ARMPORT_UNEARNED_GIFT") != NULL && strcmp(getenv("ARMPORT_UNEARNED_GIFT"), "1") == 0;
        int trial = getenv("ARMPORT_ACCOLADES_SELFTEST") != NULL && strcmp(getenv("ARMPORT_ACCOLADES_SELFTEST"), "1") == 0;
        gift = gift && trial;
        e = hero(7); give(e->pchar, &catalogue[5]);
        armportUnearnedLogin(e);
        CHECK(e->access_level == ACCESS_USER && held(e) == (gift ? 2 : 1));
        CHECK((character_OwnsPower(e->pchar, &catalogue[0]) != NULL) == gift && eaSize(&e->powerDefChange) == gift);
        if (gift)
            CHECK(e->powerDefChange[0]->power == character_OwnsPower(e->pchar, &catalogue[0]) && e->powerDefChange[0]->power->finalized == 1);
        printf("LEVELS %d %d\n", levels_count, levels_seen[0]);
        armportUnearnedLogin(e);                                /* the same login's second pass */
        CHECK(held(e) == (gift ? 2 : 1) && eaSize(&e->powerDefChange) == gift && e->access_level == ACCESS_USER);
        printf("LEVELS %d\n", levels_count);
        /* a hero that comes with the power and with another one that came with the account */
        e = hero(8); give(e->pchar, &catalogue[5]); give(e->pchar, &catalogue[0]); give(e->pchar, &catalogue[1]);
        armportUnearnedLogin(e);
        CHECK(held(e) == (gift ? 3 : 1) && eaSize(&e->powerDefChange) == (gift ? 0 : 1));
        CHECK(gift || e->powerDefChange[0] == (PowerRef *)-1);     /* the pass took two powers: the client builds its copy again */
        printf("LEVELS %d\n", levels_count);
        /* a hero of the local server, which gives every hero access level 9: that level is not touched */
        e = hero(9); e->access_level = ACCESS_DEBUG; give(e->pchar, &catalogue[5]);
        armportUnearnedLogin(e);
        CHECK(e->access_level == ACCESS_DEBUG && held(e) == (gift ? 2 : 1) && eaSize(&e->powerDefChange) == gift);
        printf("LEVELS %d %d\n", levels_count, levels_seen[(levels_count + 7) & 7]);
        printf(failures ? "FAILED\n" : "OK selftest\n");
        return failures != 0;
    }
    if (strcmp(mode, "selftest-experimental") == 0)
    {
        accolade_switch = 1;
        e = hero(7);
        armportUnearnedLogin(e);
        CHECK(held(e) == 0 && levels_count == 0 && eaSize(&e->powerDefChange) == 0);
        printf(failures ? "FAILED\n" : "OK selftest-experimental\n");
        return failures != 0;
    }
    if (strcmp(mode, "many") == 0)
    {
        /* more than the pass takes at one login (64): the rest goes at the next */
        static BasePower lots[100]; static char names[100][48];
        e = hero(7);
        for (i = 0; i < 100; i++)
        {
            sprintf(names[i], "Inherent.Inherent.Event_%03d", i);
            lots[i].pchFullName = names[i]; lots[i].pchName = names[i] + 18; lots[i].bAutoIssue = 1; lots[i].ppchBuyRequires = ghoul_requires; lots[i].psetParent = &inherent;
            give(e->pchar, &lots[i]);
        }
        armportUnearnedLogin(e);
        CHECK(eaSize(&e->pchar->ppPowerSets[0]->ppPowers) == 36);
        armportUnearnedLogin(e);
        CHECK(eaSize(&e->pchar->ppPowerSets[0]->ppPowers) == 0);
        printf(failures ? "FAILED\n" : "OK many\n");
        return failures != 0;
    }
    return 2;
}
"""


def shared_functions():
    """The two functions of the shared files (server patch 0005, client patch 0153) as the patch adds them."""
    text = added(PATCH.read_text())
    requires = text[text.index('int armport_account_requires(const char **terms, int count)\n{'):]
    requires = requires[:requires.index('\n}\n') + 3]
    unearned = text[text.index('extern int armport_power_vendor(void);\nextern int armport_accolade_powers(void);\n'
                               'extern int armport_account_requires(const char **terms, int count);\n'
                               'int armport_unearned_power(const BasePower *ppowBase)\n{'):]
    unearned = unearned[:unearned.index('\n}\n') + 3]
    return requires + unearned


@unittest.skipUnless(shutil.which('cc') and patched_pnpc(), 'no C compiler or no server source here')
class ThePowersThatCameWithTheAccount(unittest.TestCase):
    """14.0.22 (owner, 2026-12-29: "I do not want the costume powers", "Make sure there is nothing that
    will grant them powers again"): the rule and the login pass, compiled as the server's build
    compiles them and run against stand-ins of the engine."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix='coh-unearned-')
        root = Path(cls.folder.name)
        cls.block = unearned_block()
        (root / 'harness.c').write_text(UNEARNED_HARNESS.replace('@SHARED@', shared_functions()).replace('@BLOCK@', cls.block))
        cls.binary = root / 'harness'
        done = subprocess.run(COMPILER + ['-o', str(cls.binary), str(root / 'harness.c')], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-6000:]
        cls.warnings = done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_harness(self, mode, **environment):
        env = {key: value for key, value in os.environ.items() if not key.startswith('ARMPORT_')}
        env.update(environment, ASAN_OPTIONS='detect_leaks=0')
        return subprocess.run([str(self.binary), mode], capture_output=True, text=True, timeout=120, env=env)

    def ok(self, mode, **environment):
        done = self.run_harness(mode, **environment)
        self.assertEqual((done.returncode, [line for line in done.stdout.splitlines() if line.startswith('FAIL')]), (0, []),
                         done.stdout[-3000:] + done.stderr[-3000:])
        self.assertIn('OK ' + mode, done.stdout)
        return done.stdout

    def test_the_functions_compile_without_a_warning(self):
        self.assertEqual(self.warnings, '')
        for name in ('static int armportAccoladesSelftest(void)', 'static void armportUnearnedLogin(Entity *e)', 'static int armportUnearnedGift(void)',
                     '#define ARMPORT_UNEARNED_SELFTEST_POWER "Inherent.Inherent.Event_Ghoul"', '#define ARMPORT_UNEARNED_MOST 64'):
            self.assertIn(name, self.block)

    def test_a_power_came_with_the_account_when_the_game_gives_it_by_itself_for_something_the_account_has(self):
        out = self.ok('rule')
        said = dict(line.split()[1:] for line in out.splitlines() if line.startswith('RULE '))
        self.assertEqual(sorted(name for name, value in said.items() if value == '1'),
                         ['Inherent.Inherent.Event_Ghoul', 'Inherent.Inherent.Event_Olympian', 'Inherent.Inherent.Level', 'Inherent.Inherent.Loyal',
                          'Inherent.Inherent.Nodes', 'Inherent.Inherent.Points', 'Inherent.Inherent.Tier', 'Inherent.Inherent.Vip'])
        # The operands are the account's own functions of the game's evaluator, every one of them and no other.
        self.assertIn('{ "auth>", "ProductOwned?", "LoyaltyOwned?", "LoyaltyTierOwned?", "LoyaltyLevelOwned?", "LoyaltyNodesBought>", '
                      '"LoyaltyPointsEarned>", "isVIP?" };', shared_functions())
        self.assertEqual(list(contract.ACCOUNT_OPERANDS), re.findall(r'"([^"]+)"', shared_functions()[shared_functions().index('operands[] = {'):shared_functions().index('};')]))
        evaluator = ROOT / 'upstream/ouroboros/Common/entity/character_eval.c'
        if evaluator.is_file():
            text = evaluator.read_text(errors='replace')
            registered = dict(re.findall(r'eval_RegisterFunc\(pContext, "([^"]+)",\s*(\w+),', text))
            self.assertEqual(len(registered), 70)
            self.assertEqual({name: registered.get(name) for name in contract.ACCOUNT_OPERANDS},
                             {'auth>': 'chareval_AuthFetch', 'ProductOwned?': 'chareval_ProductOwned', 'LoyaltyOwned?': 'chareval_LoyaltyOwned',
                              'LoyaltyTierOwned?': 'chareval_LoyaltyTierOwned', 'LoyaltyLevelOwned?': 'chareval_LoyaltyLevelOwned',
                              'LoyaltyNodesBought>': 'chareval_LoyaltyNodesBought', 'LoyaltyPointsEarned>': 'chareval_LoyaltyPointsEarned',
                              'isVIP?': 'chareval_IsVIP'})
            # The evaluator's other words about an account do not say what it owns: how many of a
            # consumable it bought or has left, whether the store sells a product, whether the account
            # server answered. No power the game gives by itself asks any of them (TheGameData below).
            about = sorted(name for name in registered if re.search(r'(?i)auth|product|loyalty|vip|cert|voucher|account|reactivation', name))
            self.assertEqual(about, sorted(contract.ACCOUNT_OPERANDS + contract.OTHER_ACCOUNT_WORDS))

    def test_a_hero_loses_each_one_it_holds_and_keeps_the_rest(self):
        out = self.ok('login')
        self.assertEqual([line for line in out.splitlines() if line.startswith('ARMPORT_UNEARNED_V1')],
                         ['ARMPORT_UNEARNED_V1 removed db_id=7 powers=8 first=Inherent.Inherent.Event_Ghoul'])
        self.ok('many')

    def test_after_a_login_pass_took_powers_the_client_builds_its_copy_again(self):
        # A login sends the hero's powers in full twice and the pass runs between the two; the game writes a
        # full update without a set's empty slots, so the client's slots above a removed power would differ
        # from the server's until the hero's next zone, and the queued "removed" entries would take other
        # powers from the client's copy. The game's own answer after it changes a hero's powers: a full redefine.
        self.assertIn('static void armportPowersRedefine(Entity *e)\n{\n    if (e && e->pchar)\n'
                      '        eaPush(&e->powerDefChange, (void *)-1);\n}\n', self.block)
        whole = patched_pnpc()
        self.assertEqual(whole.count('armportPowersRedefine(e);'), 2)
        # ... after the pass that takes the powers that came with the account, when it took any ...
        self.assertIn('    for (i = 0; i < count; i++)\n        character_RemoveBasePower(e->pchar, found[i]);\n    if (count)\n    {\n'
                      '        armportPowersRedefine(e);\n', whole)
        # ... and after the vendor's removal at a login (the first one, and the one more of 14.0.22), when it took any.
        self.assertIn('    for (i = 0; i < ARMPORT_VENDOR_COUNT; i++)\n        if (armportVendorHas(e, i)) { armportVendorGiveBack(e, i); removed++; }\n'
                      '    if (removed)\n        armportPowersRedefine(e);\n    if (token)\n', whole)
        # Not where a player gives a power back at the vendor in the world: there the client's slots are the server's.
        give_back = whole[whole.index('static void armportVendorGiveBack(Entity *e, int index)'):whole.index('// 14.0.22: after a login pass took powers from a hero.')]
        self.assertNotIn('powerDefChange', give_back)
        self.assertEqual(whole.count('(void *)-1'), 1)
        stock = ROOT / 'upstream/ouroboros'
        if (stock / 'Common/entity/character_net.c').is_file():
            sends = (stock / 'Common/entity/character_net.c').read_text(errors='replace')
            self.assertIn("However, we don't send the NULLs, so the client ends up with an array without them.", sends)
            self.assertRegex(sends, r'if\(ppow\)\s*\{\s*basepower_Send\(pak, ppow->ppowOriginal\);')
            # The game asks for the redefine in the same words: after a command changed a hero's powers, and at a login.
            for name, count in (('MapServer/src/cmdparse/cmdservercsr.c', 5), ('MapServer/src/gameSys/DayJob.c', 1)):
                self.assertGreaterEqual((stock / name).read_text(errors='replace').count('powerDefChange, (void *)-1);'), count, name)
            # The client then destroys its power sets and sets each power at the slot the server names.
            receive = (stock / 'Common/entity/PowerInfo.c').read_text(errors='replace')
            self.assertIn('ppow = powerset_SetNewPowerAt(e->pchar->ppBuildPowerSets[ppowRef.buildNum][ppowRef.powerSet], ppowBase, ppowRef.power, NULL, uniqueID, NULL);', receive)
            self.assertIn('if(e->powerDefChange[i]==(void *)-1)', receive)
            # Two full updates at a login: while the client waits for the entities, and when it enters the game.
            tick = (stock / 'MapServer/src/svr/svr_tick.c').read_text(errors='replace')
            self.assertIn('entSendUpdate( link, clientGetViewedEntity(client), client->controls.repredict, client->ready!=CLIENTSTATE_IN_GAME, netSendIterationNumber);', tick)
            # The pass runs in the answer to the client's own request, sent when it receives its hero.
            self.assertIn('        commGetAccountServerInventory();        // request update to account inventory', (stock / 'Game/src/entity/entrecv.c').read_text(errors='replace'))

    def test_ci_gives_one_in_the_session_that_makes_the_hero_and_the_next_sessions_pass_takes_it(self):
        import character_zoning as zoning
        ghoul = 'Inherent.Inherent.Event_Ghoul'
        # The session that makes the hero: the trial's switch and the gift's.
        out = self.ok('selftest', ARMPORT_ACCOLADES_SELFTEST='1', ARMPORT_UNEARNED_GIFT='1')
        self.assertEqual([line for line in out.splitlines() if line.startswith('ARMPORT_UNEARNED_V1')],
                         ['ARMPORT_UNEARNED_V1 selftest db_id=7 power=%s known=1 owned=0 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 gift db_id=7 power=%s owned=1 given=1' % ghoul,
                          # the same login's second pass: held, not given again, and nothing taken
                          'ARMPORT_UNEARNED_V1 selftest db_id=7 power=%s known=1 owned=1 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 gift db_id=7 power=%s owned=1 given=0' % ghoul,
                          # nor from a hero that comes with such powers
                          'ARMPORT_UNEARNED_V1 selftest db_id=8 power=%s known=1 owned=1 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 gift db_id=8 power=%s owned=1 given=0' % ghoul,
                          'ARMPORT_UNEARNED_V1 selftest db_id=9 power=%s known=1 owned=0 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 gift db_id=9 power=%s owned=1 given=1' % ghoul])
        # A hero without an access level: its one purchase was made with the level raised (the engine refuses
        # it otherwise), and the level is back. A hero of the local server (level 9): bought at its own level.
        self.assertEqual([line for line in out.splitlines() if line.startswith('LEVELS')], ['LEVELS 1 1', 'LEVELS 1', 'LEVELS 1', 'LEVELS 2 9'])
        read = zoning.solo_play_lines(bytearray(out.encode()))
        self.assertEqual((read['unearned_gifts'], read['unearned_gifts_given'], read['unearned_gifts_last'][0], read['unearned_removals'],
                          read['unearned_selftests_after']),
                         (4, 2, {'db_id': 7, 'power': ghoul, 'owned': True, 'given': True}, 0, []))
        # The next session, without the gift: nothing is given, and the hero that comes with the powers loses them.
        out = self.ok('selftest', ARMPORT_ACCOLADES_SELFTEST='1')
        self.assertEqual([line for line in out.splitlines() if line.startswith('ARMPORT_UNEARNED_V1')],
                         ['ARMPORT_UNEARNED_V1 selftest db_id=7 power=%s known=1 owned=0 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 after db_id=7 owned=0',
                          'ARMPORT_UNEARNED_V1 selftest db_id=7 power=%s known=1 owned=0 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 after db_id=7 owned=0',
                          'ARMPORT_UNEARNED_V1 selftest db_id=8 power=%s known=1 owned=1 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 removed db_id=8 powers=2 first=%s' % ghoul,
                          'ARMPORT_UNEARNED_V1 after db_id=8 owned=0',
                          'ARMPORT_UNEARNED_V1 selftest db_id=9 power=%s known=1 owned=0 unearned=1' % ghoul,
                          'ARMPORT_UNEARNED_V1 after db_id=9 owned=0'])
        self.assertEqual([line for line in out.splitlines() if line.startswith('LEVELS')], ['LEVELS 0 0', 'LEVELS 0', 'LEVELS 0', 'LEVELS 0 0'])
        read = zoning.solo_play_lines(bytearray(out.encode()))
        self.assertEqual((read['unearned_removals'], read['unearned_powers_removed'], read['unearned_gifts'], read['unearned_gifts_given'], read['unearned_gifts_last']),
                         (1, 2, 0, 0, []))
        self.assertTrue(all(test['known'] and test['unearned'] for test in read['unearned_selftests']))
        self.assertEqual([test['owned'] for test in read['unearned_selftests']], [False, False, True, False])
        self.assertFalse(any(row['owned'] for row in read['unearned_selftests_after']))
        self.assertEqual(read['unearned_removals_last'][0], {'db_id': 8, 'powers': 2, 'first': ghoul})
        # Without the trial's switch nothing is said and nothing is given, whatever the gift's switch says:
        # only the pass itself, which takes what the hero came with (as on a device).
        for environment in ({}, {'ARMPORT_ACCOLADES_SELFTEST': '0'}, {'ARMPORT_ACCOLADES_SELFTEST': '11'}, {'ARMPORT_UNEARNED_GIFT': '1'},
                            {'ARMPORT_ACCOLADES_SELFTEST': 'yes', 'ARMPORT_UNEARNED_GIFT': '1'}):
            done = self.run_harness('selftest', **environment)
            self.assertEqual([line for line in done.stdout.splitlines() if line.startswith('ARMPORT_UNEARNED_V1')],
                             ['ARMPORT_UNEARNED_V1 removed db_id=8 powers=2 first=%s' % ghoul], environment)
            self.assertIn('OK selftest', done.stdout, environment)
        # A gift's switch that is not exactly "1" gives nothing.
        for value in ('0', '11', 'yes', ''):
            done = self.run_harness('selftest', ARMPORT_ACCOLADES_SELFTEST='1', ARMPORT_UNEARNED_GIFT=value)
            self.assertNotIn('ARMPORT_UNEARNED_V1 gift', done.stdout, value)
            self.assertIn('OK selftest', done.stdout, value)
        # The gift is given as the game gives a power by itself, the client is told of it, and the function
        # leaves before the pass: nothing is taken in the session that gives.
        gift = self.block[self.block.index('        if (tried && armportUnearnedGift())\n'):]
        gift = gift[:gift.index('    sets = eaSize(&e->pchar->ppPowerSets);')]
        self.assertIn('                    power_LevelFinalize(ppow);\n'
                      '                    eaPush(&e->powerDefChange, powerRef_CreateFromPower(e->pchar->iCurBuild, ppow));\n', gift)
        self.assertIn('            return;        // nothing is taken in the session that gives\n', gift)
        self.assertNotIn('character_RemoveBasePower', gift)
        stock = ROOT / 'upstream/ouroboros'
        if (stock / 'Common/entity/character_base.c').is_file():       # the game's own automatic grant, in the same words
            self.assertRegex((stock / 'Common/entity/character_base.c').read_text(errors='replace'),
                             r'ppow = character_BuyPower\(p, pset, ppowBase, 0\);\s*if\(ppow\)\s*\{\s*power_LevelFinalize\(ppow\);\s*#if SERVER\s*'
                             r'eaPush\(&p->entParent->powerDefChange, powerRef_CreateFromPower\(p->iCurBuild, ppow\)\);')
        # Three callers, each before the accolades' pass.
        whole = patched_pnpc()
        self.assertEqual(whole.count('armportUnearnedLogin(e);'), 3)
        out = self.ok('selftest-experimental', ARMPORT_ACCOLADES_SELFTEST='1', ARMPORT_UNEARNED_GIFT='1')
        self.assertNotIn('ARMPORT_UNEARNED_V1', out)

    def test_the_game_gives_none_by_itself_or_by_a_reward_table_and_the_pass_runs_at_every_login(self):
        parts = sections(PATCH.read_text())
        base = parts[producer.CHARACTER_BASE]
        self.assertIn('                     && !armport_vendor_power(ppowBase->pchFullName)\n'
                      '+                    && !armport_unearned_power(ppowBase)\n'
                      '                     && character_IsAllowedToHavePower(p, ppowBase))', base)
        self.assertIn('     if (armport_vendor_power(ppowBase->pchFullName) && !armport_vendor_granting)\n         return NULL;\n'
                      '+    // ArmPort 14.0.22: nor is a power that asks the account for something given by a reward table.\n'
                      '+    if (armport_unearned_power(ppowBase))\n+        return NULL;\n', base)
        self.assertEqual([line for line in base.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        # Only with the vendor's switch, which every session of the Fast server has and the game client with it:
        # without it the function is 0 and the game's own lines run.
        self.assertIn('    return ppowBase && ppowBase->bAutoIssue && ppowBase->ppchBuyRequires && armport_power_vendor() && !armport_accolade_powers()\n'
                      '        && !armport_vendor_power(ppowBase->pchFullName)\n'
                      '        && armport_account_requires(ppowBase->ppchBuyRequires, eaSize(&ppowBase->ppchBuyRequires));', added(base))
        client = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("        environment['ARMPORT_POWER_VENDOR'] = '1'\n", client)
        self.assertNotIn('ARMPORT_ACCOLADE_POWERS', client)
        self.assertIn('    if (!armport_power_vendor() || !e || !e->pchar || !e->pl || ENTTYPE(e) != ENTTYPE_PLAYER)\n        return;', patched_pnpc())
        # The engine marks every power of the Inherent category as given by itself, and its purchase
        # asks a player's condition unless the name begins with "prestige" (why the self-test raises the level).
        stock = ROOT / 'upstream/ouroboros/Common/entity'
        if (stock / 'powers_load.c').is_file():
            self.assertRegex((stock / 'powers_load.c').read_text(errors='replace'),
                             r'if\(stricmp\(pcat->pchName, "Inherent"\)==0\)\s*\{\s*ppow->bFree = true;\s*ppow->bAutoIssue = true;')
            self.assertRegex((stock / 'character_base.c').read_text(errors='replace'),
                             r'p->entParent->access_level == 0 &&\s*\(strnicmp\(ppowBase->pchName, "prestige", 8\) != 0\) &&[^\n]*\n\s*'
                             r'!character_IsAllowedToHavePowerHypothetically\(p, ppowBase\)\)')
        self.assertIn('                if (kept == ACCESS_USER)\n                    e->access_level = ACCESS_VENDORS;\n'
                      '                pset = character_BuyPowerSet(e->pchar, tried->psetParent);\n'
                      '                ppow = pset ? character_BuyPower(e->pchar, pset, tried, 0) : NULL;\n                e->access_level = kept;\n', self.block)
        # Image of the Well Pet is the vendor's: in the list both sides ask and in the vendor's table of pets.
        self.assertIn('+    "Inherent.Inherent.prestige_Wellemental_Pet",', parts[producer.ACCOUNTDATA])
        self.assertIn('+    { 2, "Inherent.Inherent.prestige_Wellemental_Pet" },', parts[producer.PNPC])
        whole, account = patched_pnpc(), patched_file(producer.ACCOUNTDATA)
        table = whole[whole.index('armport_vendor_powers[] = {'):]
        table = re.findall(r'\{ ([0-4]), "([^"]+)" \}', table[:table.index('};')])
        names = account[account.index('static const char *const armport_vendor_power_names[] = {'):]
        names = re.findall(r'(?m)^\s*"([^"]+)"', names[:names.index('};')])
        self.assertEqual((len(table), len(names), sorted(name for _, name in table)), (contract.VENDOR_POWERS, contract.VENDOR_POWERS, sorted(names)))
        self.assertEqual([sum(1 for kind, _ in table if int(kind) == index) for index in range(5)], [40, 22, 29, 9, 10])


# 14.0.22: the respawn wait. The patch's own functions and the two functions of the game that ask
# them (EncounterStartAuto and EncounterCheckCleanup, whole, as the server's build compiles them),
# against stand-ins of what they use.
RESPAWN_HARNESS = r"""
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned int U32;
typedef float F32;
typedef F32 Vec3[3];
typedef Vec3 Mat4[4];
typedef struct Entity { Mat4 mat; } Entity;
typedef enum EGState { EG_ASLEEP, EG_AWAKE, EG_WORKING, EG_INACTIVE, EG_ACTIVE, EG_COMPLETED, EG_OFF } EGState;
typedef struct SpawnDef { int deprecated, respawnTimer, flags; const char *createOnObjectiveComplete; } SpawnDef;
typedef struct EncounterActiveInfo { Entity **ents; const SpawnDef *spawndef; long long whokilledme; } EncounterActiveInfo;
typedef struct EncounterGroup
{
    EGState state;
    EncounterActiveInfo *active;
    Mat4 mat;
    const SpawnDef *missionspawn;
    F32 time_start, time_duration;
    U32 respawnTime;
    U32 armportDefeatedAt;
    unsigned int manualspawn : 1, noautoclean : 1, singleuse : 1, hasautospawn : 1, conquered : 1, autostart : 1;
} EncounterGroup;
static struct { int size; EncounterGroup **storage; } g_encountergroups;
static struct { F32 time; } server_visible_state;
static int city = 1, few, cleanups, spawns, flushes;
static U32 clock_seconds = 800000000u;
static Vec3 player = { 0, 0, 0 };
static int players = 1;
#define EM_RESPAWN (city)
#define EM_IGNOREEVENTS 0
#define SPAWNDEF_MISSIONRESPAWN 1
#define EG_PLAYER_RADIUS 200
#define EG_MAX_SPAWN_RADIUS 300
#define EG_PLAYER_VELPREDICT 1
#define ENTMAT(e) ((e)->mat)
static int ea_size(void **array) { int n = 0; while (array && array[n]) n++; return n; }
#define eaSize(handle) ea_size((void **)*(handle))
static U32 timerSecondsSince2000(void) { return clock_seconds; }
void armportConsoleFlush(void) { flushes++; fflush(stdout); }
static int EncounterHasAutostart(EncounterGroup *group) { return group->autostart; }
static int EncounterNeedAutostart(EncounterGroup *group) { return group->autostart; }
static int TooFewCritters(int subtract) { (void)subtract; return few; }
static int saUtilPlayerWithinDistance(Mat4 mat, F32 distance, void *nearest, int predict)
{
    F32 x = mat[3][0] - player[0], y = mat[3][1] - player[1], z = mat[3][2] - player[2];
    (void)nearest; (void)predict;
    return players && x * x + y * y + z * z <= distance * distance;
}
static void EncounterCleanup(EncounterGroup *group)
{
    cleanups++;
    group->state = EG_ASLEEP;
    group->noautoclean = 0;
    free(group->active); group->active = NULL;
}
static int EncounterNewSpawnDef(EncounterGroup *group, const SpawnDef *def, const char *name)
{
    static const SpawnDef plain = { 0, -1, 0, NULL };
    (void)def; (void)name;
    group->active = calloc(1, sizeof(EncounterActiveInfo)); group->active->spawndef = &plain;
    return 1;
}
static void EncounterSpawn(EncounterGroup *group) { spawns++; group->state = EG_WORKING; }
@HELPERS@
@GAME@
static int failures;
#define CHECK(condition) do { if (!(condition)) { failures++; printf("FAIL line %d: %s\n", __LINE__, #condition); } } while (0)
static EncounterGroup *groups[8];
static EncounterGroup *group_at(int index, F32 x)
{
    EncounterGroup *group = calloc(1, sizeof(EncounterGroup));
    group->mat[3][0] = x; group->time_duration = 24;
    groups[index] = group;
    if (g_encountergroups.size <= index) g_encountergroups.size = index + 1;
    g_encountergroups.storage = groups;
    return group;
}
/* as EncounterComplete leaves a group, then EncounterClose once its bodies are gone. killer: who struck down the
   group's last enemy (EncounterEntDied), 0 when no enemy of the group fell to an attack */
static void complete(EncounterGroup *group, const SpawnDef *def, int success, long long killer)
{
    if (!group->active) { group->active = calloc(1, sizeof(EncounterActiveInfo)); group->active->spawndef = def; }
    if (killer) group->active->whokilledme = killer;
    group->state = EG_COMPLETED;
    group->respawnTime = (def && def->respawnTimer != -1) ? clock_seconds + (U32)def->respawnTimer : 0;
    group->conquered = 1;
    armportRespawnDefeated(group, success);
}
static void defeat(EncounterGroup *group, const SpawnDef *def) { complete(group, def, 1, 77); }
static void close_group(EncounterGroup *group) { group->state = EG_OFF; group->conquered = 1; free(group->active); group->active = NULL; }
static void all_checks(void) { EncounterCheckCleanup(0, 1); EncounterStartAuto(0, 1); }
int main(int argc, char **argv)
{
    static const SpawnDef plain = { 0, -1, 0, NULL }, timed = { 0, 20, 0, NULL };
    const char *mode = argc > 1 ? argv[1] : "";
    EncounterGroup *far_group, *timer_group, *alive, *empty, *auto_group, *failed, *bystanders;
    int i;
    if (strcmp(mode, "value") == 0)
    {
        printf("WAIT %d\n", armport_respawn_wait());
        return 0;
    }
    if (strcmp(mode, "street") == 0)
    {
        int wait = armport_respawn_wait();
        far_group = group_at(0, 5000);          /* defeated, the hero walked away */
        timer_group = group_at(1, 5100);        /* a definition with its own timer of 20 seconds */
        alive = group_at(2, 5200);              /* left alive: working, nobody near */
        empty = group_at(3, 5300);              /* rolled empty: off, never defeated */
        auto_group = group_at(4, 5400);         /* an auto-start group (a police drone) */
        failed = group_at(5, 5500);             /* only failed: its victim fell, its enemies stand; its own timer */
        bystanders = group_at(6, 5600);         /* nobody to fight: the game completes it "with success" the moment it stands */
        auto_group->autostart = 1; auto_group->hasautospawn = 1;
        alive->state = EG_WORKING; alive->active = calloc(1, sizeof(EncounterActiveInfo)); alive->active->spawndef = &plain;
        empty->state = EG_OFF; empty->conquered = 1;
        defeat(far_group, &plain); close_group(far_group);
        defeat(timer_group, &timed);
        defeat(auto_group, &plain); close_group(auto_group);
        complete(failed, &timed, 0, 0);
        CHECK(failed->armportDefeatedAt == 0 && failed->respawnTime == clock_seconds + 20 && !armportRespawnHeld(failed));
        complete(bystanders, &timed, 1, 0);
        CHECK(bystanders->armportDefeatedAt == 0 && bystanders->respawnTime == clock_seconds + 20 && !armportRespawnHeld(bystanders));
        printf("DEFEATED wait=%d held=%d timer_at=%u\n", wait, armportRespawnHeld(far_group), timer_group->respawnTime - clock_seconds);
        /* the game's own checks, right away and for the whole wait: the two defeated groups stay as they are */
        for (i = 0; i <= (wait ? wait - 1 : 0); i += wait > 60 ? 37 : 1)
        {
            clock_seconds = 800000000u + (U32)i;
            few = (i / 37) % 2;                 /* and with the zone below its minimum of critters, every other time */
            all_checks();
            if (wait)
                CHECK(far_group->state == EG_OFF && timer_group->state == EG_COMPLETED && timer_group->respawnTime >= 800000000u + (U32)wait);
        }
        few = 0;
        printf("DURING far=%d timer=%d alive=%d empty=%d auto=%d failed=%d bystanders=%d cleanups=%d\n", far_group->state, timer_group->state,
               alive->state, empty->state, auto_group->state, failed->state, bystanders->state, cleanups);
        /* a failure after the success (the game sets the group's own timer again, 20 seconds from now)
           does not start the wait again and does not end it early */
        clock_seconds = 800000000u + (U32)(wait > 100 ? 100 : 0);
        complete(timer_group, &timed, 0, 0);
        CHECK(!wait || (timer_group->armportDefeatedAt == 800000000u && timer_group->respawnTime == 800000000u + (U32)wait));
        CHECK(wait || timer_group->respawnTime == clock_seconds + 20);
        /* the wait is over */
        clock_seconds = 800000000u + (U32)wait;
        CHECK(!armportRespawnHeld(far_group) && !armportRespawnHeld(timer_group));
        all_checks();
        printf("AFTER far=%d timer=%d cleanups=%d\n", far_group->state, timer_group->state, cleanups);
        /* a hero standing next to a closed group keeps it closed, as before */
        player[0] = 5000; close_group(far_group); far_group->armportDefeatedAt = 0;
        all_checks();
        CHECK(far_group->state == EG_OFF);
        /* defeated again: a new wait from that moment; and a success after a failure counts from the success */
        far_group->state = EG_WORKING; defeat(far_group, &plain);
        CHECK(!wait || (far_group->armportDefeatedAt == clock_seconds && armportRespawnHeld(far_group)));
        failed = group_at(5, 5500); complete(failed, &timed, 0, 0); clock_seconds += 50; complete(failed, &timed, 1, 77);
        CHECK(!wait || (failed->armportDefeatedAt == clock_seconds && failed->respawnTime == clock_seconds + (U32)wait && armportRespawnHeld(failed)));
        printf(failures ? "FAILED\n" : "OK street\n");
        return failures != 0;
    }
    if (strcmp(mode, "mission") == 0)
    {
        /* not a city zone: nothing is marked and nothing is held */
        city = 0;
        far_group = group_at(0, 5000);
        defeat(far_group, &timed);
        CHECK(far_group->armportDefeatedAt == 0 && far_group->respawnTime == clock_seconds + 20 && !armportRespawnHeld(far_group));
        far_group->armportDefeatedAt = clock_seconds;
        CHECK(!armportRespawnHeld(far_group));
        for (i = 0; i < 4000; i++) { processtick++; armportRespawnTick(); }
        printf(failures ? "FAILED\n" : "OK mission\n");
        return failures != 0;
    }
    if (strcmp(mode, "tick") == 0)
    {
        /* a zone server's life: the announcement, the self-test at tick 30, the count of held groups */
        int wait = armport_respawn_wait();
        group_at(0, 100);                       /* next to the hero: never chosen */
        far_group = group_at(1, 5000);
        timer_group = group_at(2, 6000);
        group_at(3, 7000);
        for (i = 1; i <= 5400; i++)
        {
            processtick++;
            if (i == 1000) { far_group->state = EG_WORKING; defeat(far_group, &plain); close_group(far_group); defeat(timer_group, &timed); }
            if (i == 2000) clock_seconds += (U32)(wait > 5 ? wait - 5 : 0);
            if (i == 4000) clock_seconds += 10;
            armportRespawnTick();
        }
        CHECK(groups[1]->state == EG_OFF && groups[3]->state == EG_ASLEEP && !groups[3]->conquered && groups[3]->armportDefeatedAt == 0);
        printf("FLUSHES %d\n", flushes);
        printf(failures ? "FAILED\n" : "OK tick\n");
        return failures != 0;
    }
    if (strcmp(mode, "tick-nobody-far") == 0)
    {
        group_at(0, 100); group_at(1, 150);
        for (i = 1; i <= 400; i++) { processtick++; armportRespawnTick(); }
        printf("OK tick-nobody-far\n");
        return 0;
    }
    return 2;
}
"""


@unittest.skipUnless(shutil.which('cc') and patched_file(producer.ENCOUNTER), 'no C compiler or no server source here')
class TheRespawnWait(unittest.TestCase):
    """14.0.22 (owner, 2026-12-29: "respawn on all enemies seems very short ... ideally we set it at 10
    minutes or more")."""
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory(prefix='coh-respawn-')
        root = Path(cls.folder.name)
        cls.helpers, cls.game = respawn_blocks()
        (root / 'harness.c').write_text(RESPAWN_HARNESS.replace('@HELPERS@', cls.helpers).replace('@GAME@', cls.game))
        cls.binary = root / 'harness'
        done = subprocess.run(COMPILER + ['-o', str(cls.binary), str(root / 'harness.c')], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr[-6000:]
        cls.warnings = done.stderr

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_harness(self, mode, **environment):
        env = {key: value for key, value in os.environ.items() if not key.startswith('ARMPORT_')}
        env.update(environment, ASAN_OPTIONS='detect_leaks=0')
        return subprocess.run([str(self.binary), mode], capture_output=True, text=True, timeout=120, env=env)

    def ok(self, mode, **environment):
        done = self.run_harness(mode, **environment)
        self.assertEqual((done.returncode, [line for line in done.stdout.splitlines() if line.startswith('FAIL')]), (0, []),
                         done.stdout[-3000:] + done.stderr[-3000:])
        self.assertIn('OK ' + mode, done.stdout)
        return done.stdout.splitlines()

    def test_the_games_two_functions_are_whole_and_compile_without_a_warning(self):
        self.assertEqual(self.warnings, '')
        for name in ('static void EncounterStartAuto(int startindex, int increment)', 'static void EncounterCheckCleanup(int startindex, int increment)',
                     'static int processtick = 0;', 'static void armportRespawnSelftest(int wait)', 'static void armportRespawnTick(void)'):
            self.assertIn(name, self.game)
        for name in ('static int armport_respawn_wait(void)', 'static int armportRespawnHeld(EncounterGroup* group)',
                     'static void armportRespawnDefeated(EncounterGroup* group, int success)'):
            self.assertIn(name, self.helpers)

    def test_the_value_is_a_number_of_seconds_and_anything_else_is_off(self):
        for value, seconds in (('600', 600), ('1', 1), ('86400', 86400), ('900', 900), ('0600', 600),
                               ('0', 0), ('', 0), ('86401', 0), ('1234567', 0), ('600x', 0), ('-5', 0), (' 600', 0), ('yes', 0), ('6e2', 0)):
            done = self.run_harness('value', ARMPORT_RESPAWN_WAIT=value)
            self.assertEqual(done.stdout.split(), ['WAIT', str(seconds)], value)
        self.assertEqual(self.run_harness('value').stdout.split(), ['WAIT', '0'])

    def test_a_defeated_group_stays_away_for_the_wait_and_the_games_rules_go_on_after_it(self):
        lines = self.ok('street', ARMPORT_RESPAWN_WAIT='600')
        # Marked at the defeat; its own timer of 20 seconds is the wait now. For ten minutes the game's
        # checks (also with the zone below its minimum of critters) leave both as they are: closed (6),
        # completed (5). A group left alive (2) is put to sleep and one that rolled empty (6) is made
        # ready as before (0), and an auto-start group is not held.
        self.assertEqual(lines[0], 'DEFEATED wait=600 held=1 timer_at=600')
        # ... and a group that only failed (enemies standing), or one of bystanders that the game completed
        # "with success" without a fight, is cleaned as before once the hero has left (0).
        self.assertRegex(lines[1], r'^DURING far=6 timer=5 alive=0 empty=0 auto=[02] failed=0 bystanders=0 cleanups=\d+$')
        # Once it is over the game's own check makes the closed one ready and cleans the completed one.
        self.assertRegex(lines[2], r'^AFTER far=0 timer=0 cleanups=\d+$')
        self.assertEqual(lines[-1], 'OK street')

    def test_without_the_switch_the_game_runs_its_own_lines(self):
        for environment in ({}, {'ARMPORT_RESPAWN_WAIT': '0'}, {'ARMPORT_RESPAWN_WAIT': 'ten'}):
            lines = self.ok('street', **environment)
            self.assertEqual(lines[0], 'DEFEATED wait=0 held=0 timer_at=20', environment)
            # The first check wakes the closed group and cleans the completed one, as the game always did.
            self.assertRegex(lines[1], r'^DURING far=0 timer=0 alive=0 empty=0 auto=[02] failed=0 bystanders=0 cleanups=\d+$')
        # ... and a map that is not a city zone is not touched with the switch on (it says so, once).
        self.assertEqual(self.ok('mission', ARMPORT_RESPAWN_WAIT='600'), ['ARMPORT_RESPAWN_V1 wait=600 groups=1 city=0', 'OK mission'])
        self.assertEqual(self.ok('mission'), ['OK mission'])

    def test_a_zone_server_says_its_wait_tries_it_on_one_group_and_counts_what_it_holds(self):
        import character_zoning as zoning
        lines = self.ok('tick', ARMPORT_RESPAWN_WAIT='600', ARMPORT_RESPAWN_SELFTEST='1')
        said = [line for line in lines if line.startswith('ARMPORT_RESPAWN_V1')]
        self.assertEqual(said, ['ARMPORT_RESPAWN_V1 wait=600 groups=4 city=1',
                                'ARMPORT_RESPAWN_V1 selftest wait=600 group=1 held=1 released=1',
                                'ARMPORT_RESPAWN_V1 held=2 wait=600', 'ARMPORT_RESPAWN_V1 held=0 wait=600'])
        self.assertIn('FLUSHES 4', lines)
        read = zoning.solo_play_lines(bytearray('\n'.join(lines).encode() + b'\n'))
        self.assertEqual((read['respawn_wait_seconds'], read['respawn_groups'], read['respawn_city_rules'], read['respawn_held_last'],
                          read['respawn_held_most']), (600, 4, True, 0, 2))
        self.assertEqual(read['respawn_selftests'], [{'wait': 600, 'group': 1, 'held': True, 'released': True}])
        # Without the self-test's switch: no trial. Without the wait: not one line, whatever the other says.
        said = [line for line in self.ok('tick', ARMPORT_RESPAWN_WAIT='600') if line.startswith('ARMPORT_RESPAWN_V1')]
        self.assertEqual(said, ['ARMPORT_RESPAWN_V1 wait=600 groups=4 city=1', 'ARMPORT_RESPAWN_V1 held=2 wait=600', 'ARMPORT_RESPAWN_V1 held=0 wait=600'])
        for environment in ({}, {'ARMPORT_RESPAWN_SELFTEST': '1'}, {'ARMPORT_RESPAWN_WAIT': '0', 'ARMPORT_RESPAWN_SELFTEST': '1'}):
            self.assertEqual([line for line in self.run_harness('tick', **environment).stdout.splitlines() if line.startswith('ARMPORT')], [], environment)
        # No sleeping group far from the hero: the trial says so and changes nothing.
        lines = self.ok('tick-nobody-far', ARMPORT_RESPAWN_WAIT='600', ARMPORT_RESPAWN_SELFTEST='1')
        self.assertIn('ARMPORT_RESPAWN_V1 selftest wait=600 group=-1 held=0 released=0', lines)
        self.assertEqual(zoning.solo_play_lines(bytearray('\n'.join(lines).encode() + b'\n'))['respawn_selftests'],
                         [{'wait': 600, 'group': -1, 'held': False, 'released': False}])
        # A mission map says its wait and that the city rules are off, and nothing else.
        said = [line for line in self.run_harness('mission', ARMPORT_RESPAWN_WAIT='600', ARMPORT_RESPAWN_SELFTEST='1').stdout.splitlines()
                if line.startswith('ARMPORT')]
        self.assertEqual(said, ['ARMPORT_RESPAWN_V1 wait=600 groups=1 city=0'])

    def test_the_wait_starts_where_the_game_completes_a_group_and_is_asked_where_it_makes_one_ready(self):
        part = sections(PATCH.read_text())[producer.ENCOUNTER]
        self.assertEqual([line for line in part.splitlines() if line.startswith('-') and not line.startswith('---')], [])
        self.assertIn('     group->conquered = 1;\n+    armportRespawnDefeated(group, success);    // ArmPort 14.0.22: the respawn wait starts here\n'
                      '     EncounterDebug("Encounter complete");', part)
        self.assertIn('     //MW per mark I added hasautospawn to the things that prevent autoclean up based on player proximity\n'
                      '+        // ArmPort 14.0.22: a defeated group is not made ready again before its wait is over.\n'
                      '+        if (armportRespawnHeld(group))\n+            continue;\n', part)
        self.assertIn('+        if (group->state == EG_OFF && !EncounterHasAutostart(group) && armportRespawnHeld(group))\n+            continue;\n'
                      '         // Handle Auto Start Spawns that don\'t need a radius check', part)
        self.assertIn('     processtick++;\n+    armportRespawnTick();', part)
        # A copy of a group (a mission's placement, a script's) starts without its original's mark, and a new group has none.
        self.assertIn('     retval->noautoclean = 0;\n+    retval->armportDefeatedAt = 0;', part)
        header = sections(PATCH.read_text())[producer.ENCOUNTER_PRIVATE]
        self.assertEqual(len(added(header).splitlines()), 1)
        self.assertIn('     U32 respawnTime;\n+    U32 armportDefeatedAt;', header)
        # The game's own timer is read where it always was; the patch only writes a later time into it.
        stock = ROOT / 'upstream/ouroboros' / producer.ENCOUNTER
        if stock.is_file():
            text = stock.read_text(errors='replace')
            self.assertEqual(text.count('if (now >= group->respawnTime)'), 1)
            self.assertIn('#define EM_RESPAWN                (g_encounterMode == ENCOUNTERMODE_CITY)', text)
            # Every other place that makes a group ready is a console command or a mission's objective.
            self.assertEqual(text.count('EncounterCleanup(group);'), 9)
            self.assertEqual(text.count('group->state = EG_ASLEEP;'), 2)
            self.assertIn('    memset(group, 0, sizeof(EncounterGroup));', text)
            # The game runs its encounters only while a player is on the map, so the wait's lines and
            # CI's trial (a second after that: tick 30) come from a zone server a hero is on.
            hook = (ROOT / 'upstream/ouroboros/MapServer/src/svr/gloophook.c').read_text(errors='replace')
            logic = hook[hook.index('void executeGameLogic(){'):]
            self.assertLess(logic.index('if(!player_count){\n        return;\n    }'), logic.index('EncounterProcess();'))
            self.assertEqual(text.count('sizeof(EncounterGroup)'), 4)          # allocated, copied and counted in this file only
        self.assertIn('+    if (selftest == 1 && processtick >= 30)', part)
        # Defeated: success, and an enemy of the group fell to somebody's attack (CI run 52705008836: 37 groups of
        # bystanders in Atlas Park were "completed with success" within a minute of a hero who fought nothing).
        self.assertIn('+    if (success && group->active && group->active->whokilledme)', part)
        if stock.is_file():
            died = text[text.index('static void EncounterEntDied(Entity* ent)'):]
            self.assertIn('        if (EncounterIsEnemy(ent))\n            group->active->whokilledme = ent->pchar->erLastDamage;', died[:died.index('\n}\n')])
            self.assertEqual(text.count('whokilledme = 0;'), 1)                # cleared where a group's new spawn is prepared


DATA = ROOT / 'upstream/i24/data'


def automatic_powers(folder=None):
    """{full name: the words of its BuyRequires} for every power the game gives by itself: the
    Inherent category's (and a power named Inherent), as the engine's loader marks them, and those
    the data mark AutoIssue."""
    found = {}
    for path in sorted((folder or DATA / 'defs/powers').glob('*.powers')):
        blocks = re.split(r'(?m)^Power (\S+)\s*$', path.read_text(encoding='latin-1'))
        for index in range(1, len(blocks), 2):
            name, body = blocks[index], blocks[index + 1]
            if (name.split('.')[0].lower() == 'inherent' or name.split('.')[-1].lower() == 'inherent'
                    or re.search(r'(?im)^\s*AutoIssue\s+kTrue', body)):
                found[name] = ' '.join(re.findall(r'(?im)^\s*BuyRequires\s+(.*?)\s*$', body)).split()
    return found


@unittest.skipUnless((DATA / 'defs/powers/inherent_inherent.powers').is_file() and patched_pnpc(), 'the game data or the server source is not here')
class TheGameData(unittest.TestCase):
    """14.0.22 (owner, 2026-12-29: "Make sure there is nothing that will grant them powers again OR
    split that from the unlock all option and put it in the experimental option like the others"):
    the ways the game data give a power for something the account has, counted from the data."""
    @classmethod
    def setUpClass(cls):
        import game_diagnostic as game
        cls.game = game
        cls.automatic = automatic_powers()
        operands = {name.lower() for name in contract.ACCOUNT_OPERANDS}
        cls.asking = {name: words for name, words in cls.automatic.items() if operands & {word.lower() for word in words}}
        account = patched_file(producer.ACCOUNTDATA)
        names = account[account.index('static const char *const armport_vendor_power_names[] = {'):]
        cls.vendor = {name.lower() for name in re.findall(r'(?m)^\s*"([^"]+)"', names[:names.index('};')])}
        cls.accolades = {power.lower() for power in re.findall(r'\{ "StoreBought\w+", "\w+", "(Temporary_Powers\.Accolades\.[\w-]+)" \},', patched_pnpc())}

    def test_every_automatic_power_that_asks_the_account_is_the_vendors_or_a_promotional_costume_power(self):
        self.assertEqual((len(self.automatic), len(self.asking), len(self.vendor), len(self.accolades)), (237, 102, contract.VENDOR_POWERS, contract.STORE_ACCOLADES))
        rest = sorted(name for name in self.asking if name.lower() not in self.vendor)
        self.assertEqual((len(self.asking) - len(rest), len(rest)), (85, 17))
        self.assertTrue(all(name.startswith('Inherent.Inherent.Event_') for name in rest), rest)
        # Each of the seventeen asks for one flag and nothing else, and the flags are the seventeen
        # the guest grants with the experimental option only.
        flags = sorted(self.asking[name][0].lower() for name in rest)
        self.assertEqual([self.asking[name][1:] for name in rest], [['auth>']] * 17)
        self.assertEqual(flags, sorted(name.lower() for name in self.game.PROMOTIONAL_POWER_AUTH_BITS))
        self.assertEqual(len(set(self.game.PROMOTIONAL_POWER_AUTH_BITS)), 17)
        self.assertEqual(set(self.game.PROMOTIONAL_POWER_AUTH_BITS) & set(self.game.UNLOCK_AUTH_BITS), set())
        self.assertEqual(len(self.game.UNLOCK_AUTH_BITS), 48)
        # The self-test's power is one of them, and Image of the Well Pet is not: it is the vendor's.
        self.assertIn('Inherent.Inherent.Event_Ghoul', rest)
        self.assertIn('inherent.inherent.prestige_wellemental_pet', self.vendor)
        self.assertEqual(self.asking['Inherent.Inherent.prestige_Wellemental_Pet'][:2], ['Promo2012C', 'auth>'])
        self.assertIn('Promo2012C', self.game.UNLOCK_AUTH_BITS)                   # its flag also opens costume pieces, and stays
        # The account's words the data use for these powers are a flag and a product; none uses another word about an account.
        used = {word.lower() for words in self.asking.values() for word in words} & {name.lower() for name in contract.ACCOUNT_OPERANDS}
        self.assertEqual(used, {'auth>', 'productowned?'})
        other = {name.lower() for name in contract.OTHER_ACCOUNT_WORDS}
        self.assertEqual([name for name, words in self.automatic.items() if other & {word.lower() for word in words}], [])
        # The app's own content (the Primalist archetype) has automatic powers too: two, and neither asks the account.
        own = automatic_powers(ROOT / 'armport/content/single-player/data/defs/powers')
        every = {name.lower() for name in contract.ACCOUNT_OPERANDS + contract.OTHER_ACCOUNT_WORDS}
        self.assertEqual((len(own), [name for name, words in own.items() if every & {word.lower() for word in words}]), (2, []))
        # What the vendor holds beyond those 85: 24 powers a hero's own reward token opens, and one that is not automatic.
        beyond = sorted(name for name in self.vendor if name not in {key.lower() for key in self.asking})
        tokens = [name for name in beyond if 'tokenowned?' in {word.lower() for word in {key.lower(): words for key, words in self.automatic.items()}.get(name, [])}]
        self.assertEqual((len(beyond), len(tokens), [name for name in beyond if name not in {key.lower() for key in self.automatic}]),
                         (25, 24, ['temporary_powers.temporary_powers.lkt-1700_rocket_pack']))

    def test_the_seventeen_flags_open_nothing_but_their_powers(self):
        # No word of the game's data names one of them but the power's own condition ...
        flags = [name.lower() for name in self.game.PROMOTIONAL_POWER_AUTH_BITS]
        pattern = re.compile(rb'(?<![a-z0-9_])(' + '|'.join(flags).encode() + rb')(?![a-z0-9_])')
        uses = {}
        for top in ('defs', 'menu', 'scripts', 'scripts.loc', 'texts', 'accountserver', 'server', 'specs', 'aiscript'):
            for folder, _, files in os.walk(DATA / top):
                for name in files:
                    low = (Path(folder) / name).read_bytes().lower()
                    if b'costume' not in low and b'promo' not in low and b'con2009bit' not in low:
                        continue
                    for match in pattern.finditer(low):
                        uses.setdefault(match.group(1).decode(), set()).add((Path(folder) / name).relative_to(DATA).as_posix())
        self.assertEqual(uses, {name: {'defs/powers/inherent_inherent.powers'} for name in flags})
        # ... and the source reads six of them once more, for a costume key that no costume piece of the data asks for.
        source = ROOT / 'upstream/ouroboros'
        if (source / 'Common/entity/costume.c').is_file():
            costume = (source / 'Common/entity/costume.c').read_text(errors='replace')
            keys = {}
            for name in self.game.PROMOTIONAL_POWER_AUTH_BITS:
                found = re.search(r'if\(authUserHas' + name + r'\(e->pl->auth_user_data\)\)\s*\{(.*?)\}', costume, re.S)
                if found:
                    keys[name] = sorted(set(re.findall(r'COSTUME_GIVE_TOKEN\("(\w+)"', found.group(1))))
            self.assertEqual(keys, {'Promo2011A': ['Promo_2011_A'], 'Promo2011B': ['Promo_2011_B'], 'Promo2011C': ['Promo_2011_C'],
                                    'Promo2011D': ['Promo_2011_D'], 'Promo2011E': ['Promo_2011_E'], 'Promo2012A': ['Promo_2012_A']})
            asked = set()
            for folder, _, files in os.walk(DATA / 'menu'):
                for name in files:
                    low = (Path(folder) / name).read_bytes().lower()
                    asked |= {key for group in keys.values() for key in group if key.lower().encode() in low}
            self.assertEqual(asked, set())
            self.assertIn('Key LoyaltyReward2012', (DATA / 'menu/costume/costumekeys.def').read_text(errors='replace'))   # the pet's flag: kept
            for name in self.game.PROMOTIONAL_POWER_AUTH_BITS:
                elsewhere = [path.relative_to(source).as_posix() for path in source.rglob('*.[ch]')
                             if 'auth/authUserData' not in path.as_posix() and path.name != 'costume.c'
                             and ('authUserHas' + name).encode() in path.read_bytes()]
                self.assertEqual(elsewhere, [], name)

    def test_a_badge_the_account_opens_gives_no_power_but_the_vendors_and_the_store_accolades(self):
        operands = {name.lower() for name in contract.ACCOUNT_OPERANDS}
        badges = []
        for path in sorted(path for path in (DATA / 'defs/badges').iterdir() if path.is_file()):
            for block in re.findall(r'(?ms)^Badge\s*\n\{(.*?)^\}', path.read_text(encoding='latin-1')):
                fields = {}
                for line in block.split('\n'):
                    found = re.match(r'\s*(\w+)\s+(.*?)\s*$', line)
                    if found:
                        fields.setdefault(found.group(1), found.group(2))
                badges.append(fields)
        itemsets, tables = {}, {}
        for path in sorted((DATA / 'defs/reward').iterdir()):
            if path.suffix == '.itemset':
                for found in re.finditer(r'(?ms)^ItemSetDef\s+(\S+)\s*\n\{(.*?)^\}', path.read_text(encoding='latin-1')):
                    itemsets[found.group(1).lower()] = [line.split('//')[0].split() for line in found.group(2).split('\n') if line.split('//')[0].split()]
            elif path.suffix == '.reward':
                text = path.read_text(encoding='latin-1')
                marks = list(re.finditer(r'(?m)^RewardTable\s+(\S+)', text))
                for index, mark in enumerate(marks):
                    body = text[mark.end():marks[index + 1].start() if index + 1 < len(marks) else len(text)]
                    tables[mark.group(1).lower()] = ({name.split('.')[-1].lower() for name in re.findall(r'(?m)^\s*ItemSetName\s+(\S+)', body)},
                                                     {name.lower() for name in re.findall(r'(?m)^\s*RewardTableName\s+(\S+)', body)})

        def powers_of(table, seen):
            if table.lower() in seen:
                return set()
            seen.add(table.lower())
            found = set()
            sets, more = tables.get(table.lower(), (set(), set()))
            for name in sets:
                for parts in itemsets.get(name, []):
                    if parts[0].lower() == 'power' and len(parts) >= 4:
                        found.add('.'.join(parts[1:4]).lower())
                    elif parts[0].lower() in ('rewardtable', 'rewardtablename') and len(parts) >= 2:
                        found |= powers_of(parts[1], seen)
            for name in more:
                found |= powers_of(name, seen)
            return found

        opened = [badge for badge in badges if operands & {word.lower() for word in badge.get('Requires', '').split()}]
        rewarded = [badge for badge in opened if badge.get('Reward') and badge['Reward'] not in ('.', '-')]
        self.assertEqual((len(badges), len(opened), len(rewarded), len(itemsets) > 1000, len(tables) > 3000), (2171, 177, 33, True, True))
        giving = {badge['Name']: powers_of(badge['Reward'], set()) for badge in rewarded}
        giving = {name: powers for name, powers in giving.items() if powers}
        self.assertEqual(len(giving), 20)
        for name, powers in giving.items():
            with self.subTest(badge=name):
                # The vendor's are given by the vendor only (character_AddRewardPower), the accolades follow their own switch.
                self.assertTrue(powers <= self.vendor | self.accolades, powers)
        self.assertEqual(sorted(name for name, powers in giving.items() if powers & self.vendor), ['JumpJetPack', 'KoreanJetPack'])
        self.assertEqual(len([name for name, powers in giving.items() if powers & self.accolades]), contract.STORE_ACCOLADES)


if __name__ == '__main__':
    unittest.main()
