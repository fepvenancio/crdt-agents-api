"""
Stripe Agent for Revenue Analysis.

Analyzes Stripe data to find revenue trends, churn patterns,
payment anomalies, and business insights.
"""

from __future__ import annotations

import os
import logging
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any

import stripe
from dotenv import load_dotenv

from src.agents.base import BaseAgent, Task
from src.crdt.state import Finding
from src.crdt.store import CRDTStore, InMemoryCRDTStore

load_dotenv()

logger = logging.getLogger(__name__)


class StripeAgent(BaseAgent):
    """
    Agent that analyzes Stripe data for business insights.

    Capabilities:
    - Revenue trends (MRR, daily/weekly/monthly revenue)
    - Customer churn analysis
    - Payment failure detection
    - Anomaly detection (unusual spikes/drops)
    """

    SOURCE = "stripe"

    def __init__(
        self,
        agent_id: str,
        store: CRDTStore | InMemoryCRDTStore,
        api_key: Optional[str] = None,
        llm=None,
    ):
        """
        Initialize StripeAgent.

        Args:
            agent_id: Unique identifier for this agent
            store: CRDT store for coordination
            api_key: Stripe API key (defaults to STRIPE_API_KEY env var)
            llm: Optional LLM for AI-powered analysis
        """
        super().__init__(agent_id, store, llm)

        self.api_key = api_key or os.getenv("STRIPE_API_KEY")
        if not self.api_key:
            raise ValueError("STRIPE_API_KEY not set")

        stripe.api_key = self.api_key

        # Cache tasks with stable IDs
        self._tasks = self._create_tasks()

    def _create_tasks(self) -> List[Task]:
        """Create analysis tasks with stable IDs."""
        tasks = [
            Task(
                id=f"{self.SOURCE}-revenue-overview",
                source=self.SOURCE,
                description="Analyze revenue overview",
                priority=2,
                parameters={"analysis_type": "revenue_overview"}
            ),
            Task(
                id=f"{self.SOURCE}-customer-metrics",
                source=self.SOURCE,
                description="Analyze customer metrics",
                priority=1,
                parameters={"analysis_type": "customer_metrics"}
            ),
            Task(
                id=f"{self.SOURCE}-payment-anomalies",
                source=self.SOURCE,
                description="Detect payment anomalies",
                priority=1,
                parameters={"analysis_type": "payment_anomalies"}
            ),
            Task(
                id=f"{self.SOURCE}-churn-analysis",
                source=self.SOURCE,
                description="Analyze subscription churn",
                priority=2,
                parameters={"analysis_type": "churn_analysis"}
            ),
        ]

        # Add AI-powered analysis task if LLM is available
        if self.llm:
            tasks.append(Task(
                id=f"{self.SOURCE}-ai-insights",
                source=self.SOURCE,
                description="Generate AI-powered business insights",
                priority=3,  # Highest priority - run last after data is collected
                parameters={"analysis_type": "ai_insights"}
            ))

        return tasks

    async def get_available_tasks(self) -> List[Task]:
        """Return analysis tasks for Stripe data."""
        return self._tasks

    async def analyze(self, task: Task) -> List[Finding]:
        """
        Analyze Stripe data based on task type.

        Routes to specific analysis methods based on task parameters.
        """
        analysis_type = task.parameters.get("analysis_type", "revenue_overview")

        try:
            if analysis_type == "revenue_overview":
                return await self._analyze_revenue()
            elif analysis_type == "customer_metrics":
                return await self._analyze_customers()
            elif analysis_type == "payment_anomalies":
                return await self._analyze_payment_anomalies()
            elif analysis_type == "churn_analysis":
                return await self._analyze_churn()
            elif analysis_type == "ai_insights":
                return await self._analyze_with_ai()
            else:
                logger.warning(f"Unknown analysis type: {analysis_type}")
                return []
        except stripe.StripeError as e:
            logger.error(f"Stripe API error: {e}")
            return [self.create_finding(
                finding_type="alert",
                content=f"Stripe API error: {str(e)}",
                confidence=1.0,
                metadata={"error": str(e)}
            )]

    async def _analyze_revenue(self) -> List[Finding]:
        """Analyze revenue metrics from charges."""
        findings = []

        # Get recent charges (last 30 days)
        thirty_days_ago = int((datetime.now() - timedelta(days=30)).timestamp())

        charges = stripe.Charge.list(
            limit=100,
            created={"gte": thirty_days_ago}
        )

        if not charges.data:
            findings.append(self.create_finding(
                finding_type="insight",
                content="No charges found in the last 30 days. This is a new or test account.",
                confidence=1.0,
                metadata={"charge_count": 0}
            ))
            return findings

        # Calculate metrics
        total_revenue = sum(c.amount for c in charges.data if c.paid) / 100  # cents to dollars
        successful_charges = [c for c in charges.data if c.paid]
        failed_charges = [c for c in charges.data if c.status == "failed"]

        avg_charge = total_revenue / len(successful_charges) if successful_charges else 0

        findings.append(self.create_finding(
            finding_type="insight",
            content=f"30-day revenue: ${total_revenue:,.2f} from {len(successful_charges)} successful charges. Average charge: ${avg_charge:,.2f}",
            confidence=0.95,
            metadata={
                "total_revenue": total_revenue,
                "charge_count": len(successful_charges),
                "average_charge": avg_charge,
                "period": "30_days"
            }
        ))

        # Check for failed charges
        if failed_charges:
            failure_rate = len(failed_charges) / len(charges.data) * 100
            findings.append(self.create_finding(
                finding_type="alert" if failure_rate > 10 else "insight",
                content=f"Payment failure rate: {failure_rate:.1f}% ({len(failed_charges)} of {len(charges.data)} charges failed)",
                confidence=0.9,
                metadata={
                    "failure_rate": failure_rate,
                    "failed_count": len(failed_charges),
                    "total_count": len(charges.data)
                }
            ))

        return findings

    async def _analyze_customers(self) -> List[Finding]:
        """Analyze customer metrics."""
        findings = []

        # Get customers
        customers = stripe.Customer.list(limit=100)

        if not customers.data:
            findings.append(self.create_finding(
                finding_type="insight",
                content="No customers found. This appears to be a new account.",
                confidence=1.0,
                metadata={"customer_count": 0}
            ))
            return findings

        total_customers = len(customers.data)

        # Count customers with active subscriptions
        customers_with_subs = 0
        for customer in customers.data:
            subs = stripe.Subscription.list(customer=customer.id, status="active", limit=1)
            if subs.data:
                customers_with_subs += 1

        findings.append(self.create_finding(
            finding_type="insight",
            content=f"Customer base: {total_customers} total customers, {customers_with_subs} with active subscriptions",
            confidence=0.95,
            metadata={
                "total_customers": total_customers,
                "customers_with_subscriptions": customers_with_subs,
                "subscription_rate": customers_with_subs / total_customers * 100 if total_customers else 0
            }
        ))

        return findings

    async def _analyze_payment_anomalies(self) -> List[Finding]:
        """Detect unusual payment patterns."""
        findings = []

        # Get recent charges
        seven_days_ago = int((datetime.now() - timedelta(days=7)).timestamp())

        charges = stripe.Charge.list(
            limit=100,
            created={"gte": seven_days_ago}
        )

        if not charges.data:
            findings.append(self.create_finding(
                finding_type="insight",
                content="No charges in the last 7 days to analyze for anomalies.",
                confidence=1.0
            ))
            return findings

        amounts = [c.amount / 100 for c in charges.data if c.paid]

        if len(amounts) < 2:
            findings.append(self.create_finding(
                finding_type="insight",
                content="Not enough charge data to detect anomalies (need at least 2 charges).",
                confidence=0.8
            ))
            return findings

        avg_amount = sum(amounts) / len(amounts)
        max_amount = max(amounts)
        min_amount = min(amounts)

        # Simple anomaly detection: flag charges > 3x average
        anomalies = [a for a in amounts if a > avg_amount * 3]

        if anomalies:
            findings.append(self.create_finding(
                finding_type="anomaly",
                content=f"Detected {len(anomalies)} unusually large charges (>3x average of ${avg_amount:.2f})",
                confidence=0.85,
                metadata={
                    "anomaly_count": len(anomalies),
                    "average_amount": avg_amount,
                    "anomaly_amounts": anomalies
                }
            ))
        else:
            findings.append(self.create_finding(
                finding_type="insight",
                content=f"No payment anomalies detected. Charge range: ${min_amount:.2f} - ${max_amount:.2f} (avg ${avg_amount:.2f})",
                confidence=0.9,
                metadata={
                    "min_amount": min_amount,
                    "max_amount": max_amount,
                    "average_amount": avg_amount
                }
            ))

        return findings

    async def _analyze_churn(self) -> List[Finding]:
        """Analyze subscription churn."""
        findings = []

        # Get canceled subscriptions in last 30 days
        thirty_days_ago = int((datetime.now() - timedelta(days=30)).timestamp())

        canceled_subs = stripe.Subscription.list(
            status="canceled",
            limit=100
        )

        active_subs = stripe.Subscription.list(
            status="active",
            limit=100
        )

        total_active = len(active_subs.data)

        # Filter to recent cancellations
        recent_canceled = [
            s for s in canceled_subs.data
            if s.canceled_at and s.canceled_at >= thirty_days_ago
        ]

        if total_active == 0 and not recent_canceled:
            findings.append(self.create_finding(
                finding_type="insight",
                content="No subscription data available. Consider setting up subscription products.",
                confidence=1.0,
                metadata={"has_subscriptions": False}
            ))
            return findings

        churn_rate = len(recent_canceled) / (total_active + len(recent_canceled)) * 100 if (total_active + len(recent_canceled)) > 0 else 0

        finding_type = "alert" if churn_rate > 5 else "insight"

        findings.append(self.create_finding(
            finding_type=finding_type,
            content=f"30-day churn: {len(recent_canceled)} cancellations ({churn_rate:.1f}% churn rate). Active subscriptions: {total_active}",
            confidence=0.9,
            metadata={
                "canceled_count": len(recent_canceled),
                "active_count": total_active,
                "churn_rate": churn_rate,
                "period": "30_days"
            }
        ))

        # Calculate MRR if we have active subs
        if active_subs.data:
            mrr = 0
            for s in active_subs.data:
                # Access subscription items via dictionary syntax
                sub_items = s.get("items", {}).get("data", [])
                if sub_items:
                    price_amount = sub_items[0].get("price", {}).get("unit_amount", 0) or 0
                    mrr += price_amount / 100
            findings.append(self.create_finding(
                finding_type="insight",
                content=f"Current MRR: ${mrr:,.2f} from {total_active} active subscriptions",
                confidence=0.95,
                metadata={
                    "mrr": mrr,
                    "active_subscriptions": total_active
                }
            ))

        return findings

    async def _analyze_with_ai(self) -> List[Finding]:
        """Use Claude to generate AI-powered business insights."""
        findings = []

        if not self.llm:
            return findings

        # Gather all metrics for AI analysis
        metrics = await self._gather_all_metrics()

        if not metrics:
            return findings

        # Get AI analysis
        try:
            analysis = await self.llm.analyze_data(
                data=metrics,
                context="Stripe payment data for a SaaS business",
                question="What are the key business insights, risks, and opportunities?"
            )

            findings.append(self.create_finding(
                finding_type="insight",
                content=f"AI Analysis:\n{analysis}",
                confidence=0.85,
                metadata={"ai_model": getattr(self.llm, 'model', 'unknown'), "metrics": metrics}
            ))

            # Check for any concerning patterns
            if metrics.get("churn_rate", 0) > 5 or metrics.get("failure_rate", 0) > 10:
                concern_analysis = await self.llm.explain_anomaly(
                    anomaly_data={
                        "churn_rate": metrics.get("churn_rate", 0),
                        "failure_rate": metrics.get("failure_rate", 0),
                        "mrr": metrics.get("mrr", 0)
                    }
                )
                findings.append(self.create_finding(
                    finding_type="alert",
                    content=f"Risk Assessment:\n{concern_analysis}",
                    confidence=0.8,
                    metadata={"ai_generated": True}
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
            # Revenue metrics
            thirty_days_ago = int((datetime.now() - timedelta(days=30)).timestamp())
            charges = stripe.Charge.list(limit=100, created={"gte": thirty_days_ago})

            if charges.data:
                successful = [c for c in charges.data if c.paid]
                failed = [c for c in charges.data if c.status == "failed"]
                total_revenue = sum(c.amount for c in successful) / 100

                metrics["total_revenue_30d"] = total_revenue
                metrics["successful_charges"] = len(successful)
                metrics["failed_charges"] = len(failed)
                metrics["failure_rate"] = len(failed) / len(charges.data) * 100 if charges.data else 0
                metrics["average_charge"] = total_revenue / len(successful) if successful else 0

            # Customer metrics
            customers = stripe.Customer.list(limit=100)
            metrics["total_customers"] = len(customers.data)

            # Subscription metrics
            active_subs = stripe.Subscription.list(status="active", limit=100)
            canceled_subs = stripe.Subscription.list(status="canceled", limit=100)

            total_active = len(active_subs.data)
            recent_canceled = [
                s for s in canceled_subs.data
                if s.canceled_at and s.canceled_at >= thirty_days_ago
            ]

            metrics["active_subscriptions"] = total_active
            metrics["canceled_30d"] = len(recent_canceled)
            metrics["churn_rate"] = (
                len(recent_canceled) / (total_active + len(recent_canceled)) * 100
                if (total_active + len(recent_canceled)) > 0 else 0
            )

            # Calculate MRR
            mrr = 0
            for s in active_subs.data:
                sub_items = s.get("items", {}).get("data", [])
                if sub_items:
                    price_amount = sub_items[0].get("price", {}).get("unit_amount", 0) or 0
                    mrr += price_amount / 100
            metrics["mrr"] = mrr

        except stripe.StripeError as e:
            logger.error(f"Error gathering metrics: {e}")

        return metrics

    def _calculate_stats(self, values: List[float]) -> Dict[str, float]:
        """Calculate basic statistics for a list of values."""
        if not values:
            return {"mean": 0, "min": 0, "max": 0, "sum": 0}

        return {
            "mean": sum(values) / len(values),
            "min": min(values),
            "max": max(values),
            "sum": sum(values)
        }
