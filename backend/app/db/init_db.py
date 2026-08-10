"""
Database initialization and migration utilities for Yggdrasil AI.

Since the project uses SQLAlchemy's declarative system without Alembic,
this script handles initial schema creation and data seeding.

Usage:
    python -m app.db.init_db

Environment:
    DATABASE_URL: PostgreSQL connection string
"""
import os
from decimal import Decimal
from datetime import datetime
from sqlalchemy import inspect
from app.db.database import engine, SessionLocal
from app.models.base import Base
from app.models import (
    LLMInteraction, ModelPricing, LLMEvaluation, 
    QualitySnapshot, CostSnapshot, Alert
)


def create_tables():
    """Create all tables defined in models."""
    Base.metadata.create_all(bind=engine)
    print("✓ All tables created successfully")


def seed_model_pricing():
    """
    Initialize default model pricing.
    This should be customized based on actual provider pricing.
    Prices as of 2024 (example values).
    """
    db = SessionLocal()
    try:
        # Check if pricing already exists
        existing = db.query(ModelPricing).filter(
            ModelPricing.provider == "azure",
            ModelPricing.is_active == True
        ).first()
        
        if existing:
            print("✓ Model pricing already seeded")
            return
        
        # Azure OpenAI pricing (as of 2024, for example)
        default_pricing = [
            # GPT-4 Turbo
            ModelPricing(
                provider="azure",
                model="gpt-4-turbo",
                input_price_per_1m_tokens=Decimal("10.00"),
                cached_input_price_per_1m_tokens=Decimal("5.00"),
                output_price_per_1m_tokens=Decimal("30.00"),
                is_active=True,
            ),
            # GPT-4o
            ModelPricing(
                provider="azure",
                model="gpt-4o",
                input_price_per_1m_tokens=Decimal("5.00"),
                cached_input_price_per_1m_tokens=Decimal("2.50"),
                output_price_per_1m_tokens=Decimal("15.00"),
                is_active=True,
            ),
            # GPT-5.3 Chat
            ModelPricing(
                provider="azure",
                model="gpt-5.3-chat",
                input_price_per_1m_tokens=Decimal("167.39"),
                cached_input_price_per_1m_tokens=Decimal("16.74"),
                output_price_per_1m_tokens=Decimal("1339.10"),
                is_active=True,
            ),
            # GPT-4
            ModelPricing(
                provider="azure",
                model="gpt-4",
                input_price_per_1m_tokens=Decimal("30.00"),
                cached_input_price_per_1m_tokens=Decimal("15.00"),
                output_price_per_1m_tokens=Decimal("60.00"),
                is_active=True,
            ),
            # GPT-3.5 Turbo
            ModelPricing(
                provider="azure",
                model="gpt-35-turbo",
                input_price_per_1m_tokens=Decimal("0.50"),
                cached_input_price_per_1m_tokens=Decimal("0.25"),
                output_price_per_1m_tokens=Decimal("1.50"),
                is_active=True,
            ),
            # OpenAI endpoint pricing
            ModelPricing(
                provider="openai",
                model="gpt-4-turbo",
                input_price_per_1m_tokens=Decimal("10.00"),
                cached_input_price_per_1m_tokens=Decimal("5.00"),
                output_price_per_1m_tokens=Decimal("30.00"),
                is_active=True,
            ),
            ModelPricing(
                provider="openai",
                model="gpt-4o",
                input_price_per_1m_tokens=Decimal("5.00"),
                cached_input_price_per_1m_tokens=Decimal("2.50"),
                output_price_per_1m_tokens=Decimal("15.00"),
                is_active=True,
            ),
            ModelPricing(
                provider="openai",
                model="gpt-3.5-turbo",
                input_price_per_1m_tokens=Decimal("0.50"),
                cached_input_price_per_1m_tokens=Decimal("0.25"),
                output_price_per_1m_tokens=Decimal("1.50"),
                is_active=True,
            ),
        ]
        
        for pricing in default_pricing:
            db.add(pricing)
        
        db.commit()
        print(f"✓ Seeded {len(default_pricing)} model pricing entries")
        
    finally:
        db.close()


def verify_tables():
    """Verify all expected tables exist in the database."""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    
    expected_tables = {
        "users",
        "conversations",
        "messages",
        "files",
        "llm_interactions",
        "model_pricing",
        "llm_evaluations",
        "quality_snapshots",
        "cost_snapshots",
        "alerts",
    }
    
    missing = expected_tables - existing_tables
    if missing:
        print(f"✗ Missing tables: {missing}")
        return False
    
    print(f"✓ All {len(expected_tables)} expected tables exist")
    return True


def init_db():
    """Initialize the database with all tables and seed data."""
    print("Initializing database...")
    print()
    
    # Create tables
    create_tables()
    
    # Verify tables
    if not verify_tables():
        print("Database initialization failed!")
        return False
    
    # Seed pricing data
    seed_model_pricing()
    
    print()
    print("✓ Database initialization complete!")
    return True


if __name__ == "__main__":
    init_db()
