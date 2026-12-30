"""
live_flow.py - "just nu"-bilden: vilka delar av huset som drar eller ger el, och hur mycket.

Ur senaste raden i sensor_log. Bara det som faktiskt finns visas: en enhet utan mätvärden
(ingen värmepump, inget spabad, ingen bil på en laddbox) tas inte med, så bilden aldrig
visar tomma rutor för saker huset inte har. Sol, nät och hus är alltid med.

Riktning: net_power + = köper, - = säljer. battery_power_w + = laddar, - = laddar ur.
Laddboxarna kopplas till bilnamn som i resten av gränssnittet (timeline.CHARGER_CAR).
Ren funktion, testas i tests/test_live_flow.py.
"""

import math

import car_log

WATER_ON = 2          # decisions.WATER_ON - varmvattenproduktion begärd


def _effekt(w):
    """Under 1 kW i watt, annars kW med en decimal och komma. 80 W blir "80 W", aldrig "0,0 kW"."""
    if w is None:
        return "–"
    sign = "-" if w < 0 else ""
    a = abs(float(w))
    if a < 1000:
        n = round(a)
        if n == 0 and a > 0:
            n = 1
        return f"{sign}{n} W"
    return f"{sign}{a / 1000:.1f}".replace(".", ",") + " kW"


def _f(v):
    try:
        f = float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
    return f if f is None or math.isfinite(f) else None      # "inf"/"nan" i loggen (#171) visas inte


def latest_pump_w(conn, minutes=10):
    """Värmepumpens uppmätta elförbrukning i W (load_breakdown.pump_w) om den är färsk, annars None. sensor_log.compressor_power_kw
    är för många pumpar kompressorns VÄRMEeffekt (11,5 kW värme mot 2,7 kW el vid COP 4,8), så flödet ska visa elen."""
    try:
        from sqlalchemy import text
        r = conn.execute(text(f"SELECT pump_w FROM load_breakdown WHERE timestamp > now() - interval '{int(minutes)} minutes' "
                              "ORDER BY timestamp DESC LIMIT 1")).first()
        return float(r[0]) if r and r[0] is not None else None
    except Exception:
        try:
            conn.rollback()        # saknad tabell (äldre installation) får inte förgifta transaktionen för nästa fråga
        except Exception:
            pass
        return None


def manual_charge_cars(conn) -> set:
    """Bilar som laddas på ett manuellt kommando ("Ladda nu" = fast ampere i overrides, {bil}_force_amps > 0). Appen och
    webben märker dem "ladda nu" i flödet: en bil som laddar dyrt utan märkning ser ut som ett misstag."""
    try:
        from sqlalchemy import text
        out = set()
        for dev, mode in conn.execute(text("SELECT device, mode FROM overrides WHERE device LIKE '%\\_force\\_amps'")):
            try:
                if float(mode) > 0:
                    out.add(str(dev)[:-len("_force_amps")])
            except (TypeError, ValueError):
                pass
        return out
    except Exception:
        return set()


def nodes(row, decision_items=None, cars=None, has_spa=None, pump_w=None, manual_cars=None):
    """cars = [(id, namn, effektkolumn)] och has_spa ur installationen (issue #122: andra såg Emils Tesla, Nissan och
    spabad). Utan dem (äldre anrop): som förut."""
    """row = senaste sensor_log-raden som dict. Returnerar {'nodes': [...], 'why': {nyckel: text}}."""
    r = row or {}
    out = []

    def add(key, label, icon, w, active, detail, page, role="load"):
        out.append({"key": key, "label": label, "icon": icon, "w": None if w is None else round(w),
                    "active": bool(active), "detail": detail, "page": page, "role": role})

    pv = _f(r.get("pv_power_w"))
    # #800: saknad solgivare är okänd produktion (–), inte 0 W.
    add("sol", "Sol", "☀️", pv, (pv or 0) > 50,
        "–" if pv is None else _effekt(pv), "solceller", "source")

    net = _f(r.get("net_power"))
    if net is None:
        add("nat", "Elnät", "🔌", 0.0, False, "–", "elforbrukning", "grid")
    else:
        add("nat", "Elnät", "🔌", net, abs(net) > 50,
            (f"Säljer {_effekt(-net)}" if net < -50 else f"Köper {_effekt(net)}"), "elforbrukning", "grid")

    bat = _f(r.get("battery_power_w"))
    house = _f(r.get("house_consumption_w"))
    # #901: nätet köper och batteriet laddar ur, men solgivaren saknas. Då blev
    # Hemmet ett streck och kabeln från nätet såg ut att vara hela huset.
    # Känt batteri räcker: saknad sol räknas inte som produktion och sägs vara okänd.
    # #800: nätet ensamt (varken sol eller batteri) förblir okänt, inte påhittade nollor.
    solar_unknown = False
    if house is None and net is not None and bat is not None and pv is not None:
        house = net + pv - bat
    elif house is None and net is not None and bat is not None:
        guessed = net - bat
        if guessed >= -300:
            house = guessed
            solar_unknown = True
    add("hus", "Hemmet", "🏠", house, True,
        "–" if house is None else _effekt(house) + (" · sol okänd" if solar_unknown else ""),
        "oversikt", "hub")
    _ute = _f(r.get("outdoor_temp"))
    if _ute is not None:
        out[-1]["ute_c"] = round(_ute, 1)   # utetemperatur i husbilden (liveflow.js), bara när givaren finns

    if bat is not None:
        soc = _f(r.get("battery_soc"))
        add("batteri", "Batteri", "🔋", bat, abs(bat) > 30,
            ("Laddar" if bat > 30 else "Laddar ur" if bat < -30 else "Vilar") + (f" · {soc:.0f} %" if soc is not None else ""),
            "elforbrukning", "battery")

    comp = _f(r.get("compressor_running"))
    if comp is not None or r.get("compressor_power_kw") is not None:
        kw = _f(r.get("compressor_power_kw")) or 0.0
        electrical_w = _f(r.get("compressor_power_w"))
        if pump_w is not None and math.isfinite(pump_w):           # uppmätt el går före kompressorns värmeeffekt
            electrical_w = max(pump_w, 0.0)
            kw = electrical_w / 1000.0
        running = (comp or 0) > 0 or kw > 0.1
        # #751: nätet är ett minutsnitt medan pumpens effekt är momentan eller uppskattad ur
        # framledningen, så pumpen kunde visas dra mer än hela huset köper (utan sol/batteri).
        # Pumpen är en del av husets förbrukning: visa aldrig mer än huset totalt.
        capped = False
        if house is not None and house > 0:
            if kw * 1000.0 > house:
                kw = house / 1000.0
                capped = True
            if electrical_w is not None and electrical_w > house:
                electrical_w = house
                capped = True
        valve = _f(r.get("hotwater_valve"))
        confirmed_hot_water = valve == 1 and ((comp or 0) > 0 or (comp is None and (electrical_w or 0) > 100))
        indoor = _f(r.get("indoor_temp"))
        # Tillsatsen (elpatron) för pumpar som rapporterar den (Thermia Diplomat via Husdata): steg 1/2 eller "ingen tillsats"
        a1, a2, apct = _f(r.get("add_heat_1")), _f(r.get("add_heat_2")), _f(r.get("add_heat_pct"))
        aux = ""
        if a1 is not None or a2 is not None:
            steps = [str(i + 1) for i, v in enumerate((a1, a2)) if v and v > 0]
            aux = (f"tillsats {' + '.join(steps)}" + (f" {apct:.0f} %" if apct else "")) if steps else "ingen tillsats"
        add("varmepump", "Värmepump", "🌡️", 0.0 if confirmed_hot_water else kw * 1000.0, running and not confirmed_hot_water,
            # #184: utan kompressorgivare vet vi inte om pumpen går - då står inget läge (förut "Vilar")
            " · ".join(p for p in ("Varmvatten" if confirmed_hot_water else "Går" if running else "Vilar" if comp is not None else "",
                                   f"inne {indoor:.1f} °C" if indoor is not None else "", aux,
                                   "uppskattad" if capped else "") if p),
            "varmepump")
        wt = _f(r.get("water_temp"))
        if wt is not None or confirmed_hot_water:
            heating_water = confirmed_hot_water if valve in (0, 1) else (comp or 0) > 0 and _f(r.get("water_mode")) == WATER_ON
            detail = "–" if wt is None else f"{wt:.0f} °C"
            # Emil 2026-12-04: varje ruta visar watt. Står tanken still är det 0 W; värms den utan bekräftad ventil är
            # bara pumpens värmeeffekt känd, och den visas inte som el (–).
            add("varmvatten", "Varmvatten", "💧", electrical_w if confirmed_hot_water else None if heating_water else 0.0,
                heating_water,
                detail + (" · värms" if heating_water else ""), "varmepump")

    spa_t = _f(r.get("spa_temp"))
    if has_spa is not False and (spa_t is not None or r.get("spa_power_w") is not None):
        spa_w = _f(r.get("spa_power_w"))
        on = bool(r.get("spa_heater_running")) or (spa_w or 0) > 500
        add("spabad", "Spabad", "🛁", spa_w, on, (f"{spa_t:.1f} °C" if spa_t is not None else "–") + (" · värms" if on else ""), "spabad")

    car_list = cars if cars is not None else [("laddbox_1", "Laddbox 1", "ev_power_kw"), ("laddbox_2", "Laddbox 2", "ev_carport_power_kw")]
    for car, car_name, col in car_list:
        kw = _f(r.get(col)) if col else None
        # Loggkolumnen är gemener (Volvo_Ex40 -> volvo_ex40_soc). Rå id träffar inte raden (#293).
        soc_col = car_log.car_log_column(car, "soc")
        soc = _f(r.get(soc_col)) if soc_col else None
        if kw is None and soc is None:
            continue
        # Saknad laddboxeffekt med känd SOC (#800): okänd effekt, inte "laddar inte".
        kw = None if kw is None else kw / 1000.0 if kw > 100 else kw       # vissa rader loggade W
        add(f"ev_{car}", car_name, "🚗", None if kw is None else kw * 1000.0, (kw or 0) > 0.05,
            ("–" if kw is None else f"Laddar {_effekt(kw * 1000)}" if kw > 0.05 else "Laddar inte")
            + (f" · {soc:.0f} %" if soc is not None else ""), "elbil")
        if (kw or 0) > 0.05 and car in (manual_cars or ()):
            out[-1]["manual"] = True                    # servern märker bara en bil som faktiskt laddar (appen även när den väntar)

    why = {}
    for it in decision_items or []:
        k = {"elbil": None, "varmepump": "varmepump", "varmvatten": "varmvatten", "spabad": "spabad", "sol": "sol",
             "batteri": "batteri"}.get(it.get("key"))
        if k:
            why[k] = it.get("text")
        elif it.get("key") == "elbil":
            for n in out:
                if n["key"].startswith("ev_"):
                    why[n["key"]] = it.get("text")
    return {"nodes": out, "why": why}


def house_parts(hc: dict):
    """(bilar, har_spa, har_värmepump) ur installationen - bara det huset har. bilar: [(id, namn, loggkolumn)].
    Laddboxarna loggas i installationens ordning: första -> ev_power_kw, andra -> ev_carport_power_kw (main.py).
    Delas av webben och mobilappen (2026-11-07). Vid fel: (None, None, None) = visa allt som förut."""
    import house_config
    try:
        has_spa = bool((hc.get("spa") or {}).get("enabled"))
        has_heat = bool((hc.get("heat_pump") or {}).get("enabled"))
        order = list(house_config.build_physical_charger_drivers(hc))
        home = {c: p for p, c in house_config.build_default_car_per_charger(hc).items()}
        cols = ["ev_power_kw", "ev_carport_power_kw"]
        cars = []
        for ev in hc.get("evs") or []:
            cid = ev.get("id")
            if not cid:
                continue
            idx = order.index(home[cid]) if home.get(cid) in order else -1
            cars.append((cid, house_config.car_display_name(ev), cols[idx] if 0 <= idx < len(cols) else None))
        return cars, has_spa, has_heat
    except Exception as e:
        print(f"⚠️ Bilar/spa ur installationen: {e}", flush=True)
        return None, None, None
