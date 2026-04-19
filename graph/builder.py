from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from state import ForexAnalysisState
from agents import (
    noeud_analyste, noeud_analyste_backtest,
    noeud_gestionnaire, noeud_executeur,
    OUTILS_GESTION, OUTILS_ANALYSTE_BACKTEST,
)
from tools import (
    fetch_forex_1d, fetch_forex_4h,
    fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
)
from graph.routeurs import (
    doit_appeler_outils_analyste,
    doit_appeler_outils_analyste_backtest,
    doit_appeler_outils_gestion,
)


OUTILS_ANALYSTE = [
    fetch_forex_1d, fetch_forex_4h, fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
]


def build_graph(checkpointer=None, mode: str = "live"):
    """
    Assemble le graph. `mode` :
    - "live"     → Analyste (yfinance)
    - "backtest" → AnalysteBacktest (MT5 historique via set_date_cible())

    Avec checkpointer → interrupt avant Executeur (validation humaine).
    Sans checkpointer → exécution d'un trait.
    """
    if mode not in ("live", "backtest"):
        raise ValueError(f"mode invalide: {mode} (attendu 'live' ou 'backtest')")

    workflow = StateGraph(ForexAnalysisState)

    # ── Nœuds communs ────────────────────────────────────────────────────────
    workflow.add_node("GestionnaireCompte", noeud_gestionnaire)
    workflow.add_node("Executeur",          noeud_executeur)
    workflow.add_node("outils_gestion",     ToolNode(OUTILS_GESTION))

    # ── Analyste selon le mode ───────────────────────────────────────────────
    if mode == "live":
        workflow.add_node("Analyste",        noeud_analyste)
        workflow.add_node("outils_analyste", ToolNode(OUTILS_ANALYSTE))
        workflow.set_entry_point("Analyste")
        workflow.add_conditional_edges(
            "Analyste", doit_appeler_outils_analyste,
            {
                "outils_analyste": "outils_analyste",
                "gestionnaire":    "GestionnaireCompte",
                "end":             END,
            },
        )
        workflow.add_edge("outils_analyste", "Analyste")
    else:  # backtest
        workflow.add_node("AnalysteBacktest",          noeud_analyste_backtest)
        workflow.add_node("outils_analyste_backtest", ToolNode(OUTILS_ANALYSTE_BACKTEST))
        workflow.set_entry_point("AnalysteBacktest")
        workflow.add_conditional_edges(
            "AnalysteBacktest", doit_appeler_outils_analyste_backtest,
            {
                "outils_analyste_backtest": "outils_analyste_backtest",
                "gestionnaire":             "GestionnaireCompte",
                "end":                      END,
            },
        )
        workflow.add_edge("outils_analyste_backtest", "AnalysteBacktest")

    # ── Gestionnaire → Executeur ─────────────────────────────────────────────
    workflow.add_conditional_edges(
        "GestionnaireCompte", doit_appeler_outils_gestion,
        {
            "outils_gestion": "outils_gestion",
            "executeur":      "Executeur",
            "end":            END,
        },
    )
    workflow.add_edge("outils_gestion", "GestionnaireCompte")
    workflow.add_edge("Executeur", END)

    compile_kwargs = {}
    if checkpointer is not None:
        compile_kwargs["checkpointer"]     = checkpointer
        compile_kwargs["interrupt_before"] = ["Executeur"]

    return workflow.compile(**compile_kwargs)
