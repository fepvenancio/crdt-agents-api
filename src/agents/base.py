"""
Base Agent for CRDT-Coordinated Analysis.

This module provides the base class for all analysis agents.
Agents use CRDT state to coordinate without conflicts.
"""

from __future__ import annotations

import asyncio
import time
import uuid
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Protocol

from src.crdt.state import Finding
from src.crdt.store import CRDTStore, InMemoryCRDTStore

logger = logging.getLogger(__name__)


class LLM(Protocol):
    """Protocol for LLM interface."""

    async def complete(self, prompt: str) -> str:
        """Generate a completion for the given prompt."""
        ...


@dataclass
class Task:
    """
    A task for an agent to process.

    Tasks represent units of work that agents claim and process.
    """

    id: str
    source: str                         # Data source identifier
    description: str                    # What to analyze
    parameters: Dict[str, Any] = field(default_factory=dict)
    priority: int = 0                   # Higher = more important

    @classmethod
    def create(cls, source: str, description: str, **kwargs) -> Task:
        """Create a new task with auto-generated ID."""
        return cls(
            id=str(uuid.uuid4()),
            source=source,
            description=description,
            **kwargs
        )


class BaseAgent(ABC):
    """
    Base class for CRDT-coordinated analysis agents.

    Agents are autonomous workers that:
    1. Claim tasks using FWW-Map (first-write-wins)
    2. Record findings in G-Set (grow-only)
    3. Track progress with G-Counter
    4. Report focus/status via LWW-Register

    Subclasses must implement:
    - analyze(task) -> List[Finding]
    - get_available_tasks() -> List[Task]

    Example:
        class MyAgent(BaseAgent):
            async def analyze(self, task: Task) -> List[Finding]:
                # Do analysis
                return [Finding(...)]

            async def get_available_tasks(self) -> List[Task]:
                # Return tasks this agent can work on
                return [Task(...)]

        agent = MyAgent("my-agent", store, llm)
        await agent.run()
    """

    def __init__(
        self,
        agent_id: str,
        store: CRDTStore | InMemoryCRDTStore,
        llm: Optional[LLM] = None,
        poll_interval: float = 10.0,
    ):
        """
        Initialize the agent.

        Args:
            agent_id: Unique identifier for this agent
            store: CRDT store for coordination
            llm: Optional LLM for AI-powered analysis
            poll_interval: Seconds between task checks
        """
        self.agent_id = agent_id
        self.store = store
        self.llm = llm
        self.poll_interval = poll_interval
        self._running = False

    async def run(self, max_iterations: Optional[int] = None) -> None:
        """
        Main agent loop.

        Continuously:
        1. Find unclaimed tasks
        2. Claim a task
        3. Analyze and record findings
        4. Update progress

        Args:
            max_iterations: Optional limit on iterations (for testing)
        """
        self._running = True
        iteration = 0

        logger.info(f"Agent {self.agent_id} starting...")

        while self._running:
            if max_iterations and iteration >= max_iterations:
                break

            try:
                await self._process_one_task()
            except Exception as e:
                logger.error(f"Agent {self.agent_id} error: {e}")
                await asyncio.sleep(self.poll_interval)

            iteration += 1

        logger.info(f"Agent {self.agent_id} stopped.")

    async def _process_one_task(self) -> bool:
        """
        Process a single task.

        Returns:
            True if a task was processed, False if no tasks available.
        """
        # Get available tasks
        tasks = await self.get_available_tasks()

        if not tasks:
            logger.debug(f"Agent {self.agent_id}: No tasks available, sleeping...")
            await asyncio.sleep(self.poll_interval)
            return False

        # Sort by priority
        tasks.sort(key=lambda t: t.priority, reverse=True)

        # Try to claim a task
        for task in tasks:
            if self.store.is_task_claimed(task.id):
                continue

            timestamp = int(time.time() * 1000)
            if self.store.claim_task(task.id, self.agent_id, timestamp):
                logger.info(f"Agent {self.agent_id} claimed task: {task.description}")

                # Update focus
                self.store.set_focus(
                    self.agent_id,
                    f"Analyzing: {task.description}",
                    timestamp
                )

                # Analyze
                try:
                    findings = await self.analyze(task)

                    # Record findings
                    for finding in findings:
                        self.store.add_finding(finding)
                        logger.info(f"Agent {self.agent_id} found: {finding.type} - {finding.content[:50]}...")

                    # Update progress
                    self.store.increment_progress(
                        task.source,
                        self.agent_id,
                        1
                    )

                    # Update focus
                    self.store.set_focus(
                        self.agent_id,
                        f"Completed: {task.description}",
                        int(time.time() * 1000)
                    )

                    return True

                except Exception as e:
                    logger.error(f"Agent {self.agent_id} failed on task {task.id}: {e}")
                    self.store.set_focus(
                        self.agent_id,
                        f"Failed: {task.description} - {str(e)[:50]}",
                        int(time.time() * 1000)
                    )
                    raise

        # No tasks were claimable
        await asyncio.sleep(self.poll_interval)
        return False

    def stop(self) -> None:
        """Stop the agent loop."""
        self._running = False

    def create_finding(
        self,
        finding_type: str,
        content: str,
        confidence: float = 0.8,
        metadata: Optional[Dict[str, Any]] = None
    ) -> Finding:
        """
        Helper to create a finding.

        Args:
            finding_type: Type of finding ("insight", "anomaly", "trend", "alert")
            content: The finding content
            confidence: Confidence score 0.0-1.0
            metadata: Optional additional data

        Returns:
            A Finding object ready to be added to the store.
        """
        return Finding(
            id=str(uuid.uuid4()),
            source=self.agent_id,
            type=finding_type,
            content=content,
            confidence=confidence,
            timestamp=int(time.time() * 1000),
            metadata=metadata or {}
        )

    @abstractmethod
    async def analyze(self, task: Task) -> List[Finding]:
        """
        Analyze a task and return findings.

        Subclasses must implement this method to perform actual analysis.

        Args:
            task: The task to analyze

        Returns:
            List of findings discovered during analysis.
        """
        pass

    @abstractmethod
    async def get_available_tasks(self) -> List[Task]:
        """
        Get list of tasks this agent can work on.

        Subclasses must implement this to return available tasks.
        This could query a database, API, or generate tasks dynamically.

        Returns:
            List of available tasks.
        """
        pass


class SimpleAgent(BaseAgent):
    """
    Simple agent for testing and demos.

    Uses a fixed list of tasks and simple analysis.
    """

    def __init__(
        self,
        agent_id: str,
        store: CRDTStore | InMemoryCRDTStore,
        tasks: List[Task],
        llm: Optional[LLM] = None,
    ):
        super().__init__(agent_id, store, llm)
        self._tasks = tasks

    async def get_available_tasks(self) -> List[Task]:
        """Return the fixed list of tasks."""
        return self._tasks

    async def analyze(self, task: Task) -> List[Finding]:
        """Simple analysis - just creates a basic finding."""
        await asyncio.sleep(0.1)  # Simulate work

        return [
            self.create_finding(
                finding_type="insight",
                content=f"Analyzed {task.source}: {task.description}",
                confidence=0.9,
                metadata={"task_id": task.id}
            )
        ]
