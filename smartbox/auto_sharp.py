"""Skarp styrning automatiskt om 7 dagar om allt ser bra ut (Emil 2026-12-27).

Aktiv styrning är standard vid godkänn (#1308); det här gäller hus som
ändå kör skuggläge. När ALLT verifierat ser bra ut startar en nedräkning:
användaren meddelas (notis + kort i webdashboarden och appen, e-post om
husets egen mailtjänst och adress finns) att skarp styrning slås på
automatiskt om 7 dagar om hen inte säger annat. "Stanna i skuggläge" är
ett permanent opt-out. Efter 7 dagar kontrolleras säkerhetskraven IGEN
och provskrivningen (skriv, läs tillbaka, återställ — samma väg som
skarpt-trycket) körs innan påslaget; håller kraven inte skjuts påslaget
upp med orsaken synlig i kortet, aldrig tyst och aldrig falsk framgång.

Nedräkningen startar bara när allt detta håller samtidigt, kontrollerat
i kod ur samma underlag som verifieringen (verification.current_state):
- läge = skuggläge (inte env-tvingat, inställningsfilen läsbar),
- minst en styrbar enhet sparad/godkänd,
- bakgrundsverifieringen grön (inget blockerar, ingen varning väntar
  på användarens ögon — varningar som användaren redan bekräftat i
  verifieringen räknas som bekräftade, som i godkänn-flödet),
- huvudmätare vald, huvudsäkring bekräftad,
- ingen sparad entitet unavailable/unknown (entitetshälsan),
- planen körs (molnplan färsk eller motorns lokala plan färsk),
- inga kontrollvarningar (control_alerts över info-nivå),
- ingen manuell provskrivning pågår.
Saknas något startar ingen nedräkning och inget auto-skarpt-meddelande
skickas; befintliga nästa-steg-kort gäller som förut.

Opt-out är permanent: knappen i kortet, ett uttryckligt skugglägesval
efter att funktionen först sågs (godkänn-kortets skugglägesknapp eller
manuellt byte till skuggläge efter att ha varit skarp) stoppar
nedräkningen för alltid. Hus som uttryckligen valde skuggläge FÖRE
funktionen, eller aldrig valde alls (gamla standarden), får nedräkning
+ notis med tydlig opt-out-knapp — det är Emils order.

Tillståndet persisteras i ew_settings ("auto_sharp") och överlever
omstart/uppdatering. Lås/larm/garage rörs aldrig (allowlisten orörd);
overifierade enheter förblir skuggade per enhet som förut. Tickas av
motorn (main.py) högst var 15:e minut, oftare medan provskrivning
pågår eller ägaren tryckt "Slå på skarpt nu" i appen.
"""
from __future__ import annotations

import datetime
import os
import time

KEY = "auto_sharp"
COUNTDOWN_DAYS = 7
CHECK_INTERVAL_S = 900          # fakta är dyra (HA + verifiering): kvartskoll
PROBE_TIMEOUT_S = 1800          # samma tak som skarpt-provets bevakning i webben
PROBE_RETRY_S = 86400           # misslyckat prov provas igen tidigast nästa dygn
NOTICE_RETRY_S = 86400          # olevererad startnotis provas igen en gång per dygn
LATE_NOTICE_GRACE_S = 86400     # notis som först når fram vid utgången ger ett dygn till

# Orsaker (fasta id:n) -> klartext i kortet/notisen. Texterna bor i
# språkkatalogen (svensk nyckel, alla 15 språk) som alla användartexter.
REASON_TEXTS = {
    "no_controllable_equipment": "Ingen styrbar utrustning är sparad.",
    "verification_not_green": "Verifieringen är inte grön än.",
    "meter_missing": "Elmätaren saknas.",
    "fuse_not_confirmed": "Huvudsäkringen är inte bekräftad.",
    "entity_unavailable": "En sparad enhet svarar inte just nu.",
    "plan_not_fresh": "Planen är inte färsk just nu.",
    "control_warnings": "Det finns en kontrollvarning som måste lösas först.",
    "probe_running": "En provskrivning pågår redan.",
    "probe_failed": "Provskrivningen fungerade inte.",
    "notice_not_delivered":
        "Notisen om automatisk skarp styrning har inte nått dig än.",
    "env_forced_shadow":
        "Skuggläget är påslaget i miljön och kan inte stängas av härifrån.",
    "settings_unreadable": "Inställningarna kan inte läsas just nu.",
}

_ACTIVE_STATES = ("counting", "postponed", "probing")


def _d(v) -> dict:
    return v if isinstance(v, dict) else {}


def load_state() -> dict:
    try:
        import ew_settings
        return dict(_d(ew_settings.get(KEY)))
    except Exception:
        return {}


def _save(state: dict) -> dict:
    """Sparar tillståndet. Ett opt-out som landat under en pågående tick
    (ägaren tryckte "Stanna i skuggläge" medan motorn samlade fakta)
    får aldrig skrivas över av tickens äldre bild — permanent är
    permanent även vid race."""
    import ew_settings
    fresh = _d(ew_settings.get(KEY))
    if fresh.get("opt_out") and not state.get("opt_out"):
        return fresh
    ew_settings.update(**{KEY: state})
    return state


def eligibility(facts: dict) -> list:
    """Orsaks-id:n som blockerar nedräkning/påslag just nu, tom = allt bra.

    Ren funktion över fakta-dictet (collect_facts bygger det i motorn,
    tester matar egna fakta). Varje krav ur Emils order är en egen post:
    saknas ett enda startar ingenting."""
    f = _d(facts)
    missing = []
    if f.get("settings_failed"):
        missing.append("settings_unreadable")
    if f.get("env_forced"):
        missing.append("env_forced_shadow")
    if not f.get("controllable"):
        missing.append("no_controllable_equipment")
    if not f.get("meter_ok"):
        missing.append("meter_missing")
    if not f.get("fuse_ok"):
        missing.append("fuse_not_confirmed")
    if not f.get("verification_ready"):
        missing.append("verification_not_green")
    if f.get("entity_unavailable"):
        missing.append("entity_unavailable")
    if not f.get("plan_fresh"):
        missing.append("plan_not_fresh")
    if f.get("control_warnings"):
        missing.append("control_warnings")
    if f.get("probe_running"):
        missing.append("probe_running")
    return missing


def _explicit_opt_out(state: dict, facts: dict) -> str | None:
    """Källan om ägaren uttryckligen sagt skuggläge efter att funktionen
    först sågs, annars None. Val före funktionen (eller inget val alls,
    gamla standarden) ger nedräkning + notis enligt Emils order."""
    choice = _d(_d(facts).get("shadow_choice"))
    if choice.get("mode") != "shadow" or not choice.get("explicit"):
        return None
    seen = state.get("feature_seen_at")
    at = choice.get("at")
    if not isinstance(seen, (int, float)) or not isinstance(at, (int, float)):
        return None
    if at < seen:
        return None
    if _d(facts).get("was_sharp"):
        return "manual_shadow_after_sharp"
    return "explicit_shadow_choice"


def opt_out(source: str = "opt_out_button", now: float | None = None) -> dict:
    """Permanent opt-out: huset stannar i skuggläge, nedräkningen startar
    aldrig om automatiskt."""
    ts = int(now if now is not None else time.time())
    state = load_state()
    state.update(state="opted_out", opt_out=True, opt_out_at=ts,
                 opt_out_source=source, due_at=None, started_at=None,
                 activate_requested_at=None, probe_started_at=None,
                 postponed_reasons=[])
    _save(state)
    return public_state(ts)


def request_activate(now: float | None = None) -> dict:
    """Appens "Slå på skarpt nu": motorn kör provskrivning + påslag vid
    nästa tick (inom en minut) om kraven fortfarande håller. Bara under
    en pågående nedräkning — knappen finns bara i kortet då."""
    ts = int(now if now is not None else time.time())
    state = load_state()
    if state.get("state") in ("counting", "postponed") and not state.get("opt_out"):
        state["activate_requested_at"] = ts
        _save(state)
    return public_state(ts)


def mark_manual_activation(now: float | None = None) -> dict:
    """Ägaren slog på skarpt själv (webbens knapp): nedräkningen är klar,
    opt-out-flaggan rörs inte (permanent är permanent)."""
    ts = int(now if now is not None else time.time())
    state = load_state()
    if state.get("state") in _ACTIVE_STATES:
        state.update(state="sharp", due_at=None, started_at=None,
                     activate_requested_at=None, probe_started_at=None,
                     postponed_reasons=[], activated_at=ts,
                     activated_via="manual")
        _save(state)
    return public_state(ts)


def public_state(now: float | None = None) -> dict:
    """Kortets läge för webdashboarden och appen, ur persisterat tillstånd
    (ingen faktainsamling vid sidladdning). visible bara under nedräkning,
    uppskjutet påslag eller provskrivning."""
    ts = float(now if now is not None else time.time())
    state = load_state()
    st = state.get("state") or "none"
    due = state.get("due_at")
    reasons = [r for r in (state.get("postponed_reasons") or [])
               if r in REASON_TEXTS]
    return {
        "state": st,
        "visible": st in _ACTIVE_STATES and not state.get("opt_out"),
        "opt_out": bool(state.get("opt_out")),
        "started_at": state.get("started_at"),
        "due_at": due,
        "days_left": (max(0, int(-(-(due - ts) // 86400)))
                      if isinstance(due, (int, float)) else None),
        "postponed_reasons": reasons,
        "reason_texts": [REASON_TEXTS[r] for r in reasons],
        "probe_running": st == "probing",
        "activate_requested": bool(state.get("activate_requested_at")),
        "notified": bool(state.get("notified_at")),
        "email_status": state.get("email_status"),
        "shadowed_controls": state.get("shadowed_controls") or [],
    }


# ---------- texter (svenska nycklar i språkkatalogen) ----------

def _date_text(ts: float) -> str:
    try:
        import nordpool
        tz = nordpool.price_timezone()
        return datetime.datetime.fromtimestamp(ts, tz).date().isoformat()
    except Exception:
        return datetime.datetime.fromtimestamp(ts).date().isoformat()


def start_notice(due_at: float, shadowed=()) -> tuple:
    title = "⚡ Skarp styrning slås på automatiskt"
    msg = ("Allt ser bra ut. Skarp styrning slås på automatiskt om "
           f"7 dagar ({_date_text(due_at)}) om du inte säger annat. "
           "EnergyWizard har kontrollerat utrustningen, elmätaren, "
           "huvudsäkringen och planen. Ingenting styrs skarpt förrän "
           "dess, och provskrivningen körs innan påslaget. Lås, larm "
           "och garage rörs aldrig. Öppna EnergyWizard och tryck "
           "\"Stanna i skuggläge\" om du vill stanna i skuggläge, "
           "eller \"Slå på skarpt nu\" om du inte vill vänta.")
    if shadowed:
        msg += (" Overifierad värmepump förblir i skuggläge tills "
                "du bekräftar den.")
    return title, msg


def sharp_notice(shadowed=()) -> tuple:
    title = "⚡ Skarp styrning är på"
    msg = ("Skarp styrning är på. EnergyWizard styr nu värme, laddning "
           "och varmvatten efter elpriset. Du kan slå på skuggläge "
           "när som helst.")
    if shadowed:
        msg += (" Overifierad värmepump förblir i skuggläge tills "
                "du bekräftar den.")
    return title, msg


def postponed_notice(reasons) -> tuple:
    title = "⏸️ Skarp styrning sköts upp"
    texts = " ".join(REASON_TEXTS[r] for r in reasons if r in REASON_TEXTS)
    msg = ("Allt ser inte bra ut just nu, så skarp styrning slogs inte "
           "på. EnergyWizard försöker igen när det är löst. " + texts +
           " Öppna EnergyWizard för att se kortet, eller tryck "
           "\"Stanna i skuggläge\" om du vill stanna i skuggläge.")
    return title, msg.strip()


# ---------- leverans: notis + e-post via befintliga vägar ----------

def _send_notice(title: str, message: str, tag: str) -> bool:
    """Befintlig notify-väg: push till appen/HA-telefonen (notifier.py,
    samma som alla aviseringar) + persistent notification i Home
    Assistant som ligger kvar tills ägaren kryssar bort den. True om
    minst en kanal tog emot den — annars räknas notisen som olevererad
    och påslaget skjuts upp, aldrig tyst påslagning."""
    ok = False
    try:
        import notifier
        ok = bool(notifier.send_emil(title, message, {"tag": tag},
                                     key="system")) or ok
    except Exception:
        pass
    try:
        import homeassistant
        ok = bool(homeassistant.send_persistent_notification(
            "energywizard_" + tag, title, message)) or ok
    except Exception:
        pass
    return ok


def _send_email(subject: str, body: str) -> str:
    """E-post bara via husets befintliga mekanism: egen SMTP-tjänst
    (monthly_report.mail_settings, samma som månadsrapporten) till
    sparad/registrerad adress (monthly_report.saved_email). Ingen ny
    mailtjänst uppfinns; saknas tjänst eller adress sägs det rakt ut
    i tillståndet i stället för att låtsas skickat."""
    try:
        import monthly_report
        address = monthly_report.saved_email()
        if not address:
            return "no_address"
        if not monthly_report.mail_configured():
            return "not_configured"
        cfg = monthly_report.mail_settings()
    except Exception:
        return "failed"
    try:
        import smtplib
        from email.message import EmailMessage
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = cfg["from"]
        msg["To"] = address
        msg.set_content(body)
        smtp = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)
        try:
            if cfg["starttls"]:
                smtp.starttls()
            if cfg["user"]:
                smtp.login(cfg["user"], cfg["password"])
            smtp.send_message(msg)
        finally:
            try:
                smtp.quit()
            except Exception:
                pass
        return "sent"
    except Exception:
        return "failed"


def _deliver(state: dict, title: str, message: str, tag: str,
             notify_fn, email_fn, now: float, email: bool = True) -> bool:
    """Notis (+ e-post vid start/påslag). Returnerar om notisen nådde fram
    via någon kanal; e-postens utfall sparas ärligt i tillståndet."""
    sender = notify_fn or _send_notice
    try:
        ok = bool(sender(title, message, tag))
    except Exception:
        ok = False
    if email:
        mailer = email_fn or _send_email
        try:
            state["email_status"] = mailer(title, message)
        except Exception:
            state["email_status"] = "failed"
        if state["email_status"] == "sent":
            state["email_sent_at"] = int(now)
            ok = True
    return ok


# ---------- fakta ur huset (motorns adapter) ----------

def collect_facts(cfg: dict | None = None,
                  cfg_path: str | None = None) -> dict:
    """Säkerhetskravens fakta ur samma underlag som verifieringen.
    Fel vid läsning ger saknade krav (stängt, aldrig öppet)."""
    import ew_settings
    import shadow
    settings = ew_settings.load()
    facts = {
        "shadow": shadow.active(),
        "env_forced": os.environ.get("SHADOW_MODE", "").strip().lower()
                      in ("1", "true", "ja", "yes"),
        "settings_failed": ew_settings.load_failed(),
        "shadow_choice": settings.get("shadow_choice"),
        "probe_running": isinstance(settings.get("sharp_probe_pending"), dict),
        "controllable": False, "meter_ok": False, "fuse_ok": False,
        "verification_ready": False, "verification_detail": [],
        "entity_unavailable": [], "plan_fresh": False,
        "control_warnings": [], "fingerprint": None, "items": [],
        "cfg": cfg or {}, "receipt_valid": False,
        "receipt_probe_passed": False, "was_sharp": False,
        "shadowed_controls": [],
    }
    try:
        import house_config
        path = cfg_path or os.environ.get("HOUSE_CONFIG_PATH",
                                          "/house_config.yaml")
        house = house_config.load_house_config(path)
    except Exception:
        house = cfg or {}
        path = cfg_path
    facts["cfg"] = house
    try:
        import funnel
        import onboarding_status
        facts["controllable"] = funnel.has_controllable(house)
        missing = {m["id"] for m in onboarding_status.missing(house, settings)}
        facts["meter_ok"] = "lastmatare" not in missing
        facts["fuse_ok"] = "sakring" not in missing
        steps = (funnel._load().get("steps") or {})
        facts["was_sharp"] = bool(steps.get("sharp"))
    except Exception:
        pass
    try:
        import verification
        items, saved, valid = verification.current_state(path)
        confirmed = set(verification.draft_answers(
            settings.get("sharp_verification_draft"), items))
        confirmed |= set(verification.unchanged_answers(saved, items))
        bg = verification.background_status(items, confirmed=confirmed)
        facts["items"] = items
        facts["fingerprint"] = verification.fingerprint(items)
        facts["verification_ready"] = bool(bg["ready"]) and \
            verification.validate_answers(
                items, [i["id"] for i in items]) is None
        facts["verification_detail"] = (
            [r["title"] for r in bg["blocked"]]
            + [r["title"] for r in bg["attention"]])
        facts["receipt_valid"] = bool(valid)
        probe = _d(_d(saved).get("probe"))
        facts["receipt_probe_passed"] = probe.get("state") == "passed"
        if saved:
            facts["was_sharp"] = True
        unavailable = []
        for item in items:
            for row in item.get("health") or []:
                if row.get("type") == "sakring":
                    continue
                if set(row.get("codes") or []) & {"unavailable", "unknown"}:
                    unavailable.append(row.get("label") or item["id"])
        facts["entity_unavailable"] = unavailable
    except Exception:
        pass
    try:
        facts["shadowed_controls"] = shadow.shadowed_controls(house)
    except Exception:
        pass
    # Planen körs: molnplan färsk, eller motorns lokala plan färsk
    # (heartbeat-filen skrivs varje huvudloop-varv i motorn; den här
    # ticken körs i motorn, så en färsk heartbeat bevisar att den
    # lokala grunden planerar även när molnet faller tillbaka).
    try:
        import planner_status
        cloud = planner_status.cloud_status(ew_settings.get,
                                            shadow_house=True)
        if cloud.get("state") in ("working", "shadow_working"):
            facts["plan_fresh"] = True
    except Exception:
        pass
    if not facts["plan_fresh"]:
        try:
            import heartbeat
            age = time.time() - os.path.getmtime(heartbeat.PATH)
            facts["plan_fresh"] = age <= 900
        except Exception:
            facts["plan_fresh"] = False
    try:
        import control_alerts
        import logger
        alerts = control_alerts.build(logger.get_all_overrides())
        facts["control_warnings"] = [
            a.get("title") or a.get("device") or "kontrollvarning"
            for a in alerts if a.get("level") != "info"]
    except Exception:
        pass
    return facts


# ---------- provskrivning + påslag (befintliga vägar) ----------

def _probe_start(facts: dict) -> dict:
    """Begär systemtestet av motorn exakt som webbens skarpt-tryck
    (overrides-begäran, motorn kör skriv/läs-tillbaka/återställ).
    Inget prov för utrustningen = ärlig no_probe-dom som i webben."""
    import verification
    picked = []
    try:
        import house_config
        import system_test
        cfg = _d(facts.get("cfg"))
        picked = [t["id"] for t in system_test.config_tests(
            cfg, house_config.battery_settings(cfg)) if t.get("eligible")]
    except Exception:
        picked = []
    if not picked:
        verdict = verification.probe_verdict({"state": "done", "steps": []}, [])
        return {"state": "no_probe", "tests": [], "verdict": verdict}
    try:
        import json

        import logger
        import system_test
        overrides = logger.get_all_overrides()
        req = overrides.get(system_test.OVERRIDE_REQ)
        if req and req != "false":
            return {"state": "busy", "tests": picked}
        try:
            status = json.loads(overrides.get(system_test.OVERRIDE_STATUS)
                                or "null")
        except ValueError:
            status = None
        if isinstance(status, dict) and status.get("state") == "running":
            return {"state": "busy", "tests": picked}
        started = datetime.datetime.now().isoformat(timespec="seconds")
        logger.set_override(system_test.OVERRIDE_STATUS, json.dumps(
            {"state": "running", "started": started, "auto_sharp": True,
             "reads": [], "steps": []}, ensure_ascii=False))
        logger.set_override(system_test.OVERRIDE_REQ,
                            json.dumps({"tests": picked}))
    except Exception:
        return {"state": "failed", "tests": picked}
    return {"state": "started", "tests": picked}


def _probe_poll(state: dict, facts: dict) -> dict:
    """Domen över den begärda provskrivningen ur systemtestets status.
    Gammal status från ett tidigare test räknas aldrig: statusens
    starttid måste ligga efter vår begäran."""
    import verification
    picked = state.get("probe_tests") or []
    try:
        import json

        import logger
        import system_test
        raw = logger.get_all_overrides().get(system_test.OVERRIDE_STATUS)
        status = json.loads(raw or "null")
    except Exception:
        status = None
    if not isinstance(status, dict):
        return {"state": "running"}
    started = status.get("started")
    requested = state.get("probe_started_at") or 0
    try:
        started_ts = datetime.datetime.fromisoformat(
            str(started)).timestamp() if started else 0
    except ValueError:
        started_ts = 0
    if started_ts and started_ts < requested - 120:
        return {"state": "running"}     # förra testets status, inte vårt
    verdict = verification.probe_verdict(status, picked, was_shadow=True)
    if verdict["state"] == "running":
        return {"state": "running", "verdict": verdict}
    return {"state": "passed" if verdict["ready"] else "failed",
            "verdict": verdict}


def _activate(facts: dict, verdict: dict | None, now: float) -> bool:
    """Slår på skarpt: kvitto sparas först, sedan skuggläget av — samma
    ordning som webbens _finish_sharp_activation. Provenance säger
    auto_sharp_7d, aldrig ett påhittat ägartryck."""
    import ew_settings
    import verification
    items = facts.get("items") or []
    rec = verification.receipt(items, "auto_sharp_7d", int(now))
    if verdict is not None:
        rec["probe"] = {k: verdict.get(k) for k in
                        ("state", "passed", "skipped", "read_fails",
                         "no_probe", "summary")}
    ew_settings.update(
        sharp_verification=rec, shadow_mode=None,
        sharp_verification_draft=None,
        shadow_choice={"mode": "active", "via": "auto_sharp_7d",
                       "at": int(now), "explicit": False})
    # Auto-aktiv = aktiv styrning (en brytare, Emil 2026-12-27):
    # molnstyrningen kopplas på direkt, precis som vid manuellt
    # skarpt-tryck. Uttrycklig moln-avstängning respekteras av
    # planner_auto (och den avstängningen sätter i sig skuggläge).
    try:
        import planner_auto
        planner_auto.ensure_on_sharp()
    except Exception:
        pass
    try:
        import funnel
        funnel.record_step("verification_approved")
        funnel.record_step("sharp")
    except Exception:
        pass
    try:
        import telemetry
        telemetry.send_driver_snapshot(_d(facts.get("cfg")))
    except Exception:
        pass
    return True


# ---------- tillståndsmaskinen ----------

def _start_countdown(state: dict, facts: dict, now: float,
                     notify_fn, email_fn, source: str) -> dict:
    due = now + COUNTDOWN_DAYS * 86400
    state.update(state="counting", started_at=int(now), due_at=int(due),
                 source=source, fingerprint=facts.get("fingerprint"),
                 notified_fingerprint=facts.get("fingerprint"),
                 notified_at=None, notice_last_try=None,
                 email_status=None, email_sent_at=None,
                 postponed_reasons=[], postponed_notified_for=None,
                 probe_started_at=None, probe_tests=[],
                 probe_retry_at=None, activate_requested_at=None,
                 shadowed_controls=facts.get("shadowed_controls") or [])
    title, msg = start_notice(due, state["shadowed_controls"])
    state["notice_last_try"] = int(now)
    if _deliver(state, title, msg, "auto_sharp_start",
                notify_fn, email_fn, now):
        state["notified_at"] = int(now)
    _save(state)
    return {"action": "started", "due_at": int(due),
            "notified": bool(state["notified_at"])}


def _postpone(state: dict, reasons: list, now: float,
              notify_fn, email_fn) -> dict:
    state.update(state="postponed", postponed_reasons=list(reasons),
                 probe_started_at=None, activate_requested_at=None)
    key = ",".join(reasons)
    if state.get("postponed_notified_for") != key:
        title, msg = postponed_notice(reasons)
        if _deliver(state, title, msg, "auto_sharp_postponed",
                    notify_fn, email_fn, now, email=False):
            state["postponed_notified_for"] = key
    _save(state)
    return {"action": "postponed", "reasons": list(reasons)}


def _finish_activation(state: dict, facts: dict, verdict, now: float,
                       notify_fn, email_fn, activate_fn) -> dict:
    if load_state().get("opt_out"):
        return {"action": "opted_out"}
    activate = activate_fn or _activate
    if not activate(facts, verdict, now):
        return _postpone(state, ["probe_failed"], now, notify_fn, email_fn)
    state.update(state="sharp", activated_at=int(now),
                 activated_via="auto_sharp_7d", due_at=None,
                 started_at=None, activate_requested_at=None,
                 probe_started_at=None, postponed_reasons=[],
                 shadowed_controls=facts.get("shadowed_controls") or [])
    title, msg = sharp_notice(state["shadowed_controls"])
    _deliver(state, title, msg, "auto_sharp_on", notify_fn, email_fn, now)
    _save(state)
    return {"action": "activated"}


def tick(now: float | None = None, facts: dict | None = None,
         notify_fn=None, email_fn=None, probe_start_fn=None,
         probe_poll_fn=None, activate_fn=None) -> dict:
    """Ett varv i tillståndsmaskinen. Fakta/funktioner injiceras i tester;
    i motorn samlas fakta live och befintliga vägar används."""
    ts = float(now if now is not None else time.time())
    state = load_state()
    if not isinstance(state.get("feature_seen_at"), (int, float)):
        state["feature_seen_at"] = int(ts)
        _save(state)
    if state.get("opt_out"):
        return {"action": "opted_out"}
    if facts is None:
        facts = collect_facts()
    state["last_check_at"] = int(ts)
    state["shadowed_controls"] = facts.get("shadowed_controls") or []

    explicit = _explicit_opt_out(state, facts)
    if explicit:
        state.update(state="opted_out", opt_out=True, opt_out_at=int(ts),
                     opt_out_source=explicit, due_at=None, started_at=None,
                     activate_requested_at=None, probe_started_at=None,
                     postponed_reasons=[])
        _save(state)
        return {"action": "opted_out", "source": explicit}

    if not facts.get("shadow"):
        if state.get("state") in _ACTIVE_STATES:
            state.update(state="sharp", due_at=None, started_at=None,
                         activate_requested_at=None, probe_started_at=None,
                         postponed_reasons=[], activated_at=int(ts),
                         activated_via="manual")
            _save(state)
            return {"action": "already_sharp"}
        _save(state)
        return {"action": "sharp"}

    missing = eligibility(facts)
    st = state.get("state") or "none"

    if st not in _ACTIVE_STATES:
        if missing:
            state["last_missing"] = missing
            _save(state)
            return {"action": "none", "missing": missing}
        return _start_countdown(state, facts, ts, notify_fn, email_fn,
                                source="all_green")

    # Utrustningen ändrades sedan notisen: ägaren ska få en ny
    # 7-dagarsperiod för det hus som faktiskt ska slås på skarpt.
    if (st in ("counting", "postponed") and not missing
            and state.get("notified_fingerprint")
            and facts.get("fingerprint")
            and facts["fingerprint"] != state["notified_fingerprint"]
            and not state.get("activate_requested_at")):
        return _start_countdown(state, facts, ts, notify_fn, email_fn,
                                source="equipment_changed")

    if st == "probing":
        if missing:
            return _postpone(state, missing, ts, notify_fn, email_fn)
        poll = (probe_poll_fn or _probe_poll)(state, facts)
        if poll.get("state") == "running":
            if ts - float(state.get("probe_started_at") or ts) \
                    > PROBE_TIMEOUT_S:
                state["probe_retry_at"] = int(ts + PROBE_RETRY_S)
                return _postpone(state, ["probe_failed"], ts,
                                 notify_fn, email_fn)
            _save(state)
            return {"action": "probing"}
        if poll.get("state") == "passed" and \
                facts.get("fingerprint") == state.get("fingerprint"):
            return _finish_activation(state, facts, poll.get("verdict"),
                                      ts, notify_fn, email_fn, activate_fn)
        state["probe_retry_at"] = int(ts + PROBE_RETRY_S)
        return _postpone(state, ["probe_failed"], ts, notify_fn, email_fn)

    due = state.get("due_at")
    requested = bool(state.get("activate_requested_at"))
    due_reached = requested or (isinstance(due, (int, float)) and ts >= due)

    if not due_reached:
        state["postponed_reasons"] = missing
        # Oleverterad startnotis provas igen en gång per dygn; kortet
        # i webben/appen syns under tiden.
        if not state.get("notified_at") and ts - float(
                state.get("notice_last_try") or 0) >= NOTICE_RETRY_S:
            title, msg = start_notice(due, state["shadowed_controls"])
            state["notice_last_try"] = int(ts)
            if _deliver(state, title, msg, "auto_sharp_start",
                        notify_fn, email_fn, ts):
                state["notified_at"] = int(ts)
        _save(state)
        return {"action": "counting", "missing": missing,
                "due_at": due}

    # Utgången nådd (eller ägaren tryckte "Slå på skarpt nu"):
    # säkerhetskraven kontrolleras igen, här och nu.
    if missing:
        return _postpone(state, missing, ts, notify_fn, email_fn)

    if not state.get("notified_at") and not requested:
        # Ingen tyst påslagning: har startnotisen aldrig nått fram via
        # någon kanal provas den igen nu, och påslaget väntar ett dygn
        # från leveransen så ägaren hinner säga annat.
        title, msg = start_notice(due, state["shadowed_controls"])
        state["notice_last_try"] = int(ts)
        if _deliver(state, title, msg, "auto_sharp_start",
                    notify_fn, email_fn, ts):
            state["notified_at"] = int(ts)
            state["due_at"] = int(ts + LATE_NOTICE_GRACE_S)
            state["state"] = "counting"
            state["postponed_reasons"] = []
            _save(state)
            return {"action": "notice_late_extended",
                    "due_at": state["due_at"]}
        return _postpone(state, ["notice_not_delivered"], ts,
                         notify_fn, email_fn)

    if float(state.get("probe_retry_at") or 0) > ts and not requested:
        return _postpone(state, ["probe_failed"], ts, notify_fn, email_fn)

    # Giltigt kvitto med grön provskrivning för exakt den här
    # utrustningen: provet är redan gjort, skriv inte igen i onödan.
    if facts.get("receipt_valid") and facts.get("receipt_probe_passed") \
            and facts.get("fingerprint") == state.get("fingerprint"):
        return _finish_activation(state, facts, None, ts,
                                  notify_fn, email_fn, activate_fn)

    started = (probe_start_fn or _probe_start)(facts)
    if started.get("state") == "busy":
        return _postpone(state, ["probe_running"], ts, notify_fn, email_fn)
    if started.get("state") == "no_probe":
        return _finish_activation(state, facts, started.get("verdict"),
                                  ts, notify_fn, email_fn, activate_fn)
    if started.get("state") != "started":
        state["probe_retry_at"] = int(ts + PROBE_RETRY_S)
        return _postpone(state, ["probe_failed"], ts, notify_fn, email_fn)
    state.update(state="probing", probe_started_at=int(ts),
                 probe_tests=started.get("tests") or [],
                 fingerprint=facts.get("fingerprint"),
                 postponed_reasons=[])
    _save(state)
    return {"action": "probing"}


_tick_running = False


def maybe_tick(cfg: dict | None = None) -> dict:
    """Motorns ingång (main.py, varje minut): billig grind först så
    faktainsamlingen (HA + verifiering) körs högst var 15:e minut —
    oftare bara medan provskrivning pågår eller ägaren bett om
    påslag nu. Körs i egen tråd: faktainsamlingen kan ta tid när HA
    eller databasen svarar långsamt och får aldrig blockera motorns
    huvudloop. Får aldrig störa motorn."""
    global _tick_running
    try:
        state = load_state()
        ts = time.time()
        urgent = state.get("state") == "probing" or \
            bool(state.get("activate_requested_at"))
        last = float(state.get("last_check_at") or 0)
        if not urgent and ts - last < CHECK_INTERVAL_S:
            return {"action": "throttled"}
        if state.get("opt_out"):
            return {"action": "opted_out"}
        if _tick_running:
            return {"action": "running"}
        _tick_running = True

        def _run():
            global _tick_running
            try:
                result = tick(now=ts, facts=collect_facts(cfg))
                if result.get("action") not in ("none", "counting",
                                                "sharp", "throttled"):
                    print(f"⚡ Auto-skarpt: {result}")
            except Exception as e:
                print(f"⚠️ Auto-skarpt misslyckades: "
                      f"{type(e).__name__}: {e}")
            finally:
                _tick_running = False

        import threading
        threading.Thread(target=_run, daemon=True,
                         name="auto-sharp").start()
        return {"action": "started_thread"}
    except Exception as e:
        print(f"⚠️ Auto-skarpt misslyckades: {type(e).__name__}: {e}")
        return {"action": "error"}
