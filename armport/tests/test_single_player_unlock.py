"""0.13.85: the account unlock switches (client patch 0136, server patch
patches/mapserver-single-player/0002). Text checks only; both are compiled in CI."""
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/scripts'), str(ROOT / 'android/guest')]
import armport_server_metrics_contract as contract
import prepare_server_metrics_source as producer

CLIENT = ROOT / 'armport/patches/0136-armport-single-player-unlock.patch'
SERVER = ROOT / producer.UNLOCK_PATCH


def added(text):
    return [line[1:] for line in text.splitlines() if line.startswith('+') and not line.startswith('+++')]


class SinglePlayerUnlock(unittest.TestCase):
    def test_the_client_and_the_server_get_the_same_change_to_one_file(self):
        client, server = CLIENT.read_text(), SERVER.read_text()
        self.assertEqual(client, server)
        self.assertEqual([line[6:] for line in client.splitlines() if line.startswith('+++ b/')],
                         ['Common/account/AccountData.c', 'Common/entity/character_base.c',
                          'MapServer/src/cmdparse/cmdserver.c', 'MapServer/src/dbcomm/dbcomm.c',
                          'MapServer/src/entity/SgrpServer.c',
                          'MapServer/src/storyarc/contactInteraction.c', 'MapServer/src/storyarc/pnpc.c'])
        self.assertEqual((ROOT / 'armport/patches/series').read_text().split()[135], CLIENT.name)   # the 136th patch; later ones follow it
        # Nothing is removed: with both switches unset every function runs its original lines.
        self.assertEqual([line for line in client.splitlines()
                          if line.startswith('-') and not line.startswith('---')], [])

    def test_each_switch_is_read_from_the_environment_and_is_off_when_unset(self):
        lines = added(CLIENT.read_text())
        text = '\n'.join(lines)
        self.assertIn('*state = (value && value[0] == \'1\' && value[1] == 0) ? 1 : 0;', text)
        self.assertIn('return armport_switch("ARMPORT_UNLOCK_ALL", &state);', text)
        self.assertIn('return armport_switch("ARMPORT_PRIMALIST", &state);', text)
        self.assertEqual(text.count('getenv('), 3)   # 14.0.7: ARMPORT_VENDOR_SELFTEST in pnpc.c; 14.0.8: ARMPORT_LEVEL_COMMAND
        self.assertIn('return armport_switch("ARMPORT_CREATION_SETS", &state);', text)       # 14.0.4
        # Every other added statement is behind one of the switches.
        # (Of the account file; 14.0.7: the VIP Vendor's server files have their own test below.)
        account = added(CLIENT.read_text().split('\ndiff --git ')[0])
        guards = [line.strip() for line in account if line.strip().startswith('if (')]
        self.assertEqual(sorted(set(guards) - {'if (*state < 0)'}), sorted([
            'if (node && armport_unlock_all())', 'if (nodeName && armport_unlock_all())',
            'if (tier && armport_unlock_all())', 'if (tierName && armport_unlock_all())',
            'if (level && armport_unlock_all())', 'if (levelName && armport_unlock_all())',
            'if (armport_unlock_all())', 'if (skuIdEquals(sku_id, skuIdFromString("ctatprim")))',
            'if (armport_creation_sets())', 'if (armport_power_vendor() && armport_vendor_sku(sku_id.c))',
            'if (strnicmp(code, codes + n, 8) == 0)',
            # 14.0.10: the vendor's power names, asked by both sides (armport_vendor_power).
            'if (!full_name || !armport_power_vendor())', 'if (stricmp(full_name, armport_vendor_power_names[i]) == 0)']))

    def test_the_creation_switch_owns_the_power_set_and_archetype_products_and_no_others(self):
        """14.0.4 (owner, 2026-12-08: "Powersets at character creation should always be unlocked").

        The products are told by their codes. Read from the game's own definitions: every product a
        power set names begins "ctps" or "ctpp", every product an archetype asks for begins "ctat",
        and the Primalist's (ctatprim) is answered before this switch is looked at.
        """
        import re
        text = CLIENT.read_text()
        primalist = text.index('+    if (skuIdEquals(sku_id, skuIdFromString("ctatprim")))')
        everything = text.index('+    if (armport_unlock_all())\n+        return !armport_accolade_sku(sku_id.c);', primalist)
        creation = text.index('+    if (armport_creation_sets())', everything)
        self.assertLess(creation, text.index(' AccountGetStoreProductCount( invSet, sku_id, false ) > 0', creation))
        self.assertIn('const char *code = sku_id.c;', text)
        # 14.0.4, second build: the codes are named one by one. A prefix ("ctps") also opened store
        # travel powers, badges and reward tables on the map server (runs 48343048152, 48351047852).
        self.assertNotIn('strnicmp(code, "ctps", 4)', text)
        block = text[creation:text.index(' AccountGetStoreProductCount( invSet, sku_id, false ) > 0', creation)]
        listed = re.findall(r'"([a-z0-9]{8})"', block.split('static const char codes[] =')[1].split(';')[0])
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(len(listed), 34)
        self.assertIn('for (n = 0; n + 8 < (int)sizeof(codes); n += 8)', block)
        self.assertNotIn('ctatprim', listed)
        defs = ROOT / 'upstream/i24/data/defs'
        if not defs.is_dir():
            self.skipTest('the game definitions are not checked out here')
        sets = set()
        for path in sorted((defs / 'powers').glob('*.powersets')):
            for line in re.findall(r'(?im)^\s*SetAccount(?:Product|Requires)\s+(.*)$', path.read_text(errors='replace')):
                sets.update(code.lower() for code in re.findall(r'(?i)\b(ct[a-z0-9]{6})\b(?: ProductOwned\?|"?\s*$)', line))
        classes = set()
        for path in sorted((defs / 'classes').glob('*.def')):
            classes.update(code.lower() for code in re.findall(r'(?i)\b([a-z0-9]{8}) ProductOwned\?', path.read_text(errors='replace')))
        if not sets and not classes:
            # Build 48244085378: the CI job's checkout has the folders without these files.
            self.skipTest('the game definitions are not checked out here')
        classes.discard('ctatprim')     # its own switch
        self.assertEqual(sorted(sets | classes), sorted(listed))
        # No listed code opens anything but a power set or an archetype: none is asked for by a
        # power, a badge or a reward table.
        others = set()
        for folder, pattern in (('powers', '*.powers'), ('badges', '*.def'), ('reward', '*')):
            for path in sorted((defs / folder).glob(pattern)):
                if path.is_file():
                    others.update(code.lower() for code in re.findall(r'(?i)\b(ct[a-z0-9]{6})"? +ProductOwned', path.read_text(errors='replace')))
        self.assertGreaterEqual(len(others), 10)
        self.assertEqual(sorted(others & set(listed)), [])

    def test_the_vip_vendor_holds_the_store_and_veteran_powers_and_stops_their_products(self):
        # 14.0.7 (owner, 2026-12-12): the powers that came by themselves are taken off and offered by
        # the Merit Vendors as "VIP Vendor". Text checks; the code is compiled and run in CI.
        patch = (ROOT / 'patches/mapserver-single-player/0002-unlock-account-content.patch').read_text()
        added = '\n'.join(line[1:] for line in patch.splitlines() if line.startswith('+') and not line.startswith('+++'))
        self.assertEqual([line[6:] for line in patch.splitlines() if line.startswith('+++ b/')],
                         ['Common/account/AccountData.c', 'Common/entity/character_base.c',
                          'MapServer/src/cmdparse/cmdserver.c', 'MapServer/src/dbcomm/dbcomm.c',
                          'MapServer/src/entity/SgrpServer.c',
                          'MapServer/src/storyarc/contactInteraction.c', 'MapServer/src/storyarc/pnpc.c'])
        # 14.0.8 (owner on the Thor, 14.0.7: 14 of the vendor's powers came back): the automatic grant
        # skips the vendor's own powers on the server; the hero may set its level with /levelup_xp.
        # 14.0.10 (Thor, 2026-12-15: a new hero showed the vendor's costume powers and pets): the client
        # grants auto-issue powers to its own copy of the hero (Game/src/UI/uiNet.c), so the rule is in
        # shared code and asked on both sides; a badge's reward table is refused the same powers.
        self.assertNotIn('armportVendorKeepsPower', added)
        self.assertIn('                    && !armport_vendor_power(ppowBase->pchFullName)', added)
        self.assertIn('    if (armport_vendor_power(ppowBase->pchFullName) && !armport_vendor_granting)\n        return NULL;', added)
        shared = added[added.index('static const char *const armport_vendor_power_names[] = {'):added.index('int armport_vendor_power(const char *full_name)')]
        table = added[added.index('static const ArmportVendorPower armport_vendor_powers[] = {'):added.index('#define ARMPORT_VENDOR_COUNT')]
        self.assertEqual(re.findall(r'^    "([^"]+)",$', shared, re.M), [name for _list, name in re.findall(r'\{ (\d), "([^"]+)" \}', table)])
        self.assertIn("environment['ARMPORT_POWER_VENDOR'] = '1'\n        unlock['power_vendor'] = True",
                      (ROOT / 'armport/app/armport_interactive.py').read_text())
        self.assertIn('const char *armport_level = getenv("ARMPORT_LEVEL_COMMAND");', added)
        self.assertIn('if (strcmp(armport_cmd->name, "levelup_xp") == 0)\n                    armport_cmd->access_level = 0;', added)
        self.assertIn("environment['ARMPORT_LEVEL_COMMAND'] = '1'; unlock['applied'].append('ARMPORT_LEVEL_COMMAND')",
                      (ROOT / 'android/guest/local_character_server.py').read_text())
        # The product codes answer "not owned" before the unlock switch is asked, except during a grant.
        vendor = added.index('if (armport_power_vendor() && armport_vendor_sku(sku_id.c))')
        self.assertLess(vendor, added.index('    if (armport_unlock_all())\n        return !armport_accolade_sku(sku_id.c);', vendor))
        self.assertIn('return armport_vendor_granting != 0;', added)
        self.assertIn('return armport_switch("ARMPORT_POWER_VENDOR", &state);', added)
        take = added[added.index('static int armportVendorTake(Entity *e, int index)'):added.index('static void armportVendorGiveBack')]
        self.assertLess(take.index('armport_vendor_granting = 1;'), take.index('character_AddRewardPower(e->pchar, base);'))
        self.assertLess(take.index('character_AddRewardPower(e->pchar, base);'), take.index('armport_vendor_granting = 0;'))
        # The three Merit Vendors, renamed; a click and an answer go to the vendor; the one removal at login.
        for name in ('Merit_Vendor_Atlas_Female', 'Merit_Vendor_Atlas_Male', 'Merit_Vendor_Mercy_Male'):
            self.assertEqual(added.count('"' + name + '"'), 2, name)
        self.assertIn('strcpy(ent->name, "VIP Vendor");', added)
        self.assertIn('if (armportVendorTouched(client->entity, npc))', added)
        self.assertIn('if (armportVendorAnswer(player, link))\n        return;', added)
        self.assertIn('armportVendorLogin(e);', added)
        login = added[added.index('void armportVendorLogin(Entity *e)'):]
        self.assertLess(login.index('if (getRewardToken(e, ARMPORT_VENDOR_TOKEN))\n        return;'), login.index('armportVendorGiveBack(e, i); removed++;'))
        self.assertLess(login.index('armportVendorGiveBack(e, i); removed++;'), login.index('giveRewardToken(e, ARMPORT_VENDOR_TOKEN);'))
        self.assertIn('if (link != CONTACTLINK_BYE)\n            return 0;', added)
        # Run 49011520752: an invented token name is not stored, so the removal ran at every login.
        self.assertIn('#define ARMPORT_VENDOR_TOKEN "TestToken"', added)
        tokens = ROOT / 'upstream/i24/data/defs/reward/rewardtokens.reward'
        if tokens.is_file():
            self.assertRegex(tokens.read_text(errors='replace'), r'RewardTable TestToken\s*\{\s*PermanentRewardToken Player\s*\}')
        # A dialog holds eleven answers: eight powers and three more lines.
        self.assertIn('#define ARMPORT_VENDOR_PAGE 8', added)
        table = added[added.index('static const ArmportVendorPower armport_vendor_powers[] = {'):added.index('#define ARMPORT_VENDOR_COUNT')]
        listed = re.findall(r'\{ (\d), "([A-Za-z_0-9.:-]+)" \}', table)
        self.assertEqual(len(listed), 109)     # 14.0.10: and the JetPack badge's rocket pack
        self.assertEqual(len({name.lower() for _list, name in listed}), 109)
        self.assertEqual([sum(1 for l, _n in listed if l == str(k)) for k in range(5)], [40, 22, 28, 9, 10])
        codes_block = added[added.index('static int armport_vendor_sku(const char *code)'):added.index('for (n = 0; n + 8 < (int)sizeof(codes); n += 8)', added.index('static int armport_vendor_sku'))]
        codes = re.findall(r'"([a-z0-9]{8})"', codes_block)
        self.assertEqual((len(codes), len(set(codes))), (77, 77))
        contract = (ROOT / 'android/guest/armport_server_metrics_contract.py').read_text()
        self.assertIn("'MapServer/src/storyarc/pnpc.c', 'MapServer/src/storyarc/contactInteraction.c'", contract)
        guest = (ROOT / 'android/guest/local_character_server.py').read_text()
        self.assertIn("environment['ARMPORT_POWER_VENDOR'] = '1'; unlock['applied'].append('ARMPORT_POWER_VENDOR')", guest)
        # Run 48998147121: the reset and the trial changed the saved power rows across a reopen; with the
        # switch applied the powers table is recorded, not judged (other tables as before).
        self.assertIn("self.power_vendor_applied = True", guest)
        self.assertIn("if (table == 'powers' and not self.saved_selected_rows_match(table, previous, current)\n"
                      "                    and self.vip_vendor_change_recorded()):\n                continue", guest)
        self.assertIn("if not getattr(self, 'power_vendor_applied', False):\n            return False", guest)
        defs = ROOT / 'upstream/i24/data/defs'
        if not (defs / 'powers/inherent_inherent.powers').is_file():
            self.skipTest('the game definitions are not checked out here')
        known, gated, wanted = set(), {}, set()
        for name in ('inherent_inherent.powers', 'temporary_powers_temporary_powers.powers'):
            text = (defs / 'powers' / name).read_text(errors='replace')
            for found in re.finditer(r'(?ms)^Power\s+(\S+)\s*\n\{(.*?)^\}', text):
                known.add(found.group(1).lower())
                buy = re.findall(r'(?im)^\s*BuyRequires\s+(.*)$', found.group(2))
                if buy and re.search(r'(?i)productowned', buy[0]):
                    gated[found.group(1).lower()] = buy[0]
                    wanted.update(code.lower() for code in re.findall(r'(?i)\b([a-z0-9]{8})\s+productowned', buy[0]))
        names = {name.lower() for _list, name in listed}
        self.assertEqual(sorted(names - known), [])                 # every listed power exists
        self.assertEqual(sorted(set(gated) - names), [])            # every power behind a product is listed
        self.assertEqual(sorted(wanted), sorted(codes))             # and exactly their products are stopped
        self.assertEqual(len(gated), 80)
        tables = (defs / 'reward/tables.itemset').read_text(errors='replace')
        veteran = {'inherent.inherent.' + name.lower() for name in re.findall(r'(?im)^\s*Power\s+Inherent\s+Inherent\s+(prestige_\S+)', tables)}
        self.assertEqual(sorted(veteran - names), [])               # the reward tables' veteran powers too
        # None of the 34 creation codes is stopped.
        creation = added[added.index('static const char codes[] =', added.index('if (armport_creation_sets())')):]
        self.assertEqual(sorted(set(codes) & set(re.findall(r'"([a-z0-9]{8})"', creation.split(';')[0]))), [])

    def test_the_primalist_product_follows_its_own_switch_only(self):
        text = CLIENT.read_text()
        start = text.index('+    if (skuIdEquals(sku_id, skuIdFromString("ctatprim")))')
        block = text[start:start + 260]
        self.assertLess(block.index('return armport_primalist() != 0;'), block.index('if (armport_unlock_all())'))
        # 14.0.9 (owner: "I definitely want to earn them, not just get them"): with everything unlocked the
        # store's accolade products stay unowned. Every such code of the game's data begins "ctpsac",
        # and no power set or archetype product does.
        self.assertIn('+    if (armport_unlock_all())\n+        return !armport_accolade_sku(sku_id.c);', text)
        self.assertIn("+    return code && (code[0] | 32) == 'c' && (code[1] | 32) == 't' && (code[2] | 32) == 'p'\n"
                      "+        && (code[3] | 32) == 's' && (code[4] | 32) == 'a' && (code[5] | 32) == 'c';", text)
        badges = ROOT / 'upstream/i24/data/defs/badges/badges_update2500.def'
        if badges.is_file():
            bought = re.findall(r'Requires\s+(\w+)\s+Productowned\?', badges.read_text(errors='replace'), re.I)
            self.assertGreaterEqual(len(bought), 17)
            self.assertTrue(all(code.lower().startswith('ctpsac') for code in bought), bought)
            sets = ''.join(path.read_text(errors='replace') for path in (ROOT / 'upstream/i24/data/defs/powers').glob('*.powersets'))
            self.assertNotIn('ctpsac', sets.lower())
        # Counts of consumable products are not touched.
        self.assertNotIn('AccountGetStoreProductCount', '\n'.join(added(text)).replace(
            '(AccountGetStoreProductCount) are not changed', ''))

    def test_the_server_claim_is_the_exact_patch_and_its_file(self):
        self.assertEqual(producer.digest(producer.unlock_patch_bytes()), contract.UNLOCK_PATCH)
        self.assertEqual(tuple(producer.UNLOCK_SOURCES), contract.UNLOCK_SOURCES)
        entry = producer.CONTRACT['account_unlock']
        self.assertEqual(entry['environment_variables'], [contract.UNLOCK_ALL_ENV, contract.PRIMALIST_ENV])
        build = {'build_input': {'patched_sha256': {}, 'contract': {}}}
        self.assertFalse(contract.account_unlock_changed(build))
        build['build_input']['patched_sha256'][contract.UNLOCK_SOURCES[0]] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'outside the reviewed unlock patch'):
            contract.account_unlock_changed(build)
        for name in contract.UNLOCK_SOURCES[1:]:                    # 14.0.7: four files
            build['build_input']['patched_sha256'][name] = '0' * 64
        build['build_input'].update(
            account_unlock_patch={'path': producer.UNLOCK_PATCH, 'sha256': contract.UNLOCK_PATCH},
            contract={'account_unlock': json.loads(json.dumps(entry))})
        self.assertTrue(contract.account_unlock_changed(build))
        for change in (lambda b: b['account_unlock_patch'].update(sha256='1' * 64),
                       lambda b: b['contract']['account_unlock'].update(disabled_by_default=False),
                       lambda b: b['contract']['account_unlock']['unlock_all'].update(
                           consumable_product_counts_changed=True),
                       lambda b: b['contract']['account_unlock']['primalist'].update(part_of_unlock_all=True),
                       lambda b: b['contract']['account_unlock'].update(gameplay_decisions_changed_when_unset=True),
                       lambda b: b['contract'].pop('account_unlock')):
            changed = json.loads(json.dumps(build))
            change(changed['build_input'])
            with self.assertRaisesRegex(ValueError, 'outside the reviewed unlock patch'):
                contract.account_unlock_changed(changed)


if __name__ == '__main__':
    unittest.main()
