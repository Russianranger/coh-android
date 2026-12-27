// What is on the page of places and commands (cohpad_edit.c draws it): what the Thor app has on its page of commands,
// and every zone. The page opens from the game's Menu, or with a trigger held and the Menu button. All of it is a
// command one could type as well; the list of zones is the game's own (server/db/maps.db, specs/maps.spec).
#include <utilitieslib/utils/wininclude.h>
#include <utilitieslib/components/earray.h>
#include <utilitieslib/utils/utils.h>

#include "UI/uiDialog.h"
#include "UI/uiMissionSearch.h"
#include "UI/uiWindows.h"
#include "bases/baseedit.h"
#include "bases/bases.h"
#include "cmdparse/cmdgame.h"
#include "entity/Supergroup.h"
#include "entity/character_base.h"
#include "entity/character_level.h"
#include "entity/entPlayer.h"
#include "entity/entity.h"
#include "gameComm/wdwbase.h"
#include "player/badges.h"
#include "player/player.h"
#include "storyarc/contactClient.h"

#include "pad/cohpad.h"
#include "pad/cohpad_game.h"

#include <math.h>
#include <stdio.h>
#include <string.h>
#undef snprintf        // the game's own takes only arrays, and ends the game when a text is too long

enum { PARAGON, TRIALS, ISLES, BOTH, PRAETORIA, BASE, MISSIONS, HERO, SHOWN, KINDS };
static const char *const s_kinds[KINDS] = {
    "Paragon City", "Trials and echoes", "Rogue Isles", "Zones for both sides", "Praetoria", "Supergroup and base", "Missions and trade",
    "The hero", "Display and buttons",
};

// The place a hero arrives at is one the zone's map has a name for: NULL is the one of the bases' teleporters.
#define TELEPORTER NULL
typedef struct Zone {
    const char *name;
    short kind, map, from, to;      // its number, and the levels its missions are for; 0: no end
    short gate;                     // nobody below this level gets in; 0: everyone
    const char *arrive, *villain;   // where; and where villains do, when that is another place
} Zone;
static const Zone s_zones[] = {
    { "Atlas Park", PARAGON, 1, 1, 0 }, { "Kings Row", PARAGON, 5, 5, 0 }, { "The Hollows", PARAGON, 62, 5, 0 },
    { "Perez Park", PARAGON, 12, 9, 0 }, { "Steel Canyon", PARAGON, 6, 10, 0 }, { "Skyway City", PARAGON, 7, 10, 0 },
    { "Faultline", PARAGON, 84, 11, 0 }, { "Boomtown", PARAGON, 13, 13, 0 }, { "Talos Island", PARAGON, 8, 20, 0 },
    { "Independence Port", PARAGON, 9, 20, 0 }, { "Striga Isle", PARAGON, 69, 20, 0 }, { "Croatoa", PARAGON, 82, 25, 0 },
    { "Founders' Falls", PARAGON, 10, 30, 0 }, { "Brickstown", PARAGON, 11, 30, 0 }, { "Crey's Folly", PARAGON, 15, 32, 0 },
    { "Peregrine Island", PARAGON, 61, 40, 0 }, { "Ouroboros", PARAGON, 16, 25, 0, 0, "EntryPortal" },
    { "Fort Trident", PARAGON, 55, 0, 0, 0, "LinkFrom_City_01_01" },

    { "Sewer Network", TRIALS, 23, 1, 0, 0, "LinkFrom_City_01_01" }, { "Echo: Galaxy City", TRIALS, 626, 1, 10 },
    { "Terra Volta", TRIALS, 20, 20, 0 }, { "Echo: Dark Astoria", TRIALS, 14, 23, 0 }, { "Eden", TRIALS, 21, 35, 0 },
    { "Abandoned Sewer Network", TRIALS, 18, 38, 0, 0, "LinkFrom_Trial_01_02_Atlas" }, { "Rikti Crash Site", TRIALS, 60, 40, 0 },
    { "Firebase Zulu", TRIALS, 64, 40, 0, 0, "LinkFrom_City_05_01_portal" },
    { "Cascade Archipelago", TRIALS, 65, 40, 0, 0, "LinkFrom_Hazard_06_01" }, { "The Chantry", TRIALS, 66, 40, 0, 0, "LinkFrom_Hazard_06_01" },
    { "The Storm Palace", TRIALS, 67, 40, 0, 0, "LinkFrom_Hazard_06_01" }, { "The Hive", TRIALS, 22, 45, 0, 45, "LinkFrom_Trial_04_01" },

    { "Mercy Island", ISLES, 71, 1, 0 }, { "Port Oakes", ISLES, 72, 5, 0 }, { "Cap au Diable", ISLES, 73, 8, 0 },
    { "Sharkhead Isle", ISLES, 74, 20, 0 }, { "Nerva Archipelago", ISLES, 75, 24, 0 }, { "St. Martial", ISLES, 76, 30, 0 },
    { "Grandville", ISLES, 77, 40, 0 }, { "The Abyss", ISLES, 86, 45, 0, 45, "LinkFrom_V_City_05_01" },
    { "Monster Island", ISLES, 87, 46, 0, 0, "LinkFrom_V_City_05_01" }, { "Ouroboros", ISLES, 17, 25, 0, 0, "EntryPortal" },
    { "The Crucible", ISLES, 56, 0, 0, 0, "LinkFrom_V_City_02_01_To_Lounge" },

    { "Pocket D", BOTH, 83, 0, 0 }, { "Midnighter Club", BOTH, 4, 10, 0, 0, "LinkFrom_City_02_01", "VillainEntry" },
    { "Rikti War Zone", BOTH, 85, 35, 0 }, { "Cimerora", BOTH, 3, 35, 0, 0, "LinkFrom_Coop_02_01_Cim" }, { "Dark Astoria", BOTH, 43, 50, 0 },
    { "Bloody Bay", BOTH, 78, 15, 0, 15, "LinkFrom_City_02_02_Helicopter", "LinkFrom_Helicopter_V_City_02_01" },
    { "Siren's Call", BOTH, 79, 20, 0, 20, "LinkFrom_City_02_01_SWAT", "LinkFrom_V_City_03_01_Helicopter" },
    { "Warburg", BOTH, 80, 30, 0, 30, "LinkFrom_City_01_02_Helicopter", "LinkFrom_Helicopter_V_City_04_01" },
    { "Recluse's Victory", BOTH, 81, 41, 0, 40, "LinkFrom_Teleport_City_01_01", "LinkFrom_Teleport_V_City_05_01" },

    { "Nova Praetoria", PRAETORIA, 36, 1, 10, 0, "monorail_zoneteleport_PR" }, { "Imperial City", PRAETORIA, 37, 1, 20, 0, "monorail_zoneteleport_PR" },
    { "Neutropolis", PRAETORIA, 38, 1, 20, 0, "monorail_zoneteleport_PR" }, { "First Ward", PRAETORIA, 49, 20, 30, 0, "monorail_zoneteleport_PR" },
    { "Night Ward", PRAETORIA, 52, 30, 40, 0, "LinkFrom_P_City_00_04" }, { "Underground Nova", PRAETORIA, 39, 1, 20, 0, "Linkfrom_Monorail_Underground" },
    { "Underground Imperial", PRAETORIA, 42, 1, 20, 0, "Linkfrom_Monorail_Underground" },
    { "Underground Neutropolis", PRAETORIA, 51, 1, 20, 0, "Linkfrom_Monorail_Underground" },
};
enum { ZONES = sizeof(s_zones) / sizeof(s_zones[0]) };

// The lights the Architect's missions begin in: one in each of these zones, in the same building, which stands turned
// (server/db/Doors.db: MissionLocation "Architect"). The hero is put beside it, with a hologram in reach, both to be seen.
typedef struct Studio { int map; float x, y, z, turn; } Studio;
static const Studio s_studios[] = {
    { 1, -634.5f, 221.71f, -655, 3.1416f }, { 5, -954.5f, 179.71f, 177, 3.1416f }, { 6, -3313, 137.71f, -1914.5f, 1.5708f },
    { 7, 1285.5f, 95.71f, -2447, 3.1416f }, { 8, -2298.49f, 381.71f, 6641, 3.1416f }, { 9, -1914.5f, 221.71f, -7055, 3.1416f },
    { 10, 2885.5f, 221.71f, 2929, 3.1416f }, { 11, 133.5f, 221.71f, 1009, 3.1416f }, { 61, 435.95f, 221.69f, -2507.29f, 2.3562f },
    { 71, -2417.23f, 460.71f, 609.5f, -2.3562f }, { 72, -250.5f, 285.72f, -1359, 3.1416f }, { 73, 69.5f, 356.71f, 113, 3.1416f },
    { 74, -1594.5f, 221.72f, -655, 3.1416f }, { 75, 1701.5f, 237.71f, 7581, 3.1416f }, { 76, -1902.85f, 221.71f, -185.87f, 3.1416f },
    { 84, 133.5f, 221.71f, -1167, 3.1416f }, { 85, -241, 263.71f, -762.5f, 1.5708f },
};
enum { STUDIOS = sizeof(s_studios) / sizeof(s_studios[0]) };
#define GUIDE "contactdialog Player_Created/MissionArchitectcontact.contact"      // what a hologram would say

// Commands: the rows of the other groups.
enum { SUPERGROUP, ENTER_BASE, BUILD, LEAVE_BASE, ARCHITECT, STUDIO, STORY, AUCTION, LEAVE_MISSION, FINISH_MISSION, LEVEL, TRAIN, STUCK, COUNTER,
       BUTTONS, COMMANDS };
static const char s_kind_of[COMMANDS] = {
    BASE, BASE, BASE, BASE, MISSIONS, MISSIONS, MISSIONS, MISSIONS, MISSIONS, MISSIONS, HERO, HERO, HERO, SHOWN, SHOWN,
};

static int s_level;             // what the row "Level" shows
static struct { int zone; unsigned since, there; char line[100]; } s_after;     // the way to a studio, and what is left to do there
static unsigned s_story_asked, s_guide;     // since when: a story was chosen to be played; its guide is to speak

static int in_a_base(void) { return eaSize(&g_base.rooms) > 0; }
static int in_a_mission(void) { return game_state.mission_map && !in_a_base(); }
static int experience(const Entity *e) { return character_CalcExperienceLevel(e->pchar) + 1; }

// The groups this hero has: his side's zones, and only Praetoria's for a hero who has not left it yet.
static int has_kind(const Entity *e, int kind)
{
    int at_home = ENT_IS_IN_PRAETORIA(e);
    switch (kind) {
    case PARAGON: case TRIALS: return !at_home && ENT_CAN_GO_HERO(e);
    case ISLES: return !at_home && ENT_CAN_GO_VILLAIN(e);
    case BOTH: return !at_home;
    default: return 1;
    }
}

static int kind_at(int index)
{
    const Entity *e = playerPtr();
    int kind;
    for (kind = 0; e && e->pl && e->pchar && kind < KINDS; kind++)
        if (has_kind(e, kind) && !index--)
            return kind;
    return -1;
}

int cohPlacesGroup(void *user, int index, char *label, int size)
{
    int kind = kind_at(index);
    (void)user;
    if (kind < 0)
        return 0;
    snprintf(label, size, "%s", s_kinds[kind]);
    return 1;
}

static const Zone *zone_at(int kind, int index)
{
    int i;
    for (i = 0; i < ZONES; i++)
        if (s_zones[i].kind == kind && !index--)
            return &s_zones[i];
    return NULL;
}

static int command_at(int kind, int index)
{
    int i;
    for (i = 0; i < COMMANDS; i++)
        if (s_kind_of[i] == kind && !(i == BUTTONS && !cohPadActive()) && !index--)
            return i;
    return -1;
}

// The mission of the Architect's story he plays that waits for the hero, begun already or not. When he has been inside it
// is there twice, and only one of the two still says where it begins.
static const TaskStatus *story_mission(void)
{
    const Entity *e = playerPtr();
    const TaskStatus *found = NULL;
    int i, j;
    for (i = 0; e && e->onArchitect && i < eaSize(&teamTaskSets); i++)
        for (j = 0; j < eaSize(&teamTaskSets[i]->list); j++) {
            const TaskStatus *task = teamTaskSets[i]->list[j];
            if (task->isMission && !task->isComplete && (!found || (task->hasLocation && !found->hasLocation)))
                found = task;
        }
    return found;
}

int cohStoryMission(void) { return story_mission() != NULL; }

static int is_beside(const Studio *studio, const float *at, float reach)
{
    float x = at[0] - studio->x, y = at[1] - studio->y, z = at[2] - studio->z;
    return x * x + y * y + z * z < reach * reach;
}

static const Studio *studio_at(int map)
{
    int i;
    for (i = 0; i < STUDIOS; i++)
        if (s_studios[i].map == map)
            return &s_studios[i];
    return NULL;
}

// Where the mission begins: in the zone the hero was in when he took it. Any other light leads into it too, but only once:
// when he has been inside, the way back is this one alone. Inside it the game does not say where it was; so this looks
// once a frame.
static const Studio *mission_studio(void)
{
    static struct { int context, subhandle; const Studio *studio; } known;
    const TaskStatus *task = story_mission();
    int i;
    if (!task)
        return NULL;
    for (i = 0; task->hasLocation && i < STUDIOS; i++)
        if (is_beside(&s_studios[i], task->location.world_location[3], 20)) {
            known.context = task->context;
            known.subhandle = task->subhandle;
            known.studio = &s_studios[i];
        }
    return known.context == task->context && known.subhandle == task->subhandle ? known.studio : NULL;
}

// Without a mission, the studio of the zone the hero is in is the nearest.
static const Studio *studio_for(const Entity *e)
{
    const Studio *studio = mission_studio();
    if (!studio && !in_a_base())
        studio = studio_at(game_state.base_map_id);
    return studio ? studio : studio_at(ENT_IS_VILLAIN(e) ? 71 : 1);
}

static const char *name_of(int map)
{
    int i;
    for (i = 0; i < ZONES - 1 && s_zones[i].map != map; i++)
        ;
    return s_zones[i].name;
}

static void say(CpEntry *entry, const char *name, const char *note, const char *not_now)
{
    snprintf(entry->name, sizeof(entry->name), "%s", name);
    snprintf(entry->note, sizeof(entry->note), "%s", not_now ? not_now : note);
    entry->off = not_now != NULL;
}

// Four zones let everybody in and send him away again a few seconds later, two loading screens in all, unless he is what
// they ask for (specs/maps.spec: ZoneScripts, with the script ForbiddenZones). What he lacks; NULL: he may stay.
static const char *sent_away(const Entity *e, int map)
{
    if (map == 3 || map == 4) {
        if (entity_OwnsBadge((Entity *)e, "MSMember"))
            return NULL;
        return ENT_IS_VILLAIN(e) ? "For the Midnight Squad: Ashley McKnight in Cap au Diable, from level 30"
            : "For the Midnight Squad: Montague Castanella in Steel Canyon, from level 10";
    }
    if (map == 16 || map == 17) {
        if (map == 16 ? ENT_IS_VILLAIN(e) : ENT_IS_HERO(e))
            return map == 16 ? "For heroes and vigilantes" : "For villains and rogues";
        if (e->pchar->iLevel + 1 < 14)      // what he has trained to
            return "Opens at level 14";
    }
    return NULL;
}

static void describe_zone(const Entity *e, const Zone *zone, CpEntry *entry)
{
    const char *lacks = sent_away(e, zone->map);
    snprintf(entry->name, sizeof(entry->name), "%s", zone->name);
    if (zone->map == game_state.base_map_id && !in_a_mission() && !in_a_base()) {
        snprintf(entry->note, sizeof(entry->note), "The hero is here");
        entry->off = 1;
    } else if (lacks) {
        snprintf(entry->note, sizeof(entry->note), "%s", lacks);
        entry->off = 1;
    } else if (experience(e) < zone->gate) {
        snprintf(entry->note, sizeof(entry->note), "Opens at level %d", zone->gate);
        entry->off = 1;
    } else if (zone->to)
        snprintf(entry->note, sizeof(entry->note), "Levels %d to %d", zone->from, zone->to);
    else if (zone->from)
        snprintf(entry->note, sizeof(entry->note), "From level %d", zone->from);
    else
        snprintf(entry->note, sizeof(entry->note), "For every level");
}

static void describe_command(const Entity *e, int command, CpEntry *entry)
{
    int inside = in_a_base(), mission = in_a_mission(), level = experience(e);
    char note[96];
    switch (command) {
    case SUPERGROUP:
        if (e->supergroup_id) {
            snprintf(note, sizeof(note), "%.60s: its window", e->supergroup ? e->supergroup->name : "");
            say(entry, "Supergroup", note, NULL);
        } else
            say(entry, "Found a supergroup", "It asks for a name. A base to build in comes with it", NULL);
        break;
    case ENTER_BASE: say(entry, "Go to the base", "From anywhere, and back from there", !e->supergroup_id ? "It comes with a supergroup" : inside ? "The hero is here" : NULL); break;
    case BUILD: say(entry, "Build", "Rooms, furniture, colours and light", inside ? NULL : "Inside the base only"); break;
    case LEAVE_BASE: say(entry, "Leave the base", "Back to where the hero came from", inside ? NULL : "Inside the base only"); break;
    case ARCHITECT: say(entry, "Mission Architect", "Make missions of your own, test, publish and play them", NULL); break;
    case STUDIO:
        if (ENT_IS_IN_PRAETORIA(e)) {   // his missions begin at some door of the zone he takes them in
            say(entry, "To the Architect's studio", "None in Praetoria. The guide speaks right here", !e->onArchitect ? "There is none in Praetoria"
                : cohStoryMission() ? "None in Praetoria. The compass leads to the mission's door" : NULL);
            break;
        }
        snprintf(note, sizeof(note), e->onArchitect ? cohStoryMission() ? "In %s. X leads into the story's mission" : "In %s. The guide has the next mission of the story"
            : "In %s. To play or test a story leads there by itself", name_of(studio_for(e)->map));
        say(entry, "To the Architect's studio", note, NULL);
        break;
    case STORY: say(entry, "The Architect's story", "Quit it, or its tools during a test", e->onArchitect ? NULL : "While one is played"); break;
    case AUCTION: say(entry, "Auction house", "Sell and buy, wherever the hero is", NULL); break;
    case LEAVE_MISSION: say(entry, "Leave the mission", "It stays as it is: its door leads in again", mission ? NULL : "Inside a mission only"); break;
    case FINISH_MISSION: say(entry, "Finish the mission", "It counts as done: for one that something in it keeps from ending", mission ? NULL : "Inside a mission only"); break;
    case LEVEL:
        if (level >= 50) {
            say(entry, "Level", "", "The highest one is reached");
            break;
        }
        s_level = s_level <= level ? level + 1 : s_level > 50 ? 50 : s_level;
        say(entry, "Level", "Gives the experience for it. Training is the next row", NULL);
        snprintf(entry->value, sizeof(entry->value), "%d", s_level);
        break;
    case TRAIN: say(entry, "Train", "The powers and slots of the next level, without a trainer", character_CanLevel(e->pchar) ? NULL : "When a new level is reached"); break;
    case STUCK: say(entry, "Free the hero", "When caught between two things and unable to walk", NULL); break;
    case COUNTER:
        say(entry, "Frames per second", "The counter at the upper edge of the screen", NULL);
        snprintf(entry->value, sizeof(entry->value), "%s", game_state.showfps ? "on" : "off");
        break;
    case BUTTONS: say(entry, "The controller's buttons", "What each of them does", NULL); break;
    default: break;
    }
}

int cohPlacesEntry(void *user, int group, int index, CpEntry *entry)
{
    const Entity *e = playerPtr();
    int kind = kind_at(group), command;
    const Zone *zone;
    (void)user;
    memset(entry, 0, sizeof(*entry));
    if (kind < 0)
        return 0;
    if ((zone = zone_at(kind, index)) != NULL)
        describe_zone(e, zone, entry);
    else if ((command = command_at(kind, index)) >= 0)
        describe_command(e, command, entry);
    else
        return 0;
    return 1;
}

static void command(const char *text)
{
    char line[200];
    snprintf(line, sizeof(line), "%s", text);
    printf("COH_PAD_V1 page: %s\n", line);
    cmdParse(line);
}

static void named(void *data)
{
    const char *name = dialogGetTextEntry();
    char line[100];
    int i, n = name ? (int)strlen(name) : 0;
    (void)data;
    for (i = 0; i < n; i++)
        if (!((name[i] >= 'A' && name[i] <= 'Z') || (name[i] >= 'a' && name[i] <= 'z') || (name[i] >= '0' && name[i] <= '9') || name[i] == '-'
              || (name[i] == ' ' && i && i < n - 1 && name[i + 1] != ' ')))
            break;
    if (n < 3 || n > 32 || i < n) {
        dialogStd(DIALOG_OK, "The name needs 3 to 32 characters: letters, digits, single spaces and hyphens.", NULL, NULL, NULL, NULL, DLGFLAG_NO_TRANSLATE);
        return;
    }
    snprintf(line, sizeof(line), "sgcreate %s", name);
    command(line);
}

static void go_to_studio(const Entity *e)
{
    const Studio *studio = studio_for(e);
    float c = cosf(studio->turn), n = sinf(studio->turn), x = studio->x - 13.5f * c - 5 * n, y = studio->y + 1.3f, z = studio->z + 13.5f * n - 5 * c;
    char line[160];
    s_after.zone = studio->map;
    s_after.since = COHPAD_NOW();
    s_after.there = 0;
    snprintf(s_after.line, sizeof(s_after.line), "setpospyr %.2f %.2f %.2f 0 %.3f 0", x, y, z, studio->turn + 0.52f);
    if (game_state.base_map_id == s_after.zone && !in_a_mission() && !in_a_base())
        return;
    snprintf(line, sizeof(line), "mapmovepos \"%s\" %d %.2f %.2f %.2f 1 0", e->name, studio->map, x, y, z);
    command(line);
}

void cohStoryBegins(void) { s_story_asked = COHPAD_NOW(); }

// In the game the Architect's window opens at a console in a studio, so that is where a story begins. Here it opens
// anywhere: when one was chosen to play or to test the hero is brought there, and the guide speaks.
static void begin_story(const Entity *e)
{
    const Studio *studio = in_a_mission() || in_a_base() ? NULL : studio_at(game_state.base_map_id);
    s_story_asked = 0;
    s_guide = COHPAD_NOW();
    if (!ENT_IS_IN_PRAETORIA(e) && !(studio && is_beside(studio, ENTPOS(e), 150)))
        go_to_studio(e);
}

void cohPlacesFrame(int in_world)
{
    const Entity *e = playerPtr();
    mission_studio();
    if (s_story_asked && COHPAD_SINCE(s_story_asked) > 60000)
        s_story_asked = 0;
    if (s_story_asked && in_world && e && e->onArchitect)
        begin_story(e);
    if (!s_after.zone) {
        if (s_guide && in_world && COHPAD_SINCE(s_guide) > 1500) {
            s_guide = 0;
            if (e && e->onArchitect && !cohStoryMission() && window_getMode(WDW_CONTACT_DIALOG) != WINDOW_DISPLAYING)
                command(GUIDE);
        }
        return;
    }
    if (COHPAD_SINCE(s_after.since) > 180000) {
        s_after.zone = 0;
        return;
    }
    if (!in_world || game_state.base_map_id != s_after.zone || in_a_mission() || in_a_base()) {
        s_after.there = 0;
        return;
    }
    if (!s_after.there) {
        s_after.there = COHPAD_NOW();
        command(s_after.line);
    } else if (COHPAD_SINCE(s_after.there) > 700) {
        cmdParse("camreset");
        s_after.zone = 0;
        if (s_guide)
            s_guide = COHPAD_NOW();
    }
}

// Left and right on a row with a value.
void cohPlacesTurn(void *user, int group, int index, int way)
{
    const Entity *e = playerPtr();
    int which = command_at(kind_at(group), index);
    (void)user;
    if (which == LEVEL && e && e->pchar) {
        int least = experience(e) + 1;
        s_level += way;
        s_level = s_level > 50 ? least : s_level < least ? 50 : s_level;
    } else if (which == COUNTER)
        game_state.showfps = game_state.showfps ? 0.f : 1.f;
}

// A on a row. 1: the page closes.
int cohPlacesUse(void *user, int group, int index)
{
    const Entity *e = playerPtr();
    int kind = kind_at(group);
    const Zone *zone = kind < 0 ? NULL : zone_at(kind, index);
    CpEntry entry;
    char line[160];
    if (!cohPlacesEntry(user, group, index, &entry) || entry.off)
        return 0;
    if (zone) {
        const char *place = zone->villain && ENT_IS_VILLAIN(e) ? zone->villain : zone->arrive;
        snprintf(line, sizeof(line), "mapmovespawn %d %s", zone->map, place ? place : "BaseTeleportSpawn");
        command(line);
        return 1;
    }
    switch (command_at(kind, index)) {
    case SUPERGROUP:
        if (e->supergroup_id)
            window_setMode(WDW_SUPERGROUP, WINDOW_GROWING);
        else
            dialogNameEdit("What is the supergroup called?", NULL, NULL, named, NULL, 32, DLGFLAG_NO_TRANSLATE);
        break;
    case ENTER_BASE: command("enterbase"); break;
    case BUILD: command("editbase 1"); break;
    case LEAVE_BASE: command("exitbase"); break;
    case ARCHITECT:
        missionsearch_myArcsChanged(NULL, 0);   // somebody else's file may have been put there: the folder is read again
        command("architect");
        break;
    case STUDIO:
        s_guide = COHPAD_NOW();
        if (!ENT_IS_IN_PRAETORIA(e))
            go_to_studio(e);
        break;
    case STORY: window_setMode(WDW_MISSIONREVIEW, WINDOW_GROWING); break;
    case AUCTION: command("auctionhouse"); break;
    case LEAVE_MISSION: command("exitmission"); break;
    case FINISH_MISSION: command("completemission"); break;
    case LEVEL:
        snprintf(line, sizeof(line), "levelup_xp %d", s_level);
        command(line);
        return 0;               // training is the next row
    case TRAIN: command("train 0"); break;
    case STUCK: command("stuck"); break;
    case COUNTER: cohPlacesTurn(user, group, index, 1); return 0;
    case BUTTONS: cohPadEdit(); return 0;       // it takes this page's place
    default: return 0;
    }
    return 1;
}
