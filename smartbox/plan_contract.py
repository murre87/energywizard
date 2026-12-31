"""Versionerat kontrakt mellan planeraren (molnet) och kärnan (huset).

Det här är steg 6 av 6 i uppdelningen: planeraren FÖRESLÅR, kärnan
VALIDERAR och BESTÄMMER, och säkerhetsspärrarna är alltid lokala.
Modulen innehåller medvetet ingen planeringslogik alls — bara
kuvertet runt förslaget — så den kan ligga öppen i kärnan utan att
något värdefullt läcker, och samma fil används ordagrant av
planeraren (privat repo). Kontraktstesterna på båda sidor kör samma
fall (tests/fixtures/plan_contract_cases.json) och jämför filens
hash, så sidorna kan aldrig glida isär tyst.

Förhandlingen:

  Kärnan skickar i varje /decide-anrop
      "contract": {"version": "1.0", "accepts": ["1.0"],
                   "core_version": "1.8.0", "request_id": "<uuid>",
                   "sent_at": "<ISO-UTC>"}
  Planeraren svarar antingen
    * med samma kuvert stämplat på beslutet:
      "contract": {"version": "1.0", "planner_version": "1.8.0",
                   "request_id": "<samma uuid>",
                   "issued_at": "<ISO-UTC>",
                   "valid_until": "<ISO-UTC>"}   (issued + 15 min)
    * eller HTTP 409 {"error": "contract_incompatible",
                      "supported": [...], "planner_version": ...}
      när den inte talar någon version kärnan accepterar.
  Ett anrop UTAN kuvert är en gammal kärna: planeraren svarar då
  naket som förut, så gamla hus aldrig bryts av en ny planerare.
  Ett svar UTAN kuvert till en ny kärna är en gammal planerare:
  kärnan avvisar det ärligt och den lokala grunden styr varvet.

Kärnan avvisar (och faller tillbaka till den lokala planen) när
kuvertet saknas, versionen är inkompatibel, request_id inte är det
som skickades (gammalt/omspelat svar), planen gått ut
(valid_until passerad) eller utfärdandetiden är orimlig. En plan
som avvisas används aldrig delvis och förlängs aldrig tyst.
"""
import hashlib
import os
from datetime import datetime, timedelta, timezone

CONTRACT_VERSION = "1.0"
SUPPORTED_CONTRACTS = ("1.0",)
# En plan gäller 15 minuter: glesningen återanvänder högst ~5 minuter
# och motorn räknar varje minut, så 15 minuter är marginal utan att
# en gammal plan kan leva vidare en hel timme vid molnstopp.
PLAN_VALID_S = 900
# Klockor i hus och moln kan skilja sig lite; mer än så är ett fel
# som ska synas, inte tyst accepteras.
MAX_CLOCK_SKEW_S = 300


def module_hash() -> str:
    """Hash av den här filen — kontraktstesterna på båda sidor kräver
    samma hash, så kärna och planerare alltid talar samma kontrakt."""
    with open(os.path.abspath(__file__), "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _major(version) -> str:
    return str(version or "").split(".")[0]


def request_envelope(core_version: str, request_id: str, sent_at=None) -> dict:
    """Kuvertet kärnan skickar med varje anrop till planeraren."""
    return {
        "version": CONTRACT_VERSION,
        "accepts": list(SUPPORTED_CONTRACTS),
        "core_version": str(core_version),
        "request_id": str(request_id),
        "sent_at": _iso(sent_at or datetime.now(timezone.utc)),
    }


def negotiate(request_contract):
    """Planerarens sida av förhandlingen.

    Returnerar (vald_version, fel) där exakt en är satt:
      (None, None)        gammal kärna utan kuvert -> naket svar
      ("1.0", None)       stämpla svaret med den versionen
      (None, {...409...}) inkompatibel: svara ärligt, räkna ingen plan
    """
    if request_contract is None:
        return None, None
    accepts = []
    if isinstance(request_contract, dict):
        raw = request_contract.get("accepts")
        if isinstance(raw, list):
            accepts = [str(v) for v in raw]
        elif request_contract.get("version"):
            accepts = [str(request_contract["version"])]
    for version in SUPPORTED_CONTRACTS:
        if version in accepts:
            return version, None
    return None, {
        "ok": False,
        "error": "contract_incompatible",
        "supported": list(SUPPORTED_CONTRACTS),
        "core_accepts": accepts,
    }


def stamp(decision: dict, version: str, planner_version: str,
          request_id, issued_at=None) -> dict:
    """Stämplar planerarens förslag med kuvertet. Beslutet i sig rörs
    inte; kuvertet är en egen nyckel kärnan tar bort före validering
    av själva beslutet."""
    issued = issued_at or datetime.now(timezone.utc)
    out = dict(decision)
    out["contract"] = {
        "version": str(version),
        "planner_version": str(planner_version),
        "request_id": str(request_id or ""),
        "issued_at": _iso(issued),
        "valid_until": _iso(issued + timedelta(seconds=PLAN_VALID_S)),
    }
    return out


def validate_response(remote, expected_request_id, now=None):
    """Kärnans sida: får det här förslaget användas?

    Returnerar (problem, kategori, giltig_till) där problem är en
    lista med läsbara skäl (tom = ok), kategori är en av
    incompatible/stale/invalid för ärlig visning i appen, och
    giltig_till är planens utgångstid (datetime) när den är ok —
    återanvändning ur cache får aldrig passera den.
    """
    now = now or datetime.now(timezone.utc)
    if not isinstance(remote, dict):
        return ["svaret är inte ett objekt"], "invalid", None
    env = remote.get("contract")
    if env is None:
        return (["planeraren svarade utan kontraktkuvert "
                 "(för gammal planerarversion)"],
                "incompatible", None)
    if not isinstance(env, dict):
        return ["kontraktkuvertet är inte ett objekt"], "invalid", None
    version = str(env.get("version") or "")
    if version not in SUPPORTED_CONTRACTS:
        return ([f"inkompatibel kontraktversion {version or '(saknas)'} "
                 f"(kärnan talar {', '.join(SUPPORTED_CONTRACTS)})"],
                "incompatible", None)
    if _major(version) != _major(CONTRACT_VERSION):
        return [f"inkompatibel kontraktversion {version}"], "incompatible", None
    if expected_request_id and str(env.get("request_id") or "") != str(expected_request_id):
        return (["planens request_id matchar inte anropet "
                 "(gammalt eller omspelat svar)"],
                "stale", None)
    issued = _parse(env.get("issued_at"))
    valid_until = _parse(env.get("valid_until"))
    if issued is None or valid_until is None:
        return ["planens utfärdande-/giltighetstid saknas eller är ogiltig"], \
            "invalid", None
    if valid_until <= issued:
        return ["planens giltighetstid slutar före den börjar"], "invalid", None
    if (valid_until - issued).total_seconds() > PLAN_VALID_S + MAX_CLOCK_SKEW_S:
        return (["planens giltighet är orimligt lång "
                 f"({int((valid_until - issued).total_seconds())} s)"],
                "invalid", None)
    if issued - now > timedelta(seconds=MAX_CLOCK_SKEW_S):
        return (["planen är utfärdad i framtiden "
                 f"({env.get('issued_at')}) — klockfel hos planeraren"],
                "stale", None)
    if now > valid_until + timedelta(seconds=MAX_CLOCK_SKEW_S):
        return ([f"gammal plan: giltig till {env.get('valid_until')}, "
                 "den används inte"],
                "stale", None)
    return [], None, valid_until
