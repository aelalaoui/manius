from langgraph.graph import StateGraph, END
from langgraph.prebuilt import ToolNode, tools_condition

from state import ForexAnalysisState
from agents import noeud_analyste
from tools import (
    fetch_forex_1d, fetch_forex_4h,
    fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
)


def build_graph():
    tous_outils = [
        fetch_forex_1d,
        fetch_forex_4h,
        fetch_forex_1h,
        fetch_forex_15m,
        calculate_signal_levels,
    ]
    noeud_outil = ToolNode(tous_outils)

    workflow = StateGraph(ForexAnalysisState)
    workflow.add_node("Analyste", noeud_analyste)
    workflow.add_node("outils",   noeud_outil)

    workflow.set_entry_point("Analyste")
    workflow.add_conditional_edges(
        "Analyste",
        tools_condition,
        {"tools": "outils", "__end__": END},
    )
    workflow.add_edge("outils", "Analyste")

    return workflow.compile()
