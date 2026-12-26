// The D-pad in menus and windows: from one thing to click to the next (cohpad.h). Only the geometry; cohpad_game.c
// collects the places while the game draws and moves the pointer.
#include "cohpad.h"

#include <math.h>
#include <stddef.h>

static int holds(const CpSpot *spot, float x, float y)
{
    return x >= spot->left && x <= spot->right && y >= spot->top && y <= spot->bottom;
}

static int counts(const CpSpot *spot, int group) { return group == CP_ANYWHERE ? spot->group != CP_HIDDEN : spot->group == group; }

static float size(const CpSpot *spot) { return (spot->right - spot->left) * (spot->bottom - spot->top); }

static float most(float a, float b) { return a > b ? a : b; }

// The smallest one, because a small button can lie on a row of a list.
int cpSpotAt(const CpSpot *list, int count, int group, float x, float y)
{
    int i, best = -1;
    for (i = 0; i < count; i++)
        if (counts(&list[i], group) && holds(&list[i], x, y) && (best < 0 || size(&list[i]) < size(&list[best])))
            best = i;
    return best;
}

// Rather straight ahead than to the side. What reaches beside the pointer already does not lie ahead: in a list of
// long rows "left" is not the row above.
int cpSpotNext(const CpSpot *list, int count, int group, const CpSpot *within, float x, float y, int dx, int dy)
{
    int i, best = -1, now = cpSpotAt(list, count, group, x, y);
    float cost = 0;
    for (i = 0; i < count; i++) {
        const CpSpot *spot = &list[i];
        float middle_x = (spot->left + spot->right) / 2, middle_y = (spot->top + spot->bottom) / 2;
        float ahead = dx ? (middle_x - x) * dx : (middle_y - y) * dy, near, aside, price;
        if (i == now || !counts(spot, group) || ahead < 1 || (within && !holds(within, middle_x, middle_y)))
            continue;
        near = dx > 0 ? spot->left - x : dx < 0 ? x - spot->right : dy > 0 ? spot->top - y : y - spot->bottom;
        aside = dx ? most(most(spot->top - y, y - spot->bottom), 0) : most(most(spot->left - x, x - spot->right), 0);
        if (near < 0) {     // the row the button lies on, from the button back to it
            float there_x = x, there_y = y;
            cpSpotPlace(spot, dy, &there_x, &there_y);
            if (now < 0 || !holds(spot, x, y) || size(&list[now]) > size(spot) / 2 || holds(&list[now], there_x, there_y))
                continue;
            near = ahead;
        }
        if (aside > 2 * ahead)
            continue;
        price = near + 3 * aside + 0.1f * fabsf(dx ? middle_y - y : middle_x - x);
        if (best < 0 || price < cost) {
            best = i;
            cost = price;
        }
    }
    return best;
}

// The other end of the column: from the last entry of a menu down to the first, and back.
int cpSpotRound(const CpSpot *list, int count, int group, float x, int dy)
{
    int i, best = -1;
    float cost = 0;
    for (i = 0; i < count; i++) {
        const CpSpot *spot = &list[i];
        float price = (dy > 0 ? spot->top : -spot->bottom) + 3 * most(most(spot->left - x, x - spot->right), 0);
        if (counts(spot, group) && (best < 0 || price < cost)) {
            best = i;
            cost = price;
        }
    }
    return best;
}

int cpSpotFirst(const CpSpot *list, int count, int group)
{
    int i, best = -1;
    for (i = 0; i < count; i++) {
        const CpSpot *spot = &list[i];
        if (!counts(spot, group) || spot->right - spot->left < 24)      // not a tick or a cross in a window's corner
            continue;
        if (best < 0 || spot->top < list[best].top - 10 || (spot->top < list[best].top + 10 && spot->left < list[best].left))
            best = i;
    }
    return best;
}

int cpSpotNearest(const CpSpot *list, int count, int group, const CpSpot *within, float x, float y)
{
    int i, best = -1;
    float cost = 0;
    for (i = 0; i < count; i++) {
        const CpSpot *spot = &list[i];
        float across = most(most(spot->left - x, x - spot->right), 0), down = most(most(spot->top - y, y - spot->bottom), 0), price;
        if (!counts(spot, group) || (within && !holds(within, (spot->left + spot->right) / 2, (spot->top + spot->bottom) / 2)))
            continue;
        // Rather on the same line: beside a list that is gone is another list, above it only the headings.
        price = across + 6 * down + 0.1f * (fabsf((spot->left + spot->right) / 2 - x) + fabsf((spot->top + spot->bottom) / 2 - y));
        if (best < 0 || price < cost) {
            best = i;
            cost = price;
        }
    }
    return best;
}

// The middle of its first line. Up and down a list of long rows the pointer stays in its column.
void cpSpotPlace(const CpSpot *spot, int dy, float *x, float *y)
{
    *y = spot->top + spot->line / 2;
    if (!dy || spot->right - spot->left <= 160)
        *x = (spot->left + spot->right) / 2;
    else if (*x < spot->left + 20)
        *x = spot->left + 20;
    else if (*x > spot->right - 20)
        *x = spot->right - 20;
}
