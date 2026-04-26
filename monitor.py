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

import psutil
from colorama import Fore, Style, init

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

