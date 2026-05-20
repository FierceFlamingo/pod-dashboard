# Podman Web UI

A lightweight web application to monitor and control Podman containers on CentOS.
Uses only packages available in EPEL and Python standard library — no pip required.

## Requirements

| Package | Source | Purpose |
|---------|--------|---------|
| `python3` | CentOS BaseOS | Runtime |
| `python3-flask` | EPEL | Web framework |
| `podman` | CentOS AppStream | Container engine |

All socket/HTTP communication with Podman uses Python's **stdlib** `http.client` + `socket`
modules — no `requests` library needed.

## Installation

```bash
# 1. Enable EPEL
sudo dnf install -y epel-release

# 2. Install dependencies
sudo dnf install -y python3-flask podman

# 3. Enable the Podman socket for your user (rootless)
systemctl --user enable --now podman.socket

# 4. Verify the socket is active
systemctl --user status podman.socket
ls $XDG_RUNTIME_DIR/podman/podman.sock

# 5. Clone / copy this project, then run
python3 app.py
```

Open http://127.0.0.1:5000 in your browser.

## Running as root (system-wide containers)

```bash
# Enable the system-level socket
sudo systemctl enable --now podman.socket

# Run the UI against the system socket
sudo python3 app.py --socket /run/podman/podman.sock --host 0.0.0.0
```

## Options

```
python3 app.py [--host HOST] [--port PORT] [--socket SOCKET_PATH]

  --host     Bind address (default: 127.0.0.1)
  --port     TCP port     (default: 5000)
  --socket   Podman Unix socket path
             (default: /run/user/<uid>/podman/podman.sock)
```

## Accessing from another machine

If you want to reach the UI from a different host on your network, bind to `0.0.0.0`:

```bash
python3 app.py --host 0.0.0.0 --port 5000
```

Then open a firewall port if needed:
```bash
sudo firewall-cmd --add-port=5000/tcp --permanent
sudo firewall-cmd --reload
```

> **Security note:** This UI has no authentication. For production use, put it behind
> a reverse proxy (nginx, caddy) with HTTP Basic Auth, or restrict access by IP via
> firewalld/iptables. `python3-flask` is fine for development use; for production
> consider running under `gunicorn` (also in EPEL: `python3-gunicorn`).

## Features

- **Containers** — list all/running/stopped, start/stop/restart/remove, filter by name or image
- **Inspect** — full container config, environment, mounts, state
- **Logs** — tail last 200 lines with timestamps
- **Stats** — live CPU %, memory usage/limit, network I/O, block I/O
- **Images** — list and remove images
- **Networks** — list Podman networks with subnet info
- **Volumes** — list volumes with mount points
- Auto-refresh every 15 seconds

## Project structure

```
podman-web/
├── app.py              # Flask backend (all Podman API calls)
├── templates/
│   └── index.html      # Single-page frontend (vanilla JS, no build step)
└── README.md
```
