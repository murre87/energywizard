"""Kommandokvitto med stopp (planner-lärdom 2, Emil 2026-12-23).

Rotorsaken till 170 misslyckade försök var inte att varningen saknades,
utan att samma kommando skickades om varje varv utan att någon räknade
felen eller frågade varför. Regeln här:

  * Bara ett värde som lästs tillbaka på entiteten räknas som lyckat.
    HTTP 200 från Home Assistant betyder bara att tjänsteanropet togs
    emot - inte att enheten står på värdet.
  * Ett misslyckat kommando felsöks på orsaken: ogiltigt värde/alternativ
    eller avvisande (400/404) pekar på fel entitet eller fel värde och
    stoppar även andra värden till samma entitet+tjänst. Timeout och
    återläsning som inte stämmer stoppar bara exakt samma kommando, så
    ett ändrat värde (t.ex. nödstopp 0 A efter 16 A) alltid får försöka.
  * Efter tröskeln slutar vi skicka och provar igen med backoff
    (5 -> 15 -> 60 minuter), i stället för hundratals försök.
  * Varningen kommer sist, en gång när stoppet slår till, med orsak och
    vad som ska kontrolleras. Återhämtning sägs också en gång.

Tillståndet är bara i minnet: en omstart ger kommandot en ny chans, och
inget entitetsnamn/värde sparas på disk eller skickas i telemetri.
Skuggläget rörs aldrig här - anroparen skickar inget på riktigt då.
"""
import hashlib
import json
import threading
import time

# Trösklar: deterministiska fel (fel entitet/värde) stoppas snabbt.
# Återläsning som inte stämmer kan vara en långsam molnintegration som
# hinner ikapp till nästa varv, så den får fler försök innan stopp.
THRESHOLDS = {
    "invalid": 3,        # värdet/alternativet finns inte på entiteten
    "rejected": 3,       # HA avvisade anropet (4xx)
    "timeout": 3,        # inget svar trots omprövning, värdet landade inte
    "unverified": 5,     # skickat men återläst värde stämde inte/saknades
    "error": 3,
}
BACKOFF_S = (300.0, 900.0, 3600.0)   # 5 min -> 15 min -> 1 timme (tak)

# Orsaker som bevisar att entiteten/värdet är fel, inte bara långsamt:
# då är det meningslöst att skicka andra värden till samma entitet+tjänst
# tills provet efter backoffen. Timeout/unverified bevisar inte det.
_ENTITY_WIDE = ("invalid", "rejected")

_CAUSE_SV = {
    "invalid": "värdet eller alternativet finns inte på entiteten - kontrollera att rätt entitet är vald och att värdet/alternativet stämmer med vad entiteten erbjuder i Home Assistant",
    "rejected": "Home Assistant avvisade kommandot - kontrollera att entiteten finns kvar och att tjänsten/värdet passar den",
    "timeout": "entiteten/integrationen svarade inte och värdet landade inte - kontrollera att enheten och dess integration svarar i Home Assistant",
    "unverified": "kommandot skickades men det återlästa värdet stämde inte - enheten tog inte emot det, eller en annan styrning skriver över det",
    "error": "kommandot misslyckades upprepade gånger",
}


def fingerprint(entity_id, service, payload) -> str:
    """Stabil nyckel för exakt samma kommando. Bara hash i minnet."""
    try:
        raw = json.dumps([str(entity_id), str(service), payload],
                         sort_keys=True, default=str)
    except (TypeError, ValueError):
        raw = f"{entity_id}|{service}|{payload!r}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class CommandGuard:
    """Räknar fel per kommando och per entitet+tjänst, öppnar stopp."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self._lock = threading.Lock()
        self._cmd = {}     # fingerprint -> post
        self._entity = {}  # (entity_id, service) -> post

    @staticmethod
    def _new(now):
        return {"fails": 0, "kind": None, "detail": "", "stopped_until": 0.0,
                "stops": 0, "suppressed": 0, "last_fail": 0.0}

    def _post(self, table, key, now):
        post = table.get(key)
        if post is None:
            post = table[key] = self._new(now)
        return post

    def blocked(self, entity_id, service, payload, now=None):
        """(blockerad, sekunder kvar, orsak) - True betyder: skicka inte."""
        now = self._clock() if now is None else now
        with self._lock:
            for post in (self._cmd.get(fingerprint(entity_id, service, payload)),
                         self._entity.get((str(entity_id), str(service)))):
                if post and post["stopped_until"] > now:
                    post["suppressed"] += 1
                    return True, post["stopped_until"] - now, post["kind"]
            return False, 0.0, None

    def record_failure(self, entity_id, service, payload, kind, detail="",
                       now=None):
        """Registrera ett misslyckande. Returnerar en varningstext exakt
        när stoppet slår till (och bara då), annars None."""
        now = self._clock() if now is None else now
        kind = kind if kind in THRESHOLDS else "error"
        with self._lock:
            posts = [self._post(self._cmd,
                                fingerprint(entity_id, service, payload), now)]
            if kind in _ENTITY_WIDE:
                posts.append(self._post(self._entity,
                                        (str(entity_id), str(service)), now))
            warning = None
            for post in posts:
                if post["stopped_until"] > now:
                    continue          # redan stoppad; provet har inte gått än
                post["fails"] += 1
                post["kind"] = kind
                post["detail"] = str(detail or "")[:200]
                post["last_fail"] = now
                # Efter ett stopp är provet ett enda försök: misslyckas
                # det slår nästa, längre backoff till direkt.
                threshold = 1 if post["stops"] else THRESHOLDS[kind]
                if post["fails"] >= threshold:
                    backoff = BACKOFF_S[min(post["stops"], len(BACKOFF_S) - 1)]
                    post["stops"] += 1
                    post["fails"] = 0
                    post["stopped_until"] = now + backoff
                    if warning is None:
                        mins = int(round(backoff / 60))
                        warning = (
                            f"⚠️ {service} på {entity_id} har misslyckats "
                            f"{threshold} gånger i rad"
                            + (f" ({post['detail']})" if post["detail"] else "")
                            + f". Slutar skicka det kommandot och provar igen "
                              f"om {mins} minuter i stället för att försöka "
                              f"varje varv. Orsak att kontrollera: "
                              f"{_CAUSE_SV[kind]}.")
            return warning

    def record_success(self, entity_id, service, payload, now=None):
        """Återläst värde stämmer: nollställ. Returnerar återhämtningstext
        om kommandot varit stoppat, annars None."""
        with self._lock:
            recovered = False
            for table, key in ((self._cmd, fingerprint(entity_id, service, payload)),
                               (self._entity, (str(entity_id), str(service)))):
                post = table.pop(key, None)
                if post and post["stops"]:
                    recovered = True
            if recovered:
                return (f"✅ {service} på {entity_id} fungerar igen - "
                        f"värdet lästes tillbaka på entiteten.")
            return None

    def snapshot(self):
        """Stoppade kommandon just nu (diagnos; inga värden)."""
        now = self._clock()
        with self._lock:
            out = []
            for (entity_id, service), post in self._entity.items():
                if post["stopped_until"] > now:
                    out.append({"entity_id": entity_id, "service": service,
                                "kind": post["kind"],
                                "retry_in_s": int(post["stopped_until"] - now),
                                "suppressed": post["suppressed"]})
            return out

    def reset(self):
        with self._lock:
            self._cmd.clear()
            self._entity.clear()


GUARD = CommandGuard()
