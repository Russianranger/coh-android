// What the game calls of the controller layer, and what the layer asks UI/uiTray.c (cohpad_game.c).
#ifndef COHPAD_GAME_H
#define COHPAD_GAME_H

#ifdef __cplusplus
extern "C" {
#endif

struct CpAction;
struct CpEntry;
struct CpSlot;

void cohPadFrame(int focus);        // once a frame from inpUpdate; focus 0: another window has the keyboard
void cohPadLook(int *dx, int *dy, float mouse_speed);       // adds the right stick's turning to the mouse's motion
void cohPadDraw(void);              // once a frame from serve_menus
int cohPadWanted(void);             // this layer reads the controllers, not the game's own joystick support
int cohPadActive(void);             // a controller is there
int cohPadPointer(int *x, int *y);  // 1 and where: the pointer is the controller's, not the system's
void cohPadPointerOff(void);        // the system's pointer moved: it counts again
// Something to click is here, from mouseCollision. `link`: what one link has in common that is drawn in several pieces.
void cohPadSpot(const void *link, float left, float top, float right, float bottom);
void cohPadField(float left, float top, float right, float bottom);     // a text field: what was drawn around it is none
// Here the wheel scrolls, sideways or not; which way there is more.
void cohPadScrolls(float left, float top, float right, float bottom, int up, int down, int sideways);
enum { COHPAD_SCREEN = -1, COHPAD_POPUP = -2, COHPAD_WINDOWS = -9 };
void cohPadSpotsOf(int group);      // what is drawn from now on: one of these, or a window's number; _WINDOWS: gCurrentWindefIndex's
int cohPadTurns(int next);          // from a full-screen menu's Next and Back buttons: 1 when the controller asks for it
void cohPadMessage(const char *words);      // a line in a box in this frame, with or without a controller
void cohPadEdit(void);              // open the button editor
void cohPadGo(void);                // open the page of places and commands
int cohPadEditing(void);            // one of the two is open: the mouse and the keyboard are not the game's

// A timer: when it began, never 0, which stands for one that does not run; and the milliseconds since then. These have a
// sign because the clock stands still for some frames under Wine, and the beginning can lie one ahead of it.
#define COHPAD_NOW() (GetTickCount() | 1)
#define COHPAD_SINCE(began) ((int)(GetTickCount() - (began)))

// In win/input.c: clicks, keys and the wheel, as if the devices had sent them.
void inpPadUsed(void);              // the player did something in this frame
void inpPadMouseButton(int right, int down);
void inpPadMouseMoved(int dx, int dy);
void inpPadMouseHeld(void);
void inpPadWheel(int up);
void inpPadKey(int key, int down);
int inpPadTake(int *wheel);         // for the button editor: what the mouse and the keyboard did goes there, not to the game

// In UI/uiDialog.c.
int dialogTakesYesNo(void);

// In pad/cohpad_places.c: what is on that page (CpEditHost in cohpad.h).
int cohPlacesGroup(void *user, int index, char *label, int size);
int cohPlacesEntry(void *user, int group, int index, struct CpEntry *entry);
int cohPlacesUse(void *user, int group, int index);
void cohPlacesTurn(void *user, int group, int index, int way);
void cohPlacesFrame(int in_world);  // once a frame: what is left to do when the hero has arrived
void cohStoryBegins(void);          // UI/uiNet.c: a story of the Architect was chosen to play or to test
int cohStoryMission(void);          // the story the hero plays has a mission for him, begun already or not

// In UI/uiTray.c, beside the functions the trays are drawn with.
void cohPadTraySlot(int tray, int slot, struct CpSlot *out);        // tray 0 to 2 (powexec_slot, _altslot, _alt2slot), slot from 0
int cohPadNamed(void *user, const struct CpAction *action, struct CpSlot *out);     // 0: this hero does not have it
int cohPadHas(int index, char *set, char *name, int size);          // the powers and inspirations of the hero, one by one; 0 at the end

#ifdef __cplusplus
}
#endif
#endif
