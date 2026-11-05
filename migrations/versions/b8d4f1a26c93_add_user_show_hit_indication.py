"""add user show hit indication preference

Revision ID: b8d4f1a26c93
Revises: a1c9e7d30b58
Create Date: 2026-11-04 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b8d4f1a26c93'
down_revision = 'a1c9e7d30b58'
branch_labels = None
depends_on = None


def upgrade():
    # server_default backfills existing rows; dropped after so the model default governs new rows.
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('show_hit_indication', sa.Boolean(), nullable=False, server_default=sa.false()))

    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.alter_column('show_hit_indication', server_default=None)


def downgrade():
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('show_hit_indication')
