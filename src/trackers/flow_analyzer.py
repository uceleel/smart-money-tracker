"""Token flow analysis system.

Tracks token movements between wallets, identifies flow patterns,
detects circular flows, and analyzes cross-chain movements.
"""

import logging
import math
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Set, Tuple
from datetime import datetime, timezone, timedelta

from src.core.config import Config, FlowConfig
from src.core.models import (
    Token, TokenFlow, FlowPath, Transaction,
    FlowDirection, TransactionType, WalletProfile,
    create_token,
)

logger = logging.getLogger(__name__)


@dataclass
class FlowSummary:
    """Summary of token flows for an address or token."""
    total_inflow_usd: float = 0.0
    total_outflow_usd: float = 0.0
    total_inflow_count: int = 0
    total_outflow_count: int = 0
    unique_sources: int = 0
    unique_destinations: int = 0
    largest_inflow_usd: float = 0.0
    largest_outflow_usd: float = 0.0
    avg_inflow_usd: float = 0.0
    avg_outflow_usd: float = 0.0
    top_sources: List[Tuple[str, float]] = field(default_factory=list)
    top_destinations: List[Tuple[str, float]] = field(default_factory=list)
    tokens_received: Dict[str, float] = field(default_factory=dict)
    tokens_sent: Dict[str, float] = field(default_factory=dict)

    @property
    def net_flow(self) -> float:
        """Net flow (inflow - outflow)."""
        return self.total_inflow_usd - self.total_outflow_usd

    @property
    def flow_ratio(self) -> float:
        """Ratio of inflows to outflows."""
        if self.total_outflow_usd > 0:
            return self.total_inflow_usd / self.total_outflow_usd
        return float("inf") if self.total_inflow_usd > 0 else 0.0

    @property
    def is_net_receiver(self) -> bool:
        """Check if address is a net receiver."""
        return self.total_inflow_usd > self.total_outflow_usd

    @property
    def total_volume(self) -> float:
        """Total volume (inflows + outflows)."""
        return self.total_inflow_usd + self.total_outflow_usd


@dataclass
class FlowPattern:
    """A detected flow pattern."""
    pattern_type: str  # accumulation, distribution, circular, bridge, wash
    addresses: List[str] = field(default_factory=list)
    tokens: List[str] = field(default_factory=list)
    total_value_usd: float = 0.0
    num_flows: int = 0
    confidence: float = 0.0
    time_span_hours: float = 0.0
    description: str = ""
    is_suspicious: bool = False
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AddressInteraction:
    """Interaction between two addresses."""
    from_address: str
    to_address: str
    total_value_usd: float = 0.0
    num_transactions: int = 0
    tokens: Set[str] = field(default_factory=set)
    first_seen: Optional[datetime] = None
    last_seen: Optional[datetime] = None

    @property
    def avg_transaction_value(self) -> float:
        """Average transaction value."""
        return self.total_value_usd / self.num_transactions if self.num_transactions > 0 else 0


class FlowAnalyzer:
    """Analyze token flows between wallets and protocols."""

    def __init__(self, config: Optional[Config] = None):
        """Initialize flow analyzer."""
        self.config = config or Config()
        self.flow_config = self.config.flow_config
        self._flows: List[TokenFlow] = []
        self._flow_paths: List[FlowPath] = []
        self._address_summary: Dict[str, FlowSummary] = {}
        self._interactions: Dict[str, AddressInteraction] = {}
        self._patterns: List[FlowPattern] = []
        self._token_flows: Dict[str, List[TokenFlow]] = defaultdict(list)
        self._address_flows: Dict[str, List[TokenFlow]] = defaultdict(list)
        self._graph: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self._flow_count = 0

    def add_flow(self, flow: TokenFlow) -> None:
        """Add a token flow to the analyzer."""
        self._flows.append(flow)
        self._flow_count += 1

        if flow.token:
            self._token_flows[flow.token.symbol].append(flow)

        self._address_flows[flow.from_address.lower()].append(flow)
        self._address_flows[flow.to_address.lower()].append(flow)

        self._graph[flow.from_address.lower()][flow.to_address.lower()] += flow.value_usd

        self._update_interaction(flow)

        if len(self._flows) > 100000:
            self._flows = self._flows[-50000:]

    def _update_interaction(self, flow: TokenFlow) -> None:
        """Update interaction data for a flow."""
        key = self._interaction_key(flow.from_address, flow.to_address)
        if key not in self._interactions:
            self._interactions[key] = AddressInteraction(
                from_address=flow.from_address.lower(),
                to_address=flow.to_address.lower(),
                first_seen=flow.timestamp,
            )
        interaction = self._interactions[key]
        interaction.total_value_usd += flow.value_usd
        interaction.num_transactions += 1
        interaction.last_seen = flow.timestamp
        if flow.token:
            interaction.tokens.add(flow.token.symbol)

    @staticmethod
    def _interaction_key(addr1: str, addr2: str) -> str:
        """Create a unique key for an interaction."""
        return f"{addr1.lower()}:{addr2.lower()}"

    def get_address_summary(self, address: str) -> FlowSummary:
        """Get flow summary for an address."""
        key = address.lower()
        if key in self._address_summary:
            return self._address_summary[key]

        summary = FlowSummary()
        inflows = [f for f in self._address_flows.get(key, []) if f.to_address.lower() == key]
        outflows = [f for f in self._address_flows.get(key, []) if f.from_address.lower() == key]

        summary.total_inflow_usd = sum(f.value_usd for f in inflows)
        summary.total_outflow_usd = sum(f.value_usd for f in outflows)
        summary.total_inflow_count = len(inflows)
        summary.total_outflow_count = len(outflows)

        sources: Dict[str, float] = defaultdict(float)
        destinations: Dict[str, float] = defaultdict(float)

        for f in inflows:
            sources[f.from_address.lower()] += f.value_usd
            if f.token:
                summary.tokens_received[f.token.symbol] = (
                    summary.tokens_received.get(f.token.symbol, 0) + f.value_usd
                )

        for f in outflows:
            destinations[f.to_address.lower()] += f.value_usd
            if f.token:
                summary.tokens_sent[f.token.symbol] = (
                    summary.tokens_sent.get(f.token.symbol, 0) + f.value_usd
                )

        summary.unique_sources = len(sources)
        summary.unique_destinations = len(destinations)
        summary.top_sources = sorted(sources.items(), key=lambda x: x[1], reverse=True)[:10]
        summary.top_destinations = sorted(destinations.items(), key=lambda x: x[1], reverse=True)[:10]

        if inflows:
            summary.largest_inflow_usd = max(f.value_usd for f in inflows)
            summary.avg_inflow_usd = summary.total_inflow_usd / len(inflows)
        if outflows:
            summary.largest_outflow_usd = max(f.value_usd for f in outflows)
            summary.avg_outflow_usd = summary.total_outflow_usd / len(outflows)

        self._address_summary[key] = summary
        return summary

    def trace_flow(
        self,
        start_address: str,
        max_hops: int = 5,
        min_value_usd: float = 0,
    ) -> List[FlowPath]:
        """Trace token flow from a starting address."""
        paths: List[FlowPath] = []
        visited: Set[str] = set()
        self._trace_recursive(
            start_address.lower(), [], visited, paths, max_hops, min_value_usd, 0
        )
        return paths

    def _trace_recursive(
        self,
        current: str,
        current_path: List[TokenFlow],
        visited: Set[str],
        paths: List[FlowPath],
        max_hops: int,
        min_value_usd: float,
        depth: int,
    ) -> None:
        """Recursively trace flow paths."""
        if depth >= max_hops or current in visited:
            if len(current_path) >= 2:
                total_value = sum(f.value_usd for f in current_path)
                if total_value >= min_value_usd:
                    path = FlowPath(
                        flows=list(current_path),
                        source_address=current_path[0].from_address,
                        destination_address=current_path[-1].to_address,
                        total_value_usd=total_value,
                        num_hops=len(current_path),
                        detected_at=datetime.now(timezone.utc),
                    )
                    paths.append(path)
            return

        visited.add(current)
        outgoing = [f for f in self._address_flows.get(current, []) if f.from_address.lower() == current]

        for flow in outgoing:
            current_path.append(flow)
            self._trace_recursive(
                flow.to_address.lower(), current_path, visited, paths, max_hops, min_value_usd, depth + 1
            )
            current_path.pop()

        visited.discard(current)

    def detect_circular_flows(self, time_window_hours: int = 24) -> List[FlowPath]:
        """Detect circular flow patterns."""
        circular = []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        recent = [f for f in self._flows if f.timestamp and f.timestamp >= cutoff]

        address_flows: Dict[str, List[TokenFlow]] = defaultdict(list)
        for flow in recent:
            address_flows[flow.from_address.lower()].append(flow)

        for start_addr in address_flows:
            visited: Set[str] = set()
            path: List[TokenFlow] = []
            self._find_cycle(start_addr, start_addr, address_flows, visited, path, circular, 0, 5)

        self._flow_paths.extend(circular)
        return circular

    def _find_cycle(
        self,
        start: str,
        current: str,
        graph: Dict[str, List[TokenFlow]],
        visited: Set[str],
        path: List[TokenFlow],
        results: List[FlowPath],
        depth: int,
        max_depth: int,
    ) -> None:
        """Find cycle in flow graph."""
        if depth >= max_depth:
            return
        visited.add(current)

        for flow in graph.get(current, []):
            next_addr = flow.to_address.lower()
            if next_addr == start and len(path) >= 2:
                total = sum(f.value_usd for f in path) + flow.value_usd
                cycle_path = FlowPath(
                    flows=list(path) + [flow],
                    source_address=start,
                    destination_address=start,
                    total_value_usd=total,
                    num_hops=len(path) + 1,
                    is_circular=True,
                    detected_at=datetime.now(timezone.utc),
                )
                results.append(cycle_path)
            elif next_addr not in visited:
                path.append(flow)
                self._find_cycle(start, next_addr, graph, visited, path, results, depth + 1, max_depth)
                path.pop()

        visited.discard(current)

    def detect_flow_patterns(self, time_window_hours: int = 24) -> List[FlowPattern]:
        """Detect various flow patterns."""
        patterns: List[FlowPattern] = []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=time_window_hours)
        recent = [f for f in self._flows if f.timestamp and f.timestamp >= cutoff]

        patterns.extend(self._detect_accumulation_patterns(recent))
        patterns.extend(self._detect_distribution_patterns(recent))
        patterns.extend(self._detect_wash_patterns(recent))

        self._patterns.extend(patterns)
        return patterns

    def _detect_accumulation_patterns(self, flows: List[TokenFlow]) -> List[FlowPattern]:
        """Detect accumulation patterns (many inflows to one address)."""
        patterns = []
        receiver_amounts: Dict[str, float] = defaultdict(float)
        receiver_sources: Dict[str, Set[str]] = defaultdict(set)
        receiver_tokens: Dict[str, Set[str]] = defaultdict(set)

        for f in flows:
            receiver_amounts[f.to_address.lower()] += f.value_usd
            receiver_sources[f.to_address.lower()].add(f.from_address.lower())
            if f.token:
                receiver_tokens[f.to_address.lower()].add(f.token.symbol)

        for addr, amount in receiver_amounts.items():
            if (
                amount >= self.flow_config.suspicious_flow_threshold
                and len(receiver_sources[addr]) >= 3
            ):
                patterns.append(FlowPattern(
                    pattern_type="accumulation",
                    addresses=[addr],
                    tokens=list(receiver_tokens[addr]),
                    total_value_usd=amount,
                    num_flows=len(receiver_sources[addr]),
                    confidence=min(0.9, len(receiver_sources[addr]) / 10),
                    description=f"Accumulation: ${amount:,.0f} from {len(receiver_sources[addr])} sources",
                ))
        return patterns

    def _detect_distribution_patterns(self, flows: List[TokenFlow]) -> List[FlowPattern]:
        """Detect distribution patterns (one address sending to many)."""
        patterns = []
        sender_amounts: Dict[str, float] = defaultdict(float)
        sender_destinations: Dict[str, Set[str]] = defaultdict(set)

        for f in flows:
            sender_amounts[f.from_address.lower()] += f.value_usd
            sender_destinations[f.from_address.lower()].add(f.to_address.lower())

        for addr, amount in sender_amounts.items():
            if (
                amount >= self.flow_config.suspicious_flow_threshold
                and len(sender_destinations[addr]) >= 3
            ):
                patterns.append(FlowPattern(
                    pattern_type="distribution",
                    addresses=[addr],
                    total_value_usd=amount,
                    num_flows=len(sender_destinations[addr]),
                    confidence=min(0.85, len(sender_destinations[addr]) / 10),
                    description=f"Distribution: ${amount:,.0f} to {len(sender_destinations[addr])} destinations",
                ))
        return patterns

    def _detect_wash_patterns(self, flows: List[TokenFlow]) -> List[FlowPattern]:
        """Detect potential wash trading patterns."""
        patterns = []
        for interaction in self._interactions.values():
            if interaction.total_value_usd >= self.flow_config.suspicious_flow_threshold:
                reverse_key = self._interaction_key(interaction.to_address, interaction.from_address)
                reverse = self._interactions.get(reverse_key)
                if reverse:
                    back_ratio = reverse.total_value_usd / interaction.total_value_usd
                    if 0.8 <= back_ratio <= 1.2:
                        patterns.append(FlowPattern(
                            pattern_type="wash_trading",
                            addresses=[interaction.from_address, interaction.to_address],
                            total_value_usd=interaction.total_value_usd + reverse.total_value_usd,
                            num_flows=interaction.num_transactions + reverse.num_transactions,
                            confidence=0.7,
                            is_suspicious=True,
                            description=(
                                f"Wash trading: ${interaction.total_value_usd:,.0f} "
                                f"bidirectional flow between {interaction.from_address[:10]}..."
                            ),
                        ))
        return patterns

    def get_top_flows(
        self,
        limit: int = 10,
        min_value: float = 0,
        direction: Optional[FlowDirection] = None,
    ) -> List[TokenFlow]:
        """Get top flows by value."""
        flows = self._flows
        if min_value > 0:
            flows = [f for f in flows if f.value_usd >= min_value]
        if direction:
            flows = [f for f in flows if f.direction == direction]
        return sorted(flows, key=lambda f: f.value_usd, reverse=True)[:limit]

    def get_interactions(
        self,
        address: str,
        min_value: float = 0,
    ) -> List[AddressInteraction]:
        """Get all interactions for an address."""
        addr = address.lower()
        interactions = [
            i for i in self._interactions.values()
            if i.from_address == addr or i.to_address == addr
        ]
        if min_value > 0:
            interactions = [i for i in interactions if i.total_value_usd >= min_value]
        return sorted(interactions, key=lambda i: i.total_value_usd, reverse=True)

    def get_token_flow_summary(self, token_symbol: str) -> FlowSummary:
        """Get flow summary for a specific token."""
        flows = self._token_flows.get(token_symbol, [])
        summary = FlowSummary()
        inflows = [f for f in flows if f.value_usd > 0]
        outflows = flows

        summary.total_inflow_usd = sum(f.value_usd for f in inflows)
        summary.total_inflow_count = len(inflows)

        return summary

    def get_flow_network(self, min_value: float = 0) -> Dict[str, Dict[str, float]]:
        """Get the flow network as adjacency list."""
        if min_value <= 0:
            return {k: dict(v) for k, v in self._graph.items()}
        return {
            k: {dest: val for dest, val in v.items() if val >= min_value}
            for k, v in self._graph.items()
        }

    def get_patterns(self, pattern_type: Optional[str] = None) -> List[FlowPattern]:
        """Get detected patterns, optionally filtered by type."""
        if pattern_type:
            return [p for p in self._patterns if p.pattern_type == pattern_type]
        return list(self._patterns)

    def get_statistics(self) -> Dict[str, Any]:
        """Get flow analysis statistics."""
        return {
            "total_flows": self._flow_count,
            "total_paths": len(self._flow_paths),
            "total_patterns": len(self._patterns),
            "unique_addresses": len(self._graph),
            "unique_interactions": len(self._interactions),
            "suspicious_patterns": sum(1 for p in self._patterns if p.is_suspicious),
        }

    def clear_cache(self) -> None:
        """Clear cached summaries."""
        self._address_summary.clear()

    def reset(self) -> None:
        """Reset all analysis data."""
        self._flows.clear()
        self._flow_paths.clear()
        self._address_summary.clear()
        self._interactions.clear()
        self._patterns.clear()
        self._token_flows.clear()
        self._address_flows.clear()
        self._graph.clear()
        self._flow_count = 0

    def __repr__(self) -> str:
        """String representation."""
        return (
            f"FlowAnalyzer(flows={self._flow_count}, "
            f"paths={len(self._flow_paths)}, "
            f"patterns={len(self._patterns)})"
        )
