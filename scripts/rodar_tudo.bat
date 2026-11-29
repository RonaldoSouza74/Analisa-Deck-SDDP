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
rem Deixe este arquivo na mesma pasta dos scripts .py e das tabelas .csv e de dois cliques nele.

cd /d "%~dp0"
echo.
echo Cole o caminho da pasta do caso SDDP (com os .hdr/.bin das saidas e os hrload??.dat)
echo e tecle Enter:
set CASO=
set /p CASO=Pasta do caso: 
set CASO=%CASO:"=%
set RES=%CASO%\resultados_uf
if not exist "%RES%" mkdir "%RES%"
set LOG=%RES%\log_rodar_tudo.txt
>> "%LOG%" echo.
>> "%LOG%" echo ================================================================
>> "%LOG%" echo rodar_tudo.bat - %DATE% %TIME%
>> "%LOG%" echo Pasta do caso: %CASO%

echo.
echo Estagios para os graficos por estado: digite so os DOIS numeros separados por espaco.
echo   Exemplo: 2 13   (estagios 2 a 13 = jan a dez de 2030).  Enter = todos os estagios.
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
echo A etapa 1 (agregacao dos .bin) ja foi feita para este caso?
echo   Digite S para pular a etapa 1, ou so Enter para rodar tudo:
set PULAR=
set /p PULAR=Pular etapa 1 (S/Enter): 

echo.
echo Pasta do caso: %CASO%
if defined EST (echo Estagios: %EST%) else (echo Estagios: todos)
echo Ano: %ANO%
>> "%LOG%" echo Estagios: %EST%  Ano: %ANO%  Pular etapa 1: %PULAR%

if /i not "%PULAR%"=="S" goto etapa1
rem so pula a etapa 1 se os resultados dela estiverem mesmo na pasta resultados_uf
if exist "%RES%\vergnd_uf_horario.csv" goto etapa2
echo.
echo AVISO: voce pediu para pular a etapa 1, mas nao achei os resultados dela em
echo   %RES%
echo   (vergnd_uf_horario.csv, gergnd_uf_horario.csv, businj_uf_horario.csv).
echo   A etapa 1 sera feita agora.
:etapa1
echo.
call :msg "===== [1/13] Agregando as saidas do SDDP por estado ====="
python com_log.py "%LOG%" agrega_saidas_uf.py "%CASO%"
if errorlevel 1 goto erro

:etapa2
echo.
call :msg "===== [2/13] Limites de exportacao/importacao por estado ====="
python com_log.py "%LOG%" limites_uf.py "%CASO%" "%~dp0." "%RES%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [3/13] Graficos por estado ====="
if not defined EST goto sem_estagios
python com_log.py "%LOG%" graficos_uf.py "%RES%" --estagios %EST%
goto depois_graficos
:sem_estagios
python com_log.py "%LOG%" graficos_uf.py "%RES%"
:depois_graficos
if errorlevel 1 goto erro

echo.
call :msg "===== [4/13] Dias uteis x fins de semana ====="
python com_log.py "%LOG%" analise_semana_carga.py "%RES%" --caso "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [5/13] Margem de escoamento das barras ====="
python com_log.py "%LOG%" margem_barras.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [6/13] Vertimento por gargalo x excesso no sistema (custo marginal) ====="
python com_log.py "%LOG%" gargalo_cmo.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [7/13] Linhas e transformadores no limite (fluxos) e graficos horarios por estado ====="
python com_log.py "%LOG%" gargalo_linhas.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [8/13] Relacao: vertimento x injecao x CMO x fluxo e limite fisico das linhas ====="
python com_log.py "%LOG%" relacao_gargalo.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [9/13] Vertimento por gargalo entre subsistemas x excesso (CMO dos subsistemas) ====="
python com_log.py "%LOG%" gargalo_subsistema.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [10/13] Balanco por estado, por subsistema e do SIN nas horas de vertimento ====="
python com_log.py "%LOG%" balanco_uf.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
if not exist "%CASO%\gerbat.hdr" goto sem_baterias
call :msg "===== [11/13] Baterias: carga, descarga e vertimento absorvido ====="
python com_log.py "%LOG%" baterias.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro
goto fim_baterias
:sem_baterias
call :msg "===== [11/13] Baterias: gerbat.hdr nao encontrado na pasta do caso, etapa pulada ====="
:fim_baterias

echo.
call :msg "===== [12/13] Somas de circuitos: limites, horas no limite e permanencia ====="
python com_log.py "%LOG%" somas_circuitos.py "%CASO%" --ano %ANO%
if errorlevel 1 goto erro

echo.
call :msg "===== [13/13] Estado x vizinhos: diferenca de CMO e fluxo real em cada divisa ====="
python com_log.py "%LOG%" estados_vizinhos.py "%CASO%" --ano %ANO%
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
echo   limites_uf.csv     capacidade de exportacao/importacao por estado
echo.
pause
exit /b 0

:erro
>> "%LOG%" echo ERRO - o processo parou nesta etapa.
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
