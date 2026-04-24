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

