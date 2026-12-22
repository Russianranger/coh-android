#ifndef COH_WINE_LOCAL_MARKET_DB_H
#define COH_WINE_LOCAL_MARKET_DB_H

/* 14.0.19: the DbServer's side of the local market (wine_local_market.h).
 *
 * dbdispatch.c offers each auction packet of a map server to these functions first. With
 * the market on (COH_WINE_DB_LOCAL_MARKET=1 and usable files) they read the packet, answer
 * it and return 1; otherwise they return 0 without touching the packet and the DbServer
 * goes on as before (relay to an AuctionServer, or "auctionhouse not connected"). */

typedef struct NetLink NetLink;
typedef struct Packet Packet;

int cohDbLocalMarketReqInv(Packet *pak_in, NetLink *link);          /* DBCLIENT_AUCTION_REQ_INV */
int cohDbLocalMarketReqHistInfo(Packet *pak_in, NetLink *link);     /* DBCLIENT_AUCTION_REQ_HISTINFO */
int cohDbLocalMarketXactReq(Packet *pak_in, NetLink *link);         /* DBCLIENT_AUCTION_XACT_REQ */
int cohDbLocalMarketXactUpdate(Packet *pak_in, NetLink *link);      /* DBCLIENT_AUCTION_XACT_UPDATE */
int cohDbLocalMarketXactMultiReq(Packet *pak_in, NetLink *link);    /* DBCLIENT_AUCTION_XACT_MULTI_REQ */
int cohDbLocalMarketPurgeFake(Packet *pak_in, NetLink *link);       /* DBCLIENT_AUCTION_PURGE_FAKE */
int cohDbLocalMarketSlashCmd(Packet *pak_in, NetLink *link);        /* DBCLIENT_SEND_AUCTIONSERVER_CMD */

/* Once a pass of the main loop (dbinit.c), beside auctionMonitorTick. */
void cohDbLocalMarketTick(void);
/* A map server's update of a hero it holds is about to be applied and queued for the
 * database (dbdispatch.c handleContainerSet). */
void cohDbLocalMarketHeroSaving(int list_id, int ident);
/* A character is being deleted (clientcomm.c). */
void cohDbLocalMarketHeroDeleted(int ident);

#endif
