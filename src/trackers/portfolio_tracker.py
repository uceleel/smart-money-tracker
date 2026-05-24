"""Portfolio tracking and composition analysis.

Tracks wallet portfolio compositions, monitors changes over time,
and provides insights into portfolio strategy and risk.
"""

import time
import logging
import math
import statistics
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple
from datetime import datetime, timezone, timedelta

from src.core.config import Config
from src.core.models import (
    Token, TokenBalance, WalletProfile, PortfolioChange,
    Transaction, TransactionType, WalletCategory,
    create_token, create_wallet_profile,
)

logger = logging.getLogger(__name__)


@dataclass
class PortfolioSnapshot:
    """Snapshot of a wallet's portfolio at a point in time."""
    wallet_address: str
    timestamp: datetime
    total_value_usd: float = 0.0
    balances: List[TokenBalance] = field(default_factory=list)
    chain: str = "ethereum"
    num_tokens: int = 0

    @property
    def top_holdings(self) -> List[TokenBalance]:
        """Top holdings sorted by value."""
        return sorted(self.balances, key=lambda b: b.value_usd, reverse=True)

    @property
    def concentration_index(self) -> float:
        """Herfindahl-Hirschman Index for concentration."""
        if not self.balances or self.total_value_usd <= 0:
            return 0
        shares = [b.value_usd / self.total_value_usd for b in self.balances]
        return sum(s ** 2 for s in shares)

    @property
    def is_concentrated(self) -> bool:
        """Check if portfolio is highly concentrated."""
        return self.concentration_index >= 0.25

    def get_allocation(self) -> Dict[str, float]:
        """Get percentage allocation by token."""
        if self.total_value_usd <= 0:
            return {}
        return {
            b.token.symbol: round((b.value_usd / self.total_value_usd) * 100, 2)
            for b in self.balances
            if b.value_usd > 0
        }


@dataclass
class PortfolioStrategy:
    """Detected portfolio strategy."""
    strategy_type: str = "unknown"  # diversified, concentrated, defi_yield, hodl, active_trader
    confidence: float = 0.0
    description: str = ""
    avg_hold_period_days: float = 0.0
    rebalance_frequency_days: float = 0.0
    risk_level: str = "medium"  # low, medium, high
    preferred_categories: List[str] = field(default_factory=list)
    diversification_score: float = 0.0


class PortfolioTracker:
    """Track and analyze wallet portfolios."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize portfolio tracker."""
        self.config = config or Config()
        self._portfolios: Dict[str, PortfolioSnapshot] = {}
        self._history: Dict[str, List[PortfolioSnapshot]] = defaultdict(list)
        self._changes: Dict[str, List[PortfolioChange]] = defaultdict(list)
        self._token_prices: Dict[str, float] = {}
        self._strategies: Dict[str, PortfolioStrategy] = {}
        self._alert_callbacks: List = []
        self._max_history_size = 1000

    def update_portfolio(
        self,
        wallet_address: str,
        balances: List[TokenBalance],
        chain: str = "ethereum",
        timestamp: Optional[datetime] = None,
    ) -> PortfolioSnapshot:
        """Update portfolio for a wallet."""
        key = wallet_address.lower()
        ts = timestamp or datetime.now(timezone.utc)
        total_value = sum(b.value_usd for b in balances)

        snapshot = PortfolioSnapshot(
            wallet_address=key,
            timestamp=ts,
            total_value_usd=total_value,
            balances=balances,
            chain=chain,
            num_tokens=len(balances),
        )

        previous = self._portfolios.get(key)
        if previous:
            changes = self._detect_changes(previous, snapshot)
            self._changes[key].extend(changes)
            for change in changes:
                self._notify_change(change)

        self._portfolios[key] = snapshot
        self._history[key].append(snapshot)
        if len(self._history[key]) > self._max_history_size:
            self._history[key] = self._history[key][-self._max_history_size:]

        return snapshot

    def get_portfolio(self, wallet_address: str) -> Optional[PortfolioSnapshot]:
        """Get current portfolio for a wallet."""
        return self._portfolios.get(wallet_address.lower())

    def get_history(
        self,
        wallet_address: str,
        days: int = 30,
    ) -> List[PortfolioSnapshot]:
        """Get portfolio history for a wallet."""
        key = wallet_address.lower()
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        return [
            s for s in self._history.get(key, [])
            if s.timestamp >= cutoff
        ]

    def get_changes(
        self,
        wallet_address: str,
        limit: int = 100,
    ) -> List[PortfolioChange]:
        """Get portfolio changes for a wallet."""
        key = wallet_address.lower()
        return self._changes.get(key, [])[-limit:]

    def _detect_changes(
        self,
        old: PortfolioSnapshot,
        new: PortfolioSnapshot,
    ) -> List[PortfolioChange]:
        """Detect changes between portfolio snapshots."""
        changes = []
        old_balances = {b.token.get_id(): b for b in old.balances}
        new_balances = {b.token.get_id(): b for b in new.balances}

        all_tokens = set(old_balances.keys()) | set(new_balances.keys())

        for token_id in all_tokens:
            old_bal = old_balances.get(token_id)
            new_bal = new_balances.get(token_id)

            old_amount = old_bal.balance if old_bal else 0
            new_amount = new_bal.balance if new_bal else 0
            old_value = old_bal.value_usd if old_bal else 0
            new_value = new_bal.value_usd if new_bal else 0

            if abs(new_amount - old_amount) < 1e-10:
                continue

            if new_amount > old_amount:
                change_type = "buy" if old_amount > 0 else "transfer_in"
            else:
                change_type = "sell" if new_amount > 0 else "transfer_out"

            token = new_bal.token if new_bal else (old_bal.token if old_bal else None)
            change = PortfolioChange(
                wallet_address=new.wallet_address,
                timestamp=new.timestamp,
                token=token,
                change_type=change_type,
                amount=abs(new_amount - old_amount),
                value_usd=abs(new_value - old_value),
                balance_before=old_amount,
                balance_after=new_amount,
                chain=new.chain,
            )
            changes.append(change)

        return changes

    def calculate_portfolio_metrics(self, wallet_address: str) -> Dict[str, Any]:
        """Calculate comprehensive portfolio metrics."""
        key = wallet_address.lower()
        snapshot = self._portfolios.get(key)
        if not snapshot:
            return {}

        history = self._history.get(key, [])
        allocation = snapshot.get_allocation()
        concentration = snapshot.concentration_index

        metrics = {
            "total_value_usd": snapshot.total_value_usd,
            "num_tokens": snapshot.num_tokens,
            "concentration_index": concentration,
            "is_concentrated": snapshot.is_concentrated,
            "allocation": allocation,
            "largest_holding": allocation[max(allocation, key=allocation.get)] if allocation else 0,
        }

        if len(history) >= 2:
            values = [s.total_value_usd for s in history]
            returns = [
                (values[i] - values[i - 1]) / values[i - 1]
                for i in range(1, len(values))
                if values[i - 1] > 0
            ]
            if returns:
                metrics["total_return_percent"] = ((values[-1] - values[0]) / values[0] * 100) if values[0] > 0 else 0
                metrics["volatility"] = statistics.stdev(returns) if len(returns) > 1 else 0
                metrics["max_drawdown"] = self._calculate_max_drawdown(values)
                metrics["avg_daily_return"] = statistics.mean(returns)

        return metrics

    def _calculate_max_drawdown(self, values: List[float]) -> float:
        """Calculate maximum drawdown from a series of values."""
        if not values:
            return 0.0
        peak = values[0]
        max_dd = 0.0
        for val in values:
            if val > peak:
                peak = val
            if peak > 0:
                dd = (peak - val) / peak
                max_dd = max(max_dd, dd)
        return max_dd

    def detect_strategy(self, wallet_address: str) -> PortfolioStrategy:
        """Detect the portfolio strategy of a wallet."""
        key = wallet_address.lower()
        snapshot = self._portfolios.get(key)
        history = self._history.get(key, [])
        changes = self._changes.get(key, [])

        if not snapshot:
            return PortfolioStrategy()

        strategy = PortfolioStrategy()
        allocation = snapshot.get_allocation()
        concentration = snapshot.concentration_index

        # Diversification analysis
        num_tokens = snapshot.num_tokens
        if num_tokens >= 20:
            strategy.diversification_score = 0.9
            strategy.strategy_type = "diversified"
        elif num_tokens >= 10:
            strategy.diversification_score = 0.7
            strategy.strategy_type = "semi_diversified"
        elif num_tokens >= 5:
            strategy.diversification_score = 0.5
            strategy.strategy_type = "moderate"
        else:
            strategy.diversification_score = 0.3
            strategy.strategy_type = "concentrated"

        # Trade frequency analysis
        if changes:
            recent_changes = [c for c in changes if c.timestamp and c.timestamp >= datetime.now(timezone.utc) - timedelta(days=30)]
            if len(recent_changes) > 50:
                strategy.strategy_type = "active_trader"
                strategy.risk_level = "high"
            elif len(recent_changes) < 5:
                strategy.strategy_type = "hodl"
                strategy.risk_level = "low"

        # Hold period analysis
        if len(history) >= 2:
            span = (history[-1].timestamp - history[0].timestamp).days
            if span > 0 and changes:
                strategy.avg_hold_period_days = span / max(1, len(changes))

        strategy.confidence = 0.6
        self._strategies[key] = strategy
        return strategy

    def detect_portfolio_drift(
        self,
        wallet_address: str,
        threshold_percent: float = 10.0,
    ) -> List[Dict[str, Any]]:
        """Detect significant portfolio allocation changes."""
        key = wallet_address.lower()
        history = self._history.get(key, [])
        if len(history) < 2:
            return []

        drifts = []
        old = history[-2]
        new = history[-1]

        old_alloc = old.get_allocation()
        new_alloc = new.get_allocation()

        all_tokens = set(old_alloc.keys()) | set(new_alloc.keys())
        for token in all_tokens:
            old_pct = old_alloc.get(token, 0)
            new_pct = new_alloc.get(token, 0)
            change = abs(new_pct - old_pct)
            if change >= threshold_percent:
                drifts.append({
                    "token": token,
                    "old_percent": old_pct,
                    "new_percent": new_pct,
                    "change_percent": change,
                    "direction": "increased" if new_pct > old_pct else "decreased",
                })

        return sorted(drifts, key=lambda x: x["change_percent"], reverse=True)

    def compare_portfolios(
        self,
        addresses: List[str],
    ) -> Dict[str, Dict[str, Any]]:
        """Compare multiple wallets' portfolios."""
        comparison = {}
        for addr in addresses:
            key = addr.lower()
            snapshot = self._portfolios.get(key)
            if snapshot:
                comparison[key] = {
                    "total_value_usd": snapshot.total_value_usd,
                    "num_tokens": snapshot.num_tokens,
                    "concentration": snapshot.concentration_index,
                    "allocation": snapshot.get_allocation(),
                }
        return comparison

    def find_common_holdings(
        self,
        addresses: List[str],
        min_common: int = 2,
    ) -> Dict[str, int]:
        """Find tokens commonly held across multiple wallets."""
        token_wallets: Dict[str, Set[str]] = defaultdict(set)
        for addr in addresses:
            key = addr.lower()
            snapshot = self._portfolios.get(key)
            if snapshot:
                for balance in snapshot.balances:
                    if balance.value_usd > 0:
                        token_wallets[balance.token.symbol].add(key)

        common = {
            token: len(wallets)
            for token, wallets in token_wallets.items()
            if len(wallets) >= min_common
        }
        return dict(sorted(common.items(), key=lambda x: x[1], reverse=True))

    def get_portfolio_value_history(
        self,
        wallet_address: str,
        days: int = 30,
    ) -> List[Tuple[datetime, float]]:
        """Get portfolio value over time."""
        key = wallet_address.lower()
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        return [
            (s.timestamp, s.total_value_usd)
            for s in self._history.get(key, [])
            if s.timestamp >= cutoff
        ]

    def update_token_price(self, token_id: str, price: float) -> None:
        """Update price for a token."""
        self._token_prices[token_id] = price

    def recalculate_portfolio_values(self, wallet_address: str) -> float:
        """Recalculate portfolio values with updated prices."""
        key = wallet_address.lower()
        snapshot = self._portfolios.get(key)
        if not snapshot:
            return 0.0

        total = 0.0
        for balance in snapshot.balances:
            token_id = balance.token.get_id()
            if token_id in self._token_prices:
                balance.token.price_usd = self._token_prices[token_id]
                balance.value_usd = balance.balance * balance.token.price_usd
            total += balance.value_usd

        snapshot.total_value_usd = total
        return total

    def on_change(self, callback) -> None:
        """Register a callback for portfolio changes."""
        self._alert_callbacks.append(callback)

    def _notify_change(self, change: PortfolioChange) -> None:
        """Notify about a portfolio change."""
        for cb in self._alert_callbacks:
            try:
                cb(change)
            except Exception as e:
                logger.error(f"Change callback error: {e}")

    def get_tracked_wallets(self) -> List[str]:
        """Get all tracked wallet addresses."""
        return list(self._portfolios.keys())

    def get_total_tracked_value(self) -> float:
        """Get total value across all tracked portfolios."""
        return sum(s.total_value_usd for s in self._portfolios.values())

    def get_statistics(self) -> Dict[str, Any]:
        """Get tracker statistics."""
        if not self._portfolios:
            return {"wallets_tracked": 0}

        values = [s.total_value_usd for s in self._portfolios.values()]
        return {
            "wallets_tracked": len(self._portfolios),
            "total_value_usd": sum(values),
            "avg_value_usd": statistics.mean(values),
            "median_value_usd": statistics.median(values),
            "total_snapshots": sum(len(h) for h in self._history.values()),
            "total_changes": sum(len(c) for c in self._changes.values()),
        }

    def remove_wallet(self, wallet_address: str) -> bool:
        """Remove a wallet from tracking."""
        key = wallet_address.lower()
        if key in self._portfolios:
            del self._portfolios[key]
            self._history.pop(key, None)
            self._changes.pop(key, None)
            self._strategies.pop(key, None)
            return True
        return False

    def reset(self) -> None:
        """Reset all tracking data."""
        self._portfolios.clear()
        self._history.clear()
        self._changes.clear()
        self._strategies.clear()
        self._token_prices.clear()

    def __repr__(self) -> str:
        """String representation."""
        return f"PortfolioTracker(wallets={len(self._portfolios)})"
