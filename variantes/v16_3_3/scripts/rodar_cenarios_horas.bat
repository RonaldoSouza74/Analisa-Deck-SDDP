@echo off
chcp 65001 > nul
rem Etapa 23: cada cenario e cada hora do dia, sem tirar a media (leva cerca de 1 hora).
rem Deixe este arquivo na mesma pasta dos programas (.py) e das tabelas (.csv) e de dois cliques nele.
rem (Este arquivo precisa ter quebras de linha do Windows, CR+LF.)

cd /d "%~dp0"
echo.
echo ===== CADA CENARIO E CADA HORA DO DIA =====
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
set OPC=
echo.
echo Enter = roda (cerca de 1 hora; se parou no meio, continua do mes que faltou)
echo R     = refaz tudo do zero
echo G     = so refaz as tabelas e figuras (minutos)
set SO=
set /p SO=Opcao: 
if /i "%SO%"=="R" set OPC=--refazer
if /i "%SO%"=="G" set OPC=--so-relatorios
python cenarios_horas.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
