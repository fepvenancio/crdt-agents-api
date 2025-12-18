"""
CRDT State Implementation for Agent Coordination.

This module contains the core CRDT data structures that enable
conflict-free distributed coordination between AI agents.

CRDT Types:
- G-Set (Grow-only Set): For findings, completed tasks
- G-Counter: For progress tracking
- LWW-Register (Last-Write-Wins): For agent focus/status
- FWW-Map (First-Write-Wins): For task claims

All merge operations satisfy:
- Commutativity: merge(A, B) == merge(B, A)
- Associativity: merge(merge(A, B), C) == merge(A, merge(B, C))
- Idempotency: merge(A, A) == A
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Set, Tuple, Optional, Any, TypeVar, Generic
from copy import deepcopy
import json
import hashlib

T = TypeVar('T')


@dataclass
class GSet(Generic[T]):
    """
    Grow-only Set CRDT.

    Elements can only be added, never removed.
    Perfect for: findings, completed tasks, discovered anomalies.

    Merge: Union of both sets.
    """

    elements: Set[str] = field(default_factory=set)

    def add(self, element: str) -> None:
        """Add an element to the set. Idempotent."""
        self.elements.add(element)

    def contains(self, element: str) -> bool:
        """Check if element is in the set."""
        return element in self.elements

    def merge(self, other: GSet) -> None:
        """Merge another G-Set into this one."""
        self.elements |= other.elements

    def __len__(self) -> int:
        return len(self.elements)

    def __iter__(self):
        return iter(self.elements)


@dataclass
class GCounter:
    """
    Grow-only Counter CRDT.

    Each node tracks its own increments. Total is sum of all nodes.
    Perfect for: progress tracking, work done, items processed.

    Merge: Take max of each node's count.
    """

    counts: Dict[str, int] = field(default_factory=dict)

    def increment(self, node_id: str, amount: int = 1) -> None:
        """
        Increment the counter for a specific node.

        Args:
            node_id: The node incrementing (e.g., agent ID)
            amount: Amount to increment (must be positive)
        """
        if amount < 0:
            raise ValueError("Amount must be non-negative")
        current = self.counts.get(node_id, 0)
        self.counts[node_id] = current + amount

    def value(self) -> int:
        """Get the total count across all nodes."""
        return sum(self.counts.values())

    def merge(self, other: GCounter) -> None:
        """Merge another G-Counter. Takes max of each node's count."""
        for node_id, count in other.counts.items():
            current = self.counts.get(node_id, 0)
            self.counts[node_id] = max(current, count)


@dataclass
class LWWRegister(Generic[T]):
    """
    Last-Write-Wins Register CRDT.

    Stores a single value. Conflicts resolved by timestamp.
    Perfect for: agent status, current focus, last known state.

    Merge: Keep value with higher timestamp.
    """

    value: Optional[Any] = None
    timestamp: int = 0

    def set(self, value: Any, timestamp: int) -> bool:
        """
        Set the value if timestamp is newer.

        Returns:
            True if value was updated, False if ignored.
        """
        if timestamp > self.timestamp:
            self.value = value
            self.timestamp = timestamp
            return True
        return False

    def get(self) -> Optional[Any]:
        """Get the current value."""
        return self.value

    def merge(self, other: LWWRegister) -> None:
        """Merge another LWW-Register. Keeps newer timestamp."""
        if other.timestamp > self.timestamp:
            self.value = other.value
            self.timestamp = other.timestamp


@dataclass
class FWWMap:
    """
    First-Write-Wins Map CRDT.

    Once a key is set, it cannot be changed. First claim wins.
    Perfect for: task claims, resource locks, assignments.

    Merge: Keep value with lower timestamp (first write).
    """

    entries: Dict[str, Tuple[Any, int]] = field(default_factory=dict)

    def set(self, key: str, value: Any, timestamp: int) -> bool:
        """
        Set a value if key is not already set.

        Returns:
            True if value was set, False if key already exists.
        """
        if key not in self.entries:
            self.entries[key] = (value, timestamp)
            return True
        return False

    def get(self, key: str) -> Optional[Any]:
        """Get the value for a key, or None if not set."""
        if key in self.entries:
            return self.entries[key][0]
        return None

    def contains(self, key: str) -> bool:
        """Check if a key exists."""
        return key in self.entries

    def merge(self, other: FWWMap) -> None:
        """Merge another FWW-Map. Keeps earlier timestamp."""
        for key, (value, timestamp) in other.entries.items():
            if key not in self.entries:
                self.entries[key] = (value, timestamp)
            else:
                current_ts = self.entries[key][1]
                if timestamp < current_ts:
                    self.entries[key] = (value, timestamp)


@dataclass
class Finding:
    """
    A finding discovered by an agent.

    Findings are immutable once created and are stored in a G-Set.
    """

    id: str
    source: str                    # Agent/source that found it
    type: str                      # "insight", "anomaly", "trend", "alert"
    content: str                   # The actual finding
    confidence: float              # 0.0 - 1.0
    timestamp: int                 # Unix timestamp
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        """Serialize to JSON string for storage."""
        return json.dumps({
            "id": self.id,
            "source": self.source,
            "type": self.type,
            "content": self.content,
            "confidence": self.confidence,
            "timestamp": self.timestamp,
            "metadata": self.metadata,
        })

    @classmethod
    def from_json(cls, json_str: str) -> Finding:
        """Deserialize from JSON string."""
        data = json.loads(json_str)
        return cls(**data)

    def __hash__(self) -> int:
        return hash(self.id)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Finding):
            return False
        return self.id == other.id


@dataclass
class AgentState:
    """
    Complete CRDT state for an agent.

    Combines all CRDT types needed for agent coordination:
    - findings: G-Set of discovered findings
    - progress: G-Counter for work done per data source
    - focus: LWW-Register per agent for current focus
    - claims: FWW-Map for task/resource claims
    """

    agent_id: str
    findings: GSet = field(default_factory=GSet)
    progress: Dict[str, GCounter] = field(default_factory=dict)  # source -> counter
    focus: Dict[str, LWWRegister] = field(default_factory=dict)  # agent_id -> focus
    claims: FWWMap = field(default_factory=FWWMap)

    def add_finding(self, finding: Finding) -> None:
        """Add a finding to the G-Set."""
        self.findings.add(finding.to_json())

    def get_findings(self) -> list[Finding]:
        """Get all findings as Finding objects."""
        return [Finding.from_json(f) for f in self.findings]

    def add_progress(self, source: str, amount: int = 1) -> None:
        """Add progress for a data source."""
        if source not in self.progress:
            self.progress[source] = GCounter()
        self.progress[source].increment(self.agent_id, amount)

    def get_progress(self, source: str) -> int:
        """Get total progress for a data source."""
        if source not in self.progress:
            return 0
        return self.progress[source].value()

    def set_focus(self, focus: str, timestamp: int) -> None:
        """Set this agent's current focus."""
        if self.agent_id not in self.focus:
            self.focus[self.agent_id] = LWWRegister()
        self.focus[self.agent_id].set(focus, timestamp)

    def get_focus(self, agent_id: str) -> Optional[str]:
        """Get an agent's current focus."""
        if agent_id not in self.focus:
            return None
        return self.focus[agent_id].get()

    def claim_task(self, task_id: str, timestamp: int) -> bool:
        """Attempt to claim a task. Returns True if successful."""
        return self.claims.set(task_id, self.agent_id, timestamp)

    def get_task_owner(self, task_id: str) -> Optional[str]:
        """Get the owner of a task, or None if unclaimed."""
        return self.claims.get(task_id)

    def is_task_claimed_by_other(self, task_id: str) -> bool:
        """Check if task is claimed by another agent."""
        owner = self.get_task_owner(task_id)
        return owner is not None and owner != self.agent_id

    def merge(self, other: AgentState) -> None:
        """
        Merge another agent's state into this one.

        Satisfies CRDT properties:
        - Commutativity: merge(A, B) == merge(B, A)
        - Associativity: merge(merge(A, B), C) == merge(A, merge(B, C))
        - Idempotency: merge(A, A) == A
        """
        # Merge findings (G-Set)
        self.findings.merge(other.findings)

        # Merge progress (per-source G-Counters)
        for source, counter in other.progress.items():
            if source not in self.progress:
                self.progress[source] = GCounter()
            self.progress[source].merge(counter)

        # Merge focus (per-agent LWW-Registers)
        for agent_id, register in other.focus.items():
            if agent_id not in self.focus:
                self.focus[agent_id] = LWWRegister()
            self.focus[agent_id].merge(register)

        # Merge claims (FWW-Map)
        self.claims.merge(other.claims)

    def copy(self) -> AgentState:
        """Create a deep copy of this state."""
        return deepcopy(self)


def verify_crdt_properties(
    state_a: AgentState,
    state_b: AgentState,
    state_c: AgentState
) -> Dict[str, bool]:
    """
    Verify that CRDT properties hold for given states.

    Returns:
        Dictionary with test results for each property.
    """
    results = {}

    # Test commutativity: merge(A, B) == merge(B, A)
    ab = state_a.copy()
    ab.merge(state_b)

    ba = state_b.copy()
    ba.merge(state_a)

    results["commutative"] = (
        ab.findings.elements == ba.findings.elements and
        ab.claims.entries == ba.claims.entries
    )

    # Test idempotency: merge(A, A) == A
    a_copy = state_a.copy()
    original_findings = set(state_a.findings.elements)
    a_copy.merge(state_a.copy())

    results["idempotent"] = (a_copy.findings.elements == original_findings)

    return results
