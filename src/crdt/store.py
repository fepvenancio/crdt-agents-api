"""
Redis-backed CRDT Store for Agent Coordination.

This module provides a persistent, distributed CRDT store using Redis.
Agents can sync their state through this store, and the CRDT properties
ensure conflict-free merging.
"""

from __future__ import annotations

import json
import time
from typing import Optional, Set, Dict, Any, List
from dataclasses import dataclass

try:
    import redis
except ImportError:
    redis = None  # Will fail gracefully if Redis not installed

from .state import AgentState, Finding, GSet, GCounter, LWWRegister, FWWMap


class CRDTStore:
    """
    Redis-backed CRDT store with automatic merge semantics.

    This store provides a distributed state store for multiple agents.
    All operations maintain CRDT properties, ensuring eventual consistency.

    Usage:
        store = CRDTStore("redis://localhost:6379", "my-analysis")
        store.add_finding(finding)
        store.increment_progress("stripe", 100)
        all_findings = store.get_findings()
    """

    def __init__(self, redis_url: str, namespace: str):
        """
        Initialize the CRDT store.

        Args:
            redis_url: Redis connection URL (e.g., "redis://localhost:6379")
            namespace: Namespace for this analysis session
        """
        if redis is None:
            raise ImportError("redis package required. Install with: pip install redis")

        self.redis = redis.from_url(redis_url, decode_responses=True)
        self.namespace = namespace

    def _key(self, *parts: str) -> str:
        """Build a namespaced Redis key."""
        return f"crdt:{self.namespace}:{':'.join(parts)}"

    # =========================================================================
    # G-Set: Findings (only grow)
    # =========================================================================

    def add_finding(self, finding: Finding) -> None:
        """
        Add a finding to the G-Set. Idempotent.

        The finding is stored by its ID, so adding the same finding
        multiple times has no effect (G-Set property).
        """
        key = self._key("findings")
        self.redis.sadd(key, finding.to_json())

    def get_findings(self) -> List[Finding]:
        """Get all findings across all agents."""
        key = self._key("findings")
        findings_json = self.redis.smembers(key)
        return [Finding.from_json(f) for f in findings_json]

    def get_findings_by_source(self, source: str) -> List[Finding]:
        """Get findings from a specific source/agent."""
        all_findings = self.get_findings()
        return [f for f in all_findings if f.source == source]

    def get_findings_by_type(self, finding_type: str) -> List[Finding]:
        """Get findings of a specific type."""
        all_findings = self.get_findings()
        return [f for f in all_findings if f.type == finding_type]

    def finding_count(self) -> int:
        """Get total number of findings."""
        key = self._key("findings")
        return self.redis.scard(key)

    # =========================================================================
    # G-Counter: Progress tracking
    # =========================================================================

    def increment_progress(self, source: str, agent_id: str, amount: int = 1) -> None:
        """
        Increment progress counter for a source.

        Each agent tracks its own progress. Total is sum of all agents.
        """
        if amount < 0:
            raise ValueError("Amount must be non-negative")

        key = self._key("progress", source, agent_id)
        self.redis.incrby(key, amount)

    def get_progress(self, source: str) -> int:
        """Get total progress for a source across all agents."""
        pattern = self._key("progress", source, "*")
        total = 0
        for key in self.redis.scan_iter(pattern):
            value = self.redis.get(key)
            if value:
                total += int(value)
        return total

    def get_progress_by_agent(self, source: str, agent_id: str) -> int:
        """Get progress for a specific agent on a source."""
        key = self._key("progress", source, agent_id)
        value = self.redis.get(key)
        return int(value) if value else 0

    # =========================================================================
    # LWW-Register: Agent focus/status
    # =========================================================================

    def set_focus(self, agent_id: str, focus: str, timestamp: Optional[int] = None) -> bool:
        """
        Update an agent's current focus area.

        Uses Last-Write-Wins semantics. Only updates if timestamp is newer.

        Returns:
            True if focus was updated, False if ignored (older timestamp).
        """
        if timestamp is None:
            timestamp = int(time.time() * 1000)

        key = self._key("focus", agent_id)

        # Atomic check-and-set using Lua script
        lua_script = """
        local current = redis.call('GET', KEYS[1])
        if current then
            local data = cjson.decode(current)
            if tonumber(ARGV[2]) <= data.timestamp then
                return 0
            end
        end
        redis.call('SET', KEYS[1], ARGV[1])
        return 1
        """

        data = json.dumps({"focus": focus, "timestamp": timestamp})
        result = self.redis.eval(lua_script, 1, key, data, str(timestamp))
        return result == 1

    def get_focus(self, agent_id: str) -> Optional[str]:
        """Get an agent's current focus."""
        key = self._key("focus", agent_id)
        value = self.redis.get(key)
        if value:
            data = json.loads(value)
            return data.get("focus")
        return None

    def get_all_agent_focus(self) -> Dict[str, str]:
        """Get focus for all known agents."""
        pattern = self._key("focus", "*")
        result = {}
        for key in self.redis.scan_iter(pattern):
            agent_id = key.split(":")[-1]
            value = self.redis.get(key)
            if value:
                data = json.loads(value)
                result[agent_id] = data.get("focus")
        return result

    # =========================================================================
    # FWW-Map: Task claims
    # =========================================================================

    def claim_task(self, task_id: str, agent_id: str, timestamp: Optional[int] = None) -> bool:
        """
        Attempt to claim a task. First write wins.

        Returns:
            True if claim was successful, False if already claimed.
        """
        if timestamp is None:
            timestamp = int(time.time() * 1000)

        key = self._key("claims", task_id)

        # Atomic first-write using SETNX
        data = json.dumps({"agent_id": agent_id, "timestamp": timestamp})
        return bool(self.redis.setnx(key, data))

    def get_task_owner(self, task_id: str) -> Optional[str]:
        """Get the owner of a task, or None if unclaimed."""
        key = self._key("claims", task_id)
        value = self.redis.get(key)
        if value:
            data = json.loads(value)
            return data.get("agent_id")
        return None

    def is_task_claimed(self, task_id: str) -> bool:
        """Check if a task is claimed."""
        key = self._key("claims", task_id)
        return self.redis.exists(key) > 0

    def get_all_claims(self) -> Dict[str, str]:
        """Get all task claims (task_id -> agent_id)."""
        pattern = self._key("claims", "*")
        result = {}
        for key in self.redis.scan_iter(pattern):
            task_id = key.split(":")[-1]
            value = self.redis.get(key)
            if value:
                data = json.loads(value)
                result[task_id] = data.get("agent_id")
        return result

    # =========================================================================
    # Utility methods
    # =========================================================================

    def clear(self) -> None:
        """Clear all data in this namespace. USE WITH CAUTION."""
        pattern = self._key("*")
        keys = list(self.redis.scan_iter(pattern))
        if keys:
            self.redis.delete(*keys)

    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about the current state."""
        return {
            "namespace": self.namespace,
            "findings_count": self.finding_count(),
            "active_agents": len(self.get_all_agent_focus()),
            "claimed_tasks": len(self.get_all_claims()),
        }


class InMemoryCRDTStore:
    """
    In-memory CRDT store for testing and development.

    Same interface as CRDTStore but doesn't require Redis.
    """

    def __init__(self, namespace: str = "test"):
        self.namespace = namespace
        self.findings: Set[str] = set()
        self.progress: Dict[str, Dict[str, int]] = {}
        self.focus: Dict[str, Dict[str, Any]] = {}
        self.claims: Dict[str, Dict[str, Any]] = {}

    def add_finding(self, finding: Finding) -> None:
        self.findings.add(finding.to_json())

    def get_findings(self) -> List[Finding]:
        return [Finding.from_json(f) for f in self.findings]

    def finding_count(self) -> int:
        return len(self.findings)

    def increment_progress(self, source: str, agent_id: str, amount: int = 1) -> None:
        if source not in self.progress:
            self.progress[source] = {}
        current = self.progress[source].get(agent_id, 0)
        self.progress[source][agent_id] = current + amount

    def get_progress(self, source: str) -> int:
        if source not in self.progress:
            return 0
        return sum(self.progress[source].values())

    def set_focus(self, agent_id: str, focus: str, timestamp: Optional[int] = None) -> bool:
        if timestamp is None:
            timestamp = int(time.time() * 1000)
        if agent_id in self.focus:
            if timestamp <= self.focus[agent_id]["timestamp"]:
                return False
        self.focus[agent_id] = {"focus": focus, "timestamp": timestamp}
        return True

    def get_focus(self, agent_id: str) -> Optional[str]:
        if agent_id in self.focus:
            return self.focus[agent_id]["focus"]
        return None

    def claim_task(self, task_id: str, agent_id: str, timestamp: Optional[int] = None) -> bool:
        if task_id in self.claims:
            return False
        if timestamp is None:
            timestamp = int(time.time() * 1000)
        self.claims[task_id] = {"agent_id": agent_id, "timestamp": timestamp}
        return True

    def get_task_owner(self, task_id: str) -> Optional[str]:
        if task_id in self.claims:
            return self.claims[task_id]["agent_id"]
        return None

    def is_task_claimed(self, task_id: str) -> bool:
        return task_id in self.claims

    def clear(self) -> None:
        self.findings.clear()
        self.progress.clear()
        self.focus.clear()
        self.claims.clear()

    def get_stats(self) -> Dict[str, Any]:
        return {
            "namespace": self.namespace,
            "findings_count": self.finding_count(),
            "active_agents": len(self.focus),
            "claimed_tasks": len(self.claims),
        }
