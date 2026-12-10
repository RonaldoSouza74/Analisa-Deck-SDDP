@echo off
chcp 65001 > nul
rem Copia um caso SDDP do servidor (WinSCP) EM PARTES, do tamanho do espaco livre no destino, e lembra
rem o que ja foi copiado. Feito para levar o caso por uma pasta do OneDrive ate outro computador:
rem   1. rode este .bat: ele copia o deck, os .hdr e os .bin que CABEM no espaco livre;
rem   2. espere o OneDrive terminar de enviar (icone de nuvem/visto nos arquivos, sem setas azuis);
rem   3. clique com o botao direito na pasta de destino -> "Liberar espaco";
rem   4. rode este .bat de novo: ele pula o que ja foi copiado e copia a proxima parte;
rem   5. repita ate ele dizer que tudo foi copiado.
rem No outro computador: copie a pasta do OneDrive para um disco local e rode o rodar_tudo.bat de la.
rem Precisa do Python (python copiar_partes.py) e do WinSCP. Nenhuma senha fica neste arquivo.
rem Deixe este arquivo na pasta dos scripts e de dois cliques nele.

cd /d "%~dp0"
set WINSCP=
set WOPC=
rem 1) instalacoes comuns
for %%D in ("%ProgramFiles(x86)%\WinSCP" "%ProgramFiles%\WinSCP" "%LOCALAPPDATA%\Programs\WinSCP" "%USERPROFILE%\Desktop\WinSCP" "%USERPROFILE%\Downloads\WinSCP") do if exist "%%~D\WinSCP.com" set WINSCP=%%~D\WinSCP.com
if defined WINSCP goto achou_winscp
rem 2) no PATH
for /f "delims=" %%F in ('where WinSCP.com 2^>nul') do if not defined WINSCP set WINSCP=%%F
if defined WINSCP goto achou_winscp
rem 3) pelo registro do Windows (onde o WinSCP foi instalado)
for %%K in (HKCU HKLM) do for /f "tokens=2,*" %%A in ('reg query "%%K\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\WinSCP.exe" /ve 2^>nul ^| find "REG_"') do if not defined WINSCP set WEXE=%%~B
if defined WEXE for %%F in ("%WEXE%") do if exist "%%~dpFWinSCP.com" set WINSCP=%%~dpFWinSCP.com
if defined WINSCP goto achou_winscp
for /f "tokens=2,*" %%A in ('reg query "HKCU\SOFTWARE\Martin Prikryl\WinSCP 2\Configuration\Interface" /v "ExecutablePath" 2^>nul ^| find "REG_"') do set WEXE=%%~B
if defined WEXE for %%F in ("%WEXE%") do if exist "%%~dpFWinSCP.com" set WINSCP=%%~dpFWinSCP.com
if defined WINSCP goto achou_winscp
echo.
echo Nao achei o WinSCP sozinho. Para achar o caminho:
echo   1. clique com o botao direito no atalho do WinSCP ^(menu Iniciar ou area de trabalho^);
echo   2. escolha "Abrir local do arquivo" ^(se abrir a pasta do atalho, repita no atalho que aparecer^);
echo   3. copie o endereco da pasta que abrir ^(barra de endereco do Explorador^).
echo Cole aqui o caminho da PASTA do WinSCP, ou do WinSCP.com ou do WinSCP.exe, e tecle Enter:
set /p WINSCP=WinSCP: 
set WINSCP=%WINSCP:"=%
if exist "%WINSCP%\WinSCP.com" set WINSCP=%WINSCP%\WinSCP.com
if exist "%WINSCP%\WinSCP.exe" if not exist "%WINSCP%\WinSCP.com" set WINSCP=%WINSCP%\WinSCP.exe
for %%F in ("%WINSCP%") do if /i "%%~xF"==".exe" if exist "%%~dpFWinSCP.com" set WINSCP=%%~dpFWinSCP.com
for %%F in ("%WINSCP%") do if /i "%%~xF"==".exe" set WOPC=/console
if not exist "%WINSCP%" (
    echo ERRO: nao achei %WINSCP%
    pause
    exit /b 1
)
:achou_winscp
echo Usando: %WINSCP%
echo.
echo Digite o NOME da sessao salva no WinSCP (ex.: ronaldo.souza@c4n01.epe.lan) e tecle Enter:
set SESSAO=
set /p SESSAO=Sessao: 
set SESSAO=%SESSAO:"=%
echo.
echo Cole o caminho da pasta do caso NO SERVIDOR (como aparece no WinSCP, com barras /) e tecle Enter:
set ORIG=
set /p ORIG=Pasta no servidor: 
set ORIG=%ORIG:"=%
echo.
echo Cole o caminho da pasta de DESTINO (ex.: C:\Users\seu.usuario\OneDrive - empresa\PDE2036_2030):
set DEST=
set /p DEST=Destino: 
set DEST=%DEST:"=%
if not exist "%DEST%" mkdir "%DEST%"
echo.
echo Quantos GB deixar livres no disco, de folga (Enter = 10):
set FOLGA=
set /p FOLGA=Folga em GB: 
if "%FOLGA%"=="" set FOLGA=10

set TAG=%RANDOM%
set LISTA=%TEMP%\lista_winscp_%TAG%.xml
set SEL=%TEMP%\selecao_winscp_%TAG%.txt
set SCR=%TEMP%\copiar_partes_%TAG%.txt
echo.
echo ATENCAO: o WinSCP vai conectar DUAS vezes (primeiro so para ver o tamanho dos arquivos, depois para
echo copiar). Em cada uma ele pode perguntar da chave do servidor ^(responda Y e Enter^) e pede a sua
echo senha. Responda LOGO: o servidor desiste se a resposta demorar uns 2 minutos.
echo.
echo [1 de 2] Lendo a lista de arquivos do servidor...
> "%SCR%" echo option batch off
>> "%SCR%" echo option confirm off
>> "%SCR%" echo open "%SESSAO%"
>> "%SCR%" echo ls "%ORIG%"
>> "%SCR%" echo exit
"%WINSCP%" %WOPC% /script="%SCR%" /xmllog="%LISTA%" /log="%DEST%\copiar_caso_winscp_lista.log"
if errorlevel 1 (
    echo ERRO ao listar a pasta no servidor. Veja %DEST%\copiar_caso_winscp_lista.log
    goto fim_erro
)
python copiar_partes.py planejar "%LISTA%" "%DEST%" %FOLGA% "%SEL%"
set COD=%errorlevel%
if "%COD%"=="4" goto tudo_copiado
if "%COD%"=="3" goto sem_espaco
if not "%COD%"=="0" goto fim_erro
set /p MASK=<"%SEL%"
echo.
echo [2 de 2] Copiando o deck, os .hdr e os .bin desta parte (pode levar horas)...
> "%SCR%" echo option batch off
>> "%SCR%" echo option confirm off
>> "%SCR%" echo option reconnecttime 600
>> "%SCR%" echo open "%SESSAO%"
>> "%SCR%" echo get -neweronly -filemask="*.dat;*.hdr|*/" "%ORIG%/*" "%DEST%\"
>> "%SCR%" echo get -neweronly -resumesupport=on -filemask="%MASK%|*/" "%ORIG%/*" "%DEST%\"
>> "%SCR%" echo exit
"%WINSCP%" %WOPC% /script="%SCR%" /log="%DEST%\copiar_caso_winscp.log"
set COD=%errorlevel%
python copiar_partes.py registrar "%LISTA%" "%DEST%"
if not "%COD%"=="0" (
    echo.
    echo A copia parou com erro ^(codigo %COD%^). Rode de novo para continuar ^(o que ja foi copiado e pulado^).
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
echo ============================================================
echo  Tudo copiado: o deck, os .hdr e todos os .bin do caso estao em
echo     %DEST%
echo  No outro computador, copie essa pasta para um disco local e rode o rodar_tudo.bat.
echo ============================================================
goto fim

:fim_erro
del "%SCR%" "%SEL%" 2> nul
echo.
pause
exit /b 1

:fim
del "%SCR%" "%SEL%" "%LISTA%" 2> nul
echo.
pause
exit /b 0
