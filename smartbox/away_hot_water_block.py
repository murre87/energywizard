"""away_hot_water_block.py - pumpens egen varmvatten-spärr i bortaläge.

Idé från larsfrisks fork (AGPL-3.0, öppen bas): sänkta start/stopp-temperaturer
räckte inte på hans Nibe S1255 - tanken laddades ändå till 42-43 °C i bortaläge.
Pumpens egen spärr "Block hot water" (AUX-funktion 34 via Modbus, register
2740/2741, pumpversion 2.4.3 eller senare enligt Nibes Modbus-manual) är gjord
för exakt detta. Koden här är vår egen.

Regler (aldrig fake-success):
- Bara hus vars drivrutin deklarerar stödet (Nibe S1155/S1255 med verifierad
  spärrpunkt) får spärren. Alla andra behåller sänkta temperaturer och statusen
  heter ärligt "vilande", aldrig "avstängt" utan bevis.
- AUX läses före skrivning. Är funktionen upptagen av annat (annan funktion
  vald) hoppas spärren över - användarens AUX rörs aldrig.
- En spärr användaren själv satt (funktion 34 på, inte vår) hävs aldrig.
- Ägandet sparas FÖRE skrivningen, så en omstart mitt i vet vad som är vårt.
- Återläsning varje timme: har spärren tappats (pumpomstart?) slås den på igen.
  Har användaren bytt funktion under tiden släpper vi ägandet i stället för
  att slåss om AUX.
- Hävning före hemkomst-uppvärmning och vid Hemma. Misslyckad hävning
  rapporteras ärligt och försöks igen - aldrig "avstängt" utan bevis.
- Legionella: spärren har ett tak. När legionella-intervallet löper ut släpps
  spärren tillfälligt och tanken värms till legionella-temperaturen, sedan
  spärras den igen. Vid hemkomst med svalnad tank värms den till 60 °C först.
- Skuggläge skriver aldrig; statusen säger vad som skulle ha gjorts.

Tillståndet bor i ew_settings (nyckeln KEY) så det överlever omstart.
Drivrutinen svarar med read_aux() -> (funktion, på) eller None, och
write_aux(funktion=..., på=...) -> True bara vid bekräftad återläsning.
"""
import time

KEY = "away_hw_block"
BLOCK_FUNCTION = 34          # Nibe AUX: Block hot water
RECHECK_S = 3600             # återläsning varje timme
RETRY_S = 900                # nytt försök efter misslyckad skrivning/hävning
HYGIENE_MAX_S = 6 * 3600     # tak för legionella-värmning
COOLED_BELOW_C = 45.0        # tank svalnad vid hemkomst -> värm till legionella-temp
HYGIENE_DONE_C = 1.0         # inom 1 °C från målet räknas som klart


def _state(store):
    raw = store.get(KEY)
    return dict(raw) if isinstance(raw, dict) else {}


def _save(store, state):
    store.update(**{KEY: state or None})


def status_text(status):
    """Användartext per status (svensk källa, översätts via i18n)."""
    return {
        "blocked": "Varmvattnet är spärrat av pumpen själv i bortaläget.",
        "user_block": "Varmvattnet är spärrat av pumpens egen spärr, som du själv satt.",
        "aux_busy": "Pumpens AUX-funktion används till annat, så varmvattnet vilar med sänkta temperaturer i bortaläget.",
        "resting": "Varmvattnet vilar med sänkta temperaturer i bortaläget.",
        "shadow": "Skuggläge: varmvatten-spärren skulle slås på i bortaläget, men inget skickas till pumpen.",
        "release_failed": "Varmvatten-spärren kunde inte hävas ännu. EnergyWizard försöker igen.",
        "hygiene": "Varmvattnet värms till legionella-temperatur innan spärren slås på igen.",
    }.get(status)


class AwayHotWaterBlock:
    def __init__(self, store):
        self._store = store

    def tick(self, driver, *, away, recovering, shadow, permitted, water_temp,
             days_since_legionella, legionella_max_days, legionella_temp, now=None):
        """Ett varv. Returnerar (status, loggrader, legionella_mål_eller_None).

        status: blocked | user_block | aux_busy | resting | shadow |
                release_failed | hygiene | None (hemma, inget att göra)
        legionella_mål: sätt varmvattenmålet till detta (tvingande värmning).
        """
        now = time.time() if now is None else float(now)
        st = _state(self._store)
        log = []
        want_block = bool(away) and not recovering and permitted
        hygiene_due = (days_since_legionella is not None and legionella_max_days
                       and days_since_legionella >= legionella_max_days)

        # Pågående legionella-värmning (släppt spärr eller hemkomst med sval tank):
        # fortsätt tills tanken är uppe eller taket nåtts, vad bortaläget än säger.
        if st.get("hygiene_until"):
            if water_temp is not None and water_temp >= float(legionella_temp) - HYGIENE_DONE_C:
                st.pop("hygiene_until", None)
                _save(self._store, st)
                log.append("🦠 Varmvattnet har nått legionella-temperaturen.")
            elif now < float(st["hygiene_until"]):
                return "hygiene", log, float(legionella_temp)
            else:
                st.pop("hygiene_until", None)
                _save(self._store, st)
                log.append("⚠️ Legionella-värmningen nådde inte målet i tid. "
                           "Varmvattnet styrs som vanligt igen.")

        if not want_block:
            # Hemma, hemkomst-uppvärmning eller manuell överstyrning: häv vår spärr.
            if st.get("owned"):
                released, lines = self._release(driver, st, now)
                log += lines
                if not released:
                    return "release_failed", log, None
                # Svalnad tank vid hemkomst: värm till legionella-temp först.
                if (recovering or not away) and water_temp is not None \
                        and water_temp < COOLED_BELOW_C:
                    st = _state(self._store)
                    st["hygiene_until"] = now + HYGIENE_MAX_S
                    _save(self._store, st)
                    log.append(f"🦠 Tanken har svalnat ({water_temp:.0f} °C) under bortaläget. "
                               f"Värmer varmvattnet till {float(legionella_temp):.0f} °C mot legionella.")
                    return "hygiene", log, float(legionella_temp)
            return None, log, None

        # Borta: legionella-taket går före spärren.
        if hygiene_due and st.get("owned"):
            released, lines = self._release(driver, st, now)
            log += lines
            if released:
                st = _state(self._store)
                st["hygiene_until"] = now + HYGIENE_MAX_S
                st["reblock_after_hygiene"] = True
                _save(self._store, st)
                log.append(f"🦠 Legionella-intervallet ({legionella_max_days} dagar) har löpt ut. "
                           f"Spärren släpps tillfälligt och tanken värms till "
                           f"{float(legionella_temp):.0f} °C, sedan spärras varmvattnet igen.")
                return "hygiene", log, float(legionella_temp)
            return "release_failed", log, None
        if hygiene_due and not st.get("owned"):
            # Ingen spärr att släppa: gpm:s legionella-regel värmer som vanligt.
            return self._resting(driver, st, shadow, now, log), log, None

        return self._ensure_blocked(driver, st, shadow, now, log), log, None

    # -- internt ---------------------------------------------------------

    def _resting(self, driver, st, shadow, now, log):
        if shadow:
            return "shadow"
        return "resting"

    def _ensure_blocked(self, driver, st, shadow, now, log):
        read = getattr(driver, "read_aux", None)
        if not callable(read):
            return self._resting(driver, st, shadow, now, log)
        if shadow:
            # Läsning är tillåten i skugga; skrivning aldrig.
            return "shadow"
        # Återläsning högst varje timme när spärren redan är bekräftad på,
        # annars varje varv tills den sitter (med retry-tak efter fel).
        if st.get("owned") and st.get("confirmed") \
                and now - float(st.get("last_check") or 0) < RECHECK_S:
            return "blocked"
        if now - float(st.get("last_attempt") or 0) < RETRY_S and st.get("attempt_failed"):
            return "resting"
        # Upptagen AUX, användarens egen spärr eller ingen spärrpunkt:
        # läs inte pumpen varje minut, återläs varje timme.
        if st.get("last_status") in ("aux_busy", "user_block", "resting") \
                and now - float(st.get("last_check") or 0) < RECHECK_S:
            return st["last_status"]
        aux = read()
        if aux is None:
            st.update(last_check=now, last_status="resting")
            _save(self._store, st)
            return "resting"          # ingen verifierad spärrpunkt på den här pumpen
        function, on = aux
        st["last_check"] = now
        if function == BLOCK_FUNCTION and on:
            if st.get("owned"):
                st["confirmed"] = True
                st.pop("attempt_failed", None)
                _save(self._store, st)
                return "blocked"
            st["last_status"] = "user_block"
            _save(self._store, st)
            return "user_block"       # användarens egen spärr - rörs aldrig
        if function not in (0, BLOCK_FUNCTION, None):
            if st.get("owned"):
                # Användaren har bytt AUX-funktion under bortaläget: släpp
                # ägandet i stället för att slåss om AUX.
                st.pop("owned", None)
                st.pop("confirmed", None)
                log.append("ℹ️ Pumpens AUX-funktion har bytts till annat under bortaläget. "
                           "EnergyWizard släpper varmvatten-spärren och varmvattnet vilar "
                           "med sänkta temperaturer.")
            st["last_status"] = "aux_busy"
            _save(self._store, st)
            return "aux_busy"
        # Funktion 0 (ingen vald) eller 34 av: vår att slå på. Spara ägande
        # och tidigare tillstånd FÖRE skrivningen.
        st.update(owned=True, confirmed=False, prev_function=function,
                  prev_on=bool(on), since=st.get("since") or now,
                  last_attempt=now)
        st.pop("attempt_failed", None)
        _save(self._store, st)
        write = getattr(driver, "write_aux", None)
        ok = bool(write and write(function=BLOCK_FUNCTION, on=True))
        if ok:
            st = _state(self._store)
            st.update(confirmed=True, last_check=now, last_status="blocked")
            st.pop("attempt_failed", None)
            _save(self._store, st)
            log.append("✈️ Pumpens egen varmvatten-spärr är påslagen och bekräftad "
                       "(Block hot water). Tanken laddas inte i bortaläget.")
            return "blocked"
        st = _state(self._store)
        st["attempt_failed"] = True
        _save(self._store, st)
        log.append("⚠️ Varmvatten-spärren kunde inte bekräftas på pumpen. "
                   "Varmvattnet vilar med sänkta temperaturer så länge; "
                   "EnergyWizard försöker igen.")
        return "resting"

    def _release(self, driver, st, now):
        """Häv bara en spärr vi själva satt. (lyckades, loggrader)."""
        if now - float(st.get("last_release_attempt") or 0) < RETRY_S \
                and st.get("release_failed"):
            return False, []
        read = getattr(driver, "read_aux", None)
        aux = read() if callable(read) else None
        if aux is not None:
            function, on = aux
            if not on:
                # Redan av (pumpomstart eller användaren): ägandet är slut.
                st.pop("owned", None)
                st.pop("confirmed", None)
                st.pop("release_failed", None)
                st.pop("since", None)
                _save(self._store, st)
                return True, []
            if function != BLOCK_FUNCTION:
                # Användaren har bytt funktion: deras AUX, deras val.
                st.pop("owned", None)
                st.pop("confirmed", None)
                st.pop("release_failed", None)
                st.pop("since", None)
                _save(self._store, st)
                return True, ["ℹ️ Pumpens AUX-funktion har bytts till annat. "
                              "EnergyWizard rör den inte."]
        write = getattr(driver, "write_aux", None)
        st["last_release_attempt"] = now
        _save(self._store, st)
        ok = bool(write and write(on=False))
        st = _state(self._store)
        if ok:
            st.pop("owned", None)
            st.pop("confirmed", None)
            st.pop("release_failed", None)
            st.pop("since", None)
            _save(self._store, st)
            return True, ["✈️ Pumpens varmvatten-spärr är hävd och bekräftad av."]
        st["release_failed"] = True
        _save(self._store, st)
        return False, ["⚠️ Varmvatten-spärren kunde inte hävas ännu - pumpen bekräftade "
                       "inte avstängningen. EnergyWizard försöker igen; varmvattnet "
                       "kan vara spärrat tills dess."]
