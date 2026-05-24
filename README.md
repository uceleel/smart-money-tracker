# SmartMoneyTracker

A blockchain whale/smart money tracking system that monitors large wallet movements, identifies profitable traders, and generates actionable trading signals.

## Features

- **Wallet Monitoring**: Real-time tracking of blockchain wallet activities across multiple chains
- **Whale Detection**: Identify large transactions and whale wallet behaviors
- **Profit Analysis**: Analyze trader profitability and identify consistently profitable wallets
- **Portfolio Tracking**: Track portfolio compositions and changes over time
- **Trade Classification**: Classify trades by type (DEX swap, lending, NFT, etc.)
- **Flow Analysis**: Track token flow patterns between wallets and protocols
- **Signal Generation**: Generate trading signals based on smart money movements
- **Alert System**: Real-time alerts for significant whale activities
- **Pattern Recognition**: Identify recurring trading patterns from smart money
- **Market Intelligence**: Aggregate market data for context-aware analysis
- **REST API**: Full API server for integration with external systems

## Architecture

```
src/
├── core/           # Core configuration, data models, and engine
│   ├── config.py   # Configuration management
│   ├── models.py   # Data models and schemas
│   └── engine.py   # Main tracking engine
├── trackers/       # Blockchain tracking modules
│   ├── wallet_monitor.py    # Wallet activity monitoring
│   ├── whale_detector.py    # Whale detection algorithms
│   ├── profit_analyzer.py   # Profitability analysis
│   ├── portfolio_tracker.py # Portfolio composition tracking
│   ├── trade_classifier.py  # Trade type classification
│   └── flow_analyzer.py     # Token flow analysis
├── agents/         # Intelligent analysis agents
│   ├── signal_generator.py  # Trading signal generation
│   ├── alert_agent.py       # Alert management
│   ├── pattern_recognizer.py # Pattern detection
│   └── market_intel.py      # Market intelligence
└── api/            # REST API
    ├── server.py   # FastAPI server
    └── routes.py   # API routes
```

## Installation

```bash
pip install -r requirements.txt
```

## Usage

```python
from src.core.engine import TrackingEngine
from src.core.config import Config

config = Config()
engine = TrackingEngine(config)
engine.start()
```

## Running Tests

```bash
python -m pytest tests/ --tb=short -q
```

## License

MIT
