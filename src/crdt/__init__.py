"""
CRDT (Conflict-free Replicated Data Types) for Agent Coordination.

This module provides CRDT data structures that enable multiple AI agents
to coordinate without conflicts, even when working asynchronously.
"""

from .state import GSet, GCounter, LWWRegister, FWWMap, AgentState
from .store import CRDTStore

__all__ = [
    "GSet",
    "GCounter",
    "LWWRegister",
    "FWWMap",
    "AgentState",
    "CRDTStore",
]
