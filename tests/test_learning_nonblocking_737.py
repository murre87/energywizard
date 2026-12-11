"""Tester för #737: get_house_cooling_rate_model får aldrig blockera huvudloopen (LoopStall)."""
import threading
import time
from unittest.mock import patch

import learning


def test_cooling_model_blockerar_aldrig_huvudloopen():
    learning._cooling_model_cache.update(model=None, checked_at=0.0, inflight=False)
    gate = threading.Event()
    calls = []

    def slow_train(max_age_hours=24, force_recalculation=False):
        calls.append(1)
        gate.wait(timeout=5.0)
        return "FAKE_MODEL"

    with patch.object(learning, "_train_or_load_cooling_model", side_effect=slow_train):
        t0 = time.monotonic()
        # Första anropet startar bakgrundstråd och returnerar omedelbart (< 0.1 s)
        res1 = learning.get_house_cooling_rate_model()
        dt = time.monotonic() - t0
        assert res1 is None
        assert dt < 0.2
        # Andra anropet medan bakgrundstråden kör startar INTE en dubblett-tråd
        assert learning.get_house_cooling_rate_model() is None
        gate.set()
        deadline = time.monotonic() + 2.0
        while learning._cooling_model_cache["inflight"] and time.monotonic() < deadline:
            time.sleep(0.01)
        # Nu returneras modellen direkt ur minnescachen utan nytt DB/träningsanrop
        assert learning.get_house_cooling_rate_model() == "FAKE_MODEL"
        assert len(calls) == 1
