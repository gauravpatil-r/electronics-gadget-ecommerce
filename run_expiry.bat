@echo off
cd /d D:\Projects\ElectronicsGadget

.venv\Scripts\python.exe manage.py expire_unpaid_orders >> expiry.log 2>&1