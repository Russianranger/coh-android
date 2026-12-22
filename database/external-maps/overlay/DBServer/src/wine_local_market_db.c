/* 14.0.19: joins the local market (wine_local_market.c) to the DbServer: the auction
 * packets of the map servers in, the answers of Common/auction out. See the two headers. */
#include <utilitieslib/stdtypes.h>
#include "wine_local_market_db.h"
#include "wine_local_market.h"
#include <utilitieslib/network/sock.h>
#include "dbrelay.h"
#include "auction/Xact.h"
#include "sql_fifo.h"
#include <utilitieslib/components/EString.h>
#include "dbinit.h"
#include "container.h"
#include "comm_backend.h"
#include <utilitieslib/network/netio.h>
#include <utilitieslib/network/net_packetutil.h>
#include <utilitieslib/network/net_packet.h>
#include "container_sql.h"
#include <utilitieslib/utils/timing.h>
#include <utilitieslib/network/net_structdefs.h>
#include "auction/Auction.h"
#include <utilitieslib/utils/utils.h>
#include <utilitieslib/assert/assert.h>
#include <utilitieslib/utils/error.h>
#include <utilitieslib/components/earray.h>
#include <utilitieslib/network/netcomp.h>

/* wine_local_market.h repeats these numbers so that it needs no game header. */
STATIC_ASSERT(AuctionInvItemStatus_Stored == COH_MARKET_STORED && AuctionInvItemStatus_ForSale == COH_MARKET_FOR_SALE
    && AuctionInvItemStatus_Sold == COH_MARKET_SOLD && AuctionInvItemStatus_Bidding == COH_MARKET_BIDDING
    && AuctionInvItemStatus_Bought == COH_MARKET_BOUGHT
    && XactCmdType_SetInvSize == COH_MARKET_SET_SIZE && XactCmdType_AddInvItem == COH_MARKET_ADD
    && XactCmdType_GetInvItem == COH_MARKET_GET && XactCmdType_ChangeInvStatus == COH_MARKET_CHANGE_STATUS
    && XactCmdType_ChangeInvAmount == COH_MARKET_CHANGE_AMOUNT && XactCmdType_GetInfStored == COH_MARKET_GET_INF
    && XactCmdType_GetAmtStored == COH_MARKET_GET_AMOUNT && XactCmdType_FulfillAutoBuy == COH_MARKET_NPC_BOUGHT
    && XactCmdType_FulfillAutoSell == COH_MARKET_NPC_SOLD
    && kXactUpdateType_Run == COH_MARKET_RUN && kXactUpdateType_Abort == COH_MARKET_ABORT
    && kXactUpdateType_Commit == COH_MARKET_COMMIT && kXactCmdRes_Waiting == COH_MARKET_WAITING
    && kXactCmdRes_Yes == COH_MARKET_YES && kXactCmdRes_No == COH_MARKET_NO
    && MAX_AUCTION_STACK_SIZE == COH_MARKET_STACK && AUCTION_HISTORY_SIZE == COH_MARKET_HISTORY
    && AUCTION_MAX_INFLUENCE == COH_MARKET_MAX_INF)

/* The map server that holds the hero now, and the lock id of its link. */
static NetLink *heroLink(int ident, int *lock_id)
{
    EntCon *ent_con = containerPtr(ent_list, ident);
    NetLink *link = ent_con && ent_con->lock_id ? dbLinkFromLockId(ent_con->lock_id) : NULL;
    if (lock_id)
        *lock_id = link ? (int)ent_con->lock_id : 0;
    return link;
}

/* Before a hero's slots are used for the first time in this run: which character has the
 * number now (the record's own DateCreated, which no save changes). */
static void knowHero(int ident)
{
    EntCon *ent_con;
    char born[COH_MARKET_BORN], *text, *found;
    int i = 0;
    if (!cohMarketWantsBorn(ident))
        return;
    ent_con = containerPtr(ent_list, ident);
    text = ent_con ? containerGetText(ent_con) : NULL;
    found = text ? strstr(text, "\nDateCreated ") : NULL;
    if (found) {
        for (found += 13; *found == ' ' || *found == '"'; found++)
            ;
        for (; *found && *found != '\n' && *found != '\r' && *found != '"' && i < COH_MARKET_BORN - 1; found++)
            born[i++] = (*found >= '0' && *found <= '9') || (*found >= 'A' && *found <= 'Z') || (*found >= 'a' && *found <= 'z')
                || *found == ':' || *found == '-' || *found == '.' ? *found : '_';
    }
    born[i] = 0;
    cohMarketHeroBorn(ident, born);
}

static void itemToEngine(const CohMarketItem *in, AuctionInvItem *out)
{
    memset(out, 0, sizeof(*out));
    out->id = in->id;
    out->pchIdentifier = in->identifier;
    out->auction_status = in->status;
    out->amtCancelled = in->amt_cancelled;
    out->amtStored = in->amt_stored;
    out->infStored = in->inf_stored;
    out->amtOther = in->amt_other;
    out->infPrice = in->price;
    out->iMapSide = in->map_side;
    out->bDeleteMe = in->delete_me != 0;
    out->bMergedBid = in->merged_bid != 0;
}

/* The AuctionInvItem a map server wrote as a transaction's context. */
static int itemFromContext(const char *context, CohMarketItem *out)
{
    AuctionInvItem *item = NULL;
    char *text;
    int ok;
    memset(out, 0, sizeof(*out));
    strdup_alloca(text, context);
    ok = AuctionInvItem_FromStr(&item, text) && item && item->pchIdentifier
        && strlen(item->pchIdentifier) < COH_MARKET_IDENTIFIER;
    if (ok) {
        out->id = item->id;
        strcpy(out->identifier, item->pchIdentifier);
        out->status = item->auction_status;
        out->amt_cancelled = item->amtCancelled;
        out->amt_stored = item->amtStored;
        out->inf_stored = item->infStored;
        out->amt_other = item->amtOther;
        out->price = item->infPrice;
        out->map_side = item->iMapSide;
        out->merged_bid = item->bMergedBid ? 1 : 0;
    }
    if (item)
        AuctionInvItem_Destroy(item);
    return ok;
}

/* One XactCmd to a map server, as the DbServer forwards an AuctionServer's. */
static void sendCommand(NetLink *map_link, const CohMarketCommand *command)
{
    AuctionInvItem item;
    char *context = NULL;
    XactCmd *cmd;
    Packet *pak;
    itemToEngine(&command->item, &item);
    if (!AuctionInvItem_ToStr(&item, &context) || !context)
        return;
    cmd = XactCmd_Create(command->type, context);
    estrDestroy(&context);
    if (!cmd)
        return;
    cmd->xid = command->xid;
    cmd->subid = command->subid;
    cmd->res = command->res;
    pak = pktCreateEx(map_link, DBSERVER_AUCTION_XACT_CMD);
    pktSendBitsAuto(pak, command->ident);
    pktSendBitsAuto(pak, command->update);
    XactCmd_Send(cmd, pak);
    pktSend(&pak, map_link);
    XactCmd_Destroy(cmd);
}

/* What the NPCs did goes to the hero's map server, if the hero is on one; the hero's slots
 * say the same the next time they are asked for. */
static void sendEvents(void)
{
    CohMarketCommand command;
    while (cohMarketNextEvent(&command)) {
        NetLink *map_link = command.ident > 0 ? heroLink(command.ident, NULL) : NULL;
        if (map_link)
            sendCommand(map_link, &command);
    }
}

/* The hero's slots as AuctionInventory text (the caller frees it with estrDestroy). */
static int inventoryText(int ident, const char *name, char **text)
{
    static CohMarketItem items[COH_MARKET_SLOTS];
    static AuctionInvItem engine[COH_MARKET_SLOTS];
    AuctionInventory inventory = {0};
    int i, count = cohMarketInventory(ident, name, timerSecondsSince2000(), items, COH_MARKET_SLOTS, &inventory.invSize);
    for (i = 0; i < count; i++) {
        itemToEngine(&items[i], &engine[i]);
        eaPush(&inventory.items, &engine[i]);
    }
    AuctionInventory_ToStr(&inventory, text);
    eaDestroy(&inventory.items);
    return count;
}

/* The counts of the search window: every item the NPCs trade, once for each map server. */
static int sendBatch(NetLink *map_link)
{
    static U8 *zipped;
    static U32 zip_bytes, raw_bytes;
    static int tried;
    Packet *pak;
    if (!tried) {
        char *text = NULL;
        unsigned length = cohMarketBatchText(&text);
        tried = 1;
        if (length) {
            raw_bytes = length + 1;         /* with its terminator, as the auction server sends it */
            zipped = zipData(text, raw_bytes, &zip_bytes);
        }
        cohMarketFree(text);
    }
    if (!zipped)
        return 0;
    pak = pktCreateEx(map_link, DBSERVER_AUCTION_BATCH_INFO);
    pktSendZippedAlready(pak, raw_bytes, zip_bytes, zipped);
    pktSend(&pak, map_link);
    return (int)zip_bytes;
}

int cohDbLocalMarketReqInv(Packet *pak_in, NetLink *link)
{
    DBClientLink *client = link ? link->userData : NULL;
    char *name, *text = NULL;
    Packet *pak;
    int ident, slots, batch = 0;
    if (cohMarketMode() != 1)
        return 0;
    ident = pktGetBitsAuto(pak_in);
    strdup_alloca(name, pktGetString(pak_in));
    if (!client)
        return 1;
    knowHero(ident);
    if (!client->has_auctionhouse) {
        client->has_auctionhouse = true;
        batch = sendBatch(link);
    }
    slots = inventoryText(ident, name, &text);
    pak = pktCreateEx(link, DBSERVER_AUCTION_SEND_INV);
    pktSendBitsAuto(pak, ident);
    pktSendString(pak, text ? text : "");
    pktSend(&pak, link);
    estrDestroy(&text);
    sendEvents();
    fprintf(stdout, "%s inventory ident=%d slots=%d batch_bytes=%d\n", COH_MARKET_LINE, ident, slots, batch);
    fflush(stdout);
    return 1;
}

int cohDbLocalMarketReqHistInfo(Packet *pak_in, NetLink *link)
{
    unsigned dates[COH_MARKET_HISTORY];
    int prices[COH_MARKET_HISTORY], ident, buying = 0, selling = 0, count, i;
    char *name, *identifier;
    Packet *pak;
    if (cohMarketMode() != 1)
        return 0;
    ident = pktGetBitsAuto(pak_in);
    strdup_alloca(name, pktGetString(pak_in));
    strdup_alloca(identifier, pktGetString(pak_in));
    if (!link)
        return 1;
    count = cohMarketHistory(identifier, timerSecondsSince2000(), &buying, &selling, dates, prices);
    pak = pktCreateEx(link, DBSERVER_AUCTION_SEND_HIST);
    pktSendBitsAuto(pak, ident);
    pktSendString(pak, identifier);
    pktSendBitsAuto(pak, buying);
    pktSendBitsAuto(pak, selling);
    pktSendBitsAuto(pak, count);
    for (i = 0; i < count; i++) {
        pktSendBitsAuto(pak, dates[i]);
        pktSendBitsAuto(pak, prices[i]);
    }
    pktSend(&pak, link);
    return 1;
}

int cohDbLocalMarketXactReq(Packet *pak_in, NetLink *link)
{
    CohMarketItem request;
    CohMarketCommand command;
    char *name, *context;
    int ident, type, result, sized;
    if (cohMarketMode() != 1)
        return 0;
    ident = pktGetBitsAuto(pak_in);
    strdup_alloca(name, pktGetString(pak_in));
    type = pktGetBitsAuto(pak_in);
    strdup_alloca(context, pktGetString(pak_in));
    if (!link)
        return 1;
    knowHero(ident);
    sized = type == XactCmdType_SetInvSize;
    if (sized)
        result = cohMarketRequest(ident, name, type, NULL, atoi(context), timerSecondsSince2000(), 0, &command);
    else if (itemFromContext(context, &request))
        result = cohMarketRequest(ident, name, type, &request, 0, timerSecondsSince2000(), (int)dbLockIdFromLink(link), &command);
    else
        result = COH_MARKET_REQUEST_FAIL;
    if (result == COH_MARKET_REQUEST_RUN || result == COH_MARKET_REQUEST_REFUSED) {
        sendCommand(link, &command);
    } else if (result == COH_MARKET_REQUEST_FAIL && !sized) {
        /* As without an auction server: the map server puts the client right again. */
        Packet *pak = pktCreateEx(link, DBSERVER_AUCTION_XACT_FAIL);
        pktSendBitsAuto(pak, ident);
        pktSendBitsAuto(pak, type);
        pktSendString(pak, context);
        pktSend(&pak, link);
        fprintf(stdout, "%s refused ident=%d type=%d\n", COH_MARKET_LINE, ident, type);
        fflush(stdout);
    }
    return 1;
}

int cohDbLocalMarketXactUpdate(Packet *pak_in, NetLink *link)
{
    CohMarketCommand command;
    int xid, subid, res;
    if (cohMarketMode() != 1)
        return 0;
    xid = pktGetBitsAuto(pak_in);
    subid = pktGetBitsAuto(pak_in);
    res = pktGetBitsAuto(pak_in);
    if (cohMarketUpdate(xid, subid, res, timerSecondsSince2000(), &command)) {
        NetLink *map_link = heroLink(command.ident, NULL);
        if (map_link)
            sendCommand(map_link, &command);
    }
    sendEvents();
    return 1;
}

/* The developers' fake sellers (fakeauc_*): the NPC seller already offers every item. */
int cohDbLocalMarketXactMultiReq(Packet *pak_in, NetLink *link)
{
    int ident, count, i;
    if (cohMarketMode() != 1)
        return 0;
    ident = pktGetBitsAuto(pak_in);
    pktGetString(pak_in);
    count = pktGetBitsAuto(pak_in);
    for (i = 0; i < count && i < 4096; i++) {
        pktGetBitsAuto(pak_in);
        pktGetString(pak_in);
    }
    fprintf(stdout, "%s fake_sellers_ignored ident=%d requests=%d\n", COH_MARKET_LINE, ident, count);
    fflush(stdout);
    return 1;
}

int cohDbLocalMarketPurgeFake(Packet *pak_in, NetLink *link)
{
    if (cohMarketMode() != 1)
        return 0;
    pktGetBitsAuto(pak_in);
    pktGetString(pak_in);
    return 1;
}

static void relay(int ident, int message_dbid, const char *result)
{
    char *message = NULL;
    estrPrintf(&message, "cmdrelay_dbid %i %i\n%s", ident, message_dbid, result);
    sendToEnt(NULL, ident, 0, message);
    estrDestroy(&message);
}

static void relayInventory(int ident, int message_dbid, const char *name, const char *command, int escaped)
{
    char *text = NULL, *result = NULL;
    inventoryText(ident, name, &text);
    estrPrintf(&result, "%s \"%s\"", command, text ? (escaped ? escapeString(text) : text) : "");
    relay(ident, message_dbid, result);
    estrDestroy(&result);
    estrDestroy(&text);
}

/* The auction server's slash commands (Common/cmdparse/cmdauction.c), relayed by a map server. */
int cohDbLocalMarketSlashCmd(Packet *pak_in, NetLink *link)
{
    char *name, *text;
    int ident, message_dbid;
    if (cohMarketMode() != 1)
        return 0;
    ident = pktGetBitsAuto(pak_in);
    strdup_alloca(name, pktGetString(pak_in));
    message_dbid = pktGetBitsAuto(pak_in);
    strdup_alloca(text, pktGetString(pak_in));
    while (*text == ' ')
        text++;
    knowHero(ident);
    if (!strnicmp(text, "auc_loginupdate", 15)) {
        /* Every client asks at login: what was sold and bought while the hero was away. */
        int slots;
        cohMarketLookAtDays(ident, timerSecondsSince2000());
        slots = cohMarketHasSlots(ident);
        if (slots)
            relayInventory(ident, message_dbid, name, "aucres_loginupdate", 0);
        sendEvents();
        fprintf(stdout, "%s login ident=%d slots=%d\n", COH_MARKET_LINE, ident, slots);
        fflush(stdout);
    } else if (!strnicmp(text, "auc_getinv", 10)) {
        relayInventory(ident, message_dbid, name, "aucres_getinv", 1);
    } else if (!strnicmp(text, "auc_reminv", 10)) {
        if (cohMarketRemove(ident, atoi(text + 10)))
            relayInventory(ident, message_dbid, name, "aucres_getinv", 1);
    } else if (!strnicmp(text, "auc_playercount", 15)) {
        char count[40];
        sprintf(count, "conprint %d", cohMarketHeroCount());
        relay(ident, message_dbid, count);
    }
    return 1;
}

void cohDbLocalMarketTick(void)
{
    CohMarketCommand command;
    unsigned since;
    U32 now;
    int i, ident, xid, owner;
    if (cohMarketMode() != 1)
        return;
    now = timerSecondsSince2000();
    /* A hero record that was on its way is in the database once none of its writes is queued. */
    for (i = 0; (ident = cohMarketAwaitingSave(i)) != 0; ) {
        if (sqlIsAsyncWritePending(CONTAINER_ENTS, ident))
            i++;
        else
            cohMarketHeroSaved(ident);
    }
    /* A map server that stops without saving its heroes leaves them as their last save: so
     * are their slots (after the loop above, so that a save on its way still counts). */
    for (i = 0; (ident = cohMarketUnsavedAt(i)) != 0; ) {
        if (!heroLink(ident, NULL))
            cohMarketHeroLeft(ident);
        if (cohMarketUnsavedAt(i) == ident)
            i++;
    }
    /* A Run is answered by the map server it went to. When the hero is no longer on that
     * map server no answer will come, and the hero's record was not changed by it. */
    for (i = 0; cohMarketPendingAt(i, &xid, &ident, &owner, &since); ) {
        int lock_id = 0;
        NetLink *map_link = heroLink(ident, &lock_id);
        if (lock_id == owner) {
            i++;
            continue;
        }
        if (cohMarketUpdate(xid, 2, kXactCmdRes_No, now, &command) && map_link)
            sendCommand(map_link, &command);
    }
    if (cohMarketTick(now)) {
        /* An in-game day began: the NPC prices moved for the heroes who are playing. */
        for (i = 0; (ident = cohMarketWaitingAt(i)) != 0; i++)
            if (heroLink(ident, NULL))
                cohMarketLookAtDays(ident, now);
    }
    sendEvents();
}

void cohDbLocalMarketHeroSaving(int list_id, int ident)
{
    if (list_id == CONTAINER_ENTS && cohMarketMode() == 1)
        cohMarketHeroSaving(ident);
}

void cohDbLocalMarketHeroDeleted(int ident)
{
    if (cohMarketMode() == 1)
        cohMarketHeroDeleted(ident);
}
