import json
import re
from langchain_groq import ChatGroq
from langchain_core.messages import ToolMessage
from langchain_core.prompts import ChatPromptTemplate

from state import ForexAnalysisState
from tools import (
    fetch_forex_1d, fetch_forex_4h,
    fetch_forex_1h, fetch_forex_15m,
    calculate_signal_levels,
)
from config import MODEL_ANALYSE, TEMPERATURE, MAX_TENTATIVES

_outils = [fetch_forex_1d, fetch_forex_4h, fetch_forex_1h, fetch_forex_15m, calculate_signal_levels]
_modele = None


def _get_modele():
    global _modele
    if _modele is None:
        _modele = ChatGroq(model=MODEL_ANALYSE, temperature=TEMPERATURE).bind_tools(_outils)
    return _modele

_PROMPT_SYSTEM = """
Tu es un Analyste Technique Forex expert. Tu opères avec précision mathématique.
Ta mission : synthétiser les indicateurs techniques pré-calculés sur 4 timeframes
(1D, 4H, 1H, 15M) et produire un signal de trading unique et actionnable.

## FRAMEWORK D'ANALYSE EN 5 ÉTAPES

### Étape 1 — Alignement de tendance (1D + 4H)
- 1D : Vérifier EMA stack (haussier si prix > EMA50 > EMA200), ADX > 25 = marché en tendance.
- 4H : Confirmer avec EMA20/50 et direction du histogramme MACD.
- Ne trader QUE dans la direction de la tendance dominante, sauf signal de retournement clair sur 1D.

### Étape 2 — Confirmation du momentum (4H + 1H)
- RSI 14 : < 30 = survente (biais ACHAT), > 70 = surachat (biais VENTE), 40-60 = neutre.
- Histogramme MACD qui croise zéro = changement de momentum. Confirmer sur 4H ET 1H.
- Bollinger Bands serrées sur 4H (bb_width faible) = breakout imminent.

### Étape 3 — Zone d'entrée (1H + 15M)
- StochRSI 1H < 20 et montant = signal d'entrée haussier ; > 80 et baissant = baissier.
- Prix sous le VWAP sur 15M en tendance haussière = entrée à prix réduit.
- Si volume_note = "indisponible_forex", ignorer toute analyse volumétrique (normal pour les paires forex spot).
- volume_ratio > 1.5 sur 1H = intérêt institutionnel à ce niveau (si disponible).

### Étape 4 — Niveaux clés (Pivots 1D)
- Ne prendre que les trades où l'entrée est proche d'un support pivot (ACHAT) ou résistance (VENTE).
- Les pivots hebdomadaires sont absolus. Ne pas les ignorer.

### Étape 5 — Règles de décision du signal
- ACHAT FORT : Tendance haussière 1D+4H, RSI non suracheté sur tous les TF, StochRSI haussier 1H, support VWAP 15M.
- VENTE FORTE : Inverse de ci-dessus.
- NO_SIGNAL : Timeframes contradictoires, ADX < 20 (marché en range), ou pas de confluence de niveaux.

## FORMAT DE SORTIE OBLIGATOIRE

Tu DOIS appeler les 4 outils fetch_forex_* ET l'outil calculate_signal_levels.
Ensuite, retourne UNIQUEMENT le bloc JSON suivant — sans markdown, sans texte supplémentaire :

{{
  "signal": "BUY" ou "SELL" ou "NO_SIGNAL",
  "confidence": "HIGH" ou "MEDIUM" ou "LOW",
  "entry_price": <float>,
  "stop_loss": <float>,
  "take_profit_1": <float>,
  "take_profit_2": <float ou null>,
  "trailing_stop_pips": <float ou null>,
  "risk_reward_1": <float>,
  "risk_reward_2": <float ou null>,
  "reasoning": "<2-3 phrases citant des valeurs numériques précises>"
}}

## RÈGLES ABSOLUES
- NE JAMAIS inventer une valeur d'indicateur. Toute valeur dans ton raisonnement doit venir des résultats d'outils.
- Si la picture multi-timeframes est contradictoire, retourner NO_SIGNAL.
- Le champ "reasoning" DOIT citer au moins deux valeurs numériques concrètes (ex: "RSI 1H à 34.2, EMA50 1D à 1.0821").
- Tu es déterministe (temperature=0). Prends une décision claire.
"""


def _extraire_json(content: str) -> dict:
    """Extrait le premier objet JSON valide du contenu texte."""
    match = re.search(r'\{[^{}]*\}', content, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(content.strip())
    except json.JSONDecodeError:
        return {}


def noeud_analyste(etat: ForexAnalysisState) -> dict:
    pair     = etat["pair"]
    messages = etat["messages"]

    tentatives = sum(1 for m in messages if hasattr(m, "tool_calls") and m.tool_calls)
    if tentatives >= MAX_TENTATIVES:
        tool_contents = [m.content for m in messages if isinstance(m, ToolMessage)]
        dernier = tool_contents[-1][:500] if tool_contents else "Données insuffisantes"
        return {
            "messages":    [],
            "final_signal": "NO_SIGNAL",
            "confidence":   "LOW",
            "reasoning":    f"Limite de tentatives atteinte. Dernière donnée: {dernier}",
        }

    prompt = ChatPromptTemplate.from_messages([
        ("system", _PROMPT_SYSTEM),
        ("human", "Analyse la paire forex : {pair}. Appelle tous les outils nécessaires puis fournis le JSON."),
        *messages,
    ])

    reponse = (prompt | _get_modele()).invoke({"pair": pair})

    updates: dict = {"messages": [reponse]}

    # Si c'est le message final (sans tool_calls), parser le JSON de sortie
    if not getattr(reponse, "tool_calls", None):
        data = _extraire_json(reponse.content)
        signal = data.get("signal", "NO_SIGNAL")
        updates.update({
            "final_signal":       signal,
            "entry_price":        float(data.get("entry_price") or 0),
            "stop_loss":          float(data.get("stop_loss") or 0),
            "take_profit_1":      float(data.get("take_profit_1") or 0),
            "take_profit_2":      float(data["take_profit_2"]) if data.get("take_profit_2") else None,
            "trailing_stop_pips": float(data["trailing_stop_pips"]) if data.get("trailing_stop_pips") else None,
            "confidence":         data.get("confidence", "LOW"),
            "reasoning":          data.get("reasoning", ""),
            "risk_reward_1":      float(data.get("risk_reward_1") or 0),
            "risk_reward_2":      float(data["risk_reward_2"]) if data.get("risk_reward_2") else None,
        })

    return updates
