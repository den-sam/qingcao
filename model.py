import logging
from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

db = SQLAlchemy()

# 需要展示、并作为上下文喂给模型的消息角色。
# tool / system 之类的消息只留在库里，不参与这两件事。
VISIBLE_ROLES = ("user", "assistant")


def _utcnow():
    """返回 naive UTC 时间。

    和现有库中已有行的存储格式保持一致；datetime.utcnow() 在 Python 3.12+
    已弃用，所以改用 now(timezone.utc) 再去掉时区信息。
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


@event.listens_for(Engine, "connect")
def _configure_sqlite(dbapi_connection, connection_record):
    """每个新连接建立后设置 SQLite PRAGMA。

    journal_mode 会持久化到库文件头，但 synchronous / busy_timeout /
    foreign_keys / cache_size / temp_store / mmap_size 都是“每连接”设置。
    Flask-SQLAlchemy 对文件型 SQLite 使用 QueuePool，线程池会不断新建连接，
    所以必须在 connect 事件里设置，只在启动时执行一次对后续连接无效。
    """
    cursor = dbapi_connection.cursor()
    try:
        # WAL：读不阻塞写、写不阻塞读，commit 不再每次都 fsync 整个日志
        mode = cursor.execute("PRAGMA journal_mode").fetchone()[0]
        if str(mode).lower() != "wal":
            cursor.execute("PRAGMA journal_mode=WAL").fetchone()
        # WAL 下 NORMAL 已能保证崩溃时库文件不损坏（最多丢最后一次提交）
        cursor.execute("PRAGMA synchronous=NORMAL")
        # 并发写冲突时等待，而不是立刻抛 "database is locked"
        cursor.execute("PRAGMA busy_timeout=5000")
        # 数据库层面的外键约束，防止出现孤儿消息
        cursor.execute("PRAGMA foreign_keys=ON")
        # 页面缓存 16MB（SQLite 默认 2MB），排序走内存而不是临时文件
        cursor.execute("PRAGMA cache_size=-16384")
        cursor.execute("PRAGMA temp_store=MEMORY")
        # 内存映射读取，减少系统调用
        cursor.execute("PRAGMA mmap_size=134217728")
    except Exception:
        logger.warning("配置 SQLite PRAGMA 失败，沿用默认设置", exc_info=True)
    finally:
        cursor.close()

class Conversation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), default="新对话")  # 侧边栏显示的名称
    created_at = db.Column(db.DateTime, default=_utcnow)
    updated_at = db.Column(db.DateTime, default=_utcnow, onupdate=_utcnow)
    
    # 关联消息
    messages = db.relationship('Message', backref='conversation', lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        """将对话对象转换为字典"""
        return {
            'id': self.id,
            'title': self.title,
            'created_at': self.created_at.isoformat(),
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('conversation.id'), nullable=False)
    role = db.Column(db.String(50))  # 'user', 'assistant', 'system'
    content = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=_utcnow)

    # 覆盖热路径 WHERE conversation_id=? ORDER BY created_at, id：
    # 只有单列索引时过滤走索引、排序还要额外建临时 B-Tree
    __table_args__ = (
        db.Index(
            "ix_message_conversation_created", "conversation_id", "created_at", "id"
        ),
    )


@event.listens_for(Message, "after_insert")
def _touch_conversation(mapper, connection, target):
    """写入消息时同步刷新所属会话的 updated_at。

    Conversation.updated_at 的 onupdate 只在会话行自己被 ORM UPDATE 时触发，
    新增消息不会更新它，所以它并不代表“最后活跃时间”（实测和
    MAX(message.created_at) 完全对不上）。
    这里直接用消息自己的 created_at 更新 conversation 行，和消息插入处于
    同一个事务，保证按 updated_at 排序等价于按最后一条消息排序。
    """
    connection.execute(
        Conversation.__table__.update()
        .where(Conversation.__table__.c.id == target.conversation_id)
        .values(updated_at=target.created_at or _utcnow())
    )