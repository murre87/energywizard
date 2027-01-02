"""Auto-upptäckt FTW-drivrutiner: sök nätverk, testa läsande, föreslå.

Ingen riktig nätverkstrafik: scanner/tester injiceras. Katalogtestet läser
de riktiga 98 .lua-filerna så metadata-parsningen håller mot verkligheten.
"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import ftw_discovery as fd  # noqa: E402
import home_search  # noqa: E402


def _meta(driver, **kw):
    base = {"driver": driver, "name": driver, "manufacturer": "",
            "protocol": "modbus", "capabilities": ["pv", "battery", "meter"],
            "port": 502, "unit_id": 1, "setup_hint": "",
            "verification": "experimental", "description": "",
            "not_testable": None}
    base.update(kw)
    return base


def test_katalogen_laser_alla_buntade_drivrutiner():
    cat = fd.catalog()
    assert len(cat) == 103  # + goodwe_string (ftw-sync 2026-12-31)
    by = {m["driver"]: m for m in cat}
    assert by["sungrow"]["manufacturer"] == "Sungrow"
    assert by["sungrow"]["port"] == 502
    assert by["sungrow"]["verification"] == "production"
    assert "WiNet-S" in by["sungrow"]["setup_hint"]
    assert by["sigenergy"]["unit_id"] == 247
    testable = [m for m in cat if not m["not_testable"]]
    assert len(testable) >= 70
    # Moln/MQTT/serieport namnges ärligt, provas inte på nätverket.
    assert "konto" in by["zaptec_cloud"]["not_testable"]
    assert "MQTT" in by["ferroamp"]["not_testable"]
    assert by["p1_meter"]["not_testable"]


def test_nollor_pa_fel_enhet_ar_ingen_traff():
    meta = _meta("deye")
    scored = fd.score_emits(
        {"pv": {"w": 0}, "battery": {"soc": 0, "w": 0}, "meter": {"w": 0}},
        meta)
    assert scored["score"] == 0
    assert not scored["strong"]


def test_rimliga_varden_ar_stark_traff():
    meta = _meta("sungrow", manufacturer="Sungrow")
    scored = fd.score_emits(
        {"pv": {"w": -3200}, "battery": {"soc": 62, "w": 800},
         "meter": {"w": 450}}, meta, {"make": "Sungrow", "model": "SH10RT"})
    assert scored["strong"]
    assert scored["values"]["pv_w"] == 3200
    assert scored["values"]["battery_soc_pct"] == 62
    assert set(scored["found"]) == {"pv", "battery", "meter"}


def test_identitet_utan_varden_ar_ingen_traff():
    """Sungrow-drivrutinen sätter make även mot en död värd (provat mot
    stängd port): identitet utan värden får aldrig bli ett förslag."""
    meta = _meta("sungrow", manufacturer="Sungrow")
    scored = fd.score_emits({"pv": {"w": 0}, "meter": {"w": 0}}, meta,
                            {"make": "Sungrow", "model": "SH10RT"})
    assert scored["score"] == 0 and not scored["found"]


def test_orimliga_varden_avvisas():
    meta = _meta("deye")
    scored = fd.score_emits(
        {"pv": {"w": 9_999_999}, "battery": {"soc": 250, "w": 0}}, meta)
    assert scored["score"] == 0


def test_bara_privat_nat_skannas():
    assert fd.private_subnet("192.168.1.10") is not None
    assert fd.private_subnet("8.8.8.8") is None
    assert fd.private_subnet("127.0.0.1") is None
    assert fd.private_subnet(None) is None
    result = fd.discover("8.8.8.8", metas=[_meta("sungrow")],
                         scanner=lambda *a: (_ for _ in ()).throw(
                             AssertionError("får inte skanna publikt")))
    assert not result["ok"] and result["proposals"] == []


def test_stark_traff_stoppar_provningen_av_varden():
    metas = [_meta("sungrow"), _meta("deye"), _meta("huawei")]
    tried = []

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {"pv": {"w": -1000},
                          "battery": {"soc": 50, "w": 0}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], metas, [],
                           time.monotonic() + 30, tester=tester)
    assert result["best"]["driver"] == "sungrow"  # populärast först
    assert tried == ["sungrow"]                   # hamrar inte vidare


def test_markesledtrad_provas_forst():
    metas = [_meta("sungrow", manufacturer="Sungrow"),
             _meta("huawei", manufacturer="Huawei")]
    ordered = fd.order_drivers(metas, ["Huawei SUN2000 i garaget"])
    assert ordered[0]["driver"] == "huawei"


def test_discover_foreslar_med_config_och_styrning_av():
    metas = [_meta("sungrow", manufacturer="Sungrow",
                   verification="production",
                   setup_hint="Turn on Modbus TCP port 502")]
    result = fd.discover(
        "192.168.1.10", metas=metas,
        scanner=lambda subnet, ports: {"192.168.1.50": [502]},
        tester=lambda meta, host: {
            "emits": {"pv": {"w": -2500}, "battery": {"soc": 71, "w": -300},
                      "meter": {"w": 900}}, "info": {}})
    assert result["ok"] and len(result["proposals"]) == 1
    p = result["proposals"][0]
    assert p["driver"] == "sungrow" and p["host"] == "192.168.1.50"
    assert p["values"]["battery_soc_pct"] == 71
    assert p["config"]["control"] == "samarbete"
    assert p["config"]["ftw"] == {"driver": "sungrow",
                                  "host": "192.168.1.50", "port": 502,
                                  "unit_id": 1}
    assert "Styrning är av" in p["why"]
    assert p["setup_hint"]


def test_discover_utan_traff_sager_vad_som_ska_slas_pa():
    result = fd.discover(
        "192.168.1.10", metas=[_meta("sungrow")],
        scanner=lambda subnet, ports: {"192.168.1.50": [502]},
        tester=lambda meta, host: {"emits": {}, "info": {}})
    assert result["ok"] and result["proposals"] == []
    assert "Modbus TCP" in result["why"]


def test_forslaget_blir_enhetskort_i_sok_i_mitt_hem():
    proposal = fd.proposal({**_meta("sungrow", manufacturer="Sungrow"),
                            "host": "192.168.1.50", "score": 90,
                            "strong": True,
                            "values": {"pv_w": 2500, "battery_soc_pct": 71},
                            "found": ["pv", "battery"]})
    result = home_search.search_home(
        ha_devices=[], ftw_result={"ok": True, "why": "provat",
                                   "proposals": [proposal]})
    assert result["sources"]["ftw"]["ok"]
    device = result["devices"][0]
    path = device["paths"][0]
    assert path["source"] == "ftw"
    assert path["can_read"] and not path["can_control"]
    assert path["ftw"]["driver"] == "sungrow"
    assert path["ftw"]["host"] == "192.168.1.50"
    assert device["recommendation"]["owner"] == "ftw"
    assert device["recommendation"]["shadow_first"]


def test_ftw_vagen_ar_aldrig_en_andra_skrivare():
    """HA-väg + FTW-väg på samma enhet: exakt en ägare, FTW kan inte styra."""
    proposal = fd.proposal({**_meta("sungrow", manufacturer="Sungrow"),
                            "host": "192.168.1.50", "score": 90,
                            "strong": True, "values": {"pv_w": 2500},
                            "found": ["pv"]})
    ha = [{"kind": "solar", "name": "Sungrow", "maker": "Sungrow",
           "ip": "192.168.1.50",
           "paths": [{"source": "ha", "can_read": True,
                      "can_control": False, "local": True,
                      "live_value": 2500, "unit": "W"}]}]
    result = home_search.search_home(
        ha_devices=ha, ftw_result={"ok": True, "why": "",
                                   "proposals": [proposal]})
    assert len(result["devices"]) == 1
    device = result["devices"][0]
    assert {p["source"] for p in device["paths"]} == {"ha", "ftw"}
    assert all(not p["can_control"] for p in device["paths"])


# ------------------------------------------------ SunSpec common-block-cache
# FTW #2515: varje SunSpec-drivrutin läste samma common block på 40000.
# Nu läses det en gång per värd/port/unit; känd tillverkare styr vilka
# SunSpec-drivrutiner som provas alls.

def _sunspec_metas():
    return [_meta("fronius", manufacturer="Fronius"),
            _meta("pixii", manufacturer="Pixii"),
            _meta("solaredge", manufacturer="SolarEdge"),
            _meta("solaredge_pv", manufacturer="SolarEdge"),
            _meta("sungrow", manufacturer="Sungrow")]


def test_sunspec_blocket_lases_en_gang_och_fel_marke_provas_inte():
    reads, tried = [], []

    def reader(host, port, unit, timeout):
        reads.append((host, port, unit))
        return "SolarEdge Technologies"

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {"pv": {"w": -2000}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], _sunspec_metas(), [],
                           time.monotonic() + 30, tester=tester,
                           sunspec_reader=reader)
    assert reads == [("192.168.1.50", 502, 1)]      # en läsning, inte fyra
    assert tried[0] == "solaredge"                   # matchande märke först
    assert "fronius" not in tried and "pixii" not in tried
    assert result["sunspec_makers"] == {"502/1": "SolarEdge Technologies"}


def test_sunspec_okand_tillverkare_faller_tillbaka_pa_vanlig_ordning():
    tried = []

    def tester(meta, host):
        tried.append(meta["driver"])
        return {"emits": {}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], _sunspec_metas(), [],
                           time.monotonic() + 30, tester=tester,
                           sunspec_reader=lambda *a: None)
    # Inget hoppas över på okänt svar: alla kandidater provas som förut.
    assert set(tried) == {"fronius", "pixii", "solaredge",
                          "solaredge_pv", "sungrow"}
    assert result["sunspec_makers"] == {}


def test_sunspec_ensam_kandidat_laser_inte_blocket():
    reads = []
    metas = [_meta("fronius", manufacturer="Fronius"),
             _meta("sungrow", manufacturer="Sungrow")]
    fd.probe_host("192.168.1.50", [502], metas, [],
                  time.monotonic() + 30,
                  tester=lambda meta, host: {"emits": {}, "info": {}},
                  sunspec_reader=lambda *a: reads.append(a) or "Fronius")
    assert reads == []   # ingen vinst att läsa blocket för en kandidat


def test_parse_common_block_kraver_suns_markoren():
    import sunspec
    maker = "Pixii AS".encode().ljust(32, b"\x00")
    regs = [0x5375, 0x6E53, 1, 65] + [
        int.from_bytes(maker[i:i + 2], "big") for i in range(0, 32, 2)]
    assert sunspec.parse_common_block(regs) == "Pixii AS"
    assert sunspec.parse_common_block([0, 0] + regs[2:]) is None
    assert sunspec.parse_common_block(regs[:10]) is None
    assert sunspec.parse_common_block(None) is None


# ------------------------------------------------------- portfilter
# FTW #2516: drivrutinen deklarerar sina portar; skanningen probar bara
# deklarerade portar och provar bara matchande kandidater per port.

def test_katalogen_deklarerar_verkliga_portar_och_unit():
    by = {m["driver"]: m for m in fd.catalog()}
    assert by["huawei"]["ports"] == [502, 6607]       # SDongle-porten
    assert by["solaredge"]["ports"] == [502, 1502]
    assert by["solaredge_pv"]["ports"] == [502, 1502]
    assert by["kostal"]["ports"] == [1502, 502]       # Kostals egen port
    assert by["victron"]["unit_id"] == 100            # GX systemaggregat
    assert by["foxess_h3_smart"]["unit_id"] == 247
    assert by["sma_pv"]["unit_id"] == 3            # fabriksvärdet
    assert by["sma_pv"]["unit_ids"] == [3, 1]      # installatör kan ha satt 1
    assert by["sma"]["unit_ids"] == [3, 1]
    declared = {p for m in by.values() if not m["not_testable"]
                for p in m["ports"]}
    assert {502, 1502, 6607} <= declared
    assert 503 not in declared                        # onödig port skannas inte


def test_parse_driver_laser_deklarerad_portlista():
    src = ('DRIVER = { name = "X", manufacturer = "X", '
           'protocols = { "modbus" }, capabilities = { "pv" }, '
           'connection_defaults = { ports = {502, 1502}, unit_id = 7 } }\n'
           'PROTOCOL = "modbus"')
    meta = fd.parse_driver("x", src)
    assert meta["ports"] == [502, 1502] and meta["port"] == 502
    assert meta["unit_id"] == 7


def test_bara_matchande_kandidater_pa_huawei_och_solaredge_port():
    cat = fd.catalog()
    on_6607 = {m["driver"] for m in fd.candidates_for([6607], cat)}
    assert on_6607 == {"huawei"}          # inte hela Modbus-katalogen
    on_1502 = {m["driver"] for m in fd.candidates_for([1502], cat)}
    assert on_1502 == {"solaredge", "solaredge_pv", "solaredge_legacy",
                       "kostal", "konja-261-svk"}
    assert fd.candidates_for([503], cat) == []


def test_discover_skannar_bara_deklarerade_portar():
    scanned = {}

    def scanner(subnet, ports):
        scanned["ports"] = ports
        return {}

    result = fd.discover("192.168.1.10", scanner=scanner)
    assert result["ok"]
    assert 6607 in scanned["ports"] and 1502 in scanned["ports"]
    assert 503 not in scanned["ports"]


def test_huawei_pa_6607_foreslas_med_ratt_port():
    metas = [_meta("huawei", manufacturer="Huawei", ports=[502, 6607]),
             _meta("sungrow", manufacturer="Sungrow", ports=[502])]
    tried = []

    def tester(meta, host):
        tried.append((meta["driver"], meta["port"]))
        return {"emits": {"pv": {"w": -3000},
                          "battery": {"soc": 55, "w": 0}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [6607], metas, [],
                           time.monotonic() + 30, tester=tester)
    assert tried == [("huawei", 6607)]
    assert fd.proposal(result["best"])["config"]["ftw"]["port"] == 6607


# --------------------------------------------------- långsamma loggers

def test_identifierad_langsam_logger_far_vanta_over_8s():
    """Första värden efter >8 s accepteras: identifierad kandidat
    provkörs tålmodigt direkt, inte med snabba varvets korta väntan."""
    metas = [_meta("huawei", manufacturer="Huawei", ports=[502, 6607])]
    waits = []

    def tester(meta, host, wait_s=0):
        waits.append(wait_s)
        if wait_s <= 8:
            return {"emits": {}, "info": {}}
        return {"emits": {"pv": {"w": -2000},
                          "battery": {"soc": 40, "w": 100}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [6607], metas,
                           ["Huawei SUN2000"], time.monotonic() + 30,
                           tester=tester)
    assert waits and waits[0] > 8
    assert result["best"]["driver"] == "huawei"
    assert result["best"]["strong"]


def test_langsam_logger_utan_ledtrad_far_talmodig_andra_chans():
    metas = [_meta("sungrow", manufacturer="Sungrow"),
             _meta("deye", manufacturer="Deye")]
    calls = []

    def tester(meta, host, wait_s=0):
        calls.append((meta["driver"], round(wait_s)))
        if meta["driver"] == "deye" and wait_s > 8:
            return {"emits": {"pv": {"w": -1500},
                              "battery": {"soc": 60, "w": 0}}, "info": {}}
        return {"emits": {}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], metas, [],
                           time.monotonic() + 60, tester=tester)
    assert result["best"]["driver"] == "deye"
    # Snabbt varv först, tålmodigt varv sedan — ingen döms ut på snabbtest.
    assert calls[0][1] <= 3 and any(w > 8 for _d, w in calls)


def test_solaredge_variant_valjs_utan_unit_id_kunskap():
    """SunSpec-blocket säger SolarEdge på 1502: rätt variant (pv+mätare)
    provas först, legacy sist, fel märke inte alls."""
    metas = [_meta("solaredge_legacy", manufacturer="SolarEdge",
                   ports=[502, 1502]),
             _meta("solaredge_pv", manufacturer="SolarEdge",
                   ports=[502, 1502]),
             _meta("solaredge", manufacturer="SolarEdge",
                   ports=[502, 1502]),
             _meta("fronius", manufacturer="Fronius", ports=[502, 1502])]
    tried = []

    def tester(meta, host, wait_s=0):
        tried.append(meta["driver"])
        return {"emits": {"pv": {"w": -4000}, "meter": {"w": 300}},
                "info": {"make": "SolarEdge"}}

    result = fd.probe_host(
        "192.168.1.50", [1502], metas, [], time.monotonic() + 30,
        tester=tester,
        sunspec_reader=lambda *a: "SolarEdge Technologies")
    assert tried == ["solaredge"]
    assert result["best"]["port"] == 1502


def test_victron_gx_igenkanns_pa_unit_100():
    by = {m["driver"]: m for m in fd.catalog()}
    meta = by["victron"]
    tried = []

    def tester(m, host):
        tried.append((m["driver"], m["port"], m["unit_id"]))
        return {"emits": {"pv": {"w": -1000},
                          "battery": {"soc": 80, "w": 200},
                          "meter": {"w": 500}}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], [meta],
                           ["Victron Cerbo GX"], time.monotonic() + 30,
                           tester=tester)
    assert tried == [("victron", 502, 100)]
    proposal = fd.proposal(result["best"])
    assert proposal["config"]["ftw"]["unit_id"] == 100


# ------------------------------------------- FTW v0.205.1: unit_ids/portar

def test_parse_driver_laser_unit_ids_plural_och_filens_portar_vinner():
    src = ('DRIVER = { name = "SMA", manufacturer = "SMA", '
           'protocols = { "modbus" }, capabilities = { "pv" }, '
           'connection_defaults = { ports = {1502}, unit_ids = {1, 3} } }\n'
           'PROTOCOL = "modbus"')
    meta = fd.parse_driver("sma", src)
    assert meta["unit_ids"] == [1, 3] and meta["unit_id"] == 1
    # Filens deklarerade portar vinner över _KNOWN_PORTS-tabellen:
    src2 = ('DRIVER = { name = "Huawei", manufacturer = "Huawei", '
            'protocols = { "modbus" }, capabilities = { "pv" }, '
            'connection_defaults = { ports = {502}, unit_id = 1 } }\n'
            'PROTOCOL = "modbus"')
    assert fd.parse_driver("huawei", src2)["ports"] == [502]
    # Utan deklaration är tabellen fallback som förut.
    src3 = ('DRIVER = { name = "Huawei", manufacturer = "Huawei", '
            'protocols = { "modbus" }, capabilities = { "pv" }, '
            'connection_defaults = { port = 502, unit_id = 1 } }\n'
            'PROTOCOL = "modbus"')
    assert fd.parse_driver("huawei", src3)["ports"] == [502, 6607]


def test_kandidater_per_drivrutin_port_och_unit():
    metas = [_meta("sma_pv", manufacturer="SMA", ports=[502],
                   unit_ids=[3, 1], unit_id=3)]
    cands = fd.candidates_for([502], metas)
    assert [(c["driver"], c["port"], c["unit_id"]) for c in cands] == [
        ("sma_pv", 502, 3), ("sma_pv", 502, 1)]
    # SMA satt till unit 1 av installatören hittas av rätt drivrutin.
    tried = []

    def tester(meta, host):
        tried.append(meta["unit_id"])
        if meta["unit_id"] == 1:
            return {"emits": {"pv": {"w": -2000}}, "info": {}}
        return {"emits": {}, "info": {}}

    result = fd.probe_host("192.168.1.50", [502], metas, ["SMA"],
                           time.monotonic() + 30, tester=tester)
    assert result["best"]["unit_id"] == 1
    assert fd.proposal(result["best"])["config"]["ftw"]["unit_id"] == 1


def test_solaredge_variant_valjs_pa_matarmodellen_i_kedjan():
    metas = [_meta("solaredge", manufacturer="SolarEdge", ports=[1502]),
             _meta("solaredge_pv", manufacturer="SolarEdge", ports=[1502]),
             _meta("solaredge_legacy", manufacturer="SolarEdge",
                   ports=[1502])]

    def run(identity):
        tried = []

        def tester(meta, host, wait_s=0):
            tried.append(meta["driver"])
            return {"emits": {"pv": {"w": -4000}, "meter": {"w": 300}},
                    "info": {"make": "SolarEdge"}}

        fd.probe_host("192.168.1.50", [1502], metas, [],
                      time.monotonic() + 30, tester=tester,
                      sunspec_reader=lambda *a: identity)
        return tried

    # Mätarmodell 203 i kedjan: inverter+mätare-varianten först.
    assert run({"maker": "SolarEdge", "models": [1, 103, 203],
                "chain_complete": True}) == ["solaredge"]
    # Komplett kedja utan mätare: PV-varianten först.
    assert run({"maker": "SolarEdge", "models": [1, 103],
                "chain_complete": True}) == ["solaredge_pv"]
    # Avbruten kedja bevisar inte att mätare saknas: vanlig ordning.
    assert run({"maker": "SolarEdge", "models": [1, 103],
                "chain_complete": False}) == ["solaredge"]


def test_sunspec_identitet_lases_en_gang_och_cachas():
    metas = [_meta("solaredge", manufacturer="SolarEdge", ports=[1502]),
             _meta("fronius", manufacturer="Fronius", ports=[1502])]
    reads = []

    def reader(host, port, unit, timeout):
        reads.append((host, port, unit))
        return {"maker": "SolarEdge", "models": [1, 103, 203],
                "chain_complete": True}

    cache = {}
    ordered, makers = fd._sunspec_order(
        fd.candidates_for([1502], metas), "192.168.1.50",
        time.monotonic() + 30, reader, cache)
    ordered2, _ = fd._sunspec_order(
        fd.candidates_for([1502], metas), "192.168.1.50",
        time.monotonic() + 30, reader, cache)
    assert reads == [("192.168.1.50", 1502, 1)]   # en läsning, sedan cache
    assert [m["driver"] for m in ordered] == ["solaredge"]
    assert ordered2[0]["driver"] == "solaredge"


def test_sunspec_matarmodeller_kanns_igen():
    import sunspec
    assert sunspec.meter_model([1, 103, 203]) == 203
    assert sunspec.meter_model([1, 103]) is None
    assert sunspec.KNOWN_MODELS[201] == "meter_1ph"
    assert sunspec.KNOWN_MODELS[204] == "meter_3ph_delta"
