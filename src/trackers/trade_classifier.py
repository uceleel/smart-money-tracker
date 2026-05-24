"""Trade classification system.

Classifies blockchain transactions into trade types based on
method signatures, contract interactions, and behavioral patterns.
"""

import re
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple, Pattern
from datetime import datetime, timezone

from src.core.config import Config, TradeProtocol
from src.core.models import (
    Transaction, Trade, Token, TransactionType,
    create_token,
)

logger = logging.getLogger(__name__)


@dataclass
class ClassificationRule:
    """Rule for classifying transactions."""
    name: str
    tx_type: TransactionType
    method_patterns: List[str] = field(default_factory=list)
    contract_addresses: List[str] = field(default_factory=list)
    input_data_patterns: List[str] = field(default_factory=list)
    priority: int = 0
    protocol: Optional[str] = None
    confidence: float = 0.8

    def matches_method(self, method: str) -> bool:
        """Check if method signature matches."""
        if not self.method_patterns:
            return False
        method_lower = method.lower()
        return any(p.lower() in method_lower for p in self.method_patterns)

    def matches_contract(self, address: str) -> bool:
        """Check if contract address matches."""
        if not self.contract_addresses:
            return False
        return address.lower() in [a.lower() for a in self.contract_addresses]


@dataclass
class ProtocolSignature:
    """Known protocol signatures."""
    protocol: str
    chain: str
    router_address: str
    factory_address: Optional[str] = None
    method_signatures: Dict[str, str] = field(default_factory=dict)
    version: str = "1"
    category: str = "dex"  # dex, lending, nft, bridge, derivatives


@dataclass
class ClassificationResult:
    """Result of a trade classification."""
    tx_type: TransactionType
    protocol: Optional[str] = None
    confidence: float = 0.0
    method: str = ""
    description: str = ""
    token_in: Optional[Token] = None
    token_out: Optional[Token] = None
    amount_in: float = 0.0
    amount_out: float = 0.0
    fee_usd: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_high_confidence(self) -> bool:
        """Check if classification is high confidence."""
        return self.confidence >= 0.8

    @property
    def is_defi_interaction(self) -> bool:
        """Check if this is a DeFi interaction."""
        return self.tx_type in (
            TransactionType.SWAP,
            TransactionType.ADD_LIQUIDITY,
            TransactionType.REMOVE_LIQUIDITY,
            TransactionType.BORROW,
            TransactionType.REPAY,
            TransactionType.STAKE,
            TransactionType.UNSTAKE,
        )


class TradeClassifier:
    """Classify blockchain transactions into trade types."""

    # Known method signatures
    METHOD_SIGNATURES = {
        # DEX methods
        "swapExactTokensForTokens": TransactionType.SWAP,
        "swapTokensForExactTokens": TransactionType.SWAP,
        "swapExactETHForTokens": TransactionType.SWAP,
        "swapTokensForExactETH": TransactionType.SWAP,
        "swapExactTokensForETH": TransactionType.SWAP,
        "swapETHForExactTokens": TransactionType.SWAP,
        "exactInputSingle": TransactionType.SWAP,
        "exactInput": TransactionType.SWAP,
        "exactOutputSingle": TransactionType.SWAP,
        "exactOutput": TransactionType.SWAP,
        "multicall": TransactionType.SWAP,
        # Liquidity methods
        "addLiquidity": TransactionType.ADD_LIQUIDITY,
        "addLiquidityETH": TransactionType.ADD_LIQUIDITY,
        "removeLiquidity": TransactionType.REMOVE_LIQUIDITY,
        "removeLiquidityETH": TransactionType.REMOVE_LIQUIDITY,
        "mint": TransactionType.ADD_LIQUIDITY,
        "burn": TransactionType.REMOVE_LIQUIDITY,
        # Lending methods
        "deposit": TransactionType.STAKE,
        "withdraw": TransactionType.UNSTAKE,
        "borrow": TransactionType.BORROW,
        "repay": TransactionType.REPAY,
        "repayBorrow": TransactionType.REPAY,
        "supply": TransactionType.STAKE,
        "redeem": TransactionType.UNSTAKE,
        "redeemUnderlying": TransactionType.UNSTAKE,
        # Staking
        "stake": TransactionType.STAKE,
        "unstake": TransactionType.UNSTAKE,
        "claim": TransactionType.TRANSFER,
        "claimReward": TransactionType.TRANSFER,
        # Transfer methods
        "transfer": TransactionType.TRANSFER,
        "transferFrom": TransactionType.TRANSFER,
        "safeTransferFrom": TransactionType.TRANSFER,
        # NFT methods
        "buy": TransactionType.NFT_BUY,
        "fillOrder": TransactionType.NFT_BUY,
        "sell": TransactionType.NFT_SELL,
        "list": TransactionType.NFT_SELL,
        # Bridge methods
        "depositETH": TransactionType.BRIDGE,
        "withdrawETH": TransactionType.BRIDGE,
        "sendMessage": TransactionType.BRIDGE,
        # Approve
        "approve": TransactionType.APPROVE,
    }

    def __init__(self, config: Optional[Config] = None):
        """Initialize trade classifier."""
        self.config = config or Config()
        self._rules: List[ClassificationRule] = []
        self._protocols: Dict[str, ProtocolSignature] = {}
        self._classification_cache: Dict[str, ClassificationResult] = {}
        self._stats: Dict[str, int] = defaultdict(int)
        self._total_classified = 0
        self._setup_default_rules()
        self._setup_default_protocols()

    def _setup_default_rules(self) -> None:
        """Setup default classification rules."""
        self._rules = [
            ClassificationRule(
                name="uniswap_v2_swap",
                tx_type=TransactionType.SWAP,
                method_patterns=["swapExactTokensForTokens", "swapTokensForExactTokens",
                                 "swapExactETHForTokens", "swapExactTokensForETH"],
                protocol="uniswap_v2",
                confidence=0.95,
                priority=10,
            ),
            ClassificationRule(
                name="uniswap_v3_swap",
                tx_type=TransactionType.SWAP,
                method_patterns=["exactInputSingle", "exactInput", "exactOutputSingle", "exactOutput"],
                protocol="uniswap_v3",
                confidence=0.95,
                priority=10,
            ),
            ClassificationRule(
                name="add_liquidity",
                tx_type=TransactionType.ADD_LIQUIDITY,
                method_patterns=["addLiquidity", "addLiquidityETH", "mint"],
                confidence=0.9,
                priority=8,
            ),
            ClassificationRule(
                name="remove_liquidity",
                tx_type=TransactionType.REMOVE_LIQUIDITY,
                method_patterns=["removeLiquidity", "removeLiquidityETH", "burn"],
                confidence=0.9,
                priority=8,
            ),
            ClassificationRule(
                name="lending_deposit",
                tx_type=TransactionType.STAKE,
                method_patterns=["deposit", "supply", "mint"],
                protocol="aave",
                confidence=0.85,
                priority=7,
            ),
            ClassificationRule(
                name="lending_borrow",
                tx_type=TransactionType.BORROW,
                method_patterns=["borrow"],
                confidence=0.9,
                priority=8,
            ),
            ClassificationRule(
                name="lending_repay",
                tx_type=TransactionType.REPAY,
                method_patterns=["repay", "repayBorrow"],
                confidence=0.9,
                priority=8,
            ),
            ClassificationRule(
                name="transfer",
                tx_type=TransactionType.TRANSFER,
                method_patterns=["transfer", "transferFrom", "safeTransferFrom"],
                confidence=0.95,
                priority=5,
            ),
            ClassificationRule(
                name="nft_buy",
                tx_type=TransactionType.NFT_BUY,
                method_patterns=["buy", "fillOrder", "fulfillOrder", "executeTakerBid"],
                confidence=0.85,
                priority=9,
            ),
            ClassificationRule(
                name="bridge",
                tx_type=TransactionType.BRIDGE,
                method_patterns=["depositETH", "withdrawETH", "sendMessage", "relayMessage"],
                confidence=0.85,
                priority=8,
            ),
            ClassificationRule(
                name="approve",
                tx_type=TransactionType.APPROVE,
                method_patterns=["approve", "increaseAllowance"],
                confidence=0.99,
                priority=1,
            ),
        ]

    def _setup_default_protocols(self) -> None:
        """Setup known protocol signatures."""
        self._protocols = {
            "uniswap_v2": ProtocolSignature(
                protocol="uniswap_v2",
                chain="ethereum",
                router_address="0x7a250d5630b4cf539739df2c5dacb4c659f2488d",
                factory_address="0x5c69bee701ef814a2b6a3edd4b1652cb9cc5aa6f",
                method_signatures={
                    "swapExactTokensForTokens": "swap",
                    "swapExactETHForTokens": "swap_eth",
                    "addLiquidity": "add_liquidity",
                    "removeLiquidity": "remove_liquidity",
                },
                category="dex",
            ),
            "uniswap_v3": ProtocolSignature(
                protocol="uniswap_v3",
                chain="ethereum",
                router_address="0xe592427a0aece92de3edee1f18e0157c05861564",
                factory_address="0x1f98431c8ad98523631ae4a59f267346ea31f984",
                method_signatures={
                    "exactInputSingle": "swap",
                    "exactInput": "multi_swap",
                },
                category="dex",
            ),
            "aave_v3": ProtocolSignature(
                protocol="aave_v3",
                chain="ethereum",
                router_address="0x87870bca3f3fd6335c3f4ce8392d69350b4fa4e2",
                method_signatures={
                    "supply": "deposit",
                    "withdraw": "withdraw",
                    "borrow": "borrow",
                    "repay": "repay",
                },
                category="lending",
            ),
            "opensea": ProtocolSignature(
                protocol="opensea",
                chain="ethereum",
                router_address="0x00000000006c3852cbef3e08e8df289169ede581",
                method_signatures={
                    "fulfillOrder": "nft_trade",
                    "fulfillBasicOrder": "nft_trade",
                },
                category="nft",
            ),
        }

    def classify(self, transaction: Transaction) -> ClassificationResult:
        """Classify a transaction."""
        cache_key = f"{transaction.chain}:{transaction.tx_hash}"
        if cache_key in self._classification_cache:
            return self._classification_cache[cache_key]

        result = self._classify_internal(transaction)
        self._classification_cache[cache_key] = result
        self._total_classified += 1
        self._stats[result.tx_type.value] += 1
        return result

    def _classify_internal(self, transaction: Transaction) -> ClassificationResult:
        """Internal classification logic."""
        method = transaction.method
        if method and method in self.METHOD_SIGNATURES:
            tx_type = self.METHOD_SIGNATURES[method]
            confidence = 0.9
            protocol = None

            for rule in self._rules:
                if rule.matches_method(method):
                    if rule.priority >= 5:
                        return ClassificationResult(
                            tx_type=rule.tx_type,
                            protocol=rule.protocol,
                            confidence=rule.confidence,
                            method=method,
                            description=f"{rule.name}: {method}",
                        )

            return ClassificationResult(
                tx_type=tx_type,
                confidence=confidence,
                method=method,
                description=f"Method-based classification: {method}",
            )

        for rule in sorted(self._rules, key=lambda r: r.priority, reverse=True):
            if rule.matches_method(method):
                return ClassificationResult(
                    tx_type=rule.tx_type,
                    protocol=rule.protocol,
                    confidence=rule.confidence,
                    method=method,
                    description=f"Rule: {rule.name}",
                )

        if transaction.value_usd > 0:
            if transaction.tokens:
                return ClassificationResult(
                    tx_type=TransactionType.SWAP,
                    confidence=0.5,
                    method=method,
                    description="Heuristic: token transfer with value",
                )
            return ClassificationResult(
                tx_type=TransactionType.TRANSFER,
                confidence=0.6,
                method=method,
                description="Heuristic: value transfer",
            )

        return ClassificationResult(
            tx_type=TransactionType.UNKNOWN,
            confidence=0.1,
            method=method,
            description="Unable to classify",
        )

    def classify_batch(self, transactions: List[Transaction]) -> List[ClassificationResult]:
        """Classify a batch of transactions."""
        return [self.classify(tx) for tx in transactions]

    def identify_protocol(self, transaction: Transaction) -> Optional[str]:
        """Identify the protocol used in a transaction."""
        to_addr = transaction.to_address.lower()
        for name, protocol in self._protocols.items():
            if protocol.router_address.lower() == to_addr:
                return name
        return None

    def add_rule(self, rule: ClassificationRule) -> None:
        """Add a custom classification rule."""
        self._rules.append(rule)
        self._rules.sort(key=lambda r: r.priority, reverse=True)

    def remove_rule(self, name: str) -> bool:
        """Remove a classification rule by name."""
        for i, rule in enumerate(self._rules):
            if rule.name == name:
                self._rules.pop(i)
                return True
        return False

    def add_protocol(self, signature: ProtocolSignature) -> None:
        """Add a protocol signature."""
        self._protocols[signature.protocol] = signature

    def get_protocol(self, name: str) -> Optional[ProtocolSignature]:
        """Get a protocol signature by name."""
        return self._protocols.get(name)

    def get_supported_protocols(self) -> List[str]:
        """Get list of supported protocols."""
        return list(self._protocols.keys())

    def get_classification_stats(self) -> Dict[str, Any]:
        """Get classification statistics."""
        return {
            "total_classified": self._total_classified,
            "by_type": dict(self._stats),
            "rules_count": len(self._rules),
            "protocols_count": len(self._protocols),
            "cache_size": len(self._classification_cache),
        }

    def clear_cache(self) -> None:
        """Clear classification cache."""
        self._classification_cache.clear()

    def is_swap(self, transaction: Transaction) -> bool:
        """Check if transaction is a swap."""
        result = self.classify(transaction)
        return result.tx_type == TransactionType.SWAP

    def is_transfer(self, transaction: Transaction) -> bool:
        """Check if transaction is a transfer."""
        result = self.classify(transaction)
        return result.tx_type == TransactionType.TRANSFER

    def is_defi_interaction(self, transaction: Transaction) -> bool:
        """Check if transaction is a DeFi interaction."""
        result = self.classify(transaction)
        return result.is_defi_interaction

    def is_nft_trade(self, transaction: Transaction) -> bool:
        """Check if transaction is an NFT trade."""
        result = self.classify(transaction)
        return result.tx_type in (TransactionType.NFT_BUY, TransactionType.NFT_SELL, TransactionType.NFT_MINT)

    def get_trade_type_distribution(self) -> Dict[str, float]:
        """Get distribution of trade types as percentages."""
        if not self._stats:
            return {}
        total = sum(self._stats.values())
        return {k: round(v / total * 100, 2) for k, v in self._stats.items()}

    def reset(self) -> None:
        """Reset classifier state."""
        self._classification_cache.clear()
        self._stats.clear()
        self._total_classified = 0

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"TradeClassifier(rules={len(self._rules)}, "
            f"protocols={len(self._protocols)}, "
            f"classified={self._total_classified})"
        )
