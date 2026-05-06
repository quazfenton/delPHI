"""Initial schema - posts, profiles, interactions, rss_feeds, checkpoints

Revision ID: 001_initial_schema
Revises: 
Create Date: 2026-03-05

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001_initial_schema'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Posts table
    op.create_table('posts',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('source_id', sa.String(), nullable=True),
        sa.Column('author', sa.String(), nullable=True),
        sa.Column('content', sa.Text(), nullable=True),
        sa.Column('title', sa.String(), nullable=True),
        sa.Column('url', sa.String(), nullable=True),
        sa.Column('timestamp', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=True),
        sa.Column('metrics', sa.Text(), nullable=True),  # JSON
        sa.Column('tags', sa.Text(), nullable=True),     # JSON
        sa.Column('raw_data', sa.Text(), nullable=True), # JSON
        sa.Column('content_hash', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source', 'source_id', name='uq_posts_source_source_id')
    )

    # Profiles table
    op.create_table('profiles',
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('display_name', sa.String(), nullable=True),
        sa.Column('bio', sa.Text(), nullable=True),
        sa.Column('followers_count', sa.Integer(), nullable=True),
        sa.Column('following_count', sa.Integer(), nullable=True),
        sa.Column('posts_count', sa.Integer(), nullable=True),
        sa.Column('verified', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('last_updated', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=True),
        sa.Column('profile_data', sa.Text(), nullable=True),  # JSON
        sa.PrimaryKeyConstraint('username', 'source', name='pk_profiles_username_source')
    )

    # Profile snapshots for tracking changes
    op.create_table('profile_snapshots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('username', sa.String(), nullable=False),
        sa.Column('source', sa.String(), nullable=False),
        sa.Column('snapshot_time', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=True),
        sa.Column('followers_count', sa.Integer(), nullable=True),
        sa.Column('following_count', sa.Integer(), nullable=True),
        sa.Column('posts_count', sa.Integer(), nullable=True),
        sa.Column('bio_hash', sa.String(), nullable=True),
        sa.Column('changes', sa.Text(), nullable=True),  # JSON of detected changes
        sa.ForeignKeyConstraint(['username', 'source'], ['profiles.username', 'profiles.source'], name='fk_profile_snapshots_username'),
        sa.PrimaryKeyConstraint('id')
    )

    # Interactions table for graph data
    op.create_table('interactions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('source_user', sa.String(), nullable=False),
        sa.Column('target_user', sa.String(), nullable=True),
        sa.Column('post_id', sa.String(), nullable=True),
        sa.Column('interaction_type', sa.String(), nullable=False),  # reply, retweet, mention, like
        sa.Column('timestamp', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=True),
        sa.Column('metadata', sa.Text(), nullable=True),  # JSON
        sa.PrimaryKeyConstraint('id')
    )

    # RSS feeds tracking
    op.create_table('rss_feeds',
        sa.Column('url', sa.String(), nullable=False),
        sa.Column('title', sa.String(), nullable=True),
        sa.Column('last_fetch', sa.DateTime(), nullable=True),
        sa.Column('enabled', sa.Boolean(), server_default=sa.text('1'), nullable=True),
        sa.Column('fetch_interval', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('url')
    )

    # Checkpoints for tracking fetch state
    op.create_table('checkpoints',
        sa.Column('account', sa.String(), nullable=False),
        sa.Column('last_fetch', sa.DateTime(), nullable=True),
        sa.Column('posts', sa.Text(), nullable=True),  # JSON
        sa.PrimaryKeyConstraint('account')
    )

    # Media table
    op.create_table('media',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('url', sa.String(), nullable=True),
        sa.Column('path', sa.String(), nullable=True),
        sa.Column('timestamp', sa.DateTime(), nullable=True),
        sa.Column('type', sa.String(), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )

    # Create indexes for better query performance
    op.create_index('ix_posts_author', 'posts', ['author'])
    op.create_index('ix_posts_source', 'posts', ['source'])
    op.create_index('ix_posts_timestamp', 'posts', ['timestamp'])
    op.create_index('ix_profiles_source', 'profiles', ['source'])
    op.create_index('ix_interactions_source_user', 'interactions', ['source_user'])
    op.create_index('ix_interactions_target_user', 'interactions', ['target_user'])


def downgrade() -> None:
    # Drop indexes
    op.drop_index('ix_interactions_target_user', table_name='interactions')
    op.drop_index('ix_interactions_source_user', table_name='interactions')
    op.drop_index('ix_profiles_source', table_name='profiles')
    op.drop_index('ix_posts_timestamp', table_name='posts')
    op.drop_index('ix_posts_source', table_name='posts')
    op.drop_index('ix_posts_author', table_name='posts')

    # Drop tables in reverse order
    op.drop_table('media')
    op.drop_table('checkpoints')
    op.drop_table('rss_feeds')
    op.drop_table('interactions')
    op.drop_table('profile_snapshots')
    op.drop_table('profiles')
    op.drop_table('posts')
