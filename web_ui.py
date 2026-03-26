#!/usr/bin/env python3
"""
MLB The Show 26 - Auto Duplicate Seller (Web UI)

Runs a local web dashboard that shows live progress as duplicates are found and sold.

Usage:
    python web_ui.py [--sell-mode market|quick] [--port 5000] [--dry-run]
"""

import argparse
import json
import queue
import sys
import threading
import time
import webbrowser
from typing import Optional

from flask import Flask, Response, render_template_string, request as flask_request

from sell_duplicates import MLBDuplicateSeller, QUICK_SELL_VALUES

# ---------- Flask App ----------
# NOTE: app and event_queue are created as instance variables on WebUISeller
# so that multiple instances can coexist in the same process.  The module-level
# names are kept as None so that any accidental direct import still fails loudly
# rather than silently sharing state.
app = None
event_queue = None

def push_event(event_queue: queue.Queue, event_type: str, data: dict):
    """Push a Server-Sent Event onto the given queue."""
    event_queue.put({"type": event_type, "data": data})


HTML_TEMPLATE = r"""
<!DOCTYPE html>
<html lang="en" data-theme="cyberpunk">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>MLB The Show 26 - Duplicate Seller</title>
    <style>
        /* ====== THEME VARIABLES ====== */
        [data-theme="cyberpunk"] {
            --bg-primary: #0a0a12;
            --bg-secondary: rgba(15, 15, 30, 0.85);
            --bg-card: rgba(18, 18, 40, 0.75);
            --bg-hover: rgba(30, 30, 60, 0.6);
            --bg-header: linear-gradient(135deg, #0d0d2b 0%, #1a0a2e 50%, #0d1b3e 100%);
            --border-color: rgba(0, 255, 200, 0.15);
            --border-glow: rgba(0, 255, 200, 0.3);
            --text-primary: #e0f0ff;
            --text-secondary: #7a8ba8;
            --text-muted: #4a5568;
            --accent-1: #00ffc8;
            --accent-2: #7b2fff;
            --accent-3: #ff2d95;
            --accent-gradient: linear-gradient(135deg, #00ffc8 0%, #7b2fff 50%, #ff2d95 100%);
            --progress-gradient: linear-gradient(90deg, #00ffc8, #7b2fff, #ff2d95);
            --glow-color: rgba(0, 255, 200, 0.4);
            --glow-secondary: rgba(123, 47, 255, 0.3);
            --stat-stubs: #ffd740;
            --stat-sold: #00ffc8;
            --stat-failed: #ff2d95;
            --stat-dupes: #7b2fff;
            --scanline-opacity: 0.03;
            --card-blur: 12px;
            --status-selling: #00ffc8;
            --status-scanning: #7b2fff;
            --status-done: #ffd740;
            --status-waiting: #7a8ba8;
            --btn-confirm-bg: linear-gradient(135deg, #00ffc8, #00d4a8);
            --btn-cancel-bg: rgba(60, 60, 80, 0.8);
            --log-info: #42a5f5;
            --log-success: #00ffc8;
            --log-error: #ff2d95;
            --log-warn: #ffd740;
            --table-header-bg: rgba(10, 10, 25, 0.6);
            --scrollbar-track: rgba(15, 15, 30, 0.5);
            --scrollbar-thumb: rgba(0, 255, 200, 0.3);
            --overlay-bg: rgba(5, 5, 15, 0.85);
        }

        [data-theme="ocean"] {
            --bg-primary: #0a1628;
            --bg-secondary: rgba(12, 25, 50, 0.85);
            --bg-card: rgba(15, 30, 60, 0.75);
            --bg-hover: rgba(25, 50, 90, 0.6);
            --bg-header: linear-gradient(135deg, #0d2137 0%, #0a3060 50%, #0d1b3e 100%);
            --border-color: rgba(33, 150, 243, 0.2);
            --border-glow: rgba(33, 150, 243, 0.4);
            --text-primary: #e0ecff;
            --text-secondary: #7a9cc8;
            --text-muted: #4a6080;
            --accent-1: #42a5f5;
            --accent-2: #1976d2;
            --accent-3: #00bcd4;
            --accent-gradient: linear-gradient(135deg, #42a5f5 0%, #1976d2 50%, #00bcd4 100%);
            --progress-gradient: linear-gradient(90deg, #42a5f5, #1976d2, #00bcd4);
            --glow-color: rgba(33, 150, 243, 0.4);
            --glow-secondary: rgba(0, 188, 212, 0.3);
            --stat-stubs: #ffd740;
            --stat-sold: #4caf50;
            --stat-failed: #f44336;
            --stat-dupes: #42a5f5;
            --scanline-opacity: 0.02;
            --card-blur: 12px;
            --status-selling: #4caf50;
            --status-scanning: #42a5f5;
            --status-done: #ffd740;
            --status-waiting: #7a9cc8;
            --btn-confirm-bg: linear-gradient(135deg, #4caf50, #388e3c);
            --btn-cancel-bg: rgba(40, 60, 90, 0.8);
            --log-info: #42a5f5;
            --log-success: #4caf50;
            --log-error: #f44336;
            --log-warn: #ffd740;
            --table-header-bg: rgba(10, 20, 40, 0.6);
            --scrollbar-track: rgba(12, 25, 50, 0.5);
            --scrollbar-thumb: rgba(33, 150, 243, 0.3);
            --overlay-bg: rgba(5, 10, 25, 0.85);
        }

        [data-theme="crimson"] {
            --bg-primary: #120a0a;
            --bg-secondary: rgba(25, 12, 12, 0.85);
            --bg-card: rgba(35, 15, 15, 0.75);
            --bg-hover: rgba(60, 25, 25, 0.6);
            --bg-header: linear-gradient(135deg, #2b0d0d 0%, #3e0a1a 50%, #1a0d0d 100%);
            --border-color: rgba(255, 50, 50, 0.15);
            --border-glow: rgba(255, 50, 50, 0.3);
            --text-primary: #ffe0e0;
            --text-secondary: #a87a7a;
            --text-muted: #68484a;
            --accent-1: #ff4444;
            --accent-2: #ff8a00;
            --accent-3: #ffcc00;
            --accent-gradient: linear-gradient(135deg, #ff4444 0%, #ff8a00 50%, #ffcc00 100%);
            --progress-gradient: linear-gradient(90deg, #ff4444, #ff8a00, #ffcc00);
            --glow-color: rgba(255, 50, 50, 0.4);
            --glow-secondary: rgba(255, 138, 0, 0.3);
            --stat-stubs: #ffcc00;
            --stat-sold: #4caf50;
            --stat-failed: #ff4444;
            --stat-dupes: #ff8a00;
            --scanline-opacity: 0.03;
            --card-blur: 12px;
            --status-selling: #4caf50;
            --status-scanning: #ff8a00;
            --status-done: #ffcc00;
            --status-waiting: #a87a7a;
            --btn-confirm-bg: linear-gradient(135deg, #4caf50, #388e3c);
            --btn-cancel-bg: rgba(60, 30, 30, 0.8);
            --log-info: #ff8a00;
            --log-success: #4caf50;
            --log-error: #ff4444;
            --log-warn: #ffcc00;
            --table-header-bg: rgba(20, 8, 8, 0.6);
            --scrollbar-track: rgba(25, 12, 12, 0.5);
            --scrollbar-thumb: rgba(255, 50, 50, 0.3);
            --overlay-bg: rgba(10, 5, 5, 0.85);
        }

        [data-theme="arctic"] {
            --bg-primary: #f0f4f8;
            --bg-secondary: rgba(255, 255, 255, 0.9);
            --bg-card: rgba(255, 255, 255, 0.85);
            --bg-hover: rgba(230, 240, 250, 0.8);
            --bg-header: linear-gradient(135deg, #1a237e 0%, #283593 50%, #1565c0 100%);
            --border-color: rgba(25, 118, 210, 0.15);
            --border-glow: rgba(25, 118, 210, 0.25);
            --text-primary: #1a2035;
            --text-secondary: #5a6a80;
            --text-muted: #8a95a5;
            --accent-1: #1976d2;
            --accent-2: #7b1fa2;
            --accent-3: #00897b;
            --accent-gradient: linear-gradient(135deg, #1976d2 0%, #7b1fa2 50%, #00897b 100%);
            --progress-gradient: linear-gradient(90deg, #1976d2, #7b1fa2, #00897b);
            --glow-color: rgba(25, 118, 210, 0.2);
            --glow-secondary: rgba(123, 31, 162, 0.15);
            --stat-stubs: #f9a825;
            --stat-sold: #2e7d32;
            --stat-failed: #c62828;
            --stat-dupes: #1565c0;
            --scanline-opacity: 0;
            --card-blur: 15px;
            --status-selling: #2e7d32;
            --status-scanning: #1565c0;
            --status-done: #f9a825;
            --status-waiting: #5a6a80;
            --btn-confirm-bg: linear-gradient(135deg, #43a047, #2e7d32);
            --btn-cancel-bg: rgba(200, 210, 220, 0.9);
            --log-info: #1565c0;
            --log-success: #2e7d32;
            --log-error: #c62828;
            --log-warn: #f9a825;
            --table-header-bg: rgba(240, 244, 248, 0.9);
            --scrollbar-track: rgba(220, 230, 240, 0.5);
            --scrollbar-thumb: rgba(25, 118, 210, 0.3);
            --overlay-bg: rgba(240, 244, 248, 0.9);
        }

        /* ====== BASE STYLES ====== */
        * { margin: 0; padding: 0; box-sizing: border-box; }

        @keyframes bgShift {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }

        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.6; }
        }

        @keyframes glowPulse {
            0%, 100% { box-shadow: 0 0 5px var(--glow-color), 0 0 10px var(--glow-secondary); }
            50% { box-shadow: 0 0 15px var(--glow-color), 0 0 30px var(--glow-secondary); }
        }

        @keyframes slideIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }

        @keyframes scanline {
            0% { transform: translateY(-100%); }
            100% { transform: translateY(100vh); }
        }

        body {
            font-family: 'SF Pro Display', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: var(--bg-primary);
            color: var(--text-primary);
            min-height: 100vh;
            transition: background 0.5s ease, color 0.5s ease;
            overflow-x: hidden;
        }

        /* Scanline overlay effect */
        body::after {
            content: '';
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: repeating-linear-gradient(
                0deg,
                transparent,
                transparent 2px,
                rgba(0, 0, 0, var(--scanline-opacity)) 2px,
                rgba(0, 0, 0, var(--scanline-opacity)) 4px
            );
            pointer-events: none;
            z-index: 9999;
        }

        /* Custom scrollbar */
        ::-webkit-scrollbar { width: 6px; height: 6px; }
        ::-webkit-scrollbar-track { background: var(--scrollbar-track); }
        ::-webkit-scrollbar-thumb {
            background: var(--scrollbar-thumb);
            border-radius: 3px;
        }
        ::-webkit-scrollbar-thumb:hover { background: var(--accent-1); }

        /* ====== HEADER ====== */
        .header {
            background: var(--bg-header);
            padding: 16px 30px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            border-bottom: 1px solid var(--border-glow);
            position: relative;
            overflow: hidden;
        }

        .header::after {
            content: '';
            position: absolute;
            bottom: 0;
            left: 0;
            right: 0;
            height: 2px;
            background: var(--accent-gradient);
            background-size: 200% 100%;
            animation: bgShift 4s ease infinite;
        }

        .header-left {
            display: flex;
            align-items: center;
            gap: 16px;
        }

        .header h1 {
            font-size: 20px;
            font-weight: 700;
            color: #fff;
            letter-spacing: 0.5px;
        }

        .header .badge {
            background: var(--accent-gradient);
            background-size: 200% 100%;
            animation: bgShift 3s ease infinite;
            color: #fff;
            padding: 4px 14px;
            border-radius: 20px;
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 1.5px;
            text-transform: uppercase;
        }

        .header-right {
            display: flex;
            align-items: center;
            gap: 12px;
        }

        /* Theme Selector */
        .theme-selector {
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .theme-selector label {
            font-size: 12px;
            color: rgba(255, 255, 255, 0.7);
            text-transform: uppercase;
            letter-spacing: 1px;
            font-weight: 600;
        }

        .theme-select {
            background: rgba(255, 255, 255, 0.1);
            border: 1px solid rgba(255, 255, 255, 0.2);
            color: #fff;
            padding: 6px 12px;
            border-radius: 8px;
            font-size: 13px;
            font-weight: 500;
            cursor: pointer;
            outline: none;
            transition: all 0.3s ease;
            -webkit-appearance: none;
            -moz-appearance: none;
            appearance: none;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' fill='white' viewBox='0 0 16 16'%3E%3Cpath d='M8 11L3 6h10l-5 5z'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: right 8px center;
            padding-right: 28px;
        }

        .theme-select:hover {
            border-color: rgba(255, 255, 255, 0.4);
            background-color: rgba(255, 255, 255, 0.15);
        }

        .theme-select option {
            background: #1a1a2e;
            color: #fff;
        }

        /* ====== CONTAINER ====== */
        .container {
            max-width: 1100px;
            margin: 0 auto;
            padding: 24px;
        }

        /* ====== GLASS CARD MIXIN ====== */
        .glass-card {
            background: var(--bg-card);
            backdrop-filter: blur(var(--card-blur));
            -webkit-backdrop-filter: blur(var(--card-blur));
            border: 1px solid var(--border-color);
            border-radius: 16px;
            transition: all 0.3s ease;
        }

        .glass-card:hover {
            border-color: var(--border-glow);
            box-shadow: 0 0 20px var(--glow-secondary);
        }

        /* ====== STATUS BANNER ====== */
        .status-banner {
            padding: 24px;
            margin-bottom: 20px;
            text-align: center;
            position: relative;
            overflow: hidden;
        }

        .status-banner::before {
            content: '';
            position: absolute;
            top: -50%;
            left: -50%;
            width: 200%;
            height: 200%;
            background: radial-gradient(circle, var(--glow-secondary) 0%, transparent 70%);
            opacity: 0.1;
            pointer-events: none;
        }

        .status-banner .status-text {
            font-size: 20px;
            font-weight: 700;
            margin-bottom: 8px;
            letter-spacing: 0.5px;
            position: relative;
        }

        .status-banner .status-sub {
            font-size: 14px;
            color: var(--text-secondary);
            position: relative;
        }

        .status-banner.selling .status-text { color: var(--status-selling); text-shadow: 0 0 20px var(--status-selling); }
        .status-banner.scanning .status-text { color: var(--status-scanning); text-shadow: 0 0 20px var(--status-scanning); }
        .status-banner.done .status-text { color: var(--status-done); text-shadow: 0 0 20px var(--status-done); }
        .status-banner.waiting .status-text { color: var(--status-waiting); animation: pulse 2s ease infinite; }

        /* ====== STATS ROW ====== */
        .stats-row {
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 14px;
            margin-bottom: 20px;
        }

        .stat-card {
            padding: 20px;
            text-align: center;
            position: relative;
            overflow: hidden;
        }

        .stat-card::before {
            content: '';
            position: absolute;
            top: 0; left: 0; right: 0;
            height: 3px;
            border-radius: 16px 16px 0 0;
        }

        .stat-card.dupes::before { background: var(--stat-dupes); box-shadow: 0 0 10px var(--stat-dupes); }
        .stat-card.sold::before { background: var(--stat-sold); box-shadow: 0 0 10px var(--stat-sold); }
        .stat-card.failed::before { background: var(--stat-failed); box-shadow: 0 0 10px var(--stat-failed); }
        .stat-card.stubs::before { background: var(--stat-stubs); box-shadow: 0 0 10px var(--stat-stubs); }

        .stat-card .stat-value {
            font-size: 32px;
            font-weight: 800;
            font-variant-numeric: tabular-nums;
            letter-spacing: -0.5px;
        }

        .stat-card.dupes .stat-value { color: var(--stat-dupes); }
        .stat-card.sold .stat-value { color: var(--stat-sold); }
        .stat-card.failed .stat-value { color: var(--stat-failed); }
        .stat-card.stubs .stat-value { color: var(--stat-stubs); }

        .stat-card .stat-label {
            font-size: 11px;
            color: var(--text-secondary);
            text-transform: uppercase;
            letter-spacing: 1.5px;
            margin-top: 6px;
            font-weight: 600;
        }

        /* ====== PROGRESS BAR ====== */
        .progress-container {
            padding: 20px;
            margin-bottom: 20px;
        }

        .progress-header {
            display: flex;
            justify-content: space-between;
            margin-bottom: 10px;
            font-size: 14px;
            font-weight: 600;
        }

        .progress-bar-bg {
            background: rgba(255, 255, 255, 0.05);
            border-radius: 8px;
            height: 14px;
            overflow: hidden;
            position: relative;
        }

        .progress-bar-fill {
            background: var(--progress-gradient);
            background-size: 200% 100%;
            animation: bgShift 3s ease infinite;
            height: 100%;
            border-radius: 8px;
            transition: width 0.5s ease;
            width: 0%;
            position: relative;
            box-shadow: 0 0 15px var(--glow-color);
        }

        .current-item {
            margin-top: 10px;
            font-size: 13px;
            color: var(--text-secondary);
            font-style: italic;
        }

        /* ====== TABLE CONTAINER ====== */
        .table-container {
            overflow: hidden;
            margin-bottom: 20px;
        }

        .table-header-bar {
            padding: 16px 20px;
            font-size: 16px;
            font-weight: 700;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            justify-content: space-between;
            align-items: center;
            letter-spacing: 0.5px;
            flex-wrap: wrap;
            gap: 10px;
        }

        .table-header-bar .item-count {
            font-size: 13px;
            font-weight: 500;
            color: var(--text-secondary);
        }

        /* ====== TOOLBAR ====== */
        .table-toolbar {
            padding: 12px 20px;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            flex-wrap: wrap;
            gap: 10px;
            align-items: center;
        }

        .search-input {
            flex: 1;
            min-width: 180px;
            background: rgba(255,255,255,0.06);
            border: 1px solid var(--border-color);
            border-radius: 10px;
            padding: 8px 14px 8px 36px;
            color: var(--text-primary);
            font-size: 13px;
            outline: none;
            transition: border-color 0.2s ease, box-shadow 0.2s ease;
            background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='14' height='14' fill='%237a8ba8' viewBox='0 0 16 16'%3E%3Cpath d='M11.742 10.344a6.5 6.5 0 1 0-1.397 1.398h-.001c.03.04.062.078.098.115l3.85 3.85a1 1 0 0 0 1.415-1.414l-3.85-3.85a1.007 1.007 0 0 0-.115-.099zm-5.242 1.656a5.5 5.5 0 1 1 0-11 5.5 5.5 0 0 1 0 11z'/%3E%3C/svg%3E");
            background-repeat: no-repeat;
            background-position: 12px center;
        }

        .search-input:focus { border-color: var(--accent-1); box-shadow: 0 0 8px var(--glow-color); }
        .search-input::placeholder { color: var(--text-muted); }

        .filter-pills { display: flex; gap: 6px; flex-wrap: wrap; }

        .pill {
            padding: 5px 12px;
            border-radius: 20px;
            border: 1px solid var(--border-color);
            background: transparent;
            color: var(--text-secondary);
            font-size: 11px;
            font-weight: 700;
            letter-spacing: 0.8px;
            text-transform: uppercase;
            cursor: pointer;
            transition: all 0.2s ease;
        }

        .pill:hover { border-color: var(--accent-1); color: var(--accent-1); }
        .pill.active { background: var(--accent-gradient); background-size: 200% 100%; animation: bgShift 3s ease infinite; border-color: transparent; color: #fff; box-shadow: 0 0 10px var(--glow-color); }
        .pill.rarity-pill-gold { border-color: rgba(255,215,64,0.4); color: #ffd740; }
        .pill.rarity-pill-gold.active { background: #ffd740; color: #000; animation: none; box-shadow: 0 0 10px rgba(255,215,64,0.5); }
        .pill.rarity-pill-diamond { border-color: rgba(66,165,245,0.4); color: #42a5f5; }
        .pill.rarity-pill-diamond.active { background: #42a5f5; color: #000; animation: none; }
        .pill.rarity-pill-red-diamond { border-color: rgba(244,67,54,0.4); color: #f44336; }
        .pill.rarity-pill-red-diamond.active { background: #f44336; color: #fff; animation: none; }
        .pill.rarity-pill-silver { border-color: rgba(192,192,192,0.4); color: #c0c0c0; }
        .pill.rarity-pill-silver.active { background: #c0c0c0; color: #000; animation: none; }
        .pill.rarity-pill-bronze { border-color: rgba(205,127,50,0.4); color: #cd7f32; }
        .pill.rarity-pill-bronze.active { background: #cd7f32; color: #000; animation: none; }

        .toolbar-right { display: flex; gap: 8px; align-items: center; margin-left: auto; }

        .icon-btn {
            width: 34px; height: 34px;
            display: flex; align-items: center; justify-content: center;
            background: rgba(255,255,255,0.06);
            border: 1px solid var(--border-color);
            border-radius: 8px;
            cursor: pointer;
            color: var(--text-secondary);
            font-size: 15px;
            transition: all 0.2s ease;
            flex-shrink: 0;
        }

        .icon-btn:hover { border-color: var(--accent-1); color: var(--accent-1); box-shadow: 0 0 8px var(--glow-color); }
        .icon-btn.muted { color: var(--stat-failed); border-color: var(--stat-failed); }

        /* ====== CONFETTI CANVAS ====== */
        #confetti-canvas {
            position: fixed; top: 0; left: 0;
            width: 100%; height: 100%;
            pointer-events: none;
            z-index: 99998;
        }

        .table-scroll {
            overflow-x: auto;
        }

        table {
            width: 100%;
            border-collapse: collapse;
        }

        th {
            text-align: left;
            padding: 12px 20px;
            font-size: 11px;
            text-transform: uppercase;
            letter-spacing: 1.5px;
            color: var(--text-secondary);
            border-bottom: 1px solid var(--border-color);
            background: var(--table-header-bg);
            font-weight: 700;
            cursor: pointer;
            user-select: none;
            white-space: nowrap;
            transition: color 0.2s ease;
        }

        th:hover { color: var(--accent-1); }
        th .sort-arrow { display: inline-block; margin-left: 4px; opacity: 0.35; transition: opacity 0.2s ease; }
        th.sort-asc .sort-arrow, th.sort-desc .sort-arrow { opacity: 1; color: var(--accent-1); }
        th.sort-asc .sort-arrow::after  { content: ' ▲'; }
        th.sort-desc .sort-arrow::after { content: ' ▼'; }
        th:not(.sort-asc):not(.sort-desc) .sort-arrow::after { content: ' ⇅'; }

        td {
            padding: 12px 20px;
            font-size: 14px;
            border-bottom: 1px solid rgba(255, 255, 255, 0.03);
            transition: background 0.2s ease;
        }

        tr:hover td { background: var(--bg-hover); }

        tr {
            animation: slideIn 0.3s ease;
        }

        .rarity-common { color: #9e9e9e; }
        .rarity-bronze { color: #cd7f32; text-shadow: 0 0 8px rgba(205, 127, 50, 0.3); }
        .rarity-silver { color: #c0c0c0; text-shadow: 0 0 8px rgba(192, 192, 192, 0.3); }
        .rarity-gold { color: #ffd740; text-shadow: 0 0 8px rgba(255, 215, 64, 0.3); }
        .rarity-diamond { color: #42a5f5; text-shadow: 0 0 8px rgba(66, 165, 245, 0.3); }
        .rarity-red-diamond { color: #f44336; text-shadow: 0 0 8px rgba(244, 67, 54, 0.3); }

        .status-icon { font-size: 16px; }
        .status-pending { color: var(--text-muted); }
        .status-selling { color: var(--accent-1); animation: pulse 1s ease infinite; }
        .status-sold { color: var(--stat-sold); }
        .status-failed { color: var(--stat-failed); }

        /* ====== PAGINATION ====== */
        .pagination {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 6px;
            padding: 16px 20px;
            border-top: 1px solid var(--border-color);
            flex-wrap: wrap;
        }

        .pagination-info {
            font-size: 13px;
            color: var(--text-secondary);
            margin-right: 12px;
            font-weight: 500;
        }

        .page-btn {
            min-width: 36px;
            height: 36px;
            display: flex;
            align-items: center;
            justify-content: center;
            background: transparent;
            border: 1px solid var(--border-color);
            border-radius: 8px;
            color: var(--text-primary);
            font-size: 13px;
            font-weight: 600;
            cursor: pointer;
            transition: all 0.2s ease;
            padding: 0 8px;
        }

        .page-btn:hover:not(.active):not(:disabled) {
            border-color: var(--accent-1);
            background: var(--bg-hover);
            box-shadow: 0 0 10px var(--glow-secondary);
        }

        .page-btn.active {
            background: var(--accent-gradient);
            background-size: 200% 100%;
            animation: bgShift 3s ease infinite;
            border-color: transparent;
            color: #fff;
            box-shadow: 0 0 15px var(--glow-color);
        }

        .page-btn:disabled {
            opacity: 0.3;
            cursor: not-allowed;
        }

        .page-ellipsis {
            color: var(--text-muted);
            font-size: 14px;
            padding: 0 4px;
        }

        /* ====== LOG PANEL ====== */
        .log-panel {
            overflow: hidden;
        }

        .log-header-bar {
            padding: 16px 20px;
            font-size: 16px;
            font-weight: 700;
            border-bottom: 1px solid var(--border-color);
            display: flex;
            align-items: center;
            gap: 10px;
            letter-spacing: 0.5px;
        }

        .log-header-bar .log-dot {
            width: 8px;
            height: 8px;
            background: var(--accent-1);
            border-radius: 50%;
            animation: pulse 2s ease infinite;
            box-shadow: 0 0 6px var(--accent-1);
        }

        .log-content {
            padding: 16px 20px;
            max-height: 220px;
            overflow-y: auto;
            font-family: 'SF Mono', 'Fira Code', 'Cascadia Code', 'Consolas', monospace;
            font-size: 12px;
            line-height: 1.8;
            color: var(--text-secondary);
        }

        .log-content div { padding: 2px 0; }
        .log-info { color: var(--log-info); }
        .log-success { color: var(--log-success); }
        .log-error { color: var(--log-error); }
        .log-warn { color: var(--log-warn); }

        /* ====== CONFIRM DIALOG ====== */
        .confirm-overlay {
            display: none;
            position: fixed;
            top: 0; left: 0; right: 0; bottom: 0;
            background: var(--overlay-bg);
            backdrop-filter: blur(8px);
            -webkit-backdrop-filter: blur(8px);
            z-index: 100;
            justify-content: center;
            align-items: center;
        }

        .confirm-overlay.active { display: flex; }

        .confirm-dialog {
            background: var(--bg-card);
            backdrop-filter: blur(20px);
            border: 1px solid var(--border-glow);
            border-radius: 20px;
            padding: 36px;
            text-align: center;
            max-width: 420px;
            box-shadow: 0 0 40px var(--glow-secondary), 0 0 80px rgba(0, 0, 0, 0.5);
            animation: slideIn 0.3s ease;
        }

        .confirm-dialog h3 {
            margin-bottom: 14px;
            font-size: 20px;
            font-weight: 700;
            background: var(--accent-gradient);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .confirm-dialog p {
            margin-bottom: 24px;
            color: var(--text-secondary);
            font-size: 15px;
            line-height: 1.5;
        }

        .confirm-dialog .btn-row {
            display: flex;
            gap: 14px;
            justify-content: center;
        }

        .btn {
            padding: 12px 28px;
            border: none;
            border-radius: 12px;
            font-size: 14px;
            font-weight: 700;
            cursor: pointer;
            transition: all 0.3s ease;
            letter-spacing: 0.5px;
        }

        .btn-confirm {
            background: var(--btn-confirm-bg);
            color: #fff;
            box-shadow: 0 0 15px var(--glow-color);
        }

        .btn-confirm:hover {
            transform: translateY(-2px);
            box-shadow: 0 0 25px var(--glow-color);
        }

        .btn-cancel {
            background: var(--btn-cancel-bg);
            color: var(--text-primary);
            border: 1px solid var(--border-color);
        }

        .btn-cancel:hover {
            border-color: var(--border-glow);
        }

        /* ====== EMPTY STATE ====== */
        .empty-state {
            text-align: center;
            padding: 40px 20px;
            color: var(--text-muted);
            font-size: 15px;
        }

        .empty-state.success { color: var(--stat-sold); }

        /* ====== RESPONSIVE ====== */
        @media (max-width: 700px) {
            .stats-row { grid-template-columns: repeat(2, 1fr); }
            .header {
                flex-direction: column;
                gap: 12px;
                text-align: center;
            }
            .header-right { flex-direction: column; gap: 8px; }
            .container { padding: 16px; }
            .pagination { gap: 4px; }
        }
    </style>
</head>
<body>
    <div class="header">
        <div class="header-left">
            <h1>MLB The Show 26 &mdash; Duplicate Seller</h1>
            <span class="badge" id="mode-badge">MARKET</span>
        </div>
        <div class="header-right">
            <div class="theme-selector">
                <label>Theme</label>
                <select class="theme-select" id="theme-select" onchange="changeTheme(this.value)">
                    <option value="cyberpunk">Cyberpunk</option>
                    <option value="ocean">Ocean</option>
                    <option value="crimson">Crimson</option>
                    <option value="arctic">Arctic</option>
                </select>
            </div>
            <button class="icon-btn" id="mute-btn" onclick="toggleMute()" title="Toggle sound (M)">🔊</button>
        </div>
    </div>

    <canvas id="confetti-canvas"></canvas>

    <div class="container">
        <div class="status-banner glass-card waiting" id="status-banner">
            <div class="status-text" id="status-text">Waiting for login...</div>
            <div class="status-sub" id="status-sub">Log in with your Xbox account in the Chrome window that opened</div>
        </div>

        <div class="stats-row">
            <div class="stat-card glass-card dupes">
                <div class="stat-value" id="stat-duplicates">0</div>
                <div class="stat-label">Duplicates Found</div>
            </div>
            <div class="stat-card glass-card sold">
                <div class="stat-value" id="stat-sold">0</div>
                <div class="stat-label">Sold</div>
            </div>
            <div class="stat-card glass-card failed">
                <div class="stat-value" id="stat-failed">0</div>
                <div class="stat-label">Failed</div>
            </div>
            <div class="stat-card glass-card stubs">
                <div class="stat-value" id="stat-stubs">0</div>
                <div class="stat-label">Est. Stubs Earned</div>
            </div>
        </div>

        <div class="progress-container glass-card" id="progress-container" style="display:none;">
            <div class="progress-header">
                <span id="progress-label">Selling...</span>
                <span id="progress-pct">0%</span>
            </div>
            <div class="progress-bar-bg">
                <div class="progress-bar-fill" id="progress-fill"></div>
            </div>
            <div class="current-item" id="current-item"></div>
        </div>

        <div class="table-container glass-card">
            <div class="table-header-bar">
                <span id="table-header">Duplicate Items</span>
                <span class="item-count" id="item-count"></span>
            </div>
            <div class="table-toolbar">
                <input class="search-input" id="search-input" type="text" placeholder="Search name, rarity, type... (/)">
                <div class="filter-pills" id="filter-pills">
                    <button class="pill active" data-rarity="all" onclick="setRarityFilter('all')">All</button>
                    <button class="pill rarity-pill-red-diamond" data-rarity="red diamond" onclick="setRarityFilter('red diamond')">Red ◆</button>
                    <button class="pill rarity-pill-diamond" data-rarity="diamond" onclick="setRarityFilter('diamond')">Diamond</button>
                    <button class="pill rarity-pill-gold" data-rarity="gold" onclick="setRarityFilter('gold')">Gold</button>
                    <button class="pill rarity-pill-silver" data-rarity="silver" onclick="setRarityFilter('silver')">Silver</button>
                    <button class="pill rarity-pill-bronze" data-rarity="bronze" onclick="setRarityFilter('bronze')">Bronze</button>
                </div>
                <div class="toolbar-right">
                    <button class="icon-btn" onclick="exportCSV()" title="Export to CSV">⬇</button>
                </div>
            </div>
            <div class="table-scroll">
                <table>
                    <thead>
                        <tr>
                            <th data-col="name" onclick="setSort('name')">Name<span class="sort-arrow"></span></th>
                            <th data-col="rarity" onclick="setSort('rarity')">Rarity<span class="sort-arrow"></span></th>
                            <th data-col="type" onclick="setSort('type')">Type<span class="sort-arrow"></span></th>
                            <th data-col="quantity" onclick="setSort('quantity')">Qty<span class="sort-arrow"></span></th>
                            <th data-col="extra_copies" onclick="setSort('extra_copies')">To Sell<span class="sort-arrow"></span></th>
                            <th data-col="price" onclick="setSort('price')">Price<span class="sort-arrow"></span></th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody id="items-tbody">
                        <tr><td colspan="7" class="empty-state">Waiting for inventory scan...</td></tr>
                    </tbody>
                </table>
            </div>
            <div class="pagination" id="pagination" style="display:none;"></div>
        </div>

        <div class="log-panel glass-card">
            <div class="log-header-bar">
                <span class="log-dot"></span>
                <span>Activity Log</span>
            </div>
            <div class="log-content" id="log-content"></div>
        </div>
    </div>

    <div class="confirm-overlay" id="confirm-overlay">
        <div class="confirm-dialog">
            <h3>Confirm Sell</h3>
            <p id="confirm-msg">Sell 0 duplicate(s)?</p>
            <div class="btn-row">
                <button class="btn btn-cancel" onclick="respondConfirm(false)">Cancel</button>
                <button class="btn btn-confirm" onclick="respondConfirm(true)">Sell All</button>
            </div>
        </div>
    </div>

    <script>
        /* ====== THEME MANAGEMENT + DARK/LIGHT AUTO-DETECT ====== */
        function changeTheme(theme) {
            document.documentElement.setAttribute('data-theme', theme);
            localStorage.setItem('mlb-seller-theme', theme);
        }

        (function initTheme() {
            const saved = localStorage.getItem('mlb-seller-theme');
            if (saved) {
                document.documentElement.setAttribute('data-theme', saved);
                document.getElementById('theme-select').value = saved;
            } else {
                // Auto-detect OS light mode
                const preferLight = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;
                if (preferLight) {
                    changeTheme('arctic');
                    document.getElementById('theme-select').value = 'arctic';
                }
            }
        })();

        /* ====== SOUND EFFECTS ====== */
        let isMuted = localStorage.getItem('mlb-seller-muted') === 'true';

        function updateMuteBtn() {
            const btn = document.getElementById('mute-btn');
            btn.textContent = isMuted ? '🔇' : '🔊';
            btn.classList.toggle('muted', isMuted);
        }

        function toggleMute() {
            isMuted = !isMuted;
            localStorage.setItem('mlb-seller-muted', isMuted);
            updateMuteBtn();
        }

        updateMuteBtn();

        function playTone(type) {
            if (isMuted) return;
            try {
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.connect(gain);
                gain.connect(ctx.destination);
                gain.gain.setValueAtTime(0.08, ctx.currentTime);

                if (type === 'sold') {
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(660, ctx.currentTime);
                    osc.frequency.setValueAtTime(880, ctx.currentTime + 0.1);
                    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.35);
                    osc.start(ctx.currentTime);
                    osc.stop(ctx.currentTime + 0.35);
                } else if (type === 'failed') {
                    osc.type = 'sawtooth';
                    osc.frequency.setValueAtTime(220, ctx.currentTime);
                    osc.frequency.setValueAtTime(180, ctx.currentTime + 0.15);
                    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.3);
                    osc.start(ctx.currentTime);
                    osc.stop(ctx.currentTime + 0.3);
                } else if (type === 'done') {
                    // Three rising notes
                    [523, 659, 784].forEach(function(freq, i) {
                        const o2 = ctx.createOscillator();
                        const g2 = ctx.createGain();
                        o2.connect(g2); g2.connect(ctx.destination);
                        o2.type = 'sine';
                        o2.frequency.setValueAtTime(freq, ctx.currentTime + i * 0.15);
                        g2.gain.setValueAtTime(0.08, ctx.currentTime + i * 0.15);
                        g2.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + i * 0.15 + 0.3);
                        o2.start(ctx.currentTime + i * 0.15);
                        o2.stop(ctx.currentTime + i * 0.15 + 0.3);
                    });
                    ctx.close();
                    return;
                }
                osc.onended = function() { ctx.close(); };
            } catch(e) {}
        }

        /* ====== ANIMATED COUNTERS ====== */
        const counterState = { duplicates: 0, sold: 0, failed: 0, stubs: 0 };

        function animateCounter(id, from, to, isStubs) {
            const el = document.getElementById(id);
            if (!el) return;
            const duration = 600;
            const start = performance.now();
            function step(now) {
                const t = Math.min((now - start) / duration, 1);
                const ease = 1 - Math.pow(1 - t, 3);
                const val = Math.round(from + (to - from) * ease);
                el.textContent = isStubs ? val.toLocaleString() : val;
                if (t < 1) requestAnimationFrame(step);
            }
            requestAnimationFrame(step);
        }

        function setCounter(key, newVal, isStubs) {
            const idMap = { duplicates: 'stat-duplicates', sold: 'stat-sold', failed: 'stat-failed', stubs: 'stat-stubs' };
            if (counterState[key] !== newVal) {
                animateCounter(idMap[key], counterState[key], newVal, isStubs);
                counterState[key] = newVal;
            }
        }

        /* ====== CONFETTI ====== */
        function launchConfetti() {
            const canvas = document.getElementById('confetti-canvas');
            const ctx = canvas.getContext('2d');
            canvas.width = window.innerWidth;
            canvas.height = window.innerHeight;

            const colors = ['#00ffc8','#7b2fff','#ff2d95','#ffd740','#42a5f5','#fff'];
            const pieces = Array.from({length: 160}, function() {
                return {
                    x: Math.random() * canvas.width,
                    y: Math.random() * -canvas.height,
                    r: Math.random() * 7 + 3,
                    d: Math.random() * 4 + 2,
                    color: colors[Math.floor(Math.random() * colors.length)],
                    tilt: Math.random() * 10 - 5,
                    tiltSpeed: Math.random() * 0.1 + 0.05,
                    angle: 0
                };
            });

            let frame = 0;
            const maxFrames = 180;

            function draw() {
                ctx.clearRect(0, 0, canvas.width, canvas.height);
                pieces.forEach(function(p) {
                    p.y += p.d;
                    p.angle += p.tiltSpeed;
                    p.tilt = Math.sin(p.angle) * 12;
                    ctx.beginPath();
                    ctx.lineWidth = p.r;
                    ctx.strokeStyle = p.color;
                    ctx.moveTo(p.x + p.tilt, p.y);
                    ctx.lineTo(p.x + p.tilt + p.r, p.y + p.r);
                    ctx.stroke();
                });
                frame++;
                if (frame < maxFrames) requestAnimationFrame(draw);
                else ctx.clearRect(0, 0, canvas.width, canvas.height);
            }
            draw();
        }

        /* ====== FAVICON + TAB TITLE ====== */
        let baseTitle = 'MLB The Show 26 \u2014 Duplicate Seller';

        function setTabProgress(pct) {
            if (pct > 0 && pct < 100) {
                document.title = '[' + pct + '%] ' + baseTitle;
            } else if (pct >= 100) {
                document.title = '\u2705 Done \u2014 ' + baseTitle;
                updateFavicon('done');
            } else {
                document.title = baseTitle;
            }
        }

        function updateFavicon(state) {
            const canvas = document.createElement('canvas');
            canvas.width = 32; canvas.height = 32;
            const c = canvas.getContext('2d');
            c.fillStyle = state === 'done' ? '#00ffc8' : state === 'selling' ? '#7b2fff' : '#ffd740';
            c.beginPath();
            c.arc(16, 16, 14, 0, Math.PI * 2);
            c.fill();
            c.fillStyle = '#fff';
            c.font = 'bold 18px sans-serif';
            c.textAlign = 'center';
            c.textBaseline = 'middle';
            c.fillText(state === 'done' ? '\u2713' : state === 'selling' ? '\u25b6' : '\u25cb', 16, 17);
            let link = document.querySelector("link[rel~='icon']");
            if (!link) { link = document.createElement('link'); link.rel = 'icon'; document.head.appendChild(link); }
            link.href = canvas.toDataURL();
        }

        /* ====== FILTER & SORT STATE ====== */
        let allItems = [];
        let searchQuery = '';
        let rarityFilter = 'all';
        let sortCol = null;
        let sortDir = 'asc';

        function getFilteredSorted() {
            let items = allItems.slice();

            // Rarity filter
            if (rarityFilter !== 'all') {
                items = items.filter(function(i) { return i.rarity.toLowerCase() === rarityFilter; });
            }

            // Search filter
            if (searchQuery) {
                const q = searchQuery.toLowerCase();
                items = items.filter(function(i) {
                    return i.name.toLowerCase().includes(q) ||
                           i.rarity.toLowerCase().includes(q) ||
                           (i.type || '').toLowerCase().includes(q);
                });
            }

            // Sort
            if (sortCol) {
                items.sort(function(a, b) {
                    let va = a[sortCol], vb = b[sortCol];
                    if (sortCol === 'price') {
                        va = parseFloat(va) || 0;
                        vb = parseFloat(vb) || 0;
                    } else if (typeof va === 'string') {
                        va = va.toLowerCase(); vb = (vb || '').toLowerCase();
                    }
                    if (va < vb) return sortDir === 'asc' ? -1 : 1;
                    if (va > vb) return sortDir === 'asc' ? 1 : -1;
                    return 0;
                });
            }

            return items;
        }

        function setSort(col) {
            if (sortCol === col) {
                sortDir = sortDir === 'asc' ? 'desc' : 'asc';
            } else {
                sortCol = col;
                sortDir = 'asc';
            }
            // Update header classes
            document.querySelectorAll('th[data-col]').forEach(function(th) {
                th.classList.remove('sort-asc', 'sort-desc');
                if (th.dataset.col === col) {
                    th.classList.add(sortDir === 'asc' ? 'sort-asc' : 'sort-desc');
                }
            });
            currentPage = 1;
            renderTable();
        }

        function setRarityFilter(rarity) {
            rarityFilter = rarity;
            document.querySelectorAll('.pill[data-rarity]').forEach(function(p) {
                p.classList.toggle('active', p.dataset.rarity === rarity);
            });
            currentPage = 1;
            renderTable();
        }

        document.getElementById('search-input').addEventListener('input', function() {
            searchQuery = this.value.trim();
            currentPage = 1;
            renderTable();
        });

        /* ====== EXPORT TO CSV ====== */
        function exportCSV() {
            if (!allItems.length) { alert('No items to export.'); return; }
            const headers = ['Name','Rarity','Type','Quantity','To Sell','Price','Status'];
            const rows = allItems.map(function(i) {
                return [
                    '"' + (i.name || '').replace(/"/g, '""') + '"',
                    '"' + (i.rarity || '') + '"',
                    '"' + (i.type || '') + '"',
                    i.quantity,
                    i.extra_copies,
                    i.price || '-',
                    i.sell_status || 'pending'
                ].join(',');
            });
            const csv = [headers.join(',')].concat(rows).join('\n');
            const blob = new Blob([csv], {type: 'text/csv'});
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'duplicates_' + new Date().toISOString().slice(0,10) + '.csv';
            a.click();
            URL.revokeObjectURL(url);
        }

        /* ====== PAGINATION STATE ====== */
        const ITEMS_PER_PAGE = 100;
        let currentPage = 1;

        function getTotalPages() {
            return Math.max(1, Math.ceil(getFilteredSorted().length / ITEMS_PER_PAGE));
        }

        function renderTable() {
            const tbody = document.getElementById('items-tbody');
            const pagination = document.getElementById('pagination');
            const itemCount = document.getElementById('item-count');
            const filtered = getFilteredSorted();
            const totalPages = Math.max(1, Math.ceil(filtered.length / ITEMS_PER_PAGE));

            if (allItems.length === 0) {
                tbody.innerHTML = '<tr><td colspan="7" class="empty-state success">No duplicates found!</td></tr>';
                pagination.style.display = 'none';
                itemCount.textContent = '';
                return;
            }

            if (filtered.length === 0) {
                tbody.innerHTML = '<tr><td colspan="7" class="empty-state">No items match your filter.</td></tr>';
                pagination.style.display = 'none';
                itemCount.textContent = '0 items';
                return;
            }

            // Clamp current page
            if (currentPage > totalPages) currentPage = totalPages;
            if (currentPage < 1) currentPage = 1;

            const start = (currentPage - 1) * ITEMS_PER_PAGE;
            const end = Math.min(start + ITEMS_PER_PAGE, filtered.length);
            const pageItems = filtered.slice(start, end);

            // Item count text
            itemCount.textContent = filtered.length <= ITEMS_PER_PAGE
                ? filtered.length + ' items'
                : 'Showing ' + (start + 1) + '-' + end + ' of ' + filtered.length + ' items';

            // Build rows
            tbody.innerHTML = '';
            pageItems.forEach(function(item) {
                const tr = document.createElement('tr');
                tr.id = 'item-' + item.uuid;
                tr.innerHTML =
                    '<td>' + escapeHtml(item.name) + '</td>' +
                    '<td class="' + rarityClass(item.rarity) + '">' + escapeHtml(item.rarity) + '</td>' +
                    '<td>' + escapeHtml(item.type) + '</td>' +
                    '<td>' + item.quantity + '</td>' +
                    '<td>' + item.extra_copies + '</td>' +
                    '<td id="price-' + item.uuid + '">' + (item.price || '-') + '</td>' +
                    '<td id="status-' + item.uuid + '">' + statusIcon(item.sell_status || 'pending') + '</td>';
                tbody.appendChild(tr);
            });

            // Render pagination if needed
            if (totalPages > 1) {
                pagination.style.display = 'flex';
                renderPagination(totalPages);
            } else {
                pagination.style.display = 'none';
            }
        }

        function renderPagination(totalPages) {
            const pagination = document.getElementById('pagination');
            let html = '';

            html += '<span class="pagination-info">Page ' + currentPage + ' of ' + totalPages + '</span>';
            html += '<button class="page-btn" onclick="goToPage(' + (currentPage - 1) + ')"' +
                    (currentPage === 1 ? ' disabled' : '') + '>&laquo;</button>';

            const pages = getPageNumbers(currentPage, totalPages);
            pages.forEach(function(p) {
                if (p === '...') {
                    html += '<span class="page-ellipsis">...</span>';
                } else {
                    html += '<button class="page-btn' + (p === currentPage ? ' active' : '') +
                            '" onclick="goToPage(' + p + ')">' + p + '</button>';
                }
            });

            html += '<button class="page-btn" onclick="goToPage(' + (currentPage + 1) + ')"' +
                    (currentPage === totalPages ? ' disabled' : '') + '>&raquo;</button>';

            pagination.innerHTML = html;
        }

        function getPageNumbers(current, total) {
            if (total <= 7) {
                return Array.from({length: total}, function(_, i) { return i + 1; });
            }
            var pages = [1];
            if (current > 3) pages.push('...');
            var rangeStart = Math.max(2, current - 1);
            var rangeEnd = Math.min(total - 1, current + 1);
            for (var i = rangeStart; i <= rangeEnd; i++) pages.push(i);
            if (current < total - 2) pages.push('...');
            pages.push(total);
            return pages;
        }

        function goToPage(page) {
            var total = getTotalPages();
            if (page < 1 || page > total) return;
            currentPage = page;
            renderTable();
            document.querySelector('.table-container').scrollIntoView({ behavior: 'smooth', block: 'start' });
        }

        function escapeHtml(text) {
            var div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        /* ====== SSE EVENT STREAM ====== */
        const evtSource = new EventSource('/events');

        function rarityClass(rarity) {
            return 'rarity-' + rarity.toLowerCase().replaceAll(' ', '-');
        }

        function statusIcon(status) {
            const map = {
                'pending': '<span class="status-icon status-pending">&#9711;</span>',
                'selling': '<span class="status-icon status-selling">&#9881;</span>',
                'sold':    '<span class="status-icon status-sold">&#10003;</span>',
                'failed':  '<span class="status-icon status-failed">&#10007;</span>',
            };
            return map[status] || map['pending'];
        }

        function addLog(msg, level) {
            const el = document.getElementById('log-content');
            const div = document.createElement('div');
            div.className = 'log-' + (level || 'info');
            const now = new Date().toLocaleTimeString();
            div.textContent = '[' + now + '] ' + msg;
            el.appendChild(div);
            el.scrollTop = el.scrollHeight;
        }

        evtSource.addEventListener('status', function(e) {
            const d = JSON.parse(e.data);
            const banner = document.getElementById('status-banner');
            const text = document.getElementById('status-text');
            const sub = document.getElementById('status-sub');
            banner.className = 'status-banner glass-card ' + (d.banner_class || '');
            text.textContent = d.text;
            sub.textContent = d.sub || '';
            if (d.banner_class === 'selling') updateFavicon('selling');
            else if (d.banner_class === 'done') updateFavicon('done');
        });

        evtSource.addEventListener('duplicates', function(e) {
            allItems = JSON.parse(e.data);
            const total = allItems.reduce(function(s, i) { return s + i.extra_copies; }, 0);
            setCounter('duplicates', total, false);
            renderTable();
        });

        evtSource.addEventListener('price_update', function(e) {
            const d = JSON.parse(e.data);
            for (var i = 0; i < allItems.length; i++) {
                if (allItems[i].uuid === d.uuid) { allItems[i].price = d.price; break; }
            }
            const el = document.getElementById('price-' + d.uuid);
            if (el) el.textContent = d.price;
        });

        evtSource.addEventListener('item_status', function(e) {
            const d = JSON.parse(e.data);
            for (var i = 0; i < allItems.length; i++) {
                if (allItems[i].uuid === d.uuid) { allItems[i].sell_status = d.status; break; }
            }
            const el = document.getElementById('status-' + d.uuid);
            if (el) el.innerHTML = statusIcon(d.status);
            if (d.status === 'sold') playTone('sold');
            else if (d.status === 'failed') playTone('failed');
        });

        evtSource.addEventListener('progress', function(e) {
            const d = JSON.parse(e.data);
            const container = document.getElementById('progress-container');
            container.style.display = 'block';
            document.getElementById('progress-label').textContent = d.label || 'Selling...';
            document.getElementById('progress-pct').textContent = d.pct + '%';
            document.getElementById('progress-fill').style.width = d.pct + '%';
            document.getElementById('current-item').textContent = d.current_item || '';
            setTabProgress(d.pct);
            if (d.pct >= 100) { launchConfetti(); playTone('done'); }
        });

        evtSource.addEventListener('stats', function(e) {
            const d = JSON.parse(e.data);
            setCounter('sold', d.sold, false);
            setCounter('failed', d.failed, false);
            setCounter('stubs', d.total_stubs, true);
        });

        evtSource.addEventListener('log', function(e) {
            const d = JSON.parse(e.data);
            addLog(d.message, d.level);
        });

        evtSource.addEventListener('confirm', function(e) {
            const d = JSON.parse(e.data);
            document.getElementById('confirm-msg').textContent = d.message;
            document.getElementById('confirm-overlay').classList.add('active');
        });

        evtSource.addEventListener('mode', function(e) {
            const d = JSON.parse(e.data);
            document.getElementById('mode-badge').textContent = d.mode.toUpperCase();
        });

        // Fired by the backend after each inventory page fetch so the status
        // banner shows granular progress instead of a static "Scanning..."
        evtSource.addEventListener('scan_progress', function(e) {
            const d = JSON.parse(e.data);
            document.getElementById('status-sub').textContent =
                'Scanning ' + d.item_type + '  \u2014  page ' + d.page + ' / ' + d.total_pages;
        });

        function respondConfirm(yes) {
            document.getElementById('confirm-overlay').classList.remove('active');
            fetch('/confirm', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({confirmed: yes})
            });
        }

        /* ====== KEYBOARD SHORTCUTS ====== */
        document.addEventListener('keydown', function(e) {
            const tag = document.activeElement.tagName;
            const isInput = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
            const confirmOpen = document.getElementById('confirm-overlay').classList.contains('active');

            // Confirm dialog
            if (confirmOpen) {
                if (e.key === 'Enter') { e.preventDefault(); respondConfirm(true); }
                if (e.key === 'Escape') { e.preventDefault(); respondConfirm(false); }
                return;
            }

            // Focus search bar with /
            if (e.key === '/' && !isInput) {
                e.preventDefault();
                document.getElementById('search-input').focus();
                return;
            }

            // Clear search with Escape
            if (e.key === 'Escape' && isInput) {
                document.getElementById('search-input').blur();
                return;
            }

            if (isInput) return;

            // Pagination with arrow keys
            if (e.key === 'ArrowRight') { e.preventDefault(); goToPage(currentPage + 1); }
            if (e.key === 'ArrowLeft')  { e.preventDefault(); goToPage(currentPage - 1); }

            // Mute toggle
            if (e.key === 'm' || e.key === 'M') { toggleMute(); }
        });
    </script>
</body>
</html>
"""


class WebUISeller:
    """Wraps MLBDuplicateSeller with a web-based UI for live progress."""

    def __init__(self, sell_mode: str = "market", port: int = 5000,
                 dry_run: bool = False):
        self.sell_mode = sell_mode
        self.port = port
        self.dry_run = dry_run
        self.seller: Optional[MLBDuplicateSeller] = None
        self.confirm_event = threading.Event()
        self.confirmed = False

        # Each instance gets its own Flask app and queue so multiple instances
        # can run in the same process without cross-contaminating each other.
        self.app = Flask(__name__)
        self.event_queue: queue.Queue = queue.Queue()

        # Replay buffer: all events pushed so far, so a reconnecting client
        # gets the full history on /events connect.
        self.ui_state = {
            "status": "waiting_login",
            "duplicates": [],
            "stats": {"sold": 0, "failed": 0, "total_stubs": 0},
            "total_to_sell": 0,
            "current_item": "",
            "progress": 0,
            "sell_mode": sell_mode,
            "log_messages": [],
            # history is a list of (event_type, data) tuples for SSE replay
            "history": [],
        }

    def _push(self, event_type: str, data: dict):
        """Push an SSE event and record it in the replay history."""
        push_event(self.event_queue, event_type, data)
        # Keep the history list bounded to the last 500 events to avoid
        # unbounded memory growth on very long runs.
        history = self.ui_state["history"]
        history.append((event_type, data))
        if len(history) > 500:
            del history[:-500]

    def run(self):
        """Start the web UI and seller in parallel threads."""
        # Set up Flask routes
        self._setup_routes()

        # Start Flask in a background thread
        flask_thread = threading.Thread(target=self._run_flask, daemon=True)
        flask_thread.start()

        # Give Flask a moment to start (and surface any port-collision errors)
        time.sleep(1.5)

        # Open the browser to the dashboard
        webbrowser.open(f"http://localhost:{self.port}")
        time.sleep(1)

        # Run the seller workflow in the main thread
        self._run_seller()

    def _setup_routes(self):
        """Set up Flask routes."""

        @self.app.route("/")
        def index():
            return render_template_string(HTML_TEMPLATE)

        @self.app.route("/events")
        def events():
            # Snapshot the history at connect-time so a reconnecting browser
            # tab immediately receives everything it missed (status updates,
            # duplicates list, prices, log messages, progress).
            history_snapshot = list(self.ui_state["history"])

            def generate():
                # Always send the current mode first so the badge is correct
                # even on reconnect.
                yield f"event: mode\ndata: {json.dumps({'mode': self.sell_mode})}\n\n"

                # Replay all recorded events so a refreshed tab sees the full
                # history rather than a blank dashboard.
                for ev_type, ev_data in history_snapshot:
                    yield f"event: {ev_type}\ndata: {json.dumps(ev_data)}\n\n"

                # Then stream live events as they arrive.
                while True:
                    try:
                        event = self.event_queue.get(timeout=30)
                        yield f"event: {event['type']}\ndata: {json.dumps(event['data'])}\n\n"
                    except queue.Empty:
                        yield ": keepalive\n\n"

            return Response(generate(), mimetype="text/event-stream",
                            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

        @self.app.route("/confirm", methods=["POST"])
        def confirm():
            data = flask_request.get_json()
            self.confirmed = data.get("confirmed", False)
            self.confirm_event.set()
            return json.dumps({"ok": True})

    def _run_flask(self):
        """Run Flask server, with a helpful message if the port is already in use."""
        try:
            self.app.run(host="127.0.0.1", port=self.port, debug=False, use_reloader=False)
        except OSError as e:
            if "Address already in use" in str(e) or e.errno in (98, 48):
                print()
                print(f"[!] Port {self.port} is already in use.")
                print(f"[!] Try a different port with:  python web_ui.py --port {self.port + 1}")
                print()
            else:
                raise

    def _log(self, message: str, level: str = "info"):
        """Send a log message to the UI and record it in history for replay."""
        self._push("log", {"message": message, "level": level})

    def _run_seller(self):
        """Run the full sell workflow with UI updates."""
        self.seller = MLBDuplicateSeller(
            sell_mode=self.sell_mode,
            headless=False,
            dry_run=self.dry_run,
        )

        try:
            # Step 1: Start browser
            self._log("Starting browser...")
            self._push("status", {
                "text": "Starting browser...",
                "sub": "Please wait while Chrome opens",
                "banner_class": "waiting"
            })

            self.seller.start_browser()
            self._log("Browser started", "success")

            # Step 2: Wait for login
            self._push("status", {
                "text": "Waiting for login...",
                "sub": "Log in with your Xbox account in the Chrome window that opened",
                "banner_class": "waiting"
            })
            self._log("Navigate to the Chrome window and log in with your Xbox account")

            if not self.seller.wait_for_login():
                self._push("status", {
                    "text": "Login timed out",
                    "sub": "Please restart the script and try again",
                    "banner_class": "done"
                })
                self._log("Login timeout. Please restart.", "error")
                return

            self._log("Login successful!", "success")

            # Step 3: Scan inventory with per-page progress updates
            self._push("status", {
                "text": "Scanning inventory...",
                "sub": "Checking all item types for duplicates",
                "banner_class": "scanning"
            })
            self._log("Scanning inventory for duplicates...")

            def on_scan_progress(item_type: str, page: int, total_pages: int):
                """Callback fired by fetch_inventory after each successful page."""
                self._push("scan_progress", {
                    "item_type": item_type,
                    "page": page,
                    "total_pages": total_pages,
                })
                self._push("status", {
                    "text": "Scanning inventory...",
                    "sub": f"Scanning {item_type}  (page {page}/{total_pages})",
                    "banner_class": "scanning",
                })

            duplicates = self.seller.find_duplicates(scan_progress_callback=on_scan_progress)

            if not duplicates:
                self._push("status", {
                    "text": "No duplicates found!",
                    "sub": "Your inventory is clean",
                    "banner_class": "done"
                })
                self._push("duplicates", [])
                self._log("No duplicates found!", "success")
                return

            total_extras = sum(d["extra_copies"] for d in duplicates)
            self._log(f"Found {len(duplicates)} items with {total_extras} extra copies", "success")

            # Initialize sell status for each item
            for item in duplicates:
                item["sell_status"] = "pending"
                item["price"] = "-"

            # Send duplicates to UI
            self._push("duplicates", duplicates)

            # Step 4: Fetch market prices
            if self.sell_mode == "market":
                self._push("status", {
                    "text": "Fetching market prices...",
                    "sub": f"Getting prices for {len(duplicates)} items",
                    "banner_class": "scanning"
                })
                self._log("Fetching market prices...")

                for i, item in enumerate(duplicates):
                    market = self.seller.get_market_price(item["uuid"])
                    item["best_sell_price"] = market["best_sell_price"]
                    item["best_buy_price"] = market["best_buy_price"]

                    price_str = str(market["best_buy_price"]) if market["best_buy_price"] != "-" else "-"
                    item["price"] = price_str
                    self._push("price_update", {"uuid": item["uuid"], "price": price_str})
                    time.sleep(0.3)

                # Re-send duplicates with prices
                self._push("duplicates", duplicates)
                self._log("Market prices fetched", "success")

            # Step 5: Dry-run short-circuit
            if self.dry_run:
                self._push("status", {
                    "text": "Dry run complete",
                    "sub": f"{total_extras} duplicate(s) found — no items were sold (--dry-run)",
                    "banner_class": "done"
                })
                self._log("Dry run — no items sold. Remove --dry-run to sell.", "warn")
                return

            # Step 6: Confirm with user via UI
            self._push("status", {
                "text": "Ready to sell",
                "sub": f"{total_extras} duplicate(s) found - confirm in the dialog below",
                "banner_class": "scanning"
            })
            self._push("confirm", {
                "message": f"Sell {total_extras} duplicate(s) via {self.sell_mode} sell?"
            })

            self._log(f"Waiting for confirmation to sell {total_extras} item(s)...", "warn")

            # Wait for user confirmation from the web UI
            self.confirm_event.wait()

            if not self.confirmed:
                self._push("status", {
                    "text": "Cancelled",
                    "sub": "No items were sold",
                    "banner_class": "done"
                })
                self._log("Sell cancelled by user", "warn")
                return

            self._log("Sell confirmed! Starting...", "success")

            # Step 7: Sell duplicates
            self._push("status", {
                "text": "Selling duplicates...",
                "sub": f"0 / {total_extras} completed",
                "banner_class": "selling"
            })

            processed = 0
            stats = {"sold": 0, "failed": 0, "total_stubs": 0}

            for item in duplicates:
                item_failed = False
                for copy_num in range(item["extra_copies"]):
                    processed += 1
                    pct = int((processed / total_extras) * 100)

                    item_label = f"{item['name']} ({copy_num + 1}/{item['extra_copies']})"
                    self._push("progress", {
                        "pct": pct,
                        "label": f"Selling {processed}/{total_extras}",
                        "current_item": item_label,
                    })
                    self._push("item_status", {"uuid": item["uuid"], "status": "selling"})
                    self._push("status", {
                        "text": "Selling duplicates...",
                        "sub": f"{processed} / {total_extras} - {item['name']}",
                        "banner_class": "selling"
                    })

                    self._log(f"Selling {item_label}...")

                    if self.sell_mode == "market":
                        success = self.seller.sell_on_market(item)
                    else:
                        success = self.seller.quick_sell(item)

                    if success:
                        stats["sold"] += 1
                        if self.sell_mode == "market":
                            # Fetch a fresh price for this specific copy so we
                            # don't reuse a pre-fetched price that may have
                            # changed, and don't double-count the same price for
                            # every extra copy of a multi-duplicate item.
                            fresh = self.seller.get_market_price(item["uuid"])
                            raw_price = fresh.get("best_buy_price", 0)
                            try:
                                copy_stubs = int(float(str(raw_price).replace(",", "")) * 0.9)
                            except (ValueError, TypeError):
                                copy_stubs = 0
                            stats["total_stubs"] += copy_stubs
                        else:
                            stats["total_stubs"] += QUICK_SELL_VALUES.get(item["rarity"], 0)
                        self._log(f"Sold {item['name']}", "success")
                    else:
                        stats["failed"] += 1
                        item_failed = True
                        self._log(f"Failed to sell {item['name']}", "error")

                    self._push("stats", stats)
                    time.sleep(2)

                # Mark item as fully processed based on its own copies only
                final_status = "failed" if item_failed else "sold"
                self._push("item_status", {"uuid": item["uuid"], "status": final_status})

            # Step 8: Done
            self._push("progress", {
                "pct": 100,
                "label": "Complete!",
                "current_item": "",
            })
            self._push("status", {
                "text": "All done!",
                "sub": f"Sold {stats['sold']} item(s) for ~est. {stats['total_stubs']:,} stubs",
                "banner_class": "done"
            })
            self._log(f"Finished! Sold {stats['sold']}, Failed {stats['failed']}, "
                      f"~est. {stats['total_stubs']:,} stubs earned", "success")

        except KeyboardInterrupt:
            self._log("Interrupted by user", "error")
        except Exception as e:
            self._log(f"Error: {e}", "error")
            import traceback
            traceback.print_exc()
        finally:
            if self.seller:
                self.seller.cleanup()


def main():
    parser = argparse.ArgumentParser(
        description="MLB The Show 26 - Auto Duplicate Seller (Web UI)",
    )
    parser.add_argument(
        "--sell-mode",
        choices=["market", "quick"],
        default="market",
        help="Sell mode: 'market' or 'quick' (default: market)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=5000,
        help="Port for the web dashboard (default: 5000)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and display duplicates in the dashboard without actually selling them",
    )
    args = parser.parse_args()

    print(f"[*] Starting MLB The Show 26 Duplicate Seller (Web UI)")
    if args.dry_run:
        print(f"[*] DRY RUN mode — no items will be sold")
    print(f"[*] Dashboard will open at http://localhost:{args.port}")
    print()

    ui = WebUISeller(sell_mode=args.sell_mode, port=args.port, dry_run=args.dry_run)
    ui.run()


if __name__ == "__main__":
    main()
