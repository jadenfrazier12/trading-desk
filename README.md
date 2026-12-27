cd C:\Users\hyper\Projects\trading-desk

@'
# Trading Desk AI

A local Electron + FastAPI desktop trading workstation that unifies **TradingView**, **Hyperprop**, **My Funded Futures (MFFU)**, **Lucid Trading**, and **Tradovate** into a single dark-mode terminal with an integrated **Claude Copilot** sidebar.

## Features
- **Persistent Multi-Firm Tabs:** Isolated Electron `<webview>` partitions (`persist:`) keep you signed into TradingView, Hyperprop, MFFU, Lucid, and Tradovate simultaneously.
- **Claude Copilot with Live Context:** Toggleable live account snapshot feeds your connected Hyperprop, MFFU, and Lucid balances, open positions, and pending orders directly into Claude.
- **Hyperprop 2-Step Order Ticket:** Stage limit and stop orders with optional stop-loss/take-profit levels and explicit confirmation before live submission.
- **Auto-Launch Backend & Updates:** Electron automatically starts and stops the local FastAPI server and supports auto-updates via GitHub Releases.

## Tech Stack
- **Desktop:** Electron, `electron-updater`, `electron-builder`
- **Backend:** Python, FastAPI, Uvicorn, `httpx`, Anthropic SDK

## Setup
1. Create a Python virtual environment and install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install fastapi uvicorn httpx anthropic python-dotenv
