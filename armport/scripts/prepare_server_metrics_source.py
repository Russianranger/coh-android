#!/usr/bin/env python3
"""Apply native patch 0119 to either retained Win32 MapServer source lineage.

This is a selective server producer, not the client's full ArmPort patch series.
The existing progress or certified-animation producer runs first. Its receipts
remain byte-for-byte intact; a separate receipt binds exact inputs and outputs.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RECEIPT = 'server-metrics-build-input.json'
PATCH = 'armport/patches/0119-armport-server-tick-file-metrics.patch'
SVR = 'MapServer/src/svr/svr_init.c'
FILE = 'libs/UtilitiesLib/src/utils/file.c'
HEADER = 'libs/UtilitiesLib/include/utilitieslib/utils/armport_server_metrics.h'
IMPL = 'libs/UtilitiesLib/src/utils/armport_server_metrics_impl.h'
METRIC_FILES = (SVR, FILE, HEADER, IMPL)
# Opt-in trusted prepared bins (ARMPORT_TRUSTED_BINS=1), off by default.
TRUSTED_PATCH = 'patches/mapserver-trusted-bins/0001-trusted-prepared-bins.patch'
TEXTPARSER = 'libs/UtilitiesLib/src/utils/textparser.c'
# The same switch for bin/defnames.bin (0.13.75): no object_library tree scan.
OBJECT_LIBRARY_PATCH = 'patches/mapserver-trusted-bins/0002-trusted-object-library-bin.patch'
GROUPFILELIB = 'Common/group/groupfilelib.c'
# The same switch for the bounds file of each loaded library file (0.13.78): not read back.
BOUNDS_PATCH = 'patches/mapserver-trusted-bins/0004-trusted-bounds-files.patch'
# Opt-in early zone server (ARMPORT_SPARE_FILE=<path>), off by default: every shared
# load, then a wait before connectToDbserver for the map id and cookie.
SPARE_PATCH = 'patches/mapserver-zone-travel/0001-spare-zone-server.patch'
SPARE_HEADER = 'MapServer/src/svr/armport_spare_server.h'
# Opt-in cooked collision meshes (ARMPORT_PHYSX_CACHE=<file>), off by default (0.13.75): a
# mesh cooked at an earlier start is read back for createTriangleMesh instead of cooked.
PHYSX_PATCH = 'patches/mapserver-physx-cache/0001-cooked-mesh-cache.patch'
NWWRAPPER = 'Common/NovodeX/NwWrapper.cpp'
PHYSX_HEADER = 'Common/NovodeX/armport_physx_cache.h'
# The trusted-bin switch for what a start reads ahead (0.13.77): no Defs or Menu tree
# read-ahead, and prepared message bins without the listing of their source folders.
START_TREES_PATCH = 'patches/mapserver-trusted-bins/0003-trusted-start-trees.patch'
INITCOMMON = 'Common/gameComm/initCommon.c'
MESSAGESTORE = 'libs/UtilitiesLib/src/language/MessageStore.c'
# Where "loading map" spends its time (0.13.77), with the metrics variable: exclusive time per
# step, one record after the load. Measurement only.
LOAD_PROFILE_PATCH = 'patches/mapserver-load-profile/0001-map-load-profile.patch'
LOAD_PROFILE_HEADER = 'Common/group/armport_map_load_profile.h'
GROUP = 'Common/group/group.c'
GROUPGRID = 'Common/group/groupgrid.c'
GROUPNETDB = 'MapServer/src/group/groupnetdb.c'
LOAD_PROFILE_SOURCES = (GROUP, GROUPGRID, GROUPNETDB)
# Opt-in zone load finished after "Server ready" (ARMPORT_DEFER_ZONE_LOADS=1), off by default
# (0.13.81): the beacon file and the PhysX world are read while the client loads the zone, by
# the server's own reload paths. Also changes GROUPNETDB and SVR (one call in the main loop).
DEFERRED_PATCH = 'patches/mapserver-deferred-load/0001-finish-zone-load-after-ready.patch'
DEFERRED_HEADER = 'MapServer/src/group/armport_deferred_load.h'
BEACONFILE = 'MapServer/src/beacon/beaconFile.c'
GROUPNETSEND = 'MapServer/src/group/groupnetsend.c'
DEFERRED_SOURCES = (BEACONFILE, GROUPNETSEND)
# Always on, no switch (0.13.82): NPC name lists whose lines end in LF are read (they were
# empty, so no citizen had a name), and a console line when a client's character has resumed
# (the entity log line for it reaches its file 60-90 s later).
SINGLE_PLAYER_PATCH = 'patches/mapserver-single-player/0001-name-lists-and-ready-line.patch'
NPCNAMES = 'MapServer/src/gameComm/NpcNames.c'
PARSECLIENTINPUT = 'MapServer/src/player/parseClientInput.c'
SINGLE_PLAYER_SOURCES = (NPCNAMES, PARSECLIENTINPUT)
# Off unless the environment asks (0.13.85): ARMPORT_UNLOCK_ALL=1 makes the one local account own
# every store product and loyalty reward and be a VIP; ARMPORT_PRIMALIST=1 owns the Primalist
# archetype's product. The same change is client patch 0136 (armport/patches).
UNLOCK_PATCH = 'patches/mapserver-single-player/0002-unlock-account-content.patch'
ACCOUNTDATA = 'Common/account/AccountData.c'
# 14.0.7: the VIP Vendor is in the same patch.
PNPC = 'MapServer/src/storyarc/pnpc.c'
CONTACTINTERACTION = 'MapServer/src/storyarc/contactInteraction.c'
DBCOMM = 'MapServer/src/dbcomm/dbcomm.c'
SGRPSERVER = 'MapServer/src/entity/SgrpServer.c'      # 14.0.14: a base is saved at every edit
CHARACTER_BASE = 'Common/entity/character_base.c'
CMDSERVER = 'MapServer/src/cmdparse/cmdserver.c'
UNLOCK_SOURCES = (ACCOUNTDATA, PNPC, CONTACTINTERACTION, DBCOMM, CHARACTER_BASE, CMDSERVER, SGRPSERVER)
# Always on, no switch (0.13.92): a player whose database row still says "entering a mission"
# and who logs in on a zone (the mission map is gone) returns to where they stood at the mission
# door, not to a spawn point of the zone named MissionStart. One branch in setInitialPosition
# (PARSECLIENTINPUT, after the single player patch's change to the same file).
MISSION_RETURN_PATCH = 'patches/mapserver-single-player/0003-mission-enter-flag-on-a-zone.patch'
# Always on, no switch (0.13.93): the nearest navigation beacon is never one without a connection
# of its own (the generated zone graphs hold some; a player beside one counted as cut off from the
# zone and the mission marker was sent to a door), and the server prints one line for each of the
# first 64 waypoint answers of a map process. BEACON, and PARSECLIENTINPUT after the two patches
# above.
WAYPOINT_PATCH = 'patches/mapserver-single-player/0004-nearest-beacon-has-connections.patch'
BEACON = 'MapServer/src/beacon/beacon.c'
WAYPOINT_SOURCES = (BEACON,)
# 14.0.20, server only (no client change). Off unless the environment asks: ARMPORT_SOLO_TASK_FORCES=1
# lets one hero start a task force that asks for a team and makes every task force scale like the
# game's own scalable ones; ARMPORT_TEAMMATES=1 gives the VIP Vendor a Teammates page and keeps the
# recruited ones at the hero's side on every map; ARMPORT_SOFT_DEVASSERT=1 lets the server report
# and survive a failed development check, as a live server does. Always on: an auction request
# that stores nothing is refused instead of ending the map server (Thor, 2026-12-23).
# 14.0.21, the same patch: the VIP Vendor's pages are pictures; a hero's teammates take a share of
# every defeat (TEAMREWARD); ARMPORT_ACCOLADE_POWERS=1 owns the store's accolade products again and
# without it a hero's store accolades are removed at login; an untraded auction item is refused.
# CONTACTDIALOG, TASKFORCE, AUCTIONCLIENT, SUPERASSERT and TEAMREWARD, and ACCOUNTDATA, PNPC and
# DBCOMM after the unlock patch's changes to the same files.
# 14.0.22, the same patch (owner, 2026-12-29): ARMPORT_RESPAWN_WAIT=<seconds> keeps a defeated
# group from coming back before that long (ENCOUNTER and its header ENCOUNTER_PRIVATE, which many
# server sources include, some through two other headers: the build is a whole build of the staged
# tree, so every one of them is compiled with the new field);
# a power the game gives by itself whose condition asks the account is not given without the
# experimental switch and is taken from a hero at login (ACCOUNTDATA, CHARACTER_BASE and PNPC after
# the unlock patch; the same lines of the two shared files are client patch 0153); Image of the
# Well Pet is the VIP Vendor's; every hero's vendor powers are removed once more.
SOLO_PLAY_PATCH = 'patches/mapserver-single-player/0005-solo-play-and-auction-request.patch'
CONTACTDIALOG = 'MapServer/src/storyarc/contactDialog.c'
TASKFORCE = 'MapServer/src/taskforce.c'
AUCTIONCLIENT = 'Common/auction/AuctionClient.c'
SUPERASSERT = 'libs/UtilitiesLib/src/utils/SuperAssert.c'
TEAMREWARD = 'MapServer/src/TeamReward.c'
ENCOUNTER = 'MapServer/src/generator/encounter.c'
ENCOUNTER_PRIVATE = 'MapServer/src/generator/encounterPrivate.h'
SOLO_PLAY_SOURCES = (CONTACTDIALOG, TASKFORCE, AUCTIONCLIENT, SUPERASSERT, TEAMREWARD, ENCOUNTER, ENCOUNTER_PRIVATE)
# The lines of the solo play patch that the game client carries too (armport/patches, 14.0.22).
SOLO_PLAY_CLIENT_PATCH = 'armport/patches/0153-armport-no-unearned-powers.patch'
SOLO_PLAY_CLIENT_SOURCES = (ACCOUNTDATA, CHARACTER_BASE)
FILES = METRIC_FILES + (TEXTPARSER, SPARE_HEADER, GROUPFILELIB, NWWRAPPER, PHYSX_HEADER, INITCOMMON, MESSAGESTORE,
                        LOAD_PROFILE_HEADER) + LOAD_PROFILE_SOURCES + (DEFERRED_HEADER,) + DEFERRED_SOURCES + SINGLE_PLAYER_SOURCES + UNLOCK_SOURCES + WAYPOINT_SOURCES + SOLO_PLAY_SOURCES
ADDED_FILES = (HEADER, IMPL, SPARE_HEADER, PHYSX_HEADER, LOAD_PROFILE_HEADER, DEFERRED_HEADER)
VARIANTS = {'retained_progress': 'mapserver-progress-build-input.json',
            'thor_certified_startup': 'map-startup-build-input.json'}
CONTRACT = {
    'environment_variable': 'ARMPORT_SERVER_METRICS', 'enabled_value': '1',
    'disabled_by_default': True, 'record_prefix': 'ARMPORT_SERVER_METRICS_V1',
    'window_seconds': 5, 'emit_at': 'first_completed_loop_at_or_after_window',
    'identity': ['map_id', 'pid'], 'clock': 'QueryPerformanceCounter',
    'scope': 'post_ready_main_thread_outer_filealloc',
    'max_tick_ms': 'main_loop_work_before_sleep',
    'max_loop_ms': 'main_loop_work_plus_sleep_excluding_metrics_output',
    'filealloc_ms': 'inclusive_outer_fileAlloc_or_fileAllocEx_wall_time_in_work',
    'filealloc_calls': 'outer_attempts_including_failures',
    'excluded': ['startup', 'background_threads', 'direct_fread', 'other_file_apis'],
    'disk_only_measurement': False, 'wineserver_request_counts': False,
    'clock_failure': 'disable_metrics_only_with_status_record',
    'gameplay_decisions_changed': False,
    'trusted_bins': {
        'environment_variable': 'ARMPORT_TRUSTED_BINS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_TRUSTED_BINS_V1',
        'record_limit': 256, 'function': 'ParserIsPersistNewer',
        'skipped_when_enabled': ['source_tree_scan', 'per_file_date_check'],
        'still_required': ['bin_signature', 'parse_table_crc'],
        'text_fallback_retained': ['missing_bin', 'signature_or_crc_mismatch', 'binary_read_failure'],
    },
    'trusted_object_library': {
        'environment_variable': 'ARMPORT_TRUSTED_BINS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_OBJECT_LIBRARY_BIN_V1',
        'function': 'UpdateObjectLibraryBin', 'bin': 'bin/defnames.bin',
        'skipped_when_enabled': ['object_library_tree_scan', 'file_list_date_check'],
        'still_required': ['bin_signature', 'parse_table_crc', 'file_list_read'],
        'scan_and_rebuild_retained': ['missing_bin', 'signature_or_crc_mismatch', 'file_list_read_failure',
                                      'binary_read_failure', 'force_rebuild'],
        'gameplay_decisions_changed': False,
    },
    'trusted_start_trees': {
        'environment_variable': 'ARMPORT_TRUSTED_BINS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_START_TREES_V1',
        'function': 'cacheRelevantFolders', 'server_only': True,
        'not_read_ahead_when_enabled': ['Defs', 'Menu'],
        'still_read_ahead': ['player_library/animations/male', 'player_library/animations/huge',
                             'player_library/animations/fem', 'player_library/animations/Vahzilok'],
        'retained': ['tree_request_by_any_folder_scan', 'single_file_lookup_on_disk'],
        'gameplay_decisions_changed': False,
    },
    'trusted_message_bins': {
        'environment_variable': 'ARMPORT_TRUSTED_BINS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_MESSAGE_BIN_V1',
        'function': 'LoadMessageStore',
        'skipped_when_enabled': ['source_folder_listing', 'source_date_check'],
        'still_required': ['bin_version', 'string_tables', 'message_count'],
        'listing_and_text_load_retained': ['missing_bin', 'bin_refused_by_msReadBin', 'reload',
                                           'forced_bins', 'no_bin_requested'],
        'gameplay_decisions_changed': False,
    },
    'map_load_profile': {
        'environment_variable': 'ARMPORT_SERVER_METRICS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_MAP_LOAD_V1',
        'scope': 'groupLoadMap_loading_map_section_on_the_loading_thread',
        'clock': 'timerCpuTicks64', 'time': 'exclusive_wall_time_per_step',
        'steps': ['other', 'model_find', 'ref_activate', 'recalc_bounds', 'bounds_files', 'scene', 'spawn_areas'],
        'records_per_map_load': 1, 'measurement_only': True,
        'gameplay_decisions_changed': False,
    },
    'deferred_zone_load': {
        'environment_variable': 'ARMPORT_DEFER_ZONE_LOADS', 'enabled_value': '1',
        'disabled_by_default': True, 'record_prefix': 'ARMPORT_DEFERRED_LOAD_V1',
        'function': 'groupLoadMap', 'only': 'first_map_load_of_the_process',
        'left_for_the_main_loop': ['beacon_file_read', 'physx_world_and_geo_data_free'],
        'state_until_then': ['beaconReload_without_the_file', 'nwEnabled_false'],
        'run_by': ['beaconReload', 'dbDoorCreateBeaconConnections', 'nwInitializeNovodex', 'modelFreeAllGeoData'],
        'run_when': ['500_ms_after_first_full_world_update', '3000_ms_without_one', 'before_a_later_map_load'],
        'thread': 'main_before_svrTick', 'clock': 'timerCpuTicks64',
        'steps_removed_or_reordered_when_disabled': [],
        'gameplay_decisions_changed': False,
    },
    'single_player': {
        'environment_variable': None, 'disabled_by_default': False,
        'npc_name_lists': {'function': 'ReadNameFile', 'line_ends_accepted': ['cr_lf', 'lf', 'cr'],
                           'cr_lf_files_read_as_before': True},
        'client_ready_line': {'function': 'resumeCharacter', 'record_prefix': 'ARMPORT_CLIENT_READY_V1',
                              'fields': ['utc_ms', 'map_id', 'port', 'name', 'auth'],
                              'at': 'the_functions_last_return_after_the_character_resumed',
                              'evidence_only': True},
        'gameplay_decisions_changed': False,
    },
    'account_unlock': {
        'environment_variables': ['ARMPORT_UNLOCK_ALL', 'ARMPORT_PRIMALIST'], 'enabled_value': '1',
        'disabled_by_default': True, 'read': 'once_per_process',
        'unlock_all': {'functions': ['AccountHasStoreProduct', 'AccountIsVIP',
                                     'accountLoyaltyRewardHasThisNode', 'accountLoyaltyRewardHasNode',
                                     'accountLoyaltyRewardMasteredThisTier', 'accountLoyaltyRewardMasteredTier',
                                     'accountLoyaltyRewardUnlockedThisTier', 'accountLoyaltyRewardUnlockedTier',
                                     'accountLoyaltyRewardHasThisLevel', 'accountLoyaltyRewardHasLevel'],
                       'consumable_product_counts_changed': False},
        'primalist': {'function': 'AccountHasStoreProduct', 'product': 'ctatprim',
                      'owned_only_with': 'ARMPORT_PRIMALIST', 'part_of_unlock_all': False},
        'gameplay_decisions_changed_when_unset': False,
    },
    'mission_return': {
        'environment_variable': None, 'disabled_by_default': False,
        'function': 'setInitialPosition', 'flag': 'DBFLAG_MISSION_ENTER',
        'applies_when': 'the_flag_is_set_and_the_map_is_static',
        'position': 'last_static_position_turned_180_degrees_as_for_a_mission_exit',
        'mission_start_lookup_on_a_static_map': False,
        'mission_maps_changed': False,
        'record_prefix': 'ARMPORT_MISSION_GONE_V1', 'fields': ['map_id', 'name', 'pos'],
        'database_rows_written_by_the_patch': False,
    },
    'waypoint': {
        'environment_variable': None, 'disabled_by_default': False,
        'nearest_beacon': {'function': 'beaconGetNearestBeaconHelper',
                           'left_out': 'combat_beacons_with_no_ground_and_no_raised_connection_of_their_own',
                           'search_radii_changed': False, 'beacon_data_changed': False},
        'record': {'function': 'parseClientInput', 'input': 'CLIENTINP_REQUEST_WAYPOINT',
                   'record_prefix': 'ARMPORT_WAYPOINT_V1',
                   'fields': ['map_id', 'from', 'to', 'same_cluster', 'path', 'answer'],
                   'lines_per_map_process': 64, 'answer_sent_to_the_client_changed': False},
        'database_rows_written_by_the_patch': False,
    },
    'solo_play': {
        'environment_variables': ['ARMPORT_SOLO_TASK_FORCES', 'ARMPORT_TEAMMATES', 'ARMPORT_SOFT_DEVASSERT', 'ARMPORT_ACCOLADE_POWERS',
                                  'ARMPORT_RESPAWN_WAIT'],
        # 14.0.22: the game client carries the patch's lines of the two shared files (patch 0153).
        'enabled_value': '1', 'disabled_by_default': True, 'read': 'once_per_process', 'client_changed': True,
        'client_patch': {'path': SOLO_PLAY_CLIENT_PATCH, 'same_lines_of': list(SOLO_PLAY_CLIENT_SOURCES)},
        'solo_task_forces': {'team_size': {'function': 'PlayerCantFormTaskForce', 'check_left_out': 'CANTTF_TEAMTOOSMALL',
                                           'other_requirements_changed': False},
                             'scaling': {'function': 'TaskForceIsScalable', 'true_for': 'every_task_force',
                                         'follows': 'the_heros_difficulty_settings'}},
        'teammates': {'recruited_at': 'the_vip_vendor', 'roles': ['Tank', 'Melee', 'Ranged', 'Support'],
                      'made_by': 'character_CreateArenaPet', 'definitions': 'generic_hero_and_villain_critters_of_the_game_data',
                      'level': 'the_heros_combat_level', 'roster_kept_in': 'bits_8_to_11_of_the_vendor_tokens_value',
                      'upkeep': {'function': 'armportTeammatesTick', 'called_from': 'dbComm', 'seconds': 1},
                      'rest_seconds_after_a_defeat': 30,
                      'record_prefix': 'ARMPORT_TEAMMATE_V1', 'selftest_variable': 'ARMPORT_TEAMMATES_SELFTEST',
                      # 14.0.21: each teammate at the hero's side takes a tenth of a defeat, half at the most.
                      'share_of_a_defeat': {'function': 'rewardTeamMember', 'source': 'REWARDSOURCE_DROP', 'percent_each': 10,
                                            'most_percent': 50, 'of': ['experience', 'influence', 'prestige']},
                      'data_files_changed': False},
        # 14.0.21: the store's eighteen accolades follow their own switch; without it a hero that
        # logs in where the VIP Vendor is on loses the ones an older version gave it.
        'store_accolades': {'switch': 'ARMPORT_ACCOLADE_POWERS', 'badges': 18,
                            'without_the_switch': 'removed_at_login_where_the_vip_vendor_is_on',
                            'earned_accolades_kept': True, 'with_the_switch': 'owned_and_veteran_reward_powers_given',
                            'record_prefix': 'ARMPORT_ACCOLADES_V1', 'selftest_variable': 'ARMPORT_ACCOLADES_SELFTEST'},
        'vendor_pages': {'form': 'pictures_in_the_dialog_text', 'columns': 4, 'powers_a_page': 12},
        # 14.0.22 (owner, 2026-12-29): a defeated group stays away. The value is seconds, not '1'.
        'respawn_wait': {'variable': 'ARMPORT_RESPAWN_WAIT', 'value': 'seconds_1_to_86400', 'counted_from': 'EncounterComplete_with_success_after_an_enemy_fell',
                         'held_in': ['EncounterCheckCleanup', 'EncounterStartAuto', 'the_spawn_definitions_own_timer'],
                         'not_touched': ['groups_left_alive', 'groups_that_only_failed', 'groups_of_bystanders', 'groups_that_rolled_empty',
                                         'mission_maps', 'groups_run_by_scripts'],
                         'record_prefix': 'ARMPORT_RESPAWN_V1', 'selftest_variable': 'ARMPORT_RESPAWN_SELFTEST'},
        # 14.0.22: nothing hands out a power that asks the account for something; the experimental switch lifts it.
        'unearned_powers': {'rule': 'an_auto_issue_power_whose_condition_asks_the_account_and_that_the_vip_vendor_does_not_hold',
                            'operands': ['auth>', 'ProductOwned?', 'LoyaltyOwned?', 'LoyaltyTierOwned?', 'LoyaltyLevelOwned?',
                                         'LoyaltyNodesBought>', 'LoyaltyPointsEarned>', 'isVIP?'],
                            'not_given_by': ['character_GrantAutoIssuePowers', 'character_AddRewardPower'],
                            'only_with': 'ARMPORT_POWER_VENDOR',
                            'taken': 'at_every_login_where_the_vip_vendor_is_on', 'lifted_by': 'ARMPORT_ACCOLADE_POWERS',
                            'selftest_gift_variable': 'ARMPORT_UNEARNED_GIFT',
                            # After a login pass took powers (this one, or the vendor's), as the game's own commands do.
                            'client_told_by': 'a_full_power_redefine',
                            'record_prefix': 'ARMPORT_UNEARNED_V1', 'selftest_variable': 'ARMPORT_ACCOLADES_SELFTEST'},
        'vendor_second_removal': {'mark': 'bit_12_of_the_vendor_tokens_value', 'record': 'ARMPORT_VIP_VENDOR_V1 swept',
                                  'catalogue_powers': 110},
        'soft_development_checks': {'function': 'assertIsDevelopmentMode', 'with_the_switch': 'a_failed_devassert_is_reported_and_survived',
                                    'other_assertions_changed': False},
        # Always on: the one change of this patch that needs no switch.
        'auction_request': {'function': 'VerifyAddInvItem', 'refused_before_the_development_check': 'stores_nothing_or_both',
                            'record_prefix': 'ARMPORT_AUCTION_REQUEST_V1', 'accepted_requests_changed': False,
                            # 14.0.21: the local market's Abort that never ran (an item no trader deals in) is told to the player.
                            'untraded_abort': {'function': 'MapHandleXactAuctionFinalize', 'result': 'kXactCmdRes_Waiting', 'told_by': 'sendDialog'}},
        'gameplay_decisions_changed_when_unset': False,
    },
    'trusted_bounds_files': {
        'environment_variable': 'ARMPORT_TRUSTED_BINS', 'enabled_value': '1',
        'disabled_by_default': True, 'function': 'objectLibraryWriteBoundsFileIfDifferent',
        'skipped_when_enabled': ['bounds_file_read', 'bounds_file_write'],
        'set_from_loaded_defs': ['library_file_bounds_checksum', 'public_def_bounds'],
        'still_computed': ['bounds_checksum_of_loaded_defs'],
        'gameplay_decisions_changed': False,
    },
    'physx_cache': {
        'environment_variable': 'ARMPORT_PHYSX_CACHE', 'value': 'file_path', 'disabled_by_default': True,
        'record_prefix': 'ARMPORT_PHYSX_COOKED_V1', 'function': 'nwCookAndLoadMeshShape',
        'published_by': 'nwFreeStreamBuffer', 'key': ['vertex_count', 'vertex_stride', 'triangle_count',
                                                      'triangle_stride', 'vertex_bytes', 'triangle_bytes'],
        'key_hashes': 2, 'record_checksum': True, 'file_magic': 'ARMPORT_PHYSX_COOKED_V1',
        'skipped_when_stored': ['NxCookTriangleMesh'], 'still_called': ['createTriangleMesh'],
        'cooked_as_before': ['no_record', 'checksum_mismatch', 'stream_refused_by_createTriangleMesh',
                             'unreadable_or_foreign_file'],
        'write': 'new_file_then_rename', 'memory': 'record_index_only',
        'gameplay_decisions_changed': False,
    },
    'spare_server': {
        'environment_variable': 'ARMPORT_SPARE_FILE', 'disabled_by_default': True,
        'record_prefix': 'ARMPORT_SPARE_V1', 'assignment_prefix': 'ARMPORT_SPARE_ASSIGN_V1',
        'assignment_fields': ['map_id', 'cookie'], 'waits_before': 'connectToDbserver',
        'shared_loading_before_wait': True, 'poll_milliseconds': 100,
        'sets': ['db_state.map_id', 'db_state.cookie', 'db_state.base_map_id', 'db_state.instance_id'],
        'invalid_assignment': 'exit_3_before_any_dbserver_connection',
        'gameplay_decisions_changed': False,
    },
    'startup': {
        'record_prefix': 'ARMPORT_SERVER_STARTUP_V1',
        'scope': 'main_entry_to_checkpoint',
        'clock': 'QueryPerformanceCounter',
        'output_begins_after': 'parseArgs1',
        'loader_and_runtime_preparation_included': False,
        'readiness_proof': False,
        'group_load_includes_geometry_collision_and_physics': True,
    },
}
CHILD_RECEIPTS = {
    'postgresql_build_input': 'postgresql-build-input.json',
    'game_build_input': 'game-loopback-build-input.json',
    'progress_build_input': 'mapserver-progress-build-input.json',
    'events_build_input': 'character-events-build-input.json',
    'monorail_build_input': 'monorail-build-input.json',
    'monorail_budget': 'map-startup-monorail-budget.json',
}
FINAL_HASH_MAPS = ('patched_sha256', 'overlay_sha256', 'progress_overlay_sha256',
                   'events_overlay_sha256', 'retained_collision_sources',
                   'retained_sources_sha256')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def digest(value):
    return hashlib.sha256(value).hexdigest()


def modules(upstream_root):
    root = Path(upstream_root).resolve()
    sys.path.insert(0, str(root / 'tools'))
    progress = importlib.import_module('prepare_mapserver_progress_source')
    startup = importlib.import_module('prepare_map_startup_source')
    return progress, startup


def patch_bytes():
    data = (ROOT / PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(len(names) == 4 and set(names) == set(METRIC_FILES), 'Native metric patch file set differs')
    return data


def trusted_patch_bytes():
    data = (ROOT / TRUSTED_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [TEXTPARSER], 'Trusted-bin patch file set differs')
    return data


def object_library_patch_bytes():
    data = (ROOT / OBJECT_LIBRARY_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [GROUPFILELIB], 'Trusted object library patch file set differs')
    return data


def start_trees_patch_bytes():
    data = (ROOT / START_TREES_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [INITCOMMON, MESSAGESTORE], 'Trusted start trees patch file set differs')
    return data


def load_profile_patch_bytes():
    data = (ROOT / LOAD_PROFILE_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [LOAD_PROFILE_HEADER, GROUP, GROUPGRID, GROUPNETDB], 'Map load profile patch file set differs')
    return data


def deferred_patch_bytes():
    data = (ROOT / DEFERRED_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [BEACONFILE, DEFERRED_HEADER, GROUPNETDB, GROUPNETSEND, SVR],
            'Deferred zone load patch file set differs')
    return data


def single_player_patch_bytes():
    data = (ROOT / SINGLE_PLAYER_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [NPCNAMES, PARSECLIENTINPUT], 'Single player patch file set differs')
    return data


def unlock_patch_bytes():
    data = (ROOT / UNLOCK_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [ACCOUNTDATA, CHARACTER_BASE, CMDSERVER, DBCOMM, SGRPSERVER, CONTACTINTERACTION, PNPC], 'Account unlock patch file set differs')
    return data


def mission_return_patch_bytes():
    data = (ROOT / MISSION_RETURN_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [PARSECLIENTINPUT], 'Mission return patch file set differs')
    return data


def waypoint_patch_bytes():
    data = (ROOT / WAYPOINT_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [BEACON, PARSECLIENTINPUT], 'Waypoint patch file set differs')
    return data


def solo_play_patch_bytes():
    data = (ROOT / SOLO_PLAY_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [ACCOUNTDATA, AUCTIONCLIENT, CHARACTER_BASE, TEAMREWARD, DBCOMM, ENCOUNTER, ENCOUNTER_PRIVATE, CONTACTDIALOG, PNPC,
                      TASKFORCE, SUPERASSERT], 'Solo play patch file set differs')
    return data


def patch_deferred(data):
    """Rebase the deferred load patch's two insertions in svr_init.c over the spare-patched loop."""
    replacements = (
        (b'#include "armport_spare_server.h"\n',
         b'#include "armport_spare_server.h"\n#include "group/armport_deferred_load.h"\n'),
        (b'            svrTick();\n', b'            armportDeferredLoadTick();\n            svrTick();\n'),
    )
    for old, new in replacements:
        require(data.count(old) == 1, 'Deferred zone load anchor differs: ' + old.decode().strip())
        data = data.replace(old, new, 1)
    return data


def bounds_patch_bytes():
    data = (ROOT / BOUNDS_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [GROUPFILELIB], 'Trusted bounds file patch file set differs')
    return data


def physx_patch_bytes():
    data = (ROOT / PHYSX_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [NWWRAPPER, PHYSX_HEADER], 'Cooked mesh cache patch file set differs')
    return data


def spare_patch_bytes():
    data = (ROOT / SPARE_PATCH).read_bytes().replace(b'\r\n', b'\n')
    names = [line[6:] for line in data.decode().splitlines() if line.startswith('+++ b/')]
    require(names == [SPARE_HEADER, SVR], 'Spare zone server patch file set differs')
    return data


def patch_spare(data):
    """Rebase the spare patch's two insertions in svr_init.c over a metrics-patched loop."""
    replacements = (
        (b'#include <utilitieslib/utils/wininclude.h>\n',
         b'#include <utilitieslib/utils/wininclude.h>\n#include "armport_spare_server.h"\n'),
        (b'        cmdCfgLoad();\n', b'        cmdCfgLoad();\n        armportSpareWait();\n'),
    )
    for old, new in replacements:
        require(data.count(old) == 1, 'Spare zone server anchor differs: ' + old.decode().strip())
        data = data.replace(old, new, 1)
    return data


def patch_startup(data):
    """Add observations at actual calls; retain their order and all game work."""
    replacements = (
        (b'    memCheckInit();\n',
         b'    armportServerStartupBegin();\n    memCheckInit();\n'),
        (b'    // -getcharacter and other -dbquery command lines\n',
         b'    // -getcharacter and other -dbquery command lines\n'
         b'    armportServerStartupPhase("args_parsed", db_state.map_id);\n'),
        (b'        fileDataDir();\n',
         b'        armportServerStartupPhase("directory_cache_begin", db_state.map_id);\n'
         b'        fileDataDir();\n'
         b'        armportServerStartupPhase("directory_cache_done", db_state.map_id);\n'),
        (b'    sysInit();\n', b'    sysInit();\n'
         b'    armportServerStartupPhase("sys_init_done", db_state.map_id);\n'),
        (b'    serverStateInit(argc,argv);\n', b'    serverStateInit(argc,argv);\n'
         b'    armportServerStartupPhase("server_state_done", db_state.map_id);\n'),
        (b'    MonorailsLoad();\n', b'    MonorailsLoad();\n'
         b'    armportServerStartupPhase("map_metadata_done", db_state.map_id);\n'),
        (b'    seqPreloadSeqInfos(); // Must be *before* groupLoadMap\n',
         b'    seqPreloadSeqInfos(); // Must be *before* groupLoadMap\n'
         b'    armportServerStartupPhase("sequencer_info_done", db_state.map_id);\n'),
        (b'    loadConfigFiles(); // templates get written here.\n',
         b'    loadConfigFiles(); // templates get written here.\n'
         b'    armportServerStartupPhase("definitions_done", db_state.map_id);\n'),
        (b'        ScriptDefLoad();\n', b'        ScriptDefLoad();\n'
         b'        armportServerStartupPhase("encounter_scripts_done", db_state.map_id);\n'),
        (b'    // csv dump mode\n',
         b'    armportServerStartupPhase("player_animations_done", db_state.map_id);\n\n'
         b'    // csv dump mode\n'),
        (b'        connectToDbserver(NO_TIMEOUT);\n',
         b'        armportServerStartupPhase("db_connect_begin", db_state.map_id);\n'
         b'        connectToDbserver(NO_TIMEOUT);\n'
         b'        armportServerStartupPhase("db_connected", db_state.map_id);\n'),
        (b'        groupLoadMap(db_state.map_name,0,!server_state.beaconProcessOnLoad);\n',
         b'        armportServerStartupPhase("group_load_begin", db_state.map_id);\n'
         b'        groupLoadMap(db_state.map_name,0,!server_state.beaconProcessOnLoad);\n'
         b'        armportServerStartupPhase("group_load_done", db_state.map_id);\n'),
        (b'        dbSetupMap();\n', b'        dbSetupMap();\n'
         b'        armportServerStartupPhase("db_setup_done", db_state.map_id);\n'),
        (b'        dbReadyForPlayers();\n', b'        dbReadyForPlayers();\n'
         b'        armportServerStartupPhase("ready_published", db_state.map_id);\n'),
        (b'    armportServerMetricsInit(db_state.map_id);\n',
         b'    armportServerStartupPhase("main_loop_begin", db_state.map_id);\n'
         b'    armportServerMetricsInit(db_state.map_id);\n'),
    )
    for old, new in replacements:
        if old == b'        dbReadyForPlayers();\n':
            # An earlier recovery helper also republishes readiness. Observe
            # only initial main startup, never that independent later path.
            main = data.index(b'int __cdecl main(int argc,char **argv)')
            require(data[main:].count(old) == 1, 'Native startup ready anchor differs')
            data = data[:main] + data[main:].replace(old, new, 1)
            continue
        require(data.count(old) == 1, 'Native startup phase anchor differs: ' + old.decode().strip())
        data = data.replace(old, new, 1)
    return data


def patch_loop(data):
    """Rebase only 0119's four guarded insertions over existing progress hooks."""
    pre_tick = b'        cohMapProgressMark(COH_MAP_STAGE_LOOP_PRE_TICK);\n'
    sleep_done = b'        cohMapProgressMark(COH_MAP_STAGE_SLEEP_DONE);\n'
    has_progress = pre_tick in data or sleep_done in data
    require(not has_progress or (data.count(pre_tick) == 1 and data.count(sleep_done) == 1),
            'Incomplete retained progress loop markers')
    begin = pre_tick if has_progress else b'        timerTickBegin();\n'
    replacements = (
        (b'#include <utilitieslib/utils/file.h>\n',
         b'#include <utilitieslib/utils/file.h>\n#include <utilitieslib/utils/armport_server_metrics.h>\n'),
        (b'    if (coll_test)\n        gridCollPerfTest();\n\n',
         b'    if (coll_test)\n        gridCollPerfTest();\n\n    armportServerMetricsInit(db_state.map_id);\n'),
        (begin, b'        armportServerMetricsTickBegin();\n' + begin),
        (b'        sleepAndCalcTimers();\n',
         b'        armportServerMetricsTickEnd();\n        sleepAndCalcTimers();\n'
         + (b'' if has_progress else b'        armportServerMetricsLoopEnd();\n')),
    )
    if has_progress:
        replacements += ((sleep_done, sleep_done + b'        armportServerMetricsLoopEnd();\n'),)
    for old, new in replacements:
        require(data.count(old) == 1, 'Native metric loop anchor differs')
        data = data.replace(old, new, 1)
    return patch_startup(data)


def baseline_closure(receipt, name):
    """Resolve final file identities child-first; parent overlays supersede them."""
    hashes, receipts = {}, {}
    for key, filename in CHILD_RECEIPTS.items():
        if key in receipt:
            child_hashes, child_receipts = baseline_closure(receipt[key], filename)
            hashes.update(child_hashes)
            receipts.update(child_receipts)
    for key in FINAL_HASH_MAPS:
        hashes.update(receipt.get(key, {}))
    receipts[name] = receipt
    return hashes, receipts


def expected_baseline(variant, baseline_receipt, root):
    require(variant in VARIANTS, 'Unknown server metrics source variant')
    require(isinstance(baseline_receipt, dict), 'Missing baseline source receipt')
    progress, startup = modules(root)
    if variant == 'retained_progress':
        expected = progress.expected_progress_receipt(root, baseline_receipt.get('game_build_input'))
    else:
        expected = startup.expected_receipt(baseline_receipt.get('animation_certificate'), root,
                                            baseline_receipt.get('monorail_build_input'))
    require(canonical(baseline_receipt) == canonical(expected), 'Baseline source receipt differs')
    return expected


def native_images(variant, baseline_receipt, root):
    """Reproduce 0119 from immutable input, then check its exact loop rebase."""
    progress, startup = modules(root)
    apply_patch = progress.apply_patch
    with tempfile.TemporaryDirectory(prefix='coh-server-metrics-receipt-') as directory:
        stage = Path(directory)
        for name in (SVR, FILE):
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        original_loop = (stage / SVR).read_bytes()
        target = stage / TEXTPARSER
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / 'upstream/ouroboros' / TEXTPARSER).read_bytes())
        target = stage / GROUPFILELIB
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / 'upstream/ouroboros' / GROUPFILELIB).read_bytes())
        apply_patch(stage, patch_bytes())
        apply_patch(stage, trusted_patch_bytes())
        apply_patch(stage, spare_patch_bytes())
        apply_patch(stage, object_library_patch_bytes())
        apply_patch(stage, bounds_patch_bytes())
        target = stage / NWWRAPPER
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((root / 'upstream/ouroboros' / NWWRAPPER).read_bytes())
        apply_patch(stage, physx_patch_bytes())
        for name in (INITCOMMON, MESSAGESTORE):
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, start_trees_patch_bytes())
        for name in LOAD_PROFILE_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, load_profile_patch_bytes())
        for name in DEFERRED_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, deferred_patch_bytes())
        for name in SINGLE_PLAYER_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, single_player_patch_bytes())
        for name in UNLOCK_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, unlock_patch_bytes())
        apply_patch(stage, mission_return_patch_bytes())      # parseClientInput.c, after the single player patch
        for name in WAYPOINT_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, waypoint_patch_bytes())            # beacon.c; parseClientInput.c after both
        for name in SOLO_PLAY_SOURCES:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((root / 'upstream/ouroboros' / name).read_bytes())
        apply_patch(stage, solo_play_patch_bytes())           # 14.0.20; pnpc.c and dbcomm.c after the unlock patch
        images = {name: (stage / name).read_bytes() for name in FILES}
        require(images[SVR] == patch_deferred(patch_spare(patch_loop(original_loop))),
                'Loop rebase differs from exported native patches')
    with tempfile.TemporaryDirectory(prefix='coh-server-metrics-base-') as directory:
        stage = Path(directory)
        patches = [progress.game.patch_bytes(root), progress.patch_bytes(root)]
        if variant == 'thor_certified_startup':
            patches += [startup.monorail.events.patch_bytes(root), startup.monorail.patch_bytes(root)]
        names = {line[6:] for patch in patches for line in patch.decode().splitlines()
                 if line.startswith('+++ b/')}
        for name in names:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / 'upstream/ouroboros' / name, target)
        for patch in patches:
            apply_patch(stage, patch)
        inputs = {SVR: (stage / SVR).read_bytes(),
                  FILE: (root / 'upstream/ouroboros' / FILE).read_bytes(),
                  TEXTPARSER: (root / 'upstream/ouroboros' / TEXTPARSER).read_bytes(),
                  GROUPFILELIB: (root / 'upstream/ouroboros' / GROUPFILELIB).read_bytes(),
                  NWWRAPPER: (root / 'upstream/ouroboros' / NWWRAPPER).read_bytes(),
                  INITCOMMON: (root / 'upstream/ouroboros' / INITCOMMON).read_bytes(),
                  MESSAGESTORE: (root / 'upstream/ouroboros' / MESSAGESTORE).read_bytes(),
                  **{name: (root / 'upstream/ouroboros' / name).read_bytes()
                     for name in LOAD_PROFILE_SOURCES + DEFERRED_SOURCES + SINGLE_PLAYER_SOURCES + UNLOCK_SOURCES
                     + WAYPOINT_SOURCES + SOLO_PLAY_SOURCES}}
    images[SVR] = patch_deferred(patch_spare(patch_loop(inputs[SVR])))
    closure, _ = baseline_closure(baseline_receipt, VARIANTS[variant])
    require(closure[SVR] == digest(inputs[SVR]), 'Baseline loop preimage differs')
    require(FILE not in closure or closure[FILE] == digest(inputs[FILE]), 'Baseline file loader preimage differs')
    require(TEXTPARSER not in closure or closure[TEXTPARSER] == digest(inputs[TEXTPARSER]),
            'Baseline text parser preimage differs')
    require(GROUPFILELIB not in closure or closure[GROUPFILELIB] == digest(inputs[GROUPFILELIB]),
            'Baseline object library preimage differs')
    require(NWWRAPPER not in closure or closure[NWWRAPPER] == digest(inputs[NWWRAPPER]),
            'Baseline PhysX wrapper preimage differs')
    for name in (INITCOMMON, MESSAGESTORE):
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline start tree preimage differs: ' + name)
    for name in LOAD_PROFILE_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline map load preimage differs: ' + name)
    for name in DEFERRED_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline deferred load preimage differs: ' + name)
    for name in SINGLE_PLAYER_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline single player preimage differs: ' + name)
    for name in UNLOCK_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline account unlock preimage differs: ' + name)
    for name in WAYPOINT_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline waypoint preimage differs: ' + name)
    for name in SOLO_PLAY_SOURCES:
        require(name not in closure or closure[name] == digest(inputs[name]),
                'Baseline solo play preimage differs: ' + name)
    return inputs, images


def expected_receipt(variant, baseline_receipt, upstream_root=ROOT):
    root = Path(upstream_root).resolve()
    base = expected_baseline(variant, baseline_receipt, root)
    inputs, images = native_images(variant, base, root)
    closure, receipts = baseline_closure(base, VARIANTS[variant])
    return {'format': 1, 'role': 'armport_server_metrics', 'variant': variant,
            'source_commit': base['source_commit'], 'baseline_receipt_name': VARIANTS[variant],
            'baseline_receipt': base, 'baseline_receipt_sha256': digest(canonical(base)),
            'baseline_receipts_sha256': {name: digest(canonical(value)) for name, value in receipts.items()},
            'patch': {'path': PATCH, 'sha256': digest(patch_bytes())},
            'trusted_bins_patch': {'path': TRUSTED_PATCH, 'sha256': digest(trusted_patch_bytes())},
            'spare_server_patch': {'path': SPARE_PATCH, 'sha256': digest(spare_patch_bytes())},
            'object_library_patch': {'path': OBJECT_LIBRARY_PATCH, 'sha256': digest(object_library_patch_bytes())},
            'physx_cache_patch': {'path': PHYSX_PATCH, 'sha256': digest(physx_patch_bytes())},
            'start_trees_patch': {'path': START_TREES_PATCH, 'sha256': digest(start_trees_patch_bytes())},
            'load_profile_patch': {'path': LOAD_PROFILE_PATCH, 'sha256': digest(load_profile_patch_bytes())},
            'bounds_files_patch': {'path': BOUNDS_PATCH, 'sha256': digest(bounds_patch_bytes())},
            'deferred_load_patch': {'path': DEFERRED_PATCH, 'sha256': digest(deferred_patch_bytes())},
            'single_player_patch': {'path': SINGLE_PLAYER_PATCH, 'sha256': digest(single_player_patch_bytes())},
            'account_unlock_patch': {'path': UNLOCK_PATCH, 'sha256': digest(unlock_patch_bytes())},
            'mission_return_patch': {'path': MISSION_RETURN_PATCH, 'sha256': digest(mission_return_patch_bytes())},
            'waypoint_patch': {'path': WAYPOINT_PATCH, 'sha256': digest(waypoint_patch_bytes())},
            'solo_play_patch': {'path': SOLO_PLAY_PATCH, 'sha256': digest(solo_play_patch_bytes())},
            'source_sha256': {name: digest(data) for name, data in inputs.items()},
            'patched_sha256': {name: digest(data) for name, data in images.items()},
            'retained_sha256': {name: value for name, value in closure.items() if name not in FILES},
            'contract': CONTRACT, 'build_targets': ['MapServer'],
            'native_execution_validated': False}


def validate_receipt(receipt, upstream_root=ROOT):
    require(isinstance(receipt, dict), 'Missing server metrics receipt')
    expected = expected_receipt(receipt.get('variant'), receipt.get('baseline_receipt'), upstream_root)
    require(canonical(receipt) == canonical(expected), 'Server metrics source receipt differs')
    return expected


def validate_test_report(document, source_receipt, upstream_root=ROOT):
    """Validate source-test identity, not authenticity of an arbitrary report.

    CI must run the fixture and retain its logs. These checks bind that evidence
    to exact inputs; they do not claim execution of the shipping Windows PE.
    """
    receipt = validate_receipt(source_receipt, upstream_root)
    require(isinstance(document, dict), 'Missing server metrics test report')
    expected = {'format': 1, 'role': 'armport_server_metrics_source_checks', 'status': 'passed',
                'variant': receipt['variant'], 'build_input_sha256': digest(canonical(receipt)),
                'source_sha256': receipt['patched_sha256'],
                'original_sha256': {name: digest((Path(upstream_root) / 'upstream/ouroboros' / name).read_bytes())
                                    for name in (SVR, FILE, TEXTPARSER, GROUPFILELIB, NWWRAPPER,
                                                 INITCOMMON, MESSAGESTORE) + LOAD_PROFILE_SOURCES
                                    + DEFERRED_SOURCES + SINGLE_PLAYER_SOURCES + UNLOCK_SOURCES
                                    + WAYPOINT_SOURCES + SOLO_PLAY_SOURCES},
                'test_script_sha256': digest((ROOT / 'armport/tests/server_metrics_native.py').read_bytes()),
                'execution_environment': 'posix_host_with_windows_clock_and_file_io_shims',
                'positive_cases': ['window', 'disabled', 'files', 'thread', 'slow', 'clock', 'saturation',
                                   'startup', 'startup_disabled', 'startup_clock',
                                   'progress_markers', 'trusted_bins', 'trusted_bins_disabled',
                                   'spare_server', 'spare_server_disabled', 'spare_server_invalid',
                                   'object_library', 'object_library_disabled', 'object_library_rebuild',
                                   'physx_cache', 'physx_cache_disabled', 'physx_cache_damaged',
                                   'start_trees', 'start_trees_disabled',
                                   'message_bins', 'message_bins_disabled', 'message_bins_fallback',
                                   'map_load_profile', 'map_load_profile_disabled',
                                   'bounds_files', 'bounds_files_disabled',
                                   'deferred_load', 'deferred_load_idle', 'deferred_load_later_map',
                                   'deferred_load_clock', 'deferred_load_not_first', 'deferred_load_disabled',
                                   'npc_names', 'npc_names_crlf',
                                   'mission_gone', 'mission_gone_no_spawn', 'mission_enter', 'mission_other_arrivals',
                                   'nearest_beacon_unconnected', 'nearest_beacon_connected',
                                   'waypoint_same_cluster', 'waypoint_other_cluster', 'waypoint_no_path',
                                   'waypoint_line_limit', 'waypoint_no_beacon'],
                'unpatched_control_failed': True,
                'unpatched_control_failure': 'runtime_missing_metrics_startup_trusted_bin_spare_object_library_physx_cache_start_tree_map_load_bounds_file_deferred_load_name_list_mission_return_and_waypoint_assertions',
                'shipping_binary_executed': False}
    require(set(document) == set(expected).union(('compiler', 'fixture_sha256')),
            'Server metrics test report keys differ')
    require(canonical({key: document[key] for key in expected}) == canonical(expected),
            'Server metrics test report identity differs')
    require(isinstance(document['compiler'], str) and document['compiler'], 'Missing host compiler identity')
    pins = document['fixture_sha256']
    require(isinstance(pins, dict) and set(pins) == {'positive', 'negative'}
            and all(isinstance(value, str) and len(value) == 64
                    and all(c in '0123456789abcdef' for c in value) for value in pins.values()),
            'Missing host fixture hashes')
    return document


def check_file(source, name, expected):
    path = source / name
    require(path.is_file() and not path.is_symlink() and not any(p.is_symlink() for p in path.parents),
            'Missing or linked server source: ' + name)
    require(digest(path.read_bytes()) == expected, 'Server source hash differs: ' + name)


def check_baseline_receipts(source, receipt):
    for name, expected in receipt['baseline_receipts_sha256'].items():
        path = source / name
        require(path.is_file() and not path.is_symlink() and not any(p.is_symlink() for p in path.parents),
                'Missing or linked baseline receipt: ' + name)
        require(digest(canonical(json.loads(path.read_text()))) == expected,
                'Baseline receipt changed: ' + name)
    for name in set(VARIANTS.values()).union(CHILD_RECEIPTS.values()):
        require(name in receipt['baseline_receipts_sha256'] or not (source / name).exists(),
                'Unexpected source lineage receipt: ' + name)


def verify_prepared(source, upstream_root=ROOT):
    source = Path(source).resolve()
    path = source / RECEIPT
    require(path.is_file() and not path.is_symlink(), 'Missing server metrics source receipt')
    receipt = validate_receipt(json.loads(path.read_text()), upstream_root)
    check_baseline_receipts(source, receipt)
    for name, expected in {**receipt['retained_sha256'], **receipt['patched_sha256']}.items():
        check_file(source, name, expected)
    return receipt


def apply_metrics(source, variant, upstream_root=ROOT, required_baseline_receipt=None):
    source, root = Path(source).resolve(), Path(upstream_root).resolve()
    require(source not in (root, ROOT) and root / 'upstream' not in (source, *source.parents)
            and ROOT / 'upstream' not in (source, *source.parents), 'Immutable source staging refused')
    require(variant in VARIANTS, 'Unknown server metrics source variant')
    require(not (source / RECEIPT).exists() and not (source / RECEIPT).is_symlink(),
            'Server metrics already staged')
    base_path = source / VARIANTS[variant]
    require(base_path.is_file() and not base_path.is_symlink(), 'Missing baseline receipt')
    base = json.loads(base_path.read_text())
    if required_baseline_receipt is not None:
        require(canonical(base) == canonical(required_baseline_receipt), 'Prepared source differs from donor baseline')
    receipt = expected_receipt(variant, base, root)
    check_baseline_receipts(source, receipt)
    for name, expected in {**receipt['retained_sha256'], **receipt['source_sha256']}.items():
        check_file(source, name, expected)
    for name in ADDED_FILES:
        path = source / name
        require(not path.exists() and not path.is_symlink() and not any(p.is_symlink() for p in path.parents),
                'Native metrics addition already exists or is linked: ' + name)
    # Every precondition above is checked before any write. Native logic is from
    # the patchwork export; only the verified loop insertions are rebased.
    _, images = native_images(variant, base, root)
    for name, data in images.items():
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (source / RECEIPT).write_text(json.dumps(receipt, indent=2) + '\n')
    return verify_prepared(source, root)


def prepare(output, variant, upstream_root=ROOT, animations_pigg=None,
            animation_manifest=None, required_baseline_receipt=None):
    root = Path(upstream_root).resolve()
    require(variant in VARIANTS, 'Unknown server metrics source variant')
    progress, startup = modules(root)
    if variant == 'thor_certified_startup':
        # generate() uses module globals, while the receipt-only validator
        # takes an explicit root. A host that pre-imported current guest code
        # must not silently generate a different historical certificate.
        certificate = startup.certificate
        require(Path(certificate.ROOT).resolve() == root
                and Path(certificate.__file__).resolve() == root / 'tools/map_startup_animation_certificate.py'
                and Path(certificate.package.__file__).resolve() == root / 'android/guest/server_animation_package.py',
                'Historical certificate modules were imported from another root; use a fresh producer process')
        require(animations_pigg is not None and animation_manifest is not None,
                'Certified startup requires the actual pinned animations PIGG and manifest')
    if required_baseline_receipt is not None:
        # Historical Windows producers have two explicitly accepted PG overlay
        # EOL profiles. Reproduce the donor's bytes in this new tree before its
        # unchanged overlay chain runs; never rewrite a published receipt.
        base = expected_baseline(variant, required_baseline_receipt, root)
        pg = base
        while 'postgresql_build_input' not in pg:
            key = next(key for key in ('monorail_build_input', 'events_build_input',
                                       'progress_build_input', 'game_build_input') if key in pg)
            pg = pg[key]
        pg = pg['postgresql_build_input']
        subprocess.run([sys.executable, str(root / 'tools/prepare_pg_source.py'),
                        '--output', str(Path(output).resolve())], check=True)
        output = Path(output)
        actual = json.loads((output / 'postgresql-build-input.json').read_text())
        require(progress.game.pg_receipt_matches(pg, actual, root), 'Donor PostgreSQL profile differs')
        for name, wanted in pg['overlay_sha256'].items():
            path = output / name
            original = path.read_bytes()
            if digest(original) != wanted:
                require(path.suffix.lower() in ('.c', '.h'), 'Nontext donor profile differs')
                lf = original.replace(b'\r\n', b'\n')
                choices = [data for data in (lf, lf.replace(b'\n', b'\r\n')) if digest(data) == wanted]
                require(len(choices) == 1, 'Unrecognized donor overlay profile: ' + name)
                path.write_bytes(choices[0])
        (output / 'postgresql-build-input.json').write_text(json.dumps(pg, indent=2) + '\n')
        progress.game.apply_game_overlay(output, root, variant='creation')
        progress.apply_progress_overlay(output, root)
        if variant == 'thor_certified_startup':
            startup.monorail.events.apply_events_overlay(output, root)
            startup.monorail.apply_monorail_overlay(output, root)
            startup.apply_startup_overlay(output, animations_pigg, animation_manifest, root)
    elif variant == 'retained_progress':
        progress.prepare(Path(output), root)
    else:
        startup.prepare(Path(output), animations_pigg, animation_manifest, root)
    return apply_metrics(output, variant, root, required_baseline_receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--output', type=Path)
    action.add_argument('--apply-to', type=Path)
    action.add_argument('--verify', type=Path)
    parser.add_argument('--variant', choices=VARIANTS)
    parser.add_argument('--upstream-root', type=Path, default=ROOT)
    parser.add_argument('--animations-pigg', type=Path)
    parser.add_argument('--animation-manifest', type=Path)
    parser.add_argument('--baseline-receipt', type=Path)
    args = parser.parse_args()
    baseline = None if args.baseline_receipt is None else json.loads(args.baseline_receipt.read_text())
    if args.verify:
        receipt = verify_prepared(args.verify, args.upstream_root)
    elif args.apply_to:
        receipt = apply_metrics(args.apply_to, args.variant, args.upstream_root, baseline)
    else:
        receipt = prepare(args.output, args.variant, args.upstream_root, args.animations_pigg,
                          args.animation_manifest, baseline)
    print(json.dumps({'status': 'source_verified', 'variant': receipt['variant'],
                      'receipt_sha256': digest(canonical(receipt)), 'native_execution_validated': False}))


if __name__ == '__main__':
    main()
