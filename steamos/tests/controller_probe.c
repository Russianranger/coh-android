// Plays the controller layer without the game, for steamos/tests/test_controller.py. Steps on standard input,
// one a line; what the layer asks the game to do on standard output.
//   buttons HEX | sticks LX LY RX RY | triggers LT RT | world IN DIALOG CHAT [ANSWER WINDOWS BUILDING] | connected 0|1
//   run MS          that long in steps of 16 ms
//   layout FILE     take this layout file
//   show            the state in one line
//   hud             the lines of text the controller's buttons are drawn with
//   power SET|NAME | insp NAME | hero NAME FILE        what the button editor finds: the hero's powers, another hero's layout
//   edit NAME OWN   open the editor; from now on the controller is its, as in the game
//   entry GROUP|NAME|NOTE|VALUE|OFF        a row of the page of places and commands ("-" for none); one called "Stay" leaves it open
//   go NAME         open that page
//   click X Y | wheel UP | escape
//   page            where the editor is, in one line; then what is on it, a line for each text, picture and place to click
//   spot GROUP LEFT TOP RIGHT BOTTOM | pointer X Y     something to click, and where the pointer is
//   next GROUP DX DY [LEFT TOP RIGHT BOTTOM] | first GROUP | nearest GROUP [LEFT TOP RIGHT BOTTOM] | round GROUP DY    the pointer goes there; says which spot and where
#include "../controller/cohpad.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static float s_dx, s_dy;
static void command(void *u, const char *words, int down) { (void)u; printf("%s %s\n", down ? "run" : "end", words); }
static void native(void *u, int what, int down) { (void)u; printf("native %d %d\n", what, down); }
static void cursor(void *u, float dx, float dy) { (void)u; s_dx += dx; s_dy += dy; }

// ---- the button editor's side of the game ----

static struct { char set[48], name[48]; } s_powers[200];
static struct { char name[48], file[256]; } s_heroes[80];
static struct { char group[48]; CpEntry entry; } s_entries[100];
static int s_power_count, s_hero_count, s_fails, s_entry_count;

static const char *read_file(const char *name, CpLayout *layout)
{
    static char text[CP_LAYOUT_MAX];
    FILE *file = fopen(name, "rb");
    size_t length = file ? fread(text, 1, sizeof(text) - 1, file) : 0;
    if (file)
        fclose(file);
    text[length] = 0;
    return cpLayoutParse(layout, text);
}

static int power(void *u, int index, char *set, char *name, int size)
{
    (void)u;
    if (index >= s_power_count)
        return 0;
    snprintf(set, size, "%s", s_powers[index].set);
    snprintf(name, size, "%s", s_powers[index].name);
    return 1;
}

static int other(void *u, int index, char *name, int size, CpLayout *layout)
{
    (void)u;
    if (index >= s_hero_count)
        return 0;
    snprintf(name, size, "%s", s_heroes[index].name);
    return !layout || !read_file(s_heroes[index].file, layout);
}

static void first(void *u, CpLayout *layout) { (void)u; cpLayoutDefault(layout); layout->scale = 0.85f; }

static int save(void *u, const CpLayout *layout, int everyone)
{
    static char text[CP_LAYOUT_MAX];
    (void)u;
    if (s_fails)
        return 0;
    printf("saved %d\n%.*send\n", everyone, cpLayoutText(layout, text, sizeof(text)), text);
    return 1;
}

static int entry_at(int group, int index)
{
    int i, groups = 0;
    for (i = 0; i < s_entry_count; i++) {
        groups += i && strcmp(s_entries[i].group, s_entries[i - 1].group);
        if (groups == group && !index--)
            return i;
    }
    return -1;
}

static int page_group(void *u, int index, char *label, int size)
{
    int i = entry_at(index, 0);
    (void)u;
    if (i >= 0)
        snprintf(label, size, "%s", s_entries[i].group);
    return i >= 0;
}

static int page_entry(void *u, int group, int index, CpEntry *entry)
{
    int i = entry_at(group, index);
    (void)u;
    if (i >= 0)
        *entry = s_entries[i].entry;
    return i >= 0;
}

static int page_use(void *u, int group, int index)
{
    const CpEntry *entry = &s_entries[entry_at(group, index)].entry;
    (void)u;
    if (entry->off)
        return 0;
    printf("use %s\n", entry->name);
    return strcmp(entry->name, "Stay") != 0;
}

static void page_turn(void *u, int group, int index, int way)
{
    CpEntry *entry = &s_entries[entry_at(group, index)].entry;
    (void)u;
    snprintf(entry->value, sizeof(entry->value), "%d", atoi(entry->value) + way);
}

// Letters of about the width the game's have.
static float text_width(void *u, const char *words, float size) { (void)u; return 0.54f * size * strlen(words); }
static void text(void *u, const char *words, float x, float y, float size, int flags, unsigned color)
{
    float width = text_width(u, words, size);
    printf("text %.0f %.0f %.0f %.0f %08x %s\n", flags & CP_LEFT_ALIGN ? x : x - width / 2, y - size, width, size, color, words);
}
static void disc(void *u, float x, float y, float r, unsigned c) { (void)u; (void)x; (void)y; (void)r; (void)c; }
static void circle(void *u, float x, float y, float r, float w, int d, unsigned c) { (void)u; (void)x; (void)y; (void)r; (void)w; (void)d; (void)c; }
static void shade(void *u, float x, float y, float r, int a) { (void)u; (void)x; (void)y; (void)r; (void)a; }
static void pie(void *u, float x, float y, float r, float p, unsigned c) { (void)u; (void)x; (void)y; (void)r; (void)p; (void)c; }
static void box(void *u, float x, float y, float w, float h, float r, unsigned c) { (void)u; (void)x; (void)y; (void)w; (void)h; (void)r; (void)c; }
static void frame(void *u, float x, float y, float w, float h, float r, float l, unsigned c) { (void)u; (void)x; (void)y; (void)w; (void)h; (void)r; (void)l; (void)c; }
static void wedge(void *u, float x, float y, float i, float o, int e, int l, unsigned c) { (void)u; (void)x; (void)y; (void)i; (void)o; (void)e; (void)l; (void)c; }
static void icon(void *u, const char *name, float x, float y, float size, float w, unsigned c) { (void)u; (void)w; (void)c; printf("icon %.0f %.0f %.0f %s\n", x, y, size, name); }
static void picture(void *u, const void *p, float x, float y, float r, int a) { (void)u; (void)p; (void)x; (void)y; (void)r; (void)a; }

static const CpCanvas canvas = { NULL, 1280, 800, disc, circle, shade, pie, box, frame, wedge, icon, picture, text, text_width };

static void show_page(CpEdit *edit)
{
    static CpView view;
    int i;
    strcpy(view.slot[0][2].name, "Fire Blast");
    view.slot[0][2].filled = 1;
    printf("page %d row %d first %d group %s set %d open %d\n", edit->page, edit->row[edit->page], edit->first[edit->page],
           edit->groups ? edit->list[edit->group].label : "-", edit->set, edit->open);
    if (!edit->open)
        return;
    cpEditDraw(edit, &canvas, &view);
    for (i = 0; i < edit->places; i++)
        printf("place %.0f %.0f %.0f %.0f %d %d\n", edit->place[i].left, edit->place[i].top, edit->place[i].right, edit->place[i].bottom,
               edit->place[i].what, edit->place[i].which);
}

int main(int count, char **words)
{
    static const CpEditHost host = { NULL, power, other, first, save, page_group, page_entry, page_use, page_turn };
    static CpEdit edit;
    static CpInput input;
    static CpLayout layout;
    static char whole[CP_LAYOUT_MAX];
    const CpOutput output = { NULL, command, native, cursor };
    CpPad pad = { 1, 0, 0, 0, 0, 0, 0, 0 };
    CpWorld world = { 1, 0, 0, 0, 0, 0, 800 };
    CpAction action;
    CpSpot spots[64], within = { 0 };
    float x = 0, y = 0;
    int found = 0;
    unsigned now = 4294960000u;         // the clock runs over while the tests run
    char line[256], word[256];
    int i;

    if (count == 2 && !strcmp(words[1], "default")) {
        cpLayoutDefault(&layout);
        printf("%.*s", cpLayoutText(&layout, whole, sizeof(whole)), whole);
        return 0;
    }
    if (count == 2 && !strcmp(words[1], "catalog")) {
        for (i = 0; cpActionCatalog(i, &action); i++)
            printf("%s|%s|%d|%s|%s|%d\n", action.id, action.label, action.kind, action.command, action.icon, cpIconPath(action.icon) != cpIconPath("?"));
        return 0;
    }
    cpInputStart(&input, &output);
    while (fgets(line, sizeof(line), stdin)) {
        int a = 0, b = 0, c = 0, d = 0, e = 0, f = 0;
        if (sscanf(line, "buttons %x", &pad.buttons) == 1 || sscanf(line, "connected %d", &pad.connected) == 1
            || sscanf(line, "sticks %f %f %f %f", &pad.lx, &pad.ly, &pad.rx, &pad.ry) == 4
            || sscanf(line, "triggers %f %f", &pad.lt, &pad.rt) == 2)
            continue;
        if (sscanf(line, "world %d %d %d %d %d %d", &a, &b, &c, &d, &e, &f) >= 3) {
            world.in_world = a;
            world.dialog = b;
            world.chat = c;
            world.answer = d;
            world.windows = e;
            world.building = f;
        } else if (sscanf(line, "run %d", &a) == 1) {
            for (b = 0; b <= a; b += 16, now += 16) {
                CpPad left = { pad.connected, 0, 0, 0, 0, 0, 0, 0 };
                int was = edit.open;
                if (was) {
                    cpEditFrame(&edit, &pad, now);
                    if (!edit.open)
                        cpInputWait(&input, &pad);
                }
                cpInputFrame(&input, edit.open ? &left : &pad, &world, now, 0.016f);
            }
        } else if (sscanf(line, "power %47[^|]|%47[^\n]", s_powers[s_power_count].set, s_powers[s_power_count].name) == 2) {
            s_power_count++;
        } else if (sscanf(line, "insp %47[^\n]", s_powers[s_power_count].name) == 1) {
            s_powers[s_power_count++].set[0] = 0;
        } else if (sscanf(line, "hero %47s %255s", s_heroes[s_hero_count].name, s_heroes[s_hero_count].file) == 2) {
            s_hero_count++;
        } else if (sscanf(line, "entry %47[^|]|%63[^|]|%99[^|]|%23[^|]|%d", s_entries[s_entry_count].group, s_entries[s_entry_count].entry.name,
                          s_entries[s_entry_count].entry.note, s_entries[s_entry_count].entry.value, &s_entries[s_entry_count].entry.off) == 5) {
            CpEntry *entry = &s_entries[s_entry_count++].entry;
            entry->note[0] = entry->note[0] == '-' ? 0 : entry->note[0];
            entry->value[0] = entry->value[0] == '-' ? 0 : entry->value[0];
        } else if (sscanf(line, "go %47s", word) == 1) {
            cpEditGo(&edit, &host, word);
        } else if (!strncmp(line, "hud", 3)) {
            static CpView view;
            cpHudDraw(&canvas, &input, &view);
            cpHudHelp(&canvas, &input, 400, 100, 800, 500);
        } else if (sscanf(line, "fails %d", &s_fails) == 1) {
            continue;
        } else if (sscanf(line, "edit %47s %d", word, &a) == 2) {
            cpEditOpen(&edit, &host, &input.layout, a, word);
        } else if (sscanf(line, "click %f %f", &x, &y) == 2) {
            cpEditClick(&edit, x, y);
        } else if (sscanf(line, "wheel %d", &a) == 1) {
            cpEditWheel(&edit, a);
        } else if (!strncmp(line, "escape", 6)) {
            cpEditBack(&edit);
        } else if (!strncmp(line, "page", 4)) {
            show_page(&edit);
        } else if (sscanf(line, "layout %255s", word) == 1) {
            const char *wrong = read_file(word, &layout);
            printf("layout %s\n", wrong ? wrong : "taken");
            if (!wrong)
                cpInputLayout(&input, &layout);
        } else if (found < 64 && sscanf(line, "spot %d %f %f %f %f", &spots[found].group, &spots[found].left, &spots[found].top,
                                        &spots[found].right, &spots[found].bottom) == 5) {
            spots[found].line = spots[found].bottom - spots[found].top;
            found++;
        } else if (sscanf(line, "pointer %f %f", &x, &y) == 2) {
            continue;
        } else if ((d = sscanf(line, "next %d %d %d %f %f %f %f", &a, &b, &c, &within.left, &within.top, &within.right, &within.bottom)) >= 3
                   || sscanf(line, "first %d", &a) == 1 || (e = sscanf(line, "nearest %d %f %f %f %f", &a, &within.left, &within.top, &within.right, &within.bottom)) >= 1
                   || sscanf(line, "round %d %d", &a, &c) == 2) {
            i = line[0] == 'f' ? cpSpotFirst(spots, found, a) : line[0] == 'r' ? cpSpotRound(spots, found, a, x, c) : d < 3 ? cpSpotNearest(spots, found, a, e == 5 ? &within : NULL, x, y)
                : cpSpotNext(spots, found, a, d == 7 ? &within : NULL, x, y, b, c);
            if (i >= 0)
                cpSpotPlace(&spots[i], d >= 3 ? c : 0, &x, &y);
            printf("%d at %.0f %.0f\n", i, x, y);
        } else if (!strncmp(line, "show", 4)) {
            printf("set %d ring %d slice %d stays %d look %d yaw %.1f pitch %.1f pointer %d cursor %.0f %.0f hint %s\n", cpInputSet(&input),
                   input.ring, input.ring_slice, input.ring_stays, input.look_on, input.yaw, input.pitch, cpInputPointer(&input),
                   s_dx, s_dy, input.hint_until ? input.hint : "-");
            s_dx = s_dy = 0;
        }
    }
    return 0;
}
