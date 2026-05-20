#!/usr/bin/env python3
"""
Podman Web UI - Flask backend
Requires: python3-flask (EPEL), python3-requests (EPEL or stdlib-adjacent)
Communicates with Podman via its Unix socket REST API (no extra deps)
"""

import json
import os
import socket
import subprocess
import urllib.request
import urllib.error
from http.client import HTTPConnection
from flask import Flask, jsonify, request, render_template, Response

app = Flask(__name__)

PODMAN_SOCKET = os.environ.get(
    "PODMAN_SOCKET",
    f"/run/user/{os.getuid()}/podman/podman.sock"
)

# ---------------------------------------------------------------------------
# Low-level Podman socket helpers (pure stdlib – no requests needed)
# ---------------------------------------------------------------------------

class UnixSocketConnection(HTTPConnection):
    def __init__(self, socket_path):
        super().__init__("localhost")
        self.socket_path = socket_path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(self.socket_path)


def podman_request(method, path, body=None):
    """Make a request to the Podman REST API over its Unix socket."""
    conn = UnixSocketConnection(PODMAN_SOCKET)
    try:
        headers = {"Content-Type": "application/json"} if body else {}
        body_bytes = json.dumps(body).encode() if body else None
        conn.request(method, f"/v4.0.0{path}", body=body_bytes, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
        if not raw:
            return status, {}
        try:
            return status, json.loads(raw)
        except json.JSONDecodeError:
            return status, {"raw": raw.decode(errors="replace")}
    except FileNotFoundError:
        return 503, {"error": f"Podman socket not found: {PODMAN_SOCKET}. Is Podman running? Try: systemctl --user start podman.socket"}
    except ConnectionRefusedError:
        return 503, {"error": "Podman socket connection refused. Try: systemctl --user start podman.socket"}
    except Exception as e:
        return 500, {"error": str(e)}
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# API routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    status, data = podman_request("GET", "/libpod/info")
    if status == 200:
        return jsonify({
            "ok": True,
            "version": data.get("version", {}).get("Version", "unknown"),
            "os": data.get("host", {}).get("os", "unknown"),
            "arch": data.get("host", {}).get("arch", "unknown"),
            "hostname": data.get("host", {}).get("hostname", "unknown"),
            "socket": PODMAN_SOCKET,
        })
    return jsonify({"ok": False, "error": data.get("error", "Unknown error")}), status


@app.route("/api/containers")
def api_containers():
    all_param = request.args.get("all", "true")
    status, data = podman_request("GET", f"/libpod/containers/json?all={all_param}&size=true")
    if status != 200:
        return jsonify({"error": data.get("error", "Failed to list containers")}), status
    containers = []
    for c in (data or []):
        ports = []
        for p in (c.get("Ports") or []):
            if p.get("host_port"):
                ports.append(f"{p.get('host_ip', '0.0.0.0')}:{p['host_port']}->{p['container_port']}/{p.get('protocol','tcp')}")
        containers.append({
            "id": c.get("Id", "")[:12],
            "id_full": c.get("Id", ""),
            "names": c.get("Names") or [],
            "image": c.get("Image", ""),
            "state": c.get("State", "unknown"),
            "status": c.get("Status", ""),
            "created": c.get("Created", 0),
            "ports": ports,
            "size_rw": c.get("SizeRw", 0),
            "size_root": c.get("SizeRootFs", 0),
        })
    return jsonify(containers)


@app.route("/api/containers/<cid>/start", methods=["POST"])
def api_start(cid):
    status, data = podman_request("POST", f"/libpod/containers/{cid}/start")
    if status in (204, 304):
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": data.get("message", str(data))}), status


@app.route("/api/containers/<cid>/stop", methods=["POST"])
def api_stop(cid):
    status, data = podman_request("POST", f"/libpod/containers/{cid}/stop")
    if status in (204, 304):
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": data.get("message", str(data))}), status


@app.route("/api/containers/<cid>/restart", methods=["POST"])
def api_restart(cid):
    status, data = podman_request("POST", f"/libpod/containers/{cid}/restart")
    if status in (204,):
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": data.get("message", str(data))}), status


@app.route("/api/containers/<cid>/remove", methods=["DELETE"])
def api_remove(cid):
    force = request.args.get("force", "false")
    status, data = podman_request("DELETE", f"/libpod/containers/{cid}?force={force}")
    if status in (200, 204):
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": data.get("message", str(data))}), status


@app.route("/api/containers/<cid>/inspect")
def api_inspect(cid):
    status, data = podman_request("GET", f"/libpod/containers/{cid}/json")
    if status == 200:
        return jsonify(data)
    return jsonify({"error": data.get("message", str(data))}), status


@app.route("/api/containers/<cid>/logs")
def api_logs(cid):
    tail = request.args.get("tail", "100")
    status, data = podman_request("GET", f"/libpod/containers/{cid}/logs?stdout=true&stderr=true&tail={tail}&timestamps=true")
    if status == 200:
        # logs come back as raw text or list
        return jsonify({"logs": data})
    # Podman returns logs as a streaming multiplexed format; fall back to podman CLI
    try:
        result = subprocess.run(
            ["podman", "logs", "--tail", tail, "--timestamps", cid],
            capture_output=True, text=True, timeout=10
        )
        combined = result.stdout + result.stderr
        return jsonify({"logs": combined})
    except Exception as e:
        return jsonify({"logs": "", "error": str(e)}), 500


@app.route("/api/containers/<cid>/stats")
def api_stats(cid):
    status, data = podman_request("GET", f"/libpod/containers/{cid}/stats?stream=false")
    if status == 200:
        return jsonify(data)
    return jsonify({"error": data.get("message", str(data))}), status


@app.route("/api/images")
def api_images():
    status, data = podman_request("GET", "/libpod/images/json")
    if status != 200:
        return jsonify({"error": data.get("error", "Failed to list images")}), status
    images = []
    for img in (data or []):
        images.append({
            "id": (img.get("Id") or "")[:12],
            "id_full": img.get("Id", ""),
            "names": img.get("Names") or ["<none>"],
            "size": img.get("Size", 0),
            "created": img.get("Created", 0),
        })
    return jsonify(images)


@app.route("/api/images/<iid>/remove", methods=["DELETE"])
def api_remove_image(iid):
    force = request.args.get("force", "false")
    status, data = podman_request("DELETE", f"/libpod/images/{iid}?force={force}")
    if status == 200:
        return jsonify({"ok": True})
    return jsonify({"ok": False, "error": data.get("message", str(data))}), status


@app.route("/api/networks")
def api_networks():
    status, data = podman_request("GET", "/libpod/networks/json")
    if status != 200:
        return jsonify({"error": data.get("error", "Failed to list networks")}), status
    return jsonify(data or [])


@app.route("/api/volumes")
def api_volumes():
    status, data = podman_request("GET", "/libpod/volumes/json")
    if status != 200:
        return jsonify({"error": data.get("error", "Failed to list volumes")}), status
    return jsonify(data or [])


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Podman Web UI")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=5000, help="Port (default: 5000)")
    parser.add_argument("--socket", help="Podman socket path")
    args = parser.parse_args()
    if args.socket:
        PODMAN_SOCKET = args.socket
    print(f"Starting Podman Web UI at http://{args.host}:{args.port}")
    print(f"Using Podman socket: {PODMAN_SOCKET}")
    app.run(host=args.host, port=args.port, debug=False)
