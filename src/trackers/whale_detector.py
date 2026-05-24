"""Whale detection algorithms.

Identifies whale wallets and large transactions using various
heuristics including transaction size, portfolio value, supply
ownership, and behavioral patterns.
"""

import time
import logging
import math
import statistics
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple
from datetime import datetime, timezone, timedelta

from src.core.config import Config, WhaleThresholds
from src.core.models import (
    Transaction, WalletProfile, Token, TokenBalance,
    TransactionType, WalletCategory, ClusterInfo,
    MarketSnapshot, create_wallet_profile,
)

logger = logging.getLogger(__name__)


@dataclass
class WhaleAlert:
    """Alert generated when whale activity is detected."""
    wallet_address: str
    alert_type: str
    value_usd: float
    token_symbol: Optional[str] = None
    chain: str = "ethereum"
    timestamp: Optional[datetime] = None
    description: str = ""
    severity: str = "high"
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "wallet_address": self.wallet_address,
            "alert_type": self.alert_type,
            "value_usd": self.value_usd,
            "token_symbol": self.token_symbol,
            "chain": self.chain,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "description": self.description,
            "severity": self.severity,
        }


@dataclass
class WhaleProfile:
    """Extended whale profile with behavioral data."""
    address: str
    chain: str = "ethereum"
    category: str = "unknown"
    estimated_net_worth: float = 0.0
    total_transactions: int = 0
    first_seen: Optional[datetime] = None
    last_active: Optional[datetime] = None
    avg_transaction_size: float = 0.0
    max_transaction_size: float = 0.0
    preferred_tokens: List[str] = field(default_factory=list)
    preferred_protocols: List[str] = field(default_factory=list)
    accumulation_score: float = 0.0
    distribution_score: float = 0.0
    influence_score: float = 0.0
    stealth_score: float = 0.0
    cluster_id: Optional[str] = None
    labels: List[str] = field(default_factory=list)
    transaction_history: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def behavior_type(self) -> str:
        """Classify whale behavior."""
        if self.accumulation_score > 0.7:
            return "accumulator"
        elif self.distribution_score > 0.7:
            return "distributor"
        elif self.stealth_score > 0.7:
            return "stealth"
        elif self.influence_score > 0.7:
            return "influencer"
        return "neutral"

    @property
    def is_active_whale(self) -> bool:
        """Check if whale is recently active."""
        if self.last_active:
            days_since = (datetime.now(timezone.utc) - self.last_active).days
            return days_since <= 7
        return False


class WhaleDetector:
    """Detect and classify whale wallets and activities."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize whale detector."""
        self.config = config or Config()
        self.thresholds = self.config.whale_thresholds
        self._whale_profiles: Dict[str, WhaleProfile] = {}
        self._transaction_history: Dict[str, List[Transaction]] = defaultdict(list)
        self._volume_history: Dict[str, List[Tuple[datetime, float]]] = defaultdict(list)
        self._whale_alerts: List[WhaleAlert] = []
        self._clusters: Dict[str, ClusterInfo] = {}
        self._token_holders: Dict[str, Dict[str, float]] = defaultdict(dict)
        self._supply_data: Dict[str, float] = {}
        self._detection_count = 0
        self._false_positive_count = 0
        self._price_cache: Dict[str, float] = {}

    def analyze_transaction(self, transaction: Transaction) -> Optional[WhaleAlert]:
        """Analyze a transaction for whale activity."""
        from_addr = transaction.from_address.lower()
        to_addr = transaction.to_address.lower()

        self._transaction_history[from_addr].append(transaction)
        self._transaction_history[to_addr].append(transaction)

        alert = None

        if transaction.value_usd >= self.thresholds.min_transaction_usd:
            alert = self._detect_large_transaction(transaction)
        elif self._is_volume_spike(from_addr, transaction.value_usd):
            alert = WhaleAlert(
                wallet_address=from_addr,
                alert_type="volume_spike",
                value_usd=transaction.value_usd,
                chain=transaction.chain,
                timestamp=transaction.timestamp,
                description=f"Volume spike detected for {from_addr[:10]}...",
                severity="medium",
            )

        if alert:
            self._detection_count += 1
            self._whale_alerts.append(alert)
            self._update_whale_profile(transaction)
            if len(self._whale_alerts) > 10000:
                self._whale_alerts = self._whale_alerts[-5000:]

        return alert

    def _detect_large_transaction(self, transaction: Transaction) -> WhaleAlert:
        """Detect and classify a large transaction."""
        severity = "high"
        if transaction.value_usd >= self.thresholds.min_transaction_usd * 10:
            severity = "critical"
        elif transaction.value_usd >= self.thresholds.min_transaction_usd * 5:
            severity = "high"
        elif transaction.value_usd >= self.thresholds.min_transaction_usd * 2:
            severity = "medium"
        else:
            severity = "low"

        return WhaleAlert(
            wallet_address=transaction.from_address,
            alert_type="large_transaction",
            value_usd=transaction.value_usd,
            chain=transaction.chain,
            timestamp=transaction.timestamp,
            description=(
                f"Large transaction of ${transaction.value_usd:,.0f} "
                f"from {transaction.from_address[:10]}..."
            ),
            severity=severity,
            metadata={
                "tx_hash": transaction.tx_hash,
                "to_address": transaction.to_address,
                "tx_type": transaction.tx_type.value,
            },
        )

    def _is_volume_spike(self, address: str, value_usd: float) -> bool:
        """Check if transaction represents a volume spike."""
        history = self._transaction_history.get(address, [])
        if len(history) < 5:
            return False
        recent_values = [tx.value_usd for tx in history[-20:]]
        if not recent_values:
            return False
        avg_value = sum(recent_values) / len(recent_values)
        if avg_value > 0:
            return value_usd >= avg_value * self.thresholds.volume_spike_multiplier
        return False

    def _update_whale_profile(self, transaction: Transaction) -> None:
        """Update or create whale profile from transaction."""
        for addr in [transaction.from_address.lower(), transaction.to_address.lower()]:
            if addr not in self._whale_profiles:
                self._whale_profiles[addr] = WhaleProfile(
                    address=addr,
                    chain=transaction.chain,
                    first_seen=transaction.timestamp,
                )
            profile = self._whale_profiles[addr]
            profile.last_active = transaction.timestamp
            profile.total_transactions += 1
            profile.max_transaction_size = max(
                profile.max_transaction_size, transaction.value_usd
            )
            if profile.total_transactions > 0:
                total = sum(
                    tx.value_usd for tx in self._transaction_history.get(addr, [])
                )
                profile.avg_transaction_size = total / profile.total_transactions

    def detect_accumulation(
        self,
        address: str,
        time_window_hours: int = 24,
    ) -> Optional[WhaleAlert]:
        """Detect token accumulation patterns."""
        history = self._transaction_history.get(address.lower(), [])
        if not history:
            return None

        cutoff = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        recent = [tx for tx in history if tx.timestamp and tx.timestamp >= cutoff]

        buys = [
            tx for tx in recent
            if tx.to_address.lower() == address.lower()
            and tx.value_usd >= self.thresholds.min_transaction_usd * 0.1
        ]

        if len(buys) >= 3:
            total_buy_value = sum(tx.value_usd for tx in buys)
            if total_buy_value >= self.thresholds.accumulation_threshold_usd:
                if address.lower() in self._whale_profiles:
                    self._whale_profiles[address.lower()].accumulation_score = min(
                        1.0, total_buy_value / (self.thresholds.accumulation_threshold_usd * 5)
                    )
                return WhaleAlert(
                    wallet_address=address,
                    alert_type="accumulation",
                    value_usd=total_buy_value,
                    chain=buys[0].chain,
                    timestamp=buys[-1].timestamp,
                    description=(
                        f"Accumulation detected: {len(buys)} buys "
                        f"totaling ${total_buy_value:,.0f} in {time_window_hours}h"
                    ),
                    severity="high",
                )
        return None

    def detect_distribution(
        self,
        address: str,
        time_window_hours: int = 24,
    ) -> Optional[WhaleAlert]:
        """Detect token distribution patterns."""
        history = self._transaction_history.get(address.lower(), [])
        if not history:
            return None

        cutoff = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        recent = [tx for tx in history if tx.timestamp and tx.timestamp >= cutoff]

        sells = [
            tx for tx in recent
            if tx.from_address.lower() == address.lower()
            and tx.value_usd >= self.thresholds.min_transaction_usd * 0.1
        ]

        if len(sells) >= 3:
            total_sell_value = sum(tx.value_usd for tx in sells)
            if total_sell_value >= self.thresholds.distribution_threshold_usd:
                if address.lower() in self._whale_profiles:
                    self._whale_profiles[address.lower()].distribution_score = min(
                        1.0, total_sell_value / (self.thresholds.distribution_threshold_usd * 5)
                    )
                return WhaleAlert(
                    wallet_address=address,
                    alert_type="distribution",
                    value_usd=total_sell_value,
                    chain=sells[0].chain,
                    timestamp=sells[-1].timestamp,
                    description=(
                        f"Distribution detected: {len(sells)} sells "
                        f"totaling ${total_sell_value:,.0f} in {time_window_hours}h"
                    ),
                    severity="high",
                )
        return None

    def detect_clusters(
        self,
        transactions: List[Transaction],
        time_window_hours: int = 24,
    ) -> List[ClusterInfo]:
        """Detect coordinated whale activity clusters."""
        cutoff = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        recent = [tx for tx in transactions if tx.timestamp and tx.timestamp >= cutoff]

        address_interactions: Dict[str, Set[str]] = defaultdict(set)
        address_values: Dict[str, float] = defaultdict(float)

        for tx in recent:
            if tx.value_usd >= self.thresholds.min_transaction_usd:
                from_addr = tx.from_address.lower()
                to_addr = tx.to_address.lower()
                address_interactions[from_addr].add(to_addr)
                address_interactions[to_addr].add(from_addr)
                address_values[from_addr] += tx.value_usd
                address_values[to_addr] += tx.value_usd

        clusters = []
        visited: Set[str] = set()

        for addr in address_interactions:
            if addr in visited:
                continue
            cluster_wallets = self._find_connected(addr, address_interactions, visited)
            if len(cluster_wallets) >= self.thresholds.whale_cluster_min_size:
                total_value = sum(address_values.get(w, 0) for w in cluster_wallets)
                cluster = ClusterInfo(
                    wallets=list(cluster_wallets),
                    total_value_usd=total_value,
                    cluster_type="coordinated_whale",
                    detected_at=datetime.now(timezone.utc),
                )
                clusters.append(cluster)
                self._clusters[cluster.id] = cluster

        return clusters

    def _find_connected(
        self,
        start: str,
        graph: Dict[str, Set[str]],
        visited: Set[str],
    ) -> Set[str]:
        """Find all connected addresses using BFS."""
        queue = deque([start])
        connected = set()
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            connected.add(current)
            for neighbor in graph.get(current, set()):
                if neighbor not in visited:
                    queue.append(neighbor)
        return connected

    def classify_whale(self, address: str) -> str:
        """Classify a whale wallet by behavior."""
        profile = self._whale_profiles.get(address.lower())
        if not profile:
            return "unknown"
        return profile.behavior_type

    def get_whale_profile(self, address: str) -> Optional[WhaleProfile]:
        """Get whale profile for an address."""
        return self._whale_profiles.get(address.lower())

    def get_all_whales(self) -> List[WhaleProfile]:
        """Get all detected whale profiles."""
        return list(self._whale_profiles.values())

    def get_active_whales(self) -> List[WhaleProfile]:
        """Get recently active whale profiles."""
        return [w for w in self._whale_profiles.values() if w.is_active_whale]

    def get_whale_alerts(
        self,
        alert_type: Optional[str] = None,
        min_value: float = 0,
        limit: int = 100,
    ) -> List[WhaleAlert]:
        """Get whale alerts with optional filtering."""
        alerts = self._whale_alerts
        if alert_type:
            alerts = [a for a in alerts if a.alert_type == alert_type]
        if min_value > 0:
            alerts = [a for a in alerts if a.value_usd >= min_value]
        return alerts[-limit:]

    def calculate_whale_influence(
        self,
        address: str,
        token_address: str,
    ) -> float:
        """Calculate whale's influence on a token."""
        holders = self._token_holders.get(token_address.lower(), {})
        if not holders:
            return 0.0

        total_supply_held = sum(holders.values())
        whale_holding = holders.get(address.lower(), 0)

        if total_supply_held > 0:
            return whale_holding / total_supply_held
        return 0.0

    def update_token_holding(
        self,
        token_address: str,
        wallet_address: str,
        balance: float,
    ) -> None:
        """Update token holding data."""
        self._token_holders[token_address.lower()][wallet_address.lower()] = balance

    def set_token_supply(self, token_address: str, total_supply: float) -> None:
        """Set total supply for a token."""
        self._supply_data[token_address.lower()] = total_supply

    def get_top_holders(
        self,
        token_address: str,
        limit: int = 10,
    ) -> List[Tuple[str, float]]:
        """Get top holders for a token."""
        holders = self._token_holders.get(token_address.lower(), {})
        sorted_holders = sorted(holders.items(), key=lambda x: x[1], reverse=True)
        return sorted_holders[:limit]

    def detect_whale_dominance(
        self,
        token_address: str,
    ) -> List[Dict[str, Any]]:
        """Detect whales with significant token dominance."""
        holders = self._token_holders.get(token_address.lower(), {})
        total_supply = self._supply_data.get(token_address.lower(), 0)
        if not holders or total_supply <= 0:
            return []

        dominant = []
        for wallet, balance in holders.items():
            percent = (balance / total_supply) * 100
            if percent >= self.thresholds.min_token_supply_percent:
                dominant.append({
                    "wallet": wallet,
                    "balance": balance,
                    "percent": percent,
                    "is_dominant": percent >= 5.0,
                })

        return sorted(dominant, key=lambda x: x["percent"], reverse=True)

    def get_detection_stats(self) -> Dict[str, Any]:
        """Get detection statistics."""
        return {
            "total_whales": len(self._whale_profiles),
            "active_whales": len(self.get_active_whales()),
            "total_detections": self._detection_count,
            "false_positives": self._false_positive_count,
            "total_alerts": len(self._whale_alerts),
            "clusters_detected": len(self._clusters),
            "tokens_tracked": len(self._token_holders),
        }

    def reset(self) -> None:
        """Reset all detection state."""
        self._whale_profiles.clear()
        self._transaction_history.clear()
        self._volume_history.clear()
        self._whale_alerts.clear()
        self._clusters.clear()
        self._token_holders.clear()
        self._supply_data.clear()
        self._detection_count = 0
        self._false_positive_count = 0

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"WhaleDetector(whales={len(self._whale_profiles)}, "
            f"alerts={len(self._whale_alerts)}, "
            f"detections={self._detection_count})"
        )
