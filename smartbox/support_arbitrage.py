"""Read-only battery charge/export comparison for the lab dashboard."""
import math

from battery_efficiency import resolve
from electricity_support import COVERED_SHARE, active_rule


def estimated_credit(average, imported_kwh):
    if average is None or imported_kwh is None:
        return None
    rule = active_rule()
    eligible_kwh = min(1, max(0, rule["cap_kwh"] - imported_kwh))
    return max(0, average - rule["threshold_kr"]) * COVERED_SHARE * eligible_kwh


def best_pair(slots, settings, credit=None, credit_before=None):
    """Compare buying one AC kWh and selling the recoverable AC energy later."""
    charge_eff, discharge_eff = resolve(
        settings["efficiency"], settings.get("charge_efficiency"), settings.get("discharge_efficiency")
    )
    exported = charge_eff * discharge_eff
    wear = (exported * settings["cycle_cost"] + charge_eff * (
        settings["charge_wear_cost_sek_per_kwh"] + settings["discharge_wear_cost_sek_per_kwh"]
    ) + settings["reversal_cost_sek"])
    if not math.isfinite(exported) or exported <= 0 or not math.isfinite(wear):
        return None
    slots = [slot for slot in slots if all(math.isfinite(p) for p in slot[2:])]
    best = None
    best_score = -math.inf
    for buy_start, buy_end, buy_spot, buy, _ in slots:
        pair_credit = credit if credit_before is None or buy_end <= credit_before else 0.0
        for sell_start, _, sell_spot, _, sell in slots:
            if sell_start < buy_end:
                continue
            margin = exported * sell - buy - wear
            score = margin + (pair_credit or 0)
            if score <= best_score:
                continue
            best_score = score
            best = {
                "buy_start": buy_start.isoformat(),
                "sell_start": sell_start.isoformat(),
                "buy_spot": buy_spot,
                "sell_spot": sell_spot,
                "buy_cost": buy,
                "sell_income": sell,
                "exported_kwh": exported,
                "wear_kr": wear,
                "margin": margin,
                "credit": pair_credit,
                "margin_with_credit": margin + pair_credit if pair_credit is not None else None,
                "break_even_sell": (buy + wear) / exported,
                "break_even_sell_with_credit": (buy + wear - pair_credit) / exported if pair_credit is not None else None,
            }
    return best
