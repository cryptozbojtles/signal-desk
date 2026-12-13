#!/usr/bin/env python3
"""Assemble the Pages site: index.html (given source) + desk.html + brief.json + state copies. Usage: assemble_site.py INDEX_SRC SITE_DIR"""
import os, sys, shutil, subprocess
H=os.path.dirname(os.path.abspath(__file__)); src,site=sys.argv[1],sys.argv[2]
os.makedirs(site,exist_ok=True)
html=open(src,encoding="utf-8").read()
LINK='<a id="paper-desk-link" href="desk.html" style="position:fixed;right:14px;bottom:14px;z-index:70;background:#9b5cff;color:#fff;padding:8px 12px;border-radius:10px;font:600 13px system-ui;text-decoration:none;box-shadow:0 4px 16px #0008">Paper Desk (7 agents) &rarr;</a>'
if "paper-desk-link" not in html: html=html.replace("</body>",LINK+"</body>",1)
open(os.path.join(site,"index.html"),"w",encoding="utf-8").write(html)
shutil.copy(os.path.join(site,"index.html"),os.path.join(site,"signal-desk.html"))
subprocess.run([sys.executable,os.path.join(H,"build_page.py"),os.path.join(site,"desk.html")],check=True)
st=os.path.join(H,"state")
if os.path.exists(os.path.join(st,"brief.json")): shutil.copy(os.path.join(st,"brief.json"),os.path.join(site,"brief.json"))
if os.path.isdir(st): shutil.copytree(st,os.path.join(site,"paper-desk","state"),dirs_exist_ok=True)
print("site assembled:",sorted(os.listdir(site)))
