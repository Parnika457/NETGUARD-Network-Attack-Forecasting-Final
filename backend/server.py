"""Read-only local live network telemetry API for the NETGUARD dashboard.

Uses OS interface byte/packet counters (psutil), NOT packet capture and NOT a
network-attack prediction model. Runs without sudo and binds to loopback only.
"""
from __future__ import annotations

from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import re
import subprocess
import threading
import time
from urllib.parse import urlsplit

import psutil

HOST = "127.0.0.1"
PORT = int(os.environ.get("NETGUARD_TRAFFIC_PORT", "8765"))
SAMPLE_SECONDS = 2
MAX_SAMPLES = 120


def preferred_interface():
    """Prefer the macOS default-route interface (typically en0 or en1)."""
    if platform.system() == "Darwin":
        try:
            result = subprocess.run(
                ["route", "-n", "get", "default"], capture_output=True,
                text=True, timeout=2, check=False,
            )
            match = re.search(r"^\s*interface:\s*(\S+)", result.stdout, re.M)
            if match:
                return match.group(1)
        except (OSError, subprocess.TimeoutExpired):
            pass
    return None


def choose_interface(counters, stats, preferred):
    if preferred in counters and stats.get(preferred) and stats[preferred].isup:
        return preferred

    def usable(name):
        info = stats.get(name)
        return bool(info and info.isup and not name.startswith(("lo", "awdl", "llw", "bridge", "anpi")))

    choices = [name for name in counters if usable(name)]
    if not choices:
        choices = [name for name in counters if stats.get(name) and stats[name].isup and not name.startswith("lo")]
    if not choices:
        return None
    physical = [name for name in choices if name.startswith(("en", "eth", "wl", "wlan"))]
    candidates = physical or choices
    return max(candidates, key=lambda name: counters[name].bytes_recv + counters[name].bytes_sent)


class TrafficSampler:
    def __init__(self):
        self.lock = threading.Lock()
        self.samples = deque(maxlen=MAX_SAMPLES)
        self.preferred = preferred_interface()
        self.previous = None
        self.interface = None
        self.error = None
        self.started_at = datetime.now().astimezone().isoformat(timespec="seconds")
        self.latest = {
            "packets_per_sec": 0, "in_packets_per_sec": 0, "out_packets_per_sec": 0,
            "throughput_mb_s": 0, "inbound_mb_s": 0, "outbound_mb_s": 0,
            "bytes_received_total": 0, "bytes_sent_total": 0,
        }
        self.tick()
        threading.Thread(target=self.run, daemon=True, name="traffic-sampler").start()

    def tick(self):
        try:
            counters = psutil.net_io_counters(pernic=True, nowrap=True)
            stats = psutil.net_if_stats()
            iface = choose_interface(counters, stats, self.preferred)
            if iface is None:
                raise RuntimeError("No active non-loopback network interface found. Connect Wi-Fi or Ethernet.")
            item = counters[iface]
            now = time.monotonic()
            current = (iface, now, item.bytes_recv, item.bytes_sent, item.packets_recv, item.packets_sent)
            previous = self.previous
            self.previous = current
            duration = max(now - previous[1], .001) if previous and previous[0] == iface else 0
            if duration:
                rx_bytes = max(0, current[2] - previous[2]) / duration
                tx_bytes = max(0, current[3] - previous[3]) / duration
                rx_packets = max(0, current[4] - previous[4]) / duration
                tx_packets = max(0, current[5] - previous[5]) / duration
            else:
                rx_bytes = tx_bytes = rx_packets = tx_packets = 0
            sample = {
                "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
                "inbound": round(rx_bytes / 1_000_000, 5),
                "outbound": round(tx_bytes / 1_000_000, 5),
                "packets": round(rx_packets + tx_packets, 2),
                "in_packets": round(rx_packets, 2),
                "out_packets": round(tx_packets, 2),
            }
            metrics = {
                "packets_per_sec": sample["packets"],
                "in_packets_per_sec": sample["in_packets"],
                "out_packets_per_sec": sample["out_packets"],
                "throughput_mb_s": round(sample["inbound"] + sample["outbound"], 5),
                "inbound_mb_s": sample["inbound"],
                "outbound_mb_s": sample["outbound"],
                "bytes_received_total": int(item.bytes_recv),
                "bytes_sent_total": int(item.bytes_sent),
            }
            with self.lock:
                self.interface = iface
                self.latest = metrics
                self.samples.append(sample)
                self.error = None
        except Exception as exc:
            with self.lock:
                self.error = f"{type(exc).__name__}: {exc}"

    def run(self):
        while True:
            time.sleep(SAMPLE_SECONDS)
            self.tick()

    def snapshot(self):
        with self.lock:
            return {
                "ok": self.error is None,
                "error": self.error,
                "mode": "live_interface_telemetry",
                "source": "Real operating-system network-interface byte and packet counters",
                "interface": self.interface,
                "sample_interval_seconds": SAMPLE_SECONDS,
                "started_at": self.started_at,
                "metrics": dict(self.latest),
                "samples": list(self.samples),
                "forecast": {
                    "available": False,
                    "reason": "Saved CICIDS forecast model requires complete per-flow features for ten full one-minute windows. Mac interface counters cannot provide these features.",
                },
                "current_detection": {"available": False},
            }


SAMPLER = None


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path not in ("/api/live", "/api/health"):
            self.reply(404, {"error": "Not found"})
            return
        payload = SAMPLER.snapshot()
        if path == "/api/health":
            payload = {"ok": payload["ok"], "interface": payload["interface"], "error": payload["error"]}
        self.reply(200 if payload["ok"] else 503, payload)

    def reply(self, code, body):
        encoded = json.dumps(body, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, format, *args):
        if not self.path.startswith("/api/live"):
            super().log_message(format, *args)


def main():
    global SAMPLER
    SAMPLER = TrafficSampler()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"[NetGuard] Real network telemetry at http://{HOST}:{PORT}/api/live", flush=True)
    print("[NetGuard] Read-only counters; no sudo, packet capture, database, or attack prediction.", flush=True)
    try:
        server.serve_forever(poll_interval=.5)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
