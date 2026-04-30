"""
server-health-monitor/monitor.py
---------------------------------
Polls CPU, RAM, and disk usage every N seconds.
Logs results to a rotating file and prints colour-coded output to the terminal.
Sends an email alert via Gmail when a metric stays critical for too long.

Usage
-----
    python monitor.py                    # uses config.ini in the same folder
    python monitor.py --config my.ini    # use a custom config file
    python monitor.py --once             # run one check and exit (great for testing)
    python monitor.py --test-email       # send a test alert email and exit
"""

import argparse
import configparser
import logging
import os
import platform
import smtplib
import socket
import sys
import time
from collections import defaultdict
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from logging.handlers import RotatingFileHandler

import psutil # type: ignore
from colorama import Fore, Style, init #type:ignore

init(autoreset=True)  # colours reset automatically after each print


# ── Config loader ─────────────────────────────────────────────────────────────

def load_config(path: str) -> configparser.ConfigParser:
    """Load and validate config.ini. Exits with a helpful message if something's missing."""
    if not os.path.exists(path):
        print(f"{Fore.RED}[!] Config file not found: {path}{Style.RESET_ALL}")
        print(f"    Make sure config.ini is in the same folder as monitor.py")
        sys.exit(1)

    cfg = configparser.ConfigParser()
    cfg.read(path, encoding="utf-8")

    required = {
        "monitor":    ["interval", "alert_after_consecutive"],
        "thresholds": ["cpu_warning", "cpu_critical", "ram_warning",
                       "ram_critical", "disk_warning", "disk_critical", "disk_path"],
        "logging":    ["log_file", "max_bytes", "backup_count"],
        "email":      ["enabled"],
    }
    for section, keys in required.items():
        for key in keys:
            if not cfg.has_option(section, key):
                print(f"{Fore.RED}[!] Missing config key: [{section}] {key}{Style.RESET_ALL}")
                sys.exit(1)

    return cfg


# ── Logging setup ─────────────────────────────────────────────────────────────

def setup_logger(cfg: configparser.ConfigParser) -> logging.Logger:
    """
    Set up a rotating file logger.
    Rotates when the file hits max_bytes, keeps backup_count old files.
    """
    log_file     = cfg.get("logging", "log_file")
    max_bytes    = cfg.getint("logging", "max_bytes")
    backup_count = cfg.getint("logging", "backup_count")

    # create the logs/ folder if it doesn't exist yet
    os.makedirs(os.path.dirname(log_file) if os.path.dirname(log_file) else ".", exist_ok=True)

    logger = logging.getLogger("health_monitor")
    logger.setLevel(logging.DEBUG)

    # old logs rotate into health.log.1, .2, .3 -- nothing gets silently overwritten
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))

    logger.addHandler(file_handler)
    return logger


# ── Metric collection ─────────────────────────────────────────────────────────

def collect_metrics(disk_path: str) -> dict:
    """
    Collect current CPU, RAM, disk, and uptime stats.
    Returns a dict with all the numbers we care about.
    """
    cpu    = psutil.cpu_percent(interval=1)       # 1-second average is more accurate than an instant reading
    ram    = psutil.virtual_memory()
    disk   = psutil.disk_usage(disk_path)
    boot   = psutil.boot_time()
    uptime = time.time() - boot

    return {
        "cpu_pct":       cpu,
        "ram_pct":       ram.percent,
        "ram_used_gb":   ram.used / (1024 ** 3),
        "ram_total_gb":  ram.total / (1024 ** 3),
        "disk_pct":      disk.percent,
        "disk_used_gb":  disk.used / (1024 ** 3),
        "disk_total_gb": disk.total / (1024 ** 3),
        "uptime_hours":  uptime / 3600,
        "timestamp":     datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


# ── Status classifier ─────────────────────────────────────────────────────────

def classify(value: float, warning: float, critical: float) -> str:
    """Returns 'ok', 'warning', or 'critical' based on thresholds."""
    if value >= critical:
        return "critical"
    if value >= warning:
        return "warning"
    return "ok"


STATUS_COLORS = {
    "ok":       Fore.GREEN,
    "warning":  Fore.YELLOW,
    "critical": Fore.RED,
}

STATUS_LABELS = {
    "ok":       "  OK  ",
    "warning":  " WARN ",
    "critical": " CRIT ",
}


# ── Terminal printer ──────────────────────────────────────────────────────────

def print_header():
    """Print the top bar. Only shown once at startup."""
    hostname = socket.gethostname()
    os_name  = platform.system()
    print(f"\n{Fore.CYAN}{'═' * 62}")
    print(f"  Server Health Monitor  |  {hostname}  |  {os_name}")
    print(f"{'═' * 62}{Style.RESET_ALL}\n")


def bar(pct: float, width: int = 20) -> str:
    """
    Render a compact ASCII progress bar.
    e.g.  [████████████░░░░░░░░]  62%
    """
    filled = int(width * pct / 100)
    empty  = width - filled
    return f"[{'█' * filled}{'░' * empty}]"


def print_metrics(metrics: dict, cfg: configparser.ConfigParser):
    """Print a colour-coded snapshot of all metrics to the terminal."""
    cpu_status  = classify(metrics["cpu_pct"],
                           cfg.getfloat("thresholds", "cpu_warning"),
                           cfg.getfloat("thresholds", "cpu_critical"))
    ram_status  = classify(metrics["ram_pct"],
                           cfg.getfloat("thresholds", "ram_warning"),
                           cfg.getfloat("thresholds", "ram_critical"))
    disk_status = classify(metrics["disk_pct"],
                           cfg.getfloat("thresholds", "disk_warning"),
                           cfg.getfloat("thresholds", "disk_critical"))

    def row(label: str, pct: float, detail: str, status: str) -> str:
        color = STATUS_COLORS[status]
        badge = STATUS_LABELS[status]
        b     = bar(pct)
        return (
            f"  {color}[{badge}]{Style.RESET_ALL}"
            f"  {label:<6}"
            f"  {color}{b}  {pct:5.1f}%{Style.RESET_ALL}"
            f"  {Fore.WHITE}{detail}{Style.RESET_ALL}"
        )

    timestamp  = metrics["timestamp"]
    uptime_h   = metrics["uptime_hours"]
    uptime_str = f"{int(uptime_h)}h {int((uptime_h % 1) * 60)}m"

    print(f"{Fore.CYAN}── {timestamp}  |  uptime: {uptime_str} {'─' * 20}{Style.RESET_ALL}")
    print(row("CPU",  metrics["cpu_pct"],  "", cpu_status))
    print(row("RAM",  metrics["ram_pct"],
              f"{metrics['ram_used_gb']:.1f} / {metrics['ram_total_gb']:.1f} GB",
              ram_status))
    print(row("DISK", metrics["disk_pct"],
              f"{metrics['disk_used_gb']:.1f} / {metrics['disk_total_gb']:.1f} GB",
              disk_status))
    print()

    return {"cpu": cpu_status, "ram": ram_status, "disk": disk_status}


# ── Logger writer ─────────────────────────────────────────────────────────────

def log_metrics(logger: logging.Logger, metrics: dict, statuses: dict):
    """Write one summary line per check to the rotating log file."""
    logger.info(
        f"CPU={metrics['cpu_pct']:.1f}% [{statuses['cpu'].upper()}]  "
        f"RAM={metrics['ram_pct']:.1f}% ({metrics['ram_used_gb']:.1f}/{metrics['ram_total_gb']:.1f}GB) [{statuses['ram'].upper()}]  "
        f"DISK={metrics['disk_pct']:.1f}% ({metrics['disk_used_gb']:.1f}/{metrics['disk_total_gb']:.1f}GB) [{statuses['disk'].upper()}]"
    )

    # log at WARNING/ERROR level so you can grep the file for issues later
    for metric, status in statuses.items():
        if status == "warning":
            logger.warning(f"{metric.upper()} is at WARNING threshold")
        elif status == "critical":
            logger.error(f"{metric.upper()} is at CRITICAL threshold")


# ── Email alerts ──────────────────────────────────────────────────────────────

def send_alert_email(cfg: configparser.ConfigParser, metrics: dict, statuses: dict):
    """
    Send an HTML email alert via Gmail SMTP.
    Only called when a metric has been critical for N consecutive checks.

    You need a Gmail App Password for this -- not your real account password.
    Instructions are in the README under Email Alerts.
    """
    sender       = cfg.get("email", "sender")
    recipient    = cfg.get("email", "recipient")
    app_password = cfg.get("email", "app_password")
    smtp_host    = cfg.get("email", "smtp_host")
    smtp_port    = cfg.getint("email", "smtp_port")
    hostname     = socket.gethostname()

    critical_metrics = [k.upper() for k, v in statuses.items() if v == "critical"]
    subject = f"[CRITICAL ALERT] {hostname} -- {', '.join(critical_metrics)} threshold exceeded"

    html = f"""
    <html><body style="font-family: monospace; background: #0d0d0d; color: #e0e0e0; padding: 24px;">
    <h2 style="color: #ff4444;">Server Health Alert</h2>
    <p style="color: #aaa;">Host: <strong style="color:#fff">{hostname}</strong> &nbsp;|&nbsp; {metrics['timestamp']}</p>
    <hr style="border-color: #333;">
    <table style="width:100%; border-collapse: collapse;">
        <tr style="background:#1a1a1a;">
            <th style="padding:8px; text-align:left; color:#888;">Metric</th>
            <th style="padding:8px; text-align:left; color:#888;">Value</th>
            <th style="padding:8px; text-align:left; color:#888;">Status</th>
        </tr>
        <tr>
            <td style="padding:8px;">CPU</td>
            <td style="padding:8px;">{metrics['cpu_pct']:.1f}%</td>
            <td style="padding:8px; color:{'#ff4444' if statuses['cpu']=='critical' else '#ffaa00' if statuses['cpu']=='warning' else '#44ff88'};">
                {statuses['cpu'].upper()}
            </td>
        </tr>
        <tr style="background:#1a1a1a;">
            <td style="padding:8px;">RAM</td>
            <td style="padding:8px;">{metrics['ram_pct']:.1f}% &nbsp;({metrics['ram_used_gb']:.1f} / {metrics['ram_total_gb']:.1f} GB)</td>
            <td style="padding:8px; color:{'#ff4444' if statuses['ram']=='critical' else '#ffaa00' if statuses['ram']=='warning' else '#44ff88'};">
                {statuses['ram'].upper()}
            </td>
        </tr>
        <tr>
            <td style="padding:8px;">DISK</td>
            <td style="padding:8px;">{metrics['disk_pct']:.1f}% &nbsp;({metrics['disk_used_gb']:.1f} / {metrics['disk_total_gb']:.1f} GB)</td>
            <td style="padding:8px; color:{'#ff4444' if statuses['disk']=='critical' else '#ffaa00' if statuses['disk']=='warning' else '#44ff88'};">
                {statuses['disk'].upper()}
            </td>
        </tr>
    </table>
    <hr style="border-color: #333; margin-top: 24px;">
    <p style="color:#666; font-size:12px;">Sent by server-health-monitor running on {hostname}.</p>
    </body></html>
    """

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"]    = sender
    msg["To"]      = recipient
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.ehlo()
            server.starttls()           # encrypt before sending credentials
            server.login(sender, app_password)
            server.sendmail(sender, recipient, msg.as_string())
        print(f"{Fore.MAGENTA}[EMAIL] Alert sent to {recipient}{Style.RESET_ALL}")
        return True
    except smtplib.SMTPAuthenticationError:
        print(f"{Fore.RED}[EMAIL] Auth failed -- check your app_password in config.ini{Style.RESET_ALL}")
        print(f"        Gmail App Password setup: Account > Security > 2-Step > App Passwords")
        return False
    except Exception as e:
        print(f"{Fore.RED}[EMAIL] Failed to send: {e}{Style.RESET_ALL}")
        return False


def send_test_email(cfg: configparser.ConfigParser):
    """Send a dummy alert to confirm your SMTP settings work before relying on them."""
    print(f"{Fore.CYAN}Sending test email...{Style.RESET_ALL}")
    fake_metrics = {
        "cpu_pct": 95.0, "ram_pct": 91.0,
        "ram_used_gb": 14.5, "ram_total_gb": 16.0,
        "disk_pct": 96.0, "disk_used_gb": 476.0, "disk_total_gb": 500.0,
        "uptime_hours": 72.5,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    fake_statuses = {"cpu": "critical", "ram": "critical", "disk": "critical"}
    success = send_alert_email(cfg, fake_metrics, fake_statuses)
    if success:
        print(f"{Fore.GREEN}Test email sent successfully. Check your inbox.{Style.RESET_ALL}")
    sys.exit(0 if success else 1)
    
# ── Alert cooldown tracker ────────────────────────────────────────────────────

class AlertTracker:
    """
    Tracks consecutive critical readings per metric.
    Only fires an alert once a metric has been critical for N checks in a row,
    then waits a cooldown period before it can alert again.

    This prevents a single spike from spamming your inbox.
    """

    def __init__(self, threshold: int, cooldown_checks: int = 10):
        self.threshold       = threshold         # consecutive criticals before alerting
        self.cooldown_checks = cooldown_checks   # checks to wait before alerting again
        self.counts          = defaultdict(int)  # consecutive critical count per metric
        self.cooldowns       = defaultdict(int)  # cooldown counter per metric

    def record(self, metric: str, status: str) -> bool:
        """
        Record a status reading. Returns True if an alert should fire.
        """
        if self.cooldowns[metric] > 0:
            self.cooldowns[metric] -= 1
            self.counts[metric] = 0
            return False

        if status == "critical":
            self.counts[metric] += 1
            if self.counts[metric] >= self.threshold:
                self.counts[metric]    = 0
                self.cooldowns[metric] = self.cooldown_checks
                return True
        else:
            self.counts[metric] = 0  # metric recovered -- reset the streak

        return False

    def should_send_email(self, statuses: dict) -> bool:
        """Check all metrics and return True if at least one needs an alert."""
        return any(self.record(metric, status) for metric, status in statuses.items())


# ── Main loop ─────────────────────────────────────────────────────────────────

def run_monitor(cfg: configparser.ConfigParser, logger: logging.Logger, run_once: bool = False):
    """Main polling loop. Runs until Ctrl+C unless --once is passed."""
    interval      = cfg.getint("monitor", "interval")
    alert_after   = cfg.getint("monitor", "alert_after_consecutive")
    disk_path     = cfg.get("thresholds", "disk_path")
    email_enabled = cfg.getboolean("email", "enabled")

    tracker = AlertTracker(threshold=alert_after)

    print_header()

    if email_enabled:
        print(f"{Fore.MAGENTA}  Email alerts: ON  -->  {cfg.get('email', 'recipient')}{Style.RESET_ALL}\n")
    else:
        print(f"{Fore.WHITE}  Email alerts: OFF  (set enabled = true in config.ini to turn on){Style.RESET_ALL}\n")

    print(f"  Polling every {interval}s  |  Log: {cfg.get('logging', 'log_file')}")
    print(f"  Press Ctrl+C to stop\n")

    try:
        while True:
            try:
                metrics  = collect_metrics(disk_path)
                statuses = print_metrics(metrics, cfg)
                log_metrics(logger, metrics, statuses)

                if email_enabled and tracker.should_send_email(statuses):
                    logger.warning("Sending critical alert email")
                    send_alert_email(cfg, metrics, statuses)

            except psutil.AccessDenied as e:
                # Windows sometimes blocks access to certain metrics -- not a crash, just skip it
                print(f"{Fore.YELLOW}[!] Access denied reading a metric: {e}{Style.RESET_ALL}")
                logger.warning(f"Access denied: {e}")

            except Exception as e:
                print(f"{Fore.RED}[!] Unexpected error during check: {e}{Style.RESET_ALL}")
                logger.error(f"Unexpected error: {e}", exc_info=True)

            if run_once:
                break

            time.sleep(interval)

    except KeyboardInterrupt:
        print(f"\n{Fore.CYAN}  Monitor stopped. Logs saved to: {cfg.get('logging', 'log_file')}{Style.RESET_ALL}\n")
        logger.info("Monitor stopped by user (KeyboardInterrupt)")


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Server health monitor -- CPU, RAM, disk with colour output and email alerts",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--config", "-c",
        default="config.ini",
        help="Path to config file (default: config.ini)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run a single health check and exit (great for testing)",
    )
    parser.add_argument(
        "--test-email",
        action="store_true",
        help="Send a test alert email using your config.ini settings and exit",
    )
    args = parser.parse_args()

    cfg    = load_config(args.config)
    logger = setup_logger(cfg)
    logger.info("=" * 50)
    logger.info(f"Monitor started on {socket.gethostname()}")

    if args.test_email:
        send_test_email(cfg)

    run_monitor(cfg, logger, run_once=args.once)


if __name__ == "__main__":
    main()