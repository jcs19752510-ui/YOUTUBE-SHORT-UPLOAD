@echo off
rem 숏츠 업로드 콘솔 실행. 저장소 루트에서 서버를 켜고 브라우저를 연다. 창을 닫으면 서버도 꺼진다.
cd /d "%~dp0.."
set PYTHONUTF8=1
start "" http://127.0.0.1:18780
python -m uvicorn upload_console.app:app --host 127.0.0.1 --port 18780
pause
