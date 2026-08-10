"""
Tests for observability, monitoring, and evaluation features.
"""
import pytest
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4
from sqlalchemy.orm import Session

# Import services
from app.services.cost_service import CostService, CostCalculationError
from app.services.sampling_service import SamplingService
from app.models.observability import (
    LLMInteraction, ModelPricing, LLMEvaluation,
    QualitySnapshot, CostSnapshot, Alert
)
from app.db.database import SessionLocal, engine
from app.models.base import Base
from app.models.user import User
from app.models.conversation import Conversation


@pytest.fixture(scope="function")
def db():
    """Create a test database session."""
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture
def test_user(db: Session):
    """Create a test user."""
    user = User(
        email=f"test_{uuid4()}@example.com",
        password_hash="test_hash",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@pytest.fixture
def test_conversation(db: Session, test_user: User):
    """Create a test conversation."""
    conv = Conversation(
        user_id=test_user.id,
        title="Test Conversation",
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


@pytest.fixture
def test_pricing(db: Session):
    """Create test pricing."""
    pricing = ModelPricing(
        provider="azure",
        model="gpt-4o",
        input_price_per_1m_tokens=Decimal("5.00"),
        cached_input_price_per_1m_tokens=Decimal("2.50"),
        output_price_per_1m_tokens=Decimal("15.00"),
        is_active=True,
    )
    db.add(pricing)
    db.commit()
    db.refresh(pricing)
    return pricing


class TestCostService:
    """Tests for CostService."""
    
    def test_calculate_input_cost(self):
        """Test input cost calculation."""
        cost = CostService.calculate_input_cost(
            input_tokens=1_000_000,
            pricing_per_1m=Decimal("5.00"),
        )
        assert cost == Decimal("5.00")
    
    def test_calculate_output_cost(self):
        """Test output cost calculation."""
        cost = CostService.calculate_output_cost(
            output_tokens=1_000_000,
            pricing_per_1m=Decimal("15.00"),
        )
        assert cost == Decimal("15.00")
    
    def test_calculate_total_cost(self):
        """Test total cost calculation."""
        total = CostService.calculate_total_cost(
            input_cost=Decimal("5.00"),
            output_cost=Decimal("15.00"),
        )
        assert total == Decimal("20.00")
    
    def test_get_applicable_pricing(self, db: Session, test_pricing: ModelPricing):
        """Test retrieving applicable pricing."""
        pricing = CostService.get_applicable_pricing(
            db,
            provider="azure",
            model="gpt-4o",
        )
        assert pricing is not None
        assert pricing.input_price_per_1m_tokens == Decimal("5.00")
    
    def test_calculate_interaction_cost(self, db: Session, test_pricing: ModelPricing):
        """Test full interaction cost calculation."""
        input_cost, output_cost, total_cost = CostService.calculate_interaction_cost(
            db,
            provider="azure",
            model="gpt-4o",
            input_tokens=500_000,
            output_tokens=500_000,
            cached_input_tokens=0,
        )
        
        assert input_cost == Decimal("2.50")
        assert output_cost == Decimal("7.50")
        assert total_cost == Decimal("10.00")
    
    def test_missing_pricing_raises_error(self, db: Session):
        """Test that missing pricing raises error."""
        with pytest.raises(CostCalculationError):
            CostService.calculate_interaction_cost(
                db,
                provider="unknown",
                model="unknown",
                input_tokens=1000,
                output_tokens=1000,
            )


class TestSamplingService:
    """Tests for SamplingService."""
    
    def test_sample_random(self):
        """Test random sampling."""
        # Create mock interactions
        interactions = [
            type('obj', (object,), {'id': i, 'cache_hit': False})()
            for i in range(100)
        ]
        
        sample = SamplingService.sample_random(interactions, sample_rate=0.2)
        assert 15 <= len(sample) <= 25  # Allow some variance
    
    def test_sample_comprehensive(self):
        """Test comprehensive sampling strategy."""
        # Create mock interactions with different properties
        interactions = []
        for i in range(100):
            obj = type('obj', (object,), {
                'id': i,
                'cache_hit': i % 5 == 0,  # 20% cache hits
                'model': 'gpt-4o' if i % 2 == 0 else 'gpt-35-turbo',
                'skill': 'code_review' if i % 3 == 0 else 'general_chat',
            })()
            interactions.append(obj)
        
        sample = SamplingService.sample_comprehensive(interactions, sample_rate=0.2)
        assert 15 <= len(sample) <= 25  # Allow some variance
        # Should prefer non-cache
        cache_in_sample = sum(1 for i in sample if i.cache_hit)
        non_cache_in_sample = len(sample) - cache_in_sample
        assert non_cache_in_sample >= cache_in_sample


class TestMonitoringService:
    """Tests for MonitoringService - basic structure tests."""
    
    def test_quality_snapshot_with_no_data(self, db: Session):
        """Test quality snapshot creation with no evaluations."""
        from app.services.monitoring_service import MonitoringService
        
        now = datetime.utcnow()
        snapshot = MonitoringService.compute_quality_snapshot(
            db,
            window_start=now - timedelta(hours=1),
            window_end=now,
        )
        
        # Should return None if no data
        assert snapshot is None
    
    def test_cost_snapshot_with_no_data(self, db: Session):
        """Test cost snapshot creation with no interactions."""
        from app.services.monitoring_service import MonitoringService
        
        now = datetime.utcnow()
        snapshot = MonitoringService.compute_cost_snapshot(
            db,
            window_start=now - timedelta(hours=1),
            window_end=now,
        )
        
        # Should return None if no data
        assert snapshot is None


class TestAlertService:
    """Tests for AlertService."""
    
    def test_should_create_alert_no_cooldown(self, db: Session):
        """Test alert creation when no recent alert exists."""
        from app.services.alert_service import AlertService
        
        should_create = AlertService._should_create_alert(
            db,
            alert_type="quality",
            snapshot_id="test-id",
            alert_subtype="quality_degradation",
        )
        
        assert should_create is True
    
    def test_should_create_alert_with_cooldown(self, db: Session):
        """Test alert suppression due to cooldown."""
        from app.services.alert_service import AlertService
        
        # Create an alert
        alert = Alert(
            alert_type="quality",
            alert_severity="warning",
            title="Test Quality Degradation",
            description="Test alert",
            status="active",
        )
        db.add(alert)
        db.commit()
        
        # Should be suppressed
        should_create = AlertService._should_create_alert(
            db,
            alert_type="quality",
            snapshot_id="test-id",
            alert_subtype="quality_degradation",
        )
        
        assert should_create is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
