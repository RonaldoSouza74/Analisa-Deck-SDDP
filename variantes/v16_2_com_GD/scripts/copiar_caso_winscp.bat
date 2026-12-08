@echo off
chcp 65001 > nul
rem Copia um caso SDDP de um servidor acessado pelo WinSCP (SFTP/SCP) para uma pasta do Windows,
rem trazendo so o que os programas usam: o deck (.dat), todos os .hdr e os .bin da lista abaixo.
rem Usa o WinSCP.com (vem junto com o WinSCP) e uma SESSAO SALVA no WinSCP. Se a senha nao estiver
rem guardada na sessao, ele pede a senha na tela: nenhuma senha fica neste arquivo.
rem Se a copia parar, rode de novo: arquivos ja copiados e iguais sao pulados e os incompletos continuam.
rem Deixe este arquivo na pasta dos scripts e de dois cliques nele.

cd /d "%~dp0"
set WINSCP=
if exist "%ProgramFiles(x86)%\WinSCP\WinSCP.com" set WINSCP=%ProgramFiles(x86)%\WinSCP\WinSCP.com
if exist "%ProgramFiles%\WinSCP\WinSCP.com" set WINSCP=%ProgramFiles%\WinSCP\WinSCP.com
if exist "%LOCALAPPDATA%\Programs\WinSCP\WinSCP.com" set WINSCP=%LOCALAPPDATA%\Programs\WinSCP\WinSCP.com
if defined WINSCP goto achou_winscp
echo.
echo Nao achei o WinSCP.com. Cole o caminho completo dele (na pasta onde o WinSCP esta instalado,
echo ex.: C:\Users\seu.usuario\AppData\Local\Programs\WinSCP\WinSCP.com) e tecle Enter:
set /p WINSCP=WinSCP.com: 
set WINSCP=%WINSCP:"=%
if not exist "%WINSCP%" (
    echo ERRO: nao achei %WINSCP%
    pause
    exit /b 1
)
:achou_winscp
echo Usando: %WINSCP%
echo.
echo Digite o NOME da sessao salva no WinSCP (como aparece na lista de sessoes ao abrir o WinSCP,
echo ex.: servidor-sddp) e tecle Enter:
set SESSAO=
set /p SESSAO=Sessao: 
set SESSAO=%SESSAO:"=%
echo.
echo Cole o caminho da pasta do caso NO SERVIDOR (como aparece no painel da direita do WinSCP,
echo com barras /, ex.: /home/sddp/casos/PDE_2036_curtailment_rede_2030) e tecle Enter:
set ORIG=
set /p ORIG=Pasta no servidor: 
set ORIG=%ORIG:"=%
echo.
echo Cole o caminho da pasta de DESTINO no Windows (ex.: C:\Estudo Curtailment\PDE_2036_rede_2030).
echo Se nao existir, ela sera criada. Precisa de uns 250 GB livres para um caso de 100 cenarios:
set DEST=
set /p DEST=Destino: 
set DEST=%DEST:"=%
if not exist "%DEST%" mkdir "%DEST%"

set SCR=%TEMP%\copiar_caso_winscp_%RANDOM%.txt
> "%SCR%" echo option batch off
>> "%SCR%" echo option confirm off
>> "%SCR%" echo option reconnecttime 600
>> "%SCR%" echo open "%SESSAO%"
>> "%SCR%" echo echo [1 de 2] Copiando o deck (.dat) e os .hdr...
>> "%SCR%" echo get -neweronly -filemask="*.dat;*.hdr|*/" "%ORIG%/*" "%DEST%\"
>> "%SCR%" echo echo [2 de 2] Copiando os .bin usados pelos programas (pode levar horas)...
>> "%SCR%" echo get -neweronly -resumesupport=on -filemask="gergnd.bin;vergnd.bin;businj.bin;bus_inj.bin;cmgbus.bin;acline_flow.bin;transformer_flow.bin;interc.bin;envetu.bin;gerhid.bin;gerter.bin;demxba.bin;cmgsuc.bin;cmglnk.bin;sumcir.bin;lscsup.bin;lscinf.bin;dclink.bin;gerbat.bin;batstg.bin;batstgi.bin;bus_losses.bin;pothid.bin;qturbi.bin;qverti.bin|*/" "%ORIG%/*" "%DEST%\"
>> "%SCR%" echo exit

echo.
"%WINSCP%" /script="%SCR%" /log="%DEST%\copiar_caso_winscp.log"
set COD=%errorlevel%
del "%SCR%" 2> nul
echo.
if not "%COD%"=="0" (
    echo ============================================================
    echo  A copia parou com erro ^(codigo %COD%^). As mensagens acima mostram o motivo; o registro
    echo  completo esta em %DEST%\copiar_caso_winscp.log
    echo  Confira o nome da sessao e a pasta no servidor. Rode de novo para continuar de onde parou.
    echo ============================================================
    pause
    exit /b 1
)
echo ============================================================
echo  Pronto. Agora rode o rodar_tudo.bat com a pasta do caso abaixo, desde a etapa 1:
echo     %DEST%
echo ============================================================
echo.
pause
exit /b 0
