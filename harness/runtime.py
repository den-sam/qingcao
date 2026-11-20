import queue
import threading
from copy import deepcopy

from harness.trace import Trace


class _StreamAborted(Exception):
    """内部信号：用户中止导致流式读取提前结束。"""


def _iter_chunks_with_abort(client, resp, should_abort):
    """带中止检查的分块迭代器。

    在 Windows 上，关闭响应或 shutdown 套接字都无法唤醒阻塞中的 read，
    因此把阻塞读取放到后台线程，主循环通过队列消费并周期检查中止标志，
    保证按下停止按钮后立即停止输出。
    """
    if should_abort is None:
        yield from client.chunks(resp)
        return

    q = queue.Queue(maxsize=4)

    def _reader():
        try:
            for chunk in client.chunks(resp):
                if should_abort():
                    break
                q.put(("chunk", chunk))
        except BaseException as exc:  # 读取异常（含中止时关闭响应引发的异常）
            q.put(("error", exc))
        finally:
            q.put(("done", None))

    threading.Thread(target=_reader, daemon=True).start()

    while True:
        try:
            kind, value = q.get(timeout=0.2)
        except queue.Empty:
            if should_abort():
                raise _StreamAborted()
            continue

        if kind == "chunk":
            yield value
        elif kind == "error":
            if should_abort():
                raise _StreamAborted()
            raise value
        else:  # done
            return


def run(session, client, registry, max_steps=6, trace=None, should_abort=None, on_response=None, on_tool=None):
    
    trace = trace or Trace()
    content = ""
    aborted = False
    completed = False

    for step in range(max_steps):
        if should_abort is not None and should_abort():
            aborted = True
            break

        trace.steps = step + 1
        messages = session.build()
        trace.log("request", step=step, messages=deepcopy(messages))
        resp = client.chat_stream(messages, registry.schema())
        if on_response is not None:
            on_response(resp)

        parts = []
        calls = {}
        try:
            for chunk in _iter_chunks_with_abort(client, resp, should_abort):
                if should_abort is not None and should_abort():
                    aborted = True
                    break

                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}

                text = delta.get("content")
                if text:
                    parts.append(text)
                    yield text

                for tc in delta.get("tool_calls") or []:
                    idx = tc.get("index", 0)
                    call = calls.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                    if tc.get("id"):
                        call["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        call["name"] += fn["name"]
                    if fn.get("arguments"):
                        call["arguments"] += fn["arguments"]
        except Exception:
            # 中止时关闭响应流会让底层读取抛出异常，视为正常结束并保留已产生内容
            if should_abort is None or not should_abort():
                raise
            aborted = True
        finally:
            close = getattr(resp, "close", None)
            if callable(close):
                close()

        content = "".join(parts)
        trace.log("response", step=step, content=content, tool_calls=calls)

        if aborted:
            break

        if not calls:
            trace.final = content
            session.add({"role": "assistant", "content": content})
            completed = True
            break

        session.add(
            {
                "role": "assistant",
                "content": content or None,
                "tool_calls": [
                    {
                        "id": call["id"] or f"call_{idx}",
                        "type": "function",
                        "function": {
                            "name": call["name"],
                            "arguments": call["arguments"] or "{}",
                        },
                    }
                    for idx, call in sorted(calls.items())
                ],
            }
        )

        for idx, call in sorted(calls.items()):
            if on_tool is not None:
                on_tool(call["name"], step)
            result = registry.execute(call["name"], call["arguments"])
            trace.log(
                "tool",
                step=step,
                name=call["name"],
                arguments=call["arguments"],
                result=result[:2000],
            )
            session.add(
                {
                    "role": "tool",
                    "tool_call_id": call["id"] or f"call_{idx}",
                    "content": result,
                }
            )

    if aborted:
        trace.final = content
        trace.log("abort")
    elif not completed:
        trace.final = content
        trace.log("max_steps")
