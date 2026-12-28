"""#1274: Zaptec/generic laddbox utan fasströmmar fick säkringstaket att
räkna bilens ström som huslast, så laddningen pendlade av och på."""
import ev_power
from fuse_guard import FuseThermalModel


def test_uppmatt_fasstrom_anvands():
    st = {"current_l1": 8.7, "current_l2": 8.6, "current_l3": 8.7, "current_a": 8.7, "power_kw": 6.0}
    assert ev_power.charger_phase_currents(st) == [8.7, 8.6, 8.7]


def test_utan_fasgivare_uppskattas_trefas_ur_effekten():
    st = {"current_a": None, "current_is_limit": True, "power_kw": 6.0, "phases": None}
    amps = ev_power.charger_phase_currents(st)
    assert all(abs(a - 6.0 * 1000 / (3 * 230)) < 0.05 for a in amps)


def test_gransvarde_utan_effekt_raknas_inte_som_bilstrom():
    st = {"current_a": 16.0, "current_is_limit": True, "power_kw": None}
    assert ev_power.charger_phase_currents(st) == [0.0, 0.0, 0.0]


def test_sakringstaket_raknar_bort_bilens_strom():
    """Samma minut som rapporten: 17 A på högsta fas, bilen ca 8,7 A, säkring 20 A."""
    model = FuseThermalModel()
    t = 1000.0
    for i in range(8):
        model.update([17.0, 16.5, 16.8], ts=t + i * 10)
    utan = model.ev_cap_a(20, [0.0, 0.0, 0.0], margin_a=0.0, ts=t + 80)
    med = model.ev_cap_a(20, [8.7, 8.6, 8.7], margin_a=0.0, ts=t + 80)
    assert utan is not None and med is not None
    assert utan < 6
    assert med >= 10
