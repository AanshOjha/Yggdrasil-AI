"""
Observability and monitoring models for LLM interactions, quality evaluation, and cost tracking.
"""
from sqlalchemy import (
    Column, String, DateTime, ForeignKey, Text, Numeric, Integer, 
    Float, Boolean, Index, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid

from app.models.base import Base


class LLMInteraction(Base):
    """
    Captures telemetry for each LLM interaction.
    One record per API call to the LLM provider.
    """
    __tablename__ = "llm_interactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Reference to conversation and user
    conversation_id = Column(UUID(as_uuid=True), ForeignKey("conversations.id"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    
    # Message reference
    user_message_id = Column(UUID(as_uuid=True), ForeignKey("messages.id"), nullable=True)
    assistant_message_id = Column(UUID(as_uuid=True), ForeignKey("messages.id"), nullable=True)
    
    # Trace information
    request_id = Column(String(255), unique=True, index=True, nullable=True)
    provider_response_id = Column(String(255), index=True, nullable=True)
    interaction_type = Column(String(50), default="generation", nullable=False, index=True)
    
    # Content
    user_message = Column(Text, nullable=False)
    assistant_response = Column(Text, nullable=True)
    
    # LLM Configuration
    provider = Column(String(50), nullable=False, index=True)  # "azure", "openai", etc.
    model = Column(String(100), nullable=False, index=True)
    deployment = Column(String(255), nullable=True)  # Azure deployment name
    model_version = Column(String(50), nullable=True)
    
    # Skill/Feature
    skill = Column(String(100), nullable=True, index=True)  # "code_review", "interview_coach", etc.
    
    # Token usage
    input_tokens = Column(Integer, nullable=True)
    output_tokens = Column(Integer, nullable=True)
    total_tokens = Column(Integer, nullable=True)
    cached_input_tokens = Column(Integer, default=0, nullable=True)
    usage_source = Column(String(50), default="unknown", nullable=False)
    
    # Cost (stored as numeric to avoid floating-point errors)
    # Stored in USD with 6 decimal precision
    input_cost_inr = Column("input_cost_inr", Numeric(10, 6), default=0, nullable=False)
    cached_input_cost_inr = Column("cached_input_cost_inr", Numeric(10, 6), default=0, nullable=False)
    output_cost_inr = Column("output_cost_inr", Numeric(10, 6), default=0, nullable=False)
    total_cost_inr = Column("total_cost_inr", Numeric(10, 6), default=0, nullable=False)
    currency = Column(String(16), default="USD", nullable=False)
    
    # Cache status
    cache_hit = Column(Boolean, default=False, nullable=False)
    
    # Performance metrics
    latency_ms = Column(Float, nullable=True)
    ttft_ms = Column(Float, nullable=True)  # Time to first token
    
    # Status
    status = Column(String(50), default="success", nullable=False)  # "success", "failure", "timeout"
    error_message = Column(Text, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    
    # Relationships
    conversation = relationship("Conversation")
    user = relationship("User")
    evaluation = relationship("LLMEvaluation", back_populates="interaction", uselist=False)
    
    # Indexes for common queries
    __table_args__ = (
        Index("idx_llm_interactions_user_created", "user_id", "created_at"),
        Index("idx_llm_interactions_conversation_created", "conversation_id", "created_at"),
        Index("idx_llm_interactions_skill_created", "skill", "created_at"),
        Index("idx_llm_interactions_model_created", "model", "created_at"),
        Index("idx_llm_interactions_status_created", "status", "created_at"),
        Index("idx_llm_interactions_cache_hit", "cache_hit"),
    )


class ModelPricing(Base):
    """
    Pricing configuration for LLM models.
    Supports multiple providers and pricing changes over time.
    """
    __tablename__ = "model_pricing"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Model identification
    provider = Column(String(50), nullable=False, index=True)
    model = Column(String(100), nullable=False, index=True)
    deployment = Column(String(255), nullable=True)  # Azure deployment name
    
    # Pricing in USD per 1M tokens
    input_price_per_1m_tokens = Column(Numeric(10, 6), nullable=False)
    cached_input_price_per_1m_tokens = Column(Numeric(10, 6), nullable=True)
    output_price_per_1m_tokens = Column(Numeric(10, 6), nullable=False)
    
    # Temporal validity
    effective_from = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    effective_until = Column(DateTime, nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True, nullable=False, index=True)
    
    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    
    # Unique constraint: only one active price per provider/model/deployment
    __table_args__ = (
        UniqueConstraint(
            "provider", "model", "deployment",
            "is_active",
            name="uq_model_pricing_active"
        ),
        Index("idx_model_pricing_provider_model", "provider", "model"),
    )


class LLMEvaluation(Base):
    """
    Quality evaluation results for an LLM interaction.
    Uses an LLM-as-a-Judge approach to evaluate correctness, relevance, etc.
    """
    __tablename__ = "llm_evaluations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Reference to evaluated interaction
    interaction_id = Column(
        UUID(as_uuid=True),
        ForeignKey("llm_interactions.id"),
        nullable=False,
        unique=True,  # One evaluation per interaction
        index=True
    )
    
    # Judge model configuration
    judge_model = Column(String(100), nullable=False)
    judge_provider = Column(String(50), nullable=False)
    evaluation_mode = Column(String(50), default="production", nullable=False, index=True)
    
    # Quality scores (0-10 scale)
    correctness_score = Column(Integer, nullable=True)  # 0-10
    relevance_score = Column(Integer, nullable=True)  # 0-10
    completeness_score = Column(Integer, nullable=True)  # 0-10
    helpfulness_score = Column(Integer, nullable=True)  # 0-10
    
    # Hallucination detection
    hallucination_detected = Column(Boolean, default=False, nullable=False)
    citation_issue = Column(Boolean, nullable=True)
    groundedness_score = Column(Integer, nullable=True)
    
    # Overall quality
    overall_score = Column(Integer, nullable=True)  # 0-10 (weighted average)
    
    # Judge reasoning
    judge_reasoning = Column(Text, nullable=True)
    
    # Judge token usage
    judge_input_tokens = Column(Integer, nullable=True)
    judge_output_tokens = Column(Integer, nullable=True)
    judge_total_tokens = Column(Integer, nullable=True)
    
    # Judge cost (USD)
    judge_cost_inr = Column("judge_cost_inr", Numeric(10, 6), default=0, nullable=False)
    
    # Evaluation status
    evaluation_status = Column(String(50), default="success", nullable=False)  # "success", "failed"
    error_message = Column(Text, nullable=True)
    
    # Structured scores (JSON for extensibility)
    scores_json = Column(JSONB, nullable=True)
    
    # Timestamps
    evaluated_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Relationships
    interaction = relationship("LLMInteraction", back_populates="evaluation")
    
    # Indexes
    __table_args__ = (
        Index("idx_llm_evaluations_evaluated_at", "evaluated_at"),
        Index("idx_llm_evaluations_overall_score", "overall_score"),
    )


class QualitySnapshot(Base):
    """
    Hourly aggregated quality metrics.
    Tracks quality baselines and degradation detection.
    """
    __tablename__ = "quality_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Time window
    window_start = Column(DateTime, nullable=False, index=True)
    window_end = Column(DateTime, nullable=False, index=True)
    
    # Sampling
    evaluation_count = Column(Integer, default=0, nullable=False)
    sample_count = Column(Integer, default=0, nullable=False)  # Eligible interactions
    
    # Aggregated scores
    avg_correctness_score = Column(Float, nullable=True)
    avg_relevance_score = Column(Float, nullable=True)
    avg_completeness_score = Column(Float, nullable=True)
    avg_helpfulness_score = Column(Float, nullable=True)
    avg_overall_score = Column(Float, nullable=True)
    
    # Hallucination rate
    hallucination_rate = Column(Float, nullable=True)  # 0.0-1.0
    
    # Baseline comparison
    baseline_score = Column(Float, nullable=True)  # Historical baseline
    quality_change_percent = Column(Float, nullable=True)  # (current - baseline) / baseline * 100
    
    # Breakdown by model (stored as JSON for flexibility)
    by_model_json = Column(JSONB, nullable=True)
    by_skill_json = Column(JSONB, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Indexes
    __table_args__ = (
        Index("idx_quality_snapshots_window", "window_start", "window_end"),
        Index("idx_quality_snapshots_avg_overall_score", "avg_overall_score"),
    )


class CostSnapshot(Base):
    """
    Hourly aggregated cost metrics.
    Tracks token usage and cost trends for anomaly detection.
    """
    __tablename__ = "cost_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Time window
    window_start = Column(DateTime, nullable=False, index=True)
    window_end = Column(DateTime, nullable=False, index=True)
    
    # Request metrics
    request_count = Column(Integer, default=0, nullable=False)
    llm_request_count = Column(Integer, default=0, nullable=False)  # Excluding cache hits
    
    # Token aggregation
    total_input_tokens = Column(Integer, default=0, nullable=False)
    total_output_tokens = Column(Integer, default=0, nullable=False)
    total_tokens = Column(Integer, default=0, nullable=False)
    cached_input_tokens = Column(Integer, default=0, nullable=False)
    
    # Cost aggregation (USD)
    llm_input_cost_inr = Column("llm_input_cost_inr", Numeric(12, 6), default=0, nullable=False)
    llm_cached_input_cost_inr = Column("llm_cached_input_cost_inr", Numeric(12, 6), default=0, nullable=False)
    llm_output_cost_inr = Column("llm_output_cost_inr", Numeric(12, 6), default=0, nullable=False)
    llm_total_cost_inr = Column("llm_total_cost_inr", Numeric(12, 6), default=0, nullable=False)
    
    judge_cost_inr = Column("judge_cost_inr", Numeric(12, 6), default=0, nullable=False)
    total_system_cost_inr = Column("total_system_cost_inr", Numeric(12, 6), default=0, nullable=False)
    
    # Cache metrics
    cache_hit_count = Column(Integer, default=0, nullable=False)
    estimated_cache_savings_usd = Column(Numeric(12, 6), default=0, nullable=False)
    
    # Cost per request
    avg_cost_per_request_usd = Column(Numeric(10, 6), nullable=True)
    avg_cost_per_llm_request_usd = Column(Numeric(10, 6), nullable=True)
    
    # Breakdown by model (stored as JSON)
    by_model_json = Column(JSONB, nullable=True)
    by_skill_json = Column(JSONB, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    # Indexes
    __table_args__ = (
        Index("idx_cost_snapshots_window", "window_start", "window_end"),
        Index("idx_cost_snapshots_total_cost", "llm_total_cost_inr"),
    )


class Alert(Base):
    """
    Alerts for quality degradation, cost spikes, and anomalies.
    """
    __tablename__ = "alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    
    # Alert type
    alert_type = Column(String(50), nullable=False, index=True)  # "quality", "cost", "token_spike", etc.
    alert_severity = Column(String(20), nullable=False)  # "info", "warning", "critical"
    
    # Reference to snapshot (if applicable)
    quality_snapshot_id = Column(UUID(as_uuid=True), ForeignKey("quality_snapshots.id"), nullable=True)
    cost_snapshot_id = Column(UUID(as_uuid=True), ForeignKey("cost_snapshots.id"), nullable=True)
    
    # Alert content
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    
    # Alert details (JSON for flexibility)
    details_json = Column(JSONB, nullable=True)
    
    # Status
    status = Column(String(20), default="active", nullable=False, index=True)  # "active", "resolved", "suppressed"
    
    # Notification tracking
    notification_sent_at = Column(DateTime, nullable=True)
    notification_channel = Column(String(50), nullable=True)  # "email", "slack", "discord", etc.
    
    # Cooldown to prevent alert spam
    # If an identical alert exists and was created within cooldown period, suppress new alert
    cooldown_minutes = Column(Integer, default=60, nullable=False)
    
    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    resolved_at = Column(DateTime, nullable=True)
    
    # Indexes
    __table_args__ = (
        Index("idx_alerts_type_status", "alert_type", "status"),
        Index("idx_alerts_created_at", "created_at"),
    )
