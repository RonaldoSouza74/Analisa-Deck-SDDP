@echo off
chcp 65001 > nul
rem Sensibilidade do CMO de referencia: refaz a classificacao restricao eletrica x restricao energetica da etapa 6 com o CMO do
rem SIN ponderado pela demanda das barras (em vez da mediana) e compara; e mostra o CMO de cada estado
rem com tres medias: simples, ponderada pela demanda e ponderada pelo vertimento.
rem Nao altera a etapa 6: grava em resultados_uf_v16_3_4\sensibilidade_cmo.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com cmgbus, demxba, vergnd e, se houver, envetu .hdr/.bin)
echo e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Ano a analisar (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

set OPC=
if not exist "%CASO%\resultados_uf_v16_3_4\sensibilidade_cmo\cmo_ponderacoes.csv" goto rodar
echo.
echo Os resultados desta analise ja existem para este caso. Digite S para so refazer os
echo graficos (um minuto, sem ler os .bin), ou so Enter para refazer tudo:
set SO=
set /p SO=So os graficos (S/Enter): 
if /i "%SO%"=="S" set OPC=--so-graficos
:rodar
python sensibilidade_cmo.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
