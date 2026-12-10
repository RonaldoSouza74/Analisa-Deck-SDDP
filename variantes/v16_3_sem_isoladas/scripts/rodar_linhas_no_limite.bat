@echo off
chcp 65001 > nul
rem So a etapa 7: linhas e transformadores no limite (gargalo_linhas.py), sem as etapas 6 e 8.
rem Le acline_flow, transformer_flow e cmgbus (varios GB). Se a etapa 6 (rodar_gargalo.bat) ja tiver
rem rodado, inclui o vertimento coincidente; sem ela, faz o resto e avisa.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python gargalo_linhas.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
