"""
LLM-as-a-Judge evaluation service for quality assessment.

Uses a language model to evaluate LLM interactions based on:
- Correctness
- Relevance
- Completeness
- Helpfulness
- Hallucination detection

Produces structured quality scores.
"""
import logging
import json
import re
from decimal import Decimal
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session

from app.models.observability import LLMInteraction, LLMEvaluation
from app.services.llm_service import LLMProvider
from app.config.observability import ObservabilityConfig
from app.services.cost_service import CostService, CostCalculationError

logger = logging.getLogger(__name__)


class EvaluationError(Exception):
    """Raised when evaluation fails."""
    pass


class EvaluationService:
    """Service for evaluating LLM interactions using LLM-as-a-Judge."""
    
    # Prompt template for the judge
    JUDGE_PROMPT_TEMPLATE = """You are an expert evaluator of AI responses. Evaluate the assistant's response to the user's question.

User Question:
{question}

Assistant Response:
{response}

Evaluate the response on the following dimensions (each on a 0-10 scale):

1. **Correctness**: Is the information in the response accurate and factually correct?
2. **Relevance**: Does the response directly address the user's question?
3. **Completeness**: Does the response cover all necessary aspects of the question?
4. **Helpfulness**: Would this response be useful to the user in solving their problem?
5. **Hallucination Detection**: Does the response contain any fabricated or made-up information?

Respond ONLY with valid JSON in this exact format, with no additional text or markdown:
{{
  "correctness": {{"score": <0-10>, "reason": "<brief reason>"}},
  "relevance": {{"score": <0-10>, "reason": "<brief reason>"}},
  "completeness": {{"score": <0-10>, "reason": "<brief reason>"}},
  "helpfulness": {{"score": <0-10>, "reason": "<brief reason>"}},
  "hallucination_detected": <true or false>,
  "hallucination_reason": "<if detected, explain what was hallucinated>",
  "overall_score": <0-10>
}}

Remember:
- Only output the JSON object, nothing else
- All scores must be between 0 and 10
- overall_score should be a weighted average: 0.3*correctness + 0.3*relevance + 0.2*completeness + 0.2*helpfulness
- If hallucination is detected, subtract 2 points from overall_score
"""
    
    @staticmethod
    def _extract_json_from_response(response_text: str) -> Optional[Dict[str, Any]]:
        """
        Extract JSON from judge response.
        
        The judge should return pure JSON, but we'll be defensive and
        extract it if there's surrounding text.
        """
        try:
            # First, try to parse the entire response as JSON
            return json.loads(response_text)
        except json.JSONDecodeError:
            pass
        
        # Try to find JSON object in the response
        match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                pass
        
        return None
    
    @staticmethod
    def _validate_scores(scores: Dict[str, Any]) -> bool:
        """Validate that all required scores are present and in valid range."""
        required_fields = {
            "correctness",
            "relevance",
            "completeness",
            "helpfulness",
            "hallucination_detected",
            "overall_score",
        }
        
        if not all(field in scores for field in required_fields):
            logger.error(f"Missing required score fields. Got: {scores.keys()}")
            return False
        
        # Validate score ranges
        for dimension in ["correctness", "relevance", "completeness", "helpfulness"]:
            score_obj = scores.get(dimension, {})
            score = score_obj.get("score") if isinstance(score_obj, dict) else None
            
            if not isinstance(score, (int, float)) or score < 0 or score > 10:
                logger.error(f"Invalid {dimension} score: {score}")
                return False
        
        # Validate overall score
        overall = scores.get("overall_score")
        if not isinstance(overall, (int, float)) or overall < 0 or overall > 10:
            logger.error(f"Invalid overall_score: {overall}")
            return False
        
        # Validate hallucination flag
        if not isinstance(scores.get("hallucination_detected"), bool):
            logger.error(f"Invalid hallucination_detected: {scores.get('hallucination_detected')}")
            return False
        
        return True
    
    @staticmethod
    async def evaluate_interaction(
        db: Session,
        interaction: LLMInteraction,
        evaluation_mode: str = "production",
    ) -> Optional[LLMEvaluation]:
        """
        Evaluate an LLM interaction using LLM-as-a-Judge.
        
        Args:
            db: SQLAlchemy session
            interaction: LLMInteraction record to evaluate
        
        Returns:
            LLMEvaluation record or None if evaluation failed
        """
        try:
            # Build prompt
            prompt = EvaluationService.JUDGE_PROMPT_TEMPLATE.format(
                question=interaction.user_message,
                response=interaction.assistant_response or "(No response)",
            )
            
            # Call judge model
            llm_provider = LLMProvider()
            judge_model = ObservabilityConfig.JUDGE_MODEL
            judge_provider = ObservabilityConfig.JUDGE_PROVIDER
            
            # Build message for judge
            messages = [
                {"role": "system", "content": "You are an expert evaluator. Respond ONLY with valid JSON."},
                {"role": "user", "content": prompt},
            ]
            
            logger.info(f"Calling judge model {judge_provider}/{judge_model} for interaction {interaction.id}")
            
            # Call LLM (non-streaming for evaluation)
            judge_response = ""
            stream_metadata = None
            async for chunk in llm_provider.generate_stream(messages, options=[]):
                if hasattr(chunk, "usage"):
                    stream_metadata = chunk
                    continue
                judge_response += chunk
            
            # Extract JSON from response
            scores_data = EvaluationService._extract_json_from_response(judge_response)
            
            if not scores_data:
                raise EvaluationError(f"Failed to extract JSON from judge response: {judge_response}")
            
            # Validate scores
            if not EvaluationService._validate_scores(scores_data):
                raise EvaluationError(f"Invalid score structure: {scores_data}")
            
            # Extract individual dimensions
            correctness_score = int(scores_data["correctness"]["score"])
            relevance_score = int(scores_data["relevance"]["score"])
            completeness_score = int(scores_data["completeness"]["score"])
            helpfulness_score = int(scores_data["helpfulness"]["score"])
            hallucination_detected = bool(scores_data["hallucination_detected"])
            overall_score = int(scores_data["overall_score"])
            
            # Build reasoning
            judge_reasoning = json.dumps(scores_data, indent=2)
            
            # Estimate judge token usage (rough estimate)
            judge_input_tokens = stream_metadata.usage.input_tokens if stream_metadata else 0
            judge_output_tokens = stream_metadata.usage.output_tokens if stream_metadata else 0
            judge_total_tokens = stream_metadata.usage.total_tokens if stream_metadata else 0
            
            # Calculate judge cost
            judge_cost = Decimal("0")
            try:
                _, _, _, judge_cost = CostService.calculate_interaction_cost(
                    db,
                    judge_provider,
                    judge_model,
                    judge_input_tokens,
                    judge_output_tokens,
                )
            except CostCalculationError as e:
                logger.warning(f"Failed to calculate judge cost: {e}")
            
            # Create evaluation record
            evaluation = LLMEvaluation(
                interaction_id=interaction.id,
                judge_model=judge_model,
                judge_provider=judge_provider,
                correctness_score=correctness_score,
                relevance_score=relevance_score,
                completeness_score=completeness_score,
                helpfulness_score=helpfulness_score,
                hallucination_detected=hallucination_detected,
                overall_score=overall_score,
                judge_reasoning=judge_reasoning,
                judge_input_tokens=judge_input_tokens,
                judge_output_tokens=judge_output_tokens,
                judge_total_tokens=judge_total_tokens,
                judge_cost_usd=judge_cost,
                evaluation_mode=evaluation_mode,
                evaluation_status="success",
                scores_json=scores_data,
            )
            
            db.add(evaluation)
            db.commit()
            db.refresh(evaluation)
            
            logger.info(
                f"Evaluation complete for interaction {interaction.id}: "
                f"overall_score={overall_score}, hallucination={hallucination_detected}"
            )
            
            return evaluation
            
        except Exception as e:
            logger.error(f"Failed to evaluate interaction {interaction.id}: {e}", exc_info=True)
            db.rollback()
            
            # Record failed evaluation
            try:
                evaluation = LLMEvaluation(
                    interaction_id=interaction.id,
                    judge_model=ObservabilityConfig.JUDGE_MODEL,
                    judge_provider=ObservabilityConfig.JUDGE_PROVIDER,
                    evaluation_mode=evaluation_mode,
                    evaluation_status="failed",
                    error_message=str(e),
                )
                db.add(evaluation)
                db.commit()
            except Exception as inner_e:
                logger.error(f"Failed to record evaluation failure: {inner_e}")
            
            return None
