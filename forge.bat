@echo off
rem Short launcher. Uses tinyllama by default; override with:  set FORGE_MODEL=mistral
cd /d "%~dp0"
if "%FORGE_MODEL%"=="" set FORGE_MODEL=tinyllama
if "%FORGE_JUDGE_MODEL%"=="" set FORGE_JUDGE_MODEL=tinyllama

if "%1"=="" goto ui
if /i "%1"=="hr"     goto hr
if /i "%1"=="spares" goto spares
if /i "%1"=="chat"   goto chat
if /i "%1"=="ui"     goto ui
if /i "%1"=="run"    goto run
goto help

:hr
python -m forgeai run --brief-file demos/hr/brief.txt --docs demos/hr/docs --out runs/hr_%FORGE_MODEL% --name hr_assistant %2 %3 %4
goto end

:spares
python -m forgeai run --brief-file demos/spares/brief.txt --docs demos/spares/docs --out runs/spares_%FORGE_MODEL% --name spares_assistant %2 %3 %4
goto end

:chat
rem forge chat hr   |  forge chat spares
python -m runner.chat runs/%2_%FORGE_MODEL%/agent_definition.yaml --docs demos/%2/docs --debug
goto end

:ui
python -m streamlit run app.py
goto end

:run
rem forge run "brief text" path\to\docs outfolder
python -m forgeai run --brief %2 --docs %3 --out %4 --name agent %5 %6
goto end

:help
echo Usage:
echo   forge hr [--fast]        build the HR demo agent
echo   forge spares [--fast]    build the ship-spares demo agent
echo   forge chat hr            chat with the built agent (or: spares)
echo   forge ui                 open the web UI
echo   forge run "brief" docs out [--fast]   your own brief and docs
echo Model: %FORGE_MODEL% (judge: %FORGE_JUDGE_MODEL%). Change with: set FORGE_MODEL=mistral
:end
