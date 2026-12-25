@echo off
chcp 65001 > nul
rem Compara a classificacao do vertimento (etapa 14) da v16_3 com a da v16_3_1 no mesmo caso,
rem com a parte da geracao distribuida (GD) em cada classe. Le so CSVs: leva segundos.
rem Ordem: 1) GUARDAR a classificacao da v16_3 (antes de rodar a etapa 14 da v16_3_1);
rem        2) rodar a etapa 14 da v16_3_1;  3) COMPARAR.
rem Deixe este arquivo na mesma pasta dos scripts .py e de dois cliques nele.

cd /d "%~dp0"
echo.
echo ===== Comparacao da classificacao: v16_3 x v16_3_1 =====
echo.
echo Cole o caminho da pasta do caso SDDP (a que tem a pasta resultados_uf_v16_3_5) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo O que fazer?
echo   G = GUARDAR a classificacao da v16_3 que esta em resultados_uf_v16_3_5 (faca ANTES da etapa 14 da v16_3_1)
echo   S = GUARDAR substituindo uma copia que ja exista
echo   C = COMPARAR (depois de rodar a etapa 14 da v16_3_1)
set OPC=
set /p OPC=Opcao (G, S ou C): 
if /i "%OPC%"=="G" python comparar_versoes.py "%CASO%" --guardar
if /i "%OPC%"=="S" python comparar_versoes.py "%CASO%" --guardar --substituir
if /i "%OPC%"=="C" python comparar_versoes.py "%CASO%"
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
