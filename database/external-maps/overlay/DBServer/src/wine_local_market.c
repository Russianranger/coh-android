#include "wine_local_market.h"
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

/* The rules of armport/server/local_market_prices.py; the table's config line must repeat them. */
#define SPREAD_PM 150
#define SWING_PM 150
#define DAY_SECONDS 1800
#define PRICE_BYTES_MAX (16u * 1024u * 1024u)
#define STATE_BYTES_MAX (4u * 1024u * 1024u)
#define AMOUNT_MAX 100000

typedef struct PriceRow { int ref, floor, cap; unsigned name; } PriceRow;

typedef struct Slot {
    CohMarketItem item;
    unsigned checked_day;       /* the last day whose NPC prices this slot was held against */
    int out_items[2], out_inf[2], out_other[2];
                                /* handed to the hero and not yet in a hero record that is in the
                                   database: [0] since the hero's last save left, [1] in that save */
    int deleted;                /* emptied; kept only for what it still notes above */
    int lock;                   /* the transaction that holds it */
} Slot;

typedef struct Hero {
    int ident, inv_size, last_id, awaiting, changed, count, capacity, image_count, image_capacity;
    int born_known;             /* asked for in this run of the DbServer */
    char born[COH_MARKET_BORN]; /* when the character was created: tells it from a later one with its number */
    char name[COH_MARKET_NAME];
    Slot *slots;                /* as the map server knows them */
    Slot *image;                /* as they were when the hero's record last left for the database:
                                   what the file holds */
} Hero;

typedef struct Pending {
    int xid, ident, type, slot_id, owner;
    unsigned since;
    CohMarketItem request;
} Pending;

static int g_mode = -2;         /* not yet decided */
static char g_prices_path[MAX_PATH], g_state_path[MAX_PATH];
static Hero *g_heroes;
static int g_hero_count, g_hero_capacity;
static Pending g_pending[COH_MARKET_PENDING];
static int g_pending_count, g_next_xid = 1;
static CohMarketCommand g_events[COH_MARKET_EVENTS];
static int g_event_first, g_event_count;
static int g_dirty, g_write_failed;
static unsigned g_write_tried, g_last_day;
static PriceRow *g_rows;
static char *g_names;
static int g_row_count, g_prices;      /* 0: not read yet, 1: in memory, -1: unusable */

static void say(const char *text)
{
    fprintf(stdout, "%s %s\n", COH_MARKET_LINE, text);
    fflush(stdout);
}

/* ---- small text helpers ---- */

static int lowerOf(int c)
{
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}

static int compareNames(const char *a, const char *b)
{
    for (;; a++, b++) {
        int x = lowerOf((unsigned char)*a), y = lowerOf((unsigned char)*b);
        if (x != y)
            return x < y ? -1 : 1;
        if (!x)
            return 0;
    }
}

/* A whole decimal number at *cursor, then one space or the end of the line. */
static int takeInt(char **cursor, int low, int high, int *value)
{
    char *p = *cursor;
    long long number = 0;
    int negative = 0, digits = 0;
    if (*p == '-') { negative = 1; p++; }
    for (; *p >= '0' && *p <= '9' && digits < 11; p++, digits++)
        number = number * 10 + (*p - '0');
    if (!digits || (*p && *p != ' '))
        return 0;
    if (negative)
        number = -number;
    if (number < low || number > high)
        return 0;
    *value = (int)number;
    *cursor = *p ? p + 1 : p;
    return 1;
}

static int plainText(const char *text, size_t limit)
{
    size_t i;
    for (i = 0; text[i]; i++)
        if (i >= limit || (unsigned char)text[i] < 0x20 || (unsigned char)text[i] > 0x7e || text[i] == '"' || text[i] == '\\')
            return 0;
    return i > 0;
}

static unsigned fnv1aLower(const char *text)
{
    unsigned hash = 0x811c9dc5u;
    for (; *text; text++)
        hash = (hash ^ (unsigned)lowerOf((unsigned char)*text)) * 0x01000193u;
    return hash;
}

static unsigned fnv1aBytes(const char *data, size_t size)
{
    unsigned hash = 0x811c9dc5u;
    size_t i;
    for (i = 0; i < size; i++)
        hash = (hash ^ (unsigned char)data[i]) * 0x01000193u;
    return hash;
}

static unsigned mix(unsigned value)
{
    value ^= value >> 16;
    value *= 0x7feb352du;
    value ^= value >> 15;
    value *= 0x846ca68bu;
    value ^= value >> 16;
    return value;
}

/* ---- files ---- */

/* The whole file with a terminator, or NULL; *absent is 1 only when no such file exists. */
static char *readWhole(const char *path, unsigned limit, unsigned *size_out, int *absent)
{
    HANDLE file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD size, got = 0;
    char *data;
    *absent = 0;
    if (file == INVALID_HANDLE_VALUE) {
        *absent = GetLastError() == ERROR_FILE_NOT_FOUND;
        return NULL;
    }
    size = GetFileSize(file, NULL);
    data = size == INVALID_FILE_SIZE || size > limit ? NULL : (char *)malloc(size + 1);
    if (data && (!ReadFile(file, data, size, &got, NULL) || got != size)) {
        free(data);
        data = NULL;
    }
    CloseHandle(file);
    if (data) {
        data[size] = 0;
        *size_out = (unsigned)size;
    }
    return data;
}

/* ---- the price table ---- */

/* Ends the line at *cursor and returns it; NULL at the end of the text. */
static char *takeLine(char **cursor)
{
    char *line = *cursor, *end;
    if (!line || !*line)
        return NULL;
    end = strchr(line, '\n');
    if (!end)
        return NULL;            /* every line of our files ends with a newline */
    *end = 0;
    *cursor = end + 1;
    return line;
}

static int pricesConfigLine(const char *line)
{
    char expected[160];
    _snprintf(expected, sizeof(expected), "config sell_fee_pm 50 sold_fee_pm 100 min_fee 5 spread_pm %d swing_pm %d day_seconds %d",
        SPREAD_PM, SWING_PM, DAY_SECONDS);
    expected[sizeof(expected) - 1] = 0;
    return !strcmp(line, expected);
}

/* 1 when the file begins like a price table of these rules (startup: only its first lines). */
static int pricesLookRight(void)
{
    HANDLE file = CreateFileA(g_prices_path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    char head[512], *cursor = head, *line;
    DWORD size, got = 0;
    int ok = 0;
    if (file == INVALID_HANDLE_VALUE)
        return 0;
    size = GetFileSize(file, NULL);
    if (size != INVALID_FILE_SIZE && size >= 64 && size <= PRICE_BYTES_MAX
        && ReadFile(file, head, size < sizeof(head) - 1 ? size : (DWORD)sizeof(head) - 1, &got, NULL) && got >= 64) {
        head[got] = 0;
        line = takeLine(&cursor);
        ok = line && !strcmp(line, COH_MARKET_PRICES_HEADER);
        for (line = ok ? takeLine(&cursor) : NULL; line && line[0] == '#'; line = takeLine(&cursor))
            ;
        ok = ok && line && pricesConfigLine(line);
    }
    CloseHandle(file);
    return ok;
}

static void pricesUnusable(char *data, const char *reason, int row)
{
    char text[160];
    free(data);
    free(g_rows);
    free(g_names);
    g_rows = NULL;
    g_names = NULL;
    g_row_count = 0;
    g_prices = -1;
    _snprintf(text, sizeof(text), "prices unusable reason=%s row=%d: no NPC trades until the DbServer restarts", reason, row);
    text[sizeof(text) - 1] = 0;
    say(text);
}

/* Reads the table on first use. 1 when it is in memory. */
static int pricesReady(void)
{
    char *data, *cursor, *line, text[96];
    unsigned size = 0, used = 0;
    int absent, count = 0, capacity, ended = 0;
    if (g_prices)
        return g_prices > 0;
    data = readWhole(g_prices_path, PRICE_BYTES_MAX, &size, &absent);
    if (!data) {
        pricesUnusable(NULL, "unreadable", 0);
        return 0;
    }
    cursor = data;
    line = takeLine(&cursor);
    if (!line || strcmp(line, COH_MARKET_PRICES_HEADER)) {
        pricesUnusable(data, "header", 0);
        return 0;
    }
    for (line = takeLine(&cursor); line && line[0] == '#'; line = takeLine(&cursor))
        ;
    if (!line || !pricesConfigLine(line)) {
        pricesUnusable(data, "config", 0);
        return 0;
    }
    capacity = (int)(size / 12) + 1;    /* no row is shorter than 12 bytes */
    g_rows = (PriceRow *)malloc(sizeof(PriceRow) * (size_t)capacity);
    g_names = (char *)malloc(size + 1);
    if (!g_rows || !g_names) {
        pricesUnusable(data, "memory", 0);
        return 0;
    }
    while ((line = takeLine(&cursor)) != NULL) {
        PriceRow row;
        int kind, level, written;
        char *name, *space;
        if (!strncmp(line, "end ", 4)) {
            char *number = line + 4;
            int stated;
            ended = takeInt(&number, 0, 10000000, &stated) && !*number && stated == count && !*cursor;
            break;
        }
        if (count >= capacity || !takeInt(&line, 1, 100000000, &row.ref) || !takeInt(&line, 1, 100000000, &row.floor)
            || !takeInt(&line, 0, 100000000, &row.cap) || !takeInt(&line, 0, 99, &kind)) {
            pricesUnusable(data, "row", count + 1);
            return 0;
        }
        name = line;
        space = strchr(name, ' ');
        if (!space || space == name) {
            pricesUnusable(data, "row", count + 1);
            return 0;
        }
        *space = 0;
        line = space + 1;
        if (!takeInt(&line, 0, 99, &level) || *line || !plainText(name, COH_MARKET_IDENTIFIER - 8)) {
            pricesUnusable(data, "row", count + 1);
            return 0;
        }
        row.name = used;
        written = size - used < COH_MARKET_IDENTIFIER ? -1
            : _snprintf(g_names + used, COH_MARKET_IDENTIFIER, "%d %s %d", kind, name, level);
        if (written <= 0 || written >= COH_MARKET_IDENTIFIER) {
            pricesUnusable(data, "row", count + 1);
            return 0;
        }
        /* Rows are looked up by halving: they must be in order, each once. */
        if (count && compareNames(g_names + g_rows[count - 1].name, g_names + used) >= 0) {
            pricesUnusable(data, "order", count + 1);
            return 0;
        }
        used += (unsigned)written + 1;
        g_rows[count++] = row;
    }
    if (!ended || !count) {
        pricesUnusable(data, "end", count);
        return 0;
    }
    free(data);
    /* Give back what the estimates above did not need. */
    data = (char *)realloc(g_names, used);
    g_names = data ? data : g_names;
    data = (char *)realloc(g_rows, sizeof(PriceRow) * (size_t)count);
    g_rows = data ? (PriceRow *)data : g_rows;
    g_row_count = count;
    g_prices = 1;
    _snprintf(text, sizeof(text), "prices rows=%d bytes=%u", count, size);
    text[sizeof(text) - 1] = 0;
    say(text);
    return 1;
}

static const PriceRow *findPrice(const char *identifier)
{
    int low = 0, high;
    if (!pricesReady())
        return NULL;
    high = g_row_count - 1;
    while (low <= high) {
        int middle = low + (high - low) / 2;
        int order = compareNames(identifier, g_names + g_rows[middle].name);
        if (!order)
            return &g_rows[middle];
        if (order < 0)
            high = middle - 1;
        else
            low = middle + 1;
    }
    return NULL;
}

static void quote(const PriceRow *row, const char *identifier, unsigned day, int *ask, int *bid)
{
    long long factor = 1000 - SWING_PM + (long long)(mix(fnv1aLower(identifier) ^ (day * 0x9e3779b1u)) % (unsigned)(2 * SWING_PM + 1));
    long long asked = ((long long)row->ref * (1000 + SPREAD_PM) * factor + 999999) / 1000000;
    long long offered = (long long)row->ref * (1000 - SPREAD_PM) * factor / 1000000;
    if (asked < row->floor)
        asked = row->floor;
    if (asked > COH_MARKET_MAX_INF)
        asked = COH_MARKET_MAX_INF;
    if (row->cap && offered > row->cap)
        offered = row->cap;
    *ask = (int)asked;
    *bid = (int)offered;
}

int cohMarketHistory(const char *identifier, unsigned now, int *buying, int *selling, unsigned *dates, int *prices)
{
    const PriceRow *row;
    unsigned hash, day = now / DAY_SECONDS, back;
    int count = 0;
    *buying = *selling = 0;
    if (cohMarketMode() != 1 || !identifier || !plainText(identifier, COH_MARKET_IDENTIFIER - 1))
        return 0;
    row = findPrice(identifier);
    if (!row)
        return 0;
    hash = fnv1aLower(identifier);
    *selling = 20 + (int)(hash % 80);
    *buying = 20 + (int)((hash >> 8) % 80);
    for (back = 0; back < 3 && back <= day && count < COH_MARKET_HISTORY; back++) {
        unsigned then = day - back, start = then * DAY_SECONDS, when;
        int ask, bid;
        quote(row, identifier, then, &ask, &bid);
        when = start + mix(hash ^ (then * 0x85ebca6bu)) % DAY_SECONDS;
        dates[count] = when > now ? start : when;
        prices[count++] = ask;
        if (count < COH_MARKET_HISTORY && bid > 0) {
            when = start + mix(hash ^ (then * 0xc2b2ae35u)) % DAY_SECONDS;
            dates[count] = when > now ? start : when;
            prices[count++] = bid;
        }
    }
    return count;
}

unsigned cohMarketBatchText(char **text)
{
    char *out;
    size_t used = 0, room;
    int i;
    *text = NULL;
    if (cohMarketMode() != 1 || !pricesReady())
        return 0;
    room = (size_t)g_row_count * (COH_MARKET_IDENTIFIER + 8) + 1;
    out = (char *)malloc(room);
    if (!out)
        return 0;
    for (i = 0; i < g_row_count; i++) {
        const char *identifier = g_names + g_rows[i].name;
        unsigned hash = fnv1aLower(identifier);
        int written = _snprintf(out + used, room - used, "%s\n%d\n%d\n", identifier, 20 + (int)((hash >> 8) % 80), 20 + (int)(hash % 80));
        if (written <= 0 || (size_t)written >= room - used) {
            free(out);
            return 0;
        }
        used += (size_t)written;
    }
    out[used] = 0;
    *text = out;
    return (unsigned)used;
}

void cohMarketFree(void *memory)
{
    free(memory);
}

/* ---- the slots in memory ---- */

static Hero *findHero(int ident)
{
    int i;
    for (i = 0; i < g_hero_count; i++)
        if (g_heroes[i].ident == ident)
            return &g_heroes[i];
    return NULL;
}

static Hero *addHero(int ident)
{
    Hero *hero;
    if (g_hero_count >= COH_MARKET_HEROES)
        return NULL;
    if (g_hero_count == g_hero_capacity) {
        int capacity = g_hero_capacity ? g_hero_capacity * 2 : 8;
        Hero *grown = (Hero *)realloc(g_heroes, sizeof(Hero) * (size_t)capacity);
        if (!grown)
            return NULL;
        g_heroes = grown;
        g_hero_capacity = capacity;
    }
    hero = &g_heroes[g_hero_count++];
    memset(hero, 0, sizeof(*hero));
    hero->ident = ident;
    return hero;
}

/* A creation stamp as one word of the file: 1 when it fits and holds nothing else. */
static int bornText(char *out, const char *born)
{
    size_t i;
    for (i = 0; born[i]; i++) {
        char c = born[i];
        if (i >= COH_MARKET_BORN - 1 || !((c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')
            || c == ':' || c == '-' || c == '_' || c == '.'))
            return 0;
        out[i] = c;
    }
    out[i] = 0;
    return i > 0;
}

static void nameHero(Hero *hero, const char *name)
{
    size_t i;
    for (i = 0; name && name[i] && i < COH_MARKET_NAME - 1; i++)
        hero->name[i] = (unsigned char)name[i] < 0x20 || (unsigned char)name[i] == 0x7f ? '?' : name[i];
    hero->name[i] = 0;
}

static Slot *addSlot(Hero *hero)
{
    Slot *slot;
    if (hero->count == hero->capacity) {
        int capacity = hero->capacity ? hero->capacity * 2 : 8;
        Slot *grown = (Slot *)realloc(hero->slots, sizeof(Slot) * (size_t)capacity);
        if (!grown)
            return NULL;
        hero->slots = grown;
        hero->capacity = capacity;
    }
    slot = &hero->slots[hero->count++];
    memset(slot, 0, sizeof(*slot));
    return slot;
}

static Slot *findSlot(Hero *hero, int id)
{
    int i;
    for (i = 0; hero && i < hero->count; i++)
        if (hero->slots[i].item.id == id && !hero->slots[i].deleted)
            return &hero->slots[i];
    return NULL;
}

static int liveSlots(const Hero *hero)
{
    int i, live = 0;
    for (i = 0; i < hero->count; i++)
        live += !hero->slots[i].deleted;
    return live;
}

static int notesSomething(const Slot *slot)
{
    return slot->out_items[0] || slot->out_items[1] || slot->out_inf[0] || slot->out_inf[1] || slot->out_other[0] || slot->out_other[1];
}

/* Emptied slots that note nothing any more leave the list. */
static void dropEmptied(Hero *hero)
{
    int i, kept = 0;
    for (i = 0; i < hero->count; i++)
        if (!hero->slots[i].deleted || notesSomething(&hero->slots[i]))
            hero->slots[kept++] = hero->slots[i];
    hero->count = kept;
}

/* The slots as they are now become what the file holds for this hero. */
static int takeImage(Hero *hero)
{
    int i;
    if (hero->count > hero->image_capacity) {
        Slot *grown = (Slot *)realloc(hero->image, sizeof(Slot) * (size_t)hero->count);
        if (!grown)
            return 0;
        hero->image = grown;
        hero->image_capacity = hero->count;
    }
    for (i = 0; i < hero->count; i++) {
        hero->image[i] = hero->slots[i];
        hero->image[i].lock = 0;
    }
    hero->image_count = hero->count;
    hero->changed = 0;
    return 1;
}

/* Sold and Bought are ForSale and Bidding with nothing left to trade (AuctionServer.c). */
static void settleStatus(CohMarketItem *item)
{
    if (!item->amt_stored && item->status == COH_MARKET_FOR_SALE)
        item->status = COH_MARKET_SOLD;
    else if (item->amt_stored && item->status == COH_MARKET_SOLD)
        item->status = COH_MARKET_FOR_SALE;
    if (!item->amt_other && item->status == COH_MARKET_BIDDING)
        item->status = COH_MARKET_BOUGHT;
    else if (item->amt_other && item->status == COH_MARKET_BOUGHT)
        item->status = COH_MARKET_BIDDING;
}

/* ---- the slots file ---- */

static int writeState(void)
{
    char *text, temporary[MAX_PATH + 8], line[64];
    size_t room = 256, used;
    int i, j, heroes = 0, slots = 0, written, ok;
    HANDLE file;
    DWORD done = 0;
    for (i = 0; i < g_hero_count; i++)
        room += 160 + (size_t)g_heroes[i].image_count * (COH_MARKET_IDENTIFIER + 200);
    text = (char *)malloc(room);
    if (!text)
        return 0;
    used = (size_t)_snprintf(text, room, "%s\n", COH_MARKET_STATE_HEADER);
    for (i = 0; i < g_hero_count; i++) {
        const Hero *hero = &g_heroes[i];
        if (!hero->image_count && !hero->inv_size && !hero->last_id)
            continue;
        written = _snprintf(text + used, room - used, "hero %d %d %d %d %s %s\n", hero->ident, hero->inv_size, hero->last_id,
            hero->image_count, hero->born[0] ? hero->born : "-", hero->name);
        if (written <= 0 || (size_t)written >= room - used) {
            free(text);
            return 0;
        }
        used += (size_t)written;
        heroes++;
        for (j = 0; j < hero->image_count; j++) {
            const Slot *slot = &hero->image[j];
            const CohMarketItem *item = &slot->item;
            written = _snprintf(text + used, room - used, "slot %d %d %d %d %d %d %d %d %u %d %d %d %d %s\n", item->id, item->status,
                item->amt_stored, item->inf_stored, item->amt_other, item->price, item->amt_cancelled, item->merged_bid ? 1 : 0,
                slot->checked_day, slot->out_items[0] + slot->out_items[1], slot->out_inf[0] + slot->out_inf[1],
                slot->out_other[0] + slot->out_other[1], slot->deleted ? 1 : 0, item->identifier);
            if (written <= 0 || (size_t)written >= room - used) {
                free(text);
                return 0;
            }
            used += (size_t)written;
            slots++;
        }
    }
    written = _snprintf(line, sizeof(line), "end %d %d %08x\n", heroes, slots, fnv1aBytes(text, used));
    if (written <= 0 || (size_t)written >= sizeof(line) || used + (size_t)written >= room) {
        free(text);
        return 0;
    }
    memcpy(text + used, line, (size_t)written);
    used += (size_t)written;
    _snprintf(temporary, sizeof(temporary), "%s.tmp", g_state_path);
    temporary[sizeof(temporary) - 1] = 0;
    file = CreateFileA(temporary, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    ok = file != INVALID_HANDLE_VALUE;
    if (ok) {
        ok = WriteFile(file, text, (DWORD)used, &done, NULL) && done == used && FlushFileBuffers(file);
        ok = CloseHandle(file) && ok;
        ok = ok && MoveFileExA(temporary, g_state_path, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH);
        if (!ok) {
            DWORD error = GetLastError();
            DeleteFileA(temporary);
            SetLastError(error);
        }
    }
    free(text);
    return ok;
}

/* When a hero's record leaves for the database, when it is there, and when a hero goes. A
 * failed write is tried again by the tick; until one succeeds the market takes nothing new
 * from a hero. */
static void saveState(void)
{
    g_dirty = 1;
    if (writeState()) {
        char text[64];
        int i, slots = 0;
        if (g_write_failed)
            say("slots saved again");
        g_dirty = g_write_failed = 0;
        /* 14.0.21: a line for each write, so that a session's console shows the slots were kept. */
        for (i = 0; i < g_hero_count; i++)
            slots += liveSlots(&g_heroes[i]);
        _snprintf(text, sizeof(text), "slots written heroes=%d slots=%d", g_hero_count, slots);
        text[sizeof(text) - 1] = 0;
        say(text);
    } else if (!g_write_failed) {
        char text[96];
        _snprintf(text, sizeof(text), "slots not saved error=%lu: nothing new is taken until they are", (unsigned long)GetLastError());
        text[sizeof(text) - 1] = 0;
        say(text);
        g_write_failed = 1;
    }
}

/* 1: read (or no file yet). 0: there is a file and it cannot be trusted. */
static int loadState(int *put_back)
{
    char *data, *cursor, *line, *end_line = NULL;
    unsigned size = 0, tail, sum;
    int absent, heroes = 0, slots = 0, expected_heroes = -1, expected_slots = -1, left = 0;
    Hero *hero = NULL;
    *put_back = 0;
    data = readWhole(g_state_path, STATE_BYTES_MAX, &size, &absent);
    if (!data)
        return absent;
    if (size < 2 || data[size - 1] != '\n') {
        free(data);
        return 0;
    }
    /* The last line vouches for every byte before it. */
    for (tail = size - 1; tail > 0 && data[tail - 1] != '\n'; tail--)
        ;
    sum = fnv1aBytes(data, tail);
    cursor = data;
    line = takeLine(&cursor);
    if (!line || strcmp(line, COH_MARKET_STATE_HEADER)) {
        free(data);
        return 0;
    }
    while ((line = takeLine(&cursor)) != NULL) {
        if (!strncmp(line, "end ", 4)) {
            char *p = line + 4;
            unsigned stated = 0;
            int digits = 0;
            if (!takeInt(&p, 0, COH_MARKET_HEROES, &expected_heroes) || !takeInt(&p, 0, 10000000, &expected_slots)) {
                free(data);
                return 0;
            }
            for (; digits < 8 && ((*p >= '0' && *p <= '9') || (*p >= 'a' && *p <= 'f')); p++, digits++)
                stated = stated * 16 + (unsigned)(*p <= '9' ? *p - '0' : *p - 'a' + 10);
            if (digits != 8 || *p || *cursor || line != data + tail || stated != sum) {
                free(data);
                return 0;
            }
            end_line = line;
            break;
        }
        if (!strncmp(line, "hero ", 5)) {
            char *p = line + 5, *born, *space;
            int ident, inv_size, last_id;
            if (left || !takeInt(&p, 1, 0x7fffffff, &ident) || !takeInt(&p, 0, 10000, &inv_size)
                || !takeInt(&p, 0, 0x7fffffff, &last_id) || !takeInt(&p, 0, 100000, &left)
                || (space = strchr(born = p, ' ')) == NULL || findHero(ident) || (hero = addHero(ident)) == NULL) {
                free(data);
                return 0;
            }
            *space = 0;
            if (strcmp(born, "-") && !bornText(hero->born, born)) {
                free(data);
                return 0;
            }
            hero->inv_size = inv_size;
            hero->last_id = last_id;
            nameHero(hero, space + 1);
            heroes++;
        } else if (!strncmp(line, "slot ", 5) && hero && left > 0) {
            char *p = line + 5;
            Slot *slot;
            CohMarketItem item;
            int merged, deleted, out_items, out_inf, out_other, checked;
            memset(&item, 0, sizeof(item));
            if (!takeInt(&p, 1, hero->last_id, &item.id) || !takeInt(&p, COH_MARKET_STORED, COH_MARKET_BOUGHT, &item.status)
                || !takeInt(&p, 0, AMOUNT_MAX, &item.amt_stored) || !takeInt(&p, 0, COH_MARKET_MAX_INF, &item.inf_stored)
                || !takeInt(&p, 0, AMOUNT_MAX, &item.amt_other) || !takeInt(&p, 0, COH_MARKET_MAX_INF, &item.price)
                || !takeInt(&p, 0, AMOUNT_MAX, &item.amt_cancelled) || !takeInt(&p, 0, 1, &merged)
                || !takeInt(&p, 0, 0x7fffffff, &checked) || !takeInt(&p, 0, AMOUNT_MAX, &out_items)
                || !takeInt(&p, 0, COH_MARKET_MAX_INF, &out_inf) || !takeInt(&p, 0, AMOUNT_MAX, &out_other)
                || !takeInt(&p, 0, 1, &deleted) || !plainText(p, COH_MARKET_IDENTIFIER - 1) || findSlot(hero, item.id)) {
                free(data);
                return 0;
            }
            left--;
            slots++;
            if (deleted && !out_items && !out_inf && !out_other)
                continue;       /* an emptied slot that notes nothing is nothing */
            /* What the hero took out but may not have been saved with goes back in. */
            if ((long long)item.inf_stored + out_inf > COH_MARKET_MAX_INF || (slot = addSlot(hero)) == NULL) {
                free(data);
                return 0;
            }
            strcpy(item.identifier, p);
            item.merged_bid = merged;
            item.amt_stored += out_items;
            item.inf_stored += out_inf;
            item.amt_other += out_other;
            settleStatus(&item);
            slot->item = item;
            slot->checked_day = (unsigned)checked;
            if (out_items || out_inf || out_other) {
                char text[160];
                _snprintf(text, sizeof(text), "put_back ident=%d slot=%d items=%d inf=%d", hero->ident, item.id, out_items, out_inf);
                text[sizeof(text) - 1] = 0;
                say(text);
                (*put_back)++;
            }
        } else {
            free(data);
            return 0;
        }
    }
    free(data);
    if (!end_line || left || heroes != expected_heroes || slots != expected_slots)
        return 0;
    for (heroes = 0; heroes < g_hero_count; heroes++)
        if (!takeImage(&g_heroes[heroes]))
            return 0;
    return 1;
}

static int takeSetting(const char *name, char *value, DWORD room)
{
    DWORD length = GetEnvironmentVariableA(name, value, room);
    return length > 0 && length < 200 && !strchr(value, '"');
}

static int decideMode(void)
{
    char value[2], text[160];
    DWORD length;
    int put_back = 0, i, slots = 0;
    SetLastError(ERROR_SUCCESS);
    length = GetEnvironmentVariableA(COH_MARKET_ENVIRONMENT, value, sizeof(value));
    if (!length && GetLastError() == ERROR_ENVVAR_NOT_FOUND)
        return 0;
    if (length != 1 || value[0] != '1') {
        say("off reason=setting");
        return -1;
    }
    if (!takeSetting(COH_MARKET_PRICES_ENVIRONMENT, g_prices_path, sizeof(g_prices_path))
        || !takeSetting(COH_MARKET_STATE_ENVIRONMENT, g_state_path, sizeof(g_state_path))) {
        say("off reason=paths");
        return -1;
    }
    if (!pricesLookRight()) {
        say("off reason=price_table");
        return -1;
    }
    if (!loadState(&put_back)) {
        for (i = 0; i < g_hero_count; i++) {
            free(g_heroes[i].slots);
            free(g_heroes[i].image);
        }
        g_hero_count = 0;
        say("off reason=slots_file: it is left as it is");
        return -1;
    }
    for (i = 0; i < g_hero_count; i++)
        slots += g_heroes[i].count;
    fprintf(stdout, "\n%s\n", COH_MARKET_ACK);
    _snprintf(text, sizeof(text), "ready heroes=%d slots=%d put_back=%d", g_hero_count, slots, put_back);
    text[sizeof(text) - 1] = 0;
    say(text);
    g_mode = 1;                 /* saveState below asks for the mode */
    if (put_back)
        saveState();
    return 1;
}

int cohMarketMode(void)
{
    if (g_mode == -2)
        g_mode = decideMode();
    return g_mode;
}

/* ---- the NPCs ---- */

static void addEvent(int ident, int type, const CohMarketItem *item)
{
    CohMarketCommand *event;
    if (g_event_count == COH_MARKET_EVENTS) {       /* the oldest gives way; the slots are right either way */
        g_event_first = (g_event_first + 1) % COH_MARKET_EVENTS;
        g_event_count--;
    }
    event = &g_events[(g_event_first + g_event_count++) % COH_MARKET_EVENTS];
    memset(event, 0, sizeof(*event));
    event->ident = ident;
    event->update = COH_MARKET_COMMIT;
    event->type = type;
    event->res = COH_MARKET_YES;
    event->item = *item;
}

int cohMarketNextEvent(CohMarketCommand *command)
{
    if (!g_event_count)
        return 0;
    *command = g_events[g_event_first];
    g_event_first = (g_event_first + 1) % COH_MARKET_EVENTS;
    g_event_count--;
    return 1;
}

/* Holds one waiting bid or listing against the NPC prices of the days since it was last
 * looked at. Returns 1 when an NPC took it. */
static int lookAtSlot(Hero *hero, Slot *slot, unsigned today)
{
    CohMarketItem *item = &slot->item;
    const PriceRow *row;
    unsigned day;
    int buying, ask, bid;
    char text[200];
    if (slot->deleted || slot->lock || slot->checked_day >= today)
        return 0;
    buying = item->status == COH_MARKET_BIDDING && item->amt_other > 0 && !item->merged_bid;
    if (!buying && !(item->status == COH_MARKET_FOR_SALE && item->amt_stored > 0)) {
        slot->checked_day = today;
        return 0;
    }
    row = findPrice(item->identifier);
    if (!row) {
        if (g_prices > 0)
            slot->checked_day = today;      /* no NPC trades it (with no table in memory the days stay unlooked at) */
        return 0;
    }
    day = slot->checked_day + 1;
    if (today - day >= COH_MARKET_LOOKBACK_DAYS)
        day = today - COH_MARKET_LOOKBACK_DAYS + 1;
    slot->checked_day = today;
    for (;; day++) {
        quote(row, item->identifier, day, &ask, &bid);
        if (buying && item->price >= ask) {
            /* The buyer pays the bid (XactServer.c); the whole bid is filled. */
            int amount = item->amt_other;
            long long paid = (long long)item->price * amount;
            item->inf_stored = paid >= item->inf_stored ? 0 : item->inf_stored - (int)paid;
            item->amt_stored += amount;
            item->amt_other = 0;
            item->status = COH_MARKET_BOUGHT;
            _snprintf(text, sizeof(text), "npc_sold ident=%d slot=%d amount=%d bid=%d ask=%d day=%u", hero->ident, item->id, amount, item->price, ask, day);
            text[sizeof(text) - 1] = 0;
            say(text);
            addEvent(hero->ident, COH_MARKET_NPC_SOLD, item);
            hero->changed = 1;
            return 1;
        }
        if (!buying && bid > 0 && item->price <= bid && (long long)bid * item->amt_stored + item->inf_stored <= COH_MARKET_MAX_INF) {
            /* The seller gets the buyer's bid (XactServer.c); the whole stack is sold. */
            int amount = item->amt_stored;
            item->inf_stored += bid * amount;
            item->amt_stored = 0;
            item->amt_other += amount;
            item->status = COH_MARKET_SOLD;
            _snprintf(text, sizeof(text), "npc_bought ident=%d slot=%d amount=%d listed=%d bid=%d day=%u", hero->ident, item->id, amount, item->price, bid, day);
            text[sizeof(text) - 1] = 0;
            say(text);
            addEvent(hero->ident, COH_MARKET_NPC_BOUGHT, item);
            hero->changed = 1;
            return 1;
        }
        if (day == today)
            return 0;
    }
}

static int lookAtHero(Hero *hero, unsigned today)
{
    int i, taken = 0;
    for (i = 0; i < hero->count; i++)
        taken += lookAtSlot(hero, &hero->slots[i], today);
    return taken;
}

void cohMarketLookAtDays(int ident, unsigned now)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    if (hero)
        lookAtHero(hero, now / DAY_SECONDS);
}

int cohMarketInventory(int ident, const char *name, unsigned now, CohMarketItem *items, int capacity, int *inv_size)
{
    Hero *hero;
    int i, count = 0;
    *inv_size = 0;
    if (cohMarketMode() != 1 || (hero = findHero(ident)) == NULL)
        return 0;
    if (name && *name)
        nameHero(hero, name);
    lookAtHero(hero, now / DAY_SECONDS);
    *inv_size = hero->inv_size;
    for (i = 0; i < hero->count && count < capacity; i++)
        if (!hero->slots[i].deleted)
            items[count++] = hero->slots[i].item;
    return count;
}

int cohMarketHasSlots(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    return hero && liveSlots(hero) > 0;
}

/* ---- transactions with the hero's map server ---- */

static Pending *findPending(int xid)
{
    int i;
    for (i = 0; i < g_pending_count; i++)
        if (g_pending[i].xid == xid)
            return &g_pending[i];
    return NULL;
}

static void fillCommand(CohMarketCommand *command, int ident, int update, int xid, int type, int res, const CohMarketItem *item)
{
    memset(command, 0, sizeof(*command));
    command->ident = ident;
    command->update = update;
    command->xid = xid;
    command->subid = 2;         /* the map server's half; 1 is ours (XactServer.c) */
    command->type = type;
    command->res = res;
    command->item = *item;
}

static void sayTransaction(const char *what, const Pending *pending)
{
    char text[120];
    _snprintf(text, sizeof(text), "%s xid=%d ident=%d type=%d slot=%d", what, pending->xid, pending->ident, pending->type, pending->slot_id);
    text[sizeof(text) - 1] = 0;
    say(text);
}

int cohMarketRequest(int ident, const char *name, int type, const CohMarketItem *request, int size,
    unsigned now, int owner, CohMarketCommand *command)
{
    Hero *hero;
    Slot *slot = NULL;
    Pending *pending;
    CohMarketItem context;
    long long total;
    memset(&context, 0, sizeof(context));
    if (cohMarketMode() != 1 || ident <= 0)
        return COH_MARKET_REQUEST_FAIL;
    hero = findHero(ident);
    if (type == COH_MARKET_SET_SIZE) {
        /* Only ever larger, or 0 for "not limited" (AuctionDb.c). */
        if (size < 0 || size > 10000 || (!hero && (hero = addHero(ident)) == NULL))
            return COH_MARKET_REQUEST_FAIL;
        nameHero(hero, name);
        if (size != hero->inv_size && (!size || size >= hero->inv_size)) {
            hero->inv_size = size;
            hero->changed = 1;
        }
        return COH_MARKET_REQUEST_DONE;
    }
    if (!request || owner <= 0 || g_pending_count >= COH_MARKET_PENDING || !plainText(request->identifier, COH_MARKET_IDENTIFIER - 1))
        return COH_MARKET_REQUEST_FAIL;
    /* While the slots cannot be written, a hero can take things out but put nothing in. */
    if (g_write_failed && (type == COH_MARKET_ADD || type == COH_MARKET_CHANGE_AMOUNT || type == COH_MARKET_CHANGE_STATUS))
        return COH_MARKET_REQUEST_FAIL;
    if (type != COH_MARKET_ADD) {
        slot = findSlot(hero, request->id);
        if (!slot || slot->lock || compareNames(slot->item.identifier, request->identifier))
            return COH_MARKET_REQUEST_FAIL;
        context = slot->item;
    }
    switch (type) {
    case COH_MARKET_ADD:
        if (request->status == COH_MARKET_STORED) {
            if (request->amt_stored < 1 || request->amt_stored > COH_MARKET_STACK || request->amt_other || request->inf_stored || request->price < 0)
                return COH_MARKET_REQUEST_FAIL;
        } else if (request->status == COH_MARKET_BIDDING) {
            total = (long long)request->price * request->amt_other;
            if (request->amt_other < 1 || request->amt_other > COH_MARKET_STACK || request->amt_stored || request->price < 1
                || total > COH_MARKET_MAX_INF || request->inf_stored != (int)total)
                return COH_MARKET_REQUEST_FAIL;
        } else
            return COH_MARKET_REQUEST_FAIL;
        /* 14.0.21: nothing goes in for an item no trader deals in: it would wait for good (Thor,
         * 2026-12-23: 1,000 inf held by a bid for base salvage). An Abort that never ran (its
         * result is Waiting), by which the map server tells this refusal from full slots. */
        if (pricesReady() && !findPrice(request->identifier)) {
            char text[COH_MARKET_IDENTIFIER + 48];
            context = *request;
            context.delete_me = 1;
            fillCommand(command, ident, COH_MARKET_ABORT, g_next_xid++, type, COH_MARKET_WAITING, &context);
            _snprintf(text, sizeof(text), "untraded ident=%d item=%s", ident, request->identifier);
            text[sizeof(text) - 1] = 0;
            say(text);
            return COH_MARKET_REQUEST_REFUSED;
        }
        if (!hero && (hero = addHero(ident)) == NULL)
            return COH_MARKET_REQUEST_FAIL;
        nameHero(hero, name);
        context = *request;
        context.delete_me = 0;
        if (liveSlots(hero) >= (hero->inv_size && hero->inv_size < COH_MARKET_SLOTS ? hero->inv_size : COH_MARKET_SLOTS)) {
            /* As the auction server: an Abort, so that the map server can say the slots are full. */
            context.delete_me = 1;
            fillCommand(command, ident, COH_MARKET_ABORT, g_next_xid++, type, COH_MARKET_NO, &context);
            return COH_MARKET_REQUEST_REFUSED;
        }
        context.id = ++hero->last_id;
        break;
    case COH_MARKET_CHANGE_AMOUNT:
        /* More of the same into a slot that holds it: the request carries what is added. */
        if (request->status != slot->item.status || request->amt_stored < 0 || request->amt_other < 0 || request->inf_stored < 0)
            return COH_MARKET_REQUEST_FAIL;
        if (slot->item.status == COH_MARKET_STORED) {
            if (request->amt_stored < 1 || request->amt_other || request->inf_stored
                || slot->item.amt_stored + request->amt_stored > COH_MARKET_STACK)
                return COH_MARKET_REQUEST_FAIL;
        } else if (slot->item.status == COH_MARKET_BIDDING) {
            total = (long long)slot->item.price * request->amt_other;
            if (request->amt_other < 1 || request->amt_stored || request->price != slot->item.price
                || slot->item.amt_other + request->amt_other > COH_MARKET_STACK || request->inf_stored != (int)total
                || total + slot->item.inf_stored > COH_MARKET_MAX_INF)
                return COH_MARKET_REQUEST_FAIL;
        } else
            return COH_MARKET_REQUEST_FAIL;
        context = *request;
        context.delete_me = 0;
        break;
    case COH_MARKET_CHANGE_STATUS:
        /* Only a stored stack can be put up for sale (XactServer.c). The fee the map server
         * takes is worked out from what is really in the slot. */
        if (slot->item.status != COH_MARKET_STORED || request->status != COH_MARKET_FOR_SALE || request->price < 1
            || slot->item.amt_stored < 1 || (long long)request->price * slot->item.amt_stored > COH_MARKET_MAX_INF)
            return COH_MARKET_REQUEST_FAIL;
        context.status = COH_MARKET_FOR_SALE;
        context.price = request->price;
        break;
    case COH_MARKET_GET:
    case COH_MARKET_GET_INF:
        if (type == COH_MARKET_GET_INF && !slot->item.amt_cancelled && slot->item.inf_stored <= 0)
            return COH_MARKET_REQUEST_FAIL;
        /* The note of what left this slot must stay a number the file can hold. */
        if ((long long)slot->out_inf[0] + slot->out_inf[1] + slot->item.inf_stored > COH_MARKET_MAX_INF)
            return COH_MARKET_REQUEST_FAIL;
        break;
    case COH_MARKET_GET_AMOUNT:
        if (request->amt_stored < 1 || request->amt_stored > slot->item.amt_stored)
            return COH_MARKET_REQUEST_FAIL;
        context.amt_stored = request->amt_stored;
        break;
    default:
        return COH_MARKET_REQUEST_FAIL;
    }
    pending = &g_pending[g_pending_count++];
    memset(pending, 0, sizeof(*pending));
    pending->xid = g_next_xid++;
    pending->ident = ident;
    pending->type = type;
    pending->slot_id = context.id;
    pending->owner = owner;
    pending->since = now;
    pending->request = context;
    if (slot)
        slot->lock = pending->xid;
    fillCommand(command, ident, COH_MARKET_RUN, pending->xid, type, COH_MARKET_WAITING, &context);
    sayTransaction("run", pending);
    return COH_MARKET_REQUEST_RUN;
}

/* The map server did its half: ours follows. Returns the slot as the map server should now
 * know it in *result (delete_me set when it is gone). */
static void commit(Hero *hero, const Pending *pending, unsigned today, CohMarketItem *result)
{
    Slot *slot = pending->type == COH_MARKET_ADD ? addSlot(hero) : findSlot(hero, pending->slot_id);
    CohMarketItem *item;
    const CohMarketItem *request = &pending->request;
    int waits = 0;
    *result = *request;
    result->delete_me = 1;
    if (!slot)
        return;                 /* out of memory for a new slot: the map server drops its copy */
    item = &slot->item;
    slot->lock = 0;
    hero->changed = 1;
    switch (pending->type) {
    case COH_MARKET_ADD:
        *item = *request;
        item->map_side = item->amt_cancelled = item->merged_bid = item->delete_me = 0;
        waits = item->status == COH_MARKET_BIDDING;
        break;
    case COH_MARKET_CHANGE_AMOUNT:
        item->amt_stored += request->amt_stored;
        item->amt_other += request->amt_other;
        item->inf_stored += request->inf_stored;
        settleStatus(item);
        waits = item->status == COH_MARKET_BIDDING;
        break;
    case COH_MARKET_CHANGE_STATUS:
        item->status = COH_MARKET_FOR_SALE;
        item->price = request->price;
        waits = 1;
        break;
    case COH_MARKET_GET:
        /* Everything goes to the hero and the slot ends. */
        slot->out_items[0] += item->amt_stored;
        slot->out_inf[0] += item->inf_stored;
        item->amt_stored = item->inf_stored = 0;
        slot->deleted = 1;
        break;
    case COH_MARKET_GET_INF:
        slot->out_inf[0] += item->inf_stored;
        item->inf_stored = 0;
        if (item->amt_other > 0) {          /* AuctionShard_SetInfStored */
            slot->out_other[0] += item->amt_other;
            item->amt_other = 0;
            if (item->status == COH_MARKET_BIDDING && item->amt_stored)
                item->status = COH_MARKET_BOUGHT;
        }
        slot->deleted = !item->amt_stored;
        break;
    case COH_MARKET_GET_AMOUNT:
        slot->out_items[0] += request->amt_stored;
        item->amt_stored -= request->amt_stored;
        if (!item->amt_stored && item->status == COH_MARKET_FOR_SALE)
            item->status = COH_MARKET_SOLD;     /* AuctionShard_SetAmtStored */
        slot->deleted = !item->amt_stored && !item->inf_stored;
        break;
    }
    *result = *item;
    result->delete_me = slot->deleted;
    if (pending->type == COH_MARKET_ADD)
        slot->checked_day = today;
    if (waits && !slot->deleted) {
        /* A new bid or listing meets today's prices at once; earlier days are not its business. */
        slot->checked_day = today ? today - 1 : 0;
        lookAtSlot(hero, slot, today);
    }
    dropEmptied(hero);
}

int cohMarketUpdate(int xid, int subid, int res, unsigned now, CohMarketCommand *command)
{
    Pending *found = cohMarketMode() == 1 ? findPending(xid) : NULL, pending;
    Hero *hero;
    Slot *slot;
    CohMarketItem result;
    if (!found || subid != 2 || (res != COH_MARKET_YES && res != COH_MARKET_NO))
        return 0;
    pending = *found;
    *found = g_pending[--g_pending_count];
    hero = findHero(pending.ident);
    if (!hero)
        return 0;               /* the character was deleted meanwhile */
    if (res == COH_MARKET_YES) {
        commit(hero, &pending, now / DAY_SECONDS, &result);
        fillCommand(command, pending.ident, COH_MARKET_COMMIT, xid, pending.type, COH_MARKET_YES, &result);
        sayTransaction("commit", &pending);
        return 1;
    }
    result = pending.request;
    result.delete_me = 1;       /* a slot that never came to be */
    slot = pending.type == COH_MARKET_ADD ? NULL : findSlot(hero, pending.slot_id);
    if (slot) {
        slot->lock = 0;
        result = slot->item;
    }
    fillCommand(command, pending.ident, COH_MARKET_ABORT, xid, pending.type, COH_MARKET_NO, &result);
    sayTransaction("abort", &pending);
    return 1;
}

int cohMarketPendingAt(int index, int *xid, int *ident, int *owner, unsigned *since)
{
    if (cohMarketMode() != 1 || index < 0 || index >= g_pending_count)
        return 0;
    *xid = g_pending[index].xid;
    *ident = g_pending[index].ident;
    *owner = g_pending[index].owner;
    *since = g_pending[index].since;
    return 1;
}

/* ---- the hero's own save ---- */

void cohMarketHeroSaving(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    int i, notes = 0;
    if (!hero)
        return;
    for (i = 0; i < hero->count; i++) {
        Slot *slot = &hero->slots[i];
        slot->out_items[1] += slot->out_items[0];
        slot->out_inf[1] += slot->out_inf[0];
        slot->out_other[1] += slot->out_other[0];
        slot->out_items[0] = slot->out_inf[0] = slot->out_other[0] = 0;
        notes += notesSomething(slot);
    }
    if (!hero->changed && !notes)
        return;                 /* the file already holds these slots */
    dropEmptied(hero);
    if (!takeImage(hero)) {
        say("slots not saved: out of memory");
        return;
    }
    hero->awaiting = notes > 0;
    saveState();
}

int cohMarketAwaitingSave(int index)
{
    int i;
    if (cohMarketMode() != 1)
        return 0;
    for (i = 0; i < g_hero_count; i++)
        if (g_heroes[i].awaiting && !index--)
            return g_heroes[i].ident;
    return 0;
}

void cohMarketHeroSaved(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    char text[64];
    int i, kept = 0;
    if (!hero || !hero->awaiting)
        return;
    /* Everything the hero took out before that save is in the saved record now. */
    for (i = 0; i < hero->count; i++)
        hero->slots[i].out_items[1] = hero->slots[i].out_inf[1] = hero->slots[i].out_other[1] = 0;
    dropEmptied(hero);
    for (i = 0; i < hero->image_count; i++) {
        Slot *slot = &hero->image[i];
        memset(slot->out_items, 0, sizeof(slot->out_items));
        memset(slot->out_inf, 0, sizeof(slot->out_inf));
        memset(slot->out_other, 0, sizeof(slot->out_other));
        if (!slot->deleted)
            hero->image[kept++] = *slot;
    }
    hero->image_count = kept;
    hero->awaiting = 0;
    _snprintf(text, sizeof(text), "hero_saved ident=%d", ident);
    text[sizeof(text) - 1] = 0;
    say(text);
    saveState();
}

int cohMarketUnsavedAt(int index)
{
    int i, j;
    if (cohMarketMode() != 1)
        return 0;
    for (i = 0; i < g_hero_count; i++) {
        const Hero *hero = &g_heroes[i];
        int unsaved = hero->changed;
        for (j = 0; !unsaved && j < hero->count; j++)
            unsaved = hero->slots[j].out_items[0] || hero->slots[j].out_inf[0] || hero->slots[j].out_other[0];
        if (unsaved && !index--)
            return hero->ident;
    }
    return 0;
}

void cohMarketHeroLeft(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    char text[64];
    int i, kept = 0;
    if (!hero)
        return;
    /* No map server holds the hero, and none saved it since these changes: the hero is as
     * its last save left it, and so are its slots. */
    if (hero->image_count > hero->capacity) {
        Slot *grown = (Slot *)realloc(hero->slots, sizeof(Slot) * (size_t)hero->image_count);
        if (!grown)
            return;
        hero->slots = grown;
        hero->capacity = hero->image_count;
    }
    for (i = 0; i < hero->image_count; i++)
        hero->slots[i] = hero->image[i];
    hero->count = hero->image_count;
    hero->changed = 0;
    for (i = 0; i < g_pending_count; i++)
        if (g_pending[i].ident != ident)
            g_pending[kept++] = g_pending[i];
    g_pending_count = kept;
    _snprintf(text, sizeof(text), "undone ident=%d slots=%d", ident, hero->count);
    text[sizeof(text) - 1] = 0;
    say(text);
}

/* ---- housekeeping ---- */

int cohMarketTick(unsigned now)
{
    unsigned day = now / DAY_SECONDS;
    int began;
    if (cohMarketMode() != 1)
        return 0;
    if (g_dirty && now != g_write_tried) {
        g_write_tried = now;
        saveState();
    }
    began = g_last_day && day != g_last_day;
    g_last_day = day;
    return began;
}

int cohMarketWaitingAt(int index)
{
    int i, j;
    if (cohMarketMode() != 1)
        return 0;
    for (i = 0; i < g_hero_count; i++) {
        const Hero *hero = &g_heroes[i];
        for (j = 0; j < hero->count; j++) {
            const Slot *slot = &hero->slots[j];
            if (!slot->deleted && ((slot->item.status == COH_MARKET_BIDDING && slot->item.amt_other > 0)
                || (slot->item.status == COH_MARKET_FOR_SALE && slot->item.amt_stored > 0)))
                break;
        }
        if (j < hero->count && !index--)
            return hero->ident;
    }
    return 0;
}

int cohMarketRemove(int ident, int id)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    Slot *slot = findSlot(hero, id);
    if (!slot || slot->lock)
        return 0;
    memset(slot->out_items, 0, sizeof(slot->out_items));
    memset(slot->out_inf, 0, sizeof(slot->out_inf));
    memset(slot->out_other, 0, sizeof(slot->out_other));
    slot->deleted = 1;
    dropEmptied(hero);
    hero->changed = 1;
    return 1;
}

void cohMarketHeroDeleted(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    int i, kept = 0;
    if (!hero)
        return;
    free(hero->slots);
    free(hero->image);
    *hero = g_heroes[--g_hero_count];
    for (i = 0; i < g_pending_count; i++)
        if (g_pending[i].ident != ident)
            g_pending[kept++] = g_pending[i];
    g_pending_count = kept;
    for (i = 0; i < g_event_count; i++)
        if (g_events[(g_event_first + i) % COH_MARKET_EVENTS].ident == ident)
            g_events[(g_event_first + i) % COH_MARKET_EVENTS].ident = 0;     /* goes to nobody */
    saveState();
}

int cohMarketWantsBorn(int ident)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    return hero && !hero->born_known;
}

void cohMarketHeroBorn(int ident, const char *born)
{
    Hero *hero = cohMarketMode() == 1 ? findHero(ident) : NULL;
    char stamp[COH_MARKET_BORN], text[120];
    int i, kept = 0;
    if (!hero || hero->born_known)
        return;
    hero->born_known = 1;
    if (!born || !bornText(stamp, born) || !strcmp(stamp, hero->born))
        return;                 /* not known, or the character these slots belong to */
    if (!hero->born[0]) {
        strcpy(hero->born, stamp);
        g_dirty = 1;            /* the next tick writes it */
        return;
    }
    /* The character these slots belonged to was deleted (while the market was off, or it
     * would have gone then) and a new one was given its number: nothing here is the new one's. */
    _snprintf(text, sizeof(text), "dropped ident=%d slots=%d: another character has this number now", ident, liveSlots(hero));
    text[sizeof(text) - 1] = 0;
    say(text);
    hero->count = hero->image_count = hero->inv_size = hero->awaiting = hero->changed = 0;
    strcpy(hero->born, stamp);
    for (i = 0; i < g_pending_count; i++)
        if (g_pending[i].ident != ident)
            g_pending[kept++] = g_pending[i];
    g_pending_count = kept;
    saveState();
}

int cohMarketHeroCount(void)
{
    return cohMarketMode() == 1 ? g_hero_count : 0;
}
