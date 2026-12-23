@echo off
chcp 65001 > nul
rem Conferencia automatica dos resultados: compara numeros que as etapas calculam por caminhos diferentes
rem (e rele o vergnd.bin de um mes) e diz OK / ATENCAO / FALHOU para cada verificacao.
rem Rode depois do rodar_tudo.bat. So le os CSVs (e um mes do vergnd.bin): leva poucos minutos.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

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

python conferencia.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
