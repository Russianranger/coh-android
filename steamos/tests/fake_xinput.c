// A controller for tests: an XInput library that says what a small file says. The file has one line,
//   BUTTONS LX LY RX RY LT RT
// with the buttons in hexadecimal as XInput counts them, sticks from -32768 to 32767 and triggers from 0
// to 255; without the file no controller is there. FAKE_XINPUT names it. See tests/pad.py.
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { WORD buttons; BYTE lt, rt; SHORT lx, ly, rx, ry; } Pad;
typedef struct { DWORD packet; Pad pad; } State;

__declspec(dllexport) DWORD WINAPI XInputGetState(DWORD slot, State *state)
{
    static DWORD packet;
    const char *path = getenv("FAKE_XINPUT");
    char text[96] = "";
    unsigned buttons;
    int lx, ly, rx, ry, lt, rt;
    DWORD length = 0;
    HANDLE file;
    if (slot || !path)
        return ERROR_DEVICE_NOT_CONNECTED;
    file = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return ERROR_DEVICE_NOT_CONNECTED;
    ReadFile(file, text, sizeof(text) - 1, &length, NULL);
    CloseHandle(file);
    if (sscanf(text, "%x %d %d %d %d %d %d", &buttons, &lx, &ly, &rx, &ry, &lt, &rt) != 7)
        return ERROR_DEVICE_NOT_CONNECTED;
    state->packet = ++packet;
    state->pad.buttons = (WORD)buttons;
    state->pad.lt = (BYTE)lt;
    state->pad.rt = (BYTE)rt;
    state->pad.lx = (SHORT)lx;
    state->pad.ly = (SHORT)ly;
    state->pad.rx = (SHORT)rx;
    state->pad.ry = (SHORT)ry;
    return ERROR_SUCCESS;
}
