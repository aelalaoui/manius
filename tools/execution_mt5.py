"""
Helpers bas-niveau pour MetaTrader 5 : connexion, résolution de symboles,
envoi d'ordres. Ces fonctions ne sont pas décorées @tool — elles sont
appelées soit depuis les @tool dans compte_mt5.py, soit directement depuis
l'Executeur (nœud déterministe).
"""
from __future__ import annotations

import MetaTrader5 as mt5

from config import (
    MT5_LOGIN, MT5_PASSWORD, MT5_SERVER, MT5_PATH,
    MT5_SYMBOL_SUFFIX, MAGIC_NUMBER, SLIPPAGE_POINTS,
)

_initialized: bool = False


def ensure_mt5_connected() -> None:
    """
    Initialise MT5 si pas déjà fait. Idempotent sur un même processus.
    Lève ValueError avec le code d'erreur MetaTrader si échec.
    """
    global _initialized
    if _initialized:
        return

    kwargs: dict = {}
    if MT5_PATH:
        kwargs["path"] = MT5_PATH
    if MT5_LOGIN:
        kwargs["login"]    = MT5_LOGIN
        kwargs["password"] = MT5_PASSWORD
        kwargs["server"]   = MT5_SERVER

    if not mt5.initialize(**kwargs):
        code, msg = mt5.last_error()
        raise ValueError(f"MT5 initialize échec (code={code}): {msg}")

    # Si login fourni mais connexion non établie, tenter explicitement
    info = mt5.account_info()
    if info is None and MT5_LOGIN:
        if not mt5.login(MT5_LOGIN, password=MT5_PASSWORD, server=MT5_SERVER):
            code, msg = mt5.last_error()
            raise ValueError(f"MT5 login échec (code={code}): {msg}")

    _initialized = True


def shutdown_mt5() -> None:
    """Ferme proprement la connexion MT5 (à appeler en fin de run)."""
    global _initialized
    if _initialized:
        mt5.shutdown()
        _initialized = False


def resolve_symbol(pair_yf: str) -> str:
    """
    Convertit 'EURUSD=X' (yfinance) en symbole MT5 broker ('EURUSD', 'EURUSD.m', …).
    Ajoute MT5_SYMBOL_SUFFIX si configuré.
    Active le symbole dans MarketWatch si nécessaire.
    """
    ensure_mt5_connected()
    base = pair_yf.replace("=X", "")
    candidat = base + MT5_SYMBOL_SUFFIX

    info = mt5.symbol_info(candidat)
    if info is None:
        # Fallback : essayer sans suffixe
        info = mt5.symbol_info(base)
        if info is None:
            raise ValueError(f"Symbole MT5 introuvable pour {pair_yf} (essayé {candidat}, {base})")
        candidat = base

    if not info.visible:
        if not mt5.symbol_select(candidat, True):
            raise ValueError(f"Impossible d'activer {candidat} dans MarketWatch")

    return candidat


def place_market_order(
    symbol: str,
    direction: str,
    lots: float,
    sl: float,
    tp: float,
    comment: str = "",
) -> dict:
    """
    Envoie un ordre marché. direction = 'BUY' ou 'SELL'.
    Retourne {"ticket": int | None, "retcode": int, "message": str, "price": float}.
    """
    ensure_mt5_connected()

    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return {"ticket": None, "retcode": -1,
                "message": f"Pas de tick disponible pour {symbol}", "price": None}

    if direction.upper() == "BUY":
        order_type = mt5.ORDER_TYPE_BUY
        price = tick.ask
    elif direction.upper() == "SELL":
        order_type = mt5.ORDER_TYPE_SELL
        price = tick.bid
    else:
        return {"ticket": None, "retcode": -1,
                "message": f"direction invalide: {direction}", "price": None}

    request = {
        "action":       mt5.TRADE_ACTION_DEAL,
        "symbol":       symbol,
        "volume":       float(lots),
        "type":         order_type,
        "price":        price,
        "sl":           float(sl),
        "tp":           float(tp),
        "deviation":    SLIPPAGE_POINTS,
        "magic":        MAGIC_NUMBER,
        "comment":      comment[:31] if comment else "",
        "type_time":    mt5.ORDER_TIME_GTC,
        "type_filling": mt5.ORDER_FILLING_IOC,
    }

    result = mt5.order_send(request)
    if result is None:
        code, msg = mt5.last_error()
        return {"ticket": None, "retcode": code,
                "message": f"order_send None: {msg}", "price": price}

    ok = result.retcode == mt5.TRADE_RETCODE_DONE
    return {
        "ticket":  result.order if ok else None,
        "retcode": result.retcode,
        "message": result.comment or ("OK" if ok else f"retcode={result.retcode}"),
        "price":   result.price,
    }
