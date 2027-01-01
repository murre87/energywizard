"""Bryggan mellan Core och planeringen som egen process (steg 4b av uppdelningen, docs/uppdelning/PLAN.md).

Tre lägen, valda med miljövariabeln EW_PLANNER_MODE:

  local   (standard)  Planeringen körs i processen precis som förut. Bryggan gör ingenting.
  remote              Planeringens egen process (planner_service.py) styr. Core skickar indata OCH motorns tillstånd, och beslutet därifrån används.
                      Motorn i Core körs ändå varje varv: den håller tillståndet och är reserven. Svarar tjänsten inte i tid, eller är svaret ogiltigt
                      (andra nycklar än den gamla vägens), används den gamla vägens beslut för det varvet. Skillnader mellan de två loggas.
  shadow              Planeringen körs i processen och är fortfarande den som styr. Samma indata skickas dessutom (i bakgrunden) till planerarens egna
                      process (planner_service.py), och de två besluten jämförs. Skillnader loggas. Inget i beslutet eller styrningen påverkas.

Bryggan får aldrig störa huvudloopen: den väntar aldrig på tjänsten, ett fel i den fångas och räknas, och evaluate() returnerar alltid exakt det
beslut den gamla vägen gav. Tjänsten startas som en underprocess och startas om vid behov (högst en gång per 30 s och fem gånger i timmen). Efter
varje start jämförs de första svaren separat (uppvärmning), eftersom den nya motorn börjar utan historik medan den gamla har sin."""
import atexit
import json
import math
import os
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import contracts
import parity
import plan_contract
import planner_throttle

MODES = ("local", "shadow", "remote")
MAX_RESPONSE_BYTES = 2_000_000
SERVICE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "planner_service.py")


def _http_post(base_url, path, wire, timeout, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"http://127.0.0.1:{base_url}{path}" if isinstance(base_url, int) else f"{str(base_url).rstrip('/')}{path}"
    req = urllib.request.Request(url, data=json.dumps(wire, allow_nan=False).encode("utf-8"),
                                 headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(f"planerarsvaret är större än {MAX_RESPONSE_BYTES} byte - avvisas")
        return json.loads(raw.decode("utf-8"))


DEFAULT_CLOUD_PLANNER_URL = "https://energywizzard.profitalgos.com/planner"


def _http_error_text(e):
    """HTTP-fel med kort svarskropp: kroppen är enda spåret till rotorsaken
    vid t.ex. HTTP 500 från molnplaneraren (Anton varv 12). Aldrig header."""
    try:
        body = e.read().decode("utf-8", "replace").strip().replace("\n", " ")[:200]
    except Exception:
        body = ""
    return f"HTTPError: HTTP {e.code}" + (f": {body}" if body else "")


def _saved_remote_config():
    """Läser sparad molnoptimerare ur ew_settings (från 1-klicksregistreringen i dashboarden)."""
    try:
        import ew_settings
        if ew_settings.get("planner_opt_out") is True:
            return None          # avstängt är avstängt, även om en nyckel ligger kvar
        tok = str(ew_settings.get("planner_token") or "").strip()
        if not tok:
            return None
        # Självläkning för hus som redan roterat via e-postregistreringen:
        # nya nyckeln sparades då bara i portal_signup.api_key medan
        # planner_token blev kvar gammal/död. Skiljer de sig är portal-
        # nyckeln den nyaste (auto-registreringen sparar alltid samma i
        # båda). Avstängd molnplanering (opt-out) respekteras alltid.
        portal = ew_settings.get("portal_signup")
        portal_key = str(portal.get("api_key") or "").strip() if isinstance(portal, dict) else ""
        if portal_key and portal_key != tok:
            tok = portal_key
        mode = str(ew_settings.get("planner_mode") or "remote").strip().lower()
        url = str(ew_settings.get("planner_url") or DEFAULT_CLOUD_PLANNER_URL).strip().rstrip("/")
        return (mode if mode in MODES else "remote", url, tok)
    except Exception:
        return None


def honest_remote(actions, state):
    """Remote-beslutet får inte ljuga om bilen (Anton/odlan 2026-12-16).

    Den lokala vägen säger ärligt "laddfönstret är öppet men bilen drar
    ingen ström" när laddboxen mäter ~0 kW; remote-planeraren sa ändå
    "Elbil laddas" och blockerade spabadet för en full Kia utan SOC.
    Här rättas bara det mätningen bevisar: texten vid ~0 kW, och 0 A till
    en bil laddboxen sagt completed om. Spabadets mål höjs aldrig här -
    eco-golvet står kvar, bara bilskälet tas bort ur texten."""
    if not isinstance(actions, dict) or not isinstance(state, dict):
        return actions
    try:
        drawing = float(state.get("ev_power_kw") or 0) > 0.3 or float(state.get("ev_actual_a") or 0) >= 6
    except (TypeError, ValueError):
        drawing = False
    completed = [c for c in (state.get("car_ids") or [])
                 if state.get(f"{c}_charge_completed")]
    for car_id in completed:
        if f"{car_id}_limit_a" in actions:
            actions[f"{car_id}_limit_a"] = 0
    log = actions.get("log")
    if isinstance(log, list):
        out = []
        for line in log:
            if isinstance(line, str) and not drawing:
                line = line.replace(
                    "Elbil laddas och el köps från nätet.",
                    "Laddfönster för elbilen är öppet men bilen drar ingen ström just nu, och el köps från nätet.")
                line = line.replace(
                    "Bilen laddas. Pausar badets uppvärmning",
                    "Laddfönster för elbilen är öppet men bilen drar ingen ström just nu. Pausar badets uppvärmning")
            if isinstance(line, str) and completed and "(SPA)" in line and (
                    "Blockerar spabadsvärme" in line or "Pausar badets uppvärmning" in line):
                line = ("🛁 Prio 4 (SPA): Bilen är klar enligt laddboxen och drar ingen ström, "
                        "så badet blockeras inte av bilen. Det hålls kvar på eco-golvet den här kvarten.")
            elif isinstance(line, str) and completed and "Laddar enligt schema" in line:
                line = ("🚗 Prio 3 (EV Plan): Bilen är klar enligt laddboxen - ingen laddning "
                        "planeras förrän kabeln kopplats ur och i igen.")
            elif isinstance(line, str) and not drawing and "Laddar enligt schema" in line:
                # Inget completed-bevis, men mätningen säger ~0 kW: fönstret
                # är öppet, bilen laddar inte just nu. Utan SOC kan den vara
                # full - det påstår vi inte (Anton varv 12: UI:t sa "Laddar
                # enligt schema 16A" samtidigt som ev_power_kw var 0).
                _no_soc = any(state.get(f"{c}_soc") is None for c in (state.get("car_ids") or []))
                line = line.replace(
                    "Laddar enligt schema",
                    "Laddfönster enligt schema, men bilen drar ingen ström just nu"
                    + (" (SOC saknas, kan vara full)" if _no_soc else ""))
            out.append(line)
        actions["log"] = out
    return actions


# Rimlighetsgränser per fält för remote-beslut (buggjakt 2026-12-18 punkt 28).
# Förut validerades bara nyckelmängden: null/NaN/inf/9999 accepterades och
# användes i styrningen. Gränserna är generösa mot verkliga hus (schema i
# contracts/planner-decision.schema.json) men stoppar orimliga värden.
_NUMERIC_BOUNDS = {
    "pump_target_temp": (5.0, 35.0),        # börvärde inne, °C
    "heat_feedback_sp": (5.0, 35.0),
    "water_target_temp": (20.0, 80.0),      # varmvatten, °C
    "hw_ml_start": (20.0, 80.0),
    "spa_target": (5.0, 42.0),              # spabad, °C
    "solar_limit_pct": (0.0, 100.0),
    "heat_ml_rate": (-100.0, 100.0),
}
_BOOL_FIELDS = {"pump_run_water", "spa_eco", "spa_solar_boost_active",
                "house_solar_active", "space_heat_price_high"}
_NULLABLE_FIELDS = {"solar_order"}          # + <bil>_set_phases (schema)
_SOLAR_ORDER_VALUES = {"battery", "ev", "spa", "hotwater", "house"}


def _check_number(path, value, lo, hi, problems):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        problems.append(f"{path} är inte ett tal")
    elif not math.isfinite(value):
        problems.append(f"{path} är inte ändligt")
    elif not lo <= value <= hi:
        problems.append(f"{path}={value} utanför {lo}-{hi}")


def validate_remote_decision(remote, local) -> list:
    """Problemlista för ett remote-beslut mot det lokala beslutets form.

    Tom lista = ok. Null där lokalt har ett värde, NaN/inf var som helst,
    fel typ och orimliga börvärden/gränser avvisas; anroparen använder då
    det lokala beslutet och loggar felet ärligt (aldrig fake-success).
    """
    problems = []
    if not isinstance(remote, dict):
        return ["svaret är inte ett objekt"]
    if set(remote) != set(local or {}):
        # Nyckeldiffen i loggen: utan den gick det inte att se VARFÖR varje
        # varv avvisades (nattkontroll 2026-12-27: trial_days_left/state).
        extra = sorted(set(remote) - set(local or {}))
        missing = sorted(set(local or {}) - set(remote))
        problems.append(
            "andra nycklar än den gamla vägens"
            + (f" (extra: {', '.join(extra)})" if extra else "")
            + (f" (saknas: {', '.join(missing)})" if missing else ""))
        return problems
    for key, value in remote.items():
        ref = (local or {}).get(key)
        if value is None:
            if ref is not None and key not in _NULLABLE_FIELDS \
                    and not key.endswith("_set_phases"):
                problems.append(f"{key} är null")
            continue
        if key in _NUMERIC_BOUNDS:
            _check_number(key, value, *_NUMERIC_BOUNDS[key], problems)
        elif key.endswith("_limit_a"):
            _check_number(key, value, 0.0, 32.0, problems)
        elif key in _BOOL_FIELDS or key.endswith("_panic"):
            if not isinstance(value, bool):
                problems.append(f"{key} är inte sant/falskt")
        elif key.endswith("_set_phases"):
            if value not in (1, 3):
                problems.append(f"{key}={value!r} är inte 1/3/null")
        elif key in ("pump_mode", "heat_feedback_for_mode"):
            if value not in ("CHEAP", "EXPENSIVE"):
                problems.append(f"{key}={value!r} är okänt läge")
        elif key == "solar_order":
            if not isinstance(value, list) or len(value) > 5 or \
                    any(v not in _SOLAR_ORDER_VALUES for v in value) or \
                    len(set(value)) != len(value):
                problems.append("solar_order är ogiltig")
        elif key == "electric_heat_targets":
            if not isinstance(value, dict) or len(value) > 64:
                problems.append("electric_heat_targets är ogiltig")
            else:
                for zone, target in value.items():
                    _check_number(f"electric_heat_targets.{zone}", target,
                                  5.0, 35.0, problems)
        elif key == "ev":
            if not isinstance(value, dict):
                problems.append("ev är inte ett objekt")
            else:
                for car, spec in value.items():
                    if not isinstance(spec, dict):
                        problems.append(f"ev.{car} är inte ett objekt")
                        continue
                    if "limit_a" in spec:
                        _check_number(f"ev.{car}.limit_a", spec["limit_a"],
                                      0.0, 32.0, problems)
                    if "panic" in spec and not isinstance(spec["panic"], bool):
                        problems.append(f"ev.{car}.panic är inte sant/falskt")
                    if spec.get("set_phases") not in (1, 3, None):
                        problems.append(f"ev.{car}.set_phases är ogiltig")
        elif key == "solar_info":
            if not isinstance(value, dict):
                problems.append("solar_info är inte ett objekt")
            else:
                for load, spec in value.items():
                    if not isinstance(spec, dict):
                        problems.append(f"solar_info.{load} är inte ett objekt")
                        continue
                    if "min_w" in spec:
                        _check_number(f"solar_info.{load}.min_w", spec["min_w"],
                                      0.0, 200000.0, problems)
                    for flag in ("active", "wants"):
                        if flag in spec and not isinstance(spec[flag], bool):
                            problems.append(f"solar_info.{load}.{flag} är inte sant/falskt")
        elif key == "log":
            if not isinstance(value, list) or len(value) > 200 or \
                    any(not isinstance(v, str) or len(v) > 2000 for v in value):
                problems.append("log är ogiltig")
        elif isinstance(ref, bool):
            if not isinstance(value, bool):
                problems.append(f"{key} är inte sant/falskt")
        elif isinstance(ref, (int, float)):
            # Okänt numeriskt fält: ändligt och inte absurt (9999-stopp).
            _check_number(key, value, -100000.0, 100000.0, problems)
        elif isinstance(ref, str) and not isinstance(value, str):
            problems.append(f"{key} är inte text")
    return problems


class Bridge:
    def __init__(self, mode=None, port=None, spawn=True, timeout=3.0, warmup=8, report_every_s=900.0, clock=time.monotonic, popen=subprocess.Popen, post=None,
                 echo=print, url=None, token=None, throttle=None):
        self._explicit_mode = mode is not None or bool(os.environ.get("EW_PLANNER_MODE", "").strip())
        self._custom_post = post
        mode = (mode if mode is not None else os.environ.get("EW_PLANNER_MODE", "local")).strip().lower()
        if mode not in MODES:
            echo(f"⚠️ Planerare: okänt läge '{mode}' (EW_PLANNER_MODE), kör local.")
            mode = "local"
        self.mode = mode
        self.port = int(port if port is not None else os.environ.get("EW_PLANNER_PORT", "8610"))
        remote_url = (url if url is not None else os.environ.get("EW_PLANNER_URL", "")).strip()
        self.token = (token if token is not None else os.environ.get("EW_PLANNER_TOKEN", "")).strip()
        self.url = remote_url.rstrip("/") if remote_url else f"http://127.0.0.1:{self.port}"
        self.spawn = False if remote_url else spawn
        self.timeout, self.warmup_n, self.report_every_s = timeout, warmup, report_every_s
        self._clock, self._popen, self._echo = clock, popen, echo
        self._post = post or (lambda path, wire: _http_post(self.url, path, wire, self.timeout, token=self.token or None))
        self._proc, self._starts, self._last_start, self._starting_until = None, [], None, 0.0
        self._warm = warmup
        self._pending = None
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ew-planner") if mode == "shadow" else None
        self._lock = threading.Lock()
        self._last_print, self._last_report = {}, clock()
        self._evidence_kind, self._evidence_at = None, -1e9   # bevis till UI:t (#1119), högst var 5:e minut
        self._last_settings_check = -1e9
        self.stats = {"mode": mode, "submitted": 0, "identical": 0, "diffs": 0, "warmup_diffs": 0, "errors": 0, "skipped": 0, "restarts": 0,
                      "last_diff": None, "last_error": None, "remote": 0, "fallback": 0, "invalid": 0}
        # Glesare anrop (planner-lärdom 6): A/B-flagga, skugga (compare)
        # först för Emil+Anton, off för alla andra tills det är bevisat.
        self._throttle_mode = throttle if throttle in planner_throttle.MODES \
            else planner_throttle.mode()
        self._throttle = planner_throttle.Throttle()
        self._cached_remote = None
        self._cached_valid_until = None   # monotonic deadline: cachad plan får aldrig återanvändas efter valid_until
        self.stats["throttle"] = self._throttle_mode
        if not self._explicit_mode:
            self._refresh_from_settings(force=True)
        if self.mode != "local" and self.spawn:
            atexit.register(self.close)                  # tjänsten som bryggan startat ska följa med när Core stannar

    def _refresh_from_settings(self, force=False):
        """Plockar upp nyckel sparad av 1-klicksregistreringen i webdashboard utan omstart."""
        if self._explicit_mode or self._custom_post is not None:
            return
        now = self._clock()
        if not force and now - self._last_settings_check < 30.0:
            return
        self._last_settings_check = now
        saved = _saved_remote_config()
        if not saved:
            if self.mode != "local" or self.token:
                # Token borttagen/utloggad: den gamla nyckeln får inte leva
                # kvar i minnet och fortsätta användas.
                self.mode, self.token = "local", ""
                self.stats["mode"] = "local"
                self._echo("🧭 Planerare: molnnyckeln är borttagen - lokal planering styr.")
            return
        mode, url, tok = saved
        if mode != self.mode or url != self.url or tok != self.token:
            self.mode = mode
            self.url = url
            self.token = tok
            self.spawn = False
            self.stats["mode"] = mode
            self._post = lambda path, wire: _http_post(self.url, path, wire, self.timeout, token=self.token or None)
            self._echo(f"🧭 Planerare: kopplade på molnoptimeraren ({self.url}) automatiskt.")

    # ---- huvudloopen ----
    def evaluate(self, engine, state):
        """local: den gamla vägens beslut. shadow: samma, och indata skickas dessutom vidare i bakgrunden. remote: planeringens process styr, den
        gamla vägen är reserv."""
        self._refresh_from_settings()
        if self.mode == "local":
            return engine.evaluate(state)
        now = self._clock()
        self._would_skip = (
            self._throttle_mode != "off"
            and (self.mode == "shadow" or self._cached_remote is not None)
            and not self._throttle.should_call(state, now))
        if self._cached_remote is not None and self._cached_valid_until is not None \
                and now >= self._cached_valid_until:
            # Gammal plan: förlängs aldrig tyst. Anropa planeraren igen;
            # svarar den inte styr den lokala grunden varvet.
            self._cached_remote = None
            self._cached_valid_until = None
            self._would_skip = False
        if self._throttle_mode == "on" and self._would_skip \
                and self.mode == "remote":
            actions = engine.evaluate(state)
            cached = self._cached_remote
            if set(cached) == set(contracts.decision_to_wire(actions)):
                # Planen är oförändrad: återanvänd beslutet, anropa inte.
                # Ärlighetsrättningen körs mot aktuellt läge som vanligt.
                self._throttle.note_reused()
                self.stats["throttle_reused"] = self._throttle.stats["reused"]
                import copy
                return honest_remote(copy.deepcopy(cached), state or {})
            self._would_skip = False   # beslutets form ändrades: anropa direkt
        body = None
        try:
            body = self._request(engine, state)          # indata och tillstånd FÖRE beslutet: motorn ändrar sitt tillstånd när den räknar
        except Exception as e:                           # ett fel i bryggan får aldrig nå huvudloopen
            self._error(f"bryggan: {type(e).__name__}: {e}")
        actions = engine.evaluate(state)
        try:
            if self.mode == "shadow":
                if body is not None:
                    if self._throttle_mode == "on" and self._would_skip:
                        self._throttle.note_reused()
                        self.stats["throttle_reused"] = self._throttle.stats["reused"]
                    else:
                        if self._throttle_mode == "compare" and self._would_skip:
                            self._throttle.stats["would_skip"] += 1
                            self.stats["throttle_would_skip"] = self._throttle.stats["would_skip"]
                        else:
                            self._throttle.note_call(state, now)
                        self._submit(body, actions)
                self._maybe_report()
            elif body is not None:
                return self._remote(body, actions, state)
            else:
                self._fallback("kunde inte bygga anropet")
        except Exception as e:
            self._error(f"bryggan: {type(e).__name__}: {e}")
            if self.mode == "remote":
                self._fallback(f"{type(e).__name__}")
        return actions

    @staticmethod
    def _request(engine, state):
        """Anropet till tjänsten: planner-input, motorns tillstånd när motorn kan ge det, och kontraktkuvertet (steg 6):
        versioner kärnan accepterar + request_id som svaret måste bära tillbaka. En gammal planerare ignorerar kuvertet
        och svarar naket — det svaret avvisas då ärligt i _remote och den lokala grunden styr."""
        wire = contracts.planner_input_to_wire(dict(state))
        export = getattr(engine, "export_state", None)
        body = {"input": wire, "state": export()} if callable(export) else {"input": wire}
        body["contract"] = plan_contract.request_envelope(
            contracts.API_VERSION, uuid.uuid4().hex)
        return body

    def _store_trial_until(self, value, clear_if_empty=False):
        """Sparar gratisperiodens slut från planeraren (premiumkortets
        nedräkning). Bara när värdet faktiskt ändrats.

        clear_if_empty: planeraren skickade nyckeln trial_until med
        null - det är ett uttryckligt besked att ingen gratisperiod
        pågår (betalande/vip/owner). Då MÅSTE det gamla sparade datumet
        rensas, annars räknar UI:t vidare på provperioden och visar
        köppåminnelser för den som redan betalat (Jacob 2026-12-29).
        Saknas nyckeln helt (äldre planerare/402 utan datum) rörs
        ingenting."""
        if value in (None, ""):
            if not clear_if_empty:
                return
            value = None
        try:
            import ew_settings
            if ew_settings.get("planner_trial_until") != value:
                ew_settings.update(planner_trial_until=value)
        except Exception:
            pass

    def _strip_trial_metadata(self, remote):
        """Tar bort gratisperiodens metadata ur planerarsvaret före
        validering/jämförelse. Planeraren skickar tre nycklar
        (trial_until/trial_days_left/trial_state, trial_info i
        energywizard-planner); förut togs bara trial_until bort, så
        nyckelmängden skilde sig varje varv och remote-beslutet avvisades
        alltid (lokal väg styrde, nattkontroll 2026-12-27). Nedräkningen
        i UI:t räknas ur sparad trial_until (planner_status), så de två
        andra nycklarna behövs inte här."""
        if not isinstance(remote, dict):
            return
        if "trial_until" in remote:
            self._store_trial_until(remote.pop("trial_until"),
                                    clear_if_empty=True)
        remote.pop("trial_days_left", None)
        remote.pop("trial_state", None)
        # Billing-läge (betalande/vip/uppsagd) sparas för UI:t så
        # köpknappar aldrig visas för den som redan betalar och
        # kundportalknappen syns i stället (Emil 2026-12-30).
        billing = {k: remote.pop(k) for k in
                   ("billing_plan", "billing_status", "has_subscription",
                    "cancel_at", "billing_period_end",
                    "billing_fee_sek") if k in remote}
        if billing:
            try:
                import ew_settings
                if ew_settings.get("planner_billing") != billing:
                    ew_settings.update(planner_billing=billing)
            except Exception:
                pass

    def _set_planner_status(self, status: str):
        if getattr(self, "_last_saved_status", None) == status:
            return
        self._last_saved_status = status
        try:
            import ew_settings
            ew_settings.update(planner_status=status)
        except Exception:
            pass

    def _evidence(self, kind, why=None):
        """Sparar bevis för UI:t (#1119): när premiumplaneringen senast
        räknade en plan, och när ett varv i stället föll tillbaka till den
        lokala grunden. Utan bevis får UI:t aldrig påstå att den arbetar.
        Skrivs vid lägesbyte och annars högst var femte minut."""
        now = self._clock()
        if kind == self._evidence_kind and now - self._evidence_at < 300.0:
            return
        self._evidence_kind, self._evidence_at = kind, now
        try:
            import planner_status
            planner_status.record_evidence(kind, self.mode, why=why)
        except Exception:
            pass

    def _remote(self, body, local_actions, state=None):
        """Beslutet från planeringens process, eller den gamla vägens om tjänsten inte svarar eller svaret inte går att lita på."""
        import urllib.error
        if getattr(self, "_pause_until", 0.0) > self._clock():
            self._fallback("prenumeration inaktiv")
            return local_actions
        local = contracts.decision_to_wire(local_actions)
        _gw_sent = self._ai_gateway_attach(body)
        try:
            self._ensure_started()
            remote = self._post("/decide", body)
        except urllib.error.HTTPError as e:
            if e.code == 402:
                try:
                    import json as _json
                    _err_body = _json.loads(e.read() or b"{}") or {}
                    self._store_trial_until(_err_body.get("trial_until"))
                    self._strip_trial_metadata(
                        {k: _err_body[k] for k in
                         ("billing_plan", "billing_status",
                          "has_subscription", "cancel_at", "billing_period_end",
                          "billing_fee_sek")
                         if k in _err_body})
                except Exception:
                    pass
                self._pause_until = self._clock() + 600.0
                self._set_planner_status("payment_required")
                self._rate_limited("402", "⚠️ Planerare: prenumeration inaktiv (HTTP 402) – lokalt basläge styr tills vidare.")
                self._fallback("prenumeration inaktiv")
                return local_actions
            if e.code == 409:
                # Planeraren talar ingen kontraktversion kärnan accepterar.
                # Ärligt avvisat: lokal grund styr, orsaken syns i appen.
                with self._lock:
                    self.stats["invalid"] += 1
                self._rate_limited("contract409",
                                   "⚠️ Planerare: inkompatibel kontraktversion (HTTP 409) – den lokala grunden styr. Uppdatera huset eller planeraren.")
                self._fallback("inkompatibel planerare (kontraktversion)")
                return local_actions
            starting = self._clock() < self._starting_until
            if not starting:
                self._error(_http_error_text(e))
            self._fallback("tjänsten startar" if starting else f"HTTP {e.code}")
            return local_actions
        except Exception as e:
            starting = self._clock() < self._starting_until
            if not starting:
                self._error(f"{type(e).__name__}: {e}")
            self._fallback("tjänsten startar" if starting else f"{type(e).__name__}")
            return local_actions
        self._strip_trial_metadata(remote)
        expected_id = ((body.get("contract") or {}).get("request_id")
                       if isinstance(body, dict) else None)
        problems, category, valid_until = plan_contract.validate_response(
            remote, expected_id)
        if problems:
            # Inkompatibel/gammal/omspelad plan: avvisas helt, aldrig
            # delvis, och den lokala planen styr varvet.
            with self._lock:
                self.stats["invalid"] += 1
            self._rate_limited("contract",
                               f"⚠️ Planerare: planen avvisades ({'; '.join(problems[:2])}), den lokala grunden styr det här varvet.")
            self._fallback(
                "inkompatibel planerare (kontraktversion)"
                if category == "incompatible"
                else "gammal plan avvisades" if category == "stale"
                else "ogiltigt svar")
            return local_actions
        if isinstance(remote, dict):
            remote.pop("contract", None)
        self._ai_gateway_receive(remote, _gw_sent)
        if isinstance(remote, dict) and set(local) - set(remote) == {"electric_heat_targets"} and not set(remote) - set(local):
            remote["electric_heat_targets"] = {}   # äldre planner (#926): enkel prisstyrning gäller
        problems = validate_remote_decision(remote, local)
        if problems:
            with self._lock:
                self.stats["invalid"] += 1
            self._rate_limited("invalid", f"⚠️ Planerare: svaret avvisades ({'; '.join(problems[:4])}), den gamla vägen styr det här varvet.")
            self._fallback("ogiltigt svar")
            return local_actions
        self._set_planner_status("active")
        self._evidence("ok")
        if self._throttle_mode != "off":
            import copy
            if self._throttle_mode == "compare" and getattr(self, "_would_skip", False) \
                    and self._cached_remote is not None:
                same = {k: v for k, v in remote.items() if k != "log"} == \
                    {k: v for k, v in self._cached_remote.items() if k != "log"}
                self._throttle.note_compare(same)
                self.stats["throttle_would_skip"] = self._throttle.stats["would_skip"]
                self.stats["throttle_compare_same"] = self._throttle.stats["compare_same"]
                self.stats["throttle_compare_diff"] = self._throttle.stats["compare_diff"]
            if not getattr(self, "_would_skip", False):
                # Bara ett anrop som var förfallet (5 min eller ändrat läge)
                # blir ny baslinje; skuggjämförelsen gäller hela fönstret.
                self._cached_remote = copy.deepcopy(remote)
                remaining = (valid_until - datetime.now(timezone.utc)).total_seconds() \
                    if valid_until else 0.0
                self._cached_valid_until = self._clock() + max(0.0, remaining)
                self._throttle.note_call(state or {}, self._clock())
        # Ärlighetsrättningen först: diffen ska gälla beslutet som faktiskt
        # används, inte remote-text vi själva rättar (spa/EV vid 0 kW).
        # Kvarvarande diff hos Anton är premiumplanerarens MPC-värme och
        # varmvatten-PRO, som den lokala grunden saknar - väntat, inte fel.
        remote = honest_remote(remote, state or {})
        diffs = parity.diff(local, remote)
        with self._lock:
            self.stats["remote"] += 1
            if diffs and self._unexpected(diffs, remote):
                self.stats["diffs"] += 1
                self.stats["last_diff"] = [(p, a, b) for p, a, b in diffs[:5]]
            elif diffs:
                self.stats["expected_diffs"] = self.stats.get("expected_diffs", 0) + 1
            else:
                self.stats["identical"] += 1
        if diffs:
            self._log_diff(diffs, who="remote", remote=remote)
        self._maybe_report()
        return remote

    # ---- gemensam MCP-gateway: snapshot upp, kommandokö ned via decide ----
    def _ai_gateway_conn(self):
        """(modul, connection-context) eller (None, None). Bara molnplanerare:
        lokal planner_service ska aldrig få ai-fält eller kommandon."""
        if self.spawn or not str(self.url).startswith("https://"):
            return None, None
        try:
            import ai_gateway_house as gw
            import ew_settings
            if not gw.gateway_enabled(ew_settings.get):
                return None, None
            from database_engine import engine
            return gw, engine.begin()
        except Exception:
            return None, None

    def _ai_gateway_attach(self, body):
        gw, ctx = self._ai_gateway_conn()
        if gw is None:
            return []
        try:
            with ctx as conn:
                return gw.bridge_attach(body, conn)
        except Exception as e:
            self._error(f"AI-gateway: {type(e).__name__}: {e}")
            return []

    def _ai_gateway_receive(self, remote, sent_ids):
        gw, ctx = self._ai_gateway_conn()
        if gw is None:
            if isinstance(remote, dict):
                remote.pop("ai_commands", None)
            return
        try:
            with ctx as conn:
                gw.bridge_handle_response(remote, conn)
                gw.mark_results_sent(conn, sent_ids)
        except Exception as e:
            if isinstance(remote, dict):
                remote.pop("ai_commands", None)
            self._error(f"AI-gateway: {type(e).__name__}: {e}")

    def _fallback(self, why):
        # Ett misslyckat varv får inte förlänga ett gammalt beslut:
        # nästa varv anropar planeraren direkt igen.
        self._cached_remote = None
        self._cached_valid_until = None
        self._evidence("fallback", why)
        with self._lock:
            self.stats["fallback"] += 1
        self._rate_limited("fallback", f"⚠️ Planerare: den gamla vägen styr det här varvet ({why}).")
        self._maybe_report()

    def _submit(self, body, actions):
        with self._lock:
            if self._pending is not None and not self._pending.done():
                self.stats["skipped"] += 1               # föregående anrop pågår fortfarande: hopp över, ingen kö
                return
            local = contracts.decision_to_wire(actions)  # ögonblicksbild nu: huvudloopen ändrar beslutet efteråt
            self.stats["submitted"] += 1
            if self._pool is None:      # läget kan ha blivit shadow efter start
                self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ew-planner")
            self._pending = self._pool.submit(self._work, body, local)

    # ---- bakgrund ----
    def _work(self, wire, local):
        try:
            self._ensure_started()
            remote = self._post("/decide", wire)
        except Exception as e:
            if self._clock() < self._starting_until:
                return                                   # tjänsten håller på att starta: inte ett fel än
            import urllib.error
            self._error(_http_error_text(e) if isinstance(e, urllib.error.HTTPError)
                        else f"{type(e).__name__}: {e}")
            return
        self._strip_trial_metadata(remote)
        expected_id = ((wire.get("contract") or {}).get("request_id")
                       if isinstance(wire, dict) else None)
        problems, _category, _valid = plan_contract.validate_response(
            remote, expected_id)
        if problems:
            with self._lock:
                self.stats["invalid"] += 1
            self._rate_limited("contract-shadow",
                               f"⚠️ Planerare (skugga): planen avvisades ({'; '.join(problems[:2])}).")
            return
        if isinstance(remote, dict):
            remote.pop("contract", None)
        self._evidence("ok")
        diffs = parity.diff(local, remote)
        with self._lock:
            warm = self._warm > 0
            if warm:
                self._warm -= 1
            if not diffs:
                self.stats["identical"] += 1
                return
            if not warm and not self._unexpected(diffs, remote):
                self.stats["expected_diffs"] = self.stats.get("expected_diffs", 0) + 1
                return
            self.stats["warmup_diffs" if warm else "diffs"] += 1
            self.stats["last_diff"] = [(p, a, b) for p, a, b in diffs[:5]]
        if not warm:
            self._log_diff(diffs, remote=remote)

    def _ensure_started(self):
        if not self.spawn:
            return
        if self._proc is not None and self._proc.poll() is None:
            return
        now = self._clock()
        if self._last_start is not None and now - self._last_start < 30:
            return
        self._starts = [t for t in self._starts if now - t < 3600]
        if len(self._starts) >= 5:
            return
        self._last_start = now
        self._starts.append(now)
        had = self._proc is not None
        self._proc = self._popen([sys.executable, "-u", SERVICE_PATH, "--port", str(self.port)], env=dict(os.environ))
        self._warm = self.warmup_n
        self._starting_until = now + 90
        if had:
            with self._lock:
                self.stats["restarts"] += 1
            self._echo("⚠️ Planerare: processen hade stannat, startar om den.")

    def _error(self, text):
        self._evidence("fallback", text)
        with self._lock:
            self.stats["errors"] += 1
            self.stats["last_error"] = text[:200]
        # Läget i texten: Anton kör remote men felet sa "(skugga)".
        self._rate_limited("error", f"⚠️ Planerare ({self.mode}): {text[:160]}")

    # Premiumplanerarens egna fält: diff här är väntat (molnet kan mer än
    # grunden), inte ett fel. Allt annat är en oväntad diff som ska synas.
    _EXPECTED_DIFF = ("mpc", "dhw", "hot_water", "spa_eco", "preheat", "log")
    # Premiumvärmens pumpmål skiljer avsiktligt från grunden (Anton 2026-12-19).
    _EXPECTED_FIELDS = {"pump_target_temp", "heat_feedback_sp",
                        "heat_feedback_for_mode", "space_heat_price_high"}

    def _unexpected(self, diffs, remote=None):
        # Varmvatten-PRO (Anton 2026-12-25): molnet laddar tanken som
        # termisk buffert billigaste timmarna (55 °C) medan lokala grunden
        # sänker vid dyrt läge (40 °C). Väntat bara när molnets egen logg
        # säger VARMVATTEN, PRO och målet höjs - en varmvatten-diff utan
        # den förklaringen (t.ex. legionella/säkerhet) ska fortfarande synas.
        log = remote.get("log") if isinstance(remote, dict) else None
        dhw_pro = isinstance(log, list) and any(
            isinstance(line, str) and "(VARMVATTEN, PRO)" in line for line in log)
        out = []
        for d in diffs:
            if str(d[0]) in self._EXPECTED_FIELDS:
                continue
            if any(k in str(d[0]).lower() for k in self._EXPECTED_DIFF):
                continue
            if dhw_pro and str(d[0]) == "water_target_temp" \
                    and isinstance(d[1], (int, float)) and isinstance(d[2], (int, float)) \
                    and d[2] > d[1]:
                continue
            out.append(d)
        return out

    def _log_diff(self, diffs, who="skugga", remote=None):
        unexpected = self._unexpected(diffs, remote)
        if not unexpected:
            return
        shown = "; ".join(f"{p}: {a!r} != {b!r}" for p, a, b in unexpected[:3])
        key = "|".join(sorted(p for p, _, _ in unexpected[:5]))
        self._rate_limited("diff:" + key,
                           f"🧪 Planerare ({who}): OVÄNTAD diff mot gamla vägen "
                           f"({len(unexpected)} av {len(diffs)} fält, resten är premium): {shown}")

    def _rate_limited(self, key, text, every_s=600.0):
        now = self._clock()
        if now - self._last_print.get(key, -1e9) >= every_s:
            self._last_print[key] = now
            self._echo(text)

    def _maybe_report(self):
        now = self._clock()
        if now - self._last_report >= self.report_every_s:
            self._last_report = now
            self._echo(self.summary())

    def summary(self):
        s = self.stats
        if self.mode == "remote":
            text = (f"🧭 Planerare (remote): {s['remote']} beslut från planeringens process ({s['identical']} identiska med den gamla vägen, {s.get('expected_diffs', 0)} bara väntad premiumdiff, {s['diffs']} oväntad diff), "
                    f"{s['fallback']} varv styrdes av den gamla vägen, {s['invalid']} ogiltiga svar, {s['errors']} fel, {s['restarts']} omstarter")
            if s.get("throttle") == "compare":
                text += (f"; glesning i skugga: {s.get('throttle_would_skip', 0)} anrop hade kunnat hoppas över, "
                         f"{s.get('throttle_compare_same', 0)} med samma beslut, {s.get('throttle_compare_diff', 0)} med annat beslut")
            elif s.get("throttle") == "on":
                text += f"; glesning på: {s.get('throttle_reused', 0)} varv återanvände planen utan anrop"
            return text
        return (f"🧪 Planerare (skugga): {s['submitted']} jämförelser, {s['identical']} identiska, {s['diffs']} skillnader "
                f"(+{s['warmup_diffs']} under uppvärmning), {s['errors']} fel, {s['skipped']} hoppade över, {s['restarts']} omstarter")

    def close(self):
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass
        if self._pool is not None:
            self._pool.shutdown(wait=False)
