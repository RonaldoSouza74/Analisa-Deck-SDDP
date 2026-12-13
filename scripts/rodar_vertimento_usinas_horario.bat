@echo off
chcp 65001 > nul
rem Vertimento de cada usina renovavel e de cada barra, HORA A HORA (refaz so a parte do vergnd da etapa 1).
rem Gera em <caso>\resultados_uf: vergnd_usina_horario.csv (uma coluna por usina, com a barra no nome),
rem vergnd_barra_horario.csv (uma coluna por barra) e vergnd_usinas_barras.csv (usina, barra, estado,
rem subsistema, tecnologia e total). Tambem regrava os outros arquivos do vergnd da etapa 1 (iguais aos de antes).
rem Le o vergnd.bin inteiro: poucos minutos no disco local, uns 40 minutos pela rede.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo ===== VERSAO SEM GD: a MMGD/OMGD fica FORA do vertimento (para incluir, use o pacote COM GD) =====
echo.
echo Cole o caminho da pasta do caso SDDP (com o vergnd.hdr/.bin) e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
echo.
echo Valores hora a hora: Enter = media dos cenarios; ou digite o numero de um cenario (ex.: 1):
set CEN=
set /p CEN=Cenario: 
if "%CEN%"=="" set CEN=0

python agrega_saidas_uf.py "%CASO%" --arquivos vergnd --cenario-usinas %CEN%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
