"""D1-backed mission lease heartbeat and checkpoint client (stdlib only)."""
import json
import os
import threading
import time
import urllib.error
import urllib.request


class DurableMissionLease:
    def __init__(self, base_url, secret, job_id, lease_token, heartbeat_seconds=25):
        self.base_url = base_url.rstrip("/")
        self.secret = secret
        self.job_id = job_id
        self.lease_token = lease_token
        self.heartbeat_seconds = heartbeat_seconds
        self._stop = threading.Event()
        self._lost = threading.Event()
        self._thread = None
        self.last_error = None

    def _post(self, path, payload, timeout=20):
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + path, data=data, method="POST",
            headers={"Authorization": "Bearer " + self.secret,
                     "Content-Type": "application/json",
                     "User-Agent": "NVIDIA-Agent-Arena-Durable"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read(1000).decode("utf-8", "replace")
            if exc.code == 409:
                self._lost.set()
            raise RuntimeError("D1 lease API returned %s: %s" % (exc.code, detail))
        if not result.get("ok"):
            if result.get("lease_lost"):
                self._lost.set()
            raise RuntimeError("D1 lease API rejected request: " + str(result)[:500])
        return result

    def assert_owned(self):
        if self._lost.is_set():
            raise RuntimeError("Mission lease was lost; refusing further work.")

    def checkpoint(self, state, stage):
        self.assert_owned()
        result = self._post("/internal/telegram/checkpoint", {
            "job_id": self.job_id, "lease_token": self.lease_token,
            "stage": stage, "checkpoint": state,
        }, timeout=30)
        state["checkpoint_version"] = result.get("checkpoint_version")
        return result

    def heartbeat(self):
        while not self._stop.wait(self.heartbeat_seconds):
            try:
                self._post("/internal/telegram/heartbeat", {
                    "job_id": self.job_id, "lease_token": self.lease_token,
                })
            except Exception as exc:
                self.last_error = str(exc)[:300]
                # A transient network error is retried on the next heartbeat.
                # A 409 permanently fences this runner.
                if self._lost.is_set():
                    return

    def start(self):
        self.assert_owned()
        self._thread = threading.Thread(target=self.heartbeat, name="arena-lease-heartbeat", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
