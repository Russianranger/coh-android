// What a controller button can do, and the layout file (cohpad.h). The Thor's CpAction and CpScheme.
#include "cohpad.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// ---- names -------------------------------------------------------------------------------------

static const char *const s_buttons[CP_BUTTONS][2] = {
    { "DpadUp", "D-pad up" }, { "DpadLeft", "D-pad left" }, { "DpadRight", "D-pad right" }, { "DpadDown", "D-pad down" },
    { "A", "A" }, { "B", "B" }, { "X", "X" }, { "Y", "Y" }, { "L1", "LB" }, { "R1", "RB" }, { "L3", "L3" }, { "R3", "R3" },
    { "Select", "View" }, { "Start", "Menu" }, { "L2", "LT" }, { "R2", "RT" },
};
static const char *const s_sets[CP_SETS] = { "No trigger", "LT", "RT", "LT + RT" };
static const char *const s_rings[CP_RINGS][3] = {      // name, label, icon
    { "travel", "Travel", "fly" }, { "insp", "Inspirations", "insp" }, { "pets", "Pets and bots", "feet" }, { "windows", "Windows", "scroll" },
};
static const char *const s_themes[] = { "auto", "hero", "villain" };

const char *cpButtonName(int button) { return button >= 0 && button < CP_BUTTONS ? s_buttons[button][0] : ""; }
const char *cpButtonLabel(int button) { return button >= 0 && button < CP_BUTTONS ? s_buttons[button][1] : ""; }
const char *cpSetLabel(int set) { return set >= 0 && set < CP_SETS ? s_sets[set] : ""; }
const char *cpRingName(int ring) { return ring >= 0 && ring < CP_RINGS ? s_rings[ring][0] : ""; }
const char *cpRingLabel(int ring) { return ring >= 0 && ring < CP_RINGS ? s_rings[ring][1] : ""; }

// ---- actions -----------------------------------------------------------------------------------

typedef struct Known {
    const char *id, *label, *icon, *group;
    unsigned color;
    const char *command;        // NULL: `native` instead
    int native;
} Known;

#define MOVEMENT "Movement", 0x0b7285
#define TARGETING "Targeting", 0x5c677d
#define ALLY "Targeting", 0x2b8a3e
#define WINDOW "Windows", 0x3b5bdb
#define PET "Pets and bots", 0x7048e8
#define POINTER "Controller and mouse", 0x495057, NULL

static const Known s_known[] = {
    { "jump", "Jump", "jump", MOVEMENT, "+up" },
    { "autorun", "Autorun", "autorun", MOVEMENT, "++autorun" },
    { "follow", "Follow target", "follow", MOVEMENT, "follow" },
    { "interact", "Interact (talk, use, enter)", "hand", MOVEMENT, "interact_nearest" },
    { "camreset", "Reset camera", "aim", MOVEMENT, "camreset" },
    { "target_enemy_next", "Next enemy", "next", TARGETING, "target_enemy_next" },
    { "target_enemy_prev", "Previous enemy", "prev", TARGETING, "target_enemy_prev" },
    { "target_enemy_near", "Nearest enemy", "near", TARGETING, "target_enemy_near" },
    { "target_friend_next", "Next ally", "next", ALLY, "target_friend_next" },
    { "target_friend_prev", "Previous ally", "prev", ALLY, "target_friend_prev" },
    { "target_friend_near", "Nearest ally", "near", ALLY, "target_friend_near" },
    { "unselect", "Clear target", "clear", TARGETING, "unselect" },
    { "assist", "Assist (target your target's target)", "assist", TARGETING, "assist" },
    { "window:map", "Map window", "map", WINDOW, "toggle map" },
    { "window:powerlist", "Powers window", "star", WINDOW, "toggle powerlist" },
    { "window:enhancements", "Enhancements window", "hex", WINDOW, "toggle enhancements" },
    { "window:salvage", "Salvage window", "box", WINDOW, "toggle salvage" },
    { "window:recipes", "Recipes window", "scroll", WINDOW, "toggle recipes" },
    { "window:contacts", "Contacts window", "person", WINDOW, "toggle contacts" },
    { "window:badge", "Badges window", "badge", WINDOW, "toggle badge" },
    { "window:options", "Options window", "gear", WINDOW, "toggle options" },
    { "window:inspirations", "Inspirations window", "insp", WINDOW, "toggle inspirations" },
    { "window:team", "Team window", "person", WINDOW, "toggle team" },
    { "pet:attack", "Pets: Attack", "sword", PET, "petcom_all attack" },
    { "pet:follow", "Pets: Follow", "follow", PET, "petcom_all follow" },
    { "pet:goto", "Pets: Go to", "pin", PET, "petcom_all goto" },
    { "pet:stay", "Pets: Stay", "stop", PET, "petcom_all stay" },
    { "pet:aggressive", "Pets: Aggressive", "burst", PET, "petcom_all aggressive" },
    { "pet:defensive", "Pets: Defensive", "shield", PET, "petcom_all defensive" },
    { "pet:passive", "Pets: Passive", "passive", PET, "petcom_all passive" },
    { "pet:dismiss", "Pets: Dismiss", "dismiss", PET, "petcom_all dismiss" },
    { "native:MouseLeft", "Left click", "hand", POINTER, CP_MOUSE_LEFT },
    { "native:MouseRight", "Right click / turn view", "hand", POINTER, CP_MOUSE_RIGHT },
    { "native:Escape", "Escape (close, clear)", "dismiss", POINTER, CP_ESCAPE },
    { "native:Tab", "Tab (next target)", "next", POINTER, CP_TAB },
    { "native:SendEnter", "Enter", "scroll", POINTER, CP_ENTER },
    { "native:ChatEntry", "Keyboard: chat line or /command", "keyboard", POINTER, CP_CHAT },
    { "native:TextEntry", "Keyboard: type into the selected field", "keyboard", POINTER, CP_KEYBOARD },
    { "native:ClientMenu", "Menu", "gear", POINTER, CP_MENU },
    { "native:WheelUp", "Wheel up (zoom in)", "near", POINTER, CP_WHEEL_UP },
    { "native:WheelDown", "Wheel down (zoom out)", "near", POINTER, CP_WHEEL_DOWN },
    { "native:LookToggle", "Right stick: mouse look / free cursor", "look", POINTER, CP_LOOK_TOGGLE },
};
enum { KNOWN = (int)(sizeof(s_known) / sizeof(s_known[0])) };

typedef struct Tray { const char *family, *label, *command; unsigned color; } Tray;
static const Tray s_trays[3] = {
    { "slot", "First tray", "powexec_slot", 0x1c7ed6 },
    { "altslot", "Second tray", "powexec_altslot", 0xe8590c },
    { "alt2slot", "Third tray", "powexec_alt2slot", 0x7048e8 },
};

// Small inspirations by display name; inspexec_name takes a display name exactly, but for its case.
static const struct { const char *name; unsigned color; } s_inspirations[] = {
    { "Respite", 0x2f9e44 }, { "Catch a Breath", 0x1c7ed6 }, { "Luck", 0x1098ad }, { "Enrage", 0xe03131 },
    { "Insight", 0xf59f00 }, { "Sturdy", 0xe8590c }, { "Break Free", 0x9c36b5 }, { "Awaken", 0x868e96 },
};
enum { INSPIRATIONS = (int)(sizeof(s_inspirations) / sizeof(s_inspirations[0])) };

static const char *const s_power_icons[][2] = {
    { "Sprint", "sprint" }, { "Super Speed", "speed" }, { "Fly", "fly" }, { "Super Jump", "sjump" },
    { "Long Range Teleport", "tele" }, { "Ouroboros Portal", "portal" }, { "Mission Transporter", "door" },
    { "Base Transporter", "base" }, { "Hasten", "hasten" }, { "Rest", "rest" }, { "Aid Self", "aid" }, { "Tough", "shield" },
    { "Weave", "weave" }, { "Combat Jumping", "cj" }, { "Brawl", "fist" }, { "Hover", "fly" }, { "Teleport", "tele" },
    { "Ninja Run", "sprint" }, { "Beast Run", "sprint" }, { "Athletic Run", "sprint" },
};

static int same(const char *a, const char *b)       // without regard to case, ASCII only
{
    for (;; a++, b++) {
        int x = *a >= 'A' && *a <= 'Z' ? *a + 32 : *a, y = *b >= 'A' && *b <= 'Z' ? *b + 32 : *b;
        if (x != y)
            return 0;
        if (!x)
            return 1;
    }
}

// A display name that is safe in a command: it cannot end the command or start another one.
static int name_is_fine(const char *name)
{
    int n;
    for (n = 0; name[n]; n++) {
        char c = name[n];
        if (n >= 40 || !((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || strchr(" '-:.!&", c)))
            return 0;
        if (c == ' ' && (!n || !name[n + 1] || name[n + 1] == ' '))
            return 0;
    }
    return n > 0;
}

int cpActionFind(CpAction *action, const char *id)
{
    const char *value;
    int i, family;

    memset(action, 0, sizeof(*action));
    action->tray = -1;
    action->icon = action->group = "";
    if (!id || !id[0] || strlen(id) >= sizeof(action->id))
        return 0;
    for (i = 0; i < KNOWN; i++) {
        const Known *known = &s_known[i];
        if (strcmp(known->id, id))
            continue;
        action->kind = known->command ? CP_COMMAND : CP_NATIVE;
        snprintf(action->id, sizeof(action->id), "%s", id);
        snprintf(action->label, sizeof(action->label), "%s", known->label);
        snprintf(action->command, sizeof(action->command), "%s", known->command ? known->command : "");
        action->hold = known->command && known->command[0] == '+' && known->command[1] != '+';
        action->icon = known->icon;
        action->group = known->group;
        action->color = known->color;
        action->target = known->native;
        return 1;
    }
    value = strchr(id, ':');
    if (!value)
        return 0;
    family = (int)(value++ - id);
    for (i = 0; i < 3; i++) {
        int slot = !strcmp(value, "10") ? 10 : value[0] >= '1' && value[0] <= '9' && !value[1] ? value[0] - '0' : 0;
        if ((int)strlen(s_trays[i].family) != family || strncmp(id, s_trays[i].family, family) || !slot)
            continue;
        action->kind = CP_COMMAND;
        action->tray = i;
        action->slot = slot;
        action->icon = "slot";
        action->group = "Power trays";
        action->color = s_trays[i].color;
        snprintf(action->label, sizeof(action->label), "%s, slot %d", s_trays[i].label, slot);
        snprintf(action->command, sizeof(action->command), "%s %d", s_trays[i].command, slot);
    }
    if ((family == 5 && !strncmp(id, "power", 5) && name_is_fine(value))
        || (family == 4 && !strncmp(id, "insp", 4) && name_is_fine(value))) {
        action->kind = CP_COMMAND;
        action->named = family == 5 ? 1 : 2;
        action->icon = family == 5 ? "star" : "insp";
        action->group = family == 5 ? "Powers by name" : "Inspirations";
        action->color = family == 5 ? 0xc2255c : s_inspirations[0].color;
        for (i = 0; family == 5 && i < (int)(sizeof(s_power_icons) / sizeof(s_power_icons[0])); i++)
            if (same(s_power_icons[i][0], value))
                action->icon = s_power_icons[i][1];
        for (i = 0; family == 4 && i < INSPIRATIONS; i++)
            if (same(s_inspirations[i].name, value))
                action->color = s_inspirations[i].color;
        snprintf(action->label, sizeof(action->label), "%s", value);
        snprintf(action->command, sizeof(action->command), "%s %s", family == 5 ? "powexec_name" : "inspexec_name", value);
    }
    for (i = 0; family == 4 && i < CP_RINGS; i++) {
        if (strncmp(id, "ring", 4) || strcmp(value, s_rings[i][0]))
            continue;
        action->kind = CP_RING;
        action->target = i;
        action->icon = s_rings[i][2];
        action->group = "Rings";
        action->color = 0x8d6e1f;
        snprintf(action->label, sizeof(action->label), "%s ring", s_rings[i][1]);
    }
    if (action->kind == CP_NOTHING)
        return 0;
    snprintf(action->id, sizeof(action->id), "%s", id);
    return 1;
}

void cpActionOf(CpAction *action, int native)
{
    static const struct { int native; const char *label, *icon; } others[] = {
        { CP_CLOSE, "Close", "dismiss" }, { CP_CHAT_CLOSE, "Close", "dismiss" }, { CP_YES, "Yes", "yes" },
        { CP_UP, "Up", "DpadUp" }, { CP_DOWN, "Down", "DpadDown" }, { CP_LEFT, "Left", "DpadLeft" }, { CP_RIGHT, "Right", "DpadRight" },
    };
    int i;
    for (i = 0; i < (int)(sizeof(others) / sizeof(others[0])); i++)
        if (others[i].native == native) {
            cpActionFind(action, "native:Escape");
            snprintf(action->label, sizeof(action->label), "%s", others[i].label);
            action->icon = others[i].icon;
            action->target = native;
            return;
        }
    for (i = 0; i < KNOWN && (s_known[i].command || s_known[i].native != native); i++) {}
    cpActionFind(action, i < KNOWN ? s_known[i].id : NULL);
}

int cpActionCatalog(int index, CpAction *action)
{
    char id[56];
    if (index < 0)
        return 0;
    if (index < CP_RINGS) {
        snprintf(id, sizeof(id), "ring:%s", s_rings[index][0]);
        return cpActionFind(action, id);
    }
    index -= CP_RINGS;
    if (index < 30) {
        snprintf(id, sizeof(id), "%s:%d", s_trays[index / 10].family, index % 10 + 1);
        return cpActionFind(action, id);
    }
    index -= 30;
    if (index < KNOWN)
        return cpActionFind(action, s_known[index].id);
    index -= KNOWN;
    if (index < INSPIRATIONS) {
        snprintf(id, sizeof(id), "insp:%s", s_inspirations[index].name);
        return cpActionFind(action, id);
    }
    return 0;
}

// ---- the default layout ------------------------------------------------------------------------

static void set_button(CpLayout *layout, int button, const char *none, const char *lt, const char *rt, const char *both)
{
    cpActionFind(&layout->button[button][0], none);
    cpActionFind(&layout->button[button][1], lt);
    cpActionFind(&layout->button[button][2], rt);
    cpActionFind(&layout->button[button][3], both);
}

void cpLayoutDefault(CpLayout *layout)
{
    static const struct { int button; const char *alone; } face[8] = {
        { CP_A, "jump" }, { CP_B, "unselect" }, { CP_X, "interact" }, { CP_Y, "follow" }, { CP_DUP, "ring:travel" },
        { CP_DRIGHT, "ring:pets" }, { CP_DDOWN, "ring:windows" }, { CP_DLEFT, "ring:insp" },
    };
    static const char *const rings[CP_RINGS][CP_SLICES] = {
        { "power:Sprint", "power:Super Speed", "power:Fly", "power:Super Jump", "power:Long Range Teleport",
          "power:Ouroboros Portal", "power:Mission Transporter", "power:Base Transporter" },
        { "insp:Respite", "insp:Catch a Breath", "insp:Luck", "insp:Enrage", "insp:Insight", "insp:Sturdy",
          "insp:Break Free", "insp:Awaken" },
        { "pet:attack", "pet:follow", "pet:goto", "pet:stay", "pet:aggressive", "pet:defensive", "pet:passive", "pet:dismiss" },
        { "native:ChatEntry", "window:powerlist", "window:enhancements", "window:salvage", "window:recipes",
          "window:contacts", "window:badge", "window:options" },
    };
    int i, j;

    memset(layout, 0, sizeof(*layout));
    for (i = 0; i < 8; i++) {
        cpActionFind(&layout->button[face[i].button][0], face[i].alone);
        for (j = 0; j < 3; j++) {
            char id[16];
            snprintf(id, sizeof(id), "%s:%d", s_trays[j].family, i + 1);
            cpActionFind(&layout->button[face[i].button][j + 1], id);
        }
    }
    set_button(layout, CP_LB, "target_enemy_prev", "target_friend_prev", "target_friend_near", NULL);
    set_button(layout, CP_RB, "target_enemy_next", "target_friend_next", "assist", NULL);
    set_button(layout, CP_L3, "autorun", "native:ChatEntry", NULL, NULL);
    set_button(layout, CP_R3, "native:LookToggle", "target_enemy_near", NULL, NULL);
    set_button(layout, CP_VIEW, "window:map", NULL, NULL, NULL);
    for (i = 0; i < CP_RINGS; i++)
        for (j = 0; j < CP_SLICES; j++)
            cpActionFind(&layout->slice[i][j], rings[i][j]);
    layout->hud = layout->swap = layout->petals = layout->hold = layout->pointer_wake = layout->look = 1;
    layout->look_speed = 180;
    layout->scale = 1.f;
    layout->opacity = 0.9f;
}

// ---- the layout file ---------------------------------------------------------------------------

// A strict reader for this one kind of file: what it does not know is refused, not guessed at.
typedef struct Reader { const char *at, *wrong; } Reader;

static void space(Reader *r)
{
    while (*r->at == ' ' || *r->at == '\t' || *r->at == '\r' || *r->at == '\n')
        r->at++;
}

static int take(Reader *r, char c)
{
    space(r);
    if (r->wrong || *r->at != c)
        return 0;
    r->at++;
    return 1;
}

static int word(Reader *r, const char *text)
{
    size_t length = strlen(text);
    space(r);
    if (r->wrong || strncmp(r->at, text, length))
        return 0;
    r->at += length;
    return 1;
}

static void need(Reader *r, char c)
{
    if (!take(r, c) && !r->wrong)
        r->wrong = "it is not written as expected";
}

static void string(Reader *r, char *text, int size)
{
    int n = 0;
    need(r, '"');
    while (!r->wrong && *r->at != '"') {
        char c = *r->at++;
        if (c == '\\')
            c = *r->at == '"' || *r->at == '\\' || *r->at == '/' ? *r->at++ : 0;
        if ((unsigned char)c < 32 || n >= size - 1)
            r->wrong = "it has a text that cannot be used";
        else
            text[n++] = c;
    }
    text[n] = 0;
    need(r, '"');
}

static float number(Reader *r)
{
    char *end;
    double value;
    space(r);
    if (r->wrong || !strchr("-0123456789", *r->at) || !*r->at) {
        r->wrong = r->wrong ? r->wrong : "a number is missing";
        return 0;
    }
    value = strtod(r->at, &end);
    r->at = end;
    return (float)value;
}

static int truth(Reader *r)
{
    if (word(r, "true"))
        return 1;
    if (!word(r, "false") && !r->wrong)
        r->wrong = "a true or false is missing";
    return 0;
}

static void actions(Reader *r, CpAction *list, int count)
{
    char id[64];
    int i;
    need(r, '[');
    for (i = 0; i < count && !r->wrong; i++) {
        if (i)
            need(r, ',');
        if (word(r, "null")) {
            cpActionFind(&list[i], NULL);
            continue;
        }
        string(r, id, sizeof(id));
        if (!r->wrong && !cpActionFind(&list[i], id))
            r->wrong = "it names an action this version does not know";
    }
    need(r, ']');
}

static void settings(Reader *r, CpLayout *layout)
{
    char name[24], text[24];
    unsigned seen = 0;
    int i;
    need(r, '{');
    do {
        static const char *const names[] = { "hud", "swap", "petals", "hold", "pointerWake", "scale", "opacity",
                                             "look", "lookSpeed", "x", "y", "theme" };
        string(r, name, sizeof(name));
        need(r, ':');
        for (i = 0; i < 12 && strcmp(names[i], name); i++) {}
        if (r->wrong)
            return;
        if (i == 12 || (seen & 1u << i)) {
            r->wrong = "it has a setting this version does not know";
            return;
        }
        seen |= 1u << i;
        switch (i) {
        case 0: layout->hud = truth(r); break;
        case 1: layout->swap = truth(r); break;
        case 2: layout->petals = truth(r); break;
        case 3: layout->hold = truth(r); break;
        case 4: layout->pointer_wake = truth(r); break;
        case 5: layout->scale = number(r); break;
        case 6: layout->opacity = number(r); break;
        case 7: layout->look = truth(r); break;
        case 8: layout->look_speed = (int)number(r); break;
        case 9: layout->x = number(r); break;
        case 10: layout->y = number(r); break;
        default:
            string(r, text, sizeof(text));
            for (i = 0; i < 3 && strcmp(s_themes[i], text); i++) {}
            if (i == 3 && !r->wrong)
                r->wrong = "it names colours this version does not know";
            layout->theme = i;
        }
    } while (take(r, ','));
    need(r, '}');
}

const char *cpLayoutParse(CpLayout *layout, const char *text)
{
    static CpLayout next;       // 20 KB: not on the game's stack
    Reader reader = { text, NULL }, *r = &reader;
    char name[24];
    int i, j, parts = 0;

    cpLayoutDefault(&next);
    need(r, '{');
    do {
        string(r, name, sizeof(name));
        need(r, ':');
        if (r->wrong)
            break;
        if (!strcmp(name, "format")) {
            if (number(r) != 1.f && !r->wrong)
                r->wrong = "it is of another format";
            parts |= 1;
        } else if (!strcmp(name, "settings")) {
            settings(r, &next);
            parts |= 2;
        } else if (!strcmp(name, "buttons") || !strcmp(name, "rings")) {
            int rings = name[0] == 'r', count = rings ? CP_RINGS : CP_BINDABLE;
            unsigned seen = 0;
            need(r, '{');
            do {
                string(r, name, sizeof(name));
                need(r, ':');
                for (i = 0; i < count && strcmp(rings ? cpRingName(i) : cpButtonName(i), name); i++) {}
                if (i == count && !r->wrong)
                    r->wrong = "it names a button or ring this version does not know";
                if (r->wrong)
                    break;
                seen |= 1u << i;
                actions(r, rings ? next.slice[i] : next.button[i], rings ? CP_SLICES : CP_SETS);
            } while (take(r, ','));
            need(r, '}');
            if (seen != (1u << count) - 1 && !r->wrong)
                r->wrong = "a button or a ring is missing";
            parts |= rings ? 8 : 4;
        } else {
            r->wrong = "it has a part this version does not know";
        }
    } while (take(r, ','));
    need(r, '}');
    space(r);
    if (!r->wrong && (*r->at || parts != 15))
        r->wrong = "it is not complete";
    for (i = 0; i < CP_RINGS && !r->wrong; i++)
        for (j = 0; j < CP_SLICES; j++)
            if (next.slice[i][j].kind == CP_RING)
                r->wrong = "a ring cannot open another ring";
    if (!r->wrong && !(next.scale >= 0.6f && next.scale <= 1.4f && next.opacity >= 0.3f && next.opacity <= 1.f
                       && next.look_speed >= 60 && next.look_speed <= 360 && fabsf(next.x) <= 0.5f
                       && next.y <= 0.f && next.y >= -0.85f))
        r->wrong = "a size, a speed or a place is out of range";
    if (!r->wrong)
        *layout = next;
    return r->wrong;
}

typedef struct Writer { char *text; int size, length; } Writer;

static void put(Writer *w, const char *text)
{
    int length = (int)strlen(text);
    if (w->length + length < w->size)
        memcpy(w->text + w->length, text, length + 1);
    w->length += length;
}

static void put_actions(Writer *w, const char *name, const CpAction *list, int count, int last)
{
    int i;
    put(w, "    \"");
    put(w, name);
    put(w, "\": [");
    for (i = 0; i < count; i++) {       // an id has no character that JSON would want marked
        put(w, i ? ", " : "");
        put(w, list[i].kind == CP_NOTHING ? "null" : "\"");
        put(w, list[i].id);
        put(w, list[i].kind == CP_NOTHING ? "" : "\"");
    }
    put(w, last ? "]\n" : "],\n");
}

int cpLayoutText(const CpLayout *layout, char *text, int size)
{
    static const char *const truths[2] = { "false", "true" };
    Writer writer = { text, size, 0 }, *w = &writer;
    char line[400];
    int i;

    snprintf(line, sizeof(line), "{\n  \"format\": 1,\n  \"settings\": {\"hud\": %s, \"swap\": %s, \"petals\": %s, \"hold\": %s, "
             "\"pointerWake\": %s, \"scale\": %.4g, \"opacity\": %.4g, \"look\": %s, \"lookSpeed\": %d, \"x\": %.4g, "
             "\"y\": %.4g, \"theme\": \"%s\"},\n  \"buttons\": {\n",
             truths[!!layout->hud], truths[!!layout->swap], truths[!!layout->petals], truths[!!layout->hold],
             truths[!!layout->pointer_wake], layout->scale, layout->opacity, truths[!!layout->look], layout->look_speed,
             layout->x, layout->y, s_themes[layout->theme]);
    put(w, line);
    for (i = 0; i < CP_BINDABLE; i++)
        put_actions(w, cpButtonName(i), layout->button[i], CP_SETS, i == CP_BINDABLE - 1);
    put(w, "  },\n  \"rings\": {\n");
    for (i = 0; i < CP_RINGS; i++)
        put_actions(w, cpRingName(i), layout->slice[i], CP_SLICES, i == CP_RINGS - 1);
    put(w, "  }\n}\n");
    return w->length < size ? w->length : 0;
}
