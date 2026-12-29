"""Execute the real coordinator with fake HA states and deterministic timers."""
import asyncio
import importlib.util
import sys
import types
from pathlib import Path

import bms_const as C
import pytest


@pytest.fixture
def runtime(monkeypatch):
    modules = {}
    for name in ["homeassistant", "homeassistant.config_entries", "homeassistant.core", "homeassistant.helpers", "homeassistant.helpers.event", "homeassistant.helpers.storage", "homeassistant.helpers.update_coordinator"]:
        modules[name] = types.ModuleType(name)
        monkeypatch.setitem(sys.modules, name, modules[name])
    modules["homeassistant.config_entries"].ConfigEntry = object
    core = modules["homeassistant.core"]
    core.CALLBACK_TYPE = object
    core.Event = core.HomeAssistant = object
    core.callback = lambda fn: fn
    clock = types.SimpleNamespace(now=0.0, timers=[])

    def later(hass, delay, callback):
        timer = types.SimpleNamespace(at=clock.now + delay, callback=callback, cancelled=False)
        clock.timers.append(timer)
        return lambda: setattr(timer, "cancelled", True)

    modules["homeassistant.helpers.event"].async_call_later = later
    modules["homeassistant.helpers.event"].async_track_state_change_event = lambda *args: lambda: None

    class Store:
        def __init__(self, *args):
            pass

        def async_delay_save(self, *args):
            pass

    class Coordinator:
        def __class_getitem__(cls, item):
            return cls

        def __init__(self, hass, *args, **kwargs):
            self.hass = hass
            self.data = {}

        def async_set_updated_data(self, data):
            self.data = data

    modules["homeassistant.helpers.storage"].Store = Store
    modules["homeassistant.helpers.update_coordinator"].DataUpdateCoordinator = Coordinator
    name = "bms_pure_pkg.coordinator"
    spec = importlib.util.spec_from_file_location(name, Path(__file__).parents[1] / "custom_components/benni_media_state/coordinator.py")
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module.time, "monotonic", lambda: clock.now)
    states = {}
    hass = types.SimpleNamespace(states=types.SimpleNamespace(get=states.get))
    entry = types.SimpleNamespace(data={}, options={}, entry_id="test")
    coord = module.MediaStateCoordinator(hass, entry)

    def put(key, value, **attrs):
        states[coord._entity_id(key)] = types.SimpleNamespace(state=value, attributes=attrs)

    def advance(now):
        while True:
            due = [t for t in clock.timers if not t.cancelled and t.at <= now]
            if not due:
                break
            timer = min(due, key=lambda t: t.at)
            clock.now = timer.at
            timer.cancelled = True
            timer.callback(None)
        clock.now = now

    return coord, clock, put, advance


def test_grace_starts_at_event_and_expires_without_another_state_event(runtime):
    coord, clock, put, advance = runtime
    put(C.CONF_TV_PLAYER, "on", source="Apple OTT")
    put(C.CONF_APPLETV_PLAYER, "playing")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["context"] == C.CTX_STREAMING
    clock.now = 10
    put(C.CONF_APPLETV_PLAYER, "paused")
    put(C.CONF_TV_PLAYER, "on", source="unavailable")
    coord._on_state_change(None)
    advance(12)
    assert coord.data["context"] == C.CTX_STREAMING
    assert coord.data["source_arbitration"]["grace_remaining_seconds"] == 3
    advance(15)
    assert coord.data["context"] != C.CTX_STREAMING
    assert coord.data["source_arbitration"]["grace_expired"]


def test_other_source_wins_without_native_ps5_or_tv_master(runtime):
    coord, clock, put, advance = runtime
    put(C.CONF_TV_PLAYER, "on", source="Apple OTT")
    put(C.CONF_APPLETV_PLAYER, "playing")
    coord.async_set_updated_data(coord._compute())
    clock.now = 1
    put(C.CONF_APPLETV_PLAYER, "paused")
    put(C.CONF_PS5_PLAYER, "off")
    put(C.CONF_TV_PLAYER, "on", source="PlayStation 5")
    coord._on_state_change(None)
    advance(3)
    assert coord.data["device"] == C.DEV_PS5
    assert coord.data["source_arbitration"]["reason"] == "source_changed"


def test_tv_off_bypasses_running_grace(runtime):
    coord, clock, put, advance = runtime
    put(C.CONF_TV_PLAYER, "on", source="Apple OTT")
    put(C.CONF_APPLETV_PLAYER, "playing")
    coord.async_set_updated_data(coord._compute())
    put(C.CONF_APPLETV_PLAYER, "paused")
    put(C.CONF_TV_PLAYER, "on", source="unknown")
    coord._on_state_change(None)
    advance(1)
    put(C.CONF_TV_PLAYER, "off", source="Apple OTT")
    coord._on_state_change(None)
    advance(2)
    assert coord.data["context"] == C.CTX_IDLE
    assert not coord.data["source_arbitration"]["grace_active"]


def test_authoritative_playing_cannot_be_starved_by_repeated_events(runtime):
    coord, clock, put, advance = runtime
    put(C.CONF_APPLETV_PLAYER, "playing")
    coord._on_state_change(None)
    for time in [0.5, 1, 1.5]:
        advance(time)
        coord._on_state_change(None)
    advance(2)
    assert coord.data["context"] == C.CTX_STREAMING


def test_tv_only_startup_finishes_without_new_events(runtime):
    coord, clock, put, advance = runtime
    put(C.CONF_TV_PLAYER, "unavailable")
    put(C.CONF_TV_POWER, "50")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["context"] == C.CTX_IDLE
    advance(20)
    assert coord.data["context"] == C.CTX_TV


def test_existing_binding_override_wins_over_lan_prefill(runtime):
    coord, clock, put, advance = runtime
    coord.entry.options[C.CONF_APPLETV_PLAYER] = "media_player.current_native"
    put(C.CONF_APPLETV_PLAYER, "paused")
    assert coord.bindings()[C.CONF_APPLETV_PLAYER] == "media_player.current_native"
    assert coord._atv()[0] == "paused"


@pytest.mark.parametrize("pc_on, device", [(True, C.DEV_PC), (False, C.DEV_NONE)])
def test_tv_master_off_rejects_electrical_ps5_activity(runtime, pc_on, device):
    coord, _, put, _ = runtime
    put(C.CONF_TV_MASTER, "off", is_active=False)
    put(C.CONF_TV_PLAYER, "unavailable")
    put(C.CONF_PS5_ACTIVE, "active", is_active=True, source_watt=45.0)
    put(C.CONF_PS5_PLAYER, "off")
    put(C.CONF_PS5_RAW, "previous game")
    put(C.CONF_PC_ACTIVE, "active" if pc_on else "off", is_active=pc_on)

    data = coord._compute()

    assert (data["context"], data["device"], data["subcontext"]) == (
        C.CTX_IDLE, device, C.SUB_NONE,
    )
    assert data["gaming_platform"] == C.GP_NONE
    assert data["activity_context"] == C.ACTX_IDLE
    assert data["activity_attrs"]["entertainment_active"] is False
    assert data["source_arbitration"]["reason"] == "tv_off"
    assert data["devices"]["ps5"]["active"] is True


@pytest.mark.parametrize("source, atv_state, context, device", [
    ("PlayStation 5", "playing", C.CTX_GAMING, C.DEV_PS5),
    ("Apple OTT", "playing", C.CTX_STREAMING, C.DEV_APPLETV),
    ("ARD", "off", C.CTX_TV, C.DEV_TV),
    ("Other HDMI", "off", C.CTX_TV, C.DEV_TV),
])
def test_tv_on_ps5_master_cannot_override_other_input(runtime, source, atv_state, context, device):
    coord, _, put, advance = runtime
    put(C.CONF_TV_MASTER, "active", is_active=True)
    put(C.CONF_TV_PLAYER, "on", source=source)
    put(C.CONF_PS5_ACTIVE, "active", is_active=True, source_watt=45.0)
    put(C.CONF_PS5_PLAYER, "off")
    put(C.CONF_PS5_RAW, "fixture game")
    put(C.CONF_APPLETV_PLAYER, atv_state)

    coord.async_set_updated_data(coord._compute())
    if device in (C.DEV_PS5, C.DEV_APPLETV):
        assert (coord.data["context"], coord.data["device"]) == (context, device)
    advance(20)

    assert (coord.data["context"], coord.data["device"]) == (context, device)


@pytest.mark.parametrize("state", ["off", "standby"])
def test_explicit_tv_player_off_blocks_even_playing_apple_tv(runtime, state):
    coord, _, put, advance = runtime
    put(C.CONF_TV_PLAYER, "on", source="Apple OTT")
    put(C.CONF_APPLETV_PLAYER, "playing", app_id="com.netflix.Netflix")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["context"] == C.CTX_STREAMING

    put(C.CONF_TV_PLAYER, state, source="Apple OTT")
    put(C.CONF_APPLETV_PLAYER, "playing", app_id="com.apple.TVSettings")
    coord._on_state_change(None)
    advance(2)

    assert coord.data["context"] == C.CTX_IDLE
    assert coord.data["device"] == C.DEV_NONE
    assert coord.data["entertainment_active"] is False


@pytest.mark.parametrize("unknown_state", ["unknown", "unavailable"])
def test_unknown_tv_keeps_native_and_master_fallback(runtime, unknown_state):
    coord, _, put, _ = runtime
    put(C.CONF_TV_MASTER, unknown_state)
    put(C.CONF_TV_PLAYER, unknown_state)
    put(C.CONF_PS5_ACTIVE, "active", is_active=True, source_watt=45.0)
    put(C.CONF_PS5_PLAYER, "off")
    assert coord._compute()["device"] == C.DEV_PS5

    put(C.CONF_PS5_ACTIVE, "off", is_active=False)
    put(C.CONF_APPLETV_PLAYER, "playing")
    data = coord._compute()
    assert data["context"] == C.CTX_STREAMING
    assert data["source_arbitration"]["reason"] == "tv_not_confirmed"


def test_tv_off_ends_ps5_session_before_psn_updates_and_clears_holds(runtime):
    coord, _, put, advance = runtime
    put(C.CONF_TV_MASTER, "active", is_active=True)
    put(C.CONF_TV_PLAYER, "on", source="PlayStation 5")
    put(C.CONF_PS5_ACTIVE, "active", is_active=True)
    put(C.CONF_PS5_PLAYER, "playing")
    put(C.CONF_PS5_RAW, "fixture game")
    put(C.CONF_PC_ACTIVE, "active", is_active=True)
    put(C.CONF_HOMEPODS_PLAYER, "playing")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["subcontext"] == C.SUB_GAME_DEFAULT
    assert coord.data["activity_context"] == C.ACTX_GAMING

    put(C.CONF_TV_MASTER, "off", is_active=False)
    coord._on_state_change(None)
    advance(2)
    assert (coord.data["context"], coord.data["device"]) == (C.CTX_IDLE, C.DEV_PC)
    assert coord.data["activity_context"] == C.ACTX_MUSIC
    assert coord.data["activity_attrs"]["gaming_platform"] == C.GP_NONE
    assert coord.data["activity_attrs"]["entertainment_active"] is False
    assert coord.data["activity_attrs"]["homepods_playing"] is True
    assert coord.data["source_arbitration"]["last_valid_foreground_source"] == C.DEV_PS5
    assert coord.data["source_arbitration"]["grace_active"] is False
    assert coord._ps5_on_since is None
    assert coord._sticky_gaming_sub is None

    put(C.CONF_TV_MASTER, "unavailable")
    put(C.CONF_TV_PLAYER, "unavailable")
    put(C.CONF_PS5_ACTIVE, "unavailable")
    put(C.CONF_PS5_PLAYER, "unavailable")
    coord._on_state_change(None)
    advance(4)
    assert (coord.data["context"], coord.data["device"]) == (C.CTX_IDLE, C.DEV_PC)

    put(C.CONF_PC_RAW, "PC fixture game")
    coord._on_state_change(None)
    advance(6)
    assert coord.data["gaming_platform"] == C.GP_PC
    assert coord.data["activity_attrs"]["game_title"] == "PC fixture game"

    put(C.CONF_TV_PLAYER, "on", source="PlayStation 5")
    put(C.CONF_PS5_RAW, "idle")
    coord._on_state_change(None)
    advance(8)
    assert coord.data["gaming_platform"] == C.GP_PS5
    assert coord.data["subcontext"] == C.SUB_GAME_DEFAULT


def test_short_webos_off_does_not_override_confirmed_tv_master(runtime):
    coord, _, put, advance = runtime
    put(C.CONF_TV_MASTER, "active", is_active=True)
    put(C.CONF_TV_PLAYER, "on", source="PlayStation 5")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["gaming_platform"] == C.GP_PS5

    put(C.CONF_TV_PLAYER, "off")
    coord._on_state_change(None)
    advance(2)
    assert coord.data["gaming_platform"] == C.GP_PS5
    assert coord.data["source_arbitration"]["reason"] == "source_grace"
    advance(5)
    assert coord.data["context"] == C.CTX_IDLE
    assert coord.data["source_arbitration"]["grace_expired"] is True


# --------------------------------------------------------------------------- #
# TV-Start mit Apple-TV-Eingang (0.14.8)
# --------------------------------------------------------------------------- #
def _tv_start(put, coord, source, atv="paused"):
    attrs = {} if source is None else {"source": source}
    put(C.CONF_TV_MASTER, "active", is_active=True)
    put(C.CONF_TV_PLAYER, "on", **attrs)
    put(C.CONF_APPLETV_PLAYER, atv)
    coord._on_state_change(None)


@pytest.mark.parametrize("atv", ["paused", "idle"])
def test_tv_start_on_apple_input_is_released_after_the_debounce(runtime, atv):
    coord, _, put, advance = runtime
    _tv_start(put, coord, "Apple OTT", atv)
    advance(1.9)
    assert coord.data.get("context") != C.CTX_TV
    advance(2)
    assert coord.data["context"] == C.CTX_TV
    advance(30)
    assert coord.data["context"] == C.CTX_TV


@pytest.mark.parametrize("source", [None, "unknown", "HDMI 4"])
def test_tv_start_without_known_source_still_waits(runtime, source):
    coord, _, put, advance = runtime
    _tv_start(put, coord, source)
    advance(21.9)
    assert coord.data["context"] == C.CTX_IDLE
    advance(22)
    assert coord.data["context"] == C.CTX_TV


def test_tv_start_on_other_tv_input_still_waits(runtime):
    coord, _, put, advance = runtime
    _tv_start(put, coord, "ARD")
    advance(21.9)
    assert coord.data["context"] == C.CTX_IDLE
    advance(22)
    assert coord.data["context"] == C.CTX_TV


def test_tv_start_on_ps5_input_is_gaming_after_the_debounce(runtime):
    coord, _, put, advance = runtime
    _tv_start(put, coord, "PlayStation 5")
    advance(2)
    assert (coord.data["context"], coord.data["device"]) == (C.CTX_GAMING, C.DEV_PS5)


def test_source_loss_during_startup_does_not_release_early(runtime):
    """Apple TV nur noch aus der Grace geliehen → der Startschutz gilt weiter."""
    coord, _, put, advance = runtime
    _tv_start(put, coord, "Apple OTT")
    advance(1)
    put(C.CONF_TV_PLAYER, "on")
    coord._on_state_change(None)
    advance(2)
    assert coord.data["source_arbitration"]["grace_active"] is True
    assert coord.data["source_arbitration"]["foreground_source"] == C.DEV_APPLETV
    assert coord.data["context"] == C.CTX_IDLE
    advance(21.9)
    assert coord.data["context"] == C.CTX_IDLE
    advance(22)
    assert coord.data["context"] == C.CTX_TV


@pytest.mark.parametrize("tv_off", [
    lambda put: put(C.CONF_TV_MASTER, "off", is_active=False),
    lambda put: (put(C.CONF_TV_PLAYER, "off"), put(C.CONF_TV_MASTER, "off", is_active=False)),
])
def test_tv_off_after_streaming_goes_idle_and_rearms_the_startup(runtime, tv_off):
    coord, _, put, advance = runtime
    _tv_start(put, coord, "Apple OTT", "playing")
    advance(60)
    assert coord.data["context"] == C.CTX_STREAMING
    tv_off(put)
    coord._on_state_change(None)
    advance(62)
    assert coord.data["context"] == C.CTX_IDLE
    assert coord._tv_start_since is None
    # Nächster Start ohne Quelle beginnt wieder mit dem vollen Fenster.
    _tv_start(put, coord, None)
    advance(83.9)
    assert coord.data["context"] == C.CTX_IDLE
    advance(84)
    assert coord.data["context"] == C.CTX_TV


# --------------------------------------------------------------------------- #
# PS5-Menü gilt als Kino (0.14.9, #36)
# --------------------------------------------------------------------------- #
MENU = "Browsing the menu"


def _ps5_session(runtime, source="PlayStation 5"):
    """Laufende PS5-Session; liefert einen Schritt „neuer Raw-Titel, 2 s später"."""
    coord, clock, put, advance = runtime
    put(C.CONF_TV_MASTER, "active", is_active=True)
    put(C.CONF_TV_PLAYER, "on", **({"source": source} if source else {}))
    put(C.CONF_PS5_ACTIVE, "active", is_active=True)
    put(C.CONF_PS5_PLAYER, "on")

    def step(raw, enum=0):
        put(C.CONF_PS5_RAW, raw)
        put(C.CONF_PS5_ENUM, str(enum))
        coord._on_state_change(None)
        advance(clock.now + 2)
        return coord.data["subcontext"]

    return step


def test_ps5_start_menu_grind_menu_and_tv_off(runtime):
    coord, clock, put, advance = runtime
    step = _ps5_session(runtime)
    assert step("idle") == C.SUB_GAME_DEFAULT
    assert step(MENU) == C.SUB_GAME_DEFAULT
    assert coord._sticky_gaming_sub == C.SUB_GAME_DEFAULT
    assert step("fixture grind game", 1) == C.SUB_GAME_GRIND
    assert step(MENU) == C.SUB_GAME_DEFAULT
    assert coord._sticky_gaming_sub == C.SUB_GAME_DEFAULT

    put(C.CONF_TV_MASTER, "off", is_active=False)
    coord._on_state_change(None)
    advance(clock.now + 2)
    assert (coord.data["context"], coord.data["subcontext"]) == (C.CTX_IDLE, C.SUB_NONE)
    assert coord._sticky_gaming_sub is None


@pytest.mark.parametrize("dropout", ["idle", "unavailable"])
def test_ps5_grind_survives_a_title_dropout_but_not_the_menu(runtime, dropout):
    step = _ps5_session(runtime)
    assert step("fixture grind game", 1) == C.SUB_GAME_GRIND
    assert step(dropout) == C.SUB_GAME_GRIND
    assert step(dropout) == C.SUB_GAME_GRIND
    assert step(MENU) == C.SUB_GAME_DEFAULT
    assert step(dropout) == C.SUB_GAME_DEFAULT


def test_ps5_headset_game_after_the_menu(runtime):
    coord, *_ = runtime
    step = _ps5_session(runtime)
    assert step(MENU) == C.SUB_GAME_DEFAULT
    assert step("fixture headset game", 2) == C.SUB_GAME_HEADSET
    assert coord.data["headset_active"] is True


@pytest.mark.parametrize("raw", [MENU, "idle"])
def test_appletv_playing_beats_ps5_menu_even_after_several_ticks(runtime, raw):
    """Der vom Menü gemerkte Wert darf nicht wie ein laufendes Spiel wirken."""
    coord, _, put, _ = runtime
    step = _ps5_session(runtime, source=None)
    for _tick in range(3):
        assert step(raw) == C.SUB_GAME_DEFAULT
    put(C.CONF_APPLETV_PLAYER, "playing", app_id="com.netflix.Netflix")
    step(raw)
    assert (coord.data["context"], coord.data["device"]) == (C.CTX_STREAMING, C.DEV_APPLETV)


def test_appletv_playing_does_not_beat_a_default_game_during_a_dropout(runtime):
    coord, _, put, _ = runtime
    step = _ps5_session(runtime, source=None)
    assert step("fixture default game", 0) == C.SUB_GAME_DEFAULT
    put(C.CONF_APPLETV_PLAYER, "playing", app_id="com.netflix.Netflix")
    for _tick in range(3):
        assert step("idle") == C.SUB_GAME_DEFAULT
        assert coord.data["device"] == C.DEV_PS5


def test_ps5_menu_in_foreground_beats_appletv_playing(runtime):
    coord, _, put, _ = runtime
    step = _ps5_session(runtime)
    put(C.CONF_APPLETV_PLAYER, "playing", app_id="com.netflix.Netflix")
    assert step(MENU) == C.SUB_GAME_DEFAULT
    assert coord.data["device"] == C.DEV_PS5


# --------------------------------------------------------------------------- #
# Quiet-Trigger ohne Debounce (0.14.10, #38)
# --------------------------------------------------------------------------- #
QUIET_KEYS = ("quiet_mode", "quiet_mode_reason")
QUIET_TRIGGERS = [(C.CONF_DOOR, "door_open"), (C.CONF_CALL, "call_active")]


def _quiet_session(runtime):
    """Berechneter Ausgangsstand; liefert „Entität ändert sich" mit Event-Daten."""
    coord, _, put, _ = runtime
    put(C.CONF_DOOR, "off")
    put(C.CONF_CALL, "off")
    coord.async_set_updated_data(coord._compute())

    def change(key, value, **attrs):
        put(key, value, **attrs)
        coord._on_state_change(
            types.SimpleNamespace(data={"entity_id": coord._entity_id(key)})
        )

    return change


def _quiet(coord):
    return tuple(coord.data[key] for key in QUIET_KEYS)


def _published(coord, monkeypatch):
    calls = []
    original = coord.async_set_updated_data

    def record(data):
        calls.append(data)
        original(data)

    monkeypatch.setattr(coord, "async_set_updated_data", record)
    return calls


def test_call_sensor_is_prefilled_watched_and_overridable(runtime):
    coord, *_ = runtime
    prefill = "sensor.prisma_communication_call_active"
    assert coord.bindings()[C.CONF_CALL] == prefill
    assert prefill in coord._watched_entities()

    coord.entry.options[C.CONF_CALL] = "binary_sensor.fixture_call"
    assert coord.bindings()[C.CONF_CALL] == "binary_sensor.fixture_call"
    assert "binary_sensor.fixture_call" in coord._watched_entities()
    assert prefill not in coord._watched_entities()


@pytest.mark.parametrize("key, reason", QUIET_TRIGGERS)
def test_quiet_trigger_applies_and_clears_without_waiting(runtime, key, reason):
    coord, _, _, advance = runtime
    change = _quiet_session(runtime)

    change(key, "on")
    assert _quiet(coord) == (True, reason)
    advance(2)
    assert _quiet(coord) == (True, reason)
    assert f"quiet:{reason}" in coord.data["active_reasons"]

    change(key, "off")
    assert _quiet(coord) == (False, None)
    advance(4)
    assert _quiet(coord) == (False, None)
    assert f"quiet:{reason}" not in coord.data["active_reasons"]


def test_external_quiet_signal_is_immediate_too(runtime):
    coord, *_ = runtime
    coord.entry.options[C.CONF_QUIET_EXTERNAL] = "binary_sensor.fixture_quiet"
    change = _quiet_session(runtime)
    change(C.CONF_QUIET_EXTERNAL, "on")
    assert _quiet(coord) == (True, "quiet_mode_external")
    change(C.CONF_QUIET_EXTERNAL, "off")
    assert _quiet(coord) == (False, None)


def test_call_end_with_open_door_switches_the_reason(runtime):
    coord, *_ = runtime
    change = _quiet_session(runtime)
    change(C.CONF_DOOR, "on")
    change(C.CONF_CALL, "on")
    assert _quiet(coord) == (True, "call_active")
    change(C.CONF_CALL, "off")
    assert _quiet(coord) == (True, "door_open")


@pytest.mark.parametrize("key, value, reason", [
    (C.CONF_ACTIVITY_STATE, "sleep", "activity_sleep"),
    (C.CONF_MEDIA_ENUM, "2", "classifier_media_mute"),
])
def test_door_close_keeps_other_quiet_reason(runtime, key, value, reason):
    coord, _, put, _ = runtime
    change = _quiet_session(runtime)
    change(C.CONF_DOOR, "on")
    # Noch nicht durch den Debounce gelaufen: der Sofortpfad liest den Ist-Wert.
    put(key, value)
    change(C.CONF_DOOR, "off")
    assert _quiet(coord) == (True, reason)


@pytest.mark.parametrize("key, reason", QUIET_TRIGGERS)
def test_quiet_trigger_does_not_reveal_a_pending_tv_off(runtime, key, reason):
    coord, clock, put, advance = runtime
    change = _quiet_session(runtime)
    _tv_start(put, coord, "Apple OTT", "playing")
    advance(30)
    assert coord.data["context"] == C.CTX_STREAMING

    change(C.CONF_TV_MASTER, "off", is_active=False)
    advance(31)
    before = {k: v for k, v in coord.data.items() if k not in QUIET_KEYS}
    change(key, "on")
    assert _quiet(coord) == (True, reason)
    assert {k: v for k, v in coord.data.items() if k not in QUIET_KEYS} == before

    advance(31.9)
    assert coord.data["context"] == C.CTX_STREAMING
    advance(32)
    assert coord.data["context"] == C.CTX_IDLE
    assert _quiet(coord) == (True, reason)


@pytest.mark.parametrize("key, reason", QUIET_TRIGGERS)
def test_short_trigger_within_the_window_leaves_no_quiet(runtime, key, reason):
    coord, _, _, advance = runtime
    change = _quiet_session(runtime)
    change(key, "on")
    advance(1)
    change(key, "off")
    assert _quiet(coord) == (False, None)
    advance(30)
    assert _quiet(coord) == (False, None)
    assert f"quiet:{reason}" not in coord.data["active_reasons"]


@pytest.mark.parametrize("state", ["unavailable", "unknown"])
@pytest.mark.parametrize("key, reason", QUIET_TRIGGERS)
def test_unavailable_trigger_is_not_quiet(runtime, key, reason, state):
    coord, _, _, advance = runtime
    change = _quiet_session(runtime)
    change(key, state)
    assert _quiet(coord) == (False, None)
    change(key, "on")
    assert _quiet(coord) == (True, reason)
    change(key, state)
    assert _quiet(coord) == (False, None)
    advance(30)
    assert _quiet(coord) == (False, None)


@pytest.mark.parametrize("key, value, reason", [
    (C.CONF_ACTIVITY_STATE, "sleep", "activity_sleep"),
    (C.CONF_MEDIA_ENUM, "2", "classifier_media_mute"),
])
def test_other_sources_still_wait_for_the_debounce(runtime, key, value, reason):
    coord, _, _, advance = runtime
    change = _quiet_session(runtime)
    change(key, value)
    assert _quiet(coord) == (False, None)
    advance(1.9)
    assert _quiet(coord) == (False, None)
    advance(2)
    assert _quiet(coord) == (True, reason)


def test_unchanged_quiet_is_not_republished(runtime, monkeypatch):
    coord, *_ = runtime
    change = _quiet_session(runtime)
    change(C.CONF_CALL, "on")
    calls = _published(coord, monkeypatch)
    change(C.CONF_DOOR, "on")  # Grund bleibt call_active
    change(C.CONF_CALL, "on")
    assert calls == []


def test_nothing_extra_before_the_first_state_or_without_event_data(runtime, monkeypatch):
    coord, _, put, advance = runtime
    calls = _published(coord, monkeypatch)
    put(C.CONF_DOOR, "on")
    door = types.SimpleNamespace(data={"entity_id": coord._entity_id(C.CONF_DOOR)})
    coord._on_state_change(door)
    assert calls == []
    advance(2)
    assert _quiet(coord) == (True, "door_open")

    calls.clear()
    put(C.CONF_DOOR, "off")
    coord._on_state_change(None)
    assert calls == []
    assert _quiet(coord) == (True, "door_open")
    advance(4)
    assert _quiet(coord) == (False, None)


# --------------------------------------------------------------------------- #
# TV-Zustand über Neustarts
# --------------------------------------------------------------------------- #
def _restart(coord, stored):
    async def load():
        return stored

    coord._store.async_load = load
    coord.entry.async_on_unload = lambda fn: None
    asyncio.run(coord.async_load_persisted())


def test_tv_that_was_on_before_restart_is_tv_at_once(runtime):
    coord, clock, put, advance = runtime
    _restart(coord, {"tv_confirmed": True})
    coord.async_set_updated_data(coord._compute())  # Quellen noch nicht da
    assert coord._tv_confirmed is True
    coord.async_start()
    clock.now = 9
    put(C.CONF_TV_PLAYER, "on", source="Live TV")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["context"] == C.CTX_TV
    assert coord.data["entertainment_active"] is True


def test_fresh_tv_start_after_restart_is_still_protected(runtime):
    coord, clock, put, advance = runtime
    _restart(coord, {"tv_confirmed": False})
    put(C.CONF_TV_PLAYER, "on", source="Live TV")
    coord.async_set_updated_data(coord._compute())
    assert coord.data["context"] != C.CTX_TV


def test_tv_memory_expires_when_tv_stays_off(runtime):
    coord, clock, put, advance = runtime
    saved = []
    coord._persist_state = lambda: saved.append(coord._tv_confirmed)
    _restart(coord, {"tv_confirmed": True})
    coord.async_start()
    put(C.CONF_TV_PLAYER, "off")
    coord.async_set_updated_data(coord._compute())
    assert coord._tv_confirmed is True and False not in saved
    advance(C.TV_RESTORE_WINDOW_SECONDS + 1)
    assert coord._tv_confirmed is False and saved[-1] is False


def test_tv_memory_is_not_overwritten_while_stopping(runtime):
    coord, clock, put, advance = runtime
    coord._tv_confirmed = True
    coord.hass.is_stopping = True
    coord._remember_tv(False)
    assert coord._tv_confirmed is True
