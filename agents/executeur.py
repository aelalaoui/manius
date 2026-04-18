"""
Executeur : nœud déterministe (pas de LLM) qui place l'ordre sur MT5
à partir du state validé par le Gestionnaire.
"""
import os

from state import ForexAnalysisState
from tools.execution_mt5 import place_market_order, resolve_symbol


def noeud_executeur(etat: ForexAnalysisState) -> dict:
    signal   = etat.get("final_signal", "NO_SIGNAL")
    approved = etat.get("sizing_approved", False)

    # ── Court-circuits ────────────────────────────────────────────────────────
    if signal == "NO_SIGNAL":
        return {
            "order_ticket":      None,
            "execution_status":  "SKIPPED",
            "execution_message": "Aucun signal valide.",
        }
    if not approved:
        return {
            "order_ticket":      None,
            "execution_status":  "SKIPPED",
            "execution_message": f"Sizing refusé : {etat.get('sizing_reasoning', '')}",
        }

    lots = float(etat.get("position_size_lots") or 0)
    if lots <= 0:
        return {
            "order_ticket":      None,
            "execution_status":  "SKIPPED",
            "execution_message": f"Taille de position invalide (lots={lots}).",
        }

    # ── Mode dry-run via env ──────────────────────────────────────────────────
    if os.getenv("DRY_RUN") == "1":
        return {
            "order_ticket":      None,
            "execution_status":  "DRY_RUN",
            "execution_message": (
                f"Simulation: {signal} {lots} lots {etat['pair']} @ {etat['entry_price']} "
                f"SL={etat['stop_loss']} TP={etat['take_profit_1']}"
            ),
        }

    # ── Envoi réel ────────────────────────────────────────────────────────────
    try:
        symbol = resolve_symbol(etat["pair"])
    except Exception as e:
        return {
            "order_ticket":      None,
            "execution_status":  "REJECTED",
            "execution_message": f"Symbole non résolu: {e}",
        }

    result = place_market_order(
        symbol=symbol,
        direction=signal,
        lots=lots,
        sl=float(etat["stop_loss"]),
        tp=float(etat["take_profit_1"]),
        comment=f"Agent-{etat.get('confidence', 'LOW')}",
    )

    status = "FILLED" if result.get("ticket") else "REJECTED"
    return {
        "order_ticket":      result.get("ticket"),
        "execution_status":  status,
        "execution_message": (
            f"retcode={result.get('retcode')} price={result.get('price')} "
            f"msg={result.get('message')}"
        ),
    }
