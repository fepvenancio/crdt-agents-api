"""
Claude LLM integration for intelligent analysis.

Provides AI-powered insights using Anthropic's Claude API.
"""

from __future__ import annotations

import os
import logging
from typing import Optional, Dict, Any, List

import anthropic
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)


class ClaudeLLM:
    """
    Claude LLM wrapper for intelligent analysis.

    Implements the LLM protocol from base.py.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 1024,
    ):
        """
        Initialize Claude LLM.

        Args:
            api_key: Anthropic API key (defaults to ANTHROPIC_API_KEY env var)
            model: Claude model to use
            max_tokens: Maximum tokens in response
        """
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY not set")

        self.client = anthropic.Anthropic(api_key=self.api_key)
        self.model = model
        self.max_tokens = max_tokens

    async def complete(self, prompt: str) -> str:
        """
        Generate a completion for the given prompt.

        Args:
            prompt: The prompt to complete

        Returns:
            The generated text response
        """
        try:
            message = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            return message.content[0].text
        except anthropic.APIError as e:
            logger.error(f"Claude API error: {e}")
            raise

    async def analyze_data(
        self,
        data: Dict[str, Any],
        context: str,
        question: Optional[str] = None
    ) -> str:
        """
        Analyze data and provide insights.

        Args:
            data: The data to analyze (will be formatted as JSON-like)
            context: Context about what the data represents
            question: Optional specific question to answer

        Returns:
            Analysis and insights as text
        """
        data_str = self._format_data(data)

        prompt = f"""You are a business analyst AI. Analyze the following data and provide actionable insights.

Context: {context}

Data:
{data_str}

{f"Question: {question}" if question else "Provide key insights, trends, and any concerns or recommendations."}

Be concise and focus on the most important findings. Format your response as bullet points."""

        return await self.complete(prompt)

    async def generate_insight(
        self,
        metrics: Dict[str, Any],
        finding_type: str = "insight"
    ) -> str:
        """
        Generate a natural language insight from metrics.

        Args:
            metrics: Dictionary of metrics/data points
            finding_type: Type of finding (insight, anomaly, alert, trend)

        Returns:
            Natural language insight
        """
        prompt = f"""Based on these metrics, generate a single concise {finding_type} statement:

{self._format_data(metrics)}

Write one clear sentence that captures the key {finding_type}. Be specific with numbers."""

        return await self.complete(prompt)

    async def explain_anomaly(
        self,
        anomaly_data: Dict[str, Any],
        historical_context: Optional[str] = None
    ) -> str:
        """
        Explain a detected anomaly.

        Args:
            anomaly_data: Data about the anomaly
            historical_context: Optional historical context

        Returns:
            Explanation of possible causes and recommendations
        """
        prompt = f"""An anomaly has been detected in the data:

{self._format_data(anomaly_data)}

{f"Historical context: {historical_context}" if historical_context else ""}

Provide:
1. Possible explanations for this anomaly
2. Potential business impact
3. Recommended actions

Be concise and actionable."""

        return await self.complete(prompt)

    async def summarize_findings(self, findings: List[Dict[str, Any]]) -> str:
        """
        Summarize multiple findings into an executive summary.

        Args:
            findings: List of finding dictionaries

        Returns:
            Executive summary
        """
        findings_str = "\n".join([
            f"- [{f.get('type', 'insight').upper()}] {f.get('content', '')}"
            for f in findings
        ])

        prompt = f"""Summarize these analysis findings into a brief executive summary:

{findings_str}

Provide:
1. Overall health assessment (1-2 sentences)
2. Key highlights (top 3)
3. Areas of concern (if any)
4. Recommended next steps

Keep it concise - suitable for a busy executive."""

        return await self.complete(prompt)

    def _format_data(self, data: Dict[str, Any]) -> str:
        """Format data dictionary for prompt."""
        lines = []
        for key, value in data.items():
            if isinstance(value, float):
                lines.append(f"- {key}: {value:,.2f}")
            elif isinstance(value, (int, str, bool)):
                lines.append(f"- {key}: {value}")
            elif isinstance(value, list):
                lines.append(f"- {key}: {', '.join(str(v) for v in value[:5])}")
            else:
                lines.append(f"- {key}: {value}")
        return "\n".join(lines)
