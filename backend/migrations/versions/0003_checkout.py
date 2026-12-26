"""checkout"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('confirmations',
        sa.Column('digest', sa.LargeBinary(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('binding', sa.LargeBinary(), nullable=False),
        sa.Column('extra_approval', sa.Boolean(), nullable=False),
        sa.Column('issued_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('consumed_at IS NULL OR (consumed_at >= issued_at AND consumed_at < expires_at)', name='ck_confirmation_use'),
        sa.CheckConstraint('expires_at > issued_at', name='ck_confirmation_expiry'),
        sa.CheckConstraint('octet_length(digest) = 32 AND octet_length(binding) = 32', name='ck_confirmation_hash'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('digest')
    )
    op.create_index(op.f('ix_confirmations_user_id'), 'confirmations', ['user_id'], unique=False)
    op.create_table('orders',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('user_id', sa.Uuid(), nullable=False),
        sa.Column('cart_version', sa.BigInteger(), nullable=False),
        sa.Column('restaurant_id', sa.String(length=4), nullable=False),
        sa.Column('profile_snapshot', sa.JSON(), nullable=False),
        sa.Column('total', sa.BigInteger(), nullable=False),
        sa.Column('eta_minutes', sa.Integer(), nullable=False),
        sa.Column('placed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cancelled_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint('cancelled_at IS NULL OR cancelled_at >= placed_at', name='ck_order_cancel'),
        sa.CheckConstraint('total >= 0 AND cart_version > 0 AND eta_minutes >= 0', name='ck_order_values'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'cart_version')
    )
    op.create_table('order_items',
        sa.Column('order_id', sa.Uuid(), nullable=False),
        sa.Column('dish_id', sa.String(length=5), nullable=False),
        sa.Column('name', sa.String(), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price', sa.Integer(), nullable=False),
        sa.CheckConstraint('quantity > 0 AND unit_price >= 0', name='ck_order_line'),
        sa.ForeignKeyConstraint(['order_id'], ['orders.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('order_id', 'dish_id')
    )
    op.execute("""
        CREATE FUNCTION guard_order_snapshot() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_TABLE_NAME = 'orders' THEN
                IF OLD.cancelled_at IS NULL AND NEW.cancelled_at IS NOT NULL
                   AND (to_jsonb(NEW) - 'cancelled_at') = (to_jsonb(OLD) - 'cancelled_at') THEN
                    RETURN NEW;
                END IF;
            END IF;
            RAISE EXCEPTION 'Immutable order snapshot';
        END
        $$""")
    for table in ("orders", "order_items"):
        op.execute(f"CREATE TRIGGER immutable_snapshot BEFORE UPDATE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION guard_order_snapshot()")


def downgrade() -> None:
    conn = op.get_bind()
    conn.exec_driver_sql("LOCK TABLE confirmations, orders, order_items IN ACCESS EXCLUSIVE MODE NOWAIT")
    if conn.exec_driver_sql("SELECT EXISTS (SELECT FROM confirmations) OR EXISTS (SELECT FROM orders)").scalar_one():
        raise RuntimeError("Refusing to drop populated checkout tables")
    op.drop_table('order_items')
    op.drop_table('orders')
    op.execute("DROP FUNCTION guard_order_snapshot()")
    op.drop_index(op.f('ix_confirmations_user_id'), table_name='confirmations')
    op.drop_table('confirmations')

