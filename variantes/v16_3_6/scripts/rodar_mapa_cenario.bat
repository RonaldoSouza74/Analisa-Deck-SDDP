@echo off
chcp 65001 > nul
rem Mapa de um cenario (v16_3_4): montante de vertimento (GWh) e MW medio de UM cenario, por estado e por subsistema.
rem Deixe este arquivo na mesma pasta dos programas (.py) e das tabelas (.csv) e de dois cliques nele.
rem (Este arquivo precisa ter quebras de linha do Windows, CR+LF.)

cd /d "%~dp0"
echo.
echo ===== MAPA DE UM CENARIO: montante de vertimento num mes ou no ano, num dia ou em todos, numa hora ou intervalo =====
echo.
echo Cole o caminho da pasta do caso SDDP e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2036):
set ANO=
set /p ANO=Ano: 
if "%ANO%"=="" set ANO=2036
echo.
echo Depois de preparar a rede (cerca de 1 minuto), ele pergunta. Para sair, so Enter.
echo.
echo   Cenario  1 a 100, ou varios: 1 50 100 (um conjunto de mapas para cada um)
echo   Mes      1 a 12, ou A = o ano inteiro
echo   Dia      1 a 31, ou T = todos os dias do mes
echo   Horas    13, ou 12-15 (das 11h as 15h), ou 12-15 18-21, ou T = as 24 horas
echo.
echo Nao e media dos cenarios: e o que o SDDP deu naquele cenario. A media esta nos mapas da etapa 18.
echo Resultados em %CASO%\resultados_uf_v16_3_6\mapas_cenario
echo.
python mapa_cenario.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
