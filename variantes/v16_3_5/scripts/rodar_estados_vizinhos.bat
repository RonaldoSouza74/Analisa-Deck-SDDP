@echo off
chcp 65001 > nul
rem Estado x vizinhos: (a) diferenca de CMO de cada estado para cada vizinho e para o SIN;
rem (b) fluxo real em cada divisa (soma dos fluxos dos circuitos que cruzam a divisa) x capacidade.
rem Rode antes as etapas 2 (rodar_limites.bat) e 6 (rodar_gargalo.bat) para o mesmo caso.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com a pasta resultados_uf_v16_3_5 das etapas 2 e 6 e, para o
echo fluxo, acline_flow, transformer_flow e dclink .hdr/.bin) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030
echo.
echo Fazer tambem o fluxo real em cada divisa (le acline_flow e transformer_flow, varios GB,
echo demora)? Enter = sim; digite N para fazer so a diferenca de CMO:
set FLX=
set /p FLX=Fluxo por divisa (Enter/N): 
set OPC=
if /i "%FLX%"=="N" set OPC=--sem-fluxo

python estados_vizinhos.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
