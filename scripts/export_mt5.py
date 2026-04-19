"""
Export de données historiques MT5 vers CSV.

Fonctionne pour n'importe quel symbole disponible chez le broker :
forex (EURUSD), indices (US500, USTEC, DE40…), actions, commodités.

Usage:
    # Par range de dates
    python -X utf8 scripts/export_mt5.py --symbol US500 --timeframe H1 \
        --from "2026-01-01" --to "2026-04-18"

    # Par nombre de bougies se terminant à une date
    python -X utf8 scripts/export_mt5.py --symbol EURUSD --timeframe D1 \
        --count 500 --to "2026-04-18"

    # Lister les indices dispo chez ton broker
    python -X utf8 scripts/export_mt5.py --list-indices

    # Lister tous les symboles chez le broker (grep possible)
    python -X utf8 scripts/export_mt5.py --list-symbols
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Permettre l'import de `config` quand lancé depuis la racine du projet
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
load_dotenv()

import MetaTrader5 as mt5
import pandas as pd

from tools.execution_mt5 import ensure_mt5_connected, resolve_symbol

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "historique"

TIMEFRAMES = {
    "M1":  mt5.TIMEFRAME_M1,
    "M5":  mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1":  mt5.TIMEFRAME_H1,
    "H4":  mt5.TIMEFRAME_H4,
    "D1":  mt5.TIMEFRAME_D1,
    "W1":  mt5.TIMEFRAME_W1,
    "MN1": mt5.TIMEFRAME_MN1,
}


def _parse_date(s: str) -> datetime:
    """'YYYY-MM-DD' ou 'YYYY-MM-DD HH:MM' (UTC)."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s.strip(), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError(f"Date invalide: {s!r}. Attendu: 'YYYY-MM-DD' ou 'YYYY-MM-DD HH:MM'")


def _resolve(symbol_arg: str) -> str:
    """Tente resolve_symbol (utile pour forex), sinon vérifie brut."""
    try:
        return resolve_symbol(symbol_arg)
    except ValueError:
        ensure_mt5_connected()
        info = mt5.symbol_info(symbol_arg)
        if info is None:
            raise ValueError(f"Symbole {symbol_arg} introuvable chez le broker.")
        if not info.visible:
            mt5.symbol_select(symbol_arg, True)
        return symbol_arg


def lister_indices() -> None:
    """Affiche les indices connus + ceux détectés chez le broker."""
    ensure_mt5_connected()
    candidats = [
        "US500", "USTEC", "NAS100", "SPX500", "SP500", "SP500m",
        "DE40", "DE30", "GER30", "GDAXIm",
        "UK100", "FR40", "FRA40", "FCHI40",
        "JP225", "JPN225", "NI225",
        "HK50", "HSI50",
        "AUS200", "ASX200",
        "EUSTX50", "STOX50",
        "ESP35", "SPN35",
    ]
    print("=== Indices détectés chez ton broker ===")
    for s in candidats:
        info = mt5.symbol_info(s)
        if info:
            print(f"  {s:10} — {info.description}")
    print("\n(Utilise --list-symbols pour voir la liste complète puis grep.)")


def lister_symboles() -> None:
    """Liste tous les symboles chez le broker (vers stdout, à piper dans un grep)."""
    ensure_mt5_connected()
    for s in mt5.symbols_get():
        print(f"{s.name}\t{s.description or ''}\t{s.path or ''}")


def export_csv(symbol: str, timeframe: str, date_from: datetime | None,
               date_to: datetime, count: int | None) -> Path:
    ensure_mt5_connected()
    sym = _resolve(symbol)
    tf = TIMEFRAMES[timeframe]

    if count is not None:
        rates = mt5.copy_rates_from(sym, tf, date_to, count)
        periode_str = f"{count}candles_to{date_to.strftime('%Y%m%d')}"
    else:
        if date_from is None:
            raise ValueError("--from requis si --count n'est pas utilisé")
        rates = mt5.copy_rates_range(sym, tf, date_from, date_to)
        periode_str = f"{date_from.strftime('%Y%m%d')}_to_{date_to.strftime('%Y%m%d')}"

    if rates is None or len(rates) == 0:
        code, msg = mt5.last_error()
        raise RuntimeError(f"Pas de données pour {sym} {timeframe}: code={code} msg={msg}")

    df = pd.DataFrame(rates)
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.rename(columns={
        "open": "Open", "high": "High", "low": "Low", "close": "Close",
        "tick_volume": "Volume", "spread": "Spread", "real_volume": "RealVolume",
    })

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{sym}_{timeframe}_{periode_str}.csv"
    path = DATA_DIR / filename
    df.to_csv(path, index=False)

    print(f"OK  {len(df):>6} bougies écrites → {path}")
    print(f"    plage: {df['time'].min()} → {df['time'].max()}")
    return path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export données historiques MT5 (forex, indices, actions) en CSV",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--symbol", help="Symbole MT5 (ex: US500, EURUSD, DE40)")
    parser.add_argument("--timeframe", choices=list(TIMEFRAMES.keys()),
                        default="H1", help="Timeframe (défaut: H1)")
    parser.add_argument("--from", dest="date_from", help="Date début (YYYY-MM-DD ou YYYY-MM-DD HH:MM) UTC")
    parser.add_argument("--to",   dest="date_to",
                        default=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
                        help="Date fin UTC (défaut: aujourd'hui)")
    parser.add_argument("--count", type=int, help="Nb bougies (alternative à --from)")
    parser.add_argument("--list-indices", action="store_true",
                        help="Lister les indices disponibles chez ton broker")
    parser.add_argument("--list-symbols", action="store_true",
                        help="Lister TOUS les symboles chez ton broker (stdout)")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.list_indices:
        lister_indices()
        return
    if args.list_symbols:
        lister_symboles()
        return

    if not args.symbol:
        print("ERREUR: --symbol requis (sauf pour --list-*).", file=sys.stderr)
        sys.exit(2)

    date_to = _parse_date(args.date_to)
    date_from = _parse_date(args.date_from) if args.date_from else None

    export_csv(
        symbol=args.symbol,
        timeframe=args.timeframe,
        date_from=date_from,
        date_to=date_to,
        count=args.count,
    )


if __name__ == "__main__":
    main()
