@echo off
chcp 65001 > nul
rem Copia de um caso SDDP so o que os programas usam, para rodar no disco local (bem mais rapido
rem que pela rede). Copia:
rem   - todos os arquivos que nao sao .bin, de ate 3 GB (deck .dat, todos os .hdr...);
rem   - so os .bin que os programas leem (lista abaixo), inclusive o gergnd.bin da etapa 1 e pothid/qturbi/qverti da etapa 15.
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
if exist "%ORIG%\*.wrk" (
    echo.
    echo ATENCAO: a pasta de origem tem arquivos temporarios do SDDP ^(*.wrk^). Isso indica que o SDDP
    echo pode estar RODANDO nesta pasta agora, gravando os .bin. Copiar agora pode trazer resultados
    echo incompletos ou misturados. Confirme com quem roda o SDDP antes de continuar.
    echo.
    set CONT=
    set /p CONT=Continuar mesmo assim? ^(S/N^): 
)
if exist "%ORIG%\*.wrk" if /i not "%CONT%"=="S" exit /b 1
echo.
echo Cole o caminho da pasta de DESTINO no disco local (ex.: C:\Casos\PDE_2036_rede_2026).
echo Se nao existir, ela sera criada:
set DEST=
set /p DEST=Destino: 
set DEST=%DEST:"=%
echo.
set ARQS=gergnd.bin vergnd.bin businj.bin bus_inj.bin cmgbus.bin acline_flow.bin transformer_flow.bin interc.bin envetu.bin gerhid.bin gerter.bin demxba.bin cmgsuc.bin cmglnk.bin sumcir.bin lscsup.bin lscinf.bin dclink.bin gerbat.bin batstg.bin batstgi.bin bus_losses.bin pothid.bin qturbi.bin qverti.bin
echo Conferindo o espaco livre no disco de destino...
powershell -NoProfile -Command "$o='%ORIG%'; $d='%DEST%'; $n='gergnd.bin','vergnd.bin','businj.bin','bus_inj.bin','cmgbus.bin','acline_flow.bin','transformer_flow.bin','interc.bin','envetu.bin','gerhid.bin','gerter.bin','demxba.bin','cmgsuc.bin','cmglnk.bin','sumcir.bin','lscsup.bin','lscinf.bin','dclink.bin','gerbat.bin','batstg.bin','batstgi.bin','bus_losses.bin','pothid.bin','qturbi.bin','qverti.bin'; New-Item -ItemType Directory -Force -Path $d | Out-Null; $prec=0; $reuso=0; $ok=0; $maior=0; foreach($x in $n){$f=Join-Path $o $x; if(-not (Test-Path $f)){continue}; $a=Get-Item $f; if($a.Length -gt $maior){$maior=$a.Length}; $g=Join-Path $d $x; if(Test-Path $g){$b=Get-Item $g; if($b.Length -eq $a.Length -and $b.LastWriteTime -eq $a.LastWriteTime){$ok+=$a.Length; continue}; $reuso+=$b.Length}; $prec+=$a.Length}; $folga=15GB; $drv=[System.IO.DriveInfo]::new([System.IO.Path]::GetPathRoot((Resolve-Path $d).Path)); $livre=$drv.AvailableFreeSpace + $reuso; Write-Host ('  disco de destino: {0}  formato: {1}' -f $drv.Name,$drv.DriveFormat); if($drv.DriveFormat -eq 'FAT32' -and $maior -ge 4GB){Write-Host ('  O disco esta em FAT32, que nao aceita arquivos maiores que 4 GB (o maior .bin tem {0:N0} GB).' -f ($maior/1GB)); exit 2}; Write-Host ('  .bin a copiar: {0:N0} GB (ja copiados por inteiro: {1:N0} GB) + 15 GB de folga para o deck e os resultados' -f ($prec/1GB),($ok/1GB)); Write-Host ('  livre no disco de destino: {0:N0} GB (contando os arquivos incompletos, que serao substituidos)' -f ($livre/1GB)); if(($prec+$folga) -gt $livre){Write-Host ('  FALTAM cerca de {0:N0} GB.' -f (($prec+$folga-$livre)/1GB)); exit 1} else {exit 0}"
if errorlevel 2 goto fat32
if errorlevel 1 goto sem_espaco
echo   Espaco suficiente.
echo.
echo [1 de 2] Copiando o deck e os .hdr (sem os .bin e sem a pasta resultados_uf)...
rem arquivos temporarios do SDDP (*.wrk, *.tmp, format.fmt...) ficam de fora: somem durante a copia
robocopy "%ORIG%" "%DEST%" /E /XF *.bin *.wrk *.tmp *.fmt *.lck /XD resultados_uf /MAX:3000000000 /R:2 /W:5 /NP /NFL /NDL
if errorlevel 8 (
    echo.
    echo AVISO: alguns arquivos pequenos nao foram copiados ^(mensagens acima^). Sigo para os .bin;
    echo se faltar algum arquivo do deck, a etapa que precisar dele avisa no rodar_tudo.bat.
)
echo.
echo [2 de 2] Copiando so os .bin usados pelos programas (pode levar algumas horas)...
robocopy "%ORIG%" "%DEST%" %ARQS% /R:2 /W:5 /NFL /NDL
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

:fat32
echo.
echo O disco de destino esta formatado em FAT32: ele nao aceita arquivos maiores que 4 GB, e o
echo Windows mostra isso como "Espaco insuficiente no disco" mesmo com espaco livre.
echo   - escolha outro disco de destino formatado em NTFS (ex.: C:\ ou D:\), ou
echo   - converta o disco para NTFS sem apagar os dados: abra o Prompt de Comando como
echo     administrador e rode  convert E: /fs:ntfs  (troque E: pela letra do disco).
echo Nada foi copiado nesta tentativa.
echo.
pause
exit /b 1

:sem_espaco
echo.
echo Nao ha espaco suficiente no disco de destino. Nada foi copiado nesta tentativa.
echo (Se as linhas com os GB nao apareceram acima, a conferencia falhou: envie esta tela.)
echo   - libere espaco (ou apague o que sobrou de uma copia anterior que deu erro), ou
echo   - escolha como destino outro disco (ex.: D:\ ou um HD externo USB 3.0 com espaco).
echo.
pause
exit /b 1

:erro
echo.
echo Algo deu errado na copia (disco cheio? caminho errado? rede caiu?).
echo Copie as mensagens acima e envie para analise. Pode rodar de novo: o robocopy
echo continua de onde parou e nao copia de novo o que ja esta igual no destino.
echo.
pause
exit /b 1
