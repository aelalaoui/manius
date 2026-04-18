import json
import yfinance as yf
import pandas as pd
from langchain_core.tools import tool

from tools.indicateurs import (
    compute_ema, compute_rsi, compute_macd, compute_atr,
    compute_adx, compute_bollinger, compute_stoch_rsi,
    compute_stochastic, compute_vwap, compute_pivots,
)
from config import (
    ATR_PERIOD, RSI_PERIOD, MACD_FAST, MACD_SLOW, MACD_SIGNAL_P,
    BB_PERIOD, BB_STD, ADX_PERIOD,
)


def _safe(val) -> float:
    """Convert numpy scalar to Python float, NaN → None."""
    if val is None:
        return None
    try:
        import math
        v = float(val)
        return None if math.isnan(v) else round(v, 5)
    except Exception:
        return None


def _fetch(pair: str, interval: str, period: str) -> pd.DataFrame:
    df = yf.download(pair, interval=interval, period=period, progress=False, auto_adjust=True)
    if df.empty:
        raise ValueError(f"Pas de données yfinance pour {pair} ({interval}, {period})")
    df.columns = [c[0] if isinstance(c, tuple) else c for c in df.columns]
    df = df[["Open", "High", "Low", "Close", "Volume"]].dropna()
    return df


@tool
def fetch_forex_1d(pair: str) -> str:
    """
    Récupère les 400 dernières bougies journalières d'une paire forex (ex: 'EURUSD=X').
    Retourne un JSON avec : prix actuel, EMA21/50/200, ATR14, RSI14, ADX14, pivots hebdomadaires.
    """
    df = _fetch(pair, "1d", "2y")
    df = df.tail(400)

    close = df["Close"]
    high  = df["High"]
    low   = df["Low"]

    ema21  = compute_ema(close, 21)
    ema50  = compute_ema(close, 50)
    ema200 = compute_ema(close, 200)
    atr    = compute_atr(high, low, close, ATR_PERIOD)
    rsi    = compute_rsi(close, RSI_PERIOD)
    adx    = compute_adx(high, low, close, ADX_PERIOD)

    # Pivots basés sur la dernière semaine complète
    pivots = compute_pivots(
        float(high.iloc[-6:-1].max()),
        float(low.iloc[-6:-1].min()),
        float(close.iloc[-2]),
    )

    vol_sma20 = df["Volume"].rolling(20).mean()
    vol_total = float(df["Volume"].sum())
    vol_ratio = (_safe(df["Volume"].iloc[-1] / vol_sma20.iloc[-1])
                 if vol_total > 0 and _safe(vol_sma20.iloc[-1]) else None)

    result = {
        "timeframe":     "1D",
        "volume_note":   "indisponible_forex" if vol_total == 0 else "disponible",
        "pair":          pair,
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
    }
    return json.dumps(result, ensure_ascii=False)


@tool
def fetch_forex_4h(pair: str) -> str:
    """
    Récupère les données 4H d'une paire forex en rééchantillonnant les bougies 1H.
    Retourne un JSON avec : EMA20/50, MACD(12,26,9), RSI14, Bollinger Bands(20,2), ATR14, ratio volume.
    """
    df = _fetch(pair, "1h", "60d")

    # Resample 1H → 4H
    df_4h = df.resample("4h", closed="left", label="left").agg({
        "Open": "first", "High": "max", "Low": "min",
        "Close": "last", "Volume": "sum",
    }).dropna()
    df_4h = df_4h.tail(200)

    close = df_4h["Close"]
    high  = df_4h["High"]
    low   = df_4h["Low"]

    ema20 = compute_ema(close, 20)
    ema50 = compute_ema(close, 50)
    macd_line, signal_line, histogram = compute_macd(close, MACD_FAST, MACD_SLOW, MACD_SIGNAL_P)
    rsi   = compute_rsi(close, RSI_PERIOD)
    bb_up, bb_mid, bb_low = compute_bollinger(close, BB_PERIOD, BB_STD)
    atr   = compute_atr(high, low, close, ATR_PERIOD)

    vol_total = float(df_4h["Volume"].sum())
    vol_sma20 = df_4h["Volume"].rolling(20).mean()
    vol_ratio = (_safe(df_4h["Volume"].iloc[-1] / vol_sma20.iloc[-1])
                 if vol_total > 0 and _safe(vol_sma20.iloc[-1]) else None)

    bb_width = _safe((bb_up.iloc[-1] - bb_low.iloc[-1]) / bb_mid.iloc[-1]) if _safe(bb_mid.iloc[-1]) else None

    result = {
        "timeframe":       "4H",
        "pair":            pair,
        "volume_note":     "indisponible_forex" if vol_total == 0 else "disponible",
        "current_price":   _safe(close.iloc[-1]),
        "ema20":           _safe(ema20.iloc[-1]),
        "ema50":           _safe(ema50.iloc[-1]),
        "macd_line":       _safe(macd_line.iloc[-1]),
        "macd_signal":     _safe(signal_line.iloc[-1]),
        "macd_histogram":  _safe(histogram.iloc[-1]),
        "macd_cross":      (
            "HAUSSIER" if _safe(histogram.iloc[-1]) > 0 and _safe(histogram.iloc[-2]) <= 0
            else "BAISSIER" if _safe(histogram.iloc[-1]) < 0 and _safe(histogram.iloc[-2]) >= 0
            else "NEUTRE"
        ),
        "rsi14":           _safe(rsi.iloc[-1]),
        "bb_upper":        _safe(bb_up.iloc[-1]),
        "bb_mid":          _safe(bb_mid.iloc[-1]),
        "bb_lower":        _safe(bb_low.iloc[-1]),
        "bb_width":        bb_width,
        "atr14":           _safe(atr.iloc[-1]),
        "volume_ratio":    vol_ratio,
    }
    return json.dumps(result, ensure_ascii=False)


@tool
def fetch_forex_1h(pair: str) -> str:
    """
    Récupère les 200 dernières bougies 1H d'une paire forex.
    Retourne un JSON avec : EMA9/21, RSI14, StochRSI(14,3,3), MACD(12,26,9), ATR14, ratio volume.
    """
    df = _fetch(pair, "1h", "30d")
    df = df.tail(200)

    close = df["Close"]
    high  = df["High"]
    low   = df["Low"]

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

    result = {
        "timeframe":      "1H",
        "volume_note":    "indisponible_forex" if vol_total == 0 else "disponible",
        "pair":           pair,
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
    }
    return json.dumps(result, ensure_ascii=False)


@tool
def fetch_forex_15m(pair: str) -> str:
    """
    Récupère les 100 dernières bougies 15M d'une paire forex.
    Retourne un JSON avec : EMA9/21, RSI14, Stochastique(5,3,3), ATR14, VWAP session.
    """
    df = _fetch(pair, "15m", "5d")
    df = df.tail(100)

    close  = df["Close"]
    high   = df["High"]
    low    = df["Low"]
    volume = df["Volume"]

    ema9   = compute_ema(close, 9)
    ema21  = compute_ema(close, 21)
    rsi    = compute_rsi(close, RSI_PERIOD)
    stoch_k, stoch_d = compute_stochastic(high, low, close, k_period=5, k_smooth=3, d_smooth=3)
    atr    = compute_atr(high, low, close, ATR_PERIOD)
    vwap   = compute_vwap(high, low, close, volume)

    vol_total = float(volume.sum())
    price_vs_vwap = None
    if vol_total > 0 and _safe(close.iloc[-1]) and _safe(vwap.iloc[-1]):
        price_vs_vwap = "AU_DESSUS" if close.iloc[-1] > vwap.iloc[-1] else "EN_DESSOUS"

    result = {
        "timeframe":     "15M",
        "volume_note":   "indisponible_forex" if vol_total == 0 else "disponible",
        "pair":          pair,
        "current_price": _safe(close.iloc[-1]),
        "ema9":          _safe(ema9.iloc[-1]),
        "ema21":         _safe(ema21.iloc[-1]),
        "rsi14":         _safe(rsi.iloc[-1]),
        "stoch_k":       _safe(stoch_k.iloc[-1]),
        "stoch_d":       _safe(stoch_d.iloc[-1]),
        "stoch_zone":    (
            "SURVENDU" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) < 20
            else "SURACHETÉ" if _safe(stoch_k.iloc[-1]) is not None and _safe(stoch_k.iloc[-1]) > 80
            else "NEUTRE"
        ),
        "atr14":         _safe(atr.iloc[-1]),
        "vwap":          _safe(vwap.iloc[-1]),
        "price_vs_vwap": price_vs_vwap,
    }
    return json.dumps(result, ensure_ascii=False)
