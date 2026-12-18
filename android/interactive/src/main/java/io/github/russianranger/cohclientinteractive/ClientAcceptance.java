package io.github.russianranger.cohclientinteractive;

import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;

/** Pure acceptance checks: a decoded framebuffer alone never proves an Android display. */
final class ClientAcceptance {
    /** Diagnostic receipt only; this must never grant input or gameplay readiness. */
    static boolean initialMapReadyObservation(Object value, String session) {
        Map<?, ?> event = object(value);
        return session != null && session.matches("[0-9a-f]{32}")
                && "map_server_ready_observed".equals(event.get("type"))
                && session.equals(event.get("session_id")) && number(event.get("format"), 1)
                && "initial_guest_service_request".equals(event.get("request_kind"))
                && event.containsKey("epoch") && event.get("epoch") == null
                && Boolean.FALSE.equals(event.get("destination_already_resident"))
                && (number(event.get("map_id"), 1) || number(event.get("map_id"), 5))
                && "existing_owned_completed_tick_and_DbServer_endpoint_status".equals(event.get("readiness_proof"))
                && yes(event.get("process_spawn_observed")) && yes(event.get("native_ready_observed"));
    }

    /** All points use Android elapsedRealtime, including time spent suspended. */
    static final class StartupTiming {
        private final long serviceReceipt, uiAction;
        private long mapReady = -1, worldReady = -1;
        private boolean clockValid;
        private Map<String, Object> readyEvent;

        StartupTiming(long serviceReceiptElapsed, long uiActionElapsed) {
            serviceReceipt = serviceReceiptElapsed;
            clockValid = serviceReceiptElapsed >= 0;
            uiAction = uiActionElapsed >= 0 && uiActionElapsed <= serviceReceiptElapsed ? uiActionElapsed : -1;
        }

        synchronized boolean observeMapReady(Object event, String session, long receivedElapsed) {
            if (mapReady >= 0 || !initialMapReadyObservation(event, session)) return false;
            if (!clockValid || receivedElapsed < serviceReceipt || worldReady >= 0 && receivedElapsed > worldReady) {
                clockValid = false; return false;
            }
            mapReady = receivedElapsed;
            readyEvent = new LinkedHashMap<>();
            for (String key : new String[]{"type", "format", "session_id", "request_kind", "epoch", "map_id",
                    "destination_already_resident", "readiness_proof", "process_spawn_observed", "native_ready_observed"})
                readyEvent.put(key, object(event).get(key));
            return true;
        }

        synchronized void observeWorldReady(long receivedElapsed) {
            if (worldReady >= 0) return;
            if (!clockValid || receivedElapsed < serviceReceipt || mapReady >= 0 && receivedElapsed < mapReady) {
                clockValid = false; return;
            }
            worldReady = receivedElapsed;
        }

        private Double seconds(long start, long end) {
            return clockValid && start >= 0 && end >= start ? (end - start) / 1000.0 : null;
        }

        synchronized Map<String, Object> report() {
            Map<String, Object> result = new LinkedHashMap<>();
            result.put("format", 1);
            result.put("clock", "android_elapsed_realtime_milliseconds");
            result.put("includes_system_suspend", true);
            result.put("clock_valid", clockValid);
            result.put("service_receipt_elapsed_realtime_ms", serviceReceipt >= 0 ? serviceReceipt : null);
            result.put("ui_action_elapsed_realtime_ms", uiAction >= 0 ? uiAction : null);
            result.put("map_ready_receipt_elapsed_realtime_ms", mapReady >= 0 ? mapReady : null);
            result.put("client_world_ready_receipt_elapsed_realtime_ms", worldReady >= 0 ? worldReady : null);
            result.put("service_receipt_to_map_ready_seconds", seconds(serviceReceipt, mapReady));
            result.put("ui_action_to_map_ready_seconds", seconds(uiAction, mapReady));
            result.put("service_receipt_to_client_world_ready_seconds", seconds(serviceReceipt, worldReady));
            result.put("ui_action_to_client_world_ready_seconds", seconds(uiAction, worldReady));
            result.put("map_ready_event", readyEvent == null ? null : new LinkedHashMap<Object, Object>(readyEvent));
            result.put("status", mapReady >= 0 ? "map_readiness_receipt_observed" : "map_readiness_receipt_not_observed");
            result.put("request_boundary", "first_onStartCommand_entry_before_action_validation");
            result.put("ready_boundary", "Android_receipt_after_existing_owned_completed_tick_and_DbServer_endpoint_status");
            result.put("timing_scope", "conservative_upper_bound_including_guest_event_delivery_delay");
            result.put("ui_action_is_physical_tap_timestamp", false);
            result.put("movement_readiness_measured", false);
            result.put("is_success_proof", false);
            result.put("physical_60_second_acceptance_validated", false);
            return result;
        }
    }

    /** Exact stage sequence selected from the APK's already verified asset pins. */
    static int clientInteractionStageIndex(Object stagesValue, Object verifiedPinsValue) {
        return clientInteractionStageIndex(stagesValue, verifiedPinsValue, "x86");
    }

    static int clientInteractionStageIndex(Object stagesValue, Object verifiedPinsValue, String architecture) {
        if (!(stagesValue instanceof List) || !(verifiedPinsValue instanceof Map)) return -1;
        if (!"x86".equals(architecture) && !"arm64".equals(architecture)) return -1;
        boolean arm64 = "arm64".equals(architecture);
        Map<?, ?> pins = object(verifiedPinsValue);
        if (arm64) {
            for (String name : new String[]{"armport-client.zip", "armport_client_package.py",
                    "armport_interactive.py", "client_stdio.py"}) {
                if (!assetPin(pins.get(name))) return -1;
            }
        }
        int visualInputs = 0;
        for (String name : new String[]{"client_visual_assets.py", "client_animation_package.py",
                "client-visual-assets.zip", "client-visual-manifest.json"}) {
            if (!pins.containsKey(name)) continue;
            if (!assetPin(pins.get(name))) return -1;
            visualInputs++;
        }
        if (visualInputs != 0 && visualInputs != 4) return -1;
        boolean visual = visualInputs == 4;
        if (visual && (!assetPin(pins.get("server-animations.pigg"))
                || !assetPin(pins.get("server-animation-manifest.json")))) return -1;
        int zoneInputs = 0;
        for (String name : new String[]{"zone_asset_package.py", "zones-world-supplement.zip",
                "zones-world-supplement-manifest.json", "zones-audio-supplement.zip",
                "zones-audio-supplement-manifest.json"}) {
            if (!pins.containsKey(name)) continue;
            if (!assetPin(pins.get(name))) return -1;
            zoneInputs++;
        }
        if (zoneInputs != 0 && zoneInputs != 5) return -1;
        boolean zones = zoneInputs == 5;
        // Complete zone resources extend the existing visual/animation contract.
        // A guest stage or flag cannot select this path without the APK's full pins.
        if (zones && !visual) return -1;
        String[] before = {"client_inputs", "client_private_data", "persistent_server_profile", "postgres_local_login",
                "presentation_display", "wine_initialization", "local_login_odbc", "local_dbserver_startup",
                "local_atlas_startup"};
        String[] after = {"win32_runtime_dll", "actual_client_startup", "actual_client_interaction"};
        List<?> stages = (List<?>) stagesValue;
        if (stages.size() != before.length + after.length + (visual ? 2 : 0) + (zones ? 2 : 0)
                + (arm64 ? 1 : 0)) return -1;
        int index = 0;
        for (String name : before) if (!passedStage(stages.get(index++), name)) return -1;
        if (visual && (!passedStage(stages.get(index++), "client_visual_assets")
                || !passedStage(stages.get(index++), "client_animation_pack"))) return -1;
        if (zones && (!passedStage(stages.get(index++), "client_all_zone_assets")
                || !passedStage(stages.get(index++), "client_all_zone_audio"))) return -1;
        if (arm64 && !passedStage(stages.get(index++), "armport_client_data")) return -1;
        for (String name : after) if (!passedStage(stages.get(index++), name)) return -1;
        return stages.size() - 1;
    }

    private static boolean assetPin(Object value) {
        Map<?, ?> pin = object(value);
        Object hash = pin.get("sha256");
        return positiveInteger(pin.get("bytes")) && hash instanceof String
                && ((String) hash).matches("[0-9a-f]{64}");
    }

    private static boolean passedStage(Object value, String name) {
        Map<?, ?> stage = object(value);
        return name.equals(stage.get("stage")) && "passed".equals(stage.get("status"));
    }

    static boolean clientWindowAccepted(Object value, Object clientPid) {
        return clientWindowAccepted(value, clientPid, 1, 1, false);
    }

    /** Map titles remain bound to this session's accepted initial/final maps. */
    static boolean clientWindowAccepted(Object value, Object clientPid, int initialMap,
            int currentMap, boolean monorailQualified) {
        return clientWindowAccepted(value, clientPid, initialMap, currentMap, monorailQualified, false);
    }

    /** With the game's own zone travel, any maps.db static zone (ClientZoning.staticZone). */
    static boolean clientWindowAccepted(Object value, Object clientPid, int initialMap,
            int currentMap, boolean monorailQualified, boolean stockTravel) {
        if (!windowMapSupported(initialMap, monorailQualified, stockTravel)
                || !windowMapSupported(currentMap, monorailQualified, stockTravel)) return false;
        Map<?, ?> window = object(value);
        Object title = window.get("title"), width = window.get("width"), height = window.get("height");
        if (!positiveInteger(clientPid) || ((Number) clientPid).longValue() >= (1L << 32)
                || !(title instanceof String) || ((String) title).length() > 1000
                || !yes(window.get("mapped")) || !integer(width) || !integer(height)
                || ((Number) width).longValue() < 320 || ((Number) height).longValue() < 240
                || ((Number) width).longValue() > Integer.MAX_VALUE
                || ((Number) height).longValue() > Integer.MAX_VALUE) return false;
        return windowTitle((String) title, ((Number) clientPid).longValue(), initialMap)
                || currentMap != initialMap && windowTitle((String) title,
                    ((Number) clientPid).longValue(), currentMap);
    }

    /** maps.db static zones (ids 1-999); the same bound as ClientZoning.staticZone. */
    static boolean staticZone(long map) {
        return map >= 1 && map <= 999;
    }

    /**
     * The game's own zone travel: the guest marks the character, its events and
     * its session budget with stock_travel, and then King's Row and every other
     * static zone are supported without the station monorail (Thor 0.13.56: the
     * King's Row arrival was rejected as monorail-only).
     */
    static boolean stockTravelMap(Map<?, ?> value) {
        return yes(value.get("stock_travel")) && integer(value.get("map_id"))
                && staticZone(((Number) value.get("map_id")).longValue());
    }

    private static boolean windowMapSupported(int map, boolean monorailQualified, boolean stockTravel) {
        return map == 1 || map == 101 || map == 5 && (monorailQualified || stockTravel)
                || stockTravel && staticZone(map);
    }

    private static boolean windowTitle(String title, long pid, int map) {
        // 14.0.14 (Thor 14.0.13): the game can put "*" after the PID (seen in the zones visited after a base
        // was edited). A session that passed and saved in King's Row was refused here for that one
        // character ("...City_01_02.txt  PID: 616*"). The guest's own title check already allows it.
        if (map != 1 && map != 101 && map != 5) {
            // Another static zone (game's own travel): its own zone folder and world name.
            return title.matches("City of Heroes[ \\t]+:[ \\t]+"
                + "(?:[A-Za-z0-9_]{1,40}[\\\\/][A-Za-z0-9_]{1,64}[\\\\/][A-Za-z0-9_]{1,64}\\.txt[ \\t]+)?PID:[ \\t]+"
                + pid + "\\*?");
        }
        String world = map == 5 ? "City_01_02" : "City_01_01";
        return title.matches("City of Heroes[ \\t]+:[ \\t]+"
                + "(?:City_Zones[\\\\/]" + world + "[\\\\/]" + world + "\\.txt[ \\t]+)?PID:[ \\t]+" + pid + "\\*?");
    }

    static boolean savedDestinationEvent(Object value, String session, boolean monorailQualified) {
        return savedDestinationEvent(value, session, monorailQualified, false);
    }

    /**
     * stockTravel: also another static zone. With dynamic_start no zone server
     * runs before Enter Game: the saved zone (Atlas Park included) is started by
     * the DbServer's own request then, so it has no port yet, and no other zone
     * is prepared first (owner, 2026-11-07).
     */
    static boolean savedDestinationEvent(Object value, String session, boolean monorailQualified,
            boolean stockTravel) {
        Map<?, ?> event = object(value);
        if (session == null || !session.matches("[0-9a-f]{32}")
                || !"saved_character_destination".equals(event.get("type"))
                || !session.equals(event.get("session_id")) || !positiveInteger(event.get("character_id"))
                || !positiveInteger(event.get("auth_id")) || ((Number) event.get("auth_id")).longValue() > 4294967295L
                || !characterName(event.get("name"))
                || !"COHLOCAL".equals(event.get("account")) || !yes(event.get("existing_character_verified"))
                || !yes(event.get("saved_location_verified")) || !Boolean.FALSE.equals(event.get("sql_game_mutations_performed"))) return false;
        return (number(event.get("map_id"), 1) && number(event.get("port"), 7001)
                    && "City_01_01".equals(event.get("world")))
                || (number(event.get("map_id"), 101) && number(event.get("port"), 7002)
                    && "City_01_01".equals(event.get("world")))
                || (monorailQualified && number(event.get("map_id"), 5) && number(event.get("port"), 7003)
                    && "City_01_02".equals(event.get("world")))
                || (stockTravel && yes(event.get("dynamic_start")) && event.containsKey("port")
                    && jsonNull(event.get("port")) && !event.containsKey("prepared_map_id")
                    && integer(event.get("map_id")) && staticZone(((Number) event.get("map_id")).longValue())
                    && event.get("world") instanceof String
                    && ((String) event.get("world")).matches("[A-Za-z0-9_]{1,64}"))
                || (stockTravel && event.get("map_id") instanceof Number
                    && staticZone(((Number) event.get("map_id")).longValue())
                    && !number(event.get("map_id"), 1) && !number(event.get("map_id"), 101)
                    && event.get("port") instanceof Number && ((Number) event.get("port")).longValue() >= 7003
                    && ((Number) event.get("port")).longValue() <= 7099
                    && event.get("world") instanceof String
                    && ((String) event.get("world")).matches("[A-Za-z0-9_]{1,64}"));
    }

    static boolean localLoginVerified(Object value, String session, long clientPid) {
        Map<?, ?> report = object(value), login = object(report.get("local_login"));
        return session != null && session.matches("[0-9a-f]{32}") && clientPid > 0
                && session.equals(login.get("session_id")) && number(login.get("client_pid"), clientPid)
                && "android-local-login".equals(login.get("profile"))
                && yes(login.get("local_login_verified")) && yes(login.get("character_list_sent"))
                && yes(login.get("local_account_verified")) && yes(login.get("character_list_response_sent"))
                && yes(login.get("database_preserved"));
    }

    static boolean characterConnectedEvent(Object value, String session, long clientPid) {
        return characterConnectedEvent(value,session,clientPid,false);
    }
    static boolean characterConnectedEvent(Object value, String session, long clientPid, boolean zoning) {
        Map<?, ?> event = object(value);
        return session != null && session.matches("[0-9a-f]{32}") && clientPid > 0
                && "character_connected".equals(event.get("type"))
                && session.equals(event.get("session_id")) && number(event.get("client_pid"), clientPid)
                && positiveInteger(event.get("character_id")) && characterName(event.get("name"))
                && "COHLOCAL".equals(event.get("account")) && supportedCharacterMap(event,zoning);
    }

    static boolean characterSavedEvent(Object value, String session, long clientPid) {
        Map<?, ?> event = object(value);
        return session != null && session.matches("[0-9a-f]{32}") && clientPid > 0
                && "character_saved".equals(event.get("type"))
                && session.equals(event.get("session_id")) && number(event.get("client_pid"), clientPid)
                && positiveInteger(event.get("character_id")) && characterName(event.get("name"))
                && yes(event.get("committed_sql_verified"));
    }

    static boolean characterCreationVerified(Object value, Object savedEvent, Object connectedEvent, String session, long clientPid) {
        return characterPersistenceVerified(value, savedEvent, connectedEvent, session, clientPid, "character_creation");
    }

    /**
     * stockTravel (the game's own travel, ARM64 client): the new character is
     * proved in the starting zone the game started for it (Atlas Park, Mercy
     * Island, Nova Praetoria or a tutorial), marked zoning/stock_travel.
     */
    static boolean characterCreationVerified(Object value, Object savedEvent, Object connectedEvent, String session,
            long clientPid, boolean stockTravel) {
        if (!stockTravel) return characterCreationVerified(value, savedEvent, connectedEvent, session, clientPid);
        Map<?, ?> creation = object(object(value).get("character_creation"));
        return characterPersistenceVerified(value, savedEvent, connectedEvent, session, clientPid, "character_creation", true)
                && stockTravelMap(creation) && stockTravelMap(object(connectedEvent))
                && number(creation.get("character_id"), 1);
    }

    private static boolean characterPersistenceVerified(Object value, Object savedEvent, Object connectedEvent, String session, long clientPid, String key) {
        return characterPersistenceVerified(value,savedEvent,connectedEvent,session,clientPid,key,false);
    }
    private static boolean supportedCharacterMap(Map<?,?> value, boolean zoning) {
        return number(value.get("map_id"),1) || (zoning && (number(value.get("map_id"),101)
                || number(value.get("map_id"),5) && yes(value.get("monorail_enabled"))
                || stockTravelMap(value))
                && yes(value.get("zoning_enabled")) && yes(value.get("connected_on_supported_map")));
    }
    private static boolean characterPersistenceVerified(Object value, Object savedEvent, Object connectedEvent, String session, long clientPid, String key, boolean zoning) {
        Map<?, ?> report = object(value), character = object(report.get(key)), event = object(savedEvent);
        return localLoginVerified(value, session, clientPid) && characterSavedEvent(savedEvent, session, clientPid)
                && characterConnectedEvent(connectedEvent, session, clientPid,zoning)
                && number(event.get("character_id"), ((Number) object(connectedEvent).get("character_id")).longValue())
                && yes(character.get("verified")) && session.equals(character.get("session_id"))
                && number(character.get("client_pid"), clientPid) && positiveInteger(character.get("character_id"))
                && number(character.get("character_id"), ((Number) event.get("character_id")).longValue())
                && characterName(character.get("name")) && "COHLOCAL".equals(character.get("account"))
                && character.get("name").equals(event.get("name")) && character.get("name").equals(object(connectedEvent).get("name"))
                && positiveInteger(character.get("auth_id"))
                && number(object(report.get("local_login")).get("auth_id"), ((Number) character.get("auth_id")).longValue())
                && yes(character.get("connected_on_atlas")) && supportedCharacterMap(character,zoning)
                && (!zoning || (yes(event.get("zoning_enabled")) && number(event.get("map_id"),((Number)character.get("map_id")).longValue())))
                && yes(character.get("committed_sql_verified")) && yes(character.get("requested_logout_observed"))
                && yes(character.get("logout_timer_observed"))
                && yes(character.get("disconnected_before_sql")) && Boolean.FALSE.equals(character.get("forced_stop_before_save"));
    }

    static boolean characterCreationAccepted(Object value, Object savedEvent, Object connectedEvent,
                                               List<?> samples, String session, long clientPid,
                                               long started, long ended, long savedObserved,
                                               long windowEnded, long frameWatermark) {
        return characterCreationAccepted(value, savedEvent, connectedEvent, samples, session, clientPid,
                started, ended, savedObserved, windowEnded, frameWatermark, false);
    }

    static boolean characterCreationAccepted(Object value, Object savedEvent, Object connectedEvent,
                                               List<?> samples, String session, long clientPid,
                                               long started, long ended, long savedObserved,
                                               long windowEnded, long frameWatermark, boolean stockTravel) {
        return characterCreationVerified(value, savedEvent, connectedEvent, session, clientPid, stockTravel)
                && surfaceAccepted(samples, session, started, ended, savedObserved, windowEnded, frameWatermark);
    }

    static boolean characterReopenConnectedEvent(Object value, String session, long clientPid) {
        return characterReopenConnectedEvent(value,session,clientPid,false);
    }
    static boolean characterReopenConnectedEvent(Object value, String session, long clientPid, boolean zoning) {
        Map<?, ?> event = object(value);
        // 0.13.87: any hero of the account; the one that connected is the one read before login.
        return characterConnectedEvent(value, session, clientPid,zoning)
                && sameHero(event.get("baseline_character_id"), event.get("character_id"))
                && yes(event.get("reopen_verified")) && yes(event.get("existing_character_verified"));
    }
    /** 14.0.16: the connection record after a verified hero switch, or null when the switch is not acceptable.
     *
     * The guest announces one switch (hero_switch_verified) after it has read the hero left behind and
     * the hero that entered: this session, this client, this account, the hero of the kept connection
     * as the one left, another hero as the one entered, the next switch number. A saved hero's baseline
     * is the guest's own (it must name that hero; the old baseline is never copied over); a hero of a
     * session that began in the creator keeps the creation form. The result must itself be an
     * acceptable connection. */
    static Map<String, Object> switchedConnection(Object connectedValue, Object switchValue, String session, long clientPid) {
        Map<?, ?> connected = object(connectedValue), event = object(switchValue);
        if (session == null || !session.matches("[0-9a-f]{32}") || clientPid <= 0
                || !"character_connected".equals(connected.get("type")) || !session.equals(connected.get("session_id"))
                || !number(connected.get("client_pid"), clientPid) || !positiveInteger(connected.get("character_id"))
                || !"hero_switch_verified".equals(event.get("type")) || !number(event.get("format"), 1)
                || !session.equals(event.get("session_id")) || !number(event.get("client_pid"), clientPid)
                || !"COHLOCAL".equals(event.get("account")) || !characterName(event.get("name"))
                || !positiveInteger(event.get("character_id")) || !positiveInteger(event.get("from_character_id"))
                || !positiveInteger(event.get("map_id")) || !positiveInteger(event.get("switches"))
                || !(event.get("created_in_session") instanceof Boolean)) return null;
        long id = ((Number) event.get("character_id")).longValue(), left = ((Number) event.get("from_character_id")).longValue();
        long previous = connected.get("hero_switches") == null ? 0 : positiveInteger(connected.get("hero_switches"))
                ? ((Number) connected.get("hero_switches")).longValue() : -1;
        if (id == left || left != ((Number) connected.get("character_id")).longValue()
                || previous < 0 || ((Number) event.get("switches")).longValue() != previous + 1) return null;
        boolean created = yes(event.get("created_in_session"));
        if (!created && !sameHero(event.get("baseline_character_id"), event.get("character_id"))) return null;
        Map<String, Object> result = new java.util.LinkedHashMap<>();
        for (Map.Entry<?, ?> entry : connected.entrySet()) result.put(String.valueOf(entry.getKey()), entry.getValue());
        result.put("character_id", event.get("character_id")); result.put("name", event.get("name"));
        result.put("map_id", event.get("map_id"));
        if (event.get("map_name") instanceof String) result.put("map_name", event.get("map_name"));
        result.put("hero_switches", event.get("switches")); result.put("switched_from_character_id", event.get("from_character_id"));
        if (event.get("entry_utc_ms") instanceof Number) result.put("switch_entry_utc_ms", event.get("entry_utc_ms"));
        for (String name : new String[]{"baseline_character_id", "reopen_verified", "existing_character_verified",
                "preserved_existing_identity", "created_in_session"}) result.remove(name);
        if (created) result.put("created_in_session", true);
        else {
            result.put("baseline_character_id", event.get("baseline_character_id")); result.put("reopen_verified", true);
            result.put("existing_character_verified", true); result.put("preserved_existing_identity", true);
        }
        return (created ? heroCreatedConnectedEvent(result, session, clientPid)
                : characterReopenConnectedEvent(result, session, clientPid, true)) ? result : null;
    }
    /** Two fields that must name the same hero (a positive container ID). */
    private static boolean sameHero(Object first, Object second) {
        return positiveInteger(first) && positiveInteger(second)
                && ((Number) first).longValue() == ((Number) second).longValue();
    }

    /** 0.13.87: a hero made in the game's character list during Play. The guest proves it as a
     *  creation (the new row, its committed rows, every saved hero unchanged) and marks every
     *  record of it created_in_session; nothing of a reopen is claimed for it. */
    static boolean heroCreatedConnectedEvent(Object value, String session, long clientPid) {
        Map<?, ?> event = object(value);
        return characterConnectedEvent(value, session, clientPid, true) && yes(event.get("created_in_session"))
                && stockTravelMap(event) && event.get("reopen_verified") == null
                && event.get("baseline_character_id") == null;
    }
    static boolean heroCreatedVerified(Object value, Object savedEvent, Object connectedEvent, String session, long clientPid) {
        Map<?, ?> proof = object(object(value).get("character_reopen"));
        return characterPersistenceVerified(value, savedEvent, connectedEvent, session, clientPid, "character_reopen", true)
                && heroCreatedConnectedEvent(connectedEvent, session, clientPid)
                && yes(proof.get("created_in_session")) && stockTravelMap(proof)
                && yes(object(savedEvent).get("created_in_session"))
                && proof.get("before_character_id") == null && proof.get("baseline_character_id") == null;
    }
    static boolean heroCreatedAccepted(Object value, Object savedEvent, Object connectedEvent, List<?> samples,
            String session, long clientPid, long started, long ended, long savedObserved, long windowEnded,
            long frameWatermark) {
        return heroCreatedVerified(value, savedEvent, connectedEvent, session, clientPid)
                && surfaceAccepted(samples, session, started, ended, savedObserved, windowEnded, frameWatermark);
    }

    static boolean characterRelocatedEvent(Object value, String session, long clientPid) {
        Map<?, ?> event = object(value);
        return session != null && session.matches("[0-9a-f]{32}") && clientPid > 0
                && "character_relocated".equals(event.get("type"))
                && session.equals(event.get("session_id")) && number(event.get("client_pid"), clientPid)
                && positiveInteger(event.get("character_id")) && characterName(event.get("name"))
                && "COHLOCAL".equals(event.get("account")) && number(event.get("map_id"), 1)
                && yes(event.get("recovery_requested")) && yes(event.get("recovery_verified"))
                && yes(event.get("ordinary_stuck_observed")) && yes(event.get("on_atlas_safe_position"))
                && yes(event.get("stable_ground_verified"));
    }

    static boolean characterReopenVerified(Object value, Object savedEvent, Object connectedEvent,
                                           String session, long clientPid) {
        return characterReopenVerified(value,savedEvent,connectedEvent,session,clientPid,false);
    }
    static boolean characterReopenVerified(Object value, Object savedEvent, Object connectedEvent, String session, long clientPid, boolean zoning) {
        Map<?, ?> reopen = object(object(value).get("character_reopen"));
        return characterPersistenceVerified(value, savedEvent, connectedEvent, session, clientPid, "character_reopen",zoning)
                && characterReopenConnectedEvent(connectedEvent, session, clientPid,zoning)
                && yes(reopen.get("reopen_verified")) && yes(reopen.get("existing_character_verified"))
                && yes(reopen.get("preserved_existing_identity")) && yes(reopen.get("native_client_ready_observed"))
                && yes(reopen.get("powers_preserved")) && yes(reopen.get("costume_preserved"))
                && yes(reopen.get("selected_rows_preserved")) && yes(reopen.get("committed_native_position_verified"))
                && optionalRecoveryVerified(reopen)
                && sameHero(reopen.get("before_character_id"), reopen.get("character_id"))
                && sameHero(reopen.get("baseline_character_id"), reopen.get("character_id"));
    }

    private static boolean optionalRecoveryVerified(Map<?, ?> reopen) {
        if (Boolean.FALSE.equals(reopen.get("recovery_requested")))
            return Boolean.FALSE.equals(reopen.get("recovery_verified"))
                    && Boolean.FALSE.equals(reopen.get("ordinary_stuck_observed"))
                    && Boolean.FALSE.equals(reopen.get("on_atlas_safe_position"))
                    && Boolean.FALSE.equals(reopen.get("stable_ground_verified"))
                    && Boolean.FALSE.equals(reopen.get("committed_safe_position_verified"));
        return yes(reopen.get("recovery_requested")) && yes(reopen.get("recovery_verified"))
                && yes(reopen.get("ordinary_stuck_observed")) && yes(reopen.get("on_atlas_safe_position"))
                && yes(reopen.get("stable_ground_verified")) && yes(reopen.get("committed_safe_position_verified"));
    }

    static boolean characterReopenAccepted(Object value, Object savedEvent, Object connectedEvent,
                                           Object relocatedEvent, List<?> connectedSamples, List<?> relocationSamples, List<?> savedSamples, String session, long clientPid,
                                           long started, long ended, long connectedObserved, long connectedFrameWatermark,
                                           long relocatedObserved, long relocatedFrameWatermark,
                                           long savedObserved, long windowEnded, long savedFrameWatermark) {
        return characterReopenAccepted(value,savedEvent,connectedEvent,relocatedEvent,connectedSamples,relocationSamples,savedSamples,session,clientPid,started,ended,connectedObserved,connectedFrameWatermark,relocatedObserved,relocatedFrameWatermark,savedObserved,windowEnded,savedFrameWatermark,false);
    }
    static boolean characterReopenAccepted(Object value, Object savedEvent, Object connectedEvent,
            Object relocatedEvent, List<?> connectedSamples, List<?> relocationSamples, List<?> savedSamples, String session, long clientPid,
            long started, long ended, long connectedObserved, long connectedFrameWatermark,
            long relocatedObserved, long relocatedFrameWatermark, long savedObserved, long windowEnded, long savedFrameWatermark, boolean zoning) {
        if (!characterReopenVerified(value, savedEvent, connectedEvent, session, clientPid,zoning)
                || connectedObserved < started || savedObserved < connectedObserved
                || !surfaceAccepted(savedSamples, session, started, ended, savedObserved, windowEnded, savedFrameWatermark)) return false;
        boolean requested = yes(object(object(value).get("character_reopen")).get("recovery_requested"));
        if (!requested)
            return surfaceAccepted(connectedSamples, session, started, ended, connectedObserved,
                    savedObserved, connectedFrameWatermark);
        return characterRelocatedEvent(relocatedEvent, session, clientPid)
                && sameHero(object(relocatedEvent).get("character_id"), object(connectedEvent).get("character_id"))
                && relocatedObserved >= connectedObserved && savedObserved >= relocatedObserved
                && surfaceAccepted(connectedSamples, session, started, ended, connectedObserved, relocatedObserved, connectedFrameWatermark)
                && surfaceAccepted(relocationSamples, session, started, ended, relocatedObserved, savedObserved, relocatedFrameWatermark);
    }

    static boolean interactionCompleted(Object value) {
        Map<?, ?> report = object(value);
        Object reason = report.get("interaction_completion_reason");
        return yes(report.get("interaction_session_completed"))
                && Boolean.FALSE.equals(report.get("input_effect_verified"))
                && ("finish_requested".equals(reason) || "interaction_timeout".equals(reason));
    }

    /** Stage policy follows the app-selected operation, not a guest-selected shortcut.
     * Session, budget, Finish-request and save proofs are checked separately. */
    static boolean clientInteractionPolicyAccepted(Object value, boolean manual) {
        Map<?, ?> stage = object(value);
        return passedStage(value, "actual_client_interaction")
                && Boolean.valueOf(!manual).equals(stage.get("bounded_live_observation"))
                && Boolean.valueOf(manual).equals(stage.get("user_controlled_observation"))
                && interactionCompleted(value)
                && (!manual || "finish_requested".equals(stage.get("interaction_completion_reason")));
    }

    /** Observation belongs to the accepted owned session, including explicit manual policy. */
    static boolean clientObservationAccepted(Object value, List<?> acceptedBudgets, String session,
            long clientPid, long windowStarted, long windowEnded, long budgetDeadline,
            long launcherStarted, long operationStarted) {
        return clientObservationAccepted(value,acceptedBudgets,session,clientPid,windowStarted,windowEnded,budgetDeadline,launcherStarted,operationStarted,false);
    }
    static boolean clientObservationAccepted(Object value, List<?> acceptedBudgets, String session, long clientPid,
            long windowStarted, long windowEnded, long budgetDeadline, long launcherStarted, long operationStarted, boolean zoning) {
        Map<?, ?> report = object(value);
        Object seconds = report.get("observation_seconds");
        if (!(seconds instanceof Number)) return false;
        double observed = ((Number) seconds).doubleValue();
        boolean manual = yes(report.get("manual_session"));
        if (!Double.isFinite(observed) || observed < (manual ? 0 : 30)) return false;
        if (manual && (acceptedBudgets == null || acceptedBudgets.isEmpty()
                || !"finish_requested".equals(report.get("interaction_completion_reason")))) return false;
        if (acceptedBudgets == null || acceptedBudgets.isEmpty()) return observed <= 1210;
        Object rows = report.get("character_session_budgets");
        if (!(rows instanceof List) || ((List<?>) rows).size() != acceptedBudgets.size()
                || acceptedBudgets.size() > 2 || !number(report.get("interaction_timeout_seconds"), manual ? 0 : 1200)
                || session == null || !session.matches("[0-9a-f]{32}") || clientPid <= 0
                || operationStarted < 0 || launcherStarted < operationStarted || windowStarted < launcherStarted
                || windowEnded < windowStarted || (!manual && budgetDeadline <= windowStarted)
                || budgetDeadline - operationStarted > 5400000 || budgetDeadline - launcherStarted > 2100000
                || !manual && windowEnded - budgetDeadline > 10000
                || !manual && observed > (budgetDeadline - windowStarted) / 1000.0 + 10
                || observed > (windowEnded - windowStarted) / 1000.0 + 10) return false;
        // These events were accepted by ClientSessionBudget.apply during this
        // operation, after the current character-connected/relocated event.
        // A guest report alone cannot extend the old menu observation bound.
        String[] integers = {"format", "client_pid", "character_id", "map_id", "revision",
                "generated_utc_ms", "deadline_utc_ms", "save_request_deadline_utc_ms", "movement_deadline_utc_ms"};
        for (int i = 0; i < acceptedBudgets.size(); i++) {
            Map<?, ?> accepted = object(acceptedBudgets.get(i)), row = object(((List<?>) rows).get(i));
            if (!"character_session_budget".equals(accepted.get("type"))
                    || !session.equals(row.get("session_id")) || !number(row.get("client_pid"), clientPid)
                    || !number(row.get("format"), 1) || !positiveInteger(row.get("character_id"))
                    || !(number(row.get("map_id"), 1) || zoning && (number(row.get("map_id"),101)
                        || number(row.get("map_id"),5) && yes(row.get("monorail_enabled")) && yes(accepted.get("monorail_enabled"))
                        || stockTravelMap(row) && yes(accepted.get("stock_travel")))
                        && yes(row.get("zoning_enabled")) && yes(accepted.get("zoning_enabled"))) || !number(row.get("revision"), i + 1)
                    || !characterName(row.get("name")) || !"COHLOCAL".equals(row.get("account"))
                    || !(i == 0 ? "connected" : "grounded").equals(row.get("phase"))) return false;
            if (manual != yes(row.get("manual_session")) || manual != yes(accepted.get("manual_session"))
                    || manual && (!number(row.get("deadline_utc_ms"), 0)
                        || !number(row.get("save_request_deadline_utc_ms"), 0)
                        || !number(row.get("movement_deadline_utc_ms"), 0) || budgetDeadline != 0)) return false;
            for (String name : integers) {
                Object reported = row.get(name), approved = accepted.get(name);
                if (!(reported instanceof Integer || reported instanceof Long)
                        || !(approved instanceof Integer || approved instanceof Long)
                        || ((Number) reported).longValue() != ((Number) approved).longValue()) return false;
            }
            for (String name : new String[]{"session_id", "name", "account", "phase"})
                if (!row.get(name).equals(accepted.get(name))) return false;
            for (String name : new String[]{"native_client_ready_observed", "reopen_verified"})
                if (!yes(row.get(name)) || !yes(accepted.get(name))) return false;
            if (i == 1)
                for (String name : new String[]{"ordinary_stuck_observed", "stable_ground_verified",
                        "recovery_requested", "recovery_verified"})
                    if (!yes(row.get(name)) || !yes(accepted.get(name))) return false;
        }
        return true;
    }

    /** 0.13.88: the observation of a Play session whose hero was made in the character list.
     *  Such a session is the user's own (manual, ended by Finish) and has no session budget: the
     *  guest proves the hero as a creation and sends no budget for it. 0.13.87 judged it by the
     *  reopen rule, which wants a budget, and called a proved save "client evidence did not match"
     *  (Thor export 20261126-160620). */
    static boolean createdHeroObservationAccepted(Object value, List<?> acceptedBudgets) {
        Map<?, ?> report = object(value);
        Object seconds = report.get("observation_seconds"), rows = report.get("character_session_budgets");
        return seconds instanceof Number && Double.isFinite(((Number) seconds).doubleValue())
                && ((Number) seconds).doubleValue() >= 0 && yes(report.get("manual_session"))
                && "finish_requested".equals(report.get("interaction_completion_reason"))
                && number(report.get("interaction_timeout_seconds"), 0)
                && (acceptedBudgets == null || acceptedBudgets.isEmpty())
                && (jsonNull(rows) || rows instanceof List && ((List<?>) rows).isEmpty());
    }

    static boolean cleanupSafe(Object value) {
        Map<?, ?> report = object(value), execution = object(report.get("cleanup_execution"));
        Object children = report.get("processes");
        if (!yes(report.get("cleanup_complete")) || !(children instanceof List)
                || !(execution.get("diagnostic_initialized") instanceof Boolean)
                || !(execution.get("wine_started") instanceof Boolean)
                || !number(execution.get("owned_child_count"), ((List<?>) children).size())) return false;
        for (Object item : (List<?>) children) {
            Map<?, ?> process = object(item);
            if (!integer(process.get("exit_code")) || !yes(process.get("input_closed"))
                    || !yes(process.get("output_capture_closed"))) return false;
        }
        if (Boolean.FALSE.equals(execution.get("diagnostic_initialized")))
            return ((List<?>) children).isEmpty() && Boolean.FALSE.equals(execution.get("wine_started"));
        if (!yes(object(report.get("cleanup")).get("owned_processes_reaped"))) return false;
        if (yes(report.get("postgres_started")) && !yes(object(report.get("cleanup")).get("postgres_graceful"))) return false;
        if (yes(execution.get("wine_started"))) {
            Map<?, ?> owned = object(report.get("wine_process_cleanup"));
            return yes(object(report.get("cleanup")).get("wine_prefix_stopped"))
                    && yes(owned.get("complete")) && number(owned.get("remaining"), 0)
                    && number(owned.get("inspection_failures"), 0);
        }
        return true;
    }

    static boolean surfaceAccepted(List<?> samples, String session, long started, long ended,
                                   long windowObserved, long windowEnded, long frameWatermark) {
        if (session == null || !session.matches("[0-9a-f]{32}") || started < 0 || ended < started
                || windowObserved < started || windowObserved > ended || windowEnded < windowObserved
                || windowEnded > ended || frameWatermark < 0) return false;
        Set<Long> times = new HashSet<>();
        long first = Long.MAX_VALUE, last = Long.MIN_VALUE;
        for (Object item : samples) {
            Map<?, ?> sample = object(item);
            Object captured = sample.get("captured_elapsed_ms"), sequence = sample.get("sequence");
            Object hash = sample.get("png_sha256");
            if (!session.equals(sample.get("session_id")) || !yes(sample.get("pixel_copy_success"))
                    || !yes(sample.get("non_uniform")) || !yes(sample.get("png_verified"))
                    || !integer(captured) || !integer(sequence) || ((Number) sequence).longValue() <= frameWatermark
                    || !(hash instanceof String) || !((String) hash).matches("[0-9a-f]{64}")
                    || !frameSize(sample.get("source_width"), sample.get("source_height"))) continue;
            long time = ((Number) captured).longValue();
            // A static client menu may legitimately produce the same frame/hash repeatedly.
            // Each capture must use pixels received after the client-startup event watermark.
            if (time < windowObserved || time > windowEnded || !times.add(time)) continue;
            first = Math.min(first, time); last = Math.max(last, time);
        }
        return times.size() >= 3 && last - first >= 2000;
    }

    static boolean taskIdentity(Object value) {
        Map<?, ?> task = object(value);
        Object name = task.get("name"), context = task.get("context"), subhandle = task.get("subhandle");
        return name instanceof String && ((String) name).matches("[ -~]{1,256}")
                && integer(context) && ((Number) context).longValue() != 0
                && ((Number) context).longValue() >= Integer.MIN_VALUE && ((Number) context).longValue() <= Integer.MAX_VALUE
                && integer(subhandle) && ((Number) subhandle).longValue() >= 0
                && ((Number) subhandle).longValue() <= Integer.MAX_VALUE && number(task.get("task_index"), 0);
    }

    static boolean sameTaskIdentity(Object first, Object second) {
        Map<?, ?> a = object(first), b = object(second);
        return taskIdentity(a) && taskIdentity(b) && a.get("name").equals(b.get("name"))
                && number(b.get("context"), ((Number) a.get("context")).longValue())
                && number(b.get("subhandle"), ((Number) a.get("subhandle")).longValue());
    }

    static boolean taskEvent(Object value, String type, String session, long clientPid) {
        Map<?, ?> event = object(value);
        return ("character_task_accepted".equals(type) || "character_task_completed".equals(type))
                && session != null && session.matches("[0-9a-f]{32}") && clientPid > 0 && clientPid <= 4294967295L
                && type.equals(event.get("type")) && session.equals(event.get("session_id"))
                && number(event.get("client_pid"), clientPid) && number(event.get("character_id"), 1)
                && number(event.get("active_task_count"), 1)
                && yes(event.get("native_task_verified")) && yes(event.get("sql_task_verified"))
                && positiveInteger(event.get("observed_utc_ms")) && taskIdentity(event.get("task"));
    }

    static boolean taskSaveReady(Object accepted, Object completed, int acceptedViews, int completedViews,
                                 String session, long clientPid) {
        return acceptedViews == 3 && completedViews == 3
                && taskEvent(accepted, "character_task_accepted", session, clientPid)
                && taskEvent(completed, "character_task_completed", session, clientPid)
                && sameTaskIdentity(object(accepted).get("task"), object(completed).get("task"));
    }

    private static Map<?, ?> object(Object value) {
        return value instanceof Map ? (Map<?, ?>) value : Collections.emptyMap();
    }
    private static boolean yes(Object value) { return Boolean.TRUE.equals(value); }
    /**
     * Any player name the game accepts (validate_name.c: ASCII, 3-20 characters, no outer or
     * double spaces). 0.13.62 (owner, 2026-11-08): the character need not be named THORHERO;
     * the guest binds the one local character (ID 1 of COHLOCAL) to its SQL name.
     */
    static boolean characterName(Object value) {
        if (!(value instanceof String)) return false;
        String name = (String) value;
        return name.matches("[\\x20-\\x7e]{3,20}") && name.equals(name.trim()) && !name.contains("  ");
    }
    /** Java null, or org.json's JSONObject.NULL (which equals null). */
    private static boolean jsonNull(Object value) { return value == null || value.equals(null); }
    private static boolean integer(Object value) {
        return value instanceof Number && Double.isFinite(((Number) value).doubleValue())
                && ((Number) value).doubleValue() == ((Number) value).longValue();
    }
    private static boolean positiveInteger(Object value) {
        return integer(value) && ((Number) value).longValue() > 0;
    }
    /** 14.0.1: a capture's source is the game's screen at any size the app shows (it was 800x600 only). */
    private static boolean frameSize(Object width, Object height) {
        return integer(width) && integer(height)
                && ((Number) width).longValue() >= 320 && ((Number) height).longValue() >= 200
                && ((Number) width).longValue() <= 1920 && ((Number) height).longValue() <= 1200;   // ClientInput.frameSize
    }
    private static boolean number(Object value, long expected) {
        return integer(value) && ((Number) value).longValue() == expected;
    }
    private ClientAcceptance() {}
}
