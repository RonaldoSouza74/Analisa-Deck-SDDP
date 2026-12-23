@echo off
chcp 65001 > nul
rem Raio-x de um momento: escolha o mes, o dia, a hora (1 a 24) e o cenario (1 a 100).
rem Deixe este arquivo na mesma pasta dos programas (.py) e das tabelas (.csv) e de dois cliques nele.
rem (Este arquivo precisa ter quebras de linha do Windows, CR+LF.)

cd /d "%~dp0"
echo.
echo ===== RAIO-X DE UM MOMENTO: um mes, um dia, uma hora e um cenario =====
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
echo Depois de preparar a rede (menos de um minuto), ele pergunta o momento. Para sair, so Enter.
echo.
echo   Hora 1 a 24 e cenario 1 a 100 = um momento exato (nao e media)
echo   Hora T, cenario 50            = as 24 horas do dia no cenario 50, cada hora detalhada
echo   Hora 13, cenario T            = o mesmo dia e hora nos 100 cenarios (minutos)
echo   Hora T, cenario T             = as 24 horas do dia nos 100 cenarios (minutos)
echo.
echo Os momentos de maior vertimento estao em resultados_uf_v16_3_4\cenarios_horas\momentos_criticos.csv
echo.
python raio_x.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
