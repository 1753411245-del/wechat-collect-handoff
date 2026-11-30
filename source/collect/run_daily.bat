@echo off
rem Daily incremental collection (read-only). Wire this to Windows Task Scheduler.
rem Put target group ids (one per line) into config\groups.txt first.
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if not exist logs mkdir logs
if not exist data mkdir data
if not exist samples mkdir samples
.venv\Scripts\python.exe collect_groups.py --out samples\groups.json >> logs\collect.log 2>&1
.venv\Scripts\python.exe collect_messages.py --groups-file config\groups.txt --out data\messages.jsonl >> logs\collect.log 2>&1
.venv\Scripts\python.exe desensitize.py --in data\messages.jsonl --out data\messages.masked.jsonl >> logs\collect.log 2>&1
echo [%date% %time%] done >> logs\collect.log
