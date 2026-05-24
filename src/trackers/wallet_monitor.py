"""Wallet activity monitoring system.

Monitors blockchain wallets for transactions, balance changes,
and notable activities. Supports multiple chains and real-time tracking.
"""

import time
import logging
import hashlib
import threading
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple, Callable
from datetime import datetime, timezone, timedelta

from src.core.config import Config, ChainType, MonitoringMode
from src.core.models import (
    Transaction, WalletProfile, Token, TokenBalance,
    TransactionType, WalletCategory, PortfolioChange,
    create_transaction, create_wallet_profile,
)

logger = logging.getLogger(__name__)


@dataclass
class MonitoringState:
    """State of a monitored wallet."""
    address: str
    chain: str
    last_block: int = 0
    last_check: float = 0.0
    transaction_count: int = 0
    error_count: int = 0
    is_active: bool = True
    last_error: Optional[str] = None
    consecutive_errors: int = 0
    total_value_transferred: float = 0.0

    @property
    def error_rate(self) -> float:
        """Calculate error rate."""
        total = self.transaction_count + self.error_count
        return self.error_count / total if total > 0 else 0.0

    @property
    def should_retry(self) -> bool:
        """Check if monitoring should be retried after error."""
        return self.consecutive_errors < 5 and self.is_active


@dataclass
class TransactionFilter:
    """Filter for monitoring specific transaction types."""
    min_value_usd: float = 0.0
    max_value_usd: float = float("inf")
    tx_types: Optional[Set[TransactionType]] = None
    include_contracts: bool = True
    include_eoa: bool = True
    tokens: Optional[Set[str]] = None
    protocols: Optional[Set[str]] = None
    method_signatures: Optional[Set[str]] = None

    def matches(self, transaction: Transaction) -> bool:
        """Check if a transaction matches this filter."""
        if transaction.value_usd < self.min_value_usd:
            return False
        if transaction.value_usd > self.max_value_usd:
            return False
        if self.tx_types and transaction.tx_type not in self.tx_types:
            return False
        if self.protocols and transaction.protocol and transaction.protocol not in self.protocols:
            return False
        if self.method_signatures and transaction.method not in self.method_signatures:
            return False
        return True


@dataclass
class ActivityMetrics:
    """Aggregated activity metrics for a wallet."""
    total_transactions: int = 0
    total_incoming: int = 0
    total_outgoing: int = 0
    total_incoming_usd: float = 0.0
    total_outgoing_usd: float = 0.0
    unique_tokens: int = 0
    unique_protocols: int = 0
    unique_counterparties: int = 0
    avg_transaction_value: float = 0.0
    max_transaction_value: float = 0.0
    first_transaction_time: Optional[datetime] = None
    last_transaction_time: Optional[datetime] = None
    active_days: int = 0
    avg_daily_transactions: float = 0.0
    peak_daily_transactions: int = 0
    transactions_by_type: Dict[str, int] = field(default_factory=dict)
    transactions_by_protocol: Dict[str, int] = field(default_factory=dict)

    @property
    def net_flow(self) -> float:
        """Net flow (incoming - outgoing)."""
        return self.total_incoming_usd - self.total_outgoing_usd

    @property
    def flow_ratio(self) -> float:
        """Ratio of incoming to outgoing."""
        if self.total_outgoing_usd > 0:
            return self.total_incoming_usd / self.total_outgoing_usd
        return float("inf") if self.total_incoming_usd > 0 else 0.0

    @property
    def activity_span_days(self) -> int:
        """Number of days between first and last transaction."""
        if self.first_transaction_time and self.last_transaction_time:
            return max(1, (self.last_transaction_time - self.first_transaction_time).days + 1)
        return 0


class WalletMonitor:
    """Main wallet monitoring system."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize wallet monitor."""
        self.config = config or Config()
        self._states: Dict[str, MonitoringState] = {}
        self._filters: Dict[str, TransactionFilter] = {}
        self._transactions: Dict[str, List[Transaction]] = defaultdict(list)
        self._balance_history: Dict[str, List[Tuple[datetime, float]]] = defaultdict(list)
        self._callbacks: List[Callable] = []
        self._paused_wallets: Set[str] = set()
        self._lock = threading.Lock()
        self._total_monitored = 0
        self._total_transactions_seen = 0
        self._start_time = time.time()

    def add_wallet(
        self,
        address: str,
        chain: str = "ethereum",
        start_block: int = 0,
        filter_config: Optional[TransactionFilter] = None,
    ) -> MonitoringState:
        """Add a wallet to monitor."""
        key = self._make_key(address, chain)
        with self._lock:
            if key in self._states:
                logger.warning(f"Wallet {key} already being monitored")
                return self._states[key]

            state = MonitoringState(
                address=address.lower(),
                chain=chain,
                last_block=start_block,
                last_check=time.time(),
            )
            self._states[key] = state
            if filter_config:
                self._filters[key] = filter_config
            self._total_monitored += 1
            logger.info(f"Started monitoring wallet: {key}")
            return state

    def remove_wallet(self, address: str, chain: str = "ethereum") -> bool:
        """Remove a wallet from monitoring."""
        key = self._make_key(address, chain)
        with self._lock:
            if key in self._states:
                del self._states[key]
                self._filters.pop(key, None)
                self._transactions.pop(key, None)
                self._balance_history.pop(key, None)
                self._paused_wallets.discard(key)
                logger.info(f"Stopped monitoring wallet: {key}")
                return True
            return False

    def pause_wallet(self, address: str, chain: str = "ethereum") -> None:
        """Pause monitoring for a wallet."""
        key = self._make_key(address, chain)
        self._paused_wallets.add(key)

    def resume_wallet(self, address: str, chain: str = "ethereum") -> None:
        """Resume monitoring for a wallet."""
        key = self._make_key(address, chain)
        self._paused_wallets.discard(key)

    def is_monitoring(self, address: str, chain: str = "ethereum") -> bool:
        """Check if a wallet is being monitored."""
        key = self._make_key(address, chain)
        return key in self._states

    def get_state(self, address: str, chain: str = "ethereum") -> Optional[MonitoringState]:
        """Get monitoring state for a wallet."""
        key = self._make_key(address, chain)
        return self._states.get(key)

    def on_transaction(self, callback: Callable) -> None:
        """Register a callback for new transactions."""
        self._callbacks.append(callback)

    def ingest_transaction(self, transaction: Transaction) -> bool:
        """Ingest a new transaction for monitoring."""
        from_key = self._make_key(transaction.from_address, transaction.chain)
        to_key = self._make_key(transaction.to_address, transaction.chain)
        processed = False

        for key in [from_key, to_key]:
            if key in self._states and key not in self._paused_wallets:
                state = self._states[key]
                tx_filter = self._filters.get(key)

                if tx_filter and not tx_filter.matches(transaction):
                    continue

                self._transactions[key].append(transaction)
                state.transaction_count += 1
                state.last_check = time.time()
                state.total_value_transferred += transaction.value_usd
                self._total_transactions_seen += 1

                if transaction.block_number > state.last_block:
                    state.last_block = transaction.block_number

                if state.consecutive_errors > 0:
                    state.consecutive_errors = 0

                processed = True

        if processed:
            for callback in self._callbacks:
                try:
                    callback(transaction)
                except Exception as e:
                    logger.error(f"Transaction callback error: {e}")

        return processed

    def get_transactions(
        self,
        address: str,
        chain: str = "ethereum",
        limit: int = 100,
        offset: int = 0,
        tx_type: Optional[TransactionType] = None,
    ) -> List[Transaction]:
        """Get transactions for a monitored wallet."""
        key = self._make_key(address, chain)
        txs = self._transactions.get(key, [])
        if tx_type:
            txs = [t for t in txs if t.tx_type == tx_type]
        return txs[offset:offset + limit]

    def get_transaction_count(self, address: str, chain: str = "ethereum") -> int:
        """Get total transaction count for a wallet."""
        key = self._make_key(address, chain)
        state = self._states.get(key)
        return state.transaction_count if state else 0

    def record_balance(
        self,
        address: str,
        chain: str,
        balance_usd: float,
        timestamp: Optional[datetime] = None,
    ) -> None:
        """Record a balance snapshot for a wallet."""
        key = self._make_key(address, chain)
        ts = timestamp or datetime.now(timezone.utc)
        self._balance_history[key].append((ts, balance_usd))
        if len(self._balance_history[key]) > 1000:
            self._balance_history[key] = self._balance_history[key][-500:]

    def get_balance_history(
        self,
        address: str,
        chain: str = "ethereum",
        days: int = 30,
    ) -> List[Tuple[datetime, float]]:
        """Get balance history for a wallet."""
        key = self._make_key(address, chain)
        history = self._balance_history.get(key, [])
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        return [(ts, bal) for ts, bal in history if ts >= cutoff]

    def calculate_activity_metrics(
        self,
        address: str,
        chain: str = "ethereum",
    ) -> ActivityMetrics:
        """Calculate comprehensive activity metrics for a wallet."""
        key = self._make_key(address, chain)
        transactions = self._transactions.get(key, [])
        metrics = ActivityMetrics()

        if not transactions:
            return metrics

        metrics.total_transactions = len(transactions)
        tokens: Set[str] = set()
        protocols: Set[str] = set()
        counterparties: Set[str] = set()
        daily_counts: Dict[str, int] = defaultdict(int)

        for tx in transactions:
            if tx.from_address.lower() == address.lower():
                metrics.total_outgoing += 1
                metrics.total_outgoing_usd += tx.value_usd
                counterparties.add(tx.to_address.lower())
            else:
                metrics.total_incoming += 1
                metrics.total_incoming_usd += tx.value_usd
                counterparties.add(tx.from_address.lower())

            metrics.max_transaction_value = max(
                metrics.max_transaction_value, tx.value_usd
            )

            type_name = tx.tx_type.value
            metrics.transactions_by_type[type_name] = (
                metrics.transactions_by_type.get(type_name, 0) + 1
            )

            if tx.protocol:
                protocols.add(tx.protocol)
                metrics.transactions_by_protocol[tx.protocol] = (
                    metrics.transactions_by_protocol.get(tx.protocol, 0) + 1
                )

            for token_info in tx.tokens:
                if "symbol" in token_info:
                    tokens.add(token_info["symbol"])

            day_key = tx.timestamp.strftime("%Y-%m-%d") if tx.timestamp else "unknown"
            daily_counts[day_key] += 1

            if metrics.first_transaction_time is None:
                metrics.first_transaction_time = tx.timestamp
            metrics.last_transaction_time = tx.timestamp

        metrics.unique_tokens = len(tokens)
        metrics.unique_protocols = len(protocols)
        metrics.unique_counterparties = len(counterparties)
        metrics.active_days = len(daily_counts)

        if metrics.total_transactions > 0:
            total_value = metrics.total_incoming_usd + metrics.total_outgoing_usd
            metrics.avg_transaction_value = total_value / metrics.total_transactions

        if metrics.active_days > 0:
            metrics.avg_daily_transactions = metrics.total_transactions / metrics.active_days

        if daily_counts:
            metrics.peak_daily_transactions = max(daily_counts.values())

        return metrics

    def detect_inactive_wallets(self, inactive_hours: int = 24) -> List[str]:
        """Detect wallets that have been inactive."""
        inactive = []
        cutoff = time.time() - (inactive_hours * 3600)
        for key, state in self._states.items():
            if state.is_active and state.last_check < cutoff:
                inactive.append(key)
        return inactive

    def detect_high_activity_wallets(self, threshold_multiplier: float = 3.0) -> List[str]:
        """Detect wallets with unusually high activity."""
        if not self._states:
            return []
        avg_count = sum(
            s.transaction_count for s in self._states.values()
        ) / len(self._states)
        threshold = avg_count * threshold_multiplier
        return [
            key for key, state in self._states.items()
            if state.transaction_count > threshold
        ]

    def get_monitoring_summary(self) -> Dict[str, Any]:
        """Get summary of all monitoring activities."""
        active = sum(1 for s in self._states.values() if s.is_active)
        paused = len(self._paused_wallets)
        return {
            "total_wallets": len(self._states),
            "active_wallets": active,
            "paused_wallets": paused,
            "total_transactions_seen": self._total_transactions_seen,
            "uptime_seconds": time.time() - self._start_time,
            "chains": list(set(s.chain for s in self._states.values())),
            "wallets_with_errors": sum(
                1 for s in self._states.values() if s.error_count > 0
            ),
        }

    def get_wallets_by_chain(self, chain: str) -> List[str]:
        """Get all monitored wallets for a specific chain."""
        return [key for key, state in self._states.items() if state.chain == chain]

    def get_active_wallets(self) -> List[str]:
        """Get all active monitored wallets."""
        return [
            key for key, state in self._states.items()
            if state.is_active and key not in self._paused_wallets
        ]

    def clear_history(self, address: str, chain: str = "ethereum") -> None:
        """Clear transaction history for a wallet."""
        key = self._make_key(address, chain)
        self._transactions.pop(key, None)
        self._balance_history.pop(key, None)

    def update_filter(
        self,
        address: str,
        chain: str,
        filter_config: TransactionFilter,
    ) -> None:
        """Update the transaction filter for a wallet."""
        key = self._make_key(address, chain)
        self._filters[key] = filter_config

    def get_filter(self, address: str, chain: str = "ethereum") -> Optional[TransactionFilter]:
        """Get the transaction filter for a wallet."""
        key = self._make_key(address, chain)
        return self._filters.get(key)

    @staticmethod
    def _make_key(address: str, chain: str) -> str:
        """Create a unique key for address + chain combination."""
        return f"{chain}:{address.lower()}"

    @property
    def monitored_count(self) -> int:
        """Number of wallets being monitored."""
        return len(self._states)

    @property
    def total_transactions_seen(self) -> int:
        """Total transactions processed."""
        return self._total_transactions_seen

    def reset(self) -> None:
        """Reset all monitoring state."""
        self._states.clear()
        self._filters.clear()
        self._transactions.clear()
        self._balance_history.clear()
        self._paused_wallets.clear()
        self._total_transactions_seen = 0
        self._total_monitored = 0

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"WalletMonitor(wallets={len(self._states)}, "
            f"transactions={self._total_transactions_seen})"
        )
