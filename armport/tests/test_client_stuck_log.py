"""Client patch 0154: where the game's main thread is when a frame does not end.

CI, 14.0.22: a saved hero's session lost its connection after single frames of 177 s and of 220 s in
which the client used a whole processor (runs 52787763885 and 52802618027), and nothing said what
those frames did. The client now keeps the names of the timer marks its main thread is inside, and a
thread that only sleeps writes them when no frame was counted for ten seconds (ARMPORT_STUCK_V1).
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'armport/app'), str(ROOT / 'android/guest')]
import interactive_host as host  # noqa: E402

PATCH = ROOT / 'armport/patches/0154-armport-stuck-frame-log.patch'
HEADER = 'Game/src/graphics/armport_frame_rate_log.h'
TIMING = 'libs/UtilitiesLib/include/utilitieslib/utils/timing.h'
QUEUE = 'Game/src/render/thread/rt_queue.c'


def sections(text):
    parts = {}
    for part in text.split('\ndiff --git ')[1:] if not text.startswith('diff --git ') else ('\n' + text).split('\ndiff --git ')[1:]:
        parts[re.search(r'^\+\+\+ b/(\S+)$', part, re.M).group(1)] = part
    return parts


def added(part):
    return '\n'.join(line[1:] for line in part.splitlines() if line.startswith('+') and not line.startswith('+++')) + '\n'


STAND_INS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
typedef unsigned long DWORD;
typedef void *LPVOID;
typedef void *HANDLE;
typedef void *HMODULE;
#define WINAPI
#define FALSE 0
typedef struct { DWORD dwLowDateTime, dwHighDateTime; } FILETIME;
typedef union { long long QuadPart; } LARGE_INTEGER;
typedef struct { void *BaseAddress, *AllocationBase; size_t RegionSize; DWORD State, Protect, Type; } MEMORY_BASIC_INFORMATION;
/* Windows on AArch64: the flags and Cpsr, x0 to x30, the stack pointer, the program counter, then the rest. */
typedef struct { unsigned int ContextFlags, Cpsr; unsigned long long X[31], Sp, Pc; unsigned char rest[0x280]; } CONTEXT;
#define CONTEXT_CONTROL 0x400001
#define CONTEXT_INTEGER 0x400002
#define MEM_COMMIT 0x1000
#define MEM_IMAGE 0x1000000
#define PAGE_NOACCESS 1
#define PAGE_GUARD 0x100
#define PAGE_EXECUTE 0x10
#define PAGE_EXECUTE_READ 0x20
#define PAGE_EXECUTE_READWRITE 0x40
#define PAGE_EXECUTE_WRITECOPY 0x80
#define DUPLICATE_SAME_ACCESS 2
#define TH32CS_SNAPTHREAD 4
#define INVALID_HANDLE_VALUE ((HANDLE)(size_t)-1)
#define THREAD_QUERY_INFORMATION 0x40
#define THREAD_SUSPEND_RESUME 2
#define THREAD_GET_CONTEXT 8
typedef struct { DWORD dwSize, cntUsage, th32ThreadID, th32OwnerProcessID; long tpBasePri, tpDeltaPri; DWORD dwFlags; } THREADENTRY32;
#define ARMPORT_STUCK_PLACES 1      /* this machine need not be AArch64: the CONTEXT above is */
static DWORD fake_thread = 7;
static int sleeps, threads, held, holds;
static long long fake_ticks;        /* the performance counter: 1000 a second */
static unsigned long long fake_stack[48] __attribute__((aligned(16))), fake_main_stack[8] __attribute__((aligned(16)));
static char fake_exe[0x4000] __attribute__((aligned(16))), fake_dll[0x4000] __attribute__((aligned(16)));
#define EXE(offset) ((unsigned long long)(size_t)fake_exe + (offset))
#define DLL(offset) ((unsigned long long)(size_t)fake_dll + (offset))
#define THREAD(id) ((HANDLE)(size_t)(0x100 + (id)))
static DWORD GetCurrentThreadId(void) { return fake_thread; }
static HANDLE GetCurrentThread(void) { return THREAD(fake_thread); }
static HANDLE GetCurrentProcess(void) { return (HANDLE)(size_t)1; }
static int DuplicateHandle(HANDLE a, HANDLE b, HANDLE c, HANDLE *out, DWORD d, int e, DWORD f)
{
    assert(a == c && !d && !e && f == DUPLICATE_SAME_ACCESS);
    *out = b;
    return 1;
}
static int QueryPerformanceCounter(LARGE_INTEGER *value) { value->QuadPart = fake_ticks; return 1; }
static int QueryPerformanceFrequency(LARGE_INTEGER *value) { value->QuadPart = 1000; return 1; }
static void fake_ms(FILETIME *time, unsigned long long ms)
{
    time->dwLowDateTime = (DWORD)((ms * 10000) & 0xffffffffu);
    time->dwHighDateTime = (DWORD)((ms * 10000) >> 32);
}
static int GetThreadTimes(HANDLE thread, FILETIME *c, FILETIME *e, FILETIME *kernel, FILETIME *user)
{
    if (thread == THREAD(7)) { fake_ms(kernel, 20); fake_ms(user, 300); return 1; }                 /* the main thread waits */
    if (thread == THREAD(9)) { fake_ms(kernel, 0); fake_ms(user, 1000ull * sleeps); return 1; }     /* the drawing thread computes */
    /* a loader thread: half a second so far, then a processor of its own after the thirtieth second */
    if (thread == THREAD(12)) { fake_ms(kernel, 0); fake_ms(user, 500 + (sleeps > 30 ? 1000ull * (sleeps - 30) : 0)); return 1; }
    return 0;
}
/* Windows' list of threads: three of the client (process 77) and one of another program. */
static const DWORD fake_listed[4][2] = {{7, 77}, {5, 66}, {9, 77}, {12, 77}};
static int fake_cursor, snapshots, opened, closed;
static DWORD GetCurrentProcessId(void) { return 77; }
static HANDLE CreateToolhelp32Snapshot(DWORD what, DWORD process) { assert(what == TH32CS_SNAPTHREAD && !process && !held); snapshots++; return (HANDLE)(size_t)0x500; }
static int fake_listing(THREADENTRY32 *entry)
{
    assert(entry->dwSize == sizeof(*entry));
    if (fake_cursor >= 4) return 0;
    entry->th32ThreadID = fake_listed[fake_cursor][0];
    entry->th32OwnerProcessID = fake_listed[fake_cursor][1];
    fake_cursor++;
    return 1;
}
static int Thread32First(HANDLE snapshot, THREADENTRY32 *entry) { assert(snapshot == (HANDLE)(size_t)0x500); fake_cursor = 0; return fake_listing(entry); }
static int Thread32Next(HANDLE snapshot, THREADENTRY32 *entry) { assert(snapshot == (HANDLE)(size_t)0x500); return fake_listing(entry); }
static HANDLE OpenThread(DWORD access, int inherit, DWORD id)
{
    assert(!inherit && !held && (access == THREAD_QUERY_INFORMATION
                                 || access == (THREAD_QUERY_INFORMATION | THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT)));
    opened++;
    return THREAD(id);
}
static int GetProcessTimes(HANDLE process, FILETIME *c, FILETIME *e, FILETIME *kernel, FILETIME *user)
{
    fake_ms(kernel, 20);
    fake_ms(user, 1000ull * sleeps + 500);
    return 1;
}
static DWORD SuspendThread(HANDLE thread) { assert(!held && thread); held = 1; holds++; return 0; }
static DWORD ResumeThread(HANDLE thread) { assert(held); held = 0; return 1; }
static int GetThreadContext(HANDLE thread, CONTEXT *context)
{
    int i;
    assert(held && context->ContextFlags == (CONTEXT_CONTROL | CONTEXT_INTEGER));
    for (i = 0; i < 31; i++)
        context->X[i] = 0x100 + i;
    if (thread == THREAD(9)) {
        /* three frame records: a caller in the client, its caller in a library, then a place in no module */
        fake_stack[8] = (unsigned long long)(size_t)&fake_stack[16]; fake_stack[9] = EXE(0x2222);
        fake_stack[16] = (unsigned long long)(size_t)&fake_stack[32]; fake_stack[17] = DLL(0x3333);
        fake_stack[32] = 0; fake_stack[33] = 0x7777;
        /* and on its stack: a return into the client's code, a pointer to the client's data, the
         * same return again (said once) and an older call's; the words of the records above that
         * are no instruction's address (an instruction is at a multiple of four) or a library's */
        fake_stack[1] = EXE(0x1114); fake_stack[2] = EXE(0x3100);
        fake_stack[10] = EXE(0x1114); fake_stack[20] = EXE(0xabc);
        context->Sp = (unsigned long long)(size_t)&fake_stack[0];
        context->X[29] = (unsigned long long)(size_t)&fake_stack[8];
        context->X[30] = EXE(0x1111);
        context->Pc = EXE(0x1000);
        return 1;
    }
    if (thread == THREAD(12)) {
        /* the loader thread: in the client's code, called from the client's code */
        fake_main_stack[6] = EXE(0x2a00);
        context->Sp = (unsigned long long)(size_t)&fake_main_stack[5];
        context->X[29] = 0;
        context->X[30] = EXE(0x2804);
        context->Pc = EXE(0x2800);
        return 1;
    }
    /* the main thread: in a library, with a frame pointer that is no frame record */
    fake_main_stack[4] = EXE(0x500);
    context->Sp = (unsigned long long)(size_t)&fake_main_stack[0];
    context->X[29] = (unsigned long long)(size_t)&fake_main_stack[0] + 4;
    context->X[30] = EXE(0x500);
    context->Pc = DLL(0x10);
    return 1;
}
static size_t VirtualQuery(const void *address, MEMORY_BASIC_INFORMATION *memory, size_t size)
{
    const char *at = (const char *)address;
    assert(size == sizeof(*memory));
    memset(memory, 0, sizeof(*memory));
    if ((at >= fake_exe && at < fake_exe + sizeof(fake_exe)) || (at >= fake_dll && at < fake_dll + sizeof(fake_dll))) {
        memory->AllocationBase = at < fake_exe + sizeof(fake_exe) && at >= fake_exe ? fake_exe : fake_dll;
        memory->State = MEM_COMMIT; memory->Type = MEM_IMAGE;
        /* the client's file: three pages of code, then one of data */
        memory->Protect = memory->AllocationBase == fake_exe && at >= fake_exe + 0x3000 ? 4 : PAGE_EXECUTE_READ;
        return size;
    }
    if (at >= (const char *)fake_stack && at < (const char *)fake_stack + sizeof(fake_stack)) {
        memory->BaseAddress = memory->AllocationBase = fake_stack; memory->RegionSize = sizeof(fake_stack);
        memory->State = MEM_COMMIT; memory->Protect = 4; memory->Type = 0x20000;
        return size;
    }
    if (at >= (const char *)fake_main_stack && at < (const char *)fake_main_stack + sizeof(fake_main_stack)) {
        memory->BaseAddress = memory->AllocationBase = fake_main_stack; memory->RegionSize = sizeof(fake_main_stack);
        memory->State = MEM_COMMIT; memory->Protect = 4; memory->Type = 0x20000;
        return size;
    }
    return 0;
}
/* A module's name is asked only when its thread runs again. */
static HMODULE GetModuleHandleA(const char *name) { assert(!name && !held); return fake_exe; }
static DWORD GetModuleFileNameA(HMODULE module, char *path, DWORD size)
{
    assert(module == (HMODULE)fake_dll && !held && size >= 64);
    strcpy(path, "C:\\windows\\system32\\open gl32.dll");
    return (DWORD)strlen(path);
}
static void fake_second(void);
static void Sleep(DWORD ms) { assert(ms == 1000); sleeps++; fake_second(); }
static HANDLE CreateThread(void *a, size_t b, DWORD (*f)(LPVOID), LPVOID p, DWORD c, DWORD *d) { threads++; return (HANDLE)1; }
static int CloseHandle(HANDLE h) { assert(h && !held); closed++; return 1; }
/* Nothing is written while a thread is held. */
static int fake_fputs(const char *text, FILE *stream) { assert(!held); return fputs(text, stream); }
#define fputs fake_fputs
/* As the game's headers leave the two names for a file that has not included utils.h (stdtypes.h,
 * wininclude.h) and in a debug build: the header must take the plain Win32 ones for its region. */
#define CreateThread include_utils_h_for_threads
#define Sleep(x) {static int *piStatic; timed_Sleep(x, "Sleep(" #x ")", &piStatic);}
'''

SCENES = r'''
/* the watchdog's seconds: 25 without a frame, one frame, 12 without, a frame, then the launch ends */
static void fake_second(void)
{
    fake_ticks += 1000;
    if (sleeps == 26 || sleeps == 39) armport_phase_frames++;
    if (sleeps == 40) armport_phase_on = 0;
}
int main(int argc, char **argv)
{
    char line[1040], small[100];
    ArmportPhaseThread *mine = &armport_phase_threads[0], *drawing = &armport_phase_threads[1];
    int i, n;
    if (argc > 1) setenv("ARMPORT_STUCK_LOG", argv[1], 1);
    assert(armport_phase_on == 0);
    armportPhasePush("before the switch");          /* without the launch's word nothing is kept */
    armportStuckFrame();
    armportStuckFrame();
    assert(armport_phase_frames == 2);
    if (argc < 2 || strcmp(argv[1], "1")) {
        assert(armport_phase_on == 0 && threads == 0 && mine->id == 0 && mine->depth == 0 && !mine->handle);
        puts("off");
        return 0;
    }
    assert(armport_phase_on == 1 && threads == 1 && mine->id == 7 && mine->handle == THREAD(7) && mine->depth == 0 && drawing->id == 0);
    n = armportStuckLine(line, sizeof(line), 10);
    assert(n > 0 && !strcmp(line, "ARMPORT_STUCK_V1 seconds=10 depth=0 skipped=0 phases=-\n"));
    armportPhasePush("engine_update");
    armportPhasePush("engine_update_net");
    armportPhasePush("commCheck");
    armportPhasePush("SERVER UPDATE (odd name)");
    armportPhasePush(NULL);
    armportStuckLine(line, sizeof(line), 20);
    assert(!strcmp(line, "ARMPORT_STUCK_V1 seconds=20 depth=5 skipped=0 phases=engine_update/engine_update_net/commCheck/SERVER_UPDATE__odd_name_/?\n"));
    fake_thread = 9;                                /* a thread nobody knows: its marks are not the main thread's */
    armportPhasePush("worker"); armportPhasePop(); armportPhasePop(); armportPhaseTop();
    fake_thread = 7;
    assert(mine->depth == 5 && drawing->id == 0);
    armportPhasePop(); armportPhasePop();
    armportStuckLine(line, sizeof(line), 30);
    assert(!strcmp(line, "ARMPORT_STUCK_V1 seconds=30 depth=3 skipped=0 phases=engine_update/engine_update_net/commCheck\n"));
    for (i = 0; i < 9; i++) armportPhasePop();       /* more stops than marks end at none */
    assert(mine->depth == 0);
    for (i = 0; i < 40; i++) armportPhasePush("abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP");
    n = armportStuckLine(line, sizeof(line), 40);    /* the sixteen innermost that were kept, each cut at forty */
    assert(n > 0 && n < (int)sizeof(line) && strstr(line, "depth=40 skipped=16 phases=abcdefghijklmnopqrstuvwxyz0123456789ABCD/"));
    assert(strlen(line) == strlen("ARMPORT_STUCK_V1 seconds=40 depth=40 skipped=16 phases=") + 16 * 40 + 15 + 1);
    armportPhaseTop();                               /* the top of a frame: no mark is open */
    assert(mine->depth == 0);
    for (i = 0; i < 20; i++) armportPhasePush("abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOP");
    memset(small, 'x', sizeof(small));
    n = armportStuckLine(small, 90, 50);             /* a short buffer is never overrun */
    assert(n > 0 && n < 90 && small[n] == 0 && small[95] == 'x');
    assert(armportStuckLine(small, 20, 50) == 0);
    for (i = 28; i < 60; i++) {                      /* nor one that ends anywhere in the line's fixed words */
        memset(small, 'x', sizeof(small));
        n = armportStuckLine(small, i, 50);
        assert(n >= 0 && n < i && small[i] == 'x' && (n == 0 || small[n] == 0));
    }
    armportPhaseTop();
    armportPhasePush("engine_update");

    /* The thread that draws: the first thread other than the main one to name a command. */
    armportStuckWhere(line, sizeof(line), 10, "render", drawing->handle, 1, 1); /* nobody draws yet: no place, no registers, no scan */
    assert(holds == 0);
    fake_thread = 9;
    fake_ticks = 5000;
    armportPhaseRender(31);
    assert(drawing->id == 9 && drawing->handle == THREAD(9) && armport_render_command == 31 && armport_render_began == 5000);
    armportPhasePush("modelDrawDirect");
    armportPhasePush("inner");
    assert(drawing->depth == 2 && mine->depth == 1 && armport_render_done == 0);
    fake_ticks = 5040;
    armportPhaseRender(0);                           /* done: 40 ticks for the one command of kind 31 */
    assert(armport_render_command == 0 && armport_render_done == 1 && armport_render_counts[31] == 1 && armport_render_ticks[31] == 40);
    armportPhaseRender(12);                          /* a command starts with none of the last one's marks open */
    assert(drawing->depth == 0);
    fake_ticks = 5047;
    armportPhaseRender(0);
    armportPhaseRender(12);
    fake_ticks = 5050;
    armportPhaseRender(0);
    assert(armport_render_counts[12] == 2 && armport_render_ticks[12] == 10 && armport_render_done == 3);
    fake_thread = 11;                                /* a third thread's command is counted; its marks are nobody's */
    armportPhaseRender(31); armportPhasePush("third"); armportPhaseRender(0);
    assert(armport_render_counts[31] == 2 && armport_render_ticks[31] == 40 && drawing->id == 9 && drawing->depth == 0 && mine->depth == 1);
    fake_thread = 7;                                 /* a command the main thread runs itself leaves the main thread's marks */
    armportPhaseRender(40); armportPhasePush("direct"); armportPhaseRender(0);
    assert(mine->depth == 2 && armport_render_counts[40] == 1 && armport_render_ticks[40] == 0 && armport_render_done == 5);
    armportPhasePop();
    armportPhaseRender(300); armportPhaseRender(0);  /* a number past the table is done, and counted for no kind */
    assert(armport_render_done == 6);
    armportPhasePush("entClientProcess");
    fake_thread = 9;                                 /* and now it starts a command that does not end */
    armportPhaseRender(31);
    armportPhasePush("modelDrawDirect");
    fake_thread = 7;
    n = armportStuckPlace(small, 64, 0x7777);        /* a place in no module is its bare address */
    assert(n == 6 && !strcmp(small, "0x7777"));
    sleeps = 0;
    fflush(stdout);
    opened = closed = 0;
    assert(armportStuckWatch(NULL) == 0 && sleeps == 40 && holds == 7 && !held);
    /* three looks at Windows' list; every handle that was opened for one is closed again */
    assert(snapshots == 3 && opened == 3 * 3 + 1 && closed == snapshots + opened);
    puts("done");
    return 0;
}
'''


class TheMarks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = PATCH.read_text()
        cls.parts = sections(cls.text)

    def test_the_patch_is_the_last_of_the_series_and_touches_ten_files(self):
        series = (ROOT / 'armport/patches/series').read_text().split()
        self.assertEqual((len(series), series[-1]), (154, PATCH.name))
        self.assertEqual(sorted(self.parts), ['Game/CMakeLists.txt', 'Game/src/UI/uiWindows.c', 'Game/src/clientcomm/clientcomm.c',
                                              'Game/src/game.c', HEADER, 'Game/src/graphics/gfx.c', 'Game/src/player/player.c',
                                              QUEUE, 'Game/src/sound/sound_sys.c', TIMING])
        # Nothing of the game is taken away, but the line of the definitions that gains a word.
        removed = {name: [line for line in part.splitlines() if line.startswith('-') and not line.startswith('---')]
                   for name, part in self.parts.items()}
        self.assertEqual({name: lines for name, lines in removed.items() if lines},
                         {'Game/CMakeLists.txt': ['-\t_CRT_SECURE_NO_DEPRECATE)']})

    def test_only_the_game_clients_own_files_mark_and_a_mark_costs_one_test_without_the_switch(self):
        timing = added(self.parts[TIMING])
        self.assertIn('#if defined(ARMPORT_PHASE_MARKS)\n    extern int armport_phase_on;\n    void armportPhasePush(const char *name);\n'
                      '    void armportPhasePop(void);\n    void armportPhaseTop(void);\n    void armportPhaseRender(int command);\n'
                      '    #define ARMPORT_PHASE_PUSH(name) { if(armport_phase_on) armportPhasePush(name); }\n'
                      '    #define ARMPORT_PHASE_POP() { if(armport_phase_on) armportPhasePop(); }\n'
                      '    #define ARMPORT_PHASE_TOP() { if(armport_phase_on) armportPhaseTop(); }\n'
                      '    #define ARMPORT_PHASE_RENDER(command) { if(armport_phase_on) armportPhaseRender(command); }\n'
                      '#else\n    #define ARMPORT_PHASE_PUSH(name)\n    #define ARMPORT_PHASE_POP()\n    #define ARMPORT_PHASE_TOP()\n'
                      '    #define ARMPORT_PHASE_RENDER(command)\n#endif\n', timing)
        # The definition is the game client's own (libraries and tools are built without it).
        self.assertEqual(added(self.parts['Game/CMakeLists.txt']), '\t_CRT_SECURE_NO_DEPRECATE\n\tARMPORT_PHASE_MARKS)\n')
        self.assertEqual(self.text.count('ARMPORT_PHASE_MARKS'), 3)
        # The declarations stand inside the header's C linkage block, before the macros that use them.
        part = self.parts[TIMING]
        self.assertLess(part.index(' C_DECLARATIONS_BEGIN'), part.index('+#if defined(ARMPORT_PHASE_MARKS)'))

    def test_the_games_start_mark_and_its_two_stops_keep_the_names(self):
        part = self.parts[TIMING]
        # One added line in each of the three macros, outside the game's own condition (which is empty in a release build).
        self.assertIn(' #define PERFINFO_AUTO_START_STATIC(locNameStatic,rootStatic,inc){                        \\\n'
                      '+    ARMPORT_PHASE_PUSH(locNameStatic)                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertIn(' #define PERFINFO_AUTO_STOP(){                                                            \\\n'
                      '+    ARMPORT_PHASE_POP()                                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertIn(' #define PERFINFO_AUTO_STOP_CHECKED(locNameParam){                                        \\\n'
                      '     const char* locName = locNameParam;                                                    \\\n'
                      '+    ARMPORT_PHASE_POP()                                                                    \\\n'
                      '     PERFINFO_RUN(', part)
        self.assertEqual((part.count('+    ARMPORT_PHASE_PUSH('), part.count('+    ARMPORT_PHASE_POP()')), (1, 2))

    def test_a_start_the_game_wraps_in_its_profilers_condition_still_has_its_mark(self):
        # Five starts run only with the game's profiler (PERFINFO_RUN around them) while their stops
        # always run. Where the wrapped start does not run, a stand-in keeps the name, so every stop
        # takes away the mark it belongs to: the window whose code runs is one of them.
        timing = added(self.parts[TIMING])
        self.assertIn('#define ARMPORT_PHASE_PUSH_UNPROFILED(name) { if(!(PERFINFO_RUN_CONDITIONS)) { ARMPORT_PHASE_PUSH(name) } }\n', timing)
        # It stands after the game's own condition is defined (the end of PERFINFO_RUN's definition).
        self.assertIn(' }\n #endif\n \n+// ArmPort (patch 0154): a start mark the game wraps in PERFINFO_RUN', self.parts[TIMING])
        windows = self.parts['Game/src/UI/uiWindows.c']
        self.assertIn('                     PERFINFO_AUTO_START("displayChild1", 1);\n'
                      '                 startWindowTimer(gCurrentWindefIndex);\n                 )\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED("displayChild1");                                 // ArmPort (patch 0154)\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(gCurrentWindefIndex));\n', windows)
        self.assertIn('                     PERFINFO_AUTO_START("displayChild2", 1);\n'
                      '                 startWindowTimer(childID);\n                 )\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED("displayChild2");                                 // ArmPort (patch 0154)\n'
                      '+                ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(childID));\n', windows)
        self.assertIn('         PERFINFO_RUN(startWindowTimer(i);)\n'
                      '+        ARMPORT_PHASE_PUSH_UNPROFILED(windows_GetNameByNumber(i));', windows)
        self.assertIn('                 PERFINFO_AUTO_START("repredict > 1000", 1);\n             }\n         );\n'
                      '+        ARMPORT_PHASE_PUSH_UNPROFILED("repredict");', self.parts['Game/src/player/player.c'])
        self.assertIn('         PERFINFO_AUTO_START_STATIC(channelTimers->names[channel], &channelTimers->timers[channel], 1);\n     )\n'
                      '+    ARMPORT_PHASE_PUSH_UNPROFILED("playStream channel");', self.parts['Game/src/sound/sound_sys.c'])
        self.assertEqual(self.text.count('+') and sum(part.count('ARMPORT_PHASE_PUSH_UNPROFILED(') for name, part in self.parts.items()
                                                      if name != TIMING), 7)

    def test_the_server_command_a_packet_is_at_is_a_mark(self):
        # The game's own mark of a command is compiled only with its profiler; the client that ships has none.
        part = self.parts['Game/src/clientcomm/clientcomm.c']
        self.assertIn('         logPacketInfo("SGC: %d, %s", cmd, getServerCmdName(cmd));\n', part)
        self.assertIn('+        ARMPORT_PHASE_PUSH(getServerCmdName(cmd));\n         switch(cmd)\n', part)
        self.assertIn('+        ARMPORT_PHASE_POP();\n+\n         PERFINFO_RUN(\n             if(timer_started)\n', part)
        self.assertEqual((part.count('+        ARMPORT_PHASE_PUSH('), part.count('+        ARMPORT_PHASE_POP();')), (1, 1))

    def test_the_thread_that_draws_says_which_command_it_is_at(self):
        # Run 52835468230: the main thread waited 222 s in windowUpdate for the thread that draws, and
        # nothing said what that thread did. Its dispatcher names the command it starts and says when
        # it is done; both lines stand outside the switch, which has no way out but its end.
        part = self.parts[QUEUE]
        self.assertEqual(added(part), '    ARMPORT_PHASE_RENDER((int)type);    // ArmPort (patch 0154): the command the drawing thread is at\n'
                                      '    ARMPORT_PHASE_RENDER(0);            // ArmPort (patch 0154): done\n')
        self.assertIn('     cmdDispatch_last_data = data;    \n+    ARMPORT_PHASE_RENDER((int)type);', part)
        self.assertIn('     WCW_CheckGLState();\n+    ARMPORT_PHASE_RENDER(0);', part)
        self.assertEqual(self.text.count('ARMPORT_PHASE_RENDER('), 4)       # two uses and the two definitions

    def test_a_frame_starts_with_no_mark_and_is_counted_once(self):
        self.assertEqual(added(self.parts['Game/src/game.c']),
                         '        // ArmPort (patch 0154): no mark is open here, whatever an earlier frame left behind.\n        ARMPORT_PHASE_TOP();\n\n')
        self.assertIn('         autoTimerTickBegin();\n \n+        // ArmPort (patch 0154)', self.parts['Game/src/game.c'])
        self.assertEqual(added(self.parts['Game/src/graphics/gfx.c']),
                         "    armportStuckFrame();    // ArmPort (patch 0154): the watchdog's frame count (armport_frame_rate_log.h)\n")
        self.assertIn('     frame_count++;\n+    armportStuckFrame();', self.parts['Game/src/graphics/gfx.c'])
        # The watchdog and the three functions the marks call are in the one header that owns the real
        # CRT stream, which one file of the client includes.
        header = added(self.parts[HEADER])
        for name in ('int armport_phase_on;', 'void armportPhasePush(const char *name)', 'void armportPhasePop(void)',
                     'void armportPhaseTop(void)', 'void armportPhaseRender(int command)',
                     'static DWORD WINAPI armportStuckWatch(LPVOID unused)', 'static void armportStuckFrame(void)'):
            self.assertEqual(header.count('\n' + name + '\n'), 1, name)
        self.assertIn(' #pragma pop_macro("FILE")', self.parts[HEADER].split('+static void armportStuckFrame(void)')[1])
        # The watchdog is a plain Win32 thread: the game's own words for CreateThread and Sleep are set
        # aside for the header's region and put back after it (the fifth build's first try, run
        # 52816966297, stopped at the build's check of this header: CreateThread was the game's word
        # "include_utils_h_for_threads").
        part = self.parts[HEADER]
        self.assertIn('+#pragma push_macro("CreateThread")\n+#pragma push_macro("Sleep")\n #undef printf\n', part)
        self.assertIn('+#undef CreateThread\n+#undef Sleep\n', part)
        self.assertIn('+#pragma pop_macro("Sleep")\n+#pragma pop_macro("CreateThread")\n #pragma pop_macro("FILE")\n', part)
        self.assertLess(part.index('+#undef Sleep\n'), part.index('+static DWORD WINAPI armportStuckWatch(LPVOID unused)'))
        self.assertLess(part.index('thread = CreateThread(NULL, 0, armportStuckWatch, NULL, 0, NULL);'), part.index('+#pragma pop_macro("Sleep")'))
        # ARMPORT_STUCK_LOG is read once, exactly "1".
        self.assertEqual(header.count('getenv('), 1)
        self.assertIn('        const char *value = getenv("ARMPORT_STUCK_LOG");\n        checked = 1;\n'
                      "        if (value && value[0] == '1' && value[1] == 0) {\n", header)


@unittest.skipUnless(shutil.which('cc'), 'no C compiler here')
class TheWatchdog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        source = Path(cls.folder.name) / 'stuck.c'
        source.write_text(STAND_INS + added(sections(PATCH.read_text())[HEADER]) + SCENES)
        # The header asks Windows for its list of threads (tlhelp32.h); the stand-ins above have those words.
        (Path(cls.folder.name) / 'tlhelp32.h').write_text('')
        cls.binary = Path(cls.folder.name) / 'stuck'
        cls.build = subprocess.run(['cc', '-std=gnu99', '-Wall', '-Wextra', '-Werror=implicit-function-declaration', '-Werror=return-type',
                                    '-Wno-unused-parameter', '-Wno-unused-function', '-g', '-fsanitize=address,undefined',
                                    '-I' + cls.folder.name, str(source), '-o', str(cls.binary)], capture_output=True, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_it(self, *words):
        result = subprocess.run([str(self.binary), *words], capture_output=True, text=True, timeout=60,
                                env={'PATH': '/usr/bin:/bin', 'ASAN_OPTIONS': 'detect_leaks=0'})
        self.assertEqual((result.returncode, result.stderr), (0, ''))
        return result.stdout.splitlines()

    def test_the_block_compiles_without_a_warning(self):
        self.assertEqual((self.build.returncode, self.build.stderr), (0, ''))

    def test_without_the_launchs_word_nothing_is_kept_and_no_thread_is_made(self):
        self.assertEqual(self.run_it(), ['off'])
        self.assertEqual(self.run_it('0'), ['off'])
        self.assertEqual(self.run_it('11'), ['off'])

    MAIN = 'ARMPORT_STUCK_V1 seconds=%d depth=2 skipped=0 phases=engine_update/entClientProcess'
    DRAWING = ('ARMPORT_STUCK_RT_V1 seconds=%d command=31 for_ms=%d done=6 cpu_ms=%d main_ms=320 render_ms=%d busy=%s '
               'depth=1 skipped=0 phases=modelDrawDirect')
    PLACES = ('ARMPORT_STUCK_PC_V1 seconds=%d thread=render places=5 stack=exe+0x1000,exe+0x1111,exe+0x2222,open_gl32.dll+0x3333,0x7777',
              'ARMPORT_STUCK_PC_V1 seconds=%d thread=main places=2 stack=open_gl32.dll+0x10,exe+0x500')
    # Of the stack's words, those that point into the client's code (not its data, not a library, not an odd word), once each.
    SCANS = ('ARMPORT_STUCK_SCAN_V1 seconds=%d thread=render words=48 stack=exe+0x1114,exe+0xabc',
             'ARMPORT_STUCK_SCAN_V1 seconds=%d thread=main words=8 stack=exe+0x500')
    # Every thread Windows knows of the client (the fourth in its list is another program's): how many,
    # their processor time together, and the three that used the most since the last such line.
    THREADS = 'ARMPORT_STUCK_THREADS_V1 seconds=%d threads=3 all_ms=%d main=7 render=9 busy=%s'
    # A third thread that used five seconds or more is said like the two: here the loader, in the client's code.
    OTHER = ('ARMPORT_STUCK_PC_V1 seconds=10 thread=other places=2 stack=exe+0x2800,exe+0x2804', 'registers 10',
             'ARMPORT_STUCK_SCAN_V1 seconds=10 thread=other words=3 stack=exe+0x2a00')
    REGISTERS = re.compile(r'^ARMPORT_STUCK_REG_V1 seconds=(\d+) thread=(?:render|other) sp=[0-9a-f]{6,16} x='
                           + ','.join('%x' % (0x100 + i) for i in range(29)) + r',[0-9a-f]{1,16},[0-9a-f]{6,16}$')

    def a_time(self, seconds, since_the_command_began, busy, all_ms, threads):
        return [self.MAIN % seconds,
                self.DRAWING % (seconds, since_the_command_began * 1000, since_the_command_began * 1000 + 520, since_the_command_began * 1000, busy),
                self.PLACES[0] % seconds, 'registers %d' % seconds, self.SCANS[0] % seconds, self.PLACES[1] % seconds, self.SCANS[1] % seconds,
                self.THREADS % (seconds, all_ms, threads)]

    def lines(self):
        lines = self.run_it('1')
        # The registers hold addresses of this run: their line is checked by its shape.
        return ['registers ' + self.REGISTERS.match(line).group(1) if self.REGISTERS.match(line) else line for line in lines], lines

    def test_marks_are_kept_for_each_thread_and_said_after_ten_seconds_without_a_frame(self):
        self.assertEqual(self.lines()[0], [
            'ARMPORT_STUCK_V1 on=1',
            'ARMPORT_STUCK_PC_V1 seconds=10 thread=render places=0 stack=-',       # asked before any thread drew
            # 25 seconds without a frame: at 10 and at 20 the main thread's marks, the drawing thread's
            # command (with what its commands took since the last time) and marks, where it is, its
            # registers, its stack's words that point into the client's code, and the same two of the
            # main thread; then one line when a frame is counted again.
            *self.a_time(10, 10, '31:40:2,12:10:2,40:0:1', 10820, '9:10000,12:500,7:320'),
            *self.a_time(20, 20, '0:0:0,0:0:0,0:0:0', 20820, '9:10000,0:0,0:0'),
            'ARMPORT_STUCK_V1 ended seconds=25',
            # 12 seconds without a frame, in which the loader thread used six.
            *self.a_time(10, 36, '0:0:0,0:0:0,0:0:0', 42820, '9:16000,12:6000,0:0'), *self.OTHER,
            'ARMPORT_STUCK_V1 ended seconds=12',
            'done'])

    def test_the_hosts_reading_takes_the_clients_lines(self):
        told = '\n'.join(self.lines()[1])
        drawing = lambda seconds, since, busy: (self.DRAWING % (seconds, since * 1000, since * 1000 + 520, since * 1000, busy))[len('ARMPORT_STUCK_RT_V1 '):]
        places = [row.split(' stack=')[1] for row in self.PLACES]
        scans = [row.split(' stack=')[1] for row in self.SCANS]
        self.assertEqual(host.client_stuck(told), {'format': 1, 'asked': True, 'episodes': 2, 'longest_seconds': 25, 'first': [
            {'seconds': 25, 'lines': 2, 'depth': 2, 'phases': 'engine_update/entClientProcess', 'ended': True,
             'render': drawing(10, 10, '31:40:2,12:10:2,40:0:1'), 'render_last': drawing(20, 20, '0:0:0,0:0:0,0:0:0'),
             'render_stack': 'seconds=10 ' + places[0], 'render_stack_last': 'seconds=20 ' + places[0],
             'render_scan': 'seconds=10 ' + scans[0], 'render_scan_last': 'seconds=20 ' + scans[0],
             'main_stack': 'seconds=10 ' + places[1], 'main_stack_last': 'seconds=20 ' + places[1],
             'main_scan': 'seconds=10 ' + scans[1], 'main_scan_last': 'seconds=20 ' + scans[1],
             'threads': 'seconds=10 threads=3 all_ms=10820 main=7 render=9 busy=9:10000,12:500,7:320',
             'threads_last': 'seconds=20 threads=3 all_ms=20820 main=7 render=9 busy=9:10000,0:0,0:0'},
            {'seconds': 12, 'lines': 1, 'depth': 2, 'phases': 'engine_update/entClientProcess', 'ended': True,
             'render': drawing(10, 36, '0:0:0,0:0:0,0:0:0'), 'render_stack': 'seconds=10 ' + places[0], 'render_scan': 'seconds=10 ' + scans[0],
             'main_stack': 'seconds=10 ' + places[1], 'main_scan': 'seconds=10 ' + scans[1],
             'threads': 'seconds=10 threads=3 all_ms=42820 main=7 render=9 busy=9:16000,12:6000,0:0',
             'other_stack': 'seconds=10 exe+0x2800,exe+0x2804', 'other_scan': 'seconds=10 exe+0x2a00'}]})
        # A failed session's details have the drawing thread's lines of the longest time.
        longest = host.stuck_drawing(told.splitlines())['drawing_in_longest']
        self.assertEqual((longest['seconds'], longest['render']), (20, [drawing(10, 10, '31:40:2,12:10:2,40:0:1'), drawing(20, 20, '0:0:0,0:0:0,0:0:0')]))
        self.assertEqual((longest['render_stack'], longest['main_stack']),
                         (['seconds=10 ' + places[0], 'seconds=20 ' + places[0]], ['seconds=10 ' + places[1], 'seconds=20 ' + places[1]]))
        self.assertEqual((longest['render_scan'], longest['main_scan']),
                         (['seconds=10 ' + scans[0], 'seconds=20 ' + scans[0]], ['seconds=10 ' + scans[1], 'seconds=20 ' + scans[1]]))
        self.assertEqual((longest['threads'], longest['other_stack'], longest['other_scan']),
                         (['seconds=10 threads=3 all_ms=10820 main=7 render=9 busy=9:10000,12:500,7:320',
                           'seconds=20 threads=3 all_ms=20820 main=7 render=9 busy=9:10000,0:0,0:0'], [], []))
        self.assertEqual([row.split(' sp=')[0] for row in longest['registers']], ['seconds=10 thread=render', 'seconds=20 thread=render'])
        self.assertEqual(host.stuck_drawing(['ARMPORT_STUCK_V1 seconds=10 depth=0 skipped=0 phases=-', 'ARMPORT_STUCK_V1 ended seconds=12']), {})


class TheLaunch(unittest.TestCase):
    def test_ci_asks_in_both_sessions_and_the_guest_gives_the_client_its_word_only_then(self):
        self.assertEqual(host.BOTH_SESSION_OPTIONS, ('COH_PHYSX_CACHE=1', 'COH_STUCK_LOG=1'))
        source = (ROOT / 'armport/app/interactive_host.py').read_text()
        self.assertIn("        for option in BOTH_SESSION_OPTIONS:\n            command.insert(command.index('/usr/bin/python3'), option)\n", source)
        guest = (ROOT / 'armport/app/armport_interactive.py').read_text()
        self.assertIn("        if os.environ.get('COH_STUCK_LOG') == '1':\n", guest)
        self.assertEqual(guest.count("environment['ARMPORT_STUCK_LOG'] = '1'"), 1)
        self.assertEqual(guest.count('ARMPORT_STUCK_LOG'), 1)
        # The app does not ask (every timer mark of the client would cost a call on the device).
        for path in (ROOT / 'android').rglob('*.java'):
            self.assertNotIn('STUCK_LOG', path.read_text(errors='replace'), path.name)
        # A failed session's details and every session's notices carry the lines.
        self.assertIn("                            'client_stuck', 'client_stdio_in_slow_windows'):\n", source)
        self.assertIn("                    result['client_stuck'] = client_stuck(stdio)     # 14.0.22\n", source)
        self.assertIn("                    result['client_stuck'].update(stuck_drawing(stdio))\n", source)
        # None of the watchdog's lines is taken for the client's own words around a slow window.
        self.assertIn("if not l.startswith(('ARMPORT_WORKER_V1', 'ArmPort dialog:', 'ARMPORT_STUCK_'))]", source)
        self.assertIn("if not l.startswith(('ARMPORT_FRAME_RATE_V1', 'ARMPORT_WORKER_V1', 'ARMPORT_STUCK_',\n", source)
        self.assertNotIn("'ARMPORT_STUCK_V1'", source)


if __name__ == '__main__':
    unittest.main()
