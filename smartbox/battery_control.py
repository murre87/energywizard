"""
battery_control.py - husbatteriet som en del av HELA systemet, inte en egen ö.

Batteriet konkurrerar med elbil, värmepump, spabad och export om samma watt. Därför fattas
besluten här med hela husets läge som indata (elbilens laddning, effekttaket, säkringen,
elpriset, solöverskottet) - samma idé som evcc:s samspel mellan batteri och elbil och FTW:s
säkerhetsmodell, men egen implementation.

Tre lägen (battery.control i house_config.yaml):
  samarbete  (standard) Ett annat system styr batteriet (växelriktarens egen BESS, Predbat).
             EnergyWizard skriver ALDRIG till batteriet - läser bara, och resten av motorn
             räknar redan rätt eftersom allt mäts vid huvudsäkringen (efter batteriet).
  styr       EnergyWizard väljer läge enligt reglerna nedan.
  av         Batteriet ignoreras.

Reglerna, i prioritetsordning (första som gäller vinner):
  1. Gammal data (batteriet eller elmätaren svarar inte)  -> auto  (växelriktaren tar över)
  2. Säkringen överbelastad / över 1,2 x                   -> ladda ur (om över reservnivån)
  2b. Export över säkringen (export_overload)              -> håll (stoppa urladdning;
                                                             bilen stryps aldrig för export)
  3. Effekttaket nått och huset köper el                   -> ladda ur lagom mycket (om över reservnivån;
                                                             planerad nätladdning pausas, se #491 nedan)
  3b. "Toppa nu till X %" (appen, #396)                   -> ladda tills målet (inom säkringen)
  4. Minuspris                                             -> ladda (även från nätet), upp till max
  5. Elbilen laddar från nätet                             -> håll (töm inte batteriet i bilen)
  6. Elbilen solladdar och batteriet är över prioritetsnivån -> vila (överskottet till bilen)
  7. Batteriet vid/under reservnivån utan planerad laddning -> håll (sparas till strömavbrott)
  8. Dygnsplanen (battery_plan.py) för pågående kvart     -> ladda / ladda ur / håll / auto
  9. (utan plan) Billig timme och dyrare timmar kvar       -> håll (spara till de dyra timmarna)
 10. Annars                                                -> auto (självförbrukning)

En avsikt som drivrutinen inte stöder ersätts av närmaste säkra (vila -> håll -> auto).
Ren funktion; testas i tests/test_battery_control.py.
"""

from datetime import timedelta
import math

FUSE_STOP_CHARGE_W = 500       # över så här mycket laddning räknas batteriet som en del av överbelastningen: sluta ladda i stället för att ladda ur
FUSE_CAP_STEP_W = 100         # #399: minsta minskning som skrivs när säkringstaket sänker laddningen
POWER_DEADBAND_W = 200        # #194: mindre effektändringar inom samma läge skrivs inte
MIN_CHANGE_INTERVAL = timedelta(minutes=5)     # lägesbyten sparsamt (flashminne), säkerhetsregler undantagna
SAFETY_RULES = {"stale", "fuse", "fuse_cap", "fuse_export", "peak", "soc_limit", "reserve"}
# Håll-vid-liv skriver om senaste lyckade kommandot. De här säkerhetsreglerna förnyas inte, eftersom de kan
# vara laddning eller urladdning. Reservnivån saknas: den är bara håll, och Solis RC släpper den efter
# RC Timeout så batteriet annars laddar ur under reserven (#615).
KEEPALIVE_SKIP_RULES = SAFETY_RULES - {"reserve"}
FUSE_MIN_W = 500
PEAK_IMPORT_W = 100           # #491: huset (utan batteri) köper mer än så här -> effekttaket gäller
PEAK_TARGET_NET_W = 200       # #491: peak-urladdningen siktar på så här mycket import kvar, inte export
FROZEN_AFTER_S = 600          # elmätaren visar exakt samma värde så här länge -> räknas som död


class MeterFreeze:
    """Känner igen en elmätare som fastnat (FTW-lärdom). HA kan fortsätta svara med senaste
    värdet när mätaren tystnat, så en lyckad läsning betyder inte att värdet är färskt.
    En riktig mätare ändras hela tiden, även lite."""

    def __init__(self, after_s=FROZEN_AFTER_S):
        self.after_s = after_s
        self._value = None
        self._since = None

    def update(self, value, now):
        if value != self._value:
            self._value, self._since = value, now
        return self.frozen(now)

    def frozen(self, now):
        return self._since is not None and (now - self._since) >= self.after_s
_FALLBACK = {"idle": ["idle", "hold", "auto"], "hold": ["hold", "auto"], "charge": ["charge", "auto"],
             "discharge": ["discharge", "auto"], "auto": ["auto"]}


EXPORT_MARGIN_W = 50.0      # sikta på så här mycket import när export inte är tillåten


def _percentile(values, pct):
    s = sorted(v for v in values if v is not None)
    if not s:
        return None
    return s[max(0, min(len(s) - 1, int(round(pct / 100.0 * (len(s) - 1)))))]


def decide(s, cfg, supported=frozenset({"auto"})):
    """s = husets läge (se nycklar nedan), cfg = house_config.battery_settings().
    Returnerar {'intent': str|None, 'power_w': float|None, 'rule': str, 'reason': str}.
    intent None = skriv ingenting (samarbete/av eller inget batteri)."""
    control = cfg.get("control", "samarbete")
    soc = s.get("soc")
    if control == "av":
        return {"intent": None, "power_w": None, "rule": "av", "reason": "Batteristyrningen är avstängd."}
    if s.get("battery_calibrating"):
        # Pixii-kalibrering (FTW v0.205.1): batteriet struntar i alla
        # gränser inklusive max laddning tills kalibreringen är klar.
        # Inga kommandon skickas under tiden — ärligt, aldrig låtsas
        # att planen följs.
        return {"intent": None, "power_w": None, "rule": "calibrating",
                "reason": "Batteriet kalibrerar just nu och struntar i effektgränser tills det är klart. EnergyWizard skickar inga kommandon under tiden."}
    if control == "samarbete":
        txt = "Samarbete: batteriet styrs av ett annat system (t.ex. växelriktarens BESS eller Predbat)."
        if soc is not None:
            txt += f" EnergyWizard läser det ({soc:.0f} %) och räknar med det, men skriver aldrig."
        # #714: samarbete är standard, så den som väntat sig att EnergyWizard styr ska se hur man slår på det.
        txt += " Ska EnergyWizard styra batteriet: sätt control: styr under battery i house_config.yaml (gärna i skuggläge först)."
        return {"intent": None, "power_w": None, "rule": "samarbete", "reason": txt}

    symbol = s.get("currency_symbol", "kr")
    import battery_limits
    cfg = battery_limits.resolve(cfg)
    reserve, prio, max_soc = cfg['discharge_floor_soc'], cfg.get("priority_soc", 50.0), cfg['normal_max_soc']
    pmax = cfg.get("max_power_w", 5000.0)
    above_reserve = soc is not None and soc > reserve

    # Ramp (FTW v0.205.2-klassen): avg_net_w är minutsnitt, battery_w
    # är ögonblicksvärde. Blandas de under en rampminut (batteriet
    # började ladda ur mitt i minuten) räknas husets last fel och
    # urladdningen dimensioneras för stor -> export. Finns
    # ögonblicksnetto (net_w, samma tidpunkt som battery_w) används
    # det för dimensionering; minutsnittet behålls som grind/hysteres.
    net_now_w = s.get("net_w")
    if net_now_w is None:
        net_now_w = s.get("avg_net_w")

    def no_export(intent, power, reason):
        """Ensidigt exportskydd (FTW-lärdom 2026-11-04): när export inte är tillåten får urladdningen aldrig bli större
        än det huset köper just nu - sikta på ~50 W import, aldrig export. Batteriets nuvarande urladdning räknas in
        (nätet visar redan resultatet av den)."""
        if intent != "discharge" or cfg.get("allow_export", True) or power is None:
            return power, reason
        now_dis = max(0.0, -(s.get("battery_w") or 0.0))
        cap = (net_now_w or 0.0) + now_dis - EXPORT_MARGIN_W
        if cap < power:
            return max(0.0, cap), reason + f" Urladdningen begränsas till husets behov ({max(0.0, cap):.0f} W) - ingen export."
        return power, reason

    def out(intent, rule, reason, power=None):
        # A maintenance window is the only automatic exception to the daily ceiling.
        surplus = (s.get('avg_net_w') or 0) - (s.get('battery_w') or 0) < 0
        if (cfg['normal_ceiling_explicit'] and soc is not None and soc >= max_soc and rule != 'balance'
                and (intent in {'charge', 'hold'} or intent == 'auto' and surplus)):
            intent, power, rule = 'idle', None, 'soc_limit'
            reason = "Batteriet har nått laddtaket - laddningen pausas."
        power, reason = no_export(intent, power, reason)
        cap = s.get("fuse_charge_cap_w")
        if intent == "charge" and cap is not None:
            # #399: laddning från nätet får bara ta säkringens lediga utrymme (elbilens nya ökning avräknad)
            if cap < FUSE_MIN_W:
                intent, power, rule = "hold", None, "fuse_cap"
                reason += " Säkringen har inte utrymme för batteriet just nu - det håller i stället."
            elif power is None or power > cap:
                power, rule = cap, "fuse_cap"
                reason += f" Laddningen begränsas till {cap:.0f} W så att säkringen räcker."
        standby = (intent == 'standby' or intent in {'idle', 'hold'} and intent not in supported
                   and cfg.get('standby_for_hold') is True)
        reference = cfg.get('standby_reference_w', 10.0)
        if standby and (type(reference) not in (int,float) or not math.isfinite(reference) or not 0 < reference <= 50):
            raise ValueError('Explicit bounded standby reference required')
        export_ok = (cfg.get('allow_export', True) or
                     (net_now_w or 0) + max(0.0, -(s.get('battery_w') or 0)) >= reference + EXPORT_MARGIN_W)
        if standby and 'standby' in supported and soc is not None and soc > cfg['reserve_soc'] and export_ok \
                and s.get("fuse_state") != "export_overload":
            return {'intent':'standby', 'power_w':reference, 'rule':rule,
                    'reason':reason + " Konfigurerad standby använder en liten urladdning och stoppar även solladdning."}
        if intent == 'standby':
            intent = 'auto'
            reason += " Standby blockeras av reservnivå, exportskydd eller drivrutinsstöd."
        for cand in _FALLBACK[intent]:
            if cand == "auto" or cand in supported:
                if cand != intent:
                    reason += f" (batteriet saknar läget '{intent}' - kör '{cand}')"
                return {"intent": cand, "power_w": power if cand == intent else None, "rule": rule, "reason": reason}

    # #800: avg_net_w=None är en misslyckad mätarläsning, inte 0 W - samma säkra
    # läge som stale. Saknad nyckel (äldre anropare/tester) är som förut.
    if soc is None or not s.get("meter_fresh", True) or ("avg_net_w" in s and s["avg_net_w"] is None):
        return out("auto", "stale", "Säkerhet: batteriet eller elmätaren svarar inte - växelriktaren styr själv.")
    if s.get("fuse_state") == "export_overload":
        # Exporten passerar säkringen (fuse_guard.check): batteriet får inte
        # lägga till urladdning ovanpå den. Håll tar fortfarande upp
        # solöverskott, så laddning som minskar exporten stoppas inte.
        # Elbilen stryps aldrig för export - mindre bil-last skulle bara
        # öka exporten; det här gäller bara batteriets urladdning.
        excess_a = s.get("fuse_excess_a") or 0
        detail = f" ({excess_a:.0f} A över)" if excess_a > 0 else ""
        return out("hold", "fuse_export",
                   f"Exporten passerar säkringen{detail} - batteriet laddar inte ur förrän exporten sjunkit.")
    if s.get("fuse_state") in ("trip", "overload") and (s.get("battery_w") or 0) > FUSE_STOP_CHARGE_W:
        # Batteriet laddar och är själv en del av belastningen. Överbelastning: minska laddningen med överskottet (A på värsta
        # fasen omräknat till effekt för en trefasig växelriktare, 20 % marginal) i stället för att stoppa den - då fladdrar inte
        # laddningen mellan full effekt och noll. Stopp (håll) bara vid trip (över 1,2 x), okänt överskott eller när det som
        # blir kvar är under FUSE_MIN_W. Ingen urladdning: det slösar verkningsgrad och köper dyrare el efteråt.
        excess_a = s.get("fuse_excess_a") or 0
        if s.get("fuse_state") == "overload" and excess_a > 0:
            reduced = float(s["battery_w"]) - excess_a * 230.0 * 3 * 1.2
            if reduced >= FUSE_MIN_W:
                return out("charge", "fuse", f"Säkringen är överbelastad - batteriet minskar laddningen från {s['battery_w'] / 1000:.1f} till {reduced / 1000:.1f} kW.", reduced)
        return out("hold", "fuse", f"Säkringen är överbelastad - batteriet slutar ladda ({s['battery_w'] / 1000:.1f} kW) i stället för att ladda ur.")
    if (s.get("fuse_state") in ("trip", "overload") and above_reserve
            and (s.get("fuse_state") == "trip" or s.get("fuse_inst_over", True))):
        # Bara överskottet (FTW-lärdom): full urladdning trycker ner nätet långt under gränsen
        # och slösar batteri. Överskottet i A på värsta fasen räknas om till effekt för en
        # trefasig växelriktare, med 20 % marginal. Okänt överskott -> full effekt.
        # fuse_inst_over: den termiska överbelastningen klingar av långsamt - ladda inte ur om strömmen redan är under gränsen.
        excess_a = s.get("fuse_excess_a") or 0
        p = pmax
        if excess_a > 0:
            p = max(FUSE_MIN_W, excess_a * 230.0 * 3 * 1.2)
            p = min(pmax, p) if pmax else p
        return out("discharge", "fuse", f"Säkringen är överbelastad - batteriet laddar ur för att avlasta ({soc:.0f} %).", p)
    if s.get("peak_reached") and above_reserve:
        # #491: grinden och effekten räknas på husets netto UTAN batteriet. Förut gällde
        # avg_net_w > 100 med full urladdningseffekt: urladdningen (5 kW) översteg lasten
        # när värmepumpen stannade, nätet exporterade, peak-regeln släckte sig själv och
        # planen laddade direkt (säkerhetsutträde kringgår min_change) - vilket tände
        # peak igen nästa minut. Uppmätt 39 riktningsvändningar/timme. Nu dimensioneras
        # urladdningen mot husets behov (som säkringsregeln: bara överskottet) med
        # PEAK_TARGET_NET_W import kvar som hysteres, och regeln håller i så länge huset
        # självt köper el - planerad nätladdning pausas alltså under peak-timmen i
        # stället för att flip-floppa mot den. Solöverskott (husnetto <= PEAK_IMPORT_W)
        # släpps igenom till planen som förut. Okänd batterieffekt: gammalt beteende
        # (avg_net-grind, full effekt), eftersom husnettot då inte går att räkna ut.
        battery_w = s.get("battery_w")
        house_net_w = (net_now_w or 0) - (battery_w or 0)
        if house_net_w > PEAK_IMPORT_W:
            if battery_w is None:
                return out("discharge", "peak", f"Effekttaket är nått - batteriet täcker toppen ({soc:.0f} %).", pmax)
            p = min(pmax, house_net_w - PEAK_TARGET_NET_W) if pmax else house_net_w - PEAK_TARGET_NET_W
            if p < FUSE_MIN_W:
                # Liten import: pausa laddning i stället för en urladdning under
                # drivrutinsgolvet, som annars pendlar hold/urladdning varje minut.
                return out("hold", "peak", "Effekttaket är nått - laddningen pausas tills timbudgeten räcker igen.")
            return out("discharge", "peak", f"Effekttaket är nått - batteriet täcker toppen ({soc:.0f} %).", p)
    price = s.get("price")
    topup = s.get("topup_target")
    if topup and soc < min(float(topup), max_soc):           # #396: "Toppa nu till X %" (säkringstaket gäller)
        return out("charge", "topup", f"Toppar batteriet till {float(topup):.0f} %, {soc:.0f} % nu.", pmax)
    if price is not None and price < 0 and soc < max_soc:
        return out("charge", "negative", f"Minuspris ({price:.2f} {symbol}/kWh) - laddar batteriet från nätet.", pmax)
    if s.get("ev_charging_grid"):
        # Planerad laddning får ta det som blir över av säkringen medan bilen laddar (out() kapar effekten mot
        # fuse_charge_cap_w); utan färsk säkringsdata, eller utan plats, gäller håll som förut.
        _room = s.get("fuse_charge_cap_w")
        if not (s.get("planned_action") == "charge" and _room is not None and _room >= FUSE_MIN_W):
            return out("hold", "ev_grid", "Elbilen laddar från nätet - batteriet töms inte i bilen.")
    if s.get("solar_yield_to"):                              # #430: en last före batteriet i ordningen vill ha överskottet
        return out("idle", "solar_order", f"Solöverskottet går till {s['solar_yield_to']} före batteriet (ordningen för överskott), "
                                          f"batteriet har {soc:.0f} %.")
    if s.get("ev_solar_active") and soc >= prio:
        return out("idle", "ev_solar", f"Elbilen solladdar och batteriet har {soc:.0f} % (över {prio:.0f} %) - solöverskottet går till bilen.")
    planned = s.get("planned_action")
    if s.get("balance_hold_now") and s.get("balance_target_soc") and soc < s["balance_target_soc"] - 0.5:
        planned = "charge"  # Top up an already scheduled dwell, never start a request early.
    if planned == "charge" and soc >= (s.get("balance_target_soc") or max_soc):
        return out("hold", "soc_limit", "Batteriet har nått laddtaket - laddningen pausas.")
    # The reserve protects against discharge, but must allow planned charging to recover (#229).
    if soc <= reserve and planned != "charge":
        if cfg.get('discharge_floor_source') == 'device':
            return out("hold", "reserve",
                       f"Batteriet är på växelriktarens egen minsta laddnivå ({soc:.0f} % ≤ {reserve:.0f} %) "
                       f"- den laddar inte ur längre, oavsett reservnivån ({cfg.get('user_reserve_soc', 0):.0f} %).")
        return out("hold", "reserve", f"Batteriet är på reservnivån ({soc:.0f} % ≤ {reserve:.0f} %) - sparas till strömavbrott.")
    if planned:
        from battery_plan import REASON
        pmax_plan = pmax if planned in ("charge", "discharge") else None
        if pmax_plan and s.get("planned_power_w"):            # planens egen effekt, aldrig över taket
            pmax_plan = min(pmax_plan, max(500.0, float(s["planned_power_w"])))
        detail = f" Elpris {price:.2f} {symbol}/kWh." if price is not None else ""
        saving = s.get("plan_saving_kr")
        if s.get("support_credit_kr_per_kwh"):
            extra = " Planen räknar med uppskattat högkostnadsskydd."
        else:
            extra = f" Planen sparar ≈ {saving:.0f} {symbol} mot ren självförbrukning." if saving and saving >= 1 else ""
        note = f" {s['learned_note']}" if s.get("learned_note") else ""
        if s.get("balance_target_soc"):
            return out(planned, "balance", "Planen: balansering efter uppmätt skillnad mellan batterimodulerna.", pmax_plan)
        return out(planned, "plan", f"{REASON.get(planned, 'Planen')}.{detail}{extra}{note}", pmax_plan)
    remaining = s.get("prices_rest_of_day") or []
    p33, p67 = _percentile(remaining, 33), _percentile(remaining, 67)
    if price is not None and p33 is not None and p67 is not None and price <= p33 and p67 > price * 1.2 + 0.05:
        return out("hold", "cheap_hour", f"Billig timme ({price:.2f} {symbol}) och dyrare timmar kvar idag - batteriet sparas till dem.")
    return out("auto", "default", f"Självförbrukning - batteriet täcker husets behov ({soc:.0f} %).")


def should_apply(new, last, last_change_at, now, min_change_minutes=5.0):
    """Byt vid behov: säkerhetsregler direkt, annars konfigurerat intervall (minst 5 min)."""
    if new is None or new.get("intent") is None:
        return False
    if last is None or last_change_at is None:
        return True
    if new["intent"] == last.get("intent") and new.get("power_w") == last.get("power_w"):
        return False
    # #399: säkringstaket - en minskning skrivs direkt, en ökning bara om den är tydlig (flashminnet)
    if new["intent"] == last.get("intent") and new.get("rule") == "fuse_cap":
        a, b = new.get("power_w"), last.get("power_w")
        if a is not None and b is not None:
            return a <= b - FUSE_CAP_STEP_W or a >= b + max(POWER_DEADBAND_W, abs(b) * 0.10)
    # #194: samma läge, liten effektändring -> skriv inte (effektbörvärden sparas ofta i växelriktarens flash).
    # #491: gäller även peak->peak, där effekten nu följer husets last och annars skrivs om varje minut;
    # inträde i/ur peak (annan regel eller annat läge) skrivs fortfarande direkt nedan.
    if new["intent"] == last.get("intent") and ((new.get("rule") not in SAFETY_RULES and last.get("rule") not in SAFETY_RULES)
                                                 or (new.get("rule") == "peak" and last.get("rule") == "peak")):
        a, b = new.get("power_w"), last.get("power_w")
        if a is not None and b is not None and abs(a - b) < max(POWER_DEADBAND_W, abs(b) * 0.10):
            return False
    if new.get("rule") in SAFETY_RULES or last.get("rule") in SAFETY_RULES:
        return True
    if new.get("rule") == "topup" and last.get("rule") != "topup":     # #396: användarens "Toppa nu" startar direkt
        return True
    return (now - last_change_at) >= max(MIN_CHANGE_INTERVAL, timedelta(minutes=min_change_minutes))


def keepalive_allowed(rule, last) -> bool:
    """Håll-vid-liv får skriva om senaste kommandot (från larsfrisk/energywizard lokal, AGPL-3.0).

    Ett redan skrivet håll förnyas under alla regler utom gammal data (stale): vid laddtaket
    (soc_limit) släppte Solis RC håll efter sin timeout och batteriet laddade ur 2-4 kW mot
    huset. Håll förlänger varken laddning eller urladdning. Laddning/urladdning förnyas aldrig
    under en säkerhetsregel, med det gamla undantaget nedan: en laddning som redan begränsats
    av säkringstaket (fuse_cap/fuse) får förnyas på samma begränsade effekt."""
    if rule == "stale":
        return False
    last = last or {}
    if rule is None and last.get("intent"):
        # Inget beslut det här varvet (t.ex. SOC saknas): ett gammalt
        # kommando förnyas aldrig på gissning, inte ens ett håll.
        return False
    if last.get("intent") == "hold":
        return True
    if rule == "reserve":
        return False
    if rule in ("fuse_cap", "fuse"):
        # Säkringstaket begränsar bara en laddning (eller håller): det som redan är skrivet är då laddning/håll på en effekt som
        # redan tagit hänsyn till säkringen, och det får förnyas. Utan förnyelse går Solis RC ut efter sin timeout och
        # växelriktaren faller tillbaka till eget läge, vilket laddar ur batteriet mot husets last (laddar/laddar ur-pendling).
        # Senast skrivet måste vara en säkringsregel: ett äldre kommando på full effekt får inte förlängas.
        last = last or {}
        return last.get("rule") in ("fuse_cap", "fuse") and last.get("intent") in ("charge", "hold")
    return rule not in KEEPALIVE_SKIP_RULES
