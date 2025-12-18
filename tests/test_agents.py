"""
Tests for Agent classes.
"""

import pytest
import asyncio
from typing import List

from src.crdt.store import InMemoryCRDTStore
from src.crdt.state import Finding
from src.agents.base import BaseAgent, Task, SimpleAgent


class TestTask:
    """Tests for Task dataclass."""

    def test_create_with_id(self):
        task = Task.create("source1", "Do something")
        assert task.source == "source1"
        assert task.description == "Do something"
        assert task.id is not None

    def test_create_with_params(self):
        task = Task.create(
            "source1",
            "Do something",
            parameters={"key": "value"},
            priority=5
        )
        assert task.parameters == {"key": "value"}
        assert task.priority == 5


class TestSimpleAgent:
    """Tests for SimpleAgent (basic implementation)."""

    @pytest.mark.asyncio
    async def test_processes_task(self):
        store = InMemoryCRDTStore()
        tasks = [Task.create("test", "Test task")]
        agent = SimpleAgent("agent1", store, tasks)

        await agent.run(max_iterations=1)

        # Should have created a finding
        assert store.finding_count() == 1

    @pytest.mark.asyncio
    async def test_claims_task(self):
        store = InMemoryCRDTStore()
        task = Task.create("test", "Test task")
        agent = SimpleAgent("agent1", store, [task])

        await agent.run(max_iterations=1)

        # Task should be claimed
        assert store.is_task_claimed(task.id)
        assert store.get_task_owner(task.id) == "agent1"

    @pytest.mark.asyncio
    async def test_updates_progress(self):
        store = InMemoryCRDTStore()
        tasks = [Task.create("test", "Task 1"), Task.create("test", "Task 2")]
        agent = SimpleAgent("agent1", store, tasks)

        await agent.run(max_iterations=2)

        # Progress should be tracked
        assert store.get_progress("test") == 2

    @pytest.mark.asyncio
    async def test_multiple_agents_no_conflicts(self):
        """Two agents working on same tasks should not conflict."""
        store = InMemoryCRDTStore()
        tasks = [
            Task.create("shared", "Task 1"),
            Task.create("shared", "Task 2"),
            Task.create("shared", "Task 3"),
        ]

        agent1 = SimpleAgent("agent1", store, tasks)
        agent2 = SimpleAgent("agent2", store, tasks)

        # Run both agents
        await asyncio.gather(
            agent1.run(max_iterations=2),
            agent2.run(max_iterations=2),
        )

        # Each task should be claimed by exactly one agent
        for task in tasks:
            owner = store.get_task_owner(task.id)
            assert owner in ["agent1", "agent2"]

    @pytest.mark.asyncio
    async def test_stop_agent(self):
        store = InMemoryCRDTStore()
        tasks = [Task.create("test", f"Task {i}") for i in range(100)]
        agent = SimpleAgent("agent1", store, tasks)

        async def stop_after_delay():
            await asyncio.sleep(0.3)
            agent.stop()

        # Start both the agent and the stopper
        await asyncio.gather(
            agent.run(),
            stop_after_delay(),
        )

        # Agent should have stopped before processing all tasks
        assert store.finding_count() < 100


class TestCustomAgent:
    """Tests for custom BaseAgent implementations."""

    @pytest.mark.asyncio
    async def test_custom_analyze(self):
        """Test that custom analyze method is called."""

        class CountingAgent(BaseAgent):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.analyze_calls = 0

            async def get_available_tasks(self) -> List[Task]:
                return [Task.create("test", "Task")]

            async def analyze(self, task: Task) -> List[Finding]:
                self.analyze_calls += 1
                return []

        store = InMemoryCRDTStore()
        agent = CountingAgent("counter", store)

        await agent.run(max_iterations=1)

        assert agent.analyze_calls == 1

    @pytest.mark.asyncio
    async def test_create_finding_helper(self):
        """Test the create_finding helper method."""

        class TestAgent(BaseAgent):
            async def get_available_tasks(self):
                return [Task.create("test", "Task")]

            async def analyze(self, task):
                return [
                    self.create_finding(
                        finding_type="insight",
                        content="Test finding",
                        confidence=0.95,
                        metadata={"key": "value"}
                    )
                ]

        store = InMemoryCRDTStore()
        agent = TestAgent("test-agent", store)

        await agent.run(max_iterations=1)

        findings = store.get_findings()
        assert len(findings) == 1
        assert findings[0].type == "insight"
        assert findings[0].confidence == 0.95
        assert findings[0].source == "test-agent"
