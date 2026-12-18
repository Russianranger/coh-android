/* Observe the unmodified CoH GUI client through its own hidden console. */
#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0601
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>

static void output(HANDLE handle, const char *text) {
    size_t remaining=strlen(text);
    while(remaining) {
        DWORD written=0;
        if(!WriteFile(handle,text,(DWORD)remaining,&written,NULL) || !written) return;
        text+=written; remaining-=written;
    }
}
#define CONSOLE_COLUMNS 256
#define CONSOLE_ROWS 128
#define CONSOLE_CHARS (CONSOLE_COLUMNS * CONSOLE_ROWS)
#define CONSOLE_NORMALIZED (CONSOLE_CHARS + CONSOLE_ROWS)
#define CONSOLE_TEXT (CONSOLE_NORMALIZED * 4 + 1)
#define CONSOLE_BUDGET (8 * 1024 * 1024)
static WCHAR console_wide[CONSOLE_CHARS];
static WCHAR normalized_wide[CONSOLE_NORMALIZED];
static char console_text[CONSOLE_TEXT], previous_text[CONSOLE_TEXT];
static size_t emitted_console;
static int console_budget_reported;
static DWORD owned_pid;
/* 14.0.2: the size the game's window is kept at, the launch's (COH_CLIENT_SCREEN). Until 14.0.1 this
   was 800x600 in the code below, whatever the launch asked: the launcher itself put the window back
   to 800x600 every pass, so at any other size the picture sat in an 800x600 corner of the display
   (Thor, 2026-12-07; Wine's own lines in CI run 48003530049 show the window resized to 800x600
   after each of the game's own steps to 1280x720). */
static int owned_width=800, owned_height=600;

static BOOL CALLBACK position_owned_window(HWND window, LPARAM unused) {
    DWORD pid=0;
    char name[64];
    RECT rect;
    (void)unused;
    GetWindowThreadProcessId(window,&pid);
    if(pid!=owned_pid || !GetClassNameA(window,name,sizeof(name)) || strcmp(name,"CrypticWindow")) return TRUE;
    if(GetWindowRect(window,&rect) && (rect.left || rect.top || rect.right!=owned_width || rect.bottom!=owned_height))
        SetWindowPos(window,NULL,0,0,owned_width,owned_height,SWP_NOZORDER|SWP_NOACTIVATE|SWP_ASYNCWINDOWPOS);
    return TRUE;
}

static void console_capture(HANDLE screen, HANDLE pipe) {
    CONSOLE_SCREEN_BUFFER_INFO info;
    COORD origin;
    DWORD count=0;
    size_t rows,width,row,column,used=0,prefix=0,start=0,old_len;
    int converted;
    if(console_budget_reported || !GetConsoleScreenBufferInfo(screen,&info)) return;
    if(info.dwSize.X<=0 || info.dwSize.X>CONSOLE_COLUMNS || info.dwCursorPosition.Y<0) return;
    width=(size_t)info.dwSize.X;
    rows=(size_t)info.dwCursorPosition.Y+1;
    if(rows>CONSOLE_ROWS) rows=CONSOLE_ROWS;
    origin.X=0; origin.Y=(SHORT)(info.dwCursorPosition.Y+1-(SHORT)rows);
    if(!ReadConsoleOutputCharacterW(screen,console_wide,(DWORD)(rows*width),origin,&count) || count!=rows*width) return;
    /* Keep input separate: a full-width row needs an extra output newline. */
    for(row=0; row<rows; row++) {
        size_t end=width;
        while(end && (console_wide[row*width+end-1]==' ' || console_wide[row*width+end-1]==0)) end--;
        if(used+end+1>CONSOLE_NORMALIZED) return;
        for(column=0;column<end;column++) normalized_wide[used++]=console_wide[row*width+column];
        normalized_wide[used++]='\n';
    }
    while(used && normalized_wide[used-1]=='\n') used--;
    if(!used) return;
    if(used+1>CONSOLE_NORMALIZED) return;
    normalized_wide[used++]='\n';
    converted=WideCharToMultiByte(CP_UTF8,0,normalized_wide,(int)used,console_text,CONSOLE_TEXT-1,NULL,NULL);
    if(converted<=0) return;
    console_text[converted]=0;
    if(!strcmp(console_text,previous_text)) return;
    old_len=strlen(previous_text);
    while(prefix<old_len && prefix<(size_t)converted && previous_text[prefix]==console_text[prefix]) prefix++;
    if(prefix==old_len) start=prefix;
    else if(prefix) {
        start=prefix;
        while(start && console_text[start-1]!='\n') start--;
    } else {
        /* Scrolling drops old rows: retain the largest previous suffix still visible. */
        size_t candidate;
        for(candidate=0;candidate<old_len;candidate++) {
            size_t overlap=old_len-candidate;
            if(candidate && previous_text[candidate-1]!='\n') continue;
            if(overlap<=(size_t)converted && !memcmp(previous_text+candidate,console_text,overlap)) {
                start=overlap; break;
            }
        }
    }
    if(emitted_console+(size_t)converted-start>CONSOLE_BUDGET) {
        output(pipe,"COH_CLIENT_CONSOLE_TRUNCATED_V1 budget_exhausted\n");
        console_budget_reported=1;
        return;
    }
    output(pipe,console_text+start);
    emitted_console+=(size_t)converted-start;
    memcpy(previous_text,console_text,(size_t)converted+1);
}

static int quoted(char *out, size_t limit, const char *text) {
    size_t used=0, slashes=0;
    if (limit<3) return 0;
    out[used++]='"';
    while (*text) {
        if (*text=='\\') { slashes++; text++; continue; }
        if (*text=='"') {
            if (used+slashes*2+2>=limit) return 0;
            while(slashes) { out[used++]='\\'; out[used++]='\\'; slashes--; }
            slashes=0; out[used++]='\\'; out[used++]=*text++;
        } else {
            if (used+slashes+1>=limit) return 0;
            while(slashes) { out[used++]='\\'; slashes--; }
            out[used++]=*text++;
        }
    }
    if (used+slashes*2+2>limit) return 0;
    while(slashes) { out[used++]='\\'; out[used++]='\\'; slashes--; }
    out[used++]='"'; out[used]=0; return 1;
}
/* Only the interactive character profile applies the launch-only native
   graphics overlay. Other diagnostic/cache profiles retain their baseline. */
static const char *graphics_policy(int argc, const char *mode, const char *selected) {
    if(selected && strcmp(selected,"standard") && strcmp(selected,"performance")) return NULL;
    if(argc==5 && mode && (!strcmp(mode,"--character-creation") || !strcmp(mode,"--character-manual")) && selected && !strcmp(selected,"performance"))
        return "performance";
    return "standard";
}
/* Only the explicit private fake-auth login profile may request the game's
   supported development-stamp override. The DbServer wire-protocol check and
   our pinned binary/data validation are unchanged. */
static const char *launch_policy(int argc, const char *mode, int *generate, unsigned long *lifetime_ms) {
    *generate=0;
    *lifetime_ms=20*60*1000;
    if(argc==4) return "";
    if(argc!=5 || !mode) return NULL;
    if(!strcmp(mode,"--generate-caches")) { *generate=1; return ""; }
    if(!strcmp(mode,"--local-login")) return " -noversioncheck 1";
    /* Character creation permits 900s startup, 1200s interaction after ready,
       and 60s final observation. Other profiles retain their accepted bound. */
    if(!strcmp(mode,"--character-creation")) {
        *lifetime_ms=36*60*1000;
        return " -noversioncheck 1";
    }
    /* The owned guest supervises startup, explicit Finish/Abort and cleanup.
       A manual session has no gameplay or idle-login expiry. */
    if(!strcmp(mode,"--character-manual")) {
        *lifetime_ms=0;
        return " -noversioncheck 1";
    }
    return NULL;
}
/* 14.0.1: the game's screen size (owner, 2026-12-07: "enable the ability to change the
   resolution"). COH_CLIENT_SCREEN is "WIDTHxHEIGHT"; only the sizes the app offers are
   taken, anything else is 800x600 as before. The guest starts the X display at this size. */
static const int client_screens[][2]={{800,600},{1024,768},{1280,720},{1280,960},{1600,900},{1920,1080}};
static void client_screen(const char *value, int *width, int *height) {
    size_t index;
    int w=0, h=0, digits=0;
    const char *at=value;
    *width=800; *height=600;
    if(!value || *value=='0') return;
    for(; *at>='0' && *at<='9' && digits<4; at++, digits++) w=w*10+(*at-'0');
    if(digits<3 || *at!='x' || at[1]=='0') return;
    for(at++, digits=0; *at>='0' && *at<='9' && digits<4; at++, digits++) h=h*10+(*at-'0');
    if(digits<3 || *at) return;
    for(index=0; index<sizeof(client_screens)/sizeof(client_screens[0]); index++)
        if(client_screens[index][0]==w && client_screens[index][1]==h) { *width=w; *height=h; return; }
}
static int lifetime_expired(unsigned long lifetime_ms, unsigned long long now, unsigned long long deadline) {
    return lifetime_ms != 0 && now >= deadline;
}
int main(int argc, char **argv) {
    HANDLE saved[3]={GetStdHandle(STD_INPUT_HANDLE), GetStdHandle(STD_OUTPUT_HANDLE), GetStdHandle(STD_ERROR_HANDLE)};
    HANDLE pipe=NULL, screen=INVALID_HANDLE_VALUE;
    ULONGLONG deadline;
    unsigned long lifetime_ms;
    int attached=0, generate=0;
    STARTUPINFOA si;
    PROCESS_INFORMATION pi;
    char command[4096], executable[2048], message[512], client_flags[512];
    int screen_width, screen_height;
    DWORD code;
    size_t index;
    const char *policy=launch_policy(argc,argc==5 ? argv[4] : NULL,&generate,&lifetime_ms);
    const char *graphics=graphics_policy(argc,argc==5 ? argv[4] : NULL,getenv("COH_CLIENT_GRAPHICS_PROFILE"));
    const char *flags=" -createbins -nogui 1 -console 1 -noaudio 1 -verbose 1 -physics 0";
    client_screen(getenv("COH_CLIENT_SCREEN"),&screen_width,&screen_height);
    owned_width=screen_width; owned_height=screen_height;
    if(!generate) {
        if(snprintf(client_flags,sizeof(client_flags)," -nogui 1 -fullscreen 1 -screen %d %d -noaudio 1 -auth 127.0.0.1 -db 127.0.0.1 -quicklogin 0 -maxfps 10 -maxMenuFps 10 -maxInactiveFps 10 -stopinactivedisplay 0 -shader_init_logging 1 -nofilechangecheck 1 -physics 0 -verbose 1",
            screen_width,screen_height)>=(int)sizeof(client_flags)) return 64;
        flags=client_flags;
    }
    if (!policy || !graphics || strlen(argv[1])!=32 || !quoted(executable,sizeof(executable),argv[2])) return 64;
    for(index=0; index<32; index++) if(!strchr("0123456789abcdef",argv[1][index])) return 64;
    if(strlen(executable)+strlen(flags)+strlen(policy)+1>sizeof(command)) return 64;
    strcpy(command, executable); strcat(command,flags); strcat(command,policy);
    if(!SetEnvironmentVariableA("COH_CLIENT_GRAPHICS_PROFILE",graphics)) return 65;
    if(!DuplicateHandle(GetCurrentProcess(),saved[1],GetCurrentProcess(),&pipe,0,FALSE,DUPLICATE_SAME_ACCESS)) return 69;
    /* Wine's initial shell console may be only a sentinel. Make a real parent
       console for the client's explicit AttachConsole(ATTACH_PARENT_PROCESS).
       Its -nogui option changes native diagnostic UI, not the game renderer or
       data validation. Already attached, it preserves inherited pipe stdio
       instead of reopening unbuffered CONOUT$. Keep cache generation exact. */
    if(generate) AllocConsole();
    else {
        FreeConsole();
        if(!AllocConsole()) {
            snprintf(message,sizeof(message),"COH_CLIENT_CONSOLE_ERROR_V1 %lu\n",(unsigned long)GetLastError());
            output(pipe,message); CloseHandle(pipe); return 70;
        }
    }
    if(GetConsoleWindow()) ShowWindow(GetConsoleWindow(),SW_HIDE);
    SetStdHandle(STD_INPUT_HANDLE,saved[0]); SetStdHandle(STD_OUTPUT_HANDLE,saved[1]); SetStdHandle(STD_ERROR_HANDLE,saved[2]);
    for(index=0; index<3; index++) {
        if(saved[index]==NULL || saved[index]==INVALID_HANDLE_VALUE ||
           !SetHandleInformation(saved[index],HANDLE_FLAG_INHERIT,HANDLE_FLAG_INHERIT)) return 65;
    }
    ZeroMemory(&si,sizeof(si)); ZeroMemory(&pi,sizeof(pi)); si.cb=sizeof(si);
    si.dwFlags=STARTF_USESTDHANDLES;
    si.hStdInput=saved[0]; si.hStdOutput=saved[1]; si.hStdError=saved[2];
    if(!CreateProcessA(argv[2],command,NULL,NULL,TRUE,0,NULL,argv[3],&si,&pi)) {
        snprintf(message,sizeof(message),"COH_CLIENT_LAUNCH_ERROR_V1 %lu\n",(unsigned long)GetLastError());
        output(pipe,message); return 66;
    }
    snprintf(message,sizeof(message),"COH_CLIENT_LAUNCH_V1 {\"session_id\":\"%s\",\"pid\":%lu}\n",argv[1],(unsigned long)pi.dwProcessId);
    output(pipe,message);
    snprintf(message,sizeof(message),"COH_CLIENT_GRAPHICS_PROFILE_V1 {\"session_id\":\"%s\",\"pid\":%lu,\"profile\":\"%s\"}\n",
        argv[1],(unsigned long)pi.dwProcessId,graphics);
    output(pipe,message);
    CloseHandle(pi.hThread);
    owned_pid=pi.dwProcessId;
    /* Normal mode holds the real parent console until the child attaches to
       it explicitly. Cache generation keeps the previous attach-to-child path.
       In either case, verify exact child membership before observing it. */
    if(generate) FreeConsole();
    deadline=GetTickCount64()+lifetime_ms;
    while(WaitForSingleObject(pi.hProcess,500)==WAIT_TIMEOUT) {
        if(lifetime_expired(lifetime_ms,GetTickCount64(),deadline)) {
            if(attached) console_capture(screen,pipe);
            snprintf(message,sizeof(message),"COH_CLIENT_LAUNCHER_TIMEOUT_V1 {\"session_id\":\"%s\",\"pid\":%lu,\"lifetime_ms\":%lu,\"deadline_tick_ms\":%llu}\n",
                argv[1],(unsigned long)pi.dwProcessId,lifetime_ms,(unsigned long long)deadline);
            output(pipe,message);
            if(attached) { CloseHandle(screen); FreeConsole(); }
            CloseHandle(pi.hProcess); CloseHandle(pipe); return 67;
        }
        if(!attached && (!generate || AttachConsole(pi.dwProcessId))) {
            DWORD ids[32],number,j;
            int owned=0;
            number=GetConsoleProcessList(ids,32);
            if(number && number<=32) for(j=0;j<number;j++) if(ids[j]==pi.dwProcessId) owned=1;
            if(!owned) { if(generate) FreeConsole(); continue; }
            screen=CreateFileA("CONOUT$",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,0,NULL);
            if(screen==INVALID_HANDLE_VALUE) { if(generate) FreeConsole(); continue; }
            attached=1;
            if(GetConsoleWindow()) ShowWindowAsync(GetConsoleWindow(),SW_HIDE);
            snprintf(message,sizeof(message),"COH_CLIENT_CONSOLE_V1 {\"session_id\":\"%s\",\"pid\":%lu,\"attached\":true}\n",argv[1],(unsigned long)pi.dwProcessId);
            output(pipe,message);
        }
        if(attached) console_capture(screen,pipe);
        /* -nogui briefly shows the diagnostic console after attaching. */
        if(!generate && GetConsoleWindow() && IsWindowVisible(GetConsoleWindow()))
            ShowWindowAsync(GetConsoleWindow(),SW_HIDE);
        if(!generate) EnumWindows(position_owned_window,0);
    }
    if(attached) { console_capture(screen,pipe); CloseHandle(screen); FreeConsole(); }
    if(!GetExitCodeProcess(pi.hProcess,&code)) { CloseHandle(pi.hProcess); return 68; }
    CloseHandle(pi.hProcess);
    snprintf(message,sizeof(message),"COH_CLIENT_EXIT_V1 {\"session_id\":\"%s\",\"exit_code\":%lu}\n",argv[1],(unsigned long)code);
    output(pipe,message);
    CloseHandle(pipe);
    return (int)code;
}
