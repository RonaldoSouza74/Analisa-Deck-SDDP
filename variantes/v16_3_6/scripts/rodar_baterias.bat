@echo off
chcp 65001 > nul
rem Baterias: carga e descarga por estado, por subsistema e no SIN, e quanto do vertimento absorvem.
rem Precisa da etapa 1 (agregacao) ja rodada para o mesmo caso; as etapas 6 e 9 separam o vertimento
rem por restricao eletrica e por restricao energetica (se nao existirem, sai so o vertimento total).
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com gerbat, batstg e batstgi .hdr/.bin e os arquivos
echo cbattery??.dat e mbattery??.dat do deck) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python baterias.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
