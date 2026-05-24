"""Main tracking engine for SmartMoneyTracker.

Orchestrates all tracking components including wallet monitoring,
whale detection, profit analysis, signal generation, and alerting.
"""

import time
import logging
import asyncio
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Callable, Tuple
from datetime import datetime, timezone, timedelta

from src.core.config import Config, ChainType, MonitoringMode
from src.core.models import (
    Transaction, WalletProfile, Token, Trade, Signal, Alert,
    TokenFlow, FlowPath, MarketSnapshot, PortfolioChange,
    TransactionType, WalletCategory, SignalType, AlertStatus,
    FlowDirection, TokenBalance, ClusterInfo,
    create_transaction, create_wallet_profile, create_signal,
)

logger = logging.getLogger(__name__)


class EventEmitter:
    """Simple event emitter for engine events."""

    def __init__(self):
        self._listeners: Dict[str, List[Callable]] = {}
        self._history: List[Tuple[str, Any]] = []

    def on(self, event: str, callback: Callable) -> None:
        """Register an event listener."""
        if event not in self._listeners:
            self._listeners[event] = []
        self._listeners[event].append(callback)

    def off(self, event: str, callback: Callable) -> None:
        """Remove an event listener."""
        if event in self._listeners:
            try:
                self._listeners[event].remove(callback)
            except ValueError:
                pass

    def emit(self, event: str, data: Any = None) -> None:
        """Emit an event to all listeners."""
        self._history.append((event, data))
        for callback in self._listeners.get(event, []):
            try:
                callback(data)
            except Exception as e:
                logger.error(f"Error in event handler for {event}: {e}")

    def get_history(self, event: Optional[str] = None) -> List[Tuple[str, Any]]:
        """Get event history, optionally filtered by event name."""
        if event:
            return [(e, d) for e, d in self._history if e == event]
        return list(self._history)

    def clear_history(self) -> None:
        """Clear event history."""
        self._history.clear()

    def listener_count(self, event: str) -> int:
        """Get number of listeners for an event."""
        return len(self._listeners.get(event, []))


class TransactionBuffer:
    """Buffer for batching transactions."""

    def __init__(self, max_size: int = 100, flush_interval: float = 5.0):
        self._buffer: deque = deque(maxlen=max_size * 2)
        self._max_size = max_size
        self._flush_interval = flush_interval
        self._last_flush = time.time()
        self._total_buffered = 0
        self._total_flushed = 0
        self._lock = threading.Lock()

    def add(self, transaction: Transaction) -> bool:
        """Add a transaction to the buffer."""
        with self._lock:
            self._buffer.append(transaction)
            self._total_buffered += 1
            return self.should_flush()

    def should_flush(self) -> bool:
        """Check if buffer should be flushed."""
        if len(self._buffer) >= self._max_size:
            return True
        if time.time() - self._last_flush >= self._flush_interval:
            return len(self._buffer) > 0
        return False

    def flush(self) -> List[Transaction]:
        """Flush all transactions from buffer."""
        with self._lock:
            transactions = list(self._buffer)
            self._buffer.clear()
            self._last_flush = time.time()
            self._total_flushed += len(transactions)
            return transactions

    @property
    def size(self) -> int:
        """Current buffer size."""
        return len(self._buffer)

    @property
    def stats(self) -> Dict[str, int]:
        """Buffer statistics."""
        return {
            "current_size": len(self._buffer),
            "total_buffered": self._total_buffered,
            "total_flushed": self._total_flushed,
        }


class WalletRegistry:
    """Registry for managing tracked wallets."""

    def __init__(self):
        self._wallets: Dict[str, WalletProfile] = {}
        self._categories: Dict[WalletCategory, Set[str]] = defaultdict(set)
        self._tags: Dict[str, Set[str]] = defaultdict(set)
        self._aliases: Dict[str, str] = {}

    def register(self, wallet: WalletProfile) -> None:
        """Register a wallet in the registry."""
        key = wallet.address.lower()
        self._wallets[key] = wallet
        self._categories[wallet.category].add(key)
        for tag in wallet.tags:
            self._tags[tag].add(key)
        logger.debug(f"Registered wallet: {key}")

    def unregister(self, address: str) -> bool:
        """Unregister a wallet."""
        key = address.lower()
        wallet = self._wallets.pop(key, None)
        if wallet:
            self._categories[wallet.category].discard(key)
            for tag in wallet.tags:
                self._tags[tag].discard(key)
            return True
        return False

    def get(self, address: str) -> Optional[WalletProfile]:
        """Get wallet by address."""
        key = address.lower()
        resolved = self._aliases.get(key, key)
        return self._wallets.get(resolved)

    def exists(self, address: str) -> bool:
        """Check if wallet is registered."""
        return address.lower() in self._wallets

    def get_by_category(self, category: WalletCategory) -> List[WalletProfile]:
        """Get all wallets in a category."""
        addresses = self._categories.get(category, set())
        return [self._wallets[a] for a in addresses if a in self._wallets]

    def get_by_tag(self, tag: str) -> List[WalletProfile]:
        """Get all wallets with a specific tag."""
        addresses = self._tags.get(tag, set())
        return [self._wallets[a] for a in addresses if a in self._wallets]

    def get_whales(self) -> List[WalletProfile]:
        """Get all whale wallets."""
        whales = self.get_by_category(WalletCategory.WHALE)
        for w in self._wallets.values():
            if w.is_whale and w not in whales:
                whales.append(w)
        return whales

    def get_smart_money(self) -> List[WalletProfile]:
        """Get all smart money wallets."""
        smart = self.get_by_category(WalletCategory.SMART_MONEY)
        for w in self._wallets.values():
            if w.is_smart_money and w not in smart:
                smart.append(w)
        return smart

    def search(self, query: str) -> List[WalletProfile]:
        """Search wallets by address, label, or tag."""
        query = query.lower()
        results = []
        for wallet in self._wallets.values():
            if query in wallet.address.lower():
                results.append(wallet)
            elif wallet.label and query in wallet.label.lower():
                results.append(wallet)
            elif any(query in tag.lower() for tag in wallet.tags):
                results.append(wallet)
        return results

    def add_alias(self, alias: str, address: str) -> None:
        """Add an alias for a wallet address."""
        self._aliases[alias.lower()] = address.lower()

    @property
    def count(self) -> int:
        """Total number of registered wallets."""
        return len(self._wallets)

    @property
    def categories(self) -> Dict[str, int]:
        """Count of wallets by category."""
        return {cat.value: len(addrs) for cat, addrs in self._categories.items() if addrs}

    def get_all(self) -> List[WalletProfile]:
        """Get all registered wallets."""
        return list(self._wallets.values())

    def update(self, address: str, **kwargs) -> bool:
        """Update wallet profile fields."""
        wallet = self.get(address)
        if not wallet:
            return False
        for key, value in kwargs.items():
            if hasattr(wallet, key):
                setattr(wallet, key, value)
        return True


class SignalQueue:
    """Priority queue for signals."""

    def __init__(self, max_size: int = 1000):
        self._signals: List[Signal] = []
        self._max_size = max_size
        self._processed = 0
        self._expired = 0

    def enqueue(self, signal: Signal) -> bool:
        """Add a signal to the queue."""
        if len(self._signals) >= self._max_size:
            self._evict_lowest()
        self._signals.append(signal)
        self._signals.sort(key=lambda s: s.confidence, reverse=True)
        return True

    def dequeue(self) -> Optional[Signal]:
        """Remove and return the highest confidence signal."""
        self._remove_expired()
        if self._signals:
            signal = self._signals.pop(0)
            self._processed += 1
            return signal
        return None

    def peek(self) -> Optional[Signal]:
        """View the highest confidence signal without removing."""
        self._remove_expired()
        if self._signals:
            return self._signals[0]
        return None

    def _remove_expired(self) -> None:
        """Remove expired signals."""
        now = datetime.now(timezone.utc)
        before = len(self._signals)
        self._signals = [s for s in self._signals if not s.is_expired]
        self._expired += before - len(self._signals)

    def _evict_lowest(self) -> None:
        """Remove lowest confidence signal."""
        if self._signals:
            self._signals.pop()

    def get_by_type(self, signal_type: SignalType) -> List[Signal]:
        """Get signals filtered by type."""
        return [s for s in self._signals if s.signal_type == signal_type]

    def get_active(self) -> List[Signal]:
        """Get all active, non-expired signals."""
        self._remove_expired()
        return [s for s in self._signals if s.is_active]

    @property
    def size(self) -> int:
        """Current queue size."""
        return len(self._signals)

    @property
    def stats(self) -> Dict[str, int]:
        """Queue statistics."""
        return {
            "current_size": len(self._signals),
            "total_processed": self._processed,
            "total_expired": self._expired,
        }

    def clear(self) -> None:
        """Clear all signals."""
        self._signals.clear()


class PerformanceTracker:
    """Track performance metrics of the engine."""

    def __init__(self):
        self._metrics: Dict[str, List[float]] = defaultdict(list)
        self._counters: Dict[str, int] = defaultdict(int)
        self._start_time = time.time()
        self._timestamps: Dict[str, float] = {}

    def record_metric(self, name: str, value: float) -> None:
        """Record a metric value."""
        self._metrics[name].append(value)
        if len(self._metrics[name]) > 10000:
            self._metrics[name] = self._metrics[name][-5000:]

    def increment(self, counter: str, amount: int = 1) -> None:
        """Increment a counter."""
        self._counters[counter] += amount

    def start_timer(self, name: str) -> None:
        """Start a named timer."""
        self._timestamps[name] = time.time()

    def stop_timer(self, name: str) -> float:
        """Stop a timer and record the duration."""
        if name in self._timestamps:
            duration = time.time() - self._timestamps.pop(name)
            self.record_metric(f"{name}_duration", duration)
            return duration
        return 0.0

    def get_metric_stats(self, name: str) -> Dict[str, float]:
        """Get statistics for a metric."""
        values = self._metrics.get(name, [])
        if not values:
            return {"count": 0, "mean": 0, "min": 0, "max": 0}
        return {
            "count": len(values),
            "mean": sum(values) / len(values),
            "min": min(values),
            "max": max(values),
            "sum": sum(values),
            "last": values[-1],
        }

    def get_counter(self, name: str) -> int:
        """Get counter value."""
        return self._counters.get(name, 0)

    def get_all_metrics(self) -> Dict[str, Any]:
        """Get all metrics and counters."""
        result = {
            "uptime_seconds": time.time() - self._start_time,
            "counters": dict(self._counters),
            "metrics": {},
        }
        for name in self._metrics:
            result["metrics"][name] = self.get_metric_stats(name)
        return result

    def reset(self) -> None:
        """Reset all metrics."""
        self._metrics.clear()
        self._counters.clear()
        self._start_time = time.time()
        self._timestamps.clear()


class CacheManager:
    """Simple in-memory cache manager."""

    def __init__(self, max_size: int = 10000, default_ttl: int = 300):
        self._cache: Dict[str, Tuple[Any, float]] = {}
        self._max_size = max_size
        self._default_ttl = default_ttl
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """Get value from cache."""
        if key in self._cache:
            value, expiry = self._cache[key]
            if time.time() < expiry:
                self._hits += 1
                return value
            else:
                del self._cache[key]
        self._misses += 1
        return None

    def set(self, key: str, value: Any, ttl: Optional[int] = None) -> None:
        """Set value in cache."""
        if len(self._cache) >= self._max_size:
            self._evict()
        expiry = time.time() + (ttl or self._default_ttl)
        self._cache[key] = (value, expiry)

    def delete(self, key: str) -> bool:
        """Delete a key from cache."""
        if key in self._cache:
            del self._cache[key]
            return True
        return False

    def exists(self, key: str) -> bool:
        """Check if key exists and is not expired."""
        return self.get(key) is not None

    def clear(self) -> None:
        """Clear all cached data."""
        self._cache.clear()

    def _evict(self) -> None:
        """Evict expired entries or oldest entries."""
        now = time.time()
        expired = [k for k, (_, exp) in self._cache.items() if exp <= now]
        for k in expired:
            del self._cache[k]
        if len(self._cache) >= self._max_size:
            oldest = sorted(self._cache.items(), key=lambda x: x[1][1])
            for k, _ in oldest[:len(oldest) // 4]:
                del self._cache[k]

    @property
    def size(self) -> int:
        """Current cache size."""
        return len(self._cache)

    @property
    def hit_rate(self) -> float:
        """Cache hit rate."""
        total = self._hits + self._misses
        return self._hits / total if total > 0 else 0.0

    @property
    def stats(self) -> Dict[str, Any]:
        """Cache statistics."""
        return {
            "size": self.size,
            "max_size": self._max_size,
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": self.hit_rate,
        }


class TrackingEngine:
    """Main tracking engine orchestrating all components."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize the tracking engine."""
        self.config = config or Config()
        self.events = EventEmitter()
        self.wallet_registry = WalletRegistry()
        self.signal_queue = SignalQueue()
        self.performance = PerformanceTracker()
        self.cache = CacheManager(
            max_size=self.config.cache.max_cache_size,
            default_ttl=self.config.cache.default_ttl_seconds,
        )
        self.transaction_buffer = TransactionBuffer(
            max_size=self.config.batch_size,
            flush_interval=self.config.polling_interval_seconds,
        )
        self._running = False
        self._paused = False
        self._start_time: Optional[float] = None
        self._transaction_count = 0
        self._signal_count = 0
        self._alert_count = 0
        self._error_count = 0
        self._handlers: Dict[str, List[Callable]] = defaultdict(list)
        self._process_callbacks: List[Callable] = []
        self._market_snapshot: Optional[MarketSnapshot] = None
        self._flow_paths: List[FlowPath] = []
        self._clusters: List[ClusterInfo] = []
        logger.info("TrackingEngine initialized")

    def start(self) -> None:
        """Start the tracking engine."""
        if self._running:
            logger.warning("Engine is already running")
            return
        self._running = True
        self._start_time = time.time()
        self.events.emit("engine:start", {"timestamp": datetime.now(timezone.utc)})
        logger.info("TrackingEngine started")

    def stop(self) -> None:
        """Stop the tracking engine."""
        if not self._running:
            logger.warning("Engine is not running")
            return
        self._running = False
        self.events.emit("engine:stop", {
            "uptime": self.uptime,
            "transactions": self._transaction_count,
            "signals": self._signal_count,
        })
        logger.info("TrackingEngine stopped")

    def pause(self) -> None:
        """Pause the tracking engine."""
        self._paused = True
        self.events.emit("engine:pause", None)

    def resume(self) -> None:
        """Resume the tracking engine."""
        self._paused = False
        self.events.emit("engine:resume", None)

    @property
    def is_running(self) -> bool:
        """Check if engine is running."""
        return self._running and not self._paused

    @property
    def uptime(self) -> float:
        """Get engine uptime in seconds."""
        if self._start_time:
            return time.time() - self._start_time
        return 0.0

    def process_transaction(self, transaction: Transaction) -> Optional[Signal]:
        """Process a single transaction and potentially generate signals."""
        self._transaction_count += 1
        self.performance.increment("transactions_processed")

        from_addr = transaction.from_address.lower()
        to_addr = transaction.to_address.lower()

        if self.config.is_wallet_ignored(from_addr) and self.config.is_wallet_ignored(to_addr):
            return None

        self.transaction_buffer.add(transaction)
        signal = self._analyze_transaction(transaction)

        if signal:
            self._signal_count += 1
            self.signal_queue.enqueue(signal)
            self.events.emit("signal:generated", signal)
            self.performance.increment("signals_generated")

        self.events.emit("transaction:processed", transaction)
        for callback in self._process_callbacks:
            try:
                callback(transaction, signal)
            except Exception as e:
                logger.error(f"Error in process callback: {e}")
                self._error_count += 1

        return signal

    def _analyze_transaction(self, transaction: Transaction) -> Optional[Signal]:
        """Analyze a transaction for signal generation."""
        thresholds = self.config.whale_thresholds

        if transaction.value_usd >= thresholds.min_transaction_usd:
            return self._create_whale_signal(transaction)

        from_wallet = self.wallet_registry.get(transaction.from_address)
        to_wallet = self.wallet_registry.get(transaction.to_address)

        if from_wallet and from_wallet.is_smart_money:
            return Signal(
                signal_type=SignalType.SMART_MONEY_MOVE,
                chain=transaction.chain,
                wallet_address=transaction.from_address,
                timestamp=transaction.timestamp,
                value_usd=transaction.value_usd,
                confidence=0.7,
                description=f"Smart money moved ${transaction.value_usd:,.2f}",
            )

        if to_wallet and to_wallet.is_smart_money:
            return Signal(
                signal_type=SignalType.SMART_MONEY_MOVE,
                chain=transaction.chain,
                wallet_address=transaction.to_address,
                timestamp=transaction.timestamp,
                value_usd=transaction.value_usd,
                confidence=0.65,
                description=f"Smart money received ${transaction.value_usd:,.2f}",
            )

        return None

    def _create_whale_signal(self, transaction: Transaction) -> Signal:
        """Create a whale-related signal."""
        if transaction.tx_type in (TransactionType.SWAP, TransactionType.TRANSFER):
            if transaction.value_usd >= self.config.whale_thresholds.accumulation_threshold_usd:
                signal_type = SignalType.LARGE_BUY
                confidence = min(0.9, transaction.value_usd / 1000000)
            elif transaction.value_usd >= self.config.whale_thresholds.distribution_threshold_usd:
                signal_type = SignalType.LARGE_SELL
                confidence = min(0.85, transaction.value_usd / 1000000)
            else:
                signal_type = SignalType.UNUSUAL_ACTIVITY
                confidence = 0.5
        else:
            signal_type = SignalType.UNUSUAL_ACTIVITY
            confidence = 0.4

        return Signal(
            signal_type=signal_type,
            chain=transaction.chain,
            wallet_address=transaction.from_address,
            timestamp=transaction.timestamp,
            value_usd=transaction.value_usd,
            confidence=confidence,
            description=f"Whale ${transaction.value_usd:,.0f} {transaction.tx_type.value} detected",
        )

    def process_batch(self, transactions: List[Transaction]) -> List[Signal]:
        """Process a batch of transactions."""
        signals = []
        self.performance.start_timer("batch_process")
        for tx in transactions:
            signal = self.process_transaction(tx)
            if signal:
                signals.append(signal)
        duration = self.performance.stop_timer("batch_process")
        logger.debug(f"Processed batch of {len(transactions)} in {duration:.3f}s")
        return signals

    def register_wallet(self, address: str, category: WalletCategory = WalletCategory.UNKNOWN, **kwargs) -> WalletProfile:
        """Register a wallet for tracking."""
        profile = create_wallet_profile(address, category=category, **kwargs)
        for key, value in kwargs.items():
            if hasattr(profile, key):
                setattr(profile, key, value)
        self.wallet_registry.register(profile)
        self.events.emit("wallet:registered", profile)
        return profile

    def unregister_wallet(self, address: str) -> bool:
        """Unregister a wallet."""
        result = self.wallet_registry.unregister(address)
        if result:
            self.events.emit("wallet:unregistered", address)
        return result

    def get_wallet(self, address: str) -> Optional[WalletProfile]:
        """Get wallet profile."""
        return self.wallet_registry.get(address)

    def generate_signal(
        self,
        signal_type: SignalType,
        confidence: float = 0.5,
        **kwargs,
    ) -> Signal:
        """Manually generate a signal."""
        signal = create_signal(signal_type, confidence=confidence, **kwargs)
        self.signal_queue.enqueue(signal)
        self._signal_count += 1
        self.events.emit("signal:generated", signal)
        return signal

    def get_active_signals(self) -> List[Signal]:
        """Get all active signals."""
        return self.signal_queue.get_active()

    def get_signals_by_type(self, signal_type: SignalType) -> List[Signal]:
        """Get signals by type."""
        return self.signal_queue.get_by_type(signal_type)

    def update_market_snapshot(self, snapshot: MarketSnapshot) -> None:
        """Update the current market snapshot."""
        self._market_snapshot = snapshot
        self.events.emit("market:updated", snapshot)

    def get_market_snapshot(self) -> Optional[MarketSnapshot]:
        """Get current market snapshot."""
        return self._market_snapshot

    def add_flow_path(self, flow_path: FlowPath) -> None:
        """Add a detected flow path."""
        self._flow_paths.append(flow_path)
        if flow_path.is_suspicious():
            self.events.emit("flow:suspicious", flow_path)
        self.performance.increment("flow_paths_detected")

    def get_flow_paths(self, min_value: float = 0) -> List[FlowPath]:
        """Get detected flow paths."""
        if min_value > 0:
            return [fp for fp in self._flow_paths if fp.total_value_usd >= min_value]
        return list(self._flow_paths)

    def add_cluster(self, cluster: ClusterInfo) -> None:
        """Add a detected wallet cluster."""
        self._clusters.append(cluster)
        self.events.emit("cluster:detected", cluster)

    def get_clusters(self) -> List[ClusterInfo]:
        """Get detected clusters."""
        return list(self._clusters)

    def on_transaction(self, callback: Callable) -> None:
        """Register a transaction processing callback."""
        self._process_callbacks.append(callback)

    def on(self, event: str, callback: Callable) -> None:
        """Register an event listener."""
        self.events.on(event, callback)

    def get_stats(self) -> Dict[str, Any]:
        """Get engine statistics."""
        return {
            "running": self._running,
            "paused": self._paused,
            "uptime_seconds": self.uptime,
            "total_transactions": self._transaction_count,
            "total_signals": self._signal_count,
            "total_alerts": self._alert_count,
            "total_errors": self._error_count,
            "wallet_count": self.wallet_registry.count,
            "signal_queue_size": self.signal_queue.size,
            "cache_stats": self.cache.stats,
            "buffer_stats": self.transaction_buffer.stats,
            "performance": self.performance.get_all_metrics(),
        }

    def get_top_wallets(self, limit: int = 10, sort_by: str = "score") -> List[WalletProfile]:
        """Get top wallets sorted by a metric."""
        wallets = self.wallet_registry.get_all()
        if sort_by == "score":
            wallets.sort(key=lambda w: w.score, reverse=True)
        elif sort_by == "volume":
            wallets.sort(key=lambda w: w.total_volume_usd, reverse=True)
        elif sort_by == "pnl":
            wallets.sort(key=lambda w: w.total_pnl, reverse=True)
        elif sort_by == "win_rate":
            wallets.sort(key=lambda w: w.win_rate, reverse=True)
        return wallets[:limit]

    def search_wallets(self, query: str) -> List[WalletProfile]:
        """Search wallets."""
        return self.wallet_registry.search(query)

    def get_engine_status(self) -> Dict[str, Any]:
        """Get detailed engine status."""
        return {
            "status": "running" if self._running else "stopped",
            "mode": "paused" if self._paused else "active",
            "config": {
                "chains": list(self.config.chains.keys()),
                "monitoring_mode": self.config.monitoring_mode.value,
                "max_concurrent": self.config.max_concurrent_monitors,
            },
            "stats": self.get_stats(),
            "wallets": self.wallet_registry.categories,
        }

    def reset(self) -> None:
        """Reset engine state."""
        self._transaction_count = 0
        self._signal_count = 0
        self._alert_count = 0
        self._error_count = 0
        self.signal_queue.clear()
        self.cache.clear()
        self.performance.reset()
        self.events.clear_history()
        self._flow_paths.clear()
        self._clusters.clear()
        logger.info("Engine reset")

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"TrackingEngine(running={self._running}, "
            f"wallets={self.wallet_registry.count}, "
            f"tx_count={self._transaction_count}, "
            f"signals={self._signal_count})"
        )
