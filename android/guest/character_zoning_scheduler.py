"""Temporary destination-only CPU weighting; unsupported kernels stay unchanged.

This is not a GPU timer or a performance claim. A separate child proves the
inherited nice limit and round-trip permission before any MapServer is changed.
Every observed task is bound to the diagnostic token, an additional unique map
launch token, the real UID, its thread group and both PID start times.
"""
import copy
import json
import os
from pathlib import Path
import resource
import secrets
import subprocess
import sys
import time

import diagnostic as base

ENVIRONMENT = 'COH_ZONING_PREPARATION_OWNER'
NICE_INCREMENT = 5
# A resident MapServer the player has left: lower it more, restore before return.
IDLE_ENVIRONMENT = 'COH_ZONING_IDLE_OWNER'
IDLE_NICE_INCREMENT = 10
IDLE_SAMPLE_LIMIT = 24
TASK_LIMIT = 128
# Read-only priority evidence (wine_priority_snapshot); never changes a process.
PRIORITY_PROGRAMS = ('CityOfHeroes.exe', 'MapServer.exe', 'DbServer.exe', 'wineserver')
PRIORITY_PROCESS_LIMIT = 4096
PRIORITY_TASK_LIMIT = 1024
GROUP_LIMIT = 16
SAMPLE_LIMIT = 160


def pressure_observation(proc_root):
    """Optional system-wide stall counters; these do not attribute a cause."""
    result = {'scope': 'system_wide_not_attributed_to_destination', 'pressure': {}, 'vmstat': {}}
    for kind in ('cpu', 'memory', 'io'):
        try:
            with (proc_root / 'pressure' / kind).open() as source:
                raw = source.read(4097)
            result['pressure'][kind] = raw if len(raw) <= 4096 else 'unavailable_oversized'
        except OSError:
            result['pressure'][kind] = 'unavailable'
    try:
        with (proc_root / 'vmstat').open() as source:
            raw = source.read(65537)
        base.require(len(raw) <= 65536, 'System VM statistics exceeded bound')
        for line in raw.splitlines():
            name, value = line.split()
            if name in ('pgfault', 'pgmajfault', 'pswpin', 'pswpout') or name.startswith('workingset_refault'):
                result['vmstat'][name] = int(value)
    except (OSError, ValueError, base.DiagnosticError):
        result['vmstat'] = {'unavailable': True}
    return result


def context_switches(task):
    """[voluntary, involuntary] context switches of one thread, or [None, None]."""
    found = {}
    try:
        with open(Path(task) / 'status') as handle:
            for line in handle.read(8192).splitlines():
                name, _, value = line.partition(':')
                if name in ('voluntary_ctxt_switches', 'nonvoluntary_ctxt_switches') and value.strip().isdecimal():
                    found[name] = int(value)
    except OSError:
        pass
    return [found.get('voluntary_ctxt_switches'), found.get('nonvoluntary_ctxt_switches')]


def wine_priority_snapshot(proc_root=Path('/proc'), uid=None, deadline_seconds=2.0):
    """Read-only: thread counts per nice value for each known Wine program of this uid.

    Wineserver maps Windows priority classes and thread priorities onto nice
    only when RLIMIT_NICE lets it raise priority again (Wine MR !4551, Linux).
    The Thor guest reports RLIMIT_NICE 40, which enables that mapping; the
    client asks for IDLE_PRIORITY_CLASS in development data mode
    (game.c game_beforeParseArgs). This records what the kernel actually has.
    """
    started = time.monotonic()
    uid = os.getuid() if uid is None else uid
    programs, scanned, truncated = {}, 0, False
    for entry in os.scandir(proc_root):
        if not entry.name.isdecimal():
            continue
        scanned += 1
        if scanned > PRIORITY_PROCESS_LIMIT or time.monotonic() - started > deadline_seconds:
            truncated = True
            break
        path = Path(entry.path)
        try:
            if path.stat().st_uid != uid:
                continue
            with open(path / 'cmdline', 'rb') as handle:
                command = handle.read(4096)
            name = next((value for value in PRIORITY_PROGRAMS if value.encode() in command), None)
            if name is None:
                continue
            counts, cpus, tasks, busiest = {}, {}, 0, []
            for task in os.scandir(path / 'task'):
                if not task.name.isdecimal():
                    continue
                tasks += 1
                if tasks > PRIORITY_TASK_LIMIT:
                    truncated = True
                    break
                with open(Path(task.path) / 'stat') as handle:
                    head, _, tail = handle.read(4096).rpartition(') ')
                fields = tail.split()
                if fields[0] == 'Z':
                    continue
                nice = int(fields[16])  # stat field 19
                base.require(-20 <= nice <= 19, 'Invalid task nice value')
                counts[str(nice)] = counts.get(str(nice), 0) + 1
                # stat field 39: the CPU the thread last ran on (0.13.50:
                # which cluster runs the zone servers' bursty ticks).
                cpu = fields[36] if len(fields) > 36 and fields[36].isdecimal() else None
                if cpu is not None and int(cpu) < 64:
                    cpus[cpu] = cpus.get(cpu, 0) + 1
                # 0.13.67: which threads use the CPU (stat fields 14 and 15, clock ticks since
                # the thread started), and where they last ran. Thor 0.13.66: the client used
                # 1.65 cores at 28-33 FPS and no sampled thread had run on the fastest core.
                if fields[11].isdecimal() and fields[12].isdecimal():
                    busiest.append([int(fields[11]) + int(fields[12]), head.partition('(')[2][:15],
                                    None if cpu is None else int(cpu), nice, task.path])
            # 0.13.69: how often each of the process's busiest threads gave up its core
            # (voluntary) or lost it (involuntary). Thor 0.13.67: four client threads at about
            # 30% of a core each and none saturated; the counts tell waiting from computing.
            busiest = sorted(busiest, key=lambda item: -item[0])[:8]
            for item in busiest:
                item[4:] = context_switches(item[4])
            row = programs.setdefault(name, {'processes': 0, 'threads': 0, 'nice': {}, 'last_cpu': {},
                                             'busiest_threads': [], 'cpus_allowed': [], 'cgroup': []})
            row['busiest_threads'] = sorted(row['busiest_threads'] + busiest, key=lambda item: -item[0])[:8]
            placement = process_placement(path)
            for key in ('cpus_allowed', 'cgroup'):
                if placement[key] is not None and placement[key] not in row[key] and len(row[key]) < 4:
                    row[key].append(placement[key])
            row['processes'] += 1
            row['threads'] += sum(counts.values())
            for nice, count in counts.items():
                row['nice'][nice] = row['nice'].get(nice, 0) + count
            for cpu, count in cpus.items():
                row['last_cpu'][cpu] = row['last_cpu'].get(cpu, 0) + count
        except (OSError, IndexError, ValueError):
            continue
    limits = resource.getrlimit(resource.RLIMIT_NICE)
    for row in programs.values():
        row['nice'] = dict(sorted(row['nice'].items(), key=lambda item: int(item[0])))
        row['last_cpu'] = dict(sorted(row['last_cpu'].items(), key=lambda item: int(item[0])))
    return {'programs': dict(sorted(programs.items())), 'rlimit_nice': [limits[0], limits[1]],
            'cpu_max_khz': cpu_max_khz(), 'guest': process_placement(proc_root / 'self'),
            'memory': memory_snapshot(proc_root), 'processes_scanned': scanned, 'truncated': truncated,
            'seconds': round(time.monotonic() - started, 3)}


# 0.13.73: what the client's threads and the display server wait on --------------------
# Thor 0.13.72 (20261117-131522): 22 frames a second looking one way and 54 another, yet
# in the slow direction the whole client used 0.93 of a core and no thread more than 30 %
# of one. The threads wait, and no report says on what. Read-only: each thread's state
# (/proc/<pid>/task/<tid>/stat) and, when it is not running, the system call it is in
# (.../syscall) and the kernel function it sleeps in (.../wchan), read many times in a short
# burst. State `t` is a thread stopped in PRoot. The kernel may refuse `syscall` to a process
# that is not an ancestor (Yama); `wchan` and `stat` need no such right.
WAIT_PROGRAMS = (('client', b'CityOfHeroes.exe'), ('display', b'Xtigervnc'))
WAIT_TASK_LIMIT = 128
WAIT_ROUNDS = 40
WAIT_GAP_SECONDS = 0.05
WAIT_THREADS_KEPT = 10
WAIT_CALLS_KEPT = 4
WAIT_PROCESS_LIMIT = 4096
# arm64 numbers of the calls a thread usually waits in; any other is reported by number.
WAIT_CALL_NAMES = {98: 'futex', 29: 'ioctl', 73: 'ppoll', 22: 'epoll_pwait', 72: 'pselect6', 63: 'read',
                   64: 'write', 66: 'writev', 65: 'readv', 212: 'recvmsg', 211: 'sendmsg', 206: 'sendto',
                   207: 'recvfrom', 101: 'nanosleep', 115: 'clock_nanosleep', 260: 'wait4', 124: 'sched_yield',
                   56: 'openat', 57: 'close', 79: 'newfstatat', 78: 'readlinkat', 202: 'accept', 242: 'accept4',
                   67: 'pread64', 68: 'pwrite64', 82: 'fsync', 83: 'fdatasync', 222: 'mmap', 215: 'munmap',
                   226: 'mprotect', 233: 'madvise', 203: 'connect', 137: 'rt_sigtimedwait', 133: 'rt_sigsuspend'}
WAIT_DESCRIPTOR_CALLS = frozenset({63, 64, 65, 66, 67, 68, 212, 211, 206, 207, 22, 82, 83})


def thread_wait_targets(proc_root=Path('/proc'), uid=None):
    """{label: pid} of the game client and the display server (the one with the most threads)."""
    uid = os.getuid() if uid is None else uid
    found, scanned = {}, 0
    for entry in os.scandir(proc_root):
        if not entry.name.isdecimal():
            continue
        scanned += 1
        if scanned > WAIT_PROCESS_LIMIT:
            break
        try:
            if entry.stat().st_uid != uid:
                continue
            with open(Path(entry.path) / 'cmdline', 'rb') as handle:
                command = handle.read(4096)
            label = next((label for label, mark in WAIT_PROGRAMS if mark in command), None)
            if label is None:
                continue
            threads = len(os.listdir(Path(entry.path) / 'task'))
        except OSError:
            continue
        if label not in found or threads > found[label][1]:
            found[label] = (int(entry.name), threads)
    return {label: pid for label, (pid, _) in found.items()}


def thread_wait_call(text, machine):
    """(call, detail) for one read of a thread's `syscall` file."""
    fields = text.split()
    if not fields:
        return 'unreadable', None
    if not fields[0].lstrip('-').isdecimal():
        return fields[0][:12], None                      # "running"
    number = int(fields[0])
    if number < 0:
        return 'not_in_a_call', None
    name = WAIT_CALL_NAMES.get(number, str(number)) if machine == 'aarch64' else str(number)
    detail = None
    try:
        if machine == 'aarch64' and number == 29 and len(fields) > 2:
            detail = '0x%x' % (int(fields[2], 16) & 0xffffffff)          # the ioctl command
        elif machine == 'aarch64' and number in (73, 72) and len(fields) > 2:
            detail = 'n=%d' % min(int(fields[2], 16), 9999)             # how many descriptors it polls
        elif machine == 'aarch64' and number == 98 and len(fields) > 2:
            detail = 'op=%d' % (int(fields[2], 16) & 0x7f)              # FUTEX_WAIT 0, WAIT_BITSET 9, ...
        elif machine == 'aarch64' and number in WAIT_DESCRIPTOR_CALLS and len(fields) > 1:
            detail = 'fd=%d' % min(int(fields[1], 16) & 0xffffffff, 99999)
    except ValueError:
        detail = None
    return name, detail


def thread_wait_burst(targets, proc_root=Path('/proc'), rounds=WAIT_ROUNDS, gap=WAIT_GAP_SECONDS,
                      sleep=time.sleep, machine=None):
    """One burst over the threads of `targets` ({label: pid}); never changes a process.

    The files are opened once and read again from their start each round, so a round makes
    no call PRoot stops. Returns one bounded record; unreadable files are counted, not fatal.
    """
    machine = os.uname().machine if machine is None else machine
    started, started_utc = time.monotonic(), time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    handles, record = [], {'utc': started_utc, 'rounds': 0, 'programs': {}, 'unreadable': 0, 'call_files': 0,
                           'wchan_files': 0}
    ticks_per_second = os.sysconf('SC_CLK_TCK') if hasattr(os, 'sysconf') else 100
    try:
        for label, pid in sorted(targets.items()):
            try:
                tasks = sorted(os.listdir(Path(proc_root) / str(pid) / 'task'), key=int)[:WAIT_TASK_LIMIT]
            except (OSError, ValueError):
                record['unreadable'] += 1
                continue
            for task in tasks:
                base_path = Path(proc_root) / str(pid) / 'task' / task
                try:
                    stat_fd = os.open(base_path / 'stat', os.O_RDONLY | os.O_CLOEXEC)
                except OSError:
                    record['unreadable'] += 1
                    continue
                opened = {}
                for kind in ('syscall', 'wchan'):
                    try:
                        opened[kind] = os.open(base_path / kind, os.O_RDONLY | os.O_CLOEXEC)
                    except OSError:
                        opened[kind] = None
                record['call_files'] += opened['syscall'] is not None
                record['wchan_files'] += opened['wchan'] is not None
                handles.append({'label': label, 'pid': pid, 'stat': stat_fd, 'call': opened['syscall'],
                                'wchan': opened['wchan'], 'name': '?', 'first': None, 'last': None,
                                'samples': 0, 'states': {}, 'calls': {}})
        for index in range(rounds):
            for row in handles:
                try:
                    text = os.pread(row['stat'], 1024, 0).decode(errors='replace')
                    head, _, tail = text.rpartition(') ')
                    fields = tail.split()
                    state, ticks = fields[0], int(fields[11]) + int(fields[12])
                except (OSError, IndexError, ValueError):
                    continue                              # the thread ended
                row['name'] = head.partition('(')[2][:15]
                row['samples'] += 1
                row['first'] = ticks if row['first'] is None else row['first']
                row['last'] = ticks
                row['states'][state] = row['states'].get(state, 0) + 1
                if state == 'R' or (row['call'] is None and row['wchan'] is None):
                    continue
                call, function = (None, None), None
                if row['call'] is not None:
                    try:
                        call = thread_wait_call(os.pread(row['call'], 256, 0).decode(errors='replace'), machine)
                    except OSError as error:
                        call = ('unreadable_' + type(error).__name__[:20], None)
                if row['wchan'] is not None:
                    try:
                        function = os.pread(row['wchan'], 64, 0).decode(errors='replace').strip()[:48]
                        function = None if function in ('', '0') else function
                    except OSError:
                        function = None
                key = (state == 't', call[0], call[1], function)
                row['calls'][key] = row['calls'].get(key, 0) + 1
            record['rounds'] = index + 1
            if index + 1 < rounds:
                sleep(gap)
    finally:
        for row in handles:
            for descriptor in (row['stat'], row['call'], row['wchan']):
                if descriptor is not None:
                    try:
                        os.close(descriptor)
                    except OSError:
                        pass
    seconds = max(time.monotonic() - started, 1e-6)
    record['seconds'] = round(seconds, 3)
    for row in handles:
        if not row['samples']:
            continue
        program = record['programs'].setdefault(row['label'], {'pid': row['pid'], 'threads': 0, 'cpu_percent': 0.0,
                                                                  'busiest': []})
        used = 100.0 * (row['last'] - row['first']) / ticks_per_second / seconds
        program['threads'] += 1
        program['cpu_percent'] = round(program['cpu_percent'] + used, 1)
        calls = sorted(row['calls'].items(), key=lambda item: (-item[1], str(item[0])))
        program['busiest'].append({
            'name': row['name'], 'cpu_percent': round(used, 1), 'samples': row['samples'],
            'running': row['states'].get('R', 0), 'stopped_in_proot': row['states'].get('t', 0),
            # [stopped in PRoot at this call, call, detail, kernel function it sleeps in, samples]
            'waits': [[stopped, call, detail, function, count]
                      for (stopped, call, detail, function), count in calls[:WAIT_CALLS_KEPT]]})
    for program in record['programs'].values():
        # The threads that did something: by CPU used, then by samples spent not sleeping in a futex.
        program['busiest'] = sorted(program['busiest'], key=lambda row: (-row['cpu_percent'], -row['running'],
                                                                         -row['stopped_in_proot']))[:WAIT_THREADS_KEPT]
    return record


def process_placement(path):
    """Read-only: the CPUs a process may run on and its cpuset/cgroup (None when hidden)."""
    result = {'cpus_allowed': None, 'cgroup': None}
    try:
        with open(Path(path) / 'status') as handle:
            for line in handle.read(8192).splitlines():
                if line.startswith('Cpus_allowed_list:'):
                    result['cpus_allowed'] = line.split(':', 1)[1].strip()[:64]
    except OSError:
        pass
    try:
        with open(Path(path) / 'cgroup') as handle:
            lines = handle.read(4096).splitlines()
        chosen = [line for line in lines if ':cpuset:' in line or line.startswith('0::')] or lines
        result['cgroup'] = ' | '.join(line[:80] for line in chosen[:3]) or None
    except OSError:
        pass
    return result


def memory_snapshot(proc_root=Path('/proc')):
    """Read-only: free memory, swap and memory pressure as the kernel reports them (MiB)."""
    result = {}
    try:
        with open(Path(proc_root) / 'meminfo') as handle:
            for line in handle.read(8192).splitlines():
                name, _, value = line.partition(':')
                if name in ('MemTotal', 'MemAvailable', 'SwapTotal', 'SwapFree', 'Cached'):
                    result[name] = int(value.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open(Path(proc_root) / 'pressure/memory') as handle:
            result['pressure'] = handle.read(512).strip().replace('\n', ' | ')[:240]
    except OSError:
        result['pressure'] = None
    return result


MEMORY_DETAIL_FIELDS = {'MemFree': 'MemFree', 'Dirty': 'Dirty', 'Writeback': 'Writeback', 'Shmem': 'Shmem',
                        'Active(file)': 'ActiveFile', 'Inactive(file)': 'InactiveFile',
                        'SReclaimable': 'SReclaimable', 'SUnreclaim': 'SUnreclaim'}


def memory_detail(proc_root=Path('/proc')):
    """Read-only: what the short snapshot leaves out, for the output line only (MiB).

    Thor 0.13.90: Android ended the foreground app as "low memory" with 8 GB available and
    most of the swap free. Free pages, pages waiting to be written and the pressure on
    storage are the figures that can still tell a short stall from a real shortage.
    """
    result = {}
    try:
        with open(Path(proc_root) / 'meminfo') as handle:
            for line in handle.read(8192).splitlines():
                name, _, value = line.partition(':')
                if name in MEMORY_DETAIL_FIELDS:
                    result[MEMORY_DETAIL_FIELDS[name]] = int(value.split()[0]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    try:
        with open(Path(proc_root) / 'pressure/io') as handle:
            result['io_pressure'] = handle.read(512).strip().replace('\n', ' | ')[:240]
    except OSError:
        result['io_pressure'] = None
    # 14.0.10 (Thor, 2026-12-14 and -15: two more "low memory" closes with 5 GB available): who holds
    # the memory, and how hard the kernel is reclaiming. Both read-only; absent when hidden.
    result['reclaim'] = reclaim_counters(proc_root)
    result['largest'] = largest_processes(proc_root)
    result['largest_detail'] = process_detail(result['largest'], proc_root)   # 14.0.17
    return result


RECLAIM_FIELDS = ('workingset_refault_file', 'workingset_refault_anon', 'pgscan_direct', 'pgscan_kswapd',
                  'pgsteal_direct', 'allocstall_normal', 'allocstall_movable', 'pgmajfault', 'oom_kill')


def reclaim_counters(proc_root=Path('/proc')):
    """The kernel's running reclaim counts from /proc/vmstat (pages or events since boot); None when hidden."""
    try:
        with open(Path(proc_root) / 'vmstat') as handle:
            text = handle.read(32768)
    except OSError:
        return None
    result = {}
    for line in text.splitlines():
        name, _, value = line.partition(' ')
        if name in RECLAIM_FIELDS:
            try:
                result[name] = int(value)
            except ValueError:
                continue
    return result or None


try:
    PAGE_KIB = max(1, os.sysconf('SC_PAGE_SIZE') // 1024)      # 14.0.11: the device's own page size (4 or 16 KiB)
except (ValueError, OSError, AttributeError):
    PAGE_KIB = 4


def largest_processes(proc_root=Path('/proc'), limit=6):
    """The processes this app can see with the most resident memory: [[name, pid, resident MiB], ...].

    Android shows an app only its own processes, so this is the client, the zone servers, the
    database and their helpers. One short read per process; at most 512 are looked at.
    """
    rows = []
    try:
        names = [name for name in os.listdir(proc_root) if name.isdigit()][:512]
    except OSError:
        return None
    for name in names:
        try:
            with open(Path(proc_root) / name / 'statm') as handle:
                resident = int(handle.read(128).split()[1])
            if resident * PAGE_KIB < 51200:        # under 50 MiB
                continue
            with open(Path(proc_root) / name / 'cmdline', 'rb') as handle:
                words = [word for word in handle.read(512).split(b'\0') if word]
            texts = [word.decode('ascii', 'replace').replace('\\', '/').rsplit('/', 1)[-1] for word in words[:12]]
            programs = [text for text in texts if text.lower().endswith('.exe')]
            label = programs[0] if programs else (texts[0] if texts else '?')
            rows.append([label[:32], int(name), resident * PAGE_KIB // 1024])
        except (OSError, ValueError, IndexError):
            continue
    rows.sort(key=lambda row: -row[2])
    return rows[:limit]


def resident_mib(pid, proc_root=Path('/proc')):
    """One process's resident memory in MiB (statm), or None."""
    try:
        with open(Path(proc_root) / str(int(pid)) / 'statm') as handle:
            return int(handle.read(128).split()[1]) * PAGE_KIB // 1024
    except (OSError, ValueError, IndexError, TypeError):
        return None


PROCESS_DETAIL_FIELDS = ('RssAnon', 'RssFile', 'RssShmem', 'VmSwap')


def process_detail(rows, proc_root=Path('/proc'), limit=4):
    """14.0.17: for the largest processes, what their memory is made of and how much CPU they have used.

    Thor 14.0.16: the client peaked at 3.3 GB half a minute after a login (2.2-2.3 GB before) and
    one resident figure could not say whether that was the game's own memory or files it had
    mapped; and the client's CPU (1.7 to 2 cores) was sampled twice in fifteen minutes. Per process:
    [pid, anonymous MiB, file-backed MiB, shared MiB, swapped MiB, CPU ticks so far, threads].
    Two short reads each (status, stat); a value the kernel hides is None. Read-only.
    """
    result = []
    for row in (rows or [])[:limit]:
        try:
            pid = int(row[1])
        except (TypeError, ValueError, IndexError):
            continue
        values = dict.fromkeys(PROCESS_DETAIL_FIELDS)
        threads = None
        try:
            with open(Path(proc_root) / str(pid) / 'status') as handle:
                for line in handle.read(4096).splitlines():
                    name, _, value = line.partition(':')
                    if name in values:
                        values[name] = int(value.split()[0]) // 1024
                    elif name == 'Threads':
                        threads = int(value.split()[0])
        except (OSError, ValueError, IndexError):
            pass
        ticks = None
        try:
            with open(Path(proc_root) / str(pid) / 'stat') as handle:
                fields = handle.read(1024).rsplit(')', 1)[1].split()
            ticks = int(fields[11]) + int(fields[12])          # utime + stime, in clock ticks
        except (OSError, ValueError, IndexError):
            pass
        result.append([pid, *(values[name] for name in PROCESS_DETAIL_FIELDS), ticks, threads])
    return result


# 14.0.18: CPU by program ------------------------------------------------------------------------
# Thor 14.0.16: the client, the Wine server and the game servers were sampled (2.3 cores between
# them), the display server twice a minute in two-second bursts, and nothing else: not this
# supervisor, PRoot, PostgreSQL or the app's own process, which decodes and draws every frame.
# Android shows an app all of its own processes, so one pass over /proc covers them.
PROGRAM_CPU_EXE = (('cityofheroes.exe', 'client'), ('mapserver.exe', 'zone_server'), ('dbserver.exe', 'dbserver'))
PROGRAM_CPU_NATIVE = (('python', 'supervisor'), ('wineserver', 'wine_server'), ('xtigervnc', 'display'),
                      ('postgres', 'postgres'))
PROGRAM_CPU_APP = ('cohclientinteractive', 'russianranger')
PROGRAM_CPU_LIMIT = 512


def program_label(command):
    """Which part of the game a process is, from its command line (bytes with NUL between words)."""
    words = [word.decode('ascii', 'replace') for word in command.split(b'\0') if word][:12]
    if not words:
        return 'other'
    names = [word.replace('\\', '/').rsplit('/', 1)[-1].lower() for word in words]
    # The program itself comes first: this supervisor's own arguments name wineserver and Xtigervnc.
    # PRoot before the app: the app starts it from its own library folder (.../<package>/lib/arm64/libproot.so).
    if 'proot' in names[0]:
        return 'proot'
    if any(mark in words[0] for mark in PROGRAM_CPU_APP):
        return 'app'                                    # the Android app's own process
    for mark, label in PROGRAM_CPU_NATIVE:
        if names[0].startswith(mark):
            return label
    programs = [name for name in names if name.endswith('.exe')]
    if programs:
        return next((label for mark, label in PROGRAM_CPU_EXE if mark in programs), 'wine_other')
    return 'other'


def program_cpu(proc_root=Path('/proc')):
    """{program: [processes, CPU ticks so far, resident MiB]} for every process this app can see.

    Ticks are utime + stime of /proc/<pid>/stat (the difference of two samples over their time
    apart is the CPU used); `ticks_per_second` says how long one is. Two short reads a process,
    at most PROGRAM_CPU_LIMIT processes. Read-only; None when /proc cannot be listed.
    """
    try:
        names = [name for name in os.listdir(proc_root) if name.isdigit()][:PROGRAM_CPU_LIMIT]
    except OSError:
        return None
    result = {}
    for name in names:
        try:
            with open(Path(proc_root) / name / 'cmdline', 'rb') as handle:
                command = handle.read(1024)
            with open(Path(proc_root) / name / 'stat') as handle:
                fields = handle.read(1024).rsplit(')', 1)[1].split()
            ticks, resident = int(fields[11]) + int(fields[12]), int(fields[21]) * PAGE_KIB // 1024
        except (OSError, ValueError, IndexError):
            continue
        row = result.setdefault(program_label(command), [0, 0, 0])
        row[0], row[1], row[2] = row[0] + 1, row[1] + ticks, row[2] + resident
    try:
        result['ticks_per_second'] = os.sysconf('SC_CLK_TCK')
    except (ValueError, OSError, AttributeError):
        result['ticks_per_second'] = 100
    return result


# 14.0.18: one writer for the client's frame cap file (client patch 0121) ---------------------------
# The client reads the file once a second, in its frame loop only (not while it connects to a zone
# or loads one). A value below its own cap is applied and remembered ("applied"); only when the
# file is gone at a later look does it go back ("restored"). A value that changes while one is
# applied is not followed. So a different value may only be written after the client has let go
# of the one before. Two things the client prints say so, and either is enough:
#   its cap file lines (ARMPORT_FPS_CAP_V1 event=applied|restored|kept_user_change), and
#   its frame-rate line every five seconds of frames (ARMPORT_FRAME_RATE_V1 ... maxfps=N), which
#   names the cap it draws with: another number than the one taken away means it has let go.
# CI run 51012103939 (the first with the real client): a "restored" line was not read for the rest
# of a session, and the player's own cap was never written again. The frame-rate line is the
# second witness since then, and it also shows a client that still draws with a lower cap than
# the file names (the file is then taken away once more, so that the client lets go).
FRAME_CAP_MIN, FRAME_CAP_MAX = 5, 60
FRAME_CAP_LOG_PREFIX = 'ARMPORT_FPS_CAP_V1 '
FRAME_RATE_LOG_PREFIX = 'ARMPORT_FRAME_RATE_V1 '
FRAME_CAP_LOG_READ = 256 * 1024
FRAME_CAP_SETTLE_SECONDS = 0.4          # between taking the file away and writing another value
FRAME_CAP_BLIND_SECONDS = 3.0           # the same, when the client's output cannot be read
FRAME_CAP_RECENT = 24


def _line_fields(text, prefix):
    """The key=value fields after `prefix` anywhere in a line (a line may follow unfinished output), or None."""
    position = text.find(prefix)
    if position < 0:
        return None
    return dict(part.split('=', 1) for part in text[position + len(prefix):].split() if '=' in part)


class FrameCap:
    """The lowest cap any reason asks for, written to the client's cap file; never fatal."""

    def __init__(self, path, log_path, base_cap, clock=time.monotonic):
        self.path, self.log_path, self.clock = Path(path), (Path(log_path) if log_path is not None else None), clock
        self.base = base_cap if type(base_cap) is int and base_cap > 0 else FRAME_CAP_MAX
        self.wants, self.file_value = {}, None
        self.client_value = None            # what the client says it holds (its own lines)
        self.unconfirmed = None             # a value taken away that the client may still hold
        self.removed_at, self.log_offset, self.log_seen = None, 0, False
        self.started = clock()
        self.changed_at = None              # when the file was last written or taken away
        self.previous_read_at = None        # when the client's output was last looked at
        self.written_values = set()
        self.stuck = None                   # a lower cap the client still draws with, to be let go
        self.record = {'format': 2, 'policy': 'lowest_cap_of_all_reasons_one_writer_v2', 'client_cap': self.base,
                       'written': 0, 'removed': 0, 'client_applied': 0, 'client_restored': 0,
                       'waited_for_client': 0, 'reasons': {}, 'current': None, 'error': None,
                       'frame_rate_lines': 0, 'client_maxfps': None, 'applied_seen_in_frame_rate': 0,
                       'released_seen_in_frame_rate': 0, 'lower_cap_let_go': 0, 'recent': []}

    def _note(self, what, value):
        rows = self.record['recent']
        rows.append([round(self.clock() - self.started, 1), what, value])
        del rows[:-FRAME_CAP_RECENT]

    def want(self, reason, cap):
        """A reason asks for `cap` frames a second (5 to 60), or with None stops asking."""
        if cap is None:
            self.wants.pop(reason, None)
            return
        cap = max(FRAME_CAP_MIN, min(FRAME_CAP_MAX, int(cap)))
        if self.wants.get(reason) != cap:
            self.wants[reason] = cap
            self.record['reasons'][reason] = self.record['reasons'].get(reason, 0) + 1

    def desired(self):
        value = min(self.wants.values()) if self.wants else None
        # A cap at or above the client's own changes nothing there; no file for it.
        return value if value is not None and value < self.base else None

    def _frame_rate_says(self, value):
        """A frame-rate line printed after the file last changed: the cap the client draws with."""
        if self.file_value is not None:
            if value == self.file_value:
                if self.client_value != value:
                    self.client_value = value
                    self.record['applied_seen_in_frame_rate'] += 1
                    self._note('frames_at_file_value', value)
            elif value < self.file_value and value in self.written_values:
                self.stuck = value          # it never let go of a lower cap written before
        else:
            held = self.client_value if self.client_value is not None else self.unconfirmed
            if held is not None and value != held:
                self.client_value = self.unconfirmed = None
                self.record['released_seen_in_frame_rate'] += 1
                self._note('frames_without_the_cap', value)

    def _read_log(self):
        if self.log_path is None:
            return
        now = self.clock()
        # Lines read now were printed after the look before this one; they tell about the file as
        # it is only when that look came after the file's last change.
        after_change = (self.previous_read_at is not None
                        and (self.changed_at is None or self.previous_read_at > self.changed_at))
        self.previous_read_at = now
        try:
            size = self.log_path.stat().st_size
        except OSError:
            return
        if size < self.log_offset:
            # A new client process began the file again: it holds no cap.
            self.log_offset, self.client_value, self.unconfirmed, self.stuck = 0, None, None, None
            after_change = False
        if size == self.log_offset:
            self.log_seen = True
            return
        try:
            with open(self.log_path, 'rb') as handle:
                start = max(self.log_offset, size - FRAME_CAP_LOG_READ)
                handle.seek(start)
                data = handle.read(FRAME_CAP_LOG_READ)
        except OSError:
            return
        end = data.rfind(b'\n')
        if end < 0:
            return
        skipped = start > self.log_offset
        self.log_offset, self.log_seen = start + end + 1, True
        for text in data[:end].decode('utf-8', 'replace').splitlines():
            fields = _line_fields(text, FRAME_CAP_LOG_PREFIX)
            if fields is not None:
                if fields.get('event') == 'applied' and fields.get('cap', '').isdigit():
                    self.client_value = int(fields['cap'])
                    self.record['client_applied'] += 1
                    self._note('applied', self.client_value)
                elif fields.get('event') in ('restored', 'kept_user_change'):
                    self.client_value, self.unconfirmed = None, None
                    self.record['client_restored'] += 1
                    self._note(fields['event'], fields.get('cap'))
                continue
            fields = _line_fields(text, FRAME_RATE_LOG_PREFIX)
            if fields is not None and fields.get('maxfps', '').isdigit():
                value = int(fields['maxfps'])
                self.record['frame_rate_lines'] += 1
                self.record['client_maxfps'] = value
                if after_change and not skipped:
                    self._frame_rate_says(value)
        if skipped:
            self.log_seen = False           # lines were passed over: trust the clock, not the lines

    def sync(self):
        """One step towards the wanted cap; call it every half second or so. Returns the file's value."""
        try:
            self._read_log()
            now, target = self.clock(), self.desired()
            if self.file_value is not None and not self.path.exists():
                # Each client start removes the file (armport_interactive): a second attempt's
                # process would otherwise run without the cap this writer believes is there.
                self.file_value = None
            if self.stuck is not None:
                if self.file_value is not None and self.stuck < self.file_value:
                    # The client's frames are drawn with a lower cap than the file names: it holds
                    # that one still. Without the file it lets go at its next look; then the wanted
                    # value is written again (below).
                    self.client_value, self.unconfirmed, self.removed_at = self.stuck, None, now
                    self.path.unlink(missing_ok=True)
                    self.file_value, self.changed_at = None, now
                    self.record['lower_cap_let_go'] += 1
                    self._note('file_taken_away_for_lower_cap', self.stuck)
                self.stuck = None
                self.record['current'] = self.file_value
                return self.file_value
            if target == self.file_value:
                self.record['current'] = self.file_value
                return self.file_value
            if self.file_value is not None:
                # The client may hold this value: whether it does is known at the next step.
                self.unconfirmed, self.removed_at = self.file_value, now
                self.path.unlink(missing_ok=True)
                self.file_value, self.changed_at = None, now
                self.record['removed'] += 1
                self._note('removed', self.unconfirmed)
            elif target is not None:
                holds = self.client_value if self.client_value is not None else None
                since = now - self.removed_at if self.removed_at is not None else float('inf')
                if self.unconfirmed is not None and self.unconfirmed != target:
                    if self.log_seen and holds is None and since >= FRAME_CAP_SETTLE_SECONDS:
                        self.unconfirmed = None        # it printed no "applied" for it, or went back
                    elif not self.log_seen and since >= FRAME_CAP_BLIND_SECONDS:
                        self.unconfirmed = None
                if (holds is not None and holds != target) or (self.unconfirmed is not None and self.unconfirmed != target):
                    self.record['waited_for_client'] += 1
                else:
                    staged = self.path.with_name(self.path.name + '.tmp')
                    staged.unlink(missing_ok=True)
                    staged.write_text(str(target) + '\n')
                    os.replace(staged, self.path)
                    self.file_value, self.changed_at = target, now
                    self.written_values.add(target)
                    self.record['written'] += 1
                    self._note('written', target)
            self.record['current'] = self.file_value
        except OSError as failure:
            self.record['error'] = (type(failure).__name__ + ': ' + str(failure))[:160]
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
            self.file_value = None
        return self.file_value

    def close(self):
        try:
            self.path.unlink(missing_ok=True)
        except OSError:
            pass
        self.file_value = None


def cpu_temperatures(root=Path('/sys/class/thermal'), limit=6):
    """14.0.17: the device's own temperature sensors in tenths of a degree, when an app may read them.

    The owner reads 67 to 72 C on the Thor's own overlay in Mercy Island; the app only knew the
    battery's temperature (25 to 29 C in that session). Android usually hides these files from an
    app: then this is None, and that is recorded too. [[type, deci-degrees], ...], hottest first.
    """
    rows = []
    try:
        names = sorted(name for name in os.listdir(root) if name.startswith('thermal_zone'))[:64]
    except OSError:
        return None
    for name in names:
        try:
            with open(Path(root) / name / 'temp') as handle:
                value = int(handle.read(32).strip())
            with open(Path(root) / name / 'type') as handle:
                kind = handle.read(48).strip()
        except (OSError, ValueError):
            continue
        if value > 1000:
            value //= 100                                    # millidegrees -> tenths of a degree
        if 0 < value < 1500:
            rows.append([kind[:32], value])
    rows.sort(key=lambda row: -row[1])
    return rows[:limit] or None


def cpu_max_khz(root=Path('/sys/devices/system/cpu')):
    """Per-CPU maximum frequency, to tell the clusters apart; None when hidden."""
    result = {}
    try:
        for cpu in range(64):
            path = root / ('cpu%d' % cpu) / 'cpufreq/cpuinfo_max_freq'
            if not path.exists():
                if cpu and not (root / ('cpu%d' % cpu)).exists():
                    break
                continue
            value = path.read_text().strip()
            if value.isdecimal():
                result[str(cpu)] = int(value)
    except OSError:
        return None
    return result or None


def priority_probe():
    """Called only in a disposable child; a denied restore cannot affect play."""
    original = os.getpriority(os.PRIO_PROCESS, 0)
    limits = resource.getrlimit(resource.RLIMIT_NICE)
    result = {'supported': False, 'original_nice': original,
              'rlimit_nice_soft': limits[0], 'rlimit_nice_hard': limits[1]}
    # Linux permits an unprivileged decrease down to 20 - rlim_cur. Do not
    # even lower the disposable child when its advertised limit cannot restore.
    if limits[0] != resource.RLIM_INFINITY and 20 - limits[0] > original:
        return dict(result, reason='inherited_limit_cannot_restore')
    target = min(19, original + NICE_INCREMENT)
    if target == original:
        return dict(result, reason='already_lowest_priority')
    try:
        os.setpriority(os.PRIO_PROCESS, 0, target)
        lowered = os.getpriority(os.PRIO_PROCESS, 0)
        os.setpriority(os.PRIO_PROCESS, 0, original)
        restored = os.getpriority(os.PRIO_PROCESS, 0)
        return dict(result, supported=lowered == target and restored == original,
                    lowered_nice=lowered, restored_nice=restored)
    except OSError as failure:
        return dict(result, reason='kernel_denied_probe', errno=failure.errno)


def checked_probe():
    try:
        child = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--probe'],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=3, check=False)
        base.require(child.returncode == 0 and len(child.stdout) <= 2048 and not child.stderr,
                     'Preparation scheduler probe failed')
        value = json.loads(child.stdout)
        base.require(type(value) is dict and type(value.get('supported')) is bool
                     and type(value.get('original_nice')) is int
                     and -20 <= value['original_nice'] <= 19, 'Malformed scheduler capability')
        if value['supported']:
            base.require(value.get('restored_nice') == value['original_nice']
                and value.get('lowered_nice') == min(19, value['original_nice'] + NICE_INCREMENT),
                'Scheduler probe did not prove restoration')
        return value
    except (OSError, ValueError, subprocess.TimeoutExpired, base.DiagnosticError) as failure:
        return {'supported': False, 'reason': 'probe_unavailable', 'error_type': type(failure).__name__}


class PreparationScheduler:
    """Lower only a new destination's tasks, restoring before readiness publication.

    With token/environment_name/increment, the same proofs weight an idle
    resident map that was launched with that token (IdleScheduler)."""
    def __init__(self, owner, map_id, *, probe=None, token=None, environment_name=ENVIRONMENT,
                 increment=NICE_INCREMENT, policy='temporary_plus_5_nice_exact_destination_threads',
                 sample_limit=SAMPLE_LIMIT):
        self.owner = owner
        self.scanner = copy.copy(owner.wine_owner)
        self.scanner.initialized = False
        self.scanner.receipt = copy.deepcopy(owner.wine_owner.receipt)
        self.scanner.dead_leaders, self.scanner.owned_workers = set(), set()
        self.increment, self.sample_limit = increment, sample_limit
        self.token = secrets.token_hex(32) if token is None else token
        if self.token not in owner.ctx.secrets:
            owner.ctx.secrets.append(self.token)
        self.needle = (environment_name + '=' + self.token).encode()
        self.environment = {environment_name: self.token}
        self.changed = {}
        self.groups = {}
        self.unresolved_inheritance = False
        self.next_sample = 0
        self.next_discovery = 0
        self.restored = False
        self.capability = checked_probe() if probe is None else probe
        self.report = {'format': 1, 'map_id': map_id,
            'policy': policy, 'nice_increment': increment,
            'ownership': 'diagnostic_and_unique_map_tokens_real_uid_group_and_thread_starttimes',
            'capability': self.capability, 'samples': [], 'changed_threads': 0,
            'restored_threads': 0, 'exited_threads': 0, 'unavailable_samples': 0,
            'restore_complete': False, 'game_or_shared_wine_processes_changed': False,
            'gpu_time_measured': False, 'physical_performance_gain_verified': False,
            'rss_is_not_pss': True, 'shared_pages_may_be_counted_more_than_once': True,
            'cpu_ticks_per_second': os.sysconf('SC_CLK_TCK'),
            'resource_scope': 'exact_destination_token_processes_only'}

    def _group_original(self, identity, tasks):
        key = (identity['proc_pid'], identity['starttime'])
        existing = self.groups.get(('nice', *key))
        if existing is not None or not tasks:
            return existing
        values = {os.getpriority(os.PRIO_PROCESS, task[2]) for task in tasks}
        if len(values) != 1:
            # Creator-TID provenance is absent from procfs; do not guess the
            # inherited baseline of a heterogeneous group.
            self.report['heterogeneous_groups_unchanged'] = self.report.get('heterogeneous_groups_unchanged', 0) + 1
            return None
        original = values.pop()
        stat = self.scanner.process_stat(self.scanner.proc_root / str(identity['proc_pid']))
        parents = [record for parent, record in self.groups.items()
                   if len(parent) == 2 and parent[0] == stat['parent']]
        inherited = False
        for parent in parents:
            parent_key = (parent['proc_pid'], parent['starttime'])
            parent_original = self.groups.get(('nice', *parent_key))
            if parent_original is not None and any(k[:2] == parent_key for k in self.changed):
                current = self.scanner.process_stat(self.scanner.proc_root / str(parent['proc_pid']))
                base.require(current['starttime'] == parent['starttime'], 'Destination parent identity changed')
                if original == min(19, parent_original + self.increment):
                    original, inherited = parent_original, True
        if not inherited and any(original == record[5] for record in self.changed.values()):
            self.unresolved_inheritance = True
            base.require(False, 'Unattributed destination child inherited scheduling weight')
        self.groups[('nice', *key)] = original
        if inherited:
            for task, info, tid in tasks:
                self.changed[(*key, info['pid'], info['starttime'])] = (
                    identity, task, info, tid, original, min(19, original + self.increment))
            self.report['changed_threads'] = len(self.changed)
        return original

    def _remember_group(self, identity):
        key = (identity['proc_pid'], identity['starttime'])
        base.require(key in self.groups or sum(len(k) == 2 for k in self.groups) < GROUP_LIMIT,
                     'Destination process observation bound exceeded')
        self.groups[key] = identity
        return key

    def _map_group(self, identity, deadline):
        current = self.scanner.inspect(identity['proc_pid'], deadline)
        if current is None:
            return None
        base.require(current == identity, 'Destination process identity changed')
        path = self.scanner.proc_root / str(identity['proc_pid'])
        def map_token(task):
            with (task / 'environ').open('rb') as environment:
                raw = environment.read(1024 * 1024 + 1)
            base.require(len(raw) <= 1024 * 1024, 'Destination environment exceeded bound')
            return self.needle in raw.split(b'\0')
        info = self.scanner.process_stat(path)
        if info['state'] != 'Z':
            return path if map_token(path) else None
        # Wine/FEX may leave a zombie Unix leader while workers still own the
        # process. Reuse the established owner's verified worker policy; the
        # empty leader environment alone is not proof that the map token left.
        for task, worker in self.scanner.live_tasks(path, deadline):
            status = self.scanner.status(task)
            base.require(status['uid'] == self.scanner.real_uid
                and status['tgid'] == identity['proc_pid'] and status['pid'] == worker['pid'],
                'Destination live worker group differs')
            if not self.scanner.has_token(task) or not map_token(task):
                continue
            after = self.scanner.process_stat(task)
            leader = self.scanner.process_stat(path)
            base.require(after['pid'] == worker['pid'] and after['starttime'] == worker['starttime']
                and leader['starttime'] == identity['starttime'], 'Destination live worker identity changed')
            if after['state'] != 'Z':
                return path
        return None

    def _tasks(self, identity, deadline):
        path = self._map_group(identity, deadline)
        if path is None:
            return
        entries = list((path / 'task').iterdir())
        base.require(len(entries) <= TASK_LIMIT, 'Destination task bound exceeded')
        for task in entries:
            base.require(time.monotonic() < deadline, 'Destination task observation timed out')
            if not task.name.isdecimal():
                continue
            try:
                status = self.scanner.status(task)
                info = self.scanner.process_stat(task)
                base.require(status['uid'] == self.scanner.real_uid
                    and status['tgid'] == identity['proc_pid']
                    and status['pid'] == info['pid'] == int(task.name), 'Destination task owner differs')
                if info['state'] == 'Z':
                    continue
                if self.scanner.direct_pid_view:
                    tid = info['pid']
                else:
                    base.require(len(status['namespace_pids']) == self.scanner.namespace_depth,
                                 'Destination task namespace differs')
                    tid = status['namespace_pids'][-1]
                base.require(tid > 0 and tid != os.getpid(), 'Invalid destination task')
                yield task, info, tid
            except FileNotFoundError:
                continue

    def _check_task(self, identity, task, info, deadline):
        current = self.scanner.process_stat(task)
        if current['state'] == 'Z' and current['starttime'] == info['starttime']:
            raise ProcessLookupError('Destination task exited')
        base.require(self._map_group(identity, deadline) is not None, 'Destination ownership disappeared')
        base.require(current['pid'] == info['pid'] and current['starttime'] == info['starttime']
                     and current['state'] != 'Z', 'Destination task identity changed')

    def sample(self):
        now = time.monotonic()
        if self.restored or now < self.next_sample:
            return
        self.next_sample = now + 5
        deadline = now + .5
        rows = []
        try:
            identities = [value for key, value in self.groups.items() if len(key) == 2]
            if now >= self.next_discovery:
                self.next_discovery = now + 15
                identities = self.scanner.scan(deadline)
            for identity in identities:
                try:
                    path = self._map_group(identity, deadline)
                    if path is None:
                        continue
                    group_key = self._remember_group(identity)
                    tasks = list(self._tasks(identity, deadline))
                    group_original = self._group_original(identity, tasks)
                    values = []
                    for task, info, tid in tasks:
                        key = (*group_key, info['pid'], info['starttime'])
                        before = os.getpriority(os.PRIO_PROCESS, tid)
                        target = min(19, group_original + self.increment) if group_original is not None else None
                        limit = self.capability.get('rlimit_nice_soft', 0)
                        restorable = limit == resource.RLIM_INFINITY or 20 - limit <= before
                        if (self.capability.get('supported') is True and group_original is not None
                                and restorable and key not in self.changed):
                            # A task created by an already weighted parent inherits
                            # its temporary nice value; restore it to that group's
                            # original weight, never to a guessed global default.
                            original = group_original if before == target and any(
                                k[:2] == group_key for k in self.changed) else before
                            lower = min(19, original + self.increment)
                            self._check_task(identity, task, info, deadline)
                            if before != lower:
                                os.setpriority(os.PRIO_PROCESS, tid, lower)
                            self.changed[key] = (identity, task, info, tid, original, lower)
                            self.report['changed_threads'] = len(self.changed)
                            self._check_task(identity, task, info, deadline)
                            base.require(os.getpriority(os.PRIO_PROCESS, tid) == lower,
                                         'Destination scheduler readback differs')
                        raw = (task / 'stat').read_text().rsplit(') ', 1)[1].split()
                        values.append({'tid': tid, 'starttime': info['starttime'],
                            'nice': os.getpriority(os.PRIO_PROCESS, tid),
                            'cpu_ticks': int(raw[11]) + int(raw[12])})
                    raw = (path / 'status').read_text().splitlines()
                    rss = [int(row.split()[1]) for row in raw if row.startswith('VmRSS:')]
                    membership = {}
                    for name in ('cgroup', 'autogroup'):
                        try:
                            value = (path / name).read_text()
                            membership[name] = value[:4096] if len(value) <= 4096 else 'unavailable_oversized'
                        except OSError:
                            membership[name] = 'unavailable'
                    rows.append({'pid': identity['pid'], 'starttime': identity['starttime'],
                        'rss_kib': rss[0] if len(rss) == 1 else None, 'tasks': values, **membership})
                except (FileNotFoundError, ProcessLookupError):
                    continue
            self.report['changed_threads'] = len(self.changed)
            if len(self.report['samples']) < self.sample_limit:
                pressure = pressure_observation(self.scanner.proc_root)
                self.report['samples'].append({'utc_ms': int(time.time() * 1000),
                    'monotonic_ms': int(now * 1000), 'processes': rows,
                    'observation_elapsed_ms': round((time.monotonic() - now) * 1000, 3),
                    'system_pressure': pressure})
        except (OSError, ValueError, base.DiagnosticError) as failure:
            self.report['unavailable_samples'] += 1
            self.report['last_error'] = type(failure).__name__
            # Once weighting started, unavailable ownership/readback cannot be
            # silently treated as an unchanged fallback. Restore or fail closed.
            if self.changed:
                self.restore()
            self.capability = dict(self.capability, supported=False)
            self.report['weighting_disabled_after_observation_error'] = True

    def restore(self):
        if self.restored:
            return
        if not self.changed:
            # No task was ever weighted, so no descendant can have inherited
            # our weight. Unsupported/denied telemetry must not delay readiness
            # or turn an unchanged fallback into a process-inspection failure.
            self.report.update(restore_complete=True, restoration_policy='no_mutations_to_restore')
            self.restored = True
            return
        deadline = time.monotonic() + 3
        base.require(not self.unresolved_inheritance, 'Destination inherited priority cannot be restored safely')
        previous_live = None
        completed, exited = set(), set()
        for attempt in range(4):
            live = set()
            # Restore creators first, then rediscover both processes and tasks.
            # Two unchanged passes rule out an omitted child of a lowered TID;
            # future children of restored creators inherit the original weight.
            for identity in self.scanner.scan(deadline):
                try:
                    if self._map_group(identity, deadline) is None:
                        continue
                    group_key = self._remember_group(identity)
                    tasks = list(self._tasks(identity, deadline))
                    original = self._group_original(identity, tasks)
                    for task, info, tid in tasks:
                        key = (*group_key, info['pid'], info['starttime'])
                        live.add(key)
                        if key not in self.changed and any(k[:2] == group_key for k in self.changed):
                            current = os.getpriority(os.PRIO_PROCESS, tid)
                            if current == min(19, original + self.increment):
                                self.changed[key] = (identity, task, info, tid, original, current)
                                self.report['changed_threads'] = len(self.changed)
                except (FileNotFoundError, ProcessLookupError):
                    continue
            for key, (identity, task, info, tid, original, lowered) in list(self.changed.items()):
                try:
                    self._check_task(identity, task, info, deadline)
                    current = os.getpriority(os.PRIO_PROCESS, tid)
                    base.require(current in (original, lowered), 'Destination priority changed outside preparation')
                    if current != original:
                        os.setpriority(os.PRIO_PROCESS, tid, original)
                    self._check_task(identity, task, info, deadline)
                    base.require(os.getpriority(os.PRIO_PROCESS, tid) == original,
                                 'Destination priority restoration failed')
                    completed.add(key)
                except (FileNotFoundError, ProcessLookupError):
                    exited.add(key)
            if live == previous_live:
                break
            previous_live = live
        else:
            base.require(False, 'Destination task population did not stabilize for restoration')
        self.report['restored_threads'], self.report['exited_threads'] = len(completed), len(exited)
        self.report['changed_threads'] = len(self.changed)
        self.report['restore_complete'] = True
        self.restored = True


if __name__ == '__main__':
    if sys.argv[1:] != ['--probe']:
        raise SystemExit(2)
    print(json.dumps(priority_probe(), separators=(',', ':')))
