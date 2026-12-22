#!/usr/bin/env python3
"""Graphical character creation, ordinary logout and committed private SQL save."""
import argparse
import copy
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import client_login_diagnostic as login
import local_character_server as character
import character_avatar_assets as avatar

base, require, interactive = login.base, login.require, login.interactive
SCOPE = 'actual_character_creation_guest'
# CI's name. Since 0.13.62 the character may have any name the game accepts;
# the session's name is character.CHARACTER, read from its SQL row.
CHARACTER_NAME = character.LEGACY_CHARACTER
INTERACTION_SECONDS = 1200
OVERALL_SECONDS = 5400
MAX_CHILDREN = 512
CHARACTER_EVIDENCE_LIMIT = 256 * 1024 * 1024
REQUIRED = login.REQUIRED | {'character_creation_diagnostic.py', 'local_character_server.py',
    'character_server_data_cache.py', 'texture_header_index.py',
    'game-package.tar.gz', 'character_avatar_assets.py', avatar.ARCHIVE, avatar.MANIFEST,
    'atlas_world_assets.py', 'atlas-world-supplement.zip', 'atlas-world-supplement-manifest.json'}


QUIT_FAILURES = ('Actual CoH client exited during startup or observation',
                 'Actual CoH window or startup evidence disappeared during observation')
QUIT_EXIT_WAIT_SECONDS = 8


def read_back_after_quit(diagnostic, context, failure):
    """A session that ended because the game went away: if the game closed itself, read the hero back.

    14.0.13 (Thor, 2026-12-17): the game's own Quit was seen as "window or startup evidence
    disappeared" (its window goes a moment before its process), a path the 14.0.12 hook was not on,
    so nothing was read back. Every such ending comes through here now, once: the client is given a
    few seconds to finish exiting, and only a clean exit (code 0) is a quit. Never an error.
    """
    try:
        if diagnostic is None or failure not in QUIT_FAILURES or 'client_quit_save' in context.report:
            return
        process = getattr(getattr(diagnostic, 'client', None), 'process', None)
        if process is None:
            return
        deadline = time.monotonic() + QUIT_EXIT_WAIT_SECONDS
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.25)
        code = process.poll()
        if code is None:
            context.report['client_quit_save'] = {'format': 1, 'rows_verified': None,
                                                  'reason': 'the_client_was_still_running'}
            return
        diagnostic.client_exited(code)
    except Exception as failure:                                  # the session is ending; this only adds evidence
        context.report.setdefault('client_quit_save', {'format': 1, 'rows_verified': False, 'reason': 'hook_failed',
                                                       'error_type': type(failure).__name__})


def note_quit_outcome(context, session_id):
    """14.0.16: "the game was quit and its save was read back" is named apart from a crash and from a pass.

    Thor 14.0.15: Quit from the game's menu ended with exit code 0 and the hero's rows read back at
    the expected login count, and the launcher still said only "failed". Two things must agree: the
    client's own clean exit and the rows read back. It is never a pass (no Save / Finish, no views).
    """
    try:
        record = context.report.get('client_quit_save')
        if (type(record) is dict and record.get('rows_verified') is True and record.get('client_exit_code') == 0
                and type(record.get('character_id')) is int and 'session_outcome' not in context.report):
            context.report['session_outcome'] = {'format': 1, 'kind': 'game_quit_saved_rows_verified', 'is_a_pass': False,
                'character_id': record['character_id'], 'map_id': record.get('map_id'),
                'corroboration': ['client_exit_code_0', 'hero_rows_read_back_at_the_expected_login_count']}
            # Not "kind=": that is the name of the event method's own first parameter.
            context.event('character_session_outcome', format=1, session_id=session_id,
                          outcome='game_quit_saved_rows_verified', is_a_pass=False, character_id=record['character_id'])
    except Exception:
        pass


def validate_args(args):
    # The accepted menu/login entry points keep their short fixed budgets.
    # This separate mode bounds Atlas startup plus a twenty-minute creator.
    require(isinstance(args.session_id, str) and re.fullmatch(r'[0-9a-f]{32}', args.session_id),
            'Invalid session identity')
    require(type(args.startup_timeout_seconds) is int and 60 <= args.startup_timeout_seconds <= 900,
            'Startup bound must be 60 to 900 seconds')
    require(type(args.observation_seconds) is int and args.observation_seconds == 30,
            'Character observation minimum must be 30 seconds')
    require(type(args.interaction_seconds) is int and args.interaction_seconds == INTERACTION_SECONDS,
            'Character creation window must be bounded to 1200 seconds')
    require(type(args.timeout_seconds) is int and args.timeout_seconds == OVERALL_SECONDS,
            'Character creation operation must be bounded to 5400 seconds')
    require(args.profile == login.server.PROFILE, 'Character creation requires the existing private profile')
    for path in (args.state, args.assets, args.socket_dir, args.game_data):
        require(path.is_absolute() and '..' not in path.parts and path != Path('/') and not path.is_symlink(),
                'Expected absolute unlinked private paths')


def positive_int(value):
    return type(value) is int and 0 < value <= 4294967295


def character_identity(proof, session):
    return (isinstance(proof, dict) and proof.get('session_id') == session
        and character.valid_character_name(proof.get('name')) and proof.get('name') == character.CHARACTER
        and proof.get('account') == login.server.ACCOUNT
        and positive_int(proof.get('character_id')) and positive_int(proof.get('auth_id'))
        and type(proof.get('map_id')) is int and proof['map_id'] == 1
        and proof.get('connected_on_atlas') is True)


def save_verified(proof, session):
    return (character_identity(proof, session) and proof.get('verified') is True
        and proof.get('committed_sql_verified') is True and proof.get('requested_logout_observed') is True
        and proof.get('logout_timer_observed') is True
        and proof.get('disconnected_before_sql') is True and proof.get('forced_stop_before_save') is False)


class CharacterContext(login.LoginContext):
    def start(self, label, argv, *, env=None, input_text=None, cleanup=False):
        # Longer observation adds bounded independent protocol/SQL queries and
        # registry reads. Every child still uses the same ownership/capture code.
        if not cleanup:
            self.check()
        require(len(self.children) < MAX_CHILDREN, 'Character session process count exceeded bound')
        child = base.OwnedProcess(label, argv, env or os.environ.copy(), input_text)
        self.children.append(child)
        return child


class TextureHeaderPreparation:
    """One cooperative client-only worker, with main-thread evidence publication.

    Wine registration and private MapServer input preparation finish before
    this starts. Saved Kings Row native readiness may continue independently. The worker never accesses the Wine prefix or private server
    caches, starts children, changes Wine environment, or invokes server health.
    """
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        self.report = {'client_worktree': copy.deepcopy(
            diagnostic.ctx.report.get('client_worktree', {}))}
        self.import_identity = copy.deepcopy(diagnostic.ctx.report['import_identity'])
        self.stop = threading.Event()
        self.events = []
        self.result = self.error = self.finished = None
        self.started = time.monotonic()
        self.thread = threading.Thread(target=self.run, name='client-texture-headers')
        self.thread_started = False

    def check(self):
        if self.stop.is_set():
            raise base.Cancelled('Client texture preparation cancelled')
        # LoginContext.check also updates mutable server progress/health. The
        # main thread retains those checks while both paths keep the same owned
        # process, cancellation and overall deadline checks.
        base.Context.check(self.diagnostic.ctx)

    def event(self, kind, **fields):
        require(len(self.events) < 16, 'Texture preparation event count exceeded bound')
        self.events.append((kind, fields))

    def run(self):
        try:
            self.check()
            self.result = self.diagnostic.prepare_texture_header_index(self)
            self.check()
        except BaseException as error:
            self.error = error
        finally:
            self.finished = time.monotonic()

    def start(self):
        try:
            self.thread.start()
            self.thread_started = True
        except (OSError, RuntimeError):
            # Hosts without worker support retain the post-readiness ordinary
            # preparation path, with zero reported concurrency.
            self.run()

    def cancel_and_join(self):
        self.stop.set()
        if self.thread_started:
            self.thread.join()


class CharacterCreationDiagnostic(login.ClientLoginDiagnostic):
    REPORT_KEY = 'character_creation'
    REQUIRED = REQUIRED
    identity_verified = staticmethod(character_identity)
    proof_verified = staticmethod(save_verified)

    def make_server(self):
        return character.LocalCharacterServer(self)

    def __init__(self, args, context):
        super().__init__(args, context)
        version_policy = dict(self.local_server.report['version_policy'])
        version_policy['native_launcher_mode'] = '--character-creation'
        self.local_server = self.make_server()
        self.local_server.report['version_policy'] = version_policy
        self.connected_announced = False
        self.saved_announced = False
        self.connected_identity = None
        self.texture_header_preparation = None
        self.pending_launch_receipts = []

    # Steps that ran in full this launch and are not recorded yet (record_launch_receipts).
    pending_launch_receipts = ()

    def launcher_command(self):
        return interactive.ClientInteractiveDiagnostic.launcher_command(self) + ['--character-creation']

    def initialize(self):
        request = self.args.state / 'character-logout.json'
        require(not request.exists() and not request.is_symlink(), 'Stale character logout delivery receipt')
        super().initialize()
        require(self.REQUIRED <= set(self.ctx.report['asset_sha256']),
                'Character creation inputs missing from the pinned inventory')
        self.ctx.report['character_avatar_supplement'] = avatar.install(self.work, self.args.assets, self.ctx)
        # Missing world inputs are installed in this private client tree. Atlas
        # staging mirrors them into the private server tree before map launch.
        import atlas_world_assets as world
        self.ctx.report['atlas_world_supplement'] = self.receipted_step(
            'atlas_world', lambda: ('atlas_world_assets.py', world.MANIFEST, world.ARCHIVE),
            lambda: world.package(self.args.assets)['files'],
            lambda: world.install(self.work, self.args.assets, self.ctx))

    def receipted_step(self, step, pins, files, run, bound=None):
        """One install step into the client worktree, or its last full result while its pinned
        inputs and the directories that hold its leaves are unchanged (launch_receipts.py).

        Thor 0.13.66 spent 93 s of every launch re-checking 39,358 unchanged leaves. A step
        that runs in full is recorded by record_launch_receipts once every step has finished,
        so a later step's new files cannot outdate an earlier step's receipt. `pins` returns
        the names of the step's inputs in the session's `asset_sha256`; a step whose inputs
        are not all pinned there always runs in full. `bound` returns further facts the step's
        result depends on (0.13.69: the import generation the animation step links to); `files`
        returns the step's package mapping, or a list of leaf paths in the worktree.
        """
        import launch_receipts
        started = time.monotonic()
        record = {'status': 'ran_in_full', 'reason': None}
        self.ctx.report.setdefault('launch_receipts', {})[step] = record
        identity = None
        try:
            hashes = self.ctx.report.get('asset_sha256') or {}
            try:
                pins = tuple(pins())
            except AttributeError:
                pins = (None,)
            require(all(name in hashes for name in pins), 'inputs_not_pinned')
            identity = {'format': 1, 'step': step, 'worktree': str(self.work),
                        'worktree_identity': [[info.st_dev, info.st_ino] for info in
                                              (os.lstat(self.work), os.lstat(self.work / 'data'))],
                        'inputs': {name: hashes[name] for name in pins}}
            if bound is not None:
                identity['bound'] = bound()
                require(isinstance(identity['bound'], dict) and identity['bound']
                        and all(value is not None for value in identity['bound'].values()), 'bound_facts_missing')
        except (base.DiagnosticError, OSError) as failure:
            record['reason'], identity = str(failure)[:200], None
        if identity is not None:
            result, record['reason'] = launch_receipts.reusable(
                self.root / 'launch-receipts', step, identity, self.work, self.ctx)
            if result is not None:
                elapsed = time.monotonic() - started
                record.update(status='reused', elapsed_seconds=round(elapsed, 6))
                return launch_receipts.as_reused(result, elapsed)
        result = run()
        record['elapsed_seconds'] = round(time.monotonic() - started, 6)
        if identity is not None:
            self.pending_launch_receipts = [*self.pending_launch_receipts, (step, identity, files, result)]
        return result

    def record_launch_receipts(self):
        pending, self.pending_launch_receipts = list(self.pending_launch_receipts), []
        if not pending:
            return
        import atlas_world_assets as world
        import launch_receipts
        for step, identity, files, result in pending:
            record = self.ctx.report['launch_receipts'][step]
            try:
                leaves = files()
                targets = (list(leaves) if isinstance(leaves, (list, tuple))
                           else world.resolve_targets(self.work, leaves, self.ctx).values())
                record['directories'] = launch_receipts.record(self.root / 'launch-receipts', step, identity,
                                                               self.work, targets, result, self.ctx)
                record['recorded'] = True
            except base.Cancelled:
                raise
            except (launch_receipts.ReceiptError, base.DiagnosticError, OSError, ValueError, KeyError, TypeError) as failure:
                # A receipt only saves time; without one the step runs in full next time.
                record.update(recorded=False, record_error=str(failure)[:200])

    def start_wine(self):
        if (self.ctx.report.get('native_responsiveness_candidate')
                and callable(getattr(self.local_server, 'client_startup_assets_allowed', None))):
            # Each native process keeps its own complete data/cache tree. Only
            # the saved-map implementation opts into this supervised join.
            self.local_server.overlap_client_initialization = True
        # Register Wine and ODBC, start DbServer, and prepare the saved world.
        # Saved Atlas Park and Kings Row run owned native initialization
        # alongside client preparation and menu loading, with independent joins.
        super().start_wine()
        # Only the explicit new executable can consume this optional index.
        # The preserved stock startup/creation entry points keep their path.
        if not self.ctx.report.get('native_responsiveness_candidate'):
            return
        require(self.local_server.report.get('server_ready') is True
                and self.client_preparation_server_ready(),
                'Client texture preparation requires owned server readiness or a completely prepared owned startup')
        self.ctx.check()
        self.prepare_client_visual_inputs()
        self.texture_header_preparation = TextureHeaderPreparation(self)
        # 0.13.68: with the client's inputs installed, the saved character's own zone may start
        # now, beside the texture list, the GPU probes and the client's start (COH_EARLY_ZONE).
        early = getattr(self.local_server, 'start_early_zone', None)
        if callable(early):
            early()
        self.texture_header_preparation.start()

    def client_preparation_server_ready(self):
        if self.local_server.creation_report.get('map_ready') is True:
            return True
        allowed = getattr(self.local_server, 'client_startup_assets_allowed', None)
        return callable(allowed) and allowed()

    def interaction_dependencies_ready(self):
        join = getattr(self.local_server, 'poll_initial_map_startup', None)
        ready = join() if callable(join) else self.local_server.creation_report.get('map_ready') is True
        if ready:
            overlap = self.local_server.creation_report.get('startup_overlap')
            if (overlap is not None and all(self.ctx.report.get(name) is True
                    for name in ('startup_observed', 'renderer_initialized', 'all_data_loaded'))):
                overlap.update(client_input_admitted=True,
                    client_and_map_readiness_join_monotonic=time.monotonic())
        return ready

    def prepare_client_visual_inputs(self):
        """Expose qualified client assets after the private server inputs are sealed.

        Historical wrappers have none of these optional inputs. A present but
        incomplete bundle is an error, rather than a partially rendered launch.
        The new release verifier requires the complete, source-pinned bundle.
        """
        names = {'client_visual_assets.py', 'client_animation_package.py',
                 'client-visual-assets.zip', 'client-visual-manifest.json'}
        present = {name for name in names
                   if (self.args.assets / name).exists() or (self.args.assets / name).is_symlink()}
        if not present:
            self.record_launch_receipts()
            return
        require(present == names, 'Incomplete client visual/animation asset bundle')
        require(names | {'server-animations.pigg', 'server-animation-manifest.json'}
                <= set(self.ctx.report.get('asset_sha256', {})),
                'Client visual/animation bundle is absent from verified asset pins')
        require(self.local_server.report.get('server_ready') is True
                and self.client_preparation_server_ready(),
                'Client visual/animation preparation requires a prepared owned server')
        import client_visual_assets
        import client_animation_package
        self.ctx.stage('client_visual_assets')
        visual = self.receipted_step(
            'client_visual', lambda: ('client_visual_assets.py', 'atlas_world_assets.py',
                                      client_visual_assets.MANIFEST, client_visual_assets.ARCHIVE),
            lambda: client_visual_assets.package(self.args.assets)['files'],
            lambda: client_visual_assets.install(self.work, self.args.assets, self.ctx))
        self.ctx.report['client_visual_supplement'] = visual
        self.ctx.passed(**visual)
        self.ctx.stage('client_animation_pack')
        # 0.13.69: Thor 0.13.67 re-checked 5878 unchanged animation links on every launch (13.6 s,
        # before the saved zone may start). The receipt holds the listings of the folders that
        # hold those links and the import generation the links point into.
        animation_manifest = self.args.assets / 'server-animation-manifest.json'
        animation = self.receipted_step(
            'client_animation', lambda: ('client_animation_package.py', 'server-animations.pigg',
                                         'server-animation-manifest.json', 'client-runtime.zip'),
            lambda: [self.work / 'data' / name for name in json.loads(animation_manifest.read_bytes())['files']],
            lambda: client_animation_package.install(
                self.args.assets / 'server-animations.pigg', animation_manifest, self.work,
                assets=self.args.assets, context=self.ctx),
            bound=lambda: {'import': self.ctx.report.get('import_identity')})
        self.ctx.report['client_animation_pack'] = animation
        self.ctx.passed(**animation)
        import zone_asset_package
        if zone_asset_package.present(self.args.assets):
            self.ctx.stage('client_all_zone_assets')
            zones = self.receipted_step(
                'zone_resources', lambda: ('zone_asset_package.py', 'atlas_world_assets.py',
                                           zone_asset_package.MANIFEST, zone_asset_package.ARCHIVE),
                lambda: zone_asset_package.package(self.args.assets)['files'],
                lambda: zone_asset_package.install(self.work, self.args.assets, self.ctx))
            self.ctx.report['client_zone_supplement'] = zones
            self.ctx.passed(**zones)
        if zone_asset_package.present(self.args.assets, audio=True):
            self.ctx.stage('client_all_zone_audio')
            audio = self.receipted_step(
                'zone_audio', lambda: ('zone_asset_package.py', 'atlas_world_assets.py',
                                       zone_asset_package.AUDIO_MANIFEST, zone_asset_package.AUDIO_ARCHIVE),
                lambda: zone_asset_package.package(self.args.assets, audio=True)['files'],
                lambda: zone_asset_package.install(self.work, self.args.assets, self.ctx, audio=True))
            self.ctx.report['client_zone_audio_supplement'] = audio
            self.ctx.passed(**audio)
        self.record_launch_receipts()

    def prepare_texture_header_index(self, context):
        import texture_header_index
        try:
            return texture_header_index.prepare(self.work,
                context.import_identity, self.client_executable_sha256, context)
        except (ValueError, OSError) as error:
            # Optional optimization failure retains the ordinary native path.
            context.event('log', label='texture-header-index',
                          message='Ordinary texture header reads: ' + str(error)[:300])
            return {'enabled': False, 'native_fallback_available': True,
                    'reason': str(error)[:300]}, {}

    def record_texture_schedule(self, preparation, waited_at, status):
        finished = preparation.finished
        probe = next((child for child in reversed(self.ctx.children)
                      if child.label == 'runtime-probe' and child.started >= preparation.started
                      and child.completion is not None), None)
        concurrent = 0
        if preparation.thread_started and probe is not None:
            probe_finished = probe.started + probe.completion['elapsed_seconds']
            concurrent = max(0, min(waited_at, finished, probe_finished)
                             - max(preparation.started, probe.started))
        self.ctx.report['client_texture_startup_schedule'] = {
            'status': status, 'preparation_phase': ('during_owned_saved_map_native_startup'
                if self.local_server.creation_report.get('startup_overlap') is not None
                else 'after_current_owned_atlas_readiness'),
            'saved_map_id': self.local_server.creation_report.get('startup_overlap', {}).get('map_id'),
            'overlapped_stage': 'win32_runtime_dll',
            'worker_started': preparation.thread_started, 'worker_joined': True,
            'shared_wine_prefix_access': False, 'private_server_cache_access': False,
            'preparation_seconds': round(finished - preparation.started, 3),
            'actual_overlap_seconds': round(concurrent, 3),
            'overlap_timing_source': 'current_owned_runtime_probe_completion',
            'runtime_probe_completion_observed': probe is not None,
            'wait_before_client_seconds': round(max(0, finished - waited_at), 3),
            'physical_startup_savings_validated': False}

    def reset_client_startup_inputs(self):
        # Only a validated new Game producer enables these opt-in paths. Keep
        # historical launchers on their stock allocator/diagnostic behavior.
        for name in ('COH_CLIENT_KNOWN_STRING_COPY', 'COH_CLIENT_BIN_PROFILE'):
            self.wine_env.pop(name, None)
        if self.ctx.report.get('client_loading'):
            self.wine_env.update(COH_CLIENT_KNOWN_STRING_COPY='1', COH_CLIENT_BIN_PROFILE='1')
        self.join_texture_header_preparation()
        # This hook is also used by bounded client retries. Only the first call
        # joins preparation; every launch still retains ordinary input reset.
        return super().reset_client_startup_inputs()

    def join_texture_header_preparation(self):
        """Join the optional worker once and publish its index environment."""
        preparation = self.texture_header_preparation
        if preparation is not None:
            waited_at = time.monotonic()
            next_message = waited_at
            try:
                while preparation.thread_started and preparation.thread.is_alive():
                    self.ctx.check()
                    if time.monotonic() >= next_message:
                        self.ctx.event('stage', status='running', message='Preparing client texture headers')
                        next_message = time.monotonic() + 5
                    preparation.thread.join(timeout=.05)
                if preparation.thread_started:
                    preparation.thread.join()
                self.ctx.check()
                if preparation.error is not None:
                    raise preparation.error
            except BaseException:
                preparation.cancel_and_join()
                self.record_texture_schedule(preparation, waited_at, 'failed_before_client')
                self.texture_header_preparation = None
                raise
            self.record_texture_schedule(preparation, waited_at, 'prepared_before_client')
            index_receipt, index_env = preparation.result
            self.ctx.report['texture_header_index'] = index_receipt
            for kind, fields in preparation.events:
                self.ctx.event(kind, **fields)
            for key in ('COH_TEXTURE_HEADER_PACK', 'COH_TEXTURE_HEADER_ID', 'COH_TEXTURE_DIAGNOSTIC_DEDUP',
                        'COH_TEXTURE_HEADER_ROOT', 'COH_STARTUP_DIAGNOSTIC_BOUND'):
                self.wine_env.pop(key, None)
            self.wine_env.update(index_env)
            self.texture_header_preparation = None

    def cleanup(self):
        preparation = self.texture_header_preparation
        if preparation is not None:
            waited_at = time.monotonic()
            preparation.cancel_and_join()
            self.record_texture_schedule(preparation, waited_at, 'aborted_before_client')
            self.texture_header_preparation = None
        # A failed PE32 probe can reach cleanup before the reset hook. Join the
        # worker first so cleanup cannot race index publication or shared data.
        return super().cleanup()

    def client_exited(self, exit_code):
        """14.0.12: the game was closed from its own menu; the hero is read back before the servers stop."""
        hook = getattr(getattr(self, 'local_server', None), 'read_back_after_client_quit', None)
        if hook is None:
            return
        try:
            hook(exit_code)
        except base.Cancelled:
            raise
        except Exception as failure:                              # never in the way of the session's end
            self.ctx.report['client_quit_save'] = {'format': 1, 'rows_verified': False, 'reason': 'hook_failed',
                                                   'error_type': type(failure).__name__}

    def between_polls(self):
        """0.13.81: a zone start request is taken within half a second, not at the next inspection.

        Only in the phase in which observe_console inspects the character's evidence.
        """
        if (self.saved_announced or not self.login_announced or self.observer is None
                or not self.ctx.report.get('startup_observed')):
            return
        tick = getattr(self.local_server, 'tick_travel_requests', None)
        if tick is not None:
            tick()
        # 14.0.19: the local market's console lines, every ten seconds (evidence only).
        look = getattr(self.local_server, 'tick_local_market', None)
        if look is not None:
            look()
        # 0.13.83: a zone server's own "the hero has resumed" line is acted on now, not at the
        # next inspection slot (up to 15 s later): the same inspection, run early.
        peek = getattr(self.local_server, 'ready_line_peek', None)
        if peek is not None and peek():
            self.observe_console()

    def observe_console(self):
        output, launch, console = super().observe_console()
        if (self.saved_announced or not self.login_announced or not launch or not console
                or self.observer is None or not self.ctx.report.get('startup_observed')):
            return output, launch, console
        proof = self.local_server.character_evidence()
        current = self.ctx.report.get(self.REPORT_KEY, {})
        if current.get('connected_on_atlas') is True and not self.connected_announced:
            require(self.identity_verified(current, self.args.session_id), 'Connected character identity differs')
            require(current['auth_id'] == self.local_server.report.get('auth_id'),
                    'Created character does not belong to this local login')
            self.connected_identity = (current['character_id'], current['auth_id'])
            current['client_pid'] = launch['pid']
            self.connected_announced = True
            self.ctx.event('character_connected', session_id=self.args.session_id, client_pid=launch['pid'],
                character_id=current['character_id'], name=character.CHARACTER, account=login.server.ACCOUNT,
                map_id=current['map_id'], **self.connected_event_data(current))
        # 14.0.16 (Thor 14.0.15): the hero that plays now is the one a verified switch named
        # (character_zoning.switch_hero), not for ever the first connection. Same account only.
        adopted = getattr(self.local_server, 'verified_hero_id', None)
        if self.connected_announced and adopted is not None and adopted != self.connected_identity[0]:
            require(type(adopted) is int and adopted > 0 and current.get('character_id') == adopted
                    and current.get('auth_id') == self.connected_identity[1]
                    and self.identity_verified(current, self.args.session_id),
                    'The hero that was switched to is not the verified hero of this local login')
            self.ctx.report.setdefault('connected_identity_history', []).append(
                {'from_character_id': self.connected_identity[0], 'to_character_id': adopted,
                 'auth_id_same': True, 'policy': 'adopted_from_a_verified_hero_switch_v1'})
            del self.ctx.report['connected_identity_history'][:-32]
            self.connected_identity = (adopted, self.connected_identity[1])
        if proof is not None:
            require(self.connected_announced and self.proof_verified(proof, self.args.session_id),
                    'Graphical character protocol save is incomplete')
            require((proof['character_id'], proof['auth_id']) == self.connected_identity,
                    'Saved character differs from the observed graphical connection')
            require(self.ctx.report.get('mapserver_started') is True,
                    'Character save lacks the owned MapServer')
            windows = self.observer.windows()
            identity = interactive.startup_evidence(output, '', windows, launch)
            require(identity['client_window_observed'], 'Actual client identity disappeared after character save')
            shot = self.observer.capture(self.capture_dir / 'client-character-saved.ppm')
            shot.update(session_id=self.args.session_id, captured_utc=base.utc())
            if shot['distinct_colors_capped'] < 8:
                (self.capture_dir / shot['path']).unlink()
            else:
                current.update(proof, client_pid=launch['pid'], verified_utc=base.utc(), client_capture=shot)
                self.saved_announced = True
                self.ctx.event('character_saved', session_id=self.args.session_id, client_pid=launch['pid'],
                    character_id=proof['character_id'], name=character.CHARACTER, committed_sql_verified=True,
                    **self.saved_event_data(proof))
        return output, launch, console

    def finish_observation(self, launch, registry_output, deadline):
        proof = self.ctx.report.get(self.REPORT_KEY, {})
        require(self.saved_announced and self.proof_verified(proof, self.args.session_id)
                and proof.get('client_pid') == launch['pid'],
                'Character save was not verified; export this session without another boot')
        return super().finish_observation(launch, registry_output, deadline)

    def connected_event_data(self, proof):
        return {}

    def saved_event_data(self, proof):
        return {}


def dynamic_creation_requested(environ=None):
    """The game's own zone travel with the ARM64 client: the starting zone starts at Enter Game."""
    environ = os.environ if environ is None else environ
    return (environ.get('COH_STOCK_TRAVEL') == '1' and environ.get('COH_EXTERNAL_MAPS') == '1'
            and environ.get('COH_CLIENT_ARCH', 'x86') == 'arm64')


class ZoningCharacterCreationDiagnostic(CharacterCreationDiagnostic):
    """A new character (any name) created as a hero, villain or Praetorian starts in its own starting zone.

    No zone server runs before Enter Game; the DbServer asks for the starting
    zone the creator chose (character_zoning.LocalCharacterZoningCreationServer).
    """
    REQUIRED = REQUIRED | {'character_zoning.py', 'character_zoning_scheduler.py'}

    @staticmethod
    def identity_verified(proof, session):
        import character_zoning
        return character_zoning.creation_identity(proof, session)

    @staticmethod
    def proof_verified(proof, session):
        import character_zoning
        return character_zoning.creation_save_verified(proof, session)

    def make_server(self):
        import character_zoning
        return character_zoning.LocalCharacterZoningCreationServer(self)

    def initialize(self):
        for name in ('character-zoning-request.json', 'character-zoning-delivery.json'):
            path = self.args.state / name
            require(not path.exists() and not path.is_symlink(), 'Stale zoning request or delivery receipt')
        manifest = character.dbserver.load_json(self.args.assets / 'runtime-manifest.json', 8 * 1024 * 1024)
        require(manifest.get('character_zoning_enabled') is True,
                "The game's own zone travel needs the verified zoning runtime profile")
        super().initialize()
        self.ctx.report['zoning_enabled'] = True

    def connected_event_data(self, proof):
        import character_zoning
        return {'zoning_enabled': True, 'connected_on_supported_map': True, 'monorail_enabled': False,
                'stock_travel': proof.get('stock_travel') is True,
                'map_name': character_zoning.zone_name(proof['map_id'])}

    def saved_event_data(self, proof):
        import character_zoning
        return {'zoning_enabled': True, 'connected_on_supported_map': True, 'map_id': proof['map_id'],
                'map_name': character_zoning.zone_name(proof['map_id']),
                'monorail_enabled': False, 'stock_travel': proof.get('stock_travel') is True}

    def interaction_deadline(self, deadline, launch):
        """The starting zone's start after Enter Game does not use up the twenty-minute creator window.

        It has its own bound (zone_travel.START_SECONDS, then the game reports
        that the map failed); the time the game waited for it is added back.
        """
        fixed = getattr(self, 'creation_interaction_deadline', None)
        if fixed is None:
            fixed = self.creation_interaction_deadline = deadline
        wait = self.local_server.initial_zone_wait_seconds()
        self.ctx.report['starting_zone_wait_seconds'] = round(wait, 3)
        return fixed + wait


def parse_arguments(argv, mode):
    parser = argparse.ArgumentParser(description=__doc__)
    for name, default in [('state', '/state'), ('assets', '/opt/coh'), ('pg-bin', '/opt/coh/pgsql/bin'),
                          ('wine', '/opt/wine/bin/wine'), ('wineserver', '/opt/wine/bin/wineserver'),
                          ('xserver', '/usr/bin/Xtigervnc'), ('socket-dir', '/presentation-socket'),
                          ('game-data', '/game-import/data')]:
        parser.add_argument('--' + name, type=Path, default=Path(default))
    parser.add_argument('--execution-platform', choices=('android', 'host'), default='host')
    parser.add_argument('--profile', choices=(login.server.PROFILE,), required=True)
    parser.add_argument('--session-id', required=True)
    parser.add_argument('--startup-timeout-seconds', type=int, default=900)
    parser.add_argument('--observation-seconds', type=int, default=30)
    parser.add_argument('--timeout-seconds', type=int, default=OVERALL_SECONDS)
    parser.add_argument('--interaction-seconds', type=int, default=INTERACTION_SECONDS)
    parser.set_defaults(resume_empty_profile=False)
    if mode == 'actual_character_creation':
        parser.add_argument('--resume-empty-profile', action='store_true',
            help='Explicitly resume the first creation in an initialized profile with no character rows')
    return parser.parse_args(argv)


def proot_mode_receipt(calls=5000):
    """The app's PRoot mode and a cheap syscall cost probe (ptrace stop vs seccomp pass-through)."""
    started = time.perf_counter()
    for _ in range(calls):
        os.getppid()
    elapsed = time.perf_counter() - started
    return {'format': 1, 'fast_mode_requested': os.environ.get('COH_PROOT_FAST_MODE') == '1',
            'probe_syscall': 'getppid', 'probe_calls': calls,
            'probe_microseconds_per_call': round(elapsed * 1e6 / calls, 3)}


def run(argv, diagnostic_type, scope, mode):
    args = parse_arguments(argv, mode)
    base.OUTPUT_LIMIT = interactive.CLIENT_OUTPUT_LIMIT
    os.umask(0o077)
    context = CharacterContext(args.state, args.timeout_seconds)
    context.report.update(scope=scope, diagnostic_mode=mode, session_id=args.session_id,
        execution_platform_requested=args.execution_platform, postgres_started=False, server_started=False,
        mapserver_started=False, game_validated=False, menu_visual_validated=False,
        android_surface_validated=False, hardware_acceleration_validated=False,
        client_process_started=False, startup_observed=False, interaction_session_completed=False,
        input_effect_verified=False, interaction_timeout_seconds=args.interaction_seconds,
        resume_first_creation_requested=args.resume_empty_profile, proot_mode=proot_mode_receipt())
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda _sig, _frame: setattr(context, 'cancel_requested', True))
    diagnostic, validated = None, False
    try:
        validate_args(args); validated = True
        context.check()
        if os.environ.get('COH_CLIENT_ARCH', 'x86') != 'x86':
            import armport_interactive
            diagnostic_type = armport_interactive.select(diagnostic_type)
        diagnostic = diagnostic_type(args, context)
        diagnostic.execute()
        context.report['status'] = 'passed'
    except base.Cancelled as exc:
        context.report.update(status='cancelled', failures=[str(exc)])
    except Exception as exc:
        context.report.update(status='failed', failures=[str(exc)])
        # A presentation EOF can precede slow owned cleanup and report export.
        # This announces failure only; it does not prove cleanup or acceptance.
        context.event('character_session_failed', session_id=args.session_id,
            status='failed', passed=False, failures=context.report['failures'])
        read_back_after_quit(diagnostic, context, str(exc))
        note_quit_outcome(context, args.session_id)
    finally:
        context.server_health = None
        if diagnostic is not None:
            try: failures = diagnostic.cleanup()
            except Exception as exc: failures = ['Owned cleanup failed: ' + str(exc)]
            context.report['failures'].extend(failures)
            # Atlas can fail before the inherited client observation block
            # starts. Preserve the closed server consoles and flushed logs too.
            try: diagnostic.local_server.collect(diagnostic.capture_dir)
            except Exception as exc: context.report['failures'].append('Cannot retain server evidence: ' + str(exc))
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
            and context.report.get('local_login', {}).get('database_preserved') is True
            and context.report.get('mapserver_started') is True
            and diagnostic_type.proof_verified(context.report.get(diagnostic_type.REPORT_KEY), args.session_id))
        if context.report['status'] == 'passed' and not context.report['passed']:
            context.report['status'] = 'failed'
            if not context.report['failures']: context.report['failures'].append('Required character save or cleanup was not proved')
        if validated:
            try: interactive.persist_report(args, context, diagnostic.capture_dir if diagnostic else None,
                                            evidence_limit=CHARACTER_EVIDENCE_LIMIT)
            except Exception as exc:
                context.report.update(status='failed', passed=False)
                context.report['failures'].append('Cannot persist character report: ' + str(exc))
                try: base.private_write(args.state / 'latest-report.json', base.report_document(context.report, context.secrets))
                except Exception: pass
        context.event('result', session_id=args.session_id, status=context.report['status'], passed=context.report['passed'],
                      report='/state/latest-report.json', failures=context.report['failures'])
    return 0 if context.report['passed'] else 2 if context.report['status'] == 'cancelled' else 1


def main(argv=None):
    diagnostic = ZoningCharacterCreationDiagnostic if dynamic_creation_requested() else CharacterCreationDiagnostic
    return run(argv, diagnostic, SCOPE, 'actual_character_creation')


if __name__ == '__main__': sys.exit(main())
