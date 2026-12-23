@echo off
chcp 65001 > nul
rem Diagnostico das termicas nas horas com vertimento por restricao energetica: geracao do SDDP x minimo obrigatorio
rem (inflexibilidade gmme04 / GerMin) x requisito de reserva (genctr). Rode antes a etapa 6 (rodar_gargalo.bat).
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com gerter .hdr/.bin e os arquivos ctermi, mtermi, gmme04, hrbmap e genctr do deck) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python diagnostico_termicas.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
