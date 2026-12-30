"""Varmvatten-spärren i bortaläge: ägande, AUX-konflikt, återläsning,
hävning, legionella-tak och ärlig status. Ingen riktig pump rörs."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "smartbox"))

import away_hot_water_block as blk


class Store:
    def __init__(self):
        self.data = {}
    def get(self, key, default=None):
        return self.data.get(key, default)
    def update(self, **values):
        for k, v in values.items():
            if v is None:
                self.data.pop(k, None)
            else:
                self.data[k] = v
        return self.data


class Driver:
    def __init__(self, function=0, on=False, supported=True, write_ok=True):
        self.function, self.on = function, on
        self.supported, self.write_ok = supported, write_ok
        self.writes = []
    def read_aux(self):
        return (self.function, self.on) if self.supported else None
    def write_aux(self, function=None, on=None):
        self.writes.append((function, on))
        if not self.write_ok:
            return False
        if function is not None:
            self.function = function
        if on is not None:
            self.on = on
        return True


def tick(mgr, driver, now=1000.0, **kw):
    args = dict(away=True, recovering=False, shadow=False, permitted=True,
                water_temp=40.0, days_since_legionella=3,
                legionella_max_days=14, legionella_temp=60.0, now=now)
    args.update(kw)
    return mgr.tick(driver, **args)


def test_block_sets_function_34_and_confirms():
    store, d = Store(), Driver()
    status, log, leg = tick(blk.AwayHotWaterBlock(store), d)
    assert status == "blocked" and leg is None
    assert d.function == 34 and d.on is True
    assert store.data[blk.KEY]["owned"] and store.data[blk.KEY]["confirmed"]


def test_no_support_rests_honestly():
    status, _, _ = tick(blk.AwayHotWaterBlock(Store()), Driver(supported=False))
    assert status == "resting"


def test_shadow_never_writes():
    d = Driver()
    status, _, _ = tick(blk.AwayHotWaterBlock(Store()), d, shadow=True)
    assert status == "shadow" and d.writes == []


def test_aux_busy_is_skipped():
    d = Driver(function=3, on=True)      # Block additional heat vald
    status, _, _ = tick(blk.AwayHotWaterBlock(Store()), d)
    assert status == "aux_busy" and d.writes == []
    d2 = Driver(function=3, on=False)    # vald men av: fortfarande användarens
    status, _, _ = tick(blk.AwayHotWaterBlock(Store()), d2)
    assert status == "aux_busy" and d2.writes == []


def test_user_own_block_is_never_released():
    store, d = Store(), Driver(function=34, on=True)
    mgr = blk.AwayHotWaterBlock(store)
    assert tick(mgr, d)[0] == "user_block"
    assert tick(mgr, d, now=2000.0, away=False)[0] is None
    assert d.on is True and d.writes == []


def test_hourly_recheck_reapplies_lost_block():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    assert tick(mgr, d, now=1000.0)[0] == "blocked"
    d.on = False                          # pumpomstart tappade spärren
    assert tick(mgr, d, now=1000.0 + 1800)[0] == "blocked"   # inom timmen: ingen läsning
    assert d.on is False
    assert tick(mgr, d, now=1000.0 + 3700)[0] == "blocked"   # efter timmen: på igen
    assert d.on is True


def test_user_changing_function_drops_ownership():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    tick(mgr, d, now=1000.0)
    d.function, d.on = 6, True            # användaren valde Block heating
    status, log, _ = tick(mgr, d, now=1000.0 + 3700)
    assert status == "aux_busy"
    assert not store.data[blk.KEY].get("owned")


def test_release_on_home_and_cooled_tank_heats_to_60():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    tick(mgr, d, now=1000.0)
    status, log, leg = tick(mgr, d, now=2000.0, away=False, water_temp=38.0)
    assert d.on is False
    assert status == "hygiene" and leg == 60.0
    # tanken uppe: värmningen avslutas, inget mål tvingas
    status, log, leg = tick(mgr, d, now=3000.0, away=False, water_temp=59.5)
    assert status is None and leg is None


def test_release_failure_is_honest_and_retried():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    tick(mgr, d, now=1000.0)
    d.write_ok = False
    status, log, _ = tick(mgr, d, now=2000.0, away=False)
    assert status == "release_failed" and d.on is True
    assert any("kunde inte hävas" in line for line in log)
    d.write_ok = True
    status, _, _ = tick(mgr, d, now=2000.0 + blk.RETRY_S + 1, away=False,
                        water_temp=55.0)
    assert status is None and d.on is False


def test_legionella_cap_releases_and_reblocks():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    tick(mgr, d, now=1000.0)
    status, log, leg = tick(mgr, d, now=2000.0, days_since_legionella=14)
    assert status == "hygiene" and leg == 60.0 and d.on is False
    # fortfarande borta och tanken uppe: spärren slås på igen
    status, _, leg = tick(mgr, d, now=3000.0, water_temp=59.5,
                          days_since_legionella=0)
    assert status == "blocked" and d.on is True


def test_unconfirmed_write_rests_and_retries_later():
    store, d = Store(), Driver(write_ok=False)
    mgr = blk.AwayHotWaterBlock(store)
    status, log, _ = tick(mgr, d, now=1000.0)
    assert status == "resting"
    assert any("kunde inte bekräftas" in line for line in log)
    writes = len(d.writes)
    tick(mgr, d, now=1100.0)              # retry-taket: ingen ny skrivning direkt
    assert len(d.writes) == writes


def test_manual_override_releases():
    store, d = Store(), Driver()
    mgr = blk.AwayHotWaterBlock(store)
    tick(mgr, d, now=1000.0)
    status, _, _ = tick(mgr, d, now=2000.0, permitted=False, water_temp=55.0)
    assert status is None and d.on is False
