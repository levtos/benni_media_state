"""Pure-logic-Tests für den Context-Carve (Phase 3, FLEET-30).

Deckt die Board-Vorgaben ab:
- B2-Gate FINAL: PC-Gaming nur über die Titel-Ebene (ETM-Raw ≠ "No Game");
  Enum wählt nur den Sound-Mode-Subcontext (Enum 0 = gültiges Spiel).
- R6: PS5 an ohne Spiel (Menü/Pending) → gaming_default; Titel fällt WÄHREND
  der Session weg → letzter Subcontext sticky, außer im ausdrücklichen Menü.
- FLEET-31: Quiet ist vom Szenario entkoppelt (kein CTX_PRIVATE mehr durch
  Quiet); private_time hat eigene ODER-Trigger (Stash/TC-Stash/manuell).
- Basis-Szenarien (TV/ATV/Rollback/audio_only) wie Toolbox.
"""
from __future__ import annotations

import bms_const as C
import bms_logic as L
import pytest


def _inp(**kw):
    return L.Inputs(**kw)


# ----------------------------------------------------------------- Basis


def test_idle_default():
    d = L.decide(_inp())
    assert d.context == C.CTX_IDLE
    assert d.subcontext == C.SUB_NONE
    assert d.entertainment_active is False


def test_tv_alone():
    d = L.decide(_inp(tv_active=True))
    assert d.context == C.CTX_TV
    assert d.subcontext == C.SUB_TV_DEFAULT
    assert d.device == C.DEV_TV
    assert d.entertainment_active is True


def test_tv_watt_fallback_below_fifty_is_standby():
    assert L.tv_watt_active(49.0) is False


def test_tv_watt_fallback_over_fifty_is_active():
    assert L.tv_watt_active(82.0) is True


def test_tv_start_on_off_on_requires_a_fresh_stabilization_window():
    active, started = L.stabilize_tv_start(True, None, 100.0)
    assert active is False
    assert started == 100.0

    active, started = L.stabilize_tv_start(True, started, 105.0)
    assert active is False
    assert started == 100.0

    active, started = L.stabilize_tv_start(False, started, 106.0)
    assert active is False
    assert started is None

    active, started = L.stabilize_tv_start(True, started, 107.0)
    assert active is False
    assert started == 107.0

    active, _ = L.stabilize_tv_start(True, started, 127.0)
    assert active is True


def test_confirmed_appletv_input_releases_the_tv_and_keeps_the_window_start():
    assert L.stabilize_tv_start(True, None, 100.0, appletv_confirmed=True) == (True, 100.0)
    assert L.stabilize_tv_start(True, 100.0, 105.0, appletv_confirmed=True) == (True, 100.0)
    assert L.stabilize_tv_start(True, 100.0, 106.0) == (False, 100.0)
    assert L.stabilize_tv_start(False, 100.0, 107.0, appletv_confirmed=True) == (False, None)


def test_appletv_start_during_tv_stabilization_wins():
    tv_active, _ = L.stabilize_tv_start(True, None, 0.0)
    d = L.decide(_inp(tv_active=tv_active, atv_state="playing", atv_app_id="com.netflix.Netflix"))
    assert d.context == C.CTX_STREAMING


def test_ps5_start_during_tv_stabilization_wins():
    tv_active, _ = L.stabilize_tv_start(True, None, 0.0)
    d = L.decide(_inp(tv_active=tv_active, ps5_on=True, ps5_raw="Helldivers 2"))
    assert d.context == C.CTX_GAMING


def test_tv_off_during_stabilization_never_confirms_tv():
    tv_active, started = L.stabilize_tv_start(True, None, 0.0)
    assert tv_active is False
    tv_active, started = L.stabilize_tv_start(False, started, 5.0)
    assert tv_active is False and started is None
    assert L.decide(_inp(tv_active=tv_active)).context == C.CTX_IDLE


def test_confirmed_streaming_and_gaming_are_not_overridden_by_tv_flap():
    streaming = L.decide(
        _inp(tv_active=False, atv_state="playing", atv_app_id="com.netflix.Netflix")
    )
    streaming_flap = L.decide(
        _inp(tv_active=True, atv_state="playing", atv_app_id="com.netflix.Netflix")
    )
    assert streaming.context == C.CTX_STREAMING
    assert streaming_flap.context == C.CTX_STREAMING

    gaming = L.decide(_inp(tv_active=False, ps5_on=True, ps5_raw="Helldivers 2"))
    gaming_flap = L.decide(_inp(tv_active=True, ps5_on=True, ps5_raw="Helldivers 2"))
    assert gaming.context == C.CTX_GAMING
    assert gaming_flap.context == C.CTX_GAMING


def test_ps5_device_priority_beats_tv_device_priority():
    d = L.decide(_inp(tv_active=True, ps5_on=True, ps5_raw="Helldivers 2"))
    assert d.context == C.CTX_GAMING
    assert d.device == C.DEV_PS5


def test_appletv_unknown_or_unavailable_never_becomes_streaming():
    for state in ("unknown", "unavailable", None):
        d = L.decide(_inp(atv_state=state, atv_app_id="com.netflix.Netflix"))
        assert d.context == C.CTX_IDLE


def test_native_appletv_source_is_authoritative_over_master_fallback():
    assert L.select_appletv_source(
        True, None, None, True, "playing", "com.netflix.Netflix"
    ) == (None, None)
    assert L.select_appletv_source(
        False, None, None, True, "playing", "com.netflix.Netflix"
    ) == ("playing", "com.netflix.Netflix")


def test_appletv_idle_and_paused_hold_confirmed_foreground_without_music():
    for state in ("idle", "paused"):
        inp = _inp(atv_state=state, atv_app_id="com.netflix.Netflix", foreground=C.DEV_APPLETV, streaming_confirmed=True)
        d = L.decide(inp)
        assert d.context == C.CTX_STREAMING
        assert d.entertainment_active is True
        assert L.derive_activity_context(d, inp).state == C.ACTX_ENTERTAINMENT


def test_tv_source_ard():
    d = L.decide(_inp(tv_active=True, tv_source="ARD"))
    assert d.subcontext == C.SUB_TV_ARD


def test_appletv_netflix():
    d = L.decide(_inp(atv_state="playing", atv_app_id="com.netflix.Netflix"))
    assert d.context == C.CTX_STREAMING
    assert d.subcontext == C.SUB_STR_NETFLIX
    assert d.device == C.DEV_APPLETV


def test_appletv_idle_does_not_beat_grind():
    for state in ("idle", "paused"):
        d = L.decide(_inp(
            atv_state=state, atv_app_id="com.netflix.Netflix",
            ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1,
        ))
        assert d.context == C.CTX_GAMING
        assert d.subcontext == C.SUB_GAME_GRIND
        assert d.device == C.DEV_PS5


def test_appletv_playing_beats_grind():
    d = L.decide(_inp(
        atv_state="playing", atv_app_id="com.netflix.Netflix",
        ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1,
    ))
    assert d.context == C.CTX_STREAMING
    assert d.subcontext == C.SUB_STR_NETFLIX
    assert d.device == C.DEV_APPLETV
    assert "streaming_over_grind:com.netflix.Netflix" in d.active_reasons


def test_grind_resumes_after_appletv_playback_ends():
    playing = L.decide(_inp(
        atv_state="playing", atv_app_id="com.netflix.Netflix",
        ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1,
    ))
    ended = L.decide(_inp(
        atv_state="idle", atv_app_id="com.netflix.Netflix",
        ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1,
    ), sticky_gaming_sub=playing.subcontext)
    assert ended.context == C.CTX_GAMING
    assert ended.subcontext == C.SUB_GAME_GRIND


def test_appletv_unknown_app_defaults():
    d = L.decide(_inp(atv_state="playing", atv_app_id="com.example.foo"))
    assert d.subcontext == C.SUB_STR_DEFAULT


def test_appletv_system_app_rollback():
    d = L.decide(
        _inp(atv_state="playing", atv_app_id="com.apple.TVSettings", tv_active=True),
        pre_atv=(C.CTX_TV, C.SUB_TV_ARD),
    )
    assert d.context == C.CTX_TV
    assert d.subcontext == C.SUB_TV_ARD
    assert "atv_system_app_rollback" in d.active_reasons


def test_audio_only_stays_idle_not_streaming():
    # Reines Audio (HomePods-Musik) ist KEIN Screen-Szenario → idle, NICHT
    # streaming. Sonst kippt der Lichtkontext (light_policy) faelschlich auf
    # Cinema. Gerät wird trotzdem erkannt; Owner/Volume macht media_policy.
    d = L.decide(_inp(homepods_playing=True))
    assert d.context == C.CTX_IDLE
    assert d.entertainment_active is False
    assert d.device == C.DEV_HOMEPODS
    assert "audio_only_idle" in d.active_reasons


# ----------------------------------------------------------- B2-Gate (PC)


def test_pc_plug_alone_is_not_gaming():
    # Der B2-Bug: Plug-Wattage allein darf KEIN Gaming auslösen.
    d = L.decide(_inp(pc_active=True))
    assert d.context == C.CTX_IDLE


def test_master_is_active_true_beats_unknown_headline_for_private_time():
    pc_active = L.activity_from_contract("unknown", True)
    d = L.decide(
        _inp(
            pc_active=pc_active,
            stash_streams=1,
            denon_active=True,
        )
    )

    assert d.context == C.CTX_PRIVATE
    assert d.private_time_active is True
    assert d.private_source == "auto"
    assert d.private_blocked_reason is None


def test_master_is_active_false_beats_unknown_headline():
    assert L.activity_from_contract("unknown", False) is False


def test_foreign_bool_source_without_is_active_keeps_state_fallback():
    assert L.activity_from_contract("on") is True
    assert L.activity_from_contract("off") is False
    assert L.activity_from_contract("unknown") is False


def test_pc_no_game_raw_is_not_gaming():
    # Live verifiziert: pc_raw="No Game" bei pc_enum=0 → kein Spiel.
    d = L.decide(_inp(pc_active=True, pc_raw="No Game", pc_enum=0))
    assert d.context == C.CTX_IDLE


def test_pc_idle_raw_is_not_gaming():
    # Regression (title_classifier v2.11.0): der Raw-Sensor zeigt im Leerlauf
    # jetzt den Sentinel "idle" statt unknown. Der PC-Gaming-Gate (nur
    # Titel-Ebene) darf das NICHT als echten Titel werten → sonst falsches
    # gaming:pc → entertainment_active → Bias Light (live 2026-07-03).
    d = L.decide(_inp(pc_active=True, pc_raw="idle", pc_enum=0))
    assert d.context == C.CTX_IDLE
    assert d.gaming_source == C.GS_NONE
    assert d.entertainment_active is False


def test_title_present_treats_idle_sentinel_as_no_title():
    assert L.title_present("idle") is False
    assert L.title_present("No Game") is False
    assert L.title_present("Stardew Valley") is True


def test_pc_title_with_enum_zero_is_valid_game():
    # Enum 0 ist gültiges Spiel (gaming_default) — "Enum >= 1"-Gate verworfen.
    d = L.decide(_inp(pc_active=True, pc_raw="Stardew Valley", pc_enum=0))
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_DEFAULT
    assert d.gaming_platform == C.GP_PC
    assert d.gaming_source == C.GS_PC
    assert d.headset_active is False


def test_pc_headset_enum():
    d = L.decide(_inp(pc_raw="Overwatch 2", pc_enum=2))
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_HEADSET
    assert d.headset_active is True


# ------------------------------------------------------------- PS5 + R6


def test_ps5_title_enum_grind():
    d = L.decide(_inp(ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1))
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_GRIND
    assert d.gaming_platform == C.GP_PS5
    assert d.gaming_source == C.GS_TV


def test_ps5_title_enum_zero_is_default():
    d = L.decide(_inp(ps5_on=True, ps5_raw="Horizon Zero Dawn", ps5_enum=0))
    assert d.subcontext == C.SUB_GAME_DEFAULT


def test_r6_ps5_without_title_defaults_to_cinema():
    # PS5 an, kein Titel → gaming_default (Kino), NICHT gaming_grind (#36).
    d = L.decide(_inp(ps5_on=True, ps5_raw="No Game"))
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_DEFAULT


def test_r6_title_drop_during_session_is_sticky():
    # Titel fällt WÄHREND der Session weg → letzter Subcontext bleibt.
    d = L.decide(_inp(ps5_on=True), sticky_gaming_sub=C.SUB_GAME_HEADSET)
    assert d.subcontext == C.SUB_GAME_HEADSET
    assert d.headset_active is True


def test_ps5_player_title_does_not_replace_classifier_raw():
    # Ein PSN-/Player-Titel ist keine belastbare Classifier-Auflösung. Solange
    # ETM-Raw fehlt, gilt die PS5 als „ohne Spiel" (Kino).
    d = L.decide(_inp(ps5_on=True, ps5_title="Returnal", ps5_enum=0))
    assert d.subcontext == C.SUB_GAME_DEFAULT


def test_ps5_menu_player_title_counts_as_cinema_while_music_plays():
    d = L.decide(
        _inp(
            ps5_on=True,
            ps5_title="Browsing the menu",
            ps5_raw="idle",
            ps5_enum=0,
            homepods_playing=True,
        )
    )
    assert d.subcontext == C.SUB_GAME_DEFAULT


def test_diablo_iv_classifier_one_keeps_grind_semantics():
    d = L.decide(_inp(ps5_on=True, ps5_raw="Diablo IV", ps5_enum=1))
    assert d.subcontext == C.SUB_GAME_GRIND


def test_ps5_disallowing_classification_applies_only_after_raw_title():
    pending = L.decide(_inp(ps5_on=True, ps5_title="Returnal", ps5_raw="idle", ps5_enum=2))
    classified = L.decide(_inp(ps5_on=True, ps5_raw="Returnal", ps5_enum=2))
    assert pending.subcontext == C.SUB_GAME_DEFAULT
    assert classified.subcontext == C.SUB_GAME_HEADSET


def test_ps5_title_change_reclassifies_within_session():
    first = L.decide(_inp(ps5_on=True, ps5_raw="Diablo IV", ps5_enum=1))
    changed = L.decide(
        _inp(ps5_on=True, ps5_raw="Returnal", ps5_enum=0),
        sticky_gaming_sub=first.subcontext,
    )
    assert first.subcontext == C.SUB_GAME_GRIND
    assert changed.subcontext == C.SUB_GAME_DEFAULT


def test_stale_player_title_and_enum_do_not_steer_new_ps5_session():
    d = L.decide(
        _inp(ps5_on=True, ps5_title="Previous Game", ps5_raw="idle", ps5_enum=2),
        sticky_gaming_sub=None,
    )
    assert d.subcontext == C.SUB_GAME_DEFAULT


# Menü = Kino (#36)
MENU = "Browsing the menu"
NO_TITLE = [None, "", "idle", "unknown", "unavailable", "No Game"]


@pytest.mark.parametrize("raw", [MENU, MENU.upper(), f" {MENU.lower()} "])
@pytest.mark.parametrize("sticky", [None, C.SUB_GAME_GRIND, C.SUB_GAME_HEADSET])
def test_ps5_menu_is_always_cinema_and_never_sticky(raw, sticky):
    # Das Enum darf im Menü ebenfalls nicht greifen.
    d = L.decide(_inp(ps5_on=True, ps5_raw=raw, ps5_enum=1), sticky_gaming_sub=sticky)
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_DEFAULT
    assert d.headset_active is False


@pytest.mark.parametrize("raw", NO_TITLE)
def test_ps5_missing_title_is_cinema_in_a_new_session(raw):
    d = L.decide(_inp(ps5_on=True, ps5_raw=raw, ps5_enum=1))
    assert d.subcontext == C.SUB_GAME_DEFAULT


@pytest.mark.parametrize("raw", NO_TITLE)
@pytest.mark.parametrize("sticky", [C.SUB_GAME_GRIND, C.SUB_GAME_HEADSET, C.SUB_GAME_DEFAULT])
def test_ps5_missing_title_keeps_the_running_game(raw, sticky):
    d = L.decide(_inp(ps5_on=True, ps5_raw=raw), sticky_gaming_sub=sticky)
    assert d.subcontext == sticky


@pytest.mark.parametrize("enum, expected", [
    (0, C.SUB_GAME_DEFAULT),
    (1, C.SUB_GAME_GRIND),
    (2, C.SUB_GAME_HEADSET),
    (3, C.SUB_GAME_GRIND),
])
def test_ps5_game_after_menu_gets_its_own_enum(enum, expected):
    d = L.decide(
        _inp(ps5_on=True, ps5_raw="fixture game", ps5_enum=enum),
        sticky_gaming_sub=C.SUB_GAME_DEFAULT, sticky_from_title=False,
    )
    assert d.subcontext == expected


def _atv_playing(raw, foreground=None):
    return _inp(
        ps5_on=True, ps5_raw=raw, foreground=foreground,
        atv_state="playing", atv_app_id="com.netflix.Netflix",
    )


@pytest.mark.parametrize("raw, sticky, from_title", [
    (MENU, None, False),                    # Start direkt ins Menü
    (MENU, C.SUB_GAME_DEFAULT, True),       # Menü nach einem Kinospiel
    (MENU, C.SUB_GAME_HEADSET, True),       # Menü nach einem Headset-Spiel
    ("idle", None, False),                  # neue Session ohne Titel
    ("idle", C.SUB_GAME_DEFAULT, False),    # Menü, danach fehlt der Titel
])
def test_appletv_playing_beats_ps5_without_game(raw, sticky, from_title):
    d = L.decide(_atv_playing(raw), sticky_gaming_sub=sticky, sticky_from_title=from_title)
    assert (d.context, d.device) == (C.CTX_STREAMING, C.DEV_APPLETV)
    assert "streaming_over_ps5_menu:com.netflix.Netflix" in d.active_reasons


@pytest.mark.parametrize("sticky", [C.SUB_GAME_DEFAULT, C.SUB_GAME_HEADSET])
def test_appletv_playing_does_not_beat_a_game_during_a_title_dropout(sticky):
    d = L.decide(_atv_playing("idle"), sticky_gaming_sub=sticky, sticky_from_title=True)
    assert (d.context, d.subcontext) == (C.CTX_GAMING, sticky)


def test_ps5_menu_in_foreground_beats_appletv_playing():
    d = L.decide(_atv_playing(MENU, foreground=C.DEV_PS5))
    assert (d.context, d.device, d.subcontext) == (
        C.CTX_GAMING, C.DEV_PS5, C.SUB_GAME_DEFAULT,
    )


@pytest.mark.parametrize("atv", ["idle", "paused"])
def test_appletv_without_playback_does_not_beat_ps5_menu(atv):
    d = L.decide(_inp(ps5_on=True, ps5_raw=MENU, atv_state=atv))
    assert (d.context, d.subcontext) == (C.CTX_GAMING, C.SUB_GAME_DEFAULT)


def test_appletv_playing_does_not_beat_switch_default():
    d = L.decide(_inp(switch_dock=True, atv_state="playing"))
    assert (d.context, d.gaming_platform) == (C.CTX_GAMING, C.GP_SWITCH)


def test_switch_dock_is_gaming_default():
    d = L.decide(_inp(switch_dock=True))
    assert d.context == C.CTX_GAMING
    assert d.subcontext == C.SUB_GAME_DEFAULT
    assert d.gaming_platform == C.GP_SWITCH


# -------------------------------------------------- Quiet entkoppelt (FLEET-31)


def test_quiet_does_not_switch_context():
    # Toolbox-Kopplung quiet → CTX_PRIVATE ist gestrichen: TV bleibt TV.
    d = L.decide(_inp(tv_active=True, door_open=True))
    assert d.quiet_mode is True
    assert d.quiet_mode_reason == "door_open"
    assert d.context == C.CTX_TV
    assert d.entertainment_active is True


def test_quiet_reasons_priority():
    d = L.decide(_inp(call_active=True, door_open=True))
    assert d.quiet_mode_reason == "call_active"


def test_quiet_media_mute_enum():
    d = L.decide(_inp(media_enum=2))
    assert d.quiet_mode is True
    assert d.quiet_mode_reason == "classifier_media_mute"


def test_quiet_external_false_suppresses_heuristics():
    d = L.decide(_inp(quiet_external=False, door_open=True, call_active=True))
    assert d.quiet_mode is False
    assert d.quiet_mode_reason is None


def test_quiet_external_true_wins():
    d = L.decide(_inp(quiet_external=True))
    assert d.quiet_mode is True
    assert d.quiet_mode_reason == "quiet_mode_external"


# ---------------------------- private_time Zwei-Pfad-Modell (control#3) ------


def test_private_auto_requires_classifier_pc_denon():
    # Classifier ∧ PC ∧ Denon → automatischer Eintritt.
    d = L.decide(_inp(stash_enum=1, pc_active=True, denon_active=True))
    assert d.context == C.CTX_PRIVATE
    assert d.private_time_active is True
    assert d.private_source == "auto"
    assert "private:auto:classifier+pc+denon" in d.active_reasons
    assert d.entertainment_active is False


def test_private_auto_via_stash_streams():
    d = L.decide(_inp(stash_streams=2, pc_active=True, denon_active=True))
    assert d.context == C.CTX_PRIVATE
    assert d.private_source == "auto"


def test_private_no_entry_when_denon_off():
    # Fehler A: Stash-Video bei ausgeschaltetem Denon → KEIN Private Time.
    d = L.decide(_inp(stash_enum=1, pc_active=True, denon_active=False))
    assert d.context != C.CTX_PRIVATE
    assert d.private_time_active is False
    assert d.private_blocked_reason == "auto_blocked:denon_off"


def test_private_no_entry_when_pc_off():
    d = L.decide(_inp(stash_enum=1, pc_active=False, denon_active=True))
    assert d.private_time_active is False
    assert d.private_blocked_reason == "auto_blocked:pc_off"


def test_private_manual_needs_pc_not_denon():
    # Headset-Override: manueller Schalter ∧ PC, OHNE Denon, OHNE Classifier.
    d = L.decide(_inp(private_manual=True, pc_active=True, denon_active=False))
    assert d.context == C.CTX_PRIVATE
    assert d.private_time_active is True
    assert d.private_source == "manual"
    assert "private:manual:switch+pc" in d.active_reasons


def test_private_manual_blocked_without_pc():
    d = L.decide(_inp(private_manual=True, pc_active=False))
    assert d.private_time_active is False
    assert d.private_blocked_reason == "manual_blocked:pc_off"


def test_private_exit_is_live_not_latched():
    # Exit sofort, sobald eine Pflichtbedingung entfällt (kein Latch).
    active = L.evaluate_private(_inp(stash_enum=1, pc_active=True, denon_active=True))
    assert active.active is True
    gone = L.evaluate_private(_inp(stash_enum=0, pc_active=True, denon_active=True))
    assert gone.active is False


# --- manueller Latch: PC-Off-Clear (control#3) ----------------------------
def test_private_manual_cleared_on_pc_off_edge():
    assert L.should_clear_private_on_pc_off(False, True, True) is True


def test_private_manual_pc_off_no_clear_without_latch():
    assert L.should_clear_private_on_pc_off(False, True, False) is False


def test_private_manual_pc_off_no_clear_without_edge():
    # Dauer-Aus (last already False) → nicht dauerhaft blocken.
    assert L.should_clear_private_on_pc_off(False, False, True) is False
    assert L.should_clear_private_on_pc_off(False, None, True) is False


def test_private_manual_pc_on_no_clear():
    assert L.should_clear_private_on_pc_off(True, True, True) is False


# --- native private_time-Switch: Einschlaf-Auto-Clear (FLEET-98) ----------
def test_private_cleared_on_sleep_edge():
    # Flanke awake→sleep bei aktivem Latch → räumen.
    assert L.should_clear_private_on_sleep("sleep", "awake", True) is True


def test_private_not_cleared_without_latch():
    assert L.should_clear_private_on_sleep("sleep", "awake", False) is False


def test_private_not_cleared_on_sustained_sleep():
    # Kein Flanken-Übergang (schon sleep) → nicht dauerhaft blocken.
    assert L.should_clear_private_on_sleep("sleep", "sleep", True) is False


def test_private_not_cleared_when_awake():
    assert L.should_clear_private_on_sleep("awake", "awake", True) is False
    assert L.should_clear_private_on_sleep("waking", "sleep", True) is False


def test_private_beats_gaming():
    # Priorität: private_time > gaming (Stash läuft auf dem PC — der PC-Titel
    # darf das Szenario nicht kapern). control#3: auto braucht PC ∧ Denon.
    d = L.decide(_inp(
        stash_streams=1, pc_active=True, denon_active=True,
        pc_raw="Overwatch 2", pc_enum=2,
    ))
    assert d.context == C.CTX_PRIVATE
    assert d.subcontext == C.SUB_NONE


def test_zero_stash_streams_is_not_private():
    d = L.decide(_inp(stash_streams=0, stash_enum=0))
    assert d.context == C.CTX_IDLE


def test_gaming_beats_tv():
    d = L.decide(_inp(tv_active=True, ps5_on=True, ps5_raw="Helldivers 2", ps5_enum=1))
    assert d.context == C.CTX_GAMING
