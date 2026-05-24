"""Profitability analysis for tracked wallets.

Analyzes trading performance including ROI, win rate, Sharpe ratio,
drawdown, profit factor, and consistency metrics.
"""

import math
import logging
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Tuple
from datetime import datetime, timezone, timedelta

from src.core.config import Config, ProfitConfig
from src.core.models import (
    Trade, WalletProfile, Token, TokenBalance,
    TransactionType, WalletCategory, PortfolioChange,
)

logger = logging.getLogger(__name__)


@dataclass
class ProfitMetrics:
    """Comprehensive profit metrics for a wallet."""
    total_trades: int = 0
    winning_trades: int = 0
    losing_trades: int = 0
    breakeven_trades: int = 0
    total_realized_pnl: float = 0.0
    total_unrealized_pnl: float = 0.0
    gross_profit: float = 0.0
    gross_loss: float = 0.0
    largest_win: float = 0.0
    largest_loss: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    avg_trade_pnl: float = 0.0
    median_trade_pnl: float = 0.0
    win_rate: float = 0.0
    loss_rate: float = 0.0
    roi_percent: float = 0.0
    annualized_roi: float = 0.0
    sharpe_ratio: float = 0.0
    sortino_ratio: float = 0.0
    calmar_ratio: float = 0.0
    max_drawdown_percent: float = 0.0
    max_drawdown_duration_days: int = 0
    profit_factor: float = 0.0
    expectancy: float = 0.0
    kelly_criterion: float = 0.0
    recovery_factor: float = 0.0
    payoff_ratio: float = 0.0
    avg_hold_time_hours: float = 0.0
    median_hold_time_hours: float = 0.0
    avg_slippage_percent: float = 0.0
    total_fees_usd: float = 0.0
    consistency_score: float = 0.0
    volatility: float = 0.0
    best_period_return: float = 0.0
    worst_period_return: float = 0.0
    consecutive_wins_max: int = 0
    consecutive_losses_max: int = 0
    active_days: int = 0
    trades_per_day: float = 0.0
    pnl_by_token: Dict[str, float] = field(default_factory=dict)
    pnl_by_protocol: Dict[str, float] = field(default_factory=dict)
    returns_series: List[float] = field(default_factory=list)

    @property
    def net_pnl(self) -> float:
        """Net P&L (realized + unrealized - fees)."""
        return self.total_realized_pnl + self.total_unrealized_pnl - self.total_fees_usd

    @property
    def is_profitable(self) -> bool:
        """Check if overall profitable."""
        return self.total_realized_pnl > 0

    @property
    def risk_reward_ratio(self) -> float:
        """Risk/reward ratio."""
        if self.avg_loss < 0:
            return abs(self.avg_win / self.avg_loss)
        return float("inf") if self.avg_win > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "total_trades": self.total_trades,
            "winning_trades": self.winning_trades,
            "losing_trades": self.losing_trades,
            "win_rate": self.win_rate,
            "total_realized_pnl": self.total_realized_pnl,
            "roi_percent": self.roi_percent,
            "sharpe_ratio": self.sharpe_ratio,
            "max_drawdown_percent": self.max_drawdown_percent,
            "profit_factor": self.profit_factor,
            "expectancy": self.expectancy,
            "avg_hold_time_hours": self.avg_hold_time_hours,
            "consistency_score": self.consistency_score,
            "net_pnl": self.net_pnl,
        }


class ProfitAnalyzer:
    """Analyze profitability of wallet trading activity."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize profit analyzer."""
        self.config = config or Config()
        self.profit_config = self.config.profit_config
        self._wallet_trades: Dict[str, List[Trade]] = defaultdict(list)
        self._metrics_cache: Dict[str, ProfitMetrics] = {}
        self._rankings: Dict[str, int] = {}
        self._benchmark_returns: List[float] = []
        self._risk_free_rate = 0.04  # 4% annual

    def add_trade(self, wallet_address: str, trade: Trade) -> None:
        """Add a trade for a wallet."""
        key = wallet_address.lower()
        self._wallet_trades[key].append(trade)
        self._metrics_cache.pop(key, None)

    def add_trades(self, wallet_address: str, trades: List[Trade]) -> None:
        """Add multiple trades for a wallet."""
        key = wallet_address.lower()
        self._wallet_trades[key].extend(trades)
        self._metrics_cache.pop(key, None)

    def get_trades(
        self,
        wallet_address: str,
        limit: int = 0,
        offset: int = 0,
    ) -> List[Trade]:
        """Get trades for a wallet."""
        key = wallet_address.lower()
        trades = self._wallet_trades.get(key, [])
        if limit > 0:
            return trades[offset:offset + limit]
        return trades[offset:]

    def analyze_wallet(self, wallet_address: str) -> ProfitMetrics:
        """Perform comprehensive profit analysis for a wallet."""
        key = wallet_address.lower()
        if key in self._metrics_cache:
            return self._metrics_cache[key]

        trades = self._wallet_trades.get(key, [])
        metrics = ProfitMetrics()

        if not trades:
            self._metrics_cache[key] = metrics
            return metrics

        valid_trades = [t for t in trades if t.pnl_usd != 0 or t.value_usd > 0]
        if not valid_trades:
            self._metrics_cache[key] = metrics
            return metrics

        self._calculate_basic_metrics(metrics, valid_trades)
        self._calculate_risk_metrics(metrics, valid_trades)
        self._calculate_advanced_metrics(metrics, valid_trades)
        self._calculate_time_metrics(metrics, valid_trades)
        self._calculate_categorization(metrics, valid_trades)

        self._metrics_cache[key] = metrics
        return metrics

    def _calculate_basic_metrics(self, metrics: ProfitMetrics, trades: List[Trade]) -> None:
        """Calculate basic profit metrics."""
        metrics.total_trades = len(trades)

        pnls = [t.pnl_usd for t in trades]
        metrics.winning_trades = sum(1 for p in pnls if p > 0)
        metrics.losing_trades = sum(1 for p in pnls if p < 0)
        metrics.breakeven_trades = sum(1 for p in pnls if p == 0)

        metrics.total_realized_pnl = sum(pnls)
        metrics.gross_profit = sum(p for p in pnls if p > 0)
        metrics.gross_loss = abs(sum(p for p in pnls if p < 0))

        if pnls:
            metrics.largest_win = max(pnls)
            metrics.largest_loss = min(pnls)
            metrics.avg_trade_pnl = statistics.mean(pnls)
            metrics.median_trade_pnl = statistics.median(pnls)

        if metrics.winning_trades > 0:
            winning_pnls = [p for p in pnls if p > 0]
            metrics.avg_win = statistics.mean(winning_pnls)

        if metrics.losing_trades > 0:
            losing_pnls = [p for p in pnls if p < 0]
            metrics.avg_loss = statistics.mean(losing_pnls)

        if metrics.total_trades > 0:
            metrics.win_rate = metrics.winning_trades / metrics.total_trades
            metrics.loss_rate = metrics.losing_trades / metrics.total_trades

        total_value = sum(t.value_usd for t in trades if t.value_usd > 0)
        if total_value > 0:
            metrics.roi_percent = (metrics.total_realized_pnl / total_value) * 100

    def _calculate_risk_metrics(self, metrics: ProfitMetrics, trades: List[Trade]) -> None:
        """Calculate risk-adjusted metrics."""
        pnls = [t.pnl_usd for t in trades]
        if len(pnls) < 2:
            return

        returns = []
        for t in trades:
            if t.value_usd > 0:
                returns.append(t.pnl_usd / t.value_usd)

        if not returns:
            return

        metrics.returns_series = returns
        mean_return = statistics.mean(returns)
        std_return = statistics.stdev(returns) if len(returns) > 1 else 0
        metrics.volatility = std_return

        # Sharpe Ratio
        daily_rf = self._risk_free_rate / 365
        if std_return > 0:
            metrics.sharpe_ratio = (mean_return - daily_rf) / std_return
            metrics.sharpe_ratio *= math.sqrt(365)  # Annualize

        # Sortino Ratio
        downside_returns = [r for r in returns if r < 0]
        if downside_returns:
            downside_std = statistics.stdev(downside_returns) if len(downside_returns) > 1 else abs(statistics.mean(downside_returns))
            if downside_std > 0:
                metrics.sortino_ratio = (mean_return - daily_rf) / downside_std
                metrics.sortino_ratio *= math.sqrt(365)

        # Max Drawdown
        cumulative = []
        running = 1.0
        for r in returns:
            running *= (1 + r)
            cumulative.append(running)

        peak = cumulative[0]
        max_dd = 0
        for val in cumulative:
            if val > peak:
                peak = val
            dd = (peak - val) / peak
            if dd > max_dd:
                max_dd = dd

        metrics.max_drawdown_percent = max_dd * 100

        # Calmar Ratio
        if metrics.max_drawdown_percent > 0:
            annualized_return = mean_return * 365
            metrics.calmar_ratio = annualized_return / (metrics.max_drawdown_percent / 100)

        # Profit Factor
        if metrics.gross_loss > 0:
            metrics.profit_factor = metrics.gross_profit / metrics.gross_loss
        else:
            metrics.profit_factor = float("inf") if metrics.gross_profit > 0 else 0

        # Recovery Factor
        if metrics.max_drawdown_percent > 0:
            metrics.recovery_factor = metrics.total_realized_pnl / (metrics.max_drawdown_percent / 100 * sum(t.value_usd for t in trades if t.value_usd > 0) / len(trades))

    def _calculate_advanced_metrics(self, metrics: ProfitMetrics, trades: List[Trade]) -> None:
        """Calculate advanced performance metrics."""
        # Expectancy
        if metrics.total_trades > 0:
            win_prob = metrics.win_rate
            loss_prob = metrics.loss_rate
            metrics.expectancy = (
                win_prob * metrics.avg_win + loss_prob * metrics.avg_loss
            )

        # Kelly Criterion
        if metrics.avg_loss < 0 and metrics.win_rate > 0:
            win_loss_ratio = abs(metrics.avg_win / metrics.avg_loss)
            metrics.kelly_criterion = (
                (win_loss_ratio * metrics.win_rate - loss_prob) / win_loss_ratio
            ) if loss_prob is not None else 0
            if metrics.kelly_criterion is None:
                metrics.kelly_criterion = 0

        # Payoff Ratio
        if metrics.avg_loss < 0:
            metrics.payoff_ratio = abs(metrics.avg_win / metrics.avg_loss)

        # Consecutive wins/losses
        pnls = [t.pnl_usd for t in trades]
        current_wins = 0
        current_losses = 0
        for p in pnls:
            if p > 0:
                current_wins += 1
                current_losses = 0
                metrics.consecutive_wins_max = max(metrics.consecutive_wins_max, current_wins)
            elif p < 0:
                current_losses += 1
                current_wins = 0
                metrics.consecutive_losses_max = max(metrics.consecutive_losses_max, current_losses)
            else:
                current_wins = 0
                current_losses = 0

        # Total fees
        metrics.total_fees_usd = sum(t.fee_usd for t in trades)

    def _calculate_time_metrics(self, metrics: ProfitMetrics, trades: List[Trade]) -> None:
        """Calculate time-based metrics."""
        hold_times = []
        for t in trades:
            if t.hold_time_hours is not None and t.hold_time_hours > 0:
                hold_times.append(t.hold_time_hours)

        if hold_times:
            metrics.avg_hold_time_hours = statistics.mean(hold_times)
            metrics.median_hold_time_hours = statistics.median(hold_times)

        timestamps = [t.timestamp for t in trades if t.timestamp]
        if timestamps:
            first = min(timestamps)
            last = max(timestamps)
            span_days = max(1, (last - first).days + 1)
            metrics.active_days = span_days
            metrics.trades_per_day = metrics.total_trades / span_days

            if span_days > 365:
                annualized = (1 + metrics.roi_percent / 100) ** (365 / span_days) - 1
                metrics.annualized_roi = annualized * 100
            else:
                metrics.annualized_roi = metrics.roi_percent

    def _calculate_categorization(self, metrics: ProfitMetrics, trades: List[Trade]) -> None:
        """Calculate token and protocol categorization."""
        for t in trades:
            if t.token_out:
                key = t.token_out.symbol
                metrics.pnl_by_token[key] = metrics.pnl_by_token.get(key, 0) + t.pnl_usd
            if t.protocol:
                metrics.pnl_by_protocol[t.protocol] = (
                    metrics.pnl_by_protocol.get(t.protocol, 0) + t.pnl_usd
                )

        # Consistency score
        if metrics.returns_series and len(metrics.returns_series) >= 5:
            windows = []
            window_size = min(7, len(metrics.returns_series) // 2)
            for i in range(0, len(metrics.returns_series) - window_size + 1, window_size):
                window = metrics.returns_series[i:i + window_size]
                windows.append(sum(window))

            if len(windows) >= 2:
                positive_windows = sum(1 for w in windows if w > 0)
                metrics.consistency_score = positive_windows / len(windows)

        # Period returns
        if metrics.returns_series:
            chunk_size = max(1, len(metrics.returns_series) // 4)
            period_returns = []
            for i in range(0, len(metrics.returns_series), chunk_size):
                chunk = metrics.returns_series[i:i + chunk_size]
                period_returns.append(sum(chunk))
            if period_returns:
                metrics.best_period_return = max(period_returns)
                metrics.worst_period_return = min(period_returns)

    def rank_wallets(self) -> List[Tuple[str, float]]:
        """Rank all analyzed wallets by composite score."""
        scores = []
        for address in self._wallet_trades:
            metrics = self.analyze_wallet(address)
            score = self._calculate_composite_score(metrics)
            scores.append((address, score))

        scores.sort(key=lambda x: x[1], reverse=True)
        self._rankings = {addr: rank + 1 for rank, (addr, _) in enumerate(scores)}
        return scores

    def _calculate_composite_score(self, metrics: ProfitMetrics) -> float:
        """Calculate a composite performance score."""
        if metrics.total_trades < self.profit_config.min_trades_for_analysis:
            return 0.0

        score = 0.0

        # Win rate contribution (0-25)
        score += min(25, metrics.win_rate * 30)

        # ROI contribution (0-25)
        score += min(25, max(0, metrics.roi_percent / 4))

        # Sharpe ratio contribution (0-20)
        score += min(20, max(0, metrics.sharpe_ratio * 7))

        # Profit factor contribution (0-15)
        if metrics.profit_factor != float("inf"):
            score += min(15, max(0, metrics.profit_factor * 5))

        # Consistency contribution (0-15)
        score += metrics.consistency_score * 15

        return round(score, 2)

    def get_wallet_rank(self, wallet_address: str) -> Optional[int]:
        """Get the rank of a specific wallet."""
        if not self._rankings:
            self.rank_wallets()
        return self._rankings.get(wallet_address.lower())

    def compare_wallets(self, addresses: List[str]) -> Dict[str, Dict[str, Any]]:
        """Compare multiple wallets' performance."""
        comparison = {}
        for addr in addresses:
            metrics = self.analyze_wallet(addr)
            comparison[addr.lower()] = metrics.to_dict()
        return comparison

    def get_top_performers(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get top performing wallets."""
        rankings = self.rank_wallets()
        performers = []
        for address, score in rankings[:limit]:
            metrics = self.analyze_wallet(address)
            performers.append({
                "address": address,
                "score": score,
                "rank": self._rankings.get(address),
                **metrics.to_dict(),
            })
        return performers

    def get_wallet_summary(self, wallet_address: str) -> Dict[str, Any]:
        """Get a summary of wallet performance."""
        metrics = self.analyze_wallet(wallet_address)
        rank = self.get_wallet_rank(wallet_address)
        return {
            "address": wallet_address,
            "rank": rank,
            "total_trades": metrics.total_trades,
            "win_rate": metrics.win_rate,
            "roi_percent": metrics.roi_percent,
            "total_pnl": metrics.total_realized_pnl,
            "sharpe_ratio": metrics.sharpe_ratio,
            "max_drawdown": metrics.max_drawdown_percent,
            "profit_factor": metrics.profit_factor,
            "consistency": metrics.consistency_score,
            "is_profitable": metrics.is_profitable,
            "grade": self._get_performance_grade(metrics),
        }

    def _get_performance_grade(self, metrics: ProfitMetrics) -> str:
        """Get a letter grade for performance."""
        if metrics.total_trades < 5:
            return "N/A"
        score = self._calculate_composite_score(metrics)
        if score >= 80:
            return "S"
        elif score >= 65:
            return "A"
        elif score >= 50:
            return "B"
        elif score >= 35:
            return "C"
        elif score >= 20:
            return "D"
        return "F"

    def detect_outperformers(
        self,
        min_trades: int = 10,
        min_roi: float = 50,
    ) -> List[Dict[str, Any]]:
        """Detect wallets that significantly outperform."""
        outperformers = []
        for address in self._wallet_trades:
            metrics = self.analyze_wallet(address)
            if (
                metrics.total_trades >= min_trades
                and metrics.roi_percent >= min_roi
                and metrics.win_rate >= 0.6
            ):
                outperformers.append({
                    "address": address,
                    "roi_percent": metrics.roi_percent,
                    "win_rate": metrics.win_rate,
                    "sharpe_ratio": metrics.sharpe_ratio,
                    "total_trades": metrics.total_trades,
                })
        return sorted(outperformers, key=lambda x: x["roi_percent"], reverse=True)

    def get_statistics(self) -> Dict[str, Any]:
        """Get analyzer statistics."""
        all_metrics = []
        for address in self._wallet_trades:
            all_metrics.append(self.analyze_wallet(address))

        if not all_metrics:
            return {"wallets_analyzed": 0}

        profitable = sum(1 for m in all_metrics if m.is_profitable)
        avg_win_rate = statistics.mean([m.win_rate for m in all_metrics if m.total_trades > 0])
        avg_roi = statistics.mean([m.roi_percent for m in all_metrics if m.total_trades > 0])

        return {
            "wallets_analyzed": len(all_metrics),
            "profitable_wallets": profitable,
            "avg_win_rate": avg_win_rate,
            "avg_roi_percent": avg_roi,
            "total_trades": sum(m.total_trades for m in all_metrics),
        }

    def reset(self) -> None:
        """Reset all analysis data."""
        self._wallet_trades.clear()
        self._metrics_cache.clear()
        self._rankings.clear()

    def __repr__(self) -> str:
        """String representation."""
        return f"ProfitAnalyzer(wallets={len(self._wallet_trades)})"
