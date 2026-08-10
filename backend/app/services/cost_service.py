"""
Cost calculation service for LLM interactions.

Handles:
- Retrieving applicable model pricing
- Calculating input/output costs
- Handling cached token costs
- Supporting multiple providers and pricing changes
"""
import logging
from decimal import Decimal
from datetime import datetime
from typing import Optional, Tuple
from sqlalchemy.orm import Session

from app.models.observability import ModelPricing, LLMInteraction

logger = logging.getLogger(__name__)


class CostCalculationError(Exception):
    """Raised when cost calculation fails."""
    pass


class CostService:
    """Service for calculating LLM interaction costs."""

    DEFAULT_CURRENCY = "INR"
    
    @staticmethod
    def get_applicable_pricing(
        db: Session,
        provider: str,
        model: str,
        deployment: Optional[str] = None,
        at_time: Optional[datetime] = None,
    ) -> Optional[ModelPricing]:
        """
        Get the applicable pricing for a model at a given time.
        
        Args:
            db: SQLAlchemy session
            provider: LLM provider (e.g., "azure", "openai")
            model: Model name (e.g., "gpt-4o")
            deployment: Optional deployment name (for Azure)
            at_time: Time to look up pricing for (defaults to now)
        
        Returns:
            ModelPricing record or None if not found
        """
        if at_time is None:
            at_time = datetime.utcnow()
        
        query = db.query(ModelPricing).filter(
            ModelPricing.provider == provider,
            ModelPricing.model == model,
            ModelPricing.is_active == True,
            ModelPricing.effective_from <= at_time,
        )
        
        # If deployment is specified, filter by it
        if deployment:
            query = query.filter(ModelPricing.deployment == deployment)
        else:
            # Otherwise, get any pricing for this provider/model
            query = query.filter(
                (ModelPricing.deployment.is_(None)) | 
                (ModelPricing.deployment == "")
            )
        
        # Get most recent effective_until or None (currently active)
        pricing = query.order_by(
            ModelPricing.effective_until.desc().nullsfirst()
        ).first()
        
        return pricing
    
    @staticmethod
    def calculate_input_cost(
        input_tokens: int,
        pricing_per_1m: Decimal,
    ) -> Decimal:
        """
        Calculate cost for input tokens.
        
        Formula:
            input_cost = (input_tokens / 1_000_000) * pricing_per_1m
        
        Args:
            input_tokens: Number of input tokens
            pricing_per_1m: Price per 1 million tokens (USD)
        
        Returns:
            Cost in USD as Decimal
        """
        if input_tokens <= 0:
            return Decimal("0")
        
        if pricing_per_1m <= 0:
            raise CostCalculationError(f"Invalid pricing: {pricing_per_1m}")
        
        cost = (Decimal(input_tokens) / Decimal(1_000_000)) * pricing_per_1m
        return cost.quantize(Decimal("0.000001"))
    
    @staticmethod
    def calculate_cached_input_cost(
        cached_input_tokens: int,
        cached_pricing_per_1m: Optional[Decimal],
        regular_pricing_per_1m: Decimal,
    ) -> Decimal:
        """
        Calculate cost for cached input tokens.
        
        If cached pricing is available, use it. Otherwise, use regular pricing.
        
        Args:
            cached_input_tokens: Number of cached input tokens
            cached_pricing_per_1m: Cached token pricing per 1M (may be None)
            regular_pricing_per_1m: Regular pricing per 1M (fallback)
        
        Returns:
            Cost in USD as Decimal
        """
        if cached_input_tokens <= 0:
            return Decimal("0")
        
        # Use cached pricing if available, otherwise fall back to regular
        pricing = cached_pricing_per_1m if cached_pricing_per_1m else regular_pricing_per_1m
        
        return CostService.calculate_input_cost(cached_input_tokens, pricing)
    
    @staticmethod
    def calculate_output_cost(
        output_tokens: int,
        pricing_per_1m: Decimal,
    ) -> Decimal:
        """
        Calculate cost for output tokens.
        
        Formula:
            output_cost = (output_tokens / 1_000_000) * pricing_per_1m
        
        Args:
            output_tokens: Number of output tokens
            pricing_per_1m: Price per 1 million tokens (USD)
        
        Returns:
            Cost in USD as Decimal
        """
        if output_tokens <= 0:
            return Decimal("0")
        
        if pricing_per_1m <= 0:
            raise CostCalculationError(f"Invalid pricing: {pricing_per_1m}")
        
        cost = (Decimal(output_tokens) / Decimal(1_000_000)) * pricing_per_1m
        return cost.quantize(Decimal("0.000001"))
    
    @staticmethod
    def calculate_total_cost(
        input_cost: Decimal,
        output_cost: Decimal,
    ) -> Decimal:
        """
        Calculate total cost from input and output costs.
        
        Args:
            input_cost: Input token cost (USD)
            output_cost: Output token cost (USD)
        
        Returns:
            Total cost in USD as Decimal
        """
        total = input_cost + output_cost
        return total.quantize(Decimal("0.000001"))
    
    @staticmethod
    def calculate_interaction_cost(
        db: Session,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
        deployment: Optional[str] = None,
        at_time: Optional[datetime] = None,
    ) -> Tuple[Decimal, Decimal, Decimal]:
        """
        Calculate total cost for an LLM interaction.
        
        Args:
            db: SQLAlchemy session
            provider: LLM provider
            model: Model name
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            cached_input_tokens: Number of cached input tokens (0 by default)
            deployment: Optional Azure deployment name
            at_time: Time to look up pricing for
        
        Returns:
            Tuple of (input_cost, output_cost, total_cost) in USD
        
        Raises:
            CostCalculationError: If pricing not found or calculation fails
        """
        # Get pricing
        pricing = CostService.get_applicable_pricing(
            db, provider, model, deployment, at_time
        )
        
        if not pricing:
            logger.error(
                f"No pricing found for provider={provider} model={model} deployment={deployment}"
            )
            raise CostCalculationError(
                f"No pricing configuration for {provider}/{model}"
            )
        
        # Calculate costs
        non_cached_input_tokens = max(input_tokens - cached_input_tokens, 0)

        input_cost = CostService.calculate_input_cost(
            non_cached_input_tokens,
            pricing.input_price_per_1m_tokens
        )
        
        cached_input_cost = CostService.calculate_cached_input_cost(
            cached_input_tokens,
            pricing.cached_input_price_per_1m_tokens,
            pricing.input_price_per_1m_tokens
        )
        
        output_cost = CostService.calculate_output_cost(
            output_tokens,
            pricing.output_price_per_1m_tokens
        )
        
        total_cost = CostService.calculate_total_cost(
            input_cost + cached_input_cost,
            output_cost
        )
        
        return input_cost, cached_input_cost, output_cost, total_cost
