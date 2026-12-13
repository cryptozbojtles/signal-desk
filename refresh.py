#!/usr/bin/env python3
"""One command refresh: python3 refresh.py  -> re-download data, rerun backtest, rebuild signal-desk.html"""
import subprocess, sys, os
H=os.path.dirname(os.path.abspath(__file__))
for step in ["fetch_data.py","backtest_sd.py","build_html.py"]:
    print("==>",step,flush=True); subprocess.run([sys.executable,os.path.join(H,step)],check=True)
print("Done:",os.path.join(H,"signal-desk.html"))
