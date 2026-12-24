"""#1208: stilleståndet rapporterades i time.sleep efter ett långt varv.

Vilket anrop som höll syns inte i den publika rapporten. Långsamma steg
i varvet sparas så nästa stillestånd kan namnge dem.
"""
import heartbeat


def test_langsamt_steg_sparas_och_snabbt_hoppas_over():
    heartbeat.begin_loop()
    heartbeat.note_step("fast", 0.2)
    heartbeat.note_step("minute", 12.4)
    assert heartbeat.slow_steps() == [("minute", 12.4)]
    heartbeat.begin_loop()
    assert heartbeat.slow_steps() == []


def test_loop_step_mater_tiden(monkeypatch):
    heartbeat.begin_loop()
    ticks = iter([10.0, 16.5])
    monkeypatch.setattr(heartbeat.time, "monotonic", lambda: next(ticks))
    with heartbeat.loop_step("minute"):
        pass
    assert heartbeat.slow_steps() == [("minute", 6.5)]
