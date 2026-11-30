#!/usr/bin/env python3
"""One graphical local-login session with a persistent private server profile."""
import argparse
import hashlib
import json
from pathlib import Path
import os
import re
import stat
import signal
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_interactive_diagnostic as interactive
import local_login_server as server

base, require = interactive.base, interactive.require
SCOPE = 'actual_client_login_guest'
REQUIRED = interactive.REQUIRED | {'client_login_diagnostic.py', 'local_login_server.py',
    'dbserver-package.tar.gz', 'dbserver-schema.tar.gz', '001-coh-compat.sql', 'psqlodbc_x86.msi'}


def wine_registration_input(wine):
    """Record the installed INF used by this pinned Wine's timestamp policy."""
    path = wine.parent.parent / 'share/wine/wine.inf'
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(descriptor)
        require(stat.S_ISREG(before.st_mode) and 0 < before.st_size <= 4*1024*1024,
                'Wine registration input is missing, nonregular or oversized')
        digest = hashlib.sha256()
        total = 0
        while True:
            chunk = os.read(descriptor, 65536)
            if not chunk: break
            total += len(chunk)
            require(total <= before.st_size, 'Wine registration input grew during inspection')
            digest.update(chunk)
        after = os.fstat(descriptor)
        current = path.lstat()
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
        require(total == before.st_size and identity(before) == identity(after) == identity(current)
                and not stat.S_ISLNK(current.st_mode), 'Wine registration input changed during inspection')
        return {'path': str(path), 'bytes': total, 'sha256': digest.hexdigest(),
                'mtime_seconds': int(before.st_mtime), 'mtime_ns': before.st_mtime_ns,
                'device': before.st_dev, 'inode': before.st_ino}
    finally:
        os.close(descriptor)


def wine_update_timestamp(path):
    """Wine stores the INF's integer mtime in this file's contents."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 32,
                'Wine update timestamp is not an owned bounded regular file')
        raw = os.read(descriptor, 33)
        # Wine's CRT text-mode write can produce CRLF; Python-created recovery
        # fixtures use LF. Accept only these complete decimal timestamp forms.
        require(len(raw) == info.st_size and re.fullmatch(rb'[0-9]{1,10}\r?\n', raw) is not None,
                'Wine update timestamp content is invalid (hex=' + raw.hex() + ')')
        return int(raw)
    finally:
        os.close(descriptor)


class LoginContext(base.Context):
    server_health = None
    # Thor 0.13.66: every loop iteration looked up state/stop-request, and one path
    # lookup costs about 1 ms through PRoot (23,876 zone files: 43 s with their stats).
    # The lookup now runs at most every 0.1 s; a stop is still seen within that time.
    STOP_PROBE_SECONDS = 0.1
    _stop_probe_after = 0.0

    def cancelled(self):
        if self.cancel_requested:
            return True
        now = time.monotonic()
        if now < self._stop_probe_after:
            return False
        self._stop_probe_after = now + self.STOP_PROBE_SECONDS
        return (self.state / 'stop-request').exists()

    # 0.13.73: every loop iteration also ran the whole server health chain, which polls
    # PostgreSQL and the DbServer (two wait4 calls, each stopped twice by PRoot). Thor 0.13.72:
    # 418-581 wait4 stops a second through whole launches; CI run 44103181482 counted 527,457
    # polls in a 1,220 s creation session. The chain now runs at most every 0.05 s; a server
    # that exited is still noticed within that time. Cancellation and the deadline are checked
    # on every call, as before.
    HEALTH_SECONDS = 0.05
    _health_after = 0.0

    def check(self):
        super().check()
        if self.server_health is not None:
            now = time.monotonic()
            if now >= self._health_after:
                self._health_after = now + self.HEALTH_SECONDS
                self.server_health()


class ClientLoginDiagnostic(interactive.ClientInteractiveDiagnostic):
    def __init__(self, args, context):
        super().__init__(args, context)
        self.local_server = server.LocalLoginServer(self)
        self.login_announced = False
        self.local_server.report['version_policy'] = {
            'mode': 'explicit_dev_stamp_comparison_skipped',
            'native_launcher_mode': '--local-login', 'client_option': '-noversioncheck 1',
            'protocol_version_check_retained': True,
            'protocol_check_basis': 'reviewed_pinned_DbServer_handleLogin_source',
            'source_binary_pin_verified': False,
            'scope': 'private_loopback_fake_auth_only',
        }

    def prepare_wine_initialization(self):
        # Runtime archives are byte-pinned, but Android's installer creates new
        # file mtimes on an APK manifest update. Wine compares wine.inf mtime
        # with .update-timestamp CONTENT, not our runtime-lock identity. A prior
        # readiness proof therefore does not guarantee registration can skip.
        registration = wine_registration_input(self.args.wine)
        prefix_existed = self.wineprefix.is_dir()
        super().prepare_wine_initialization()
        self._wine_registration_input = registration
        receipt = self.wine_initialization
        prior_ready = receipt['ready_prefix_reused']
        receipt.update(prior_ready_prefix=prior_ready, existing_prefix_preserved=prefix_existed,
            installed_wine_inf=registration, refresh_reason='none' if prior_ready else 'no_current_readiness_proof',
            update_timestamp_content_before=None, update_timestamp_content_after=None,
            registration_timestamp_verified=False)
        if prior_ready:
            timestamp = self.wineprefix / '.update-timestamp'
            previous = wine_update_timestamp(timestamp)
            receipt['update_timestamp_content_before'] = previous
            if previous != registration['mtime_seconds']:
                # Force one genuine bounded registration pass through Wine.
                # Never fabricate Wine's timestamp or remove prefix/settings.
                timestamp.unlink()
                receipt.update(ready_prefix_reused=False, update_timestamp_removed=True,
                               refresh_reason='wine_inf_timestamp_changed')
                self.ctx.event('stage', status='running', message='Refreshing preserved Windows environment')

    def initialize_wine(self):
        try:
            # Retain the immutable accepted lifecycle: 0/0/0 for warm reuse,
            # exactly 3/1/1 for registration; real exit and timeout checks apply.
            super().initialize_wine()
            current = wine_registration_input(self.args.wine)
            require(current == self._wine_registration_input,
                    'Wine registration input changed during initialization')
            timestamp = wine_update_timestamp(self.wineprefix / '.update-timestamp')
            self.wine_initialization['update_timestamp_content_after'] = timestamp
            require(timestamp == current['mtime_seconds'], 'Wine registration timestamp differs from installed input')
            self.wine_initialization['registration_timestamp_verified'] = True
            # No readiness marker is written here. The inherited execute path
            # still requires the real PE32 runtime probe before mark_wine_ready.
        except BaseException:
            if hasattr(self, 'wine_initialization'): self.wine_initialization['state'] = 'failed'
            raise

    def launcher_command(self):
        return super().launcher_command() + ['--local-login']

    def sql(self, text, *, game=False, cleanup=False):
        # The inherited cleanup is intentionally used, but it can never drop
        # this profile, even if a future caller accidentally changes a flag.
        require('DROP DATABASE' not in ' '.join(text.upper().split()), 'Persistent profile forbids database deletion')
        return base.Diagnostic.sql(self, text, game=game, cleanup=cleanup)

    def initialize(self):
        super().initialize()
        require(REQUIRED <= set(self.ctx.report['asset_sha256']), 'Local login inputs missing from the pinned client inventory')
        self.local_server.initialize()
        self.local_server.report['version_policy']['source_binary_pin_verified'] = True
        self.ctx.server_health = self.local_server.health

    def start_wine(self):
        super().start_wine()
        self.local_server.start()

    def observe_console(self):
        output, launch, console = super().observe_console()
        # 0.13.94: never before the session is ready for input. A typed login cannot come earlier
        # (the app and CI send no input before that); a quick login (client patch 0137) can, and
        # every reader of these events expects readiness first.
        if (not self.login_announced and launch and console and self.observer is not None
                and self.ctx.report.get('startup_observed')
                and getattr(self, 'interaction_ready_announced', False)):
            proof = self.local_server.login_evidence()
            if proof is not None:
                # The fresh image may still be a transition. This only enables
                # a new Android capture watermark; no pixels are classified.
                windows = self.observer.windows()
                identity = interactive.startup_evidence(output, '', windows, launch)
                require(identity['client_window_observed'], 'Actual client identity disappeared during local login')
                shot = self.observer.capture(self.capture_dir / 'client-local-login.ppm')
                shot.update(session_id=self.args.session_id, captured_utc=base.utc())
                if shot['distinct_colors_capped'] < 8:
                    (self.capture_dir / shot['path']).unlink()
                else:
                    self.local_server.report.update(proof, client_pid=launch['pid'],
                        verified_utc=base.utc(), client_capture=shot)
                    self.login_announced = True
                    self.ctx.event('client_login_ready', session_id=self.args.session_id,
                        client_pid=launch['pid'], character_list_sent=True, character_selection_visual_validated=False)
        return output, launch, console

    def finish_observation(self, launch, registry_output, deadline):
        require(self.login_announced and self.local_server.report.get('character_list_sent') is True
                and self.local_server.report.get('client_pid') == launch['pid'],
                'Local login and character-list response were not observed; export this session without repeating boot')
        return super().finish_observation(launch, registry_output, deadline)

    def save_evidence(self):
        super().save_evidence()
        self.local_server.collect(self.capture_dir)

    def cleanup(self):
        self.ctx.server_health = None
        failures = []
        try:
            failures = super().cleanup()
        except Exception as exc:
            failures.append('Owned cleanup failed: ' + str(exc))
        finally:
            # Cache return still requires proved Wine/descendant shutdown. Its
            # refusal must not replace the failure that prevented that proof.
            try:
                self.local_server.cleanup_config()
            except Exception as exc:
                failures.append('Server configuration/cache cleanup: ' + str(exc))
        # Proven shutdown and the intact owned PG_VERSION/profile marker are
        # persistence evidence; a subsequent restart verifies logical reuse.
        profile = self.local_server.profile
        preserved = (self.cleanup_status['postgres_graceful']
            and (profile / 'pgdata/PG_VERSION').is_file()
            and (profile / 'profile.json').is_file() and not self.database_created)
        self.local_server.report['database_preserved'] = bool(preserved)
        if self.ctx.report.get('postgres_started') and not preserved:
            failures.append('Persistent profile preservation or PostgreSQL shutdown was not proved')
        return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in [('state', '/state'), ('assets', '/opt/coh'), ('pg-bin', '/opt/coh/pgsql/bin'),
                          ('wine', '/opt/wine/bin/wine'), ('wineserver', '/opt/wine/bin/wineserver'),
                          ('xserver', '/usr/bin/Xtigervnc'), ('socket-dir', '/presentation-socket'),
                          ('game-data', '/game-import/data')]:
        parser.add_argument('--' + name, type=Path, default=Path(default))
    parser.add_argument('--execution-platform', choices=('android', 'host'), default='host')
    parser.add_argument('--profile', choices=(server.PROFILE,), required=True)
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--startup-timeout-seconds', type=int, default=900)
    parser.add_argument('--observation-seconds', type=int, default=30)
    parser.add_argument('--timeout-seconds', type=int, default=1800)
    parser.add_argument('--interaction-seconds', type=int, default=180)
    args = parser.parse_args(argv)
    base.OUTPUT_LIMIT = interactive.CLIENT_OUTPUT_LIMIT
    os.umask(0o077)
    context = LoginContext(args.state, args.timeout_seconds)
    context.report.update(scope=SCOPE, diagnostic_mode='actual_client_login', session_id=args.session_id,
        execution_platform_requested=args.execution_platform, postgres_started=False, server_started=False,
        mapserver_started=False, game_validated=False, menu_visual_validated=False,
        android_surface_validated=False, hardware_acceleration_validated=False,
        client_process_started=False, startup_observed=False, interaction_session_completed=False,
        input_effect_verified=False, interaction_timeout_seconds=args.interaction_seconds)
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _sig, _frame: setattr(context, 'cancel_requested', True))
    diagnostic, validated = None, False
    try:
        interactive.validate_args(args); validated = True
        context.check()
        diagnostic = ClientLoginDiagnostic(args, context)
        diagnostic.execute()
        context.report['status'] = 'passed'
    except base.Cancelled as exc:
        context.report.update(status='cancelled', failures=[str(exc)])
    except Exception as exc:
        context.report.update(status='failed', failures=[str(exc)])
    finally:
        context.server_health = None
        if diagnostic is not None:
            try: failures = diagnostic.cleanup()
            except Exception as exc: failures = ['Owned cleanup failed: ' + str(exc)]
            context.report['failures'].extend(failures)
        closed = all(c.process.poll() is not None and not c.reader.is_alive() and not c.writer.is_alive()
                     for c in context.children)
        context.report.update(finished_utc=base.utc(), cleanup_complete=closed,
            cleanup_execution={'diagnostic_initialized': diagnostic is not None,
                'wine_started': bool(diagnostic is not None and diagnostic.wine_started),
                'owned_child_count': len(context.children)},
            cleanup=diagnostic.cleanup_status if diagnostic else {'postgres_graceful': True,
                'wine_prefix_stopped': False, 'owned_processes_reaped': closed})
        context.report['passed'] = (context.report['status'] == 'passed' and not context.report['failures']
            and closed and all(context.report['cleanup'].values())
            and context.report.get('local_login', {}).get('character_list_sent') is True
            and context.report.get('local_login', {}).get('database_preserved') is True)
        if context.report['status'] == 'passed' and not context.report['passed']:
            context.report['status'] = 'failed'
            if not context.report['failures']: context.report['failures'].append('Required local login or cleanup was not proved')
        if validated:
            try: interactive.persist_report(args, context, diagnostic.capture_dir if diagnostic else None)
            except Exception as exc:
                context.report.update(status='failed', passed=False)
                context.report['failures'].append('Cannot persist client report: ' + str(exc))
                try: base.private_write(args.state / 'latest-report.json', json.dumps(base.redacted_value(context.report, context.secrets), indent=2) + '\n')
                except Exception: pass
        context.event('result', status=context.report['status'], passed=context.report['passed'],
                      report='/state/latest-report.json', failures=context.report['failures'])
    return 0 if context.report['passed'] else 2 if context.report['status'] == 'cancelled' else 1


if __name__ == '__main__': sys.exit(main())
