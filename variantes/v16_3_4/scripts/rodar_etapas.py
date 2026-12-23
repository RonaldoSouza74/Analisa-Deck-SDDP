"""Roda as 23 etapas do rodar_tudo.bat em sequência (chamado pelo rodar_tudo.bat, depois das perguntas).

Por que existe (v16_3): o cmd.exe não carrega o .bat inteiro; depois de cada comando ele reabre o
arquivo e continua da posição (em bytes) onde parou. Na rodada de 2036 de 10/12/2026 ele perdeu essa
posição ao fim da etapa 7 e continuou no meio da etapa 15, pulando as etapas 8 a 14 sem nenhum erro.
Aqui a sequência fica no Python: cada etapa roda num processo próprio (python com_log.py ..., como
antes, para a memória ser devolvida ao fim de cada etapa), na ordem, e a rodada para na primeira que
der erro. O log continua o mesmo (log_rodar_tudo.txt).

Uso (o rodar_tudo.bat já chama assim):
  python rodar_etapas.py --caso "<pasta do caso>" --ano 2036 [--estagios "2 13"] [--inicio 1] [--horas "18-22"]
  python rodar_etapas.py ... --listar     (só mostra as etapas que rodariam, sem rodar)
"""
import argparse
import datetime
import os
import subprocess
import sys

PASTA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PASTA)
from _base import periodos_do_caso, gravar_periodos, ler_periodos, HORAS_PADRAO  # noqa: E402
from _base import TOL_PADRAO, VAR_TOL, tol_gravada, gravar_tol, tol_dos_resultados  # noqa: E402

RESUMO_FINAL = """\
  log_rodar_tudo.txt tudo o que apareceu nesta janela (para enviar em caso de duvida)
  graficos\\          graficos por estado, mapas de calor, ranking
  analise_semana\\    dias uteis x fins de semana, correlacoes
  margem_barras\\     barras com e sem margem de escoamento
  gargalo_cmo\\       vertimento por restricao eletrica x restricao energetica
  gargalo_linhas\\    linhas no limite (Brasil, por estado e por subsistema) e graficos por estado
  relacao_gargalo\\   vertimento x injecao x CMO x linhas no limite, por situacao da hora
  balanco_uf\\        balanco por estado nas horas de vertimento
  balanco_subsistema\\ balanco por subsistema nas horas de vertimento
  balanco_sin\\       balanco do SIN completo nas horas de vertimento
  baterias\\          baterias: carga, descarga e vertimento absorvido (estado, subsistema, SIN)
  gargalo_subsistema\\ vertimento por restricao eletrica entre subsistemas x restricao energetica, intercambios
  somas_circuitos\\   restricoes de intercambio do deck: limites, horas no limite, permanencia
  estados_vizinhos\\  CMO de cada estado x vizinhos e SIN; fluxo real em cada divisa x capacidade
  classificacao_vertimento\\ restricao eletrica por conexao x rede (CMO ponderado) x soma de circuitos x restricao energetica
  diagnostico_hidro\\ hidreletricas que mais vertem: turbina livre, CMO, regras do deck
  diagnostico_termicas\\ termicas: geracao x minimo obrigatorio x requisito de reserva
  graficos_tabelas\\  graficos das tabelas .csv (usinas que mais vertem, CMO por mes e hora...)
  mapas\\             mapas do Brasil: vertimento por estado, tipo de curtailment e tecnologia
  mapas_rede\\        mapas da rede: barras com vertimento e circuitos mais carregados
  motivo_restricao\\  motivo da restricao por elemento da rede (formato do painel do ONS, MWmed)
  conferencia\\       conferencia automatica: conferencia.txt diz OK / ATENCAO / FALHOU para cada verificacao
  periodos\\          graficos dos slides nas horas escolhidas (uma pasta por hora ou faixa de horas)
  limites_uf.csv     capacidade de exportacao/importacao por estado"""


def etapas(caso, res, ano, est):
    """Lista (número, título, script, argumentos), igual ao rodar_tudo.bat até a v16_3."""
    a = ['--ano', ano]
    graf = ['--estagios'] + est.split() if est else ['--ano', ano]
    return [
        (1, 'Agregando as saidas do SDDP por estado', 'agrega_saidas_uf.py', [caso]),
        (2, 'Limites de exportacao/importacao por estado', 'limites_uf.py', [caso, PASTA + os.sep + '.', res] + a),
        (3, 'Graficos por estado', 'graficos_uf.py', [res] + graf),
        (4, 'Dias uteis x fins de semana', 'analise_semana_carga.py', [res, '--caso', caso] + a),
        (5, 'Margem de escoamento das barras', 'margem_barras.py', [caso] + a),
        (6, 'Vertimento por restricao eletrica x restricao energetica (custo marginal)', 'gargalo_cmo.py', [caso] + a),
        (7, 'Linhas e transformadores no limite (fluxos) e graficos horarios por estado', 'gargalo_linhas.py',
         [caso] + a),
        (8, 'Relacao: vertimento x injecao x CMO x fluxo e limite fisico das linhas', 'relacao_gargalo.py',
         [caso] + a),
        (9, 'Vertimento por restricao eletrica entre subsistemas x restricao energetica (CMO dos subsistemas)', 'gargalo_subsistema.py',
         [caso] + a),
        (10, 'Balanco por estado, por subsistema e do SIN nas horas de vertimento', 'balanco_uf.py', [caso] + a),
        (11, 'Baterias: carga, descarga e vertimento absorvido', 'baterias.py', [caso] + a),
        (12, 'Somas de circuitos: limites, horas no limite e permanencia', 'somas_circuitos.py', [caso] + a),
        (13, 'Estado x vizinhos: diferenca de CMO e fluxo real em cada divisa', 'estados_vizinhos.py', [caso] + a),
        (14, 'Classificacao do vertimento: CMO ponderado, somas de circuitos e CMO do SIN',
         'classificacao_vertimento.py', [caso] + a),
        (15, 'Diagnostico das hidreletricas que mais vertem', 'diagnostico_hidro.py', [caso] + a),
        (16, 'Diagnostico das termicas: geracao x minimo obrigatorio x reserva', 'diagnostico_termicas.py',
         [caso] + a),
        (17, 'Graficos das tabelas (.csv)', 'graficos_tabelas.py', [caso] + a),
        (18, 'Mapas: vertimento por estado, tipo de curtailment e tecnologia', 'mapas_vertimento.py', [caso] + a),
        (19, 'Mapas da rede: barras com vertimento e circuitos (a etapa 20 refaz no fim)', 'mapas_rede.py', [caso] + a),
        (20, 'Motivo da restricao por elemento: rede e conexao (formato ONS, MWmed)', 'motivo_restricao.py', [caso] + a),
        (21, 'Conferencia automatica dos resultados', 'conferencia.py', [caso] + a),
        (22, 'Graficos dos slides nas horas escolhidas', 'graficos_periodos.py', [caso] + a),
        (23, 'Cada cenario e cada hora do dia, sem tirar a media', 'cenarios_horas.py', [caso] + a + ['--refazer']),
    ]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--caso', required=True)
    p.add_argument('--ano', required=True)
    p.add_argument('--estagios', default='', help='"2 13" (vazio = os 12 meses do ano, na etapa 3)')
    p.add_argument('--inicio', type=int, default=1)
    p.add_argument('--log', default=None, help='padrão: <caso>\\resultados_uf_v16_3_4\\log_rodar_tudo.txt')
    p.add_argument('--listar', action='store_true', help='só mostra as etapas que rodariam')
    p.add_argument('--horas', default='', help='horas para os resultados por hora: "19", "18-22", "13 18-22"... '
                                               '(vazio = as da rodada anterior; sem elas, 13 19)')
    p.add_argument('--tolerancia', default='', help='diferença de CMO ($/MWh) a partir da qual há restricao eletrica: 1 ou 3 '
                                                    '(vazio = a da rodada anterior; sem ela, 3)')
    p.add_argument('--so-media', action='store_true',
                   help='só as etapas 1 a 22 (médias dos cenários), sem a etapa 23 (cada cenário e cada hora)')
    a = p.parse_args()

    caso = a.caso.strip().strip('"')
    res = os.path.join(caso, 'resultados_uf_v16_3_4')
    log = a.log or os.path.join(res, 'log_rodar_tudo.txt')
    os.makedirs(res, exist_ok=True)
    est = ' '.join(a.estagios.strip().strip('"').split())
    horas = a.horas.strip().strip('"')
    if horas and not ler_periodos(horas):
        print(f'  As horas "{horas}" não foram entendidas: usando {HORAS_PADRAO}')
        horas = HORAS_PADRAO
    if horas or not os.path.exists(os.path.join(res, 'horas_analise.txt')):
        gravar_periodos(res, horas or HORAS_PADRAO)
    lista = etapas(caso, res, a.ano, est)
    n_total = len(lista)

    def msg(texto):
        print(texto, flush=True)
        with open(log, 'a', encoding='utf-8') as f:
            f.write(texto + '\n')

    inicio = a.inicio if 1 <= a.inicio <= n_total else 1
    if inicio > 1 and not os.path.exists(os.path.join(res, 'vergnd_uf_horario.csv')):
        msg('')
        msg(f'AVISO: voce pediu para comecar na etapa {inicio}, mas nao achei os resultados da etapa 1 em')
        msg(f'  {res}')
        msg('  (vergnd_uf_horario.csv, gergnd_uf_horario.csv, businj_uf_horario.csv).')
        msg('  A rodada vai comecar pela etapa 1.')
        inicio = 1

    # tolerância de gargalo: usada nas etapas 6, 9, 14, 20 e 23; se mudou, todas precisam ser refeitas
    t = a.tolerancia.strip().strip('"').replace(',', '.')
    try:
        tol = float(t) if t else (tol_gravada(res) or TOL_PADRAO)
    except ValueError:
        print(f'ERRO: tolerancia "{a.tolerancia}" nao entendida (use 1 ou 3)')
        return 1
    if inicio > 6 and tol_dos_resultados(res) != tol:
        msg('')
        msg(f'AVISO: os resultados desta pasta foram feitos com tolerancia de {tol_dos_resultados(res):g} $/MWh e voce '
            f'escolheu {tol:g}.')
        msg('  Para nao misturar as duas, a rodada vai comecar pela etapa 6 (a primeira que usa a tolerancia).')
        inicio = 6
    if not a.listar:
        gravar_tol(res, tol)
    os.environ[VAR_TOL] = f'{tol:g}'                 # as etapas herdam

    rodar = [e for e in lista if e[0] >= inicio and not (a.so_media and e[0] == 23)]
    if not rodar:
        msg('Nada a rodar: a etapa 23 e a parte por cenario, e voce escolheu so a media.')
        return 0
    msg(f'Tolerancia para restricao eletrica: {tol:g} $/MWh')
    msg('Resultados: medias dos cenarios' + (' (sem a etapa 23)' if a.so_media else
                                             ' (etapas 1 a 22) e cada cenario e cada hora (etapa 23)'))
    msg(f'Etapas desta rodada: {", ".join(str(e[0]) for e in rodar)}')
    msg('Horas para os resultados por hora: ' + '; '.join(p_['desc'] for p_ in periodos_do_caso(res)))
    if a.listar:
        for n, titulo, script, args in rodar:
            print(f'  [{n}/{n_total}] {script} {" ".join(args)}')
        return 0

    feitas = []
    for n, titulo, script, args in rodar:
        msg('')
        if n == 11 and not os.path.exists(os.path.join(caso, 'gerbat.hdr')):
            msg(f'===== [11/{n_total}] Baterias: gerbat.hdr nao encontrado na pasta do caso, etapa pulada =====')
            continue
        msg(f'===== [{n}/{n_total}] {titulo} =====')
        cmd = [sys.executable, os.path.join(PASTA, 'com_log.py'), log, script] + args
        cod = subprocess.call(cmd, cwd=PASTA)
        if cod != 0:
            msg(f'ERRO - o processo parou nesta etapa (codigo {cod}).')
            if cod == 2:
                msg('  O Python nao achou o programa da etapa: rode o rodar_tudo.bat de DENTRO da pasta do '
                    'pacote, junto dos .py.')
            if feitas:
                msg(f'  Etapas concluidas nesta rodada: {", ".join(map(str, feitas))}. Para continuar, rode o '
                    f'rodar_tudo.bat de novo comecando na etapa {n}.')
            print()
            print('Algo deu errado. As mensagens acima estao gravadas em:')
            print(f'  {log}')
            print('Envie esse arquivo para analise.')
            return 1
        feitas.append(n)

    msg('')
    msg(f'Etapas concluidas nesta rodada: {", ".join(map(str, feitas))} '
        f'({datetime.datetime.now():%d/%m/%Y %H:%M:%S})')
    msg(f'Concluido. Resultados em: {res}')
    print(RESUMO_FINAL)
    return 0


if __name__ == '__main__':
    sys.exit(main())
