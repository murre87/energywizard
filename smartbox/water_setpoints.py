"""Varmvattnets start- och stoppvärden till värmepumpen.

Drivrutinen avgör vad stoppvärdet betyder (attributet WATER_START_ONLY):

- För de flesta pumpar (HeishaMon, ThermIQ, NIBE, myUplink) är stoppet laddningens mål och
  ofta den enda spärren: dyrt -> stopp 40, start 35, precis som före 1.2.74.
- Thermia via Husdata (WATER_START_ONLY = True): kompressorns varmvattenladdning stoppar vid
  pressostatens maxtryck, inte vid en inställd temperatur (Thermias manual VUGFD207, 3.5).
  Registret 0208 "Warm Water stop temp" är TOPH. STOP, legionellakörningens stopptemperatur
  (elpatronen), och tog inte emot 40 (tillåtet 50-65). Det enda som styr när en ren
  varmvattenladdning startar är startvärdet (0212), så bara det skrivs och stoppet lämnas som
  installatören satt det.

Thermias manual (installatörsmenyn SERVICE -> HOT WATER): START 30-55 °C, TOPH. STOP (det som
Husdata kallar "Warm Water stop temp", stopptemperaturen för legionellakörningen) 60 °C från
fabrik, 50-65 °C. Drivrutinen anger startens gränser (WATER_START_RANGE) och värdet hålls inom dem.
Samma sak för stoppet (WATER_STOP_RANGE, #938: ha_entities läser entiteternas egna min/max i HA,
så ett mål under entitetens golv planeras om i stället för att avvisas varje kvart).

Skrivordningen följer riktningen (#938): start måste ligga under stopp i pumpen, så vid sänkning
skrivs start först och vid höjning stopp först - annars avvisar t.ex. NIBE F det första värdet
eftersom det korsar motpartens gamla värde. Utan tillbakaläsning behålls den gamla ordningen.

Tillbakaläsningen kan ge ett par (stopp, start) eller en lista av par (#938: NIBE F har ett par
per komfortläge, alla skrivs med samma värden) - då ska alla par stämma för att det ska räknas
som bekräftat.

Värdena kontrolleras vid NÄSTA kvart, inte direkt efter skrivningen: Husdata-gatewayen visar
ett nyskrivet värde först efter ungefär en halv minut (mätt 2026-11-13). Fäster de inte skrivs
de igen, högst MAX_TRIES gånger per målvärde, med en varning i loggen."""

MAX_TRIES = 3
TOL = 0.6  # °C; registren har tiondelar och vissa pumpar avrundar till hela grader


def plan(target, start_only=False, start_range=None, stop_range=None):
    """(stopp, start) i °C för gpm:s varmvattenmål. stopp = None betyder: skrivs inte.

    Start-only (Thermia/Husdata): normala mål skriver bara startvärdet.
    Ett legionellamål över startens max (55 °C) kan kompressorn aldrig nå
    ensam - då skrivs även stoppet (TOPH. STOP, elpatronens
    legionellastopp, tillåtet 50-65) så pumpen verkligen kan köra dit.
    Hos Anton stod stoppet redan på 60 och vattnet på 54 med start 55:
    "tvingande körning till 60" var bara startvärdet."""
    target = float(target)
    stop = None if start_only else target
    if start_only and stop_range and start_range and target > float(start_range[1]):
        stop = target
    if stop is not None and stop_range:
        stop = min(max(stop, float(stop_range[0])), float(stop_range[1]))
    start = target - 5.0
    if start_range:
        start = min(max(start, float(start_range[0])), float(start_range[1]))
    if stop is not None and start >= stop:      # start ska ligga under stopp, annars avvisar pumpen
        start = stop - 5.0
    return stop, start


def _pairs(got):
    """Tillbakaläsningen som lista av (stopp, start)-par, eller None om den inte går att tolka."""
    if got is None:
        return None
    if isinstance(got, (list, tuple)) and got and all(isinstance(x, (list, tuple)) for x in got):
        return [(x[0], x[1]) for x in got]
    if isinstance(got, (list, tuple)) and len(got) == 2:
        return [(got[0], got[1])]
    return None


def _close(got, want):
    return got is not None and abs(got - want) <= TOL


class WaterSetpoints:
    def __init__(self):
        self.done = None    # målvärdet som skrivits och bekräftats (eller inte kan kontrolleras)
        self.sent = None    # målvärdet som skrivits men ännu inte kontrollerats
        self.tries = {}     # målvärde -> antal misslyckade försök

    def reset(self):
        self.done = None
        self.sent = None
        self.tries = {}

    def apply(self, driver, target, sleep=None):
        """Anropas varje kvart. Skriver när målet ändrats och kontrollerar förra skrivningen.
        Returnerar True när värdena är bekräftade (eller inte kan kontrolleras)."""
        if target is None:
            return False
        stop, start = plan(target, bool(getattr(driver, "WATER_START_ONLY", False)),
                           getattr(driver, "WATER_START_RANGE", None),
                           getattr(driver, "WATER_STOP_RANGE", None))
        key = (stop, start)
        if self.done == key:
            return True
        if key not in self.tries:               # nytt mål: räkna försöken från noll igen
            self.tries = {key: 0}
            self.sent = None
        reader = getattr(driver, "read_water_setpoints", None)
        if self.sent == key and callable(reader):   # skrevs förra kvarten: stämmer det nu?
            pairs = _pairs(reader())
            if pairs is None:                   # gick inte att läsa just nu: lita på skrivningen
                return self._ok(key)
            bad = next(((rs, ra) for rs, ra in pairs
                        if not _close(ra, start) or (stop is not None and not _close(rs, stop))), None)
            if bad is None:
                return self._ok(key)
            r_stop, r_start = bad
            n = self.tries[key] = self.tries[key] + 1
            if stop is None:
                what, shows = f"start {start:.0f} °C", f"pumpen visar start {_fmt(r_start)} °C"
            else:
                what = f"stopp {stop:.0f} °C och start {start:.0f} °C"
                shows = f"pumpen visar stopp {_fmt(r_stop)} °C och start {_fmt(r_start)} °C"
            if n >= MAX_TRIES:
                print(f"⚠️ Varmvatten: {what} fäster inte, {shows}. Slutar försöka tills målet ändras.")
                self.sent = None
                return False
            print(f"⚠️ Varmvatten: {what} fäste inte, {shows}. Försöker igen nästa kvart.")
        elif self.tries[key] >= MAX_TRIES:
            return False
        # Sänkning: start först (annars korsar nya stoppet gamla starten). Höjning: stopp först.
        lowering = False
        if stop is not None and callable(reader):
            pairs = _pairs(reader())
            lowering = bool(pairs) and any(rs is not None and stop < rs - TOL for rs, _ in pairs)
        if lowering:
            driver.set_water_start_temp(start)
            if sleep:
                sleep(2)
            driver.set_water_stop_temp(stop)
        else:
            if stop is not None:
                driver.set_water_stop_temp(stop)
                if sleep:
                    sleep(2)
            driver.set_water_start_temp(start)
        if not callable(reader):                # kan inte läsas tillbaka (annan pump): som förut
            return self._ok(key)
        self.sent = key
        return False

    def _ok(self, key):
        self.done, self.sent = key, None
        self.tries.pop(key, None)
        return True


def _fmt(v):
    return "?" if v is None else f"{v:.0f}"
