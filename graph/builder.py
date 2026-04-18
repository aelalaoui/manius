from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode

from state import ForexAnalysisState
from agents import (
    noeud_analyste, noeud_gestionnaire, noeud_executeur,
    OUTILS_GESTION,
)
from tools import (
    fetch_forex_1d, fetch_forex_4h,
    fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
)
from graph.routeurs import doit_appeler_outils_analyste, doit_appeler_outils_gestion


OUTILS_ANALYSTE = [
    fetch_forex_1d, fetch_forex_4h, fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
]


def build_graph(checkpointer=None):
    """
    Assemble le graph : Analyste → Gestionnaire → [interrupt] → Executeur → END.
    Pour activer la validation humaine, fournir un checkpointer (SqliteSaver).
    Sans checkpointer, le graph s'exécute d'un bout à l'autre (utile pour --dry-run).
    """
    workflow = StateGraph(ForexAnalysisState)

    workflow.add_node("Analyste",           noeud_analyste)
    workflow.add_node("GestionnaireCompte", noeud_gestionnaire)
    workflow.add_node("Executeur",          noeud_executeur)
    workflow.add_node("outils_analyste",    ToolNode(OUTILS_ANALYSTE))
    workflow.add_node("outils_gestion",     ToolNode(OUTILS_GESTION))

    workflow.set_entry_point("Analyste")

    # Analyste : loop sur ses outils OU sort vers Gestionnaire / END
    workflow.add_conditional_edges(
        "Analyste", doit_appeler_outils_analyste,
        {
            "outils_analyste": "outils_analyste",
            "gestionnaire":    "GestionnaireCompte",
            "end":             END,
        },
    )
    workflow.add_edge("outils_analyste", "Analyste")

    # Gestionnaire : loop sur ses outils OU sort vers Executeur / END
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
        compile_kwargs["checkpointer"]      = checkpointer
        compile_kwargs["interrupt_before"]  = ["Executeur"]

    return workflow.compile(**compile_kwargs)
