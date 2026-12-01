@echo off
chcp 65001 > nul
rem Copia de um caso SDDP so o que os programas usam, para rodar no disco local (bem mais rapido
rem que pela rede). Copia:
rem   - todos os arquivos que nao sao .bin, de ate 3 GB (deck .dat, todos os .hdr, resultados_uf...);
rem   - so os .bin que os programas leem (lista abaixo); o gergnd.bin so se a etapa 1 ainda nao foi feita.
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
echo A etapa 1 (agregacao) ja foi feita para este caso (existe resultados_uf\vergnd_uf_horario.csv)?
set GER=gergnd.bin
if exist "%ORIG%\resultados_uf\vergnd_uf_horario.csv" (
    echo   Sim: o gergnd.bin nao sera copiado.
    set GER=
) else (
    echo   Nao: o gergnd.bin tambem sera copiado, para rodar a etapa 1.
)
echo.
echo [1 de 2] Copiando o deck, os .hdr e a pasta resultados_uf (sem os .bin)...
robocopy "%ORIG%" "%DEST%" /E /XF *.bin /MAX:3000000000 /R:2 /W:5 /NP /NFL /NDL
if errorlevel 8 goto erro
echo.
echo [2 de 2] Copiando so os .bin usados pelos programas (pode levar algumas horas)...
robocopy "%ORIG%" "%DEST%" vergnd.bin businj.bin bus_inj.bin cmgbus.bin acline_flow.bin transformer_flow.bin interc.bin envetu.bin gerhid.bin gerter.bin demxba.bin cmgsuc.bin cmglnk.bin sumcir.bin lscsup.bin lscinf.bin dclink.bin gerbat.bin batstg.bin batstgi.bin bus_losses.bin %GER% /R:2 /W:5 /NFL /NDL
if errorlevel 8 goto erro
echo.
echo ============================================================
echo  Pronto. Agora rode o rodar_tudo.bat com a pasta do caso:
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
