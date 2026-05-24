"""Configuration management for SmartMoneyTracker.

Handles all configuration loading, validation, and management including
chain configurations, API keys, monitoring parameters, and alert thresholds.
"""

import os
import json
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set
from enum import Enum
from pathlib import Path

logger = logging.getLogger(__name__)


class ChainType(Enum):
    """Supported blockchain networks."""
    ETHEREUM = "ethereum"
    BSC = "bsc"
    POLYGON = "polygon"
    ARBITRUM = "arbitrum"
    OPTIMISM = "optimism"
    AVALANCHE = "avalanche"
    SOLANA = "solana"
    BASE = "base"
    FANTOM = "fantom"
    ZKSYNC = "zksync"


class AlertLevel(Enum):
    """Alert severity levels."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class MonitoringMode(Enum):
    """Wallet monitoring modes."""
    REALTIME = "realtime"
    POLLING = "polling"
    HYBRID = "hybrid"


class TradeProtocol(Enum):
    """Supported DeFi protocols."""
    UNISWAP_V2 = "uniswap_v2"
    UNISWAP_V3 = "uniswap_v3"
    SUSHISWAP = "sushiswap"
    PANCAKESWAP = "pancakeswap"
    AAVE = "aave"
    COMPOUND = "compound"
    CURVE = "curve"
    BALANCER = "balancer"
    OPENSEA = "opensea"
    BLUR = "blur"
    DYDX = "dydx"
    GMX = "gmx"
    JUPITER = "jupiter"
    RAYDIUM = "raydium"


@dataclass
class ChainConfig:
    """Configuration for a specific blockchain."""
    chain_type: ChainType
    rpc_url: str
    ws_url: Optional[str] = None
    explorer_api_url: Optional[str] = None
    explorer_api_key: Optional[str] = None
    chain_id: int = 1
    block_time_seconds: float = 12.0
    confirmations_required: int = 12
    max_gas_price_gwei: float = 200.0
    enabled: bool = True
    multicall_address: Optional[str] = None
    native_token: str = "ETH"
    native_token_decimals: int = 18

    def validate(self) -> List[str]:
        """Validate chain configuration and return list of errors."""
        errors = []
        if not self.rpc_url:
            errors.append(f"RPC URL is required for {self.chain_type.value}")
        if self.chain_id < 1:
            errors.append(f"Invalid chain ID: {self.chain_id}")
        if self.block_time_seconds <= 0:
            errors.append(f"Block time must be positive: {self.block_time_seconds}")
        if self.confirmations_required < 0:
            errors.append(f"Confirmations cannot be negative: {self.confirmations_required}")
        if self.max_gas_price_gwei <= 0:
            errors.append(f"Max gas price must be positive: {self.max_gas_price_gwei}")
        return errors


@dataclass
class WhaleThresholds:
    """Thresholds for whale detection."""
    min_transaction_usd: float = 100000.0
    min_portfolio_usd: float = 1000000.0
    min_token_supply_percent: float = 1.0
    large_transfer_multiplier: float = 5.0
    volume_spike_multiplier: float = 3.0
    accumulation_threshold_usd: float = 500000.0
    distribution_threshold_usd: float = 500000.0
    whale_cluster_min_size: int = 3
    whale_cluster_time_window_hours: int = 24
    price_impact_threshold_percent: float = 2.0

    def validate(self) -> List[str]:
        """Validate whale threshold settings."""
        errors = []
        if self.min_transaction_usd <= 0:
            errors.append("min_transaction_usd must be positive")
        if self.min_portfolio_usd <= 0:
            errors.append("min_portfolio_usd must be positive")
        if not 0 < self.min_token_supply_percent <= 100:
            errors.append("min_token_supply_percent must be between 0 and 100")
        if self.large_transfer_multiplier < 1:
            errors.append("large_transfer_multiplier must be >= 1")
        if self.volume_spike_multiplier < 1:
            errors.append("volume_spike_multiplier must be >= 1")
        return errors


@dataclass
class AlertConfig:
    """Alert system configuration."""
    enabled: bool = True
    min_alert_level: AlertLevel = AlertLevel.MEDIUM
    telegram_enabled: bool = False
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    discord_webhook_url: Optional[str] = None
    email_enabled: bool = False
    email_smtp_host: Optional[str] = None
    email_smtp_port: int = 587
    email_username: Optional[str] = None
    email_password: Optional[str] = None
    email_recipients: List[str] = field(default_factory=list)
    webhook_urls: List[str] = field(default_factory=list)
    rate_limit_per_minute: int = 10
    cooldown_seconds: int = 300
    max_alerts_per_hour: int = 60
    alert_aggregation_window_seconds: int = 60

    def get_alert_priority(self, level: AlertLevel) -> int:
        """Get numeric priority for an alert level."""
        priorities = {
            AlertLevel.LOW: 1,
            AlertLevel.MEDIUM: 2,
            AlertLevel.HIGH: 3,
            AlertLevel.CRITICAL: 4,
        }
        return priorities.get(level, 0)

    def should_send_alert(self, level: AlertLevel) -> bool:
        """Determine if an alert should be sent based on level."""
        if not self.enabled:
            return False
        return self.get_alert_priority(level) >= self.get_alert_priority(self.min_alert_level)


@dataclass
class ProfitConfig:
    """Configuration for profit analysis."""
    min_trades_for_analysis: int = 10
    lookback_days: int = 90
    min_win_rate: float = 0.55
    min_roi_percent: float = 20.0
    min_sharpe_ratio: float = 1.0
    max_drawdown_percent: float = 30.0
    profit_factor_threshold: float = 1.5
    consistency_window_days: int = 30
    outlier_detection_enabled: bool = True
    outlier_z_score_threshold: float = 3.0
    volume_weight_enabled: bool = True
    time_weight_decay_days: int = 7

    def calculate_time_weight(self, days_ago: float) -> float:
        """Calculate time-based weight for a trade."""
        import math
        if days_ago < 0:
            return 1.0
        return math.exp(-days_ago / self.time_weight_decay_days)

    def validate(self) -> List[str]:
        """Validate profit configuration."""
        errors = []
        if self.min_trades_for_analysis < 1:
            errors.append("min_trades_for_analysis must be at least 1")
        if not 0 < self.min_win_rate < 1:
            errors.append("min_win_rate must be between 0 and 1")
        if self.lookback_days < 1:
            errors.append("lookback_days must be at least 1")
        if self.max_drawdown_percent <= 0 or self.max_drawdown_percent > 100:
            errors.append("max_drawdown_percent must be between 0 and 100")
        return errors


@dataclass
class FlowConfig:
    """Configuration for token flow analysis."""
    min_flow_usd: float = 10000.0
    flow_tracking_depth: int = 5
    time_window_hours: int = 24
    suspicious_flow_threshold: float = 1000000.0
    circular_flow_detection: bool = True
    max_hops: int = 10
    include_dex_flows: bool = True
    include_bridge_flows: bool = True
    aggregate_by_protocol: bool = True
    min_cluster_size: int = 2
    flow_pattern_memory_days: int = 30

    def validate(self) -> List[str]:
        """Validate flow configuration."""
        errors = []
        if self.min_flow_usd < 0:
            errors.append("min_flow_usd cannot be negative")
        if self.flow_tracking_depth < 1:
            errors.append("flow_tracking_depth must be at least 1")
        if self.max_hops < 1:
            errors.append("max_hops must be at least 1")
        if self.time_window_hours < 1:
            errors.append("time_window_hours must be at least 1")
        return errors


@dataclass
class DatabaseConfig:
    """Database configuration."""
    url: str = "sqlite:///smartmoney.db"
    pool_size: int = 10
    max_overflow: int = 20
    echo: bool = False
    pool_timeout: int = 30
    pool_recycle: int = 1800
    pool_pre_ping: bool = True

    def get_engine_kwargs(self) -> Dict[str, Any]:
        """Get SQLAlchemy engine keyword arguments."""
        kwargs = {
            "pool_size": self.pool_size,
            "max_overflow": self.max_overflow,
            "echo": self.echo,
            "pool_timeout": self.pool_timeout,
            "pool_recycle": self.pool_recycle,
            "pool_pre_ping": self.pool_pre_ping,
        }
        if self.url.startswith("sqlite"):
            kwargs.pop("pool_size", None)
            kwargs.pop("max_overflow", None)
            kwargs.pop("pool_recycle", None)
        return kwargs


@dataclass
class CacheConfig:
    """Cache configuration."""
    enabled: bool = True
    backend: str = "memory"
    redis_url: str = "redis://localhost:6379/0"
    default_ttl_seconds: int = 300
    max_cache_size: int = 10000
    price_cache_ttl: int = 60
    wallet_cache_ttl: int = 300
    token_cache_ttl: int = 600
    transaction_cache_ttl: int = 86400

    def get_ttl_for_type(self, data_type: str) -> int:
        """Get TTL for a specific data type."""
        ttl_map = {
            "price": self.price_cache_ttl,
            "wallet": self.wallet_cache_ttl,
            "token": self.token_cache_ttl,
            "transaction": self.transaction_cache_ttl,
        }
        return ttl_map.get(data_type, self.default_ttl_seconds)


class Config:
    """Main configuration manager for SmartMoneyTracker."""

    DEFAULT_CONFIG_PATH = "config.json"

    def __init__(self, config_path: Optional[str] = None):
        """Initialize configuration from file or environment."""
        self.chains: Dict[str, ChainConfig] = {}
        self.whale_thresholds = WhaleThresholds()
        self.alert_config = AlertConfig()
        self.profit_config = ProfitConfig()
        self.flow_config = FlowConfig()
        self.database = DatabaseConfig()
        self.cache = CacheConfig()
        self.monitored_wallets: Set[str] = set()
        self.ignored_wallets: Set[str] = set()
        self.ignored_tokens: Set[str] = set()
        self.monitored_tokens: Set[str] = set()
        self.monitoring_mode = MonitoringMode.HYBRID
        self.log_level: str = "INFO"
        self.api_host: str = "0.0.0.0"
        self.api_port: int = 8000
        self.api_key: Optional[str] = None
        self.max_concurrent_monitors: int = 50
        self.worker_threads: int = 4
        self.batch_size: int = 100
        self.polling_interval_seconds: float = 15.0
        self._config_path = config_path
        self._errors: List[str] = []

        if config_path:
            self._load_from_file(config_path)
        else:
            self._load_from_env()

    def _load_from_file(self, path: str) -> None:
        """Load configuration from a JSON file."""
        config_file = Path(path)
        if not config_file.exists():
            logger.warning(f"Config file not found: {path}, using defaults")
            return
        try:
            with open(config_file, "r") as f:
                data = json.load(f)
            self._apply_dict(data)
            logger.info(f"Configuration loaded from {path}")
        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in config file {path}: {e}")
            self._errors.append(f"Invalid JSON: {e}")
        except Exception as e:
            logger.error(f"Error loading config from {path}: {e}")
            self._errors.append(f"Load error: {e}")

    def _load_from_env(self) -> None:
        """Load configuration from environment variables."""
        self.api_key = os.getenv("SMT_API_KEY")
        self.log_level = os.getenv("SMT_LOG_LEVEL", "INFO")
        self.api_host = os.getenv("SMT_API_HOST", "0.0.0.0")
        port = os.getenv("SMT_API_PORT")
        if port:
            try:
                self.api_port = int(port)
            except ValueError:
                self._errors.append(f"Invalid API port: {port}")

        db_url = os.getenv("SMT_DATABASE_URL")
        if db_url:
            self.database.url = db_url

        redis_url = os.getenv("SMT_REDIS_URL")
        if redis_url:
            self.cache.redis_url = redis_url

        for chain_type in ChainType:
            env_key = f"SMT_RPC_{chain_type.value.upper()}"
            rpc_url = os.getenv(env_key)
            if rpc_url:
                chain_id = self._get_default_chain_id(chain_type)
                self.chains[chain_type.value] = ChainConfig(
                    chain_type=chain_type,
                    rpc_url=rpc_url,
                    chain_id=chain_id,
                )

    def _get_default_chain_id(self, chain_type: ChainType) -> int:
        """Get default chain ID for a chain type."""
        chain_ids = {
            ChainType.ETHEREUM: 1,
            ChainType.BSC: 56,
            ChainType.POLYGON: 137,
            ChainType.ARBITRUM: 42161,
            ChainType.OPTIMISM: 10,
            ChainType.AVALANCHE: 43114,
            ChainType.SOLANA: 0,
            ChainType.BASE: 8453,
            ChainType.FANTOM: 250,
            ChainType.ZKSYNC: 324,
        }
        return chain_ids.get(chain_type, 1)

    def _apply_dict(self, data: Dict[str, Any]) -> None:
        """Apply a dictionary of configuration values."""
        if "chains" in data:
            for chain_name, chain_data in data["chains"].items():
                try:
                    chain_type = ChainType(chain_name)
                    self.chains[chain_name] = ChainConfig(
                        chain_type=chain_type,
                        **chain_data,
                    )
                except (ValueError, TypeError) as e:
                    self._errors.append(f"Invalid chain config for {chain_name}: {e}")

        if "whale_thresholds" in data:
            try:
                self.whale_thresholds = WhaleThresholds(**data["whale_thresholds"])
            except TypeError as e:
                self._errors.append(f"Invalid whale thresholds: {e}")

        if "alert_config" in data:
            for key, value in data["alert_config"].items():
                if hasattr(self.alert_config, key):
                    if key == "min_alert_level":
                        value = AlertLevel(value)
                    setattr(self.alert_config, key, value)

        if "profit_config" in data:
            try:
                self.profit_config = ProfitConfig(**data["profit_config"])
            except TypeError as e:
                self._errors.append(f"Invalid profit config: {e}")

        if "flow_config" in data:
            try:
                self.flow_config = FlowConfig(**data["flow_config"])
            except TypeError as e:
                self._errors.append(f"Invalid flow config: {e}")

        if "database" in data:
            try:
                self.database = DatabaseConfig(**data["database"])
            except TypeError as e:
                self._errors.append(f"Invalid database config: {e}")

        if "cache" in data:
            try:
                self.cache = CacheConfig(**data["cache"])
            except TypeError as e:
                self._errors.append(f"Invalid cache config: {e}")

        if "monitored_wallets" in data:
            self.monitored_wallets = set(data["monitored_wallets"])
        if "ignored_wallets" in data:
            self.ignored_wallets = set(data["ignored_wallets"])
        if "monitored_tokens" in data:
            self.monitored_tokens = set(data["monitored_tokens"])
        if "ignored_tokens" in data:
            self.ignored_tokens = set(data["ignored_tokens"])
        if "monitoring_mode" in data:
            try:
                self.monitoring_mode = MonitoringMode(data["monitoring_mode"])
            except ValueError:
                self._errors.append(f"Invalid monitoring mode: {data['monitoring_mode']}")
        if "log_level" in data:
            self.log_level = data["log_level"]
        if "api_port" in data:
            self.api_port = int(data["api_port"])
        if "api_host" in data:
            self.api_host = data["api_host"]
        if "api_key" in data:
            self.api_key = data["api_key"]
        if "max_concurrent_monitors" in data:
            self.max_concurrent_monitors = int(data["max_concurrent_monitors"])
        if "worker_threads" in data:
            self.worker_threads = int(data["worker_threads"])
        if "batch_size" in data:
            self.batch_size = int(data["batch_size"])
        if "polling_interval_seconds" in data:
            self.polling_interval_seconds = float(data["polling_interval_seconds"])

    def validate(self) -> List[str]:
        """Validate all configuration and return errors."""
        all_errors = list(self._errors)

        for chain_name, chain_config in self.chains.items():
            chain_errors = chain_config.validate()
            all_errors.extend(chain_errors)

        threshold_errors = self.whale_thresholds.validate()
        all_errors.extend(threshold_errors)

        profit_errors = self.profit_config.validate()
        all_errors.extend(profit_errors)

        flow_errors = self.flow_config.validate()
        all_errors.extend(flow_errors)

        if self.api_port < 1 or self.api_port > 65535:
            all_errors.append(f"Invalid API port: {self.api_port}")

        if self.max_concurrent_monitors < 1:
            all_errors.append("max_concurrent_monitors must be at least 1")

        if self.worker_threads < 1:
            all_errors.append("worker_threads must be at least 1")

        if self.batch_size < 1:
            all_errors.append("batch_size must be at least 1")

        if self.polling_interval_seconds <= 0:
            all_errors.append("polling_interval_seconds must be positive")

        return all_errors

    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        result = {
            "chains": {},
            "whale_thresholds": {
                "min_transaction_usd": self.whale_thresholds.min_transaction_usd,
                "min_portfolio_usd": self.whale_thresholds.min_portfolio_usd,
                "min_token_supply_percent": self.whale_thresholds.min_token_supply_percent,
                "large_transfer_multiplier": self.whale_thresholds.large_transfer_multiplier,
                "volume_spike_multiplier": self.whale_thresholds.volume_spike_multiplier,
                "accumulation_threshold_usd": self.whale_thresholds.accumulation_threshold_usd,
                "distribution_threshold_usd": self.whale_thresholds.distribution_threshold_usd,
            },
            "alert_config": {
                "enabled": self.alert_config.enabled,
                "min_alert_level": self.alert_config.min_alert_level.value,
                "telegram_enabled": self.alert_config.telegram_enabled,
                "discord_webhook_url": self.alert_config.discord_webhook_url,
                "rate_limit_per_minute": self.alert_config.rate_limit_per_minute,
                "cooldown_seconds": self.alert_config.cooldown_seconds,
            },
            "profit_config": {
                "min_trades_for_analysis": self.profit_config.min_trades_for_analysis,
                "lookback_days": self.profit_config.lookback_days,
                "min_win_rate": self.profit_config.min_win_rate,
                "min_roi_percent": self.profit_config.min_roi_percent,
                "min_sharpe_ratio": self.profit_config.min_sharpe_ratio,
                "max_drawdown_percent": self.profit_config.max_drawdown_percent,
            },
            "flow_config": {
                "min_flow_usd": self.flow_config.min_flow_usd,
                "flow_tracking_depth": self.flow_config.flow_tracking_depth,
                "time_window_hours": self.flow_config.time_window_hours,
                "suspicious_flow_threshold": self.flow_config.suspicious_flow_threshold,
                "circular_flow_detection": self.flow_config.circular_flow_detection,
                "max_hops": self.flow_config.max_hops,
            },
            "database": {
                "url": self.database.url,
                "pool_size": self.database.pool_size,
                "max_overflow": self.database.max_overflow,
            },
            "cache": {
                "enabled": self.cache.enabled,
                "backend": self.cache.backend,
                "default_ttl_seconds": self.cache.default_ttl_seconds,
                "max_cache_size": self.cache.max_cache_size,
            },
            "monitored_wallets": list(self.monitored_wallets),
            "ignored_wallets": list(self.ignored_wallets),
            "monitored_tokens": list(self.monitored_tokens),
            "ignored_tokens": list(self.ignored_tokens),
            "monitoring_mode": self.monitoring_mode.value,
            "log_level": self.log_level,
            "api_host": self.api_host,
            "api_port": self.api_port,
            "max_concurrent_monitors": self.max_concurrent_monitors,
            "worker_threads": self.worker_threads,
            "batch_size": self.batch_size,
            "polling_interval_seconds": self.polling_interval_seconds,
        }
        for chain_name, chain_config in self.chains.items():
            result["chains"][chain_name] = {
                "rpc_url": chain_config.rpc_url,
                "ws_url": chain_config.ws_url,
                "chain_id": chain_config.chain_id,
                "block_time_seconds": chain_config.block_time_seconds,
                "confirmations_required": chain_config.confirmations_required,
                "enabled": chain_config.enabled,
                "native_token": chain_config.native_token,
            }
        return result

    def save(self, path: Optional[str] = None) -> None:
        """Save current configuration to a JSON file."""
        save_path = path or self._config_path or self.DEFAULT_CONFIG_PATH
        data = self.to_dict()
        try:
            with open(save_path, "w") as f:
                json.dump(data, f, indent=2, default=str)
            logger.info(f"Configuration saved to {save_path}")
        except Exception as e:
            logger.error(f"Error saving config to {save_path}: {e}")
            raise

    def add_chain(self, chain_type: ChainType, rpc_url: str, **kwargs) -> ChainConfig:
        """Add a new chain configuration."""
        chain_id = kwargs.pop("chain_id", self._get_default_chain_id(chain_type))
        config = ChainConfig(
            chain_type=chain_type,
            rpc_url=rpc_url,
            chain_id=chain_id,
            **kwargs,
        )
        self.chains[chain_type.value] = config
        logger.info(f"Added chain config for {chain_type.value}")
        return config

    def remove_chain(self, chain_type: ChainType) -> bool:
        """Remove a chain configuration."""
        if chain_type.value in self.chains:
            del self.chains[chain_type.value]
            logger.info(f"Removed chain config for {chain_type.value}")
            return True
        return False

    def get_chain(self, chain_type: ChainType) -> Optional[ChainConfig]:
        """Get configuration for a specific chain."""
        return self.chains.get(chain_type.value)

    def get_enabled_chains(self) -> List[ChainConfig]:
        """Get all enabled chain configurations."""
        return [c for c in self.chains.values() if c.enabled]

    def add_monitored_wallet(self, address: str) -> None:
        """Add a wallet to monitoring list."""
        normalized = address.lower().strip()
        self.monitored_wallets.add(normalized)
        self.ignored_wallets.discard(normalized)
        logger.info(f"Added wallet to monitoring: {normalized}")

    def remove_monitored_wallet(self, address: str) -> bool:
        """Remove a wallet from monitoring list."""
        normalized = address.lower().strip()
        if normalized in self.monitored_wallets:
            self.monitored_wallets.discard(normalized)
            logger.info(f"Removed wallet from monitoring: {normalized}")
            return True
        return False

    def add_ignored_wallet(self, address: str) -> None:
        """Add a wallet to ignore list."""
        normalized = address.lower().strip()
        self.ignored_wallets.add(normalized)
        self.monitored_wallets.discard(normalized)
        logger.info(f"Added wallet to ignore list: {normalized}")

    def is_wallet_monitored(self, address: str) -> bool:
        """Check if a wallet is being monitored."""
        normalized = address.lower().strip()
        return normalized in self.monitored_wallets

    def is_wallet_ignored(self, address: str) -> bool:
        """Check if a wallet is being ignored."""
        normalized = address.lower().strip()
        return normalized in self.ignored_wallets

    def add_monitored_token(self, address: str) -> None:
        """Add a token to monitoring list."""
        normalized = address.lower().strip()
        self.monitored_tokens.add(normalized)
        self.ignored_tokens.discard(normalized)

    def is_token_monitored(self, address: str) -> bool:
        """Check if a token is being monitored."""
        normalized = address.lower().strip()
        return normalized in self.monitored_tokens or len(self.monitored_tokens) == 0

    def is_token_ignored(self, address: str) -> bool:
        """Check if a token is being ignored."""
        normalized = address.lower().strip()
        return normalized in self.ignored_tokens

    def get_merged_config(self, overrides: Dict[str, Any]) -> Dict[str, Any]:
        """Get configuration with overrides applied."""
        base = self.to_dict()
        self._deep_merge(base, overrides)
        return base

    @staticmethod
    def _deep_merge(base: Dict, overrides: Dict) -> Dict:
        """Deep merge two dictionaries."""
        for key, value in overrides.items():
            if key in base and isinstance(base[key], dict) and isinstance(value, dict):
                Config._deep_merge(base[key], value)
            else:
                base[key] = value
        return base

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Config":
        """Create a Config instance from a dictionary."""
        config = cls()
        config._apply_dict(data)
        return config

    @classmethod
    def for_testing(cls) -> "Config":
        """Create a minimal configuration for testing."""
        config = cls()
        config.chains["ethereum"] = ChainConfig(
            chain_type=ChainType.ETHEREUM,
            rpc_url="http://localhost:8545",
            chain_id=1,
        )
        config.database.url = "sqlite:///:memory:"
        config.cache.enabled = False
        config.alert_config.enabled = False
        config.log_level = "DEBUG"
        return config

    def __repr__(self) -> str:
        """String representation of configuration."""
        chain_names = list(self.chains.keys())
        return (
            f"Config(chains={chain_names}, "
            f"wallets={len(self.monitored_wallets)}, "
            f"mode={self.monitoring_mode.value})"
        )

    def __eq__(self, other: object) -> bool:
        """Check equality of two configurations."""
        if not isinstance(other, Config):
            return NotImplemented
        return (
            self.to_dict() == other.to_dict()
        )
