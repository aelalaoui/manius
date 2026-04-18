"""
Notifications de proposition d'ordre au trader humain.

ÉTAT ACTUEL : stub qui affiche en console et attend l'input stdin.
ÉTAT CIBLE : bot Telegram (python-telegram-bot) qui envoie un message avec
boutons inline Oui/Non au chat configuré dans .env (TELEGRAM_BOT_TOKEN,
TELEGRAM_CHAT_ID) et attend la réponse via polling du callback_query.

Quand Telegram sera branché, SEUL ce fichier devra changer — aucun
autre fichier ne dépend du mécanisme de notification.
"""
from __future__ import annotations


def _pip_str(price: float, val: float) -> str:
    pip = 0.01 if price > 50 else 0.0001
    pips = abs(val - price) / pip
    signe = "+" if val > price else "-"
    return f"{signe}{pips:.0f}p"


def formater_proposition(etat: dict) -> str:
    """Construit le message de proposition d'ordre (lisible humain ou Telegram)."""
    clean = etat.get("pair", "?").replace("=X", "")
    signal = etat.get("final_signal", "?")
    entry  = etat.get("entry_price", 0)
    sl     = etat.get("stop_loss", 0)
    tp1    = etat.get("take_profit_1", 0)
    tp2    = etat.get("take_profit_2")

    lignes = [
        "",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"  PROPOSITION D'ORDRE  {clean}  {signal}  [{etat.get('confidence', '?')}]",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        f"  Taille       : {etat.get('position_size_lots', 0):.2f} lots",
        f"  Risque       : {etat.get('risk_amount', 0):.2f} {etat.get('account_currency', '')} "
        f"({etat.get('risk_percent', 0):.2f}% du compte)",
        f"  Balance      : {etat.get('account_balance', 0):.2f} {etat.get('account_currency', '')} "
        f"| Equity: {etat.get('account_equity', 0):.2f}",
        f"  P&L mois     : {etat.get('monthly_pnl_pct', 0):+.2f}%   "
        f"Drawdown: {etat.get('current_drawdown_pct', 0):.2f}%",
        f"  Positions    : {etat.get('open_positions_count', 0)} ouverte(s)",
        "",
        f"  Entrée       : {entry:.5f}",
        f"  Stop Loss    : {sl:.5f}  ({_pip_str(entry, sl)})",
        f"  Take Profit 1: {tp1:.5f}  ({_pip_str(entry, tp1)})  R:R {etat.get('risk_reward_1', 0)}",
    ]
    if tp2:
        lignes.append(
            f"  Take Profit 2: {tp2:.5f}  ({_pip_str(entry, tp2)})  R:R {etat.get('risk_reward_2', 0)}"
        )
    lignes += [
        "",
        f"  Raison sizing: {etat.get('sizing_reasoning', '')}",
        f"  Analyse TA   : {etat.get('reasoning', '')}",
        "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━",
        "",
    ]
    return "\n".join(lignes)


def notifier_proposition_ordre(etat: dict) -> None:
    """
    Envoie le résumé de l'ordre proposé au canal de validation.
    TODO: remplacer par un envoi Telegram (python-telegram-bot) avec boutons
    inline [Oui] [Non] au chat_id configuré via .env (TELEGRAM_*).
    """
    print(formater_proposition(etat))


def attendre_reponse_humaine(timeout_s: int = 300) -> bool:
    """
    Retourne True si le trader valide l'ordre, False sinon.
    TODO: remplacer par un poll du bot Telegram (callback_query) avec timeout.
    Pour l'instant : input() bloquant sur stdin (pas de timeout).
    """
    reponse = input("Exécuter l'ordre ? [O/n] : ").strip().lower()
    return reponse in ("", "o", "oui", "y", "yes")
