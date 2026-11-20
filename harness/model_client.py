import json

import requests


class ModelClient:
    def __init__(self, host, model, temperature=0.0, timeout=600, api_key=None):
        self.host = host.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.api_key = api_key

    def _headers(self):
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def chat_stream(self, messages, tools):
        resp = requests.post(
            f"{self.host}/v1/chat/completions",
            headers=self._headers(),
            json={
                "model": self.model,
                "messages": messages,
                "temperature": self.temperature,
                "stream": True,
                "tools": tools,
                "tool_choice": "auto",
            },
            timeout=(10, self.timeout),
            stream=True,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"API {resp.status_code}: {resp.text[:300]}")
        return resp

    @staticmethod
    def chunks(resp):
        for raw in resp.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                yield json.loads(payload)
            except json.JSONDecodeError:
                continue
