import os

MODEL_ANALYSE  = "llama-3.3-70b-versatile"
MODEL_GESTION  = "llama-3.3-70b-versatile"
TEMPERATURE    = 0
DEFAULT_PAIR   = "EURUSD=X"
SIGNALS_DIR    = "signals"
BACKTESTS_DIR  = "backtests"
GRAPH_PNG      = "graph.png"
CHECKPOINT_DB  = "trading_agent.db"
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

# Gestion du risque (Analyste)
SL_ATR_MULT     = 1.5
TP1_RR          = 1.5
TP2_RR          = 2.5
TRAILING_ATR    = 1.0

# ── Connexion MetaTrader 5 ────────────────────────────────────────────────────
MT5_LOGIN         = int(os.getenv("MT5_LOGIN", "0") or "0")
MT5_PASSWORD      = os.getenv("MT5_PASSWORD", "")
MT5_SERVER        = os.getenv("MT5_SERVER", "")
MT5_PATH          = os.getenv("MT5_PATH", "")             # optionnel : chemin vers terminal64.exe
MT5_SYMBOL_SUFFIX = os.getenv("MT5_SYMBOL_SUFFIX", "")    # ex ".m", ".ecn", ".raw"

# ── Money management (Gestionnaire) ───────────────────────────────────────────
OBJECTIF_MENSUEL_PCT    = 5.0     # +5% / mois = "objectif atteint"
MAX_DRAWDOWN_PCT        = 10.0    # au-delà, blocage total
RISK_PAR_TRADE_HIGH     = 2.0     # % du balance si confidence HIGH
RISK_PAR_TRADE_MEDIUM   = 1.0
RISK_PAR_TRADE_LOW      = 0.5
MAX_POSITIONS_OUVERTES  = 3
REDUCTION_POST_OBJECTIF = 0.5     # multiplicateur si objectif mensuel atteint
MAGIC_NUMBER            = 424242  # identifiant EA dans MT5
SLIPPAGE_POINTS         = 20      # tolérance d'exécution
