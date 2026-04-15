# Server Health Monitor

Polls CPU, RAM, and disk usage on a loop.  
Prints colour-coded output to the terminal, writes rotating logs, and sends email alerts when things go sideways.

---

## Project Structure

```
server-health-monitor/
├── monitor.py          # main script -- run this
├── config.ini          # all your settings live here
├── requirements.txt    # psutil + colorama
├── logs/
│   ├── health.log      # current log (auto-created)
│   ├── health.log.1    # rotated when it hits 5MB
│   └── health.log.2    # and so on up to backup_count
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
python monitor.py --once             # one check and exit (for testing)
python monitor.py --test-email       # send a test alert email and exit
python monitor.py --config my.ini    # use a different config file
```

Stop it anytime with **Ctrl+C** -- it exits cleanly and logs the shutdown.

---

## Terminal Output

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

── 2026-04-07 21:45:09  |  uptime: 14h 22m ────────────────
  [ OK  ]  CPU   [███░░░░░░░░░░░░░░░░░]   14.7%
  ...
```

Colour key:
- Green = OK
- Yellow = Warning threshold crossed
- Red = Critical threshold crossed
- Magenta = Email alert sent

---

## Log File Format

Each check writes one line to `logs/health.log`:

```
2026-04-07 21:44:59 | INFO     | CPU=18.3% [OK]  RAM=52.1% (6.8/13.1GB) [OK]  DISK=81.4% (406.9/500.0GB) [WARNING]
2026-04-07 21:44:59 | WARNING  | DISK is at WARNING threshold
```

Logs rotate at 5MB and keep 3 backups (`health.log`, `health.log.1`, `health.log.2`).  
Change `max_bytes` and `backup_count` in `config.ini` to adjust.

---

## Email Alerts Setup

1. Go to your Google Account → Security → 2-Step Verification → **App Passwords**
2. Generate an app password for "Mail"
3. Open `config.ini` and fill in:

```ini
[email]
enabled      = true
sender       = you@gmail.com
recipient    = you@gmail.com
app_password = abcd efgh ijkl mnop
```

4. Test it: `python monitor.py --test-email`

The alert only fires after a metric is **critical for N consecutive checks** (default: 3).  
This prevents spam from a CPU spike that lasts one second.  
It then waits 10 more checks before it can alert again (cooldown).

---

## Config Reference

| Section | Key | Default | What it does |
|---|---|---|---|
| `[monitor]` | `interval` | `10` | Seconds between checks |
| `[monitor]` | `alert_after_consecutive` | `3` | Consecutive criticals before email |
| `[thresholds]` | `cpu_warning` | `70` | CPU % for yellow |
| `[thresholds]` | `cpu_critical` | `90` | CPU % for red + alert |
| `[thresholds]` | `ram_warning` | `75` | RAM % for yellow |
| `[thresholds]` | `ram_critical` | `90` | RAM % for red + alert |
| `[thresholds]` | `disk_warning` | `80` | Disk % for yellow |
| `[thresholds]` | `disk_critical` | `95` | Disk % for red + alert |
| `[thresholds]` | `disk_path` | `C:\` | Which drive to monitor |
| `[logging]` | `log_file` | `logs/health.log` | Log file path |
| `[logging]` | `max_bytes` | `5242880` | Max log size before rotation (5MB) |
| `[logging]` | `backup_count` | `3` | Number of old logs to keep |
| `[email]` | `enabled` | `false` | Turn email alerts on/off |

---

## What to say in an interview

> "It uses `psutil` to poll system metrics on a configurable interval. Logging is handled by Python's built-in `RotatingFileHandler` which automatically rotates the log file when it hits a size limit and keeps N backups. Email alerts use `smtplib` with STARTTLS for encrypted transport over Gmail's SMTP. I added a consecutive-readings tracker so a single CPU spike doesn't spam your inbox -- it only fires after N critical readings in a row, then enters a cooldown."
