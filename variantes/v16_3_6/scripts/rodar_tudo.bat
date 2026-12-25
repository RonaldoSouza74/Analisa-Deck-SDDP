@echo off
chcp 65001 > nul
rem Roda todas as etapas em sequencia:
rem   1) agrega as saidas do SDDP (.hdr/.bin) por estado
rem   2) calcula os limites de exportacao/importacao de cada estado
rem   3) gera os graficos por estado (box plots, mapas de calor, ranking...)
rem   4) gera a analise de dias uteis x fins de semana
rem   5) identifica as barras com e sem margem de escoamento
rem   6) separa o vertimento por restricao eletrica x restricao energetica (custo marginal)
rem   7) aponta as linhas e transformadores no limite (fluxos) e faz os graficos horarios por estado
rem   8) relacao: vertimento x injecao x CMO x fluxo e limite fisico das linhas
rem   9) vertimento por restricao eletrica entre subsistemas x restricao energetica (CMO dos 14 subsistemas e intercambio)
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
echo ===== VERSAO v16_3_6 TODAS AS FONTES COM GD (regra do circuito no limite; figuras tambem em .svg editavel) - resultados em resultados_uf_v16_3_6 =====
echo ===== CMO do SIN ponderado pela carga SEM as areas isoladas (barras a mais de 10 $/MWh da mediana) =====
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
set RES=%CASO%\resultados_uf_v16_3_6
if not exist "%CASO%\" goto sem_pasta
if not exist "%RES%" mkdir "%RES%" 2> nul
(echo teste> "%RES%\_teste_escrita.tmp") 2> nul
if not exist "%RES%\_teste_escrita.tmp" goto sem_escrita
del "%RES%\_teste_escrita.tmp" 2> nul
set LOG=%RES%\log_rodar_tudo.txt
>> "%LOG%" echo.
>> "%LOG%" echo ================================================================
>> "%LOG%" echo rodar_tudo.bat (v16_3_6 TODAS AS FONTES COM GD, regra do circuito no limite (PTDF), corte sem classe fora, regra dupla soma + rede, CMO do SIN sem areas isoladas, somas pelo efeito no CMO, cenarios e horas na etapa 23) - %DATE% %TIME%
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
echo Horas para os resultados por hora (mapas, balancos e graficos dos slides em cada mes e no ano):
echo   Horas de 1 a 24, como nos graficos: hora 19 = das 18h as 19h.
echo   Exemplos:  19  (so a hora 19)    18-22  (horas 18 a 22 = das 17h as 22h)    13 18-22  (os dois)
echo   Enter = as mesmas da rodada anterior deste caso (na primeira vez: 13 19). Ate 4 periodos.
set HORAS=
set /p HORAS=Horas: 
if defined HORAS set HORAS=%HORAS:"=%

:pergunta_tolerancia
echo.
echo Tolerancia para RESTRICAO ELETRICA: a partir de que diferenca entre o CMO do SIN e o da barra da usina?
echo   1 = 1 $/MWh (a das rodadas de 2026 e 2030, para comparar com elas)
echo   3 = 3 $/MWh (nao conta como restricao eletrica diferencas do tamanho das perdas na rede)
echo   Enter = a mesma da rodada anterior feita com este pacote (na primeira vez: 3)
set TOL=
set /p TOL=Tolerancia: 
if defined TOL set TOL=%TOL:"=%
if defined TOL set TOL=%TOL: =%
if not defined TOL goto pergunta_media
if "%TOL%"=="1" goto pergunta_media
if "%TOL%"=="3" goto pergunta_media
echo   Digite 1, 3 ou so Enter.
goto pergunta_tolerancia

:pergunta_media
echo.
echo Quais resultados?
echo   Enter = completo: a media dos 100 cenarios, como sempre, MAIS cada cenario e cada hora (etapa 23)
echo   M     = so a media dos 100 cenarios, como nas versoes anteriores (cerca de 1 hora a menos)
set MEDIA=
set RESP=
set /p RESP=Resultados: 
if /i "%RESP%"=="M" set MEDIA=--so-media

echo.
echo Comecar a partir de qual etapa? (1 a 23)
echo   Enter = 1 (roda tudo). Use outro numero para continuar uma rodada que parou no meio:
echo   as etapas anteriores nao sao refeitas (os resultados delas ja estao em resultados_uf_v16_3_6).
echo   S = pular so a etapa 1 (o mesmo que 2).
set INICIO=
set /p INICIO=Comecar na etapa: 
if /i "%INICIO%"=="S" set INICIO=2
if "%INICIO%"=="" set INICIO=1
set /a INICIO=%INICIO% 2> nul
if %INICIO% LSS 1 set INICIO=1
if %INICIO% GTR 23 set INICIO=1

echo.
echo Pasta do caso: %CASO%
if defined EST (echo Estagios: %EST%) else (echo Estagios: os 12 meses de %ANO%)
if defined HORAS (echo Horas: %HORAS%) else (echo Horas: as da rodada anterior, ou 13 19)
echo Ano: %ANO%
if defined TOL (echo Tolerancia: %TOL% $/MWh) else (echo Tolerancia: a da rodada anterior, ou 3 $/MWh)
if defined MEDIA (echo Resultados: so a media dos cenarios) else (echo Resultados: media dos cenarios + cada cenario e cada hora)
echo Comecando na etapa: %INICIO%
>> "%LOG%" echo Estagios: %EST%  Ano: %ANO%  Horas: %HORAS%  Comecando na etapa: %INICIO%

rem v16_3: as etapas rodam pelo rodar_etapas.py, numa sequencia que nao depende do cmd.exe reler
rem este .bat depois de cada etapa. O bloco entre parenteses abaixo e lido inteiro de uma vez.
rem (Este arquivo precisa ter quebras de linha do Windows, CR+LF: com LF o cmd perde a posicao.)
(
    python "%~dp0rodar_etapas.py" --caso "%CASO%" --ano %ANO% --estagios "%EST%" --inicio %INICIO% --horas "%HORAS%" --tolerancia "%TOL%" %MEDIA% --log "%LOG%"
    echo.
    pause
    exit /b
)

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
