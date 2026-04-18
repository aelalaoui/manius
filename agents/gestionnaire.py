"""
GestionnaireCompte : nœud LLM qui décide si un signal doit être exécuté
et avec quelle taille de position, en fonction de l'état du compte MT5
et des règles de money management.
"""
import json
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate

from state import ForexAnalysisState
from tools import (
    get_account_info,
    get_open_positions,
    get_monthly_performance,
    calculate_position_size,
)
from config import (
    MODEL_GESTION, TEMPERATURE, MAX_TENTATIVES,
    OBJECTIF_MENSUEL_PCT, MAX_DRAWDOWN_PCT,
    RISK_PAR_TRADE_HIGH, RISK_PAR_TRADE_MEDIUM, RISK_PAR_TRADE_LOW,
    MAX_POSITIONS_OUVERTES, REDUCTION_POST_OBJECTIF,
)

OUTILS_GESTION = [get_account_info, get_open_positions, get_monthly_performance, calculate_position_size]
NOMS_OUTILS_GESTION = {o.name for o in OUTILS_GESTION}

_modele = None


def _get_modele():
    global _modele
    if _modele is None:
        _modele = ChatGroq(model=MODEL_GESTION, temperature=TEMPERATURE).bind_tools(OUTILS_GESTION)
    return _modele


_PROMPT_SYSTEM = f"""
Tu es un Gestionnaire de Risque forex rigoureux. Tu décides si un signal
de trading doit être exécuté, et avec quelle taille de position.

## CONTEXTE DU SIGNAL REÇU DE L'ANALYSTE
- paire        : {{pair}}
- direction    : {{signal}}
- confidence   : {{confidence}}
- entry_price  : {{entry_price}}
- stop_loss    : {{stop_loss}}
- sl_distance  : {{sl_distance}}  (= |entry_price - stop_loss|)

## RÈGLES (À APPLIQUER DANS L'ORDRE)

1. Appelle get_account_info() → balance, equity, currency.
2. Appelle get_open_positions() : si count >= {MAX_POSITIONS_OUVERTES} → REFUSER.
3. Appelle get_monthly_performance() → monthly_pnl_pct, current_drawdown_pct.
   Si current_drawdown_pct > {MAX_DRAWDOWN_PCT} → REFUSER.
4. Détermine le risk% selon la confidence :
   - HIGH   → {RISK_PAR_TRADE_HIGH}
   - MEDIUM → {RISK_PAR_TRADE_MEDIUM}
   - LOW    → {RISK_PAR_TRADE_LOW}
5. Si monthly_pnl_pct >= {OBJECTIF_MENSUEL_PCT} → multiplier le risk% par {REDUCTION_POST_OBJECTIF}
   (mode protection après objectif atteint).
6. Appelle calculate_position_size(pair="{{pair}}", stop_loss_distance_price={{sl_distance}},
   risk_percent=<risk% calculé>).
7. Retourne UNIQUEMENT ce JSON (pas de markdown, pas de texte autour) :

{{{{
  "sizing_approved": true | false,
  "position_size_lots": <float>,
  "risk_amount": <float>,
  "risk_percent": <float>,
  "account_balance": <float>,
  "account_equity": <float>,
  "account_currency": "<string>",
  "open_positions_count": <int>,
  "monthly_pnl_pct": <float>,
  "current_drawdown_pct": <float>,
  "sizing_reasoning": "<justification citant les chiffres réels du compte>"
}}}}

## RÈGLES ABSOLUES
- NE JAMAIS inventer de chiffres. Utilise EXCLUSIVEMENT les résultats d'outils.
- Si un outil renvoie une erreur, retourne sizing_approved=false avec la raison.
- Le sizing_reasoning DOIT citer balance, monthly_pnl_pct, drawdown et risk% appliqué.
- Tu ne dois appeler QUE ces outils : get_account_info, get_open_positions,
  get_monthly_performance, calculate_position_size. Ignore les autres.
"""


def _extraire_json(content: str) -> dict:
    """Extrait le premier objet JSON balancé du contenu."""
    if not content:
        return {}
    depth = 0
    start = -1
    for i, ch in enumerate(content):
        if ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0 and start >= 0:
                try:
                    return json.loads(content[start:i + 1])
                except json.JSONDecodeError:
                    continue
    try:
        return json.loads(content.strip())
    except Exception:
        return {}


def _compter_tentatives_gestion(messages) -> int:
    """Compte les AIMessages qui appellent un outil du Gestionnaire."""
    n = 0
    for m in messages:
        tool_calls = getattr(m, "tool_calls", None) or []
        for tc in tool_calls:
            if tc.get("name") in NOMS_OUTILS_GESTION:
                n += 1
                break
    return n


def _extraire_contexte_gestion(messages):
    """
    Isole les messages pertinents pour le Gestionnaire :
    - AIMessages qui appellent un outil du Gestionnaire
    - ToolMessages qui répondent à ces tool_calls
    On ignore complètement les échanges de l'Analyste pour éviter que le LLM
    ne se mélange les pinceaux avec des tool_call_ids d'outils non-bindés.
    """
    from langchain_core.messages import ToolMessage
    ids_gestion: set[str] = set()
    contexte = []
    for m in messages:
        tool_calls = getattr(m, "tool_calls", None) or []
        if tool_calls and any(tc.get("name") in NOMS_OUTILS_GESTION for tc in tool_calls):
            contexte.append(m)
            for tc in tool_calls:
                if tc.get("name") in NOMS_OUTILS_GESTION and tc.get("id"):
                    ids_gestion.add(tc["id"])
        elif isinstance(m, ToolMessage) and m.tool_call_id in ids_gestion:
            contexte.append(m)
    return contexte


def noeud_gestionnaire(etat: ForexAnalysisState) -> dict:
    signal = etat.get("final_signal", "NO_SIGNAL")

    # Court-circuit : pas de signal → refuser sans LLM ni MT5
    if signal == "NO_SIGNAL":
        return {
            "sizing_approved":    False,
            "position_size_lots": 0.0,
            "risk_amount":        0.0,
            "risk_percent":       0.0,
            "sizing_reasoning":   "Pas de signal valide de l'Analyste.",
        }

    entry = float(etat.get("entry_price") or 0)
    sl    = float(etat.get("stop_loss")    or 0)
    sl_distance = abs(entry - sl)
    if sl_distance <= 0:
        return {
            "sizing_approved":    False,
            "position_size_lots": 0.0,
            "risk_amount":        0.0,
            "risk_percent":       0.0,
            "sizing_reasoning":   f"Distance SL invalide (entry={entry}, sl={sl}).",
        }

    messages_all = etat["messages"]
    messages     = _extraire_contexte_gestion(messages_all)
    tentatives   = _compter_tentatives_gestion(messages)
    if tentatives >= MAX_TENTATIVES:
        return {
            "sizing_approved":    False,
            "position_size_lots": 0.0,
            "risk_amount":        0.0,
            "risk_percent":       0.0,
            "sizing_reasoning":   "Limite de tentatives atteinte dans le Gestionnaire.",
        }

    prompt = ChatPromptTemplate.from_messages([
        ("system", _PROMPT_SYSTEM),
        ("human", "Évalue ce signal et calcule la taille de position."),
        *messages,
    ])

    reponse = (prompt | _get_modele()).invoke({
        "pair":        etat["pair"],
        "signal":      signal,
        "confidence":  etat.get("confidence", "LOW"),
        "entry_price": entry,
        "stop_loss":   sl,
        "sl_distance": round(sl_distance, 5),
    })

    updates: dict = {"messages": [reponse]}

    if not getattr(reponse, "tool_calls", None):
        data = _extraire_json(reponse.content or "")
        # Fallback : si le LLM n'a pas produit de JSON ou si sizing_approved manque,
        # on refuse explicitement et on remonte le content brut comme reasoning.
        if "sizing_approved" not in data:
            _chercher_erreur_outils = ""
            for m in reversed(messages):
                if getattr(m, "type", None) == "tool" and "error" in (m.content or "").lower():
                    _chercher_erreur_outils = m.content[:200]
                    break
            updates.update({
                "sizing_approved":    False,
                "position_size_lots": 0.0,
                "risk_amount":        0.0,
                "risk_percent":       0.0,
                "sizing_reasoning":   (
                    f"JSON de sizing non produit par le LLM. "
                    f"Dernière erreur d'outil: {_chercher_erreur_outils or 'aucune'}. "
                    f"Contenu LLM: {(reponse.content or '')[:200]}"
                ),
            })
        else:
            updates.update({
                "sizing_approved":      bool(data.get("sizing_approved", False)),
                "position_size_lots":   float(data.get("position_size_lots") or 0),
                "risk_amount":          float(data.get("risk_amount") or 0),
                "risk_percent":         float(data.get("risk_percent") or 0),
                "account_balance":      float(data.get("account_balance") or 0),
                "account_equity":       float(data.get("account_equity") or 0),
                "account_currency":     data.get("account_currency", ""),
                "open_positions_count": int(data.get("open_positions_count") or 0),
                "monthly_pnl_pct":      float(data.get("monthly_pnl_pct") or 0),
                "current_drawdown_pct": float(data.get("current_drawdown_pct") or 0),
                "sizing_reasoning":     data.get("sizing_reasoning", ""),
            })

    return updates
