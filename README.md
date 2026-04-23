# Server Health Monitor

A Python script that watches your CPU, RAM, and disk usage and lets you know when something looks off.

I built this because I wanted something running in the background on my home server that would actually tell me when things were going wrong — not just silently fall over. It prints colour-coded output to the terminal, keeps rotating logs, and sends you an email if a metric stays critical for too long.

---

## Project Structure

```
server-health-monitor/
├── monitor.py          # main script -- run this
├── config.ini          # all your settings live here
├── requirements.txt    # psutil + colorama
├── logs/
│   ├── health.log      # auto-created on first run
│   ├── health.log.1    # rotated when it hits 5MB
│   └── health.log.2    # keeps up to backup_count old files
└── README.md
```

---

## Setup

```cmd
python -m venv venv
venv\Scripts\activate.bat
pip install -r requirements.txt
```

---

## Usage

```cmd
python monitor.py                    # runs forever, polls every 10s
python monitor.py --once             # single check and exit (good for testing)
python monitor.py --test-email       # sends a test alert and exits
python monitor.py --config my.ini    # point it at a different config file
```

Hit **Ctrl+C** to stop it — it exits cleanly and logs the shutdown.

---

## What it looks like

```
══════════════════════════════════════════════════════════════
  Server Health Monitor  |  DESKTOP-01  |  Windows
══════════════════════════════════════════════════════════════

  Email alerts: OFF  (set enabled = true in config.ini to turn on)
  Polling every 10s  |  Log: logs/health.log
  Press Ctrl+C to stop

── 2026-04-07 21:44:59  |  uptime: 14h 22m ────────────────
  [ OK  ]  CPU   [████░░░░░░░░░░░░░░░░]   18.3%
  [ OK  ]  RAM   [██████████░░░░░░░░░░]   52.1%  6.8 / 13.1 GB
  [ WARN]  DISK  [████████████████░░░░]   81.4%  406.9 / 500.0 GB
```

Colour key: green = fine, yellow = worth watching, red = something's wrong, magenta = email just went out.

---

## Logs

Every check writes one line:

```
2026-04-07 21:44:59 | INFO     | CPU=18.3% [OK]  RAM=52.1% (6.8/13.1GB) [OK]  DISK=81.4% (406.9/500.0GB) [WARNING]
2026-04-07 21:44:59 | WARNING  | DISK is at WARNING threshold
```

Logs rotate at 5MB and keep 3 backups. Both of those are configurable in `config.ini`.

---

## Email Alerts

Uses Gmail's SMTP with an app password — no OAuth setup needed.

1. Go to your Google account → Security → 2-Step Verification → **App Passwords**
2. Generate one for "Mail"
3. Fill in `config.ini`:

```ini
[email]
enabled      = true
sender       = you@gmail.com
recipient    = you@gmail.com
app_password = abcd efgh ijkl mnop
```

4. Run `python monitor.py --test-email` to make sure it works

One thing I specifically wanted to avoid was alert spam. A CPU spike that lasts a second doesn't need to wake anyone up. So it only sends an email after a metric has been critical for **N consecutive checks** (default: 3), and then waits another 10 checks before it can fire again.

---

## Config

| Section | Key | Default | What it does |
|---|---|---|---|
| `[monitor]` | `interval` | `10` | Seconds between checks |
| `[monitor]` | `alert_after_consecutive` | `3` | How many critical readings before an email goes out |
| `[thresholds]` | `cpu_warning` | `70` | CPU % that triggers yellow |
| `[thresholds]` | `cpu_critical` | `90` | CPU % that triggers red + alert |
| `[thresholds]` | `ram_warning` | `75` | RAM % that triggers yellow |
| `[thresholds]` | `ram_critical` | `90` | RAM % that triggers red + alert |
| `[thresholds]` | `disk_warning` | `80` | Disk % that triggers yellow |
| `[thresholds]` | `disk_critical` | `95` | Disk % that triggers red + alert |
| `[thresholds]` | `disk_path` | `C:\` | Which drive to watch |
| `[logging]` | `log_file` | `logs/health.log` | Where logs go |
| `[logging]` | `max_bytes` | `5242880` | Max log size before rotation (5MB) |
| `[logging]` | `backup_count` | `3` | How many old logs to keep |
| `[email]` | `enabled` | `false` | Toggle alerts on/off |

---

## Libraries used

- [`psutil`](https://github.com/giampaolo/psutil) — system metrics
- [`colorama`](https://github.com/tartley/colorama) — cross-platform terminal colours
- `smtplib`, `logging`, `configparser` — all standard library