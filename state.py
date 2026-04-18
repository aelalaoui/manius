from typing import Annotated, List, Optional
from typing_extensions import TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class ForexAnalysisState(TypedDict):
    messages:           Annotated[List[BaseMessage], add_messages]
    pair:               str

    data_1d:            str
    data_4h:            str
    data_1h:            str
    data_15m:           str

    current_price:      float
    atr_1h:             float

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
