@echo off
chcp 65001 > nul
rem Classificacao do vertimento em duas etapas:
rem   1) CMO da barra da usina x CMO do SIN ponderado pela demanda -> restricao eletrica por rede
rem   2) para o resto: soma de circuitos no limite com o estado do lado preso -> restricao eletrica por soma de circuitos
rem   o que sobra -> restricao energetica
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com cmgbus, demxba, vergnd, envetu, sumcir e cmgsuc .hdr/.bin
echo e os arquivos csumcirc.dat, sumcircelements.dat, sumcircub_b004m.dat, sumcirclb_b004m.dat e
echo hrbmap??.dat do deck) e tecle Enter:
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
if not exist "%CASO%\resultados_uf_v16_3_5\classificacao_vertimento\classificacao_resumo.csv" goto rodar
echo.
echo Os resultados desta analise ja existem para este caso. Digite S para so refazer os
echo graficos (um minuto, sem ler os .bin), ou so Enter para refazer tudo:
set SO=
set /p SO=So os graficos (S/Enter): 
if /i "%SO%"=="S" set OPC=--so-graficos
:rodar
python classificacao_vertimento.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
