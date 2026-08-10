"""
Alert service for quality degradation, cost spikes, and anomalies.

Handles:
- Alert condition detection
- Alert creation
- Cooldown and deduplication
- Notification dispatching
"""
import logging
from decimal import Decimal
from datetime import datetime, timedelta
from typing import Optional, List
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.models.observability import (
    QualitySnapshot, CostSnapshot, Alert
)
from app.config.observability import ObservabilityConfig

logger = logging.getLogger(__name__)


class AlertService:
    """Service for generating and managing alerts."""
    
    @staticmethod
    def check_quality_degradation(
        db: Session,
        snapshot: QualitySnapshot,
    ) -> Optional[Alert]:
        """
        Check for quality degradation and create alert if needed.
        
        Args:
            db: SQLAlchemy session
            snapshot: QualitySnapshot to analyze
        
        Returns:
            Alert record if conditions met, None otherwise
        """
        if not ObservabilityConfig.ENABLE_ALERTS:
            return None
        
        # Check if we have enough samples
        if (snapshot.evaluation_count or 0) < ObservabilityConfig.MIN_EVALUATIONS_FOR_ALERT:
            logger.debug(
                f"Not enough evaluations ({snapshot.evaluation_count}) "
                f"for alert (min: {ObservabilityConfig.MIN_EVALUATIONS_FOR_ALERT})"
            )
            return None
        
        current_score = snapshot.avg_overall_score
        baseline_score = snapshot.baseline_score
        
        if current_score is None:
            return None
        
        # Check absolute threshold
        if current_score < ObservabilityConfig.ABSOLUTE_QUALITY_THRESHOLD:
            logger.warning(f"Quality below absolute threshold: {current_score:.2f}")
            
            # Check for recent duplicate alert
            if not AlertService._should_create_alert(
                db, "quality", snapshot.id, "quality_degradation"
            ):
                logger.debug("Suppressing duplicate quality alert (cooldown)")
                return None
            
            alert = Alert(
                alert_type="quality",
                alert_severity="critical",
                quality_snapshot_id=snapshot.id,
                title="Critical Quality Degradation",
                description=(
                    f"Overall quality score has dropped to {current_score:.2f}/10, "
                    f"below critical threshold of {ObservabilityConfig.ABSOLUTE_QUALITY_THRESHOLD:.2f}. "
                    f"Evaluated {snapshot.evaluation_count} interactions."
                ),
                details_json={
                    "current_score": float(current_score),
                    "threshold": ObservabilityConfig.ABSOLUTE_QUALITY_THRESHOLD,
                    "evaluation_count": snapshot.evaluation_count,
                    "hallucination_rate": float(snapshot.hallucination_rate or 0),
                },
            )
            
            db.add(alert)
            db.commit()
            db.refresh(alert)
            
            logger.info(f"Created quality alert: {alert.id}")
            return alert
        
        # Check relative degradation (against baseline)
        if baseline_score is not None and baseline_score > 0:
            quality_change = snapshot.quality_change_percent or 0
            
            if quality_change < -ObservabilityConfig.QUALITY_DROP_THRESHOLD_PERCENT:
                logger.warning(
                    f"Quality dropped {quality_change:.1f}% from baseline "
                    f"({current_score:.2f} vs {baseline_score:.2f})"
                )
                
                if not AlertService._should_create_alert(
                    db, "quality", snapshot.id, "quality_drop"
                ):
                    logger.debug("Suppressing duplicate quality drop alert (cooldown)")
                    return None
                
                alert = Alert(
                    alert_type="quality",
                    alert_severity="warning",
                    quality_snapshot_id=snapshot.id,
                    title="Quality Degradation Detected",
                    description=(
                        f"Quality score has dropped {quality_change:.1f}% from baseline. "
                        f"Current: {current_score:.2f}/10, "
                        f"Baseline (7-day avg): {baseline_score:.2f}/10. "
                        f"Evaluated {snapshot.evaluation_count} interactions."
                    ),
                    details_json={
                        "current_score": float(current_score),
                        "baseline_score": float(baseline_score),
                        "change_percent": float(quality_change),
                        "evaluation_count": snapshot.evaluation_count,
                    },
                )
                
                db.add(alert)
                db.commit()
                db.refresh(alert)
                
                logger.info(f"Created quality drop alert: {alert.id}")
                return alert
        
        return None
    
    @staticmethod
    def check_cost_spike(
        db: Session,
        snapshot: CostSnapshot,
        baseline_cost: Optional[Decimal] = None,
    ) -> Optional[Alert]:
        """
        Check for cost spikes and create alert if needed.
        
        Args:
            db: SQLAlchemy session
            snapshot: CostSnapshot to analyze
            baseline_cost: Baseline cost for comparison (from monitoring_service)
        
        Returns:
            Alert record if conditions met, None otherwise
        """
        if not ObservabilityConfig.ENABLE_ALERTS:
            return None
        
        current_cost = snapshot.llm_total_cost_usd or Decimal(0)
        
        # Check relative cost spike (against baseline)
        if baseline_cost is not None and baseline_cost > 0:
            cost_increase_percent = ((current_cost - baseline_cost) / baseline_cost) * 100
            
            if cost_increase_percent > ObservabilityConfig.COST_SPIKE_THRESHOLD_PERCENT:
                logger.warning(
                    f"Cost spike detected: {cost_increase_percent:.1f}% increase "
                    f"(${current_cost} vs baseline ${baseline_cost})"
                )
                
                if not AlertService._should_create_alert(
                    db, "cost", snapshot.id, "cost_spike"
                ):
                    logger.debug("Suppressing duplicate cost spike alert (cooldown)")
                    return None
                
                alert = Alert(
                    alert_type="cost",
                    alert_severity="warning",
                    cost_snapshot_id=snapshot.id,
                    title="Cost Spike Detected",
                    description=(
                        f"LLM cost has increased {cost_increase_percent:.1f}% from baseline. "
                        f"Current window: ${current_cost:.2f}, "
                        f"Baseline (7-day avg): ${baseline_cost:.2f}. "
                        f"Requests: {snapshot.request_count}, "
                        f"Tokens: {snapshot.total_tokens:,}"
                    ),
                    details_json={
                        "current_cost": float(current_cost),
                        "baseline_cost": float(baseline_cost),
                        "increase_percent": float(cost_increase_percent),
                        "request_count": snapshot.request_count,
                        "total_tokens": snapshot.total_tokens,
                    },
                )
                
                db.add(alert)
                db.commit()
                db.refresh(alert)
                
                logger.info(f"Created cost spike alert: {alert.id}")
                return alert
        
        # Check token spike
        if baseline_cost is not None:
            # Rough baseline token estimate
            avg_cost_per_token = baseline_cost / (snapshot.total_tokens or 1)
            expected_tokens = snapshot.request_count * (snapshot.total_tokens // snapshot.request_count if snapshot.request_count > 0 else 0)
            
            if expected_tokens > 0:
                token_increase_percent = ((snapshot.total_tokens - expected_tokens) / expected_tokens) * 100
                
                if token_increase_percent > ObservabilityConfig.TOKEN_SPIKE_THRESHOLD_PERCENT:
                    logger.warning(
                        f"Token spike detected: {token_increase_percent:.1f}% increase "
                        f"({snapshot.total_tokens:,} tokens)"
                    )
                    
                    if not AlertService._should_create_alert(
                        db, "token_spike", snapshot.id, "token_spike"
                    ):
                        logger.debug("Suppressing duplicate token spike alert (cooldown)")
                        return None
                    
                    alert = Alert(
                        alert_type="token_spike",
                        alert_severity="info",
                        cost_snapshot_id=snapshot.id,
                        title="Token Usage Spike",
                        description=(
                            f"Token usage has increased {token_increase_percent:.1f}%. "
                            f"Current: {snapshot.total_tokens:,}, "
                            f"Input: {snapshot.total_input_tokens:,}, "
                            f"Output: {snapshot.total_output_tokens:,}"
                        ),
                        details_json={
                            "total_tokens": snapshot.total_tokens,
                            "input_tokens": snapshot.total_input_tokens,
                            "output_tokens": snapshot.total_output_tokens,
                            "increase_percent": float(token_increase_percent),
                        },
                    )
                    
                    db.add(alert)
                    db.commit()
                    db.refresh(alert)
                    
                    logger.info(f"Created token spike alert: {alert.id}")
                    return alert
        
        return None
    
    @staticmethod
    def _should_create_alert(
        db: Session,
        alert_type: str,
        snapshot_id: str,
        alert_subtype: str,
    ) -> bool:
        """
        Check if an alert should be created (not suppressed by cooldown).
        
        Args:
            db: SQLAlchemy session
            alert_type: Type of alert ("quality", "cost", etc.)
            snapshot_id: ID of snapshot that triggered alert
            alert_subtype: Specific alert subtype for deduplication
        
        Returns:
            True if alert should be created, False if suppressed by cooldown
        """
        cooldown = ObservabilityConfig.ALERT_COOLDOWN_MINUTES
        cutoff_time = datetime.utcnow() - timedelta(minutes=cooldown)
        
        # Look for recent active alert of same type with same subtype
        recent_alert = db.query(Alert).filter(
            and_(
                Alert.alert_type == alert_type,
                Alert.status == "active",
                Alert.created_at >= cutoff_time,
                Alert.title.contains(alert_subtype),
            )
        ).order_by(Alert.created_at.desc()).first()
        
        if recent_alert:
            logger.debug(
                f"Found recent active alert {recent_alert.id} "
                f"(created {(datetime.utcnow() - recent_alert.created_at).total_seconds():.0f}s ago)"
            )
            return False
        
        return True
    
    @staticmethod
    def get_active_alerts(db: Session) -> List[Alert]:
        """Get all active alerts."""
        return db.query(Alert).filter(
            Alert.status == "active"
        ).order_by(Alert.created_at.desc()).all()
    
    @staticmethod
    def resolve_alert(db: Session, alert_id: str) -> bool:
        """Mark an alert as resolved."""
        alert = db.query(Alert).filter(Alert.id == alert_id).first()
        if alert:
            alert.status = "resolved"
            alert.resolved_at = datetime.utcnow()
            db.commit()
            logger.info(f"Resolved alert {alert_id}")
            return True
        return False
