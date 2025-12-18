"""
PostgreSQL Agent for Database Analysis.

Analyzes database tables, queries patterns, data quality,
and provides insights about your application data.
"""

from __future__ import annotations

import os
import logging
from decimal import Decimal
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from urllib.parse import urlparse

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

from src.agents.base import BaseAgent, Task
from src.crdt.state import Finding
from src.crdt.store import CRDTStore, InMemoryCRDTStore

load_dotenv()

logger = logging.getLogger(__name__)


class PostgresAgent(BaseAgent):
    """
    Agent that analyzes PostgreSQL database for insights.

    Capabilities:
    - Table statistics (row counts, sizes)
    - Data quality checks (nulls, duplicates)
    - Growth trends
    - Query pattern analysis
    - Schema insights
    """

    SOURCE = "postgres"

    def __init__(
        self,
        agent_id: str,
        store: CRDTStore | InMemoryCRDTStore,
        database_url: Optional[str] = None,
        llm=None,
    ):
        """
        Initialize PostgresAgent.

        Args:
            agent_id: Unique identifier for this agent
            store: CRDT store for coordination
            database_url: PostgreSQL connection URL (defaults to DATABASE_URL env var)
            llm: Optional LLM for AI-powered analysis
        """
        super().__init__(agent_id, store, llm)

        self.database_url = database_url or os.getenv("DATABASE_URL")
        if not self.database_url:
            raise ValueError("DATABASE_URL not set")

        # Parse database name for display
        parsed = urlparse(self.database_url)
        self.db_name = parsed.path.lstrip('/') or 'database'

        # Cache tasks with stable IDs
        self._tasks = self._create_tasks()

    def _sanitize_value(self, value: Any) -> Any:
        """Convert non-JSON-serializable types."""
        if isinstance(value, Decimal):
            return float(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, dict):
            return {k: self._sanitize_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._sanitize_value(v) for v in value]
        return value

    def _get_connection(self):
        """Create a new database connection."""
        return psycopg2.connect(self.database_url)

    def _create_tasks(self) -> List[Task]:
        """Create analysis tasks with stable IDs."""
        tasks = [
            Task(
                id=f"{self.SOURCE}-schema-overview",
                source=self.SOURCE,
                description="Analyze database schema",
                priority=2,
                parameters={"analysis_type": "schema_overview"}
            ),
            Task(
                id=f"{self.SOURCE}-table-stats",
                source=self.SOURCE,
                description="Analyze table statistics",
                priority=2,
                parameters={"analysis_type": "table_stats"}
            ),
            Task(
                id=f"{self.SOURCE}-data-quality",
                source=self.SOURCE,
                description="Check data quality",
                priority=1,
                parameters={"analysis_type": "data_quality"}
            ),
            Task(
                id=f"{self.SOURCE}-growth-trends",
                source=self.SOURCE,
                description="Analyze data growth trends",
                priority=1,
                parameters={"analysis_type": "growth_trends"}
            ),
        ]

        # Add AI-powered analysis task if LLM is available
        if self.llm:
            tasks.append(Task(
                id=f"{self.SOURCE}-ai-insights",
                source=self.SOURCE,
                description="Generate AI-powered database insights",
                priority=3,
                parameters={"analysis_type": "ai_insights"}
            ))

        return tasks

    async def get_available_tasks(self) -> List[Task]:
        """Return analysis tasks for PostgreSQL data."""
        return self._tasks

    async def analyze(self, task: Task) -> List[Finding]:
        """
        Analyze PostgreSQL data based on task type.
        """
        analysis_type = task.parameters.get("analysis_type", "schema_overview")

        try:
            if analysis_type == "schema_overview":
                return await self._analyze_schema()
            elif analysis_type == "table_stats":
                return await self._analyze_table_stats()
            elif analysis_type == "data_quality":
                return await self._analyze_data_quality()
            elif analysis_type == "growth_trends":
                return await self._analyze_growth_trends()
            elif analysis_type == "ai_insights":
                return await self._analyze_with_ai()
            else:
                logger.warning(f"Unknown analysis type: {analysis_type}")
                return []
        except psycopg2.Error as e:
            logger.error(f"PostgreSQL error: {e}")
            return [self.create_finding(
                finding_type="alert",
                content=f"Database error: {str(e)[:100]}",
                confidence=1.0,
                metadata={"error": str(e)}
            )]

    async def _analyze_schema(self) -> List[Finding]:
        """Analyze database schema structure."""
        findings = []

        with self._get_connection() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                # Get all tables
                cur.execute("""
                    SELECT table_name, table_type
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name
                """)
                tables = cur.fetchall()

                if not tables:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content=f"Database '{self.db_name}' has no tables in public schema.",
                        confidence=1.0,
                        metadata={"table_count": 0}
                    ))
                    return findings

                table_names = [t['table_name'] for t in tables]

                # Get column counts per table
                table_info = []
                for table_name in table_names:
                    cur.execute("""
                        SELECT COUNT(*) as col_count
                        FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = %s
                    """, (table_name,))
                    col_count = cur.fetchone()['col_count']
                    table_info.append({"table": table_name, "columns": col_count})

                findings.append(self.create_finding(
                    finding_type="insight",
                    content=f"Database '{self.db_name}' has {len(tables)} tables: {', '.join(table_names)}",
                    confidence=1.0,
                    metadata={
                        "table_count": len(tables),
                        "tables": table_info
                    }
                ))

                # Check for missing indexes (tables without primary keys)
                cur.execute("""
                    SELECT t.table_name
                    FROM information_schema.tables t
                    LEFT JOIN information_schema.table_constraints tc
                        ON t.table_name = tc.table_name
                        AND tc.constraint_type = 'PRIMARY KEY'
                    WHERE t.table_schema = 'public'
                        AND t.table_type = 'BASE TABLE'
                        AND tc.constraint_name IS NULL
                """)
                tables_without_pk = [r[0] for r in cur.fetchall()]

                if tables_without_pk:
                    findings.append(self.create_finding(
                        finding_type="alert",
                        content=f"Tables without primary key: {', '.join(tables_without_pk)}",
                        confidence=0.95,
                        metadata={"tables_without_pk": tables_without_pk}
                    ))

        return findings

    async def _analyze_table_stats(self) -> List[Finding]:
        """Analyze table row counts and sizes."""
        findings = []

        with self._get_connection() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                # Get row counts for all tables
                cur.execute("""
                    SELECT schemaname, relname as table_name,
                           n_live_tup as row_count,
                           pg_size_pretty(pg_total_relation_size(relid)) as total_size
                    FROM pg_stat_user_tables
                    ORDER BY n_live_tup DESC
                """)
                stats = cur.fetchall()

                if not stats:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content="No table statistics available.",
                        confidence=1.0
                    ))
                    return findings

                total_rows = sum(s['row_count'] for s in stats)
                largest_table = stats[0] if stats else None

                findings.append(self.create_finding(
                    finding_type="insight",
                    content=f"Total rows across all tables: {total_rows:,}. Largest table: {largest_table['table_name']} ({largest_table['row_count']:,} rows, {largest_table['total_size']})" if largest_table else "No data in tables.",
                    confidence=0.95,
                    metadata={
                        "total_rows": total_rows,
                        "table_stats": [dict(s) for s in stats[:10]]  # Top 10
                    }
                ))

                # Flag empty tables
                empty_tables = [s['table_name'] for s in stats if s['row_count'] == 0]
                if empty_tables:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content=f"Empty tables: {', '.join(empty_tables)}",
                        confidence=1.0,
                        metadata={"empty_tables": empty_tables}
                    ))

        return findings

    async def _analyze_data_quality(self) -> List[Finding]:
        """Check data quality issues."""
        findings = []

        with self._get_connection() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                # Get tables
                cur.execute("""
                    SELECT table_name FROM information_schema.tables
                    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                """)
                tables = [r[0] for r in cur.fetchall()]

                quality_issues = []

                for table in tables[:5]:  # Limit to first 5 tables
                    # Get columns
                    cur.execute("""
                        SELECT column_name, is_nullable, data_type
                        FROM information_schema.columns
                        WHERE table_schema = 'public' AND table_name = %s
                    """, (table,))
                    columns = cur.fetchall()

                    # Check for NULL counts in nullable columns
                    for col in columns:
                        if col['is_nullable'] == 'YES':
                            cur.execute(f"""
                                SELECT COUNT(*) as null_count,
                                       COUNT(*) * 100.0 / NULLIF((SELECT COUNT(*) FROM "{table}"), 0) as null_pct
                                FROM "{table}"
                                WHERE "{col['column_name']}" IS NULL
                            """)
                            result = cur.fetchone()
                            if result and result['null_pct'] and result['null_pct'] > 50:
                                quality_issues.append({
                                    "table": table,
                                    "column": col['column_name'],
                                    "issue": "high_nulls",
                                    "null_pct": round(result['null_pct'], 1)
                                })

                if quality_issues:
                    findings.append(self.create_finding(
                        finding_type="anomaly",
                        content=f"Data quality issues found: {len(quality_issues)} columns with >50% NULL values",
                        confidence=0.9,
                        metadata={"issues": self._sanitize_value(quality_issues)}
                    ))
                else:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content="Data quality check passed. No major NULL issues detected.",
                        confidence=0.85
                    ))

        return findings

    async def _analyze_growth_trends(self) -> List[Finding]:
        """Analyze data growth trends using created_at timestamps."""
        findings = []

        with self._get_connection() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                # Find tables with created_at column
                cur.execute("""
                    SELECT table_name FROM information_schema.columns
                    WHERE table_schema = 'public'
                    AND column_name = 'created_at'
                """)
                tables_with_timestamps = [r[0] for r in cur.fetchall()]

                if not tables_with_timestamps:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content="No tables with 'created_at' column found for growth analysis.",
                        confidence=1.0
                    ))
                    return findings

                growth_data = []
                for table in tables_with_timestamps[:3]:  # Limit to 3 tables
                    # Get daily counts for last 7 days
                    cur.execute(f"""
                        SELECT DATE(created_at) as date, COUNT(*) as count
                        FROM "{table}"
                        WHERE created_at >= NOW() - INTERVAL '7 days'
                        GROUP BY DATE(created_at)
                        ORDER BY date
                    """)
                    daily_counts = cur.fetchall()

                    if daily_counts:
                        total = sum(r['count'] for r in daily_counts)
                        growth_data.append({
                            "table": table,
                            "records_7d": total,
                            "daily_avg": round(total / len(daily_counts), 1)
                        })

                if growth_data:
                    summary = ", ".join([f"{g['table']}: {g['records_7d']} new records" for g in growth_data])
                    findings.append(self.create_finding(
                        finding_type="trend",
                        content=f"7-day growth: {summary}",
                        confidence=0.9,
                        metadata={"growth_data": growth_data}
                    ))
                else:
                    findings.append(self.create_finding(
                        finding_type="insight",
                        content="No recent data growth detected in timestamp-enabled tables.",
                        confidence=0.8
                    ))

        return findings

    async def _analyze_with_ai(self) -> List[Finding]:
        """Use Claude to generate AI-powered database insights."""
        findings = []

        if not self.llm:
            return findings

        # Gather all metrics for AI analysis
        metrics = await self._gather_all_metrics()

        if not metrics:
            return findings

        try:
            analysis = await self.llm.analyze_data(
                data=metrics,
                context=f"PostgreSQL database '{self.db_name}' for a SaaS application",
                question="What are the key database health insights, potential issues, and optimization opportunities?"
            )

            findings.append(self.create_finding(
                finding_type="insight",
                content=f"AI Analysis:\n{analysis}",
                confidence=0.85,
                metadata={"ai_model": getattr(self.llm, 'model', 'unknown'), "metrics": metrics}
            ))

        except Exception as e:
            logger.error(f"AI analysis failed: {e}")
            findings.append(self.create_finding(
                finding_type="alert",
                content=f"AI analysis unavailable: {str(e)[:100]}",
                confidence=1.0
            ))

        return findings

    async def _gather_all_metrics(self) -> Dict[str, Any]:
        """Gather all metrics for comprehensive AI analysis."""
        metrics = {}

        try:
            with self._get_connection() as conn:
                with conn.cursor(cursor_factory=psycopg2.extras.DictCursor) as cur:
                    # Table count
                    cur.execute("""
                        SELECT COUNT(*) FROM information_schema.tables
                        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                    """)
                    metrics["table_count"] = cur.fetchone()[0]

                    # Total rows
                    cur.execute("""
                        SELECT SUM(n_live_tup) FROM pg_stat_user_tables
                    """)
                    metrics["total_rows"] = cur.fetchone()[0] or 0

                    # Database size
                    cur.execute("""
                        SELECT pg_size_pretty(pg_database_size(current_database()))
                    """)
                    metrics["database_size"] = cur.fetchone()[0]

                    # Table breakdown
                    cur.execute("""
                        SELECT relname, n_live_tup
                        FROM pg_stat_user_tables
                        ORDER BY n_live_tup DESC
                        LIMIT 5
                    """)
                    metrics["top_tables"] = [{"table": r[0], "rows": r[1]} for r in cur.fetchall()]

        except psycopg2.Error as e:
            logger.error(f"Error gathering metrics: {e}")

        # Sanitize all values to ensure JSON serializable
        return self._sanitize_value(metrics)
