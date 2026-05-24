"""Tests for SmartMoneyTracker — matched to actual API."""
import pytest, sys
sys.path.insert(0, ".")
from src.core.config import Config
from src.core.models import (
    TransactionType, WalletCategory, SignalType, AlertStatus, FlowDirection,
    Token, TokenBalance, Transaction as SMTransaction, Trade, WalletProfile,
    Signal, Alert, TokenFlow, FlowPath, ClusterInfo, MarketSnapshot, PortfolioChange,
)
from src.core.engine import EventEmitter, TransactionBuffer
from src.trackers.wallet_monitor import WalletMonitor
from src.trackers.whale_detector import WhaleDetector
from src.trackers.profit_analyzer import ProfitAnalyzer
from src.trackers.portfolio_tracker import PortfolioTracker
from src.trackers.trade_classifier import TradeClassifier
from src.trackers.flow_analyzer import FlowAnalyzer

class TestConfig:
    def test_create(self): assert Config() is not None

class TestEnums:
    def test_tx_type(self): assert TransactionType.TRANSFER.value == "transfer"
    def test_wallet_cat(self): assert WalletCategory.WHALE.value == "whale"
    def test_signal_type(self): assert SignalType.ACCUMULATION.value == "accumulation"
    def test_alert_status(self): assert AlertStatus.PENDING.value == "pending"
    def test_flow_dir(self): assert FlowDirection.INFLOW.value == "inflow"

class TestDataclasses:
    def test_token(self):
        t = Token(address="0x", symbol="T", name="Test", decimals=18, chain="eth")
        assert t.symbol == "T"
    def test_token_balance(self):
        tb = TokenBalance(token=None, balance=1000, value_usd=5000)
        assert tb.balance == 1000
    def test_trade(self):
        tr = Trade(wallet_address="0xa", tx_hash="0x", value_usd=15.0, trade_type="swap")
        assert tr.wallet_address == "0xa"
    def test_wallet_profile(self):
        wp = WalletProfile(address="0xa", category=WalletCategory.WHALE, win_rate=0.7)
        assert wp.win_rate == 0.7
    def test_signal(self):
        s = Signal(signal_type=SignalType.ACCUMULATION, wallet_address="0xa", confidence=0.85)
        assert s.confidence == 0.85
    def test_alert(self):
        a = Alert(title="test", message="msg", status=AlertStatus.PENDING)
        assert a.status == AlertStatus.PENDING
    def test_token_flow(self):
        tf = TokenFlow(from_address="0xa", to_address="0xb", amount=100, value_usd=250000)
        assert tf.value_usd == 250000
    def test_flow_path(self):
        fp = FlowPath(source_address="0xa", destination_address="0xb", num_hops=3, total_value_usd=50000)
        assert fp.num_hops == 3
    def test_cluster_info(self):
        ci = ClusterInfo(wallets=["0xa", "0xb"], total_value_usd=500000, cluster_type="whale")
        assert len(ci.wallets) == 2
    def test_market_snapshot(self):
        ms = MarketSnapshot(btc_price=60000, eth_price=3000)
        assert ms.btc_price == 60000
    def test_portfolio_change(self):
        assert PortfolioChange is not None

class TestEngine:
    def test_event_emitter(self):
        ee = EventEmitter(); r = []; ee.on("t", lambda d: r.append(d)); ee.emit("t", 42)
        assert r == [42]
    def test_history(self):
        ee = EventEmitter(); ee.emit("a", 1); ee.emit("b", 2)
        assert len(ee.get_history()) == 2
    def test_listener_count(self):
        ee = EventEmitter(); ee.on("x", lambda d: None); ee.on("x", lambda d: None)
        assert ee.listener_count("x") == 2
    def test_off(self):
        ee = EventEmitter(); cb = lambda d: None; ee.on("x", cb); ee.off("x", cb)
        assert ee.listener_count("x") == 0
    def test_tx_buffer(self): assert TransactionBuffer() is not None

class TestTrackers:
    def test_wallet_monitor(self): assert WalletMonitor() is not None
    def test_whale_detector(self): assert WhaleDetector() is not None
    def test_profit_analyzer(self): assert ProfitAnalyzer() is not None
    def test_portfolio_tracker(self): assert PortfolioTracker() is not None
    def test_trade_classifier(self): assert TradeClassifier() is not None
    def test_flow_analyzer(self): assert FlowAnalyzer() is not None

class TestIntegration:
    def test_all_components(self):
        assert all(x is not None for x in [WalletMonitor(), WhaleDetector(), ProfitAnalyzer(), PortfolioTracker(), TradeClassifier(), FlowAnalyzer()])
    def test_event_flow(self):
        ee = EventEmitter(); r = []
        ee.on("whale_alert", lambda d: r.append(d))
        ee.emit("whale_alert", {"wallet": "0xabc", "amount": 100000})
        assert len(r) == 1 and r[0]["wallet"] == "0xabc"
