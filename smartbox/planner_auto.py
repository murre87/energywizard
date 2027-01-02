"""Molnplaneringen på från början, automatiskt och anonymt (Emil 2026-12-26).

Alla som skaffar EnergyWizard via Home Assistant eller Docker ska ha
molnplaneringen påslagen från start, utan extra tryck och utan e-post:
huset registreras anonymt hos planeraren med samma anonymiserade hash
som telemetrin använder, och planen hämtas därifrån. Huset stannar i
skuggläge tills ägaren själv godkänner skarp styrning — den här vägen
rör aldrig husets skugg-/skarpläge, och lås, larm och garage rörs
aldrig. Premium är gratis under den öppna betan, med en låg avgift på
sikt; det står i klartext i gränssnittet, med en tydlig avstängning
(opt-out) för den som inte vill.

Ärlighet före allt (aldrig fake-success): status sparas som "waiting"
när nyckeln kommit — ingen plan är räknad än. Först när bryggan
(planner_bridge.py) faktiskt fått ett svar från molnet blir läget
"active"/"working" via planner_status.py. Går registreringen inte
igenom sparas ingenting, felet loggas ärligt och bakgrundstråden
försöker igen med växande paus.

Registrering ensam ansluter inte huset (Emil 2026-12-30): förut
skedde första planner-anropet först när bryggan evaluerade i
motorloopen, så hus där loopen inte evaluerar (ingen utrustning,
guiden ej klar, stoppad efter uppdatering) registrerades men
anropade aldrig — 801 hus stod pending hos planeraren. Därför görs
första anropet (POST /connect med Bearer-nyckeln) automatiskt här,
direkt efter registrering och vid start när nyckel redan finns,
utan tryck och utan nästa-steg-kort. En nyckel som bara finns i
portal_signup.api_key lyfts till planner_token (+ planner_mode
remote + planner_url) så bryggan, som kräver planner_token,
hittar den. Mot en äldre planerare utan /connect (404) är läget
ärligt "waiting", inte ett fel som låser; 402 (skuggläge/
betalkrav) är också terminalt "waiting". Nätverksfel försöks igen
med samma pauser som registreringen.

Automatiken hoppar över, och respekterar alltid, när:
  - EW_PLANNER_MODE är uttryckligt satt i miljön (local/shadow/remote),
  - EW_PLANNER_AUTO=0 är satt i miljön,
  - EW_TEST_INSTALL=1 (provkörning): telemetrin är redan tyst då, men
    planerarregistreringen var det inte — tomma engångsstarter skapade
    hundratals anonyma planerarhus som aldrig styrde något
    (2026-12-27–2027-01-01). En provkörning ska varken synas i
    telemetrin eller hos planeraren,
  - ägaren stängt av molnplaneringen (planner_opt_out i ew_settings),
  - ägaren tidigare sagt nej till registrering (portal_signup
    dismissed utan nyckel) OCH huset kör skuggläge. Ett skarpt hus
    ska alltid ha molnstyrningen på (Emil 2026-12-27): det gamla
    bortklickade e-postkortet var ett nej till mejlregistrering,
    inte till molnplaneringen, och stoppar inte längre ett hus
    som styr skarpt. Uttrycklig avstängning (planner_opt_out)
    stoppar däremot alltid, skarpt eller inte,
  - huset redan har en molnnyckel (planner_token eller
    portal_signup.api_key): då registreras det inte igen, men
    /connect-anropet görs ändå automatiskt vid start.

Nyckeln lämnas aldrig ut via API eller logg.
"""
import os
import threading
import time

import requests

import ew_settings
import telemetry

DEFAULT_ENDPOINT = "https://energywizzard.profitalgos.com/planner"
# Paus mellan försöken när planeraren inte går att nå: 1 min, 5 min,
# 15 min och sedan en gång i timmen tills det lyckas eller ägaren säger nej.
RETRY_DELAYS_S = (60, 300, 900, 3600)
# Skäl att inte försöka igen i bakgrundstråden: läget ändras bara av
# ägaren eller miljön, inte av att vi väntar.
_TERMINAL_REASONS = ("env_mode", "auto_off", "test_install", "opt_out", "dismissed")
# /connect-utfall som bakgrundstråden inte ska försöka om: anropet är
# gjort (ok), planeraren är för gammal för endpointen (404, waiting)
# eller huset väntar på betalning/skugglägesändring (402, waiting).
_TERMINAL_CONNECT = ("ok", "unsupported", "payment_required")

_lock = threading.Lock()
_thread_lock = threading.Lock()
_thread_running = False


def endpoint(environ=None) -> str:
    environ = os.environ if environ is None else environ
    return (str(environ.get("EW_PLANNER_ENDPOINT") or "").strip().rstrip("/")
            or DEFAULT_ENDPOINT)


def _existing_key(get):
    """(nyckel, ska_lyftas) för en redan sparad molnnyckel.

    Portalnyckeln är den nyaste när den skiljer sig från
    planner_token (e-postregistreringen sparade bara i
    portal_signup.api_key, se planner_bridge._saved_remote_config)
    och lyfts då till planner_token så bryggan hittar den. Finns
    bara portalnyckeln lyfts den av samma skäl."""
    token = str(get("planner_token") or "").strip()
    portal = get("portal_signup")
    portal_key = (str(portal.get("api_key") or "").strip()
                  if isinstance(portal, dict) else "")
    if portal_key and portal_key != token:
        return portal_key, True
    if token:
        return token, False
    return "", False


def skip_reason(get, environ=None):
    """Varför automatiken ska låta bli, eller None om den ska koppla på.

    Ordningen spelar roll för loggen: uttrycklig miljö och ägarens nej
    väger tyngre än "redan kopplad"."""
    environ = os.environ if environ is None else environ
    if str(environ.get("EW_PLANNER_MODE") or "").strip():
        return "env_mode"
    if str(environ.get("EW_PLANNER_AUTO") or "").strip().lower() in (
            "0", "false", "no", "off"):
        return "auto_off"
    if str(environ.get("EW_TEST_INSTALL") or "").strip().lower() in (
            "1", "true", "yes"):
        return "test_install"
    if get("planner_opt_out") is True:
        return "opt_out"
    if _existing_key(get)[0]:
        return "already_connected"
    portal = get("portal_signup")
    if isinstance(portal, dict) and portal.get("dismissed") is True \
            and not portal.get("api_key") \
            and get("shadow_mode") is True:
        # Bortklickat registreringkort utan nyckel = ägaren sa nej
        # till mejlregistrering. I skuggläge respekteras det. Kör
        # huset skarpt ska molnstyrningen ändå vara på (Emil
        # 2026-12-27) — bara uttrycklig avstängning ovan stoppar då.
        # (Registrering med e-post sätter också dismissed, men då finns
        # en nyckel — det är ett ja, inte ett nej, och huset ska få
        # molnplaneringen påslagen som alla andra.)
        return "dismissed"
    return None


def _connect(post, url, key, echo) -> dict:
    """Första anropet till planeraren: POST {url}/connect, Bearer.

    Det är det här anropet som flyttar huset från pending hos
    planeraren — det får aldrig vänta på motorloopen eller ett
    tryck. "waiting" betyder fortfarande att ingen plan räknats.
    404 (äldre planerare utan endpointen) och 402 (skuggläge/
    betalkrav) är ärligt waiting, inte fel som låser eller hamras
    om; nätverksfel och andra HTTP-fel är error och försöks igen.
    Nyckeln loggas aldrig."""
    try:
        r = post(f"{url}/connect", json={},
                 headers={"Authorization": f"Bearer {key}"}, timeout=15)
    except Exception as e:
        echo(f"🧭 Molnplaneringens första anrop nådde inte planeraren "
             f"({type(e).__name__}). Den lokala grunden styr, och "
             f"EnergyWizard försöker igen automatiskt.")
        return {"ok": False, "connected": False, "status": "error",
                "connect": "error", "error": type(e).__name__}
    code = getattr(r, "status_code", None)
    if isinstance(code, int) and 200 <= code < 300:
        echo("🧭 Molnplaneringen anslöts automatiskt (första anropet "
             "gjort, ingen plan räknad än). Husets skugg-/skarpläge "
             "ändras inte av detta.")
        return {"ok": True, "connected": True, "status": "waiting",
                "connect": "ok"}
    if code == 404:
        echo("🧭 Planeraren känner inte /connect än (äldre version), "
             "så molnplaneringen väntar ärligt på första planen via "
             "bryggan. Inget tryck behövs.")
        return {"ok": True, "connected": True, "status": "waiting",
                "connect": "unsupported"}
    if code == 402:
        echo("🧭 Planeraren svarade betalkrav/skuggläge (HTTP 402), "
             "så molnplaneringen väntar ärligt. Den lokala grunden "
             "styr; husets skugg-/skarpläge ändras inte av detta.")
        return {"ok": False, "connected": True, "status": "waiting",
                "connect": "payment_required"}
    echo(f"🧭 Molnplaneringens första anrop gick inte igenom "
         f"(HTTP {code if code is not None else '?'}). Den lokala "
         f"grunden styr, och EnergyWizard försöker igen automatiskt.")
    return {"ok": False, "connected": False, "status": "error",
            "connect": "error",
            "error": f"http_{code if code is not None else 'unknown'}"}


def ensure_connected(get=None, update=None, environ=None, post=None,
                     house_hash=None, echo=print, first_call=False) -> dict:
    """Koppla på molnplaneringen anonymt om den inte redan är på.

    Returnerar {ok, connected, status, reason|error} — aldrig nyckeln.
    status "waiting" betyder: nyckel sparad och första anropet
    (/connect) gjort eller ärligt väntande (404/402), ingen plan
    räknad än. connected=False vid connect-fel betyder att första
    anropet inte nått fram än — nyckeln/registreringen ligger kvar
    och nästa försök ansluter utan att registrera igen. Vid
    registreringsfel sparas ingenting alls."""
    get = ew_settings.get if get is None else get
    update = ew_settings.update if update is None else update
    environ = os.environ if environ is None else environ
    post = requests.post if post is None else post
    if house_hash is None:
        house_hash = lambda: telemetry.house_hash(create=True)  # noqa: E731
    with _lock:
        reason = skip_reason(get, environ)
        if reason and reason != "already_connected":
            return {"ok": False, "connected": False,
                    "status": "skipped", "reason": reason}
        if reason == "already_connected":
            # Nyckel finns: registrera inte igen, men gör första
            # anropet automatiskt vid start — annars står huset
            # pending hos planeraren tills motorloopen evaluerar.
            key, lift = _existing_key(get)
            url = (str(get("planner_url") or "").strip().rstrip("/")
                   or endpoint(environ))
            if lift:
                # Bara portalnyckel (eller nyare portalnyckel): lyft
                # den så bryggan, som kräver planner_token, hittar
                # den. Ett sparat shadow/remote-läge behålls; annars
                # remote som vid registrering. Skugg-/skarpläget
                # (shadow_mode) rörs aldrig.
                mode = str(get("planner_mode") or "").strip().lower()
                values = {"planner_token": key,
                          "planner_mode": mode if mode in ("remote", "shadow")
                          else "remote",
                          "planner_url": url}
                if not get("planner_status"):
                    values["planner_status"] = "waiting"
                update(**values)
            if not first_call:
                # Tomma vagen 2027-01-01: inget /connect vid vanlig
                # start. Nyckeln finns; forsta plananropet aktiverar.
                return {"ok": True, "connected": True, "status": "waiting",
                        "connect": "deferred", "reason": "already_connected",
                        **({"lifted": True} if lift else {})}
            result = _connect(post, url, key, echo)
            if result.get("connect") == "payment_required":
                update(planner_status="payment_required")
            return {**result, "reason": "already_connected",
                    **({"lifted": True} if lift else {})}
        url = endpoint(environ)
        hh = house_hash()
        try:
            r = post(f"{url}/register",
                     json={"house_hash": hh}, timeout=15)
        except Exception as e:
            echo(f"🧭 Molnplaneringen kunde inte kopplas på automatiskt "
                 f"({type(e).__name__}). Den lokala grunden styr, och "
                 f"EnergyWizard försöker igen senare.")
            return {"ok": False, "connected": False, "status": "error",
                    "error": type(e).__name__}
        if getattr(r, "status_code", None) != 200:
            echo(f"🧭 Molnplaneringen kunde inte kopplas på automatiskt "
                 f"(HTTP {getattr(r, 'status_code', '?')}). Den lokala "
                 f"grunden styr, och EnergyWizard försöker igen senare.")
            return {"ok": False, "connected": False, "status": "error",
                    "error": f"http_{getattr(r, 'status_code', 'unknown')}"}
        try:
            data = r.json() or {}
        except Exception:
            data = {}
        key = str(data.get("api_key") or "").strip()
        if not key:
            echo("🧭 Molnplaneringen svarade utan nyckel, så ingenting "
                 "kopplades på. Den lokala grunden styr, och "
                 "EnergyWizard försöker igen senare.")
            return {"ok": False, "connected": False, "status": "error",
                    "error": "no_api_key"}
        plan = str(data.get("plan") or "beta_free").strip() or "beta_free"
        portal = get("portal_signup")
        portal = portal if isinstance(portal, dict) else {}
        email = portal.get("email") or None
        # Skuggläget (shadow_mode) och allt annat i huset lämnas orört:
        # här sparas bara molnkopplingen. "waiting", inte "active" —
        # ingen plan är räknad än.
        update(
            planner_token=key,
            planner_mode="remote",
            planner_url=url,
            planner_status="waiting",
            planner_auto=True,
            planner_house_hash=hh,
            # Uttrycklig null = ingen gratisperiod: rensa gammalt datum.
            **({"planner_trial_until": data.get("trial_until")}
               if "trial_until" in data else {}),
            portal_signup={"api_key": key, "plan": plan, "email": email,
                           "dismissed": True, "anonymous": email is None},
        )
        echo("🧭 Molnplaneringen kopplades på automatiskt (anonymt, "
             "gratis under öppen beta). Första anropet görs nu; "
             "husets skugg-/skarpläge ändras inte av detta.")
        if not first_call:
            return {"ok": True, "connected": True, "status": "waiting",
                    "connect": "deferred", "plan": plan}
        result = _connect(post, url, key, echo)
        if result.get("connect") == "payment_required":
            update(planner_status="payment_required")
        return {**result, "plan": plan}


def opt_out(get=None, update=None, echo=print) -> dict:
    """Ägaren stänger av molnplaneringen: nyckeln tas bort ur
    inställningarna så bryggan tappar den vid nästa uppdatering
    (planner_bridge._refresh_from_settings) och den lokala grunden
    styr. Skugg-/skarpläget ändras inte."""
    update = ew_settings.update if update is None else update
    update(planner_opt_out=True,
           planner_token=None,
           planner_mode="local",
           planner_status="inactive",
           planner_auto=False)
    echo("🧭 Molnplaneringen stängdes av av ägaren. Den lokala "
         "grunden styr huset.")
    return {"ok": True, "connected": False, "status": "inactive",
            "opt_out": True}


def opt_in(get=None, update=None, environ=None, post=None,
           house_hash=None, echo=print) -> dict:
    """Ägaren slår på molnplaneringen igen: tidigare nej rensas och
    kopplingen görs direkt, med ärligt svar om det inte går."""
    get = ew_settings.get if get is None else get
    update = ew_settings.update if update is None else update
    portal = get("portal_signup")
    values = {"planner_opt_out": False}
    if isinstance(portal, dict) and portal.get("dismissed"):
        values["portal_signup"] = {**portal, "dismissed": False}
    update(**values)
    return ensure_connected(get=get, update=update, environ=environ,
                            post=post, house_hash=house_hash, echo=echo,
                            first_call=True)


def run_forever(ensure=None, sleep=time.sleep, echo=print,
                first_call=False) -> dict:
    """Bakgrundsförsök tills molnplaneringen är ansluten (första
    anropet gjort eller ärligt väntande vid 404/402) eller
    ägaren/miljön sagt nej. already_connected är inte terminalt i
    sig — det är connect-försöket i ensure_connected som avgör.
    Nätverksfel försöks igen med befintliga pauser. Blockerar
    aldrig huvudloopen — körs i egen tråd."""
    if ensure is None:
        ensure = lambda echo=print: ensure_connected(  # noqa: E731
            echo=echo, first_call=first_call)
    attempt = 0
    while True:
        try:
            result = ensure(echo=echo)
        except Exception as e:  # tråden får aldrig dö av ett oväntat fel
            echo(f"🧭 Molnplaneringen: oväntat fel vid automatisk "
                 f"påkoppling ({type(e).__name__}). Försöker igen senare.")
            result = {"ok": False, "connected": False, "status": "error",
                      "error": type(e).__name__}
        if result.get("reason") in _TERMINAL_REASONS or \
                result.get("connect") in _TERMINAL_CONNECT + ("deferred",) or \
                (result.get("connected")
                 and result.get("status") != "error"):
            return result
        delay = RETRY_DELAYS_S[min(attempt, len(RETRY_DELAYS_S) - 1)]
        attempt += 1
        sleep(delay)


def telemetry_tag(get=None, environ=None) -> str:
    """Anonym telemetritagg för molnläget: planner:<läge> ur fast
    lista, så flottan kan räknas (skarpa hus utan moln syntes inte
    förut — skip-skälet fanns bara i husets egen logg). Aldrig
    nyckel, e-post eller husdata."""
    get = ew_settings.get if get is None else get
    reason = skip_reason(get, environ)
    if reason == "already_connected":
        return "planner:connected"
    if reason in ("opt_out", "dismissed", "env_mode", "auto_off"):
        return f"planner:{reason}"
    return "planner:waiting"


def start_background_thread(echo=print, first_call=False):
    """Startar bakgrundstråden direkt vid uppstart, före väntan på
    Home Assistant, så kopplingen sker redan vid installationen.
    En tråd i taget; när den är klar (kopplad eller ägaren/miljön
    sagt nej) kan en ny startas, t.ex. när huset slås skarpt."""
    global _thread_running
    with _thread_lock:
        if _thread_running:
            return None
        _thread_running = True

    def _run():
        global _thread_running
        try:
            run_forever(echo=echo, first_call=first_call)
        finally:
            with _thread_lock:
                _thread_running = False

    thread = threading.Thread(target=_run, daemon=True,
                              name="ew-planner-auto")
    thread.start()
    return thread


def ensure_on_sharp(echo=print):
    """Huset har just slagits skarpt: molnstyrningen ska vara på
    direkt, inte först vid nästa omstart (Emil 2026-12-27).
    Uttrycklig avstängning och uttrycklig miljö respekteras av
    skip_reason som vanligt."""
    return start_background_thread(echo=echo, first_call=True)
