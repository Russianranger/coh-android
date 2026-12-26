// Plays the controller layer without the game, for steamos/tests/test_controller.py. Steps on standard input,
// one a line; what the layer asks the game to do on standard output.
//   buttons HEX | sticks LX LY RX RY | triggers LT RT | world IN DIALOG CHAT [ANSWER WINDOWS] | connected 0|1
//   run MS          that long in steps of 16 ms
//   layout FILE     take this layout file
//   show            the state in one line
//   spot GROUP LEFT TOP RIGHT BOTTOM | pointer X Y     something to click, and where the pointer is
//   next GROUP DX DY [LEFT TOP RIGHT BOTTOM] | first GROUP | nearest GROUP [LEFT TOP RIGHT BOTTOM] | round GROUP DY    the pointer goes there; says which spot and where
#include "../controller/cohpad.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static float s_dx, s_dy;
static void command(void *u, const char *words, int down) { (void)u; printf("%s %s\n", down ? "run" : "end", words); }
static void native(void *u, int what, int down) { (void)u; printf("native %d %d\n", what, down); }
static void cursor(void *u, float dx, float dy) { (void)u; s_dx += dx; s_dy += dy; }

int main(int count, char **words)
{
    static CpInput input;
    static CpLayout layout;
    static char text[CP_LAYOUT_MAX];
    const CpOutput output = { NULL, command, native, cursor };
    CpPad pad = { 1, 0, 0, 0, 0, 0, 0, 0 };
    CpWorld world = { 1, 0, 0, 0, 0, 800 };
    CpAction action;
    CpSpot spots[64], within = { 0 };
    float x = 0, y = 0;
    int found = 0;
    unsigned now = 4294960000u;         // the clock runs over while the tests run
    char line[256], word[256];
    int i;

    if (count == 2 && !strcmp(words[1], "default")) {
        cpLayoutDefault(&layout);
        printf("%.*s", cpLayoutText(&layout, text, sizeof(text)), text);
        return 0;
    }
    if (count == 2 && !strcmp(words[1], "catalog")) {
        for (i = 0; cpActionCatalog(i, &action); i++)
            printf("%s|%s|%d|%s|%s|%d\n", action.id, action.label, action.kind, action.command, action.icon, cpIconPath(action.icon) != cpIconPath("?"));
        return 0;
    }
    cpInputStart(&input, &output);
    while (fgets(line, sizeof(line), stdin)) {
        int a = 0, b = 0, c = 0, d = 0, e = 0;
        if (sscanf(line, "buttons %x", &pad.buttons) == 1 || sscanf(line, "connected %d", &pad.connected) == 1
            || sscanf(line, "sticks %f %f %f %f", &pad.lx, &pad.ly, &pad.rx, &pad.ry) == 4
            || sscanf(line, "triggers %f %f", &pad.lt, &pad.rt) == 2)
            continue;
        if (sscanf(line, "world %d %d %d %d %d", &a, &b, &c, &d, &e) >= 3) {
            world.in_world = a;
            world.dialog = b;
            world.chat = c;
            world.answer = d;
            world.windows = e;
        } else if (sscanf(line, "run %d", &a) == 1) {
            for (b = 0; b <= a; b += 16, now += 16)
                cpInputFrame(&input, &pad, &world, now, 0.016f);
        } else if (sscanf(line, "layout %255s", word) == 1) {
            FILE *file = fopen(word, "rb");
            const char *wrong;
            size_t length = file ? fread(text, 1, sizeof(text) - 1, file) : 0;
            if (file)
                fclose(file);
            text[length] = 0;
            wrong = cpLayoutParse(&layout, text);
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
