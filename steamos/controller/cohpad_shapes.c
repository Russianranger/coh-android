// Circles, boxes and icons as pixels (cohpad.h). Everything is worked out from the distance of a
// pixel's middle to the shape, which gives smooth edges at any size.
#include "cohpad.h"

#include <ctype.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#define PI 3.14159265f

static float clamp(float value) { return value < 0 ? 0 : value > 1 ? 1 : value; }

static void put(unsigned char *rgba, int at, float cover)
{
    rgba += at * 4;
    rgba[0] = rgba[1] = rgba[2] = 255;
    rgba[3] = (unsigned char)(clamp(cover) * 255.f + 0.5f);
}

// ---- the icons: the Thor's, lines on a field of 24 x 24 ----------------------------------------

static const char *const s_icons[][2] = {
    { "flare", "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6M12 9.5a2.5 2.5 0 1 0 0 5a2.5 2.5 0 1 0 0-5" },
    { "bolt", "M13 2L5 13.5h6L10 22l9-12.5h-6z" },
    { "flame", "M12 2.5c1.2 3.2 5 5.2 5 10a5 5 0 0 1-10 0c0-2.2 1-3.6 2.2-4.8.2 1.8 1 2.8 2.3 3.1C11 8 11.3 5 12 2.5z" },
    { "snipe", "M12 2v5M12 17v5M2 12h5M17 12h5M12 7.5a4.5 4.5 0 1 0 0 9a4.5 4.5 0 1 0 0-9M12 11v2" },
    { "aim", "M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16M12 8a4 4 0 1 0 0 8a4 4 0 1 0 0-8M12 11.2v1.6" },
    { "rain", "M8 3l-2 5M13 3l-2 5M18 3l-2 5M7 12l-2 5M12 12l-2 5M17 12l-2 5M6 20.5h12" },
    { "orb", "M12 6.5a5.5 5.5 0 1 0 0 11a5.5 5.5 0 1 0 0-11M12 1.5v2.5M12 20v2.5M1.5 12H4M20 12h2.5M4.6 4.6l1.8 1.8M17.6 17.6l1.8 1.8M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8" },
    { "cone", "M3 12h3M6 12l14-7.5M6 12l14 7.5M14 8.5v7M18 6.5v11" },
    { "ring", "M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7" },
    { "sword", "M14.5 4.5L20 4l-.5 5.5L9.5 19.5l-4.5.5.5-4.5zM6 14.5l3.5 3.5M3.5 20.5l2-2" },
    { "burst", "M12 2.5v6M12 15.5v6M2.5 12h6M15.5 12h6M5.3 5.3l4.2 4.2M14.5 14.5l4.2 4.2M5.3 18.7l4.2-4.2M14.5 9.5l4.2-4.2" },
    { "buildup", "M12 21V6M6.5 11.5L12 6l5.5 5.5M5 3h14" },
    { "burn", "M7 20c-2-2-2.5-5 0-8 .5 1.5 1.5 2.5 2.5 2.5C9 10 11 7 13 5c0 3 4 5 4 9 0 3-2 5.5-5 6M5 21.5h14" },
    { "feet", "M8 3.5c1.6 0 2.3 2.2 2.3 4.3S9.4 12 8 12s-2.3-2-2.3-4.2.7-4.3 2.3-4.3zM16 9.5c1.6 0 2.3 2.2 2.3 4.3S17.4 18 16 18s-2.3-2-2.3-4.2.7-4.3 2.3-4.3zM6.5 15h3M14.5 21h3" },
    { "swirl", "M20 12a8 8 0 1 1-2.6-5.9M17.5 2.5v4h4M12 8.5a3.5 3.5 0 1 0 3.5 3.5" },
    { "consume", "M5 7h12v10H5zM17 10h2.5v4H17M8 10v4M11 10v4M14 10v4" },
    { "inferno", "M12 2c2 3.5 6 5.5 6 11a6 6 0 0 1-12 0c0-3 1.5-5 3-6.5 0 2 1 3 2.5 3.5C11 7 11 4.5 12 2zM12 14a2 2 0 1 0 0 4a2 2 0 1 0 0-4" },
    { "hasten", "M12 4.5a7.5 7.5 0 1 0 0 15a7.5 7.5 0 1 0 0-15M12 8v4l3 2M3 5l2.5-2M21 5l-2.5-2" },
    { "aid", "M12 20.5s-7.5-4.6-7.5-10.2A4.2 4.2 0 0 1 12 7.6a4.2 4.2 0 0 1 7.5 2.7c0 5.6-7.5 10.2-7.5 10.2zM12 10v5.5M9.2 12.8h5.6" },
    { "rest", "M4 9h5.5L4 15h5.5M13 4.5h4.5l-4.5 5h4.5M5 20h14" },
    { "shield", "M12 2.5l7.5 3v6.2c0 4.6-3.2 7.9-7.5 9.8-4.3-1.9-7.5-5.2-7.5-9.8V5.5z" },
    { "weave", "M4 5c5 0 4 14 9 14M10 5c5 0 4 14 9 14" },
    { "cj", "M12 3.5v9.5M8 7.5l4-4 4 4M5 20.5c2-3.2 4.3-4.5 7-4.5s5 1.3 7 4.5" },
    { "fist", "M7.5 11V7.2a1.6 1.6 0 0 1 3.2 0V10M10.7 10V6.2a1.6 1.6 0 0 1 3.2 0V10M13.9 10V7.2a1.6 1.6 0 0 1 3.2 0v5.3c0 4.5-2.6 8-6.6 8-3 0-5.3-2.2-5.3-5.6 0-2.4 1.1-3.9 2.3-4.9" },
    { "jump", "M12 3v10M8 7l4-4 4 4M4 20.5h16M7 16.5h10" },
    { "clear", "M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M8.8 8.8l6.4 6.4M15.2 8.8l-6.4 6.4" },
    { "hand", "M8.5 12.5V5.8a1.5 1.5 0 0 1 3 0v5M11.5 10.5V4.5a1.5 1.5 0 0 1 3 0v6M14.5 10.5V6.3a1.5 1.5 0 0 1 3 0v7.5c0 4.2-2.6 7.2-6.3 7.2-2.6 0-4.1-1.4-5.6-3.9L3.9 14a1.5 1.5 0 0 1 2.6-1.5l2 2.7" },
    { "follow", "M4 12h12.5M12 6.5l5.5 5.5-5.5 5.5M20.5 5v14" },
    { "next", "M9 5l7 7-7 7" },
    { "prev", "M15 5l-7 7 7 7" },
    { "near", "M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6" },
    { "assist", "M5 12h7M9 8.5L12.5 12 9 15.5M16.5 5.5a6.5 6.5 0 1 1 0 13" },
    { "autorun", "M5 6l6 6-6 6M12 6l6 6-6 6" },
    { "map", "M3 6.5l6-2.5 6 2.5 6-2.5v13.5l-6 2.5-6-2.5-6 2.5zM9 4v13.5M15 6.5V20" },
    { "wheel", "M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M12 3.5v5M12 15.5v5M3.5 12h5M15.5 12h5" },
    { "sprint", "M13 3.5a1.8 1.8 0 1 0 0 3.6a1.8 1.8 0 1 0 0-3.6M9 21l2.5-5.5L9 12l3.5-4 3 3.5H19M11.5 15.5L15 18v3M5 9.5l3-2" },
    { "speed", "M3 8h9M1.5 12h10.5M3 16h9M14.5 6l5.5 6-5.5 6" },
    { "fly", "M2.5 14c4.5 0 7-3 9.5-8.5 2.5 5.5 5 8.5 9.5 8.5M7 14.5l5 5 5-5" },
    { "sjump", "M6 20c1-6 3-11 6-15 3 4 5 9 6 15M9.5 13h5" },
    { "tele", "M12 2.5v4M12 17.5v4M4.5 7l3 2M16.5 15l3 2M4.5 17l3-2M16.5 9l3-2M12 9.2a2.8 2.8 0 1 0 0 5.6a2.8 2.8 0 1 0 0-5.6" },
    { "portal", "M12 4a8 8 0 1 1-7.4 5M3.5 4v5h5" },
    { "door", "M6 21V3.5h12V21M3 21h18M14 12.5h1" },
    { "base", "M3 11l9-7 9 7M5 10v10.5h14V10M10 20.5v-6h4v6" },
    { "insp", "M12 3c3 4 6.5 7 6.5 11A6.5 6.5 0 0 1 5.5 14C5.5 10 9 7 12 3z" },
    { "pin", "M12 21s-6.5-6.2-6.5-11.2a6.5 6.5 0 0 1 13 0C18.5 14.8 12 21 12 21zM12 7.3a2.4 2.4 0 1 0 0 4.8a2.4 2.4 0 1 0 0-4.8" },
    { "stop", "M8 3.5h8l4.5 4.5v8L16 20.5H8L3.5 16V8zM8 12h8" },
    { "passive", "M12 3.5a8.5 8.5 0 1 0 0 17a8.5 8.5 0 1 0 0-17M6 6l12 12" },
    { "dismiss", "M6 6l12 12M18 6L6 18" },
    { "yes", "M4.5 12.5l5 5L19.5 7" },
    { "star", "M12 2.8l2.7 5.6 6.1.8-4.5 4.2 1.2 6.1L12 16.6l-5.5 2.9 1.2-6.1-4.5-4.2 6.1-.8z" },
    { "hex", "M12 2.5l8.2 4.75v9.5L12 21.5l-8.2-4.75v-9.5zM12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7" },
    { "box", "M3.5 7.5L12 3.5l8.5 4v9L12 20.5l-8.5-4zM3.5 7.5L12 11.5l8.5-4M12 11.5v9" },
    { "scroll", "M7 3.5h10.5A2 2 0 0 1 19.5 5.5v15H9a2 2 0 0 1-2-2zM7 3.5a2 2 0 0 0-2 2v2h2M10 9h6.5M10 13h6.5" },
    { "person", "M12 3.5a4 4 0 1 0 0 8a4 4 0 1 0 0-8M4 21c1-4.2 4.1-6.5 8-6.5s7 2.3 8 6.5" },
    { "badge", "M12 2.5l2.1 3.9 4.4.6-3.2 3 .8 4.3L12 12.2l-4.1 2.1.8-4.3-3.2-3 4.4-.6zM8.5 14.5L7 21.5l5-2.6 5 2.6-1.5-7" },
    { "gear", "M12 8.8a3.2 3.2 0 1 0 0 6.4a3.2 3.2 0 1 0 0-6.4M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1" },
    { "keyboard", "M3.5 6.5h17v11h-17zM7 10h1M10.5 10h1M14 10h1M17 10h.5M7 13.5h1M16.5 13.5h1M10 13.5h4.5" },
    { "look", "M2.5 12c2.4-4.2 5.6-6.3 9.5-6.3s7.1 2.1 9.5 6.3c-2.4 4.2-5.6 6.3-9.5 6.3s-7.1-2.1-9.5-6.3zM12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6" },
    { "cursor", "M6 3.5v15l4-3.6 2.6 5.6 2.3-1.1-2.6-5.5h5.2z" },
    { "DpadUp", "M6.5 14.5l5.5-5.5 5.5 5.5" },
    { "DpadDown", "M6.5 9.5l5.5 5.5 5.5-5.5" },
    { "DpadLeft", "M14.5 6.5L9 12l5.5 5.5" },
    { "DpadRight", "M9.5 6.5L15 12l-5.5 5.5" },
};

const char *cpIconPath(const char *name)
{
    int i, count = (int)(sizeof(s_icons) / sizeof(s_icons[0]));
    for (i = 0; i < count; i++)
        if (!strcmp(s_icons[i][0], name))
            return s_icons[i][1];
    return strcmp(name, "star") ? cpIconPath("star") : "";
}

typedef struct Lines {          // the path as straight pieces
    float *distance;            // of each pixel to the nearest piece
    int side;
    float scale, reach;         // pixels a unit; units beyond which nothing is drawn
    float x, y;
} Lines;

static void line_to(Lines *l, float x, float y)
{
    float x0 = l->x * l->scale, y0 = l->y * l->scale, x1 = x * l->scale, y1 = y * l->scale;
    float dx = x1 - x0, dy = y1 - y0, length = dx * dx + dy * dy, reach = l->reach * l->scale;
    int left = (int)floorf(fminf(x0, x1) - reach), right = (int)ceilf(fmaxf(x0, x1) + reach);
    int top = (int)floorf(fminf(y0, y1) - reach), bottom = (int)ceilf(fmaxf(y0, y1) + reach), px, py;
    for (py = top < 0 ? 0 : top; py < l->side && py <= bottom; py++) {
        for (px = left < 0 ? 0 : left; px < l->side && px <= right; px++) {
            float ax = px + 0.5f - x0, ay = py + 0.5f - y0, t = length > 0 ? clamp((ax * dx + ay * dy) / length) : 0;
            float d = hypotf(ax - t * dx, ay - t * dy), *known = &l->distance[py * l->side + px];
            if (d < *known)
                *known = d;
        }
    }
    l->x = x;
    l->y = y;
}

static void curve_to(Lines *l, float x1, float y1, float x2, float y2, float x3, float y3)
{
    float x0 = l->x, y0 = l->y;
    int i;
    for (i = 1; i <= 12; i++) {
        float t = i / 12.f, u = 1 - t;
        line_to(l, u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3,
                u * u * u * y0 + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y3);
    }
}

// An arc as SVG writes it: two ends, two radii, and which of the four possible ways round.
static void arc_to(Lines *l, float rx, float ry, int large, int sweep, float x, float y)
{
    float hx = (l->x - x) / 2, hy = (l->y - y) / 2, mx = (l->x + x) / 2, my = (l->y + y) / 2;
    float size = hx * hx / (rx * rx) + hy * hy / (ry * ry), way, cx, cy, from, turn;
    int i, count;
    if (l->x == x && l->y == y)
        return;
    if (size > 1) {
        rx *= sqrtf(size);
        ry *= sqrtf(size);
        size = 1;
    }
    way = (large == sweep ? -1.f : 1.f) * sqrtf((1 - size) / size);
    cx = way * rx * hy / ry;
    cy = way * -ry * hx / rx;
    from = atan2f((hy - cy) / ry, (hx - cx) / rx);
    turn = atan2f((-hy - cy) / ry, (-hx - cx) / rx) - from;
    if (sweep && turn < 0)
        turn += 2 * PI;
    if (!sweep && turn > 0)
        turn -= 2 * PI;
    count = (int)ceilf(fabsf(turn) / (PI / 16));
    for (i = 1; i < count; i++)
        line_to(l, mx + cx + rx * cosf(from + turn * i / count), my + cy + ry * sinf(from + turn * i / count));
    line_to(l, x, y);
}

static float number(const char **at)
{
    char text[24];
    int n = 0, dot = 0;
    const char *s = *at;
    while (*s == ' ' || *s == ',')
        s++;
    if (*s == '-' || *s == '+')
        text[n++] = *s++;
    while (n < 23 && (isdigit((unsigned char)*s) || (*s == '.' && !dot))) {     // ".2.2" is two numbers
        dot |= *s == '.';
        text[n++] = *s++;
    }
    text[n] = 0;
    *at = s;
    return (float)atof(text);
}

static int flag(const char **at)
{
    while (**at == ' ' || **at == ',')
        (*at)++;
    return *(*at)++ == '1';
}

static void trace(Lines *l, const char *path)
{
    float start_x = 0, start_y = 0, bend_x = 0, bend_y = 0, v[6];
    char command = 0;
    while (*path) {
        float ox, oy;
        int smooth = strchr("CcSs", command) != NULL && command, relative, i;
        while (*path == ' ' || *path == ',')
            path++;
        if (!*path)
            break;
        if (isalpha((unsigned char)*path))
            command = *path++;
        relative = islower((unsigned char)command);
        ox = relative ? l->x : 0;
        oy = relative ? l->y : 0;
        switch (toupper((unsigned char)command)) {
        case 'M':
            l->x = start_x = ox + number(&path);
            l->y = start_y = oy + number(&path);
            command = relative ? 'l' : 'L';
            break;
        case 'L': v[0] = ox + number(&path); v[1] = oy + number(&path); line_to(l, v[0], v[1]); break;
        case 'H': line_to(l, ox + number(&path), l->y); break;
        case 'V': line_to(l, l->x, oy + number(&path)); break;
        case 'C': case 'S': {
            int first = toupper((unsigned char)command) == 'S' ? 2 : 0;
            if (first) {
                v[0] = smooth ? 2 * l->x - bend_x : l->x;
                v[1] = smooth ? 2 * l->y - bend_y : l->y;
            }
            for (i = first; i < 6; i++)
                v[i] = (i & 1 ? oy : ox) + number(&path);
            bend_x = v[2];
            bend_y = v[3];
            curve_to(l, v[0], v[1], v[2], v[3], v[4], v[5]);
            break;
        }
        case 'A': {
            int large, sweep;
            v[0] = number(&path);
            v[1] = number(&path);
            number(&path);              // the tilt: none of these arcs has one
            large = flag(&path);
            sweep = flag(&path);
            v[2] = ox + number(&path);
            v[3] = oy + number(&path);
            arc_to(l, v[0], v[1], large, sweep, v[2], v[3]);
            break;
        }
        case 'Z': line_to(l, start_x, start_y); break;
        default: return;
        }
    }
}

void cpShapeIcon(unsigned char *rgba, int side, const char *name, float width)
{
    Lines lines = { (float *)malloc(sizeof(float) * side * side), side, side / 24.f, width / 2 + 1, 0, 0 };
    int i;
    if (!lines.distance) {
        memset(rgba, 0, (size_t)side * side * 4);
        return;
    }
    for (i = 0; i < side * side; i++)
        lines.distance[i] = 1e6f;
    trace(&lines, cpIconPath(name));
    for (i = 0; i < side * side; i++)
        put(rgba, i, width / 2 * lines.scale - lines.distance[i] + 0.5f);
    free(lines.distance);
}

// ---- round shapes ------------------------------------------------------------------------------

void cpShapeDisc(unsigned char *rgba, int side)
{
    int x, y;
    for (y = 0; y < side; y++)
        for (x = 0; x < side; x++)
            put(rgba, y * side + x, side / 2.f - hypotf(x + 0.5f - side / 2.f, y + 0.5f - side / 2.f));
}

void cpShapeCircle(unsigned char *rgba, int side, float width, int dashed)
{
    float middle = side / 2.f, radius = middle - 0.5f - width / 2;
    int x, y, count = dashed ? (int)(2 * PI * radius / (dashed * 1.8f) + 0.5f) : 0;
    for (y = 0; y < side; y++) {
        for (x = 0; x < side; x++) {
            float dx = x + 0.5f - middle, dy = y + 0.5f - middle, d = hypotf(dx, dy);
            float cover = width / 2 - fabsf(d - radius) + 0.5f;
            if (count > 0 && cover > 0) {       // a dash and a gap of 0.8 dashes
                float part = (atan2f(dy, dx) / (2 * PI) + 0.5f) * count, from = part - floorf(part) - 0.5f;
                cover = fminf(cover, (0.277f - fabsf(from)) * 2 * PI * radius / count + 0.5f);
            }
            put(rgba, y * side + x, cover);
        }
    }
}

// Over a disc of any colour: lighter above left, the colour itself at 58 %, darker at the rim.
void cpShapeShade(unsigned char *rgba, int side)
{
    float radius = side / 2.f;
    int x, y;
    for (y = 0; y < side; y++) {
        for (x = 0; x < side; x++) {
            float dx = x + 0.5f - radius, dy = y + 0.5f - radius;
            float far = clamp(hypotf(dx + 0.3f * radius, dy + 0.4f * radius) / (1.6f * radius));
            float inside = clamp(radius - hypotf(dx, dy));
            unsigned char *p = rgba + (y * side + x) * 4;
            put(rgba, y * side + x, inside * (far < 0.58f ? 0.3f * (1 - far / 0.58f) : 0.5f * (far - 0.58f) / 0.42f));
            if (far >= 0.58f)
                p[0] = p[1] = p[2] = 0;
        }
    }
}

void cpShapePie(unsigned char *rgba, int side, float part)
{
    float radius = side / 2.f, end = clamp(part) * 2 * PI;
    int x, y;
    for (y = 0; y < side; y++) {
        for (x = 0; x < side; x++) {
            float dx = x + 0.5f - radius, dy = y + 0.5f - radius, d = hypotf(dx, dy), angle = atan2f(dx, -dy), edge;
            if (angle < 0)
                angle += 2 * PI;
            // The distance to the nearer straight edge, positive inside.
            edge = angle < end ? fminf(angle, end - angle) : -fminf(angle - end, 2 * PI - angle);
            put(rgba, y * side + x, part >= 1 ? radius - d : fminf(radius - d, edge * d + 0.5f));
        }
    }
}

void cpShapeWedge(unsigned char *rgba, int side, float inner, int line)
{
    float outer = side / 2.f - 1, half = 21.f * PI / 180;       // 45 degrees, less a gap of 3
    int x, y;
    for (y = 0; y < side; y++) {
        for (x = 0; x < side; x++) {
            float dx = x + 0.5f - side / 2.f, dy = y + 0.5f - side / 2.f, d = hypotf(dx, dy);
            float edge = fminf(fminf(outer - d, d - inner * outer), (half - fabsf(atan2f(dx, -dy))) * d);
            put(rgba, y * side + x, line ? fminf(edge, line - edge) + 0.5f : edge + 0.5f);
        }
    }
}

void cpShapeBox(unsigned char *rgba, int width, int height, float corner, float line)
{
    int x, y;
    for (y = 0; y < height; y++) {
        for (x = 0; x < width; x++) {
            float qx = fabsf(x + 0.5f - width / 2.f) - width / 2.f + corner;
            float qy = fabsf(y + 0.5f - height / 2.f) - height / 2.f + corner;
            float edge = corner - hypotf(fmaxf(qx, 0), fmaxf(qy, 0)) - fminf(fmaxf(qx, qy), 0);      // positive inside
            put(rgba, y * width + x, line > 0 ? fminf(edge, line - edge) + 0.5f : edge + 0.5f);
        }
    }
}
