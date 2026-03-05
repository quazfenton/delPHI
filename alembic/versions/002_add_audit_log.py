"""Add audit logging table

Revision ID: 002
Revises: 001_initial_schema
Create Date: 2026-03-05

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '002'
down_revision = '001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create audit log table"""
    op.create_table(
        'audit_log',
        sa.Column('event_id', sa.Text(), nullable=False),
        sa.Column('timestamp', sa.DateTime(), nullable=True),
        sa.Column('event_type', sa.Text(), nullable=False),
        sa.Column('user_id', sa.Text(), nullable=True),
        sa.Column('action', sa.Text(), nullable=False),
        sa.Column('resource', sa.Text(), nullable=True),
        sa.Column('resource_id', sa.Text(), nullable=True),
        sa.Column('details', sa.Text(), nullable=True),
        sa.Column('ip_address', sa.Text(), nullable=True),
        sa.Column('user_agent', sa.Text(), nullable=True),
        sa.Column('success', sa.Boolean(), nullable=True),
        sa.PrimaryKeyConstraint('event_id')
    )
    
    # Create indexes for common queries
    op.create_index('idx_audit_event_type', 'audit_log', ['event_type'])
    op.create_index('idx_audit_user_id', 'audit_log', ['user_id'])
    op.create_index('idx_audit_timestamp', 'audit_log', ['timestamp'])
    op.create_index('idx_audit_resource', 'audit_log', ['resource', 'resource_id'])


def downgrade() -> None:
    """Drop audit log table"""
    op.drop_index('idx_audit_resource')
    op.drop_index('idx_audit_timestamp')
    op.drop_index('idx_audit_user_id')
    op.drop_index('idx_audit_event_type')
    op.drop_table('audit_log')
