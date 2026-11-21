"""账号加会话代次字段，用于吊销已签发的token

Revision ID: 80a84b984a46
Revises: d879ea89deba
Create Date: 2026-11-05 23:33:13.438928

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '80a84b984a46'
down_revision: Union[str, Sequence[str], None] = 'd879ea89deba'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """给已有账号补上会话代次，默认 0。

    autogenerate 原本生成的是不带 server_default 的 NOT NULL 列——库里
    已经有账号时会直接失败。线上第一次跑迁移才发现就晚了，所以这里补上
    server_default；字段写入由应用负责，建完表就可以去掉这个默认值，
    但留着也无害。
    """
    with op.batch_alter_table("user", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "session_epoch", sa.Integer(), nullable=False, server_default="0"
            )
        )


def downgrade() -> None:
    """回滚后所有 token 的代次信息失效，等于把大家踢下线一次。"""
    with op.batch_alter_table("user", schema=None) as batch_op:
        batch_op.drop_column("session_epoch")
