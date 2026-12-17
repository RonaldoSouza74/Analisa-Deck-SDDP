@echo off
chcp 65001 > nul
rem Copia um caso SDDP de uma pasta do Windows (ex.: \\C4N01\publico\...\caso) EM PARTES, do tamanho do
rem espaco livre no destino, e lembra o que ja foi copiado. Feito para levar o caso por uma pasta do
rem OneDrive ate outro computador:
rem   1. rode este .bat: ele copia o deck, os .hdr e os .bin que CABEM no espaco livre;
rem   2. espere o OneDrive terminar de enviar (icone de nuvem/visto nos arquivos, sem setas azuis);
rem   3. clique com o botao direito na pasta de destino -> "Liberar espaco";
rem   4. rode este .bat de novo: ele pula o que ja foi copiado e copia a proxima parte;
rem   5. repita ate ele dizer que tudo foi copiado.
rem No outro computador: copie a pasta do OneDrive para um disco local e rode o rodar_tudo.bat de la.
rem A memoria do que ja foi copiado fica em <destino>\copiados_winscp.txt. Se a copia for interrompida
rem (ex.: falta de energia), rode de novo com as mesmas respostas: ele continua o arquivo de onde parou.
rem Precisa do Python (python copiar_partes.py). Deixe este arquivo na pasta dos scripts e de dois cliques nele.

cd /d "%~dp0"
if not exist "%~dp0copiar_partes.py" (
    echo ERRO: o copiar_partes.py precisa estar na mesma pasta deste .bat.
    pause
    exit /b 1
)
echo.
echo Cole o caminho da pasta do caso de ORIGEM (ex.: \\C4N01\publico\...\PDE_2036_curtailment_rede_2030)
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
    echo ATENCAO: a pasta de origem tem arquivos temporarios do SDDP ^(*.wrk^): o SDDP pode estar RODANDO
    echo nela agora. Confirme com quem roda o SDDP antes de continuar.
    set CONT=
    set /p CONT=Continuar mesmo assim? ^(S/N^): 
)
if exist "%ORIG%\*.wrk" if /i not "%CONT%"=="S" exit /b 1
echo.
echo Cole o caminho da pasta de DESTINO (ex.: C:\Users\seu.usuario\OneDrive - empresa\PDE2036_2030).
echo Se nao existir, ela sera criada:
set DEST=
set /p DEST=Destino: 
set DEST=%DEST:"=%
if not exist "%DEST%" mkdir "%DEST%"
echo.
echo Quantos GB deixar livres no disco, de folga (Enter = 10):
set FOLGA=
set /p FOLGA=Folga em GB: 
if "%FOLGA%"=="" set FOLGA=10
set SEL=%TEMP%\selecao_partes_%RANDOM%.txt

echo.
python copiar_partes.py planejar "%ORIG%" "%DEST%" %FOLGA% "%SEL%"
set COD=%errorlevel%
if "%COD%"=="4" goto tudo_copiado
if "%COD%"=="3" goto sem_espaco
if not "%COD%"=="0" goto fim_erro
set /p ARQS=<"%SEL%"

echo.
echo [1 de 2] Copiando o deck e os .hdr (sem os .bin, sem a pasta resultados_uf e sem temporarios)...
robocopy "%ORIG%" "%DEST%" /E /XF *.bin *.wrk *.tmp *.fmt *.lck /XD resultados_uf /MAX:3000000000 /R:2 /W:5 /NP /NFL /NDL
if errorlevel 8 (
    echo AVISO: alguns arquivos pequenos nao foram copiados ^(mensagens acima^). Sigo para os .bin.
)
echo.
echo [2 de 2] Copiando os .bin desta parte (pode levar horas): %ARQS%
rem /Z = modo reiniciavel: se a copia for interrompida (ex.: falta de energia), continua o arquivo de
rem onde parou em vez de recomeca-lo
robocopy "%ORIG%" "%DEST%" %ARQS% /Z /R:2 /W:5 /NFL /NDL
set RC=%errorlevel%
python copiar_partes.py registrar "%ORIG%" "%DEST%"
if %RC% GEQ 8 (
    echo.
    echo A copia de algum .bin falhou ^(mensagens acima^). Rode de novo para continuar: o que ja foi
    echo copiado por inteiro e pulado.
    goto fim_erro
)
echo.
echo ============================================================
echo  Parte copiada. Para continuar:
echo   1. espere o OneDrive terminar de enviar os arquivos ^(sem setas azuis nos icones^);
echo   2. botao direito na pasta de destino -^> "Liberar espaco";
echo   3. rode este .bat de novo com as mesmas respostas.
echo ============================================================
goto fim

:sem_espaco
echo.
echo ============================================================
echo  Nao ha espaco livre para o proximo arquivo. Espere o OneDrive terminar de enviar, use
echo  "Liberar espaco" na pasta de destino ^(botao direito^) e rode este .bat de novo.
echo ============================================================
goto fim

:tudo_copiado
echo.
echo [deck e .hdr] Conferindo o deck e os .hdr...
robocopy "%ORIG%" "%DEST%" /E /XF *.bin *.wrk *.tmp *.fmt *.lck /XD resultados_uf /MAX:3000000000 /R:2 /W:5 /NP /NFL /NDL > nul
echo.
echo ============================================================
echo  Tudo copiado: o deck, os .hdr e todos os .bin do caso estao em
echo     %DEST%
echo  No outro computador, copie essa pasta para um disco local e rode o rodar_tudo.bat de la.
echo ============================================================
goto fim

:fim_erro
del "%SEL%" 2> nul
echo.
pause
exit /b 1

:fim
del "%SEL%" 2> nul
echo.
pause
exit /b 0
