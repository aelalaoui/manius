"""
Outils @tool exposés au LLM Gestionnaire pour lire l'état du compte MT5
et calculer la taille de position.
"""
import json
from datetime import datetime, timezone

import MetaTrader5 as mt5
from langchain_core.tools import tool

from tools.execution_mt5 import ensure_mt5_connected, resolve_symbol


def _safe(v) -> float | None:
    if v is None:
        return None
    try:
        import math
        f = float(v)
        return None if math.isnan(f) else round(f, 2)
    except Exception:
        return None


@tool
def get_account_info() -> str:
    """
    Retourne l'état du compte MT5 : balance, equity, currency, margin_free, leverage,
    profit flottant courant. JSON string.
    """
    try:
        ensure_mt5_connected()
    except ValueError as e:
        return json.dumps({"error": str(e)})
    info = mt5.account_info()
    if info is None:
        code, msg = mt5.last_error()
        return json.dumps({"error": f"account_info None (code={code}): {msg}"})

    return json.dumps({
        "login":       info.login,
        "balance":     _safe(info.balance),
        "equity":      _safe(info.equity),
        "currency":    info.currency,
        "leverage":    info.leverage,
        "margin":      _safe(info.margin),
        "margin_free": _safe(info.margin_free),
        "profit":      _safe(info.profit),
        "server":      info.server,
    }, ensure_ascii=False)


@tool
def get_open_positions() -> str:
    """
    Liste les positions actuellement ouvertes sur le compte.
    Retourne un JSON avec count et positions (symbol, volume, type, sl, tp, profit).
    """
    try:
        ensure_mt5_connected()
    except ValueError as e:
        return json.dumps({"error": str(e)})
    positions = mt5.positions_get()
    if positions is None:
        return json.dumps({"count": 0, "positions": [], "note": "positions_get None (aucune position)"})

    items = []
    for p in positions:
        items.append({
            "ticket":  p.ticket,
            "symbol":  p.symbol,
            "type":    "BUY" if p.type == mt5.ORDER_TYPE_BUY else "SELL",
            "volume":  _safe(p.volume),
            "price":   _safe(p.price_open),
            "sl":      _safe(p.sl),
            "tp":      _safe(p.tp),
            "profit":  _safe(p.profit),
            "magic":   p.magic,
        })
    return json.dumps({"count": len(items), "positions": items}, ensure_ascii=False)


@tool
def get_monthly_performance() -> str:
    """
    Calcule le P&L du mois courant (somme des deals clôturés depuis le 1er du mois)
    en valeur absolue et en % du balance. Calcule aussi le drawdown actuel
    (distance equity vs pic historique du mois).
    """
    try:
        ensure_mt5_connected()
    except ValueError as e:
        return json.dumps({"error": str(e)})

    info = mt5.account_info()
    if info is None:
        return json.dumps({"error": "account_info indisponible"})

    now     = datetime.now(timezone.utc)
    debut   = datetime(now.year, now.month, 1, tzinfo=timezone.utc)
    deals   = mt5.history_deals_get(debut, now)
    pnl_brut = 0.0
    nb_trades = 0
    if deals:
        for d in deals:
            # Ignorer les dépôts/retraits/crédits (BALANCE, CREDIT, CHARGE…)
            # qui ne sont PAS des P&L de trading. Ne garder que BUY (0) et SELL (1).
            if d.type not in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL):
                continue
            pnl_brut += float(d.profit) + float(d.swap) + float(d.commission)
            nb_trades += 1

    balance = float(info.balance)
    equity  = float(info.equity)

    # Balance en début de mois (reconstruite)
    balance_debut = balance - pnl_brut
    if balance_debut <= 0:
        balance_debut = balance  # fallback

    monthly_pnl_pct = (pnl_brut / balance_debut) * 100.0

    # Drawdown : equity actuelle vs pic du mois (approximé par max(balance_debut, equity, balance))
    pic = max(balance_debut, equity, balance)
    drawdown_pct = ((pic - equity) / pic) * 100.0 if pic > 0 else 0.0

    return json.dumps({
        "mois":                 now.strftime("%Y-%m"),
        "nb_trades_mois":       nb_trades,
        "balance_debut":        round(balance_debut, 2),
        "balance_actuel":       round(balance, 2),
        "equity_actuel":        round(equity, 2),
        "pnl_mensuel":          round(pnl_brut, 2),
        "monthly_pnl_pct":      round(monthly_pnl_pct, 3),
        "current_drawdown_pct": round(drawdown_pct, 3),
    }, ensure_ascii=False)


@tool
def calculate_position_size(
    pair: str,
    stop_loss_distance_price: float,
    risk_percent: float,
) -> str:
    """
    Calcule la taille de position en lots pour risquer exactement `risk_percent`%
    du balance du compte, sachant que le SL est à `stop_loss_distance_price`
    (distance en prix absolu, PAS en pips) de l'entrée.

    Utilise mt5.order_calc_profit() pour obtenir le profit réel par lot sur la
    distance du SL — gère automatiquement la conversion de devise.
    Retourne JSON avec lots (normalisés au lot_step du broker), risk_amount, etc.
    """
    try:
        ensure_mt5_connected()
    except ValueError as e:
        return json.dumps({"error": str(e)})

    info_compte = mt5.account_info()
    if info_compte is None:
        return json.dumps({"error": "account_info indisponible"})

    try:
        symbol = resolve_symbol(pair)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    sym = mt5.symbol_info(symbol)
    tick = mt5.symbol_info_tick(symbol)
    if sym is None or tick is None:
        return json.dumps({"error": f"Pas d'info / tick pour {symbol}"})

    if stop_loss_distance_price <= 0:
        return json.dumps({"error": "stop_loss_distance_price doit être > 0"})

    balance      = float(info_compte.balance)
    risk_amount  = balance * (risk_percent / 100.0)

    # Profit par 1 lot si le prix bouge de stop_loss_distance_price dans la direction adverse
    price_open  = tick.ask
    price_close = price_open - stop_loss_distance_price   # simulation d'une perte sur BUY
    profit_1_lot = mt5.order_calc_profit(
        mt5.ORDER_TYPE_BUY, symbol, 1.0, price_open, price_close,
    )
    if profit_1_lot is None or profit_1_lot == 0:
        return json.dumps({"error": "order_calc_profit a échoué pour le sizing"})

    perte_par_lot = abs(profit_1_lot)
    lots_theoriques = risk_amount / perte_par_lot

    # Normalisation au lot_step du broker
    step = sym.volume_step or 0.01
    lots_normalises = max(sym.volume_min, round(lots_theoriques / step) * step)
    lots_normalises = min(lots_normalises, sym.volume_max)
    lots_normalises = round(lots_normalises, 2)

    risk_reel = lots_normalises * perte_par_lot

    return json.dumps({
        "symbol":         symbol,
        "balance":        round(balance, 2),
        "risk_percent":   risk_percent,
        "risk_amount":    round(risk_amount, 2),
        "perte_par_lot":  round(perte_par_lot, 2),
        "lots":           lots_normalises,
        "lot_min":        sym.volume_min,
        "lot_max":        sym.volume_max,
        "lot_step":       step,
        "risk_reel":      round(risk_reel, 2),
        "currency":       info_compte.currency,
    }, ensure_ascii=False)
