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
         parte menor, o "bolsão" que ele liga à rede principal); para um elemento em malha, na mesma
         parte conexa da rede. Assim o trafo elevador de uma hidrelétrica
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
from _base import pasta_base, INCLUIR_GD                                          # noqa: E402
from agrega_saidas_uf import mes_ano, ids_subsistemas                             # noqa: E402
from gargalo_cmo import (abrir, bloco, ler_tab, mapear_usinas, Carga, cmo_referencia,  # noqa: E402
                         modo_referencia, banda_referencia)
from gargalo_linhas import circuitos_do_ano                                       # noqa: E402
from limites_uf import SEM_LIMITE                                                 # noqa: E402
from classificacao_vertimento import preparar_somas, somas_no_limite             # noqa: E402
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
             'usina naquela hora (linha/trafo: mesmo preço da ponta mais barata e ligada a ela pela rede, custo = '
             'diferença de CMO; soma de circuitos: estado no lado preso, custo = cmgsuc).\nConexão = trafo ou linha '
             'radial cujo lado de fora da rede só tem geração (coletor/elevador). Os valores podem ser somados. '
             'Simulação do SDDP (rede e limites do deck do PDE), não a operação real. % = parte do vertimento total '
             'do grupo.', fontsize=7.0, color=TEXTO2)
    fig.savefig(arq, dpi=115)
    plt.close(fig)


# ----------------------------------------------------------------------------
# topologia da rede: elementos radiais (pontes) e lado de cada um
# ----------------------------------------------------------------------------
def elos_cc_barras(caso, ano):
    """[(barra CA de uma ponta, barra CA da outra)] dos elos CC no início do ano (sem os arquivos: [])."""
    import datetime
    from limites_uf import ler
    data = datetime.date(ano, 1, 1)
    conv = {}
    for r in ler(os.path.join(caso, 'dcnvlcc.dat')):
        conv[int(r[0])] = dict(ac=int(r[2]), dc=int(r[3]), exist=int(r[8]), desat=int(r[9]))
    for r in ler(os.path.join(caso, 'mcnvlcc.dat')):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data:
            conv[int(r[3])] = dict(ac=int(r[5]), dc=int(r[6]), exist=int(r[8]), desat=int(r[9]))
    por_dc = {c['dc']: c for c in conv.values() if c['exist'] == 0 and c['desat'] == 0}
    linhas = {}
    for r in ler(os.path.join(caso, 'ddcline.dat')):
        linhas[int(r[0])] = (int(r[2]), int(r[3]))
    for r in ler(os.path.join(caso, 'mdcline.dat')):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data:
            linhas[int(r[3])] = (int(r[5]), int(r[6]))
    return [(por_dc[d]['ac'], por_dc[p]['ac']) for d, p in linhas.values() if d in por_dc and p in por_dc]


def pontes(n, arestas):
    """Busca em profundidade na rede (multigrafo: circuitos em paralelo não são ponte).
    Devolve tin, tout (a subárvore de v são os nós com tin[v] <= tin <= tout[v]), comp (parte conexa de
    cada nó) e {índice da aresta ponte: nó filho}: abrindo a ponte, a subárvore do filho fica separada."""
    adj = [[] for _ in range(n)]
    for i, (u, v) in enumerate(arestas):
        if u != v:
            adj[u].append((v, i))
            adj[v].append((u, i))
    tin, low, tout, comp = [-1] * n, [0] * n, [0] * n, [-1] * n
    filho = {}
    t = 0
    for r in range(n):
        if tin[r] >= 0:
            continue
        tin[r] = low[r] = t
        t += 1
        comp[r] = r
        pilha = [(r, -1, iter(adj[r]))]
        while pilha:
            u, pe, it = pilha[-1]
            desceu = False
            for v, i in it:
                if i == pe:
                    continue
                if tin[v] < 0:
                    tin[v] = low[v] = t
                    t += 1
                    comp[v] = r
                    pilha.append((v, i, iter(adj[v])))
                    desceu = True
                    break
                low[u] = min(low[u], tin[v])
            if not desceu:
                pilha.pop()
                tout[u] = t - 1
                if pilha:
                    pai = pilha[-1][0]
                    low[pai] = min(low[pai], low[u])
                    if low[u] > tin[pai]:
                        filho[pe] = u
    return np.array(tin), np.array(tout), np.array(comp), filho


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
    p.add_argument('--carga-conexao', type=float, default=1.0,
                   help='elemento radial é de CONEXÃO se a carga média do lado de fora da rede é até este valor (MW)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    a.caso = a.caso.strip().strip('"')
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
    cod_nome = {b['nome']: int(b['codigo']) for b in barras}
    chaves = [k for k, c in circ.items() if c.get('opera') and 'de' in c and 'para' in c]
    dc = elos_cc_barras(a.caso, a.ano)
    ar_cod = [(circ[k]['de'], circ[k]['para']) for k in chaves] + dc
    nos = sorted({x for par in ar_cod for x in par} | set(nome_cod))
    ino = {x: i for i, x in enumerate(nos)}
    tin, tout, comp, filho = pontes(len(nos), [(ino[u], ino[v]) for u, v in ar_cod])
    aresta = {k: i for i, k in enumerate(chaves)}
    carga_no = np.zeros(len(nos))
    if carga.ok:
        Dm = carga.matriz(estagios[0], 0).mean(axis=0)
        for j, nb in enumerate(cmg['nomes']):
            if nb in cod_nome and cod_nome[nb] in ino:
                carga_no[ino[cod_nome[nb]]] += Dm[j]
    else:
        print('  AVISO: sem demxba: elemento radial é de conexão se o lado de fora da rede tem até 5 barras')
    por_tin = np.zeros(len(nos))
    por_tin[tin] = carga_no
    acum = np.concatenate([[0.0], np.cumsum(por_tin)])
    tam_comp = np.bincount(comp, minlength=len(nos))
    carga_comp = np.bincount(comp, weights=carga_no, minlength=len(nos))
    pn_us = np.array([ino.get(cod_nome.get(nb, -1), -1) for nb in nb_us])
    tinS, toutS, compS = (np.append(x, v) for x, v in ((tin, 0), (tout, -1), (comp, -9)))   # índice -1 = sem nó
    print(f'  rede: {len(nos)} barras, {len(ar_cod)} circuitos em operação ({len(dc)} elos CC), '
          f'{int((tam_comp > 0).sum())} partes conexas, {len(filho)} circuitos radiais')
    if (pn_us < 0).any():
        print(f'  AVISO: {int((pn_us < 0).sum())} usinas sem barra na rede: para elas vale só o critério de preço')

    def radial(tipo, nome):
        """(nó filho da ponte ou -1, lado de fora = subárvore do filho?, barras do lado de fora, carga média do
        lado de fora em MW, é conexão). Lado de fora = a parte menor da rede quando o elemento é aberto."""
        i = aresta.get((tipo, nome))
        v = filho.get(i, -1) if i is not None else -1
        if v < 0:
            return -1, True, 0, 0.0, False
        n_sub = tout[v] - tin[v] + 1
        c_sub = acum[tout[v] + 1] - acum[tin[v]]
        n_out, c_out = tam_comp[comp[v]] - n_sub, carga_comp[comp[v]] - c_sub
        n_fora, c_fora = (n_sub, c_sub) if n_sub <= n_out else (n_out, c_out)
        cx = c_fora <= a.carga_conexao if carga.ok else n_fora <= 5
        return v, n_sub <= n_out, int(n_fora), float(c_fora), bool(cx)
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
            v, fora_sub, n_fora, c_fora, cx = radial(tipo, h['nomes'][k])
            bv.append(v)
            fs.append(fora_sub)
            elems.append(dict(nome=h['nomes'][k], tipo=('cx_' + tipo) if cx else tipo, uf_de=uf_cod.get(d_, ''),
                              uf_para=uf_cod.get(p_, ''), radial=v >= 0, n_fora=n_fora, c_fora=c_fora,
                              rotulo=f'{"LT" if tipo == "linha" else "TR"} {h["nomes"][k]} ({ufs_})'))
        CI[tipo] = dict(h=h, cols=usar, lim=lim[usar], bv=np.array(bv, int), fs=np.array(fs, bool),
                        nde=np.array([ino.get(d_, -1) for d_ in de], int),
                        npa=np.array([ino.get(p_, -1) for p_ in pa], int),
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
                              rotulo=f'Soma {s["nome"]}'))
        if SC['suc'] is not None:
            un = SC['suc']['unidade'].lower()
            fator_suc = 1000.0 if un.startswith('k') else 1.0
            print(f'  custo das somas: cmgsuc em {SC["suc"]["unidade"]} x {fator_suc:g} -> $/MWh')
    i_sem = len(elems)
    elems.append(dict(nome='gargalo sem elemento identificado', tipo='sem', uf_de='', uf_para='', radial=False,
                      n_fora=0, c_fora=0.0, rotulo='Gargalo sem elemento identificado'))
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
            for j_raz, mask in ((J_ENE, resto & baixo), (J_OPE, resto & ~baixo)):
                X = (V * mask).sum(axis=0)
                somar(X, np.arange(len(us)), j_raz=j_raz)
                raz_m[m - 1, j_raz] += X.sum()
            # circuitos no limite separando preços: (hora, elemento, preço baixo, subsistema baixo, custo)
            H_, E_, PL_, SL_, C_, LN_, BV_, FS_ = [], [], [], [], [], [], [], []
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
                H_.append(hh)
                E_.append(ci['base'] + kk)
                PL_.append(np.where(baixo_de, pde, ppa))
                SL_.append(np.where(baixo_de, ci['sde'][kk], ci['spa'][kk]))
                C_.append(np.abs(pde - ppa))
                if len(custo_circ) < 200000:
                    custo_circ.extend(np.abs(pde - ppa)[:2000].tolist())
            if H_:
                H_, E_, PL_, SL_, C_, LN_, BV_, FS_ = (np.concatenate(x) for x in (H_, E_, PL_, SL_, C_, LN_, BV_, FS_))
                o = np.argsort(H_, kind='stable')
                H_, E_, PL_, SL_, C_, LN_, BV_, FS_ = H_[o], E_[o], PL_[o], SL_[o], C_[o], LN_[o], BV_[o], FS_[o]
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
                    pl, sl, cc_, ee = PL_[a0:a1], SL_[a0:a1], C_[a0:a1], E_[a0:a1]
                    Mx = (np.abs(Pp[hh, q][:, None] - pl[None, :]) <= tol) & (s_us[q][:, None] == sl[None, :]) \
                        & g1[hh, q][:, None]
                    # v16_3_1: a usina tem de estar ligada pela rede à ponta barata (mesma parte conexa); se o
                    # elemento é radial, a usina e a ponta barata têm de estar no lado de FORA dele (o bolsão
                    # que o elemento liga à rede principal); usina ou ponta sem nó: só o preço
                    if Mx.any():
                        pq, ln = pn_us[q][:, None], LN_[a0:a1][None, :]
                        bv_, fs_ = BV_[a0:a1][None, :], FS_[a0:a1][None, :]
                        liga = compS[pq] == compS[ln]
                        fora_u = ((tinS[bv_] <= tinS[pq]) & (tinS[pq] <= toutS[bv_])) == fs_
                        fora_l = ((tinS[bv_] <= tinS[ln]) & (tinS[ln] <= toutS[bv_])) == fs_
                        rede = liga & ((bv_ < 0) | (fora_u & fora_l))
                        Mx &= np.where((pq >= 0) & (ln >= 0), rede, True)
                    if Mx.any():
                        W = np.where(Mx, cc_[None, :], -1.0)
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
                for j in (J_CX, J_EL, J_SEM):
                    raz_m[m - 1, j] += x[j_elem[best_e] == j].sum()
            if blk_k:
                kk_, vv_ = np.concatenate([UE_k] + blk_k), np.concatenate([UE_v] + blk_v)
                UE_k, inv = np.unique(kk_, return_inverse=True)
                UE_v = np.bincount(inv, weights=vv_)
                blk_k.clear()
                blk_v.clear()
            horas_m[m - 1] += nh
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
                    'carga_media_do_lado_de_fora_MW'])
        for g, nome in enumerate(grupos):
            tot = Rmed[g].sum()
            for r, i in enumerate([i for i in np.argsort(-MWmed[g]) if MWmed[g, i] > 0]):
                e_ = elems[i]
                w.writerow([tipo_g[g], nome, r + 1, e_['nome'], ROT_TIPO[e_['tipo']], CLASSE[j_elem[i]],
                            e_['uf_de'], e_['uf_para'], round(MWmed[g, i], 3), round(acc[g, i] * k_gwh, 4),
                            round(100 * MWmed[g, i] / tot, 3) if tot > 0 else '', 'sim' if e_['radial'] else 'não',
                            e_['n_fora'] if e_['radial'] else '', round(e_['c_fora'], 2) if e_['radial'] else ''])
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

    tot_uf = [(Rmed[1 + len(subs) + iu[u]].sum(), u) for u in ufs]
    for cx, pasta, pref in ((False, saida, 'motivo_restricao'), (True, os.path.join(saida, 'conexao'), 'motivo_conexao')):
        fazer(0, os.path.join(pasta, f'{pref}_SIN.png'), 'SIN completo', cx)
        for s in subs:
            fazer(1 + isb[s], os.path.join(pasta, f'{pref}_{s}.png'), f'subsistema {s}', cx)
        for t, u in sorted(tot_uf, reverse=True)[:a.estados]:
            if t > 0:
                fazer(1 + len(subs) + iu[u], os.path.join(pasta if cx else os.path.join(saida, 'por_estado'),
                                                          f'{pref}_{u}.png'), u, cx)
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
    print(f'Fim em {time.time() - t0:.0f} s. {len(feitos)} gráficos em {saida}')


if __name__ == '__main__':
    main()
