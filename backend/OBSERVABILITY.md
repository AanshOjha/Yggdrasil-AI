# Yggdrasil AI - Observability & Monitoring Guide

## Overview

The observability system provides comprehensive monitoring of LLM interactions, quality evaluation, and cost tracking. It enables:

- **Per-interaction telemetry**: Token usage, cost, latency, cache status
- **Quality evaluation**: LLM-as-a-Judge automated scoring
- **Cost monitoring**: Real-time cost tracking and anomaly detection
- **Alerting**: Quality degradation and cost spike alerts
- **Historical metrics**: Hourly aggregated snapshots

## Architecture

### Core Components

1. **Telemetry Service** (`telemetry_service.py`)
   - Records every LLM interaction to the database
   - Captures tokens, cost, latency, TTFT, cache status
   - Runs asynchronously to avoid blocking user requests

2. **Cost Service** (`cost_service.py`)
   - Calculates cost based on model pricing configuration
   - Supports multiple providers (Azure, OpenAI)
   - Handles cached token pricing

3. **Evaluation Service** (`evaluation_service.py`)
   - Uses LLM-as-a-Judge to evaluate response quality
   - Scores: correctness, relevance, completeness, helpfulness
   - Detects hallucinations

4. **Sampling Service** (`sampling_service.py`)
   - Selects interactions for evaluation
   - Supports random and comprehensive sampling strategies
   - Avoids evaluating cache hits by default

5. **Monitoring Service** (`monitoring_service.py`)
   - Computes hourly quality and cost snapshots
   - Calculates baselines for anomaly detection
   - Aggregates metrics by model, skill, time period

6. **Alert Service** (`alert_service.py`)
   - Detects quality degradation
   - Detects cost spikes
   - Prevents alert spam via cooldown

7. **Evaluation Worker** (`evaluation_worker.py`)
   - Runs hourly evaluation pipeline
   - Orchestrates sampling, evaluation, monitoring, alerting
   - Idempotent design prevents duplicate evaluations

## Data Models

### LLMInteraction
Records every LLM API call:
- Tokens: input, output, cached input
- Cost: input_cost, output_cost, total_cost
- Performance: latency_ms, ttft_ms
- Status: success, failure, timeout
- Cache hit detection

### ModelPricing
Pricing configuration for cost calculation:
- Per-provider, per-model
- Separate pricing for cached vs. non-cached input
- Temporal validity (effective_from, effective_until)
- Active status

### LLMEvaluation
Quality evaluation results:
- Scores: correctness, relevance, completeness, helpfulness (0-10)
- Overall score (weighted average)
- Hallucination detection
- Judge token usage and cost
- Structured JSON reasoning

### QualitySnapshot
Hourly quality aggregates:
- Average scores by dimension
- Hallucination rate
- Baseline comparison
- Quality change detection
- Breakdown by model/skill

### CostSnapshot
Hourly cost aggregates:
- Token counts and costs
- Cache hit metrics
- Estimated cache savings
- Cost per request
- Breakdown by model/skill

### Alert
Alert records:
- Type: quality, cost, token_spike
- Severity: info, warning, critical
- Status: active, resolved, suppressed
- Cooldown tracking to prevent spam

## Configuration

All settings are environment variables. See `.env.observability.example`:

### Evaluation
```
YGGDRASIL_EVALUATION_ENABLED=true
YGGDRASIL_EVALUATION_SAMPLE_RATE=0.2          # Evaluate 20% of interactions
YGGDRASIL_MAX_EVALUATIONS_PER_HOUR=10         # Max 10 evaluations/hour
YGGDRASIL_JUDGE_MODEL=gpt-4o                  # Judge model
YGGDRASIL_JUDGE_PROVIDER=azure                # Judge provider
```

### Quality Monitoring
```
YGGDRASIL_QUALITY_BASELINE_DAYS=7             # 7-day baseline window
YGGDRASIL_MIN_EVALUATIONS_FOR_ALERT=5         # Min samples for alert
YGGDRASIL_QUALITY_DROP_THRESHOLD_PERCENT=10.0 # Alert if drop > 10%
YGGDRASIL_ABSOLUTE_QUALITY_THRESHOLD=5.0      # Alert if score < 5.0
```

### Cost Monitoring
```
YGGDRASIL_COST_SPIKE_THRESHOLD_PERCENT=20.0   # Alert if cost up > 20%
YGGDRASIL_TOKEN_SPIKE_THRESHOLD_PERCENT=30.0  # Alert if tokens up > 30%
```

### Alerting
```
YGGDRASIL_ENABLE_ALERTS=true
YGGDRASIL_ALERT_COOLDOWN_MINUTES=60           # Don't repeat alerts < 1hr
YGGDRASIL_SAMPLING_STRATEGY=comprehensive     # "random" or "comprehensive"
```

### Worker
```
YGGDRASIL_WORKER_ENABLED=true
YGGDRASIL_WORKER_INTERVAL_SECONDS=3600        # Run every hour
YGGDRASIL_WORKER_LOOKBACK_MINUTES=120         # Look back 2 hours
```

## API Endpoints

All endpoints are authenticated (require valid JWT token).

### GET /api/observability/overview
High-level metrics summary:
```json
{
  "total_requests": 1000,
  "llm_requests": 800,
  "cache_hits": 200,
  "cache_hit_rate": 0.2,
  "total_cost_usd": 12.50,
  "quality_metrics": {
    "avg_quality_score": 8.2,
    "evaluations_count": 160,
    "hallucination_rate": 0.05
  }
}
```

### GET /api/observability/quality
Quality metrics over time:
```json
{
  "snapshots": [
    {
      "window_start": "2024-01-01T00:00:00",
      "avg_overall_score": 8.2,
      "hallucination_rate": 0.05,
      "quality_change_percent": -2.1
    }
  ]
}
```

### GET /api/observability/cost
Cost metrics over time:
```json
{
  "snapshots": [
    {
      "window_start": "2024-01-01T00:00:00",
      "llm_total_cost_usd": 12.50,
      "total_tokens": 50000,
      "cache_hit_count": 50
    }
  ]
}
```

### GET /api/observability/interactions
Paginated interactions with filters:
```json
{
  "page": 1,
  "total": 1000,
  "interactions": [
    {
      "model": "gpt-4o",
      "input_tokens": 100,
      "output_tokens": 50,
      "total_cost_usd": 0.0125,
      "cache_hit": false
    }
  ]
}
```

### GET /api/observability/evaluations
Paginated evaluation results:
```json
{
  "page": 1,
  "total": 160,
  "evaluations": [
    {
      "overall_score": 8,
      "correctness_score": 8,
      "relevance_score": 8,
      "completeness_score": 8,
      "helpfulness_score": 8,
      "hallucination_detected": false
    }
  ]
}
```

### GET /api/observability/alerts
Alerts with optional filtering:
```json
{
  "alerts": [
    {
      "alert_type": "quality",
      "alert_severity": "warning",
      "title": "Quality Degradation Detected",
      "status": "active"
    }
  ]
}
```

### POST /api/observability/alerts/{id}/resolve
Acknowledge/resolve an alert.

## Telemetry Flow

### Normal LLM Request
1. User sends message to `/chat` endpoint
2. Message saved to conversations table
3. LLM call made via Azure OpenAI
4. Response streamed back to user
5. **Telemetry recorded asynchronously**:
   - LLMInteraction created with tokens, cost, latency
   - Cost calculated from ModelPricing config
6. Response saved to messages table

### Cache Hit
1. User sends message to `/chat` endpoint
2. Semantic cache checked
3. **Cache hit - response retrieved from Redis**
4. **Telemetry recorded asynchronously**:
   - LLMInteraction created with cache_hit=true
   - No LLM token usage
   - No LLM cost (zero tokens)
5. Response returned to user

### Hourly Evaluation Cycle
1. Sampling: Select unevaluated interactions
   - Filter by: success status, recent age, diverse models/skills
   - Apply sampling rate (e.g., 20%)
   - Limit to max evaluations per hour
2. Evaluation: Run LLM judge on each sampled interaction
   - Call judge model with evaluation prompt
   - Parse structured JSON response
   - Calculate judge token usage and cost
3. Aggregation: Compute snapshots
   - Quality snapshot: avg scores, baselines, trends
   - Cost snapshot: tokens, costs, cache savings
4. Alerting: Check conditions
   - Quality degradation vs. baseline
   - Cost spikes vs. baseline
   - Absolute quality threshold
5. Write to database

## Judge Evaluation Criteria

The judge evaluates responses on these dimensions (0-10 scale):

1. **Correctness**: Information accuracy
2. **Relevance**: Addresses the question
3. **Completeness**: Covers necessary aspects
4. **Helpfulness**: Useful to the user
5. **Hallucination**: Absence of fabricated info

**Overall Score** = 0.3×correctness + 0.3×relevance + 0.2×completeness + 0.2×helpfulness - (2 if hallucination)

## Performance Considerations

### Token Estimation
When actual token usage is unavailable (e.g., cache hits), token counts are estimated:
- Input tokens ≈ text length / 4 (conservative)
- Output tokens ≈ response length / 4

These estimates are marked clearly in telemetry.

### Database Indexes
Key indexes for performance:
- `llm_interactions.user_id, created_at` - User's interactions
- `llm_interactions.model, created_at` - By model
- `llm_interactions.skill, created_at` - By skill
- `llm_evaluations.evaluated_at` - Evaluation timeline
- `quality_snapshots.window_start` - Quality history
- `cost_snapshots.window_start` - Cost history

### Pagination
API endpoints use pagination to prevent memory issues:
- Default page size: 20
- Maximum page size: 1000
- Support query filters to reduce result sets

## Troubleshooting

### No evaluations running
1. Check `YGGDRASIL_EVALUATION_ENABLED=true`
2. Check `YGGDRASIL_WORKER_ENABLED=true`
3. Check logs for worker errors
4. Verify interactions exist in the database
5. Check sample rate and max evaluations settings

### High evaluation latency
1. Judge model may be slow - check `YGGDRASIL_JUDGE_MODEL`
2. Azure/OpenAI API latency
3. Check network connectivity
4. Consider reducing `YGGDRASIL_MAX_EVALUATIONS_PER_HOUR`

### No quality/cost snapshots
1. Verify evaluations are running
2. Ensure interactions exist for the time window
3. Check database for orphaned data
4. Run monitoring service manually for debugging

### Missing or incorrect costs
1. Verify `ModelPricing` table is populated
2. Check that provider/model name matches configuration
3. Verify pricing is marked as `is_active=true`
4. Check for pricing date range issues

### Alerts not triggering
1. Check `YGGDRASIL_ENABLE_ALERTS=true`
2. Verify minimum evaluation count is met
3. Check thresholds against actual metrics
4. Look for alert cooldown suppression

## Local Development

### Setup
```bash
cd backend
python -m app.db.init_db  # Initialize database and seed pricing
```

### Run tests
```bash
pytest tests/test_observability.py -v
```

### Manual evaluation cycle
```python
# In Python REPL
import asyncio
from app.services.evaluation_worker import EvaluationWorker

stats = asyncio.run(EvaluationWorker.run_evaluation_cycle())
print(stats)
```

### Check metrics
```bash
curl -H "Authorization: Bearer YOUR_TOKEN" \
  http://localhost:8000/api/observability/overview
```

## Deployment

### Docker
The existing Docker Compose setup includes database and Redis. Backend automatically:
1. Creates tables on startup
2. Seeds pricing data on startup
3. Starts evaluation worker on startup

### Environment Variables
Copy `.env.observability.example` to `.env` and customize:
```bash
cp backend/.env.observability.example backend/.env
# Edit .env with your settings
```

### Database Migrations
No Alembic/migration tools used. Tables created automatically via SQLAlchemy.

If you need to modify schema:
1. Update model in `app/models/observability.py`
2. Delete old database or manually drop tables
3. Restart backend (tables recreated)

## Future Enhancements

1. **Notification integration**: Email, Slack, Discord alerts
2. **Custom evaluation criteria**: Allow teams to define their own rubric
3. **Advanced anomaly detection**: ML-based anomaly scoring
4. **Cost prediction**: Forecast future costs
5. **Disaggregated metrics**: Per-user, per-conversation trends
6. **Dashboard UI**: React components for admin dashboard
7. **Webhook alerts**: Custom integrations
8. **Evaluation history**: Track evaluation changes over time
9. **A/B testing support**: Compare model performance
10. **SLA tracking**: Monitor against SLAs
