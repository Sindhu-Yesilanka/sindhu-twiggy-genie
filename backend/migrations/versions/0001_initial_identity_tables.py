"""initial identity tables"""
from alembic import op
import sqlalchemy as sa


revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('users',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('account_type', sa.String(length=16), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=True),
        sa.Column('password_hash', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("(account_type = 'regular' AND email IS NOT NULL AND btrim(email) <> '' AND email = lower(btrim(email)) AND password_hash IS NOT NULL AND btrim(password_hash) <> '') OR (account_type = 'eval' AND email IS NULL AND password_hash IS NULL)", name='ck_users_credentials'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email')
    )
    op.create_table('auth_tokens',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('token_hash', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('expires_at > created_at', name='ck_tokens_expiry'),
        sa.CheckConstraint('octet_length(token_hash) = 32', name='ck_tokens_digest'),
        sa.CheckConstraint('revoked_at IS NULL OR revoked_at >= created_at', name='ck_tokens_revocation'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash')
    )
    op.create_index(op.f('ix_auth_tokens_user_id'), 'auth_tokens', ['user_id'], unique=False)
    op.create_table('profiles',
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('city', sa.String(length=64), nullable=False),
        sa.Column('address', sa.Text(), nullable=True),
        sa.Column('diet', sa.String(length=16), nullable=False),
        sa.Column('allergens', sa.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column('budget', sa.Integer(), server_default=sa.text('500'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("address IS NULL OR btrim(address) <> ''", name='ck_profiles_address'),
        sa.CheckConstraint("btrim(city) <> '' AND city = btrim(city)", name='ck_profiles_city'),
        sa.CheckConstraint("coalesce(array_ndims(allergens), 1) = 1 AND allergens <@ ARRAY['dairy','gluten','soy','peanut','tree_nut','egg','shellfish']::text[]", name='ck_profiles_allergens'),
        sa.CheckConstraint("diet IN ('veg','jain','eggetarian','nonveg')", name='ck_profiles_diet'),
        sa.CheckConstraint('budget >= 0', name='ck_profiles_budget'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id')
    )


def downgrade() -> None:
    # Hold the locks through DROP so no writer can race the emptiness check.
    connection = op.get_bind()
    connection.exec_driver_sql(
        "LOCK TABLE users, profiles, auth_tokens IN ACCESS EXCLUSIVE MODE NOWAIT"
    )
    if connection.exec_driver_sql(
        "SELECT EXISTS (SELECT FROM users) OR EXISTS (SELECT FROM profiles) "
        "OR EXISTS (SELECT FROM auth_tokens)"
    ).scalar_one():
        raise RuntimeError("Refusing to drop populated identity tables")

    op.drop_table('profiles')
    op.drop_index(op.f('ix_auth_tokens_user_id'), table_name='auth_tokens')
    op.drop_table('auth_tokens')
    op.drop_table('users')
