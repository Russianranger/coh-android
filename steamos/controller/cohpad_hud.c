// The buttons on the screen (cohpad.h), drawn as the Thor's CpHudView draws them: ten round buttons,
// each a big icon for the set that is held with the other three sets small around it, the two
// triggers, a line that says what the sticks do, and the ring while one is open.
//
// Places are those of the approved design, 1280 x 720, scaled to the screen and hung from the
// middle of its lower edge.
#include "cohpad.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define PI 3.14159265f

typedef struct Hud {
    const CpCanvas *canvas;
    const CpInput *input;
    const CpView *view;
    const CpLayout *layout;
    float s, ox, oy;                // the scale, and where the design's (640, 720) is
    unsigned theme;                 // the colour of the hero's side
    int alpha;                      // of everything, 0 to 255
} Hud;

// {button, x, y, where the small icons fan out}
static const struct { int button, x, y; char fan; } s_clusters[] = {
    { CP_DLEFT, 278, 600, 'L' }, { CP_DUP, 342, 556, 'U' }, { CP_DRIGHT, 408, 600, 'R' }, { CP_DDOWN, 342, 640, 'D' },
    { CP_LB, 558, 600, 'U' }, { CP_RB, 722, 600, 'U' }, { CP_X, 872, 600, 'L' }, { CP_Y, 938, 556, 'U' },
    { CP_B, 1002, 600, 'R' }, { CP_A, 938, 640, 'D' },
};
static const struct { int button, x; } s_small[] = { { CP_L3, 560 }, { CP_VIEW, 640 }, { CP_R3, 720 } };
static const unsigned s_set_colors[CP_SETS] = { 0xc9d1dc, 0x3bc9db, 0xffa94d, 0xb197fc };

enum { HERO = 0x3399ff, VILLAIN = 0xd23c3c, PRAETORIAN = 0x9a9aa6, GOLD = 0xe0b85a };

static unsigned mix(unsigned a, unsigned b, float part)
{
    unsigned color = 0;
    int shift;
    for (shift = 16; shift >= 0; shift -= 8) {
        float x = (float)(a >> shift & 255), y = (float)(b >> shift & 255);
        color |= (unsigned)(x + (y - x) * part + 0.5f) << shift;
    }
    return color;
}

static unsigned paint(const Hud *h, unsigned rgb, float alpha)      // alpha 0 to 1
{
    return (unsigned)(alpha * h->alpha + 0.5f) << 24 | (rgb & 0xffffff);
}

static float X(const Hud *h, float x) { return h->ox + (x - 640) * h->s; }
static float Y(const Hud *h, float y) { return h->oy - (720 - y) * h->s; }

static void text(const Hud *h, const char *words, float x, float y, float size, int flags, unsigned color)
{
    h->canvas->text(h->canvas->user, words, x, y, size, flags, color);
}

static void disc(const Hud *h, float x, float y, float radius, unsigned color)
{
    h->canvas->disc(h->canvas->user, x, y, radius, color);
}

static void circle(const Hud *h, float x, float y, float radius, float width, unsigned color)
{
    h->canvas->circle(h->canvas->user, x, y, radius, width, 0, color);
}

static void box(const Hud *h, float x, float y, float w, float height, float corner, unsigned fill, float width, unsigned line)
{
    if (fill >> 24)
        h->canvas->box(h->canvas->user, x, y, w, height, corner, fill);
    if (width > 0)
        h->canvas->frame(h->canvas->user, x, y, w, height, corner, width, line);
}

void cpHudAbbreviation(const char *name, char *letters)
{
    int n = 0, start = 1;
    for (; *name && n < 2; name++) {
        int letter = (*name >= 'a' && *name <= 'z') || (*name >= 'A' && *name <= 'Z') || (*name >= '0' && *name <= '9');
        if (start && letter)
            letters[n++] = *name >= 'a' && *name <= 'z' ? (char)(*name - 32) : *name;
        start = *name == ' ';
    }
    letters[n] = 0;
}

// ---- one round button --------------------------------------------------------------------------

// What the game says about an action: the tray slot it uses, or the power or inspiration it names.
static const CpSlot *known(const Hud *h, const CpAction *action, CpSlot *room)
{
    if (action->tray >= 0)
        return &h->view->slot[action->tray][action->slot - 1];
    memset(room, 0, sizeof(*room));
    if (action->named && h->view->named && h->view->named(h->view->user, action, room))
        return room;
    return NULL;
}

// The picture of an action: the game's own, else the power's letters, else an icon on a colour.
static void face(const Hud *h, const CpAction *action, const CpSlot *slot, float x, float y, float radius, float icon,
                 float line, float alpha)
{
    char letters[4];
    if (slot && slot->filled && slot->picture) {
        disc(h, x, y, radius, paint(h, 0x12151b, alpha));
        h->canvas->picture(h->canvas->user, slot->picture, x, y, radius, (int)(alpha * h->alpha + 0.5f));
        return;
    }
    if (action->tray >= 0 && !(slot && slot->filled)) {     // an empty slot: its number, not a button that shines
        snprintf(letters, sizeof(letters), "%d", action->slot % 10);
        disc(h, x, y, radius, paint(h, 0x12151b, alpha * 0.85f));
        text(h, letters, x, y + radius * 0.32f, radius * 0.9f, 0, paint(h, mix(action->color, 0xffffff, 0.35f), alpha * 0.6f));
        return;
    }
    disc(h, x, y, radius, paint(h, action->color, alpha));
    h->canvas->shade(h->canvas->user, x, y, radius, (int)(alpha * h->alpha + 0.5f));
    if (slot && slot->filled && (action->tray >= 0 || !strcmp(action->icon, "star"))) {
        cpHudAbbreviation(slot->name, letters);
        text(h, letters, x, y + radius * 0.3f, radius * (letters[1] ? 0.85f : 1.05f), CP_SHADOW, paint(h, 0xffffff, alpha));
        return;
    }
    h->canvas->icon(h->canvas->user,
                    action->kind == CP_NATIVE && action->target == CP_LOOK_TOGGLE && h->input && !h->input->look_mode ? "cursor" : action->icon,
                    x, y, icon, line, paint(h, 0xffffff, alpha));
}

static void button(const Hud *h, const CpAction *action, float x, float y, float r, unsigned rim, float rim_width,
                   float alpha, int glow, float icon)
{
    float s = h->s;
    CpSlot room;
    if (glow)
        disc(h, x, y, (r + 7) * s, paint(h, rim, alpha * 0.35f));
    disc(h, x, y + 3 * s, r * s, paint(h, 0, alpha * 0.59f));
    if (action->kind == CP_NOTHING) {
        disc(h, x, y, r * s, paint(h, 0x12151b, alpha));
    } else {
        const CpSlot *slot = known(h, action, &room);
        face(h, action, slot, x, y, r * s, icon * s * (r / (icon == 20 ? 20 : icon == 16 ? 15 : 30)), icon == 20 ? 2.2f : 2.f, alpha);
        if (slot && slot->filled) {
            if (slot->ready < 1000)
                h->canvas->pie(h->canvas->user, x, y, r * s, (1000 - slot->ready) / 1000.f, paint(h, 0x06080c, alpha * 0.74f));
            if (slot->tired)
                disc(h, x, y, r * s, paint(h, 0x5a8ae6, alpha * 0.5f));
            if (slot->active)
                h->canvas->circle(h->canvas->user, x, y, (r + 5) * s, 2 * s, 1, paint(h, 0xffd56b, alpha));
        }
    }
    circle(h, x, y, (r - rim_width / 2) * s, rim_width * s, paint(h, rim, alpha));
}

// The button's own sign: coloured letters for A, B, X, Y, an arrow for the D-pad, a pill for the rest.
static void sign(const Hud *h, int which, float x, float y, float size)
{
    static const struct { int button; unsigned color, letter; } faces[] = {
        { CP_A, 0x2f9e44, 0xffffff }, { CP_B, 0xe03131, 0xffffff }, { CP_X, 0x1c7ed6, 0xffffff }, { CP_Y, 0xf59f00, 0x1a1a1a },
    };
    float g = size * h->s, s = h->s, w;
    const char *label = which == CP_VIEW ? "VIEW" : cpButtonLabel(which);
    int i;
    if (which == CP_DUP || which == CP_DDOWN || which == CP_DLEFT || which == CP_DRIGHT) {
        disc(h, x, y, g / 2, paint(h, 0x1d222b, 1));
        circle(h, x, y, g / 2 - 0.75f * s, 1.5f * s, paint(h, 0x8b95a5, 1));
        h->canvas->icon(h->canvas->user, cpButtonName(which), x, y, g * 0.72f, 3, paint(h, 0xe9edf3, 1));
        return;
    }
    for (i = 0; i < 4; i++) {
        if (faces[i].button != which)
            continue;
        disc(h, x, y, g / 2, paint(h, faces[i].color, 1));
        circle(h, x, y, g / 2 - 0.75f * s, 1.5f * s, paint(h, 0xffffff, 0.35f));
        text(h, label, x, y + g * 0.2f, g * 0.62f, 0, paint(h, faces[i].letter, 1));
        return;
    }
    w = g * (label[2] ? 2.2f : 1.4f);
    box(h, x - w / 2, y - g / 2, w, g, g * 0.3f, paint(h, 0x1d222b, 1), 1.5f * s, paint(h, 0x8b95a5, 1));
    text(h, label, x, y + g * 0.18f, g * 0.55f, 0, paint(h, 0xe9edf3, 1));
}

// ---- the parts ---------------------------------------------------------------------------------

static int flashing(const Hud *h, int which)
{
    return h->input->flash[which] && (int)(h->input->flash[which] - h->input->now) > 0;
}

static void cluster(const Hud *h, int which, float x, float y, char fan, int set)
{
    static const int fans[4][3][2] = {      // of the LT, the RT and the LT + RT icon
        { { -27, 17 }, { 27, 17 }, { 0, 44 } }, { { -27, -17 }, { 27, -17 }, { 0, -44 } },
        { { -17, -27 }, { -17, 27 }, { -44, 0 } }, { { 17, -27 }, { 17, 27 }, { 44, 0 } },
    };
    const int (*offset)[2] = fans[fan == 'D' ? 0 : fan == 'U' ? 1 : fan == 'L' ? 2 : 3];
    const CpLayout *layout = h->layout;
    const CpAction *action = &layout->button[which][layout->swap ? set : 0];
    CpAction pointer;
    int i;

    for (i = 0; i < 3 && layout->petals; i++) {
        int on = set == i + 1;
        button(h, &layout->button[which][i + 1], X(h, x + offset[i][0]), Y(h, y + offset[i][1]),
               20 * (on ? (layout->swap ? 1.06f : 1.22f) : 1), s_set_colors[i + 1], 2, !set ? 0.85f : on ? 1.f : 0.25f, on, 20);
    }
    if (cpInputPointerAction(h->input, which) >= 0) {
        cpActionOf(&pointer, cpInputPointerAction(h->input, which));
        action = &pointer;
    }
    button(h, action, X(h, x), Y(h, y), flashing(h, which) ? 26.4f : 30, set && layout->swap ? s_set_colors[set] : mix(h->theme, 0xffffff, 0.55f),
           3, !layout->swap && set ? 0.42f : 1, 0, 30);
    sign(h, which, X(h, x), Y(h, y + (fan == 'U' ? 28 : -32)), 24);
}

static void trigger(const Hud *h, const char *label, float x, int on, unsigned color)
{
    float s = h->s;
    box(h, X(h, x - 31), Y(h, 624), 62 * s, 34 * s, 12 * s, on ? paint(h, color, 1) : paint(h, 0x0a0d14, 0.85f), 2 * s,
        paint(h, on ? color : mix(color, 0, 0.45f), 1));
    text(h, label, X(h, x), Y(h, 647), 16 * s, 0, paint(h, on ? 0x0b0d12 : color, 1));
}

static void banner(const Hud *h, const char *words, float x, float y, unsigned color)     // y: its upper edge
{
    float s = h->s, w = h->canvas->text_width(h->canvas->user, words, 15 * s) + 28 * s;
    box(h, x - w / 2, y, w, 28 * s, 14 * s, paint(h, 0x08090f, 0.85f), 1 * s, paint(h, color, 1));
    text(h, words, x, y + 19 * s, 15 * s, 0, paint(h, color, 1));
}

static void say(const Hud *h, int set)
{
    const CpInput *in = h->input;
    unsigned color = mix(h->theme, 0xffffff, 0.55f);
    char words[96];
    if (in->hint_until) {
        snprintf(words, sizeof(words), "%s", in->hint);
        color = 0xaab3c2;
    } else if (in->ring >= 0) {
        snprintf(words, sizeof(words), "%s", in->ring_stays ? "A uses, B closes" : "Point, let go to use, B cancels");
        color = GOLD;
    } else if (!set && in->chat) {
        snprintf(words, sizeof(words), "Chat: A sends, B closes, Y opens the keyboard");
        color = 0xe9edf3;
    } else if (!set && in->dialog)
        return;                 // cpHudHelp says it
    else if (!set && cpInputPointer(in)) {
        snprintf(words, sizeof(words), "Cursor: A clicks, X right-clicks, B is Escape");
        color = 0xe9edf3;
    } else if (set) {
        snprintf(words, sizeof(words), "%s set    Menu: places, commands", cpSetLabel(set));
        color = s_set_colors[set];
    } else
        snprintf(words, sizeof(words), "%s: hold LT or RT for more", in->look_mode ? "Mouse look" : "Free cursor");
    banner(h, words, X(h, 640), Y(h, 494), color);
}

// "Long Range Teleport" does not fit into the middle of the ring on one line.
static void shorten(char *words, const char *whole, int most)
{
    snprintf(words, (size_t)most + 1, "%.*s", most, whole);
    if ((int)strlen(whole) > most)
        memcpy(words + most - 2, "..", 3);
}

static void ring(const Hud *h, int which, int slice, const char *below, float x, float y)
{
    const CpCanvas *c = h->canvas;
    const CpAction *slices = h->layout->slice[which], *chosen = slice >= 0 ? &slices[slice] : NULL;
    float s = h->s;
    char words[32];
    int i;

    disc(h, x, y, 176 * s, paint(h, 0x0b0e17, 0.9f));
    circle(h, x, y, 174 * s, 2 * s, paint(h, 0x8a7440, 1));
    disc(h, x, y, 60 * s, paint(h, 0x080a10, 0.6f));
    for (i = 0; i < CP_SLICES; i++) {
        int on = i == slice;
        c->wedge(c->user, x, y, 64 * s, 172 * s, i, 0, on ? paint(h, 0xc9a24a, 0.42f) : paint(h, 0xffffff, 0.035f));
        c->wedge(c->user, x, y, 64 * s, 172 * s, i, 1, on ? paint(h, GOLD, 1) : paint(h, 0xffffff, 0.08f));
    }
    for (i = 0; i < CP_SLICES; i++) {
        int on = i == slice;
        float angle = (i * 45 - 90) * PI / 180, r = 25 * (on ? 1.18f : 1), bx = x + 118 * s * cosf(angle), by = y + 118 * s * sinf(angle);
        CpSlot room;
        const CpSlot *slot = slices[i].kind == CP_NOTHING ? NULL : known(h, &slices[i], &room);
        // A power or an inspiration the hero does not have is there, but faint.
        float alpha = slices[i].named && !(slot && slot->filled) ? 0.4f : 1;
        if (slices[i].kind == CP_NOTHING)
            disc(h, bx, by, r * s, paint(h, 0x12151b, 1));
        else {
            face(h, &slices[i], slot, bx, by, r * s, 24 * s * (on ? 1.18f : 1), 2, alpha);
            if (slot && slot->ready < 1000 && slot->filled)
                c->pie(c->user, bx, by, r * s, (1000 - slot->ready) / 1000.f, paint(h, 0x06080c, 0.74f));
            if (slot && slot->active)
                c->circle(c->user, bx, by, (r + 5) * s, 2 * s, 1, paint(h, 0xffd56b, 1));
        }
        circle(h, bx, by, r * s, (on ? 3 : 2) * s, on ? paint(h, 0xffd56b, 1) : paint(h, 0xffffff, 0.35f));
    }
    text(h, cpRingLabel(which), x, y - 20 * s, 14 * s, 0, paint(h, 0xc9b27a, 1));
    shorten(words, !chosen ? "Point to choose" : chosen->kind == CP_NOTHING ? "Empty" : chosen->label, 18);
    text(h, words, x, y + 6 * s, (strlen(words) > 12 ? 14 : 18) * s, 0, paint(h, 0xffffff, 1));
    text(h, below, x, y + 28 * s, 11 * s, 0, paint(h, 0x9aa5b4, 1));
}

// ---- parts for the button editor ---------------------------------------------------------------

void cpHudSign(const CpCanvas *canvas, int which, float x, float y, float size)
{
    Hud hud = { canvas, NULL, NULL, NULL, size / 24, 0, 0, HERO, 255 };
    sign(&hud, which, x, y, 24);
}

void cpHudAction(const CpCanvas *canvas, const CpView *view, const CpAction *action, float x, float y, float radius)
{
    Hud hud = { canvas, NULL, view, NULL, radius / 30, 0, 0, HERO, 255 };
    CpSlot room;
    const CpSlot *slot = action->kind == CP_NOTHING ? NULL : known(&hud, action, &room);
    disc(&hud, x, y, radius, 0xff12151b);
    if (action->kind != CP_NOTHING)
        face(&hud, action, slot, x, y, radius, radius, 2, action->named && !(slot && slot->filled) ? 0.5f : 1);
    circle(&hud, x, y, radius - radius / 24, radius / 12, 0xff5f6b7c);
}

void cpHudRing(const CpCanvas *canvas, const CpView *view, const CpLayout *layout, int which, int slice, const char *below, float x, float y, float scale)
{
    Hud hud = { canvas, NULL, view, layout, scale, 0, 0, HERO, 255 };
    ring(&hud, which, slice, below, x, y);
}

void cpHudMessage(const CpCanvas *canvas, const char *words, float from_below)
{
    Hud hud = { canvas, NULL, NULL, NULL, canvas->height / 800, 0, 0, HERO, 255 };
    banner(&hud, words, canvas->width / 2, canvas->height - from_below * hud.s, 0xe9edf3);
}

void cpHudHelp(const CpCanvas *canvas, const CpInput *input, float left, float top, float right, float bottom)
{
    Hud hud = { canvas, input, NULL, NULL, fminf(canvas->width / 1280, canvas->height / 720), 0, 0, HERO, 255 };
    const char *words = input->answer == CP_ASKS ? "D-pad or stick: cursor    A: click    Y: yes    B: no"
        : input->answer == CP_CHOICE ? "D-pad or stick: cursor    A: click"
        : input->windows ? "D-pad or stick: cursor    A: click    B: close    LB, RB: scroll    R3: play on"
        : "D-pad or stick: cursor    A: click    B: close    LB, RB: scroll";
    float s = hud.s, half = canvas->text_width(canvas->user, words, 15 * s) / 2 + 18 * s, x = (left + right) / 2, y = bottom + 5 * s;
    if (!input->connected || !input->in_world || !input->dialog || !input->layout.hud || input->chat || input->ring >= 0 || cpInputSet(input))
        return;
    if (input->building && !input->answer && !input->hint_until)
        return;                 // cpHudDraw says it
    if (y + 28 * s > 0.9f * canvas->height)     // the power tray is there
        y = top - 33 * s;
    if (y < 0)
        y = 0.9f * canvas->height - 33 * s;
    banner(&hud, words, fmaxf(half, fminf(canvas->width - half, x)), y, 0xe9edf3);
}

void cpHudDraw(const CpCanvas *canvas, const CpInput *input, const CpView *view)
{
    const CpLayout *layout = &input->layout;
    Hud hud = { canvas, input, view, layout, 0, 0, 0, HERO, 255 }, *h = &hud;
    int set = cpInputSet(input), side, i;
    float half, height;

    if (!input->connected)
        return;
    h->s = fminf(canvas->width / 1280, canvas->height / 720) * layout->scale;
    half = fminf(456 * h->s, canvas->width / 2);
    height = fminf(250 * h->s, canvas->height);
    h->ox = fmaxf(half, fminf(canvas->width - half, canvas->width / 2 + layout->x * canvas->width));
    h->oy = fmaxf(height, fminf(canvas->height, canvas->height + layout->y * canvas->height));
    side = layout->theme == CP_THEME_HERO ? 0 : layout->theme == CP_THEME_VILLAIN ? 1 : view->side;
    h->theme = side == 1 ? VILLAIN : side == 2 ? PRAETORIAN : HERO;
    h->alpha = (int)(layout->opacity * 255 + 0.5f);
    if (!input->in_world) {
        // The list of heroes has the map's name at the lower edge, the creator its name field just above.
        cpHudMessage(canvas, input->answer == CP_ASKS ? "D-pad or stick: cursor    A: click    X: yes    B: no"
                             : input->answer == CP_CHOICE ? "D-pad or stick: cursor    A: click"
                             : input->answer ? "D-pad or stick: cursor    A: click    B: close"
                             : view->hero_list ? "D-pad or stick: cursor    A: click    X: play    Y: keyboard    LB, RB: scroll"
                             : "D-pad or stick: cursor    A: click    X: next    B: back    Y: keyboard    LB, RB: scroll", view->hero_list ? 66 : 28);
        return;
    }
    if (input->dialog && !set && !input->hint_until)
        h->alpha = h->alpha * 2 / 5;        // the window is what counts now
    if (input->building && !set && !input->answer && !input->hint_until) {   // the list of rooms is where the buttons would be
        h->s = fminf(canvas->width / 1280, canvas->height / 720);
        h->alpha = 255;
        if (layout->hud && input->ring < 0)
            banner(h, input->dialog ? "A: choose, place    X: turn it    LB, RB: view    D-pad, stick: cursor    R3: look around    B: back"
                                    : "Right stick: look around    Left stick: move    R3: back to the cursor", canvas->width / 2, 34 * h->s, 0xe9edf3);     // below the frame counter
    } else if (layout->hud) {
        box(h, X(h, 186), Y(h, 468), 908 * h->s, 250 * h->s, 24 * h->s, paint(h, mix(h->theme, 0, 0.86f), 0.59f), 2 * h->s, paint(h, h->theme, 0.84f));
        box(h, X(h, 190), Y(h, 472), 900 * h->s, 242 * h->s, 20 * h->s, 0, 1 * h->s, paint(h, mix(h->theme, 0xffffff, 0.45f), 0.27f));
        for (i = 0; i < (int)(sizeof(s_clusters) / sizeof(s_clusters[0])); i++)
            cluster(h, s_clusters[i].button, (float)s_clusters[i].x, (float)s_clusters[i].y, s_clusters[i].fan, set);
        for (i = 0; i < 3; i++) {
            const CpAction *action = &layout->button[s_small[i].button][set];
            float x = X(h, (float)s_small[i].x);
            button(h, action, x, Y(h, 684), flashing(h, s_small[i].button) ? 13.2f : 15, s_set_colors[set], 2,
                   set && action->kind == CP_NOTHING ? 0.4f : 0.95f, 0, 16);
            sign(h, s_small[i].button, x, Y(h, 707), 14);
        }
        trigger(h, "LT", 498, set & 1, s_set_colors[1]);
        trigger(h, "RT", 782, set & 2, s_set_colors[2]);
        say(h, set);
    }
    if (input->ring >= 0)
        ring(h, input->ring, input->ring_slice, input->ring_stays ? "A uses, B closes" : "let go to use", canvas->width / 2, canvas->height * 0.42f);
}
