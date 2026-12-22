#!/usr/bin/env python3
"""Pipeline inputs that outlive the 90 days GitHub keeps a workflow artifact.

The build, runtime and APK workflows take fixed inputs (the retained app with the
client data, the reviewed asset archives, the PRoot sources, the DbServer base and
the navigation maps) from earlier workflow runs. GitHub deletes a run's artifacts
90 days after upload: the first of them on 2026-12-27, the runtime stage's on
2026-12-30. `armport-pinned-inputs.yml` copies each artifact, as the files
`actions/download-artifact` extracts, into a release (release files do not expire);
`armport/ci-inputs/pins.json` names the release files with their sizes and SHA-256,
and `fetch` puts the same files where the artifact download put them.

  plan   the request and the pins -> what a copy run still has to copy
  pack   one downloaded artifact folder -> tar parts under 2 GiB and a record
  pins   the records, the pins kept and the release's file list -> pins.json
  fetch  ARTIFACT RUN_ID DEST -> the artifact's files in DEST, verified
  tree   the digest of a folder's files (names, sizes, SHA-256)

One input is not copied into the release: the keystore every APK is signed with
(`coh-client-interactive-signing`, bootstrap run 36731428735 of 2026-09-30). A
release file is public for good, so that copy needs the owner's word; until then
`armport-pinned-inputs.yml` uploads the same three files as an artifact of its own
run, which lasts another 90 days, and SIGNER_RUN_ID in `armport-thor-apk.yml` is
set to that run.

  signing-source  the run the APK workflow takes the keystore from
  signing-check   DIR holds the bootstrap run's three files, byte for byte

Only the Python standard library; runs on the Linux and Windows runners.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

PINS = Path(__file__).resolve().parent.parent / 'armport' / 'ci-inputs' / 'pins.json'
REQUEST = PINS.parent / 'request.json'
APK_WORKFLOW = PINS.parent.parent.parent / '.github' / 'workflows' / 'armport-thor-apk.yml'
APK_BUILDER = PINS.parent.parent / 'app' / 'build_thor_apk.py'
SIGNING_ARTIFACT = 'coh-client-interactive-signing'
SIGNING_FILES = ('certificate.der', 'coh-client-interactive.jks', 'signing-identity.json')
SIGNING_KEYS = {'artifact', 'bootstrap_run_id', 'files', 'bytes', 'tree_sha256', 'certificate_sha256', 'kept_as', 'expires'}
PART_BYTES = 1900 * 1024 * 1024            # a release file must be under 2 GiB
PART_LIMIT = 16
BLOCK = 1024 * 1024
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,99}')
DIGEST = re.compile(r'[0-9a-f]{64}')
DOWNLOAD_SECONDS = 1800
ATTEMPTS = 3


class PinError(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise PinError(message)


def part_name(artifact, run_id, index):
    return f'{artifact}-{run_id}.tar.{index:03d}'


def regular_files(root):
    """Relative POSIX names of the regular files under root, sorted; nothing else may be there."""
    root = Path(root)
    names = []
    for directory, folders, files in os.walk(root, followlinks=False):
        for name in folders + files:
            path = Path(directory) / name
            require(not path.is_symlink(), 'A link is not an artifact file: ' + name)
        for name in files:
            path = Path(directory) / name
            require(path.is_file(), 'Not a regular file: ' + name)
            names.append(path.relative_to(root).as_posix())
    return sorted(names)


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        while True:
            block = stream.read(BLOCK)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def tree_digest(root):
    """(files, bytes, sha256) over 'name<TAB>size<TAB>sha256' lines of every file, sorted by name."""
    root = Path(root)
    digest, count, total = hashlib.sha256(), 0, 0
    for name in regular_files(root):
        path = root / name
        size = path.stat().st_size
        digest.update(f'{name}\t{size}\t{file_sha256(path)}\n'.encode())
        count, total = count + 1, total + size
    return count, total, digest.hexdigest()


class PartWriter:
    """A write-only stream cut into numbered files of at most part_bytes."""

    def __init__(self, directory, artifact, run_id, part_bytes):
        self.directory, self.artifact, self.run_id = Path(directory), artifact, run_id
        self.part_bytes, self.parts, self.total = part_bytes, [], hashlib.sha256()
        self.stream = self.digest = None
        self.written = self.bytes = 0

    def _open(self):
        require(len(self.parts) < PART_LIMIT, 'Too many parts for one artifact')
        name = part_name(self.artifact, self.run_id, len(self.parts))
        self.stream, self.digest, self.written = (self.directory / name).open('xb'), hashlib.sha256(), 0
        self.parts.append({'name': name})

    def _close(self):
        if self.stream is not None:
            self.stream.close()
            self.parts[-1].update(bytes=self.written, sha256=self.digest.hexdigest())
            self.stream = None

    def write(self, data):
        view = memoryview(data)
        while len(view):
            if self.stream is None or self.written == self.part_bytes:
                self._close()
                self._open()
            block = view[:self.part_bytes - self.written]
            self.stream.write(block)
            self.digest.update(block)
            self.total.update(block)
            self.written += len(block)
            self.bytes += len(block)
            view = view[len(block):]
        return len(data)

    def close(self):
        self._close()


def pack(artifact, run_id, source, output, part_bytes=PART_BYTES):
    """Tar the files of one extracted artifact into parts; returns the record."""
    require(NAME.fullmatch(artifact or '') and isinstance(run_id, int) and run_id > 0, 'Invalid artifact name or run')
    source, output = Path(source), Path(output)
    require(source.is_dir() and not source.is_symlink(), 'The artifact folder is missing')
    names = regular_files(source)
    require(names, 'The artifact folder is empty')
    output.mkdir(parents=True, exist_ok=True)
    files, total, tree = tree_digest(source)
    writer = PartWriter(output, artifact, run_id, part_bytes)
    with tarfile.open(fileobj=writer, mode='w|', format=tarfile.PAX_FORMAT) as archive:
        for name in names:
            info = archive.gettarinfo(str(source / name), arcname=name)
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            info.mode = 0o755 if info.mode & 0o100 else 0o644
            with (source / name).open('rb') as stream:
                archive.addfile(info, stream)
    writer.close()
    record = {'artifact': artifact, 'run_id': run_id, 'files': files, 'bytes': total, 'tree_sha256': tree,
              'tar_bytes': writer.bytes, 'tar_sha256': writer.total.hexdigest(), 'parts': writer.parts}
    (output / f'{artifact}-{run_id}.json').write_text(json.dumps(record, indent=1, sort_keys=True) + '\n')
    return record


def valid_record(record, with_assets):
    part_keys = {'name', 'bytes', 'sha256'} | ({'asset_id'} if with_assets else set())
    return (isinstance(record, dict)
            and set(record) == {'artifact', 'run_id', 'files', 'bytes', 'tree_sha256', 'tar_bytes', 'tar_sha256', 'parts'}
            and isinstance(record['artifact'], str) and NAME.fullmatch(record['artifact'])
            and type(record['run_id']) is int and record['run_id'] > 0
            and type(record['files']) is int and record['files'] > 0
            and type(record['bytes']) is int and record['bytes'] >= 0
            and type(record['tar_bytes']) is int and record['tar_bytes'] > 0
            and all(isinstance(record[key], str) and DIGEST.fullmatch(record[key]) for key in ('tree_sha256', 'tar_sha256'))
            and isinstance(record['parts'], list) and 0 < len(record['parts']) <= PART_LIMIT
            and all(isinstance(part, dict) and set(part) == part_keys
                    and part['name'] == part_name(record['artifact'], record['run_id'], index)
                    and type(part['bytes']) is int and 0 < part['bytes'] < 2 * 1024**3
                    and isinstance(part['sha256'], str) and DIGEST.fullmatch(part['sha256'])
                    and (not with_assets or (type(part['asset_id']) is int and part['asset_id'] > 0))
                    for index, part in enumerate(record['parts']))
            and sum(part['bytes'] for part in record['parts']) == record['tar_bytes'])


def build_pins(records, assets, tag, repository, kept=None):
    """pins.json from the pack records and the release's files ([{id, name, size}, ...]).

    kept is the pins document of an earlier run: an input it holds and this run did not copy again
    stays as it is, when the release still holds every part under the same file id and size. Its
    artifact is not needed for that (the first of them are deleted on 2026-12-27)."""
    require(isinstance(tag, str) and NAME.fullmatch(tag), 'Invalid release tag')
    require(isinstance(repository, str) and re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', repository), 'Invalid repository')
    by_name = {}
    for asset in assets:
        require(isinstance(asset, dict) and type(asset.get('id')) is int and isinstance(asset.get('name'), str)
                and type(asset.get('size')) is int and asset['name'] not in by_name, 'Invalid release file list')
        by_name[asset['name']] = asset
    inputs, seen = [], set()
    for record in sorted(records, key=lambda value: (value.get('artifact', ''), value.get('run_id', 0))):
        require(valid_record(record, False), 'Invalid pack record')
        key = (record['artifact'], record['run_id'])
        require(key not in seen, 'An artifact is recorded twice')
        seen.add(key)
        parts = []
        for part in record['parts']:
            asset = by_name.get(part['name'])
            require(asset is not None and asset['size'] == part['bytes'],
                    'The release does not hold ' + part['name'] + ' at its recorded size')
            parts.append(dict(part, asset_id=asset['id']))
        inputs.append(dict(record, parts=parts))
    if kept is not None:
        require(isinstance(kept, dict) and kept.get('release_tag') == tag and kept.get('repository') == repository
                and isinstance(kept.get('inputs'), list) and all(valid_record(record, True) for record in kept['inputs']),
                'The kept pins are not pins of this release')
        for record in kept['inputs']:
            key = (record['artifact'], record['run_id'])
            if key in seen:                 # copied again by this run: the new record stands
                continue
            seen.add(key)
            for part in record['parts']:
                asset = by_name.get(part['name'])
                require(asset is not None and asset['id'] == part['asset_id'] and asset['size'] == part['bytes'],
                        'The release no longer holds ' + part['name'] + ' as it is pinned')
            inputs.append(record)
        inputs.sort(key=lambda value: (value['artifact'], value['run_id']))
    require(inputs, 'No inputs')
    return {'format': 1, 'policy': 'retained_workflow_artifacts_as_release_files_v1',
            'repository': repository, 'release_tag': tag, 'inputs': inputs}


def load_pins(path=None):
    document = json.loads(Path(path or PINS).read_text(encoding='utf-8'))
    require(isinstance(document, dict)
            and set(document) == {'format', 'policy', 'repository', 'release_tag', 'inputs'}
            and document['format'] == 1 and isinstance(document['inputs'], list)
            and all(valid_record(record, True) for record in document['inputs']), 'Invalid pins file')
    keys = [(record['artifact'], record['run_id']) for record in document['inputs']]
    require(len(set(keys)) == len(keys), 'An input is pinned twice')
    return document


def find_pin(document, artifact, run_id):
    for record in document['inputs']:
        if record['artifact'] == artifact and record['run_id'] == run_id:
            return record
    return None


def load_request(path=None):
    """(document, [(artifact, run_id), ...]) of request.json: the list of inputs the release is to hold."""
    document = json.loads(Path(path or REQUEST).read_text(encoding='utf-8'))
    require(isinstance(document, dict) and document.get('format') == 1
            and isinstance(document.get('release_tag'), str) and NAME.fullmatch(document['release_tag'])
            and isinstance(document.get('inputs'), list) and document['inputs'], 'Invalid request file')
    keys = []
    for row in document['inputs']:
        require(isinstance(row, dict) and isinstance(row.get('artifact'), str) and NAME.fullmatch(row['artifact'])
                and type(row.get('run_id')) is int and row['run_id'] > 0, 'Invalid request row')
        keys.append((row['artifact'], row['run_id']))
    require(len(set(keys)) == len(keys), 'An input is requested twice')
    return document, keys


def plan(request=None, pins=None, everything=False):
    """What a copy run has to copy: the requested inputs the pins do not hold (all of them with everything).

    An input that is pinned needs its artifact no more, so a run after an artifact's deletion still
    succeeds as long as it has nothing of that artifact to copy."""
    document, wanted = load_request(request)
    held_document = load_pins(pins)
    require(held_document['release_tag'] == document['release_tag'], 'The pins belong to another release')
    held = {(record['artifact'], record['run_id']) for record in held_document['inputs']}
    require(held <= set(wanted), 'A pinned input is not in the request file')
    copy = [key for key in wanted if everything or key not in held]
    return {'copy': [{'artifact': artifact, 'run': str(run_id)} for artifact, run_id in copy],
            'kept': len(wanted) - len(copy), 'requested': len(wanted)}


def signing_source(workflow=None):
    """The run the APK workflow takes the signing keystore from: its one SIGNER_RUN_ID line."""
    text = Path(workflow or APK_WORKFLOW).read_text(encoding='utf-8')
    found = re.findall(r"^  SIGNER_RUN_ID: '([1-9][0-9]{0,18})'[ \t]*(?:#.*)?$", text, re.M)
    require(len(found) == 1 and text.count('SIGNER_RUN_ID:') == 1, 'The APK workflow does not name one signing run')
    return int(found[0])


def builder_signer(builder=None):
    """The certificate SHA-256 the APK builder requires of every build (the installed app's lineage)."""
    found = re.findall(r"^SIGNER = '([0-9a-f]{64})'$", Path(builder or APK_BUILDER).read_text(encoding='utf-8'), re.M)
    require(len(found) == 1, 'The APK builder does not name one signer certificate')
    return found[0]


def signing_identity(request=None):
    """The signing entry of request.json: what the keystore folder has to be."""
    document, _ = load_request(request)
    entry = document.get('signing')
    require(isinstance(entry, dict) and set(entry) == SIGNING_KEYS and entry['artifact'] == SIGNING_ARTIFACT
            and type(entry['bootstrap_run_id']) is int and entry['bootstrap_run_id'] > 0
            and entry['files'] == len(SIGNING_FILES) and type(entry['bytes']) is int and entry['bytes'] > 0
            and all(isinstance(entry[key], str) and DIGEST.fullmatch(entry[key]) for key in ('tree_sha256', 'certificate_sha256'))
            and isinstance(entry['kept_as'], str) and isinstance(entry['expires'], str)
            and re.fullmatch(r'\d{4}-\d{2}-\d{2}', entry['expires']), 'Invalid signing entry in the request file')
    return entry


def signing_check(directory, request=None, builder=None):
    """The folder is the bootstrap run's signing folder: three files, their names, sizes and SHA-256.

    Nothing of the files is printed or returned but sizes and digests. The certificate is also the one
    the APK builder demands, when the builder's source is at hand."""
    entry = signing_identity(request)
    directory = Path(directory)
    require(directory.is_dir() and not directory.is_symlink(), 'The signing folder is missing')
    require(tuple(regular_files(directory)) == SIGNING_FILES, 'The signing folder does not hold exactly its three files')
    files, total, tree = tree_digest(directory)
    seen = {name: [(directory / name).stat().st_size, file_sha256(directory / name)] for name in SIGNING_FILES}
    require((files, total, tree) == (entry['files'], entry['bytes'], entry['tree_sha256']),
            'The signing files are not the bootstrap run\'s: ' + json.dumps(seen, sort_keys=True))
    certificate = file_sha256(directory / 'certificate.der')
    require(certificate == entry['certificate_sha256'], 'The certificate is not the recorded one')
    path = Path(builder or APK_BUILDER)
    checked_builder = path.is_file()
    if checked_builder:
        require(builder_signer(path) == certificate, 'The certificate is not the one the APK builder requires')
    return {'artifact': SIGNING_ARTIFACT, 'bootstrap_run_id': entry['bootstrap_run_id'], 'files': files, 'bytes': total,
            'tree_sha256': tree, 'certificate_sha256': certificate, 'builder_requires_this_certificate': checked_builder}


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(newurl.startswith('https://'), 'A release download left HTTPS')
        # Authorization is an unredirected header of the first request only.
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def release_download(repository, asset_id, target, size, environment=None, opener=None):
    """One release file by its id into target (new); the caller checks the digest."""
    env = os.environ if environment is None else environment
    token = env.get('GH_TOKEN', '') or env.get('GITHUB_TOKEN', '')
    request = urllib.request.Request(
        f'https://api.github.com/repos/{repository}/releases/assets/{asset_id}',
        headers={'Accept': 'application/octet-stream', 'User-Agent': 'coh-pinned-inputs'})
    if token:
        request.add_unredirected_header('Authorization', 'Bearer ' + token)
    opener = opener or urllib.request.build_opener(Redirect())
    started, received = time.monotonic(), 0
    try:
        with opener.open(request, timeout=60) as source, open(target, 'xb') as stream:
            while True:
                require(time.monotonic() - started <= DOWNLOAD_SECONDS, 'A release download took too long')
                block = source.read(BLOCK)
                if not block:
                    break
                received += len(block)
                require(received <= size, 'A release file is larger than its pin')
                stream.write(block)
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        # Neither the URL nor the response body may reach a log: a redirect target is signed.
        raise PinError(f'HTTP status {status} for release file {asset_id}') from None
    except urllib.error.URLError:
        raise PinError(f'No connection for release file {asset_id}') from None
    return received


class PartReader:
    """The parts of one input as a read-only stream; each part is fetched, checked, read and removed."""

    def __init__(self, record, repository, scratch, download):
        self.record, self.repository, self.scratch, self.download = record, repository, Path(scratch), download
        self.index, self.stream, self.path = 0, None, None
        self.total, self.bytes = hashlib.sha256(), 0

    def _next(self):
        self._drop()
        if self.index == len(self.record['parts']):
            return False
        part = self.record['parts'][self.index]
        path, failure = self.scratch / part['name'], None
        for attempt in range(ATTEMPTS):
            if path.exists():
                path.unlink()
            try:
                received = self.download(self.repository, part['asset_id'], path, part['bytes'])
                require(received == part['bytes'] and file_sha256(path) == part['sha256'],
                        'Size or SHA-256 of ' + part['name'] + ' differs from its pin')
                failure = None
                break
            except (PinError, OSError) as error:
                failure = error if isinstance(error, PinError) else PinError(type(error).__name__ + ' while fetching ' + part['name'])
                if attempt + 1 < ATTEMPTS:
                    time.sleep(5 * (attempt + 1))
        if failure is not None:
            if path.exists():
                path.unlink()
            raise failure
        self.path, self.stream, self.index = path, path.open('rb'), self.index + 1
        return True

    def _drop(self):
        if self.stream is not None:
            self.stream.close()
            self.stream = None
        if self.path is not None:
            self.path.unlink()
            self.path = None

    def read(self, size=BLOCK):
        """Up to size bytes (a short read is not the end); b'' only after the last part."""
        if size is None or size < 0:
            size = BLOCK
        while True:
            if self.stream is None and not self._next():
                return b''
            block = self.stream.read(size)
            if block:
                self.total.update(block)
                self.bytes += len(block)
                return block
            self._drop()

    def drain(self):
        while self.read(BLOCK):
            pass

    def close(self):
        self._drop()


def extract(reader, destination, now=None):
    """Regular files only, below destination, with the extraction time as their time (as an artifact download)."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    stamp, count = (time.time() if now is None else now), 0
    with tarfile.open(fileobj=reader, mode='r|') as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            require(member.isfile() and not name.is_absolute() and '..' not in name.parts
                    and name.parts and '\\' not in member.name and ':' not in member.name,
                    'An archive member is not a plain file below the target')
            target = destination.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            with target.open('wb') as stream:
                shutil.copyfileobj(source, stream, BLOCK)
            os.chmod(target, 0o755 if member.mode & 0o100 else 0o644)
            os.utime(target, (stamp, stamp))
            count += 1
    return count


def fetch(artifact, run_id, destination, pins=None, download=release_download, verify_tree=False, scratch=None):
    """The pinned artifact's files into destination; None when nothing is pinned for (artifact, run_id)."""
    document = load_pins(pins)
    record = find_pin(document, artifact, run_id)
    if record is None:
        return None
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='pinned-input-', dir=scratch or destination.parent))
    reader = PartReader(record, document['repository'], work, download)
    try:
        count = extract(reader, destination)
        reader.drain()
        require(reader.bytes == record['tar_bytes'] and reader.total.hexdigest() == record['tar_sha256'],
                'The archive of ' + artifact + ' differs from its pin')
        require(count == record['files'], 'The archive of ' + artifact + ' holds another number of files')
        receipt = {'artifact': artifact, 'run_id': run_id, 'files': count, 'tar_bytes': reader.bytes,
                   'tar_sha256': record['tar_sha256'], 'release_tag': document['release_tag'], 'tree_verified': False}
        if verify_tree:
            files, total, tree = tree_digest(destination)
            require((files, total, tree) == (record['files'], record['bytes'], record['tree_sha256']),
                    'The extracted files of ' + artifact + ' differ from the artifact')
            receipt['tree_verified'] = True
        return receipt
    finally:
        reader.close()
        shutil.rmtree(work, ignore_errors=True)


def github_output(name, value):
    path = os.environ.get('GITHUB_OUTPUT')
    if path:
        with open(path, 'a', encoding='utf-8') as stream:
            stream.write(f'{name}={value}\n')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser('pack')
    command.add_argument('--artifact', required=True)
    command.add_argument('--run-id', type=int, required=True)
    command.add_argument('--dir', type=Path, required=True)
    command.add_argument('--out', type=Path, required=True)
    command = commands.add_parser('plan')
    command.add_argument('--request', type=Path)
    command.add_argument('--pins', type=Path)
    command.add_argument('--all', action='store_true', help='every requested input, also the pinned ones')
    command = commands.add_parser('pins')
    command.add_argument('--records', type=Path, required=True)
    command.add_argument('--assets', type=Path, required=True)
    command.add_argument('--keep', type=Path, help='the pins of earlier runs; what this run did not copy stays pinned')
    command.add_argument('--tag', required=True)
    command.add_argument('--repository', required=True)
    command.add_argument('--output', type=Path, required=True)
    command = commands.add_parser('signing-source')
    command.add_argument('--workflow', type=Path)
    command = commands.add_parser('signing-check')
    command.add_argument('directory', type=Path)
    command.add_argument('--request', type=Path)
    command.add_argument('--builder', type=Path)
    command = commands.add_parser('fetch')
    command.add_argument('artifact')
    command.add_argument('run_id', type=int)
    command.add_argument('destination', type=Path)
    command.add_argument('--pins', type=Path)
    command.add_argument('--optional', action='store_true',
                         help='no pin for this artifact and run is not a failure (output fetched=false)')
    command.add_argument('--verify-tree', action='store_true')
    command = commands.add_parser('tree')
    command.add_argument('directory', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'pack':
            record = pack(args.artifact, args.run_id, args.dir, args.out)
            print(json.dumps({key: record[key] for key in ('artifact', 'run_id', 'files', 'bytes', 'tree_sha256', 'tar_bytes')}
                             | {'parts': len(record['parts'])}, sort_keys=True))
        elif args.command == 'plan':
            result = plan(args.request, args.pins, args.all)
            github_output('inputs', json.dumps(result['copy'], separators=(',', ':')))
            github_output('count', len(result['copy']))
            print(json.dumps(result, sort_keys=True))
        elif args.command == 'pins':
            records = [json.loads(path.read_text(encoding='utf-8')) for path in sorted(args.records.glob('*.json'))]
            assets = json.loads(args.assets.read_text(encoding='utf-8'))
            kept = load_pins(args.keep) if args.keep else None
            document = build_pins(records, assets, args.tag, args.repository, kept)
            args.output.write_text(json.dumps(document, indent=1, sort_keys=True) + '\n', encoding='utf-8')
            print(json.dumps({'inputs': len(document['inputs']), 'copied_by_this_run': len(records),
                              'parts': sum(len(record['parts']) for record in document['inputs']),
                              'tar_bytes': sum(record['tar_bytes'] for record in document['inputs'])}, sort_keys=True))
        elif args.command == 'signing-source':
            run = signing_source(args.workflow)
            github_output('run', run)
            print(json.dumps({'artifact': SIGNING_ARTIFACT, 'run_id': run}, sort_keys=True))
        elif args.command == 'signing-check':
            print(json.dumps(signing_check(args.directory, args.request, args.builder), sort_keys=True))
        elif args.command == 'fetch':
            receipt = fetch(args.artifact, args.run_id, args.destination, args.pins, verify_tree=args.verify_tree)
            if receipt is None:
                require(args.optional, f'No pinned release files for {args.artifact} of run {args.run_id}')
                github_output('fetched', 'false')
                print(json.dumps({'artifact': args.artifact, 'run_id': args.run_id, 'pinned': False}, sort_keys=True))
            else:
                github_output('fetched', 'true')
                print(json.dumps(receipt, sort_keys=True))
        else:
            files, total, tree = tree_digest(args.directory)
            print(json.dumps({'files': files, 'bytes': total, 'tree_sha256': tree}, sort_keys=True))
    except PinError as error:
        print('Pinned input failed: ' + str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
