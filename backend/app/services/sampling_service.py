"""
Sampling strategy for selecting interactions to evaluate.

Supports different strategies:
- random: Pure random sampling
- comprehensive: Prioritize diverse, non-cache, successful interactions
"""
import logging
import random
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.models.observability import LLMInteraction, LLMEvaluation
from app.config.observability import ObservabilityConfig

logger = logging.getLogger(__name__)


class SamplingService:
    """Service for sampling interactions to evaluate."""

    PRODUCTION_MODE = "production"
    OFFLINE_MODE = "offline"
    
    @staticmethod
    def get_unevaluated_interactions(
        db: Session,
        lookback_minutes: int = 120,
        limit: int = 1000,
    ) -> List[LLMInteraction]:
        """
        Get recent unevaluated interactions.
        
        Args:
            db: SQLAlchemy session
            lookback_minutes: How far back to look for interactions
            limit: Maximum number to return
        
        Returns:
            List of unevaluated LLMInteraction records
        """
        cutoff_time = datetime.utcnow() - timedelta(minutes=lookback_minutes)
        
        # Find interactions that:
        # 1. Were created after cutoff_time
        # 2. Have NOT been evaluated (no matching LLMEvaluation)
        # 3. Were successful
        interactions = db.query(LLMInteraction).filter(
            and_(
                LLMInteraction.created_at >= cutoff_time,
                LLMInteraction.status == "success",
                LLMInteraction.cache_hit == False,
                LLMInteraction.interaction_type == "generation",
                ~LLMInteraction.evaluation.has(),  # No evaluation exists
            )
        ).order_by(
            LLMInteraction.created_at.desc()
        ).limit(limit).all()
        
        return interactions

    @staticmethod
    def count_eligible_interactions(
        db: Session,
        lookback_minutes: Optional[int] = None,
    ) -> int:
        """
        Count all interactions eligible for production evaluation.

        This is intentionally DB-driven so evaluation can trigger from
        existing historical interactions instead of requiring a fresh
        batch of new requests.
        """

        if lookback_minutes is None:
            lookback_minutes = ObservabilityConfig.WORKER_LOOKBACK_MINUTES

        cutoff_time = datetime.utcnow() - timedelta(minutes=lookback_minutes)

        return db.query(LLMInteraction).filter(
            and_(
                LLMInteraction.created_at >= cutoff_time,
                LLMInteraction.status == "success",
                LLMInteraction.cache_hit == False,
                LLMInteraction.interaction_type == "generation",
                ~LLMInteraction.evaluation.has(),
            )
        ).count()
    
    @staticmethod
    def sample_random(
        interactions: List[LLMInteraction],
        sample_rate: float,
    ) -> List[LLMInteraction]:
        """
        Random sampling strategy.
        
        Args:
            interactions: List of interactions to sample from
            sample_rate: Sampling rate (0.0-1.0)
        
        Returns:
            Sampled interactions
        """
        if not interactions:
            return []
        
        sample_size = max(1, int(len(interactions) * sample_rate))
        return random.sample(interactions, min(sample_size, len(interactions)))
    
    @staticmethod
    def sample_comprehensive(
        interactions: List[LLMInteraction],
        sample_rate: float,
    ) -> List[LLMInteraction]:
        """
        Comprehensive sampling strategy.
        
        Prioritizes:
        1. Non-cache hits (more valuable to evaluate)
        2. Errors/edge cases
        3. Diverse models and skills
        4. Recent interactions
        
        Args:
            interactions: List of interactions to sample from
            sample_rate: Target sampling rate (0.0-1.0)
        
        Returns:
            Sampled interactions
        """
        if not interactions:
            return []
        
        # Separate into buckets
        cache_hits = [i for i in interactions if i.cache_hit]
        non_cache = [i for i in interactions if not i.cache_hit]
        
        # Prefer non-cache hits (they're more valuable)
        # Use most of our budget on non-cache, remainder on cache hits
        target_count = max(1, int(len(interactions) * sample_rate))
        
        # Try to get 80% from non-cache, 20% from cache
        non_cache_count = int(target_count * 0.8)
        cache_count = target_count - non_cache_count
        
        selected = []
        
        # Add non-cache hits (stratified by model/skill)
        if non_cache:
            # Try to get diverse models and skills
            models = {}
            for interaction in non_cache:
                if interaction.model not in models:
                    models[interaction.model] = []
                models[interaction.model].append(interaction)
            
            # Sample from each model
            per_model = max(1, non_cache_count // len(models)) if models else 0
            for model_list in models.values():
                count = min(per_model, len(model_list))
                selected.extend(random.sample(model_list, count))
        
        # Add cache hits if we need more
        if len(selected) < target_count and cache_hits:
            needed = target_count - len(selected)
            selected.extend(random.sample(cache_hits, min(needed, len(cache_hits))))
        
        # Trim to exact target
        if len(selected) > target_count:
            selected = selected[:target_count]
        
        return selected
    
    @staticmethod
    def select_sample(
        db: Session,
        strategy: str = "comprehensive",
        sample_rate: Optional[float] = None,
        max_evaluations: Optional[int] = None,
        lookback_minutes: Optional[int] = None,
    ) -> List[LLMInteraction]:
        """
        Select a sample of interactions to evaluate.
        
        Args:
            db: SQLAlchemy session
            strategy: "random" or "comprehensive"
            sample_rate: Sampling rate (0.0-1.0), defaults to config
            max_evaluations: Maximum evaluations, defaults to config
            lookback_minutes: Lookback period, defaults to config
        
        Returns:
            List of interactions to evaluate
        """
        if sample_rate is None:
            sample_rate = ObservabilityConfig.EVALUATION_SAMPLE_RATE
        
        if max_evaluations is None:
            max_evaluations = ObservabilityConfig.MAX_EVALUATIONS_PER_HOUR
        
        if lookback_minutes is None:
            lookback_minutes = ObservabilityConfig.WORKER_LOOKBACK_MINUTES
        
        logger.info(
            f"Selecting sample: strategy={strategy}, rate={sample_rate}, "
            f"max={max_evaluations}, lookback={lookback_minutes}m"
        )
        
        # Get unevaluated interactions
        unevaluated = SamplingService.get_unevaluated_interactions(
            db,
            lookback_minutes=lookback_minutes,
        )
        
        logger.info(f"Found {len(unevaluated)} unevaluated interactions")
        
        if not unevaluated:
            return []
        
        # Apply sampling strategy
        if strategy == "random":
            sampled = SamplingService.sample_random(unevaluated, sample_rate)
        elif strategy == "comprehensive":
            sampled = SamplingService.sample_comprehensive(unevaluated, sample_rate)
        else:
            logger.warning(f"Unknown sampling strategy: {strategy}, using random")
            sampled = SamplingService.sample_random(unevaluated, sample_rate)
        
        # Apply max evaluations limit
        if len(sampled) > max_evaluations:
            sampled = random.sample(sampled, max_evaluations)
        
        logger.info(f"Selected {len(sampled)} interactions for evaluation")
        return sampled

    @staticmethod
    def select_production_batch(
        db: Session,
        trigger_count: Optional[int] = None,
        sample_size: Optional[int] = None,
    ) -> List[LLMInteraction]:
        """
        Production batching semantics:
        - Wait for N eligible interactions
        - Sample K interactions
        - Avoid repeated evaluation
        - Stratify by skill when possible
        """

        trigger_count = trigger_count or ObservabilityConfig.PRODUCTION_EVALUATION_TRIGGER_COUNT
        sample_size = sample_size or ObservabilityConfig.PRODUCTION_EVALUATION_SAMPLE_SIZE

        eligible = SamplingService.get_unevaluated_interactions(
            db,
            lookback_minutes=ObservabilityConfig.WORKER_LOOKBACK_MINUTES,
            limit=trigger_count * 10,
        )

        if len(eligible) < trigger_count:
            logger.info(
                f"Not enough eligible interactions for production evaluation: "
                f"{len(eligible)}/{trigger_count}"
            )
            return []

        by_skill = {}
        for interaction in eligible:
            skill = interaction.skill or "unknown"
            by_skill.setdefault(skill, []).append(interaction)

        selected = []
        per_skill = max(1, sample_size // max(len(by_skill), 1))

        for interactions in by_skill.values():
            random.shuffle(interactions)
            selected.extend(interactions[:per_skill])

        if len(selected) < sample_size:
            remaining = [i for i in eligible if i not in selected]
            random.shuffle(remaining)
            selected.extend(remaining[: sample_size - len(selected)])

        return selected[:sample_size]
