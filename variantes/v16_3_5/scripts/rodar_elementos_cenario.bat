@echo off
chcp 65001 > nul
rem Elementos da rede mes a mes numa hora e num cenario (v16_3_4): a tabela "Elementos da rede mes a mes" sem media dos cenarios.
rem Deixe este arquivo na mesma pasta dos programas (.py) e das tabelas (.csv) e de dois cliques nele.
rem (Este arquivo precisa ter quebras de linha do Windows, CR+LF.)

cd /d "%~dp0"
echo.
echo ===== ELEMENTOS DA REDE MES A MES: uma hora (ou intervalo) e um cenario =====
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
echo Ele pergunta:
echo   Cenario  1 a 100, ou varios: 1 50 100 (uma tabela para cada um)
echo   Horas    13 (das 12h as 13h), ou 12-15 (das 11h as 15h), ou 13 19 (as duas)
echo Cada cenario leva alguns minutos (a mesma conta da etapa 20, so nesse cenario).
echo Nao e media dos cenarios: e o que o SDDP deu naquele cenario. A media esta na etapa 20.
echo Resultados em %CASO%\resultados_uf_v16_3_5\elementos_cenario
echo.
python elementos_cenario.py "%CASO%" --ano %ANO%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
