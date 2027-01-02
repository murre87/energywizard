"""Inställningar som sätts i webben vid första start: lösenord och anslutning till Home Assistant.

Sparas i /data/energywizard.json (samma datamapp som databasen och house_config.yaml), så att
ingen behöver redigera filer eller miljövariabler. Miljövariabler (DASHBOARD_PASSWORD, HA_URL,
HA_IP, HA_TOKEN) går alltid före, så befintliga installationer fungerar som förut.
"""
import json
import os
import tempfile
import time

PATH = os.environ.get("EW_SETTINGS_PATH", "/data/energywizard.json")
# Huvudloopen skriver hit. Låset väntade utan tidsgräns (#1231).
LOCK_WAIT_S = 5.0

_cache = {"mtime": None, "data": {}}
_failed_cache = {"mtime": None, "failed": False}


def _stamp():
    """Cache-nyckel för inställningsfilen: mtime ensamt räcker inte
    när filen skrivs om snabbt (samma tidsstämpel på grova
    filsystem) — storlek + inode skiljer omskrivningarna åt, så en
    lagad/trasig fil aldrig läses ur gammal cache (flaky
    fail-closed-test i CI 2026-12-27)."""
    st = os.stat(PATH)
    return (st.st_mtime_ns, st.st_size, st.st_ino)


def load_failed() -> bool:
    """True när inställningsfilen finns men inte går att läsa som ett JSON-objekt.

    Saknad fil är inte ett fel (första installationen). En trasig fil däremot
    får aldrig tyst släcka skuggläget: shadow.active() frågar hit och stannar
    i skuggläge tills filen är lagad (fail-closed)."""
    try:
        mtime = _stamp()
    except OSError:
        _failed_cache.update(mtime=None, failed=False)
        return False
    if mtime != _failed_cache["mtime"]:
        try:
            with open(PATH, encoding="utf-8") as f:
                data = json.load(f)
            failed = not isinstance(data, dict)
        except (OSError, ValueError):
            failed = True
        _failed_cache.update(mtime=mtime, failed=failed)
    return _failed_cache["failed"]


def load() -> dict:
    """Inställningarna, eller {} om filen saknas eller inte går att läsa."""
    try:
        mtime = _stamp()
    except OSError:
        _cache.update(mtime=None, data={})
        return {}
    if mtime != _cache["mtime"]:
        try:
            with open(PATH, encoding="utf-8") as f:
                data = json.load(f)
            _cache.update(mtime=mtime, data=data if isinstance(data, dict) else {})
        except (OSError, ValueError):
            return dict(_cache["data"])
    return dict(_cache["data"])


def get(key, default=None):
    return load().get(key, default)


def _read_fresh() -> dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def _lock_exclusive(lock) -> None:
    """Väntar på fillåset, men inte längre än LOCK_WAIT_S.

    BlockingIOError är ett OSError. Fångas det som förr tillsammans med
    ImportError hoppar vi över låset och två processer kan skriva samtidigt."""
    try:
        import fcntl
    except ImportError:
        return
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise TimeoutError("inställningsfilen är upptagen")
            time.sleep(0.05)
        except OSError:
            return


def _merged(data: dict, values: dict) -> dict:
    out = dict(data)
    for k, v in values.items():
        if v is None:
            out.pop(k, None)
        else:
            out[k] = v
    return out


def _remember(data: dict) -> dict:
    """Cachen efter en lyckad läsning eller skrivning, utan en extra diskläsning."""
    stored = dict(data)
    try:
        mtime = os.stat(PATH).st_mtime_ns
    except OSError:
        _cache.update(mtime=None, data=stored)
        return dict(stored)
    _cache.update(mtime=mtime, data=stored)
    _failed_cache.update(mtime=mtime, failed=False)
    return dict(stored)


def update(**values) -> dict:
    """Sparar nya värden (None tar bort ett värde). Skrivs atomiskt och bara läsbart för ägaren.

    Låst och läst färskt från disk (2026-11-06): motorn, webben och appen skriver alla i samma fil. Utan lås kunde
    en process läsa, en annan spara telemetry_id, och den första sedan skriva tillbaka sin gamla bild - då försvann
    ID:t och installationen dök upp som ett nytt hus på Installationer.

    Låset väntar högst LOCK_WAIT_S (#1231). Oförändrade värden skrivs inte om."""
    folder = os.path.dirname(PATH) or "."
    os.makedirs(folder, exist_ok=True)
    lock = open(os.path.join(folder, ".energywizard.lock"), "a")
    try:
        _lock_exclusive(lock)
        disk_ok = True
        try:
            data = _read_fresh()
        except (OSError, ValueError):
            data = load()
            disk_ok = False
        return _write(data, values, folder, disk_ok=disk_ok)
    finally:
        lock.close()


def _write(data: dict, values: dict, folder: str, disk_ok: bool = True) -> dict:
    merged = _merged(data, values)
    # Hoppa bara över skrivningen när disken gick att läsa. En trasig fil
    # ska fortfarande skrivas om, även om cachen råkar se likadan ut.
    if disk_ok and merged == data and os.path.isfile(PATH):
        return _remember(merged)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".energywizard.", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
            f.flush()
        os.chmod(tmp, 0o600)
        os.replace(tmp, PATH)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return _remember(merged)
