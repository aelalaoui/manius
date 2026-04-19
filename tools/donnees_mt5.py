"""
Outils @tool qui récupèrent les bougies forex depuis MT5 (live ou historique)
et produisent LE MÊME SCHÉMA JSON que les outils yfinance (tools/donnees_marche.py).

Usage :
- Live  : laisser _DATE_CIBLE à None (par défaut) → utilise datetime.now(UTC).
- Backtest : appeler set_date_cible("2026-03-15T10:00:00") avant d'invoquer
            le graph pour geler la date de référence.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

import MetaTrader5 as mt5
import pandas as pd
from langchain_core.tools import tool

from tools.indicateurs import (
    compute_ema, compute_rsi, compute_macd, compute_atr,
    compute_adx, compute_bollinger, compute_stoch_rsi,
    compute_stochastic, compute_vwap, compute_pivots,
)
from tools.execution_mt5 import ensure_mt5_connected, resolve_symbol
from config import (
    ATR_PERIOD, RSI_PERIOD, MACD_FAST, MACD_SLOW, MACD_SIGNAL_P,
    BB_PERIOD, BB_STD, ADX_PERIOD,
)

# ── Injection de la date cible ───────────────────────────────────────────────
_DATE_CIBLE: Optional[datetime] = None


def set_date_cible(iso: Optional[str]) -> None:
    """Fixer la date de référence pour tous les fetches. None = live (now)."""
    global _DATE_CIBLE
    if iso is None:
        _DATE_CIBLE = None
        return
    d = datetime.fromisoformat(iso)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    _DATE_CIBLE = d


def get_date_cible() -> Optional[datetime]:
    return _DATE_CIBLE


def _date_reference() -> datetime:
    return _DATE_CIBLE or datetime.now(timezone.utc)


# ── Helpers ──────────────────────────────────────────────────────────────────
def _safe(val) -> float | None:
    if val is None:
        return None
    try:
        import math
        v = float(val)
        return None if math.isnan(v) else round(v, 5)
    except Exception:
        return None


def _fetch_historique(pair: str, tf: int, count: int) -> pd.DataFrame:
    """Récupère `count` bougies au timeframe `tf` dont la plus récente <= date cible."""
    ensure_mt5_connected()
    symbol = resolve_symbol(pair)
    rates = mt5.copy_rates_from(symbol, tf, _date_reference(), count)
    if rates is None or len(rates) == 0:
        code, msg = mt5.last_error()
        raise ValueError(f"Pas d'historique pour {symbol} TF={tf} à {_date_reference()} ({code}: {msg})")
    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.set_index("time")
    # Anti-lookahead strict
    df = df[df.index <= _date_reference()]
    df = df.rename(columns={
        "open": "Open", "high": "High", "low": "Low",
        "close": "Close", "tick_volume": "Volume",
    })
    return df[["Open", "High", "Low", "Close", "Volume"]]


# ── @tool fetch 1D ───────────────────────────────────────────────────────────
@tool
def fetch_forex_1d_mt5(pair: str) -> str:
    """
    Récupère 400 bougies journalières via MT5 jusqu'à la date cible (backtest ou live).
    Retourne le MÊME JSON que fetch_forex_1d (yfinance) : prix, EMA21/50/200, ATR14,
    RSI14, ADX14, pivots hebdomadaires, volume_ratio.
    """
    try:
        df = _fetch_historique(pair, mt5.TIMEFRAME_D1, 400)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    close, high, low = df["Close"], df["High"], df["Low"]
    ema21  = compute_ema(close, 21)
    ema50  = compute_ema(close, 50)
    ema200 = compute_ema(close, 200)
    atr    = compute_atr(high, low, close, ATR_PERIOD)
    rsi    = compute_rsi(close, RSI_PERIOD)
    adx    = compute_adx(high, low, close, ADX_PERIOD)

    pivots = compute_pivots(
        float(high.iloc[-6:-1].max()),
        float(low.iloc[-6:-1].min()),
        float(close.iloc[-2]),
    )

    vol_sma20 = df["Volume"].rolling(20).mean()
    vol_total = float(df["Volume"].sum())
    vol_ratio = (_safe(df["Volume"].iloc[-1] / vol_sma20.iloc[-1])
                 if vol_total > 0 and _safe(vol_sma20.iloc[-1]) else None)

    return json.dumps({
        "timeframe":     "1D",
        "volume_note":   "indisponible_forex" if vol_total == 0 else "disponible",
        "pair":          pair,
        "date_reference": _date_reference().isoformat(),
        "current_price": _safe(close.iloc[-1]),
        "ema21":         _safe(ema21.iloc[-1]),
        "ema50":         _safe(ema50.iloc[-1]),
        "ema200":        _safe(ema200.iloc[-1]),
        "atr14":         _safe(atr.iloc[-1]),
        "rsi14":         _safe(rsi.iloc[-1]),
        "adx14":         _safe(adx.iloc[-1]),
        "volume_ratio":  vol_ratio,
        "pivots":        pivots,
        "trend_ema":     (
            "HAUSSIER" if _safe(close.iloc[-1]) > _safe(ema50.iloc[-1]) > _safe(ema200.iloc[-1])
            else "BAISSIER" if _safe(close.iloc[-1]) < _safe(ema50.iloc[-1]) < _safe(ema200.iloc[-1])
            else "NEUTRE"
        ),
    }, ensure_ascii=False)


# ── @tool fetch 4H ───────────────────────────────────────────────────────────
@tool
def fetch_forex_4h_mt5(pair: str) -> str:
    """
    Récupère 200 bougies H4 NATIVES via MT5 (pas de resampling).
    Retourne le MÊME JSON que fetch_forex_4h : EMA20/50, MACD, RSI14, Bollinger, ATR14.
    """
    try:
        df = _fetch_historique(pair, mt5.TIMEFRAME_H4, 200)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    close, high, low = df["Close"], df["High"], df["Low"]
    ema20 = compute_ema(close, 20)
    ema50 = compute_ema(close, 50)
    macd_line, signal_line, histogram = compute_macd(close, MACD_FAST, MACD_SLOW, MACD_SIGNAL_P)
    rsi   = compute_rsi(close, RSI_PERIOD)
    bb_up, bb_mid, bb_low = compute_bollinger(close, BB_PERIOD, BB_STD)
    atr   = compute_atr(high, low, close, ATR_PERIOD)

    vol_total = float(df["Volume"].sum())
    vol_sma20 = df["Volume"].rolling(20).mean()
    vol_ratio = (_safe(df["Volume"].iloc[-1] / vol_sma20.iloc[-1])
                 if vol_total > 0 and _safe(vol_sma20.iloc[-1]) else None)

    bb_width = _safe((bb_up.iloc[-1] - bb_low.iloc[-1]) / bb_mid.iloc[-1]) if _safe(bb_mid.iloc[-1]) else None

    return json.dumps({
        "timeframe":       "4H",
        "pair":            pair,
        "volume_note":     "indisponible_forex" if vol_total == 0 else "disponible",
        "date_reference":  _date_reference().isoformat(),
        "current_price":   _safe(close.iloc[-1]),
        "ema20":           _safe(ema20.iloc[-1]),
        "ema50":           _safe(ema50.iloc[-1]),
        "macd_line":       _safe(macd_line.iloc[-1]),
        "macd_signal":     _safe(signal_line.iloc[-1]),
        "macd_histogram":  _safe(histogram.iloc[-1]),
        "macd_cross":      (
            "HAUSSIER" if _safe(histogram.iloc[-1]) is not None and _safe(histogram.iloc[-1]) > 0
                and _safe(histogram.iloc[-2]) is not None and _safe(histogram.iloc[-2]) <= 0
            else "BAISSIER" if _safe(histogram.iloc[-1]) is not None and _safe(histogram.iloc[-1]) < 0
                and _safe(histogram.iloc[-2]) is not None and _safe(histogram.iloc[-2]) >= 0
            else "NEUTRE"
        ),
        "rsi14":           _safe(rsi.iloc[-1]),
        "bb_upper":        _safe(bb_up.iloc[-1]),
        "bb_mid":          _safe(bb_mid.iloc[-1]),
        "bb_lower":        _safe(bb_low.iloc[-1]),
        "bb_width":        bb_width,
        "atr14":           _safe(atr.iloc[-1]),
        "volume_ratio":    vol_ratio,
    }, ensure_ascii=False)


# ── @tool fetch 1H ───────────────────────────────────────────────────────────
@tool
def fetch_forex_1h_mt5(pair: str) -> str:
    """
    Récupère 200 bougies H1 via MT5. Même JSON que fetch_forex_1h yfinance.
    """
    try:
        df = _fetch_historique(pair, mt5.TIMEFRAME_H1, 200)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    close, high, low = df["Close"], df["High"], df["Low"]
    ema9  = compute_ema(close, 9)
    ema21 = compute_ema(close, 21)
    rsi   = compute_rsi(close, RSI_PERIOD)
    stoch_k, stoch_d = compute_stoch_rsi(close)
    macd_line, signal_line, histogram = compute_macd(close, MACD_FAST, MACD_SLOW, MACD_SIGNAL_P)
    atr   = compute_atr(high, low, close, ATR_PERIOD)

    vol_total = float(df["Volume"].sum())
    vol_sma20 = df["Volume"].rolling(20).mean()
    vol_ratio = (_safe(df["Volume"].iloc[-1] / vol_sma20.iloc[-1])
                 if vol_total > 0 and _safe(vol_sma20.iloc[-1]) else None)

    return json.dumps({
        "timeframe":      "1H",
        "pair":           pair,
        "volume_note":    "indisponible_forex" if vol_total == 0 else "disponible",
        "date_reference": _date_reference().isoformat(),
        "current_price":  _safe(close.iloc[-1]),
        "ema9":           _safe(ema9.iloc[-1]),
        "ema21":          _safe(ema21.iloc[-1]),
        "rsi14":          _safe(rsi.iloc[-1]),
        "stoch_rsi_k":    _safe(stoch_k.iloc[-1]),
        "stoch_rsi_d":    _safe(stoch_d.iloc[-1]),
        "stoch_zone":     (
            "SURVENDU" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) < 20
            else "SURACHETÉ" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) > 80
            else "NEUTRE"
        ),
        "macd_line":      _safe(macd_line.iloc[-1]),
        "macd_signal":    _safe(signal_line.iloc[-1]),
        "macd_histogram": _safe(histogram.iloc[-1]),
        "atr14":          _safe(atr.iloc[-1]),
        "volume_ratio":   vol_ratio,
    }, ensure_ascii=False)


# ── @tool fetch 15M ──────────────────────────────────────────────────────────
@tool
def fetch_forex_15m_mt5(pair: str) -> str:
    """
    Récupère 100 bougies M15 via MT5. Même JSON que fetch_forex_15m yfinance.
    """
    try:
        df = _fetch_historique(pair, mt5.TIMEFRAME_M15, 100)
    except ValueError as e:
        return json.dumps({"error": str(e)})

    close, high, low, volume = df["Close"], df["High"], df["Low"], df["Volume"]
    ema9  = compute_ema(close, 9)
    ema21 = compute_ema(close, 21)
    rsi   = compute_rsi(close, RSI_PERIOD)
    stoch_k, stoch_d = compute_stochastic(high, low, close, k_period=5, k_smooth=3, d_smooth=3)
    atr   = compute_atr(high, low, close, ATR_PERIOD)
    vwap  = compute_vwap(high, low, close, volume)

    vol_total = float(volume.sum())
    price_vs_vwap = None
    if vol_total > 0 and _safe(close.iloc[-1]) and _safe(vwap.iloc[-1]):
        price_vs_vwap = "AU_DESSUS" if close.iloc[-1] > vwap.iloc[-1] else "EN_DESSOUS"

    return json.dumps({
        "timeframe":      "15M",
        "pair":           pair,
        "volume_note":    "indisponible_forex" if vol_total == 0 else "disponible",
        "date_reference": _date_reference().isoformat(),
        "current_price":  _safe(close.iloc[-1]),
        "ema9":           _safe(ema9.iloc[-1]),
        "ema21":          _safe(ema21.iloc[-1]),
        "rsi14":          _safe(rsi.iloc[-1]),
        "stoch_k":        _safe(stoch_k.iloc[-1]),
        "stoch_d":        _safe(stoch_d.iloc[-1]),
        "stoch_zone":     (
            "SURVENDU" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) < 20
            else "SURACHETÉ" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) > 80
            else "NEUTRE"
        ),
        "atr14":          _safe(atr.iloc[-1]),
        "vwap":           _safe(vwap.iloc[-1]),
        "price_vs_vwap":  price_vs_vwap,
    }, ensure_ascii=False)
