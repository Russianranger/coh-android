#!/usr/bin/env python3
"""A test APK for an Android emulator: a published release APK with a checkout's Java.

The app's own programs are ARM64 and no emulator on a hosted runner runs them, so nothing
here starts the game. What an emulator can show is how the app's Java meets a real Android
15: installing, opening, its foreground service, the limit on that service's time, the
device readings. For that the published APK is taken as it is, and only two things change:

- classes.dex is compiled from a checkout of this repository (--source-root), with the
  same sources, compiler and options as armport/app/build_thor_apk.py uses for a release;
- one small library is added under lib/x86_64, so that an x86_64 emulator takes the package.

The result is signed with a key made on the spot. It is not a release, cannot update an
installed app (another signer), and must never be published.
"""
import argparse
import hashlib
import importlib.util
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import zipfile

STUB_MEMBER = 'lib/x86_64/libcohemulatorstub.so'
STUB_SOURCE = 'int coh_emulator_test_stub(void) { return 0; }\n'
KEY_PASSWORD = 'emulator'          # of a key that exists for one job and signs nothing else


def require(value, message):
    if not value:
        raise SystemExit('emulator_apk: ' + message)


def run(*command, cwd=None):
    done = subprocess.run([str(item) for item in command], capture_output=True, text=True, cwd=cwd)
    require(done.returncode == 0, 'command failed: ' + ' '.join(str(item) for item in command[:4])
            + '\n' + (done.stdout + done.stderr)[-4000:])
    return done.stdout


def release_builder(root):
    """That checkout's armport/app/build_thor_apk.py, for its list of Java sources."""
    app = root / 'armport/app'
    require((app / 'build_thor_apk.py').is_file(), 'no release builder under ' + str(root))
    sys.path.insert(0, str(app))
    spec = importlib.util.spec_from_file_location('coh_release_builder', app / 'build_thor_apk.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(Path(module.ROOT).resolve() == root.resolve(), 'the release builder names another checkout')
    return module


def compile_dex(root, android_jar, build_tools, work):
    builder = release_builder(root)
    main_dir = root / 'android/interactive/src/main'
    manifest, resources, shell = work / 'AndroidManifest.xml', work / 'resources.zip', work / 'shell.apk'
    classes, generated, dex = work / 'classes', work / 'generated', work / 'dex'
    for folder in (classes, generated, dex):
        folder.mkdir()
    builder.versioned_manifest(main_dir / 'AndroidManifest.xml', manifest)
    run(build_tools / 'aapt2', 'compile', '--dir', main_dir / 'res', '-o', resources)
    run(build_tools / 'aapt2', 'link', '-I', android_jar, '--manifest', manifest, '--min-sdk-version', '26',
        '--target-sdk-version', '35', '--java', generated, resources, '-o', shell)
    sources = builder.java_sources(main_dir, generated)
    run('java', '-m', 'jdk.compiler/com.sun.tools.javac.Main', '--release', '8', '-cp', android_jar, '-d', classes, *sources)
    jar = work / 'classes.jar'
    with zipfile.ZipFile(jar, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(classes.rglob('*.class')):
            archive.write(path, path.relative_to(classes).as_posix())
    run('java', '-cp', build_tools / 'lib/d8.jar', 'com.android.tools.r8.D8', '--min-api', '26',
        '--lib', android_jar, '--output', dex, jar)
    require({path.name for path in dex.iterdir()} == {'classes.dex'}, 'unexpected DEX output')
    return dex / 'classes.dex', len(sources), builder.VERSION_NAME


def stub_library(work):
    """A real, empty x86_64 library: the package installer reads the headers of what it unpacks."""
    require(platform.machine() == 'x86_64', 'the stub library is built for an x86_64 emulator on an x86_64 host')
    source, output = work / 'stub.c', work / 'libcohemulatorstub.so'
    source.write_text(STUB_SOURCE)
    run('cc', '-shared', '-fPIC', '-nostdlib', '-Wl,-z,max-page-size=16384', '-o', output, source)
    require(output.read_bytes()[:4] == b'\x7fELF', 'the stub is not an ELF file')
    return output


def assemble(base, dex, stub, output):
    """Every member of the base APK but its DEX and its signature; then the DEX and the stub."""
    kept = 0
    with zipfile.ZipFile(base) as source, zipfile.ZipFile(output, 'w') as target:
        names = source.namelist()
        require(names.count('classes.dex') == 1 and len(names) == len(set(names)), 'the base APK has no single classes.dex')
        require(not any(name.startswith('classes') and name.endswith('.dex') and name != 'classes.dex' for name in names),
                'the base APK has more than one DEX file')
        require(not any(name.startswith('lib/x86') for name in names), 'the base APK already has x86 libraries')
        for info in source.infolist():
            if info.filename == 'classes.dex' or info.filename.startswith('META-INF/') or info.filename.endswith('/'):
                continue
            target.writestr(info, source.read(info.filename), compress_type=info.compress_type)
            kept += 1
        target.write(dex, 'classes.dex', compress_type=zipfile.ZIP_DEFLATED)
        target.write(stub, STUB_MEMBER, compress_type=zipfile.ZIP_DEFLATED)
    return kept


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[3],
                        help='the checkout whose Java is compiled (default: this one)')
    parser.add_argument('--base-apk', type=Path, required=True)
    parser.add_argument('--base-sha256', required=True)
    parser.add_argument('--android-jar', type=Path, required=True)
    parser.add_argument('--build-tools', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(hashlib.sha256(args.base_apk.read_bytes()).hexdigest() == args.base_sha256, 'the base APK differs from its checksum')
    require(not args.output.exists(), 'a fresh output path is required')
    for tool in (args.android_jar, args.build_tools / 'aapt2', args.build_tools / 'zipalign',
                 args.build_tools / 'lib/d8.jar', args.build_tools / 'lib/apksigner.jar'):
        require(tool.is_file(), 'missing SDK tool: ' + str(tool))
    root = args.source_root.resolve()
    with tempfile.TemporaryDirectory(prefix='coh-emulator-apk-') as temporary:
        work = Path(temporary)
        dex, sources, version = compile_dex(root, args.android_jar, args.build_tools, work)
        unsigned, aligned, keystore = work / 'unsigned.apk', work / 'aligned.apk', work / 'test.keystore'
        kept = assemble(args.base_apk, dex, stub_library(work), unsigned)
        run(args.build_tools / 'zipalign', '-f', '-p', '4', unsigned, aligned)
        run('keytool', '-genkeypair', '-keystore', keystore, '-storepass', KEY_PASSWORD, '-keypass', KEY_PASSWORD,
            '-alias', 'emulator', '-keyalg', 'RSA', '-keysize', '2048', '-validity', '30',
            '-dname', 'CN=COH odin3 emulator test, O=not a release')
        run('java', '-jar', args.build_tools / 'lib/apksigner.jar', 'sign', '--ks', keystore, '--ks-key-alias', 'emulator',
            '--ks-pass', 'pass:' + KEY_PASSWORD, '--key-pass', 'pass:' + KEY_PASSWORD, '--out', args.output, aligned)
        run('java', '-jar', args.build_tools / 'lib/apksigner.jar', 'verify', args.output)
    print('EMULATOR_APK source_version=%s base_members_kept=%d java_sources=%d bytes=%d sha256=%s' % (
        version, kept, sources, args.output.stat().st_size, hashlib.sha256(args.output.read_bytes()).hexdigest()))


if __name__ == '__main__':
    main()
