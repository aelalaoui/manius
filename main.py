"""
Agent d'Analyse Technique Forex

Usage:
    python main.py                              # EURUSD=X par défaut
    python main.py --pair GBPJPY=X
    python main.py --pairs EURUSD=X GBPUSD=X USDJPY=X
    python main.py --pair EURUSD=X --verbose    # exporte graph.png
    python main.py --list-pairs
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

# Force UTF-8 on Windows console
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv

load_dotenv()

from graph import build_graph
from config import DEFAULT_PAIR, SIGNALS_DIR, PAIRES_SUPPORTEES


def _pip_str(price: float, val: float) -> str:
    pip = 0.01 if price > 50 else 0.0001
    pips = abs(val - price) / pip
    direction = "+" if val > price else "-"
    return f"{direction}{pips:.0f}p"


def print_signal(result: dict, pair: str) -> None:
    clean = pair.replace("=X", "")
    signal    = result.get("final_signal", "NO_SIGNAL")
    conf      = result.get("confidence", "?")
    entry     = result.get("entry_price", 0)
    sl        = result.get("stop_loss", 0)
    tp1       = result.get("take_profit_1", 0)
    tp2       = result.get("take_profit_2")
    trailing  = result.get("trailing_stop_pips")
    rr1       = result.get("risk_reward_1", 0)
    rr2       = result.get("risk_reward_2")
    reasoning = result.get("reasoning", "")

    color = {"BUY": "\033[92m", "SELL": "\033[91m", "NO_SIGNAL": "\033[93m"}.get(signal, "")
    reset = "\033[0m"
    bold  = "\033[1m"

    width = 54
    line  = "═" * width

    print(f"\n╔{line}╗")
    print(f"║{bold}  SIGNAL FOREX — {clean:<10} {color}{signal}{reset}{bold} ({conf}){reset}".ljust(width + 20) + "║")
    print(f"╠{line}╣")
    if signal != "NO_SIGNAL":
        print(f"║  Entrée      : {entry:<10.5f}".ljust(width + 2) + "║")
        print(f"║  Stop Loss   : {sl:<10.5f}  ({_pip_str(entry, sl)})".ljust(width + 2) + "║")
        print(f"║  Take Profit 1: {tp1:<10.5f} ({_pip_str(entry, tp1)})  R:R {rr1}".ljust(width + 2) + "║")
        if tp2:
            print(f"║  Take Profit 2: {tp2:<10.5f} ({_pip_str(entry, tp2)})  R:R {rr2}".ljust(width + 2) + "║")
        if trailing:
            print(f"║  Trailing Stop: {trailing} pips (activer au TP1)".ljust(width + 2) + "║")
        print(f"╠{line}╣")
    print(f"║  Analyse :".ljust(width + 2) + "║")
    # Wrap reasoning at ~50 chars
    words = reasoning.split()
    line_buf = "  "
    for word in words:
        if len(line_buf) + len(word) + 1 > width - 2:
            print(f"║  {line_buf.strip()}".ljust(width + 2) + "║")
            line_buf = "  " + word + " "
        else:
            line_buf += word + " "
    if line_buf.strip():
        print(f"║  {line_buf.strip()}".ljust(width + 2) + "║")
    print(f"╚{line}╝\n")


def save_signal(result: dict, pair: str) -> Path:
    os.makedirs(SIGNALS_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    clean = pair.replace("=X", "")
    path = Path(SIGNALS_DIR) / f"{clean}_{ts}.json"
    payload = {
        "pair":      pair,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        **{k: result.get(k) for k in [
            "final_signal", "confidence", "entry_price",
            "stop_loss", "take_profit_1", "take_profit_2",
            "trailing_stop_pips", "risk_reward_1", "risk_reward_2",
            "reasoning",
        ]},
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return path


def run_analysis(pair: str, verbose: bool = False) -> dict:
    app = build_graph()
    if verbose:
        try:
            png = app.get_graph().draw_mermaid_png()
            with open("graph.png", "wb") as f:
                f.write(png)
            print("graph.png exporté.")
        except Exception as e:
            print(f"[WARN] Impossible d'exporter graph.png : {e}")

    result = app.invoke({"pair": pair, "messages": []})
    return result


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Agent d'Analyse Technique Forex")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pair",        default=DEFAULT_PAIR, help="Paire forex (ex: EURUSD=X)")
    group.add_argument("--pairs",       nargs="+",            help="Plusieurs paires à analyser")
    group.add_argument("--list-pairs",  action="store_true",  help="Lister les paires supportées")
    parser.add_argument("--verbose",    action="store_true",  help="Exporter graph.png")
    parser.add_argument("--no-save",    action="store_true",  help="Ne pas sauvegarder le signal")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()

    if args.list_pairs:
        print("Paires supportées :")
        for p in PAIRES_SUPPORTEES:
            print(f"  {p}")
        sys.exit(0)

    pairs = args.pairs if args.pairs else [args.pair]

    for pair in pairs:
        print(f"\nAnalyse en cours : {pair} ...")
        try:
            result = run_analysis(pair, verbose=args.verbose)
            print_signal(result, pair)
            if not args.no_save:
                path = save_signal(result, pair)
                print(f"Signal sauvegardé → {path}")
        except Exception as e:
            print(f"[ERREUR] {pair} : {e}")
