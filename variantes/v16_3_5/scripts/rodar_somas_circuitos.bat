@echo off
chcp 65001 > nul
rem Somas de circuitos (restricoes de intercambio do deck: EXPN CA, NNSE->SE, EXPNE, NE->SE...):
rem composicao, limites por mes e patamar, fluxo, horas no limite, curvas de permanencia e o
rem vertimento por restricao eletrica do lado preso nas horas em que a soma esta no limite.
rem Para o vertimento coincidente, rode antes a etapa 6 (rodar_gargalo.bat) para o mesmo caso.
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com sumcir e cmgsuc .hdr/.bin e, se houver, lscsup e
echo lscinf .hdr/.bin; e os arquivos csumcirc.dat, sumcircelements.dat, sumcircub_b004m.dat,
echo sumcirclb_b004m.dat, hrbmap04.dat, dcirc.dat, dtrans.dat, ddcline.dat do deck) e tecle Enter:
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
echo Conferir tambem a soma pelos fluxos de cada circuito (le acline_flow e transformer_flow,
echo varios GB, demora bem mais)? Digite S para sim, ou so Enter para nao:
set CIRC=
set /p CIRC=Conferir pelos circuitos (S/Enter):
set OPC=
if /i "%CIRC%"=="S" set OPC=--circuitos

python somas_circuitos.py "%CASO%" --ano %ANO% %OPC%
if errorlevel 1 (
    echo.
    echo Algo deu errado. Copie as mensagens acima e envie para analise.
)
echo.
pause
