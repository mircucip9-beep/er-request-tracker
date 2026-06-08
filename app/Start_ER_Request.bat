@echo off
title ER Request System

cd /d "%~dp0"

echo ==========================================
echo      ER REQUEST MANAGEMENT SYSTEM
echo ==========================================
echo.
echo Starting Streamlit server...
echo.

py -m streamlit run main.py --server.address 10.104.44.36 --server.port 8501

pause
