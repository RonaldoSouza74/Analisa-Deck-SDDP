@echo off
chcp 65001 > nul
rem Motivo da restricao por elemento da rede, no formato do painel do ONS (etapa 20):
rem cada MWh vertido vai para UM motivo (linha, transformador ou soma de circuitos no limite), em MWmed.
rem v16_3_1: separa a CAPACIDADE DE CONEXAO (trafo ou linha radial so de geracao) da confiabilidade da rede
rem e grava as usinas atribuidas a cada elemento (motivo_restricao_usinas_por_elemento.csv).
rem Le cmgbus, vergnd, acline_flow, transformer_flow, sumcir/cmgsuc e demxba: leva o tempo parecido com o da etapa 7.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com os .hdr/.bin) e tecle Enter:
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
echo Tecnologias: Enter = eolica e fotovoltaica (como o painel do ONS); T = todas as renovaveis
set TEC=
set /p TEC=Tecnologias: 
set OPC=--tecnologias eolica_solar
if /i "%TEC%"=="T" set OPC=--tecnologias todas

python motivo_restricao.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
