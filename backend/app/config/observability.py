"""
Configuration for observability, evaluation, and monitoring features.
Loads from environment variables with sensible defaults.
"""
import os
from decimal import Decimal


class ObservabilityConfig:
    """Configuration for observability and monitoring features."""
    
    # Evaluation
    EVALUATION_ENABLED = os.environ.get("YGGDRASIL_EVALUATION_ENABLED", "true").lower() == "true"
    EVALUATION_SAMPLE_RATE = float(os.environ.get("YGGDRASIL_EVALUATION_SAMPLE_RATE", "0.2"))
    MAX_EVALUATIONS_PER_HOUR = int(os.environ.get("YGGDRASIL_MAX_EVALUATIONS_PER_HOUR", "10"))
    PRODUCTION_EVALUATION_TRIGGER_COUNT = int(os.environ.get("YGGDRASIL_PRODUCTION_EVALUATION_TRIGGER_COUNT", "20"))
    PRODUCTION_EVALUATION_SAMPLE_SIZE = int(os.environ.get("YGGDRASIL_PRODUCTION_EVALUATION_SAMPLE_SIZE", "10"))
    EVALUATION_MIN_INTERACTION_AGE_SECONDS = int(
        os.environ.get("YGGDRASIL_EVAL_MIN_INTERACTION_AGE_SECONDS", "10")
    )
    
    # Judge model
    JUDGE_MODEL = os.environ.get("YGGDRASIL_JUDGE_MODEL", "gpt-5.3-chat")
    JUDGE_PROVIDER = os.environ.get("YGGDRASIL_JUDGE_PROVIDER", "azure")

    # LLM pricing (per 1M tokens)
    # Values should match Azure Portal pricing exactly.
    LLM_INPUT_COST_PER_1M = Decimal(
        os.environ.get("YGGDRASIL_LLM_INPUT_COST_PER_1M", "167.39")
    )
    LLM_CACHED_INPUT_COST_PER_1M = Decimal(
        os.environ.get("YGGDRASIL_LLM_CACHED_INPUT_COST_PER_1M", "16.74")
    )
    LLM_OUTPUT_COST_PER_1M = Decimal(
        os.environ.get("YGGDRASIL_LLM_OUTPUT_COST_PER_1M", "1339.10")
    )
    
    # Quality monitoring
    QUALITY_BASELINE_DAYS = int(os.environ.get("YGGDRASIL_QUALITY_BASELINE_DAYS", "7"))
    MIN_EVALUATIONS_FOR_ALERT = int(os.environ.get("YGGDRASIL_MIN_EVALUATIONS_FOR_ALERT", "5"))
    QUALITY_DROP_THRESHOLD_PERCENT = float(
        os.environ.get("YGGDRASIL_QUALITY_DROP_THRESHOLD_PERCENT", "10.0")
    )
    ABSOLUTE_QUALITY_THRESHOLD = float(os.environ.get("YGGDRASIL_ABSOLUTE_QUALITY_THRESHOLD", "5.0"))
    QUALITY_ALERT_MIN_AVG_SCORE = float(os.environ.get("YGGDRASIL_QUALITY_ALERT_MIN_AVG_SCORE", "7.0"))
    
    # Cost monitoring
    COST_SPIKE_THRESHOLD_PERCENT = float(
        os.environ.get("YGGDRASIL_COST_SPIKE_THRESHOLD_PERCENT", "20.0")
    )
    TOKEN_SPIKE_THRESHOLD_PERCENT = float(
        os.environ.get("YGGDRASIL_TOKEN_SPIKE_THRESHOLD_PERCENT", "30.0")
    )
    
    # Alerting
    ALERT_COOLDOWN_MINUTES = int(os.environ.get("YGGDRASIL_ALERT_COOLDOWN_MINUTES", "60"))
    ENABLE_ALERTS = os.environ.get("YGGDRASIL_ENABLE_ALERTS", "true").lower() == "true"
    
    # Notification settings (configure in notification service)
    ALERT_EMAIL_RECIPIENTS = os.environ.get("YGGDRASIL_ALERT_EMAIL_RECIPIENTS", "").split(",")
    SLACK_WEBHOOK_URL = os.environ.get("YGGDRASIL_SLACK_WEBHOOK_URL", "")
    
    # Sampling strategy
    # Options: "random", "comprehensive"
    # "random": Pure random sampling at EVALUATION_SAMPLE_RATE
    # "comprehensive": Prioritize non-cache, diverse models/skills, errors
    SAMPLING_STRATEGY = os.environ.get("YGGDRASIL_SAMPLING_STRATEGY", "comprehensive")
    
    # Cache tracking
    TRACK_CACHE_SAVINGS = os.environ.get("YGGDRASIL_TRACK_CACHE_SAVINGS", "true").lower() == "true"
    
    # Evaluation worker
    WORKER_ENABLED = os.environ.get("YGGDRASIL_WORKER_ENABLED", "true").lower() == "true"
    WORKER_LOOKBACK_MINUTES = int(os.environ.get("YGGDRASIL_WORKER_LOOKBACK_MINUTES", "120"))
    
    # Dashboard
    DASHBOARD_METRIC_LOOKBACK_DAYS = int(
        os.environ.get("YGGDRASIL_DASHBOARD_METRIC_LOOKBACK_DAYS", "30")
    )
    
    # Logging
    VERBOSE_LOGGING = os.environ.get("YGGDRASIL_VERBOSE_LOGGING", "false").lower() == "true"
    
    @classmethod
    def validate(cls):
        """Validate configuration values."""
        errors = []
        
        if not (0.0 <= cls.EVALUATION_SAMPLE_RATE <= 1.0):
            errors.append("YGGDRASIL_EVALUATION_SAMPLE_RATE must be between 0.0 and 1.0")
        
        if cls.MAX_EVALUATIONS_PER_HOUR < 1:
            errors.append("YGGDRASIL_MAX_EVALUATIONS_PER_HOUR must be >= 1")
        
        if cls.QUALITY_DROP_THRESHOLD_PERCENT < 0:
            errors.append("YGGDRASIL_QUALITY_DROP_THRESHOLD_PERCENT must be >= 0")
        
        if cls.ABSOLUTE_QUALITY_THRESHOLD < 0 or cls.ABSOLUTE_QUALITY_THRESHOLD > 10:
            errors.append("YGGDRASIL_ABSOLUTE_QUALITY_THRESHOLD must be between 0 and 10")
        
        if cls.ALERT_COOLDOWN_MINUTES < 1:
            errors.append("YGGDRASIL_ALERT_COOLDOWN_MINUTES must be >= 1")
        
        if errors:
            raise ValueError("Configuration errors:\n" + "\n".join(errors))
        
        return True


# Validate on import
ObservabilityConfig.validate()
