"""SOC-mål som anonyma telemetritaggar (veckokoll 2026-12-30 punkt 6).

Veckokollen kunde inte svara på om bilar/husbatterier målladdas till
100 % eller ett lägre mål, eller om det finns en klar-tid (ready-by):
inga sådana taggar fanns i telemetrin. Här härleds bara målprocent och
tid-typ ur fast lista — aldrig klockslag, bilnamn, entitets-id eller
någon personuppgift. Avgångstiden i sig är ett levnadsmönster och
skickas därför aldrig, bara om den kommer från ägaren, en gissning,
veckoschemat eller en HA-entitet.

Taggar:
  soc_target:car_<pct>            påslaget veckoschema (ett per distinkt mål)
  soc_target:car_open_<pct>       mål utan klar-tid (open_soc)
  soc_target:car_floor_<pct>      inget schema/mål: morgongolvet är målet
  soc_target:battery_<pct>_explicit|_default   vardagstaket (normal_max_soc)
  soc_target:battery_max_<pct>    underhållstaket (max_soc)
  soc_target:battery_balance_<pct>  balanseringsmål när det är påslaget
  ready_by:car_schedule|car_user|car_guess|car_entity|car_none
"""
from __future__ import annotations


def _pct(value):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v or not 0 <= v <= 100:
        return None
    return int(round(v))


def _car_tags(cfg, schedule, rules):
    out = []
    evs = [e for e in (cfg.get("evs") or []) if isinstance(e, dict)]
    schedule = schedule if isinstance(schedule, dict) else {}
    rules = rules if isinstance(rules, dict) else {}
    for ev in evs:
        car_id = ev.get("id")
        if not car_id:
            continue  # utan id går schema/regler inte att koppla: gissa aldrig ett mål
        rule = rules.get(car_id) if car_id else None
        rule = rule if isinstance(rule, dict) else {}
        week = schedule.get(car_id) if car_id else None
        targets = set()
        if isinstance(week, dict):
            for day in week.values():
                if isinstance(day, dict) and day.get("enabled"):
                    pct = _pct(day.get("target_soc", 100))
                    if pct is not None:
                        targets.add(pct)
        entities = ev.get("entities") if isinstance(ev.get("entities"), dict) else {}
        if targets:
            out += [f"soc_target:car_{pct}" for pct in sorted(targets)]
            out.append("ready_by:car_schedule")
        elif _pct(rule.get("open_soc")) is not None:
            out.append(f"soc_target:car_open_{_pct(rule.get('open_soc'))}")
            out.append("ready_by:car_user" if rule.get("ready_by")
                       else "ready_by:car_guess")
        else:
            floor = _pct(rule.get("floor_soc", 50))
            if floor is not None:
                out.append(f"soc_target:car_floor_{floor}")
            out.append("ready_by:car_user" if rule.get("ready_by")
                       else "ready_by:car_guess" if floor
                       else "ready_by:car_none")
        if entities.get("ready_by"):
            out.append("ready_by:car_entity")
    return out


def _battery_tags(cfg, settings):
    bat = cfg.get("battery") if isinstance(cfg.get("battery"), dict) else {}
    if not bat.get("enabled"):
        return []
    settings = settings if isinstance(settings, dict) else {}
    overrides = {}
    if "battery_normal_max_soc" in settings:
        overrides["battery_normal_max_soc"] = settings.get(
            "battery_normal_max_soc")
    if "battery_discharge_buffer_soc" in settings:
        overrides["battery_discharge_buffer_soc"] = settings.get(
            "battery_discharge_buffer_soc")
    try:
        import battery_limits
        import house_config
        limits = battery_limits.resolve(
            house_config.battery_settings(cfg), overrides)
    except Exception:
        return []
    out = []
    normal = _pct(limits.get("normal_max_soc"))
    if normal is not None:
        kind = "explicit" if limits.get("normal_ceiling_explicit") else "default"
        out.append(f"soc_target:battery_{normal}_{kind}")
    maximum = _pct(limits.get("max_soc"))
    if maximum is not None:
        out.append(f"soc_target:battery_max_{maximum}")
    balance = bat.get("balance") if isinstance(bat.get("balance"), dict) else {}
    if balance.get("enabled") is True:
        pct = _pct(balance.get("target_soc", 100))
        if pct is not None:
            out.append(f"soc_target:battery_balance_{pct}")
    return out


def tags(cfg, schedule=None, rules=None, settings=None) -> list:
    """Distinkta SOC/ready-by-taggar för huset. Ren funktion: anroparen
    hämtar schema/regler/inställningar, så den går att testa utan DB."""
    cfg = cfg if isinstance(cfg, dict) else {}
    seen, out = set(), []
    for tag in _car_tags(cfg, schedule, rules) + _battery_tags(cfg, settings):
        if tag not in seen:
            seen.add(tag)
            out.append(tag)
    return out


def collect(cfg) -> list:
    """Taggar för det körande huset: veckoschema ur DB, bilregler och
    batterival ur ew_settings. Varje källa för sig fail-safe — telemetri
    får aldrig störa huvudloopen, och ett DB-fel ger färre taggar,
    aldrig påhittade."""
    cfg = cfg if isinstance(cfg, dict) else {}
    car_ids = [e.get("id") for e in (cfg.get("evs") or [])
               if isinstance(e, dict) and e.get("id")]
    schedule, rules, settings = None, None, None
    try:
        import os
        # Utan DB-miljö (tester/utveckling) finns inget schema att läsa:
        # hoppa över i stället för att vänta pool-timeouten. I drift är
        # POSTGRES_* alltid satta av compose/tillägget.
        if car_ids and os.environ.get("POSTGRES_DB"):
            import settings as _settings
            schedule = _settings.get_ev_schedule(car_ids)
    except Exception:
        pass
    try:
        import ev_rules
        import ew_settings
        settings = ew_settings.load()
        rules = ev_rules.all_rules(car_ids, settings)
    except Exception:
        pass
    return tags(cfg, schedule, rules, settings)
