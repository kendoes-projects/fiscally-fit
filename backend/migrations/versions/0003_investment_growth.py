"""Growth & returns: what each investment account holds, and past contributions typed in or imported

Revision ID: 0003
Revises: 0002
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('asset_class', sa.String(length=12), nullable=True))
        batch_op.add_column(sa.Column('asset_mix', sa.Text(), nullable=True))
    op.create_table('investment_flows',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('amount', sa.Numeric(precision=14, scale=2), nullable=False),
    sa.Column('note', sa.String(length=80), nullable=True),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('investment_flows', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_investment_flows_account_id'), ['account_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('investment_flows', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_investment_flows_account_id'))
    op.drop_table('investment_flows')
    with op.batch_alter_table('accounts', schema=None) as batch_op:
        batch_op.drop_column('asset_mix')
        batch_op.drop_column('asset_class')
