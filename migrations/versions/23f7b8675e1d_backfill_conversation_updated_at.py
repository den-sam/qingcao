"""backfill conversation.updated_at

Revision ID: 23f7b8675e1d
Revises: 14e64894d66c
Create Date: 2026-11-08 15:25:18.684677

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '23f7b8675e1d'
down_revision = '14e64894d66c'
branch_labels = None
depends_on = None


def upgrade():
    # 历史数据的 updated_at 记录的是“创建/改标题时间”，并不是最后活跃时间。
    # 这里按各对话最后一条消息的时间回填；之后的写入由 model.py 的
    # after_insert 事件持续维护。没有消息的对话保持原值。
    op.execute(
        """
        UPDATE conversation
        SET updated_at = (
            SELECT MAX(created_at) FROM message
            WHERE message.conversation_id = conversation.id
        )
        WHERE EXISTS (
            SELECT 1 FROM message WHERE message.conversation_id = conversation.id
        )
        """
    )


def downgrade():
    # 回填前的值无法还原
    pass
