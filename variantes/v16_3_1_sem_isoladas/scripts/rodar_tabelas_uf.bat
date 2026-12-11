@echo off
chcp 65001 > nul
rem Refaz as tabelas de estado (UF) a partir de um deck SDDP: barras_uf.csv, usinas_renovaveis_uf.csv,
rem conexoes_usinas_uf.csv, cargas_uf.csv e resumo_uf.csv. Use quando trocar de deck (barras ou usinas novas).
rem As tabelas atuais sao guardadas antes na pasta tabelas_anteriores.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do DECK (com dbus.dat, dcirc.dat, busconnection.dat, cgnd??.dat,
echo chidro??.dat, ctermi??.dat, sistem.dat...) e tecle Enter:
set DECK=
set /p DECK=Pasta do deck: 
set DECK=%DECK:"=%
if not exist "%DECK%\dbus.dat" (
    echo.
    echo ERRO: nao achei dbus.dat em %DECK%
    echo Confira o caminho e rode de novo.
    pause
    exit /b 1
)

if not exist "%~dp0tabelas_anteriores" mkdir "%~dp0tabelas_anteriores"
for %%t in (barras_uf.csv usinas_renovaveis_uf.csv conexoes_usinas_uf.csv cargas_uf.csv resumo_uf.csv) do (
    if exist "%~dp0%%t" copy /y "%~dp0%%t" "%~dp0tabelas_anteriores\" > nul
)
echo.
echo Tabelas atuais guardadas em: %~dp0tabelas_anteriores
echo Gerando as tabelas novas...

python barras_uf.py "%DECK%" "%~dp0."
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
    echo As tabelas anteriores continuam em tabelas_anteriores.
) else (
    echo.
    echo Pronto. Tabelas novas nesta pasta: barras_uf.csv, usinas_renovaveis_uf.csv,
    echo conexoes_usinas_uf.csv, cargas_uf.csv e resumo_uf.csv.
)
echo.
pause
