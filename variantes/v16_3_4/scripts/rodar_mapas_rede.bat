@echo off
chcp 65001 > nul
rem Mapas da rede: barras com vertimento e circuitos mais carregados (etapa 19).
rem So le os CSVs das etapas 7, 14 e 20 e a rede do deck (nao le os .bin): leva menos de um minuto.
rem v16_3_1: circuitos separados em REDE e CONEXAO de usina, com o vertimento atribuido pela etapa 20.
rem A etapa 20 ja refaz estes mapas no fim; use este .bat so para refazer os mapas.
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

python mapas_rede.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
