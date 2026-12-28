"""solar_export.py - hur mycket av exporten som är solel.

Nätmätaren säger bara att el går ut, inte varifrån. Med husbatteri kan
exporten vara el som laddats från nätet på natten och säljs dyrt på dagen -
den är batteriets förtjänst, inte solcellernas. Regeln rad för rad: högst
det solcellerna ger just då räknas som såld solel, resten kommer från
batteriet. Idén och felrapporten från larsfrisk/energywizard (AGPL-3.0),
2026-12-28; koden skriven för den här main.
"""


def solar_export_sql() -> str:
    """Såld solel i W för en rad i sensor_log. NULL när nätmätaren saknar värde.

    Saknas solvärdet men finns ett batteri går ursprunget inte att visa, och
    raden räknas inte som sol. Utan både solvärde och batteri kan exporten
    bara vara sol, och räknas som förut (hus utan solgivare tappar inget)."""
    return ("(CASE WHEN net_power IS NULL THEN NULL"
            " WHEN pv_power_w IS NULL AND battery_power_w IS NULL THEN GREATEST(-net_power, 0)"
            " ELSE LEAST(GREATEST(-net_power, 0), GREATEST(COALESCE(pv_power_w, 0), 0)) END)")
