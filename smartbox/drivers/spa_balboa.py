"""BalboaSpaDriver: för HA:s officiella `balboa`-integration (home-assistant.io/
integrations/balboa/) - till skillnad från Gecko använder den uteslutande STANDARD
HA-domäner (climate/select/switch/fan), inte en egen rå protokolltolkning. Byggd mot
integrationens EGEN dokumenterade entitetsform (climate för temp, select för låg/hög
temperaturområde, switch för filtercykel, fan för pumpar/jets) - inte reverse-
engineerad eller gissad.

VIKTIGT, ärligt: aldrig verifierad mot ett riktigt Balboa-system (ingen betatestare
har ett) - bara mockade tester mot integrationens dokumenterade entitetsformer. Samma
osäkerhet som den generiska värmepump-/laddar-/batteridrivrutinen, inte en anledning
att inte bygga den, men en anledning att vara tydlig om det.

set_economy() mappar till Balboa:s låg/hög-temperaturområde-select (närmaste analog
till "economy" i den officiella integrationen) - en rimlig tolkning av dokumentationens
egen terminologi, inte en gissning på rått protokollnivå som Gecko-misstagen var."""
from drivers.host import homeassistant
from drivers.spa import SpaDriver


def _heater_state(ha, climate_e):
    if not climate_e:
        return None
    action = ha.get_attribute(climate_e, "hvac_action")
    return action if isinstance(action, str) and action else ha._get_raw_state(climate_e)


class BalboaSpaDriver(SpaDriver):
    def __init__(self, entities: dict | None = None):
        self._e = dict(entities or {})
        # Installationen skriver current_temp/target_temp (odlan 2026-12-16:
        # spasidan visade "-" trots climate.bp6013g1 10,0/10,0 i HA).
        if not self._e.get("climate"):
            self._e["climate"] = self._e.get("current_temp") or self._e.get("target_temp")
        if not self._e.get("range_select") and self._e.get("climate"):
            # climate.bp6013g1 -> select.bp6013g1_temperature_range (HA balboa)
            self._e["range_select"] = "select." + str(self._e["climate"]).split(".", 1)[-1] + "_temperature_range"

    def read_state(self) -> dict:
        climate_e = self._e.get("climate")
        range_e = self._e.get("range_select")
        return {
            "current_temp": homeassistant._get_numeric_attribute(climate_e, "current_temperature") if climate_e else None,
            "target_temp": homeassistant._get_numeric_attribute(climate_e, "temperature") if climate_e else None,
            "heater_state": _heater_state(homeassistant, climate_e),
            # Normaliserat 1.0/0.0 som Gecko: rå "low" jämfördes mot 1.0 i
            # motorn och gav omskick varje minut (genomlysning 2026-12-16).
            "economy_mode": (1.0 if str(homeassistant._get_raw_state(range_e)).lower() == "low"
                             else 0.0 if range_e and homeassistant._get_raw_state(range_e) else None),
        }

    def set_target_temp(self, temp_c: float) -> None:
        climate_e = self._e.get("climate")
        if not climate_e:
            return
        # Balboa climate accepterar bara 26,5-40 °C (Anton 2026-12-17: EW
        # skickade vintermål 10 °C, 76 avvisade fel/dygn, badet värmde mot
        # gammalt mål 30). Under 26,5 = eco low-range, aldrig ogiltig temp.
        lo = homeassistant.get_attribute(climate_e, "min_temp")
        hi = homeassistant.get_attribute(climate_e, "max_temp")
        lo = float(lo) if isinstance(lo, (int, float)) else 26.5
        hi = float(hi) if isinstance(hi, (int, float)) else 40.0
        if temp_c < lo:
            self.set_economy(True)
            print(f"🛁 Spa-mål {temp_c} °C under Balboas min {lo} °C: eco low-range, skickar ingen ogiltig temperatur.")
            return
        homeassistant.set_climate_temperature(climate_e, min(temp_c, hi))

    def set_economy(self, enable: bool) -> None:
        range_e = self._e.get("range_select")
        if range_e:
            # HA:s alternativ är "low"/"high" (odlan 2026-12-16: "Low" gav 400).
            # Matcha mot entitetens egna options, skiftlägesokänsligt.
            want = "low" if enable else "high"
            options = homeassistant.get_attribute(range_e, "options") or []
            option = next((o for o in options if str(o).lower() == want), want)
            homeassistant.set_select(range_e, option)

    def read_power_w(self) -> float | None:
        power_e = self._e.get("power")
        return homeassistant._get_numeric_state(power_e) if power_e else None

    def read_activities(self) -> dict:
        out = {}
        for key in ("filter_switch", "pump1", "pump2", "light"):
            entity = self._e.get(key)
            if entity:
                out[key] = homeassistant._get_raw_state(entity)
        return out

    def set_plug_power(self, on: bool) -> bool:
        plug_e = self._e.get("plug")
        if not plug_e:
            return False
        return homeassistant.set_switch(plug_e, on)
