@echo off
chcp 65001 > nul
rem Copia de um caso SDDP so o que os programas usam, para rodar no disco local (bem mais rapido
rem que pela rede). Copia:
rem   - todos os arquivos que nao sao .bin, de ate 3 GB (deck .dat, todos os .hdr...);
rem   - so os .bin que os programas leem (lista abaixo), inclusive o gergnd.bin da etapa 1.
rem A pasta resultados_uf da origem NAO e copiada: a analise comeca do zero no destino (rodar_tudo
rem completo, a partir da etapa 1).
rem Nao apaga nada na origem. Deixe este arquivo na pasta dos scripts e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso de ORIGEM (ex.: \\C4N01\publico\...\PDE_2036_curtailment_rede_2026)
echo e tecle Enter:
set ORIG=
set /p ORIG=Origem: 
set ORIG=%ORIG:"=%
if not exist "%ORIG%\vergnd.hdr" (
    echo.
    echo ERRO: nao achei vergnd.hdr em %ORIG%
    pause
    exit /b 1
)
echo.
echo Cole o caminho da pasta de DESTINO no disco local (ex.: C:\Casos\PDE_2036_rede_2026).
echo Se nao existir, ela sera criada:
set DEST=
set /p DEST=Destino: 
set DEST=%DEST:"=%
echo.
echo [1 de 2] Copiando o deck e os .hdr (sem os .bin e sem a pasta resultados_uf)...
robocopy "%ORIG%" "%DEST%" /E /XF *.bin /XD resultados_uf /MAX:3000000000 /R:2 /W:5 /NP /NFL /NDL
if errorlevel 8 goto erro
echo.
echo [2 de 2] Copiando so os .bin usados pelos programas (pode levar algumas horas)...
robocopy "%ORIG%" "%DEST%" vergnd.bin businj.bin bus_inj.bin cmgbus.bin acline_flow.bin transformer_flow.bin interc.bin envetu.bin gerhid.bin gerter.bin demxba.bin cmgsuc.bin cmglnk.bin sumcir.bin lscsup.bin lscinf.bin dclink.bin gerbat.bin batstg.bin batstgi.bin bus_losses.bin gergnd.bin /R:2 /W:5 /NFL /NDL
if errorlevel 8 goto erro
echo.
echo ============================================================
echo  Pronto. Agora rode o rodar_tudo.bat com a pasta do caso abaixo, desde a
echo  etapa 1 (sem pular nada):
echo     %DEST%
echo  Os resultados ficam em %DEST%\resultados_uf
echo ============================================================
echo.
pause
exit /b 0

:erro
echo.
echo Algo deu errado na copia (disco cheio? caminho errado? rede caiu?).
echo Copie as mensagens acima e envie para analise. Pode rodar de novo: o robocopy
echo continua de onde parou e nao copia de novo o que ja esta igual no destino.
echo.
pause
exit /b 1
