@echo off
chcp 65001 > nul
rem Mapas do Brasil com o vertimento por estado, tipo de curtailment e tecnologia (etapa 18).
rem So le os CSVs da classificacao (etapa 14) em resultados_uf_v16_3_4 (nao le os .bin): leva segundos.
rem Rode depois das outras etapas. Deixe este arquivo na mesma pasta dos scripts .py e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (a que tem a pasta resultados_uf_v16_3_4) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python mapas_vertimento.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
