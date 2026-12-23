@echo off
chcp 65001 > nul
rem Dias uteis x fins de semana (2 dias de menor carga de cada semana), so com dados do SDDP.
rem Deixe este arquivo na mesma pasta de analise_semana_carga.py e graficos_uf.py e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta resultados_uf_v16_3_4 (com vergnd, gergnd e businj _uf_horario.csv) e tecle Enter:
set /p PASTA=Pasta resultados_uf_v16_3_4: 
set PASTA=%PASTA:"=%
echo.
echo Cole o caminho da pasta do caso SDDP (onde estao os hrload??.dat) e tecle Enter:
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

python analise_semana_carga.py "%PASTA%" --caso "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
