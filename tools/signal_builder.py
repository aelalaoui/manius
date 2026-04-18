import json
import math
from langchain_core.tools import tool
from config import SL_ATR_MULT, TP1_RR, TP2_RR, TRAILING_ATR


@tool
def calculate_signal_levels(
    current_price: float,
    atr_1h: float,
    direction: str,
    atr_sl_mult: float = SL_ATR_MULT,
    rr_tp1: float = TP1_RR,
    rr_tp2: float = TP2_RR,
) -> str:
    """
    Calcule les niveaux de trading (SL, TP1, TP2, trailing stop) basés sur l'ATR 1H.
    direction doit être 'BUY' ou 'SELL'.
    Retourne un JSON avec entry_price, stop_loss, take_profit_1, take_profit_2,
    trailing_stop_pips, risk_reward_1, risk_reward_2.
    """
    direction = direction.upper().strip()
    if direction not in ("BUY", "SELL"):
        return json.dumps({"error": f"direction invalide: {direction}. Utiliser 'BUY' ou 'SELL'."})

    if atr_1h <= 0 or math.isnan(atr_1h):
        return json.dumps({"error": "atr_1h invalide"})

    sl_distance = atr_sl_mult * atr_1h
    risk = sl_distance  # distance en prix

    if direction == "BUY":
        entry     = current_price
        stop_loss = round(entry - sl_distance, 5)
        tp1       = round(entry + rr_tp1 * risk, 5)
        tp2       = round(entry + rr_tp2 * risk, 5)
    else:
        entry     = current_price
        stop_loss = round(entry + sl_distance, 5)
        tp1       = round(entry - rr_tp1 * risk, 5)
        tp2       = round(entry - rr_tp2 * risk, 5)

    # Trailing stop en pips (1 pip = 0.0001 pour les paires majeures, 0.01 pour JPY)
    pip_size = 0.01 if "JPY" in str(current_price) or current_price > 50 else 0.0001
    trailing_pips = round((TRAILING_ATR * atr_1h) / pip_size, 1)

    rr1 = round(rr_tp1, 2)
    rr2 = round(rr_tp2, 2)

    result = {
        "direction":         direction,
        "entry_price":       round(entry, 5),
        "stop_loss":         stop_loss,
        "take_profit_1":     tp1,
        "take_profit_2":     tp2,
        "trailing_stop_pips": trailing_pips,
        "risk_pips":         round(risk / pip_size, 1),
        "risk_reward_1":     rr1,
        "risk_reward_2":     rr2,
        "sl_distance":       round(sl_distance, 5),
    }
    return json.dumps(result, ensure_ascii=False)
