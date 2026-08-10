"""
API endpoints for observability, quality monitoring, and cost tracking.

Endpoints:
- GET /api/observability/overview - Overall metrics
- GET /api/observability/quality - Quality metrics
- GET /api/observability/cost - Cost metrics
- GET /api/observability/interactions - Paginated interactions
- GET /api/observability/evaluations - Paginated evaluations
- GET /api/observability/alerts - Active/historical alerts
- POST /api/observability/alerts/{id}/resolve - Resolve an alert
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional, List

from app.db.database import get_db
from app.models.user import User
from app.api.auth import get_current_user
from app.models.observability import (
    LLMInteraction, LLMEvaluation, QualitySnapshot,
    CostSnapshot, Alert
)
from app.config.observability import ObservabilityConfig
from app.services.sampling_service import SamplingService
from app.services.evaluation_worker import EvaluationWorker

router = APIRouter(prefix="/api/observability", tags=["observability"])


@router.get("/evaluations/status")
async def get_evaluation_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get current evaluation pipeline status."""
    eligible_count = SamplingService.count_eligible_interactions(db)

    recent_evaluations = db.query(LLMEvaluation).filter(
        LLMEvaluation.evaluation_status == "success"
    ).order_by(
        desc(LLMEvaluation.evaluated_at)
    ).limit(10).all()

    latest_evaluation = recent_evaluations[0] if recent_evaluations else None

    return {
        "evaluation_enabled": ObservabilityConfig.EVALUATION_ENABLED,
        "trigger_threshold": ObservabilityConfig.PRODUCTION_EVALUATION_TRIGGER_COUNT,
        "sample_size": ObservabilityConfig.PRODUCTION_EVALUATION_SAMPLE_SIZE,
        "eligible_interactions": eligible_count,
        "trigger_ready": eligible_count >= ObservabilityConfig.PRODUCTION_EVALUATION_TRIGGER_COUNT,
        "recent_evaluation_count": len(recent_evaluations),
        "latest_evaluation_at": (
            latest_evaluation.evaluated_at.isoformat()
            if latest_evaluation else None
        ),
        "recent_evaluations": [
            {
                "interaction_id": str(e.interaction_id),
                "overall_score": e.overall_score,
                "evaluation_mode": e.evaluation_mode,
                "evaluated_at": e.evaluated_at.isoformat(),
            }
            for e in recent_evaluations
        ],
    }


@router.post("/evaluations/trigger")
async def trigger_evaluation_cycle(
    current_user: User = Depends(get_current_user),
):
    """Manually trigger an evaluation cycle."""
    result = await EvaluationWorker.run_evaluation_cycle()

    return {
        "message": "Evaluation cycle completed",
        "result": result,
    }


# Helper function to check admin access (can be customized)
def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Ensure user is admin. Currently allows all authenticated users."""
    # In production, check user role/permission
    return current_user


@router.get("/overview")
async def get_overview(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    lookback_days: int = Query(7, ge=1, le=90),
):
    """
    Get overview of observability metrics.
    
    Query Parameters:
        lookback_days: Historical lookback period (1-90 days, default 7)
    """
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    
    # Get interactions in period
    total_requests = db.query(LLMInteraction).filter(
        LLMInteraction.created_at >= cutoff
    ).count()
    
    llm_requests = db.query(LLMInteraction).filter(
        and_(
            LLMInteraction.created_at >= cutoff,
            LLMInteraction.cache_hit == False,
        )
    ).count()
    
    cache_hits = total_requests - llm_requests
    cache_hit_rate = (cache_hits / total_requests) if total_requests > 0 else 0
    
    # Get cost
    interactions = db.query(LLMInteraction).filter(
        LLMInteraction.created_at >= cutoff
    ).all()
    
    total_cost = sum(i.total_cost_usd or Decimal(0) for i in interactions)
    total_tokens = sum(i.input_tokens + i.output_tokens for i in interactions if i.input_tokens and i.output_tokens)
    
    # Get quality metrics
    evaluations = db.query(LLMEvaluation).filter(
        LLMEvaluation.evaluated_at >= cutoff,
        LLMEvaluation.evaluation_status == "success",
    ).all()
    
    avg_quality = None
    hallucination_rate = 0
    if evaluations:
        overall_scores = [e.overall_score for e in evaluations if e.overall_score is not None]
        if overall_scores:
            avg_quality = sum(overall_scores) / len(overall_scores)
        
        hallucination_count = sum(1 for e in evaluations if e.hallucination_detected)
        hallucination_rate = (hallucination_count / len(evaluations)) if evaluations else 0
    
    # Get active alerts
    active_alerts = db.query(Alert).filter(
        Alert.status == "active"
    ).count()
    
    return {
        "lookback_days": lookback_days,
        "total_requests": total_requests,
        "llm_requests": llm_requests,
        "cache_hits": cache_hits,
        "cache_hit_rate": float(cache_hit_rate),
        "total_cost_usd": float(total_cost),
        "total_tokens": total_tokens,
        "avg_tokens_per_request": float(total_tokens / total_requests) if total_requests > 0 else 0,
        "quality_metrics": {
            "avg_quality_score": float(avg_quality) if avg_quality else None,
            "evaluations_count": len(evaluations),
            "hallucination_rate": float(hallucination_rate),
        },
        "alerts": {
            "active_count": active_alerts,
        },
    }


@router.get("/quality")
async def get_quality_metrics(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    lookback_hours: int = Query(24, ge=1, le=336),
    limit: int = Query(100, ge=1, le=1000),
):
    """
    Get quality metrics over time.
    
    Query Parameters:
        lookback_hours: Historical lookback (1-336 hours/14 days, default 24)
        limit: Maximum snapshots to return
    """
    cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
    
    snapshots = db.query(QualitySnapshot).filter(
        QualitySnapshot.window_start >= cutoff
    ).order_by(
        desc(QualitySnapshot.window_start)
    ).limit(limit).all()
    
    return {
        "lookback_hours": lookback_hours,
        "snapshots": [
            {
                "window_start": s.window_start.isoformat(),
                "window_end": s.window_end.isoformat(),
                "avg_overall_score": float(s.avg_overall_score) if s.avg_overall_score else None,
                "avg_correctness_score": float(s.avg_correctness_score) if s.avg_correctness_score else None,
                "avg_relevance_score": float(s.avg_relevance_score) if s.avg_relevance_score else None,
                "avg_completeness_score": float(s.avg_completeness_score) if s.avg_completeness_score else None,
                "avg_helpfulness_score": float(s.avg_helpfulness_score) if s.avg_helpfulness_score else None,
                "hallucination_rate": float(s.hallucination_rate) if s.hallucination_rate else None,
                "evaluation_count": s.evaluation_count,
                "sample_count": s.sample_count,
                "baseline_score": float(s.baseline_score) if s.baseline_score else None,
                "quality_change_percent": float(s.quality_change_percent) if s.quality_change_percent else None,
            }
            for s in snapshots
        ],
    }


@router.get("/cost")
async def get_cost_metrics(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    lookback_hours: int = Query(24, ge=1, le=336),
    limit: int = Query(100, ge=1, le=1000),
):
    """
    Get cost metrics over time.
    
    Query Parameters:
        lookback_hours: Historical lookback (1-336 hours/14 days, default 24)
        limit: Maximum snapshots to return
    """
    cutoff = datetime.utcnow() - timedelta(hours=lookback_hours)
    
    snapshots = db.query(CostSnapshot).filter(
        CostSnapshot.window_start >= cutoff
    ).order_by(
        desc(CostSnapshot.window_start)
    ).limit(limit).all()
    
    return {
        "lookback_hours": lookback_hours,
        "snapshots": [
            {
                "window_start": s.window_start.isoformat(),
                "window_end": s.window_end.isoformat(),
                "request_count": s.request_count,
                "llm_request_count": s.llm_request_count,
                "cache_hit_count": s.cache_hit_count,
                "total_input_tokens": s.total_input_tokens,
                "total_output_tokens": s.total_output_tokens,
                "total_tokens": s.total_tokens,
                "llm_total_cost_usd": float(s.llm_total_cost_usd) if s.llm_total_cost_usd else None,
                "judge_cost_usd": float(s.judge_cost_usd) if s.judge_cost_usd else None,
                "total_system_cost_usd": float(s.total_system_cost_usd) if s.total_system_cost_usd else None,
                "estimated_cache_savings_usd": float(s.estimated_cache_savings_usd) if s.estimated_cache_savings_usd else None,
                "avg_cost_per_request_usd": float(s.avg_cost_per_request_usd) if s.avg_cost_per_request_usd else None,
            }
            for s in snapshots
        ],
    }


@router.get("/interactions")
async def get_interactions(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    model: Optional[str] = None,
    skill: Optional[str] = None,
    cache_hit: Optional[bool] = None,
    lookback_days: int = Query(7, ge=1, le=90),
):
    """
    Get paginated LLM interactions with optional filtering.
    
    Query Parameters:
        page: Page number (1-indexed)
        page_size: Results per page
        model: Filter by model name
        skill: Filter by skill
        cache_hit: Filter by cache hit status
        lookback_days: Historical lookback
    """
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    
    query = db.query(LLMInteraction).filter(
        LLMInteraction.created_at >= cutoff
    )
    
    if model:
        query = query.filter(LLMInteraction.model == model)
    if skill:
        query = query.filter(LLMInteraction.skill == skill)
    if cache_hit is not None:
        query = query.filter(LLMInteraction.cache_hit == cache_hit)
    
    total = query.count()
    
    interactions = query.order_by(
        desc(LLMInteraction.created_at)
    ).offset((page - 1) * page_size).limit(page_size).all()
    
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
        "interactions": [
            {
                "id": str(i.id),
                "conversation_id": str(i.conversation_id),
                "model": i.model,
                "skill": i.skill,
                "input_tokens": i.input_tokens,
                "output_tokens": i.output_tokens,
                "total_cost_usd": float(i.total_cost_usd) if i.total_cost_usd else None,
                "cache_hit": i.cache_hit,
                "latency_ms": i.latency_ms,
                "ttft_ms": i.ttft_ms,
                "status": i.status,
                "created_at": i.created_at.isoformat(),
            }
            for i in interactions
        ],
    }


@router.get("/evaluations")
async def get_evaluations(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    min_score: Optional[int] = Query(None, ge=0, le=10),
    lookback_days: int = Query(7, ge=1, le=90),
):
    """
    Get paginated evaluation results with optional filtering.
    
    Query Parameters:
        page: Page number
        page_size: Results per page
        min_score: Filter by minimum overall score
        lookback_days: Historical lookback
    """
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    
    query = db.query(LLMEvaluation).filter(
        and_(
            LLMEvaluation.evaluated_at >= cutoff,
            LLMEvaluation.evaluation_status == "success",
        )
    )
    
    if min_score is not None:
        query = query.filter(LLMEvaluation.overall_score >= min_score)
    
    total = query.count()
    
    evaluations = query.order_by(
        desc(LLMEvaluation.evaluated_at)
    ).offset((page - 1) * page_size).limit(page_size).all()
    
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
        "evaluations": [
            {
                "id": str(e.id),
                "interaction_id": str(e.interaction_id),
                "overall_score": e.overall_score,
                "correctness_score": e.correctness_score,
                "relevance_score": e.relevance_score,
                "completeness_score": e.completeness_score,
                "helpfulness_score": e.helpfulness_score,
                "hallucination_detected": e.hallucination_detected,
                "judge_model": e.judge_model,
                "judge_cost_usd": float(e.judge_cost_usd) if e.judge_cost_usd else None,
                "evaluated_at": e.evaluated_at.isoformat(),
            }
            for e in evaluations
        ],
    }


@router.get("/alerts")
async def get_alerts(
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: Optional[str] = Query(None),
    lookback_days: int = Query(7, ge=1, le=90),
):
    """
    Get paginated alerts with optional filtering.
    
    Query Parameters:
        page: Page number
        page_size: Results per page
        status: Filter by status (active, resolved, suppressed)
        lookback_days: Historical lookback
    """
    cutoff = datetime.utcnow() - timedelta(days=lookback_days)
    
    query = db.query(Alert).filter(
        Alert.created_at >= cutoff
    )
    
    if status:
        query = query.filter(Alert.status == status)
    
    total = query.count()
    
    alerts = query.order_by(
        desc(Alert.created_at)
    ).offset((page - 1) * page_size).limit(page_size).all()
    
    return {
        "page": page,
        "page_size": page_size,
        "total": total,
        "total_pages": (total + page_size - 1) // page_size,
        "alerts": [
            {
                "id": str(a.id),
                "alert_type": a.alert_type,
                "alert_severity": a.alert_severity,
                "title": a.title,
                "description": a.description,
                "status": a.status,
                "created_at": a.created_at.isoformat(),
                "resolved_at": a.resolved_at.isoformat() if a.resolved_at else None,
            }
            for a in alerts
        ],
    }


@router.post("/alerts/{alert_id}/resolve")
async def resolve_alert(
    alert_id: str,
    current_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Resolve (acknowledge) an alert."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = "resolved"
    alert.resolved_at = datetime.utcnow()
    db.commit()
    
    return {
        "id": str(alert.id),
        "status": alert.status,
        "resolved_at": alert.resolved_at.isoformat(),
    }
