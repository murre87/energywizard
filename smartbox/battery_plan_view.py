"""battery_plan_view.py - "Så räknar planen": batteriets planantaganden, synliga.

Planens antaganden (kapacitet, verkningsgrad, maxeffekt, reserv, laddtak) var
osynliga i gränssnitten: batterikortet visade bara procent, och tysta
standardvärden (verkningsgrad 0,9, maxeffekt 5 kW, reserv 20 %) kunde vara
fel för huset utan att någon märkte det (larsfrisks fork visade samma sak
2026-12-25; idén tas in, koden är vår egen).

Den här modulen räknar fram EXAKT de värden dygnsplanen använder, med samma
kedja som motorn (smartbox/main.py): battery_settings -> battery_limits.resolve
-> battery_learning.apply (inlärt + nattens effekttest) -> planning_kw.
Varje värde bär sin källa ("standard" = ingen har valt det för huset,
"config" = inställt i installationen, "learned" = inlärt ur historiken,
"measured" = uppmätt i effekttestet, "device" = växelriktarens egen gräns)
så att webben och appen kan märka standardvärden ärligt i stället för att
låtsas att de är husets egna.

Ren funktion: config + ew_settings som dictar in, JSON-säker dict ut.
Används av webdashboard (/api/solar + /api/battery-plan-settings) och ewapp
(/api/energy), så båda ytorna visar samma siffror.
"""
import math


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _set(raw, key):
    """Finns nyckeln verkligen satt i installationen (inte tom/0)?"""
    v = (raw or {}).get(key)
    return v is not None and str(v).strip() != "" and _num(v) not in (None, 0.0)


def plan_view(cfg, ew=None, soc_pct=None, device_min_soc=None):
    """Planens batteriantaganden för huset, eller {"has_battery": False}.

    cfg = house_config-dict, ew = ew_settings-dict (webbval, inlärd modell,
    effekttest), soc_pct = aktuell laddnivå om känd (för energi i kWh),
    device_min_soc = drivrutinsrapporterad minsta laddnivå om känd (#927).
    """
    import battery_learning
    import battery_limits
    import battery_power_test
    import house_config

    ew = ew or {}
    bs = house_config.battery_settings(cfg or {})
    if bs.get("control", "av") == "av":
        return {"has_battery": False}
    raw = (cfg or {}).get("battery") or {}
    limits = battery_limits.resolve(bs, ew, device_min_soc=device_min_soc)
    model = battery_learning.model_from_dict(ew.get(battery_learning.SETTING_MODEL))
    applied = battery_learning.apply(limits, model, ew.get(battery_power_test.SETTING_RESULT))
    use = (model or {}).get("use") or {}

    # Kapacitet: inlärt vinner över installationen (apply). Saknas den helt
    # kan planen inte räkna alls (plan_from_db returnerar None) - säg det.
    capacity = _num(applied.get("capacity_kwh"))
    capacity_source = ("learned" if "capacity_kwh" in use else
                       "config" if capacity else None)
    soc = _num(soc_pct)
    energy = round(soc / 100.0 * capacity, 1) if soc is not None and capacity else None

    # Verkningsgrad: riktad (laddning/urladdning var för sig) eller rundresa.
    # Inlärt ersätter rundresan i apply; riktade värden gäller ändå i planen.
    eff_c = _num(applied.get("charge_efficiency"))
    eff_d = _num(applied.get("discharge_efficiency"))
    if eff_c is not None and eff_d is not None:
        efficiency, eff_source = round(eff_c * eff_d, 3), "config"
    else:
        efficiency = _num(applied.get("efficiency"))
        eff_source = ("learned" if "efficiency" in use else
                      "config" if _set(raw, "efficiency") else "standard")

    def power(direction):
        """Maxeffekt som planen räknar med + källa (planning_kw-kedjan)."""
        kw = battery_learning.planning_kw(applied, direction)
        cap_key = "max_charge_w" if direction == "charge" else "max_discharge_w"
        if applied.get("measured_" + direction + "_kw"):
            source = "measured"
        elif _set(raw, cap_key):
            source = "config"
        elif applied.get(direction + "_kw"):
            source = "learned"
        elif _set(raw, "max_power_w"):
            source = "config"
        else:
            source = "standard"          # 5 kW som ingen valt för huset
        return round(float(kw), 2), source

    charge_kw, charge_source = power("charge")
    discharge_kw, discharge_source = power("discharge")
    # Schemat räknar laddning med marginal (battery_plan.DEFAULT_CHARGE_MARGIN,
    # webbval battery_plan_charge_margin) - visa det värdet också, annars ser
    # planens långsammare laddning ut som ett fel.
    try:
        import battery_plan
        margin = battery_plan._clamped(ew.get("battery_plan_charge_margin"),
                                       battery_plan.DEFAULT_CHARGE_MARGIN, 0.5, 1.0)
    except Exception:
        margin = 0.8
    charge_plan_kw = round(charge_kw * margin, 2)

    # Reserv: användarens egen nivå, men urladdningen stoppar vid golvet
    # (reserv + marginal, eller växelriktarens egen minsta nivå om högre).
    reserve = _num(limits.get("user_reserve_soc"))
    reserve_source = "config" if _set(raw, "reserve_soc") else "standard"
    floor = _num(limits.get("discharge_floor_soc"))
    floor_source = limits.get("discharge_floor_source")
    # Laddtak: normalt tak (webbval eller installation), annars max_soc.
    ceiling = _num(limits.get("normal_max_soc"))
    ceiling_source = ("config" if limits.get("normal_ceiling_explicit")
                      or _set(raw, "max_soc") else "standard")

    return {
        "has_battery": True,
        "control": bs.get("control"),
        "energy_kwh": energy,
        "capacity_kwh": round(capacity, 1) if capacity else None,
        "capacity_source": capacity_source,
        "efficiency": round(efficiency, 3) if efficiency else None,
        "efficiency_source": eff_source,
        "charge_efficiency": eff_c, "discharge_efficiency": eff_d,
        "charge_kw": charge_kw, "charge_source": charge_source,
        "charge_plan_kw": charge_plan_kw,
        "discharge_kw": discharge_kw, "discharge_source": discharge_source,
        "reserve_soc": reserve, "reserve_source": reserve_source,
        "discharge_floor_soc": floor, "discharge_floor_source": floor_source,
        "device_min_soc": _num(limits.get("device_min_soc")),
        "ceiling_soc": ceiling, "ceiling_source": ceiling_source,
        "max_soc": _num(limits.get("max_soc")),
    }
