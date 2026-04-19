"""
Agent de Trading Forex — Analyse + Gestion Risque + Exécution MT5

Usage LIVE:
    python main.py --pair EURUSD=X                # validation humaine (défaut)
    python main.py --pair EURUSD=X --dry-run      # aucun ordre envoyé sur MT5
    python main.py --pair EURUSD=X --auto-execute # ordre envoyé sans confirmation (danger)
    python main.py --pairs EURUSD=X GBPUSD=X      # multi-paires

Usage BACKTEST:
    python main.py --backtest --date "2026-03-15 10:00" --pair EURUSD=X
    # Utilise les données MT5 historiques jusqu'à la date. DRY_RUN forcé.

Autres:
    python main.py --list-pairs
    python main.py --pair EURUSD=X --verbose      # exporte graph.png
"""

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Force UTF-8 on Windows console
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv()

from langgraph.checkpoint.sqlite import SqliteSaver

from graph import build_graph
from config import DEFAULT_PAIR, SIGNALS_DIR, BACKTESTS_DIR, PAIRES_SUPPORTEES, CHECKPOINT_DB
from notifications import notifier_proposition_ordre, attendre_reponse_humaine
from tools import set_date_cible


# ═════════════════════════════════════════════════════════════════════════════
#  Affichage
# ═════════════════════════════════════════════════════════════════════════════

def _completer_execution(etat: dict) -> dict:
    """Si le graph s'est terminé avant l'Executeur (NO_SIGNAL ou sizing refusé),
    execution_status reste à None. On le remplit explicitement pour l'affichage
    et la sauvegarde."""
    if etat.get("execution_status"):
        return etat
    if etat.get("final_signal") == "NO_SIGNAL":
        etat["execution_status"]  = "SKIPPED"
        etat["execution_message"] = "Pas de signal valide (Analyste)."
    elif etat.get("sizing_approved") is False:
        etat["execution_status"]  = "SKIPPED"
        etat["execution_message"] = f"Sizing refusé : {etat.get('sizing_reasoning', '')}"
    else:
        etat["execution_status"]  = "UNKNOWN"
        etat["execution_message"] = "Le graph s'est terminé sans atteindre l'Executeur."
    return etat


def print_resume_execution(etat: dict) -> None:
    signal = etat.get("final_signal", "?")
    conf   = etat.get("confidence", "?")
    print(f"\n[SIGNAL]    {signal} ({conf})  entry={etat.get('entry_price')}  "
          f"SL={etat.get('stop_loss')}  TP1={etat.get('take_profit_1')}")
    if etat.get("reasoning"):
        print(f"            {etat['reasoning']}")

    approved = etat.get("sizing_approved")
    if approved is not None:
        print(f"\n[SIZING]    approuvé={approved}  lots={etat.get('position_size_lots')}  "
              f"risque={etat.get('risk_amount')} {etat.get('account_currency','')} "
              f"({etat.get('risk_percent')}%)")
        if etat.get("sizing_reasoning"):
            print(f"            {etat['sizing_reasoning']}")

    statut  = etat.get("execution_status", "?")
    ticket  = etat.get("order_ticket")
    message = etat.get("execution_message", "")

    couleur = {
        "FILLED":   "\033[92m",
        "REJECTED": "\033[91m",
        "SKIPPED":  "\033[93m",
        "DRY_RUN":  "\033[94m",
    }.get(statut, "")
    reset = "\033[0m"

    print(f"\n{couleur}[EXECUTION] statut={statut}{reset}  ticket={ticket}")
    if message:
        print(f"            {message}")
    print()


def save_signal(etat: dict, pair: str, mode: str = "live") -> Path:
    """Sauvegarde le signal + sizing + exécution. Dossier différent selon le mode."""
    base_dir = BACKTESTS_DIR if mode == "backtest" else SIGNALS_DIR
    os.makedirs(base_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    clean = pair.replace("=X", "")

    if mode == "backtest" and etat.get("date_backtest"):
        # ex: backtests/EURUSD_bt20260315T1000_run20260418T153000.json
        bt = etat["date_backtest"].replace(":", "").replace("-", "").replace(" ", "T")[:15]
        fname = f"{clean}_bt{bt}_run{ts}.json"
    else:
        fname = f"{clean}_{ts}.json"
    path = Path(base_dir) / fname

    keys = [
        "date_backtest",
        "final_signal", "confidence", "entry_price",
        "stop_loss", "take_profit_1", "take_profit_2",
        "trailing_stop_pips", "risk_reward_1", "risk_reward_2",
        "reasoning",
        "sizing_approved", "position_size_lots", "risk_amount", "risk_percent",
        "account_balance", "account_equity", "account_currency",
        "open_positions_count", "monthly_pnl_pct", "current_drawdown_pct",
        "sizing_reasoning",
        "order_ticket", "execution_status", "execution_message",
    ]
    payload = {"pair": pair, "mode": mode, "timestamp": datetime.now(timezone.utc).isoformat()}
    payload.update({k: etat.get(k) for k in keys})
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return path


# ═════════════════════════════════════════════════════════════════════════════
#  Exécution du graph
# ═════════════════════════════════════════════════════════════════════════════

def run_sans_validation(pair: str, verbose: bool, mode: str = "live",
                         date_backtest: str | None = None) -> dict:
    """Sans checkpointer — le graph s'exécute d'un trait (dry-run / auto-execute / backtest)."""
    app = build_graph(checkpointer=None, mode=mode)
    if verbose:
        _export_graph(app)
    return app.invoke({
        "pair": pair,
        "messages": [],
        "date_backtest": date_backtest,
    })


def run_avec_validation(pair: str, verbose: bool, mode: str = "live",
                         date_backtest: str | None = None) -> dict:
    """Avec checkpointer SQLite + interrupt avant Executeur."""
    thread_id = f"{pair}_{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}

    with SqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer:
        app = build_graph(checkpointer=checkpointer, mode=mode)
        if verbose:
            _export_graph(app)

        # 1. Exécution jusqu'à l'interrupt (avant Executeur)
        initial_state = {"pair": pair, "messages": [], "date_backtest": date_backtest}
        for _ in app.stream(initial_state, config):
            pass

        etat = app.get_state(config).values

        # 2. Si on n'est pas arrivé à l'interrupt, c'est que le graph s'est
        #    terminé plus tôt (NO_SIGNAL ou sizing refusé).
        if not app.get_state(config).next:
            return etat

        # 3. Notification humaine (stdin pour l'instant, Telegram plus tard)
        notifier_proposition_ordre(etat)
        accepte = attendre_reponse_humaine()

        if not accepte:
            # L'humain refuse : sizing_approved reste vrai (décision du Gestionnaire
            # intacte), mais on passe l'Executeur via un statut SKIPPED explicite.
            app.update_state(config, {
                "execution_status":  "SKIPPED",
                "execution_message": "Annulé par l'utilisateur.",
            })
            return app.get_state(config).values

        # 4. Reprise du graph → Executeur
        for _ in app.stream(None, config):
            pass
        return app.get_state(config).values


def _export_graph(app) -> None:
    try:
        png = app.get_graph().draw_mermaid_png()
        with open("graph.png", "wb") as f:
            f.write(png)
        print("graph.png exporté.")
    except Exception as e:
        print(f"[WARN] Impossible d'exporter graph.png : {e}")


# ═════════════════════════════════════════════════════════════════════════════
#  CLI
# ═════════════════════════════════════════════════════════════════════════════

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Agent de Trading Forex (analyse + sizing + exécution MT5)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--pair",       default=DEFAULT_PAIR, help="Paire forex (ex: EURUSD=X)")
    group.add_argument("--pairs",      nargs="+",            help="Plusieurs paires à traiter")
    group.add_argument("--list-pairs", action="store_true",  help="Lister les paires supportées")

    parser.add_argument("--backtest", action="store_true",
                        help="Mode backtest : utilise MT5 historique au lieu de yfinance. Requiert --date.")
    parser.add_argument("--date", default=None,
                        help="Date cible pour le backtest (format 'YYYY-MM-DD HH:MM' UTC).")

    parser.add_argument("--dry-run",       action="store_true", help="Aucun ordre MT5 envoyé (simulation).")
    parser.add_argument("--auto-execute",  action="store_true", help="Pas de validation humaine (DANGER).")
    parser.add_argument("--verbose",       action="store_true", help="Exporter graph.png")
    parser.add_argument("--no-save",       action="store_true", help="Ne pas sauvegarder le signal")

    args = parser.parse_args()

    # Validation croisée backtest/date
    if args.backtest and not args.date:
        parser.error("--backtest requiert --date 'YYYY-MM-DD HH:MM'")
    if args.date and not args.backtest:
        parser.error("--date ne peut être utilisé qu'avec --backtest")

    return args


def _parse_date_backtest(s: str) -> str:
    """Convertit 'YYYY-MM-DD HH:MM' (UTC) en ISO 8601."""
    try:
        dt = datetime.strptime(s.strip(), "%Y-%m-%d %H:%M")
        return dt.replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        # Autoriser aussi le format ISO complet
        return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).isoformat()


def main() -> None:
    args = parse_args()

    if args.list_pairs:
        print("Paires supportées :")
        for p in PAIRES_SUPPORTEES:
            print(f"  {p}")
        return

    # ── Config mode backtest ou live ─────────────────────────────────────────
    mode = "backtest" if args.backtest else "live"
    date_backtest_iso = None

    if mode == "backtest":
        date_backtest_iso = _parse_date_backtest(args.date)
        set_date_cible(date_backtest_iso)
        os.environ["DRY_RUN"] = "1"   # backtest = jamais d'ordre réel
        print(f"Mode BACKTEST — date cible: {date_backtest_iso} (DRY_RUN forcé)")
    else:
        set_date_cible(None)
        if args.dry_run:
            os.environ["DRY_RUN"] = "1"

    pairs = args.pairs if args.pairs else [args.pair]

    for pair in pairs:
        print(f"\n=== {'Backtest' if mode == 'backtest' else 'Analyse'} : {pair} ===")
        try:
            # Validation humaine désactivée en backtest (DRY_RUN → pas d'ordre → pas besoin)
            if mode == "backtest" or args.dry_run or args.auto_execute:
                etat = run_sans_validation(pair, verbose=args.verbose, mode=mode,
                                           date_backtest=date_backtest_iso)
            else:
                etat = run_avec_validation(pair, verbose=args.verbose, mode=mode,
                                           date_backtest=date_backtest_iso)

            etat = _completer_execution(etat)
            print_resume_execution(etat)

            if not args.no_save:
                path = save_signal(etat, pair, mode=mode)
                print(f"Signal + exécution sauvegardés → {path}")

        except Exception as e:
            print(f"[ERREUR] {pair} : {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
