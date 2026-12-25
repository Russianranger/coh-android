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

    def test_eight_server_files_only_the_vendors_pages_are_replaced_and_no_client_patch_names_a_switch(self):
        self.assertEqual([line[6:] for line in self.text.splitlines() if line.startswith('+++ b/')],
                         ['Common/account/AccountData.c', 'Common/auction/AuctionClient.c', 'MapServer/src/TeamReward.c',
                          'MapServer/src/dbcomm/dbcomm.c', 'MapServer/src/storyarc/contactDialog.c', 'MapServer/src/storyarc/pnpc.c',
                          'MapServer/src/taskforce.c', 'libs/UtilitiesLib/src/utils/SuperAssert.c'])
        # Nothing of the game's own is removed: with the switches unset every one of its functions runs
        # its original lines. 14.0.21 replaces lines of one file only, and all of them are the unlock
        # patch's own (the vendor's text pages, which are pictures now).
        removed = {name: [line[1:] for line in part.splitlines() if line.startswith('-') and not line.startswith('---')]
                   for name, part in self.parts.items()}
        self.assertEqual([name for name, lines in removed.items() if lines], ['MapServer/src/storyarc/pnpc.c'])
        unlock_added = set(added((ROOT / producer.UNLOCK_PATCH).read_text()).splitlines())
        self.assertEqual([line for line in removed['MapServer/src/storyarc/pnpc.c'] if line not in unlock_added], [])
        # The game client's patches do not touch these files or name the switches.
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual(len(series), 152)
        for name in series:
            client = (ROOT / 'armport/patches' / name).read_text(errors='replace')
            self.assertNotIn('ARMPORT_SOLO_TASK_FORCES', client, name)
            self.assertNotIn('ARMPORT_TEAMMATES', client, name)
            self.assertNotIn('ARMPORT_SOFT_DEVASSERT', client, name)
            self.assertNotIn('ARMPORT_ACCOLADE', client, name)
            self.assertNotIn('+++ b/Common/auction/AuctionClient.c', client, name)
        # The unlock patch (0002, the same as the client's 0136) is as it was.
        self.assertEqual(producer.digest(producer.unlock_patch_bytes()), contract.UNLOCK_PATCH)
        self.assertEqual((ROOT / 'armport/patches/0136-armport-single-player-unlock.patch').read_text(),
                         (ROOT / producer.UNLOCK_PATCH).read_text())

    def test_six_switches_read_once_each_and_off_when_unset(self):
        self.assertEqual(self.added.count('getenv('), 5)
        for name in ('ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',
                     'ARMPORT_ACCOLADES_SELFTEST'):
            self.assertEqual(self.added.count('getenv("' + name + '")'), 1, name)
        self.assertEqual(self.added.count("(value && value[0] == '1' && value[1] == 0) ? 1 : 0;"), 5)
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
        # At every login where the vendor is on: the first one (after the catalogue's removal) and each later one.
        self.assertEqual(self.added.count('armportAccoladeLogin(e);'), 2)
        pnpc = self.parts[producer.PNPC]
        self.assertIn('     if (getRewardToken(e, ARMPORT_VENDOR_TOKEN))\n+    {\n+        armportAccoladeLogin(e);', pnpc)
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
        self.assertIn('setRewardToken(e, ARMPORT_VENDOR_TOKEN, (token->val & 255) | ((roster & ((1 << ARMPORT_TEAM_ROLES) - 1)) << 8));', self.added)
        unlock = (ROOT / producer.UNLOCK_PATCH).read_text()
        self.assertIn('#define ARMPORT_VENDOR_TOKEN "TestToken"', unlock)
        self.assertIn('if (getRewardToken(e, ARMPORT_VENDOR_TOKEN))\n+        return;', unlock)       # presence only: the value is free
        # A value is stored with its token (the game's own table of a hero's tokens).
        container = ROOT / 'upstream/ouroboros/MapServer/src/container/containerloadsave.c'
        if container.is_file():
            self.assertIn('"RewardValue", OFFSET(RewardToken, val)', container.read_text(errors='replace'))
        # Never the C runtime's stdout in a map server file that includes the game's file.h.
        self.assertEqual(self.added.count('fflush(fileGetStdout());'), 4)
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
                           r'ArmportTeamBand|ArmportTeamRole|size_t|float|BasePower|BadgeDef|ArmportStoreAccolade) [*\w]')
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
        self.assertGreater(sum(1 for line in lines if typed.match(line)), 45)


class TheClaim(unittest.TestCase):
    def test_the_producer_and_the_guest_name_the_same_patch_files_and_switches(self):
        self.assertEqual(producer.digest(producer.solo_play_patch_bytes()), contract.SOLO_PLAY_PATCH)
        self.assertEqual(tuple(producer.SOLO_PLAY_SOURCES), contract.SOLO_PLAY_SOURCES)
        entry = producer.CONTRACT['solo_play']
        self.assertEqual(entry['environment_variables'], [contract.SOLO_TASK_FORCES_ENV, contract.TEAMMATES_ENV, contract.SOFT_DEVASSERT_ENV,
                                                          contract.ACCOLADE_POWERS_ENV])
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
                       lambda b: b.pop('account_unlock_patch')):               # pnpc.c carries both patches
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed'):
                contract.solo_play_changed(changed)
        # Any one of the five files changed without the claim: refused.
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
                 'COH_ACCOLADES_SELFTEST')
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
        # An inherited switch never reaches a zone server: all six are dropped before anything is decided.
        self.assertIn("'ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_TEAMMATES_SELFTEST', 'ARMPORT_SOFT_DEVASSERT',\n"
                      "                     'ARMPORT_ACCOLADE_POWERS', 'ARMPORT_ACCOLADES_SELFTEST'):\n"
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
        self.assertEqual(host.SOLO_PLAY_OPTIONS, ('COH_SOLO_TASK_FORCES=1', 'COH_TEAMMATES=1', 'COH_TEAMMATES_SELFTEST=1', 'COH_ACCOLADES_SELFTEST=1'))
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
                                   'auction_requests_refused': 0, 'teammates_last': [], 'accolade_removals': 1,
                                   'accolade_removals_last': [{'db_id': 3, 'badges': 1, 'powers': 1, 'earned_kept': 0}],
                                   'accolade_selftests': [{'db_id': 3, 'badge': 'StoreBoughtAtlasSet', 'known': True, 'badge_owned': True,
                                                           'power_owned': True, 'earned_owned': False}],
                                   'accolade_selftests_after': [{'db_id': 3, 'badge_owned': False, 'power_owned': False}],
                                   'vendor_pages': [{'built': 14, 'longest': 4321, 'room': 20000, 'powers': 131, 'without_icon': 2, 'responses_most': 5}]}},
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


def patched_pnpc():
    """pnpc.c as the server's build compiles it: the game's file with the unlock patch and this one (None without the source)."""
    if 'text' not in _PATCHED:
        text = None
        if (BASELINE / producer.PNPC).is_file() and shutil.which('git'):
            with tempfile.TemporaryDirectory(prefix='coh-pnpc-') as folder:
                target = Path(folder) / producer.PNPC
                target.parent.mkdir(parents=True)
                target.write_bytes((BASELINE / producer.PNPC).read_bytes().replace(b'\r\n', b'\n'))
                for data in (producer.unlock_patch_bytes(), producer.solo_play_patch_bytes()):
                    subprocess.run(['git', 'apply', '--include=' + producer.PNPC, '-'], input=data, cwd=folder, check=True)
                text = target.read_text()
        _PATCHED['text'] = text
    return _PATCHED['text']


def block_between(start, end):
    text = patched_pnpc()
    first = text.index(start)
    return text[first:text.index(end, first)]


def teammate_block():
    """The teammates' functions of the patched pnpc.c, from their banner to the vendor's own functions."""
    return block_between('// ---- ArmPort 14.0.20: teammates', 'static void armportVendorSend(')


def pages_block():
    return block_between("// ---- ArmPort 14.0.21: the vendor's pages are pictures", '// A click on a persistent NPC')


def accolades_block():
    return block_between("// ---- ArmPort 14.0.21: the store's accolades", '// Once for a hero, at a login')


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


if __name__ == '__main__':
    unittest.main()
