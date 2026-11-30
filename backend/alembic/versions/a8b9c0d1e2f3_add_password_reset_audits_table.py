"""add password_reset_audits table

Revision ID: a8b9c0d1e2f3
Revises: f6a7b8c9d0e1
Create Date: 2026-11-30 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a8b9c0d1e2f3'
down_revision: Union[str, None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'password_reset_audits',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('target_user_id', sa.Integer(), nullable=False),
        sa.Column('admin_user_id', sa.Integer(), nullable=True),
        sa.Column('mode', sa.String(length=32), nullable=False),
        sa.Column('must_change_password', sa.Boolean(), nullable=False),
        sa.Column('reason', sa.String(length=255), nullable=True),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('CURRENT_TIMESTAMP'),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(['admin_user_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['target_user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_password_reset_audits_id'),
        'password_reset_audits',
        ['id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_password_reset_audits_target_user_id'),
        'password_reset_audits',
        ['target_user_id'],
        unique=False,
    )
    op.create_index(
        op.f('ix_password_reset_audits_admin_user_id'),
        'password_reset_audits',
        ['admin_user_id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f('ix_password_reset_audits_admin_user_id'),
        table_name='password_reset_audits',
    )
    op.drop_index(
        op.f('ix_password_reset_audits_target_user_id'),
        table_name='password_reset_audits',
    )
    op.drop_index(
        op.f('ix_password_reset_audits_id'),
        table_name='password_reset_audits',
    )
    op.drop_table('password_reset_audits')
