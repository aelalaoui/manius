"""
Agent de Trading Forex — Analyse + Gestion Risque + Exécution MT5

Usage:
    python main.py --pair EURUSD=X                # validation humaine (défaut)
    python main.py --pair EURUSD=X --dry-run      # aucun ordre envoyé sur MT5
    python main.py --pair EURUSD=X --auto-execute # ordre envoyé sans confirmation (danger)
    python main.py --pairs EURUSD=X GBPUSD=X      # multi-paires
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
from config import DEFAULT_PAIR, SIGNALS_DIR, PAIRES_SUPPORTEES, CHECKPOINT_DB
from notifications import notifier_proposition_ordre, attendre_reponse_humaine


# ═════════════════════════════════════════════════════════════════════════════
#  Affichage
# ═════════════════════════════════════════════════════════════════════════════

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


def save_signal(etat: dict, pair: str) -> Path:
    os.makedirs(SIGNALS_DIR, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    clean = pair.replace("=X", "")
    path = Path(SIGNALS_DIR) / f"{clean}_{ts}.json"
    keys = [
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
    payload = {"pair": pair, "timestamp": datetime.now(timezone.utc).isoformat()}
    payload.update({k: etat.get(k) for k in keys})
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    return path


# ═════════════════════════════════════════════════════════════════════════════
#  Exécution du graph
# ═════════════════════════════════════════════════════════════════════════════

def run_sans_validation(pair: str, verbose: bool) -> dict:
    """Sans checkpointer — le graph s'exécute d'un trait (utile pour --dry-run / --auto-execute)."""
    app = build_graph(checkpointer=None)
    if verbose:
        _export_graph(app)
    return app.invoke({"pair": pair, "messages": []})


def run_avec_validation(pair: str, verbose: bool) -> dict:
    """Avec checkpointer SQLite + interrupt avant Executeur."""
    thread_id = f"{pair}_{uuid.uuid4().hex[:8]}"
    config = {"configurable": {"thread_id": thread_id}}

    with SqliteSaver.from_conn_string(CHECKPOINT_DB) as checkpointer:
        app = build_graph(checkpointer=checkpointer)
        if verbose:
            _export_graph(app)

        # 1. Exécution jusqu'à l'interrupt (avant Executeur)
        for _ in app.stream({"pair": pair, "messages": []}, config):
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

    parser.add_argument("--dry-run",       action="store_true", help="Aucun ordre MT5 envoyé (simulation).")
    parser.add_argument("--auto-execute",  action="store_true", help="Pas de validation humaine (DANGER).")
    parser.add_argument("--verbose",       action="store_true", help="Exporter graph.png")
    parser.add_argument("--no-save",       action="store_true", help="Ne pas sauvegarder le signal")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    if args.list_pairs:
        print("Paires supportées :")
        for p in PAIRES_SUPPORTEES:
            print(f"  {p}")
        return

    # Propager --dry-run via env pour que l'Executeur le lise
    if args.dry_run:
        os.environ["DRY_RUN"] = "1"

    pairs = args.pairs if args.pairs else [args.pair]

    for pair in pairs:
        print(f"\n=== Analyse : {pair} ===")
        try:
            if args.dry_run or args.auto_execute:
                etat = run_sans_validation(pair, verbose=args.verbose)
            else:
                etat = run_avec_validation(pair, verbose=args.verbose)

            print_resume_execution(etat)

            if not args.no_save:
                path = save_signal(etat, pair)
                print(f"Signal + exécution sauvegardés → {path}")

        except Exception as e:
            print(f"[ERREUR] {pair} : {e}")
            import traceback
            traceback.print_exc()


if __name__ == "__main__":
    main()
