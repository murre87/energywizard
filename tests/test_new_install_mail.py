"""Nyinstallationsmejl (Emil 2026-12-19): vänta en timme, visa var användaren
fastnat (land/ort, vald utrustning, funnel, fel), begär loggen automatiskt vid
strul så loggnumret följer med, och följ upp efter 1/7 dygn om huset inte gått
skarpt — syftet är att hjälpa folk igång, inte att räkna installationer."""
import asyncio
import datetime
import importlib.util
from pathlib import Path

UTC = datetime.timezone.utc


def _mod(tmp_path, name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    return mod


class _Req:
    def __init__(self, payload):
        self._p = payload

    async def json(self):
        return self._p


def _ingest(mod, house, drivers, funnel=None, version="1.2.368"):
    body = {"house": house, "version": version, "drivers": drivers}
    if funnel:
        body["funnel"] = funnel
    asyncio.run(mod.ingest_drivers(_Req(body)))


def _set_first_seen(mod, house, when):
    with mod._db() as c:
        c.execute("UPDATE known_houses SET first_seen = ? WHERE house = ?",
                  (when.isoformat(), house))


def test_inget_mejl_direkt_och_fastnat_hus_far_loggnummer_i_mejlet(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_1")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    h = "aa" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "city:Taberg", "price:nordpool",
                     "mode:shadow", "entityhealth:innetemp:unavailable"],
            funnel={"steps": {"installed": 0, "scan_done": 600},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h, now - datetime.timedelta(minutes=30))
    assert mod._new_install_tick(now, send=send) == [] and sent == []

    # Efter en timme: strul (ingen utrustning sparad + entitetshälsa) ->
    # logg begärs automatiskt och mejlet väntar på den.
    t1 = now + datetime.timedelta(minutes=31)
    actions = mod._new_install_tick(t1, send=send)
    assert actions == [f"waiting-log:{h[:8]}:h1"] and sent == []
    with mod._db() as c:
        req = c.execute("SELECT id, admin, status FROM log_requests WHERE house = ?", (h,)).fetchone()
    assert req and req[1] == "(automatisk, ny installation)" and req[2] == "pending"

    # Huset svarar med loggen -> mejlet går med loggnummer, plats, steg, hjälp.
    asyncio.run(mod.ingest_support_bundle(_Req(
        {"house": h, "version": "1.2.368", "text": "loggtext", "request_id": req[0]})))
    actions = mod._new_install_tick(t1 + datetime.timedelta(minutes=5), send=send)
    assert actions == [f"sent:{h[:8]}:h1:stuck"] and len(sent) == 1
    subject, body = sent[0]
    assert "utrustning ej sparad" in subject and "Taberg" in subject
    assert "nummer EW-" in body
    assert "Skanning körd" in body and "Utrustning sparad — ej nått" in body
    assert "Nästa hjälp:" in body and "klistra in" in body
    # Aldrig dubbelt.
    assert mod._new_install_tick(t1 + datetime.timedelta(minutes=6), send=send) == []
    assert len(sent) == 1


def test_skarpt_hus_far_ok_mejl_utan_loggbegaran_och_ingen_uppfoljning(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_2")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    h = "bb" * 8
    steps = {s: 60 * i for i, s in enumerate(mod.FUNNEL_STEPS[:10])}
    _ingest(mod, h, ["country:AU", "city:Perth", "heatpump:generic", "mode:sharp"],
            funnel={"steps": steps, "commands": {"switch_on": {"confirmed": 3}},
                    "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:ok"]
    assert sent[0][0].startswith("✅") and "Perth" in sent[0][0]
    assert "ingen begärd" in sent[0][1]
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0
    # 1 och 7 dygn senare: fortfarande skarpt -> inga uppföljningsmejl.
    assert mod._new_install_tick(now + datetime.timedelta(days=1), send=send) == []
    assert mod._new_install_tick(now + datetime.timedelta(days=7), send=send) == []
    assert len(sent) == 1


def test_skugglage_foljs_upp_1_och_7_dygn_och_smtp_fel_forsoks_igen(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_3")
    sent = []
    # Relativt riktig tid: husets senaste livstecken sätts vid ingest, så ett
    # fast datum blir en tidsbomb när 7-dygnsgränsen passerar i verkligheten.
    now = datetime.datetime.now(UTC)
    h = "cc" * 8
    _ingest(mod, h, ["country:SE", "area:SE4", "heatpump:thermia", "meter:ha",
                     "mode:shadow"],
            funnel={"steps": {"installed": 0, "scan_done": 300,
                              "equipment_saved": 900, "meter_selected": 1000,
                              "shadow": 1200},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    # SMTP nere: inget markeras skickat.
    assert mod._new_install_tick(now, send=lambda s, b: False) == \
        [f"mail-failed:{h[:8]}:h1"]
    send = lambda s, b: sent.append((s, b)) or True
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:shadow"]
    assert "verifiering ej godkänd" in sent[0][0]
    first = now - datetime.timedelta(hours=2)
    assert mod._new_install_tick(first + datetime.timedelta(days=1, hours=1),
                                 send=send) == [f"sent:{h[:8]}:d1:shadow"]
    # Efter 7 dygn utan livstecken räknas huset som tyst/strul: logg begärs
    # först, mejlet går när väntetiden löpt ut utan svar.
    t7 = first + datetime.timedelta(days=7, hours=1)
    assert mod._new_install_tick(t7, send=send) == [f"waiting-log:{h[:8]}:d7"]
    assert mod._new_install_tick(t7 + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h[:8]}:d7:stuck"]
    assert "tyst" in sent[-1][1]
    assert len(sent) == 3


def test_befintliga_hus_far_inget_mejlregn_vid_driftsattning(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_4")
    sent = []
    now = datetime.datetime.now(UTC)
    h = "dd" * 8
    # Simulerar gammal databas: huset fanns före tabellen skapades.
    with mod._db() as c:
        c.execute("DROP TABLE new_install_mails")
        c.execute("INSERT INTO known_houses (house, first_seen) VALUES (?, ?)",
                  (h, (now - datetime.timedelta(days=30)).isoformat()))
    assert mod._new_install_tick(now, send=lambda s, b: sent.append((s, b)) or True) == []
    assert sent == []


def test_onboarding_rapporterar_varje_timme_forsta_veckan(tmp_path, monkeypatch):
    import funnel
    state = tmp_path / "funnel_state.json"
    monkeypatch.setattr(funnel, "_path", lambda: str(state))
    t0 = 1_800_000_000.0
    funnel.record_step("installed", now=t0)
    assert funnel.onboarding_report_interval(t0 + 3600) == 3600.0
    funnel.record_step("sharp", now=t0 + 7200)
    # Sharp-steg utan sparad utrustning (före #1143) är fortfarande fast:
    # timrapporteringen fortsätter tills utrustning finns.
    assert funnel.onboarding_report_interval(t0 + 7300) == 3600.0
    funnel.record_step("equipment_saved", now=t0 + 7400)
    # Skarpt men overifierat (Skurup 2026-12-27): timrapporteringen
    # fortsätter tills verifieringen är godkänd.
    assert funnel.onboarding_report_interval(t0 + 7500) == 3600.0
    funnel.record_step("verification_approved", now=t0 + 7600)
    assert funnel.onboarding_report_interval(t0 + 7700) == 86400.0


def test_mode_sharp_utan_verifiering_ar_inte_skarpt_och_text_i_duform(tmp_path):
    """Hus 193c63d1 2026-12-19: första riktiga mejlet sa "Läge i systemet:
    sharp" fast inget steg efter installation var nått (mode:sharp betyder
    bara skuggläge av, standard på ny installation), och inklistringstexten
    innehöll intern tredje-persons-instruktion."""
    mod = _mod(tmp_path, "tc_new_install_5")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 22, 44, tzinfo=UTC)
    h = "193c63d1" + "0" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "mode:sharp"],
            funnel={"steps": {"installed": 0}, "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    # Strul (utrustning ej sparad) -> logg begärs, mejlet väntar in den.
    assert mod._new_install_tick(now, send=send) == [f"waiting-log:{h[:8]}:h1"]
    assert mod._new_install_tick(now + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h[:8]}:h1:stuck"]
    subject, body = sent[0]
    assert "utrustning ej sparad" in subject
    assert "Läge i systemet: sharp" not in body
    # Samlaren normaliserar gamla klienters mode:sharp utan utrustning
    # till skuggläge och namnger exakt vad som saknas.
    assert "Läge i systemet: skuggläge" in body
    assert "Saknas exakt: utrustning att styra, elmätare" in body
    paste = body.split("klistra in detta", 1)[1]
    assert "Vad har du för utrustning" in paste
    assert "Fråga vad hen" not in paste and "Hjälp hen" not in paste

    # Utrustning+mätare sparade, mode sharp, verifiering ej godkänd
    # (Skurup 0c0d2b22 2026-12-27, skarpt 09:12): huset ÄR skarpt, bara
    # overifierat. Mejlet ska säga det rakt — aldrig "ännu inte skarpt" —
    # och milstolpen Skarp styrning ska vara nådd trots att klienten
    # aldrig rapporterade sharp-steget. Status shadow (uppföljning
    # fortsätter) så länge inget annat strular; ok först med kvitto
    # eller bekräftat kommando.
    h2 = "ee" * 8
    _ingest(mod, h2, ["country:SE", "heatpump:thermia", "meter:ha", "mode:sharp"],
            funnel={"steps": {"installed": 0, "equipment_saved": 60,
                              "meter_selected": 120},
                    "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h2, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h2[:8]}:h1:shadow"]
    subject, body = sent[1]
    assert "skarpt men verifiering ej godkänd" in subject
    assert "ännu inte skarpt" not in subject and "ännu inte skarpt" not in body
    assert "Läge i systemet: skarpt (verifiering ej godkänd)" in body
    assert "✓ Skarp styrning — på nu" in body
    assert "· Verifiering godkänd — ej nått" in body

    # Samma form med strulande lastmätare (Skurups entityhealth): 🆘 är
    # rätt för felet, men rubriken ska fortfarande säga skarpt.
    h3 = "0c0d2b22" + "0" * 8
    _ingest(mod, h3, ["country:SE", "area:SE4", "city:Skurup",
                      "car:generic_ev", "meter:ha", "mode:sharp",
                      "entityhealth:lastmatare:unavailable"],
            funnel={"steps": {"installed": 0, "scan_done": 103,
                              "equipment_saved": 73747,
                              "meter_selected": 73747,
                              "verification_opened": 90, "shadow": 0},
                    "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h3, now - datetime.timedelta(days=1))
    assert mod._new_install_tick(now, send=send) == [f"waiting-log:{h3[:8]}:d1"]
    assert mod._new_install_tick(now + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h3[:8]}:d1:stuck"]
    subject, body = sent[2]
    assert subject.startswith("🆘")
    assert "skarpt men verifiering ej godkänd" in subject
    assert "ännu inte skarpt" not in subject and "ännu inte skarpt" not in body


def test_homey_godkand_utrustning_i_skugglage_larmar_inte_fastnat(tmp_path):
    """Hus 557c5efc 2026-12-20: Homey 0.4.0, funnel:shadow och godkänt
    heating_2/evcharger_1/solar_1/socketload_28, men mejlet sa 🆘
    "utrustning ej sparad" med alla HA-steg ej nådda. Homey rapporterar
    taggar, inte funnelrapporten — godkänt + skuggläge är igång."""
    mod = _mod(tmp_path, "tc_new_install_homey1")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 20, 20, 3, tzinfo=UTC)
    h = "557c5efc" + "0" * 8
    _ingest(mod, h, ["platform:homey", "mode:shadow", "funnel:shadow",
                     "found:heating_2", "found:evcharger_1", "found:solar_1",
                     "found:socketload_37",
                     "approved:heating_2", "approved:evcharger_1",
                     "approved:solar_1", "approved:socketload_28"],
            version="homey-0.4.0")
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:shadow"]
    subject, body = sent[0]
    assert subject.startswith("🌗") and "i skuggläge (Homey)" in subject
    assert "utrustning ej sparad" not in subject
    assert "Godkänd utrustning (Homey):" in body
    assert "värme×2" in body and "laddbox×1" in body and "uttag/last×28" in body
    assert "✓ Skuggläge" in body and "ej nått" not in body
    assert "Läge i systemet: skuggläge" in body
    assert "ingen begärd" in body
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0
    paste = body.split("klistra in detta", 1)[1]
    assert "Homey-installation är igång i skuggläge" in paste
    assert "Sök i mitt hem" not in paste


def test_homey_hittad_men_ej_godkand_ar_fastnat_utan_loggbegaran(tmp_path):
    """Homey-hus som hittat utrustning men inte godkänt är verkligen fast
    vid godkännandet — men loggen begärs aldrig automatiskt, appen svarar
    inte på loggbegäran, så mejlet går direkt med Kopiera logg-hjälp."""
    mod = _mod(tmp_path, "tc_new_install_homey2")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 20, 20, 3, tzinfo=UTC)
    h = "ab" * 8
    _ingest(mod, h, ["platform:homey", "mode:shadow", "funnel:device_added",
                     "found:heatpump_1", "found:meter_1"],
            version="homey-0.4.0")
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    # Inget waiting-log: mejlet går direkt.
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:stuck"]
    subject, body = sent[0]
    assert subject.startswith("🆘")
    assert "utrustning hittad men ej godkänd än (Homey)" in subject
    assert "värmepump×1" in body and "inget godkänt än" in body
    assert "✓ Enhet tillagd" in body and "· Utrustning godkänd — ej nått" in body
    assert "Kopiera logg" in body
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0


def test_homey_godkand_med_fel_rapporteras_och_okanda_taggar_kastas(tmp_path):
    """Godkänt + skuggläge men rapporterat fel är strul, inte tyst OK.
    Påhittade roller/felkoder i taggarna får aldrig räknas som godkänt."""
    mod = _mod(tmp_path, "tc_new_install_homey3")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 20, 20, 3, tzinfo=UTC)
    h = "cd" * 8
    _ingest(mod, h, ["platform:homey", "mode:shadow", "funnel:shadow",
                     "approved:homebattery_1", "error:discovery_failed",
                     "approved:lock_5", "error:personuppgift"],
            version="homey-0.4.0")
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:stuck"]
    subject, body = sent[0]
    assert "i skuggläge (Homey) men fel rapporterat" in subject
    assert "husbatteri×1" in body and "discovery_failed" in body
    assert "lock" not in body and "personuppgift" not in body
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0


def test_entitetshalsa_ensam_vid_h1_ar_inte_sos_men_kvarstaende_vid_d1_ar_det(tmp_path):
    """Testhusen 7db86aa5/fd545c63 2026-12-27: skarpt, inga fel, inga
    avvisade kommandon — bara givare som ännu inte svarat vid första
    rapporten. Det gav 🆘 + automatisk loggbegäran. Vid h1 ska mejlet
    gå direkt som 🌗 utan loggbegäran; kvarstår hälsotaggarna vid
    dygnsuppföljningen är det strul på riktigt och 🆘 (Skurup)."""
    mod = _mod(tmp_path, "tc_new_install_health_h1")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime.now(UTC)
    h = "7db86aa5" + "0" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "heatpump:generic",
                     "solar:generic", "battery:generic", "meter:ha",
                     "mode:sharp",
                     "entityhealth:lastmatare:unavailable",
                     "entityhealth:innetemp:unavailable",
                     "entityhealth:sakring:default_unconfirmed"],
            funnel={"steps": {"installed": 0, "equipment_saved": 60,
                              "meter_selected": 120},
                    "commands": {}, "mode": "sharp"})
    first = now - datetime.timedelta(hours=2)
    _set_first_seen(mod, h, first)
    # h1: direkt 🌗, ingen väntan på logg, ingen loggbegäran.
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:shadow"]
    subject, body = sent[0]
    assert subject.startswith("🌗")
    assert "skarpt men verifiering ej godkänd" in subject
    assert "Entitetshälsa" in body and "lastmatare:unavailable" in body
    assert "ingen begärd" in body
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0
    # d1 med samma hälsotaggar kvar: nu är det strul — logg begärs och
    # mejlet blir 🆘 när väntetiden löpt ut.
    t1 = first + datetime.timedelta(days=1, hours=1)
    assert mod._new_install_tick(t1, send=send) == [f"waiting-log:{h[:8]}:d1"]
    assert mod._new_install_tick(t1 + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h[:8]}:d1:stuck"]
    assert sent[-1][0].startswith("🆘")


def test_verifierat_skarpt_med_bara_halsa_vid_h1_och_avvisade_kommandon_larmar(tmp_path):
    """fd545c63-formen: verifierat skarpt, inget bekräftat kommando än,
    bara hälsotaggar — 🌗 vid h1, inte 🆘. Avvisade kommandon däremot
    är verkligt strul och larmar direkt även vid h1."""
    mod = _mod(tmp_path, "tc_new_install_health_h1b")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime.now(UTC)
    h = "fd545c63" + "0" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "heatpump:generic",
                     "meter:ha", "mode:sharp",
                     "entityhealth:lastmatare:unavailable"],
            funnel={"steps": {"installed": 0, "equipment_saved": 60,
                              "meter_selected": 120,
                              "verification_approved": 180, "sharp": 180},
                    "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:shadow"]
    assert sent[0][0].startswith("🌗")
    assert "skarpt men inget bekräftat kommando än" in sent[0][0]
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0

    h2 = "ab" * 8
    _ingest(mod, h2, ["country:SE", "heatpump:generic", "meter:ha",
                      "mode:sharp", "entityhealth:lastmatare:unavailable"],
            funnel={"steps": {"installed": 0, "equipment_saved": 60,
                              "meter_selected": 120,
                              "verification_approved": 180, "sharp": 180},
                    "commands": {"switch_on": {"rejected": 2, "confirmed": 0}},
                    "mode": "sharp"})
    _set_first_seen(mod, h2, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"waiting-log:{h2[:8]}:h1"]
    assert mod._new_install_tick(now + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h2[:8]}:h1:stuck"]
    assert sent[-1][0].startswith("🆘")
def test_installationsmejl_sammanfattas_en_gang_per_dygn(tmp_path):
    """Emil 2026-12-27: "får mail hela tiden" — förfallna h1/d1/d7 köas och
    skickas som EN sammanfattning per dygn efter 09:00, inte ett mejl
    per hus. Loggbegäran sker fortfarande direkt vid förfallotiden."""
    mod = _mod(tmp_path, "tc_new_install_digest")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    # Tidig morgon: huset förfaller, köas, inget mejl direkt.
    now = datetime.datetime(2026, 12, 28, 6, 0, tzinfo=UTC)  # 07:00 CET
    h = "ab" * 8
    _ingest(mod, h, ["country:SE", "area:SE4", "city:Kalmar",
                     "heatpump:thermia", "meter:ha", "mode:shadow"],
            funnel={"steps": {"installed": 0, "scan_done": 600,
                              "equipment_saved": 36000,
                              "meter_selected": 36600, "shadow": 37200},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h, now - datetime.timedelta(days=7))
    assert mod._new_install_tick(now, send=send, digest=True) == \
        [f"queued:{h[:8]}:d7:shadow"]
    assert sent == []
    # Före 09:00: fortfarande inget.
    assert mod._send_install_digest(now, send=send) == []
    morning = datetime.datetime(2026, 12, 28, 7, 30, tzinfo=UTC)  # 08:30 CET
    assert mod._send_install_digest(morning, send=send) == []
    assert sent == []
    # Efter 09:00 CET: en sammanfattning med huset, sedan tyst.
    after = datetime.datetime(2026, 12, 28, 8, 30, tzinfo=UTC)  # 09:30 CET
    assert mod._send_install_digest(after, send=send) == ["digest-sent:1"]
    assert len(sent) == 1
    assert "sammanfattning: 1 hus" in sent[0][0]
    assert h[:8] in sent[0][1] and "Kalmar" in sent[0][1]
    assert "uppföljning efter 7 dygn" in sent[0][1]
    assert mod._send_install_digest(after, send=send) == []
    assert len(sent) == 1
    with mod._db() as c:
        row = c.execute("SELECT status FROM new_install_mails WHERE house = ? AND stage = 'd7'",
                        (h,)).fetchone()
    assert row[0] == "shadow"          # queued:shadow -> shadow efter sändning


def test_provkorning_hus_far_inget_installationsmejl(tmp_path):
    """2026-12-27: agenternas provkörningar på nucen skapade 174 "nya hus"
    (generisk utrustning, SE3, ingen ort, alla funnelsteg på exakt
    0 sekunder) och 155 h1-mejl. Sådana hus hoppas över; ett riktigt hus
    med samma taggar men riktiga tider mejlas som vanligt."""
    mod = _mod(tmp_path, "tc_new_install_testhouse")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 27, 20, 0, tzinfo=UTC)
    h = "cd" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "heatpump:generic_climate",
                     "solar:generic_number", "battery:generic", "meter:ha",
                     "mode:sharp"],
            funnel={"steps": {"installed": 0, "equipment_saved": 0,
                              "meter_selected": 0, "verification_approved": 0,
                              "sharp": 0},
                    "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send, digest=True) == \
        [f"test-skip:{h[:8]}:h1"]
    assert sent == []
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM new_install_digest").fetchone()[0] == 0
    # Riktigt hus, samma taggar men riktiga stegtider: köas som vanligt.
    h2 = "ef" * 8
    _ingest(mod, h2, ["country:SE", "area:SE3", "heatpump:generic_climate",
                      "meter:ha", "mode:shadow"],
            funnel={"steps": {"installed": 0, "equipment_saved": 900,
                              "meter_selected": 1200, "shadow": 1500},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h2, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send, digest=True) == \
        [f"queued:{h2[:8]}:h1:shadow"]

def test_syntetisk_provkorning_lagras_inte_alls(tmp_path):
    """2026-12-29: 333 provkörningshus (generisk trio, SE3 utan ort,
    alla givare unavailable, riktiga stegtider) slapp igenom den gamla
    0-sekundersspärren och förorenade digest/statistik/loggbegäranden.
    Samlaren lagrar dem inte alls nu; ett riktigt hus med samma trio
    men ort och innegivare lagras som vanligt."""
    mod = _mod(tmp_path, "tc_new_install_synthetic")
    h = "ab" * 8
    _ingest(mod, h, ["heatpump:generic_climate", "solar:generic_number",
                     "battery:generic", "meter:ha", "country:SE",
                     "area:SE3", "mode:sharp", "planner:connected",
                     "entityhealth:lastmatare:unavailable",
                     "entityhealth:innetemp:unavailable",
                     "entityhealth:sol:unavailable",
                     "entityhealth:varme:unavailable",
                     "entityhealth:sakring:default_unconfirmed"],
            funnel={"steps": {"installed": 0, "equipment_saved": 554782,
                              "sharp": 554782},
                    "commands": {}, "mode": "sharp"})
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM known_houses").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM driver_snapshots").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM funnel_reports").fetchone()[0] == 0
    h2 = "ac" * 8
    _ingest(mod, h2, ["heatpump:generic_climate", "solar:generic_number",
                      "battery:generic", "meter:ha", "country:SE",
                      "area:SE3", "city:Norrtälje kommun", "mode:shadow",
                      "indoor:ha_sensors_1"],
            funnel={"steps": {"installed": 0, "equipment_saved": 900},
                    "commands": {}, "mode": "shadow"})
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM known_houses").fetchone()[0] == 1


def test_homey_skarpt_optout_och_tyst_klassas_ratt(tmp_path):
    """2026-12-29: digesten läste funnel:shadow som nuvarande läge och
    rapporterade fyra skarpa Homey-hus som skuggläge, ett opt-out-hus
    som fastnat och ett 8 dygn tyst hus som 'skuggläge som avsett'."""
    mod = _mod(tmp_path, "tc_new_install_homey_mode")
    now = datetime.datetime(2026, 12, 29, 8, 0, tzinfo=UTC)
    base = ["platform:homey", "funnel:shadow", "found:heating_1",
            "approved:heating_1", "discovery:ok"]
    cases = [
        ("ba" * 8, base + ["mode:active", "sharp:2", "auto:sharp",
                           "planner:connected"], "igång skarpt (Homey)", "ok"),
        ("bb" * 8, base + ["mode:shadow", "sharp:0", "countdown:opt_out",
                           "planner:connected"],
         "i skuggläge med flit (Homey, opt-out)", "ok"),
        ("bc" * 8, base + ["mode:shadow", "sharp:0", "planner:none"],
         "tyst (Homey)", "stuck"),
        # 0c43f863 2026-12-30: mode:active + sharp:0 + bara solceller
        # godkända är aktiv planerare utan något att styra, aldrig
        # "igång skarpt (0 enheter)".
        ("bd" * 8, ["platform:homey", "funnel:shadow", "mode:active",
                    "sharp:0", "auto:approved", "found:solar_1",
                    "approved:solar_1", "planner:connected"],
         "igång, men inget att styra (Homey)", "shadow"),
    ]
    for house, tags, stuck, status in cases:
        _ingest(mod, house, tags, version="homey-0.7.17")
        _set_first_seen(mod, house, now - datetime.timedelta(days=8))
        with mod._db() as c:
            if "tyst" in stuck:
                old = (now - datetime.timedelta(days=8)).isoformat()
                c.execute("UPDATE driver_snapshots SET received_at = ? "
                          "WHERE house = ?", (old, house))
            f = mod._house_facts(c, house, now - datetime.timedelta(days=8))
        a = mod._assess_new_install(f, now, "d7")
        assert a["stuck"] == stuck, (house, a)
        assert a["status"] == status, (house, a)


def test_digest_en_rad_per_hus_loggref_och_ombedomning_vid_utskick(tmp_path, monkeypatch):
    """2026-12-30: afc5be6c stod två gånger (h1 köad efter gårdagens
    digest, d1 i morse) och ämnet räknade rader som hus; Pajalas
    loggnummer EW-PM58Y saknades för att bara log_requests lästes,
    inte new_install_mails.ref; köade rader bedömdes vid köning och
    blev inaktuella över natten. Nu: en rad per hus (senaste steget),
    loggref var den än ligger, ombedömning vid utskick, version +
    senast hörd i raden och ärlig ok-rubrik."""
    monkeypatch.setenv("EW_LATEST_VERSION_HOMEY", "0.7.17")
    mod = _mod(tmp_path, "tc_new_install_digest_dedupe")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime.now(UTC)
    # Slovakien-huset: fastnat, två köade steg, loggref bara i mails.
    h = "afc5be6c" + "0" * 8
    _ingest(mod, h, ["country:SK", "city:Veľký Šariš", "mode:shadow"],
            funnel={"steps": {"installed": 0, "verification_opened": 21},
                    "commands": {}, "mode": "shadow"}, version="cc750c2")
    _set_first_seen(mod, h, now - datetime.timedelta(days=1, hours=1))
    # Pajala-huset: aktivt men på gammal commit; flottans senaste
    # kända commit ses hos minst 5 hus.
    pajala = "62819ea7" + "0" * 8
    _ingest(mod, pajala, ["country:SE", "area:SE1", "city:Pajala kommun",
                          "mode:shadow"],
            funnel={"steps": {"installed": 0, "scan_done": 600},
                    "commands": {}, "mode": "shadow"}, version="cd49118")
    _set_first_seen(mod, pajala, now - datetime.timedelta(days=2))
    for i in range(5):
        _ingest(mod, f"{i:02x}" * 8, ["country:SE", "area:SE3",
                                      "heatpump:thermia", "meter:ha",
                                      "mode:shadow"], version="4b41b61")
    # Opt-out-Homey som tystnat: köad som stuck av gammal bedömning,
    # ska ombedömas till ok med tystnaden utskriven, aldrig fastnade.
    opt = "001849f2" + "0" * 8
    _ingest(mod, opt, ["platform:homey", "mode:shadow", "funnel:shadow",
                       "found:heating_1", "approved:heating_1",
                       "countdown:opt_out"], version="homey-0.7.17")
    _set_first_seen(mod, opt, now - datetime.timedelta(days=2))
    with mod._db() as c:
        old = (now - datetime.timedelta(days=2)).isoformat()
        c.execute("UPDATE driver_snapshots SET received_at = ? "
                  "WHERE house = ?", (old, opt))
        # Gamla versioner sågs före senaste kända i flottan.
        c.execute("UPDATE driver_snapshots SET received_at = ? "
                  "WHERE version IN ('cc750c2', 'cd49118')",
                  ((now - datetime.timedelta(days=2)).isoformat(),))
        c.execute("UPDATE driver_snapshots SET received_at = ? "
                  "WHERE house = ?", (now.isoformat(), pajala))
        for house, stage, status, stuck in (
                (h, "h1", "stuck", "utrustning ej sparad"),
                (h, "d1", "stuck", "utrustning ej sparad"),
                (pajala, "d1", "stuck", "utrustning ej sparad"),
                (opt, "d1", "stuck", "i skuggläge (Homey)")):
            c.execute("INSERT INTO new_install_digest (house, stage, "
                      "status, stuck, place, help, queued_at, sent_at) "
                      "VALUES (?, ?, ?, ?, 'plats', 'hjälp', ?, NULL)",
                      (house, stage, status, stuck, old))
            c.execute("INSERT INTO new_install_mails (house, stage, "
                      "claimed_at, sent_at, status, log_request_id, ref) "
                      "VALUES (?, ?, ?, ?, ?, NULL, ?)",
                      (house, stage, old, old, f"queued:{status}",
                       "EW-PM58Y" if house == pajala else ""))
    after = now + datetime.timedelta(hours=2)
    # Säkerställ efter 09:00 Stockholm oavsett när testet körs.
    after = after.replace(hour=10, minute=0)
    assert mod._send_install_digest(after, send=send) == ["digest-sent:3"]
    subject, body = sent[0]
    assert "sammanfattning: 3 hus" in subject
    assert "2 🆘 fastnade" in subject and "1 ✅ klart" in subject
    assert "Skarpt — klart" not in body
    assert "✅ Klart — inget att göra (1):" in body
    assert body.count(h[:8]) == 1          # en rad per hus
    assert "uppföljning efter 1 dygn" in body
    assert "logg EW-PM58Y" in body         # ref från new_install_mails
    assert "version cd49118" in body
    assert "fix finns, väntar på uppdatering (senaste kända 4b41b61)" in body
    assert "senast hörd" in body and "Bedömt vid utskick" in body
    # Opt-out ombedömd: ok-gruppen, tystnaden rakt utskriven.
    ok_part = body.split("✅ Klart", 1)[1]
    assert opt[:8] in ok_part and "opt-out" in ok_part
    assert "tyst sedan" in ok_part
    assert opt[:8] not in body.split("✅ Klart", 1)[0]
    # Alla köade rader markerade skickade; äldre steget superseded.
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM new_install_digest "
                         "WHERE sent_at IS NULL").fetchone()[0] == 0
        rows = dict(c.execute("SELECT stage, status FROM new_install_mails "
                              "WHERE house = ?", (h,)).fetchall())
    assert rows == {"h1": "superseded", "d1": "stuck"}


def test_homey_optout_tyst_blir_aldrig_fastnade(tmp_path):
    """001849f2 2026-12-30: valt skuggläge + >36 h tystnad gav status
    stuck i gamla koden (opt-out-ok krävde färsk kontakt). Valet är
    fortfarande ett val; tystnaden skrivs ut, statusen förblir ok."""
    mod = _mod(tmp_path, "tc_new_install_optout_silent")
    now = datetime.datetime.now(UTC)
    h = "001849f2" + "0" * 8
    _ingest(mod, h, ["platform:homey", "mode:shadow", "funnel:shadow",
                     "found:heating_1", "approved:heating_1",
                     "countdown:opt_out"], version="homey-0.7.17")
    _set_first_seen(mod, h, now - datetime.timedelta(days=3))
    with mod._db() as c:
        c.execute("UPDATE driver_snapshots SET received_at = ? "
                  "WHERE house = ?",
                  ((now - datetime.timedelta(days=3)).isoformat(), h))
        f = mod._house_facts(c, h, now - datetime.timedelta(days=3))
    a = mod._assess_new_install(f, now, "d7")
    assert a["status"] == "ok" and not a["trouble"]
    assert "opt-out" in a["stuck"] and "tyst sedan" in a["stuck"]


def _facts(mod, tags, steps, mode='shadow', silent_days=0):
    now = datetime.datetime.now(UTC)
    return {'house': 'ab' * 8, 'steps': steps, 'tags': tags, 'mode': mode,
            'commands': {}, 'errors': [], 'error_total': 0, 'ping_only': False,
            'last_seen': now - datetime.timedelta(days=silent_days),
            'first_seen': now - datetime.timedelta(days=8), 'version': 'x',
            'scan': None}, now


def test_batterisamarbete_utan_steg_ar_inte_utrustning_ej_sparad(tmp_path):
    # cba98150 2026-12-31: battery:ftw-solinteg + meter i telemetrin men
    # equipment_saved-steget saknas (gammal klient) -> digests sa felaktigt
    # 'utrustning ej sparad'.
    mod = _mod(tmp_path, 'tc_digest_batt')
    f, now = _facts(mod, ['battery:ftw-solinteg', 'meter:ha', 'mode:shadow',
                          'indoor:none'], {'installed': 0})
    a = mod._assess_new_install(f, now, 'd7')
    assert 'utrustning ej sparad' not in a['stuck']


def test_tyst_hus_sager_tystnad_forst(tmp_path):
    # 0df79a13 Pucioasa: tyst 7 dygn, aldrig igång.
    mod = _mod(tmp_path, 'tc_digest_tyst')
    f, now = _facts(mod, ['country:RO', 'mode:shadow', 'indoor:none'],
                    {'installed': 0, 'verification_opened': 3}, silent_days=7)
    a = mod._assess_new_install(f, now, 'd7')
    assert a['stuck'].startswith('tyst i 7 dygn')
    assert a['status'] == 'stuck'
