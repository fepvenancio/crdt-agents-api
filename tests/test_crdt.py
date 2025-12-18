"""
Tests for CRDT data structures.

These tests verify the fundamental CRDT properties:
- Commutativity: merge(A, B) == merge(B, A)
- Associativity: merge(merge(A, B), C) == merge(A, merge(B, C))
- Idempotency: merge(A, A) == A
"""

import pytest
from copy import deepcopy

from src.crdt.state import (
    GSet, GCounter, LWWRegister, FWWMap,
    Finding, AgentState, verify_crdt_properties
)


class TestGSet:
    """Tests for Grow-only Set."""

    def test_add_element(self):
        gset = GSet()
        gset.add("item1")
        assert gset.contains("item1")
        assert len(gset) == 1

    def test_add_idempotent(self):
        gset = GSet()
        gset.add("item1")
        gset.add("item1")
        assert len(gset) == 1

    def test_merge_union(self):
        gset1 = GSet()
        gset1.add("a")
        gset1.add("b")

        gset2 = GSet()
        gset2.add("b")
        gset2.add("c")

        gset1.merge(gset2)
        assert gset1.contains("a")
        assert gset1.contains("b")
        assert gset1.contains("c")
        assert len(gset1) == 3

    def test_merge_commutative(self):
        gset1 = GSet()
        gset1.add("a")

        gset2 = GSet()
        gset2.add("b")

        # merge(A, B)
        ab = deepcopy(gset1)
        ab.merge(gset2)

        # merge(B, A)
        ba = deepcopy(gset2)
        ba.merge(gset1)

        assert ab.elements == ba.elements

    def test_merge_idempotent(self):
        gset = GSet()
        gset.add("a")
        gset.add("b")

        original = set(gset.elements)
        gset.merge(deepcopy(gset))

        assert gset.elements == original


class TestGCounter:
    """Tests for Grow-only Counter."""

    def test_increment(self):
        counter = GCounter()
        counter.increment("node1", 5)
        assert counter.value() == 5

    def test_increment_multiple_nodes(self):
        counter = GCounter()
        counter.increment("node1", 5)
        counter.increment("node2", 3)
        assert counter.value() == 8

    def test_increment_negative_raises(self):
        counter = GCounter()
        with pytest.raises(ValueError):
            counter.increment("node1", -1)

    def test_merge_takes_max(self):
        counter1 = GCounter()
        counter1.increment("node1", 5)
        counter1.increment("node2", 3)

        counter2 = GCounter()
        counter2.increment("node1", 3)  # Less than counter1
        counter2.increment("node2", 7)  # More than counter1
        counter2.increment("node3", 2)  # New node

        counter1.merge(counter2)
        assert counter1.counts["node1"] == 5  # Max
        assert counter1.counts["node2"] == 7  # Max
        assert counter1.counts["node3"] == 2  # New
        assert counter1.value() == 14


class TestLWWRegister:
    """Tests for Last-Write-Wins Register."""

    def test_set_value(self):
        reg = LWWRegister()
        reg.set("hello", 100)
        assert reg.get() == "hello"

    def test_newer_timestamp_wins(self):
        reg = LWWRegister()
        reg.set("old", 100)
        reg.set("new", 200)
        assert reg.get() == "new"

    def test_older_timestamp_ignored(self):
        reg = LWWRegister()
        reg.set("new", 200)
        result = reg.set("old", 100)
        assert result is False
        assert reg.get() == "new"

    def test_merge_keeps_newer(self):
        reg1 = LWWRegister()
        reg1.set("old", 100)

        reg2 = LWWRegister()
        reg2.set("new", 200)

        reg1.merge(reg2)
        assert reg1.get() == "new"


class TestFWWMap:
    """Tests for First-Write-Wins Map."""

    def test_first_write_succeeds(self):
        fww = FWWMap()
        result = fww.set("key1", "agent1", 100)
        assert result is True
        assert fww.get("key1") == "agent1"

    def test_second_write_fails(self):
        fww = FWWMap()
        fww.set("key1", "agent1", 100)
        result = fww.set("key1", "agent2", 200)
        assert result is False
        assert fww.get("key1") == "agent1"

    def test_merge_keeps_earlier(self):
        fww1 = FWWMap()
        fww1.set("key1", "agent1", 200)  # Later

        fww2 = FWWMap()
        fww2.set("key1", "agent2", 100)  # Earlier

        fww1.merge(fww2)
        assert fww1.get("key1") == "agent2"  # Earlier wins


class TestFinding:
    """Tests for Finding dataclass."""

    def test_to_json_roundtrip(self):
        finding = Finding(
            id="test-id",
            source="test-agent",
            type="insight",
            content="Test content",
            confidence=0.9,
            timestamp=1234567890,
            metadata={"key": "value"}
        )

        json_str = finding.to_json()
        restored = Finding.from_json(json_str)

        assert restored.id == finding.id
        assert restored.source == finding.source
        assert restored.content == finding.content
        assert restored.metadata == finding.metadata

    def test_hash_by_id(self):
        f1 = Finding(id="same", source="a", type="x", content="c", confidence=0.5, timestamp=1)
        f2 = Finding(id="same", source="b", type="y", content="d", confidence=0.9, timestamp=2)
        assert hash(f1) == hash(f2)


class TestAgentState:
    """Tests for AgentState composition."""

    def test_add_finding(self):
        state = AgentState(agent_id="agent1")
        finding = Finding(
            id="f1", source="agent1", type="insight",
            content="test", confidence=0.8, timestamp=1000
        )
        state.add_finding(finding)
        assert len(state.findings) == 1

    def test_claim_task(self):
        state = AgentState(agent_id="agent1")
        result = state.claim_task("task1", 1000)
        assert result is True
        assert state.get_task_owner("task1") == "agent1"

    def test_claim_task_already_claimed(self):
        state = AgentState(agent_id="agent1")
        state.claim_task("task1", 1000)
        result = state.claim_task("task1", 2000)  # Second claim
        assert result is False

    def test_merge_preserves_findings(self):
        state1 = AgentState(agent_id="agent1")
        state1.add_finding(Finding(
            id="f1", source="agent1", type="insight",
            content="finding1", confidence=0.8, timestamp=1000
        ))

        state2 = AgentState(agent_id="agent2")
        state2.add_finding(Finding(
            id="f2", source="agent2", type="anomaly",
            content="finding2", confidence=0.9, timestamp=1001
        ))

        state1.merge(state2)
        assert len(state1.findings) == 2


class TestCRDTProperties:
    """Tests for CRDT mathematical properties."""

    def test_verify_properties(self):
        state_a = AgentState(agent_id="a")
        state_a.add_finding(Finding(
            id="f1", source="a", type="x", content="c", confidence=0.5, timestamp=1
        ))

        state_b = AgentState(agent_id="b")
        state_b.add_finding(Finding(
            id="f2", source="b", type="y", content="d", confidence=0.5, timestamp=2
        ))

        state_c = AgentState(agent_id="c")
        state_c.add_finding(Finding(
            id="f3", source="c", type="z", content="e", confidence=0.5, timestamp=3
        ))

        results = verify_crdt_properties(state_a, state_b, state_c)
        assert results["commutative"] is True
        assert results["idempotent"] is True
