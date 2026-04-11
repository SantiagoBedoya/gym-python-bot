"""add report to workout_sessions

Revision ID: b3e7f9a12c45
Revises: 1ff4f76486ad
Create Date: 2026-04-11 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b3e7f9a12c45'
down_revision: Union[str, None] = '1ff4f76486ad'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('workout_sessions', sa.Column('report', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('workout_sessions', 'report')
