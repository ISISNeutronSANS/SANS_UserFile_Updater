"""HTTP JSON trigger server with queued reduction execution and caller notifications."""

from __future__ import annotations

from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from queue import Empty, Queue
import threading
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlparse, parse_qs
from urllib.request import Request, urlopen

from sans_auto_calibrate.config import AppSettings
from sans_auto_calibrate.models import CalibrationRequest, CalibrationResult
from sans_auto_calibrate.reduction.runner import ReductionRunner


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ReductionServer:
    """Background HTTP server that receives reduction triggers and notifies callers."""

    def __init__(
        self,
        settings_provider: Callable[[], AppSettings],
        runner: Optional[ReductionRunner] = None,
        on_job_queued: Optional[Callable[[CalibrationRequest], None]] = None,
        on_job_started: Optional[Callable[[CalibrationRequest], None]] = None,
        on_job_completed: Optional[Callable[[CalibrationResult], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self._settings_provider = settings_provider
        self._on_log = on_log
        self._runner = runner or ReductionRunner(log_callback=self._log)
        self._on_job_queued = on_job_queued
        self._on_job_started = on_job_started
        self._on_job_completed = on_job_completed

        self._lock = threading.Lock()
        self._jobs: Dict[str, CalibrationResult] = {}
        self._events: Dict[str, threading.Event] = {}
        self._queue: Queue[Optional[CalibrationRequest]] = Queue()

        self._httpd: Optional[ThreadingHTTPServer] = None
        self._http_thread: Optional[threading.Thread] = None
        self._worker_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._host: str = ""
        self._port: int = 0

    def _log(self, message: str) -> None:
        if self._on_log:
            self._on_log(message)

    @property
    def is_running(self) -> bool:
        return self._httpd is not None and not self._stop_event.is_set()

    @property
    def address(self) -> tuple[str, int]:
        if self._httpd is not None:
            host, port = self._httpd.server_address[:2]
            return str(host), int(port)
        return self._host, self._port

    def start(self, host: Optional[str] = None, port: Optional[int] = None) -> tuple[str, int]:
        """Start the HTTP trigger server and reduction worker thread."""
        if self.is_running:
            return self.address

        settings = self._settings_provider()
        bind_host = host if host is not None else settings.server_host
        bind_port = port if port is not None else settings.server_port

        self._stop_event.clear()
        server_ref = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                server_ref._log(f"[HTTP] {self.address_string()} - {fmt % args}")

            def _send_json(self, status: int, payload: Any) -> None:
                body = json.dumps(payload, indent=2).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path.rstrip("/") or "/"

                if path == "/health":
                    current_settings = server_ref._settings_provider()
                    with server_ref._lock:
                        active = sum(
                            1
                            for r in server_ref._jobs.values()
                            if r.status in ("queued", "running")
                        )
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "status": "ok",
                            "instrument": current_settings.instrument,
                            "active_jobs": active,
                        },
                    )
                    return

                if path == "/jobs":
                    with server_ref._lock:
                        items = [r.to_dict() for r in server_ref._jobs.values()]
                    self._send_json(HTTPStatus.OK, {"jobs": items})
                    return

                if path.startswith("/jobs/"):
                    job_id = path[len("/jobs/") :]
                    result = server_ref.get_job(job_id)
                    if result is None:
                        self._send_json(
                            HTTPStatus.NOT_FOUND,
                            {"error": f"Unknown job_id '{job_id}'."},
                        )
                        return
                    self._send_json(HTTPStatus.OK, result.to_dict())
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path.rstrip("/") or "/"

                if path != "/reduce":
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})
                    return

                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    raw = self.rfile.read(length) if length > 0 else b"{}"
                    payload = json.loads(raw.decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("JSON body must be an object.")
                except Exception as exc:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"Invalid JSON payload: {exc}"},
                    )
                    return

                query = parse_qs(parsed.query)
                wait_query = query.get("wait", [""])[0].lower() in ("1", "true", "yes")
                wait_flag = bool(payload.pop("wait", False)) or wait_query

                try:
                    request = CalibrationRequest.from_dict(payload)
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return

                queued = server_ref.submit(request)
                if not wait_flag:
                    self._send_json(HTTPStatus.ACCEPTED, queued.to_dict())
                    return

                timeout = server_ref._settings_provider().reduction_timeout_seconds + 15
                final = server_ref.wait_for_job(request.job_id, timeout=timeout)
                if final is None:
                    self._send_json(
                        HTTPStatus.GATEWAY_TIMEOUT,
                        {"job_id": request.job_id, "status": "timeout"},
                    )
                    return
                code = HTTPStatus.OK if final.status == "completed" else HTTPStatus.INTERNAL_SERVER_ERROR
                self._send_json(code, final.to_dict())

        self._httpd = ThreadingHTTPServer((bind_host, bind_port), Handler)
        self._httpd.daemon_threads = True
        self._host, self._port = self.address

        self._worker_thread = threading.Thread(
            target=self._worker_loop, name="sans-reduction-worker", daemon=True
        )
        self._worker_thread.start()

        self._http_thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.2},
            name="sans-http-server",
            daemon=True,
        )
        self._http_thread.start()
        self._log(f"Trigger server listening on http://{self._host}:{self._port}")
        return self._host, self._port

    def stop(self) -> None:
        """Stop the HTTP server and worker thread cleanly."""
        self._stop_event.set()
        self._queue.put(None)
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._http_thread is not None:
            self._http_thread.join(timeout=2.0)
            self._http_thread = None
        if self._worker_thread is not None:
            self._worker_thread.join(timeout=2.0)
            self._worker_thread = None
        self._log("Trigger server stopped.")

    def submit(self, request: CalibrationRequest) -> CalibrationResult:
        """Queue a reduction request (from HTTP or directly from the GUI)."""
        settings = self._settings_provider()
        strategy = request.strategy or settings.default_strategy
        initial = CalibrationResult(
            job_id=request.job_id,
            status="queued",
            sample_run=request.sample_run,
            strategy=strategy,
            message="Queued for reduction.",
        )
        event = threading.Event()
        with self._lock:
            self._jobs[request.job_id] = initial
            self._events[request.job_id] = event

        if self._on_job_queued:
            self._on_job_queued(request)
        self._queue.put(request)
        self._log(f"Queued job {request.job_id} (run={request.sample_run}, strategy={strategy})")
        return initial

    def get_job(self, job_id: str) -> Optional[CalibrationResult]:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self) -> List[CalibrationResult]:
        with self._lock:
            return list(self._jobs.values())

    def wait_for_job(self, job_id: str, timeout: Optional[float] = None) -> Optional[CalibrationResult]:
        with self._lock:
            event = self._events.get(job_id)
        if event is None:
            return None
        finished = event.wait(timeout=timeout)
        if not finished:
            return None
        return self.get_job(job_id)

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                request = self._queue.get(timeout=0.25)
            except Empty:
                continue
            if request is None:
                break

            settings = self._settings_provider()
            strategy = request.strategy or settings.default_strategy
            with self._lock:
                self._jobs[request.job_id] = CalibrationResult(
                    job_id=request.job_id,
                    status="running",
                    sample_run=request.sample_run,
                    strategy=strategy,
                    message="Reduction in progress...",
                    started_at=_utc_now(),
                )
            if self._on_job_started:
                self._on_job_started(request)

            result = self._runner.run(request, settings)
            with self._lock:
                self._jobs[request.job_id] = result
                event = self._events.get(request.job_id)

            if self._on_job_completed:
                self._on_job_completed(result)

            if request.callback_url:
                self._notify_callback(request.callback_url, result)

            if event is not None:
                event.set()

    def _notify_callback(self, callback_url: str, result: CalibrationResult) -> None:
        """Send an HTTP POST notification to the caller's callback URL."""
        try:
            data = json.dumps(result.to_dict()).encode("utf-8")
            req = Request(
                callback_url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(req, timeout=10) as resp:
                self._log(
                    f"[{result.job_id}] Notified caller callback {callback_url} "
                    f"(HTTP {resp.status})"
                )
        except Exception as exc:
            self._log(f"[{result.job_id}] Failed to notify callback {callback_url}: {exc}")
