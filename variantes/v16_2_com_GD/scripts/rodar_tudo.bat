@echo off
chcp 65001 > nul
rem Roda todas as etapas em sequencia:
rem   1) agrega as saidas do SDDP (.hdr/.bin) por estado
rem   2) calcula os limites de exportacao/importacao de cada estado
rem   3) gera os graficos por estado (box plots, mapas de calor, ranking...)
rem   4) gera a analise de dias uteis x fins de semana
rem   5) identifica as barras com e sem margem de escoamento
rem   6) separa o vertimento por gargalo de transmissao x excesso no sistema (custo marginal)
rem   7) aponta as linhas e transformadores no limite (fluxos) e faz os graficos horarios por estado
rem   8) relacao: vertimento x injecao x CMO x fluxo e limite fisico das linhas
rem   9) vertimento por gargalo entre subsistemas x excesso (CMO dos 14 subsistemas e intercambio)
rem  10) balanco por estado, por subsistema e do SIN nas horas de vertimento (renovavel + hidro + termica + baterias - carga)
rem  11) baterias: carga e descarga por estado, subsistema e SIN, e quanto do vertimento absorvem
rem  12) somas de circuitos (restricoes de intercambio do deck): limites, horas no limite, permanencia
rem  13) estado x vizinhos: diferenca de CMO para cada vizinho e para o SIN, fluxo real em cada divisa
rem  14) classificacao do vertimento em tres etapas: CMO ponderado pela demanda, somas de circuitos, CMO do SIN
rem  15) diagnostico das hidreletricas que mais vertem (turbina livre? CMO? regras do deck)
rem  16) diagnostico das termicas: geracao x minimo obrigatorio (inflexibilidade) x requisito de reserva
rem  17) graficos das tabelas (.csv) que nao tinham grafico
rem  18) mapas do Brasil: vertimento por estado, tipo de curtailment e tecnologia
rem  19) mapas da rede: barras com vertimento e circuitos mais carregados
rem  20) motivo da restricao por elemento da rede (formato do painel do ONS, MWmed)
rem  21) conferencia automatica dos resultados (OK / ATENCAO / FALHOU)
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo ===== VERSAO v16_2 COM GD: a geracao distribuida (MMGD/OMGD) entra no vertimento =====
if not exist "%~dp0com_log.py" goto sem_programas
if not exist "%~dp0agrega_saidas_uf.py" goto sem_programas
python --version > nul 2>&1
if errorlevel 1 goto sem_python
echo.
echo Cole o caminho da pasta do caso SDDP (com os .hdr/.bin das saidas e os hrload??.dat)
echo e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
set RES=%CASO%\resultados_uf
if not exist "%CASO%\" goto sem_pasta
if not exist "%RES%" mkdir "%RES%" 2> nul
(echo teste> "%RES%\_teste_escrita.tmp") 2> nul
if not exist "%RES%\_teste_escrita.tmp" goto sem_escrita
del "%RES%\_teste_escrita.tmp" 2> nul
set LOG=%RES%\log_rodar_tudo.txt
>> "%LOG%" echo.
>> "%LOG%" echo ================================================================
>> "%LOG%" echo rodar_tudo.bat (v16_2 COM GD) - %DATE% %TIME%
>> "%LOG%" echo Pasta do caso: %CASO%

echo.
echo Estagios para os graficos por estado (etapa 3).
echo   RECOMENDADO: so Enter = usa os 12 meses do ano informado na proxima pergunta.
echo   Ou digite os DOIS numeros: rodada que comeca em dez do ano anterior = 2 13;
echo   rodada que comeca em janeiro do proprio ano = 1 12.
set EST=
set E1=
set E2=
set /p EST=Estagios: 
if not "%EST%"=="" for /f "tokens=1,2 delims=-,; " %%a in ("%EST%") do (
    set E1=%%a
    set E2=%%b
)
set EST=
if defined E2 set EST=%E1% %E2%

echo.
echo Ano para os limites, dias uteis x fim de semana e margem das barras (Enter = 2030):
set ANO=
set /p ANO=Ano: 
if not "%ANO%"=="" for /f "tokens=1 delims=-,; " %%a in ("%ANO%") do set ANO=%%a
if "%ANO%"=="" set ANO=2030

echo.
echo Comecar a partir de qual etapa? (1 a 21)
echo   Enter = 1 (roda tudo). Use outro numero para continuar uma rodada que parou no meio:
echo   as etapas anteriores nao sao refeitas (os resultados delas ja estao em resultados_uf).
echo   S = pular so a etapa 1 (o mesmo que 2).
set INICIO=
set /p INICIO=Comecar na etapa: 
if /i "%INICIO%"=="S" set INICIO=2
if "%INICIO%"=="" set INICIO=1
set /a INICIO=%INICIO% 2> nul
if %INICIO% LSS 1 set INICIO=1
if %INICIO% GTR 21 set INICIO=1

echo.
echo Pasta do caso: %CASO%
if defined EST (echo Estagios: %EST%) else (echo Estagios: os 12 meses de %ANO%)
echo Ano: %ANO%
echo Comecando na etapa: %INICIO%
>> "%LOG%" echo Estagios: %EST%  Ano: %ANO%  Comecando na etapa: %INICIO%

if %INICIO%==1 goto etapa1
rem so pula a etapa 1 se os resultados dela estiverem mesmo na pasta resultados_uf
if exist "%RES%\vergnd_uf_horario.csv" goto etapa%INICIO%
echo.
echo AVISO: voce pediu para comecar na etapa %INICIO%, mas nao achei os resultados da etapa 1 em
echo   %RES%
echo   (vergnd_uf_horario.csv, gergnd_uf_horario.csv, businj_uf_horario.csv).
echo   A rodada vai comecar pela etapa 1.
:etapa1
echo.
call :msg "===== [1/21] Agregando as saidas do SDDP por estado ====="
python com_log.py "%LOG%" agrega_saidas_uf.py "%CASO%"
if errorlevel 1 goto erro

:etapa2
echo.
call :msg "===== [2/21] Limites de exportacao/importacao por estado ====="
python com_log.py "%LOG%" limites_uf.py "%CASO%" "%~dp0." "%RES%" --ano %ANO%
if errorlevel 1 goto erro

:etapa3
echo.
call :msg "===== [3/21] Graficos por estado ====="
if not defined EST goto sem_estagios
python com_log.py "%LOG%" graficos_uf.py "%RES%" --estagios %EST%
goto depois_graficos
:sem_estagios
python com_log.py "%LOG%" graficos_uf.py "%RES%" --ano %ANO%
:depois_graficos
if errorlevel 1 goto erro

:etapa4
echo.
call :msg "===== [4/21] Dias uteis x fins de semana ====="
python com_log.py "%LOG%" analise_semana_carga.py "%RES%" --caso "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa5
echo.
call :msg "===== [5/21] Margem de escoamento das barras ====="
python com_log.py "%LOG%" margem_barras.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa6
echo.
call :msg "===== [6/21] Vertimento por gargalo x excesso no sistema (custo marginal) ====="
python com_log.py "%LOG%" gargalo_cmo.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa7
echo.
call :msg "===== [7/21] Linhas e transformadores no limite (fluxos) e graficos horarios por estado ====="
python com_log.py "%LOG%" gargalo_linhas.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa8
echo.
call :msg "===== [8/21] Relacao: vertimento x injecao x CMO x fluxo e limite fisico das linhas ====="
python com_log.py "%LOG%" relacao_gargalo.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa9
echo.
call :msg "===== [9/21] Vertimento por gargalo entre subsistemas x excesso (CMO dos subsistemas) ====="
python com_log.py "%LOG%" gargalo_subsistema.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa10
echo.
call :msg "===== [10/21] Balanco por estado, por subsistema e do SIN nas horas de vertimento ====="
python com_log.py "%LOG%" balanco_uf.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa11
echo.
if not exist "%CASO%\gerbat.hdr" goto sem_baterias
call :msg "===== [11/21] Baterias: carga, descarga e vertimento absorvido ====="
python com_log.py "%LOG%" baterias.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro
goto fim_baterias
:sem_baterias
call :msg "===== [11/21] Baterias: gerbat.hdr nao encontrado na pasta do caso, etapa pulada ====="
:fim_baterias

:etapa12
echo.
call :msg "===== [12/21] Somas de circuitos: limites, horas no limite e permanencia ====="
python com_log.py "%LOG%" somas_circuitos.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa13
echo.
call :msg "===== [13/21] Estado x vizinhos: diferenca de CMO e fluxo real em cada divisa ====="
python com_log.py "%LOG%" estados_vizinhos.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa14
echo.
call :msg "===== [14/21] Classificacao do vertimento: CMO ponderado, somas de circuitos e CMO do SIN ====="
python com_log.py "%LOG%" classificacao_vertimento.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa15
echo.
call :msg "===== [15/21] Diagnostico das hidreletricas que mais vertem ====="
python com_log.py "%LOG%" diagnostico_hidro.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa16
echo.
call :msg "===== [16/21] Diagnostico das termicas: geracao x minimo obrigatorio x reserva ====="
python com_log.py "%LOG%" diagnostico_termicas.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa17
echo.
call :msg "===== [17/21] Graficos das tabelas (.csv) ====="
python com_log.py "%LOG%" graficos_tabelas.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa18
echo.
call :msg "===== [18/21] Mapas: vertimento por estado, tipo de curtailment e tecnologia ====="
python com_log.py "%LOG%" mapas_vertimento.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa19
echo.
call :msg "===== [19/21] Mapas da rede: barras com vertimento e circuitos mais carregados ====="
python com_log.py "%LOG%" mapas_rede.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa20
echo.
call :msg "===== [20/21] Motivo da restricao por elemento da rede (formato ONS, MWmed) ====="
python com_log.py "%LOG%" motivo_restricao.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

:etapa21
echo.
call :msg "===== [21/21] Conferencia automatica dos resultados ====="
python com_log.py "%LOG%" conferencia.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

>> "%LOG%" echo Concluido. Resultados em: %RES%
echo.
echo Concluido. Resultados em: %RES%
echo   log_rodar_tudo.txt tudo o que apareceu nesta janela (para enviar em caso de duvida)
echo   graficos\          graficos por estado, mapas de calor, ranking
echo   analise_semana\    dias uteis x fins de semana, correlacoes
echo   margem_barras\     barras com e sem margem de escoamento
echo   gargalo_cmo\       vertimento por gargalo de transmissao x excesso no sistema
echo   gargalo_linhas\    linhas no limite (Brasil, por estado e por subsistema) e graficos por estado
echo   relacao_gargalo\   vertimento x injecao x CMO x linhas no limite, por situacao da hora
echo   balanco_uf\        balanco por estado nas horas de vertimento
echo   balanco_subsistema\ balanco por subsistema nas horas de vertimento
echo   balanco_sin\       balanco do SIN completo nas horas de vertimento
echo   baterias\          baterias: carga, descarga e vertimento absorvido (estado, subsistema, SIN)
echo   gargalo_subsistema\ vertimento por gargalo entre subsistemas x excesso, intercambios
echo   somas_circuitos\   restricoes de intercambio do deck: limites, horas no limite, permanencia
echo   estados_vizinhos\  CMO de cada estado x vizinhos e SIN; fluxo real em cada divisa x capacidade
echo   classificacao_vertimento\ gargalo de rede (CMO ponderado) x soma de circuitos x excesso
echo   diagnostico_hidro\ hidreletricas que mais vertem: turbina livre, CMO, regras do deck
echo   diagnostico_termicas\ termicas: geracao x minimo obrigatorio x requisito de reserva
echo   graficos_tabelas\  graficos das tabelas .csv (usinas que mais vertem, CMO por mes e hora...)
echo   mapas\             mapas do Brasil: vertimento por estado, tipo de curtailment e tecnologia
echo   mapas_rede\        mapas da rede: barras com vertimento e circuitos mais carregados
echo   motivo_restricao\  motivo da restricao por elemento da rede (formato do painel do ONS, MWmed)
echo   conferencia\       conferencia automatica: conferencia.txt diz OK / ATENCAO / FALHOU para cada verificacao
echo   limites_uf.csv     capacidade de exportacao/importacao por estado
echo.
pause
exit /b 0

:sem_programas
echo.
echo ERRO: este rodar_tudo.bat nao esta na pasta dos programas (.py) do pacote:
echo   %~dp0
echo Rode o rodar_tudo.bat que esta dentro da pasta agregacao_uf do pacote descompactado, sem
echo copia-lo para outro lugar (ele precisa ficar junto dos arquivos .py e das tabelas .csv).
echo.
pause
exit /b 1

:sem_python
echo.
echo ERRO: o comando python nao funcionou neste computador. Abra o Prompt de Comando, digite
echo   python --version
echo e envie a mensagem que aparecer.
echo.
pause
exit /b 1

:sem_pasta
echo.
echo ERRO: nao achei a pasta do caso:
echo   %CASO%
echo Confira o caminho (copie da barra de endereco do Explorador) e rode de novo.
echo.
pause
exit /b 1

:sem_escrita
echo.
echo ERRO: sem permissao para gravar na pasta do caso. Os resultados ficam em
echo   %RES%
echo e o Windows nao deixou criar essa pasta ou gravar nela (Acesso negado).
echo Opcoes:
echo   - pedir a TI permissao de gravacao nessa pasta da rede; ou
echo   - copiar o caso para uma pasta onde voce pode gravar (ex.: X:\... ou C:\...)
echo     com o copiar_caso_local.bat e rodar com a pasta copiada.
echo.
pause
exit /b 1

:erro
set COD=%errorlevel%
>> "%LOG%" echo ERRO - o processo parou nesta etapa (codigo %COD%).
if "%COD%"=="9009" >> "%LOG%" echo   O Windows nao achou o comando python (Python fora do PATH).
if "%COD%"=="2" >> "%LOG%" echo   O Python nao achou o programa da etapa: rode o rodar_tudo.bat de DENTRO da pasta do pacote, junto dos .py.
echo.
echo Algo deu errado. As mensagens acima estao gravadas em:
echo   %LOG%
echo Envie esse arquivo para analise.
echo.
pause
exit /b 1

:msg
echo.
echo %~1
>> "%LOG%" echo.
>> "%LOG%" echo %~1
exit /b 0
