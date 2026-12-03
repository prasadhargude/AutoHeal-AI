"""AutoHeal AI Dashboard Launcher

Starts the unified FastAPI + React Operator Dashboard on port 8000
and automatically opens the system in your default web browser.
"""

import os
import sys
import time
import webbrowser
from pathlib import Path
import threading

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
os.chdir(str(REPO_ROOT))
os.environ["PYTHONPATH"] = str(REPO_ROOT)

def launch_browser():
    time.sleep(1.8)
    url = "http://localhost:8000"
    print(f"\n[AutoHeal AI] Opening Operator Dashboard in your browser: {url}\n")
    try:
        webbrowser.open(url)
    except Exception as e:
        print(f"[AutoHeal AI] Note: Open your browser and navigate to {url} ({e})")

if __name__ == "__main__":
    import uvicorn
    # Start thread to open browser once server is listening
    threading.Thread(target=launch_browser, daemon=True).start()
    
    print("=================================================================")
    print("AutoHeal AI — Autonomous Web Application Recovery System")
    print("Approved Title: Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis")
    print("Starting Web Dashboard on http://localhost:8000 ...")
    print("=================================================================")
    uvicorn.run("recovery_controller.api:app", host="0.0.0.0", port=8000, log_level="info")

