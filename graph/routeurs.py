"""
Fonctions de routage conditionnel pour le graph de trading.
"""
from langgraph.graph import END

from agents import NOMS_OUTILS_GESTION


def _dernier_aimsg_avec_tool_calls(messages):
    for m in reversed(messages):
        tc = getattr(m, "tool_calls", None) or []
        if tc:
            return m
    return None


def doit_appeler_outils_analyste(etat) -> str:
    """Après l'Analyste live : outils_analyste ou gestionnaire/end."""
    msg = _dernier_aimsg_avec_tool_calls(etat["messages"])
    if msg is not None and not _tool_calls_deja_resolus(msg, etat["messages"]):
        return "outils_analyste"
    if etat.get("final_signal") == "NO_SIGNAL":
        return "end"
    return "gestionnaire"


def doit_appeler_outils_analyste_backtest(etat) -> str:
    """Après l'Analyste backtest : outils_analyste_backtest ou gestionnaire/end."""
    msg = _dernier_aimsg_avec_tool_calls(etat["messages"])
    if msg is not None and not _tool_calls_deja_resolus(msg, etat["messages"]):
        return "outils_analyste_backtest"
    if etat.get("final_signal") == "NO_SIGNAL":
        return "end"
    return "gestionnaire"


def doit_appeler_outils_gestion(etat) -> str:
    """Après le Gestionnaire : router vers 'outils_gestion' ou 'executeur'/'end'."""
    msg = _dernier_aimsg_avec_tool_calls(etat["messages"])
    if msg is not None and _est_tool_call_gestion(msg) and not _tool_calls_deja_resolus(msg, etat["messages"]):
        return "outils_gestion"
    if not etat.get("sizing_approved"):
        return "end"
    return "executeur"


def _est_tool_call_gestion(aimsg) -> bool:
    for tc in (aimsg.tool_calls or []):
        if tc.get("name") in NOMS_OUTILS_GESTION:
            return True
    return False


def _tool_calls_deja_resolus(aimsg, messages) -> bool:
    """True si tous les tool_calls de aimsg ont reçu une ToolMessage correspondante."""
    from langchain_core.messages import ToolMessage
    ids_attendus = {tc["id"] for tc in (aimsg.tool_calls or []) if tc.get("id")}
    if not ids_attendus:
        return True
    ids_recus = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
    return ids_attendus.issubset(ids_recus)
