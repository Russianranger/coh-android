// The game's side of the controller layer (cohpad.h): it reads the controller, runs the commands,
// reads the hero's powers and draws with the game's own sprites. steamos/patches/0005 calls it from
// inpUpdate, once a frame; from serve_menus, to draw; from UI/uiTray.c, for the state of a slot; from
// mouseCollision and the scroll bars, which say what there is to click and to scroll; and from the
// "Next" and "Back" buttons of the full-screen menus.
//
// The controller comes through XInput, which Wine offers for every controller SDL knows. On a Deck
// that is the virtual one Steam makes for a game that was started from Steam; without Steam the
// Deck's own controls are a mouse and a few keys, and none of this shows.
//
// Environment, set by the launcher (coh/client.py):
//   COH_PAD=0            no controller layer
//   COH_PAD_DIR          the folder of the layout files (as the Thor's: consoleport.json for all
//                        heroes, consoleport-hero-ID.json for one). A changed file is taken at once;
//                        the button editor writes them
//   COH_KEYBOARD_FILE    made when the player wants to type: the launcher opens Steam's keyboard
//   COH_PAD_ALONE=1      Gaming Mode: no other window is there to have the player
//   COH_PAD_TRACE        for tests: the log says where the controller's pointer is
#include <utilitieslib/utils/wininclude.h>
#include <utilitieslib/utils/timing.h>
#include <utilitieslib/utils/utils.h>

#include "UI/uiBaseInput.h"
#include "UI/uiTray.h"
#include "UI/uiChat.h"
#include "UI/uiContactDialog.h"
#include "UI/uiContextMenu.h"
#include "UI/uiCursor.h"
#include "UI/uiDialog.h"
#include "UI/uiFocus.h"
#include "UI/uiGame.h"
#include "UI/uiMapSelect.h"
#include "UI/uiStore.h"
#include "UI/uiUtilMenu.h"
#include "UI/uiWindows.h"
#include "UI/sprite/sprite_base.h"
#include "UI/sprite/sprite_font.h"
#include "UI/sprite/sprite_text.h"
#include "bases/baseedit.h"
#include "bases/bases.h"
#include "cmdparse/cmdgame.h"
#include "entity/character_base.h"
#include "entity/entPlayer.h"
#include "entity/entity.h"
#include "entity/entVarUpdate.h"
#include "gameComm/wdwbase.h"
#include "graphics/gfxLoadScreens.h"
#include "graphics/textureatlas.h"
#include "graphics/ttFontUtil.h"
#include "player/player.h"
#include "player/playerState.h"
#include "win/input.h"
#include "win/win_init.h"

#include "pad/cohpad.h"
#include "pad/cohpad_game.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef snprintf        // the game's own takes only arrays, and ends the game when a text is too long

// ---- the controller ----------------------------------------------------------------------------

typedef struct XPad { WORD buttons; BYTE lt, rt; SHORT lx, ly, rx, ry; } XPad;
typedef struct XState { DWORD packet; XPad pad; } XState;
typedef DWORD (WINAPI *XGetState)(DWORD, XState *);

static struct {
    CRITICAL_SECTION lock;
    XGetState read;
    int running;
    XPad now;
    int connected;              // the slot + 1
    unsigned went_down;         // XInput buttons pressed since the game looked last: at a low frame rate a
                                // short press would otherwise fall between two frames
} s_reader;

static int in_use(const XPad *pad)
{
    return pad->buttons || pad->lt > 60 || pad->rt > 60 || abs(pad->lx) > 14000 || abs(pad->ly) > 14000
        || abs(pad->rx) > 14000 || abs(pad->ry) > 14000;
}

// A thread of its own, 250 times a second: a controller that comes or goes must not stop the game. Of several the one
// somebody uses counts: a Deck in its dock has its own and the one on the sofa.
static unsigned WINAPI reader(void *unused)
{
    int slot = 0, other = 0, round = 0, wait = 0;
    DWORD used = 0, empty[4] = { 0 };       // when somebody used it, and when a place was found empty
    XState state, second;
    (void)unused;
    for (;;) {
        DWORD now = GetTickCount();
        memset(&state, 0, sizeof(state));
        if (s_reader.read(slot, &state) == ERROR_SUCCESS) {
            if (in_use(&state.pad))
                used = now;
            else if (now - used > 100 && ++round % 2 == 0) {
                other = (other + 1) % 4;
                memset(&second, 0, sizeof(second));
                if (other != slot && now - empty[other] > 1000) {
                    if (s_reader.read(other, &second) != ERROR_SUCCESS)
                        empty[other] = now;
                    else if (in_use(&second.pad)) {
                        slot = other;
                        state = second;
                        used = now;
                    }
                }
            }
            EnterCriticalSection(&s_reader.lock);
            s_reader.went_down |= state.pad.buttons & ~s_reader.now.buttons;
            s_reader.now = state.pad;
            s_reader.connected = slot + 1;
            LeaveCriticalSection(&s_reader.lock);
            Sleep(4);
            continue;
        }
        if (s_reader.connected) {
            EnterCriticalSection(&s_reader.lock);
            memset(&s_reader.now, 0, sizeof(s_reader.now));
            s_reader.connected = s_reader.went_down = 0;
            LeaveCriticalSection(&s_reader.lock);
        }
        slot = (slot + 1) % 4;
        wait = slot ? 0 : 1000;     // all four places are empty: look again in a second
        Sleep(wait);
    }
    return 0;
}

static void start_reader(void)
{
    static const char *const libraries[] = { "xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll" };
    HMODULE library = NULL;
    HANDLE thread;
    int i;
    for (i = 0; i < 3 && !library; i++)
        library = LoadLibraryA(libraries[i]);
    s_reader.read = library ? (XGetState)(void *)GetProcAddress(library, "XInputGetState") : NULL;
    if (!s_reader.read) {
        printf("COH_PAD_V1 no XInput on this system\n");
        return;
    }
    InitializeCriticalSection(&s_reader.lock);
    printf("COH_PAD_V1 no controller yet\n");
    thread = CreateThread(NULL, 0, reader, NULL, 0, NULL);
    s_reader.running = thread != NULL;
    if (thread)
        CloseHandle(thread);
}

static void look_at_pad(CpPad *pad)
{
    static const struct { WORD bit; int button; } bits[] = {
        { 0x0001, CP_DUP }, { 0x0002, CP_DDOWN }, { 0x0004, CP_DLEFT }, { 0x0008, CP_DRIGHT }, { 0x0010, CP_START },
        { 0x0020, CP_VIEW }, { 0x0040, CP_L3 }, { 0x0080, CP_R3 }, { 0x0100, CP_LB }, { 0x0200, CP_RB },
        { 0x1000, CP_A }, { 0x2000, CP_B }, { 0x4000, CP_X }, { 0x8000, CP_Y },
    };
    XPad raw;
    unsigned buttons;
    int i;
    memset(pad, 0, sizeof(*pad));
    if (!s_reader.running)
        return;
    EnterCriticalSection(&s_reader.lock);
    raw = s_reader.now;
    buttons = raw.buttons | s_reader.went_down;
    s_reader.went_down = 0;
    pad->connected = s_reader.connected;
    LeaveCriticalSection(&s_reader.lock);
    for (i = 0; i < (int)(sizeof(bits) / sizeof(bits[0])); i++)
        if (buttons & bits[i].bit)
            pad->buttons |= 1u << bits[i].button;
    pad->lx = fmaxf(raw.lx / 32767.f, -1);
    pad->ly = fmaxf(-raw.ly / 32767.f, -1);     // XInput counts up as positive
    pad->rx = fmaxf(raw.rx / 32767.f, -1);
    pad->ry = fmaxf(-raw.ry / 32767.f, -1);
    pad->lt = raw.lt / 255.f;
    pad->rt = raw.rt / 255.f;
}

// ---- what the layer asks for -------------------------------------------------------------------

static CpInput s_input;
static CpView s_view;
static CpEdit s_edit;
// The pointer as long as the controller is the last thing that was used: a place the game keeps and draws itself
// (UI/uiCursor.c). Under Wayland and gamescope only the compositor moves the system's pointer.
static struct {
    int on;
    int steps;                  // the D-pad put it there, not a stick
    int mouse;                  // a mouse or the trackpad has been used since the list of heroes appeared
    float x, y;
} s_pointer;
static int s_trace;                     // COH_PAD_TRACE
static unsigned s_chat_due;             // since when the chat line is wanted; 0: it is not
static int s_turn;                      // X or B in a full-screen menu: 1 the next page, -1 the one before; 0 when it was turned

static void run(void *user, const char *command, int down)
{
    char text[80];
    int x, y;
    (void)user;
    snprintf(text, sizeof(text), "%s", command);
    if (!down)
        text[0] = '-';                  // "+up" ends with "-up", as when its key is let go
    inpMousePos(&x, &y);
    cmdSetTimeStamp(timeGetTime());
    cmdParseEx(text, x, y);
}

// A key twice: for the game's own keys (DirectInput), and as a message of Windows for its text fields.
static void send_key(int key, WORD windows_key, int down)
{
    INPUT input;
    inpPadKey(key, down);
    memset(&input, 0, sizeof(input));
    input.type = INPUT_KEYBOARD;
    input.ki.wVk = windows_key;
    input.ki.wScan = (WORD)(key & 0x7f);
    input.ki.dwFlags = (down ? 0 : KEYEVENTF_KEYUP) | (key & 0x80 ? KEYEVENTF_EXTENDEDKEY : 0);
    SendInput(1, &input, sizeof(input));
}

static void want_keyboard(void)
{
    static DWORD last;
    const char *path = getenv("COH_KEYBOARD_FILE");
    HANDLE file;
    if (last && COHPAD_SINCE(last) < 1500)
        return;                 // it is on its way
    last = COHPAD_NOW();
    printf("COH_PAD_V1 keyboard wanted\n");
    if (!path || !path[0])
        return;
    file = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file != INVALID_HANDLE_VALUE)
        CloseHandle(file);
}

int cohPadPointer(int *x, int *y)
{
    int width = 1, height = 1;
    if (!s_pointer.on)
        return 0;
    if (s_edit.open)            // the editor has no use for it: into the corner, where nothing of it is seen
        windowClientSize(&width, &height);
    if (x)
        *x = s_edit.open ? width - 1 : (int)s_pointer.x;
    if (y)
        *y = s_edit.open ? height - 1 : (int)s_pointer.y;
    return 1;
}

void cohPadPointerOff(void)
{
    s_pointer.on = 0;
    s_pointer.mouse = 1;
}

static void place_pointer(float x, float y)
{
    int width = 1, height = 1;
    windowClientSize(&width, &height);
    s_pointer.x = x < 0 ? 0 : x > width - 1 ? width - 1 : x;
    s_pointer.y = y < 0 ? 0 : y > height - 1 ? height - 1 : y;
}

static void take_pointer(void);

static void move_cursor(void *user, float dx, float dy)
{
    int x, y, new_x, new_y;
    (void)user;
    take_pointer();
    cohPadPointer(&x, &y);
    place_pointer(s_pointer.x + dx, s_pointer.y + dy);
    cohPadPointer(&new_x, &new_y);
    s_pointer.steps = 0;
    if (new_x != x || new_y != y)
        inpPadMouseMoved(new_x - x, new_y - y);
}

// Everything to click that the game drew in the last frame, and in this one so far; and the places the wheel scrolls.
enum { SPOTS = 1024, AREAS = 32, FIELDS = 64 };
typedef struct Area { CpSpot box; int up, down, sideways; } Area;   // up, down: there is more that way; or left and right
typedef struct Drawn {
    CpSpot spot[SPOTS];
    Area area[AREAS];
    CpSpot field[FIELDS];       // text fields
    int spots, areas, fields;
    int next;                   // the "Next" button of a full-screen menu is the spot before this one; 0: there is none
    const void *link;
} Drawn;
static struct { Drawn frame[2]; int now, group; } s_drawn;

void cohPadSpotsOf(int group) { s_drawn.group = group; }

// From what the game asks its mouse for to pixels, as scaled_point_cbox_clsn has it. 0: not on the screen.
static int in_pixels(CpSpot *spot, float left, float top, float right, float bottom)
{
    float across = 1, down = 1, x = 0, y = 0;
    int width, height;
    if (shell_menu())
        calc_scrn_scaling_with_offset(&across, &down, &x, &y);
    spot->left = left * across + x;
    spot->right = right * across + x;
    spot->top = top * down + y;
    spot->bottom = bottom * down + y;
    spot->line = spot->bottom - spot->top;
    spot->group = s_drawn.group == COHPAD_WINDOWS ? gCurrentWindefIndex : s_drawn.group;
    windowClientSize(&width, &height);
    return spot->right > 0 && spot->bottom > 0 && spot->left < width && spot->top < height;
}

void cohPadSpot(const void *link, float left, float top, float right, float bottom)
{
    Drawn *drawn = &s_drawn.frame[s_drawn.now];
    CpSpot spot, *last = drawn->spots ? &drawn->spot[drawn->spots - 1] : NULL;
    int width, height;
    if (!s_input.connected || !(s_input.dialog || !s_input.in_world) || drawn->spots == SPOTS || !in_pixels(&spot, left, top, right, bottom))
        return;
    windowClientSize(&width, &height);
    // Not the frame of a window (a costume's picture is 135 x 260 of 1280 x 800, an open story in the Architect's list
    // 730 x 188), nothing too small to be meant, nothing that is scrolled out of sight.
    if (spot.right - spot.left < 6 || spot.line < 6 || spot.right - spot.left > 0.7f * width || spot.line > 0.4f * height
        || (spot.right - spot.left) * spot.line > (spot.group == WDW_DIALOG ? 0.3f : spot.group == WDW_MISSIONSEARCH ? 0.2f : 0.06f) * width * height     // a choice of two pages
        || spot.left < -4 || spot.top < -4 || spot.right > width + 4 || spot.bottom > height + 4
        || outside_scissor((spot.left + spot.right) / 2, (spot.top + spot.bottom) / 2))
        return;
    if (link && last && drawn->link == link && last->group == spot.group) {     // the next word of a link, or its next line
        last->left = fminf(last->left, spot.left);
        last->right = fmaxf(last->right, spot.right);
        last->bottom = fmaxf(last->bottom, spot.bottom);
        return;
    }
    drawn->link = link;
    drawn->spot[drawn->spots++] = spot;
}

// A text field takes its click only in itself: the box and the heading around it are no stops of their own.
void cohPadField(float left, float top, float right, float bottom)
{
    Drawn *drawn = &s_drawn.frame[s_drawn.now];
    int before = drawn->spots, i;
    const CpSpot *field;
    if (s_input.connected && drawn->fields < FIELDS && in_pixels(&drawn->field[drawn->fields], left, top, right, bottom))
        drawn->fields++;
    cohPadSpot(NULL, left, top, right, bottom);
    if (drawn->spots == before)
        return;
    field = &drawn->spot[before];
    for (i = before - 1; i >= 0 && i >= before - 8; i--) {
        CpSpot *spot = &drawn->spot[i];
        if (spot->group == field->group && spot->left <= field->left + 2 && spot->top <= field->top + 2 && spot->right >= field->right - 2
            && spot->bottom >= field->bottom - 2)
            spot->group = CP_HIDDEN;
    }
}

void cohPadScrolls(float left, float top, float right, float bottom, int up, int down, int sideways)
{
    Drawn *drawn = &s_drawn.frame[s_drawn.now];
    if (!s_input.connected || drawn->areas == AREAS || !in_pixels(&drawn->area[drawn->areas].box, left, top, right, bottom))
        return;
    drawn->area[drawn->areas].sideways = sideways;
    drawn->area[drawn->areas].up = up;
    drawn->area[drawn->areas++].down = down;
}

// ---- typing ------------------------------------------------------------------------------------

// The keyboard comes up by itself when the controller clicks into a text field, and when a question has one. `since`: the
// click, until it has had its effect.
static struct { int before, in_field, asked; unsigned since; } s_typing;

static int typing(void) { return !uiNoOneHasFocus() && uiFocusIsEditable(); }

static void typing_click(int down)
{
    const Drawn *drawn = &s_drawn.frame[s_drawn.now ^ 1];
    int i;
    if (!down) {
        s_typing.since = COHPAD_NOW();
        return;
    }
    s_typing.before = typing();
    s_typing.in_field = 0;
    for (i = 0; i < drawn->fields; i++)
        s_typing.in_field |= s_pointer.x >= drawn->field[i].left && s_pointer.x <= drawn->field[i].right
            && s_pointer.y >= drawn->field[i].top && s_pointer.y <= drawn->field[i].bottom;
}

static void look_at_typing(int in_question)
{
    int now = typing();
    if (s_typing.since && COHPAD_SINCE(s_typing.since) > 100) {
        s_typing.since = 0;
        if (now && (s_typing.in_field || !s_typing.before))
            want_keyboard();
    } else if (now && in_question && !s_typing.asked && s_pointer.on)
        want_keyboard();
    s_typing.asked = now && in_question;
}

// ---- the window in front -----------------------------------------------------------------------

static void close_map(void) { mapSelectClose(); }

static void no_close(void) { }      // the game waits for an answer there

// Out of the base editor, as its own "Exit" does it; but what is stuck to the pointer is put away first.
static void leave_editor(void)
{
    const BaseEditState *stuck = &baseEdit_state;
    int carries = stuck->surface_dragging || stuck->detail_dragging || stuck->room_dragging || stuck->door_dragging
        || stuck->plot_dragging || stuck->room_moving;
    baseedit_CancelDrags();
    if (carries)
        return;
    baseedit_CancelSelects();
    baseedit_SetCamDistAngle(10.f, 5 * 3.14159265f / 180);
    baseEditToggle(kBaseEdit_None);
}

// Windows that want the cursor as long as they are open, and those the player opens to use them by hand.
static const struct { short window, by_hand; void (*close)(void); } s_windows[] = {
    { WDW_CONTACT_DIALOG, 0, cd_exit }, { WDW_STORE, 0, storeClose }, { WDW_MAP_SELECT, 0, close_map }, { WDW_QUIT, 0 }, { WDW_OPTIONS, 0 },
    { WDW_AUCTION, 0 }, { WDW_AMOUNTSLIDER, 0 }, { WDW_TURNSTILE_DIALOG, 0, no_close }, { WDW_TRADE, 0, no_close },
    { WDW_REWARD_CHOICE, 0, no_close }, { WDW_DEATH, 0, no_close },
    { WDW_POWERLIST, 1 }, { WDW_ENHANCEMENT, 1 }, { WDW_SALVAGE, 1 }, { WDW_STOREDSALVAGE, 1 }, { WDW_RECIPEINVENTORY, 1 },
    { WDW_SALVAGE_OPEN, 1 }, { WDW_CONVERT_ENHANCEMENT, 1 }, { WDW_INCARNATE, 1 }, { WDW_CONTACT, 1 }, { WDW_CONTACT_FINDER, 1 },
    { WDW_MISSION, 1 }, { WDW_MISSION_SUMMARY, 1 }, { WDW_CLUE, 1 }, { WDW_BADGES, 1 }, { WDW_INFO, 1 }, { WDW_PLAQUE, 1 }, { WDW_HELP, 1 },
    { WDW_POP_HELP_TEXT, 1 }, { WDW_TITLE_SELECT, 1 }, { WDW_COSTUME_SELECT, 1 }, { WDW_CHAT_OPTIONS, 1 }, { WDW_COLORPICKER, 1 },
    { WDW_CHANNEL_SEARCH, 1 }, { WDW_FRIENDS, 1 }, { WDW_LFG, 1 }, { WDW_TURNSTILE, 1 }, { WDW_SUPERGROUP, 1 }, { WDW_SUPERGROUP_LIST, 1 },
    { WDW_EMAIL, 1 }, { WDW_EMAIL_COMPOSE, 1 }, { WDW_PLAYERNOTE, 1 }, { WDW_RECENTTEAM, 1 }, { WDW_MISSIONMAKER, 1 },
    { WDW_MISSIONSEARCH, 1 }, { WDW_MISSIONREVIEW, 1 }, { WDW_CUSTOMVILLAINGROUP, 1 }, { WDW_ARENA_LIST, 1 }, { WDW_ARENA_CREATE, 1 },
    { WDW_ARENA_OPTIONS, 1 }, { WDW_ARENA_RESULT, 1 }, { WDW_ARENA_JOIN, 1 }, { WDW_ARENA_GLADIATOR_PICKER, 1 }, { WDW_BASE_STORAGE, 1 },
    { WDW_BASE_STORAGE_PERMISSIONS, 1 }, { WDW_BASE_LOG, 1 }, { WDW_LOYALTY_TREE, 1 }, { WDW_MISSIONCOMMENT, 1 }, { WDW_PETITION, 1 },
    { WDW_BASE_PROPS, 1, leave_editor }, { WDW_BASE_ROOM, 1, leave_editor }, { WDW_BASE_INVENTORY, 1, leave_editor },  // see is_open
};
enum { WINDOWS = sizeof(s_windows) / sizeof(s_windows[0]) };
static unsigned s_opened[WINDOWS];      // 0: closed, 1: it was open when the hero came into the world, else in the order of opening
static unsigned s_last_opened;

// The list of rooms and things is there in every base of one's own, with three buttons in it; it is in the way when the
// base is being built.
static int is_open(int window)
{
    if (!windowUp(window) || !winDefs[window].code)     // without code: this game has no such window
        return 0;
    return game_state.edit_base || (window != WDW_BASE_PROPS && window != WDW_BASE_ROOM && window != WDW_BASE_INVENTORY);
}

// Counts the open ones of both kinds. One for the player's hand that was open from the start is not in the way, or it
// would not be open.
static void look_at_windows(int in_world, int *wanting, int *by_hand)
{
    static unsigned since;
    static int frames;
    int i, begins;
    *wanting = *by_hand = 0;
    if (!in_world) {
        const Entity *e = playerPtr();
        if (e && e->db_id > 0 && e->pchar && shell_menu())
            return;             // a full-screen menu over the world: it goes on where it was
        memset(s_opened, 0, sizeof(s_opened));
        since = 0;
        frames = 0;
        return;
    }
    if (!since)
        since = COHPAD_NOW();
    begins = COHPAD_SINCE(since) < 3000 || ++frames < 10;
    for (i = 0; i < WINDOWS; i++) {
        if (!is_open(s_windows[i].window))
            s_opened[i] = 0;
        else if (!s_opened[i])
            s_opened[i] = s_windows[i].by_hand && begins ? 1 : ++s_last_opened + 1;
        *(s_windows[i].by_hand ? by_hand : wanting) += s_opened[i] > 1;
    }
}

// The one that was opened last, as an index into s_windows, or -1.
static int last_window(void)
{
    int i, last = -1;
    for (i = 0; i < WINDOWS; i++)
        if (s_opened[i] > 1 && (last < 0 || s_opened[i] > s_opened[last]))
            last = i;
    return last;
}

static int by_hand(int window)
{
    int i;
    for (i = 0; i < WINDOWS; i++)
        if (s_windows[i].window == window)
            return s_windows[i].by_hand;
    return 0;
}

static int question_up(void) { return s_input.in_world ? windowUp(WDW_DIALOG) : dialogInQueue(NULL, NULL, NULL); }

// What the D-pad, B and the help line are about: the group of the things to click in it.
static int front(void)
{
    int last = last_window();
    if (contextMenu_IsActive())
        return CP_POPUP;
    if (question_up())
        return WDW_DIALOG;
    if (!s_input.in_world)
        return windowUp(WDW_OPTIONS) ? WDW_OPTIONS : CP_SCREEN;     // the list of heroes can show the settings
    return last < 0 ? CP_HIDDEN : s_windows[last].window;
}

// B in a window: closes what is in front. Returns 0 when there is nothing it knows how to close.
static int close_front(void)
{
    int last = last_window();
    if (contextMenu_IsActive())
        contextMenu_closeAll();
    else if (question_up() || !s_input.in_world)
        dialogYesNo(0);
    else if (last < 0)
        return 0;
    else if (s_windows[last].close)
        s_windows[last].close();
    else
        window_setMode(s_windows[last].window, WINDOW_SHRINKING);
    return 1;
}

// Its edges in pixels: what the game says of a window, or for a menu what there is to click in it.
static int front_edges(int group, CpSpot *edges)
{
    const Drawn *drawn = &s_drawn.frame[s_drawn.now ^ 1];
    float x, y, z, width, height, scale;
    int i, found = 0, color, back;
    if (group >= 0 && window_getDims(group, &x, &y, &z, &width, &height, &scale, &color, &back) && width > 0) {
        edges->left = x;
        edges->top = y;
        edges->right = x + width;
        edges->bottom = y + height;
        return 1;
    }
    for (i = 0; i < drawn->spots; i++) {
        const CpSpot *spot = &drawn->spot[i];
        if (spot->group != group)
            continue;
        if (!found++)
            *edges = *spot;
        edges->left = fminf(edges->left, spot->left);
        edges->top = fminf(edges->top, spot->top);
        edges->right = fmaxf(edges->right, spot->right);
        edges->bottom = fmaxf(edges->bottom, spot->bottom);
    }
    return found;
}

// ---- the D-pad ---------------------------------------------------------------------------------

static struct {
    int window;                 // the group of the front, and since when it is
    unsigned since;
    int fresh;                  // it has not got the pointer yet
    unsigned lost;              // since when there is nothing under the pointer; 0: there is something
    unsigned list_seen;         // when the list of heroes was there last
} s_front = { CP_HIDDEN, 0, 0, 0, 0 };

static void point_at(const CpSpot *spot, int dy)
{
    float x = s_pointer.x, y = s_pointer.y;
    cpSpotPlace(spot, dy, &x, &y);
    move_cursor(NULL, x - s_pointer.x, y - s_pointer.y);
    s_pointer.steps = 1;
}

// The part that scrolls and has the pointer, if there is more of it up or left (-1), down or right (1) or either way (0).
// Its last row reaches over the edge a little.
static const CpSpot *scrolls(const Drawn *drawn, int group, int way, int sideways)
{
    int i;
    for (i = 0; i < drawn->areas; i++) {
        const Area *area = &drawn->area[i];
        if (area->box.group == group && area->sideways == sideways && ((way <= 0 && area->up) || (way >= 0 && area->down)) && s_pointer.x >= area->box.left
            && s_pointer.x <= area->box.right && s_pointer.y >= area->box.top - 12 && s_pointer.y <= area->box.bottom + 12)
            return &area->box;
    }
    return NULL;
}

// The controller is used: from now on it has the pointer, where the pointer is. In the list of heroes, as long as no
// mouse was used, on "Next": there A starts with the hero who played last.
static void take_pointer(void)
{
    const Drawn *drawn = &s_drawn.frame[s_drawn.now ^ 1];
    int x, y;
    if (s_pointer.on)
        return;
    inpMousePos(&x, &y);
    place_pointer((float)x, (float)y);
    s_pointer.on = 1;
    if (isMenu(MENU_LOGIN) && drawn->next && !s_pointer.mouse)
        point_at(&drawn->spot[drawn->next - 1], 0);
}

// Windows a thing can be carried to or from.
static int holds_things(int window)
{
    int i;
    if ((window >= WDW_TRAY_1 && window <= WDW_TRAY_8) || window == WDW_TRAY || window == WDW_TRAY_RAZER || window == WDW_INSPIRATION)
        return 1;
    for (i = 0; i < WINDOWS; i++)
        if (s_windows[i].window == window)
            return 1;
    return 0;
}

// The next thing outside of the group, in one of those windows, that nothing covers.
static const CpSpot *beyond(const Drawn *drawn, int group, int dx, int dy)
{
    static CpSpot others[SPOTS];
    CpSpot edges;
    int i, count = 0, window = front(), covers = front_edges(window, &edges);
    for (i = 0; i < drawn->spots; i++) {
        const CpSpot *spot = &drawn->spot[i];
        float x = (spot->left + spot->right) / 2, y = (spot->top + spot->bottom) / 2;
        if (spot->group != group && holds_things(spot->group) && (spot->group == window || !covers || x < edges.left || x > edges.right || y < edges.top || y > edges.bottom))
            others[count++] = *spot;
    }
    i = cpSpotNext(others, count, CP_ANYWHERE, NULL, s_pointer.x, s_pointer.y, dx, dy);
    return i < 0 ? NULL : &others[i];
}

// In the window in front: to the end of a list, and then with the wheel. Out of it only from windows for the player's
// hand, where a thing is carried from one to the other: with something in it the way out comes first.
static void go(int dx, int dy)
{
    const Drawn *drawn = &s_drawn.frame[s_drawn.now ^ 1];
    const CpSpot *within, *to = NULL;
    CpSpot edges;
    int window = front(), group = window, out = by_hand(window), i;
    float x = s_pointer.x, y = s_pointer.y;

    if (out && cpSpotAt(drawn->spot, drawn->spots, group, x, y) < 0 && front_edges(group, &edges)
        && (x < edges.left || x > edges.right || y < edges.top || y > edges.bottom)
        && (i = cpSpotAt(drawn->spot, drawn->spots, CP_ANYWHERE, x, y)) >= 0)
        group = drawn->spot[i].group;       // it has gone out already
    if (out && group == window && s_input.held[CP_A] && cursor.dragging)
        to = beyond(drawn, group, dx, dy);
    if (!to) {
        within = scrolls(drawn, group, dx + dy, dx != 0);
        i = cpSpotNext(drawn->spot, drawn->spots, group, within, x, y, dx, dy);
        if (i < 0 && within) {
            inpPadWheel(dx + dy < 0);
            return;
        }
        if (i < 0 && cpSpotAt(drawn->spot, drawn->spots, group, x, y) < 0)
            i = cpSpotNearest(drawn->spot, drawn->spots, group, NULL, x, y);
        // Round again in menus, questions and conversations; not while the button is held.
        if (i < 0 && dy && !out && group != CP_SCREEN && !s_input.again)
            i = cpSpotRound(drawn->spot, drawn->spots, group, x, dy);
        to = i >= 0 ? &drawn->spot[i] : out && !s_input.again ? beyond(drawn, group, dx, dy) : NULL;
    }
    if (to)
        point_at(to, dy);
}

// A window that opens gets the pointer on the first thing in it. And as long as the D-pad moves it, the pointer is
// always on something: also when a page is turned under it.
static void settle_pointer(unsigned now, int height)
{
    const Drawn *drawn = &s_drawn.frame[s_drawn.now ^ 1];
    int window = s_input.dialog || !s_input.in_world ? front() : CP_HIDDEN, to = -1;
    if (window != s_front.window) {
        if (s_trace)
            printf("COH_PAD_V1 in front: %d\n", window);
        s_front.window = window;
        s_front.since = now;
        // Not when the hero falls: who still presses the jump button would be in the hospital.
        s_front.fresh = window != CP_HIDDEN && window != CP_SCREEN && window != WDW_DEATH;
    }
    if (isMenu(MENU_LOGIN) && drawn->next) {
        if (!s_front.list_seen || COHPAD_SINCE(s_front.list_seen) > 500) {    // the list of heroes appears
            s_pointer.mouse = 0;
            if (s_pointer.on)
                point_at(&drawn->spot[drawn->next - 1], 0);
        }
        s_front.list_seen = COHPAD_NOW();
    }
    if (!s_pointer.on || window == CP_HIDDEN || s_input.ring >= 0 || s_input.held[CP_A] || s_input.held[CP_X]
        || (window >= 0 && s_input.in_world && window != WDW_DIALOG && window_getMode(window) != WINDOW_DISPLAYING)) {
        s_front.lost = 0;
        return;
    }
    if (s_front.fresh) {
        if (now - s_front.since < 150)
            return;
        to = cpSpotFirst(drawn->spot, drawn->spots, window);
        s_front.fresh = to < 0 && now - s_front.since < 2000;
    } else if (!s_pointer.steps || cpSpotAt(drawn->spot, drawn->spots, window, s_pointer.x, s_pointer.y) >= 0
               || (by_hand(window) && cpSpotAt(drawn->spot, drawn->spots, CP_ANYWHERE, s_pointer.x, s_pointer.y) >= 0))
        s_front.lost = 0;
    else if (!s_front.lost)
        s_front.lost = COHPAD_NOW();
    else if (COHPAD_SINCE(s_front.lost) > (window == CP_SCREEN ? 700 : 250)) {    // a new page fades in
        // What is near is most likely what was meant. Nothing near: it does not jump to some button far away, that could
        // be "Delete", but to where reading begins.
        to = cpSpotNearest(drawn->spot, drawn->spots, window, scrolls(drawn, window, 0, 0), s_pointer.x, s_pointer.y);
        if (to >= 0) {
            const CpSpot *found = &drawn->spot[to];
            float beside = fmaxf(found->left - s_pointer.x, s_pointer.x - found->right);
            float above = fmaxf(found->top - s_pointer.y, s_pointer.y - found->bottom);
            if (fmaxf(beside, above) > 0.2f * height)
                to = cpSpotFirst(drawn->spot, drawn->spots, window);
        }
        s_front.lost = 0;
    }
    if (s_trace && to >= 0) {
        int i;
        printf("COH_PAD_V1 from %.0f %.0f in %d to %d of", s_pointer.x, s_pointer.y, window, to);
        for (i = 0; i < drawn->spots; i++)
            printf(" %d:%.0f,%.0f,%.0f,%.0f", drawn->spot[i].group, drawn->spot[i].left, drawn->spot[i].top, drawn->spot[i].right, drawn->spot[i].bottom);
        printf("\n");
    }
    if (to >= 0)
        point_at(&drawn->spot[to], 0);
}

int cohPadTurns(int next)
{
    if (next)
        s_drawn.frame[s_drawn.now].next = s_drawn.frame[s_drawn.now].spots;
    if (!s_turn || (s_turn > 0) != !!next)
        return 0;
    s_turn = 0;
    return 1;
}

static void native(void *user, int what, int down)
{
    (void)user;
    if (!s_input.in_world && down && (what == CP_ENTER || what == CP_ESCAPE)) {
        s_turn = what == CP_ENTER ? 1 : -1;
        return;
    }
    switch (what) {
    case CP_MOUSE_LEFT: inpPadMouseButton(0, down); typing_click(down); break;
    case CP_MOUSE_RIGHT: inpPadMouseButton(1, down); break;
    case CP_WHEEL_UP: inpPadWheel(1); break;
    case CP_WHEEL_DOWN: inpPadWheel(0); break;
    case CP_ESCAPE: send_key(INP_ESCAPE, VK_ESCAPE, down); break;
    case CP_TAB: send_key(INP_TAB, VK_TAB, down); break;
    case CP_UP: go(0, -1); break;
    case CP_DOWN: go(0, 1); break;
    case CP_LEFT: go(-1, 0); break;
    case CP_RIGHT: go(1, 0); break;
    case CP_ENTER: send_key(INP_RETURN, VK_RETURN, 1); send_key(INP_RETURN, VK_RETURN, 0); break;
    case CP_MENU: cmdParse("menu"); break;
    case CP_PLACES: cohPadGo(); break;
    case CP_CHAT: s_chat_due = COHPAD_NOW(); break;
    case CP_CHAT_CLOSE: chat_exit(); break;
    case CP_CLOSE:
        if (!close_front()) {
            send_key(INP_ESCAPE, VK_ESCAPE, 1);
            send_key(INP_ESCAPE, VK_ESCAPE, 0);
        }
        break;
    case CP_YES:
        if (windowUp(WDW_DIALOG) || !s_input.in_world)
            dialogYesNo(1);
        else if (windowUp(WDW_DEATH))
            respawnYes(0);
        break;
    case CP_KEYBOARD: want_keyboard(); break;
    default: break;
    }
}

// The chat line takes the keyboard. In a closed chat window it would not, so that opens first.
static void start_chat(void)
{
    if (!s_chat_due)
        return;
    if (window_getMode(WDW_CHAT_BOX) == WINDOW_DISPLAYING) {
        uiChatStartChatting("", false);
        want_keyboard();
    } else if (COHPAD_SINCE(s_chat_due) < 2000) {
        if (!windowUp(WDW_CHAT_BOX))
            window_setMode(WDW_CHAT_BOX, WINDOW_GROWING);
        return;
    }
    s_chat_due = 0;
}

// ---- layouts -----------------------------------------------------------------------------------

static struct {
    char folder[MAX_PATH];
    int hero;                   // whose layout is in use; 0: the one for all
    FILETIME all, own;          // when the two files were changed last; zero: not there
    unsigned looked;
    int given;                  // a layout is in use (false until the first look)
} s_layouts;

static int layout_path(char *path, int size, int hero)
{
    int length = hero > 0 ? snprintf(path, size, "%s\\consoleport-hero-%d.json", s_layouts.folder, hero)
                          : snprintf(path, size, "%s\\consoleport.json", s_layouts.folder);
    return s_layouts.folder[0] && length > 0 && length < size;
}

static FILETIME changed(const char *path)
{
    WIN32_FILE_ATTRIBUTE_DATA data;
    FILETIME never = { 0, 0 };
    return GetFileAttributesExA(path, GetFileExInfoStandard, &data) ? data.ftLastWriteTime : never;
}

static void built_in(CpLayout *layout)
{
    cpLayoutDefault(layout);
    layout->scale = 0.85f;      // the PC's windows stay around the buttons: the power tray is right below them
    layout->y = -0.085f;
}

static int read_layout(const char *path, CpLayout *layout)
{
    static char text[CP_LAYOUT_MAX];
    const char *wrong;
    DWORD length = 0;
    HANDLE file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING,
                              FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return 0;
    if (!ReadFile(file, text, sizeof(text) - 1, &length, NULL))
        length = 0;
    CloseHandle(file);
    text[length] = 0;
    wrong = cpLayoutParse(layout, text);
    if (wrong)
        printf("COH_PAD_V1 the layout %s is not used: %s\n", path, wrong);
    return !wrong;
}

// Twice a second: another hero, or a changed file.
static void look_at_layouts(int hero, unsigned now)
{
    static CpLayout layout;
    char all[MAX_PATH], own[MAX_PATH];
    FILETIME all_time = { 0, 0 }, own_time = { 0, 0 };
    if (s_layouts.given && now - s_layouts.looked < 500 && (!hero || hero == s_layouts.hero))
        return;
    s_layouts.looked = now;
    if (!hero)
        hero = s_layouts.hero;      // between two zones: whose it was
    if (layout_path(all, sizeof(all), 0))
        all_time = changed(all);
    if (hero && layout_path(own, sizeof(own), hero))
        own_time = changed(own);
    if (s_layouts.given && hero == s_layouts.hero && !CompareFileTime(&all_time, &s_layouts.all)
        && !CompareFileTime(&own_time, &s_layouts.own))
        return;
    s_layouts.given = 1;
    s_layouts.hero = hero;
    s_layouts.all = all_time;
    s_layouts.own = own_time;
    if ((own_time.dwHighDateTime && read_layout(own, &layout)) || (all_time.dwHighDateTime && read_layout(all, &layout)))
        printf("COH_PAD_V1 layout for hero %d read\n", hero);
    else
        built_in(&layout);
    cpInputLayout(&s_input, &layout);
}

// ---- the button editor (cohpad_edit.c) ---------------------------------------------------------

// The layouts another hero can take over, as the Thor app lists them: the one for all, then those of single heroes with
// the names kept in consoleport-heroes.txt ("ID name", a line each). Read when the editor opens.
enum { OTHERS = 64 };
static struct { int hero[OTHERS]; char name[OTHERS][48]; int count; } s_others;
static int s_edit_hero;

static void hero_names(char *text, int size)
{
    char path[MAX_PATH];
    DWORD length = 0;
    HANDLE file;
    text[0] = 0;
    if (snprintf(path, sizeof(path), "%s\\consoleport-heroes.txt", s_layouts.folder) >= (int)sizeof(path))
        return;
    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return;
    if (!ReadFile(file, text, size - 1, &length, NULL))
        length = 0;
    CloseHandle(file);
    text[length] = 0;
}

// The line "ID name" of a hero, without its end; NULL when there is none.
static const char *line_of(const char *names, int hero, int *length)
{
    while (*names) {
        const char *end = names + strcspn(names, "\r\n");
        if (atoi(names) == hero) {
            *length = (int)(end - names);
            return names;
        }
        names = end + strspn(end, "\r\n");
    }
    return NULL;
}

static void look_for_others(int hero)
{
    static char names[8192];
    char path[MAX_PATH];
    WIN32_FIND_DATAA found;
    HANDLE search;
    int i, j;
    s_others.count = 0;
    if (layout_path(path, sizeof(path), 0) && changed(path).dwHighDateTime) {
        s_others.hero[0] = 0;
        snprintf(s_others.name[s_others.count++], sizeof(s_others.name[0]), "The buttons saved for all heroes");
    }
    if (snprintf(path, sizeof(path), "%s\\consoleport-hero-*.json", s_layouts.folder) >= (int)sizeof(path))
        return;
    hero_names(names, sizeof(names));
    search = FindFirstFileA(path, &found);
    if (search == INVALID_HANDLE_VALUE)
        return;
    do {
        int number = atoi(found.cFileName + strlen("consoleport-hero-")), length = 0;
        const char *line = line_of(names, number, &length), *name = line ? strchr(line, ' ') : NULL;
        if (number <= 0 || number == hero || s_others.count == OTHERS)
            continue;
        for (i = s_others.count++; i > 0 && s_others.hero[i - 1] > number; i--) {   // by number, as they were made
            s_others.hero[i] = s_others.hero[i - 1];
            memcpy(s_others.name[i], s_others.name[i - 1], sizeof(s_others.name[0]));
        }
        j = name && name < line + length ? length - (int)(name + 1 - line) : 0;
        s_others.hero[i] = number;
        if (j > 0)
            snprintf(s_others.name[i], sizeof(s_others.name[0]), "%.*s", j, name + 1);
        else
            snprintf(s_others.name[i], sizeof(s_others.name[0]), "Hero %d", number);
    } while (FindNextFileA(search, &found));
    FindClose(search);
}

static int edit_power(void *user, int index, char *set, char *name, int size)
{
    (void)user;
    return cohPadHas(index, set, name, size);
}

static int edit_other(void *user, int index, char *name, int size, CpLayout *layout)
{
    char path[MAX_PATH];
    (void)user;
    if (index < 0 || index >= s_others.count)
        return 0;
    snprintf(name, size, "%s", s_others.name[index]);
    return !layout || (layout_path(path, sizeof(path), s_others.hero[index]) && read_layout(path, layout));
}

static void edit_first(void *user, CpLayout *layout)
{
    (void)user;
    built_in(layout);
}

// Beside its place and then moved there: a file is whole or it is the one from before.
static int write_whole(const char *path, const char *text, int length)
{
    char beside[MAX_PATH + 8];
    DWORD written = 0;
    HANDLE file;
    int good;
    snprintf(beside, sizeof(beside), "%s.new", path);
    file = CreateFileA(beside, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return 0;
    good = WriteFile(file, text, length, &written, NULL) && (int)written == length && FlushFileBuffers(file);
    CloseHandle(file);
    good = good && MoveFileExA(beside, path, MOVEFILE_REPLACE_EXISTING);
    if (!good)
        DeleteFileA(beside);
    return good;
}

static void remember_name(int hero, const char *name)
{
    static char names[8192], text[8300];
    char path[MAX_PATH], *old;
    int length = 0;
    hero_names(names, sizeof(names));
    old = (char *)line_of(names, hero, &length);
    if (old) {
        const char *rest = old + length;
        rest += strspn(rest, "\r\n");
        memmove(old, rest, strlen(rest) + 1);
    }
    length = snprintf(text, sizeof(text), "%s%s%d %.40s\n", names, names[0] && names[strlen(names) - 1] != '\n' ? "\n" : "", hero, name);
    if (length > 0 && length < (int)sizeof(text) && snprintf(path, sizeof(path), "%s\\consoleport-heroes.txt", s_layouts.folder) < (int)sizeof(path))
        write_whole(path, text, length);
}

static int edit_save(void *user, const CpLayout *layout, int everyone)
{
    static char text[CP_LAYOUT_MAX];
    char path[MAX_PATH];
    int length = cpLayoutText(layout, text, sizeof(text)), good;
    (void)user;
    good = length && layout_path(path, sizeof(path), s_edit_hero) && write_whole(path, text, length)
        && (!everyone || (layout_path(path, sizeof(path), 0) && write_whole(path, text, length)));
    printf("COH_PAD_V1 layout for hero %d%s %s\n", s_edit_hero, everyone ? " and for all" : "", good ? "saved" : "could not be saved");
    if (!good)
        return 0;
    remember_name(s_edit_hero, s_edit.hero);
    s_layouts.looked = GetTickCount() - 1000;       // look_at_layouts reads it at once
    cpInputHint(&s_input, "Saved");
    return 1;
}

static const CpEditHost s_page_host = {
    NULL, edit_power, edit_other, edit_first, edit_save, cohPlacesGroup, cohPlacesEntry, cohPlacesUse, cohPlacesTurn,
};

void cohPadEdit(void)
{
    Entity *e = playerPtr();
    if (!s_input.in_world || !e || e->db_id <= 0 || !s_layouts.folder[0])
        return;
    s_edit_hero = e->db_id;
    look_for_others(s_edit_hero);
    cpEditOpen(&s_edit, &s_page_host, &s_input.layout, s_layouts.own.dwHighDateTime ? 2 : s_layouts.all.dwHighDateTime ? 1 : 0, e->name);
}

void cohPadGo(void)
{
    Entity *e = playerPtr();
    char hero[48];
    if (!s_input.in_world || !e || e->db_id <= 0 || !e->pchar)
        return;
    s_edit_hero = e->db_id;
    snprintf(hero, sizeof(hero), "%.30s, level %d", e->name, e->pchar->iLevel + 1);
    cpEditGo(&s_edit, &s_page_host, hero);
}

int cohPadEditing(void) { return s_edit.open; }

// The editor takes everything the player does. What is left for the game: a controller nobody touches.
static void edit_frame(CpPad *pad, unsigned now)
{
    int x, y, wheel, came = inpPadTake(&wheel);
    cpEditFrame(&s_edit, pad, now);
    if (came & 2 && s_edit.open)
        cpEditBack(&s_edit);
    if (came & 1 && s_edit.open && !s_pointer.on) {
        inpMousePos(&x, &y);
        cpEditClick(&s_edit, (float)x, (float)y);
    }
    if (wheel && s_edit.open)
        cpEditWheel(&s_edit, wheel > 0);
    if (s_trace) {
        static int page = -1, row = -1;
        if (page != (s_edit.open ? (int)s_edit.page : -1) || row != s_edit.row[s_edit.page]) {
            page = s_edit.open ? (int)s_edit.page : -1;
            row = s_edit.row[s_edit.page];
            printf("COH_PAD_V1 editor page %d row %d group %d\n", page, row, s_edit.group);
        }
    }
    if (s_edit.open) {
        pad->buttons = 0;
        pad->lx = pad->ly = pad->rx = pad->ry = pad->lt = pad->rt = 0;
    } else
        cpInputWait(&s_input, pad);     // the button that closed it is still down
}

// The first time a hero is played with a controller, and never again, whatever the player changes later:
//  - The game gives all three sets the first power tray; they get the first, the second and the third.
//  - The chat box is where the D-pad's buttons are; from its first place it goes to the upper left, under the target.
static void settle_in(Entity *e, int height)
{
    static int seen;
    char mark[MAX_PATH];
    HANDLE file;
    int x, y;
    if (e->db_id <= 0 || e->db_id == seen || !windowUp(WDW_CHAT_BOX) || !e->pl->tray || !s_layouts.folder[0])
        return;
    seen = e->db_id;
    if (snprintf(mark, sizeof(mark), "%s\\known-hero-%d", s_layouts.folder, e->db_id) >= (int)sizeof(mark))
        return;
    file = CreateFileA(mark, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return;
    CloseHandle(file);
    printf("COH_PAD_V1 first time with hero %d\n", e->db_id);
    if (e->pl->tray->current_trays[kCurTrayType_Alt] == e->pl->tray->current_trays[kCurTrayType_Primary]
        && e->pl->tray->current_trays[kCurTrayType_Alt2] == e->pl->tray->current_trays[kCurTrayType_Primary]) {
        cmdParse("goto_tray_alt 2");
        cmdParse("goto_tray_alt2 3");
    }
    window_getUpperLeftPos(WDW_CHAT_BOX, &x, &y);
    if (x <= 4 && y + winDefs[WDW_CHAT_BOX].loc.ht * winDefs[WDW_CHAT_BOX].loc.sc >= height - 4) {
        window_setUpperLeftPos(WDW_CHAT_BOX, 0, 110);
        window_UpdateServer(WDW_CHAT_BOX);
    }
}

// ---- every frame -------------------------------------------------------------------------------

static int s_on = -1;           // -1: not looked yet

int cohPadWanted(void)
{
    const char *off = getenv("COH_PAD");
    return !(off && off[0] == '0');
}

static int is_on(void)
{
    static const CpOutput output = { NULL, run, native, move_cursor };
    if (s_on < 0) {
        const char *folder = getenv("COH_PAD_DIR");
        s_on = cohPadWanted();
        s_trace = getenv("COH_PAD_TRACE") != NULL;
        if (s_on) {
            cpInputStart(&s_input, &output);
            snprintf(s_layouts.folder, sizeof(s_layouts.folder), "%s", folder && strlen(folder) < MAX_PATH - 40 ? folder : "");
            start_reader();
        }
    }
    return s_on;
}

// Without the focus the game takes no input at all and lets its sound go down. In Gaming Mode it is the only window
// there is; should nobody have given it the focus, it asks for it, and the log says so.
static void ask_for_focus(void)
{
    static int asked = -1;      // -1: not looked yet, -2: not in Gaming Mode
    static DWORD last;
    DWORD now = GetTickCount();
    if (asked == -1) {
        const char *alone = getenv("COH_PAD_ALONE");
        asked = alone && alone[0] == '1' ? 0 : -2;
        last = now;
    }
    if (asked < 0 || now - last < 2000)
        return;
    last = now;
    if (asked++ < 5)
        printf("COH_PAD_V1 the game has no focus and asks for it\n");
    SetForegroundWindow(hwnd);
    SetFocus(hwnd);
}

void cohPadFrame(int focus)
{
    static LARGE_INTEGER last;
    static int used, traced, place;
    LARGE_INTEGER now, frequency;
    Entity *e = playerPtr();
    CpWorld world;
    CpPad pad;
    int was, width, wanting, i;

    if (!is_on())
        return;
    QueryPerformanceCounter(&now);
    QueryPerformanceFrequency(&frequency);
    memset(&world, 0, sizeof(world));
    if (s_turn) {               // no button in the last frame that turns the page: the key, then
        int next = s_turn > 0;
        s_turn = 0;
        send_key(next ? INP_RETURN : INP_ESCAPE, next ? VK_RETURN : VK_ESCAPE, 1);
        send_key(next ? INP_RETURN : INP_ESCAPE, next ? VK_RETURN : VK_ESCAPE, 0);
    }
    s_drawn.now ^= 1;
    s_drawn.frame[s_drawn.now].spots = s_drawn.frame[s_drawn.now].areas = s_drawn.frame[s_drawn.now].fields = s_drawn.frame[s_drawn.now].next = 0;
    s_drawn.frame[s_drawn.now].link = NULL;
    look_at_pad(&pad);
    if (!focus) {
        memset(&pad, 0, sizeof(pad));       // another window has the player: everything is let go
        ask_for_focus();
    }
    world.in_world = e && e->pl && e->pchar && !shell_menu() && game_state.game_mode == SHOW_GAME;
    look_at_windows(world.in_world, &wanting, &world.windows);
    world.dialog = world.in_world && (wanting || windowUp(WDW_DIALOG) || contextMenu_IsActive());
    if (question_up())
        world.answer = dialogTakesYesNo() == 1 ? CP_ASKS : dialogTakesYesNo() ? CP_TELLS : CP_CHOICE;
    else if (world.in_world && windowUp(WDW_DEATH))
        world.answer = CP_ASKS;
    world.chat = world.in_world && chat_mode();
    world.building = world.in_world && game_state.edit_base;
    windowClientSize(&width, &world.height);
    look_at_layouts(world.in_world && e->db_id > 0 ? e->db_id : 0, GetTickCount());
    if (world.in_world && s_input.connected && s_input.layout.hud)
        settle_in(e, world.height);
    was = s_input.connected;
    if (pad.buttons || pad.lt > 0.3f || pad.rt > 0.3f || pad.lx * pad.lx + pad.ly * pad.ly > 0.1f || pad.rx * pad.rx + pad.ry * pad.ry > 0.1f) {
        take_pointer();
        inpPadUsed();
        if (!used)
            printf("COH_PAD_V1 first input\n");    // for the launcher's report: a layout for mouse and keyboard sends nothing here
        used = 1;
    }
    if (s_edit.open && (!world.in_world || e->db_id != s_edit_hero))
        s_edit.open = 0;        // the zone or the server is gone: the game needs its mouse and keys
    if (s_edit.open) {
        edit_frame(&pad, GetTickCount());
        world.dialog = s_edit.open;     // no mouse look, and the pointer is free
    }
    cpInputFrame(&s_input, &pad, &world, GetTickCount(), last.QuadPart ? (float)((double)(now.QuadPart - last.QuadPart) / frequency.QuadPart) : 0);
    last = now;
    if (!s_edit.open)
        settle_pointer(GetTickCount(), world.height);
    if (world.in_world)
        start_chat();
    cohPlacesFrame(world.in_world);
    if (s_input.connected)
        look_at_typing(world.in_world && question_up());
    for (i = 0; i < CP_BUTTONS; i++)
        if (s_input.native_of[i] == CP_MOUSE_LEFT + 1 || s_input.native_of[i] == CP_MOUSE_RIGHT + 1)
            inpPadMouseHeld();
    if (was != s_input.connected)
        printf("COH_PAD_V1 controller %s\n", s_input.connected ? "connected" : "gone");
    if (pad.connected && pad.connected != place) {
        if (place)
            printf("COH_PAD_V1 now the controller in place %d\n", pad.connected);
        place = pad.connected;
    }
    if (!s_input.connected)
        cohPadPointerOff();
    if (s_trace && s_pointer.on && (int)s_pointer.x + 10000 * (int)s_pointer.y != traced) {
        traced = (int)s_pointer.x + 10000 * (int)s_pointer.y;
        printf("COH_PAD_V1 pointer %d %d\n", (int)s_pointer.x, (int)s_pointer.y);
    }
    // Mouse look: the game hides and holds the cursor while this is set (game.c, inpLockMouse).
    {
        static int looking;
        if (s_input.look_on)
            control_state.canlook = 1;
        else if (looking)
            control_state.canlook = 0;
        looking = s_input.look_on;
    }
}

// The right stick's turning, in the pixels a mouse would have moved (player.c: MouseSpeed x pixels / 500 radians).
void cohPadLook(int *dx, int *dy, float mouse_speed)
{
    static LARGE_INTEGER last;
    static float rest_x, rest_y;
    LARGE_INTEGER now, frequency;
    float seconds, pixels;

    if (s_on != 1)
        return;
    QueryPerformanceCounter(&now);
    QueryPerformanceFrequency(&frequency);
    seconds = last.QuadPart ? (float)((double)(now.QuadPart - last.QuadPart) / frequency.QuadPart) : 0;
    last = now;
    if (!s_input.look_on || !control_state.canlook)
        return;
    seconds = seconds < 0 ? 0 : seconds > 0.1f ? 0.1f : seconds;
    pixels = 3.14159265f / 180 * 500 / (mouse_speed < 0.05f ? 0.05f : mouse_speed) * seconds;
    rest_x += s_input.yaw * pixels;
    rest_y += s_input.pitch * pixels;
    *dx += (int)rest_x;
    *dy += (int)rest_y;
    rest_x -= (int)rest_x;
    rest_y -= (int)rest_y;
}

int cohPadActive(void) { return s_on == 1 && s_input.connected; }

// ---- drawing -----------------------------------------------------------------------------------

enum { SHAPES = 800, KEPT = 150, DEEPEST = 8 };     // under every window of the game (those begin at 10)
static const float s_ring_depth = 19000;     // over every window (10 + 100 for each one below it, uiWindows.c), under the pointer

typedef struct Shape { char kind; short a, b; int c; const char *name; AtlasTex *tex; } Shape;
// frugal: the display is only shown to choose its size (the button editor): no new shapes for every step of it.
static struct { Shape list[SHAPES]; int count, made, frugal; float depth; } s_shapes;

static float apart(float a, float b) { return fabsf(logf(fmaxf(a, 0.1f) / fmaxf(b, 0.1f))); }

// How much a shape differs from another one that could stand in for it, stretched. Below 0: it cannot.
static float differs(const Shape *s, char kind, int a, int b, int c, const char *name)
{
    if (s->kind != kind || s->name != name)
        return -1;
    switch (kind) {
    case 'd': case 's': case 'i': return apart(s->a, (float)a);
    case 'c': return !s->b != !b ? -1 : apart(s->a, (float)a) + apart((float)s->c / s->a, (float)c / a);
    case 'p': return apart(s->a, (float)a) + abs(s->c - c) / 16.f;
    case 'w': return s->b != b ? -1 : apart(s->a, (float)a) + abs(s->c - c) / 100.f;
    default: return apart((float)(s->c & 0xffff), (float)(c & 0xffff)) + apart((float)(s->c >> 16), (float)(c >> 16));
    }
}

// The sprite of a shape, made the first time it is needed. At most a few a frame: an icon takes a millisecond, and the
// first frame needs sixty. The game never gives a sprite back, so of new sizes not every one is made: until then, and
// when most of the places are taken, one of another size stands in.
static const Shape *shape(char kind, int a, int b, int c, const char *name)
{
    static unsigned char pixels[4 * 400 * 400];
    int i, w = a, h = kind == 'b' || kind == 'f' ? b : a;
    const Shape *alike = NULL;
    float least = 0;
    Shape *s;
    for (i = 0; i < s_shapes.count; i++) {
        s = &s_shapes.list[i];
        if (s->kind == kind && s->a == a && s->b == b && s->c == c && s->name == name)
            return s;
    }
    for (i = 0; i < s_shapes.count; i++) {
        float other = differs(&s_shapes.list[i], kind, a, b, c, name);
        if (s_shapes.list[i].tex && other >= 0 && (!alike || other < least)) {
            alike = &s_shapes.list[i];
            least = other;
        }
    }
    if (alike && (s_shapes.frugal || s_shapes.count >= SHAPES - KEPT))
        return alike;
    if (s_shapes.count == SHAPES || s_shapes.made >= 12 || w < 1 || h < 1 || w > 400 || h > 400)
        return alike;
    switch (kind) {
    case 'd': cpShapeDisc(pixels, a); break;
    case 'c': cpShapeCircle(pixels, a, c / 16.f, b); break;
    case 's': cpShapeShade(pixels, a); break;
    case 'p': cpShapePie(pixels, a, c / 64.f); break;
    case 'b': cpShapeBox(pixels, w, h, c / 16.f, 0); break;
    case 'f': cpShapeBox(pixels, w, h, (c & 0xffff) / 16.f, (c >> 16) / 16.f); break;
    case 'w': cpShapeWedge(pixels, a, c / 1000.f, b); break;
    default: cpShapeIcon(pixels, a, name, c / 10.f); break;
    }
    s_shapes.made++;
    s = &s_shapes.list[s_shapes.count++];
    s->kind = kind;
    s->a = (short)a;
    s->b = (short)b;
    s->c = c;
    s->name = name;
    // Not PIX_NO_VFLIP: it turns only pictures of more than 30 pixels upside down (textureatlasPrivate.h).
    s->tex = atlasGenTexture(pixels, w, h, PIX_RGBA, "cohpad");
    return s;
}

static int rgba(unsigned argb) { return (int)(argb << 8 | argb >> 24); }

static void put(AtlasTex *tex, float x, float y, float scale_x, float scale_y, unsigned color, float angle)
{
    if (tex && color >> 24)
        display_sprite_ex(tex, 0, x, y, s_shapes.depth, scale_x, scale_y, rgba(color), rgba(color), rgba(color), rgba(color),
                          0, 0, 1, 1, angle, 0, NULL, SSO_SCALE_NONE, H_ALIGN_LEFT, V_ALIGN_TOP);
}

static void put_round(const Shape *s, float x, float y, int side, unsigned color)
{
    float scale = s ? (float)side / s->a : 1;
    if (s)
        put(s->tex, floorf(x - side / 2.f + 0.5f), floorf(y - side / 2.f + 0.5f), scale, scale, color, 0);
}

// An even number of pixels, but not 32, 64, 128 or 256: a picture of just that size stays black, because the
// game uploads only what it had to enlarge (atlasTexToBasicTextureFromPixData).
static int even(float size)
{
    int side = 2 * (int)(size / 2 + 0.5f);
    return side >= 32 && !(side & (side - 1)) ? side + 2 : side;
}

static void draw_disc(void *u, float x, float y, float radius, unsigned color)
{
    int side = even(2 * radius);
    (void)u;
    put_round(shape('d', side, 0, 0, NULL), x, y, side, color);
}

static void draw_circle(void *u, float x, float y, float radius, float width, int dashed, unsigned color)
{
    int side = even(2 * radius + width + 1);
    (void)u;
    put_round(shape('c', side, dashed ? (int)(6 * width / 2 + 0.5f) : 0, (int)(width * 16 + 0.5f), NULL), x, y, side, color);
}

static void draw_shade(void *u, float x, float y, float radius, int alpha)
{
    int side = even(2 * radius);
    (void)u;
    put_round(shape('s', side, 0, 0, NULL), x, y, side, (unsigned)alpha << 24 | 0xffffff);
}

static void draw_pie(void *u, float x, float y, float radius, float part, unsigned color)
{
    int side = even(2 * radius), steps = (int)(part * 64 + 0.5f);
    (void)u;
    if (steps > 0)
        put_round(shape('p', side, 0, steps, NULL), x, y, side, color);
}

// A box of any size from one small picture: its corners as they are, the rest stretched.
static void nine(const Shape *s, int side, float corner, float x, float y, float w, float h, unsigned color)
{
    float cut = ceilf(corner) + 1, part = !s ? 0 : s->a == side ? cut / side : (ceilf((s->c & 0xffff) / 16.f) + 1) / s->a;
    float xs[4], ys[4], us[4] = { 0, part, 1 - part, 1 };
    AtlasTex *tex = s ? s->tex : NULL;
    int i, j;
    if (!tex)
        return;
    x = floorf(x + 0.5f);
    y = floorf(y + 0.5f);
    w = floorf(w + 0.5f);
    h = floorf(h + 0.5f);
    xs[0] = x; xs[1] = x + cut; xs[2] = x + w - cut; xs[3] = x + w;
    ys[0] = y; ys[1] = y + cut; ys[2] = y + h - cut; ys[3] = y + h;
    for (j = 0; j < 3; j++)
        for (i = 0; i < 3; i++)
            if (xs[i + 1] > xs[i] && ys[j + 1] > ys[j])
                display_sprite_ex(tex, 0, xs[i], ys[j], s_shapes.depth, (xs[i + 1] - xs[i]) / tex->width, (ys[j + 1] - ys[j]) / tex->height,
                                  rgba(color), rgba(color), rgba(color), rgba(color), us[i], us[j], us[i + 1], us[j + 1], 0, 0, NULL,
                                  SSO_SCALE_NONE, H_ALIGN_LEFT, V_ALIGN_TOP);
}

static void draw_box(void *u, float x, float y, float w, float h, float corner, unsigned color)
{
    int side;
    (void)u;
    corner = fminf(corner, fminf(w, h) / 2 - 1);
    side = even(2 * (ceilf(corner) + 2));
    nine(shape('b', side, side, (int)(corner * 16), NULL), side, corner, x, y, w, h, color);
}

static void draw_frame(void *u, float x, float y, float w, float h, float corner, float width, unsigned color)
{
    int side;
    (void)u;
    corner = fminf(corner, fminf(w, h) / 2 - 1);
    side = even(2 * (ceilf(corner) + 2));
    nine(shape('f', side, side, (int)(corner * 16) | (int)(width * 16 + 0.5f) << 16, NULL), side, corner, x, y, w, h, color);
}

static void draw_wedge(void *u, float x, float y, float inner, float outer, int eighth, int line, unsigned color)
{
    int side = even(2 * outer + 2);
    const Shape *s = shape('w', side < 400 ? side : 400, line ? 2 : 0, (int)(inner / outer * 1000), NULL);  // on a large screen one of 400, enlarged
    (void)u;
    if (s)
        put(s->tex, x - side / 2.f, y - side / 2.f, (float)side / s->a, (float)side / s->a, color, eighth * 3.14159265f / 4);
}

static void draw_icon(void *u, const char *name, float x, float y, float size, float width, unsigned color)
{
    int side = even(size);
    (void)u;
    put_round(shape('i', side, 0, (int)(width * 10 + 0.5f), name), x, y, side, color);
}

static void draw_picture(void *u, const void *picture, float x, float y, float radius, int alpha)
{
    AtlasTex *tex = (AtlasTex *)picture;
    (void)u;
    if (tex->width > 0 && tex->height > 0)
        put(tex, x - radius, y - radius, 2 * radius / tex->width, 2 * radius / tex->height, (unsigned)alpha << 24 | 0xffffff, 0);
}

static TTDrawContext *letters(float size, float *scale)
{
    TTDrawContext *context = size < 13 ? &game_12 : size < 16 ? &game_14 : &game_18;
    *scale = size / (size < 13 ? 12 : size < 16 ? 14 : 18);
    return context;
}

static float text_width(void *u, const char *words, float size)
{
    float scale;
    TTDrawContext *context = letters(size, &scale);
    (void)u;
    return (float)str_wd_notranslate(context, scale, scale, words);
}

static void draw_text(void *u, const char *words, float x, float y, float size, int flags, unsigned color)
{
    float scale;
    TTDrawContext *before = font_get(), *context = letters(size, &scale);
    int top = font_color_get_top(), bottom = font_color_get_bottom(), center = CENTER_X;
    (void)u;
    font(context);
    if (flags & CP_LEFT_ALIGN)
        center = 0;
    if (flags & CP_SHADOW) {
        font_color(rgba((color & 0xff000000) >> 1 & 0xff000000), rgba((color & 0xff000000) >> 1 & 0xff000000));
        cprntEx(floorf(x + 1.5f), floorf(y + 1.5f), s_shapes.depth, scale, scale, center | NO_MSPRINT | NO_PREPEND, "%s", words);
    }
    font_color(rgba(color), rgba(color));
    cprntEx(floorf(x + 0.5f), floorf(y + 0.5f), s_shapes.depth, scale, scale, center | NO_MSPRINT | NO_PREPEND, "%s", words);
    font(before);
    font_color(top, bottom);
}

static const char *s_message;

void cohPadMessage(const char *words) { s_message = words; }

void cohPadDraw(void)
{
    static const CpCanvas canvas = {
        NULL, 0, 0, draw_disc, draw_circle, draw_shade, draw_pie, draw_box, draw_frame, draw_wedge, draw_icon, draw_picture, draw_text, text_width,
    };
    CpCanvas here = canvas;
    CpSpot edges;
    Entity *e = playerPtr();
    int width = 0, height = 0, tray, slot, unscaled, editing = s_edit.open && s_input.in_world;
    const char *message = s_message;

    s_message = NULL;
    if ((!message && !editing && (s_on != 1 || !s_input.connected)) || loadingScreenVisible())
        return;
    windowClientSize(&width, &height);
    here.width = (float)width;
    here.height = (float)height;
    if (s_input.in_world && e) {
        memset(s_view.slot, 0, sizeof(s_view.slot));
        for (tray = 0; tray < 3; tray++)
            for (slot = 0; slot < 10; slot++)
                cohPadTraySlot(tray, slot, &s_view.slot[tray][slot]);
        s_view.side = ENT_IS_IN_PRAETORIA(e) ? 2 : ENT_IS_VILLAIN(e) ? 1 : 0;
        s_view.named = cohPadNamed;
    }
    s_view.hero_list = isMenu(MENU_LOGIN);
    s_shapes.made = 0;
    s_shapes.frugal = editing && s_edit.page == CP_EDIT_SHOWN;
    s_shapes.depth = s_input.ring >= 0 ? s_ring_depth : s_input.in_world ? DEEPEST : s_ring_depth;
    unscaled = is_scrn_scaling_disabled();
    set_scrn_scaling_disabled(1);
    if (message) {
        s_shapes.depth = s_ring_depth;
        cpHudMessage(&here, message, 66);
    } else if (editing) {
        s_shapes.depth = s_ring_depth;
        cpEditDraw(&s_edit, &here, &s_view);
    } else
        cpHudDraw(&here, &s_input, &s_view);
    if (!message && !editing && s_input.in_world && s_input.dialog && front_edges(front(), &edges)) {
        s_shapes.depth = s_ring_depth;
        cpHudHelp(&here, &s_input, edges.left, edges.top, edges.right, edges.bottom);
    }
    set_scrn_scaling_disabled(unscaled);
}
