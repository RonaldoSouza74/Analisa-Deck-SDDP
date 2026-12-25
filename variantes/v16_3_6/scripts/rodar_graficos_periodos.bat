@echo off
chcp 65001 > nul
rem Graficos dos slides principais nas horas escolhidas (etapa 22): resumo do SIN, tecnologia mes a mes,
rem tipo de curtailment por mes, subsistema e estado, hidreletricas que mais vertem.
rem So le os CSVs das etapas 14 e 20: leva menos de um minuto. Rode depois do rodar_tudo.bat.
rem Deixe este arquivo na mesma pasta dos scripts .py e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (a que tem a pasta resultados_uf_v16_3_6) e tecle Enter:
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
echo Horas (1 a 24, hora 19 = das 18h as 19h). Exemplos: 19   ou   18-22   ou   13 18-22
echo Enter = as escolhidas no rodar_tudo.bat deste caso (ou 13 19).
echo ATENCAO: os mapas e o motivo da restricao usam as horas da ultima rodada das etapas 14 a 20.
set HORAS=
set /p HORAS=Horas: 
if defined HORAS set HORAS=%HORAS:"=%

if defined HORAS (python graficos_periodos.py "%CASO%" --ano %ANO% --horas "%HORAS%") else (python graficos_periodos.py "%CASO%" --ano %ANO%)
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
) else (
    echo.
    echo Os graficos estao em  %CASO%\resultados_uf_v16_3_6\periodos
)
echo.
pause
