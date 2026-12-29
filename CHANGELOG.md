# Changelog

## 0.14.11 — Laufender Fernseher bleibt nach Neustart erkannt

- War der Fernseher vor einem Neustart von Home Assistant an, gilt er danach
  sofort wieder als an. Bisher griff erneut der 20-Sekunden-Startschutz und es
  wurde kurz „nichts läuft“ gemeldet (Subwoofer ging aus und wieder an).
- Beim normalen Einschalten des Fernsehers bleibt alles wie bisher.
- Wirkt ab dem zweiten Neustart nach dem Update, weil der Zustand erst gemerkt
  werden muss.

## 0.14.10 — Etagentür und Anruf dämpfen sofort

- Geht die Etagentür auf oder klingelt das Festnetz, wird die Lautstärke ohne die
  bisherigen 2 Sekunden Wartezeit gedämpft. Das Ende wirkt genauso schnell.
- Gespräche am Festnetz zählen jetzt: Der Anrufsensor ist im Profil vorbelegt.
- Alles andere, zum Beispiel ein Wechsel der Bildquelle, läuft wie bisher.

## 0.14.9 — PS5-Menü gilt als Kino

- Ist die PS5 an und läuft kein Spiel, gilt jetzt der Kino-Modus. Die Musik läuft
  im PS5-Menü also nicht mehr weiter. Grund: Filme und Videos auf der PS5 lassen
  sich nicht zuverlässig vom Menü unterscheiden.
- Erst ein als Grind eingestuftes Spiel lässt die HomePods wieder laufen. Zurück
  im Menü gilt wieder Kino, auch direkt nach einem Grind- oder Headset-Spiel.
- Fällt der Spieltitel nur kurz aus, bleibt der Modus des laufenden Spiels.
- Läuft auf dem Apple TV etwas, während die PS5 nur im Menü steht, gewinnt
  weiterhin Apple TV. Zeigt der Fernseher die PS5, gewinnt die PS5.
- Das ersetzt die Menü-Regel aus 0.14.6.

## 0.14.8 — TV-Start mit Apple TV ohne Wartezeit

- Zeigt der LG beim Einschalten den Eingang Apple TV, gilt der TV-Kontext schon
  nach rund 2 Sekunden statt nach 22 Sekunden. Die Musik kann dadurch bereits im
  Apple-TV-Menü ausgehen.
- Ohne erkannte Quelle und bei anderen TV-Eingängen bleibt die Wartezeit von
  20 Sekunden bestehen. PS5 und Ausschalten verhalten sich wie bisher.

## 0.14.7 — Ignore PS5 rest-mode downloads in screen arbitration

- Confirmed TV off ends PS5 gaming and Apple TV streaming after the normal
  debounce, even while the console remains electrically active or the players
  still report playback. PS5 source grace and gaming holds clear on shutdown.
- A recognized LG input takes precedence over background PS5 power. With
  confirmed TV power and no recognized source, the PS5 player can still
  confirm a session. Unknown TV power retains the existing fallbacks.
- The media activity feed can return to idle or music so Core State, Light
  Policy and Media Policy receive the current context.

## 0.14.6 — Current-session PS5 title classification

- A PSN/media-player title no longer makes the independent Title Classifier enum
  valid. Only a present Classifier raw title may select `gaming_default`,
  `gaming_grind`, or `gaming_headset`.
- A new PS5 session without a resolved Classifier title keeps the existing R6
  `gaming_grind` fallback, so running HomePod music is not paused merely because
  the console or its menu became active.
- `Browsing the menu` is an explicit no-title sentinel. Valid title changes in
  the same session still reclassify immediately; `Diablo IV` with enum `1`
  remains `gaming_grind`.
- Tracking: `Levtos/benni_media_state#29`.

## 0.14.3 — Canonical Core-Devices activity attributes

- PC, PS5, Switch and Denon bindings now prefer a boolean Core-Devices
  `is_active` attribute over the outer Master state.
- Simple foreign sensors without `is_active` retain the existing state-based
  fallback.
- PC input construction, manual Private-Time PC-off clearing and cockpit
  observability share the same activity evaluation.

## 0.14.2 — Stable TV/Apple-TV/PS5 Source Arbitration

- Native Apple-TV-LAN-Quelle ist autoritativ für Power, Verfügbarkeit und
  Playback; MA bleibt Routing-/Metadatenquelle.
- `tv_candidate` wird als Rohsignal in das 20-s-TV-Startschutzfenster geführt;
  erst danach entsteht ein bestätigter TV-Kontext.
- TV-Watt-Fallback nutzt 50 W und TV-Starts erhalten ein 20-s-
  Stabilitätsfenster.
- Apple TV und PS5 bleiben vor TV-WebOS/Watt; `playing`, `paused` und `idle`
  dürfen gültigen Streaming-Kontext markieren, aber nur `playing` verdrängt
  nach G10 den Gaming-Grind und keine dieser Zustände startet automatisch Musik.
- Referenzen: `benni_media_state#21`, `benni-core-devices#41`.

## 0.12.0 — Media Activity Context Feed (Producer-first für core_state)

- **`sensor.benni_media_state_activity_context`** neu: additiver Media-Activity-Feed,
  der die Media-Hälfte des Activity-States für core_state liefert. States:
  `private_time`, `gaming`, `entertainment`, `music`, `idle`. Feed-interne
  Priorität: `private_time` > `gaming` > `entertainment` > `music` > `idle`.
- Der einzige inhaltliche Unterschied zu `media_context`: reines Audio
  (HomePods playing / Denon active), das dort bewusst `idle` / `audio_only_idle`
  bleibt (Licht-/Scene-Schutz), wird im neuen Feed als `music` sichtbar.
- **Bestehende Outputs unverändert.** `media_context`, `media_subcontext`,
  `media_device`, `gaming_source`, `gaming_platform`, `entertainment_active`,
  `away_gate`, `quiet_mode(_reason)` und `private_time_manual` behalten Verhalten.
- Diagnose-/Consumer-Attribute am neuen Sensor: `reason`, `hold_strength`
  (`hard`/`soft`/`none`), `device`, `media_device`, `media_context`,
  `media_subcontext`, `gaming_platform`, `gaming_source`, `private_time_active`,
  `entertainment_active`, `music_active`, `homepods_playing`, `denon_active`;
  optional `title`/`artist`/`game_title`/`source_app`, sofern ohne neue
  Roh-Bindung verfügbar.
- **Kein core_state-Change in diesem Release** (Producer-first, FLEET-255). Der
  Feed hängt NICHT von core_state `activity_state` und NICHT von
  `presence_effective` ab — nur von Roh-Media + rohem Away-Gate.

## 0.11.1 — ETM-Idle-Sentinel "idle" als „kein Titel" (Bias-Light-Fix)

- **Fix falsches `gaming:pc` → Bias Light (live 2026-07-03):** `title_classifier`
  v2.11.0 zeigt den PC-Raw-Sensor im Leerlauf jetzt als konfigurierbaren Sentinel
  `"idle"` (statt `unknown`). Der PC-Gaming-Gate läuft **nur** über die Titel-Ebene
  (`title_present(pc_raw)`), und `NO_TITLE_VALUES` kannte `"idle"` nicht → der
  Leerlauf-String wurde als echter Titel gewertet → `gaming:pc` →
  `entertainment_active` → plug_policy schaltete das Bias Light ein, obwohl der PC
  nur idle war (Enum blieb korrekt 0).
- **`"idle"` in `NO_TITLE_VALUES` aufgenommen** — zählt jetzt wie
  `"No Game"`/`unknown`/leer als „kein Titel". Reiner Consumer-seitiger
  Contract-Fix; keine Logik-Änderung sonst. Regression-Tests ergänzt.

## 0.11.0 — Nativer Private-Time-Schalter (kein input_boolean/YAML mehr)

- **`switch.<profil>_media_state_private_time_manual`** neu: integration-eigene
  Schalt-Entität für den manuellen private_time-Trigger (Dating/Besuch,
  FLEET-44). Ersetzt den externen `input_boolean.media_private_time_manual`
  (verschwunden seit gestern) — nativ, kein YAML-Helfer, kein externes Binding.
  Zustand coordinator-backed + über RestoreEntity persistent.
- **Auto-Löschung** (FLEET-98) von media_apply hierher gezogen: der Latch räumt
  sich beim Einschlafen (bio_state-Flanke) und nach Timeout (4 h) selbst.
- Externes `private_manual_entity`-Binding entfernt (WATCH-Keys + Prefill) → die
  `[missing]`-Bindungsprobleme im Diagnostics-Tab verschwinden.
- NB: unberührt von der Nintendo Switch (`sensor.benni_master_switch`).

## 0.10.1 — Away aus presence_personal ableiten (stabile Entity-ID)

- **Hotfix zu 0.10.0.** Der in 0.10.0 eingeführte Slot `away_source_entity` zeigte
  auf `binary_sensor.benni_core_state_away` — der reale Entity-Slug ist aber
  geräteabhängig (die core_state-Devices sind zu „System …" umbenannt → neue
  Entitäten erben `system_`-Präfix, z.B. `binary_sensor.system_benni_core_state_presence_away`).
  Damit war die Bindung `[missing]` → `presence_state=unknown` → Policy blockte
  die Musik-Baseline (Musik blieb aus).
- Fix: `away_source_entity` **entfernt**. media_state leitet den Away-Gate jetzt
  strikt aus core_states `presence_personal`-Enum ab (`abwesend` → away;
  `zuhause`/`bei_eltern` → home; sonst kein Gate) — stabile, saubere Entity-ID
  (`sensor.benni_core_state_presence_personal`), retained seit core_state v0.6.0.
  Immer noch EIN Presence-Owner (core_state), nur an der robusteren Quelle.
- ON-Debounce (`gate_away`, 25 s) unverändert. Output-Contract unverändert.

## 0.10.0 — Echo core_state presence (one owner) + Away-Debounce

- **Keine eigene home/away-Klassifikation mehr.** `PRESENCE_HOME_STATES`/
  `PRESENCE_AWAY_STATES` und `classify_presence` entfernt. media_state
  konsumiert stattdessen die kanonische Fleet-Entscheidung
  `binary_sensor.benni_core_state_away` (core_state ≥ v0.6.0) über den neuen
  Slot `away_source_entity`. Damit gibt es genau EINEN Owner der
  Presence-Semantik — das behebt die `bei_eltern`-Fehlklassifikations-Klasse an
  der Wurzel (core_state kodiert bei_eltern bereits als home/off).
- **ON-Debounce** (`AWAY_DEBOUNCE_SECONDS`, 25 s): Away muss stabil anliegen,
  bevor das Media-Gate greift — ein transienter Away-Dip reißt die Audio-Kette
  nicht mehr ab (Defense-in-Depth; die HA-Restart-Flap-Wurzel ist in
  core_state v0.6.0 behoben). Rückkehr (→home) wirkt sofort.
- Contract der Ausgabe-Entities (`presence_state`, `presence_source`,
  `away_gate`) unverändert → policy/apply-Bindings brauchen keine Änderung.
  `presence_entity` (presence_personal) bleibt gebunden, dient jetzt nur noch
  der Roh-Quellen-Anzeige (`presence_source`).

## 0.9.1 — bei_eltern is Media Home-Equivalent

- Treat raw presence `bei_eltern` as media home-equivalent instead of away.
- Keep Away-Gate behavior for real absence (`abwesend`/`not_home`/generic away
  values), but do not stop music just because Benni is at the parents.
- Align Media State with the context/plug Lastenheft direction: `bei_eltern`
  is not an Away-Cut trigger.

## 0.9.0 — FLEET-212: Presence-Away-Gate + Config-Domain-Split

- **Presence-Gate:** `logic.decide` konsumiert jetzt core_state
  `presence_personal` als harten Gate mit höchster Priorität. Bei Abwesenheit
  (`abwesend`/`bei_eltern`/`not_home`/…) → Szenario auf `idle`,
  `entertainment_active=False`, Gaming-Felder geräumt → der Apply-Layer stoppt
  laufende Musik/Entertainment, statt weiterzufahren. `bei_eltern` zählt als
  away (physisch nicht am Wohnzimmer-Media). `unknown`/nicht gebunden greift
  NICHT (kein Fehl-Stop bei Sensor-Aussetzern).
- **Neue sichtbare Entitäten:** `sensor.<profil>_media_state_presence_state`
  (`zuhause`/`abwesend`/`unknown`, mit `presence_source`- und
  `away_gate`-Attribut) + `binary_sensor.<profil>_media_state_away_gate`. Der
  Haupt-`Media Context`-Sensor spiegelt `presence_state`/`presence_source`/
  `away_gate` zusätzlich als Attribut (Diagnose).
- **Config-Domain-Fix:** Apple TV sauber in zwei Slots getrennt — nativer
  `appletv_player_entity` (media_player) + `appletv_master_entity` (sensor,
  core_devices-Master). Vorher trug EIN media_player-gefiltertes Feld den
  Master-Sensor `sensor.benni_master_appletv` → Options-Flow lehnte ihn als
  falsche Domain ab. Selektor-Domains laufen jetzt über den HA-freien Contract
  `source_domain_filter` (Player→`media_player`, Master→`sensor`/
  `binary_sensor`), pure testbar.
- **Coordinator:** Apple-TV-Aktiv-Wahrheit primär aus dem Master (`is_active` +
  `app_id`/`player_state`), nativer Player nur Fallback (spiegelt `_tv_active`).
  Legacy-Repoint `media_player.living_appletv → master` entfernt (der Player ist
  jetzt ein eigener Slot).
- Tests: `test_presence.py` (Gate/Klassifikation) + `test_flow_domains.py`
  (Selektor-Domain-Contract); `test_rebind.py` an den ATV-Split angepasst.
  51 Tests grün.

## 0.8.2 - FLEET-147: AppleTV Master ReBind

- Repoint Benni AppleTV source defaults and saved raw/legacy AppleTV bindings to `sensor.benni_master_appletv`.
- Treat the Core-Devices AppleTV Master `idle` activity enum as the old player `paused` state for streaming detection and device priority.
- Keep Cockpit AppleTV app/title observability compatible with both raw player and master attributes.

## 0.8.1 - Master ReBind

- Repointed Benni profile active-source defaults from obsolete
  `sensor.benni_device_*` Core-Devices outputs to the existing device masters
  (`sensor.benni_master_pc`, `ps5`, `switch`, `denon`).
- Kept TV on `sensor.benni_master_tv` as the primary `is_active` source and
  stopped auto-binding the legacy TV active fallback.
- Added legacy entity normalization so saved ConfigEntry data/options that
  still contain old active-source IDs resolve to the corresponding master.
- Updated config/options labels and added HA-free guardrail tests for the
  master-backed defaults.

## 0.7.2 — Switch-Steckdose vorübergehend ignoriert (Stopgap)

- **Entscheidung:** Der 120-s-Latch aus 0.7.1 war auf Schätzdaten gebaut. Echte
  Playing-Watt der Switch-Steckdose fehlen / widersprechen sich (Lastenheft
  „Logik" idle ≤20/active ≥50 W mit nicht existierender Entität
  `sensor.switch_nintendo_power`; Recorder 21 Tage nie über 3 W). Bis echte
  idle/playing-Werte aus `sensor.living_switch_plug_power` vorliegen, wird
  geraten — also wird die Switch-Steckdose vorerst NICHT als Kontext-Quelle
  genutzt.
- **`switch_dock` hart auf False** in `_build_inputs` (mit Verweis FLEET-95).
  Der Roh-State bleibt im Cockpit sichtbar (`devices.switch.ignored=True`),
  treibt aber keine Entscheidung mehr → kein Radio-Churn.
- **Latch zurückgebaut:** `logic.latch_rising_edge`, `switch_latch_seconds`,
  Coordinator-Timer und Tests aus 0.7.1 wieder entfernt.
- **Re-Enable (FLEET-95):** beim nächsten echten Docken Watt mitschneiden,
  `watt_threshold_on` in core_devices datenbasiert setzen, Switch hier wieder
  als Quelle aktivieren + Entity-Namen sauberziehen (Excel-Logik veraltet).

## 0.7.1 — switch_dock Anstiegs-Latch (Radio-Churn-Fix)

- **Bug:** Die Switch-Steckdose pulst im Standby periodisch kurz (≈3–5 W, bis
  ~71 s beobachtet). core_devices' `watt_primary` flippt `powered` sofort beim
  ersten Tick über Schwelle (kein Anstiegs-Filter), `switch_dock` wurde True →
  Kontext kippte auf `gaming` → media_apply stoppte/restartete den Radio-Stream.
- **Workaround:** Anstiegs-Latch auf `switch_dock` — der Plug muss
  `switch_latch_seconds` (Default **120 s**, deckt die 71-s-Pulse ab)
  DURCHGEHEND Last melden, bevor `switch_dock=True` durchgereicht wird. Fallende
  Flanke folgt sofort. Reine Mechanik in `logic.latch_rising_edge` (HA-frei,
  7 neue Tests); Coordinator hält nur Zustand + Timer (Re-Eval aufs Latch-Ende,
  da das Roh-Signal während eines Pulses kein Event liefert).
- **Option:** `switch_latch_seconds` (über Entry-Options/-Data überschreibbar).
- Cockpit-Matrix zeigt `dock_pending`/`dock_latched`.
- **Hinweis:** Eigentlicher Fix gehört nach core_devices (generischer
  min-on-Filter im `watt_primary`) — als FLEET-Ticket für den Rewrite erfasst.

## 0.2.0 — Phase 3: Context-Extraktion (FLEET-30)

- **logic.py-Carve** aus `bennis_toolbox/benni_media_context`: detect_devices,
  detect_gaming, detect_streaming, detect_tv + Context-Teil von decide.
  Policy-Teile (Volumes, Subwoofer, Orchestratoren) bewusst NICHT übernommen
  (→ benni_media_policy, FLEET-34).
- **B2-Gate FINAL:** PC-Gaming ⇔ ETM-Raw-Titel vorhanden ∧ ≠ „No Game"
  (Titel-Ebene); Enum wählt nur den Sound-Mode-Subcontext (0=default,
  1=grind, 2=headset) — „Enum ≥ 1"-Gate verworfen (Enum 0 = gültiges Spiel).
- **R6:** PS5 an + Titel leer (Menü) → gaming_grind; Titel-Wegfall WÄHREND
  der Session → letzter Subcontext sticky (Coordinator-Zustand).
- **Quiet entkoppelt (FLEET-31):** quiet_mode/_reason als reine Detection
  (extern ▶ Anruf ▶ Tür ▶ Musik-Enum-Mute ▶ Activity) — schaltet KEIN
  Szenario mehr (Toolbox-Kopplung quiet → private_time gestrichen).
- **private_time mit eigener Trigger-Quelle (FLEET-31):** Stash-Streams > 0
  ODER ETM-Stash-Enum ≥ 1 (FLEET-43) ODER manueller Schalter; Priorität
  private > gaming > streaming/tv > idle.
- Volles Context-Quellmodell als CONF-Slots (TV/ATV/PS5/Switch/PC/Denon/
  HomePods + ETM-Raw/Enum + Quiet + private-Trigger), `PROFILE_PREFILL[benni]`
  mit den Live-IDs der Einhornzentrale befüllt.
- Debounce (Default 4 s, Option) statt Sofort-Recompute je State-Change.
- 28 neue pure-logic-Tests (B2, R6, Quiet-Entkopplung, private-Trigger,
  Prioritäten, ATV-Rollback) — 30 gesamt grün.

## 0.1.0 — scaffold

### Realign (Step 1.5 — gelockte Profil-Mechanik, FLEET-29 / FLEET-31)

- Device-Name **profil-getrieben** (`{label} Media State`) → Entity-Slug
  `<profil>_media_state_*` (benni/eltern), `suggested_object_id` entfernt.
- Profil-Config + Auto-Bind 1:1 aus `benni_core_state`: Add-Flow `user`
  (Profil-Select) → `entities` (Override-only-Storage), `coordinator._entity_id`
  (options ▶ data ▶ PROFILE_PREFILL[profile]), Existenz-Filter im Prefill.
- unique_id domain+entry-scoped (`{DOMAIN}_{entry_id}_{key}`); Single-Instance
  via `_async_current_entries()`.
- WS `get_status` um `profile` / `profile_label` ergänzt.
- **Quiet bleibt L1 (FLEET-31):** `quiet_mode` + `quiet_mode_reason` ins Roster
  aufgenommen (Stubs; Detection in Phase 3).
- event-driven Coordinator beibehalten (kein 30-s-Poll wie core_state).


- Step-1-Scaffold: lauffähiges, leeres Skeleton der Integration.
- Profil-Hub (benni/eltern) + Auto-Bind (Override ▶ Profil-Map ▶ leer).
- Single-Instance Config-Flow (unique_id `benni_media_state_singleton`) + Options-Menü-Gerüst.
- DataUpdateCoordinator (event-driven, kein Polling) mit HA-freier `logic.decide()`-Stub.
- Entity-Roster (Sensoren + Binary-Sensoren) aus `coordinator.data`, stabile Defaults.
- WebSocket-Command `benni_media_state/get_status` + Vanilla-Debug-Panel.
- Smoke-Tests grün. **Keine Fachlogik portiert.**
