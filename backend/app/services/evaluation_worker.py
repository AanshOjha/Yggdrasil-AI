"""
Event-driven worker for the evaluation and monitoring pipeline.

Executes:
1. Sample unevaluated interactions
2. Run LLM judge on sampled interactions
3. Compute quality metrics
4. Compute cost metrics
5. Check alert conditions
6. Generate alerts

This worker is designed to be idempotent.
Repeated triggers should not create duplicate evaluations.
"""
import logging
import asyncio
from datetime import datetime, timedelta
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.config.observability import ObservabilityConfig
from app.services.sampling_service import SamplingService
from app.services.evaluation_service import EvaluationService
from app.services.monitoring_service import MonitoringService
from app.services.alert_service import AlertService

logger = logging.getLogger(__name__)


class EvaluationWorker:
    """Worker for hourly evaluation pipeline."""

    _cycle_lock = asyncio.Lock()
    
    @staticmethod
    async def run_evaluation_cycle():
        """
        Run a single evaluation cycle.
        
        This function:
        1. Samples unevaluated interactions
        2. Evaluates each sample
        3. Aggregates metrics
        4. Detects anomalies
        5. Creates alerts
        
        Returns:
            Dict with execution stats
        """
        if EvaluationWorker._cycle_lock.locked():
            logger.info("Evaluation cycle already running, skipping duplicate trigger")
            return {
                "success": True,
                "skipped": True,
                "reason": "cycle_already_running",
            }

        db = None
        start_time = datetime.utcnow()
        stats = {
            "timestamp": start_time.isoformat(),
            "success": False,
            "interactions_sampled": 0,
            "interactions_evaluated": 0,
            "evaluations_failed": 0,
            "quality_snapshot": None,
            "cost_snapshot": None,
            "alerts_created": 0,
            "errors": [],
        }
        
        try:
            async with EvaluationWorker._cycle_lock:
                db = SessionLocal()

                logger.info("Starting evaluation cycle")

                # Check if evaluation is enabled
                if not ObservabilityConfig.EVALUATION_ENABLED:
                    logger.info("Evaluation is disabled, skipping cycle")
                    return stats

                # 1. Sample interactions
                logger.info("Step 1: Sampling interactions")
                sampled = SamplingService.select_production_batch(db)

                stats["interactions_sampled"] = len(sampled)
                logger.info(f"Sampled {len(sampled)} interactions for evaluation")

                if not sampled:
                    logger.info("No interactions to evaluate")
                    stats["success"] = True
                    return stats

                # 2. Evaluate interactions
                logger.info("Step 2: Evaluating interactions")
                for interaction in sampled:
                    try:
                        logger.info(f"Evaluating interaction {interaction.id}")
                        evaluation = await EvaluationService.evaluate_interaction(
                            db,
                            interaction,
                            evaluation_mode="production",
                        )

                        if evaluation and evaluation.evaluation_status == "success":
                            stats["interactions_evaluated"] += 1
                            logger.info(
                                f"Evaluation successful for interaction {interaction.id}: "
                                f"score={evaluation.overall_score}"
                            )
                        else:
                            stats["evaluations_failed"] += 1
                            logger.warning(f"Evaluation failed for interaction {interaction.id}")

                    except Exception as e:
                        logger.error(f"Error evaluating interaction {interaction.id}: {e}", exc_info=True)
                        db.rollback()
                        stats["evaluations_failed"] += 1
                        stats["errors"].append(str(e))
                        continue

                logger.info(f"Evaluations complete: {stats['interactions_evaluated']} successful, "
                           f"{stats['evaluations_failed']} failed")

                # 3. Compute quality snapshot
                logger.info("Step 3: Computing quality metrics")
                window_start = start_time.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
                window_end = window_start + timedelta(hours=1)

                quality_snapshot = MonitoringService.compute_quality_snapshot(
                    db, window_start, window_end
                )

                if quality_snapshot:
                    stats["quality_snapshot"] = {
                        "id": str(quality_snapshot.id),
                        "avg_overall_score": float(quality_snapshot.avg_overall_score or 0),
                        "evaluation_count": quality_snapshot.evaluation_count,
                    }
                    logger.info(f"Quality snapshot: score={quality_snapshot.avg_overall_score:.2f}")

                # 4. Compute cost snapshot
                logger.info("Step 4: Computing cost metrics")
                cost_snapshot = MonitoringService.compute_cost_snapshot(
                    db, window_start, window_end
                )

                if cost_snapshot:
                    stats["cost_snapshot"] = {
                        "id": str(cost_snapshot.id),
                        "llm_total_cost_usd": float(cost_snapshot.llm_total_cost_usd or 0),
                        "request_count": cost_snapshot.request_count,
                    }
                    logger.info(f"Cost snapshot: cost=${cost_snapshot.llm_total_cost_usd:.2f}")

                # 5. Check alert conditions
                logger.info("Step 5: Checking alert conditions")

                if quality_snapshot:
                    alert = AlertService.check_quality_degradation(db, quality_snapshot)
                    if alert:
                        stats["alerts_created"] += 1
                        logger.warning(f"Quality alert: {alert.title}")

                if cost_snapshot:
                    baseline_cost = MonitoringService.get_baseline_cost(db, window_start)
                    alert = AlertService.check_cost_spike(db, cost_snapshot, baseline_cost)
                    if alert:
                        stats["alerts_created"] += 1
                        logger.warning(f"Cost alert: {alert.title}")

                stats["success"] = True
                end_time = datetime.utcnow()
                stats["duration_seconds"] = (end_time - start_time).total_seconds()

                logger.info(
                    f"Evaluation cycle complete: {stats['interactions_evaluated']} evaluated, "
                    f"{stats['alerts_created']} alerts, {stats['duration_seconds']:.1f}s"
                )

                return stats
            
        except Exception as e:
            logger.error(f"Evaluation cycle failed: {e}", exc_info=True)
            stats["success"] = False
            stats["errors"].append(str(e))
            return stats
            
        finally:
            if db:
                db.close()
