"""Generera docs/data/driver-catalog.json ur drivrutinsregistren.

Sajtens katalog (docs/driver-catalog.js) läser den här filen. Den ska
aldrig redigeras för hand: ändra smartbox/brand_control.py, FTW-
drivrutinerna eller simulatorbevisen i smartbox/driver_catalog.py och
kör om det här. Ett test (tests/test_driver_catalog.py) regenererar i
minnet och jämför, så en inaktuell katalog gör CI röd i stället för
att tyst ruttnar på sajten.
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import driver_catalog  # noqa: E402


def render() -> str:
    return json.dumps(driver_catalog.build_catalog(),
                      ensure_ascii=False, indent=1, sort_keys=False) + "\n"


def main():
    out = ROOT / "docs" / "data" / "driver-catalog.json"
    out.write_text(render(), encoding="utf-8")
    print(f"{out.relative_to(ROOT)} genererad")


if __name__ == "__main__":
    main()
