"""Data models and schemas for SmartMoneyTracker.

Defines all data structures used across the system including
transactions, wallets, tokens, trades, alerts, and signals.
"""

import time
import uuid
import hashlib
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple
from enum import Enum
from datetime import datetime, timezone


class TransactionType(Enum):
    """Types of blockchain transactions."""
    TRANSFER = "transfer"
    SWAP = "swap"
    ADD_LIQUIDITY = "add_liquidity"
    REMOVE_LIQUIDITY = "remove_liquidity"
    BORROW = "borrow"
    REPAY = "repay"
    STAKE = "stake"
    UNSTAKE = "unstake"
    BRIDGE = "bridge"
    MINT = "mint"
    BURN = "burn"
    APPROVE = "approve"
    NFT_BUY = "nft_buy"
    NFT_SELL = "nft_sell"
    NFT_MINT = "nft_mint"
    UNKNOWN = "unknown"


class WalletCategory(Enum):
    """Categories of wallets."""
    WHALE = "whale"
    SMART_MONEY = "smart_money"
    RETAIL = "retail"
    BOT = "bot"
    EXCHANGE = "exchange"
    DEFI = "defi"
    PROTOCOL = "protocol"
    BRIDGE = "bridge"
    DEX = "dex"
    UNKNOWN = "unknown"


class SignalType(Enum):
    """Types of trading signals."""
    ACCUMULATION = "accumulation"
    DISTRIBUTION = "distribution"
    LARGE_BUY = "large_buy"
    LARGE_SELL = "large_sell"
    NEW_WHALE_ENTRY = "new_whale_entry"
    SMART_MONEY_MOVE = "smart_money_move"
    UNUSUAL_ACTIVITY = "unusual_activity"
    FLOW_REVERSAL = "flow_reversal"
    CLUSTER_ACTIVITY = "cluster_activity"
    TOKEN_LAUNCH = "token_launch"
    LIQUIDITY_EVENT = "liquidity_event"
    BRIDGE_INFLOW = "bridge_inflow"
    BRIDGE_OUTFLOW = "bridge_outflow"


class AlertStatus(Enum):
    """Alert delivery status."""
    PENDING = "pending"
    SENT = "sent"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"
    COOLDOWN = "cooldown"


class FlowDirection(Enum):
    """Direction of token flow."""
    INFLOW = "inflow"
    OUTFLOW = "outflow"
    INTERNAL = "internal"


@dataclass
class Token:
    """Represents a blockchain token."""
    address: str
    symbol: str
    name: str
    decimals: int = 18
    chain: str = "ethereum"
    price_usd: float = 0.0
    market_cap: float = 0.0
    volume_24h: float = 0.0
    price_change_24h: float = 0.0
    total_supply: float = 0.0
    circulating_supply: float = 0.0
    liquidity: float = 0.0
    coingecko_id: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    is_verified: bool = False
    created_at: Optional[datetime] = None
    last_updated: Optional[datetime] = None

    @property
    def fdv(self) -> float:
        """Fully diluted valuation."""
        if self.total_supply > 0 and self.price_usd > 0:
            return self.total_supply * self.price_usd
        return self.market_cap

    @property
    def volume_to_mcap_ratio(self) -> float:
        """Volume to market cap ratio."""
        if self.market_cap > 0:
            return self.volume_24h / self.market_cap
        return 0.0

    def get_id(self) -> str:
        """Get unique identifier for token."""
        return f"{self.chain}:{self.address.lower()}"

    def __hash__(self) -> int:
        return hash((self.chain, self.address.lower()))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Token):
            return NotImplemented
        return self.chain == other.chain and self.address.lower() == other.address.lower()


@dataclass
class TokenBalance:
    """Token balance in a wallet."""
    token: Token
    balance: float
    value_usd: float = 0.0
    avg_buy_price: float = 0.0
    first_seen: Optional[datetime] = None
    last_updated: Optional[datetime] = None

    @property
    def pnl_percent(self) -> float:
        """Calculate P&L percentage."""
        if self.avg_buy_price > 0:
            return ((self.token.price_usd - self.avg_buy_price) / self.avg_buy_price) * 100
        return 0.0

    @property
    def pnl_usd(self) -> float:
        """Calculate P&L in USD."""
        if self.avg_buy_price > 0 and self.balance > 0:
            cost_basis = self.avg_buy_price * self.balance
            return self.value_usd - cost_basis
        return 0.0


@dataclass
class Transaction:
    """Represents a blockchain transaction."""
    tx_hash: str
    chain: str
    block_number: int
    timestamp: datetime
    from_address: str
    to_address: str
    value_usd: float = 0.0
    gas_used: int = 0
    gas_price: int = 0
    gas_cost_usd: float = 0.0
    tx_type: TransactionType = TransactionType.UNKNOWN
    method: str = ""
    status: bool = True
    tokens: List[Dict[str, Any]] = field(default_factory=list)
    protocol: Optional[str] = None
    label: Optional[str] = None
    raw_data: Optional[Dict[str, Any]] = None

    @property
    def gas_cost_eth(self) -> float:
        """Gas cost in native token."""
        return (self.gas_used * self.gas_price) / 1e18

    @property
    def is_incoming(self) -> bool:
        """Check if this is an incoming transaction."""
        return self.value_usd > 0

    def get_id(self) -> str:
        """Get unique identifier."""
        return f"{self.chain}:{self.tx_hash}"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "tx_hash": self.tx_hash,
            "chain": self.chain,
            "block_number": self.block_number,
            "timestamp": self.timestamp.isoformat(),
            "from_address": self.from_address,
            "to_address": self.to_address,
            "value_usd": self.value_usd,
            "gas_used": self.gas_used,
            "gas_price": self.gas_price,
            "tx_type": self.tx_type.value,
            "method": self.method,
            "status": self.status,
            "protocol": self.protocol,
        }


@dataclass
class Trade:
    """Represents a completed trade."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    wallet_address: str = ""
    chain: str = "ethereum"
    tx_hash: str = ""
    timestamp: Optional[datetime] = None
    token_in: Optional[Token] = None
    token_out: Optional[Token] = None
    amount_in: float = 0.0
    amount_out: float = 0.0
    value_usd: float = 0.0
    price_in_usd: float = 0.0
    price_out_usd: float = 0.0
    fee_usd: float = 0.0
    slippage_percent: float = 0.0
    protocol: str = ""
    trade_type: TransactionType = TransactionType.SWAP
    is_profitable: Optional[bool] = None
    pnl_usd: float = 0.0
    pnl_percent: float = 0.0
    hold_time_hours: Optional[float] = None
    tags: List[str] = field(default_factory=list)

    @property
    def net_value_usd(self) -> float:
        """Net value after fees."""
        return self.value_usd - self.fee_usd

    @property
    def is_buy(self) -> bool:
        """Check if this is a buy trade."""
        if self.token_in and self.token_in.symbol in ("ETH", "BNB", "MATIC", "AVAX", "SOL"):
            return True
        if self.token_out and self.token_out.symbol in ("ETH", "BNB", "MATIC", "AVAX", "SOL"):
            return False
        return self.amount_out > 0

    def calculate_pnl(self, current_price: float) -> float:
        """Calculate P&L based on current price."""
        if self.token_out and self.amount_out > 0:
            current_value = self.amount_out * current_price
            return current_value - self.value_usd
        return 0.0


@dataclass
class WalletProfile:
    """Profile of a tracked wallet."""
    address: str
    chain: str = "ethereum"
    label: Optional[str] = None
    category: WalletCategory = WalletCategory.UNKNOWN
    first_seen: Optional[datetime] = None
    last_active: Optional[datetime] = None
    total_transactions: int = 0
    total_volume_usd: float = 0.0
    portfolio_value_usd: float = 0.0
    win_rate: float = 0.0
    roi_percent: float = 0.0
    avg_trade_size_usd: float = 0.0
    avg_hold_time_hours: float = 0.0
    sharpe_ratio: float = 0.0
    max_drawdown_percent: float = 0.0
    profit_factor: float = 0.0
    total_realized_pnl: float = 0.0
    total_unrealized_pnl: float = 0.0
    balances: List[TokenBalance] = field(default_factory=list)
    tags: List[str] = field(default_factory=list)
    related_wallets: List[str] = field(default_factory=list)
    score: float = 0.0
    rank: Optional[int] = None
    is_active: bool = True
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def total_pnl(self) -> float:
        """Total P&L (realized + unrealized)."""
        return self.total_realized_pnl + self.total_unrealized_pnl

    @property
    def num_unique_tokens(self) -> int:
        """Number of unique tokens held."""
        return len(self.balances)

    @property
    def top_holdings(self) -> List[TokenBalance]:
        """Top holdings sorted by value."""
        return sorted(self.balances, key=lambda b: b.value_usd, reverse=True)

    @property
    def is_whale(self) -> bool:
        """Check if wallet qualifies as whale."""
        return self.portfolio_value_usd >= 1000000 or self.category == WalletCategory.WHALE

    @property
    def is_smart_money(self) -> bool:
        """Check if wallet qualifies as smart money."""
        return (
            self.win_rate >= 0.55
            and self.roi_percent > 20
            and self.total_transactions >= 10
        )

    def get_performance_summary(self) -> Dict[str, Any]:
        """Get performance summary dictionary."""
        return {
            "address": self.address,
            "category": self.category.value,
            "total_transactions": self.total_transactions,
            "total_volume_usd": self.total_volume_usd,
            "portfolio_value_usd": self.portfolio_value_usd,
            "win_rate": self.win_rate,
            "roi_percent": self.roi_percent,
            "sharpe_ratio": self.sharpe_ratio,
            "max_drawdown_percent": self.max_drawdown_percent,
            "profit_factor": self.profit_factor,
            "total_pnl": self.total_pnl,
            "score": self.score,
            "rank": self.rank,
        }

    def update_score(self, weights: Optional[Dict[str, float]] = None) -> float:
        """Calculate and update wallet score."""
        if weights is None:
            weights = {
                "win_rate": 0.25,
                "roi": 0.20,
                "sharpe": 0.15,
                "volume": 0.15,
                "consistency": 0.15,
                "recency": 0.10,
            }

        score = 0.0

        win_rate_score = min(self.win_rate / 1.0, 1.0) * 100
        score += win_rate_score * weights.get("win_rate", 0)

        roi_score = min(max(self.roi_percent, 0) / 100, 1.0) * 100
        score += roi_score * weights.get("roi", 0)

        sharpe_score = min(max(self.sharpe_ratio, 0) / 3.0, 1.0) * 100
        score += sharpe_score * weights.get("sharpe", 0)

        volume_score = min(self.total_volume_usd / 10000000, 1.0) * 100
        score += volume_score * weights.get("volume", 0)

        consistency_score = self.win_rate * 100
        score += consistency_score * weights.get("consistency", 0)

        recency_score = 50.0
        if self.last_active:
            days_since = (datetime.now(timezone.utc) - self.last_active).days
            recency_score = max(0, 100 - days_since)
        score += recency_score * weights.get("recency", 0)

        self.score = round(score, 2)
        return self.score


@dataclass
class Signal:
    """Trading signal generated by the system."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    signal_type: SignalType = SignalType.UNUSUAL_ACTIVITY
    chain: str = "ethereum"
    token_address: Optional[str] = None
    token_symbol: Optional[str] = None
    wallet_address: Optional[str] = None
    timestamp: Optional[datetime] = None
    value_usd: float = 0.0
    confidence: float = 0.0
    description: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    tags: List[str] = field(default_factory=list)
    is_active: bool = True
    expires_at: Optional[datetime] = None
    related_signals: List[str] = field(default_factory=list)

    @property
    def is_expired(self) -> bool:
        """Check if signal has expired."""
        if self.expires_at:
            return datetime.now(timezone.utc) > self.expires_at
        return False

    @property
    def strength(self) -> str:
        """Signal strength category."""
        if self.confidence >= 0.8:
            return "strong"
        elif self.confidence >= 0.5:
            return "moderate"
        return "weak"

    def to_dict(self) -> Dict[str, Any]:
        """Convert signal to dictionary."""
        return {
            "id": self.id,
            "signal_type": self.signal_type.value,
            "chain": self.chain,
            "token_address": self.token_address,
            "token_symbol": self.token_symbol,
            "wallet_address": self.wallet_address,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "value_usd": self.value_usd,
            "confidence": self.confidence,
            "description": self.description,
            "tags": self.tags,
            "is_active": self.is_active,
            "strength": self.strength,
        }


@dataclass
class Alert:
    """Alert generated by the system."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    signal_id: Optional[str] = None
    title: str = ""
    message: str = ""
    level: str = "medium"
    timestamp: Optional[datetime] = None
    status: AlertStatus = AlertStatus.PENDING
    delivered_channels: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    retry_count: int = 0
    max_retries: int = 3

    @property
    def can_retry(self) -> bool:
        """Check if alert can be retried."""
        return self.retry_count < self.max_retries and self.status == AlertStatus.FAILED

    @property
    def formatted_message(self) -> str:
        """Get formatted alert message."""
        level_emojis = {
            "low": "ℹ️",
            "medium": "⚠️",
            "high": "🚨",
            "critical": "🔴",
        }
        emoji = level_emojis.get(self.level, "📢")
        return f"{emoji} [{self.level.upper()}] {self.title}\n\n{self.message}"

    def mark_sent(self, channel: str) -> None:
        """Mark alert as sent on a channel."""
        self.status = AlertStatus.SENT
        if channel not in self.delivered_channels:
            self.delivered_channels.append(channel)

    def mark_failed(self) -> None:
        """Mark alert as failed."""
        self.retry_count += 1
        if self.retry_count >= self.max_retries:
            self.status = AlertStatus.FAILED

    def to_dict(self) -> Dict[str, Any]:
        """Convert alert to dictionary."""
        return {
            "id": self.id,
            "signal_id": self.signal_id,
            "title": self.title,
            "message": self.message,
            "level": self.level,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "status": self.status.value,
            "delivered_channels": self.delivered_channels,
            "retry_count": self.retry_count,
        }


@dataclass
class TokenFlow:
    """Represents a token flow between addresses."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    from_address: str = ""
    to_address: str = ""
    token: Optional[Token] = None
    amount: float = 0.0
    value_usd: float = 0.0
    timestamp: Optional[datetime] = None
    tx_hash: str = ""
    chain: str = "ethereum"
    direction: FlowDirection = FlowDirection.INTERNAL
    hop: int = 0
    parent_flow_id: Optional[str] = None
    is_bridge: bool = False
    bridge_protocol: Optional[str] = None
    destination_chain: Optional[str] = None

    @property
    def is_large_flow(self) -> bool:
        """Check if this is a large flow."""
        return self.value_usd >= 100000

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": self.id,
            "from_address": self.from_address,
            "to_address": self.to_address,
            "token_symbol": self.token.symbol if self.token else None,
            "amount": self.amount,
            "value_usd": self.value_usd,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "tx_hash": self.tx_hash,
            "chain": self.chain,
            "direction": self.direction.value,
            "hop": self.hop,
            "is_bridge": self.is_bridge,
        }


@dataclass
class FlowPath:
    """A complete path of token flows."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    flows: List[TokenFlow] = field(default_factory=list)
    source_address: str = ""
    destination_address: str = ""
    total_value_usd: float = 0.0
    num_hops: int = 0
    is_circular: bool = False
    tags: List[str] = field(default_factory=list)
    detected_at: Optional[datetime] = None

    @property
    def addresses_involved(self) -> List[str]:
        """Get all addresses involved in this flow path."""
        addresses = set()
        for flow in self.flows:
            addresses.add(flow.from_address)
            addresses.add(flow.to_address)
        return list(addresses)

    @property
    def tokens_involved(self) -> List[str]:
        """Get all tokens involved in this flow path."""
        tokens = set()
        for flow in self.flows:
            if flow.token:
                tokens.add(flow.token.symbol)
        return list(tokens)

    def is_suspicious(self) -> bool:
        """Check if flow path shows suspicious patterns."""
        if self.is_circular:
            return True
        if self.num_hops >= 5 and self.total_value_usd >= 500000:
            return True
        addresses = self.addresses_involved
        if len(addresses) <= 2 and self.num_hops >= 3:
            return True
        return False


@dataclass
class ClusterInfo:
    """Information about a wallet cluster."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    wallets: List[str] = field(default_factory=list)
    shared_tokens: List[str] = field(default_factory=list)
    correlation_score: float = 0.0
    total_value_usd: float = 0.0
    cluster_type: str = "unknown"
    detected_at: Optional[datetime] = None
    last_activity: Optional[datetime] = None
    tags: List[str] = field(default_factory=list)

    @property
    def size(self) -> int:
        """Number of wallets in cluster."""
        return len(self.wallets)

    @property
    def is_whale_cluster(self) -> bool:
        """Check if cluster qualifies as whale cluster."""
        return self.total_value_usd >= 5000000 and self.size >= 3


@dataclass
class MarketSnapshot:
    """Snapshot of market conditions."""
    timestamp: Optional[datetime] = None
    btc_price: float = 0.0
    eth_price: float = 0.0
    total_market_cap: float = 0.0
    total_volume_24h: float = 0.0
    btc_dominance: float = 0.0
    eth_dominance: float = 0.0
    fear_greed_index: int = 50
    gas_price: float = 0.0
    active_addresses: int = 0
    defi_tvl: float = 0.0
    stablecoin_mcap: float = 0.0
    top_gainers: List[Dict[str, Any]] = field(default_factory=list)
    top_losers: List[Dict[str, Any]] = field(default_factory=list)
    trending_tokens: List[str] = field(default_factory=list)

    @property
    def market_sentiment(self) -> str:
        """Get market sentiment based on fear/greed index."""
        if self.fear_greed_index >= 75:
            return "extreme_greed"
        elif self.fear_greed_index >= 55:
            return "greed"
        elif self.fear_greed_index >= 45:
            return "neutral"
        elif self.fear_greed_index >= 25:
            return "fear"
        return "extreme_fear"

    @property
    def is_bullish(self) -> bool:
        """Check if market conditions are bullish."""
        return self.fear_greed_index >= 55 and self.btc_price > 0

    @property
    def is_bearish(self) -> bool:
        """Check if market conditions are bearish."""
        return self.fear_greed_index <= 25

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "btc_price": self.btc_price,
            "eth_price": self.eth_price,
            "total_market_cap": self.total_market_cap,
            "total_volume_24h": self.total_volume_24h,
            "btc_dominance": self.btc_dominance,
            "fear_greed_index": self.fear_greed_index,
            "market_sentiment": self.market_sentiment,
            "gas_price": self.gas_price,
            "defi_tvl": self.defi_tvl,
        }


@dataclass
class PortfolioChange:
    """Represents a change in a wallet's portfolio."""
    wallet_address: str = ""
    timestamp: Optional[datetime] = None
    token: Optional[Token] = None
    change_type: str = ""  # "buy", "sell", "transfer_in", "transfer_out"
    amount: float = 0.0
    value_usd: float = 0.0
    balance_before: float = 0.0
    balance_after: float = 0.0
    tx_hash: str = ""
    chain: str = "ethereum"

    @property
    def balance_change_percent(self) -> float:
        """Percentage change in balance."""
        if self.balance_before > 0:
            return ((self.balance_after - self.balance_before) / self.balance_before) * 100
        return 0.0 if self.balance_after == 0 else 100.0

    @property
    def is_increase(self) -> bool:
        """Check if this is a balance increase."""
        return self.balance_after > self.balance_before

    @property
    def is_significant(self) -> bool:
        """Check if this is a significant change."""
        return abs(self.balance_change_percent) >= 10 or self.value_usd >= 50000


def create_token(
    address: str,
    symbol: str,
    name: str = "",
    decimals: int = 18,
    chain: str = "ethereum",
    price_usd: float = 0.0,
) -> Token:
    """Factory function to create a Token."""
    return Token(
        address=address,
        symbol=symbol,
        name=name or symbol,
        decimals=decimals,
        chain=chain,
        price_usd=price_usd,
        created_at=datetime.now(timezone.utc),
        last_updated=datetime.now(timezone.utc),
    )


def create_transaction(
    tx_hash: str,
    chain: str,
    from_addr: str,
    to_addr: str,
    value_usd: float = 0.0,
    block_number: int = 0,
) -> Transaction:
    """Factory function to create a Transaction."""
    return Transaction(
        tx_hash=tx_hash,
        chain=chain,
        block_number=block_number,
        timestamp=datetime.now(timezone.utc),
        from_address=from_addr,
        to_address=to_addr,
        value_usd=value_usd,
    )


def create_wallet_profile(
    address: str,
    chain: str = "ethereum",
    category: WalletCategory = WalletCategory.UNKNOWN,
) -> WalletProfile:
    """Factory function to create a WalletProfile."""
    return WalletProfile(
        address=address,
        chain=chain,
        category=category,
        first_seen=datetime.now(timezone.utc),
        last_active=datetime.now(timezone.utc),
    )


def create_signal(
    signal_type: SignalType,
    chain: str = "ethereum",
    confidence: float = 0.5,
    description: str = "",
) -> Signal:
    """Factory function to create a Signal."""
    return Signal(
        signal_type=signal_type,
        chain=chain,
        confidence=confidence,
        description=description,
        timestamp=datetime.now(timezone.utc),
    )
