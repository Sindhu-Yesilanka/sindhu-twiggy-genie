"""One persistent cart per owner and one restaurant per cart."""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "carts",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("restaurant_id", sa.String(4)),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default=sa.text("0")),
        sa.Column("max_total", sa.BigInteger()),
        sa.Column("requested_diet", sa.String(16)),
        sa.Column("extra_allergens", sa.ARRAY(sa.Text()), nullable=False, server_default=sa.text("'{}'::text[]")),
        sa.UniqueConstraint("user_id", "restaurant_id"),
        sa.CheckConstraint("version >= 0", name="ck_cart_version"),
        sa.CheckConstraint("max_total >= 0", name="ck_cart_limit"),
        sa.CheckConstraint("requested_diet IN ('veg','jain','eggetarian','nonveg')", name="ck_cart_diet"),
    )
    op.create_table(
        "cart_items",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("dish_id", sa.String(5), primary_key=True),
        sa.Column("restaurant_id", sa.String(4), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["user_id", "restaurant_id"], ["carts.user_id", "carts.restaurant_id"],
                                ondelete="CASCADE"),
        sa.CheckConstraint("quantity > 0", name="ck_cart_quantity"),
    )


def downgrade():
    connection = op.get_bind()
    connection.exec_driver_sql("LOCK TABLE carts, cart_items IN ACCESS EXCLUSIVE MODE NOWAIT")
    if connection.exec_driver_sql("SELECT EXISTS (SELECT FROM carts)").scalar_one():
        raise RuntimeError("Refusing to drop populated carts")
    op.drop_table("cart_items")
    op.drop_table("carts")
