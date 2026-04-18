MODEL_ANALYSE  = "llama-3.3-70b-versatile"
TEMPERATURE    = 0
DEFAULT_PAIR   = "EURUSD=X"
SIGNALS_DIR    = "signals"
GRAPH_PNG      = "graph.png"
MAX_TENTATIVES = 6  # 4 fetch + 1 calculate + 1 marge

PAIRES_SUPPORTEES = [
    "EURUSD=X", "GBPUSD=X", "USDJPY=X", "USDCHF=X",
    "AUDUSD=X", "USDCAD=X", "NZDUSD=X", "GBPJPY=X",
    "EURJPY=X", "EURGBP=X",
]

# Paramètres indicateurs
ATR_PERIOD      = 14
RSI_PERIOD      = 14
MACD_FAST       = 12
MACD_SLOW       = 26
MACD_SIGNAL_P   = 9
BB_PERIOD       = 20
BB_STD          = 2
ADX_PERIOD      = 14

# Gestion du risque
SL_ATR_MULT     = 1.5
TP1_RR          = 1.5
TP2_RR          = 2.5
TRAILING_ATR    = 1.0
