"""Motivo da restrição (curtailment) por elemento da rede, no formato do painel do ONS
("Acompanhamento das Restrições de Geração Eólica e Fotovoltaica": motivo de restrição por
confiabilidade, em MWmed).

Diferente das etapas 7 e 12 (que somam o vertimento COINCIDENTE com cada circuito no limite e por
isso contam o mesmo vertimento em vários circuitos), aqui cada MWh vertido vai para UM ÚNICO motivo,
como no painel do ONS. Os valores podem ser somados.

Para cada usina, hora e cenário do ano (só as tecnologias escolhidas; padrão: eólica e fotovoltaica):
  1. RAZÃO da restrição (as mesmas etapas da classificação, etapa 14):
       restrição elétrica      = a barra da usina está atrás de um gargalo: CMO da barra mais de
                                 1 $/MWh abaixo do CMO do SIN (ponderado pela carga), ou o estado
                                 da usina está do lado preso de uma soma de circuitos no limite;
       energética              = sem gargalo e CMO do SIN até 20 $/MWh (sobra energia no SIN);
       restrição operativa     = sem gargalo e CMO do SIN acima de 20 $/MWh.
  2. ELEMENTO (só para a razão elétrica): entre os elementos no limite naquela hora que "prendem" a
     usina, o de MAIOR CUSTO:
       linha ou transformador monitorado com fluxo >= 99% do limite e CMO diferente nas duas pontas
         (mais de 1 $/MWh); prende a usina se (a) o CMO da barra da usina é igual (até 1 $/MWh) ao da
         ponta mais barata do circuito, (b) as duas estão no mesmo subsistema e (c) v16_3_1: a barra da
         usina está LIGADA PELA REDE à ponta mais barata. Para um elemento RADIAL (que, se aberto,
         divide a rede em duas partes) a usina e a ponta barata têm de estar no lado de FORA dele (a
         parte menor, o "bolsão" que ele liga à rede principal); para um elemento em MALHA, na mesma
         ILHA DE PREÇO da hora: as barras ligadas à ponta barata por circuitos com o mesmo CMO (até
         1 $/MWh) nas duas pontas, sem atravessar outro circuito que separa preços (--ilha-preco nao
         volta ao critério só de preço + mesma parte da rede). Assim o trafo elevador de uma hidrelétrica
         (lado do gerador radial, só com a hidrelétrica) não "prende" mais eólicas e solares distantes
         que só tinham o mesmo preço;
         custo = diferença de CMO entre as pontas ($/MWh);
       soma de circuitos no limite (cmgsuc diferente de zero): prende a usina se o estado dela está no
         lado preso da soma (origem no limite superior, destino no inferior);
         custo = custo marginal da restrição (cmgsuc, convertido para $/MWh).
     Sem nenhum elemento: "gargalo sem elemento identificado" (ex.: circuito não monitorado em
     sobrecarga, ou diferença de preço por perdas).
  3. CLASSE do elemento (v16_3_1):
       capacidade de conexão = linha ou transformador RADIAL cujo lado de fora da rede principal só
                               tem geração (carga média até --carga-conexao MW, padrão 1 MW): é o
                               trafo coletor/elevador ou a linha de conexão exclusiva das usinas.
                               O corte aí é falta de capacidade de conexão, não da rede;
       confiabilidade (rede) = os demais elementos (linhas e trafos em malha ou que atendem carga) e
                               as somas de circuitos.
     A razão elétrica fica então dividida em: capacidade de conexão, confiabilidade com elemento da
     rede identificado e confiabilidade sem elemento identificado.

Saídas em <caso>\\resultados_uf\\motivo_restricao:
  motivo_restricao_SIN.png                ranking dos elementos da REDE (confiabilidade) e as razões
  motivo_restricao_<subsistema>.png       o mesmo só com as usinas do subsistema
  por_estado\\motivo_restricao_<UF>.png    o mesmo só com as usinas do estado (estados com vertimento)
  conexao\\motivo_conexao_<grupo>.png      ranking dos elementos de CONEXÃO (SIN, subsistemas, estados)
  motivo_restricao_elementos.csv          MWmed e GWh de cada elemento, por grupo (SIN, subsistema, estado),
                                          com a classe (conexão ou rede) e se o elemento é radial
  motivo_restricao_usinas.csv             cada usina: vertimento por razão e o elemento que mais a prende
  motivo_restricao_usinas_por_elemento.csv  cada elemento: as usinas atribuídas a ele (para conferir)
  motivo_restricao_gd.csv                 contribuição da geração distribuída (GD) em cada razão e por tecnologia
  motivo_restricao_elementos_mes_hora.csv cada elemento, em cada mês e às 13h e 19h: MW médio atribuído e % das
                                          horas no limite separando preços (para os mapas da rede mensais)
  conexao_limite_x_potencia.csv           elementos de conexão: limite do deck x potência instalada atrás
No fim, refaz os mapas da rede (etapa 19), que mostram o vertimento atribuído aqui a cada circuito.
  motivo_restricao_razao.csv              MWmed e GWh por razão, por grupo
  motivo_restricao_mensal_SIN.csv         MWmed do SIN por razão, mês a mês

MWmed = energia vertida no ano (MWh) ÷ horas do ano, média dos cenários (= GWh × 1000 ÷ 8760).

Uso:
  python motivo_restricao.py "<pasta do caso>" [--ano 2030] [--tecnologias eolica_solar|todas]
         [--tolerancia 1] [--carregamento 99] [--limite-excesso 20] [--top 30] [--carga-conexao 1]
Precisa: cmgbus, vergnd, acline_flow (e transformer_flow), sumcir/cmgsuc e demxba (.hdr/.bin) na pasta
do caso, o deck (dcirc, dtrans, ddcline/dcnvlcc, csumcirc...) e as tabelas do pacote. Lê vários GB: leva o tempo
parecido com o da etapa 7.
"""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base, INCLUIR_GD, eh_gd, periodos_do_caso                 # noqa: E402
from agrega_saidas_uf import mes_ano, ids_subsistemas                             # noqa: E402
from gargalo_cmo import (abrir, bloco, ler_tab, mapear_usinas, Carga, cmo_referencia,  # noqa: E402
                         modo_referencia, banda_referencia)
from gargalo_linhas import circuitos_do_ano                                       # noqa: E402
from limites_uf import SEM_LIMITE                                                 # noqa: E402
from classificacao_vertimento import preparar_somas, somas_no_limite             # noqa: E402
from rede_conexao import Topologia, carga_media_por_barra, potencia_por_barra      # noqa: E402
from graficos_uf import ORDEM_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np    # noqa: E402

TECS = {'eolica_solar': ('Eolica', 'Solar', 'GD Solar'), 'todas': None}
COR_TIPO = {'linha': '#2a78d6', 'trafo': '#eb6834', 'soma': '#6250d6', 'sem': '#a3a29a',
            'cx_linha': '#1baf7a', 'cx_trafo': '#0d7a52'}
ROT_TIPO = {'linha': 'linha de transmissão', 'trafo': 'transformador', 'soma': 'soma de circuitos (intercâmbio)',
            'sem': 'gargalo sem elemento identificado',
            'cx_linha': 'linha de conexão (radial, só geração)', 'cx_trafo': 'transformador de conexão (radial, só geração)'}
CONEXAO = ('cx_linha', 'cx_trafo')
RAZOES = [('conexao', 'Capacidade de conexão: trafo ou linha radial só de geração', '#1baf7a'),
          ('eletrica_elemento', 'Confiabilidade elétrica: elemento da rede identificado', '#e34948'),
          ('eletrica_sem', 'Confiabilidade elétrica: sem elemento identificado', '#f2a3a2'),
          ('energetica', 'Energética (excesso no sistema, CMO do SIN baixo)', '#a3a29a'),
          ('operativa', 'Restrição operativa (sem gargalo, CMO do SIN alto)', '#eda100')]
J_CX, J_EL, J_SEM, J_ENE, J_OPE = range(5)
CLASSE = {J_CX: 'conexão', J_EL: 'rede (confiabilidade)', J_SEM: 'sem elemento identificado'}


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


# ----------------------------------------------------------------------------
# gráfico no formato do painel do ONS
# ----------------------------------------------------------------------------
def figura(titulo, sub, elems, valores, razoes, total, arq, top=30, conexao=False):
    """elems: lista de dict(nome, tipo); valores: MWmed por elemento; razoes: MWmed por razão.
    conexao=False: ranking só dos elementos da rede (confiabilidade); True: só os de conexão."""
    ordem = [i for i in np.argsort(-valores) if valores[i] > 0
             and (elems[i]['tipo'] in CONEXAO) == conexao][:top]
    n = max(len(ordem), 1)
    fig = plt.figure(figsize=(15.5, max(5.5, 0.3 * n + 2.6)))
    ax = fig.add_axes([0.30, 0.11, 0.40, 0.77])
    y = np.arange(len(ordem))[::-1]
    vmax = max([valores[i] for i in ordem] + [1e-9])
    for yy, i in zip(y, ordem):
        e = elems[i]
        v = valores[i]
        ax.barh(yy, v, color=COR_TIPO[e['tipo']], height=0.72, edgecolor=FUNDO, linewidth=0.8)
        pct = 100 * v / total if total > 0 else 0
        if v >= 0.18 * vmax:
            ax.text(v / 2, yy, f'{br(pct, 1)}%', ha='center', va='center', fontsize=7.5, color='white',
                    fontweight='bold')
        ax.text(v + vmax * 0.01, yy, br(v, 1 if v < 10 else 0) + ('' if v >= 0.18 * vmax else f'  ({br(pct, 1)}%)'),
                ha='left', va='center', fontsize=7.5, color=TEXTO)
    ax.set_yticks(y, [elems[i]['rotulo'] for i in ordem], fontsize=7.8)
    ax.set_xlim(0, vmax * 1.22)
    ax.set_ylim(-0.6, len(ordem) - 0.4)
    ax.set_xlabel('MWmed no ano (média dos cenários)')
    from matplotlib.ticker import FuncFormatter
    fmt_eixo = FuncFormatter(lambda v, _: br(v))
    ax.xaxis.set_major_formatter(fmt_eixo)
    ax.grid(axis='x', color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    ax.set_title('Restrição por capacidade de conexão, por elemento (MWmed)' if conexao else
                 'Motivo de restrição por confiabilidade elétrica, elementos da rede (MWmed)', loc='left', fontsize=10.5)
    if not ordem:
        ax.text(0.5, 0.5, 'sem restrição ' + ('de conexão' if conexao else 'elétrica da rede') + ' no período',
                transform=ax.transAxes, ha='center', color=TEXTO2)
    # razões
    ar = fig.add_axes([0.78, 0.50, 0.20, 0.36])
    vals = [razoes.get(k, 0.0) for k, _, _ in RAZOES]
    yr = np.arange(len(RAZOES))[::-1]
    vm = max(vals + [1e-9])
    for yy, (k, nome, cor), v in zip(yr, RAZOES, vals):
        ar.barh(yy, v, color=cor, height=0.65)
        ar.text(v + vm * 0.02, yy, f'{br(v, 1 if v < 10 else 0)} ({br(100 * v / total if total else 0, 1)}%)',
                va='center', fontsize=7.5, color=TEXTO)
    ar.set_yticks(yr, [nome.replace(': ', ':\n').replace(' (', '\n(') for _, nome, _ in RAZOES], fontsize=6.9)
    ar.set_xlim(0, vm * 1.6)
    ar.set_xlabel('MWmed', fontsize=8)
    ar.tick_params(axis='x', labelsize=7.5)
    ar.xaxis.set_major_formatter(fmt_eixo)
    ar.xaxis.set_major_locator(plt.MaxNLocator(3))
    for sp in ('top', 'right'):
        ar.spines[sp].set_visible(False)
    ar.set_title(f'Razão da restrição\n(total {br(total, 0)} MWmed)', loc='left', fontsize=10)
    # legenda dos tipos
    from matplotlib.patches import Patch
    tipos_leg = CONEXAO if conexao else ('linha', 'trafo', 'soma', 'sem')
    fig.legend(handles=[Patch(color=COR_TIPO[k], label=ROT_TIPO[k]) for k in tipos_leg],
               loc='upper left', bbox_to_anchor=(0.765, 0.40), fontsize=8, frameon=False,
               title='cor da barra = tipo do elemento', title_fontsize=8, alignment='left')
    fig.suptitle(titulo, x=0.01, y=0.985, ha='left', fontsize=14, fontweight='bold')
    fig.text(0.01, 0.935, sub, fontsize=8.5, color=TEXTO2)
    fig.text(0.01, 0.01, 'Cada MWh vertido tem um único motivo: o elemento no limite de maior custo que prende a '
             'usina naquela hora (linha/trafo: mesma ilha de preço da ponta mais barata, ligada a ela pela rede, custo = '
             'diferença de CMO; soma de circuitos: estado no lado preso, custo = cmgsuc).\nConexão = trafo ou linha '
             'radial cujo lado de fora da rede só tem geração (coletor/elevador). Os valores podem ser somados. '
             'Simulação do SDDP (rede e limites do deck do PDE), não a operação real. % = parte do vertimento total '
             'do grupo.', fontsize=7.0, color=TEXTO2)
    fig.savefig(arq, dpi=115)
    plt.close(fig)


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tecnologias', choices=list(TECS), default='eolica_solar',
                   help='eolica_solar (padrão, como o painel do ONS) ou todas as renováveis')
    p.add_argument('--tolerancia', type=float, default=1.0)
    p.add_argument('--carregamento', type=float, default=99.0)
    p.add_argument('--limite-excesso', type=float, default=20.0)
    p.add_argument('--top', type=int, default=30)
    p.add_argument('--prioridade', choices=['custo', 'circuito', 'soma'], default='custo',
                   help='quando a usina está presa por mais de um elemento: o de maior custo (padrão), sempre o '
                        'circuito, ou sempre a soma de circuitos')
    p.add_argument('--estados', type=int, default=12, help='gráficos dos N estados com mais vertimento')
    p.add_argument('--ilha-preco', choices=['sim', 'nao'], default='sim',
                   help='sim (padrão): em elemento em malha, a usina tem de estar na mesma ilha de preço da ponta '
                        'barata naquela hora; nao: só preço igual e mesma parte da rede (como antes, mais rápido)')
    p.add_argument('--sem-mapas', action='store_true', help='não refaz os mapas da rede (etapa 19) no fim')
    p.add_argument('--horas', help='horas para os resultados por hora, ex.: "19", "18-22" ou "13 18-22" (padrão: as '
                                   'escolhidas no rodar_tudo; sem elas, 13 19)')
    p.add_argument('--carga-conexao', type=float, default=1.0,
                   help='elemento radial é de CONEXÃO se a carga média do lado de fora da rede é até este valor (MW)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    a.caso = a.caso.strip().strip('"')
    a.ilha_preco = a.ilha_preco == 'sim'
    tol, frac, lim_exc = a.tolerancia, a.carregamento / 100, a.limite_excesso
    saida = a.saida or os.path.join(a.caso, 'resultados_uf', 'motivo_restricao')
    os.makedirs(os.path.join(saida, 'por_estado'), exist_ok=True)

    print('Abrindo as saídas do SDDP (cmgbus, vergnd, acline_flow, transformer_flow, demxba)...')
    cmg = abrir(a.caso, 'cmgbus')
    ver = abrir(a.caso, 'vergnd')
    fl = {'linha': abrir(a.caso, 'acline_flow'), 'trafo': abrir(a.caso, 'transformer_flow', obrigatorio=False)}
    for h in [ver] + [x for x in fl.values() if x is not None]:
        if h['horas'] != cmg['horas'] or h['n_cen'] != cmg['n_cen']:
            sys.exit(f'ERRO: {h["nome"]} tem horas/cenários diferentes do cmgbus (rodadas diferentes?)')
    estagios = [e for e in range(cmg['n_estagios']) if mes_ano(cmg, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = cmg['n_cen']
    carga = Carga(a.caso, cmg)
    modo_ref = modo_referencia(a.caso)
    if modo_ref == 'mediana':
        modo_ref = 'demanda'
    banda_ref = banda_referencia(a.caso)
    print(f'  CMO de referência do SIN: {modo_ref} (banda das áreas isoladas {banda_ref:g} $/MWh)')

    # --- usinas -----------------------------------------------------------------------------------
    M = mapear_usinas(a, {'ren': ver, 'hid': None}, cmg)
    ca_cols = M['ca_cols']
    us = M['usinas']['ren']
    tecs = TECS[a.tecnologias]
    sel = np.array([tecs is None or x[3] in tecs for x in us])
    us = [x for x, s in zip(us, sel) if s]
    cols_v = M['cols_fonte']['ren'][sel]
    nb_us = [b for b, s in zip(M['nome_barra']['ren'], sel) if s]
    nome_sigla, ordem_sub = ids_subsistemas(a.caso)
    barras = [b for b in ler_tab(os.path.join(a.tabelas, 'barras_uf.csv')) if b['rede'] == 'CA']
    sig = lambda b: (nome_sigla.get(b['subsistema'].upper(), b['subsistema'][:2].upper())  # noqa: E731
                     if b.get('subsistema') else '??')
    sub_nome = {b['nome']: sig(b) for b in barras}
    sub_cod = {int(b['codigo']): sig(b) for b in barras}
    uf_cod = {int(b['codigo']): b['uf'] for b in barras}
    nome_cod = {int(b['codigo']): b['nome'] for b in barras}
    ufs = list(ORDEM_UF)
    subs_us = [sub_nome.get(nb, '??') for nb in nb_us]
    subs = [s for s in ordem_sub if s in set(subs_us)] + sorted(set(subs_us) - set(ordem_sub) - {'??'})
    iu, isb = {u: i for i, u in enumerate(ufs)}, {s: i for i, s in enumerate(subs)}
    u_us = np.array([iu.get(x[2], -1) for x in us])
    s_us = np.array([isb.get(s, -1) for s in subs_us])
    c_us = np.array([x[1] for x in us])
    grupos = ['SIN'] + subs + ufs
    G_sub = np.where(s_us >= 0, 1 + s_us, -1)
    G_uf = np.where(u_us >= 0, 1 + len(subs) + u_us, -1)
    print(f'  {len(us)} usinas ({"eólica e fotovoltaica" if tecs else "todas as renováveis"}'
          f'{", com a GD solar" if tecs and INCLUIR_GD else ""})')

    # --- circuitos (linhas e transformadores monitorados com limite) --------------------------------
    circ = circuitos_do_ano(a.caso, a.ano)
    col_cmg = {n: i for i, n in enumerate(cmg['nomes'])}

    # --- topologia da rede (v16_3_1): elementos radiais, lado de cada um e classe (conexão ou rede) ----
    T = Topologia(a.caso, a.ano, circ, barras, carga_media_por_barra(carga, cmg, estagios[0]), a.carga_conexao)
    if not T.tem_carga:
        print('  AVISO: sem demxba: elemento radial é de conexão se o lado de fora da rede tem até 5 barras')
    pn_us = np.array([T.no_barra(nb) for nb in nb_us], int)
    col_no = T.colunas_cmg(cmg)
    tempo_ilha = [0.0, 0]
    print(f'  rede: {T.n_nos} barras, {T.n_circ} circuitos em operação ({T.n_dc} elos CC), {T.n_partes} partes '
          f'conexas, {len(T.filho)} circuitos radiais')
    if (pn_us < 0).any():
        print(f'  AVISO: {int((pn_us < 0).sum())} usinas sem barra na rede: para elas vale só o critério de preço '
              f'(e não entram em elementos de conexão)')
    # potência instalada ligada a cada barra (deck, fim do ano) e acumulada pelo lado de fora dos radiais
    pot_b = potencia_por_barra(a.caso, a.ano)
    pot_no = np.zeros((T.n_nos, 3))
    for cod, v3 in pot_b.items():
        i_ = T.no_cod(cod)
        if i_ >= 0:
            pot_no[i_] += v3
    ac_pot = [T.acumulado(pot_no[:, k]) for k in range(3)]
    elems = []                                     # lista de dict(nome, tipo, rotulo, ...)
    CI = {}
    for tipo, h in fl.items():
        if h is None:
            continue
        info = [circ.get((tipo, n)) for n in h['nomes']]
        lim = np.array([c['limite'] if c and c['opera'] and 0 < c['limite'] < SEM_LIMITE else np.nan for c in info])
        mon = np.array([bool(c and c['mon'] == 1) for c in info])
        usar = np.nonzero(mon & np.isfinite(lim))[0]
        de = [info[k]['de'] for k in usar]
        pa = [info[k]['para'] for k in usar]
        base = len(elems)
        bv, fs = [], []
        for k, d_, p_ in zip(usar, de, pa):
            ufs_ = f'{uf_cod.get(d_, "?")}–{uf_cod.get(p_, "?")}'
            v, fora_sub, n_fora, c_fora, cx = T.radial(tipo, h['nomes'][k])
            bv.append(v)
            fs.append(fora_sub)
            pot = [T.soma_fora(ac, v, fora_sub) for ac in ac_pot] if v >= 0 else [0.0, 0.0, 0.0]
            elems.append(dict(nome=h['nomes'][k], tipo=('cx_' + tipo) if cx else tipo, uf_de=uf_cod.get(d_, ''),
                              uf_para=uf_cod.get(p_, ''), radial=v >= 0, n_fora=n_fora, c_fora=c_fora,
                              limite=float(lim[k]), pot=pot,
                              emergencia=circ[(tipo, h['nomes'][k])].get('emergencia', float('nan')),
                              rotulo=f'{"LT" if tipo == "linha" else "TR"} {h["nomes"][k]} ({ufs_})'))
        CI[tipo] = dict(h=h, cols=usar, lim=lim[usar], bv=np.array(bv, int), fs=np.array(fs, bool),
                        cx=np.array([x['tipo'] in CONEXAO for x in elems[base:]], bool),
                        nde=np.array([T.no_cod(d_) for d_ in de], int),
                        npa=np.array([T.no_cod(p_) for p_ in pa], int),
                        cde=np.array([col_cmg.get(nome_cod.get(d_, ''), -1) for d_ in de]),
                        cpa=np.array([col_cmg.get(nome_cod.get(p_, ''), -1) for p_ in pa]),
                        sde=np.array([isb.get(sub_cod.get(d_, '??'), -2) for d_ in de]),
                        spa=np.array([isb.get(sub_cod.get(p_, '??'), -3) for p_ in pa]),
                        base=base)
        n_rad = sum(1 for x in elems[base:] if x['radial'])
        n_cx = sum(1 for x in elems[base:] if x['tipo'] in CONEXAO)
        print(f'  {h["nome"]}: {len(usar)} {tipo}s monitorados com limite ({n_rad} radiais, {n_cx} de conexão)')
    # --- somas de circuitos -----------------------------------------------------------------------
    print('Lendo as somas de circuitos do deck e as saídas sumcir/cmgsuc...')
    SC = preparar_somas(a, ufs, subs)
    base_soma = len(elems)
    fator_suc = 1.0
    if SC:
        for s in SC['somas']:
            elems.append(dict(nome=s['nome'], tipo='soma', uf_de='', uf_para='', radial=False, n_fora=0, c_fora=0.0,
                              limite=float('nan'), pot=[0.0, 0.0, 0.0], emergencia=float('nan'),
                              rotulo=f'Soma {s["nome"]}'))
        if SC['suc'] is not None:
            un = SC['suc']['unidade'].lower()
            fator_suc = 1000.0 if un.startswith('k') else 1.0
            print(f'  custo das somas: cmgsuc em {SC["suc"]["unidade"]} x {fator_suc:g} -> $/MWh')
    i_sem = len(elems)
    elems.append(dict(nome='gargalo sem elemento identificado', tipo='sem', uf_de='', uf_para='', radial=False,
                      n_fora=0, c_fora=0.0, limite=float('nan'), pot=[0.0, 0.0, 0.0], emergencia=float('nan'),
                      rotulo='Gargalo sem elemento identificado'))
    nE = len(elems)
    j_elem = np.array([J_CX if x['tipo'] in CONEXAO else J_SEM if x['tipo'] == 'sem' else J_EL for x in elems])

    # --- acumuladores -----------------------------------------------------------------------------
    nG = len(grupos)
    acc = np.zeros((nG, nE))                         # MWh por grupo e elemento (razão elétrica)
    raz = np.zeros((nG, len(RAZOES)))                # MWh por grupo e razão
    raz_m = np.zeros((12, len(RAZOES)))              # SIN, por mês
    horas_m = np.zeros(12)
    n_horas = 0
    t0 = time.time()
    custo_circ, custo_soma = [], []                  # amostra dos custos, para conferir a escala no log
    nU = len(us)
    RU = np.zeros((nU, len(RAZOES)))                 # MWh por usina e razão
    UE_k, UE_v = np.zeros(0, np.int64), np.zeros(0)  # MWh por par (elemento, usina): chave = elemento * nU + usina
    horas_lim = np.zeros(nE)                         # horas x cenários no limite separando preços
    # v16_3_1: por mês e às 13h e 19h (mapas da rede mensais): [elemento, mês, (mês todo | 13h | 19h)]
    PER = periodos_do_caso(os.path.join(a.caso, 'resultados_uf'), a.horas)
    nS = 1 + len(PER)                                # posição 0 = todas as horas do mês; 1.. = períodos escolhidos
    H_SLOT = {h: [1 + k for k, p_ in enumerate(PER) if h in p_['idx']] for h in range(24)}   # hora -> posições
    acc_mh = np.zeros((nE, 12, nS))                  # MWh atribuídos (SIN)
    lim_mh = np.zeros((nE, 12, nS))                  # horas x cenários no limite separando preços
    n_mh3 = np.zeros((12, nS))                       # horas x cenários de cada mês e período
    raz_p = np.zeros((len(RAZOES), 12, nS))          # MWh de cada razão (SIN) em cada mês e período
    blk_k, blk_v = [], []

    def somar(X, quem, idx_elem=None, j_raz=None):
        """Soma o MW X (vetor) das usinas `quem` no SIN, subsistema e estado de cada uma (e por usina)."""
        for Gi in (np.zeros(len(quem), int), G_sub[quem], G_uf[quem]):
            ok = Gi >= 0
            if idx_elem is not None:
                np.add.at(acc, (Gi[ok], idx_elem[ok]), X[ok])
            else:
                np.add.at(raz[:, j_raz], Gi[ok], X[ok])
        if idx_elem is not None:
            np.add.at(RU, (quem, j_elem[idx_elem]), X)
            pos = X > 0
            blk_k.append(idx_elem[pos].astype(np.int64) * nU + quem[pos])
            blk_v.append(X[pos])
        else:
            RU[quem, j_raz] += X

    for e in estagios:
        m = mes_ano(cmg, e)[0]
        for c in range(n_cen):
            P = bloco(cmg, e, c)
            nh = P.shape[0]
            D = carga.matriz(e, c) if carga.ok else None
            ref = cmo_referencia(P, D, ca_cols, modo_ref if D is not None else 'mediana', banda_ref)
            V = bloco(ver, e, c)[:, cols_v] * 1000.0                         # MW
            Pp = np.where(c_us >= 0, P[:, np.clip(c_us, 0, None)], ref[:, None])
            g1 = (Pp < ref[:, None] - tol) & (c_us >= 0)[None, :]
            # somas no limite: lado preso por estado e custo
            if SC:
                nsup, ninf = somas_no_limite(SC, e, c, m, frac)
                CS = np.zeros((nh, SC['S']))
                if SC['suc'] is not None:
                    Dsuc = bloco(SC['suc'], e, c)
                    for j in np.nonzero(SC['cs'] >= 0)[0]:
                        CS[:, j] = np.abs(Dsuc[:, SC['cs'][j]]) * fator_suc
                if len(custo_soma) < 200000:
                    custo_soma.extend(CS[nsup | ninf][:2000].tolist())
                PRESO = ((nsup.astype(float) @ SC['OU'] + ninf.astype(float) @ SC['DU']) > 0)    # horas x UF
                ok = u_us >= 0
                pres = np.zeros_like(g1)
                pres[:, ok] = PRESO[:, u_us[ok]]
            else:
                nsup = ninf = None
                pres = np.zeros_like(g1)
            el = (g1 | pres) & (V > 0)
            resto = ~(g1 | pres)
            baixo = (ref <= lim_exc)[:, None]
            # razões energética e operativa
            hd_b = np.arange(nh) % 24
            for j_raz, mask in ((J_ENE, resto & baixo), (J_OPE, resto & ~baixo)):
                X = (V * mask).sum(axis=0)
                somar(X, np.arange(len(us)), j_raz=j_raz)
                raz_m[m - 1, j_raz] += X.sum()
                Xh = (V * mask).sum(axis=1)
                raz_p[j_raz, m - 1, 0] += Xh.sum()
                for k, p_ in enumerate(PER):
                    raz_p[j_raz, m - 1, 1 + k] += Xh[np.isin(hd_b, p_['idx'])].sum()
            # circuitos no limite separando preços: (hora, elemento, preço baixo, subsistema baixo, custo)
            H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = [], [], [], [], [], [], [], [], []
            for tipo, ci in CI.items():
                F = np.abs(bloco(ci['h'], e, c)[:, ci['cols']])
                with np.errstate(invalid='ignore'):
                    no_lim = F >= frac * ci['lim']
                hh, kk = np.nonzero(no_lim)
                if not len(hh):
                    continue
                pde = np.where(ci['cde'][kk] >= 0, P[hh, np.clip(ci['cde'][kk], 0, None)], np.nan)
                ppa = np.where(ci['cpa'][kk] >= 0, P[hh, np.clip(ci['cpa'][kk], 0, None)], np.nan)
                sep = np.abs(pde - ppa) > tol
                hh, kk, pde, ppa = hh[sep], kk[sep], pde[sep], ppa[sep]
                baixo_de = pde <= ppa
                LN_.append(np.where(baixo_de, ci['nde'][kk], ci['npa'][kk]))
                BV_.append(ci['bv'][kk])
                FS_.append(ci['fs'][kk])
                CX_.append(ci['cx'][kk])
                H_.append(hh)
                E_.append(ci['base'] + kk)
                PL_.append(np.where(baixo_de, pde, ppa))
                SL_.append(np.where(baixo_de, ci['sde'][kk], ci['spa'][kk]))
                C_.append(np.abs(pde - ppa))
                if len(custo_circ) < 200000:
                    custo_circ.extend(np.abs(pde - ppa)[:2000].tolist())
            if H_:
                H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = (np.concatenate(x) for x in
                                                            (H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_))
                o = np.argsort(H_, kind='stable')
                H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = (x[o] for x in (H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_))
                np.add.at(horas_lim, E_, 1)
                np.add.at(lim_mh[:, m - 1, 0], E_, 1)
                for k, p_ in enumerate(PER):
                    np.add.at(lim_mh[:, m - 1, 1 + k], E_[np.isin(H_ % 24, p_['idx'])], 1)
                ini = np.searchsorted(H_, np.arange(nh + 1))
            else:
                ini = np.zeros(nh + 1, int)
            # atribuição hora a hora (só horas com vertimento elétrico)
            for hh in np.nonzero(el.any(axis=1))[0]:
                q = np.nonzero(el[hh])[0]                                   # usinas com restrição elétrica
                x = V[hh, q]
                best_c = np.full(len(q), -1.0)
                best_e = np.full(len(q), i_sem)
                a0, a1 = ini[hh], ini[hh + 1]
                if a1 > a0:
                    pl, sl, cc_, ee, cx_ = PL_[a0:a1], SL_[a0:a1], C_[a0:a1], E_[a0:a1], CX_[a0:a1][None, :]
                    Mx = (np.abs(Pp[hh, q][:, None] - pl[None, :]) <= tol) \
                        & ((s_us[q][:, None] == sl[None, :]) | cx_) & g1[hh, q][:, None]
                    # v16_3_1: a usina tem de estar ligada pela rede à ponta barata (mesma parte conexa); se o
                    # elemento é radial, a usina e a ponta barata têm de estar no lado de FORA dele (o bolsão
                    # que o elemento liga à rede principal); usina ou ponta sem nó: só o preço (menos conexão)
                    if Mx.any():
                        Mx &= T.casa(pn_us[q][:, None], LN_[a0:a1][None, :], BV_[a0:a1][None, :],
                                     FS_[a0:a1][None, :], cx_)
                    # elemento em malha: a usina tem de estar na mesma ILHA DE PREÇO da ponta barata naquela
                    # hora (ligada a ela por circuitos com o mesmo CMO nas duas pontas)
                    malha = (BV_[a0:a1] < 0)[None, :]
                    if a.ilha_preco and (Mx & malha).any():
                        t_ilha = time.time()
                        IL = T.ilhas_de_preco(np.where(col_no >= 0, P[hh, np.clip(col_no, 0, None)], np.nan), tol)
                        tempo_ilha[0] += time.time() - t_ilha
                        tempo_ilha[1] += 1
                        pq, ln = pn_us[q][:, None], LN_[a0:a1][None, :]
                        mesma = IL[pq] == IL[ln]
                        Mx &= ~malha | np.where((pq >= 0) & (ln >= 0), mesma, True)
                    if Mx.any():
                        # a conexão saturada da própria usina vem antes de qualquer outro elemento: o MW a mais
                        # da usina não sai do bolsão (mesma regra da etapa 14)
                        W = np.where(Mx, cc_[None, :] + np.where(cx_, 1e12, 0.0), -1.0)
                        k = W.argmax(axis=1)
                        tem = W[np.arange(len(q)), k] > best_c
                        best_c[tem] = W[np.arange(len(q)), k][tem]
                        best_e[tem] = ee[k][tem]
                if SC and (nsup[hh].any() or ninf[hh].any()):
                    ativas = np.nonzero(nsup[hh] | ninf[hh])[0]
                    uq = u_us[q]
                    for j in ativas:
                        lado = SC['OU'][j] if nsup[hh, j] else SC['DU'][j]
                        presa = (uq >= 0) & (lado[np.clip(uq, 0, None)] > 0)
                        cj = CS[hh, j] if SC['suc'] is not None else 0.0
                        if a.prioridade == 'soma':
                            cj += 1e9
                        elif a.prioridade == 'circuito':
                            cj = -0.5                                  # só onde nenhum circuito prende
                        tem = presa & (cj > best_c)
                        best_c[tem] = cj
                        best_e[tem] = base_soma + j
                somar(x, q, idx_elem=best_e)
                np.add.at(acc_mh[:, m - 1, 0], best_e, x)
                for j_ in H_SLOT[hh % 24]:
                    np.add.at(acc_mh[:, m - 1, j_], best_e, x)
                for j in (J_CX, J_EL, J_SEM):
                    vj = x[j_elem[best_e] == j].sum()
                    raz_p[j, m - 1, 0] += vj
                    for j_ in H_SLOT[hh % 24]:
                        raz_p[j, m - 1, j_] += vj
                for j in (J_CX, J_EL, J_SEM):
                    raz_m[m - 1, j] += x[j_elem[best_e] == j].sum()
            if blk_k:
                kk_, vv_ = np.concatenate([UE_k] + blk_k), np.concatenate([UE_v] + blk_v)
                UE_k, inv = np.unique(kk_, return_inverse=True)
                UE_v = np.bincount(inv, weights=vv_)
                blk_k.clear()
                blk_v.clear()
            horas_m[m - 1] += nh
            n_mh3[m - 1, 0] += nh
            for k, p_ in enumerate(PER):
                n_mh3[m - 1, 1 + k] += int(np.isin(np.arange(nh) % 24, p_['idx']).sum())
            n_horas += nh
        print(f'  {MESES[m - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # razões elétricas a partir da atribuição
    for j in (J_CX, J_EL, J_SEM):
        raz[:, j] = acc[:, j_elem == j].sum(axis=1)
    k_mw = 1 / n_cen / (n_horas / n_cen)            # MWh somados -> MWmed (média dos cenários, horas do ano)
    k_gwh = 1 / n_cen / 1000
    MWmed, Rmed = acc * k_mw, raz * k_mw

    # --- CSVs -------------------------------------------------------------------------------------
    tipo_g = ['SIN'] + ['subsistema'] * len(subs) + ['estado'] * len(ufs)
    with open(os.path.join(saida, 'motivo_restricao_elementos.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo_grupo', 'grupo', 'posicao', 'elemento', 'tipo_elemento', 'classe', 'uf_de', 'uf_para',
                    'MWmed', 'GWh', 'pct_do_vertimento_do_grupo', 'radial', 'barras_do_lado_de_fora',
                    'carga_media_do_lado_de_fora_MW', 'limite_no_deck', 'potencia_instalada_do_lado_de_fora_MW'])
        for g, nome in enumerate(grupos):
            tot = Rmed[g].sum()
            for r, i in enumerate([i for i in np.argsort(-MWmed[g]) if MWmed[g, i] > 0]):
                e_ = elems[i]
                w.writerow([tipo_g[g], nome, r + 1, e_['nome'], ROT_TIPO[e_['tipo']], CLASSE[j_elem[i]],
                            e_['uf_de'], e_['uf_para'], round(MWmed[g, i], 3), round(acc[g, i] * k_gwh, 4),
                            round(100 * MWmed[g, i] / tot, 3) if tot > 0 else '', 'sim' if e_['radial'] else 'não',
                            e_['n_fora'] if e_['radial'] else '', round(e_['c_fora'], 2) if e_['radial'] else '',
                            round(e_['limite'], 1) if e_['limite'] == e_['limite'] else '',
                            round(sum(e_['pot']), 1) if e_['radial'] else ''])
    # elementos de conexão: limite do deck x potência instalada do lado de fora (para achar erro no deck)
    n_us_e = np.bincount(UE_k // nU, minlength=nE) if len(UE_k) else np.zeros(nE, int)
    cx_idx = [i for i, x in enumerate(elems) if x['tipo'] in CONEXAO]
    sit_cont = {}

    def situacao(pt, lim_):
        if lim_ <= 0 or lim_ != lim_:
            return 'sem limite'
        r_ = pt / lim_
        return ('POTÊNCIA ACIMA DO LIMITE: conferir o deck' if r_ > 1.0 + 1e-6 else
                'potência entre 90% e 100% do limite' if r_ > 0.9 else 'potência abaixo de 90% do limite')
    with open(os.path.join(saida, 'conexao_limite_x_potencia.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['elemento', 'tipo_elemento', 'uf', 'limite_no_deck', 'limite_emergencia_no_deck',
                    'potencia_renovavel_MW', 'potencia_hidreletrica_MW', 'potencia_termica_MW', 'potencia_total_MW',
                    'potencia_sobre_limite_pct', 'situacao', 'pct_das_horas_no_limite', 'vertimento_atribuido_MWmed',
                    'vertimento_atribuido_GWh', 'usinas_atribuidas', 'barras_do_lado_de_fora',
                    'carga_media_do_lado_de_fora_MW'])
        for i in sorted(cx_idx, key=lambda i: (-MWmed[0, i], -sum(elems[i]['pot']) / max(elems[i]['limite'], 1e-9))):
            e_ = elems[i]
            pt = sum(e_['pot'])
            sit = situacao(pt, e_['limite'])
            sit_cont[sit] = sit_cont.get(sit, 0) + 1
            w.writerow([e_['nome'], ROT_TIPO[e_['tipo']], e_['uf_de'] if e_['uf_de'] == e_['uf_para'] else
                        f'{e_["uf_de"]}-{e_["uf_para"]}', round(e_['limite'], 1),
                        round(e_['emergencia'], 1) if e_['emergencia'] == e_['emergencia'] else '',
                        *[round(x, 1) for x in e_['pot']], round(pt, 1),
                        round(100 * pt / e_['limite'], 1) if e_['limite'] > 0 else '', sit,
                        round(100 * horas_lim[i] / max(n_horas, 1), 2), round(MWmed[0, i], 3),
                        round(acc[0, i] * k_gwh, 4), int(n_us_e[i]), e_['n_fora'], round(e_['c_fora'], 2)])
    with open(os.path.join(saida, 'motivo_restricao_razao.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo_grupo', 'grupo', 'razao', 'MWmed', 'GWh', 'pct'])
        for g, nome in enumerate(grupos):
            tot = Rmed[g].sum()
            for j, (k, rot, _) in enumerate(RAZOES):
                w.writerow([tipo_g[g], nome, rot, round(Rmed[g, j], 3), round(raz[g, j] * k_gwh, 4),
                            round(100 * Rmed[g, j] / tot, 3) if tot > 0 else ''])
    # por usina: razões e o elemento que mais a prende; e as usinas de cada elemento
    ue_e, ue_u = UE_k // nU, UE_k % nU
    UEm = UE_v * k_mw
    princ = {}
    for e_, u_, v_ in zip(ue_e, ue_u, UEm):
        if elems[e_]['tipo'] != 'sem' and v_ > princ.get(u_, (None, 0.0))[1]:
            princ[u_] = (e_, v_)
    RUm = RU * k_mw
    with open(os.path.join(saida, 'motivo_restricao_usinas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['usina', 'tecnologia', 'uf', 'subsistema', 'barra', 'vertimento_MWmed']
                   + [f'{k}_MWmed' for k, _, _ in RAZOES] + ['elemento_principal', 'classe_do_elemento_principal',
                                                            'elemento_principal_MWmed'])
        for u in np.argsort(-RUm.sum(axis=1)):
            if RUm[u].sum() <= 0:
                continue
            ep = princ.get(u)
            w.writerow([us[u][0], us[u][3], us[u][2], subs_us[u], nb_us[u], round(RUm[u].sum(), 3)]
                       + [round(x, 3) for x in RUm[u]]
                       + ([elems[ep[0]]['nome'], CLASSE[j_elem[ep[0]]], round(ep[1], 3)] if ep else ['', '', '']))
    tot_e = np.bincount(ue_e, weights=UEm, minlength=nE)
    with open(os.path.join(saida, 'motivo_restricao_usinas_por_elemento.csv'), 'w', encoding='utf-8-sig',
              newline='') as f:
        w = csv.writer(f)
        w.writerow(['elemento', 'tipo_elemento', 'classe', 'elemento_MWmed', 'usina', 'tecnologia', 'uf', 'barra',
                    'MWmed', 'GWh', 'pct_do_elemento'])
        for i in np.lexsort((-UEm, -tot_e[ue_e])):
            e_, u = elems[ue_e[i]], ue_u[i]
            w.writerow([e_['nome'], ROT_TIPO[e_['tipo']], CLASSE[j_elem[ue_e[i]]], round(tot_e[ue_e[i]], 3),
                        us[u][0], us[u][3], us[u][2], nb_us[u], round(UEm[i], 3), round(UE_v[i] * k_gwh, 4),
                        round(100 * UEm[i] / tot_e[ue_e[i]], 2) if tot_e[ue_e[i]] > 0 else ''])
    # contribuição da geração distribuída (GD) em cada razão e por tecnologia
    tec_u = np.array([x[3] for x in us])
    gd_u = np.array([eh_gd(x[0], x[3]) for x in us], bool)
    with open(os.path.join(saida, 'motivo_restricao_gd.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['razao', 'total_MWmed', 'GD_MWmed', 'pct_GD', 'nao_GD_MWmed'] +
                   [f'{t}_MWmed' for t in sorted(set(tec_u))])
        for j, (k, rot, _) in enumerate(RAZOES + [('total', 'Total', '')]):
            col = RUm.sum(axis=1) if k == 'total' else RUm[:, j]
            tt, gd = col.sum(), col[gd_u].sum()
            w.writerow([rot, round(tt, 3), round(gd, 3), round(100 * gd / tt, 2) if tt > 0 else '', round(tt - gd, 3)] +
                       [round(col[tec_u == t].sum(), 3) for t in sorted(set(tec_u))])
    tot_gd, tot_all = RUm[gd_u].sum(), RUm.sum()
    if tot_all > 0:
        print(f'  geração distribuída (GD): {br(tot_gd, 0)} MWmed de {br(tot_all, 0)} ({br(100 * tot_gd / tot_all, 1)}%); '
              f'na razão elétrica: {br(RUm[gd_u][:, [J_CX, J_EL, J_SEM]].sum(), 0)} MWmed  (motivo_restricao_gd.csv)')
    # por mês e às 13h e 19h (mapas da rede mensais)
    with open(os.path.join(saida, 'motivo_restricao_elementos_mes_hora.csv'), 'w', encoding='utf-8-sig',
              newline='') as f:
        w = csv.writer(f)
        w.writerow(['elemento', 'tipo_elemento', 'classe', 'uf_de', 'uf_para', 'mes', 'periodo',
                    'MWmed_atribuido', 'pct_horas_no_limite_separando_precos'])
        for i in np.nonzero((acc_mh.sum(axis=(1, 2)) > 0) | (lim_mh.sum(axis=(1, 2)) > 0))[0]:
            e_ = elems[i]
            for mm in list(range(12)) + ['ano']:
                for j_, per in enumerate(['mes'] + [p_['rot'] for p_ in PER]):
                    if mm == 'ano':
                        if j_ == 0:
                            continue                                # o ano inteiro: motivo_restricao_elementos.csv
                        nn, ac, li = n_mh3[:, j_].sum(), acc_mh[i, :, j_].sum(), lim_mh[i, :, j_].sum()
                    else:
                        nn, ac, li = n_mh3[mm, j_], acc_mh[i, mm, j_], lim_mh[i, mm, j_]
                    if nn <= 0 or (ac <= 0 and li <= 0):
                        continue
                    w.writerow([e_['nome'], ROT_TIPO[e_['tipo']], CLASSE[j_elem[i]], e_['uf_de'], e_['uf_para'],
                                mm if mm == 'ano' else mm + 1, per, round(ac / nn, 3), round(100 * li / nn, 2)])
    # razões e elementos nas horas escolhidas: no ano (mes = ano) e em cada mês
    with open(os.path.join(saida, 'motivo_restricao_periodos.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['periodo', 'descricao', 'mes', 'item', 'tipo_item', 'classe', 'MWmed'])
        for k, p_ in enumerate(PER):
            j_ = 1 + k
            for mm in ['ano'] + list(range(12)):
                nn = n_mh3[:, j_].sum() if mm == 'ano' else n_mh3[mm, j_]
                if nn <= 0:
                    continue
                rz = raz_p[:, :, j_].sum(axis=1) if mm == 'ano' else raz_p[:, mm, j_]
                ac = acc_mh[:, :, j_].sum(axis=1) if mm == 'ano' else acc_mh[:, mm, j_]
                rot_m = mm if mm == 'ano' else mm + 1
                for jr, (kr, rot, _) in enumerate(RAZOES):
                    w.writerow([p_['rot'], p_['desc'], rot_m, rot, 'razão', '', round(rz[jr] / nn, 3)])
                for i in [i for i in np.argsort(-ac) if ac[i] > 0][:50]:
                    w.writerow([p_['rot'], p_['desc'], rot_m, elems[i]['nome'], ROT_TIPO[elems[i]['tipo']],
                                CLASSE[j_elem[i]], round(ac[i] / nn, 3)])
    with open(os.path.join(saida, 'motivo_restricao_mensal_SIN.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['mes'] + [f'{k}_MWmed' for k, _, _ in RAZOES])
        for mm in range(12):
            if horas_m[mm]:
                w.writerow([MESES[mm]] + [round(raz_m[mm, j] / n_cen / (horas_m[mm] / n_cen), 3)
                                          for j in range(len(RAZOES))])

    # --- gráficos ---------------------------------------------------------------------------------
    alcance = 'eólica e fotovoltaica' + (' (com a GD solar)' if tecs and INCLUIR_GD else '') if tecs \
        else 'todas as renováveis'
    feitos = []

    os.makedirs(os.path.join(saida, 'conexao'), exist_ok=True)

    def fazer(g, arq, nome_g, conexao=False):
        tot = Rmed[g].sum()
        if tot <= 0 or (conexao and Rmed[g, J_CX] <= 0):
            return
        razoes = {k: Rmed[g, j] for j, (k, _, _) in enumerate(RAZOES)}
        figura(f'Restrições de geração por {"capacidade de conexão" if conexao else "elemento da rede"}: '
               f'{nome_g}, {a.ano}',
               f'Vertimento de {alcance}, média dos {n_cen} cenários do SDDP. Total: {br(tot, 0)} MWmed '
               f'({br(raz[g].sum() * k_gwh, 0)} GWh no período).', elems, MWmed[g], razoes, tot, arq, top=a.top,
               conexao=conexao)
        feitos.append(os.path.relpath(arq, saida))

    # nas horas escolhidas (SIN, ano): o mesmo gráfico, com os MW médios dessas horas
    os.makedirs(os.path.join(saida, 'por_periodo'), exist_ok=True)
    for k, p_ in enumerate(PER):
        nn = n_mh3[:, 1 + k].sum()
        if nn <= 0:
            continue
        val = acc_mh[:, :, 1 + k].sum(axis=1) / nn
        rz = raz_p[:, :, 1 + k].sum(axis=1) / nn
        tot_p = rz.sum()
        if tot_p <= 0:
            continue
        for cx, pref in ((False, 'motivo_restricao'), (True, 'motivo_conexao')):
            arq = os.path.join(saida, 'por_periodo', f'{pref}_SIN_{p_["arq"]}.png')
            figura(f'Restrições de geração por {"capacidade de conexão" if cx else "elemento da rede"}: SIN completo, '
                   f'{a.ano}, {p_["desc"]}',
                   f'Vertimento de {alcance} nessas horas (MW médio no ano, média dos {n_cen} cenários). Total: '
                   f'{br(tot_p, 0)} MW médios.', elems, val, {kr: rz[jr] for jr, (kr, _, _) in enumerate(RAZOES)},
                   tot_p, arq, top=a.top, conexao=cx)
            feitos.append(os.path.relpath(arq, saida))
    tot_uf = [(Rmed[1 + len(subs) + iu[u]].sum(), u) for u in ufs]
    for cx, pasta, pref in ((False, saida, 'motivo_restricao'), (True, os.path.join(saida, 'conexao'), 'motivo_conexao')):
        fazer(0, os.path.join(pasta, f'{pref}_SIN.png'), 'SIN completo', cx)
        for s in subs:
            fazer(1 + isb[s], os.path.join(pasta, f'{pref}_{s}.png'), f'subsistema {s}', cx)
        for t, u in sorted(tot_uf, reverse=True)[:a.estados]:
            if t > 0:
                fazer(1 + len(subs) + iu[u], os.path.join(pasta if cx else os.path.join(saida, 'por_estado'),
                                                          f'{pref}_{u}.png'), u, cx)
    print(f'  {len(cx_idx)} elementos de conexão monitorados (conexao_limite_x_potencia.csv): ' +
          '; '.join(f'{v} com {k}' for k, v in sorted(sit_cont.items())))
    nomes_r = ['capacidade de conexão', 'confiabilidade com elemento', 'confiabilidade sem elemento', 'energética',
               'operativa']
    print(f'SIN: {br(Rmed[0].sum(), 0)} MWmed vertidos ({alcance}): ' +
          ', '.join(f'{nm} {br(100 * Rmed[0, j] / max(Rmed[0].sum(), 1e-9), 1)}%' for j, nm in enumerate(nomes_r)))
    if custo_circ and custo_soma:
        print(f'  escala dos custos ($/MWh, mediana / P90): circuitos no limite {np.median(custo_circ):.1f} / '
              f'{np.percentile(custo_circ, 90):.1f}; somas no limite {np.median(custo_soma):.1f} / '
              f'{np.percentile(custo_soma, 90):.1f}  (se forem de ordens de grandeza muito diferentes, use '
              f'--prioridade)')
    for j, nm in ((J_EL, 'rede (confiabilidade)'), (J_CX, 'conexão')):
        top5 = [i for i in np.argsort(-MWmed[0]) if MWmed[0, i] > 0 and j_elem[i] == j][:5]
        print(f'  maiores elementos de {nm}:')
        for i in top5:
            print(f'    {elems[i]["rotulo"]}: {br(MWmed[0, i], 1)} MWmed')
    if tempo_ilha[1]:
        print(f'  ilhas de preço: {tempo_ilha[1]} horas x cenários, {tempo_ilha[0]:.0f} s')
    print(f'Fim em {time.time() - t0:.0f} s. {len(feitos)} gráficos em {saida}')
    # os mapas da rede (etapa 19) usam o vertimento atribuído aqui: refaz os mapas
    if not a.saida and not a.sem_mapas:
        print('')
        print('Refazendo os mapas da rede (etapa 19) com o vertimento atribuído a cada circuito...')
        try:
            import mapas_rede
            mapas_rede.main([a.caso, '--ano', str(a.ano), '--tabelas', a.tabelas] +
                            (['--horas', a.horas] if a.horas else []))
        except Exception as ex:                                         # os resultados da etapa 20 já estão gravados
            print(f'  AVISO: os mapas da rede não foram refeitos ({ex}). Rode o rodar_mapas_rede.bat.')


if __name__ == '__main__':
    main()
