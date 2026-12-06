@echo off
chcp 65001 > nul
rem Diagnostico das hidreletricas que mais vertem agua turbinavel: turbina livre? CMO da barra e do SIN
rem quando verte, vazoes e regras do deck que citam a usina. Rode antes a etapa 6 (rodar_gargalo.bat).
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com envetu, gerhid, cmgbus e, se houver, pothid, qturbi e qverti .hdr/.bin) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python diagnostico_hidro.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
