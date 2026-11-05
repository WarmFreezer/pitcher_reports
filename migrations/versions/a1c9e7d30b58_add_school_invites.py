"""add school_invites table

Revision ID: a1c9e7d30b58
Revises: a7d3e5c12f46
Create Date: 2026-11-01 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1c9e7d30b58'
down_revision = 'a7d3e5c12f46'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('school_invites',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('school_id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=120), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['school_id'], ['schools.id']),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email')
    )


def downgrade():
    op.drop_table('school_invites')
