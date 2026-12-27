// The controller layer of the PC client: the Thor app's ConsolePort-style controls, inside the game.
//
// On the Thor these controls are Java classes (Cp*.java) that press spare keys and draw over the
// game's picture. Here the game does it itself: it reads the controller, runs the commands and draws
// the buttons with its own sprites. The rules, the default layout, the look and the layout file
// (consoleport.json) are the Thor's; android/interactive/.../CpInput.java, CpScheme.java, CpAction.java
// and CpHudView.java say why each is as it is.
//
//   cohpad_scheme.c   what a button can do, and the layout file
//   cohpad_input.c    buttons and sticks to commands
//   cohpad_spots.c    the D-pad in menus and windows: from one thing to click to the next
//   cohpad_hud.c      the buttons on the screen, on an abstract canvas
//   cohpad_edit.c     the button editor, on the same canvas
//   cohpad_shapes.c   circles, boxes and icons as pixels
//   cohpad_game.c     the game's side: the controller, the powers, the sprites
//
// Only the last one knows the game. steamos/tests/test_controller.py compiles the others on their own.
#ifndef COHPAD_H
#define COHPAD_H

#ifdef __cplusplus
extern "C" {
#endif

// ---- buttons, sets, rings ----------------------------------------------------------------------

typedef enum CpButton {
    CP_DUP, CP_DLEFT, CP_DRIGHT, CP_DDOWN, CP_A, CP_B, CP_X, CP_Y, CP_LB, CP_RB, CP_L3, CP_R3, CP_VIEW,
    CP_BINDABLE,                // the thirteen above carry actions
    CP_START = CP_BINDABLE,     // always the game's menu
    CP_LT, CP_RT,               // held: another set of actions
    CP_BUTTONS
} CpButton;

enum { CP_SETS = 4 };           // no trigger, LT, RT, LT and RT
enum { CP_SLICES = 8 };         // slice 0 at the top, clockwise

typedef enum CpRingId { CP_TRAVEL, CP_INSPIRATIONS, CP_PETS, CP_WINDOWS, CP_RINGS } CpRingId;

// ---- actions -----------------------------------------------------------------------------------

typedef enum CpKind { CP_NOTHING, CP_COMMAND, CP_RING, CP_NATIVE } CpKind;

typedef enum CpNative {
    CP_MOUSE_LEFT, CP_MOUSE_RIGHT, CP_ESCAPE, CP_TAB,       // held as long as the button
    CP_ENTER, CP_CHAT, CP_KEYBOARD, CP_MENU, CP_WHEEL_UP, CP_WHEEL_DOWN, CP_LOOK_TOGGLE,
    CP_CHAT_CLOSE,                                          // not in a layout: used by the chat line, menus and windows
    CP_UP, CP_DOWN, CP_LEFT, CP_RIGHT,                      // the cursor goes to the next thing to click there
    CP_CLOSE, CP_YES,                                       // close the window in front, say yes to it
    CP_PLACES,                                              // the page of places and commands
    CP_NATIVES
} CpNative;

typedef struct CpAction {
    CpKind kind;
    char id[56];                // as in the layout file, "slot:3" or "power:Fly"
    char label[56];
    char command[64];           // CP_COMMAND: what the game runs
    const char *icon;           // a name cpIconPath knows
    const char *group;
    unsigned color;             // 0xRRGGBB
    int hold;                   // CP_COMMAND: runs as long as the button is held ("+up")
    int target;                 // CP_RING: a CpRingId; CP_NATIVE: a CpNative
    int tray, slot;             // a tray slot: tray 0 to 2, slot 1 to 10; else -1 and 0
    int named;                  // 1 a power by name, 2 an inspiration by name: `label` is the name
} CpAction;

int cpActionFind(CpAction *action, const char *id);         // 0 and CP_NOTHING when the id is unknown
void cpActionOf(CpAction *action, int native);              // the action of a CpNative that a layout can have
int cpActionCatalog(int index, CpAction *action);           // every action an editor can offer, in order; 0 at the end
const char *cpButtonName(int button);                       // as in the layout file: "DpadUp", "L1", "Select"
const char *cpButtonLabel(int button);                      // for people: "D-pad up", "LB", "View"
const char *cpSetLabel(int set);
const char *cpRingName(int ring);                           // as in the layout file: "travel"
const char *cpRingLabel(int ring);

// ---- layouts -----------------------------------------------------------------------------------

typedef enum CpTheme { CP_THEME_AUTO, CP_THEME_HERO, CP_THEME_VILLAIN } CpTheme;

typedef struct CpLayout {
    CpAction button[CP_BINDABLE][CP_SETS];
    CpAction slice[CP_RINGS][CP_SLICES];
    int hud;                    // show the buttons
    int swap;                   // the big icons show the held set
    int petals;                 // the small icons of the other sets
    int hold;                   // a ring closes when its button is let go
    int pointer_wake;           // the cursor's buttons for a while after it moved
    int look, look_speed;       // start in mouse look; degrees a second at full deflection
    float scale, opacity;
    float x, y;                 // the buttons' place: a part of the screen from the bottom middle
    int theme;
} CpLayout;

enum { CP_LAYOUT_MAX = 64 * 1024 };

void cpLayoutDefault(CpLayout *layout);
// The text of a layout file. Returns NULL when it was taken, else what is wrong (the layout is unchanged then).
const char *cpLayoutParse(CpLayout *layout, const char *text);
int cpLayoutText(const CpLayout *layout, char *text, int size);     // the length, or 0 when it does not fit

// ---- from buttons to commands ------------------------------------------------------------------

typedef struct CpPad {          // one look at the controller
    int connected;
    unsigned buttons;           // 1 << CpButton, without the triggers
    float lx, ly, rx, ry;       // -1 to 1, right and down positive
    float lt, rt;               // 0 to 1
} CpPad;

enum { CP_ASKS = 1, CP_CHOICE, CP_TELLS };  // a yes and a no; answers of its own, only to be clicked; just an "OK"

typedef struct CpWorld {        // what the game is doing
    int in_world;               // a hero is in a zone and no full-screen menu is up
    int dialog;                 // a window that wants the cursor is open
    int answer;                 // it is a question: CP_ASKS, or one of the others below
    int windows;                // how many windows are open that the player opened to use them by hand
    int chat;                   // the chat line has the keyboard
    int building;               // a base is being built: its windows, and the ground between them to click on
    int height;                 // of the screen, in pixels
} CpWorld;

typedef struct CpOutput {       // what the layer asks the game to do
    void *user;
    void (*command)(void *user, const char *command, int down);     // down 0 only for a command that is held
    void (*native)(void *user, int what, int down);                 // down 0 only for the four that are held
    void (*cursor)(void *user, float dx, float dy);                 // pixels
} CpOutput;

typedef struct CpInput {
    CpOutput out;
    CpLayout layout;
    unsigned now;
    int connected, in_world, dialog, answer, windows, chat, building;
    int held[CP_BUTTONS];
    unsigned flash[CP_BUTTONS];         // the press shows until then
    int walking[4];                     // forward, back, left, right
    int command_of[CP_BUTTONS];         // the set whose command the button holds + 1, else 0
    int native_of[CP_BUTTONS];          // the output the button holds + 1, else 0
    int ring, ring_opener, ring_slice, ring_stays;      // ring -1: none is open
    unsigned ring_since;
    int stick_busy;                     // the right stick chose a slice: it does nothing else until it was let go
    int again, again_what;              // the button that does its CpNative over and over as long as it is held + 1, else 0
    unsigned again_next;
    CpAction tap;                       // held for a moment only: a ring's slice has no button to let go
    unsigned tap_until;
    int look_mode, look_on;             // the player's choice; whether the camera is turning with the stick now
    int look_back;                      // a window took the look away; it comes back when the last one is closed
    float yaw, pitch;                   // degrees a second, while look_on
    unsigned pointer_until, hint_until;
    char hint[80];
} CpInput;

void cpInputStart(CpInput *input, const CpOutput *output);
void cpInputLayout(CpInput *input, const CpLayout *layout);         // everything held is let go first
void cpInputFrame(CpInput *input, const CpPad *pad, const CpWorld *world, unsigned now_ms, float seconds);
int cpInputSet(const CpInput *input);                               // the set the triggers choose
int cpInputPointer(const CpInput *input);                           // some buttons belong to the cursor now ...
int cpInputPointerAction(const CpInput *input, int button);         // ... or to the chat line: what one of them does, a CpNative, or -1
void cpInputWait(CpInput *input, const CpPad *pad);                 // what is down now counts only after it was let go
void cpInputHint(CpInput *input, const char *text);

// ---- the D-pad in menus and windows ------------------------------------------------------------

// Groups beside the game's windows, whose numbers begin at 0.
enum { CP_SCREEN = -1, CP_POPUP = -2, CP_HIDDEN = -3, CP_ANYWHERE = -4 };   // a full-screen menu, a right-click menu, none, every one but the hidden

typedef struct CpSpot {         // something to click, in pixels
    float left, top, right, bottom;
    float line;                 // the height of its first line: a link can have several
    int group;                  // the window it is in
} CpSpot;

// Each returns an index into the list, or -1.
int cpSpotAt(const CpSpot *list, int count, int group, float x, float y);
int cpSpotNext(const CpSpot *list, int count, int group, const CpSpot *within, float x, float y, int dx, int dy);  // within: NULL or a box
int cpSpotRound(const CpSpot *list, int count, int group, float x, int dy);     // nothing is left that way: from the other end
int cpSpotFirst(const CpSpot *list, int count, int group);          // where reading begins
int cpSpotNearest(const CpSpot *list, int count, int group, const CpSpot *within, float x, float y);
void cpSpotPlace(const CpSpot *spot, int dy, float *x, float *y);   // where on it the pointer goes, coming from *x, *y

// ---- the buttons on the screen -----------------------------------------------------------------

typedef struct CpSlot {         // what a tray slot holds
    int filled;
    int ready;                  // 0 to 1000: recharged
    int active, automatic, tired;       // a toggle that is on; the automatic power; not enough endurance
    char name[48];
    const void *picture;        // the game's own picture of it
} CpSlot;

typedef struct CpView {         // what the display shows besides the input's state
    CpSlot slot[3][10];
    int side;                   // 0 hero, 1 villain, 2 in Praetoria
    int hero_list;              // the full-screen menu is the login or the list of heroes
    // The state of a power or an inspiration bound by name; 0 when the hero does not have it.
    int (*named)(void *user, const CpAction *action, CpSlot *slot);
    void *user;
} CpView;

enum { CP_LEFT_ALIGN = 1, CP_SHADOW = 2 };

typedef struct CpCanvas {       // colours are 0xAARRGGBB, places and sizes are pixels
    void *user;
    float width, height;
    void (*disc)(void *user, float x, float y, float radius, unsigned color);
    void (*circle)(void *user, float x, float y, float radius, float width, int dashed, unsigned color);
    void (*shade)(void *user, float x, float y, float radius, int alpha);       // light above left, dark at the rim
    void (*pie)(void *user, float x, float y, float radius, float part, unsigned color);    // clockwise from the top
    void (*box)(void *user, float x, float y, float w, float h, float corner, unsigned color);
    void (*frame)(void *user, float x, float y, float w, float h, float corner, float width, unsigned color);
    void (*wedge)(void *user, float x, float y, float inner, float outer, int eighth, int line, unsigned color);
    void (*icon)(void *user, const char *name, float x, float y, float size, float width, unsigned color);
    void (*picture)(void *user, const void *picture, float x, float y, float radius, int alpha);
    void (*text)(void *user, const char *text, float x, float y, float size, int flags, unsigned color);    // y: base line
    float (*text_width)(void *user, const char *text, float size);
} CpCanvas;

void cpHudDraw(const CpCanvas *canvas, const CpInput *input, const CpView *view);
void cpHudMessage(const CpCanvas *canvas, const char *words, float from_below);     // one line in a box; from_below: of 800
// What the buttons do in a window: below it, or above it where there is no room. The window's edges, in pixels.
void cpHudHelp(const CpCanvas *canvas, const CpInput *input, float left, float top, float right, float bottom);
void cpHudAbbreviation(const char *name, char *letters);            // at most two capitals and a zero
// The parts of it for the button editor. `scale`: pixels for one of the design's.
void cpHudSign(const CpCanvas *canvas, int button, float x, float y, float size);
void cpHudAction(const CpCanvas *canvas, const CpView *view, const CpAction *action, float x, float y, float radius);
void cpHudRing(const CpCanvas *canvas, const CpView *view, const CpLayout *layout, int ring, int slice, const char *below, float x, float y, float scale);

// ---- the button editor -------------------------------------------------------------------------

typedef struct CpEntry {        // a row of the page of places and commands
    char name[64], note[100];
    char value[24];             // what left and right change; empty: nothing
    int off;                    // not now; the note says why or when
} CpEntry;

typedef struct CpEditHost {     // what the editor asks the game for
    void *user;
    // The hero's powers, one power set after the other, then what inspirations he has (`set` is empty). 0 at the end.
    int (*power)(void *user, int index, char *set, char *name, int size);
    // The layouts that can be taken over: the one for all heroes and those of other heroes. `layout` NULL: only the name.
    int (*other)(void *user, int index, char *name, int size, CpLayout *layout);
    void (*first)(void *user, CpLayout *layout);                        // as it is before anything was saved
    int (*save)(void *user, const CpLayout *layout, int everyone);      // for this hero, and for all without one of their own; 0: it failed
    // The page of places and commands: its groups, their rows (0 at the end), A on a row (1: the page closes), left and right.
    int (*group)(void *user, int index, char *label, int size);
    int (*entry)(void *user, int group, int index, CpEntry *entry);
    int (*use)(void *user, int group, int index);
    void (*turn)(void *user, int group, int index, int way);
} CpEditHost;

typedef enum CpEditPage { CP_EDIT_BUTTONS, CP_EDIT_LIST, CP_EDIT_MENU, CP_EDIT_SHOWN, CP_EDIT_RING, CP_EDIT_OTHERS, CP_EDIT_GO, CP_EDIT_PAGES } CpEditPage;
enum { CP_EDIT_THINGS = 640, CP_EDIT_GROUPS = 64, CP_EDIT_PLACES = 80 };

typedef struct CpEdit {
    const CpEditHost *host;
    int open;
    CpEditPage page;
    CpLayout next, before;      // what is being changed, and what the hero had when the editor opened
    int own;                    // the hero's layout was: 2 his own, 1 the one for all, 0 none of the two
    char hero[48];
    unsigned held, now;         // the buttons that are down, by CpButton
    int trigger, set;           // the triggers that are down; the set the page of the buttons shows
    int tapped;                 // a finger chose that set: it stays without a trigger
    unsigned show_until;        // ... or it is the one of the button that was just changed, for a moment
    int stick_busy;             // a stick is still where it was on the page before: it does nothing until it was let go
    int again;                  // the D-pad's direction that repeats + 1, else 0
    unsigned again_at;
    int row[CP_EDIT_PAGES], first[CP_EDIT_PAGES];       // of each page: the chosen row, and the first one that is seen
    int button, button_set;     // what was changed last or is being changed: a button of a set ...
    int ring, slice;            // ... or a place in a ring ...
    int in_ring;                // ... when this says so
    int groups, group, first_group, things;
    struct { char label[48]; int from, count; } list[CP_EDIT_GROUPS];
    char thing[CP_EDIT_THINGS][56];                 // ids
    struct { float left, top, right, bottom; short what, which; } place[CP_EDIT_PLACES];    // for a finger or the mouse
    int places;
    const char *trouble;
    CpInput shown;              // for the page that shows the display as it will be
} CpEdit;

void cpEditOpen(CpEdit *edit, const CpEditHost *host, const CpLayout *layout, int own, const char *hero);
void cpEditGo(CpEdit *edit, const CpEditHost *host, const char *hero);     // the page of places and commands, where it was left
void cpEditFrame(CpEdit *edit, const CpPad *pad, unsigned now_ms);
void cpEditBack(CpEdit *edit);                                          // the Escape key
void cpEditClick(CpEdit *edit, float x, float y);                       // on what was drawn last
void cpEditWheel(CpEdit *edit, int up);
void cpEditDraw(CpEdit *edit, const CpCanvas *canvas, const CpView *view);

// ---- pixels ------------------------------------------------------------------------------------

// Each fills width x height RGBA pixels, rows from the top. All but the shade are white with the
// shape in the alpha channel, to be coloured when they are drawn.
const char *cpIconPath(const char *name);                           // SVG path data on a 24 x 24 field; the star when unknown
void cpShapeIcon(unsigned char *rgba, int side, const char *name, float width);     // width of the line, of 24
void cpShapeDisc(unsigned char *rgba, int side);                    // touches the sides
void cpShapeCircle(unsigned char *rgba, int side, float width, int dashed);         // width in pixels
void cpShapeShade(unsigned char *rgba, int side);
void cpShapePie(unsigned char *rgba, int side, float part);
void cpShapeBox(unsigned char *rgba, int width, int height, float corner, float line);      // line 0: filled
void cpShapeWedge(unsigned char *rgba, int side, float inner, int line);            // the top eighth of a ring; inner: part of the outer radius

#ifdef __cplusplus
}
#endif
#endif
