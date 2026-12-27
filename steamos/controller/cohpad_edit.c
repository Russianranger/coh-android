// The button editor (cohpad.h): what the Thor app has on its second screen (CpHudEditor.java, CpBindingsDialog.java),
// here over the game's picture, worked with the controller, a finger or the mouse.
//
//   buttons   what every button does. Press the one to change; LT, RT or both held show its other actions
//   list      what it should do: groups left and right, entries up and down, A takes one, Y empties the button
//   menu      the Menu button: save, the rings, the display, another hero's layout, leave
//   shown     the display's size, place and colours, with the display under it as it will be
//   ring      the eight places of a ring
//
// The same pages carry the places and commands (go): groups left, rows right; what they are the host says.
//
// The editor changes a layout of its own. The game keeps the one it has until "Save".
#include "cohpad.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

enum { GOLD = 0xe0b85a, WORDS = 0xe9edf3, DIM = 0x9aa5b4, PANEL = 0x121722, LINE = 0x39424f, CHOSEN = 0x3a3422 };
enum { AGAIN_FIRST_MS = 350, AGAIN_MS = 80, SHOW_MS = 1800 };
enum { LIST_ROWS = 12, GROUP_ROWS = 15, MENU_ROWS = 13, GO_ROWS = 10 };

static const unsigned s_set_colors[CP_SETS] = { 0xc9d1dc, 0x3bc9db, 0xffa94d, 0xb197fc };
static const char *const s_slices[CP_SLICES] = {
    "Top", "Top right", "Right", "Bottom right", "Bottom", "Bottom left", "Left", "Top left"
};

// Rows of the pages that are lists of settings.
enum { SAVE, SAVE_ALL, LEAVE, BUTTONS, RINGS, SHOWN, OTHERS, FIRST, HOLD, WAKE, LOOK, SPEED,
       HUD, SIZE, ACROSS, UP, STRENGTH, COLORS, PETALS, SWAP, BACK };
static const char s_menu[] = { SAVE, SAVE_ALL, LEAVE, BUTTONS, RINGS, SHOWN, OTHERS, FIRST, HOLD, WAKE, LOOK, SPEED };
static const char s_shown[] = { HUD, SIZE, ACROSS, UP, STRENGTH, COLORS, PETALS, SWAP, BACK };

// What can be clicked on.
enum { AT_BUTTON, AT_SET, AT_MENU, AT_GROUP, AT_ROW, AT_LESS, AT_MORE, AT_BACK, AT_NONE, AT_RING, AT_EARLIER, AT_LATER };

static int least(int a, int b) { return a < b ? a : b; }
static int most(int a, int b) { return a > b ? a : b; }

// ---- the layout that is being changed ----------------------------------------------------------

static int same_layout(const CpLayout *a, const CpLayout *b)
{
    int i, j;
    if (a->hud != b->hud || a->swap != b->swap || a->petals != b->petals || a->hold != b->hold || a->pointer_wake != b->pointer_wake
        || a->look != b->look || a->look_speed != b->look_speed || a->theme != b->theme || fabsf(a->scale - b->scale) > 0.001f
        || fabsf(a->opacity - b->opacity) > 0.001f || fabsf(a->x - b->x) > 0.0005f || fabsf(a->y - b->y) > 0.0005f)
        return 0;
    for (i = 0; i < CP_BINDABLE; i++)
        for (j = 0; j < CP_SETS; j++)
            if (strcmp(a->button[i][j].id, b->button[i][j].id))
                return 0;
    for (i = 0; i < CP_RINGS; i++)
        for (j = 0; j < CP_SLICES; j++)
            if (strcmp(a->slice[i][j].id, b->slice[i][j].id))
                return 0;
    return 1;
}

static int changed(const CpEdit *e) { return !same_layout(&e->next, &e->before); }

static CpAction *target(CpEdit *e)
{
    return e->in_ring ? &e->next.slice[e->ring][e->slice] : &e->next.button[e->button][e->button_set];
}

static float between(float value, float low, float high) { return value < low ? low : value > high ? high : value; }

static unsigned darker(unsigned rgb) { return (rgb >> 1 & 0x7f7f7f) + (rgb >> 3 & 0x1f1f1f); }

// One step of a setting, `way` -1 or 1. The limits are those of the layout file (cpLayoutParse).
static void turn(CpEdit *e, int what, int way)
{
    CpLayout *l = &e->next;
    switch (what) {
    case HOLD: l->hold = !l->hold; break;
    case WAKE: l->pointer_wake = !l->pointer_wake; break;
    case LOOK: l->look = !l->look; break;
    case SPEED: l->look_speed = (int)between((float)(l->look_speed + 20 * way), 60, 360); break;
    case HUD: l->hud = !l->hud; break;
    case PETALS: l->petals = !l->petals; break;
    case SWAP: l->swap = !l->swap; break;
    case SIZE: l->scale = between(roundf(l->scale * 20 + way) / 20, 0.6f, 1.4f); break;
    case STRENGTH: l->opacity = between(roundf(l->opacity * 10 + way) / 10, 0.3f, 1.f); break;
    case ACROSS: l->x = between(roundf(l->x * 100 + way) / 100, -0.5f, 0.5f); break;
    case UP: l->y = between(l->y - way * 0.01f, -0.85f, 0); break;
    case COLORS: l->theme = (l->theme + way + 3) % 3; break;
    default: break;
    }
}

// ---- what a button can do ----------------------------------------------------------------------

static void add_group(CpEdit *e, const char *label)
{
    if (e->groups == CP_EDIT_GROUPS)
        return;
    snprintf(e->list[e->groups].label, sizeof(e->list[0].label), "%s", label);
    e->list[e->groups].from = e->things;
    e->list[e->groups++].count = 0;
}

static void add_thing(CpEdit *e, const char *id)
{
    CpAction action;
    int i, from;
    if (!e->groups || e->things == CP_EDIT_THINGS || !cpActionFind(&action, id))
        return;                 // a name that the layout file cannot carry is not offered
    from = e->list[e->groups - 1].from;
    for (i = from; i < e->things; i++)
        if (!strcmp(e->thing[i], id))
            return;
    snprintf(e->thing[e->things++], sizeof(e->thing[0]), "%s", id);
    e->list[e->groups - 1].count++;
}

static void add_known(CpEdit *e, const char *group, int tray)
{
    CpAction action;
    int i;
    for (i = 0; cpActionCatalog(i, &action); i++)
        if (!strcmp(action.group, group) && action.tray == tray)
            add_thing(e, action.id);
}

static void no_empty_group(CpEdit *e)
{
    if (e->groups && !e->list[e->groups - 1].count)
        e->groups--;
}

static void collect(CpEdit *e)
{
    static const char *const trays[3] = { "First tray", "Second tray", "Third tray" };
    static const char *const others[] = { "Movement", "Targeting", "Windows", "Pets and bots", "Controller and mouse" };
    char set[48], name[48], id[60], last[48] = "";
    int i;

    e->groups = e->things = 0;
    for (i = 0; i < 3; i++) {
        add_group(e, trays[i]);
        add_known(e, "Power trays", i);
    }
    for (i = 0; e->host->power && e->host->power(e->host->user, i, set, name, sizeof(name)); i++) {
        if (!set[0])
            continue;
        if (strcmp(set, last)) {
            no_empty_group(e);
            add_group(e, set);
            snprintf(last, sizeof(last), "%s", set);
        }
        snprintf(id, sizeof(id), "power:%s", name);
        add_thing(e, id);
    }
    no_empty_group(e);
    add_group(e, "Inspirations");
    add_known(e, "Inspirations", -1);
    for (i = 0; e->host->power && e->host->power(e->host->user, i, set, name, sizeof(name)); i++) {
        snprintf(id, sizeof(id), "insp:%s", name);
        if (!set[0])
            add_thing(e, id);
    }
    if (!e->in_ring) {          // a ring cannot open another ring
        add_group(e, "Rings");
        add_known(e, "Rings", -1);
    }
    for (i = 0; i < (int)(sizeof(others) / sizeof(others[0])); i++) {
        add_group(e, others[i]);
        add_known(e, others[i], -1);
    }
}

// ---- pages -------------------------------------------------------------------------------------

static int rows(const CpEdit *e)
{
    char name[48];
    int count = 0;
    switch (e->page) {
    case CP_EDIT_LIST: case CP_EDIT_GO: return e->groups ? e->list[e->group].count : 0;
    case CP_EDIT_MENU: return sizeof(s_menu);
    case CP_EDIT_SHOWN: return sizeof(s_shown);
    case CP_EDIT_RING: return CP_SLICES;
    case CP_EDIT_OTHERS:
        while (e->host->other && count < 65 && e->host->other(e->host->user, count, name, sizeof(name), NULL))
            count++;
        return count + 1;       // and "Back"
    default: return 0;
    }
}

static int seen_rows(const CpEdit *e) { return e->page == CP_EDIT_LIST ? LIST_ROWS : e->page == CP_EDIT_GO ? GO_ROWS : MENU_ROWS; }

static void go_to(CpEdit *e, CpEditPage page)
{
    e->page = page;
    e->again = 0;
    e->stick_busy = 1;
    e->places = 0;              // what was drawn is gone
}

static void choose(CpEdit *e, int row)
{
    int count = rows(e), seen = seen_rows(e), *first = &e->first[e->page];
    e->row[e->page] = row = most(0, least(row, count - 1));
    *first = least(most(*first, row - seen + 1), row);
    *first = most(0, least(*first, count - seen));
}

static void step(CpEdit *e, int way)
{
    int count = rows(e), row = e->row[e->page] + way;
    if (row < 0 || row >= count) {      // round again, but not while the button is held
        if (e->again || !count)
            return;
        row = row < 0 ? count - 1 : 0;
    }
    choose(e, row);
}

static void open_group(CpEdit *e, int group)
{
    e->group = group;
    e->first_group = most(0, least(least(most(e->first_group, group - GROUP_ROWS + 1), group), e->groups - GROUP_ROWS));
    e->first[e->page] = 0;
    choose(e, 0);
}

static void open_list(CpEdit *e, int in_ring)
{
    const char *now;
    int i, j;
    e->in_ring = in_ring;
    now = target(e)->id;
    collect(e);
    go_to(e, CP_EDIT_LIST);
    e->first_group = 0;
    open_group(e, 0);
    for (i = 0; i < e->groups && now[0]; i++)       // it opens where the button is now
        for (j = 0; j < e->list[i].count; j++)
            if (!strcmp(e->thing[e->list[i].from + j], now)) {
                open_group(e, i);
                choose(e, j);
                return;
            }
}

static void open_menu(CpEdit *e)
{
    go_to(e, CP_EDIT_MENU);
    e->first[CP_EDIT_MENU] = 0;
    choose(e, changed(e) ? 0 : 2);
}

static void open_ring(CpEdit *e, int ring)
{
    e->ring = (ring + CP_RINGS) % CP_RINGS;
    go_to(e, CP_EDIT_RING);
}

// The groups of the page of places and commands, and how many rows each has now.
static void look_up_groups(CpEdit *e)
{
    CpEntry entry;
    char label[48];
    e->groups = e->things = 0;
    while (e->groups < CP_EDIT_GROUPS && e->host->group(e->host->user, e->groups, label, sizeof(label))) {
        add_group(e, label);
        while (e->host->entry(e->host->user, e->groups - 1, e->list[e->groups - 1].count, &entry))
            e->list[e->groups - 1].count++;
    }
}

static int has_value(const CpEdit *e)
{
    CpEntry entry;
    return e->host->entry(e->host->user, e->group, e->row[CP_EDIT_GO], &entry) && entry.value[0];
}

static void save(CpEdit *e, int everyone)
{
    if (e->host->save(e->host->user, &e->next, everyone))
        e->open = 0;
    else
        e->trouble = "It could not be saved. Is the disk full?";
}

static void back(CpEdit *e)
{
    switch (e->page) {
    case CP_EDIT_LIST:
        go_to(e, e->in_ring ? CP_EDIT_RING : CP_EDIT_BUTTONS);
        if (!e->in_ring) {
            e->set = e->button_set;
            e->show_until = e->tapped || e->set == e->trigger ? 0 : (e->now + SHOW_MS) | 1;
        }
        break;
    case CP_EDIT_MENU: go_to(e, CP_EDIT_BUTTONS); break;
    case CP_EDIT_BUTTONS: open_menu(e); break;
    case CP_EDIT_GO: e->open = 0; break;
    default: go_to(e, CP_EDIT_MENU); break;
    }
}

static void take(CpEdit *e, const char *id)
{
    cpActionFind(target(e), id);
    if (e->in_ring)
        e->row[CP_EDIT_RING] = e->slice;
    back(e);
}

// A on a row, or a finger.
static void use(CpEdit *e)
{
    static CpLayout other;      // 20 KB: not on the game's stack
    char name[48];
    int row = e->row[e->page], what = e->page == CP_EDIT_MENU ? s_menu[row] : e->page == CP_EDIT_SHOWN ? s_shown[row] : 0;

    if (e->page == CP_EDIT_LIST) {
        if (row < rows(e))
            take(e, e->thing[e->list[e->group].from + row]);
        return;
    }
    if (e->page == CP_EDIT_GO) {
        if (row < rows(e) && e->host->use(e->host->user, e->group, row))
            e->open = 0;
        else if (e->page == CP_EDIT_GO)     // else it opened the editor
            look_up_groups(e);
        return;
    }
    if (e->page == CP_EDIT_RING) {
        e->slice = row;
        open_list(e, 1);
        return;
    }
    if (e->page == CP_EDIT_OTHERS) {
        if (row < rows(e) - 1) {
            if (!e->host->other(e->host->user, row, name, sizeof(name), &other)) {
                e->trouble = "That layout cannot be read.";
                return;
            }
            e->next = other;
            go_to(e, CP_EDIT_BUTTONS);      // there it can be looked at
        } else
            back(e);
        return;
    }
    switch (what) {
    case SAVE: save(e, 0); break;
    case SAVE_ALL: save(e, 1); break;
    case LEAVE: e->open = 0; break;
    case BUTTONS: go_to(e, CP_EDIT_BUTTONS); break;
    case RINGS: open_ring(e, e->ring); break;
    case SHOWN: go_to(e, CP_EDIT_SHOWN); choose(e, 0); break;
    case OTHERS: go_to(e, CP_EDIT_OTHERS); choose(e, 0); break;
    case FIRST: e->host->first(e->host->user, &e->next); go_to(e, CP_EDIT_BUTTONS); break;
    case BACK: back(e); break;
    default: turn(e, what, 1); break;
    }
}

static void sideways(CpEdit *e, int way)
{
    if ((e->page == CP_EDIT_LIST || e->page == CP_EDIT_GO) && e->groups)
        open_group(e, (e->group + way + e->groups) % e->groups);
    else if (e->page == CP_EDIT_RING)
        open_ring(e, e->ring + way);
    else if (e->page == CP_EDIT_MENU)
        turn(e, s_menu[e->row[e->page]], way);
    else if (e->page == CP_EDIT_SHOWN)
        turn(e, s_shown[e->row[e->page]], way);
}

static void press(CpEdit *e, int button)
{
    e->trouble = NULL;
    if (e->page == CP_EDIT_BUTTONS) {
        if (button == CP_START)
            open_menu(e);
        else if (button < CP_BINDABLE) {
            e->button = button;
            e->button_set = e->set = e->tapped ? e->set : e->trigger;
            e->show_until = 0;
            open_list(e, 0);
        }
        return;
    }
    if (e->page == CP_EDIT_GO && (button == CP_DLEFT || button == CP_DRIGHT) && has_value(e)) {
        e->host->turn(e->host->user, e->group, e->row[CP_EDIT_GO], button == CP_DLEFT ? -1 : 1);
        return;
    }
    switch (button) {
    case CP_DUP: step(e, -1); break;
    case CP_DDOWN: step(e, 1); break;
    case CP_DLEFT: case CP_LB: sideways(e, -1); break;
    case CP_DRIGHT: case CP_RB: sideways(e, 1); break;
    case CP_A: use(e); break;
    case CP_B: back(e); break;
    case CP_Y:
        if (e->page == CP_EDIT_LIST)
            take(e, NULL);
        else if (e->page == CP_EDIT_RING)
            cpActionFind(&e->next.slice[e->ring][e->row[e->page]], NULL);
        break;
    case CP_START:
        if (e->page == CP_EDIT_MENU || e->page == CP_EDIT_GO)
            back(e);
        else if (e->page != CP_EDIT_LIST)
            open_menu(e);
        break;
    default: break;
    }
}

// ---- what comes in -----------------------------------------------------------------------------

void cpEditOpen(CpEdit *e, const CpEditHost *host, const CpLayout *layout, int own, const char *hero)
{
    memset(e, 0, sizeof(*e));
    e->host = host;
    e->open = 1;
    e->next = e->before = *layout;
    e->own = own;
    snprintf(e->hero, sizeof(e->hero), "%s", hero);
    e->held = ~0u;              // what is down now was for the menu this was opened from
    e->button = -1;
}

void cpEditGo(CpEdit *e, const CpEditHost *host, const char *hero)
{
    int again = e->page == CP_EDIT_GO, group = again ? e->group : 0, row = again ? e->row[CP_EDIT_GO] : 0;
    memset(e, 0, sizeof(*e));
    e->host = host;
    e->open = 1;
    e->page = CP_EDIT_GO;
    snprintf(e->hero, sizeof(e->hero), "%s", hero);
    e->held = ~0u;
    look_up_groups(e);
    if (group < e->groups) {
        open_group(e, group);
        choose(e, row);
    }
}

void cpEditFrame(CpEdit *e, const CpPad *pad, unsigned now)
{
    static const int order[] = { CP_START, CP_A, CP_B, CP_X, CP_Y, CP_DUP, CP_DDOWN, CP_DLEFT, CP_DRIGHT, CP_LB, CP_RB, CP_L3, CP_R3, CP_VIEW };
    unsigned down = pad->connected ? pad->buttons : 0, fresh;
    int trigger = (pad->lt >= (e->trigger & 1 ? 0.2f : 0.35f) ? 1 : 0) | (pad->rt >= (e->trigger & 2 ? 0.2f : 0.35f) ? 2 : 0), i;
    int right = pad->rx * pad->rx + pad->ry * pad->ry > pad->lx * pad->lx + pad->ly * pad->ly;
    float x = right ? pad->rx : pad->lx, y = right ? pad->ry : pad->ly;

    e->now = now;
    if (trigger != e->trigger) {
        e->trigger = trigger;
        if (e->page == CP_EDIT_BUTTONS) {
            e->set = trigger;
            e->tapped = 0;
            e->show_until = 0;
        }
    }
    if (e->show_until && (int)(now - e->show_until) >= 0) {
        e->set = e->trigger;
        e->show_until = 0;
    }
    e->stick_busy = e->stick_busy && x * x + y * y > 0.1f;
    if (e->page == CP_EDIT_RING && !e->stick_busy && x * x + y * y > 0.25f)     // a stick points at the ring's place, as in the game
        choose(e, (int)floorf((atan2f(y, x) * 57.29578f + 90.f + 360.f + 22.5f) / 45.f) % CP_SLICES);
    if (e->page != CP_EDIT_BUTTONS && e->page != CP_EDIT_RING && !e->stick_busy) {      // elsewhere the left one is a second D-pad
        down |= (pad->ly < -0.6f) << CP_DUP | (pad->ly > 0.6f) << CP_DDOWN;
        if (fabsf(pad->ly) < 0.4f)
            down |= (pad->lx < -0.7f) << CP_DLEFT | (pad->lx > 0.7f) << CP_DRIGHT;
    }
    fresh = down & ~e->held;
    e->held = down;
    for (i = 0; i < (int)(sizeof(order) / sizeof(order[0])) && e->open; i++) {
        int button = order[i];
        CpEditPage page = e->page;
        if (!(fresh & 1u << button))
            continue;
        e->again = 0;
        press(e, button);
        if (page == e->page && page != CP_EDIT_BUTTONS && (button == CP_DUP || button == CP_DDOWN || button == CP_DLEFT || button == CP_DRIGHT)) {
            e->again = button + 1;
            e->again_at = now + AGAIN_FIRST_MS;
        }
        break;                  // one press leads to another page: the second one of the same moment was not meant for it
    }
    if (e->again && !(down & 1u << (e->again - 1)))
        e->again = 0;
    if (e->again && e->open && (int)(now - e->again_at) >= 0) {
        i = e->again;
        press(e, i - 1);
        e->again = i;
        e->again_at = now + AGAIN_MS;
    }
}

void cpEditBack(CpEdit *e)
{
    e->trouble = NULL;
    e->again = 0;
    if (e->page == CP_EDIT_MENU && !changed(e))
        e->open = 0;
    else
        back(e);
}

void cpEditWheel(CpEdit *e, int up)
{
    int *first = &e->first[e->page], count = rows(e), seen = seen_rows(e);
    if (e->page == CP_EDIT_LIST || e->page == CP_EDIT_OTHERS || e->page == CP_EDIT_GO)
        *first = most(0, least(*first + (up ? -3 : 3), count - seen));
}

void cpEditClick(CpEdit *e, float x, float y)
{
    int i, what, which;
    for (i = e->places - 1; i >= 0; i--)        // the last one was drawn on top
        if (x >= e->place[i].left && x < e->place[i].right && y >= e->place[i].top && y < e->place[i].bottom)
            break;
    if (i < 0)
        return;
    what = e->place[i].what;
    which = e->place[i].which;
    e->trouble = NULL;
    e->again = 0;
    switch (what) {
    case AT_BUTTON:
        e->button = which;
        e->button_set = e->set;
        e->show_until = 0;
        open_list(e, 0);
        break;
    case AT_SET:
        e->set = which;
        e->tapped = 1;
        e->show_until = 0;
        break;
    case AT_MENU: open_menu(e); break;
    case AT_GROUP: open_group(e, which); break;
    case AT_ROW: choose(e, which); use(e); break;
    case AT_LESS: choose(e, which); press(e, CP_DLEFT); break;
    case AT_MORE: choose(e, which); press(e, CP_DRIGHT); break;
    case AT_BACK: back(e); break;
    case AT_NONE: press(e, CP_Y); break;
    case AT_RING: open_ring(e, which); break;
    case AT_EARLIER: case AT_LATER: cpEditWheel(e, what == AT_EARLIER); break;
    default: break;
    }
}

// ---- drawing -----------------------------------------------------------------------------------

typedef struct Page {
    CpEdit *e;
    const CpCanvas *c;
    const CpView *view;
    float s, ox, oy;            // a page of 1280 x 800, in the middle of the screen
} Page;

static float X(const Page *p, float x) { return p->ox + x * p->s; }
static float Y(const Page *p, float y) { return p->oy + y * p->s; }

static void words(const Page *p, const char *text, float x, float y, float size, int flags, unsigned rgb)
{
    p->c->text(p->c->user, text, X(p, x), Y(p, y), size * p->s, flags, 0xff000000 | rgb);
}

// Cut to a width of the page's: "Long Range Tele.."
static void fitting(const Page *p, const char *text, float x, float y, float size, float width, int flags, unsigned rgb)
{
    char cut[240];
    int n = snprintf(cut, sizeof(cut) - 2, "%s", text);
    n = least(n, (int)sizeof(cut) - 3);
    while (n > 1 && p->c->text_width(p->c->user, cut, size * p->s) > width * p->s)
        strcpy(cut + --n, "..");
    words(p, cut, x, y, size, flags, rgb);
}

static void panel(const Page *p, float x, float y, float w, float h, float corner, unsigned fill, float width, unsigned line)
{
    if (fill >> 24)
        p->c->box(p->c->user, X(p, x), Y(p, y), w * p->s, h * p->s, corner * p->s, fill);
    if (width > 0)
        p->c->frame(p->c->user, X(p, x), Y(p, y), w * p->s, h * p->s, corner * p->s, width * p->s, 0xff000000 | line);
}

static void place(const Page *p, float x, float y, float w, float h, int what, int which)
{
    CpEdit *e = p->e;
    if (e->places == CP_EDIT_PLACES)
        return;
    e->place[e->places].left = X(p, x);
    e->place[e->places].top = Y(p, y);
    e->place[e->places].right = X(p, x + w);
    e->place[e->places].bottom = Y(p, y + h);
    e->place[e->places].what = (short)what;
    e->place[e->places++].which = (short)which;
}

// What an action is called and, smaller, what it is.
static void describe(const Page *p, const CpAction *action, char *name, char *kind, int size)
{
    CpSlot slot;
    memset(&slot, 0, sizeof(slot));
    kind[0] = 0;
    if (action->kind == CP_NOTHING) {
        snprintf(name, size, "Nothing");
    } else if (action->tray >= 0) {
        const CpSlot *held = &p->view->slot[action->tray][action->slot - 1];
        snprintf(name, size, "%s", held->filled ? held->name : action->label);
        snprintf(kind, size, "%s", held->filled ? action->label : "it is empty now");
    } else {
        snprintf(name, size, "%s", action->label);
        if (action->named && !(p->view->named && p->view->named(p->view->user, action, &slot) && slot.filled))
            snprintf(kind, size, action->named == 1 ? "a power this hero does not have" : "an inspiration, none left now");
        else
            snprintf(kind, size, "%s", action->named == 1 ? "a power" : action->named == 2 ? "an inspiration" : action->group);
    }
}

static void heading(const Page *p, const char *title, const char *below, unsigned color)
{
    words(p, title, 60, 57, 26, CP_LEFT_ALIGN, WORDS);
    fitting(p, p->e->trouble ? p->e->trouble : below, 60, 83, 16, 1160, CP_LEFT_ALIGN, p->e->trouble ? 0xff8787 : color);
}

// The room a sign takes in a line, of 26: a letter in a circle, or a pill for "LB" or "Menu".
static float room(int button)
{
    const char *label = cpButtonLabel(button);
    return button < 0 ? 0 : button <= CP_DDOWN || !label[1] ? 36.f : label[2] ? 70 : 48;
}

// The buttons that work on this page, at its lower edge: a sign and its word, each time.
static void footing(const Page *p, const int *signs, const char *const *texts, const int *places, int count)
{
    float x = 640, width = 0;
    int i;
    for (i = 0; i < count; i++)
        width += room(signs[i]) + p->c->text_width(p->c->user, texts[i], 16 * p->s) / p->s + (texts[i][0] ? 34 : 0);
    x -= (width - 34) / 2;
    for (i = 0; i < count; i++) {
        float w = p->c->text_width(p->c->user, texts[i], 16 * p->s) / p->s, sign = room(signs[i]);
        if (signs[i] >= 0)
            cpHudSign(p->c, signs[i], X(p, x + (sign - 10) / 2), Y(p, 764), 26 * p->s);
        words(p, texts[i], x + sign, 770, 16, CP_LEFT_ALIGN, DIM);
        if (places && places[i] >= 0)
            place(p, x - 8, 740, sign + w + 16, 48, places[i], 0);
        x += sign + w + (texts[i][0] ? 34 : 0);
    }
}

static void row_box(const Page *p, float x, float y, float w, float h, int on)
{
    if (on)
        panel(p, x, y, w, h, 9, 0xff000000 | CHOSEN, 1.5f, GOLD);
}

// Marks above and below a list that goes on, for a finger too.
static void more(const Page *p, float x, float top, float bottom, int first, int seen, int count)
{
    if (first > 0) {
        p->c->icon(p->c->user, "DpadUp", X(p, x), Y(p, top), 20 * p->s, 2.5f, 0xff000000 | GOLD);
        place(p, x - 60, top - 18, 120, 30, AT_EARLIER, 0);
    }
    if (first + seen < count) {
        p->c->icon(p->c->user, "DpadDown", X(p, x), Y(p, bottom), 20 * p->s, 2.5f, 0xff000000 | GOLD);
        place(p, x - 60, bottom - 12, 120, 30, AT_LATER, 0);
    }
}

// The groups at the left: of the actions a button can have, and of the places and commands.
static void draw_groups(const Page *p)
{
    CpEdit *e = p->e;
    int i;
    panel(p, 60, 104, 340, 616, 14, 0xff000000 | PANEL, 1.5f, LINE);
    for (i = e->first_group; i < least(e->groups, e->first_group + GROUP_ROWS); i++) {
        float y = 122 + 39.f * (i - e->first_group);
        row_box(p, 70, y, 320, 36, i == e->group);
        fitting(p, e->list[i].label, 88, y + 24, 17, 290, CP_LEFT_ALIGN, i == e->group ? 0xffffff : DIM);
        place(p, 70, y, 320, 39, AT_GROUP, i);
    }
    if (e->first_group > 0)
        p->c->icon(p->c->user, "DpadUp", X(p, 230), Y(p, 113), 16 * p->s, 2.5f, 0xff000000 | GOLD);
    if (e->first_group + GROUP_ROWS < e->groups)
        p->c->icon(p->c->user, "DpadDown", X(p, 230), Y(p, 712), 16 * p->s, 2.5f, 0xff000000 | GOLD);
}

// What a row's setting is, between two arrows; `right` is the row's right edge, `y` its upper one.
static void draw_value(const Page *p, const char *value, float right, float y, float height, int row, int on)
{
    words(p, value, right - 125, y + height / 2 + 5, 17, 0, on ? GOLD : DIM);
    p->c->icon(p->c->user, "DpadLeft", X(p, right - 215), Y(p, y + height / 2 - 1), 18 * p->s, 2.5f, 0xff000000 | (on ? GOLD : LINE));
    p->c->icon(p->c->user, "DpadRight", X(p, right - 35), Y(p, y + height / 2 - 1), 18 * p->s, 2.5f, 0xff000000 | (on ? GOLD : LINE));
    place(p, right - 245, y, 60, height, AT_LESS, row);
    place(p, right - 65, y, 65, height, AT_MORE, row);
}

static void draw_buttons(const Page *p)
{
    static const int sides[2][7] = { { CP_DUP, CP_DLEFT, CP_DRIGHT, CP_DDOWN, CP_LB, CP_L3, CP_VIEW },
                                     { CP_Y, CP_X, CP_B, CP_A, CP_RB, CP_R3, CP_START } };
    static const char *const sets[CP_SETS] = { "Pressed alone", "With LT held", "With RT held", "With LT and RT held" };
    static const int signs[] = { -1, CP_START };
    static const char *const help[] = { "Press the button you want to change. Hold LT, RT or both with it for its other actions.", "Save, and more" };
    static const int at[] = { -1, AT_MENU };
    CpEdit *e = p->e;
    char title[96], name[64], kind[64];
    int i, j;

    snprintf(title, sizeof(title), "The controller's buttons: %s", e->hero);
    heading(p, title, changed(e) ? "Changed, but not saved yet: the Menu button leads to Save."
            : e->own == 2 ? "This hero has its own buttons." : e->own == 1 ? "This hero uses the buttons you saved for all heroes."
            : "Nothing has been changed so far.", changed(e) ? GOLD : DIM);
    for (i = 0; i < CP_SETS; i++) {
        unsigned color = s_set_colors[i];
        float x = 60 + 293.f * i;
        panel(p, x, 98, 281, 38, 10, 0xff000000 | (i == e->set ? darker(color) : PANEL), 1.5f, color);
        words(p, sets[i], x + 140, 123, 17, 0, i == e->set ? 0xffffff : color);
        place(p, x, 92, 281, 50, AT_SET, i);
    }
    for (i = 0; i < 2; i++)
        for (j = 0; j < 7; j++) {
            float x = i ? 650.f : 60, y = 152 + 82.f * j;
            int button = sides[i][j], last = !e->in_ring && button == e->button && e->set == e->button_set;
            panel(p, x, y, 570, 74, 12, 0xff000000 | (last ? CHOSEN : PANEL), 1.5f, last ? GOLD : LINE);
            cpHudSign(p->c, button, X(p, x + 42), Y(p, y + 37), (button == CP_VIEW || button == CP_START ? 28 : 34) * p->s);
            if (button == CP_START) {
                fitting(p, "Save, rings, the display and more", x + 96, y + 43, 19, 460, CP_LEFT_ALIGN, WORDS);
                place(p, x, y, 570, 74, AT_MENU, 0);
                continue;
            }
            cpHudAction(p->c, p->view, &e->next.button[button][e->set], X(p, x + 112), Y(p, y + 37), 26 * p->s);
            describe(p, &e->next.button[button][e->set], name, kind, sizeof(name));
            fitting(p, name, x + 152, y + (kind[0] ? 34 : 43), 19, 408, CP_LEFT_ALIGN, e->next.button[button][e->set].kind == CP_NOTHING ? DIM : WORDS);
            fitting(p, kind, x + 152, y + 56, 14, 408, CP_LEFT_ALIGN, DIM);
            place(p, x, y, 570, 74, AT_BUTTON, button);
        }
    footing(p, signs, help, at, 2);
}

static void draw_list(const Page *p)
{
    static const int signs[] = { CP_LB, CP_RB, CP_A, CP_Y, CP_B };
    static const char *const help[] = { "", "or D-pad: groups", "take it", "nothing", "back" };
    static const int at[] = { -1, -1, -1, AT_NONE, AT_BACK };
    CpEdit *e = p->e;
    const CpAction *now = target(e);
    CpAction action;
    char title[120], below[240], name[64], kind[64], where[24];
    int i, row = e->row[CP_EDIT_LIST], first = e->first[CP_EDIT_LIST], count = rows(e);

    if (e->in_ring) {
        snprintf(where, sizeof(where), "%s", s_slices[e->slice]);
        where[0] += 'a' - 'A';
        snprintf(title, sizeof(title), "%s ring, %s: what should be there?", cpRingLabel(e->ring), where);
    } else
        snprintf(title, sizeof(title), "What should %s%s%s do?", e->button_set ? cpSetLabel(e->button_set) : "", e->button_set ? " + " : "", cpButtonLabel(e->button));
    describe(p, now, name, kind, sizeof(name));
    if (count)
        cpActionFind(&action, e->thing[e->list[e->group].from]);
    snprintf(below, sizeof(below), "Now: %s%s%s%s.   %s", name, kind[0] ? " (" : "", kind, kind[0] ? ")" : "",
             !count ? "" : action.tray >= 0 ? "These are the slots of a tray: the button uses whatever is in the slot."
             : action.named == 1 ? "These are powers by name: the button keeps its power, whatever is in the trays." : "");
    heading(p, title, below, DIM);

    draw_groups(p);
    panel(p, 420, 104, 800, 616, 14, 0xff000000 | PANEL, 1.5f, LINE);
    for (i = first; i < least(count, first + LIST_ROWS); i++) {
        float y = 124 + 48.f * (i - first);
        cpActionFind(&action, e->thing[e->list[e->group].from + i]);
        row_box(p, 430, y, 780, 46, i == row);
        cpHudAction(p->c, p->view, &action, X(p, 462), Y(p, y + 23), 18 * p->s);
        if (action.tray >= 0) {
            const CpSlot *slot = &p->view->slot[action.tray][action.slot - 1];
            snprintf(name, sizeof(name), "%s", slot->filled ? slot->name : "empty");
            snprintf(kind, sizeof(kind), "slot %d", action.slot);
            fitting(p, name, 496, y + 29, 18, 520, CP_LEFT_ALIGN, slot->filled ? WORDS : DIM);
            words(p, kind, 1150, y + 29, 15, 0, DIM);
        } else
            fitting(p, action.label, 496, y + 29, 18, 700, CP_LEFT_ALIGN, WORDS);
        place(p, 430, y, 780, 48, AT_ROW, i);
    }
    more(p, 820, 114, 710, first, LIST_ROWS, count);
    footing(p, signs, help, at, 5);
}

// A page of settings: what a row is called, what it is set to, and what it means.
static void setting(const CpEdit *e, int what, char *name, char *value, const char **meaning, int size)
{
    static const char *const colors[3] = { "as the hero", "blue", "red" };
    const CpLayout *l = &e->next;
    const char *said = NULL;
    value[0] = 0;
    *meaning = "";
    switch (what) {
    case SAVE:
        snprintf(name, size, "Save for %s", e->hero);
        *meaning = "Your other heroes keep the buttons they have.";
        break;
    case SAVE_ALL: said = "Save for all heroes"; *meaning = "This hero, and every hero that has no buttons of its own."; break;
    case LEAVE:
        said = changed(e) ? "Leave without saving" : "Close";
        *meaning = changed(e) ? "The buttons stay as they were before you came here." : "Nothing was changed.";
        break;
    case BUTTONS: said = "Back to the buttons"; *meaning = "Change more of them."; break;
    case RINGS: said = "What is in the four rings"; *meaning = "Travel, inspirations, pets and windows: eight places each."; break;
    case SHOWN: said = "The buttons on the screen"; *meaning = "Their size, their place, their colours."; break;
    case OTHERS: said = "Take over another hero's buttons"; *meaning = "Nothing is saved before you choose Save."; break;
    case FIRST: said = "The original buttons again"; *meaning = "All buttons, rings and settings as before the first change. Nothing is saved before you choose Save."; break;
    case HOLD:
        said = "Rings close when you let go";
        *meaning = "Yes: hold the button, point, let go. No: a ring stays open, A uses it, B closes it.";
        snprintf(value, size, "%s", l->hold ? "yes" : "no");
        break;
    case WAKE:
        said = "A clicks after the pointer moved";
        *meaning = "For four seconds, and in windows: A clicks, X is the right mouse button, B is Escape.";
        snprintf(value, size, "%s", l->pointer_wake ? "yes" : "no");
        break;
    case LOOK:
        said = "The right stick turns the view first";
        *meaning = "No: it moves the pointer first. R3 changes between the two at any time.";
        snprintf(value, size, "%s", l->look ? "yes" : "no");
        break;
    case SPEED:
        said = "How fast it turns";
        *meaning = "Degrees in a second with the stick all the way over.";
        snprintf(value, size, "%d", l->look_speed);
        break;
    case HUD: said = "Show the buttons"; snprintf(value, size, "%s", l->hud ? "yes" : "no"); break;
    case SIZE: said = "Size"; snprintf(value, size, "%d %%", (int)(l->scale * 100 + 0.5f)); break;
    case ACROSS: {
        int part = (int)roundf(l->x * 100);
        said = "Place: left or right";
        snprintf(value, size, part ? "%d %% %s" : "middle", part < 0 ? -part : part, part < 0 ? "left" : "right");
        break;
    }
    case UP: said = "Place: higher or lower"; snprintf(value, size, "%d %% up", (int)(-l->y * 100 + 0.5f)); break;
    case STRENGTH: said = "Opacity"; snprintf(value, size, "%d %%", (int)(l->opacity * 100 + 0.5f)); break;
    case COLORS: said = "Colours"; snprintf(value, size, "%s", colors[l->theme]); break;
    case PETALS: said = "Small icons for LT and RT"; snprintf(value, size, "%s", l->petals ? "yes" : "no"); break;
    case SWAP: said = "Big icons change with LT and RT"; snprintf(value, size, "%s", l->swap ? "yes" : "no"); break;
    default: said = "Back"; break;
    }
    if (said)
        snprintf(name, size, "%s", said);
}

static void draw_settings(const Page *p, const char *list, int count, float left, float top, float width, float height)
{
    CpEdit *e = p->e;
    char name[80], value[80];
    const char *meaning;
    int i;
    panel(p, left, top, width, height * count + 20, 14, 0xf5000000 | PANEL, 1.5f, LINE);
    for (i = 0; i < count; i++) {
        float y = top + 10 + height * i;
        int on = i == e->row[e->page];
        setting(e, list[i], name, value, &meaning, sizeof(name));
        row_box(p, left + 10, y, width - 20, height - 3, on);
        fitting(p, name, left + 30, y + height / 2 + 5, 18, value[0] ? width - 270 : width - 60, CP_LEFT_ALIGN, on ? 0xffffff : WORDS);
        place(p, left, y, width, height, AT_ROW, i);
        if (value[0])
            draw_value(p, value, left + width, y, height, i, on);
    }
}

static void draw_menu(const Page *p)
{
    static const int signs[] = { CP_DLEFT, CP_DRIGHT, CP_A, CP_B };
    static const char *const help[] = { "", "change", "choose", "back to the buttons" };
    static const int at[] = { -1, -1, -1, AT_BACK };
    CpEdit *e = p->e;
    char title[96], name[80], value[80];
    const char *meaning;
    snprintf(title, sizeof(title), "The controller's buttons: %s", e->hero);
    setting(e, s_menu[e->row[CP_EDIT_MENU]], name, value, &meaning, sizeof(name));
    heading(p, title, meaning, DIM);
    draw_settings(p, s_menu, sizeof(s_menu), 260, 104, 760, 50);
    footing(p, signs, help, at, 4);
}

static void draw_shown(const Page *p)
{
    CpEdit *e = p->e;
    const CpOutput nobody = { 0 };
    // The display itself, as it will be: a hero in the world, no button down. The settings are where it is not.
    cpInputStart(&e->shown, &nobody);
    e->shown.layout = e->next;
    e->shown.connected = e->shown.in_world = 1;
    e->shown.look_mode = e->next.look;
    cpHudDraw(p->c, &e->shown, p->view);
    draw_settings(p, s_shown, sizeof(s_shown), 340, e->next.y < -0.4f ? 396.f : 24, 600, 40);
}

static void draw_ring(const Page *p)
{
    static const int signs[] = { CP_LB, CP_RB, CP_A, CP_Y, CP_B };
    static const char *const help[] = { "", "the other rings", "change", "empty", "back" };
    static const int at[] = { -1, -1, -1, AT_NONE, AT_BACK };
    CpEdit *e = p->e;
    char name[64], kind[64];
    int i, row = e->row[CP_EDIT_RING];
    heading(p, "The rings", "Point with a stick, or go up and down. A changes what is there.", DIM);
    for (i = 0; i < CP_RINGS; i++) {
        float x = 60 + 293.f * i;
        panel(p, x, 98, 281, 38, 10, 0xff000000 | (i == e->ring ? darker(GOLD) : PANEL), 1.5f, GOLD);
        words(p, cpRingLabel(i), x + 140, 123, 17, 0, i == e->ring ? 0xffffff : GOLD);
        place(p, x, 92, 281, 50, AT_RING, i);
    }
    cpHudRing(p->c, p->view, &e->next, e->ring, row, "A changes it", X(p, 330), Y(p, 430), 1.45f * p->s);
    for (i = 0; i < CP_SLICES; i++) {
        const CpAction *action = &e->next.slice[e->ring][i];
        float y = 156 + 70.f * i;
        panel(p, 650, y, 570, 64, 12, 0xff000000 | (i == row ? CHOSEN : PANEL), 1.5f, i == row ? GOLD : LINE);
        words(p, s_slices[i], 720, y + 38, 15, 0, DIM);
        cpHudAction(p->c, p->view, action, X(p, 806), Y(p, y + 32), 22 * p->s);
        describe(p, action, name, kind, sizeof(name));
        fitting(p, name, 842, y + (kind[0] ? 29 : 38), 18, 368, CP_LEFT_ALIGN, action->kind == CP_NOTHING ? DIM : WORDS);
        fitting(p, kind, 842, y + 50, 14, 368, CP_LEFT_ALIGN, DIM);
        place(p, 650, y, 570, 70, AT_ROW, i);
    }
    footing(p, signs, help, at, 5);
}

static void draw_others(const Page *p)
{
    static const int signs[] = { CP_A, CP_B };
    static const char *const help[] = { "take it over", "back" };
    static const int at[] = { -1, AT_BACK };
    CpEdit *e = p->e;
    char name[48];
    int i, count = rows(e), row = e->row[CP_EDIT_OTHERS], first = e->first[CP_EDIT_OTHERS];
    heading(p, "Whose buttons?", count > 1 ? "Buttons, rings and settings are taken over. Nothing is saved before you choose Save."
            : "No other hero has buttons of its own yet.", DIM);
    panel(p, 260, 104, 760, 616, 14, 0xff000000 | PANEL, 1.5f, LINE);
    for (i = first; i < least(count, first + MENU_ROWS); i++) {
        float y = 124 + 45.f * (i - first);
        if (i == count - 1 || !e->host->other(e->host->user, i, name, sizeof(name), NULL))
            snprintf(name, sizeof(name), "Back");
        row_box(p, 270, y, 740, 42, i == row);
        fitting(p, name, 290, y + 27, 18, 700, CP_LEFT_ALIGN, WORDS);
        place(p, 270, y, 740, 45, AT_ROW, i);
    }
    more(p, 640, 114, 710, first, MENU_ROWS, count);
    footing(p, signs, help, at, 2);
}

static void draw_go(const Page *p)
{
    static const int signs[] = { CP_LB, CP_RB, CP_A, CP_B };
    static const char *const help[] = { "", "groups", "do it", "close" };
    static const int at[] = { -1, -1, -1, AT_BACK };
    CpEdit *e = p->e;
    CpEntry entry;
    int i, row = e->row[CP_EDIT_GO], first = e->first[CP_EDIT_GO], count = rows(e);
    heading(p, "Places and commands", e->hero, DIM);
    draw_groups(p);
    panel(p, 420, 104, 800, 616, 14, 0xff000000 | PANEL, 1.5f, LINE);
    for (i = first; i < least(count, first + GO_ROWS); i++) {
        float y = 122 + 58.f * (i - first);
        int on = i == row;
        if (!e->host->entry(e->host->user, e->group, i, &entry))
            break;
        row_box(p, 430, y, 780, 55, on);
        fitting(p, entry.name, 452, y + 25, 18, entry.value[0] ? 500 : 740, CP_LEFT_ALIGN, entry.off ? DIM : on ? 0xffffff : WORDS);
        fitting(p, entry.note, 452, y + 45, 14, entry.value[0] ? 500 : 740, CP_LEFT_ALIGN, DIM);
        place(p, 430, y, 780, 58, AT_ROW, i);
        if (entry.value[0])
            draw_value(p, entry.value, 1210, y, 55, i, on);
    }
    more(p, 820, 114, 710, first, GO_ROWS, count);
    footing(p, signs, help, at, 4);
}

void cpEditDraw(CpEdit *e, const CpCanvas *canvas, const CpView *view)
{
    Page page = { e, canvas, view, fminf(canvas->width / 1280, canvas->height / 800), 0, 0 }, *p = &page;
    page.ox = (canvas->width - 1280 * page.s) / 2;
    page.oy = (canvas->height - 800 * page.s) / 2;
    e->places = 0;
    // The world behind it: nearly dark, but not on the page that shows where the display will be.
    canvas->box(canvas->user, -40, -40, canvas->width + 80, canvas->height + 80, 4, e->page == CP_EDIT_SHOWN ? 0x60080a10 : 0xe6080a10);
    switch (e->page) {
    case CP_EDIT_LIST: draw_list(p); break;
    case CP_EDIT_MENU: draw_menu(p); break;
    case CP_EDIT_SHOWN: draw_shown(p); break;
    case CP_EDIT_RING: draw_ring(p); break;
    case CP_EDIT_OTHERS: draw_others(p); break;
    case CP_EDIT_GO: draw_go(p); break;
    default: draw_buttons(p); break;
    }
}
