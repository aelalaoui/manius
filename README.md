# Agent de Trading Forex

Agent autonome d'analyse technique et d'exécution sur MetaTrader 5, construit avec LangGraph et Groq (Llama 3.3 70B).

Trois phases disponibles :
1. **Live** — analyse technique multi-timeframes via yfinance.
2. **Trading** — sizing via règles de money management + envoi d'ordres MT5.
3. **Backtest** — même analyste mais sur données MT5 historiques à une date cible.

---

## Prérequis

| Logiciel            | Version                 | Rôle                                    |
|---------------------|-------------------------|-----------------------------------------|
| Windows 11          | —                       | `MetaTrader5` (Python) est Windows-only |
| Python              | ≥ 3.11                  | Runtime                                 |
| MetaTrader 5        | 5.x x64                 | Terminal avec compte (demo ou réel)     |
| Clé API Groq        | gratuite                | LLM (llama-3.3-70b-versatile)           |

---

## Installation

```bash
cd /c/Agents/trading
pip install -r requirements.txt
```

---

## Configuration `.env`

```ini
# LLM
GROQ_API_KEY=gsk_...

# MT5 — laisser vide pour utiliser la session déjà ouverte dans le terminal
MT5_LOGIN=106000587
MT5_PASSWORD=!xxxxxxx
MT5_SERVER=MetaQuotes-Demo
MT5_PATH=
MT5_SYMBOL_SUFFIX=          # ex ".m", ".ecn" si ton broker utilise un suffixe

# LangSmith (optionnel)
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT="mon-labo"
```

**Dans le terminal MT5**, avant de lancer un ordre réel, **active AutoTrading** (`Ctrl+E` ou bouton vert/rouge).

---

## Utilisation

Toutes les commandes ajoutent `-X utf8` à `python` pour éviter les soucis d'encodage sur Windows.

### Mode LIVE (analyse temps réel)

```bash
python -X utf8 main.py --pair EURUSD=X                  # avec validation humaine
python -X utf8 main.py --pair EURUSD=X --dry-run        # simulation (pas d'ordre MT5)
python -X utf8 main.py --pair EURUSD=X --auto-execute   # sans confirmation (DANGER)
python -X utf8 main.py --pairs EURUSD=X GBPUSD=X USDJPY=X
python -X utf8 main.py --list-pairs
```

**Flow** : Analyste (yfinance) → GestionnaireCompte (MT5 compte actuel) → [pause validation] → Executeur (MT5 ordre).

Signaux sauvegardés dans `signals/<PAIR>_<TIMESTAMP>.json`.

### Mode BACKTEST (analyse sur date passée)

```bash
python -X utf8 main.py --backtest --date "2026-03-15 10:00" --pair EURUSD=X
```

Date au format `YYYY-MM-DD HH:MM` UTC. DRY_RUN forcé (aucun ordre réel envoyé).

**Flow** : AnalysteBacktest (MT5 historique) → GestionnaireCompte (compte actuel) → Executeur (DRY_RUN).

Signaux sauvegardés dans `backtests/<PAIR>_bt<DATE>_run<TIMESTAMP>.json`.

Les outils MT5 historiques sont strictement anti-lookahead : aucune bougie postérieure à la date cible n'est vue par l'Analyste.

### Export de données historiques (CSV)

Script indépendant pour dumper n'importe quel symbole MT5 (forex, indices, actions) :

```bash
# Indices disponibles chez ton broker
python -X utf8 scripts/export_mt5.py --list-indices

# Tous les symboles (pipe dans un grep pour filtrer)
python -X utf8 scripts/export_mt5.py --list-symbols | grep -i gold

# Range de dates
python -X utf8 scripts/export_mt5.py --symbol US500 --timeframe H1 \
    --from "2026-01-01" --to "2026-04-18"

# Nombre de bougies se terminant à une date
python -X utf8 scripts/export_mt5.py --symbol EURUSD --timeframe D1 \
    --count 500 --to "2026-04-18"
```

Timeframes : `M1`, `M5`, `M15`, `M30`, `H1`, `H4`, `D1`, `W1`, `MN1`.

CSV sauvegardés dans `data/historique/<SYMBOL>_<TF>_<PERIODE>.csv`. Colonnes : `time, Open, High, Low, Close, Volume, Spread, RealVolume`.

**Indices courants** (variables selon broker) :
| Marché       | Symboles probables             |
|--------------|--------------------------------|
| S&P 500      | `US500`, `SP500`, `SP500m`     |
| Nasdaq 100   | `USTEC`, `NAS100`, `ND100m`    |
| DAX          | `DE40`, `GER30`, `GDAXIm`      |
| FTSE 100     | `UK100`                        |
| CAC 40       | `FRA40`, `FCHI40`              |
| Nikkei 225   | `JPN225`, `NI225`              |
| Hang Seng    | `HK50`, `HSI50`                |
| EuroStoxx 50 | `EUSTX50`, `STOX50`            |

---

## Structure du projet

```
trading/
├── main.py                        # CLI principal (live + backtest)
├── config.py                      # Constantes (modèle, MT5, money management)
├── state.py                       # ForexAnalysisState (TypedDict partagé)
├── notifications.py               # Stub notification humaine (futur Telegram)
│
├── agents/
│   ├── analyste.py                # Phase 1 : Analyste yfinance
│   ├── analyste_backtest.py       # Phase 3 : Analyste MT5 historique
│   ├── gestionnaire.py            # Phase 2 : Money management (LLM)
│   └── executeur.py               # Phase 2 : Envoi d'ordre MT5 (déterministe)
│
├── tools/
│   ├── indicateurs.py             # EMA, RSI, MACD, ATR, ADX, BB, VWAP…
│   ├── donnees_marche.py          # fetch_forex_* (yfinance)
│   ├── donnees_mt5.py             # fetch_forex_*_mt5 + set_date_cible
│   ├── signal_builder.py          # calculate_signal_levels (SL/TP ATR)
│   ├── compte_mt5.py              # get_account_info, get_open_positions…
│   └── execution_mt5.py           # ensure_mt5_connected, place_market_order
│
├── graph/
│   ├── builder.py                 # StateGraph avec param mode="live"|"backtest"
│   └── routeurs.py                # Routage conditionnel (tools ↔ agents)
│
├── scripts/
│   └── export_mt5.py              # Export CSV historique (indices, forex…)
│
├── signals/                       # Runs live
├── backtests/                     # Runs backtest
├── data/historique/               # CSV exportés
└── trading_agent.db               # SQLite (checkpointer LangGraph)
```

---

## Règles de money management (config.py)

| Paramètre               | Valeur par défaut | Effet                                  |
|-------------------------|-------------------|----------------------------------------|
| `OBJECTIF_MENSUEL_PCT`  | 5.0               | Au-dessus, risque par trade × 0.5      |
| `MAX_DRAWDOWN_PCT`      | 10.0              | Au-dessus, Gestionnaire REFUSE tout    |
| `RISK_PAR_TRADE_HIGH`   | 2.0               | % risque si confidence = HIGH          |
| `RISK_PAR_TRADE_MEDIUM` | 1.0               | % risque si confidence = MEDIUM        |
| `RISK_PAR_TRADE_LOW`    | 0.5               | % risque si confidence = LOW           |
| `MAX_POSITIONS_OUVERTES`| 3                 | Au-dessus, REFUS                       |
| `SL_ATR_MULT`           | 1.5               | SL = entry ± 1.5 × ATR(1H)             |
| `TP1_RR` / `TP2_RR`     | 1.5 / 2.5         | Ratios risk:reward                     |

---

## Troubleshooting

| Symptôme                                              | Cause / fix                                           |
|-------------------------------------------------------|-------------------------------------------------------|
| `MT5 initialize échec (code=-10003)`                  | MT5 x64 non installé ou pas lancé. Ouvrir le terminal MT5. |
| `retcode=10027 AutoTrading disabled by client`        | Activer AutoTrading dans MT5 (`Ctrl+E`).              |
| `Symbole MT5 introuvable`                             | Configurer `MT5_SYMBOL_SUFFIX` dans `.env` (ex `.m`). |
| `Rate limit reached (tokens per day)` (Groq)          | Quota 100K TPD atteint. Attendre reset UTC ou upgrade.|
| Caractères bizarres dans la console                   | Utiliser `python -X utf8 main.py …` (Windows).        |

---

## Validation humaine

Actuellement via `input()` stdin. Le module `notifications.py` est conçu pour être remplacé par un bot Telegram **sans modifier le reste du code** — seules les fonctions `notifier_proposition_ordre(etat)` et `attendre_reponse_humaine()` seront reécrites.
