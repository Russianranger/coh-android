// From buttons and sticks to commands (cohpad.h). The Thor's CpInput, without its key chords: the
// game runs a command at once, so nothing waits for a key, a bind file or the chat line.
//
//  - LT and RT choose the set of actions; every other button runs what the layout has there. The Menu button opens the
//    game's menu, with a trigger the page of places and commands.
//  - A command with "+" (jump) lasts as long as its button; any other runs once.
//  - A ring: press its button, point with the right stick, let go. A short press leaves it open:
//    then A uses the slice, B or the same button closes, the D-pad points too.
//  - The left stick walks. The right stick turns the camera (mouse look) or moves the cursor; the
//    look toggle changes between the two. A window that wants the cursor gets it by itself.
//  - For four seconds after the cursor moved, and while such a window is open, A is a click, X a
//    right click and B Escape when no trigger is held. In such a window B closes it, Y says yes to
//    a question, LB and RB turn the wheel, and the D-pad goes from one thing to click to the next.
//  - A window the player opens to use it by hand (powers, salvage, contacts ...) frees the cursor.
//    The look comes back when it is closed, or at once with the look toggle. The windows a base is
//    built with are of this kind: X turns what is being placed, LB and RB move the view closer.
//  - While the chat line has the keyboard: A sends, B closes, Y opens the keyboard on the screen.
//  - Without a hero in the world (login, list of heroes, creator, level-up) both sticks move the
//    cursor: A clicks, B is Escape, X or Menu is Enter, Y and L3 open the keyboard, LB and RB turn
//    the wheel, the D-pad goes from button to button. A question there: X says yes, B says no.
//  - A question with answers of its own ("Hero" or "Villain") has no yes and no: A clicks one.
#include "cohpad.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#define PRESS 0.35f             // a trigger or a stick counts as pressed from here ...
#define RELEASE 0.20f           // ... until here
#define REST 0.18f              // the right stick's dead zone
#define LOOK_CURVE 1.5f         // slower near the middle
#define CURSOR_CURVE 1.6f
#define CURSOR_SPEED 1.1f       // screen heights a second at full deflection
#define RING_POINT 0.5f

enum { FLASH_MS = 160, TAP_MS = 80, RING_TAP_MS = 350, POINTER_MS = 4000, HINT_MS = 1600,
       AGAIN_FIRST_MS = 400, WHEEL_MS = 40, STEP_MS = 130 };

static int before(unsigned now, unsigned until) { return until && (int)(until - now) > 0; }

static unsigned later(unsigned now, int ms)
{
    unsigned until = now + (unsigned)ms;
    return until ? until : 1;       // 0 means "not set"
}

int cpInputSet(const CpInput *in) { return in->in_world ? (in->held[CP_LT] ? 1 : 0) + (in->held[CP_RT] ? 2 : 0) : 0; }

int cpInputPointer(const CpInput *in)
{
    return in->connected && in->in_world && in->layout.pointer_wake
        && (in->dialog || (before(in->now, in->pointer_until) && !in->look_on));
}

int cpInputPointerAction(const CpInput *in, int button)
{
    if (!in->connected || !in->in_world || cpInputSet(in))
        return -1;
    if (in->chat)
        return button == CP_A ? CP_ENTER : button == CP_B ? CP_CHAT_CLOSE : button == CP_Y ? CP_KEYBOARD : -1;
    if (!cpInputPointer(in))
        return -1;
    switch (button) {
    case CP_A: return CP_MOUSE_LEFT;
    case CP_X: return CP_MOUSE_RIGHT;
    case CP_B: return in->dialog ? CP_CLOSE : CP_ESCAPE;
    case CP_Y: return in->dialog && in->answer == CP_ASKS ? CP_YES : -1;
    case CP_LB: return in->dialog ? CP_WHEEL_UP : -1;
    case CP_RB: return in->dialog ? CP_WHEEL_DOWN : -1;
    case CP_DUP: return in->dialog ? CP_UP : -1;
    case CP_DDOWN: return in->dialog ? CP_DOWN : -1;
    case CP_DLEFT: return in->dialog ? CP_LEFT : -1;
    case CP_DRIGHT: return in->dialog ? CP_RIGHT : -1;
    default: return -1;
    }
}

void cpInputHint(CpInput *in, const char *text)
{
    snprintf(in->hint, sizeof(in->hint), "%s", text);
    in->hint_until = later(in->now, HINT_MS);
}

// ---- what goes out -----------------------------------------------------------------------------

static int is_held_native(int what)
{
    return what == CP_MOUSE_LEFT || what == CP_MOUSE_RIGHT || what == CP_ESCAPE || what == CP_TAB;
}

static int is_step(int what) { return what == CP_UP || what == CP_DOWN || what == CP_LEFT || what == CP_RIGHT; }

static void native(CpInput *in, int button, int what)
{
    if (what == CP_LOOK_TOGGLE) {
        in->look_mode = !in->look_mode;
        cpInputHint(in, in->look_mode ? "Mouse look" : "Free cursor");
        return;
    }
    in->out.native(in->out.user, what, 1);
    if (is_held_native(what))
        in->native_of[button] = what + 1;
    if (what == CP_WHEEL_UP || what == CP_WHEEL_DOWN || is_step(what)) {
        in->again = button + 1;
        in->again_what = what;
        in->again_next = later(in->now, AGAIN_FIRST_MS);
    }
}

static void end_tap(CpInput *in)
{
    if (in->tap.kind == CP_COMMAND)
        in->out.command(in->out.user, in->tap.command, 0);
    else if (in->tap.kind == CP_NATIVE)
        in->out.native(in->out.user, in->tap.target, 0);
    in->tap.kind = CP_NOTHING;
}

static void end_button(CpInput *in, int button)
{
    if (in->command_of[button])
        in->out.command(in->out.user, in->layout.button[button][in->command_of[button] - 1].command, 0);
    if (in->native_of[button])
        in->out.native(in->out.user, in->native_of[button] - 1, 0);
    in->command_of[button] = in->native_of[button] = 0;
    if (in->again == button + 1)
        in->again = 0;
}

static void walk(CpInput *in, float x, float y)
{
    static const char *const names[4] = { "+forward", "+backward", "+left", "+right" };
    const float want[4] = { -y, y, -x, x };
    int i;
    for (i = 0; i < 4; i++) {
        int on = want[i] >= (in->walking[i] ? RELEASE : PRESS);
        if (on == in->walking[i])
            continue;
        in->walking[i] = on;
        in->out.command(in->out.user, names[i], on);
    }
}

static void let_go(CpInput *in)
{
    int i;
    end_tap(in);
    for (i = 0; i < CP_BUTTONS; i++)
        end_button(in, i);
    walk(in, 0, 0);
    in->ring = -1;
    in->look_on = 0;
    in->yaw = in->pitch = 0;
}

// ---- rings -------------------------------------------------------------------------------------

static void use_slice(CpInput *in, int slice)
{
    const CpAction *action = &in->layout.slice[in->ring][slice];
    in->ring = -1;
    if (action->kind == CP_NOTHING) {
        cpInputHint(in, "That slice is empty");
        return;
    }
    end_tap(in);
    if (action->kind == CP_COMMAND)
        in->out.command(in->out.user, action->command, 1);
    else if (action->target == CP_LOOK_TOGGLE || !is_held_native(action->target)) {
        native(in, 0, action->target);
        return;
    } else
        in->out.native(in->out.user, action->target, 1);
    if (action->kind == CP_NATIVE || action->hold) {
        in->tap = *action;
        in->tap_until = later(in->now, TAP_MS);
    }
}

static void ring_button(CpInput *in, int button)
{
    int slice = button == CP_DUP ? 0 : button == CP_DRIGHT ? 2 : button == CP_DDOWN ? 4 : button == CP_DLEFT ? 6 : -1;
    if (button == CP_A && in->ring_slice >= 0)
        use_slice(in, in->ring_slice);
    else if (button == CP_A || button == CP_B || (button == in->ring_opener && in->ring_stays))
        in->ring = -1;
    else if (in->ring_stays && slice >= 0)
        in->ring_slice = slice;
}

static void ring_let_go(CpInput *in)
{
    if (in->ring_stays)
        return;
    if (in->ring_slice >= 0)
        use_slice(in, in->ring_slice);
    else if (in->now - in->ring_since < RING_TAP_MS)
        in->ring_stays = 1;
    else
        in->ring = -1;
}

// ---- buttons -----------------------------------------------------------------------------------

static void menu_button(CpInput *in, int button)
{
    if (in->answer == CP_CHOICE && (button == CP_B || button == CP_X || button == CP_START))
        return;
    switch (button) {
    case CP_A: native(in, button, CP_MOUSE_LEFT); break;
    case CP_B: native(in, button, in->answer ? CP_CLOSE : CP_ESCAPE); break;
    case CP_X: case CP_START: native(in, button, in->answer ? CP_YES : CP_ENTER); break;
    case CP_Y: case CP_L3: native(in, button, CP_KEYBOARD); break;
    case CP_LB: native(in, button, CP_WHEEL_UP); break;
    case CP_RB: native(in, button, CP_WHEEL_DOWN); break;
    case CP_DUP: native(in, button, CP_UP); break;
    case CP_DDOWN: native(in, button, CP_DOWN); break;
    case CP_DLEFT: native(in, button, CP_LEFT); break;
    case CP_DRIGHT: native(in, button, CP_RIGHT); break;
    default: break;
    }
}

static void press(CpInput *in, int button)
{
    int set = cpInputSet(in);
    const CpAction *action;
    char text[80];

    in->flash[button] = later(in->now, FLASH_MS);
    if (button == CP_LT || button == CP_RT)
        return;
    if (!in->in_world) {
        menu_button(in, button);
        return;
    }
    if (button == CP_START) {
        in->ring = -1;
        native(in, button, set ? CP_PLACES : CP_MENU);
        return;
    }
    if (in->ring >= 0) {
        ring_button(in, button);
        return;
    }
    if (cpInputPointerAction(in, button) >= 0) {
        native(in, button, cpInputPointerAction(in, button));
        return;
    }
    action = &in->layout.button[button][set];
    switch (action->kind) {
    case CP_NOTHING:
        snprintf(text, sizeof(text), "Nothing on %s%s%s yet (Menu: Controller Buttons)", set ? cpSetLabel(set) : "", set ? " + " : "", cpButtonLabel(button));
        cpInputHint(in, text);
        break;
    case CP_RING:
        in->ring = action->target;
        in->ring_opener = button;
        in->ring_slice = -1;
        in->ring_stays = !in->layout.hold;
        in->ring_since = in->now;
        break;
    case CP_NATIVE:
        native(in, button, action->target);
        break;
    case CP_COMMAND:
        in->out.command(in->out.user, action->command, 1);
        if (action->hold)
            in->command_of[button] = set + 1;
        break;
    }
}

static void release(CpInput *in, int button)
{
    end_button(in, button);
    if (in->ring >= 0 && button == in->ring_opener)
        ring_let_go(in);
}

// ---- sticks ------------------------------------------------------------------------------------

// The stick beyond its dead zone, 0 to 1 again, slower near the middle.
static void bend(float *x, float *y, float curve)
{
    float size = sqrtf(*x * *x + *y * *y), part;
    if (!(size > REST)) {
        *x = *y = 0;
        return;
    }
    part = powf(((size < 1.f ? size : 1.f) - REST) / (1.f - REST), curve) / size;
    *x *= part;
    *y *= part;
}

static void move_cursor(CpInput *in, float x, float y, int height, float seconds)
{
    bend(&x, &y, CURSOR_CURVE);
    if (!x && !y)
        return;
    in->pointer_until = later(in->now, POINTER_MS);
    in->out.cursor(in->out.user, x * CURSOR_SPEED * height * seconds, y * CURSOR_SPEED * height * seconds);
}

static void sticks(CpInput *in, const CpPad *pad, const CpWorld *world, float seconds)
{
    float x = pad->rx, y = pad->ry;

    in->yaw = in->pitch = 0;
    if (!in->in_world) {
        int left = pad->lx * pad->lx + pad->ly * pad->ly > x * x + y * y;
        move_cursor(in, left ? pad->lx : x, left ? pad->ly : y, world->height, seconds);
        return;
    }
    walk(in, pad->lx, pad->ly);
    if (in->ring >= 0) {
        in->stick_busy = 1;
        if (x * x + y * y > RING_POINT * RING_POINT)
            in->ring_slice = (int)floorf((atan2f(y, x) * 57.29578f + 90.f + 360.f + 22.5f) / 45.f) % CP_SLICES;
        return;
    }
    if (in->stick_busy && x * x + y * y > REST * REST)
        return;
    in->stick_busy = 0;
    if (in->look_on) {
        bend(&x, &y, LOOK_CURVE);
        in->yaw = x * in->layout.look_speed;
        in->pitch = y * in->layout.look_speed * 0.6f;
        return;
    }
    move_cursor(in, x, y, world->height, seconds);
}

// ---- every frame -------------------------------------------------------------------------------

void cpInputStart(CpInput *in, const CpOutput *output)
{
    memset(in, 0, sizeof(*in));
    in->out = *output;
    in->ring = -1;
    cpLayoutDefault(&in->layout);
    in->look_mode = in->layout.look;
}

void cpInputWait(CpInput *in, const CpPad *pad)
{
    int i;
    let_go(in);
    for (i = 0; i < CP_BUTTONS; i++)
        in->held[i] = pad->connected && i != CP_LT && i != CP_RT && (pad->buttons & 1u << i);
}

void cpInputLayout(CpInput *in, const CpLayout *layout)
{
    let_go(in);
    if (layout != &in->layout)
        in->layout = *layout;
    in->look_mode = in->layout.look;
    in->look_back = 0;
}

void cpInputFrame(CpInput *in, const CpPad *pad, const CpWorld *world, unsigned now, float seconds)
{
    static const int order[CP_BUTTONS] = {      // the triggers first: they say what the others mean
        CP_LT, CP_RT, CP_START, CP_A, CP_B, CP_X, CP_Y, CP_DUP, CP_DLEFT, CP_DRIGHT, CP_DDOWN, CP_LB, CP_RB, CP_L3, CP_R3, CP_VIEW
    };
    int i;

    in->now = now;
    in->chat = world->chat;
    in->building = world->building && world->in_world;
    in->answer = world->answer;
    if (!before(now, in->hint_until))
        in->hint_until = 0;
    if (in->connected != !!pad->connected || in->in_world != !!world->in_world) {
        in->connected = !!pad->connected;
        in->in_world = !!world->in_world;
        // A button that is down while the world changes means nothing in the new one: it counts again
        // when it was let go.
        cpInputWait(in, pad);
        in->pointer_until = in->hint_until = 0;
    }
    if (!in->connected)
        return;
    if (world->windows > in->windows && in->look_mode) {
        in->look_mode = 0;
        in->look_back = 1;
    } else if (!world->windows && in->look_back) {
        in->look_mode = 1;
        in->look_back = 0;
    }
    in->windows = world->windows;
    in->dialog = world->dialog || (in->windows && !in->look_mode);
    if (in->tap.kind != CP_NOTHING && !before(now, in->tap_until))
        end_tap(in);
    for (i = 0; i < CP_BUTTONS; i++) {
        int button = order[i], down;
        if (button == CP_LT || button == CP_RT)
            down = (button == CP_LT ? pad->lt : pad->rt) >= (in->held[button] ? RELEASE : PRESS);
        else
            down = !!(pad->buttons & 1u << button);
        if (down == in->held[button])
            continue;
        in->held[button] = down;
        if (down)
            press(in, button);
        else
            release(in, button);
    }
    if (in->again && in->held[in->again - 1] && !before(now, in->again_next)) {
        in->out.native(in->out.user, in->again_what, 1);
        in->again_next = later(now, is_step(in->again_what) ? STEP_MS : WHEEL_MS);
    }
    in->look_on = in->in_world && in->look_mode && !in->dialog && !in->chat;
    sticks(in, pad, world, seconds > 0.1f ? 0.1f : seconds > 0 ? seconds : 0);
}
