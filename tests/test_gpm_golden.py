"""gpm:s beslut får inte ändras av generaliseringen till N bilar (2026-11-04). Facit genererades med koden
före ombyggnaden (tests/gpm_golden_gen.py): 260 scenarier x 10 varv med Emils två bilar."""
import gzip, json, os
import pytest

import gpm_golden_gen as gen

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "gpm_golden.json.gz")


def _avsiktligt_andrad(states, e_seq):
    """#174 (2026-11-06, avsiktlig ändring): en bil som INTE är inkopplad tvångsladdas inte (Prio 11.5) och hålls inte
    vid liv av kontaktorskyddet (Prio 3.5). Facit gjordes före den ändringen - scenarier där en ej inkopplad bil hade
    tvång eller laddström i facit jämförs inte. Allt annat måste stämma exakt som förut."""
    for car in ("nissan", "tesla"):
        for st, e in zip(states, e_seq):
            if not st.get(f"{car}_connected", True) and (st.get(f"{car}_force_amps", 0) > 0 or (e.get(f"{car}_limit_a") or 0) >= 6):
                return True
    return False


def _morgongolv(states):
    """#302: två inkopplade bilar under 50 % före kl 06 delar säkringen eller turas om.
    Facit gjordes före den ändringen, så de scenariona jämförs inte."""
    for st in states:
        now = st.get("now")
        if now is None or now.hour >= 6:
            continue
        needy = 0
        for car in ("nissan", "tesla"):
            if not st.get(f"{car}_connected", False):
                continue
            soc = st.get(f"{car}_soc")
            if soc is None or soc >= 50:
                continue
            if st.get(f"{car}_hold") or st.get(f"{car}_charge_completed"):
                continue
            if (st.get(f"{car}_force_amps") or 0) > 0:
                continue
            needy += 1
        if needy >= 2:
            return True
    return False


def _okänt_fasläge_först(states, k, diff):
    """1.2.101 (2026-11-15, avsiktlig ändring): okänt fasläge räknas som 3 faser för en bil som kan växla, så
    solladdningen växlar uttryckligen till 1 fas. Scenariot jämförs inte vidare om första avvikelsen är just ett sådant
    fasbyte i ett varv där fasläget var okänt (resten av scenariot följer av det)."""
    st = states[k] if k < len(states) else {}
    # 2026-12-17 (Anton/Kia): samma för 1-fasbil - okänt läge sätts till 1 fas en gång.
    return any(f"{c}_set_phases" in diff and diff[f"{c}_set_phases"][1] is None and not st.get(f"{c}_phases")
               for c in ("tesla", "nissan"))


def _utan_fas_tillbaka_3fas(st, g, w):
    """2026-12-13 (avsiktlig ändring, Emil: rätta det): en bil som kan växla fas ställs tillbaka till 3-fas så fort ingen
    solladdning pågår, även när den är inkopplad och vill ladda (förut bara när ingen bil ville ladda, så Carport blev kvar
    på 1-fas hela natten). Facit gjordes före det. I ett varv där Teslan stod på 1-fas och nu får ett byte till 3-fas tas
    just bytet och dess loggrad bort ur jämförelsen; motorn minns inget av bytet, så allt annat måste stämma exakt."""
    import ev_power
    # 2026-12-17 (Anton/Kia): 1-fasbil med okänt läge sätts till 1 fas en gång.
    if g.get("nissan_set_phases") == 1 and w.get("nissan_set_phases") is None and not st.get("nissan_phases"):
        g = dict(g); g["nissan_set_phases"] = None
        if isinstance(g.get("ev"), dict) and isinstance(g["ev"].get("nissan"), dict):
            g["ev"] = {**g["ev"], "nissan": {**g["ev"]["nissan"], "set_phases": None}}
        return g, w
    if not (g.get("tesla_set_phases") == 3 and w.get("tesla_set_phases") is None and ev_power.phase_count(st.get("tesla_phases")) == 1):
        return g, w
    g = dict(g)
    g["tesla_set_phases"] = None
    if isinstance(g.get("ev"), dict) and isinstance(g["ev"].get("tesla"), dict):
        g["ev"] = {**g["ev"], "tesla": {**g["ev"]["tesla"], "set_phases": None}}
    if isinstance(g.get("log"), list):
        g["log"] = [l for l in g["log"] if not (isinstance(l, str) and "Återställer Tesla till 3-fas" in l)]
    return g, w


def _utan_borvarde(step):
    """#517 (2026-11-20, avsiktlig ändring): kompressorlåsets loggrad bär nu börvärdet som beställdes ("…, börvärde 22.0 °C").
    Facit gjordes före det, så den tillagda delen jämförs inte; resten av raden och allt annat måste stämma exakt."""
    import re
    if not isinstance(step.get("log"), list):
        return step
    out = dict(step)
    out["log"] = [re.sub(r", börvärde -?[\d.]+ °C\.$", ".", l) if isinstance(l, str) and "Anti-Short-Cycle" in l else l for l in step["log"]]
    return out


def _normaliserad_solrad(step):
    """#734 (2026-12-08, avsiktlig ändring): solraden säger nu "Soligt väder väntas och solen värmer huset genom
    fönstren, så lagrar 0,5 °C mindre." i stället för "Sol väntas (X kWh), lagrar 0,5 °C mindre." - ingen påhittad
    solel för hus utan solceller. Facit gjordes före det, så båda formuleringarna jämförs i gemensam form; resten
    av raden och allt annat måste stämma exakt."""
    import re
    if not isinstance(step.get("log"), list):
        return step
    out = dict(step)
    out["log"] = [re.sub(r" (?:Sol väntas \(-?[\d.]+ kWh\), lagrar|Soligt väder väntas och solen värmer huset genom fönstren, så lagrar) 0,5 °C mindre\.$",
                         " Sol väntas, lagrar 0,5 °C mindre.", l) if isinstance(l, str) else l for l in step["log"]]
    return out


def _normaliserad_grundlage(step):
    """2026-12-16 (avsiktlig ändring, 38ad5d0d: "billig el bara när priset faktiskt är under gränsen,
    annars gråzon"): facit säger "🟢 Billig el (0.64 kr <= 0.55 kr)" när läget låg kvar i CHEAP i
    gråzonen - en falsk olikhet. Nu säger raden "⏸️ Gråzon (0.64 kr). Ligger kvar i läge 'CHEAP'."
    Bara loggraden ändrades, beslutet (pump_mode CHEAP m.m.) är detsamma; båda formuleringarna
    jämförs i gemensam form. En sann billig-el-rad (pris <= gräns) lämnas orörd."""
    import re
    if not isinstance(step.get("log"), list):
        return step

    def _rad(l):
        if not isinstance(l, str):
            return l
        m = re.match(r"🟢 Grundläge: Billig el \((-?[\d.]+) (\S+) <= (-?[\d.]+) \S+\)\.", l)
        if m and float(m.group(1)) > float(m.group(3)):
            return f"Grundläge: CHEAP i gråzon ({m.group(1)} {m.group(2)})."
        m = re.match(r"⏸️ Grundläge: Gråzon \((-?[\d.]+) (\S+)\)\. Ligger kvar i läge 'CHEAP'\.", l)
        if m:
            return f"Grundläge: CHEAP i gråzon ({m.group(1)} {m.group(2)})."
        return l

    out = dict(step)
    out["log"] = [_rad(l) for l in step["log"]]
    return out


HEAT_KEYS = ("pump_mode", "pump_target_temp")


def _laset_respekterar(g_step, diff):
    """Granskningen 2026-12-08 (avsiktlig ändring, Emil: rätta alla): kompressorlåset skriver inte längre tillbaka ett fast
    börvärde när läget är detsamma, och släpper för bortaläge, sommarläge, överhettningsskydd och kallhus-räddning. Facit
    gjordes före det. Från första sådana avvikelse jämförs värmepumpens läge, börvärde och värmeraderna i loggen inte
    längre i scenariot (de följer av låset); allt annat (bilar, spa, varmvatten, batteri ...) måste fortfarande stämma."""
    if not set(diff) <= {"pump_target_temp", "pump_mode", "log"}:
        return False
    lines = [l for l in g_step.get("log") or [] if isinstance(l, str) and "Prio 8 (KOMPRESSOR)" in l]
    return any("Låset släpper" in l or ("Anti-Short-Cycle" in l and ", börvärde " not in l) for l in lines)


def _utan_varme(step):
    out = {k: v for k, v in step.items() if k not in HEAT_KEYS}
    if isinstance(step.get("log"), list):
        out["log"] = [l for l in step["log"] if not (isinstance(l, str) and any(t in l for t in ("Prio 5 (HUS)", "Prio 5b", "Prio 8", "Prio 9 (WATCHDOG)")))]
    return out

def _normaliserat_pris(step):
    """Varv 4 (2026-12-16, avsiktlig ändring): grundlägesraden visar priset med tre
    decimaler ("0.717 kr" i stället för "0.72 kr") så små prisskillnader syns.
    Facit gjordes före det; pris med tre decimaler avrundas till två i jämförelsen,
    resten av raden och alla beslut måste stämma exakt."""
    import re
    if not isinstance(step.get("log"), list):
        return step
    out = dict(step)
    out["log"] = [re.sub(r"(-?\d+\.\d{3}) kr\b",
                         lambda m: f"{float(m.group(1)):.2f} kr", l)
                  if isinstance(l, str) else l for l in step["log"]]
    return out


def _normaliserad_arlig_biltext(step):
    """Varv 12/B (2026-12-16/17, avsiktlig ändring): vid ~0 kW dragning säger
    loggen "Laddfönster ... men bilen drar ingen ström just nu" i stället för
    "Laddar enligt schema"/"Bilen laddas" (Anton: full Kia utan SOC), och en
    full bil utan SOC kallas "klar enligt laddboxen" i stället för "None%".
    Facit gjordes före det; bara formuleringen normaliseras, alla beslut och
    strömgränser måste stämma exakt."""
    import re
    if not isinstance(step.get("log"), list):
        return step
    out = dict(step)
    lines = []
    for l in step["log"]:
        if isinstance(l, str):
            l = re.sub(r"Laddfönster enligt schema( \(PANIC MODE aktivt!\))?, men bilen drar ingen ström just nu( \(SOC saknas, kan vara full\))?\.",
                       r"Laddar enligt schema\1.", l)
            l = l.replace("🛁 Prio 4 (SPA): Laddfönster för elbilen är öppet men bilen drar ingen ström just nu, och el köps från nätet. Blockerar",
                          "🛁 Prio 4 (SPA): Elbil laddas och el köps från nätet. Blockerar")
            l = l.replace("🛁 Prio 4 (SPA): Laddfönster för elbilen är öppet men bilen drar ingen ström just nu. Pausar",
                          "🛁 Prio 4 (SPA): Bilen laddas. Pausar")
            l = l.replace("är fulladdad (klar enligt laddboxen, SOC saknas)",
                          "är fulladdad (None%)")
        lines.append(l)
    out["log"] = lines
    return out


def _normaliserad_grazon(g, e):
    """38ad5d0 (2026-12-16, avsiktlig ändring): "Billig el" loggas bara när
    priset faktiskt är under gränsen, annars "Gråzon ... Ligger kvar i läge".
    Facit sa t.ex. "Billig el (0.64 kr <= 0.55 kr)". Läget (pump_mode) är
    detsamma; bara grundlägesraden jämförs i gemensam form när priset i
    raderna är detsamma."""
    import re
    gl, el = g.get("log"), e.get("log")
    if not isinstance(gl, list) or not isinstance(el, list):
        return g, e
    out = []
    for a, b in zip(gl, el):
        if isinstance(a, str) and isinstance(b, str) and "Grundläge: Gråzon (" in a \
                and "Grundläge: Billig el (" in b:
            pa = re.search(r"Gråzon \((-?[\d.]+) kr\)", a)
            pb = re.search(r"Billig el \((-?[\d.]+) kr", b)
            if pa and pb and pa.group(1) == pb.group(1):
                a = b
        out.append(a)
    out.extend(gl[len(el):])
    return {**g, "log": out}, e


def _normaliserad_spa_859(g, e):
    """#859 (2026-12-11, avsiktlig ändring): spabadets normaldrift förvärmer nu +1 °C på dygnets billigaste kvartil
    och sänker / aktiverar Eco vid dyra pristoppar. Facit gjordes före det; vid sådant avsiktligt spabeslut
    normaliseras enbart spabadets mål/eco/Prio 4-loggrad, allt annat måste stämma exakt."""
    gl = g.get("log") or []
    spa_new = any(isinstance(l, str) and ("Förvärmer spabadet" in l or "och aktiverar Eco" in l or "Prio 4 (SPA): Prisspik" in l) for l in gl)
    if not spa_new:
        return g, e
    g2, e2 = dict(g), dict(e)
    for k in ("spa_target", "spa_eco"):
        g2.pop(k, None)
        e2.pop(k, None)
    if isinstance(g2.get("log"), list):
        g2["log"] = [l for l in g2["log"] if not (isinstance(l, str) and "Prio 4 (SPA):" in l)]
    if isinstance(e2.get("log"), list):
        e2["log"] = [l for l in e2["log"] if not (isinstance(l, str) and "Prio 4 (SPA):" in l)]
    return g2, e2


def test_samma_beslut_som_fore_ombyggnaden(monkeypatch):
    # Facit skrevs med låstider i UTC. Testet gäller besluten, så visningstiden låses till UTC (1.2.100 visar husets tid).
    import zoneinfo
    import nordpool
    monkeypatch.setattr(nordpool, "price_timezone", lambda: zoneinfo.ZoneInfo("UTC"))
    expected = json.load(gzip.open(FIX, "rt", encoding="utf-8"))
    got = gen.run()
    assert len(got) == len(expected)
    states = gen.scenarios()
    compared = 0
    for i, (g_seq, e_seq) in enumerate(zip(got, expected)):
        if _avsiktligt_andrad(states[i], e_seq) or _morgongolv(states[i]):
            continue
        compared += 1
        heat_free = False
        for k, (g, e) in enumerate(zip(g_seq, e_seq)):
            g = {kk: vv for kk, vv in g.items() if kk in e}         # nya nycklar får finnas, gamla måste stämma
            g, e = _normaliserad_arlig_biltext(_normaliserat_pris(_normaliserad_grundlage(_normaliserad_solrad(_utan_borvarde(g))))), _normaliserad_arlig_biltext(_normaliserat_pris(_normaliserad_grundlage(_normaliserad_solrad(_utan_borvarde(e)))))
            g, e = _normaliserad_grazon(g, e)
            g, e = _normaliserad_spa_859(g, e)
            g, e = _utan_fas_tillbaka_3fas(states[i][k] if k < len(states[i]) else {}, g, e)
            if g != e and not heat_free and _laset_respekterar(g, {kk for kk in set(g) | set(e) if g.get(kk) != e.get(kk)}):
                heat_free = True
            if heat_free:
                g, e = _utan_varme(g), _utan_varme(e)
            if g != e:
                diff = {kk: (g.get(kk), e.get(kk)) for kk in set(g) | set(e) if g.get(kk) != e.get(kk)}
                if _okänt_fasläge_först(states[i], k, diff):
                    compared -= 1
                    break
                pytest.fail(f"scenario {i} varv {k}: {json.dumps(diff, ensure_ascii=False)[:1500]}")
    # 105 före 1.2.101; okänt fasläge tar bort 39 (jämförs fram till fasbytet), 66 kvar som jämförs helt
    assert compared >= 60, f"för få jämförda scenarier: {compared}"
    print(f"jämförda scenarier: {compared}")
