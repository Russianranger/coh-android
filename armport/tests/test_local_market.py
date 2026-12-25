"""14.0.19: the auction house, answered by the DbServer itself (the local market).

The price table and its guards; the market's own scenarios (armport/tests/local_market.py: every
transaction type, both NPCs, the slots file, stops at any moment); the layer's contract as the
packager, the C headers and the guest state it; the guest's settings for the DbServer and its
reading of the DbServer's console; the app's option; CI's probe.
"""
import contextlib
import io
import os
from pathlib import Path
import random
import re
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/server'), str(ROOT / 'armport/app'), str(ROOT / 'armport/tests'),
                str(ROOT / 'tools/android/interactive'), str(ROOT / 'android/guest')]
import local_market_prices as prices  # noqa: E402
import local_market as desk  # noqa: E402
import package_external_maps_dbserver as layer  # noqa: E402
import local_character_server as character  # noqa: E402

OVERLAY = ROOT / 'database/external-maps/overlay/DBServer/src'
JAVA = ROOT / 'android/interactive/src/main/java/io/github/russianranger/cohclientinteractive'
GAME_DATA = (prices.DATA / 'defs/invention/salvage.salvage').is_file()      # absent from a narrowed checkout


class PriceTable(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = prices.read_table(prices.COMMITTED)

    def test_the_table_in_the_repository_is_the_pinned_one(self):
        raw = prices.committed_table()
        self.assertEqual((len(raw), len(self.rows)), (prices.TABLE_BYTES, prices.TABLE_ROWS))
        lines = raw.decode('ascii').split('\n')
        self.assertEqual(lines[0], prices.HEADER)
        self.assertEqual(lines[2], 'config sell_fee_pm 50 sold_fee_pm 100 min_fee 5 spread_pm 150 swing_pm 150 day_seconds 1800')
        self.assertEqual(lines[-2:], ['end %d' % prices.TABLE_ROWS, ''])
        # In the order the DbServer looks rows up by (it refuses any other).
        names = [prices.identifier_of(int(kind), name, int(level)).lower()
                 for _, _, _, kind, name, level in (line.split(' ') for line in lines[3:-2])]
        self.assertEqual(names, sorted(names))
        self.assertEqual(len(set(names)), len(names))
        with tempfile.TemporaryDirectory() as temporary:
            other = Path(temporary) / prices.TABLE_NAME
            other.write_bytes(raw.replace(b'10000 1000 0 11 S_AlchemicalGold 0', b'10001 1000 0 11 S_AlchemicalGold 0', 1))
            with self.assertRaises(prices.MarketDataError):
                prices.committed_table(other)

    @unittest.skipUnless(GAME_DATA, 'the game data is not in this checkout')
    def test_the_game_data_gives_exactly_this_table(self):
        text, summary = prices.build()
        self.assertEqual(text.encode(), prices.committed_table())
        self.assertEqual(summary['sha256'], prices.TABLE_SHA256)
        self.assertEqual(summary['by_kind'], {'salvage': 108 + 174, 'recipes': 19989, 'enhancements': 19917 + 15423, 'inspirations': 30})
        # 14.0.21: base salvage, and the enhancements stores trade (291 kinds at the 53 levels the auction house lists).
        self.assertEqual((summary['base_salvage'], summary['bought_enhancements']), (prices.BASE_SALVAGE_ROWS, prices.BOUGHT_ENHANCEMENT_ROWS))
        self.assertEqual((prices.BASE_SALVAGE_ROWS, prices.BOUGHT_ENHANCEMENT_ROWS), (174, 291 * prices.BOUGHT_LEVELS))
        # Every recipe whose parts the NPC seller offers was held against what the NPC buyer pays
        # for its product: the best of them returns less than was paid, after the game's tenth.
        self.assertEqual(summary['recipes_checked_for_profit'], 20175)
        self.assertLess(summary['best_recipe_return_pm'] * 900 // 1000, 1000)
        self.assertEqual(prices.auction_config(), prices.FEES)

    def test_every_item_keeps_the_guards_on_every_day(self):
        for reference, floor, cap, identifier in self.rows.values():
            low_ask, high_bid = prices.extremes(reference, floor, cap)
            # The seller never asks less than a store pays; the buyer never pays more than 85 % of
            # what a store charges; what is bought on any day sells on no day for more.
            self.assertGreaterEqual(low_ask, floor, identifier)
            self.assertGreaterEqual(low_ask, high_bid, identifier)
            if cap:
                self.assertLessEqual(high_bid, cap, identifier)
            self.assertLessEqual(len(identifier), prices.MAX_IDENTIFIER)
        # The extremes are the extremes: a thousand days of forty items stay inside them.
        chosen = random.Random(19).sample(sorted(self.rows), 40)
        seen = set()
        for name in chosen:
            reference, floor, cap, identifier = self.rows[name]
            low_ask, high_bid = prices.extremes(reference, floor, cap)
            for day in range(470000, 471000):
                factor = prices.day_factor(identifier, day)
                seen.add(factor)
                ask, bid = prices.quote(reference, floor, cap, identifier, day)
                self.assertTrue(850 <= factor <= 1150 and low_ask <= ask and bid <= high_bid and ask >= bid, (identifier, day))
        self.assertEqual((min(seen), max(seen), len(seen)), (850, 1150, 301))
        # The same item on the same day is the same price for any spelling of its name.
        reference, floor, cap, identifier = self.rows['11 s_brass 0']
        self.assertEqual(prices.quote(reference, floor, cap, identifier.upper(), 470001),
                         prices.quote(reference, floor, cap, identifier, 470001))
        self.assertEqual(prices.counts(identifier.upper()), prices.counts(identifier))

    def test_the_prices_follow_the_stated_rules(self):
        rows = self.rows
        # Salvage: what a store pays (250, 1,000, 5,000) times 4, 10, 20. A worktable that makes one
        # for inf alone (Praetoria: 2,000 and 10,000) bounds what the NPC buyer pays to 85 % of that.
        self.assertEqual(rows['11 s_brass 0'][:3], (1000, 250, 1700))
        self.assertEqual(rows['11 s_ancientbone 0'][:3], (1000, 250, 0))
        self.assertEqual(rows['11 s_chemicalformula 0'][:3], (10000, 1000, 8500))
        self.assertEqual(rows['11 s_alchemicalgold 0'][:3], (10000, 1000, 0))
        self.assertEqual(rows['11 s_hamidongoo 0'][:3], (100000, 5000, 0))
        # Recipes: what a store pays times 2, 20, 50 (2,000 for the very rare); a store sells the
        # common ones, which bounds the NPC buyer again.
        self.assertEqual(rows['12 invention_damage_50 50'][:3], (232200, 116100, 394740))
        self.assertEqual(rows['12 aegis_a_50 50'][:3], (500000, 10000, 0))
        self.assertEqual(rows['12 hecatomb_a_50 50'][:3], (10000000, 5000, 0))
        self.assertEqual(rows['12 respec_recipe 1'][0], 10000000)
        # A crafted enhancement: the cheapest way to make it, plus a tenth. For a common one that
        # is the memorized recipe (half the fee, no recipe to buy).
        self.assertEqual(rows['5 boosts.crafted_damage.crafted_damage 49'][:3], ((232200 + 2 * 1000) * 11 // 10, 1, 0))
        self.assertEqual(rows['5 boosts.crafted_aegis_a.crafted_aegis_a 49'][0], 1212640)
        # Inspirations: a store's price (Small), twice what a store pays (Medium, Large), 5,000 (Super).
        self.assertEqual(rows['2 inspirations.small.respite 0'][:3], (50, 26, 41))
        self.assertEqual(rows['2 inspirations.small.awaken 0'][:3], (150, 1, 126))
        self.assertEqual(rows['2 inspirations.medium.good_luck 0'][:3], (400, 201, 0))
        self.assertEqual(rows['2 inspirations.large.phenomenal_luck 0'][:3], (1000, 501, 0))
        self.assertEqual(rows['2 inspirations.super.ultimate 0'][:3], (5000, 1, 0))
        # 14.0.21. Base salvage: as common invention salvage, what a store pays (100 or 200) times 4.
        self.assertEqual(rows['11 s_amulet 0'][:3], (400, 100, 0))
        self.assertEqual(rows['11 s_orichalcum 0'][:3], (400, 100, 0))
        self.assertEqual(rows['11 s_arcaneessence 0'][:3], (800, 200, 0))
        # An enhancement stores trade: the middle of what a store pays for it and what a store
        # charges (items.def: Buy 12,000 and Sell 30,000 for a level 25 single origin one). The NPC
        # seller never asks less than a store pays, the NPC buyer never more than 85 % of the price.
        self.assertEqual(rows['5 boosts.science_damage.science_damage 24'][:3], (21000, 12001, 25499))
        self.assertEqual(rows['5 boosts.generic_damage.generic_damage 0'][:3], (70, 41, 84))
        self.assertEqual(rows['5 boosts.generic_damage.generic_damage 52'][0], rows['5 boosts.generic_damage.generic_damage 51'][0] + 0)
        ask, bid = prices.extremes(*rows['5 boosts.science_damage.science_damage 24'][:3])
        self.assertTrue(12000 < bid * 900 // 1000 < ask < 30000, (ask, bid))       # better than a store both ways, never a profit

    def test_what_the_npcs_leave_alone(self):
        kinds = {}
        for name in self.rows:
            kinds[name.split(' ')[0]] = kinds.get(name.split(' ')[0], 0) + 1
        self.assertEqual(kinds, {'11': 108 + 174, '12': 19989, '5': 19917 + 15423, '2': 30})
        bought = sorted({name.split(' ')[1] for name in self.rows if name.startswith('5 ') and not name.startswith('5 boosts.crafted_')})
        self.assertEqual(len(bought), 291)
        self.assertTrue(all(sum(1 for level in range(60) if '5 %s %d' % (name, level) in self.rows) == 53 for name in bought))
        self.assertNotIn('5 boosts.science_damage.science_damage 53', self.rows)      # the auction house lists 0 to 52
        self.assertIn('11 s_abberanttech 0', self.rows)                              # base salvage (14.0.21)
        self.assertIn('5 boosts.natural_accuracy.natural_accuracy 20', self.rows)    # single origin (14.0.21)
        for absent in ('11 s_enhancementconverter 0', '11 s_meritreward 0', '11 s_architectticket 0',
                       '11 s_candycane 0',                                           # event salvage: no store has a price for it
                       '5 boosts.hamidon_damage.hamidon_damage 49', '5 boosts.generic_cone.generic_cone 10',   # special; a replaced name
                       '5 boosts.attuned_blasters_wrath_f.attuned_blasters_wrath_f 0',
                       '2 inspirations.small_dual.resurgence 0', '1 temporary_powers.temporary_powers.emp_glove 0'):
            self.assertNotIn(absent, self.rows)


@unittest.skipUnless(shutil.which('cc') or os.name == 'nt', 'no C compiler')
class MarketOnADesk(unittest.TestCase):
    def test_every_scenario_of_the_market_passes(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            desk.main()
        line = output.getvalue().strip()
        self.assertTrue(line.startswith('PASS: local market ('), line)
        self.assertIn('none lost anything', line)
        self.assertRegex(line, r'[1-9][0-9]* with no save under way: hero and slots exactly as saved')
        self.assertRegex(line, r'[1-9][0-9]* stops of the map server alone: exact')

    def test_the_scenarios_play_the_map_server_by_its_own_fee_rules(self):
        # calcAuctionSellFee and calcAuctionSoldFee (Common/auction/Auction.c) with defs/auctionconfig.def.
        self.assertEqual([desk.sell_fee(price) for price in (1, 99, 100, 101, 2000, 1000000)], [5, 5, 5, 5, 100, 50000])
        self.assertEqual(desk.sold_fee(6 * 1000, 900, 6), 6000 // 10 - 6 * 45)
        self.assertEqual(desk.sold_fee(60, 1, 6), 5)               # never under the least fee
        self.assertEqual(desk.sold_fee(0, 900, 0), 0)


class LayerContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.header = (OVERLAY / 'wine_local_market.h').read_text()
        cls.core = (OVERLAY / 'wine_local_market.c').read_text()
        cls.glue = (OVERLAY / 'wine_local_market_db.c').read_text()
        cls.contract = layer.local_market_contract()

    def test_the_packager_the_headers_and_the_guest_state_one_contract(self):
        contract = self.contract
        for key, name in (('environment_variable', 'COH_MARKET_ENVIRONMENT'), ('price_table_variable', 'COH_MARKET_PRICES_ENVIRONMENT'),
                          ('slots_file_variable', 'COH_MARKET_STATE_ENVIRONMENT'), ('acknowledgement', 'COH_MARKET_ACK'),
                          ('console_line_prefix', 'COH_MARKET_LINE'), ('price_table_header', 'COH_MARKET_PRICES_HEADER'),
                          ('slots_file_header', 'COH_MARKET_STATE_HEADER')):
            self.assertIn('#define %s "%s"' % (name, contract[key]), self.header, key)
        self.assertEqual((character.DBSERVER_MARKET_ENVIRONMENT, character.DBSERVER_MARKET_PRICES_ENVIRONMENT,
                          character.DBSERVER_MARKET_STATE_ENVIRONMENT, character.DBSERVER_MARKET_ACK, character.DBSERVER_MARKET_LINE),
                         (contract['environment_variable'], contract['price_table_variable'], contract['slots_file_variable'],
                          contract['acknowledgement'], contract['console_line_prefix'] + ' '))
        self.assertEqual(character.LOCAL_MARKET_PRICES, {'name': prices.TABLE_NAME, 'bytes': prices.TABLE_BYTES, 'sha256': prices.TABLE_SHA256})
        self.assertEqual(prices.HEADER, contract['price_table_header'])
        self.assertTrue(contract['disabled_by_default'] and contract['map_server_and_client_changed'] is False)
        receipt = layer.expected_receipt(ROOT)
        self.assertEqual(receipt['local_market_contract'], contract)
        self.assertEqual(character.digest_json(receipt), character.EXTERNAL_MAPS_BUILD_INPUT_SHA256)

    def test_the_c_rules_are_the_table_rules(self):
        for name, value in (('SPREAD_PM', prices.SPREAD_PM), ('SWING_PM', prices.SWING_PM), ('DAY_SECONDS', prices.DAY_SECONDS)):
            self.assertIn('#define %s %d\n' % (name, value), self.core)
        rules = self.contract['price_rules']
        self.assertEqual((rules['spread_per_mille'], rules['daily_swing_per_mille'], rules['day_seconds']),
                         (prices.SPREAD_PM, prices.SWING_PM, prices.DAY_SECONDS))
        self.assertIn('COH_MARKET_LOOKBACK_DAYS = %d,' % rules['lookback_days'], self.header)
        self.assertIn('"config sell_fee_pm 50 sold_fee_pm 100 min_fee 5 spread_pm %d swing_pm %d day_seconds %d"', self.core)
        self.assertIn('COH_MARKET_MAX_INF = %d' % prices.PRICE_LIMIT, self.header)
        self.assertIn('COH_MARKET_IDENTIFIER = %d,' % (prices.MAX_IDENTIFIER + 1), self.header)
        # The two mixing constants and the day multiplier of the daily factor.
        for constant in ('0x811c9dc5u', '0x01000193u', '0x7feb352du', '0x846ca68bu', '0x9e3779b1u'):
            self.assertIn(constant, self.core)

    def test_the_numbers_of_the_game_are_checked_when_the_dbserver_is_built(self):
        numbers = dict(re.findall(r'(COH_MARKET_[A-Z_]+) = (\d+)', self.header))
        self.assertEqual({name: int(numbers['COH_MARKET_' + name]) for name in (
            'STORED', 'FOR_SALE', 'SOLD', 'BIDDING', 'BOUGHT', 'SET_SIZE', 'ADD', 'GET', 'CHANGE_STATUS', 'CHANGE_AMOUNT',
            'GET_INF', 'GET_AMOUNT', 'NPC_BOUGHT', 'NPC_SOLD', 'RUN', 'ABORT', 'COMMIT', 'WAITING', 'YES', 'NO')},
            dict(STORED=desk.STORED, FOR_SALE=desk.FOR_SALE, SOLD=desk.SOLD, BIDDING=desk.BIDDING, BOUGHT=desk.BOUGHT,
                 SET_SIZE=desk.SET_SIZE, ADD=desk.ADD, GET=desk.GET, CHANGE_STATUS=desk.CHANGE_STATUS,
                 CHANGE_AMOUNT=desk.CHANGE_AMOUNT, GET_INF=desk.GET_INF, GET_AMOUNT=desk.GET_AMOUNT,
                 NPC_BOUGHT=desk.NPC_BOUGHT, NPC_SOLD=desk.NPC_SOLD, RUN=desk.RUN, ABORT=desk.ABORT, COMMIT=desk.COMMIT,
                 WAITING=desk.WAITING, YES=desk.YES, NO=desk.NO))
        for pair in ('AuctionInvItemStatus_Stored == COH_MARKET_STORED', 'AuctionInvItemStatus_Bought == COH_MARKET_BOUGHT',
                     'XactCmdType_AddInvItem == COH_MARKET_ADD', 'XactCmdType_GetAmtStored == COH_MARKET_GET_AMOUNT',
                     'XactCmdType_FulfillAutoBuy == COH_MARKET_NPC_BOUGHT', 'XactCmdType_FulfillAutoSell == COH_MARKET_NPC_SOLD',
                     'kXactUpdateType_Commit == COH_MARKET_COMMIT', 'kXactCmdRes_No == COH_MARKET_NO',
                     'MAX_AUCTION_STACK_SIZE == COH_MARKET_STACK', 'AUCTION_MAX_INFLUENCE == COH_MARKET_MAX_INF'):
            self.assertIn(pair, self.glue)
        self.assertEqual(self.glue.count('STATIC_ASSERT('), 1)      # one typedef: the macro names it the same each time
        # The same numbers in the game's own headers (never edited; read here).
        game = ROOT / 'upstream/ouroboros/Common/auction'
        if (game / 'Xact.h').is_file():
            xact, auction = (game / 'Xact.h').read_text(), (game / 'Auction.h').read_text()
            kinds = re.findall(r'^\s*(XactCmdType_\w+),', xact, re.M)
            self.assertEqual([kinds.index('XactCmdType_' + name) for name in (
                'SetInvSize', 'AddInvItem', 'GetInvItem', 'ChangeInvStatus', 'ChangeInvAmount', 'GetInfStored', 'GetAmtStored',
                'FulfillAutoBuy', 'FulfillAutoSell')], [3, 4, 5, 6, 7, 9, 10, 13, 14])
            status = re.findall(r'^\s*(AuctionInvItemStatus_\w+),', auction, re.M)
            self.assertEqual(status[:6], ['AuctionInvItemStatus_' + name for name in ('None', 'Stored', 'ForSale', 'Sold', 'Bidding', 'Bought')])

    def test_the_market_is_free_of_dbserver_headers_and_the_glue_never_forces_a_hero_online(self):
        self.assertEqual(re.findall(r'#include [<"]([^>"]+)[>"]', self.core),
                         ['wine_local_market.h', 'windows.h', 'stdio.h', 'stdlib.h', 'string.h'])
        # sendToEnt's third argument: 1 would load an absent hero onto a map server to deliver a line.
        self.assertEqual(re.findall(r'sendToEnt\(([^)]*)\)', self.glue), ['NULL, ident, 0, message'])
        # A hero's write is "in the database" when none of its writes is queued, asked per hero.
        self.assertIn('sqlIsAsyncWritePending(CONTAINER_ENTS, ident)', self.glue)
        self.assertNotIn('sqlFifoWorstQueueDepth', self.glue)       # reading it resets the idle wait's measure
        # Every function the dispatcher calls leaves the packet alone when the market is off.
        for name in re.findall(r'^int (cohDbLocalMarket\w+)\(Packet \*pak_in, NetLink \*link\)', self.glue, re.M):
            body = self.glue[self.glue.index('int %s(Packet *pak_in, NetLink *link)' % name):]
            body = body[:body.index('\n}\n')]
            self.assertLess(body.index('if (cohMarketMode() != 1)\n        return 0;'), body.index('pktGet'), name)
        self.assertEqual(len(re.findall(r'^int cohDbLocalMarket\w+\(Packet \*pak_in, NetLink \*link\)', self.glue, re.M)), 7)


class GuestSettings(unittest.TestCase):
    CONTRACT = layer.local_market_contract()

    def server(self, root, contract=CONTRACT, table=True):
        value = character.LocalCharacterServer.__new__(character.LocalCharacterServer)
        value.manual_atlas_startup = {'external_maps': {'build_input_sha256': 'd' * 64, 'local_market_contract': contract}}
        value.creation_report = {}
        value.ctx = SimpleNamespace(report={})
        assets, profile = root / 'assets', root / 'profile'
        assets.mkdir(exist_ok=True)
        profile.mkdir(exist_ok=True)
        if table:
            (assets / prices.TABLE_NAME).write_bytes(prices.committed_table())
        value.owner = SimpleNamespace(args=SimpleNamespace(assets=assets))
        value.profile = profile
        return value

    def test_the_dbserver_is_given_the_market_with_the_option_the_layer_and_the_pinned_table(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            value = self.server(root)
            environment = {'COH_WINE_DB_LOCAL_MARKET': '0', 'COH_WINE_DB_LOCAL_MARKET_STATE': 'inherited'}
            with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: '1', 'COH_UNLOCK_ALL': '1'}):
                record = value.dbserver_local_market_environment(environment)
            self.assertEqual(environment, {
                'COH_WINE_DB_LOCAL_MARKET': '1',
                'COH_WINE_DB_LOCAL_MARKET_PRICES': character.base.windows_path(root / 'assets' / prices.TABLE_NAME),
                'COH_WINE_DB_LOCAL_MARKET_STATE': character.base.windows_path(root / 'profile' / 'local-market.txt')})
            self.assertTrue(record['enabled'] and record['requested'] and record['supported_by_the_dbserver'] and record['unlock_all_requested'])
            self.assertEqual(record['slots_file'], {'name': 'local-market.txt', 'present_at_start': False, 'bytes_at_start': 0})
            self.assertIs(value.ctx.report['local_market'], record)
            self.assertIs(value.creation_report['local_market'], record)
            # The slots stay beside the saved game's database, in the folder the app keeps whole.
            self.assertEqual(character.LOCAL_MARKET_SLOTS_NAME, 'local-market.txt')
            (root / 'profile' / 'local-market.txt').write_text('x' * 40)
            with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: '1'}):
                again = value.dbserver_local_market_environment({})
            self.assertEqual(again['slots_file'], {'name': 'local-market.txt', 'present_at_start': True, 'bytes_at_start': 40})
            self.assertFalse(again['unlock_all_requested'])

    def test_nothing_is_given_otherwise(self):
        cases = (('0', self.CONTRACT, True, 'not_requested'), ('', self.CONTRACT, True, 'not_requested'),
                 ('1', None, True, 'dbserver_without_the_market'),
                 ('1', dict(self.CONTRACT, acknowledgement='another line'), True, 'dbserver_without_the_market'),
                 ('1', dict(self.CONTRACT, slots_file_variable='ANOTHER'), True, 'dbserver_without_the_market'),
                 ('1', self.CONTRACT, False, 'price_table_missing_or_different'))
        for option, contract, table, reason in cases:
            with self.subTest(reason=reason, option=option), tempfile.TemporaryDirectory() as temporary:
                value = self.server(Path(temporary), contract, table)
                environment = {'COH_WINE_DB_LOCAL_MARKET': '1', 'COH_WINE_DB_LOCAL_MARKET_PRICES': 'x', 'COH_WINE_DB_LOCAL_MARKET_STATE': 'y'}
                with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: option}):
                    record = value.dbserver_local_market_environment(environment)
                self.assertEqual(environment, {})
                self.assertEqual((record['enabled'], record['reason']), (False, reason))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name, damage, reason in (
                    ('changed table', lambda: (root / 'assets' / prices.TABLE_NAME).write_bytes(prices.committed_table()[:-1] + b'\r'),
                     'price_table_missing_or_different'),
                    ('linked slots', lambda: ((root / 'assets' / prices.TABLE_NAME).write_bytes(prices.committed_table()),
                                              (root / 'profile' / 'local-market.txt').symlink_to(root / 'elsewhere')),
                     'slots_file_is_not_a_private_file')):
                value = self.server(root)
                damage()
                environment = {}
                with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: '1'}):
                    record = value.dbserver_local_market_environment(environment)
                self.assertEqual((environment, record['reason']), ({}, reason), name)
            (root / 'profile' / 'local-market.txt').unlink()
            deep = root / ('d' * 120) / ('e' * 90)
            deep.mkdir(parents=True)
            value = self.server(deep)
            with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: '1'}):
                record = value.dbserver_local_market_environment(environment := {})
            self.assertEqual((environment, record['reason']), ({}, 'path_too_long'))
        self.assertEqual(character.LOCAL_MARKET_PATH_LIMIT, 199)
        self.assertIn('return length > 0 && length < 200', (OVERLAY / 'wine_local_market.c').read_text())

    def test_the_console_lines_are_counted_once_each_as_they_arrive(self):
        with tempfile.TemporaryDirectory() as temporary:
            value = self.server(Path(temporary))
            with patch.dict(os.environ, {character.LOCAL_MARKET_ENV: '1'}):
                record = value.dbserver_local_market_environment({})
            output = bytearray(b'DbServer Ready.\n')
            value.process = SimpleNamespace(output=output)
            self.assertIs(value.note_local_market(output)['acknowledged'], False)
            output += (b'\n' + character.DBSERVER_MARKET_ACK.encode() + b'\nCOH_LOCAL_MARKET_V1 ready heroes=2 slots=7 put_back=1\n'
                       b'COH_LOCAL_MARKET_V1 login ident=5 slots=0\nCOH_LOCAL_MARKET_V1 inventory ident=5 slots=0 batch_bytes=2595')
            value.note_local_market(output)
            self.assertEqual((record['acknowledged'], record['ready'], record['lines']),
                             (True, {'heroes': '2', 'slots': '7', 'put_back': '1'}, {'ready': 1, 'login': 1}))
            output += b'01\nCOH_LOCAL_MARKET_V1 run xid=1 ident=5 type=4 slot=1\nother line\nCOH_LOCAL_MARKET_V1 commit xid=1 ident=5 type=4 slot=1\n'
            value.note_local_market(output)
            value.note_local_market(output)                 # nothing new: nothing counted twice
            self.assertEqual(record['lines'], {'ready': 1, 'login': 1, 'inventory': 1, 'run': 1, 'commit': 1})
            self.assertEqual(record['last_inventory'], {'ident': '5', 'slots': '0', 'batch_bytes': '259501'})
            output += b'COH_LOCAL_MARKET_V1 off reason=slots_file: it is left as it is\n'
            self.assertEqual(value.tick_local_market(now=True)['off'], 'reason=slots_file: it is left as it is')
            self.assertIsNone(value.tick_local_market())    # ten seconds apart unless asked
            # The existing look at the DbServer's console takes the market's lines with it.
            output += b'COH_LOCAL_MARKET_V1 login ident=6 slots=2\n'
            value.note_dbserver_acknowledgements('DbServer Ready.')
            self.assertEqual(record['lines']['login'], 2)
            # 14.0.21: each write of the slots file, a refused item no trader deals in, and the file as it is now.
            self.assertEqual((record['slots_file']['present_at_last_look'], record['slots_file']['bytes_at_last_look']), (False, 0))
            self.assertNotIn('slots_written', record)
            (Path(temporary) / 'profile' / 'local-market.txt').write_bytes(b'x' * 321)
            output += (b'COH_LOCAL_MARKET_V1 untraded ident=5 item=5 Boosts.Hamidon_Damage.Hamidon_Damage 49\n'
                       b'COH_LOCAL_MARKET_V1 slots written heroes=2 slots=7\nCOH_LOCAL_MARKET_V1 slots saved again\n'
                       b'COH_LOCAL_MARKET_V1 slots written heroes=2 slots=8\n')
            value.note_local_market(output)
            self.assertEqual((record['slots_written'], record['last_slots_written'], record['lines']['slots']), (2, {'heroes': '2', 'slots': '8'}, 3))
            self.assertEqual((record['untraded_refused'], record['last_untraded']), (1, '5 Boosts.Hamidon_Damage.Hamidon_Damage 49'))
            self.assertEqual((record['slots_file']['present_at_last_look'], record['slots_file']['bytes_at_last_look'],
                              record['slots_file']['present_at_start']), (True, 321, False))
            # The lines the market prints are these (the DbServer's own source).
            market = (OVERLAY / 'wine_local_market.c').read_text()
            self.assertIn('_snprintf(text, sizeof(text), "slots written heroes=%d slots=%d", g_hero_count, slots);', market)
            self.assertIn('_snprintf(text, sizeof(text), "untraded ident=%d item=%s", ident, request->identifier);', market)
        # A session whose market is off, or a server object without a console, reads nothing.
        value = character.LocalCharacterServer.__new__(character.LocalCharacterServer)
        value.creation_report = {'local_market': {'enabled': False, 'lines': {}}}
        self.assertEqual(value.note_local_market(bytearray(b'COH_LOCAL_MARKET_V1 login ident=5 slots=0\n'))['lines'], {})
        self.assertIsNone(value.tick_local_market(now=True))

    def test_the_session_looks_while_it_runs_and_when_it_ends(self):
        creation = (ROOT / 'android/guest/character_creation_diagnostic.py').read_text()
        between = creation[creation.index('    def between_polls(self):'):]
        self.assertIn("look = getattr(self.local_server, 'tick_local_market', None)", between[:between.index('\n    def ', 10)])
        login = (ROOT / 'android/guest/local_login_server.py').read_text()
        collect = login[login.index('    def collect(self, target):'):]
        self.assertLess(collect.index("look = getattr(self, 'tick_local_market', None)"), collect.index("'local-dbserver-console.txt'"))
        server = (ROOT / 'android/guest/local_character_server.py').read_text()
        environment = server[server.index('    def dbserver_environment(self, environment):'):]
        self.assertIn('self.dbserver_local_market_environment(environment)', environment[:environment.index('\n    def ', 10)])


class AppAndCi(unittest.TestCase):
    def test_the_app_carries_the_table_and_the_option(self):
        import build_thor_apk
        import stage_app_assets
        self.assertEqual(stage_app_assets.local_market_table(), {'market-prices.txt': prices.committed_table()})
        self.assertIn('market-prices.txt', build_thor_apk.ADDED_RUNTIME)
        self.assertEqual((build_thor_apk.VERSION_NAME, build_thor_apk.VERSION_CODE, build_thor_apk.APK_NAME),
                         ('14.0.21', 136, 'COH-Atlas-Gameplay-14.0.21.apk'))
        stage = (ROOT / 'armport/app/stage_app_assets.py').read_text()
        self.assertIn('generated.update(market_payload)\n    zone_payloads = zone_payloads + tuple(market_payload)', stage)
        activity = (JAVA / 'ClientActivity.java').read_text()
        self.assertIn('localMarket.setText("Auction house (NPC traders buy and sell at prices that move each in-game day; '
                      'type /ah or visit an auctioneer; needs Unlock all power sets/costume options to trade)");', activity)
        # 14.0.20: on by default (owner on the Thor, 2026-12-23, option still off: "it did not list anything").
        runtime = (JAVA / 'ClientRuntime.java').read_text()
        self.assertIn('.getBoolean("local-market", true);', runtime)
        self.assertIn('{"local-market",localMarketEnabled(context),true}', runtime)
        ticked = activity[activity.index('private CheckBox[] recommendedTicked()'):activity.index('private CheckBox[] recommendedUnticked()')]
        self.assertIn('localMarket', ticked)
        self.assertIn('ClientRuntime.setLocalMarketEnabled(this,checked);recommendedChanged();', activity)
        # The table is pinned by its bytes: git must never change its line ends (a Windows
        # checkout would). The build job's partial checkout has no .gitattributes file to read
        # (git itself still reads the rule from its index there).
        attributes = ROOT / '.gitattributes'
        if attributes.is_file():
            self.assertIn('armport/content/local-market/market-prices.txt -text', attributes.read_text())

    def test_ci_runs_the_market_with_unlock_all_and_reaches_it_by_typed_commands(self):
        import interactive_host as host
        import character_reopen_host_smoke as reopen
        names = ('COH_SINGLE_PLAYER_PROBE', 'COH_SINGLE_PLAYER_PROBE_PART', reopen.BASE_PROBE_ENV, reopen.MISSION_PROBE_ENV)
        clean = {name: '' for name in names}
        with patch.dict(os.environ, dict(clean, COH_SINGLE_PLAYER_PROBE='1')):
            self.assertEqual(host.single_player_probe_options(), ['COH_PRIMALIST=1', 'COH_UNLOCK_ALL=1'])
            self.assertTrue(host.local_market_requested() and reopen.market_probe_requested())
            actions = reopen.stock_travel_actions()
            typed = [action[1] for action in actions if action[0] == 'command']
            self.assertEqual(typed[:3], ['/auc_getinv', '/ah', '/ah'])
            self.assertEqual(actions[:len(reopen.market_probe_actions())], reopen.market_probe_actions())
            # Each command is typed into an opened chat line and sent; the window is given time.
            kinds = [action[0] for action in reopen.market_probe_actions()]
            self.assertEqual(kinds, ['key', 'command', 'key', 'pause'] * 3 + ['move'])
        with patch.dict(os.environ, dict(clean, COH_SINGLE_PLAYER_PROBE='1', COH_SINGLE_PLAYER_PROBE_PART='unlock')):
            self.assertTrue(host.local_market_requested() and reopen.market_probe_requested())
        with patch.dict(os.environ, dict(clean, COH_SINGLE_PLAYER_PROBE='1', COH_SINGLE_PLAYER_PROBE_PART='primalist')):
            self.assertEqual(host.single_player_probe_options(), ['COH_PRIMALIST=1'])
            self.assertFalse(host.local_market_requested() or reopen.market_probe_requested())
        # The mission probe runs with the option too (no account unlock: nothing is typed at it).
        with patch.dict(os.environ, dict(clean, **{reopen.MISSION_PROBE_ENV: '1'})):
            self.assertTrue(host.local_market_requested())
            self.assertFalse(reopen.market_probe_requested())
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        if local_market_requested():\n            require(args.external_maps_dbserver is not None, "
                      "'The local market needs the external-maps DbServer')\n"
                      "            command.insert(command.index('/usr/bin/python3'), 'COH_LOCAL_MARKET=1')\n", source)
        # 14.0.20: and every session of the game's own zone travel, as the app's default now is.
        with patch.dict(os.environ, dict(clean, COH_STOCK_TRAVEL='1')):
            self.assertTrue(host.local_market_requested())
            self.assertFalse(reopen.market_probe_requested())
        with patch.dict(os.environ, dict(clean, COH_STOCK_TRAVEL='')):
            self.assertFalse(host.local_market_requested() or reopen.market_probe_requested())
            self.assertNotIn('/ah', [action[1] for action in reopen.stock_travel_actions() if action[0] == 'command'])

    def test_the_driver_types_every_command_its_action_lists_name(self):
        """The first chain of 14.0.19 lost its Primalist stage here (run 51180749106, in the reopen):
        the market probe listed /auc_getinv and /ah, and the driver's own list of the commands it may
        type did not hold them ("Unexpected graphical fixture text"). Every command of every action
        list the reopen driver can be given is typed through the driver's own method here."""
        import character_reopen_host_smoke as reopen
        driver = reopen.ReopenInteraction.__new__(reopen.ReopenInteraction)
        names = ('COH_SINGLE_PLAYER_PROBE', 'COH_SINGLE_PLAYER_PROBE_PART', reopen.BASE_PROBE_ENV, reopen.MISSION_PROBE_ENV,
                 reopen.CONTROLLER_PROBE_ENV, reopen.RELOG_PROBE_ENV)
        clean = {name: '' for name in names}
        settings = ({}, {'COH_SINGLE_PLAYER_PROBE': '1'},
                    {'COH_SINGLE_PLAYER_PROBE': '1', 'COH_SINGLE_PLAYER_PROBE_PART': 'unlock'},
                    {'COH_SINGLE_PLAYER_PROBE': '1', 'COH_SINGLE_PLAYER_PROBE_PART': 'primalist'},
                    {reopen.MISSION_PROBE_ENV: '1', reopen.CONTROLLER_PROBE_ENV: '1', reopen.RELOG_PROBE_ENV: '1'},
                    {reopen.BASE_PROBE_ENV: '1'}, {reopen.RELOG_PROBE_ENV: '1'})
        typed, lists = set(), 0
        for setting in settings:
            for stock_travel, switch in ((True, False), (True, True), (False, False)):
                with patch.dict(os.environ, dict(clean, **setting)):
                    actions = list(reopen.reopen_actions(stock_travel=stock_travel, switch=switch)) + reopen.screen_ask_actions()
                lists += 1
                for action in actions:
                    if action[0] != 'command':
                        continue
                    with patch.object(reopen.character, 'key') as key:
                        reopen.ReopenInteraction.fixture_text(driver, object(), action[1])      # raises for a text it may not type
                    self.assertEqual(''.join(chr(call.args[1]) for call in key.call_args_list), action[1], action[2])
                    typed.add(action[1])
        self.assertEqual(lists, 21)
        self.assertLessEqual({'/auc_getinv', '/ah', '/stuck', '/quittologin', '/mapmove 101', '/exitmission', reopen.SCREEN_ASK}, typed)
        self.assertEqual(set(reopen.MARKET_PROBE_COMMANDS), {'/auc_getinv', '/ah'})
        # A text that no list names is still refused.
        for text in ('/ah now', '/auc_reminv 1', 'hello'):
            with patch.object(reopen.character, 'key'), self.assertRaises(Exception):
                reopen.ReopenInteraction.fixture_text(driver, object(), text)

    def test_a_session_with_the_market_must_show_it_on_and_one_login(self):
        import interactive_host as host
        good = {'format': 1, 'requested': True, 'supported_by_the_dbserver': True, 'enabled': True, 'reason': None,
                'acknowledged': True, 'ready': {'heroes': '0', 'slots': '0', 'put_back': '0'}, 'off': None,
                'lines': {'ready': 1, 'login': 1, 'inventory': 1}, 'unlock_all_requested': True,
                'price_table': dict(character.LOCAL_MARKET_PRICES),
                'slots_file': {'name': 'local-market.txt', 'present_at_start': False, 'bytes_at_start': 0}}
        self.assertIs(host.require_local_market({'local_market': good}), good)
        self.assertIs(host.require_local_market({'character_reopen': {'local_market': good}}), good)
        summary = host.market_summary({'character_creation': {'local_market': good}})
        self.assertEqual(summary['lines'], {'inventory': 1, 'login': 1, 'ready': 1})
        self.assertEqual(summary['price_table']['sha256'], prices.TABLE_SHA256[:16])
        self.assertLess(len(host.ci_notice({'session': 'reopen', 'market': summary})), 2000)
        for change in (dict(acknowledged=False), dict(ready=None), dict(off='reason=price_table'), dict(lines={'ready': 1})):
            with self.assertRaises(Exception):
                host.require_local_market({'local_market': dict(good, **change)})
        # Not asked for, or not given to the DbServer: nothing to require, nothing to print.
        off = dict(good, requested=False, enabled=False, reason='not_requested', acknowledged=None, ready=None, lines={})
        self.assertIs(host.require_local_market({'local_market': off}), off)
        self.assertIsNone(host.market_summary({'local_market': off}))
        self.assertIsNone(host.require_local_market({}))
        self.assertIsNone(host.market_summary(None))
        # A session CI runs with the option must have been given the market.
        self.assertIs(host.require_local_market({'local_market': good}, True), good)
        for report in ({}, {'local_market': off},
                       {'local_market': dict(off, requested=True, reason='dbserver_without_the_market')},
                       {'local_market': dict(off, requested=True, reason='price_table_missing_or_different')}):
            with self.assertRaises(Exception):
                host.require_local_market(report, True)


if __name__ == '__main__':
    unittest.main()
