import json
import logging
import os
import pathlib
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import requests
import sqlalchemy as sa
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from flask import Flask, jsonify, render_template, request
from flask_migrate import Migrate
from flask_socketio import SocketIO, emit

from agent import build_registry
from config import (
    PROVIDERS as BUILTIN_PROVIDERS,
    PROVIDER_PRESETS,
    DEFAULT_PROVIDER,
    MAX_STEPS,
    SYSTEM_PROMPT,
    LM_HOST,
    MODEL_NAME,
)
from harness.context import Session
from harness.model_client import ModelClient
from harness.runtime import run
from harness.trace import Trace
from model import VISIBLE_ROLES, Conversation, Message, db

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _app_dir():
    try:
        argv0 = sys.argv[0]
        if argv0 and os.path.basename(argv0).lower() not in ("", "-c"):
            return os.path.dirname(os.path.abspath(argv0))
    except Exception:
        pass
    return BASE_DIR


INSTANCE_DIR = os.path.join(_app_dir(), "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

MIGRATIONS_DIR = os.path.join(BASE_DIR, "migrations")

USER_PROVIDERS_FILE = pathlib.Path(INSTANCE_DIR) / "providers.json"


def _clean_provider(item):
    pid = str(item.get("id") or "").strip()
    name = str(item.get("name") or "").strip()
    host = str(item.get("host") or "").strip()
    if not pid or not name or not host:
        return None
    return {
        "id": pid,
        "name": name,
        "host": host,
        "api_key": str(item.get("api_key") or ""),
        "default_model": item.get("default_model") or None,
        "manual_models": [
            str(m).strip() for m in (item.get("manual_models") or []) if str(m).strip()
        ],
    }


def _load_storage():
    try:
        data = json.loads(USER_PROVIDERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], [], {}
    if isinstance(data, list):
        items, removed, overrides = data, [], {}
    elif isinstance(data, dict):
        items = data.get("providers") or []
        removed = [str(x) for x in (data.get("removed") or [])]
        overrides = data.get("overrides") or {}
    else:
        return [], [], {}

    providers = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        p = _clean_provider(item)
        if p:
            p["builtin"] = False
            providers.append(p)

    clean_overrides = {}
    for pid, ov in (overrides or {}).items():
        if not isinstance(ov, dict):
            continue
        p = _clean_provider({**ov, "id": pid})
        if p:
            clean_overrides[p["id"]] = p
    return providers, removed, clean_overrides


def _save_storage(providers, removed, overrides):
    USER_PROVIDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "providers": [{k: v for k, v in p.items() if k != "builtin"} for p in providers],
        "removed": list(removed),
        "overrides": overrides,
    }
    USER_PROVIDERS_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


_user_providers, _removed_ids, _overrides = _load_storage()

PROVIDERS = []
for _p in BUILTIN_PROVIDERS:
    if _p["id"] in _removed_ids:
        continue
    _merged = {**_p, "builtin": True}
    if _p["id"] in _overrides:
        _merged.update(_overrides[_p["id"]])
        _merged["id"] = _p["id"]
        _merged["builtin"] = True
    PROVIDERS.append(_merged)
PROVIDERS += _user_providers

app = Flask(__name__, instance_path=INSTANCE_DIR)
socketio = SocketIO(app)

active_tasks = {}


def abort_response(resp):
    raw = getattr(resp, "raw", None)
    if raw is not None:
        try:
            raw.shutdown()
        except Exception:
            pass
    try:
        resp.close()
    except Exception:
        pass


app.config["TEMPLATES_AUTO_RELOAD"] = True
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 0
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(
    INSTANCE_DIR, "chat.db"
).replace("\\", "/")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)
migrate = Migrate(app, db, directory=MIGRATIONS_DIR, render_as_batch=True)


def _alembic_config():
    config = AlembicConfig(os.path.join(MIGRATIONS_DIR, "alembic.ini"))
    config.set_main_option("script_location", MIGRATIONS_DIR)
    url = db.engine.url.render_as_string(hide_password=False).replace("%", "%%")
    config.set_main_option("sqlalchemy.url", url)
    return config


def _ensure_schema():
    with app.app_context():
        if os.path.isdir(MIGRATIONS_DIR):
            try:
                inspector = sa.inspect(db.engine)
                config = _alembic_config()
                if inspector.has_table("conversation") and not inspector.has_table(
                    "alembic_version"
                ):
                    alembic_command.stamp(config, "head")
                else:
                    alembic_command.upgrade(config, "head")
            except Exception:
                logger.error("数据库迁移失败，回退到 create_all", exc_info=True)
                db.create_all()
        else:
            logger.warning("未找到迁移目录 %s，改用 create_all 建表", MIGRATIONS_DIR)
            db.create_all()

        try:
            with db.engine.connect() as conn:
                conn.execute(sa.text("PRAGMA optimize")).fetchall()
                conn.commit()
        except Exception:
            logger.warning("PRAGMA optimize 执行失败", exc_info=True)


_ensure_schema()


@app.route("/")
def index():
    return render_template("index.html")


@socketio.on("send_message")
def handle_message(data):
    data = data if isinstance(data, dict) else {}
    sid = request.sid
    text = str(data.get("text") or "").strip()
    if not text:
        logger.warning("收到空消息，已忽略 (sid=%s)", sid)
        emit("error", {"message": "消息内容不能为空"}, to=sid)
        return

    provider_id = data.get("provider") or DEFAULT_PROVIDER
    provider = next((p for p in PROVIDERS if p["id"] == provider_id), None)
    if provider is None:
        emit("error", {"message": f"未知的模型提供商 {provider_id}"}, to=sid)
        return

    model = data.get("model") or provider.get("default_model")
    if not model:
        emit("error", {"message": f"未指定模型，且 {provider_id} 没有默认模型"}, to=sid)
        return
    
    conversation_id = data.get("conversation_id")
    conversation = (
        db.session.get(Conversation, conversation_id) if conversation_id else None
    )
    if not conversation:
        conversation = Conversation(title="新对话")
        try:
            db.session.add(conversation)
            db.session.commit()
        except Exception as e:
            logger.error(f"创建对话失败：{e}")
            db.session.rollback()
            emit("error", {"message": "创建对话失败，请重试"}, to=sid)
            return

    if conversation.title == "新对话":
        conversation.title = text.strip().replace("\n", " ")[:20] or "新对话"

    message = Message(conversation_id=conversation.id, role="user", content=text)
    try:
        db.session.add(message)
        db.session.commit()
    except Exception as e:
        logger.error(f"保存消息失败：{e}")
        db.session.rollback()
        emit("error", {"message": "保存消息失败，请重试"}, to=sid)
        return

    conversation_id = conversation.id

    emit(
        "receive_message",
        {"user": "用户", "text": text, "conversation_id": conversation_id},
        to=sid,
    )
    emit("ai_thinking", {"conversation_id": conversation_id}, to=sid)
    socketio.emit("conversation_updated", {"id": conversation_id}, to=sid)

    task = {"aborted": False, "response": None}
    active_tasks[sid] = task

    def process_agent_response():
        logger.info("开始处理 AI 响应 (conversation_id=%s)", conversation_id)
        try:
            with app.app_context():
                history = (
                    Message.query.filter(
                        Message.conversation_id == conversation_id,
                        Message.role.in_(VISIBLE_ROLES),
                    )
                    .order_by(Message.created_at, Message.id)
                    .all()
                )
                session = Session(SYSTEM_PROMPT)
                for msg in history:
                    session.add({"role": msg.role, "content": msg.content})
            logger.info("历史加载完成，共 %d 条", len(session.messages))

            trace = Trace()
            client = ModelClient(provider["host"], model, temperature=0.7, api_key=provider.get("api_key"))

            def register_response(resp):
                task["response"] = resp
                if task["aborted"]:
                    abort_response(resp)

            def notify_tool(name, step_index):
                socketio.emit(
                    "tool_running",
                    {
                        "name": name,
                        "step": step_index + 1,
                        "max_steps": MAX_STEPS,
                        "conversation_id": conversation_id,
                    },
                    to=sid,
                )

            try:
                for chunk in run(
                    session,
                    client,
                    build_registry(with_input=True),
                    MAX_STEPS,
                    trace,
                    should_abort=lambda: task["aborted"],
                    on_response=register_response,
                    on_tool=notify_tool,
                ):
                    socketio.emit(
                        "receive_message_chunk",
                        {
                            "user": "AI助手",
                            "text": chunk,
                            "conversation_id": conversation_id,
                        },
                        to=sid,
                    )
            except Exception:
                if not task["aborted"]:
                    raise
                logger.info("生成已被用户中止 (sid=%s)", sid)

            logger.info("AI 回复结束，共 %d 字符", len(trace.final))
            if task["aborted"]:
                notice = "\n\n用户已停止本次输出"
                socketio.emit(
                    "receive_message_chunk",
                    {
                        "user": "AI助手",
                        "text": notice,
                        "conversation_id": conversation_id,
                    },
                    to=sid,
                )
                trace.final = (trace.final.strip() + notice).strip()
            elif not trace.final.strip():
                notice = "⚠️ 模型没有返回任何文本（可能仍在加载模型，或返回了空内容）"
                socketio.emit(
                    "receive_message_chunk",
                    {
                        "user": "AI助手",
                        "text": notice,
                        "conversation_id": conversation_id,
                    },
                    to=sid,
                )
                trace.final = notice

            if trace.final.strip():
                with app.app_context():
                    db.session.add(
                        Message(
                            conversation_id=conversation_id,
                            role="assistant",
                            content=trace.final,
                        )
                    )
                    db.session.commit()
        except Exception as e:
            if not task["aborted"]:
                error_msg = f"⚠️ 流式输出处理出错：{e}"
                socketio.emit("error", {"message": error_msg}, to=sid)
                logger.exception("流式响应异常")
        finally:
            task["response"] = None
            if active_tasks.get(sid) is task:
                active_tasks.pop(sid, None)
            socketio.emit("ai_done", to=sid)
            logger.info("已发送 ai_done (sid=%s)", sid)

    socketio.start_background_task(process_agent_response)


@socketio.on("stop_generation")
def handle_stop_generation(data):
    """终止当前连接正在进行的生成。"""
    sid = request.sid
    task = active_tasks.get(sid)
    if not task:
        return
    task["aborted"] = True
    resp = task.get("response")
    if resp is not None:
        abort_response(resp)
    logger.info("收到终止生成请求 (sid=%s)", sid)


@app.route("/favicon.ico")
def favicon():
    return "", 204

@app.route("/api/provider-presets")
def get_provider_presets():
    return jsonify({"presets": PROVIDER_PRESETS})


@app.route("/api/provider-models", methods=["POST"])
def fetch_provider_models():
    data = request.get_json(silent=True) or {}
    host = str(data.get("host") or "").strip()
    api_key = str(data.get("api_key") or "").strip()
    if not host:
        return jsonify({"models": []})
    try:
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        resp = requests.get(f"{host.rstrip('/')}/v1/models", headers=headers, timeout=6)
        resp.raise_for_status()
        models = [m["id"] for m in resp.json().get("data", []) if m.get("id")]
    except Exception as e:
        logger.warning("获取模型列表失败（%s）：%s", host, e)
        models = []
    return jsonify({"models": models})


@app.route("/api/providers")
def get_providers():
    def fetch(p):
        models = []
        try:
            headers = {"Authorization": f"Bearer {p['api_key']}"} if p.get("api_key") else {}
            resp = requests.get(f"{p['host'].rstrip('/')}/v1/models",
                                headers=headers, timeout=3)
            resp.raise_for_status()
            models = [m["id"] for m in resp.json().get("data", []) if m.get("id")]
        except Exception as e:
            logger.warning("获取 %s 模型列表失败：%s", p["id"], e)
        dm = p.get("default_model")
        if dm and dm not in models:
            models.insert(0, dm)
        for m in p.get("manual_models") or []:
            if m and m not in models:
                models.append(m)
        return {
            "id": p["id"],
            "name": p["name"],
            "models": models,
            "default": dm or (models[0] if models else None),
        }

    with ThreadPoolExecutor(max_workers=max(1, len(PROVIDERS))) as pool:
        result = list(pool.map(fetch, PROVIDERS))
    return jsonify({"providers": result, "default_provider": DEFAULT_PROVIDER})


@app.route("/api/providers", methods=["POST"])
def add_provider():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    host = str(data.get("host") or "").strip()
    api_key = str(data.get("api_key") or "").strip()
    default_model = str(data.get("default_model") or "").strip() or None
    manual_models = [
        str(m).strip() for m in (data.get("manual_models") or []) if str(m).strip()
    ]

    if not name:
        return jsonify({"error": "名称不能为空"}), 400
    if not host:
        return jsonify({"error": "API 地址不能为空"}), 400
    if not host.startswith(("http://", "https://")):
        return jsonify({"error": "API 地址必须以 http:// 或 https:// 开头"}), 400

    base_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-").lower() or "provider"
    pid, n = base_id, 1
    existing = {p["id"] for p in PROVIDERS}
    while pid in existing:
        n += 1
        pid = f"{base_id}-{n}"

    provider = {
        "id": pid,
        "name": name,
        "host": host,
        "api_key": api_key,
        "default_model": default_model,
        "manual_models": manual_models,
        "builtin": False,
    }
    user_providers, removed, overrides = _load_storage()
    user_providers.append({k: v for k, v in provider.items() if k != "builtin"})
    _save_storage(user_providers, removed, overrides)
    PROVIDERS.append(provider)

    logger.info("已添加服务商 %s (%s) -> %s", pid, name, host)
    return jsonify({"provider": {
        "id": pid,
        "name": name,
        "models": [],
        "default": default_model,
    }}), 201


@app.route("/api/providers/<provider_id>")
def get_provider(provider_id):
    target = next((p for p in PROVIDERS if p["id"] == provider_id), None)
    if target is None:
        return jsonify({"error": "服务商不存在"}), 404
    return jsonify({"provider": {
        "id": target["id"],
        "name": target["name"],
        "host": target["host"],
        "api_key": target.get("api_key", ""),
        "default_model": target.get("default_model"),
        "manual_models": target.get("manual_models") or [],
        "builtin": bool(target.get("builtin")),
    }})


@app.route("/api/providers/<provider_id>", methods=["PUT"])
def update_provider(provider_id):
    target = next((p for p in PROVIDERS if p["id"] == provider_id), None)
    if target is None:
        return jsonify({"error": "服务商不存在"}), 404

    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    host = str(data.get("host") or "").strip()
    api_key = str(data.get("api_key") or "").strip()
    default_model = str(data.get("default_model") or "").strip() or None
    manual_models = [
        str(m).strip() for m in (data.get("manual_models") or []) if str(m).strip()
    ]

    if not name:
        return jsonify({"error": "名称不能为空"}), 400
    if not host:
        return jsonify({"error": "API 地址不能为空"}), 400
    if not host.startswith(("http://", "https://")):
        return jsonify({"error": "API 地址必须以 http:// 或 https:// 开头"}), 400

    new_vals = {
        "name": name,
        "host": host,
        "api_key": api_key,
        "default_model": default_model,
        "manual_models": manual_models,
    }

    user_providers, removed, overrides = _load_storage()
    if target.get("builtin"):
        overrides[provider_id] = new_vals
    else:
        for i, p in enumerate(user_providers):
            if p["id"] == provider_id:
                user_providers[i] = {**p, **new_vals}
                break
    _save_storage(user_providers, removed, overrides)

    for p in PROVIDERS:
        if p["id"] == provider_id:
            p.update(new_vals)

    logger.info("已修改服务商 %s -> %s", provider_id, host)
    return jsonify({"ok": True, "id": provider_id})


@app.route("/api/providers/<provider_id>", methods=["DELETE"])
def delete_provider(provider_id):
    target = next((p for p in PROVIDERS if p["id"] == provider_id), None)
    if target is None:
        return jsonify({"error": "服务商不存在"}), 404

    user_providers, removed, overrides = _load_storage()
    if target.get("builtin"):
        if provider_id not in removed:
            removed.append(provider_id)
        overrides.pop(provider_id, None)
    else:
        user_providers = [p for p in user_providers if p["id"] != provider_id]
    _save_storage(user_providers, removed, overrides)

    PROVIDERS[:] = [p for p in PROVIDERS if p["id"] != provider_id]

    logger.info("已删除服务商 %s", provider_id)
    return jsonify({"ok": True, "id": provider_id})

@app.route("/api/models")
def get_models():
    try:
        resp = requests.get(f"{LM_HOST}/v1/models", timeout=3)
        resp.raise_for_status()
        models = [m["id"] for m in resp.json().get("data", []) if m.get("id")]
    except Exception as e:
        logger.warning("获取模型列表失败：%s", e)
        models = []
    if MODEL_NAME and MODEL_NAME not in models:
        models.insert(0, MODEL_NAME)
    
    default = MODEL_NAME or (models[0] if models else None)
    return jsonify({"models": models, "default": default})


@app.route("/api/conversations")
def get_conversations():
    conversations = (
        Conversation.query.order_by(
            Conversation.updated_at.desc(), Conversation.id.desc()
        ).all()
    )
    return jsonify([conv.to_dict() for conv in conversations])


@app.route("/api/conversations", methods=["POST"])
def create_conversation():
    conversation = Conversation(title="新对话")
    try:
        db.session.add(conversation)
        db.session.commit()
    except Exception as e:
        logger.error(f"创建对话失败：{e}")
        return jsonify({"error": "创建对话失败"}), 500
    return jsonify(conversation.to_dict()), 201


@app.route("/api/conversations/<int:conversation_id>/messages")
def get_messages(conversation_id):
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation:
        return jsonify({"error": "对话不存在"}), 404
    messages = (
        Message.query.filter(
            Message.conversation_id == conversation_id,
            Message.role.in_(VISIBLE_ROLES),
        )
        .order_by(Message.created_at, Message.id)
        .all()
    )
    return jsonify([{"id": m.id, "role": m.role, "content": m.content} for m in messages])


@app.route("/api/conversations/<int:conversation_id>", methods=["DELETE"])
def delete_conversation(conversation_id):
    conversation = db.session.get(Conversation, conversation_id)
    if not conversation:
        return jsonify({"error": "对话不存在"}), 404
    try:
        db.session.delete(conversation)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"删除对话失败：{e}")
        return jsonify({"error": "删除对话失败"}), 500
    return jsonify({"ok": True, "id": conversation_id})

@app.errorhandler(404)
def page_not_found(e):
    if request.path.startswith("/api") or request.path.startswith("/static/"):
        return jsonify({"error": "接口不存在"}), 404
    return render_template("index.html"), 404

if __name__ == "__main__":
    socketio.run(app, debug=True, allow_unsafe_werkzeug=True)
