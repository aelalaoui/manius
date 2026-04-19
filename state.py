from typing import Annotated, List, Optional
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class ForexAnalysisState(TypedDict, total=False):
    # ── Entrée / conversation ────────────────────────────────────────────────
    messages:           Annotated[List[BaseMessage], add_messages]
    pair:               str
    date_backtest:      Optional[str]    # ISO 8601 UTC si mode backtest, sinon None

    # ── Données de marché (Analyste) ─────────────────────────────────────────
    data_1d:            str
    data_4h:            str
    data_1h:            str
    data_15m:           str

    current_price:      float
    atr_1h:             float

    # ── Signal de trading (Analyste) ─────────────────────────────────────────
    final_signal:       str
    entry_price:        float
    stop_loss:          float
    take_profit_1:      float
    take_profit_2:      Optional[float]
    trailing_stop_pips: Optional[float]
    confidence:         str
    reasoning:          str
    risk_reward_1:      float
    risk_reward_2:      Optional[float]

    # ── État du compte MT5 (Gestionnaire) ────────────────────────────────────
    account_balance:      float
    account_equity:       float
    account_currency:     str
    open_positions_count: int
    monthly_pnl_pct:      float
    current_drawdown_pct: float

    # ── Sizing (Gestionnaire) ────────────────────────────────────────────────
    position_size_lots: float
    risk_amount:        float
    risk_percent:       float
    sizing_approved:    bool
    sizing_reasoning:   str

    # ── Exécution (Executeur) ────────────────────────────────────────────────
    order_ticket:       Optional[int]
    execution_status:   str           # PENDING | FILLED | REJECTED | SKIPPED | DRY_RUN
    execution_message:  str
