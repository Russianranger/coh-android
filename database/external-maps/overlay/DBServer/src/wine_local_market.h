#ifndef COH_WINE_LOCAL_MARKET_H
#define COH_WINE_LOCAL_MARKET_H

/* 14.0.19: the auction house without an AuctionServer (ArmPort, one player).
 *
 * The device runs no AuctionServer, so the DbServer answered every auction request with
 * "auctionhouse not connected". With COH_WINE_DB_LOCAL_MARKET=1 it answers them itself:
 * this file is that market, kept free of DbServer headers so that it also builds and runs
 * on a desk (armport/tests/local_market.py); wine_local_market_db.c joins it to the
 * DbServer's packets. The map server and the client are unchanged: they see the
 * transactions of Common/auction (Run, the map's Yes or No, then Commit or Abort).
 *
 * The other players are two NPCs. Every item of the price table (market-prices.txt, made
 * by armport/server/local_market_prices.py) has a reference price; each in-game day
 * (1,800 s) the NPC seller asks a little more than it and the NPC buyer bids a little
 * less, both moved by one factor that depends on the item and the day:
 *
 *   ask = max(floor, ceil(ref * 1.15 * f))      bid = min(cap, floor(ref * 0.85 * f))
 *
 * A hero's bid at or above the ask is filled at once, at the hero's bid; a listing at or
 * below the NPC bid is sold at once, for the NPC bid. Anything else waits and is looked at
 * again for every day that passed (at most COH_MARKET_LOOKBACK_DAYS back) when the hero's
 * slots are next asked for, at login, and when the day changes while the hero plays.
 * Items that are not in the table can be stored, listed and bid on; no NPC answers.
 *
 * The slots of all heroes of one saved game are one text file beside its database. The
 * file always holds a hero's slots as they were when the hero's record last left for the
 * database: it is rewritten (temporary file, flush, rename) just before the DbServer
 * queues that record, and once more when the record is in the database. A stop at any
 * other moment therefore leaves the hero and the slots as they were at that save; what
 * happened since is undone on both sides (also when only the hero's map server stops:
 * cohMarketHeroLeft). Between the two writes, what the hero took out
 * before the save stays noted on its slot, and a market that starts with such a note puts
 * the amount back: a stop in those milliseconds can double a thing, never lose one.
 */

#define COH_MARKET_ENVIRONMENT "COH_WINE_DB_LOCAL_MARKET"
#define COH_MARKET_PRICES_ENVIRONMENT "COH_WINE_DB_LOCAL_MARKET_PRICES"
#define COH_MARKET_STATE_ENVIRONMENT "COH_WINE_DB_LOCAL_MARKET_STATE"
#define COH_MARKET_ACK "COH_WINE_DB_LOCAL_MARKET=1 active: this DbServer answers the auction house itself"
#define COH_MARKET_LINE "COH_LOCAL_MARKET_V1"
#define COH_MARKET_PRICES_HEADER "COH_LOCAL_MARKET_PRICES_V1"
#define COH_MARKET_STATE_HEADER "COH_LOCAL_MARKET_STATE_V1"

enum {
    COH_MARKET_IDENTIFIER = 120,        /* "<type> <name> <level>" and its terminator */
    COH_MARKET_NAME = 64,
    COH_MARKET_BORN = 24,               /* a creation stamp, one word */
    COH_MARKET_SLOTS = 200,             /* per hero, when the map server sets no size */
    COH_MARKET_HEROES = 512,
    COH_MARKET_STACK = 10,              /* MAX_AUCTION_STACK_SIZE */
    COH_MARKET_HISTORY = 5,             /* AUCTION_HISTORY_SIZE */
    COH_MARKET_LOOKBACK_DAYS = 336,     /* one week of real time */
    COH_MARKET_PENDING = 64,
    COH_MARKET_EVENTS = 64,
    COH_MARKET_MAX_INF = 2000000000     /* AUCTION_MAX_INFLUENCE */
};

/* The numbers of Common/auction (Auction.h, Xact.h); wine_local_market_db.c asserts them. */
enum { COH_MARKET_STORED = 1, COH_MARKET_FOR_SALE = 2, COH_MARKET_SOLD = 3, COH_MARKET_BIDDING = 4, COH_MARKET_BOUGHT = 5 };
enum { COH_MARKET_SET_SIZE = 3, COH_MARKET_ADD = 4, COH_MARKET_GET = 5, COH_MARKET_CHANGE_STATUS = 6,
       COH_MARKET_CHANGE_AMOUNT = 7, COH_MARKET_GET_INF = 9, COH_MARKET_GET_AMOUNT = 10,
       COH_MARKET_NPC_BOUGHT = 13,      /* FulfillAutoBuy: the hero's listing was sold */
       COH_MARKET_NPC_SOLD = 14 };      /* FulfillAutoSell: the hero's bid was filled */
enum { COH_MARKET_RUN = 0, COH_MARKET_ABORT = 1, COH_MARKET_COMMIT = 2 };
enum { COH_MARKET_WAITING = 1, COH_MARKET_YES = 2, COH_MARKET_NO = 3 };

typedef struct CohMarketItem {
    int id;
    char identifier[COH_MARKET_IDENTIFIER];
    int status;                         /* COH_MARKET_STORED ... */
    int amt_stored, inf_stored, amt_other, price;
    int map_side, amt_cancelled, merged_bid, delete_me;
} CohMarketItem;

/* One XactCmd for the hero's map server. */
typedef struct CohMarketCommand {
    int ident, update;                  /* COH_MARKET_RUN, _ABORT or _COMMIT */
    int xid, subid, type, res;
    CohMarketItem item;                 /* its context */
} CohMarketCommand;

/* 0: the variable is absent, the DbServer behaves as before. 1: on (prints COH_MARKET_ACK
 * and what it loaded, once). -1: set, but a setting, the price table or the saved slots
 * cannot be used: the DbServer behaves as before and says why on its console; the slots
 * file is left as it is. */
int cohMarketMode(void);

/* The hero's slots after looking at the days that passed. Returns how many were written to
 * items (at most capacity) and the slot count the map server set (0: none set). */
int cohMarketInventory(int ident, const char *name, unsigned now, CohMarketItem *items, int capacity, int *inv_size);

/* Whether the hero has anything in the market (so that a login need not be answered). */
int cohMarketHasSlots(int ident);

/* What the search window shows for one item: the two counts, and up to five (date, price)
 * lines: today's ask and bid first. Returns the number of lines; 0 for an item no NPC trades. */
int cohMarketHistory(const char *identifier, unsigned now, int *buying, int *selling, unsigned *dates, int *prices);

/* The whole table as the map server's batch text ("identifier\nbuying\nselling\n" per
 * item), in memory the caller frees with cohMarketFree. Returns its length, 0 if unusable. */
unsigned cohMarketBatchText(char **text);
void cohMarketFree(void *memory);

/* A request of the hero's map server (owner: the lock id of that map server's link).
 * COH_MARKET_REQUEST_RUN: send *command (a Run) and wait for cohMarketUpdate.
 * COH_MARKET_REQUEST_DONE: nothing to send (a slot count).
 * COH_MARKET_REQUEST_REFUSED: send *command (an Abort): the hero's slots are full (result
 *     No), or no trader deals in the item (14.0.21; result Waiting: it never ran).
 * COH_MARKET_REQUEST_FAIL: answer DBSERVER_AUCTION_XACT_FAIL; nothing changed. */
enum { COH_MARKET_REQUEST_FAIL = 0, COH_MARKET_REQUEST_RUN = 1, COH_MARKET_REQUEST_DONE = 2, COH_MARKET_REQUEST_REFUSED = 3 };
int cohMarketRequest(int ident, const char *name, int type, const CohMarketItem *request, int size,
    unsigned now, int owner, CohMarketCommand *command);

/* The map server's answer to a Run. Returns 1 with the Commit or Abort to send, 0 when no
 * such transaction waits. */
int cohMarketUpdate(int xid, int subid, int res, unsigned now, CohMarketCommand *command);

/* Transactions still waiting for their map server: 1 and the details of the index-th, or 0.
 * The caller ends one whose hero left that map server with cohMarketUpdate(..., NO). */
int cohMarketPendingAt(int index, int *xid, int *ident, int *owner, unsigned *since);

/* What the NPCs did meanwhile, one command per call (a Commit of type COH_MARKET_NPC_SOLD
 * or _NPC_BOUGHT for the hero's map server, if the hero is on one). 0 when there is none. */
int cohMarketNextEvent(CohMarketCommand *command);

/* The hero's record, sent by its own map server, is about to be queued for the database:
 * the file takes the hero's slots as they are now. Call before the record is queued. */
void cohMarketHeroSaving(int ident);
/* Heroes whose slots note something a save on its way covers: the ident of the index-th, or 0. */
int cohMarketAwaitingSave(int index);
/* Every queued write of that hero is in the database: the notes are dropped from the file. */
void cohMarketHeroSaved(int ident);

/* Heroes whose slots changed since their record last left for the database: the ident of
 * the index-th, or 0. */
int cohMarketUnsavedAt(int index);
/* Such a hero is on no map server any more (its map server stopped without saving it): the
 * hero is as its last save left it, so the slots go back to what the file holds. */
void cohMarketHeroLeft(int ident);

/* Once a pass of the main loop. Returns 1 when an in-game day began since the last call. */
int cohMarketTick(unsigned now);
/* Heroes with a bid or a listing that waits: the ident of the index-th, or 0. */
int cohMarketWaitingAt(int index);
/* Look at the days that passed for one hero (cohMarketNextEvent has the results). */
void cohMarketLookAtDays(int ident, unsigned now);

/* auc_reminv: drop one slot with what is in it. Returns 1 if it existed and was free. */
int cohMarketRemove(int ident, int id);
/* The character was deleted: its slots go with it. */
void cohMarketHeroDeleted(int ident);
/* Slots belong to a character, and a number is given again once its character is deleted.
 * cohMarketWantsBorn: 1 when the market holds slots for the number and has not yet been told,
 * in this run, when its character was created. cohMarketHeroBorn: tell it (digits, letters
 * and : - _ . only; anything else or "" for "not known"). Slots noted for a character created
 * at another time are dropped: that character no longer exists. */
int cohMarketWantsBorn(int ident);
void cohMarketHeroBorn(int ident, const char *born);
int cohMarketHeroCount(void);

#endif
