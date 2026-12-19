"""row_weight.py - tidsvikt per sensorloggrad (buggjakt 2026-12-18, punkt 2).

Gallringen (logger.downsample_old_data) behåller bara var 15:e minut i
rader äldre än 6 månader, men pengasummeringarna antog en rad per minut
(sum(effekt)/60000) - äldre köpt/såld kWh och kronor föll till ~1/15 i
efterhand. Här får varje rad en vikt i minuter: gapet till nästa rad.

Reglerna är medvetet försiktiga så att ett glapp (motorn nere, död
givare) inte räknas som förbrukning:
- Normal minutlogg (gap ~1 min) väger gapet, alltså ~1.
- Bara rader på kvartstimmar (:00/:15/:30/:45 - precis de rader
  gallringen behåller) får väga mer än 1, och högst 15 minuter.
- Ett glapp efter en rad som inte ligger på en kvartstimme väger 1:
  det okända intervallet räknas inte som förbrukning.
- Sista raden (inget gap att mäta) väger 1.

Gallrad data summerar därmed (inom avrundning) som ogallrad när effekten
är någorlunda jämn över kvarten, och befintlig historik behöver ingen
migration - vikterna räknas ur tidsstämplarna som redan finns.
"""

MAX_WEIGHT_MIN = 15.0
# Gap upp till så här många minuter räknas som normal minutlogg även
# utanför kvartstimmarna (klockdrift mellan minutrader).
NORMAL_GAP_MAX_MIN = 1.5

_GAP_SQL = ("EXTRACT(EPOCH FROM (LEAD(timestamp) OVER (ORDER BY timestamp)"
            " - timestamp)) / 60.0")


def weight_sql() -> str:
    """SQL-uttrycket för ew_w_min (minuter raden representerar)."""
    return (
        "COALESCE(CASE"
        f" WHEN {_GAP_SQL} IS NULL THEN 1.0"
        f" WHEN EXTRACT(MINUTE FROM timestamp) IN (0, 15, 30, 45)"
        f" THEN LEAST(GREATEST({_GAP_SQL}, 0.0), {MAX_WEIGHT_MIN})"
        f" WHEN {_GAP_SQL} <= {NORMAL_GAP_MAX_MIN}"
        f" THEN GREATEST({_GAP_SQL}, 0.0)"
        " ELSE 1.0 END, 1.0) AS ew_w_min"
    )


def weighted_sensor_log(where: str = "") -> str:
    """FROM-källa: sensor_log med ew_w_min per rad.

    where begränsar den inre läsningen (tidsfönster) så LEAD inte behöver
    gå igenom hela historiken för ett kort fönster. Den får bara vara ett
    tidsvillkor, aldrig ett värde-filter (pris/effekt): vikten ska mätas
    mot nästa rad i loggen, inte nästa rad som råkar ha pris. Anroparen
    lägger sina egna filter utanpå, som förut.
    """
    inner_where = f" WHERE {where}" if where else ""
    return f"(SELECT *, {weight_sql()} FROM sensor_log{inner_where}) AS sensor_log"


def row_weights(timestamps) -> list:
    """Samma regler som weight_sql(), i Python (tester och små serier).

    timestamps: sorterade datetime. Returnerar minuter per rad.
    """
    ts = list(timestamps or [])
    out = []
    for i, t in enumerate(ts):
        if i + 1 >= len(ts):
            out.append(1.0)
            continue
        gap = (ts[i + 1] - t).total_seconds() / 60.0
        if t.minute in (0, 15, 30, 45):
            out.append(min(max(gap, 0.0), MAX_WEIGHT_MIN))
        elif gap <= NORMAL_GAP_MAX_MIN:
            out.append(max(gap, 0.0))
        else:
            out.append(1.0)
    return out
