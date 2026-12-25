#!/usr/bin/env python3
"""The local market's price table (14.0.19), built from the pinned game data.

The device has no AuctionServer. Its DbServer answers the game's auction requests
itself (database/external-maps: wine_local_market.c) and stands in for the other
players with an NPC seller and an NPC buyer. This module writes the one file that
code prices from, market-prices.txt: one row for every item the NPCs trade, with

  ref    the reference price, from the item's rarity and level in the game data
  floor  the most a store pays for the item: the NPC seller never asks less
  cap    85 % of the least a store or worktable charges for it (0: none sells
         it): the NPC buyer never pays more

and the identifier exactly as the map server builds it (Common/auction/AuctionData.c:
"<tray type> <name> <level>"). Each in-game day (1,800 s) both NPC prices move by
the same factor f, 0.850 to 1.150, a hash of the item and the day:

  ask = max(floor, ceil(ref * 1.15 * f))        what the NPC seller wants
  bid = min(cap, floor(ref * 0.85 * f))         what the NPC buyer pays

The lowest ask of any day (0.9775 ref) is never under the highest bid of any day,
and the game takes a tenth of every sale (defs/auctionconfig.def), so buying to
sell again loses money on one day and across days. The same is checked for every
recipe in the data whose parts the NPC seller offers: what it makes never sells
for more than the parts, the recipe and the crafting fee cost.

What the NPCs trade: invention and base salvage, the tradeable Drop recipes, the
crafted enhancements those recipes make, the enhancements stores trade (training,
dual and single origin, at every level the auction house lists) and the Small to
Super inspirations. Attuned and special enhancements, event salvage and the four
transporter powers are not in the table: the DbServer refuses a listing or a bid
for one (14.0.21; until then it took it and it waited for good).

  python3 armport/server/local_market_prices.py --out DIR     writes DIR/market-prices.txt
  python3 armport/server/local_market_prices.py --summary     prints counts and the digest

The table of the pinned data is kept as armport/content/local-market/market-prices.txt
(TABLE_SHA256); the app is staged from that file.
"""
import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'upstream/i24/data'
TABLE_NAME = 'market-prices.txt'
HEADER = 'COH_LOCAL_MARKET_PRICES_V1'

# Tray item types of the identifiers (Common/gameComm/trayCommon.h).
TYPE_INSPIRATION, TYPE_ENHANCEMENT, TYPE_SALVAGE, TYPE_RECIPE = 2, 5, 11, 12
KIND_LABELS = {TYPE_SALVAGE: 'salvage', TYPE_RECIPE: 'recipes', TYPE_ENHANCEMENT: 'enhancements',
               TYPE_INSPIRATION: 'inspirations'}

# Per mille, written into the table for the DbServer: the half spread between the NPC prices and
# their reference, the daily swing, and the length of an in-game day (DAY_TIMESCALE 48).
SPREAD_PM, SWING_PM, DAY_SECONDS = 150, 150, 1800
FEES = {'sell_fee_pm': 50, 'sold_fee_pm': 100, 'min_fee': 5}   # must equal defs/auctionconfig.def

# Reference price = what a store pays for the item (SellAmount, SellToVendor) times:
SALVAGE_FACTOR = {'Common': 4, 'Uncommon': 10, 'Rare': 20}
RECIPE_FACTOR = {'Common': 2, 'Uncommon': 20, 'Rare': 50, 'VeryRare': 2000}
# A respec would otherwise cost 57,500: priced as the rare thing it is.
RECIPE_REFERENCE = {'respec_recipe': 10_000_000}
# A crafted enhancement: the cheapest way to make it (recipe, crafting fee, salvage) plus a tenth.
CRAFTED_PREMIUM_PM = 1100
# 14.0.21 (Thor, 2026-12-23: a bid for base salvage was taken and waited for good): base salvage is
# priced as common invention salvage is, and an enhancement stores trade at the middle of what a
# store pays for it and what a store charges (items.def Buy and Sell), at the level indexes the
# auction house lists for an enhancement that is not crafted (AuctionData.c: 0 to 52).
BOUGHT_LEVELS = 53
# Inspirations: what a store charges (Small), twice what a store pays (Medium, Large), a flat price.
INSPIRATION_SETS = ('Small', 'Medium', 'Large', 'Super')
SUPER_INSPIRATION_REFERENCE = 5000
CAP_PM = 850
PRICE_LIMIT = 2_000_000_000             # AUCTION_MAX_INFLUENCE
MAX_IDENTIFIER = 119

# The table of the pinned data (upstream/i24 d51533ec). A change of the data or of the rules above
# changes every price in the game: the builder and the tests refuse another table. The table
# itself is kept in the repository (COMMITTED), so that staging the app needs no game data.
TABLE_SHA256 = 'ff50f0edda067decf3a2365510d2e29f4c37e8bfbfb05793fba48791a5439754'
TABLE_BYTES, TABLE_ROWS = 3369125, 55641
# Of those rows (14.0.21): base salvage, and enhancements stores trade (291 at 53 levels each).
BASE_SALVAGE_ROWS, BOUGHT_ENHANCEMENT_ROWS = 174, 15423
COMMITTED = ROOT / 'armport/content/local-market' / TABLE_NAME


class MarketDataError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise MarketDataError(message)


def leading_int(text, default=None):
    match = re.match(r'\s*(-?\d+)', text or '')
    return int(match.group(1)) if match else default


def blocks(path, head):
    """Head Name { key value... } blocks of a def file: (name, {key: [values]}) in file order."""
    text = Path(path).read_text(encoding='latin-1')
    for match in re.finditer(r'^%s[ \t]*(\S*)[ \t]*\r?\n?\{(.*?)^\}' % re.escape(head), text, re.S | re.M):
        fields = {}
        for line in match.group(2).split('\n'):
            parts = line.strip().split(None, 1)
            if not parts or parts[0].startswith('//'):
                continue
            fields.setdefault(parts[0], []).append(parts[1].strip() if len(parts) > 1 else '')
        yield match.group(1), fields


def first(fields, key, default=''):
    return fields.get(key, [default])[0]


def ceil_div(value, divisor):
    return -(-value // divisor)


def auction_config(data=DATA):
    text = (Path(data) / 'defs/auctionconfig.def').read_text(encoding='latin-1')
    values = {key: re.search(r'^\s*%s\s+([0-9.]+)' % key, text, re.M) for key in ('SellFeePercent', 'BuyFeePercent', 'MinFee')}
    require(all(values.values()), 'defs/auctionconfig.def does not hold the three fee settings')
    return {'sell_fee_pm': int(Decimal(values['SellFeePercent'].group(1)) * 1000),
            'sold_fee_pm': int(Decimal(values['BuyFeePercent'].group(1)) * 1000),
            'min_fee': int(values['MinFee'].group(1))}


# ---- the two NPC prices ----

def fnv1a(text):
    value = 0x811c9dc5
    for byte in text.lower().encode('latin-1'):
        value = ((value ^ byte) * 0x01000193) & 0xffffffff
    return value


def mix(value):
    value &= 0xffffffff
    value ^= value >> 16
    value = (value * 0x7feb352d) & 0xffffffff
    value ^= value >> 15
    value = (value * 0x846ca68b) & 0xffffffff
    value ^= value >> 16
    return value


def day_factor(identifier, day):
    """Per mille, 850 to 1150: the same for the ask and the bid of one item on one day."""
    return 1000 - SWING_PM + mix(fnv1a(identifier) ^ ((day * 0x9e3779b1) & 0xffffffff)) % (2 * SWING_PM + 1)


def prices_at(reference, floor, cap, factor):
    ask = max(floor, ceil_div(reference * (1000 + SPREAD_PM) * factor, 1_000_000))
    bid = reference * (1000 - SPREAD_PM) * factor // 1_000_000
    if cap:
        bid = min(bid, cap)
    return min(ask, PRICE_LIMIT), bid


def quote(reference, floor, cap, identifier, day):
    """(ask, bid) of one item on one day, as the DbServer computes them."""
    return prices_at(reference, floor, cap, day_factor(identifier, day))


def extremes(reference, floor, cap):
    """(lowest ask, highest bid) over every day."""
    return prices_at(reference, floor, cap, 1000 - SWING_PM)[0], prices_at(reference, floor, cap, 1000 + SWING_PM)[1]


def counts(identifier):
    """(for sale, bidding) shown beside an item: the same every day, 20 to 99 each."""
    value = fnv1a(identifier)
    return 20 + value % 80, 20 + (value >> 8) % 80


def identifier_of(kind, name, level):
    return '%d %s %d' % (kind, name, level)


# ---- the game data ----

def store_prices(data=DATA):
    """{(power full name lower-cased, level): (most a store pays, least a store charges)}; 0 = none.

    A store pays ceil(Buy * markup) and charges ceil(Sell * markup) (Common/gameData/store.c), the
    markup being a float: one more and one less than the exact figure cover its rounding."""
    buys, sells = {}, {}
    for _, fields in blocks(Path(data) / 'defs/stores/stores.def', 'Store'):
        for key, table, pick in (('Buy', buys, max), ('Sell', sells, min)):
            for value in fields.get(key, []):
                parts = value.split()
                require(len(parts) == 2, 'Unreadable store department line: ' + value)
                markup = Decimal(parts[1])
                table[parts[0]] = pick(table[parts[0]], markup) if parts[0] in table else markup
    result = {}
    for _, fields in blocks(Path(data) / 'defs/stores/items.def', 'Item'):
        power = first(fields, 'Power').split()
        if len(power) not in (3, 4):
            continue
        level = leading_int(power[3], 0) if len(power) == 4 else 0
        buy, sell = leading_int(first(fields, 'Buy'), 0), leading_int(first(fields, 'Sell'), 0)
        departments = [name.strip() for name in first(fields, 'Departments').split(',') if name.strip()]
        pays = max([int((buy * buys[name]).to_integral_value(rounding='ROUND_CEILING')) + 1
                    for name in departments if name in buys and buy > 0] or [0])
        charges = min([int((sell * sells[name]).to_integral_value(rounding='ROUND_CEILING')) - 1
                       for name in departments if name in sells and sell > 0] or [0])
        key = ('.'.join(power[:3]).lower(), level)
        old = result.get(key, (0, 0))
        result[key] = (max(old[0], pays), min(value for value in (old[1], charges) if value) if (old[1] or charges) else 0)
    return result


def salvage_rows(data=DATA):
    """[(name, reference, floor)] of the invention and base salvage a store pays for and the auction house admits."""
    rows = []
    for _, fields in blocks(Path(data) / 'defs/invention/salvage.salvage', 'Salvage'):
        name, kind, rarity = first(fields, 'Name'), first(fields, 'Type'), first(fields, 'Rarity')
        vendor = leading_int(first(fields, 'SellAmount'), 0)
        flags = first(fields, 'Flags')
        require(name and re.fullmatch(r'[A-Za-z0-9_]+', name), 'A salvage name is not a plain word: ' + repr(name))
        # Base salvage stopped dropping, but the auction house lists it and heroes hold it (14.0.21).
        # Event salvage (Token) has no price of a store to start from: it stays out.
        if kind not in ('Invention', 'Base') or 'NoAuction' in flags or 'NoTrade' in flags or vendor <= 0 or rarity not in SALVAGE_FACTOR:
            continue
        rows.append((name, vendor * SALVAGE_FACTOR[rarity], vendor))
    require(len({name.lower() for name, _, _ in rows}) == len(rows), 'Salvage is defined twice')
    return rows


def base_salvage_names(data=DATA):
    return {first(fields, 'Name').lower() for _, fields in blocks(Path(data) / 'defs/invention/salvage.salvage', 'Salvage')
            if first(fields, 'Type') == 'Base'}


def replaced_power_names(data=DATA):
    """Names the game replaces by others (defs/replacepowernames.def, Power blocks): the auction house leaves such an enhancement out."""
    text = (Path(data) / 'defs/replacepowernames.def').read_text(encoding='latin-1')
    return {name.lower() for name in re.findall(r'(?m)^\s*Old\s+(\S+)', text)}


def bought_enhancement_rows(stores, data=DATA):
    """[(full name, level index, reference, floor, cap)] of the enhancements stores trade: training, dual and single origin."""
    data = Path(data)
    replaced = replaced_power_names(data)
    tradeable = {}
    rows = []
    for _, fields in blocks(data / 'defs/stores/items.def', 'Item'):
        power = first(fields, 'Power').split()
        if len(power) != 4 or power[0] != 'Boosts' or power[1].lower().startswith(('crafted_', 'attuned_')):
            continue
        full = '.'.join(power[:3])
        level = leading_int(power[3], -1)
        buy, sell = leading_int(first(fields, 'Buy'), 0), leading_int(first(fields, 'Sell'), 0)
        require(re.fullmatch(r'Boosts\.[A-Za-z0-9_]+\.[A-Za-z0-9_]+', full) and level >= 0, 'Unexpected store enhancement: ' + ' '.join(power))
        if level >= BOUGHT_LEVELS or power[2].lower() in replaced:
            continue
        if full.lower() not in tradeable:
            # The power's own definition: an account-bound or untradeable one is not listed.
            path = data / 'defs/powers' / ('boosts_%s.powers' % power[1].lower())
            require(path.is_file(), 'A store enhancement has no definition: ' + full)
            found = [body for name, body in blocks(path, 'Power') if name.lower() == full.lower()]
            require(len(found) == 1, 'A store enhancement is not defined once: ' + full)
            tradeable[full.lower()] = (first(found[0], 'BoostAccountBound').lower() != 'true'
                                       and first(found[0], 'BoostTradeable').lower() != 'false')
        if not tradeable[full.lower()]:
            continue
        require(0 < buy < sell, 'A store enhancement is not bought for less than it is sold: ' + full)
        pays, charges = stores.get((full.lower(), level), (0, 0))
        rows.append((full, level, (buy + sell) // 2, max(1, pays, buy), (charges or sell) * CAP_PM // 1000))
    require(len({(name.lower(), level) for name, level, _, _, _ in rows}) == len(rows), 'A store enhancement is listed twice')
    return rows


def recipes(data=DATA):
    """Every DetailRecipe of defs/invention/*.recipe as a dict (sorted files, file order)."""
    result = []
    for path in sorted((Path(data) / 'defs/invention').glob('*.recipe')):
        for name, fields in blocks(path, 'DetailRecipe'):
            require(re.fullmatch(r'[A-Za-z0-9_]+', name), 'A recipe name is not a plain word: ' + repr(name))
            components = []
            for value in fields.get('SalvageComponent', []):
                parts = value.split()
                require(len(parts) >= 2 and (leading_int(parts[0]) or 0) > 0, 'Unreadable salvage component in ' + name)
                components.append((leading_int(parts[0]), parts[1]))
            result.append({'name': name, 'file': path.name, 'type': first(fields, 'Type'),
                           'level': leading_int(first(fields, 'Level'), 0), 'rarity': first(fields, 'Rarity'),
                           'flags': first(fields, 'Flags'), 'vendor': leading_int(first(fields, 'SellToVendor'), 0),
                           'store': leading_int(first(fields, 'BuyFromVendor'), 0),
                           'creation': max(0, leading_int(first(fields, 'CreationCost'), 0)),
                           'reward': first(fields, 'EnhancementReward'), 'recipe_reward': first(fields, 'RecipeReward'),
                           'table_reward': [value.strip() for value in first(fields, 'TableReward').split(',') if value.strip()],
                           'other_parts': any(key in fields for key in ('PowerComponent', 'AdditionalComponents')),
                           'other_rewards': any(key in fields for key in ('PowerReward', 'IncarnateReward', 'Reward')),
                           'salvage': components})
    require(len({recipe['name'].lower() for recipe in result}) == len(result), 'A recipe is defined twice')
    return result


def recipe_reference(recipe):
    """The reference price of a Drop recipe, or None when the NPCs do not trade it."""
    # auctiondata_Init admits Type Drop without NoTrade; the identifier is "12 <name> <level>".
    if recipe['type'] != 'Drop' or 'NoTrade' in recipe['flags']:
        return None
    override = RECIPE_REFERENCE.get(recipe['name'].lower())
    if override:
        return override
    factor = RECIPE_FACTOR.get(recipe['rarity'])
    if factor is None or recipe['vendor'] <= 0:
        return None
    return recipe['vendor'] * factor


def crafted_key(recipe):
    """(reward lower-cased, level index) of the crafted enhancement a recipe makes, or None."""
    reward = recipe['reward']
    if not reward or recipe['level'] < 1:
        return None
    parts = reward.split('.')
    require(len(parts) == 3 and parts[0] == 'Boosts' and re.fullmatch(r'[A-Za-z0-9_.]+', reward),
            'An enhancement reward is not Boosts.<set>.<power>: ' + repr(reward))
    if not parts[1].lower().startswith('crafted_'):
        return None                     # attuned and store-origin rewards are not crafted sets
    # A crafted enhancement of level index i exists when a recipe of level i + 1 makes it.
    return reward.lower(), recipe['level'] - 1


def inspiration_rows(stores, data=DATA):
    """[(full name, reference, floor, cap)] of the Small, Medium, Large and Super inspirations."""
    rows = []
    for full, fields in blocks(Path(data) / 'defs/powers/inspirations.powersets', 'PowerSet'):
        parts = full.split('.')
        if len(parts) != 2 or parts[0] != 'Inspirations' or parts[1] not in INSPIRATION_SETS:
            continue
        bound = set()
        for name, body in blocks(Path(data) / 'defs/powers' / ('inspirations_%s.powers' % parts[1].lower()), 'Power'):
            if first(body, 'BoostAccountBound').lower() == 'true' or first(body, 'BoostTradeable').lower() == 'false':
                bound.add(name.lower())
        for name in fields.get('Powers', []):
            require(re.fullmatch(r'Inspirations\.[A-Za-z0-9_]+\.[A-Za-z0-9_]+', name), 'Unexpected inspiration name: ' + repr(name))
            if name.lower() in bound:
                continue
            pays, charges = stores.get((name.lower(), 0), (0, 0))
            if charges:
                reference = charges + 1
            elif pays:
                reference = 2 * (pays - 1)
            elif parts[1] == 'Super':
                reference = SUPER_INSPIRATION_REFERENCE
            else:
                continue                # no store knows it: nothing to price it from
            rows.append((name, reference, max(1, pays), charges * CAP_PM // 1000))
    return rows


def build_rows(data=DATA):
    """(rows, routes): rows are (reference, floor, cap, type, name, level) in the file's order."""
    stores = store_prices(data)
    salvage = {name.lower(): [name, reference, floor, 0] for name, reference, floor in salvage_rows(data)}
    every_recipe = recipes(data)

    # A worktable that makes one salvage item for inf alone is a store for it.
    for recipe in every_recipe:
        made = [re.fullmatch(r'salvage\.([A-Za-z0-9_]+)\.(\d+)', value) for value in recipe['table_reward']]
        if recipe['type'] == 'Drop' or len(made) != 1 or not made[0] or recipe['salvage'] or recipe['other_parts'] \
                or recipe['reward'] or recipe['recipe_reward'] or recipe['other_rewards']:
            continue
        row = salvage.get(made[0].group(1).lower())
        if row and recipe['creation'] > 0:
            cap = recipe['creation'] // int(made[0].group(2)) * CAP_PM // 1000
            row[3] = min(row[3], cap) if row[3] else cap

    recipe_rows, crafted = {}, {}
    for recipe in every_recipe:
        reference = recipe_reference(recipe)
        if reference is not None:
            cap = recipe['store'] * CAP_PM // 1000 if recipe['store'] > 0 else 0
            recipe_rows[recipe['name'].lower()] = (recipe['name'], recipe['level'], reference, recipe['vendor'], cap)
    for recipe in every_recipe:
        key = crafted_key(recipe)
        if key is None or recipe['type'] not in ('Drop', 'Memorized') or recipe['other_parts']:
            continue
        own = recipe_rows.get(recipe['name'].lower()) if recipe['type'] == 'Drop' else None
        parts = [salvage.get(name.lower()) for _, name in recipe['salvage']]
        if (recipe['type'] == 'Drop' and own is None) or any(part is None for part in parts):
            continue                    # made from something the NPC seller does not offer
        inputs = (own[2] if own else 0) + recipe['creation'] + sum(amount * part[1] for (amount, _), part in zip(recipe['salvage'], parts))
        entry = crafted.setdefault(key, {'name': recipe['reward'], 'inputs': inputs, 'drop': False})
        entry['inputs'] = min(entry['inputs'], inputs)
        entry['drop'] = entry['drop'] or recipe['type'] == 'Drop'

    rows = [(reference, floor, cap, TYPE_SALVAGE, name, 0) for name, reference, floor, cap in salvage.values()]
    rows += [(reference, floor, cap, TYPE_RECIPE, name, level) for name, level, reference, floor, cap in recipe_rows.values()]
    for (_, level), entry in crafted.items():
        if not entry['drop']:
            continue                    # the auction house lists a crafted level only when a Drop recipe makes it
        pays, charges = stores.get((entry['name'].lower(), level), (0, 0))
        rows.append((max(1, entry['inputs'] * CRAFTED_PREMIUM_PM // 1000), max(1, pays), charges * CAP_PM // 1000,
                     TYPE_ENHANCEMENT, entry['name'], level))
    rows += [(reference, floor, cap, TYPE_INSPIRATION, name, 0) for name, reference, floor, cap in inspiration_rows(stores, data)]
    rows += [(reference, floor, cap, TYPE_ENHANCEMENT, name, level) for name, level, reference, floor, cap in bought_enhancement_rows(stores, data)]
    rows.sort(key=lambda row: identifier_of(*row[3:]).lower())

    table = {}
    for reference, floor, cap, kind, name, level in rows:
        identifier = identifier_of(kind, name, level)
        require(identifier.lower() not in table, 'An item is priced twice: ' + identifier)
        require(0 < reference <= PRICE_LIMIT // 20 and 0 < floor <= PRICE_LIMIT // 20 and 0 <= cap <= PRICE_LIMIT // 20
                and 0 <= level <= 60 and len(identifier) <= MAX_IDENTIFIER and re.fullmatch(r'[0-9]+ [A-Za-z0-9_.]+ [0-9]+', identifier),
                'A row is out of range: ' + identifier)
        ask, bid = extremes(reference, floor, cap)
        # The guards, for every item: the seller never undercuts a store, the buyer never outbids
        # one, and what is bought from the seller on any day never sells to the buyer for more.
        require(ask >= floor and (not cap or bid <= cap) and ask >= bid, 'The price guards do not hold for ' + identifier)
        table[identifier.lower()] = (ask, bid)

    # No recipe turns things the NPC seller offers into something the NPC buyer pays more for.
    routes = {'checked': 0, 'tightest_pm': None}
    for recipe in every_recipe:
        made = []
        key = crafted_key(recipe)
        if key:
            made.append((identifier_of(TYPE_ENHANCEMENT, key[0], key[1]), 1))
        if recipe['recipe_reward']:
            target = recipe_rows.get(recipe['recipe_reward'].lower())
            made.append((identifier_of(TYPE_RECIPE, recipe['recipe_reward'], target[1] if target else 0), 1))
        for value in recipe['table_reward']:
            match = re.fullmatch(r'salvage\.([A-Za-z0-9_]+)\.(\d+)', value)
            if match:
                made.append((identifier_of(TYPE_SALVAGE, match.group(1), 0), int(match.group(2))))
        income = sum(table[identifier.lower()][1] * count for identifier, count in made if identifier.lower() in table)
        if not income or recipe['other_parts']:
            continue
        cost = recipe['creation']
        if recipe['type'] == 'Drop':
            own = table.get(identifier_of(TYPE_RECIPE, recipe['name'], recipe['level']).lower())
            if own is None:
                continue                # the recipe itself cannot be bought from the NPC seller
            cost += own[0]
        parts = [table.get(identifier_of(TYPE_SALVAGE, name, 0).lower()) for _, name in recipe['salvage']]
        if any(part is None for part in parts):
            continue                    # needs merits, tickets or other things inf does not buy here
        cost += sum(amount * part[0] for (amount, _), part in zip(recipe['salvage'], parts))
        # The seller of the product keeps at most nine tenths of the buyer's price, plus one inf of rounding.
        require(income * 900 // 1000 + 1 < cost, 'A recipe makes money from the NPCs: ' + recipe['name'])
        routes['checked'] += 1
        margin = income * 1000 // cost
        routes['tightest_pm'] = margin if routes['tightest_pm'] is None else max(routes['tightest_pm'], margin)
    return rows, routes


def table_text(rows, config):
    lines = [HEADER,
             '# ref floor cap type name level   (armport/server/local_market_prices.py; do not edit)',
             'config sell_fee_pm %d sold_fee_pm %d min_fee %d spread_pm %d swing_pm %d day_seconds %d' % (
                 config['sell_fee_pm'], config['sold_fee_pm'], config['min_fee'], SPREAD_PM, SWING_PM, DAY_SECONDS)]
    lines += ['%d %d %d %d %s %d' % row for row in rows]
    lines.append('end %d' % len(rows))
    return '\n'.join(lines) + '\n'


def build(data=DATA):
    """(table text, summary) of the game data."""
    config = auction_config(data)
    # The guards count on the tenth the map server takes from every sale.
    require(config == FEES, 'The auction fees of the data changed: ' + json.dumps(config, sort_keys=True))
    rows, routes = build_rows(data)
    text = table_text(rows, config)
    summary = {'format': 1, 'file': TABLE_NAME, 'rows': len(rows), 'bytes': len(text.encode()),
               'sha256': hashlib.sha256(text.encode()).hexdigest(),
               'config': dict(config, spread_pm=SPREAD_PM, swing_pm=SWING_PM, day_seconds=DAY_SECONDS),
               'by_kind': {label: sum(1 for row in rows if row[3] == kind) for kind, label in KIND_LABELS.items()},
               'base_salvage': sum(1 for row in rows if row[3] == TYPE_SALVAGE and row[4].lower() in base_salvage_names(data)),
               'bought_enhancements': sum(1 for row in rows if row[3] == TYPE_ENHANCEMENT and not row[4].lower().startswith('boosts.crafted_')),
               'recipes_checked_for_profit': routes['checked'], 'best_recipe_return_pm': routes['tightest_pm']}
    return text, summary


def write(directory, data=DATA, expected_sha256='pinned'):
    """Write DIR/market-prices.txt; refuses a table other than the pinned one."""
    text, summary = build(data)
    expected = TABLE_SHA256 if expected_sha256 == 'pinned' else expected_sha256
    require(expected is None or summary['sha256'] == expected, 'The price table differs from the pinned one: ' + summary['sha256'])
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / TABLE_NAME).write_bytes(text.encode())
    return summary


def committed_table(path=COMMITTED):
    """The bytes of the table kept in the repository; refuses any other."""
    raw = Path(path).read_bytes()
    require(len(raw) == TABLE_BYTES and hashlib.sha256(raw).hexdigest() == TABLE_SHA256,
            'The price table in the repository is not the pinned one')
    return raw


def read_table(path):
    """{identifier lower-cased: (reference, floor, cap, identifier)} of a written table."""
    lines = Path(path).read_text(encoding='ascii').split('\n')
    require(lines[0] == HEADER and lines[-1] == '' and lines[-2] == 'end %d' % (len(lines) - 5), 'Not a complete price table')
    result = {}
    for line in lines[3:-2]:
        reference, floor, cap, kind, name, level = line.split(' ')
        identifier = identifier_of(int(kind), name, int(level))
        result[identifier.lower()] = (int(reference), int(floor), int(cap), identifier)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--data', type=Path, default=DATA)
    parser.add_argument('--summary', action='store_true')
    args = parser.parse_args()
    try:
        summary = write(args.out, args.data) if args.out else build(args.data)[1]
    except MarketDataError as error:
        print('Local market prices: ' + str(error), file=sys.stderr)
        return 1
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
