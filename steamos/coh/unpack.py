"""Unpacking: the programs, and the two folder trees the game reads.

The packs are zip files stored inside a zip file, with 170,000 small files in
them. They are read in place, by several processes, straight into the client's
and the server's folders; a file both need is unpacked once and linked into the
other. Windows programs do not tell Foo from foo, so names that differ only in
case are one file, and the first layer that brings a file wins.
"""
import multiprocessing
import os
import struct
import zipfile
import zlib
from pathlib import Path, PurePosixPath

from .common import Problem, progress, require

STAMP = 1767225600  # 2026-01-01: older than every file the game makes from these
WORKERS = max(1, min(6, os.cpu_count() or 1))


class Window:
    """A stretch of a file, read as a file of its own (for a zip stored in a zip)."""

    def __init__(self, path, start=0, length=None):
        self.path = Path(path)
        self.start = start
        self.file = open(path, 'rb')
        whole = os.fstat(self.file.fileno()).st_size
        self.length = whole - start if length is None else length
        self.at = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = {0: 0, 1: self.at, 2: self.length}[whence] + offset
        return self.at

    def read(self, count=-1):
        left = max(0, self.length - self.at)
        count = left if count is None or count < 0 else min(count, left)
        data = os.pread(self.file.fileno(), count, self.start + self.at)
        self.at += len(data)
        return data

    def close(self):
        self.file.close()


def data_offset(descriptor, header):
    """Where a member's bytes begin, from its local header."""
    raw = os.pread(descriptor, 30, header)
    require(len(raw) == 30 and raw[:4] == b'PK\3\4', 'A pack is damaged (local header).')
    name, extra = struct.unpack_from('<HH', raw, 26)
    return header + 30 + name + extra


def inner_zip(path, member):
    """The zip file `member` inside the zip file `path`, as a Window."""
    with zipfile.ZipFile(path) as outer:
        info = outer.getinfo(member)
    require(info.compress_type == zipfile.ZIP_STORED and info.file_size == info.compress_size,
            f'{member} is packed in a way this installer does not read.')
    with open(path, 'rb') as source:
        return Window(path, data_offset(source.fileno(), info.header_offset), info.file_size)


def safe_name(name):
    parts = PurePosixPath(name).parts
    require(parts and not name.startswith('/') and '..' not in parts and '\\' not in name
            and all(ord(c) >= 32 for c in name) and ':' not in name, 'A pack holds an unsafe name: ' + repr(name))
    return parts


class Tree:
    """One folder tree for Windows programs: a name exists once, whatever its case."""

    def __init__(self, root):
        self.root = Path(root)
        self.folders = {(): self.root}
        self.files = set()

    def folder(self, parts):
        key = tuple(part.casefold() for part in parts)
        known = self.folders.get(key)
        if known is None:
            known = self.folder(parts[:-1]) / parts[-1]
            known.mkdir(exist_ok=True)
            self.folders[key] = known
        return known

    def place(self, name):
        """Where `name` goes, or None when an earlier layer brought it."""
        parts = safe_name(name)
        key = '/'.join(parts).casefold()
        if key in self.files:
            return None
        self.files.add(key)
        return str(self.folder(parts[:-1]) / parts[-1])


def spelled(root, name):
    """`name` under `root`, in the spelling that is on the disk already where there is one."""
    path = Path(root)
    for part in PurePosixPath(name).parts:
        exact = path / part
        if not exact.exists() and path.is_dir():
            part = next((entry for entry in sorted(os.listdir(path)) if entry.casefold() == part.casefold()), part)
        path = path / part
    return path


def write_member(descriptor, job):
    header, packed, unpacked, crc, method, targets, mode = job
    raw = os.pread(descriptor, packed, data_offset(descriptor, header))
    if method == zipfile.ZIP_DEFLATED:
        raw = zlib.decompress(raw, -15)
    if len(raw) != unpacked or zlib.crc32(raw) != crc:
        raise Problem('A pack is damaged: ' + targets[0])
    out = os.open(targets[0], os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            view = view[os.write(out, view):]
        os.fchmod(out, mode)
        os.utime(out, (STAMP, STAMP))
    finally:
        os.close(out)
    for other in targets[1:]:
        os.link(targets[0], other)
    return len(raw)


def _work(argument):
    path, base, jobs = argument
    descriptor = os.open(path, os.O_RDONLY)
    try:
        return sum(write_member(descriptor, (base + job[0], *job[1:])) for job in jobs)
    except Problem as error:
        return str(error)
    except (OSError, zlib.error, struct.error) as error:
        return f'{type(error).__name__}: {error}'
    finally:
        os.close(descriptor)


def layer(window, trees, label, *, only=lambda name: True, rename=lambda name: name, mode=0o444):
    """Unpack one zip into `trees`. Returns the number of files and bytes written.

    `trees` is a list of (Tree, wanted) pairs; wanted(name) says whether that
    tree takes the file.
    """
    jobs, total = [], 0
    with zipfile.ZipFile(window) as archive:
        for info in archive.infolist():
            if info.is_dir() or not only(info.filename):
                continue
            require(info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) and not info.flag_bits & 1,
                    'A pack holds a file this installer cannot read: ' + info.filename)
            name = rename(info.filename)
            targets = [place for tree, wanted in trees if wanted(name) and (place := tree.place(name))]
            if targets:
                jobs.append((info.header_offset, info.compress_size, info.file_size, info.CRC,
                             info.compress_type, targets, mode))
                total += info.file_size
    window.close()
    require(jobs, f'The pack for "{label}" does not hold what this installer expects.')
    jobs.sort()  # in the order of the pack, so that the disk reads ahead
    chunks, chunk, weight = [], [], 0
    for job in jobs:
        chunk.append(job)
        weight += job[1] + 4096
        if weight >= 8 * 1024 * 1024 or len(chunk) >= 1500:
            chunks.append((str(window.path), window.start, chunk))
            chunk, weight = [], 0
    if chunk:
        chunks.append((str(window.path), window.start, chunk))
    done = 0
    with multiprocessing.get_context('fork').Pool(min(WORKERS, max(1, len(chunks)))) as pool:
        for result in pool.imap_unordered(_work, chunks):
            if isinstance(result, str):
                raise Problem(f'Unpacking {label} failed: {result}')
            done += result
            progress(f'  {label}: {done * 100 // max(1, total)}%')
    progress(f'  {label}: {len(jobs):,} files', last=True)
    return len(jobs), total


def hard_links_work(folder):
    """Sockets, links and permissions: an SD card with a Windows file system has none of them."""
    folder.mkdir(parents=True, exist_ok=True)
    first, second = folder / '.link-a', folder / '.link-b'
    try:
        for path in (first, second):
            path.unlink(missing_ok=True)
        first.write_bytes(b'x')
        os.link(first, second)
        os.chmod(first, 0o600)
        return second.stat().st_nlink == 2 and first.stat().st_mode & 0o777 == 0o600
    except OSError:
        return False
    finally:
        for path in (first, second):
            path.unlink(missing_ok=True)
