#!/usr/bin/env python3
"""A test APK kept past its run: the files and the notes of a pre-release that is never "latest".

Run without publish_release, the APK workflow leaves its APK with the run, and GitHub deletes a
run's files after 30 days. Owner, 2026-12-26, asked whether a permanent copy of the Odin 3 test
APK should be stored as a file in a GitHub pre-release, not marked "latest": "Yes".

This script is the part of that which needs no network.

prepare takes what actions/download-artifact extracted from the run and refuses it unless it is
that run's APK: the three files the APK builder writes and nothing else; the checksum given on
the command line (the one in the owner's records) equal to the file's, to the builder's report
and to its checksum file; the report's commit equal to the run's; and the Adreno 8xx driver
archive inside the APK equal to the report's record of it. It then writes the pre-release's
files under names that cannot be taken for the published APK's, its notes (fifty lines at
most, as the owner asked of release notes on 2026-12-23) and a plan.

files checks, in the job that uploads, that the files are still the ones prepare wrote.

confirm reads what GitHub shows after the workflow has made the pre-release and refuses
anything but: that tag at that commit, a pre-release, not a draft, those files at those sizes,
and the repository's latest release where it was before.

The workflow is .github/workflows/armport-odin3-test-release.yml. Nothing here deletes or
replaces anything.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import zipfile

APK_WORKFLOW = '.github/workflows/armport-thor-apk.yml'
REPORT_NAME = 'thor-apk-build-report.json'
STORED_REPORT_NAME = 'odin3-test-apk-build-report.json'
BRANCH = 'odin3'
TAG = re.compile(r'odin3-test-apk-(\d{4}-\d{2}-\d{2})(?:-\d{1,2})?')
APK = re.compile(r'COH-Atlas-Gameplay-(\d+\.\d+\.\d+)\.apk')
RUNTIME = 'assets/runtime/'
DRIVER_LIMIT = 64 << 20
NOTES_LIMIT = 50
LINE_LIMIT = 120

# What the branch adds to the published app, for the notes. It describes the branch as it stood
# when this was written (commit f7c6ffc3b): bring it up to date before a later test APK is stored.
# The workflow's dry run prints the notes, so they are read before anything is published.
CHANGES = (
    '- A second graphics driver package, for the Adreno 8xx ({archive}, Mesa {mesa}, {driver_bytes:,} bytes).',
    '  The game picks a package by the chip the device reports; the Thor\'s chips keep theirs.',
    '  Experimental: it has never run on a GPU.',
    '- Android 15: when Android\'s six-hour limit for the app\'s background work runs out, the app stops in',
    '  order instead of being ended, and a start the app refuses no longer ends it.',
    '- Every exported report has the device\'s kernel, memory page size, processor cores, GPU model and chip.',
    '- A device whose memory pages are not 4 KB gets a plain refusal in place of a failed start.',
    '- Option "Adreno 8xx only (experimental): render without tile memory", off by default.',
)


class Refused(ValueError):
    """What was given is not what may be published."""


def require(condition, message):
    if not condition:
        raise Refused(message)


def digest(path):
    total = hashlib.sha256()
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            total.update(block)
    return total.hexdigest()


def checked_run(run):
    """The run is one successful, dispatched run of the APK workflow on the branch."""
    require(isinstance(run, dict) and run.get('path') == APK_WORKFLOW and run.get('status') == 'completed'
            and run.get('conclusion') == 'success' and run.get('event') == 'workflow_dispatch'
            and run.get('head_branch') == BRANCH and re.fullmatch('[0-9a-f]{40}', run.get('head_sha') or '')
            and type(run.get('id')) is int,
            'Not one successful, dispatched run of the APK workflow on ' + BRANCH)
    return run


def checked_artifact(artifact, run, sha256):
    """(apk path, report, raw report bytes) of an artifact folder that is this run's APK and nothing else."""
    require(artifact.is_dir() and not artifact.is_symlink(), 'The artifact folder is missing')
    entries = sorted(artifact.iterdir(), key=lambda entry: entry.name)
    require(all(entry.is_file() and not entry.is_symlink() for entry in entries),
            'The artifact must hold plain files only')
    names = [entry.name for entry in entries]
    require(REPORT_NAME in names, 'The artifact has no ' + REPORT_NAME)
    raw = (artifact / REPORT_NAME).read_bytes()
    try:
        report = json.loads(raw)
    except ValueError:
        report = None
    require(isinstance(report, dict) and report.get('format') == 1, 'The build report cannot be read')
    name = report.get('apk')
    named = APK.fullmatch(name) if isinstance(name, str) else None
    require(named and report.get('version_name') == named.group(1) and type(report.get('version_code')) is int,
            'The build report names no APK of this app')
    require(names == sorted([name, name + '.sha256', REPORT_NAME]),
            'The artifact must hold the APK, its checksum file and its build report, and nothing else: ' + repr(names))
    apk = artifact / name
    actual = digest(apk)
    require(actual == sha256, 'The APK is not the one expected: its SHA-256 is ' + actual)
    require(report.get('sha256') == actual and report.get('bytes') == apk.stat().st_size,
            'The build report describes another APK')
    require((artifact / (name + '.sha256')).read_bytes() == (actual + '  ' + name + '\n').encode(),
            'The checksum file does not match the APK')
    require(report.get('repository_commit') == run['head_sha'], 'The APK was not built from the run\'s commit')
    require(report.get('signature_verified') is True
            and re.fullmatch('[0-9a-f]{64}', report.get('signer_certificate_sha256') or ''),
            'The build report records no verified signature')
    return apk, report, raw


def checked_driver(apk, report):
    """The report's record of the Adreno 8xx driver package, with the archive inside the APK equal to it."""
    record = report.get('gpu_a8xx_package')
    require(isinstance(record, dict) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*\.zip', str(record.get('archive')))
            and type(record.get('bytes')) is int and 0 < record['bytes'] <= DRIVER_LIMIT
            and re.fullmatch('[0-9a-f]{64}', str(record.get('sha256'))) and type(record.get('run_id')) is int
            and isinstance(record.get('mesa_version'), str) and re.fullmatch(r'[0-9][0-9A-Za-z.+-]{0,30}', record['mesa_version']),
            'The build report has no Adreno 8xx driver package: this is not an Odin 3 test APK')
    require(record.get('physical_hardware_validated') is False and record.get('device_validated') is False,
            'The driver package\'s record claims a device run; the notes written here say there was none')
    member = RUNTIME + record['archive']
    require(member in report.get('added_members', ()), 'The build report does not list the driver archive as added')
    try:
        with zipfile.ZipFile(apk) as archive:
            found = [info for info in archive.infolist() if info.filename == member]
            require(len(found) == 1 and found[0].file_size == record['bytes'],
                    'The APK does not hold the driver archive the report records')
            data = archive.read(found[0])
    except zipfile.BadZipFile:
        raise Refused('The APK cannot be read as a ZIP file')
    require(len(data) == record['bytes'] and hashlib.sha256(data).hexdigest() == record['sha256'],
            'The driver archive inside the APK is not the one the report records')
    return record


def notes(report, record, run, stored_name):
    """The pre-release's notes: what it is, how to tell it apart, what it adds, what to do with it."""
    version, sha256 = report['version_name'], report['sha256']
    lines = [
        'Test build for the AYN Odin 3. This is not a release of the app: the latest release stays the one for the Thor.',
        '',
        'COH Atlas Gameplay %s (%d), built from branch `%s` by APK run %d at commit' % (
            version, report['version_code'], BRANCH, run['id']),
        run['head_sha'] + '. It has run on no device.',
        'It carries the published version number: tell it apart by its file name,',
        '`%s`, its size (%s bytes) and its SHA-256:' % (stored_name, format(report['bytes'], ',')),
        sha256,
        '',
        'What it adds to the published %s' % version,
        *(line.format(archive=record['archive'], mesa=record['mesa_version'], driver_bytes=record['bytes'])
          for line in CHANGES),
        '',
        'On an Odin 3: install it, run Setup and Play once with "Software" and export a report; then choose the',
        '"GPU test" renderer. What to look for is in docs/odin3_compatibility_handoff.md on the branch.',
        'On a Thor: it would install over the published %s and keep its data (same signing certificate, same' % version,
        'version code), but nothing of it has been tried there.',
    ]
    require(len(lines) <= NOTES_LIMIT and all(len(line) <= LINE_LIMIT for line in lines), 'The notes are too long')
    return lines


def prepare(run, artifact, sha256, tag, output):
    """Check the run's artifact and write the pre-release's files, notes and plan into an empty folder."""
    artifact, output = Path(artifact), Path(output)
    dated = TAG.fullmatch(tag) if isinstance(tag, str) else None
    require(dated, 'The tag must read odin3-test-apk-YYYY-MM-DD, with -N after it for a second one of a day')
    require(isinstance(sha256, str) and re.fullmatch('[0-9a-f]{64}', sha256),
            'The expected SHA-256 must be 64 lower-case hexadecimal digits')
    run = checked_run(run)
    apk, report, raw = checked_artifact(artifact, run, sha256)
    record = checked_driver(apk, report)
    require(not output.exists() or (output.is_dir() and not any(output.iterdir())), 'The output folder must be empty')
    output.mkdir(parents=True, exist_ok=True)
    stored_name = 'COH-Atlas-Gameplay-%s-odin3-test.apk' % report['version_name']
    shutil.copyfile(apk, output / stored_name)
    require(digest(output / stored_name) == sha256, 'The copy of the APK differs from the APK')
    (output / (stored_name + '.sha256')).write_text(sha256 + '  ' + stored_name + '\n')
    (output / STORED_REPORT_NAME).write_bytes(raw)
    text = notes(report, record, run, stored_name)
    (output / 'notes.md').write_text('\n'.join(text) + '\n')
    assets = [{'name': name, 'bytes': (output / name).stat().st_size, 'sha256': digest(output / name)}
              for name in (stored_name, stored_name + '.sha256', STORED_REPORT_NAME)]
    plan = {
        'format': 1, 'tag': tag, 'target': run['head_sha'], 'prerelease': True, 'latest': False,
        'title': 'Odin 3 test APK, %s: %s from branch %s, run on no device' % (dated.group(1), report['version_name'], BRANCH),
        'notes_lines': len(text), 'assets': assets, 'apk_run_id': run['id'],
        'version_name': report['version_name'], 'version_code': report['version_code'],
        'signer_certificate_sha256': report['signer_certificate_sha256'],
        'gpu_a8xx_package': {key: record[key] for key in ('archive', 'bytes', 'sha256', 'mesa_version', 'run_id')},
    }
    (output / 'plan.json').write_text(json.dumps(plan, indent=2, sort_keys=True) + '\n')
    return plan


def files(plan, directory):
    """The files about to be uploaded are the ones prepare wrote (after a trip through a run's storage)."""
    directory = Path(directory)
    require(plan.get('format') == 1 and plan.get('prerelease') is True and plan.get('latest') is False
            and TAG.fullmatch(str(plan.get('tag'))) and re.fullmatch('[0-9a-f]{40}', str(plan.get('target')))
            and isinstance(plan.get('assets'), list) and len(plan['assets']) == 3,
            'Not a plan this script wrote')
    for asset in plan['assets']:
        path = directory / asset['name']
        require(Path(asset['name']).name == asset['name'] and path.is_file() and not path.is_symlink()
                and path.stat().st_size == asset['bytes'] and digest(path) == asset['sha256'],
                'Not the prepared file: ' + asset['name'])
    text = (directory / 'notes.md').read_text().split('\n')
    require(text[-1] == '' and len(text) - 1 == plan['notes_lines'] <= NOTES_LIMIT, 'Not the prepared notes')
    return {'status': 'files_as_prepared', 'tag': plan['tag'], 'target': plan['target'], 'title': plan['title'],
            'assets': [asset['name'] for asset in plan['assets']]}


def confirm(plan, release, tag_commit, latest_before, latest_after):
    """What GitHub shows is the planned pre-release, and the latest release has not moved."""
    require(isinstance(release, dict) and release.get('tag_name') == plan['tag'],
            'GitHub shows another tag than ' + plan['tag'])
    require(release.get('prerelease') is True and release.get('draft') is False,
            'The release is not a published pre-release')
    require(tag_commit == plan['target'], 'The tag is not at the commit the APK was built from')
    shown = release.get('assets') or []
    require(all(isinstance(asset, dict) and asset.get('state') == 'uploaded' for asset in shown)
            and sorted((asset.get('name'), asset.get('size')) for asset in shown)
            == sorted((asset['name'], asset['bytes']) for asset in plan['assets']),
            'The release\'s files are not the planned ones: '
            + repr(sorted((asset.get('name'), asset.get('size')) for asset in shown if isinstance(asset, dict))))
    wanted = {asset['name']: 'sha256:' + asset['sha256'] for asset in plan['assets']}
    for asset in shown:
        # GitHub gives a file's digest where it has one; a file without one rests on its size.
        require(asset.get('digest') in (None, '', wanted[asset['name']]), 'GitHub\'s digest of %s differs' % asset['name'])
    require(isinstance(latest_before, str) and latest_before and latest_after == latest_before
            and latest_after != plan['tag'],
            'The repository\'s latest release moved: %r before, %r after' % (latest_before, latest_after))
    return {'status': 'prerelease_published', 'tag': plan['tag'], 'url': release.get('html_url'),
            'release_id': release.get('id'), 'latest_release': latest_after,
            'assets': [{'id': asset.get('id'), 'name': asset['name'], 'bytes': asset['size'],
                        'digest_checked': bool(asset.get('digest'))} for asset in shown]}


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    commands = parser.add_subparsers(dest='command', required=True)
    first = commands.add_parser('prepare', help='check a run\'s APK artifact and write the pre-release\'s files')
    first.add_argument('--run-json', type=Path, required=True, help='the APK run, as the REST API gives it')
    first.add_argument('--artifact', type=Path, required=True, help='the run\'s APK artifact, extracted')
    first.add_argument('--sha256', required=True, help='the SHA-256 the APK must have')
    first.add_argument('--tag', required=True, help='odin3-test-apk-YYYY-MM-DD')
    first.add_argument('--output', type=Path, required=True, help='an empty folder for the files, notes.md and plan.json')
    between = commands.add_parser('files', help='check the prepared files again before they are uploaded')
    between.add_argument('--plan', type=Path, required=True)
    between.add_argument('--dir', type=Path, required=True)
    second = commands.add_parser('confirm', help='check what GitHub shows after the pre-release was made')
    second.add_argument('--plan', type=Path, required=True)
    second.add_argument('--release-json', type=Path, required=True, help='the release by tag, as the REST API gives it')
    second.add_argument('--tag-commit', required=True, help='the commit the tag points at')
    second.add_argument('--latest-before', required=True, help='tag of the latest release before publishing')
    second.add_argument('--latest-after', required=True, help='tag of the latest release after publishing')
    args = parser.parse_args(arguments)
    try:
        if args.command == 'prepare':
            result = prepare(json.loads(args.run_json.read_text()), args.artifact, args.sha256, args.tag, args.output)
        elif args.command == 'files':
            result = files(json.loads(args.plan.read_text()), args.dir)
        else:
            result = confirm(json.loads(args.plan.read_text()), json.loads(args.release_json.read_text()),
                             args.tag_commit, args.latest_before, args.latest_after)
    except Refused as refusal:
        sys.exit('REFUSED: ' + str(refusal))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
