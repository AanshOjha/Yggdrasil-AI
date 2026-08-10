"""
Telemetry service for capturing LLM interaction data.

Responsibilities:
- Record LLM interactions asynchronously
- Track tokens, cost, latency, TTFT
- Handle streaming vs. non-streaming
- Report failures gracefully
"""
import logging
import asyncio
from typing import Optional
from uuid import UUID
from datetime import datetime
from sqlalchemy.orm import Session
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.database import SessionLocal
from app.models.observability import LLMInteraction
from app.services.cost_service import CostService, CostCalculationError

logger = logging.getLogger(__name__)


class TelemetryService:
    """Service for recording LLM interaction telemetry."""
    
    @staticmethod
    async def record_interaction(
        conversation_id: UUID,
        user_id: UUID,
        user_message: str,
        assistant_response: Optional[str],
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        total_tokens: int = 0,
        cached_input_tokens: int = 0,
        usage_source: str = "exact",
        deployment: Optional[str] = None,
        model_version: Optional[str] = None,
        skill: Optional[str] = None,
        cache_hit: bool = False,
        latency_ms: Optional[float] = None,
        ttft_ms: Optional[float] = None,
        request_id: Optional[str] = None,
        provider_response_id: Optional[str] = None,
        interaction_type: str = "generation",
        currency: str = "INR",
        status: str = "success",
        error_message: Optional[str] = None,
        user_message_id: Optional[UUID] = None,
        assistant_message_id: Optional[UUID] = None,
    ) -> Optional[LLMInteraction]:
        """
        Record an LLM interaction.
        
        This function is designed to be called asynchronously and should not
        block the main request. If recording fails, it will be logged but
        not raise an exception to avoid breaking user requests.
        
        Args:
            conversation_id: Reference to conversation
            user_id: Reference to user
            user_message: User's input message
            assistant_response: Assistant's response
            provider: LLM provider ("azure", "openai", etc.)
            model: Model name
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens
            cached_input_tokens: Number of cached input tokens (for cached responses)
            deployment: Optional Azure deployment name
            model_version: Optional model version identifier
            skill: Skill that was used (e.g., "code_review")
            cache_hit: Whether this was a cache hit
            latency_ms: Total latency in milliseconds
            ttft_ms: Time to first token in milliseconds
            request_id: Optional trace/request ID
            status: "success", "failure", "timeout", etc.
            error_message: Error message if status is not "success"
            user_message_id: Optional UUID of user message in messages table
            assistant_message_id: Optional UUID of assistant message in messages table
        
        Returns:
            Created LLMInteraction record or None if recording failed
        """
        db = None
        try:
            db = SessionLocal()
            
            # Calculate cost
            input_cost_usd = Decimal("0")
            cached_input_cost_usd = Decimal("0")
            output_cost_usd = Decimal("0")
            total_cost_usd = Decimal("0")
            
            if status == "success" and input_tokens > 0 and output_tokens > 0:
                try:
                    input_cost_usd, cached_input_cost_usd, output_cost_usd, total_cost_usd = CostService.calculate_interaction_cost(
                        db,
                        provider,
                        model,
                        input_tokens,
                        output_tokens,
                        cached_input_tokens,
                        deployment,
                    )
                except CostCalculationError as e:
                    logger.warning(f"Failed to calculate cost for interaction: {e}")
                    # Continue anyway, cost fields will be 0
            
            # Create interaction record
            interaction = LLMInteraction(
                conversation_id=conversation_id,
                user_id=user_id,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                request_id=request_id,
                user_message=user_message,
                assistant_response=assistant_response,
                provider=provider,
                model=model,
                interaction_type=interaction_type,
                deployment=deployment,
                model_version=model_version,
                skill=skill,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                cached_input_tokens=cached_input_tokens,
                usage_source=usage_source,
                input_cost_usd=input_cost_usd,
                cached_input_cost_usd=cached_input_cost_usd,
                output_cost_usd=output_cost_usd,
                total_cost_usd=total_cost_usd,
                currency=currency,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
                ttft_ms=ttft_ms,
                provider_response_id=provider_response_id,
                status=status,
                error_message=error_message,
            )
            
            db.add(interaction)
            db.commit()
            db.refresh(interaction)
            
            logger.info(
                f"Recorded LLM interaction: {interaction.id} "
                f"(tokens: {input_tokens}/{output_tokens}, cost: ${total_cost_usd})"
            )

            should_trigger_evaluation = (
                status == "success"
                and interaction_type == "generation"
                and not cache_hit
            )

            if should_trigger_evaluation:
                from app.services.sampling_service import SamplingService
                from app.services.evaluation_worker import EvaluationWorker

                eligible_count = SamplingService.count_eligible_interactions(db)

                logger.info(
                    f"Eligible interactions awaiting evaluation: {eligible_count}"
                )

                if (
                    eligible_count >=  ObservabilityConfig.PRODUCTION_EVALUATION_TRIGGER_COUNT
                ):
                    logger.info(
                        "Production evaluation threshold reached. "
                        "Triggering LLM-as-a-Judge pipeline."
                    )

                    asyncio.create_task(EvaluationWorker.run_evaluation_cycle())
            
            return interaction
            
        except Exception as e:
            logger.error(f"Failed to record LLM interaction: {e}", exc_info=True)
            return None
        finally:
            if db:
                db.close()
    
    @staticmethod
    def record_interaction_sync(
        conversation_id: UUID,
        user_id: UUID,
        user_message: str,
        assistant_response: Optional[str],
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
        deployment: Optional[str] = None,
        model_version: Optional[str] = None,
        skill: Optional[str] = None,
        cache_hit: bool = False,
        latency_ms: Optional[float] = None,
        ttft_ms: Optional[float] = None,
        request_id: Optional[str] = None,
        status: str = "success",
        error_message: Optional[str] = None,
        user_message_id: Optional[UUID] = None,
        assistant_message_id: Optional[UUID] = None,
    ) -> Optional[LLMInteraction]:
        """
        Synchronous version of record_interaction.
        Same as record_interaction but can be called from sync code.
        """
        db = None
        try:
            from decimal import Decimal
            db = SessionLocal()
            
            # Calculate cost
            input_cost_usd = Decimal("0")
            output_cost_usd = Decimal("0")
            total_cost_usd = Decimal("0")
            
            if status == "success" and input_tokens > 0 and output_tokens > 0:
                try:
                    input_cost_usd, output_cost_usd, total_cost_usd = CostService.calculate_interaction_cost(
                        db,
                        provider,
                        model,
                        input_tokens,
                        output_tokens,
                        cached_input_tokens,
                        deployment,
                    )
                except CostCalculationError as e:
                    logger.warning(f"Failed to calculate cost for interaction: {e}")
            
            # Create interaction record
            interaction = LLMInteraction(
                conversation_id=conversation_id,
                user_id=user_id,
                user_message_id=user_message_id,
                assistant_message_id=assistant_message_id,
                request_id=request_id,
                user_message=user_message,
                assistant_response=assistant_response,
                provider=provider,
                model=model,
                deployment=deployment,
                model_version=model_version,
                skill=skill,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_input_tokens,
                input_cost_usd=input_cost_usd,
                output_cost_usd=output_cost_usd,
                total_cost_usd=total_cost_usd,
                cache_hit=cache_hit,
                latency_ms=latency_ms,
                ttft_ms=ttft_ms,
                status=status,
                error_message=error_message,
            )
            
            db.add(interaction)
            db.commit()
            db.refresh(interaction)
            
            logger.info(
                f"Recorded LLM interaction: {interaction.id} "
                f"(tokens: {input_tokens}/{output_tokens}, cost: ${total_cost_usd})"
            )
            
            return interaction
            
        except Exception as e:
            logger.error(f"Failed to record LLM interaction: {e}", exc_info=True)
            return None
        finally:
            if db:
                db.close()


# Import Decimal at module level for use in this file
from decimal import Decimal
