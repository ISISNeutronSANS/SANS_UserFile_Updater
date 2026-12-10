"""Lightweight Python client for sans_sequencer to trigger SANSAutoReducer."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import time
from typing import Any, Callable, Dict, Optional
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class ReducerClient:
    """Client used by the instrument data collection process (e.g. sans_sequencer).

    Uses only the Python standard library so it works in any Python environment.
    """

    def __init__(self, base_url: str = "http://127.0.0.1:8766", timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _request_json(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = Request(url, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout or self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict) and "job_id" in parsed:
                    return parsed
            except Exception:
                pass
            raise RuntimeError(f"HTTP {exc.code} from {url}: {body}") from exc

    def health(self) -> Dict[str, Any]:
        """Check whether SANSAutoReducer is running and list available strategies."""
        return self._request_json("GET", "/health")

    def trigger_reduction(
        self,
        sample_run: str | int,
        can_run: Optional[str | int] = None,
        *,
        sample_trans: Optional[str | int] = None,
        sample_direct: Optional[str | int] = None,
        can_trans: Optional[str | int] = None,
        can_direct: Optional[str | int] = None,
        strategy: Optional[str] = None,
        user_file: Optional[str] = None,
        output_dir: Optional[str] = None,
        output_prefix: Optional[str] = None,
        wavelength_min: Optional[float] = None,
        wavelength_max: Optional[float] = None,
        extra_params: Optional[Dict[str, Any]] = None,
        callback_url: Optional[str] = None,
        wait: bool = True,
        wait_timeout: float = 600.0,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Trigger a calibration or reduction job on sans-auto-calibrate.

        If ``wait=True`` (default), blocks until job finishes and returns
        the completed result dictionary (including ``status``, ``output_files``, and ``output_toml``).
        If ``wait=False``, returns immediately with the queued ``job_id``; the caller
        can later call ``wait_for_job(job_id)`` or supply ``callback_url``.
        """
        payload: Dict[str, Any] = {
            "sample_run": str(sample_run),
            "wait": wait,
        }
        optional_fields = {
            "can_run": can_run,
            "sample_trans": sample_trans,
            "sample_direct": sample_direct,
            "can_trans": can_trans,
            "can_direct": can_direct,
            "strategy": strategy,
            "user_file": user_file,
            "output_dir": output_dir,
            "output_prefix": output_prefix,
            "wavelength_min": wavelength_min,
            "wavelength_max": wavelength_max,
            "extra_params": extra_params,
            "callback_url": callback_url,
        }
        for key, value in optional_fields.items():
            if value is not None:
                payload[key] = value
        for key, value in kwargs.items():
            if value is not None:
                payload[key] = value

        return self._request_json(
            "POST",
            "/reduce",
            payload=payload,
            timeout=wait_timeout if wait else self.timeout,
        )

    trigger_calibration = trigger_reduction

    def get_job(self, job_id: str) -> Dict[str, Any]:
        """Query the current status/result of a previously submitted job."""
        return self._request_json("GET", f"/jobs/{job_id}")

    def wait_for_job(
        self,
        job_id: str,
        poll_interval: float = 0.5,
        timeout: float = 600.0,
    ) -> Dict[str, Any]:
        """Poll until ``job_id`` reaches 'completed' or 'failed'."""
        deadline = time.monotonic() + timeout
        while True:
            result = self.get_job(job_id)
            if result.get("status") in ("completed", "failed"):
                return result
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for reduction job '{job_id}'.")
            time.sleep(poll_interval)


class CallbackListener:
    """Optional one-liner HTTP webhook listener for asynchronous completion notifications."""

    def __init__(
        self,
        on_complete: Callable[[Dict[str, Any]], None],
        host: str = "127.0.0.1",
        port: int = 0,
    ) -> None:
        self._on_complete = on_complete
        self._host = host
        self._port = port
        self._httpd: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def url(self) -> str:
        if self._httpd is None:
            raise RuntimeError("CallbackListener is not started.")
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}/notify"

    def start(self) -> str:
        callback = self._on_complete

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                pass

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length > 0 else b"{}"
                payload = json.loads(raw.decode("utf-8"))
                self.send_response(HTTPStatus.OK)
                self.end_headers()
                callback(payload)

        self._httpd = HTTPServer((self._host, self._port), Handler)
        self._thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.1},
            daemon=True,
        )
        self._thread.start()
        return self.url

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
