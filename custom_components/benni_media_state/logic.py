"""HA-freie Ableitungs-Engine für benni_media_state (L1 Context-Feeder).

Phase 3 (FLEET-30): Context-Teil aus bennis_toolbox/benni_media_context
gecarvt — detect_devices, detect_gaming, detect_streaming, detect_tv und der
Context-Teil von decide. Policy-Teile (compute_volumes, evaluate_subwoofer,
_denon_audio_path, Orchestratoren) sind bewusst NICHT hier (FLEET-5/34).

Abweichungen vom Toolbox-Original (verbindlich per Board):
- B2-Gate FINAL: PC-Gaming ⇔ ETM-Raw-Titel vorhanden ∧ ≠ "No Game"
  (Titel-Ebene). Enum wählt NUR den Sound-Mode-Subcontext (0/1/2) —
  „Enum >= 1 als Gate" ist verworfen.
- R6 (seit 0.14.9, #36): PS5 an ohne laufendes Spiel → gaming_default (Kino),
  weil Disc-/Video-Wiedergabe vom Menü nicht unterscheidbar ist. Das
  ausdrückliche Menü gilt immer, auch nach einem Spiel derselben Session. Fällt
  der Titel nur weg (idle/unavailable/…), bleibt der letzte Subcontext sticky
  (Coordinator reicht ihn als `sticky_gaming_sub` herein).
- FLEET-31: Quiet ist vom Szenario ENTKOPPELT — evaluate_quiet liefert nur
  quiet_mode/_reason, schaltet aber KEINEN Context mehr (die Toolbox-Kopplung
  quiet → CTX_PRIVATE ist gestrichen).
- FLEET-31: private_time hat eine eigene Trigger-Quelle, ODER-verknüpft:
  Stash-Streams > 0 ODER ETM-Stash-Enum >= 1 (FLEET-43) ODER manueller
  Schalter. Priorität: private_time > gaming > streaming/tv > idle.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .const import (
    ACTX_ENTERTAINMENT,
    ACTX_GAMING,
    ACTX_IDLE,
    ACTX_MUSIC,
    ACTX_PRIVATE,
    APPLETV_SYSTEM_APPS,
    BIO_SLEEP_VALUES,
    CTX_GAMING,
    CTX_IDLE,
    CTX_PRIVATE,
    CTX_STREAMING,
    CTX_TV,
    DEFAULT_APPLETV_APP_MAP,
    DEV_APPLETV,
    DEV_DENON,
    DEV_HOMEPODS,
    DEV_NONE,
    DEV_PC,
    DEV_PS5,
    DEV_SWITCH,
    DEV_TV,
    ENUM_GAME_GRIND,
    ENUM_GAME_GRIND_PREEMPTIBLE,
    ENUM_GAME_HEADSET,
    ENUM_MEDIA_MUTE,
    GP_NONE,
    GP_PC,
    GP_PS5,
    GP_SWITCH,
    GS_NONE,
    GS_PC,
    GS_TV,
    HOLD_HARD,
    HOLD_NONE,
    HOLD_SOFT,
    LG_SOURCE_GRACE_SECONDS,
    NO_TITLE_VALUES,
    PRES_AWAY,
    PRES_HOME,
    PRES_UNKNOWN,
    PS5_MENU_TITLE,
    SUB_GAME_DEFAULT,
    SUB_GAME_GRIND,
    SUB_GAME_HEADSET,
    SUB_NONE,
    SUB_STR_DEFAULT,
    SUB_TV_DEFAULT,
    TV_SOURCE_MAP,
    TV_START_STABILIZATION_SECONDS,
    TV_WATT_THRESHOLD_ON,
)

_ACTIVE_SOURCE_STATES = frozenset(
    {"on", "true", "1", "home", "active", "playing", "open"}
)


@dataclass(frozen=True)
class Inputs:
    """Snapshot der Roh-Quellen für eine Ableitung. None = unknown/nicht gebunden."""

    # TV
    tv_active: bool = False
    tv_source: Optional[str] = None
    tv_power: Optional[bool] = None
    foreground: str | None = None
    streaming_confirmed: bool = False
    tv_off: bool = False                  # confirmed off; unknown is not off
    # Apple TV
    atv_state: Optional[str] = None        # playing/paused/idle/off/standby
    atv_app_id: Optional[str] = None
    # PS5
    ps5_on: bool = False
    ps5_title: Optional[str] = None        # PSN/Player-Titel, nur Observability
    ps5_raw: Optional[str] = None          # ETM Raw-Title
    ps5_enum: int = 0
    # Switch
    switch_dock: bool = False
    # PC
    pc_active: bool = False                # Plug-Plausibilität (Device-Ebene)
    pc_raw: Optional[str] = None           # ETM Raw-Title (B2-Gate)
    pc_enum: int = 0
    # Denon / HomePods
    denon_active: bool = False
    homepods_playing: bool = False
    # Musik-/Media-Enum (musikkatalog): 2 = Mute → Quiet
    media_enum: int = 0
    # Quiet-Inputs
    quiet_external: Optional[bool] = None  # None = nicht konfiguriert → Heuristik
    door_open: bool = False
    call_active: bool = False
    activity_state: Optional[str] = None
    # Presence-Gate: core_state ist alleiniger Owner. `presence` = Roh-Quelle
    # (core_state presence_personal) NUR fürs Cockpit-Display. Die Entscheidung
    # kommt aus `binary_sensor.benni_core_state_away`: `away_raw` = dessen roher
    # Boolean (None = ungebunden/unknown → kein Gate), `away_gated` = derselbe
    # Boolean nach ON-Debounce (Coordinator). Nur `away_gated` schaltet.
    presence: Optional[str] = None
    away_raw: Optional[bool] = None
    away_gated: bool = False
    # private_time-Trigger (FLEET-31)
    stash_streams: Optional[int] = None
    stash_enum: Optional[int] = None
    private_manual: bool = False
    # Manueller Subcontext-Override (Service, optional)
    manual_nudge: Optional[str] = None


@dataclass
class MediaState:
    """Abgeleiteter Media-Context. Spiegelt das Entity-Roster."""

    context: str = CTX_IDLE
    subcontext: str = SUB_NONE
    device: str = DEV_NONE
    gaming_source: str = GS_NONE
    gaming_platform: str = GP_NONE
    headset_active: bool = False
    entertainment_active: bool = False
    active_reasons: list = field(default_factory=list)
    # Quiet bleibt L1 (FLEET-31) — entkoppelt vom Szenario.
    quiet_mode: bool = False
    quiet_mode_reason: Optional[str] = None
    # Presence-Gate (FLEET-212): normalisierter Presence-State + Roh-Quelle +
    # ob Abwesenheit die Medienlogik gerade hart deaktiviert (Diagnose).
    presence_state: str = PRES_UNKNOWN
    presence_source: Optional[str] = None
    away_gate: bool = False
    # Private-Time-Diagnose (control#3): aktiv/inaktiv, Quelle (auto/manual),
    # Eintrittsgrund und ggf. Grund eines geblockten Eintritts (z.B. Denon aus).
    private_time_active: bool = False
    private_source: Optional[str] = None
    private_reason: Optional[str] = None
    private_blocked_reason: Optional[str] = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "context": self.context,
            "subcontext": self.subcontext,
            "device": self.device,
            "gaming_source": self.gaming_source,
            "gaming_platform": self.gaming_platform,
            "headset_active": self.headset_active,
            "entertainment_active": self.entertainment_active,
            "active_reasons": list(self.active_reasons),
            "quiet_mode": self.quiet_mode,
            "quiet_mode_reason": self.quiet_mode_reason,
            "presence_state": self.presence_state,
            "presence_source": self.presence_source,
            "away_gate": self.away_gate,
            "private_time_active": self.private_time_active,
            "private_source": self.private_source,
            "private_reason": self.private_reason,
            "private_blocked_reason": self.private_blocked_reason,
        }


# --------------------------------------------------------------------------- #
# Master-/Bool-Aktivitaetsvertrag
# --------------------------------------------------------------------------- #
def activity_from_contract(state: str | None, is_active: Any = None) -> bool:
    """Resolve an activity binding without letting its headline hide evidence.

    Core Devices publishes the boolean ``is_active`` attribute as the stable
    activity contract. Simple foreign sensors without that attribute keep the
    legacy state-based behavior. Only real booleans are authoritative; strings
    such as ``"true"`` remain ordinary fallback states.
    """
    if isinstance(is_active, bool):
        return is_active
    return state is not None and str(state).strip().lower() in _ACTIVE_SOURCE_STATES


# --------------------------------------------------------------------------- #
# Titel-Ebene (B2-Gate)
# --------------------------------------------------------------------------- #
def title_present(raw: Optional[str]) -> bool:
    """True, wenn der ETM-Raw-Sensor einen echten Titel zeigt.

    "No Game" ist der ETM-Leerlauf-/Offline-Fallback (live verifiziert) —
    zählt wie unknown/unavailable/leer als „kein Titel"."""
    if raw is None:
        return False
    return str(raw).strip().lower() not in NO_TITLE_VALUES


def ps5_in_menu(raw: str | None) -> bool:
    """True nur beim ausdrücklichen PS5-Menü, nicht bei fehlendem Titel."""
    return raw is not None and str(raw).strip().lower() == PS5_MENU_TITLE


# --------------------------------------------------------------------------- #
# Presence-Gate — echo core_state, no own classification.
# --------------------------------------------------------------------------- #
def debounce_rearm(
    window_active: bool,
    window_age_s: float | None,
    max_wait_s: float,
) -> bool:
    """Darf das Trailing-Debounce-Fenster (neu) angestossen werden? (benni_media#13)

    Der Coordinator besitzt die reale Uhr und den Timer; hier wohnt nur die
    HA-freie Entscheidung.

    - Kein laufendes Fenster  → immer armen (Burst-Sammlung beginnt).
    - Laufendes, junges Fenster → neu anstossen (Burst weiter buendeln).
    - Laufendes Fenster aelter als ``max_wait_s`` → NICHT mehr verlaengern.

    Der Deckel macht den Uebergang nach oben deterministisch: ein anhaltender
    Aenderungsstrom kann den compute nicht mehr unbegrenzt verschieben.
    """
    if not window_active:
        return True
    if window_age_s is None:
        return True
    return window_age_s < max_wait_s


def away_from_presence(presence: Optional[str]) -> Optional[bool]:
    """core_state presence_personal → Away-Boolean. KEINE eigene Detektion.

    Bindet sich strikt an core_states 3-Wert-Enum (`zuhause`/`bei_eltern`/
    `abwesend`) statt an eine breite Fallback-Menge — so kann media_state nie
    von core_states Entscheidung abweichen (Wurzel des alten bei_eltern-Bugs).
    `abwesend` → away; `zuhause`/`bei_eltern` → home; alles andere (None/
    unknown/unavailable/Fremdwert) → None = kein Gate (kein Fehl-Stop).
    """
    if presence is None:
        return None
    v = str(presence).strip().lower()
    if v == PRES_AWAY:
        return True
    if v in (PRES_HOME, "bei_eltern"):
        return False
    return None


def gate_away(
    raw_away: Optional[bool],
    away_since: Optional[float],
    now: float,
    debounce_s: float,
) -> tuple[bool, Optional[float]]:
    """ON-Debounce für den Away-Gate. Pure + testbar.

    Away (`raw_away is True`) muss ``debounce_s`` durchgehend anliegen, bevor
    das Gate greift — ein transienter Away-Dip reißt so die Audio-Kette nicht
    ab. Jeder Nicht-Away-Tick (`False`/`None`) setzt den Timer zurück und öffnet
    das Gate sofort (Musik-Resume bei Rückkehr wirkt ohne Verzögerung).

    Return: ``(gated_away, new_away_since)`` — ``away_since`` als monotone
    Startzeit weiterreichen (Coordinator hält sie als Instanz-State).
    """
    if raw_away is True:
        since = away_since if away_since is not None else now
        return (now - since) >= debounce_s, since
    return False, None


def presence_state_from_away(raw_away: Optional[bool], gated_away: bool) -> str:
    """Cockpit-Presence-State aus dem core_state-Away-Gate.

    `gated_away` → abwesend. Sonst: ungebunden/unknown (`raw_away is None`) →
    unknown (kein Fehl-Stop), sonst zuhause. Keine eigene Semantik — bei_eltern
    ist bereits im core_state-Gate als home (off) kodiert.
    """
    if gated_away:
        return PRES_AWAY
    if raw_away is None:
        return PRES_UNKNOWN
    return PRES_HOME


def should_clear_private_on_sleep(
    bio_state: Optional[str], last_bio_state: Optional[str], private_manual: bool
) -> bool:
    """FLEET-98: Der manuelle private_time-Latch wird beim Einschlafen geräumt
    (du schläfst = kein Dating/Besuch). Nur auf der FLANKE in einen Sleep-Wert,
    damit ein durchgehender Sleep-State ihn nicht dauerhaft blockiert."""
    if not private_manual:
        return False
    b = (bio_state or "").strip().lower()
    lb = (last_bio_state or "").strip().lower()
    return b in BIO_SLEEP_VALUES and lb not in BIO_SLEEP_VALUES


def should_clear_private_on_pc_off(
    pc_active: bool, last_pc_active: Optional[bool], private_manual: bool
) -> bool:
    """control#3: Der manuelle private_time-Pfad braucht PC (`manual = switch ∧
    PC`). Fällt der PC weg, endet Private — und der Schalter darf NICHT aktiv
    stehenbleiben, sonst greift er beim nächsten PC-Start sofort wieder. Daher
    den Latch auf der echten PC-Aus-FLANKE räumen (nicht im Dauer-Aus-Zustand,
    sonst könnte man ihn bei ausgeschaltetem PC nie mehr setzen)."""
    return private_manual and last_pc_active is True and pc_active is False


# --------------------------------------------------------------------------- #
# Quiet (Detection bleibt L1 — schaltet KEIN Szenario, FLEET-31)
# --------------------------------------------------------------------------- #
def evaluate_quiet(inp: Inputs) -> tuple[bool, Optional[str]]:
    # Explizites externes Signal (wenn konfiguriert) gewinnt über die Heuristik.
    if inp.quiet_external is True:
        return True, "quiet_mode_external"
    if inp.quiet_external is False:
        return False, None
    if inp.call_active:
        return True, "call_active"
    if inp.door_open:
        return True, "door_open"
    if inp.media_enum == ENUM_MEDIA_MUTE:
        return True, "classifier_media_mute"
    if inp.activity_state in ("sleep", "asleep", "quiet"):
        return True, f"activity_{inp.activity_state}"
    return False, None


# --------------------------------------------------------------------------- #
# private_time (control#3): ZWEI getrennte Eintrittswege, live/stateless.
#   automatic = classifier_private AND pc_active AND denon_active
#   manual    = private_manual_switch AND pc_active
#   private_time = automatic OR manual
# Der automatische Pfad braucht zwingend Classifier, PC UND Denon — ein
# versehentlich gestartetes Stash-Video bei ausgeschaltetem Denon aktiviert
# also KEINE Private Time (Fehler A). Der manuelle Pfad (Headset-Override)
# braucht KEINEN Denon und KEINEN Classifier und schaltet den Denon NIE
# automatisch ein. Keine Hysterese/kein Hold auf PC/Denon: Exit = sofort,
# sobald eine Pflichtbedingung des jeweiligen Pfads entfällt (kein Latch —
# Fehler B). HomePods bleiben in beiden Pfaden aus (downstream: media_policy).
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class PrivateEval:
    """Ergebnis der Private-Time-Auswertung inkl. Diagnose."""

    active: bool
    source: Optional[str]          # "auto" | "manual" | None
    reason: Optional[str]          # Eintrittsgrund (für active_reasons/Cockpit)
    blocked_reason: Optional[str]  # warum ein möglicher Eintritt NICHT griff


def classifier_private(inp: Inputs) -> bool:
    """Stash-Title-Classifier signalisiert Private-Content (Streams ODER Enum)."""
    if inp.stash_streams is not None and inp.stash_streams > 0:
        return True
    if inp.stash_enum is not None and inp.stash_enum >= 1:
        return True
    return False


def evaluate_private(inp: Inputs) -> PrivateEval:
    """Zwei-Pfad-Private-Time (siehe Modul-Kommentar). Auto vor Manuell."""
    cls = classifier_private(inp)
    automatic = cls and inp.pc_active and inp.denon_active
    manual = inp.private_manual and inp.pc_active
    if automatic:
        return PrivateEval(True, "auto", "auto:classifier+pc+denon", None)
    if manual:
        return PrivateEval(True, "manual", "manual:switch+pc", None)
    # Kein Eintritt — Diagnose, warum ein plausibler Auslöser geblockt wurde.
    blocked: Optional[str] = None
    if cls and not inp.denon_active:
        blocked = "auto_blocked:denon_off"
    elif cls and not inp.pc_active:
        blocked = "auto_blocked:pc_off"
    elif inp.private_manual and not inp.pc_active:
        blocked = "manual_blocked:pc_off"
    return PrivateEval(False, None, None, blocked)


def detect_private(inp: Inputs) -> Optional[str]:
    """Kompat-Shim: Eintrittsgrund oder None."""
    return evaluate_private(inp).reason


# --------------------------------------------------------------------------- #
# Geräte-Priorität (höchstes gewinnt für das primäre "device")
# Reihenfolge: ATV > PS5 > TV > Switch > PC > Denon > HomePods.
# Apple TV/PS5 bleiben damit vor WebOS/Watt-TV.
# --------------------------------------------------------------------------- #
APPLETV_ACTIVE_STATES = ("playing", "paused", "idle")


def appletv_active(state: Optional[str]) -> bool:
    return state in APPLETV_ACTIVE_STATES


def appletv_playing(state: Optional[str]) -> bool:
    """Nur echte Wiedergabe darf Gaming-Grind oder eine PS5 ohne Spiel verdrängen."""
    return state == "playing"


@dataclass
class ForegroundSource:
    """Current LG evidence with a bounded dropout, never a power detector.

    An unchanged available source is current evidence, not a cached source with
    an invented TTL. Only explicit loss can borrow the last source for 5 s.
    """

    last_valid: str | None = None
    current: str | None = None
    lost_at: float | None = None
    eligible: bool = False
    reason: str = "source_missing"

    def update(self, tv_active: bool, tv_off: bool, source: str | None, now: float) -> None:
        recognized = {"Apple OTT": DEV_APPLETV, "PlayStation 5": DEV_PS5, **{key: DEV_TV for key in TV_SOURCE_MAP}}
        selected = recognized.get(source)
        if tv_off or not tv_active:
            self.current = None
            self.lost_at = None
            self.eligible = False
            self.reason = "tv_off" if tv_off else "tv_not_confirmed"
        elif selected is not None:
            changed = self.last_valid is not None and self.last_valid != selected
            recovered = self.lost_at is not None
            self.current = self.last_valid = selected
            self.lost_at = None
            self.eligible = True
            if changed:
                self.reason = "source_changed"
            elif recovered:
                self.reason = "source_recovered"
            elif self.reason not in ("source_changed", "source_recovered"):
                self.reason = "source_recognized"
        elif source is None or source.strip().lower() in ("", "unknown", "unavailable"):
            if self.eligible and self.lost_at is None:
                self.lost_at = now
            if self.lost_at is not None and now - self.lost_at < LG_SOURCE_GRACE_SECONDS:
                self.current = self.last_valid
                self.reason = "source_grace"
            else:
                self.current = None
                self.reason = "source_grace_expired" if self.lost_at is not None else "source_missing"
        else:
            self.current = None
            self.lost_at = None
            self.eligible = False
            self.reason = "source_unrecognized"

    def diagnostics(self, now: float) -> dict[str, Any]:
        elapsed = max(0.0, now - self.lost_at) if self.lost_at is not None else 0.0
        active = self.reason == "source_grace" and elapsed < LG_SOURCE_GRACE_SECONDS
        return {
            "foreground_source": self.current,
            "last_valid_foreground_source": self.last_valid,
            "grace_active": active,
            "grace_elapsed_seconds": elapsed,
            "grace_remaining_seconds": max(0.0, LG_SOURCE_GRACE_SECONDS - elapsed) if active else 0.0,
            "grace_expired": self.reason == "source_grace_expired",
            "reason": self.reason,
            "degraded": self.current is None or active,
        }


def select_appletv_source(
    native_bound: bool,
    native_state: Optional[str],
    native_app_id: Optional[str],
    master_active: Optional[bool],
    master_state: Optional[str],
    master_app_id: Optional[str],
) -> tuple[Optional[str], Optional[str]]:
    """Select Apple-TV truth without allowing a secondary source to mask LAN."""
    if native_bound:
        return native_state, native_app_id
    if master_active is not None:
        return master_state, master_app_id
    return native_state, native_app_id


def tv_watt_active(watt: Optional[float]) -> bool:
    """TV-Watt-Fallback: nur 50 W oder mehr zählt als aktiv."""
    return watt is not None and watt >= TV_WATT_THRESHOLD_ON


def stabilize_tv_start(
    raw_active: bool,
    started_at: Optional[float],
    now: float,
    window_seconds: float = TV_START_STABILIZATION_SECONDS,
    appletv_confirmed: bool = False,
    was_on_before_restart: bool = False,
) -> tuple[bool, Optional[float]]:
    """Hold TV activation until the bounded startup window is complete.

    A clean off resets the window. Higher-priority Apple-TV/PS5 inputs are not
    gated here and therefore can win immediately while the TV is stabilizing.

    ``appletv_confirmed`` (LG currently shows Apple TV) releases the TV at once;
    the window keeps running underneath, so a later source loss falls back to it.

    ``was_on_before_restart`` releases a TV that was already confirmed before a
    restart/reload: it is not being switched on, so there is nothing to protect.
    """
    if not raw_active:
        return False, None
    if was_on_before_restart:
        confirmed_start = now - window_seconds
        return True, confirmed_start if started_at is None else min(started_at, confirmed_start)
    if appletv_confirmed:
        return True, now if started_at is None else started_at
    if started_at is None:
        return False, now
    return now - started_at >= window_seconds, started_at


def appletv_in_use(inp: Inputs) -> bool:
    if inp.tv_off:
        return False
    return appletv_playing(inp.atv_state) or (
        inp.atv_state in ("paused", "idle")
        and inp.foreground == DEV_APPLETV
        and inp.streaming_confirmed
    )


def ps5_foreground_allowed(tv_off: bool, foreground: str | None) -> bool:
    return not tv_off and foreground in (None, DEV_PS5)


def ps5_in_use(inp: Inputs) -> bool:
    return ps5_foreground_allowed(inp.tv_off, inp.foreground) and (
        inp.ps5_on or inp.foreground == DEV_PS5
    )


def detect_devices(inp: Inputs) -> list[str]:
    devs = []
    if appletv_in_use(inp):
        devs.append(DEV_APPLETV)
    if ps5_in_use(inp):
        devs.append(DEV_PS5)
    if not inp.tv_off and (inp.tv_active or inp.tv_power):
        devs.append(DEV_TV)
    if inp.switch_dock:
        devs.append(DEV_SWITCH)
    if inp.pc_active:
        devs.append(DEV_PC)
    if inp.denon_active:
        devs.append(DEV_DENON)
    if inp.homepods_playing:
        devs.append(DEV_HOMEPODS)
    return devs


# --------------------------------------------------------------------------- #
# Gaming (B2 FINAL + R6)
# --------------------------------------------------------------------------- #
def _sub_from_enum(enum_val: int) -> str:
    if enum_val in (ENUM_GAME_GRIND, ENUM_GAME_GRIND_PREEMPTIBLE):
        return SUB_GAME_GRIND
    if enum_val == ENUM_GAME_HEADSET:
        return SUB_GAME_HEADSET
    return SUB_GAME_DEFAULT


def detect_gaming(
    inp: Inputs, sticky_gaming_sub: Optional[str] = None
) -> Optional[tuple[str, str, str, bool]]:
    """Return (subcontext, gaming_source, gaming_platform, headset_active) oder None.

    - PS5: gültige Nutzung ⇒ Gaming-Szenario. Nur ein belastbarer
      Classifier-Raw-Titel darf dessen Enum anwenden; ein unabhängiger
      PSN-/Player-Titel ist keine Klassifikation. R6: ausdrückliches Menü →
      immer gaming_default. Titel fehlt nur → letzten Subcontext der Session
      halten (sticky_gaming_sub), in einer neuen Session gaming_default.
    - Switch: gedockt ⇒ gaming_default (kein Titel-Signal).
    - PC: NUR über die Titel-Ebene — ETM-Raw vorhanden ∧ ≠ "No Game" (B2-Gate).
      pc_active (Plug) allein ist KEIN Gaming (das war der B2-Bug).
    """
    if ps5_in_use(inp):
        has_title = title_present(inp.ps5_raw)
        if has_title:
            sub = _sub_from_enum(inp.ps5_enum)
        elif sticky_gaming_sub is not None and not ps5_in_menu(inp.ps5_raw):
            # R6-Edge: Titel fällt WÄHREND der Session weg → sticky halten.
            sub = sticky_gaming_sub
        else:
            # R6: Menü oder neue Session ohne Titel → Kino, nicht grind.
            sub = SUB_GAME_DEFAULT
        return sub, GS_TV, GP_PS5, sub == SUB_GAME_HEADSET
    if inp.switch_dock:
        return SUB_GAME_DEFAULT, GS_TV, GP_SWITCH, False
    if title_present(inp.pc_raw):
        sub = _sub_from_enum(inp.pc_enum)
        return sub, GS_PC, GP_PC, sub == SUB_GAME_HEADSET
    return None


def ps5_without_game(
    inp: Inputs, sticky_gaming_sub: str | None, sticky_from_title: bool
) -> bool:
    """True, wenn in dieser PS5-Session gerade kein Spiel bekannt ist.

    Trennt Menü/Pending von einem klassifizierten Spiel mit PSN-Aussetzer. Beide
    können gaming_default ergeben, aber nur das Menü weicht Apple TV.
    """
    if title_present(inp.ps5_raw):
        return False
    return (
        ps5_in_menu(inp.ps5_raw)
        or sticky_gaming_sub is None
        or not sticky_from_title
    )


def hold_ps5_on(
    raw_on: bool,
    source_degraded: bool,
    hold_since: Optional[float],
    now: float,
    hold_s: float,
) -> tuple[bool, Optional[float]]:
    """OFF-Hold für `ps5_on` über Quell-Dropouts. Pure + testbar (FLEET-262).

    Symmetrisch zu ``gate_away``, aber als OFF- statt ON-Debounce: die Sony-
    PlayStation-``media_player``-Integration fällt beim Zocken periodisch ~30 s
    auf ``unavailable``; der gebundene core_devices-Master folgt (nicht watt-
    primär) auf ``unknown`` → ``raw_on`` bricht kurz ein und reißt das Gaming-
    Szenario samt Audio-/Licht-Kette ab.

    Solange der Einbruch NUR aus einer degradierten Quelle stammt
    (``source_degraded`` = Master/Player auf unknown/unavailable), wird ``on``
    bis ``hold_s`` seit dem letzten echten On gehalten. Ein SAUBERES Aus (Quelle
    meldet definit off → ``source_degraded`` False) räumt SOFORT — echtes
    Ausschalten beendet Gaming ohne Verzögerung. Wurde nie ein echtes On gesehen
    (``hold_since is None``), wird nichts erfunden.

    Return: ``(held_on, new_hold_since)`` — ``hold_since`` = Monotone des letzten
    echten On; Coordinator hält sie als Instanz-State.
    """
    if raw_on:
        return True, now
    if not source_degraded:
        return False, None
    if hold_since is None:
        return False, None
    if (now - hold_since) < hold_s:
        return True, hold_since
    return False, None


# --------------------------------------------------------------------------- #
# Streaming via Apple TV
# --------------------------------------------------------------------------- #
def detect_streaming(inp: Inputs, app_map: dict[str, str]) -> Optional[str]:
    # Context truth is broader than playback truth: native idle/paused with a
    # valid Apple-TV session is still streaming context. G10 below keeps only
    # actual playing eligible to displace gaming_grind or a PS5 without a game.
    if not appletv_in_use(inp):
        return None
    app = inp.atv_app_id
    if app is None:
        return SUB_STR_DEFAULT
    if app in APPLETV_SYSTEM_APPS:
        return None  # signalisiert Rollback aufs Pre-ATV-Szenario
    return app_map.get(app, SUB_STR_DEFAULT)


# --------------------------------------------------------------------------- #
# TV (Broadcast)
# --------------------------------------------------------------------------- #
def detect_tv(inp: Inputs) -> Optional[str]:
    if inp.tv_off or not (inp.tv_active or inp.tv_power):
        return None
    if inp.tv_source and inp.tv_source in TV_SOURCE_MAP:
        return TV_SOURCE_MAP[inp.tv_source]
    return SUB_TV_DEFAULT


# --------------------------------------------------------------------------- #
# Master-Entscheidung (nur Context — keine Volumes/Subwoofer, FLEET-5/34)
# --------------------------------------------------------------------------- #
def decide(
    inp: Inputs,
    app_map: Optional[dict[str, str]] = None,
    pre_atv: Optional[tuple[str, str]] = None,
    sticky_gaming_sub: Optional[str] = None,
    sticky_from_title: bool = True,
) -> MediaState:
    """Leitet den Media-Context aus den Roh-Quellen ab. Entscheidet keine Aktion.

    `pre_atv` = (context, subcontext) vor ATV-Aktivierung (System-App-Rollback);
    `sticky_gaming_sub` = letzter Gaming-Subcontext der laufenden PS5-Session
    (R6-Edge); `sticky_from_title` = dieser Wert stammt von einem klassifizierten
    Spiel, nicht vom Menü. Alles hält der Coordinator — die Funktion bleibt pure.
    """
    if app_map is None:
        app_map = DEFAULT_APPLETV_APP_MAP
    d = MediaState()
    reasons: list[str] = []

    # Quiet: nur Detection — schaltet KEIN Szenario (FLEET-31).
    quiet, qreason = evaluate_quiet(inp)
    d.quiet_mode = quiet
    d.quiet_mode_reason = qreason
    if quiet:
        reasons.append(f"quiet:{qreason}")

    devices = detect_devices(inp)
    d.device = devices[0] if devices else DEV_NONE

    # Presence-Gate: Abwesenheit deaktiviert JEDE aktive Medienlogik. Höchste
    # Priorität — überstimmt private_time/gaming/streaming/tv. Das Gerät bleibt
    # zur Observability erkannt (Cockpit sieht, dass z.B. der TV noch an ist),
    # aber Szenario→idle + entertainment_active=False signalisieren dem
    # Apply-Layer, laufende Musik/Entertainment zu stoppen. Die Away-Wahrheit ist
    # der debouncte core_state-Gate (`away_gated`); `unknown`/nicht gebunden
    # greift NICHT (kein Fehl-Stop bei Sensor-Aussetzern).
    d.presence_state = presence_state_from_away(inp.away_raw, inp.away_gated)
    d.presence_source = inp.presence
    if inp.away_gated:
        d.away_gate = True
        d.context = CTX_IDLE
        d.subcontext = SUB_NONE
        d.gaming_source = GS_NONE
        d.gaming_platform = GP_NONE
        d.headset_active = False
        d.entertainment_active = False
        reasons.append("away_gate")
        d.active_reasons = reasons
        return d

    # private_time hat höchste Szenario-Priorität (Lastenheft:
    # private_time > gaming > streaming/tv > idle). Zwei-Pfad-Modell (control#3).
    pe = evaluate_private(inp)
    d.private_time_active = pe.active
    d.private_source = pe.source
    d.private_reason = pe.reason
    d.private_blocked_reason = pe.blocked_reason
    if pe.active:
        d.context = CTX_PRIVATE
        d.subcontext = SUB_NONE
        reasons.append(f"private:{pe.reason}")
    elif inp.manual_nudge:
        d.subcontext = inp.manual_nudge
        if inp.manual_nudge.startswith("tv_"):
            d.context = CTX_TV
        elif inp.manual_nudge.startswith("streaming_"):
            d.context = CTX_STREAMING
        elif inp.manual_nudge.startswith("gaming_"):
            d.context = CTX_GAMING
        reasons.append(f"manual_nudge:{inp.manual_nudge}")

    if d.context == CTX_IDLE:
        # Apple-TV idle/paused may retain streaming context, but G10 keeps
        # actual playing as the only state that can displace gaming_grind or a
        # PS5 without a game (menu/pending, #36).
        # Private Time was already handled above.
        g = detect_gaming(inp, sticky_gaming_sub)
        stream_sub = detect_streaming(inp, app_map)
        ps5_idle = g is not None and g[2] == GP_PS5 and ps5_without_game(
            inp, sticky_gaming_sub, sticky_from_title
        )
        stream_beats_gaming = (
            appletv_playing(inp.atv_state)
            and stream_sub is not None
            and g is not None
            and (g[0] == SUB_GAME_GRIND or ps5_idle)
            and inp.foreground != DEV_PS5
        )
        foreground_stream = (
            stream_sub is not None and inp.foreground == DEV_APPLETV
            and (g is None or g[2] == GP_PS5)
        )
        if stream_beats_gaming or foreground_stream:
            d.context = CTX_STREAMING
            d.subcontext = stream_sub
            d.device = DEV_APPLETV
            if stream_beats_gaming:
                over = "ps5_menu" if ps5_idle else "grind"
                reasons.append(f"streaming_over_{over}:{inp.atv_app_id}")
            else:
                reasons.append("foreground:appletv")
        elif g is not None:
            sub, gs, gp, headset = g
            d.context = CTX_GAMING
            d.subcontext = sub
            d.device = {
                GP_PS5: DEV_PS5,
                GP_SWITCH: DEV_SWITCH,
                GP_PC: DEV_PC,
            }.get(gp, d.device)
            d.gaming_source = gs
            d.gaming_platform = gp
            d.headset_active = headset
            reasons.append(f"gaming:{gp}")
        else:
            if stream_sub is not None:
                d.context = CTX_STREAMING
                d.subcontext = stream_sub
                d.device = DEV_APPLETV
                reasons.append(f"streaming:{inp.atv_app_id}")
            elif (
                appletv_in_use(inp)
                and inp.atv_app_id in APPLETV_SYSTEM_APPS
            ):
                # System-App → Rollback aufs Pre-ATV-Szenario.
                if pre_atv is not None:
                    d.context, d.subcontext = pre_atv
                    reasons.append("atv_system_app_rollback")
                else:
                    d.context = CTX_IDLE
                    reasons.append("atv_system_app_no_prior")
            else:
                tv_sub = detect_tv(inp)
                if tv_sub is not None:
                    d.context = CTX_TV
                    d.subcontext = tv_sub
                    d.device = DEV_TV
                    reasons.append(f"tv:{inp.tv_source}")
                elif inp.homepods_playing or inp.denon_active:
                    # Reines Audio (HomePods-/Denon-Musik) ist KEIN Screen-Szenario
                    # → idle. Owner/Volume regelt media_policy über homepods_playing;
                    # entertainment_active bleibt false → kein Cinema/TV-Glare im Licht.
                    # (streaming = TV+AppleTV, §4.1 — Audio darf den Lichtkontext nicht
                    # auf Cinema kippen. FLEET-36 Cut-over hat den Fehlmapping aufgedeckt.)
                    d.context = CTX_IDLE
                    d.subcontext = SUB_NONE
                    reasons.append("audio_only_idle")
                else:
                    d.context = CTX_IDLE
                    d.subcontext = SUB_NONE

    d.entertainment_active = d.context in (CTX_TV, CTX_STREAMING, CTX_GAMING)
    d.active_reasons = reasons
    return d


# --------------------------------------------------------------------------- #
# Activity-Context-Feed (FLEET-255) — Media-Hälfte des Activity-States für
# core_state. Additiv: leitet aus dem BEREITS berechneten MediaState + den
# Roh-Inputs ab, ändert media_context/decide() nicht.
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class ActivityContext:
    """Ergebnis des Media-Activity-Feeds: State + Diagnose + Consumer-Attribute."""

    state: str
    reason: str
    hold_strength: str
    attrs: dict[str, Any]


def derive_activity_context(state: MediaState, inp: Inputs) -> ActivityContext:
    """Media-Hälfte des Activity-States für core_state (FLEET-255).

    Feed-interne Priorität: private_time > gaming > entertainment > music > idle.

    Der einzige inhaltliche Unterschied zu ``media_context``: reines Audio
    (HomePods playing / Denon active), das ``decide()`` bewusst als ``idle`` /
    ``audio_only_idle`` führt (Licht-/Scene-Schutz, §4.1), wird HIER als
    ``music`` sichtbar. Alle Screen-Szenarien werden 1:1 aus dem schon
    berechneten ``state`` übernommen — keine Zweit-Detektion.

    Der Away-Gate hat Vorrang (→ ``idle``), spiegelt ``media_context``: bei
    Abwesenheit ist die Medienlogik hart deaktiviert.

    Kein Rückgriff auf core_state ``activity_state`` oder ``presence_effective``
    — nur ``state`` (aus Roh-Media + rohem Away-Gate) und ``inp`` fließen ein.
    """
    music_active = bool(inp.homepods_playing or inp.denon_active)
    private_active = state.context == CTX_PRIVATE and not state.away_gate

    def _result(feed_state: str, reason: str, hold: str) -> ActivityContext:
        attrs = {
            "reason": reason,
            "hold_strength": hold,
            "device": state.device,
            "media_device": state.device,
            "media_context": state.context,
            "media_subcontext": state.subcontext,
            "gaming_platform": state.gaming_platform,
            "gaming_source": state.gaming_source,
            "private_time_active": private_active,
            "entertainment_active": bool(state.entertainment_active),
            "music_active": music_active,
            "homepods_playing": bool(inp.homepods_playing),
            "denon_active": bool(inp.denon_active),
        }
        return ActivityContext(feed_state, reason, hold, attrs)

    # Away-Gate zuerst: spiegelt media_context (alles idle bei Abwesenheit).
    if state.away_gate:
        return _result(ACTX_IDLE, "away_gate", HOLD_NONE)
    # private_time: reiche bestehende Erkennung (Stash-Streams/-Enum/Manual)
    # steckt schon in decide() → state.context == CTX_PRIVATE. Grund aus den
    # bestehenden active_reasons durchreichen.
    if state.context == CTX_PRIVATE:
        reason = next(
            (r for r in state.active_reasons if r.startswith("private:")),
            "private:context",
        )
        return _result(ACTX_PRIVATE, reason, HOLD_HARD)
    if state.context == CTX_GAMING:
        return _result(ACTX_GAMING, f"gaming:{state.gaming_platform}", HOLD_HARD)
    if state.context in (CTX_TV, CTX_STREAMING):
        return _result(ACTX_ENTERTAINMENT, f"entertainment:{state.context}", HOLD_SOFT)
    if music_active:
        reason = "music:homepods" if inp.homepods_playing else "music:denon"
        return _result(ACTX_MUSIC, reason, HOLD_SOFT)
    return _result(ACTX_IDLE, "idle", HOLD_NONE)
