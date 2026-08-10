"""
Monitoring service for quality and cost aggregation.

Computes hourly snapshots of:
- Quality metrics
- Cost metrics
- Anomaly detection
- Baseline comparisons
"""
import logging
from decimal import Decimal
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from sqlalchemy import func, and_, or_
from sqlalchemy.orm import Session

from app.models.observability import (
    LLMInteraction, LLMEvaluation, QualitySnapshot, 
    CostSnapshot, Alert
)
from app.config.observability import ObservabilityConfig

logger = logging.getLogger(__name__)


class MonitoringService:
    """Service for monitoring quality and cost metrics."""
    
    @staticmethod
    def compute_quality_snapshot(
        db: Session,
        window_start: datetime,
        window_end: datetime,
    ) -> Optional[QualitySnapshot]:
        """
        Compute quality metrics for a time window.
        
        Args:
            db: SQLAlchemy session
            window_start: Start of time window
            window_end: End of time window
        
        Returns:
            QualitySnapshot record or None if no data
        """
        try:
            # Get all evaluations in the window
            evaluations = db.query(LLMEvaluation).join(
                LLMInteraction,
                LLMEvaluation.interaction_id == LLMInteraction.id
            ).filter(
                and_(
                    LLMEvaluation.evaluated_at >= window_start,
                    LLMEvaluation.evaluated_at < window_end,
                    LLMEvaluation.evaluation_mode == "production",
                    LLMEvaluation.evaluation_status == "success",
                )
            ).all()
            
            if not evaluations:
                logger.info(f"No evaluations in window {window_start} to {window_end}")
                return None
            
            # Calculate aggregates
            count = len(evaluations)
            
            correctness_scores = [e.correctness_score for e in evaluations if e.correctness_score is not None]
            relevance_scores = [e.relevance_score for e in evaluations if e.relevance_score is not None]
            completeness_scores = [e.completeness_score for e in evaluations if e.completeness_score is not None]
            helpfulness_scores = [e.helpfulness_score for e in evaluations if e.helpfulness_score is not None]
            overall_scores = [e.overall_score for e in evaluations if e.overall_score is not None]
            
            hallucination_count = sum(1 for e in evaluations if e.hallucination_detected)
            
            # Calculate averages
            def avg(scores):
                return sum(scores) / len(scores) if scores else None
            
            avg_correctness = avg(correctness_scores)
            avg_relevance = avg(relevance_scores)
            avg_completeness = avg(completeness_scores)
            avg_helpfulness = avg(helpfulness_scores)
            avg_overall = avg(overall_scores)
            hallucination_rate = (hallucination_count / count) if count > 0 else None
            
            # Get baseline (7-day historical average)
            baseline_start = window_start - timedelta(days=ObservabilityConfig.QUALITY_BASELINE_DAYS)
            baseline_evaluations = db.query(LLMEvaluation).join(
                LLMInteraction,
                LLMEvaluation.interaction_id == LLMInteraction.id
            ).filter(
                and_(
                    LLMEvaluation.evaluated_at >= baseline_start,
                    LLMEvaluation.evaluated_at < window_start,
                    LLMEvaluation.evaluation_mode == "production",
                    LLMEvaluation.evaluation_status == "success",
                )
            ).all()
            
            baseline_overall = None
            quality_change_percent = None
            
            if baseline_evaluations:
                baseline_overall_scores = [
                    e.overall_score for e in baseline_evaluations 
                    if e.overall_score is not None
                ]
                if baseline_overall_scores:
                    baseline_overall = sum(baseline_overall_scores) / len(baseline_overall_scores)
                    if avg_overall is not None and baseline_overall > 0:
                        quality_change_percent = ((avg_overall - baseline_overall) / baseline_overall) * 100
            
            # Get sample count (total interactions in window)
            sample_count = db.query(LLMInteraction).filter(
                and_(
                    LLMInteraction.created_at >= window_start,
                    LLMInteraction.created_at < window_end,
                )
            ).count()
            
            # Create snapshot
            snapshot = QualitySnapshot(
                window_start=window_start,
                window_end=window_end,
                evaluation_count=count,
                sample_count=sample_count,
                avg_correctness_score=avg_correctness,
                avg_relevance_score=avg_relevance,
                avg_completeness_score=avg_completeness,
                avg_helpfulness_score=avg_helpfulness,
                avg_overall_score=avg_overall,
                hallucination_rate=hallucination_rate,
                baseline_score=baseline_overall,
                quality_change_percent=quality_change_percent,
            )
            
            db.add(snapshot)
            db.commit()
            db.refresh(snapshot)
            
            logger.info(
                f"Created quality snapshot: avg_overall={avg_overall:.2f}, "
                f"evaluations={count}, change={quality_change_percent:.1f}%"
            )
            
            return snapshot
            
        except Exception as e:
            logger.error(f"Failed to compute quality snapshot: {e}", exc_info=True)
            return None
    
    @staticmethod
    def compute_cost_snapshot(
        db: Session,
        window_start: datetime,
        window_end: datetime,
    ) -> Optional[CostSnapshot]:
        """
        Compute cost metrics for a time window.
        
        Args:
            db: SQLAlchemy session
            window_start: Start of time window
            window_end: End of time window
        
        Returns:
            CostSnapshot record or None if no data
        """
        try:
            # Get all interactions in the window
            interactions = db.query(LLMInteraction).filter(
                and_(
                    LLMInteraction.created_at >= window_start,
                    LLMInteraction.created_at < window_end,
                    LLMInteraction.status == "success",
                )
            ).all()
            
            if not interactions:
                logger.info(f"No interactions in window {window_start} to {window_end}")
                return None
            
            request_count = len(interactions)
            llm_requests = sum(1 for i in interactions if not i.cache_hit)
            cache_hits = sum(1 for i in interactions if i.cache_hit)
            
            # Aggregate tokens
            total_input_tokens = sum(i.input_tokens or 0 for i in interactions)
            total_output_tokens = sum(i.output_tokens or 0 for i in interactions)
            total_tokens = total_input_tokens + total_output_tokens
            cached_input_tokens = sum(i.cached_input_tokens or 0 for i in interactions)
            
            # Aggregate costs
            llm_input_cost = sum(i.input_cost_inr or Decimal(0) for i in interactions)
            llm_cached_input_cost = sum(i.cached_input_cost_inr or Decimal(0) for i in interactions)
            llm_output_cost = sum(i.output_cost_inr or Decimal(0) for i in interactions)
            llm_total_cost = sum(i.total_cost_inr or Decimal(0) for i in interactions)
            
            # Judge cost
            judge_evaluations = db.query(LLMEvaluation).join(
                LLMInteraction,
                LLMEvaluation.interaction_id == LLMInteraction.id
            ).filter(
                and_(
                    LLMEvaluation.evaluated_at >= window_start,
                    LLMEvaluation.evaluated_at < window_end,
                    LLMEvaluation.evaluation_status == "success",
                )
            ).all()
            
            judge_cost = sum(e.judge_cost_inr or Decimal(0) for e in judge_evaluations)
            total_system_cost = llm_total_cost + judge_cost
            
            # Cache savings estimate
            # If we had to evaluate a cached response, estimate its cost
            estimated_cache_savings = Decimal(0)
            if cache_hits > 0:
                avg_output_cost = (llm_output_cost / llm_requests) if llm_requests > 0 else Decimal(0)
                # Assume cached responses would have cost similar to recent non-cached
                estimated_cache_savings = (
                    avg_output_cost * cache_hits
                ) + llm_cached_input_cost
            
            # Cost per request
            avg_cost_per_request = (total_system_cost / request_count) if request_count > 0 else Decimal(0)
            avg_cost_per_llm_request = (llm_total_cost / llm_requests) if llm_requests > 0 else Decimal(0)
            
            # Create snapshot
            snapshot = CostSnapshot(
                window_start=window_start,
                window_end=window_end,
                request_count=request_count,
                llm_request_count=llm_requests,
                total_input_tokens=total_input_tokens,
                total_output_tokens=total_output_tokens,
                total_tokens=total_tokens,
                cached_input_tokens=cached_input_tokens,
                llm_input_cost_inr=llm_input_cost,
                llm_cached_input_cost_inr=llm_cached_input_cost,
                llm_output_cost_inr=llm_output_cost,
                llm_total_cost_inr=llm_total_cost,
                judge_cost_inr=judge_cost,
                total_system_cost_inr=total_system_cost,
                cache_hit_count=cache_hits,
                estimated_cache_savings_usd=estimated_cache_savings,
                avg_cost_per_request_usd=avg_cost_per_request,
                avg_cost_per_llm_request_usd=avg_cost_per_llm_request,
            )
            
            db.add(snapshot)
            db.commit()
            db.refresh(snapshot)
            
            logger.info(
                f"Created cost snapshot: cost=${llm_total_cost:.2f}, "
                f"requests={request_count}, cache_hits={cache_hits}"
            )
            
            return snapshot
            
        except Exception as e:
            logger.error(f"Failed to compute cost snapshot: {e}", exc_info=True)
            return None
    
    @staticmethod
    def get_baseline_cost(
        db: Session,
        window_start: datetime,
    ) -> Optional[Decimal]:
        """
        Get baseline cost for comparison (e.g., 7-day average before window).
        
        Args:
            db: SQLAlchemy session
            window_start: Start of current window
        
        Returns:
            Baseline cost or None
        """
        baseline_start = window_start - timedelta(days=ObservabilityConfig.QUALITY_BASELINE_DAYS)
        
        baseline_snapshots = db.query(CostSnapshot).filter(
            and_(
                CostSnapshot.window_start >= baseline_start,
                CostSnapshot.window_start < window_start,
            )
        ).all()
        
        if not baseline_snapshots:
            return None
        
        total_cost = sum(s.llm_total_cost_inr or Decimal(0) for s in baseline_snapshots)
        count = len(baseline_snapshots)
        
        return (total_cost / count) if count > 0 else None
