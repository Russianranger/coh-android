"""Child programs: started in their own session, their output in a file, stopped for certain."""
import os
import signal
import subprocess
import time
from pathlib import Path

from .common import note


class Child:
    """One program. Its own session keeps a closed terminal window from killing it before the save."""

    def __init__(self, label, command, *, env, cwd, log):
        self.label = label
        self.log = Path(log)
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with open(self.log, 'ab') as out:
            self.process = subprocess.Popen([str(part) for part in command], env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                                            stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        self.started = time.monotonic()
        self.read = 0  # how far fresh_lines has come in the log
        note(f'started {label} (process {self.process.pid})')

    @property
    def pid(self):
        return self.process.pid

    def alive(self):
        return self.process.poll() is None

    def text(self, limit=4 * 1024 * 1024):
        """The last `limit` bytes of what the program wrote."""
        try:
            with open(self.log, 'rb') as source:
                source.seek(0, os.SEEK_END)
                end = source.tell()
                source.seek(max(0, end - limit))
                return source.read().decode('utf-8', 'replace')
        except FileNotFoundError:
            return ''

    def fresh_lines(self):
        """The whole lines the program wrote since this was last asked."""
        try:
            with open(self.log, 'rb') as source:
                source.seek(self.read)
                raw = source.read(8 * 1024 * 1024)
        except FileNotFoundError:
            return []
        end = raw.rfind(b'\n') + 1
        self.read += end
        return raw[:end].decode('utf-8', 'replace').splitlines()

    def rename(self, name):
        """Give the log a better name; the program goes on writing to it."""
        target = self.log.with_name(name)
        self.log.rename(target)
        self.log = target

    def stop(self, patience=5):
        if not self.alive():
            return
        for number, wait in ((signal.SIGTERM, patience), (signal.SIGKILL, 5)):
            try:
                os.killpg(self.process.pid, number)
            except ProcessLookupError:
                pass
            try:
                self.process.wait(timeout=wait)
                break
            except subprocess.TimeoutExpired:
                continue
        note(f'stopped {self.label} (exit code {self.process.returncode})')


def run(command, *, env, cwd=None, timeout=60, log=None, check=True):
    """Run a program to its end; returns (exit code, output)."""
    result = subprocess.run([str(part) for part in command], env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, start_new_session=True)
    text = result.stdout.decode('utf-8', 'replace')
    if log is not None:
        with open(log, 'a', encoding='utf-8') as out:
            out.write(f'$ {Path(str(command[0])).name} {" ".join(str(c) for c in command[1:])}\n{text}\n'
                      f'-> {result.returncode}\n')
    if check and result.returncode:
        raise RuntimeError(f'{Path(str(command[0])).name} ended with {result.returncode}: {text[-800:]}')
    return result.returncode, text
