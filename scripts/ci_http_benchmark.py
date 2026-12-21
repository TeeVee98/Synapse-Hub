# SPDX-FileCopyrightText: Copyright (c) 2026 Thế Vị (@TeeVee98). All rights reserved.
# SPDX-License-Identifier: MIT
"""Measure a bounded HTTP fixture on the CI runner, independent of staging."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from tools.perf.benchmark_perf_runner import run_benchmark


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path != "/health":
            self.send_error(404)
            return
        body = b'{"status":"ready"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        # Individual requests are already recorded in the JTL artifact.
        return


def measure(output_dir: Path) -> int:
    with ThreadingHTTPServer(("127.0.0.1", 0), HealthHandler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            report = run_benchmark(
                http_url=f"http://127.0.0.1:{server.server_port}/health",
                output_dir=str(output_dir),
            )
        finally:
            server.shutdown()
            worker.join()
    print(json.dumps(report))
    return 0 if report.get("sla_pass") is True else 1


if __name__ == "__main__":
    raise SystemExit(measure(Path("reports/perf")))
