// The controller Steam makes for a game, as the kernel shows it (evdev, 28de:11ff), for a computer that has neither
// Steam nor /dev/input: it does what tests/pad.py writes. So a test takes the whole way through SDL, Wine's winebus
// and XInput; that way showed that SDL hides this controller unless coh/wine.py says not to.
//
//   cc -O1 -shared -fPIC -o fake_steam_pad.so fake_steam_pad.c -ldl -lpthread
//
// Name it in /etc/ld.so.preload of a test system (the launcher drops LD_PRELOAD, as it must) and start the game with
// SDL_JOYSTICK_DEVICE=/dev/input/event77. The file it plays is /tmp/pad; a second one, event78, plays /tmp/pad2.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/time.h>
#include <unistd.h>

enum { PADS = 2, HANDLES = 16, COUNT_KEYS = 11, COUNT_AXES = 8 };
static const char *const device[PADS] = { "/dev/input/event77", "/dev/input/event78" };
static const char *const script[PADS] = { "/tmp/pad", "/tmp/pad2" };
static const struct { unsigned bit; int key; } keys[COUNT_KEYS] = {
    { 0x1000, BTN_A }, { 0x2000, BTN_B }, { 0x4000, BTN_X }, { 0x8000, BTN_Y }, { 0x100, BTN_TL }, { 0x200, BTN_TR },
    { 0x20, BTN_SELECT }, { 0x10, BTN_START }, { 0x400, BTN_MODE }, { 0x40, BTN_THUMBL }, { 0x80, BTN_THUMBR },
};
static const int axes[COUNT_AXES] = { ABS_X, ABS_Y, ABS_Z, ABS_RX, ABS_RY, ABS_RZ, ABS_HAT0X, ABS_HAT0Y };

static struct { int fd, out, pad, axis[ABS_CNT]; unsigned buttons; } handles[HANDLES];
static int count;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

#define REAL(name) ((__typeof__(&name))dlsym(RTLD_NEXT, #name))

static void tell(int out, int type, int code, int value)
{
    struct input_event event = { .type = type, .code = code, .value = value };
    struct timeval now;
    gettimeofday(&now, NULL);
    event.input_event_sec = now.tv_sec;
    event.input_event_usec = now.tv_usec;
    if (write(out, &event, sizeof(event)) < 0) {}       // nobody reads: the pipe is full
}

static void *play(void *unused)
{
    for (int pad = 0;; pad = (pad + 1) % PADS, usleep(2000)) {
        unsigned buttons = 0;
        int value[ABS_CNT] = { 0 }, lx, ly, rx, ry, lt, rt, got;
        FILE *file = fopen(script[pad], "r");
        if (!file)
            continue;
        got = fscanf(file, "%x %d %d %d %d %d %d", &buttons, &lx, &ly, &rx, &ry, &lt, &rt);
        fclose(file);
        if (got != 7)
            continue;
        value[ABS_X] = lx;
        value[ABS_Y] = -ly < 32767 ? -ly : 32767;       // the file counts up as positive, as XInput does
        value[ABS_RX] = rx;
        value[ABS_RY] = -ry < 32767 ? -ry : 32767;
        value[ABS_Z] = lt;
        value[ABS_RZ] = rt;
        value[ABS_HAT0X] = !!(buttons & 8) - !!(buttons & 4);
        value[ABS_HAT0Y] = !!(buttons & 2) - !!(buttons & 1);
        pthread_mutex_lock(&lock);
        for (int i = 0; i < count; i++) {
            int any = 0;
            if (handles[i].pad != pad)
                continue;
            for (int k = 0; k < COUNT_KEYS; k++)
                if ((buttons ^ handles[i].buttons) & keys[k].bit)
                    tell(handles[i].out, EV_KEY, keys[k].key, !!(buttons & keys[k].bit)), any = 1;
            for (int a = 0; a < COUNT_AXES; a++)
                if (value[axes[a]] != handles[i].axis[axes[a]])
                    tell(handles[i].out, EV_ABS, axes[a], value[axes[a]]), any = 1;
            if (any)
                tell(handles[i].out, EV_SYN, SYN_REPORT, 0);
            handles[i].buttons = buttons;
            memcpy(handles[i].axis, value, sizeof(value));
        }
        pthread_mutex_unlock(&lock);
    }
    return unused;
}

static int open_pad(int pad)
{
    static int started;
    int ends[2] = { -1, -1 };
    if (pipe2(ends, O_CLOEXEC | O_NONBLOCK) < 0)
        return -1;
    pthread_mutex_lock(&lock);
    if (count < HANDLES) {
        memset(&handles[count], 0, sizeof(handles[count]));
        handles[count].fd = ends[0];
        handles[count].out = ends[1];
        handles[count++].pad = pad;
    }
    if (!started++) {
        pthread_t thread;
        pthread_create(&thread, NULL, play, NULL);
    }
    pthread_mutex_unlock(&lock);
    return ends[0];
}

static int find(int fd)
{
    int found = -1;
    if (!count)
        return -1;
    pthread_mutex_lock(&lock);
    for (int i = 0; i < count; i++)
        if (handles[i].fd == fd)
            found = i;
    pthread_mutex_unlock(&lock);
    return found;
}

#define OPEN(name)                                                      \
    int name(const char *path, int flags, ...)                          \
    {                                                                   \
        int mode;                                                       \
        va_list rest;                                                   \
        va_start(rest, flags);                                          \
        mode = va_arg(rest, int);                                       \
        va_end(rest);                                                   \
        for (int pad = 0; pad < PADS; pad++)                            \
            if (!strcmp(path, device[pad]))                             \
                return open_pad(pad);                                   \
        return REAL(name)(path, flags, mode);                           \
    }
OPEN(open)
OPEN(open64)

#define FSTAT(name, type)                                               \
    int name(int fd, struct type *about)                                \
    {                                                                   \
        int result = REAL(name)(fd, about), at = find(fd);              \
        if (!result && at >= 0) {                                       \
            about->st_mode = S_IFCHR | 0660;                            \
            about->st_rdev = makedev(13, 141 + handles[at].pad);        \
        }                                                               \
        return result;                                                  \
    }
FSTAT(fstat, stat)
FSTAT(fstat64, stat64)

int close(int fd)
{
    int at = find(fd);
    if (at >= 0) {
        pthread_mutex_lock(&lock);
        REAL(close)(handles[at].out);
        handles[at] = handles[--count];
        pthread_mutex_unlock(&lock);
    }
    return REAL(close)(fd);
}

static void set(uint8_t *bits, int size, int bit)
{
    if (bit / 8 < size)
        bits[bit / 8] |= 1 << bit % 8;
}

int ioctl(int fd, unsigned long request, ...)
{
    int at = find(fd), size = _IOC_SIZE(request), number = _IOC_NR(request);
    va_list rest;
    void *answer;
    va_start(rest, request);
    answer = va_arg(rest, void *);
    va_end(rest);
    if (at < 0)
        return REAL(ioctl)(fd, request, answer);
    if (_IOC_TYPE(request) != 'E') {
        errno = ENOTTY;
        return -1;
    }
    if (request == EVIOCGID) {
        *(struct input_id *)answer = (struct input_id){ BUS_USB, 0x28de, 0x11ff, 1 };
        return 0;
    }
    if (number == _IOC_NR(EVIOCGNAME(0)))
        return snprintf(answer, size, "Microsoft X-Box 360 pad %d", handles[at].pad) + 1;
    if (number == _IOC_NR(EVIOCGKEY(0)) || number == _IOC_NR(EVIOCGPROP(0))) {
        memset(answer, 0, size);
        return size;
    }
    if (number >= 0x20 && number < 0x20 + EV_CNT) {             // EVIOCGBIT
        memset(answer, 0, size);
        if (number == 0x20)
            set(answer, size, EV_SYN), set(answer, size, EV_KEY), set(answer, size, EV_ABS);
        for (int k = 0; number == 0x20 + EV_KEY && k < COUNT_KEYS; k++)
            set(answer, size, keys[k].key);
        for (int a = 0; number == 0x20 + EV_ABS && a < COUNT_AXES; a++)
            set(answer, size, axes[a]);
        return size;
    }
    if (number >= 0x40 && number < 0x40 + ABS_CNT) {            // EVIOCGABS
        int axis = number - 0x40, hat = axis == ABS_HAT0X || axis == ABS_HAT0Y, trigger = axis == ABS_Z || axis == ABS_RZ;
        *(struct input_absinfo *)answer = (struct input_absinfo){
            .value = handles[at].axis[axis], .minimum = hat ? -1 : trigger ? 0 : -32768,
            .maximum = hat ? 1 : trigger ? 255 : 32767, .fuzz = hat || trigger ? 0 : 16, .flat = hat || trigger ? 0 : 128 };
        return 0;
    }
    errno = EINVAL;
    return -1;
}
