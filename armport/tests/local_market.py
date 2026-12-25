"""The DbServer's local market (database/external-maps, 14.0.19), run on a desk.

wine_local_market.c is compiled against a small POSIX stand-in for the Win32
calls it uses (under MSVC: against the real ones) with a driver that reads one
command a line, so each scenario below talks to the market the way the
DbServer's packet handlers do. The map server's half of every transaction is
played by MapSide, written from Common/auction/AuctionClient.c: it takes the
items, the bid inf and the listing fee at Run, hands items and inf (less the
sale fee) back at Run, and only updates its copy of the slots at Commit or Abort.

What is checked:
- settings: absent (off), a wrong value, missing paths, a price table of other
  rules, a slots file that is cut short or changed: off, and the file untouched;
- every transaction type through Run, Yes or No, Commit or Abort, with the
  contexts the map server needs; slots held by a transaction; full slots;
- the NPC prices equal armport/server/local_market_prices.py for every day asked;
  a bid at or above the ask is filled at the bid, a listing at or below the NPC
  bid is sold for the NPC bid, others wait and are taken on the first later day
  that fits, at most 336 days back; items outside the table are left alone;
- the slots file follows the hero's own saves: it is written when the hero's
  record leaves for the database and when it is there, never in between; what
  the hero took out before the save stays noted until the record is in the
  database, and a market that starts with a note puts the amount back;
- stops at any moment (the process is killed and started again, the hero falls
  back to its last save): with no save under way the hero and the slots are
  exactly as at that save; during a save a thing may double; nothing is lost;
  the same when only the map server stops and the DbServer runs on;
- the batch text for the search window equals the table.
"""
from pathlib import Path
import os
import random
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OVERLAY = ROOT / 'database/external-maps/overlay/DBServer/src'
sys.path.insert(0, str(ROOT / 'armport/server'))
import local_market_prices as prices  # noqa: E402

STORED, FOR_SALE, SOLD, BIDDING, BOUGHT = 1, 2, 3, 4, 5
SET_SIZE, ADD, GET, CHANGE_STATUS, CHANGE_AMOUNT, GET_INF, GET_AMOUNT, NPC_BOUGHT, NPC_SOLD = 3, 4, 5, 6, 7, 9, 10, 13, 14
RUN, ABORT, COMMIT = 0, 1, 2
WAITING, YES, NO = 1, 2, 3
FAIL, RUNS, DONE, REFUSED = 0, 1, 2, 3
DAY = 1800
LINE = 'COH_LOCAL_MARKET_V1 '

SHIM = r'''
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
typedef unsigned long DWORD; typedef int BOOL; typedef void *HANDLE;
#define MAX_PATH 260
#define ERROR_SUCCESS 0
#define ERROR_FILE_NOT_FOUND 2
#define ERROR_ACCESS_DENIED 5
#define ERROR_ENVVAR_NOT_FOUND 203
#define INVALID_FILE_SIZE ((DWORD)-1)
#define FILE_ATTRIBUTE_NORMAL 0x80
#define FILE_SHARE_READ 1
#define GENERIC_READ 0x80000000UL
#define GENERIC_WRITE 0x40000000UL
#define OPEN_EXISTING 3
#define CREATE_ALWAYS 2
#define MOVEFILE_REPLACE_EXISTING 1
#define MOVEFILE_WRITE_THROUGH 8
#define INVALID_HANDLE_VALUE ((HANDLE)-1)
#define _snprintf snprintf
static DWORD last_error;
static void SetLastError(DWORD e) { last_error = e; }
static DWORD GetLastError(void) { return last_error; }
static DWORD GetEnvironmentVariableA(const char *n, char *b, DWORD s) {
    const char *v = getenv(n); size_t l;
    if (!v) { last_error = ERROR_ENVVAR_NOT_FOUND; return 0; }
    l = strlen(v); if (l + 1 > s) return (DWORD)(l + 1);
    memcpy(b, v, l + 1); return (DWORD)l; }
/* A file named by COH_TEST_FAIL_WRITES makes every write fail while it exists. */
static int writes_fail(void) { const char *flag = getenv("COH_TEST_FAIL_WRITES"); return flag && !access(flag, F_OK); }
static HANDLE CreateFileA(const char *p, DWORD a, DWORD sh, void *sa, DWORD c, DWORD f, HANDLE t) {
    FILE *file; (void)sh; (void)sa; (void)c; (void)f; (void)t;
    if ((a & GENERIC_WRITE) && writes_fail()) { last_error = ERROR_ACCESS_DENIED; return INVALID_HANDLE_VALUE; }
    file = fopen(p, (a & GENERIC_WRITE) ? "wb" : "rb");
    if (!file) { last_error = errno == ENOENT ? ERROR_FILE_NOT_FOUND : ERROR_ACCESS_DENIED; return INVALID_HANDLE_VALUE; }
    return (HANDLE)file; }
static DWORD GetFileSize(HANDLE h, DWORD *high) {
    long size; (void)high;
    if (fseek((FILE *)h, 0, SEEK_END)) return INVALID_FILE_SIZE;
    size = ftell((FILE *)h); rewind((FILE *)h); return size < 0 ? INVALID_FILE_SIZE : (DWORD)size; }
static BOOL ReadFile(HANDLE h, void *b, DWORD n, DWORD *g, void *o) { (void)o; *g = (DWORD)fread(b, 1, n, (FILE *)h); return !ferror((FILE *)h); }
static BOOL WriteFile(HANDLE h, const void *b, DWORD n, DWORD *w, void *o) {
    (void)o; *w = (DWORD)fwrite(b, 1, n, (FILE *)h); return *w == n; }
static BOOL FlushFileBuffers(HANDLE h) { return fflush((FILE *)h) == 0; }
static BOOL CloseHandle(HANDLE h) { return fclose((FILE *)h) == 0; }
static BOOL MoveFileExA(const char *a, const char *b, DWORD f) { (void)f; return rename(a, b) == 0; }
static BOOL DeleteFileA(const char *a) { return unlink(a) == 0; }
'''

MAIN = r'''
static void printItem(const CohMarketItem *item) {
    printf("id=%d status=%d stored=%d inf=%d other=%d price=%d side=%d cancelled=%d merged=%d del=%d ident=%s\n",
        item->id, item->status, item->amt_stored, item->inf_stored, item->amt_other, item->price, item->map_side,
        item->amt_cancelled, item->merged_bid, item->delete_me, item->identifier);
}
static void printCommand(const CohMarketCommand *command) {
    printf("cmd hero=%d update=%d xid=%d subid=%d type=%d res=%d ", command->ident, command->update, command->xid,
        command->subid, command->type, command->res);
    printItem(&command->item);
}
int main(void) {
    static char line[512];
    static CohMarketItem items[COH_MARKET_SLOTS + 8];
    CohMarketCommand command;
    CohMarketItem request;
    while (fgets(line, sizeof(line), stdin)) {
        int a = 0, b = 0, c = 0, d = 0, offset = 0, count, i;
        unsigned now = 0, since = 0;
        line[strcspn(line, "\r\n")] = 0;
        memset(&request, 0, sizeof(request));
        if (!strcmp(line, "mode")) {
            printf("mode=%d\n", cohMarketMode());
        } else if (sscanf(line, "inv %d %u %n", &a, &now, &offset) >= 2 && offset) {
            count = cohMarketInventory(a, line + offset, now, items, COH_MARKET_SLOTS + 8, &b);
            printf("inv size=%d count=%d\n", b, count);
            for (i = 0; i < count; i++) { printf("item "); printItem(&items[i]); }
        } else if (sscanf(line, "has %d", &a) == 1) {
            printf("has=%d\n", cohMarketHasSlots(a));
        } else if (sscanf(line, "hist %u %n", &now, &offset) >= 1 && offset) {
            unsigned dates[COH_MARKET_HISTORY]; int amounts[COH_MARKET_HISTORY];
            count = cohMarketHistory(line + offset, now, &a, &b, dates, amounts);
            printf("hist count=%d buying=%d selling=%d\n", count, a, b);
            for (i = 0; i < count; i++) printf("h %u %d\n", dates[i], amounts[i]);
        } else if (!strcmp(line, "batch")) {
            char *text = NULL; unsigned length = cohMarketBatchText(&text), hash = 0x811c9dc5u, k;
            for (k = 0; k < length; k++) hash = (hash ^ (unsigned char)text[k]) * 0x01000193u;
            printf("batch bytes=%u fnv=%08x end=%d\n", length, hash, text ? text[length] : -1);
            cohMarketFree(text);
        } else if (sscanf(line, "size %d %d", &a, &b) == 2) {
            printf("request=%d\n", cohMarketRequest(a, "Tester", COH_MARKET_SET_SIZE, NULL, b, 0, 1, &command));
        } else if (sscanf(line, "req %d %d %u %d %d %d %d %d %d %d %d %n", &a, &b, &now, &c, &request.id, &request.status,
                &request.amt_stored, &request.inf_stored, &request.amt_other, &request.price, &request.map_side, &offset) >= 11 && offset) {
            strncpy(request.identifier, line + offset, COH_MARKET_IDENTIFIER - 1);
            d = cohMarketRequest(a, "Tester", b, &request, 0, now, c, &command);
            printf("request=%d\n", d);
            if (d == COH_MARKET_REQUEST_RUN || d == COH_MARKET_REQUEST_REFUSED) printCommand(&command);
        } else if (sscanf(line, "upd %d %d %d %u", &a, &b, &c, &now) == 4) {
            d = cohMarketUpdate(a, b, c, now, &command);
            printf("update=%d\n", d);
            if (d) printCommand(&command);
        } else if (!strcmp(line, "events")) {
            while (cohMarketNextEvent(&command)) printCommand(&command);
        } else if (!strcmp(line, "pending")) {
            for (i = 0; cohMarketPendingAt(i, &a, &b, &c, &since); i++) printf("pending xid=%d hero=%d owner=%d since=%u\n", a, b, c, since);
        } else if (sscanf(line, "saving %d", &a) == 1) {
            cohMarketHeroSaving(a);
        } else if (!strcmp(line, "awaiting")) {
            for (i = 0; (a = cohMarketAwaitingSave(i)) != 0; i++) printf("awaiting %d\n", a);
        } else if (sscanf(line, "saved %d", &a) == 1) {
            cohMarketHeroSaved(a);
        } else if (!strcmp(line, "unsaved")) {
            for (i = 0; (a = cohMarketUnsavedAt(i)) != 0; i++) printf("unsaved %d\n", a);
        } else if (sscanf(line, "left %d", &a) == 1) {
            cohMarketHeroLeft(a);
        } else if (sscanf(line, "tick %u", &now) == 1) {
            printf("tick=%d\n", cohMarketTick(now));
        } else if (!strcmp(line, "waiting")) {
            for (i = 0; (a = cohMarketWaitingAt(i)) != 0; i++) printf("waiting %d\n", a);
        } else if (sscanf(line, "look %d %u", &a, &now) == 2) {
            cohMarketLookAtDays(a, now);
        } else if (sscanf(line, "remove %d %d", &a, &b) == 2) {
            printf("removed=%d\n", cohMarketRemove(a, b));
        } else if (sscanf(line, "deleted %d", &a) == 1) {
            cohMarketHeroDeleted(a);
        } else if (sscanf(line, "wants %d", &a) == 1) {
            printf("wants=%d\n", cohMarketWantsBorn(a));
        } else if (sscanf(line, "born %d %n", &a, &offset) >= 1 && offset) {
            cohMarketHeroBorn(a, line + offset);
        } else if (!strcmp(line, "heroes")) {
            printf("heroes=%d\n", cohMarketHeroCount());
        } else {
            printf("unknown command\n");
        }
        printf(".\n");
        fflush(stdout);
    }
    return 0;
}
'''


def build(work):
    """POSIX: the overlay against the stand-in above. Windows (CI, inside vcvars32): the
    unchanged overlay against the real Win32 API with MSVC, as the DbServer builds it."""
    source = work / 'market_fixture.c'
    overlay = (OVERLAY / 'wine_local_market.c').read_text()
    if os.name == 'nt':
        source.write_text(overlay + MAIN)
        exe = work / 'market_fixture.exe'
        subprocess.run(['cl', '/nologo', '/W3', '/WX', '/wd4996', '/I', str(OVERLAY), str(source), '/Fe' + str(exe)],
                       check=True, cwd=work)
        return exe
    source.write_text(SHIM + overlay.replace('#include <windows.h>\n', '') + MAIN)
    exe = work / 'market_fixture'
    subprocess.run(['cc', '-std=gnu11', '-O1', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-I', str(OVERLAY),
                    str(source), '-o', str(exe)], check=True)
    return exe


def fields(text):
    """'id=3 status=1 ... ident=11 S_Brass 0' as a dict (ident is the rest of the line)."""
    head, _, identifier = text.partition(' ident=')
    record = {key: int(value) for key, value in (part.split('=') for part in head.split())}
    record['ident'] = identifier
    return record


class Market:
    """One market process, as the DbServer's handlers would use it."""

    def __init__(self, exe, table, state, enabled='1', fail_flag=None):
        environment = {'PATH': os.environ.get('PATH', '/usr/bin:/bin')}
        if os.name == 'nt':
            environment.update({name: os.environ[name] for name in ('SYSTEMROOT', 'TEMP', 'TMP') if name in os.environ})
        if enabled is not None:
            environment['COH_WINE_DB_LOCAL_MARKET'] = enabled
        if table is not None:
            environment['COH_WINE_DB_LOCAL_MARKET_PRICES'] = str(table)
        if state is not None:
            environment['COH_WINE_DB_LOCAL_MARKET_STATE'] = str(state)
        if fail_flag is not None:
            environment['COH_TEST_FAIL_WRITES'] = str(fail_flag)
        self.process = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=environment)
        self.said = []          # the market's own console lines, in order

    def ask(self, command):
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()
        answer = []
        while True:
            line = self.process.stdout.readline()
            assert line, 'the market stopped at: ' + command
            line = line.rstrip('\n')
            if line == '.':
                return answer
            if line.startswith(LINE):
                self.said.append(line[len(LINE):])
            elif line and not line.startswith('COH_WINE_DB_LOCAL_MARKET=1 active'):
                answer.append(line)
            elif line:
                self.said.append('ACK')

    def stop(self):
        """As a killed DbServer: nothing is flushed, nothing said."""
        self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()

    def mode(self):
        return int(self.ask('mode')[0].split('=')[1])

    def inventory(self, hero, now, name='Tester'):
        answer = self.ask('inv %d %d %s' % (hero, now, name))
        head = dict(part.split('=') for part in answer[0].split()[1:])
        return int(head['size']), [fields(line[5:]) for line in answer[1:]]

    def history(self, identifier, now):
        answer = self.ask('hist %d %s' % (now, identifier))
        head = dict(part.split('=') for part in answer[0].split()[1:])
        return int(head['buying']), int(head['selling']), [tuple(int(v) for v in line.split()[1:]) for line in answer[1:]]

    @staticmethod
    def command(line):
        assert line.startswith('cmd '), line
        return fields(line[4:])

    def request(self, hero, kind, now, owner=7, slot=0, status=0, stored=0, inf=0, other=0, price=0, side=0, identifier='11 S_Nothing 0'):
        answer = self.ask('req %d %d %d %d %d %d %d %d %d %d %d %s' % (hero, kind, now, owner, slot, status, stored, inf, other, price, side, identifier))
        code = int(answer[0].split('=')[1])
        return code, (self.command(answer[1]) if len(answer) > 1 else None)

    def update(self, xid, res, now, subid=2):
        answer = self.ask('upd %d %d %d %d' % (xid, subid, res, now))
        return self.command(answer[1]) if answer[0] == 'update=1' else None

    def events(self):
        return [self.command(line) for line in self.ask('events')]


def sell_fee(price):
    """calcAuctionSellFee: a twentieth of the price, at least 5, for each item put up."""
    return max(5, price * 5 // 100)


def sold_fee(inf, listed, sold, cancelled=0):
    """calcAuctionSoldFee: a tenth of what came in less the listing fee already paid, at least 5."""
    fee = inf * 10 // 100 - sell_fee(listed) * sold
    if inf:
        fee = max(5, fee)
    return fee - sell_fee(listed) * cancelled


class MapSide:
    """The hero on its map server (Common/auction/AuctionClient.c): what Run does to the hero."""

    def __init__(self, items=0, inf=0):
        self.items, self.inf, self.fees = items, inf, 0
        self.slots = {}         # the map server's copy, by id

    def copy(self):
        other = MapSide(self.items, self.inf)
        other.fees = self.fees
        return other            # the copy of the slots is asked for again after a restart

    def run(self, command):
        """MapHandleXactCmd for a Run: YES and the hero changed, or NO and nothing changed."""
        kind, item = command['type'], command
        if kind in (ADD, CHANGE_AMOUNT):
            if item['stored'] > self.items or item['inf'] > self.inf or item['stored'] < 0 or item['inf'] < 0:
                return NO
            self.items -= item['stored']
            self.inf -= item['inf']
        elif kind == CHANGE_STATUS:
            fee = sell_fee(item['price']) * item['stored']
            if item['price'] <= 0 or item['status'] != FOR_SALE or self.inf < fee:
                return NO
            self.inf -= fee
            self.fees += fee
        elif kind in (GET, GET_INF, GET_AMOUNT):
            if kind != GET_INF:
                self.items += item['stored']
            if kind != GET_AMOUNT and (item['cancelled'] or item['inf'] > 0):
                fee = sold_fee(item['inf'], item['price'], item['other'], item['cancelled']) if item['status'] in (FOR_SALE, SOLD) else 0
                self.inf += item['inf'] - fee
                self.fees += fee
        else:
            raise AssertionError('unexpected Run type %d' % kind)
        return YES

    def finish(self, command):
        """Commit, Abort and the NPC events only change the map server's copy of the slots."""
        if command['del']:
            self.slots.pop(command['id'], None)
        else:
            self.slots[command['id']] = {key: command[key] for key in ('status', 'stored', 'inf', 'other', 'price', 'ident')}


def transact(market, side, hero, kind, now, answer=None, **request):
    """One whole transaction. Returns (request code, the map server's answer, the final command)."""
    code, command = market.request(hero, kind, now, **request)
    if code == REFUSED:
        side.finish(command)
        return code, None, command
    if code != RUNS:
        return code, None, None
    assert (command['update'], command['subid'], command['res'], command['type'], command['hero']) == (RUN, 2, WAITING, kind, hero), command
    res = side.run(command) if answer is None else answer
    final = market.update(command['xid'], res, now)
    assert final and final['xid'] == command['xid'] and final['update'] == (COMMIT if res == YES else ABORT) and final['res'] == res, final
    side.finish(final)
    for event in market.events():
        assert event['update'] == COMMIT and event['res'] == YES and event['type'] in (NPC_BOUGHT, NPC_SOLD), event
        side.finish(event)
    return code, res, final


def find_day(reference, floor, cap, identifier, start, wanted, limit=2000):
    """The first day from start on which wanted(ask, bid) holds."""
    for day in range(start, start + limit):
        if wanted(*prices.quote(reference, floor, cap, identifier, day)):
            return day
    raise AssertionError('no such day')


def settings_cases(exe, work, table):
    state = work / 'settings-slots.txt'
    cases = 0
    for name, arguments, mode, said in (
            ('absent', dict(enabled=None), 0, []),
            ('wrong value', dict(enabled='2'), -1, ['off reason=setting']),
            ('empty value', dict(enabled=''), -1, ['off reason=setting']),
            ('no price path', dict(table=None), -1, ['off reason=paths']),
            ('no slots path', dict(state=None), -1, ['off reason=paths']),
            ('missing table', dict(table=work / 'absent.txt'), -1, ['off reason=price_table'])):
        market = Market(exe, **dict(dict(table=table, state=state), **arguments))
        assert market.mode() == mode and market.mode() == mode and market.said == said, (name, market.said)
        assert market.request(5, ADD, 1000, status=STORED, stored=1)[0] == FAIL, name
        assert market.inventory(5, 1000) == (0, []) and market.history('11 S_Brass 0', 1000) == (0, 0, []), name
        market.stop()
        assert not state.exists(), name
        cases += 1
    text = table.read_bytes().decode('ascii')
    for name, changed in (('other rules', text.replace('spread_pm 150', 'spread_pm 140', 1)),
                          ('no header', text.replace(prices.HEADER, 'COH_LOCAL_MARKET_PRICES_V0', 1))):
        other = work / 'other-table.txt'
        other.write_bytes(changed.encode('ascii'))      # not write_text: on Windows that writes "\r\n"
        market = Market(exe, other, state)
        assert market.mode() == -1 and market.said == ['off reason=price_table'], (name, market.said)
        market.stop()
        cases += 1
    # A table that begins right and is cut short or out of order is found when it is first needed:
    # the slots stay usable, no NPC trades.
    lines = text.split('\n')
    for name, changed, reason in (('cut short', '\n'.join(lines[:2000]) + '\n', 'end'),
                                  ('wrong count', text.replace('\nend %d\n' % (len(lines) - 5), '\nend 7\n'), 'end'),
                                  ('out of order', '\n'.join(lines[:3] + [lines[4], lines[3]] + lines[5:]), 'order'),
                                  ('bad row', '\n'.join(lines[:10] + ['x' + lines[10]] + lines[11:]), 'row')):
        other = work / 'broken-table.txt'
        other.write_bytes(changed.encode('ascii'))      # not write_text: on Windows that writes "\r\n"
        market = Market(exe, other, state)
        side = MapSide(items=5, inf=10 ** 6)
        assert market.mode() == 1, name
        assert market.history('11 S_Brass 0', 5 * DAY) == (0, 0, []), name
        assert any(line.startswith('prices unusable reason=' + reason) for line in market.said), (name, market.said)
        assert transact(market, side, 5, ADD, 5 * DAY, status=STORED, stored=2, identifier='11 S_Brass 0')[1] == YES, name
        assert transact(market, side, 5, GET, 5 * DAY, slot=1, identifier='11 S_Brass 0')[1] == YES and side.items == 5, name
        market.stop()
        assert not state.exists(), name
        cases += 1
    return cases


def slots_file_cases(exe, work, table):
    """A slots file that cannot be trusted turns the market off and is left as it is."""
    state = work / 'trust-slots.txt'
    market = Market(exe, table, state)
    side = MapSide(items=9, inf=10 ** 6)
    for stored in (2, 3):
        assert transact(market, side, 5, ADD, 9 * DAY, status=STORED, stored=stored, identifier='11 S_Brass 0')[1] == YES
    assert not state.exists(), 'the file was written before the hero was saved'
    market.ask('saving 5')
    assert market.ask('awaiting') == [], 'a save with nothing taken out waits for the database'
    market.stop()
    good = state.read_bytes()
    assert good.startswith(b'COH_LOCAL_MARKET_STATE_V1\nhero 5 0 2 2 - Tester\nslot 1 1 2 0 0 0 0 0 9 0 0 0 0 11 S_Brass 0\n'), good
    assert not (work / 'trust-slots.txt.tmp').exists()
    cases = 0
    for name, changed in (('cut short', good[:-20]), ('one digit changed', good.replace(b'slot 1 1 2 ', b'slot 1 1 9 ', 1)),
                          ('no end line', good[:good.rindex(b'end ')]), ('empty', b''), ('other header', good.replace(b'_V1', b'_V2', 1)),
                          ('a line added', good.replace(b'end ', b'slot 3 1 1 0 0 0 0 0 9 0 0 0 0 11 S_Brass 0\nend ', 1)),
                          ('no last newline', good[:-1]), ('a stamp with a space', good.replace(b' - Tester', b' 2026 12 Tester', 1)),
                          ('a stamp too long', good.replace(b' - Tester', b' ' + b'9' * 24 + b' Tester', 1))):
        state.write_bytes(changed)
        market = Market(exe, table, state)
        assert market.mode() == -1 and market.said == ['off reason=slots_file: it is left as it is'], (name, market.said)
        assert market.inventory(5, 9 * DAY) == (0, []) and market.request(5, ADD, 9 * DAY, status=STORED, stored=1)[0] == FAIL, name
        market.stop()
        assert state.read_bytes() == changed, name
        cases += 1
    state.write_bytes(good)
    market = Market(exe, table, state)
    assert market.mode() == 1 and market.said == ['ACK', 'ready heroes=1 slots=2 put_back=0'], market.said
    assert [item['stored'] for item in market.inventory(5, 9 * DAY)[1]] == [2, 3]
    market.stop()
    return cases


def trading_cases(exe, work, table, rows):
    """Every transaction type and both NPCs, with exact prices."""
    state = work / 'trading-slots.txt'
    brass = '11 S_Brass 0'
    reference, floor, cap, _ = rows[brass.lower()]
    today = 500000
    now = today * DAY + 100
    market = Market(exe, table, state)
    side = MapSide(items=40, inf=10 ** 7)
    assert market.mode() == 1 and market.said == ['ACK', 'ready heroes=0 slots=0 put_back=0'], market.said
    assert market.inventory(5, now) == (0, []) and market.ask('has 5') == ['has=0'] and not state.exists()

    # What the search window shows: the two counts and today's ask and bid first.
    buying, selling, history = market.history(brass, now)
    expected = [price for back in range(3) for price in prices.quote(reference, floor, cap, brass, today - back)][:5]
    assert (selling, buying) == prices.counts(brass) and [price for _, price in history] == expected, (history, expected)
    assert all(date <= now and date // DAY == today - index // 2 for index, (date, _) in enumerate(history)), history
    assert market.history('11 S_NoSuchThing 0', now) == (0, 0, []) and market.history(brass.upper(), now)[2] == history
    assert 'prices rows=%d bytes=%d' % (len(rows), table.stat().st_size) in market.said

    # Store a stack: the map server's Run keeps its own index, the stored slot does not.
    code, command = market.request(5, ADD, now, status=STORED, stored=3, side=17, identifier=brass)
    assert code == RUNS and (command['id'], command['side'], command['stored'], command['status']) == (1, 17, 3, STORED), command
    assert market.ask('pending') == ['pending xid=1 hero=5 owner=7 since=%d' % now]
    assert market.inventory(5, now) == (0, []), 'a slot exists before the map server said yes'
    assert market.update(1, YES, now, subid=1) is None and market.update(9, YES, now) is None and market.update(1, WAITING, now) is None
    assert side.run(command) == YES
    final = market.update(1, YES, now)
    assert (final['update'], final['res'], final['id'], final['side'], final['del'], final['stored']) == (COMMIT, YES, 1, 0, 0, 3), final
    side.finish(final)
    assert market.update(1, YES, now) is None and market.ask('pending') == [] and side.items == 37
    assert market.inventory(5, now, name='Prima Donna')[1] == [dict(id=1, status=STORED, stored=3, inf=0, other=0, price=0, side=0, cancelled=0, merged=0, **{'del': 0}, ident=brass)]
    assert not state.exists()
    market.ask('saving 5')
    assert state.read_bytes().startswith(b'COH_LOCAL_MARKET_STATE_V1\nhero 5 0 1 1 - Prima Donna\nslot 1 1 3 0 0 0 0 0 %d 0 0 0 0 11 S_Brass 0\nend 1 1 ' % today)
    written = state.read_bytes()
    market.ask('saving 5')                      # nothing changed since: nothing is written
    assert state.read_bytes() == written and market.ask('awaiting') == []

    # No from the map server: nothing came to be, and the map server is told to drop its copy.
    code, res, final = transact(market, side, 5, ADD, now, answer=NO, status=STORED, stored=2, identifier=brass)
    assert (code, res, final['update'], final['del'], final['id']) == (RUNS, NO, ABORT, 1, 2) and len(market.inventory(5, now)[1]) == 1

    # More into the same stack, up to ten; requests the slot cannot take are refused untouched.
    assert transact(market, side, 5, CHANGE_AMOUNT, now, slot=1, status=STORED, stored=7, identifier=brass)[2]['stored'] == 10
    for bad in (dict(slot=1, status=STORED, stored=1, identifier=brass), dict(slot=1, status=BIDDING, other=1, price=5, inf=5, identifier=brass),
                dict(slot=1, status=STORED, stored=1, identifier='11 S_Gold 0'), dict(slot=4, status=STORED, stored=1, identifier=brass),
                dict(slot=1, status=STORED, stored=0, identifier=brass)):
        assert market.request(5, CHANGE_AMOUNT, now, **bad)[0] == FAIL, bad
    for bad in (dict(status=STORED, stored=11), dict(status=STORED, stored=0), dict(status=STORED, stored=1, inf=5),
                dict(status=FOR_SALE, stored=1, price=5), dict(status=SOLD, other=1), dict(status=BIDDING, other=1, price=0, inf=0),
                dict(status=BIDDING, other=2, price=5, inf=5), dict(status=BIDDING, other=11, price=5, inf=55),
                dict(status=BIDDING, other=2, price=1500000000, inf=3000000000 % 2 ** 31), dict(status=BIDDING, other=1, stored=1, price=5, inf=5)):
        assert market.request(5, ADD, now, identifier=brass, **bad)[0] == FAIL, bad
    assert market.request(5, ADD, now, status=STORED, stored=1, identifier='11 S_"quoted" 0')[0] == FAIL
    assert market.request(5, ADD, now, owner=0, status=STORED, stored=1, identifier=brass)[0] == FAIL
    assert market.request(6, GET, now, slot=1, identifier=brass)[0] == FAIL, 'another hero reached the slot'
    assert side.items == 30 and market.ask('pending') == []

    # A slot held by a transaction takes no second one; the hero leaving its map server ends it.
    code, command = market.request(5, GET_AMOUNT, now, owner=8, slot=1, stored=4, identifier=brass)
    assert code == RUNS and (command['stored'], command['status']) == (4, STORED), command
    for kind in (GET, GET_INF, GET_AMOUNT, CHANGE_STATUS, CHANGE_AMOUNT):
        assert market.request(5, kind, now, slot=1, status=FOR_SALE, stored=1, price=10, identifier=brass)[0] == FAIL, kind
    assert market.ask('pending') == ['pending xid=%d hero=5 owner=8 since=%d' % (command['xid'], now)]
    final = market.update(command['xid'], NO, now)
    assert (final['update'], final['stored'], final['del']) == (ABORT, 10, 0), final
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=4, identifier=brass)[2]['stored'] == 6 and side.items == 34
    assert market.request(5, GET_AMOUNT, now, slot=1, stored=7, identifier=brass)[0] == FAIL
    assert market.request(5, GET_INF, now, slot=1, identifier=brass)[0] == FAIL, 'there is no inf in a stored stack'

    # A listing at the NPC bid is sold at once, for the NPC bid; the fee follows the game's rule.
    ask, bid = prices.quote(reference, floor, cap, brass, today)
    assert market.request(5, CHANGE_STATUS, now, slot=1, status=FOR_SALE, price=0, identifier=brass)[0] == FAIL
    assert market.request(5, CHANGE_STATUS, now, slot=1, status=STORED, price=5, identifier=brass)[0] == FAIL
    code, command = market.request(5, CHANGE_STATUS, now, slot=1, status=FOR_SALE, stored=99, price=bid - 3, identifier=brass)
    assert code == RUNS and (command['status'], command['price'], command['stored']) == (FOR_SALE, bid - 3, 6), command
    inf_before = side.inf
    assert side.run(command) == YES and side.inf == inf_before - 6 * sell_fee(bid - 3)
    final = market.update(command['xid'], YES, now)
    assert (final['status'], final['stored'], final['price'], final['inf']) == (FOR_SALE, 6, bid - 3, 0), final
    (event,) = market.events()
    assert (event['type'], event['status'], event['stored'], event['other'], event['inf'], event['price'], event['id']) == (
        NPC_BOUGHT, SOLD, 0, 6, 6 * bid, bid - 3, 1), event
    assert 'npc_bought ident=5 slot=1 amount=6 listed=%d bid=%d day=%d' % (bid - 3, bid, today) in market.said
    for kind in (CHANGE_STATUS, CHANGE_AMOUNT, GET_AMOUNT):
        assert market.request(5, kind, now, slot=1, status=FOR_SALE, stored=1, price=10, identifier=brass)[0] == FAIL, kind
    code, res, final = transact(market, side, 5, GET_INF, now, slot=1, identifier=brass)
    assert (res, final['del']) == (YES, 1) and side.inf == inf_before - 6 * sell_fee(bid - 3) + 6 * bid - sold_fee(6 * bid, bid - 3, 6)
    assert market.inventory(5, now)[1] == [] and market.ask('has 5') == ['has=0']

    # A bid at the ask is filled at once and costs the bid; part of what was bought can be taken.
    inf_before = side.inf
    code, res, final = transact(market, side, 5, ADD, now, status=BIDDING, other=4, price=ask + 9, inf=4 * (ask + 9), identifier=brass)
    # (the add the map server refused used up id 2)
    assert (res, final['status'], final['other'], final['inf'], final['id']) == (YES, BIDDING, 4, 4 * (ask + 9), 3), final
    assert side.slots[3] == dict(status=BOUGHT, stored=4, inf=0, other=0, price=ask + 9, ident=brass) and side.inf == inf_before - 4 * (ask + 9)
    assert 'npc_sold ident=5 slot=3 amount=4 bid=%d ask=%d day=%d' % (ask + 9, ask, today) in market.said
    assert transact(market, side, 5, GET_AMOUNT, now, slot=3, stored=1, identifier=brass)[2]['stored'] == 3
    code, res, final = transact(market, side, 5, GET, now, slot=3, identifier=brass)
    assert (res, final['del']) == (YES, 1) and side.items == 34 + 4 and side.slots == {}

    # One inf under today's prices: both wait, and are taken on the first later day that fits.
    assert transact(market, side, 5, ADD, now, status=BIDDING, other=2, price=ask - 1, inf=2 * (ask - 1), identifier=brass)[2]['status'] == BIDDING
    assert transact(market, side, 5, ADD, now, status=STORED, stored=5, identifier=brass)[1] == YES
    assert transact(market, side, 5, CHANGE_STATUS, now, slot=5, status=FOR_SALE, price=bid + 1, identifier=brass)[2]['status'] == FOR_SALE
    assert market.events() == [] and side.slots[4]['status'] == BIDDING and side.slots[5]['status'] == FOR_SALE
    assert market.ask('waiting') == ['waiting 5'] and market.ask('tick %d' % now) == ['tick=0'] and market.ask('tick %d' % (now + 5)) == ['tick=0']
    buy_day = find_day(reference, floor, cap, brass, today + 1, lambda a, b: a <= ask - 1)
    sell_day = find_day(reference, floor, cap, brass, today + 1, lambda a, b: b >= bid + 1)
    first, second = sorted((buy_day, sell_day))
    assert first > today
    if first > today + 1:
        assert market.ask('tick %d' % ((first - 1) * DAY)) == ['tick=1']
        market.ask('look 5 %d' % ((first - 1) * DAY))
        assert market.events() == [], 'an NPC took an order a day early'
    market.ask('look 5 %d' % (first * DAY + 7))
    taken = market.events()
    assert len(taken) == (2 if first == second else 1), taken
    size, slots = market.inventory(5, second * DAY + 7)
    taken += market.events()
    by_id = {event['id']: event for event in taken}
    assert (by_id[4]['type'], by_id[4]['status'], by_id[4]['stored'], by_id[4]['inf']) == (NPC_SOLD, BOUGHT, 2, 0), by_id[4]
    sold_for = prices.quote(reference, floor, cap, brass, sell_day)[1]
    assert (by_id[5]['type'], by_id[5]['status'], by_id[5]['inf'], by_id[5]['other']) == (NPC_BOUGHT, SOLD, 5 * sold_for, 5), by_id[5]
    assert 'npc_sold ident=5 slot=4 amount=2 bid=%d ask=%d day=%d' % (ask - 1, prices.quote(reference, floor, cap, brass, buy_day)[0], buy_day) in market.said
    assert 'npc_bought ident=5 slot=5 amount=5 listed=%d bid=%d day=%d' % (bid + 1, sold_for, sell_day) in market.said
    assert [slot['status'] for slot in slots] == [BOUGHT, SOLD] and market.ask('waiting') == []
    later = second * DAY + 7

    # Orders the NPCs will never take, and a look that goes back 336 days and no further.
    low_ask = prices.extremes(reference, floor, cap)[0]
    assert transact(market, side, 5, ADD, later, status=BIDDING, other=1, price=low_ask - 1, inf=low_ask - 1, identifier=brass)[1] == YES
    market.ask('look 5 %d' % (later + 5000 * DAY))
    assert market.events() == [] and market.ask('waiting') == ['waiting 5']
    assert transact(market, side, 5, GET, later + 5000 * DAY, slot=6, identifier=brass)[1] == YES, 'a bid could not be withdrawn'
    far = second + 6000
    wanted = prices.quote(reference, floor, cap, brass, far - 400)[0]         # the ask of a day too long ago
    recent = min(prices.quote(reference, floor, cap, brass, day)[0] for day in range(far - 335, far + 1))
    if wanted < recent:
        assert transact(market, side, 5, ADD, (far - 401) * DAY, status=BIDDING, other=1, price=wanted, inf=wanted, identifier=brass)[2]['status'] == BIDDING
        market.ask('look 5 %d' % (far * DAY))
        assert market.events() == [], 'a day more than 336 days back was looked at'
    market.stop()
    return len(market.said)


def custody_cases(exe, work, table):
    """What is in the file, and what a market that starts again makes of it."""
    state = work / 'custody-slots.txt'
    thing = '11 S_TestOnlyThing 0'      # priced so that no NPC ever trades it (desk_table)
    now = 700000 * DAY
    market = Market(exe, table, state)
    side = MapSide(items=20, inf=50000)
    assert transact(market, side, 5, ADD, now, status=STORED, stored=8, identifier=thing)[1] == YES
    assert transact(market, side, 5, ADD, now, status=BIDDING, other=3, price=1000, inf=3000, identifier=thing)[1] == YES
    market.ask('saving 5')
    saved = state.read_text()
    assert 'slot 1 1 8 0 0 0 0 0 700000 0 0 0 0 ' + thing in saved and 'slot 2 4 0 3000 3 1000 0 0 700000 0 0 0 0 ' + thing in saved, saved
    assert market.ask('awaiting') == []
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=5, identifier=thing)[1] == YES
    assert transact(market, side, 5, GET, now, slot=2, identifier=thing)[1] == YES
    assert (side.items, side.inf) == (17, 50000) and state.read_text() == saved, 'the file changed before the hero was saved'
    assert market.inventory(5, now)[1] == [dict(id=1, status=STORED, stored=3, inf=0, other=0, price=0, side=0, cancelled=0, merged=0, **{'del': 0}, ident=thing)]
    # Stopped before the hero was saved: the hero is as before the two withdrawals, and so is the market.
    market.stop()
    market = Market(exe, table, state)
    assert market.mode() == 1 and market.said == ['ACK', 'ready heroes=1 slots=2 put_back=0'], market.said
    assert [(slot['id'], slot['status'], slot['stored'], slot['inf'], slot['other']) for slot in market.inventory(5, now)[1]] == [
        (1, STORED, 8, 0, 0), (2, BIDDING, 0, 3000, 3)]
    # Again, and this time the hero's record leaves for the database between the two withdrawals.
    side = MapSide(items=12, inf=47000)
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=5, identifier=thing)[1] == YES
    assert market.ask('awaiting') == []
    market.ask('saving 5')
    assert market.ask('awaiting') == ['awaiting 5']
    assert transact(market, side, 5, GET, now, slot=2, identifier=thing)[1] == YES     # after the record left the map server
    in_flight = state.read_text()
    assert 'slot 1 1 3 0 0 0 0 0 700000 5 0 0 0 ' in in_flight and 'slot 2 4 0 3000 3 1000 0 0 700000 0 0 0 0 ' in in_flight, in_flight
    # Stopped now. Whether or not that record reached the database, nothing is lost: the five
    # items are back in the slot (the hero may have them as well), the bid was never withdrawn.
    market.stop()
    market = Market(exe, table, state)
    assert market.mode() == 1 and market.said == ['put_back ident=5 slot=1 items=5 inf=0', 'ACK', 'ready heroes=1 slots=2 put_back=1',
                                              'slots written heroes=1 slots=2'], market.said      # what was put back is written at once
    assert [(slot['id'], slot['stored'], slot['inf']) for slot in market.inventory(5, now)[1]] == [(1, 8, 0), (2, 0, 3000)]
    assert ' 5 0 0 0 ' + thing not in state.read_text(), 'the note stayed in the file after the amount went back'
    # Without a stop: the note goes when the record is in the database, and only then.
    side = MapSide(items=12, inf=47000)
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=5, identifier=thing)[1] == YES
    market.ask('saving 5')
    assert transact(market, side, 5, GET, now, slot=2, identifier=thing)[1] == YES
    market.ask('saved 5')
    assert market.ask('awaiting') == [] and 'hero_saved ident=5' in market.said
    text = state.read_text()
    assert 'slot 1 1 3 0 0 0 0 0 700000 0 0 0 0 ' in text and 'slot 2 4 0 3000 3 1000 0 0 700000 0 0 0 0 ' in text, text
    market.ask('saved 5')                       # nothing awaited: nothing changes
    assert state.read_text() == text
    market.ask('saving 5')                      # the withdrawn bid leaves with the next record
    assert 'slot 2 4 0 0 3 1000 0 0 700000 0 3000 0 1 ' in state.read_text() and market.ask('awaiting') == ['awaiting 5']
    market.ask('saving 5')                      # a second record before the first is in the database
    assert 'slot 2 4 0 0 3 1000 0 0 700000 0 3000 0 1 ' in state.read_text() and market.ask('awaiting') == ['awaiting 5']
    market.ask('saved 5')
    text = state.read_text()
    assert 'slot 2 ' not in text and 'hero 5 0 2 1 - Tester' in text, text
    market.stop()
    market = Market(exe, table, state)
    assert market.mode() == 1 and market.said == ['ACK', 'ready heroes=1 slots=1 put_back=0'] and len(market.inventory(5, now)[1]) == 1

    # Only the map server stops (the DbServer runs on): the hero is as its last save, and the
    # slots go back to that save too, with whatever a transaction was holding.
    side = MapSide(items=12, inf=47000)
    assert market.ask('unsaved') == []
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=2, identifier=thing)[1] == YES
    assert transact(market, side, 5, ADD, now, status=STORED, stored=6, identifier=thing)[1] == YES
    code, command = market.request(5, GET, now, slot=1, identifier=thing)
    assert code == RUNS and market.ask('unsaved') == ['unsaved 5'] and len(market.inventory(5, now)[1]) == 2
    market.ask('left 5')
    assert 'undone ident=5 slots=1' in market.said and market.ask('unsaved') == [] and market.ask('pending') == []
    assert market.update(command['xid'], YES, now) is None
    assert [(slot['id'], slot['stored']) for slot in market.inventory(5, now)[1]] == [(1, 3)] and state.read_text() == text
    side = MapSide(items=12, inf=47000)
    assert transact(market, side, 5, GET_AMOUNT, now, slot=1, stored=1, identifier=thing)[1] == YES     # the slot is free again
    market.ask('saving 5')
    market.ask('saved 5')
    assert 'slot 1 1 2 0 0 0 0 0 700000 0 0 0 0 ' in state.read_text()
    assert transact(market, side, 5, CHANGE_AMOUNT, now, slot=1, status=STORED, stored=1, identifier=thing)[1] == YES
    market.ask('saving 5')
    assert 'slot 1 1 3 0 0 0 0 0 700000 0 0 0 0 ' in state.read_text() and market.ask('unsaved') == []
    market.stop()
    market = Market(exe, table, state)
    assert market.mode() == 1 and [(slot['id'], slot['stored']) for slot in market.inventory(5, now)[1]] == [(1, 3)]

    # Slots belong to a character: the market asks once in a run when the character was created.
    assert market.ask('wants 5') == ['wants=1'] and market.ask('wants 77') == ['wants=0']
    market.ask('born 5 ')                       # not known: nothing is concluded
    assert market.ask('wants 5') == ['wants=0'] and ' - Tester' in state.read_text()
    market.stop()
    market = Market(exe, table, state)
    market.ask('born 5 2026-12-01_10:00:00')
    market.ask('tick %d' % now)                 # the stamp is written by the next tick
    assert 'hero 5 0 3 1 2026-12-01_10:00:00 Tester' in state.read_text(), state.read_text()
    market.stop()
    market = Market(exe, table, state)
    assert market.ask('wants 5') == ['wants=1']
    market.ask('born 5 2026-12-01_10:00:00')    # the same character: its slots stay
    market.ask('born 5 2027-01-01_00:00:00')    # told once a run; a second word changes nothing
    assert len(market.inventory(5, now)[1]) == 1 and not any(line.startswith('dropped') for line in market.said)
    market.stop()
    market = Market(exe, table, state)
    market.ask('born 5 bad stamp')              # not a stamp: not known
    assert len(market.inventory(5, now)[1]) == 1
    market.stop()
    before_drop = state.read_text()
    market = Market(exe, table, state)
    market.ask('born 5 2027-01-01_00:00:00')    # another character has number 5 now
    assert 'dropped ident=5 slots=1: another character has this number now' in market.said
    assert market.inventory(5, now) == (0, []) and 'hero 5 0 3 0 2027-01-01_00:00:00 Tester' in state.read_text()
    market.stop()
    state.write_bytes(before_drop.encode('ascii'))      # the following cases go on with the first character
    market = Market(exe, table, state)
    assert market.mode() == 1 and len(market.inventory(5, now)[1]) == 1

    # 14.0.21: an item no trader deals in is refused before anything is taken: an Abort that never
    # ran (its result is Waiting, where full slots say No), nothing pending, nothing in the slots.
    before = (side.items, side.inf, market.inventory(5, now)[1], state.read_text())
    for request in (dict(status=STORED, stored=2), dict(status=BIDDING, other=2, price=500, inf=1000)):
        code, command = market.request(5, ADD, now, identifier='11 S_NoSuchThing 0', **request)
        assert code == REFUSED and (command['update'], command['res'], command['del'], command['type'], command['subid']) == (ABORT, WAITING, 1, ADD, 2), command
        side.finish(command)
        assert market.ask('pending') == [] and market.said[-1] == 'untraded ident=5 item=11 S_NoSuchThing 0', market.said[-3:]
    assert before == (side.items, side.inf, market.inventory(5, now)[1], state.read_text())
    assert market.request(5, ADD, now, status=BIDDING, other=2, price=0, inf=0, identifier='11 S_NoSuchThing 0')[0] == FAIL    # a bad request is still only a bad request

    # Slot counts: only ever larger, 0 is "not limited" (200 here); a full hero gets an Abort.
    assert market.ask('size 5 2') == ['request=2'] and market.inventory(5, now)[0] == 2
    assert market.ask('size 5 1') == ['request=2'] and market.inventory(5, now)[0] == 2
    assert transact(market, side, 5, ADD, now, status=STORED, stored=1, identifier=thing)[1] == YES
    code, command = market.request(5, ADD, now, status=STORED, stored=1, identifier=thing)
    assert code == REFUSED and (command['update'], command['res'], command['del'], command['type']) == (ABORT, NO, 1, ADD), command
    assert market.ask('pending') == [] and market.ask('size 5 0') == ['request=2'] and market.inventory(5, now)[0] == 0
    assert market.ask('size 9 -1') == ['request=0'] and market.ask('size 9 3') == ['request=2']
    market.ask('saving 9')
    assert 'hero 9 3 0 0 - Tester' in state.read_text()
    # 14.0.21: each write of the slots file says so on the console (a session's record shows they were kept).
    assert market.said[-1] == 'slots written heroes=2 slots=2', market.said[-3:]
    side = MapSide(items=400, inf=0)
    for _ in range(198):
        assert transact(market, side, 5, ADD, now, status=STORED, stored=1, identifier=thing)[1] == YES
    assert transact(market, side, 5, ADD, now, status=STORED, stored=1, identifier=thing)[0] == REFUSED and len(market.inventory(5, now)[1]) == 200

    # auc_reminv and a deleted character.
    assert market.ask('remove 5 1') == ['removed=1'] and market.ask('remove 5 1') == ['removed=0'] and len(market.inventory(5, now)[1]) == 199
    held = market.inventory(5, now)[1][0]['id']
    code, command = market.request(5, GET, now, slot=held, identifier=thing)
    assert code == RUNS and market.ask('remove 5 %d' % held) == ['removed=0'], 'a slot held by a transaction was removed'
    market.ask('saving 5')
    assert state.read_text().count('\nslot ') == 199
    market.ask('deleted 5')
    assert market.update(command['xid'], YES, now) is None and market.ask('pending') == [] and market.inventory(5, now) == (0, [])
    assert market.ask('heroes') == ['heroes=1'] and 'hero 5 ' not in state.read_text() and 'hero 9 3 0 0 - ' in state.read_text()
    market.stop()

    if os.name == 'nt':
        return 'the slots file (failing writes: POSIX only)'
    # While the file cannot be written a hero can take things out and put nothing in.
    flag = work / 'fail-writes'
    market = Market(exe, table, state, fail_flag=flag)
    side = MapSide(items=10, inf=10000)
    assert transact(market, side, 7, ADD, now, status=STORED, stored=4, identifier=thing)[1] == YES
    market.ask('saving 7')
    before = state.read_bytes()
    assert b'slot 1 1 4 0 0 0 0 0 700000 0 0 0 0 ' in before
    assert transact(market, side, 7, GET_AMOUNT, now, slot=1, stored=1, identifier=thing)[1] == YES
    flag.write_text('')
    market.ask('saving 7')
    assert 'slots not saved error=5: nothing new is taken until they are' in market.said and state.read_bytes() == before
    assert market.request(7, ADD, now, status=STORED, stored=1, identifier=thing)[0] == FAIL
    assert market.request(7, CHANGE_STATUS, now, slot=1, status=FOR_SALE, price=9, identifier=thing)[0] == FAIL
    assert transact(market, side, 7, GET_AMOUNT, now, slot=1, stored=1, identifier=thing)[1] == YES and side.items == 8
    market.ask('tick %d' % (now + 1))
    assert state.read_bytes() == before and market.said.count('slots not saved error=5: nothing new is taken until they are') == 1
    flag.unlink()
    market.ask('tick %d' % (now + 1))           # once a second
    assert state.read_bytes() == before
    market.ask('tick %d' % (now + 2))
    # What is written is the record that could not be written then: three left, one noted.
    assert 'slots saved again' in market.said and b'slot 1 1 3 0 0 0 0 0 700000 1 0 0 0 ' in state.read_bytes()
    assert transact(market, side, 7, ADD, now, status=STORED, stored=1, identifier=thing)[1] == YES
    market.stop()
    return 'the slots file (with failing writes)'


def batch_case(exe, work, table, rows):
    market = Market(exe, table, work / 'batch-slots.txt')
    text = ''.join('%s\n%d\n%d\n' % (row[3], prices.counts(row[3])[1], prices.counts(row[3])[0]) for row in rows.values())
    value = 0x811c9dc5
    for byte in text.encode():
        value = ((value ^ byte) * 0x01000193) & 0xffffffff
    assert market.ask('batch') == ['batch bytes=%d fnv=%08x end=0' % (len(text), value)], 'the batch text differs from the table'
    market.stop()
    return len(text)


def stops_case(exe, work, table, seed, steps):
    """Random use with stops at any moment: nothing a hero owned is ever lost.

    The item is one no NPC ever trades (desk_table): what the hero and the market hold together can
    only change through the listing fee (counted) and through a stop while a hero record is on
    its way to the database, which may double a thing."""
    random.seed(seed)
    state = work / ('stops-%d-slots.txt' % seed)
    thing = '11 S_TestOnlyThing 0'
    now = 800000 * DAY
    market = Market(exe, table, state)
    live = MapSide(items=60, inf=200000)        # the hero in the map server's memory
    saved = live.copy()                         # the hero's record in the database
    flights = []                                # records that left the map server and are not yet in the database
    items_owned, inf_owned = live.items, live.inf
    stops = quiet = doubled = map_stops = 0

    def market_holds():
        slots = market.inventory(5, now)[1]
        return sum(slot['stored'] for slot in slots), sum(slot['inf'] for slot in slots), slots

    for step in range(steps):
        roll = random.random()
        stored, inf, slots = market_holds()
        if roll < 0.10:
            # The DbServer and the map server stop. The hero is what the database holds: any
            # number of the records on their way got there, in order.
            landed = random.randint(0, len(flights))
            if landed:
                saved = flights[landed - 1]
            under_way = bool(flights)
            market.stop()
            market = Market(exe, table, state)
            assert market.mode() == 1, market.said
            live, flights = saved.copy(), []
            stored, inf, _ = market_holds()
            total_items, total_inf = live.items + stored, live.inf + inf + live.fees
            if under_way:
                # Nothing is lost; the stop fell between the two halves of a save and may have doubled something.
                assert total_items >= items_owned and total_inf >= inf_owned, (seed, step, 'lost')
                doubled += total_items > items_owned or total_inf > inf_owned
            else:
                # No record was under way: the hero and the slots are exactly as at the last save.
                assert total_items == items_owned and total_inf == inf_owned, (seed, step, 'changed by a quiet stop')
                quiet += 1
            items_owned, inf_owned = total_items, total_inf
            stops += 1
            continue
        if roll < 0.14:
            # Only the map server stops. The DbServer still writes every record that reached it;
            # the hero is the last of them, and its slots are undone to match.
            if flights:
                saved, flights = flights[-1], []
                market.ask('saved 5')
            if market.ask('unsaved'):
                market.ask('left 5')
            live = saved.copy()
            stored, inf, _ = market_holds()
            assert live.items + stored == items_owned and live.inf + inf + live.fees == inf_owned, (seed, step, 'changed by a map server stop')
            map_stops += 1
            continue
        if roll < 0.30:
            if not flights or random.random() < 0.3:
                market.ask('saving 5')          # the map server sends the hero
                flights.append(live.copy())
            else:
                saved, flights = flights[-1], []
                market.ask('saved 5')           # every record sent is in the database
            continue
        choice = random.random()
        if choice < 0.25 or not slots:
            if random.random() < 0.5:
                transact(market, live, 5, ADD, now, status=STORED, stored=random.randint(1, 10), identifier=thing)
            else:
                amount, price = random.randint(1, 10), random.randint(1, 900)
                transact(market, live, 5, ADD, now, status=BIDDING, other=amount, price=price, inf=amount * price, identifier=thing)
        else:
            slot = random.choice(slots)
            if choice < 0.45:
                transact(market, live, 5, GET, now, slot=slot['id'], identifier=thing)
            elif choice < 0.60 and slot['stored']:
                transact(market, live, 5, GET_AMOUNT, now, slot=slot['id'], stored=random.randint(1, slot['stored']), identifier=thing)
            elif choice < 0.75 and slot['status'] == STORED:
                transact(market, live, 5, CHANGE_STATUS, now, slot=slot['id'], status=FOR_SALE, price=random.randint(1, 2000), identifier=thing)
            elif choice < 0.85 and slot['status'] == STORED:
                transact(market, live, 5, CHANGE_AMOUNT, now, slot=slot['id'], status=STORED, stored=random.randint(1, 3), identifier=thing)
            elif choice < 0.95 and slot['status'] == BIDDING:
                transact(market, live, 5, CHANGE_AMOUNT, now, slot=slot['id'], status=BIDDING, other=1, price=slot['price'], inf=slot['price'], identifier=thing)
            else:
                transact(market, live, 5, GET_INF, now, slot=slot['id'], identifier=thing)
        # Without a stop every move is exact.
        stored, inf, _ = market_holds()
        assert live.items + stored == items_owned and live.inf + inf + live.fees == inf_owned, (seed, step, 'not exact')
    market.stop()
    return stops, quiet, doubled, map_stops


def npc_money_case(exe, work, table, rows, seed, steps):
    """Random trading with the NPCs: every inf is accounted for, and trading alone never earns."""
    random.seed(seed)
    market = Market(exe, table, work / ('money-%d-slots.txt' % seed))
    names = random.sample(sorted(rows), 40)
    day = 900000
    side = MapSide(items=0, inf=10 ** 9)
    holding = {}                # identifier -> items the hero holds (bought from the NPC seller)
    spent = earned = trades = 0
    for step in range(steps):
        day += random.randint(0, 2)
        now = day * DAY + random.randint(0, DAY - 1)
        identifier = rows[random.choice(names)][3]
        reference, floor, cap, _ = rows[identifier.lower()]
        ask, bid = prices.quote(reference, floor, cap, identifier, day)
        assert ask >= bid and ask >= floor and (not cap or bid <= cap), identifier
        if holding.get(identifier) and random.random() < 0.6:
            amount = min(holding[identifier], random.randint(1, 10))
            side.items = amount
            assert transact(market, side, 5, ADD, now, status=STORED, stored=amount, identifier=identifier)[1] == YES
            slot = max(side.slots)
            listed = max(1, bid - random.randint(0, 3))
            inf_before = side.inf
            assert transact(market, side, 5, CHANGE_STATUS, now, slot=slot, status=FOR_SALE, price=listed, identifier=identifier)[1] == YES
            assert side.slots[slot] == dict(status=SOLD, stored=0, inf=amount * bid, other=amount, price=listed, ident=identifier), side.slots[slot]
            assert transact(market, side, 5, GET_INF, now, slot=slot, identifier=identifier)[1] == YES and slot not in side.slots
            holding[identifier] -= amount
            earned += side.inf - inf_before
            # The seller keeps at most nine tenths of the NPC bid.
            assert side.inf - inf_before <= amount * bid * 9 // 10 + 1, (identifier, side.inf - inf_before, amount * bid)
        else:
            amount = random.randint(1, 10)
            offer = ask + random.randint(0, 2)
            if amount * offer > side.inf:
                continue
            inf_before = side.inf
            assert transact(market, side, 5, ADD, now, status=BIDDING, other=amount, price=offer, inf=amount * offer, identifier=identifier)[1] == YES
            slot = max(side.slots)
            assert side.slots[slot] == dict(status=BOUGHT, stored=amount, inf=0, other=0, price=offer, ident=identifier), side.slots[slot]
            side.items = 0
            assert transact(market, side, 5, GET, now, slot=slot, identifier=identifier)[1] == YES and side.items == amount
            holding[identifier] = holding.get(identifier, 0) + amount
            spent += inf_before - side.inf
            assert inf_before - side.inf == amount * offer
        trades += 1
    assert side.inf == 10 ** 9 - spent + earned and market.inventory(5, day * DAY)[1] == []
    assert earned < spent, 'trading with the NPCs made money'
    market.stop()
    return trades, spent, earned


INERT = ('11 S_Nothing 0', '11 S_TestOnlyThing 0')


def desk_table(raw):
    """The app's table with two rows more, for things only the hero ever moves: the NPC seller asks
    100,000,000 for one and the NPC buyer pays nothing. (Until 14.0.21 the scenarios used names
    that were in no table; the market now refuses those.)"""
    lines = raw.decode('ascii').split('\n')
    body = lines[3:-2] + ['1 100000000 0 %s %s %s' % tuple(name.split(' ')) for name in INERT]
    body.sort(key=lambda line: ' '.join(line.split(' ')[3:]).lower())
    return '\n'.join(lines[:3] + body + ['end %d' % len(body), '']).encode('ascii')


def main():
    # Windows keeps a program's file locked while one instance of it still ends: the scenarios'
    # result does not depend on the folder going away.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        work = Path(temporary)
        exe = build(work)
        # The table the app carries (armport/content/local-market; equal to what the game data gives:
        # armport/tests/test_local_market.py).
        table = work / prices.TABLE_NAME
        table.write_bytes(desk_table(prices.committed_table()))
        rows = prices.read_table(table)
        assert len(rows) == prices.TABLE_ROWS + len(INERT)
        settings = settings_cases(exe, work, table)
        trust = slots_file_cases(exe, work, table)
        said = trading_cases(exe, work, table, rows)
        custody = custody_cases(exe, work, table)
        batch = batch_case(exe, work, table, rows)
        stops = quiet = doubled = map_stops = 0
        for seed in range(12):
            more, still, twice, maps = stops_case(exe, work, table, seed, 400)
            stops, quiet, doubled, map_stops = stops + more, quiet + still, doubled + twice, map_stops + maps
        trades = spent = earned = 0
        for seed in range(3):
            more, out, back = npc_money_case(exe, work, table, rows, seed, 300)
            trades, spent, earned = trades + more, spent + out, earned + back
        print('PASS: local market (' + ('MSVC, Win32' if os.name == 'nt' else 'POSIX stand-in') + '): %d settings cases, %d untrusted slots files, '
              'every transaction type and both NPCs at the table\'s prices (%d console lines), %s, batch text %d bytes, '
              '%d stops in 4,800 random steps (%d with no save under way: hero and slots exactly as saved; %d during a save: '
              '%d doubled something; none lost anything; %d stops of the map server alone: exact), %d NPC trades (%d inf spent, %d back)'
              % (settings, trust, said, custody, batch, stops, quiet, stops - quiet, doubled, map_stops, trades, spent, earned))


if __name__ == '__main__':
    main()
