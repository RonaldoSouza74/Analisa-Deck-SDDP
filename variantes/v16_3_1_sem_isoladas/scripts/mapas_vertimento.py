"""Mapas do Brasil com o vertimento de cada estado por tipo de curtailment e por tecnologia.

Só lê CSVs que a etapa 14 (classificação do vertimento) já gravou; não abre nenhum .bin.
Por isso roda em segundos depois de uma rodada completa da v16:

  classificacao_vertimento\\classificacao_resumo.csv   GWh de cada estado em cada tipo
  classificacao_vertimento\\classificacao_usinas.csv   GWh de cada usina, com estado e tecnologia

Tipos (os mesmos da etapa 14): gargalo de conexão, gargalo de rede (CMO), gargalo por soma de circuitos,
excesso no sistema (CMO do SIN baixo) e restrição operativa (CMO do SIN alto).
Estado = UF da barra de conexão da usina; média dos cenários; renováveis com a geração distribuída
(GD solar e outras GD entram como tecnologias; ver INCLUIR_GD em _base.py).

Saídas em <caso>\\resultados_uf\\mapas:
  mapa_tipo_curtailment.png          uma pizza por estado: tamanho = GWh vertidos no ano,
                                     fatias = tipos de curtailment
  mapa_tipo_curtailment_paineis.png  um mapa por tipo, todos na mesma escala de cor (GWh)
  mapa_tecnologias.png               uma pizza por estado: fatias = tecnologias que vertem
  mapa_tecnologias_paineis.png       um mapa por tecnologia, na mesma escala de cor
  mapa_tipo_curtailment_hidro.png    o mesmo da 1ª figura para o vertimento turbinável das
                                     hidrelétricas (se a etapa 14 tiver classificado as hidrelétricas)
  mapa_vertimento_uf.csv             os números de todos os mapas (GWh por estado, tipo e tecnologia)
  v16_3_1 (com os CSVs mês x hora da etapa 14):
  por_mes\\mapa_tipo_curtailment_MM.png, mapa_tipo_curtailment_hidro_MM.png, mapa_tecnologias_MM.png
                                     os mesmos mapas para cada mês (GWh no mês)
  por_mes_hora\\..._MM_13h.png e ..._MM_19h.png   o mesmo numa hora do dia: MW médio às 13h e às 19h
                                     de cada mês (hora 13 = das 12h às 13h)
  mapa_tipo_curtailment_meses.png, mapa_tecnologias_meses.png, mapa_tipo_curtailment_hidro_meses.png
  e os mesmos com _13h e _19h        os 12 meses num quadro só (mesma escala de tamanho)
  Os mapas de cada mês usam a mesma escala de tamanho nos 12 meses (para comparar os meses).

O contorno dos estados vem do mapa_uf.json (IBGE), só para desenhar.

Uso:
  python mapas_vertimento.py "<pasta do caso>" [--ano 2030]
A pasta pode ser a do caso (com resultados_uf), a própria pasta de resultados, ou o caso com a pasta de
resultados renomeada (ex.: resultados_uf_2026_v16): o programa procura a que tem classificacao_vertimento.
"""
import argparse
import collections
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base                                                      # noqa: E402
from _base import TXT_GD_LONGO  # noqa: E402
from graficos_uf import ORDEM_UF, MESES, TEXTO, TEXTO2, FUNDO, TEC_COR, TEC_NOME, plt, np  # noqa: E402

TIPOS = [('gargalo_conexao', 'gargalo de conexão (radial só de geração)', '#1baf7a'),
         ('gargalo_rede', 'gargalo de rede de transmissão (CMO)', '#e34948'),
         ('gargalo_soma_circuitos', 'gargalo por soma de circuitos', '#6250d6'),
         ('excesso_sistema', 'excesso no sistema (CMO do SIN baixo)', '#c3c2b7'),
         ('restricao_operativa', 'restrição operativa (CMO do SIN alto)', '#eda100')]
ORDEM_TEC = ['Eolica', 'Solar', 'GD Solar', 'Biomassa', 'Outras GD', 'PCH']   # ordem das fatias (cores vizinhas distintas)
COR_OUTRA = '#8c8b84'
TXT_REN = 'Renováveis ' + TXT_GD_LONGO + '. '
SEM_DADO = '#ecebe6'
XLIM, YLIM = (-75.5, -27.5), (-34.5, 6.0)
FORA = {'RN': (-31.6, -4.4), 'PB': (-31.0, -6.6), 'PE': (-31.0, -8.8), 'AL': (-31.6, -11.0),
        'SE': (-33.4, -13.2), 'ES': (-36.6, -20.6), 'RJ': (-39.6, -25.0), 'DF': (-43.2, -13.4)}


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def ler(caminho):
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# dados
# ----------------------------------------------------------------------------
def tipos_por_estado(resumo, fonte):
    """{uf: {chave_tipo: GWh}} e {chave_tipo: GWh do SIN} a partir do classificacao_resumo.csv."""
    uf, sin = {}, {}
    for r in resumo:
        if r.get('fonte') != fonte:
            continue
        if r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF:
            uf[r['grupo']] = {k: n(r.get(f'{k}_GWh')) for k, _, _ in TIPOS}
        elif r['tipo'] == 'SIN':
            sin = {k: n(r.get(f'{k}_GWh')) for k, _, _ in TIPOS}
    return uf, sin


def tecnologias_por_estado(usinas, fonte='ren'):
    """{uf: {tecnologia: GWh}} somando as usinas do classificacao_usinas.csv."""
    d = collections.defaultdict(lambda: collections.defaultdict(float))
    for r in usinas:
        if r.get('fonte') == fonte and r.get('uf') in ORDEM_UF:
            d[r['uf']][r.get('tecnologia') or 'Outras'] += n(r.get('total_GWh'))
    return {u: dict(v) for u, v in d.items()}


# ----------------------------------------------------------------------------
# desenho
# ----------------------------------------------------------------------------
def carregar_geo():
    arq = os.path.join(pasta_base(), 'mapa_uf.json')
    if not os.path.exists(arq):
        return None
    geo = json.load(open(arq, encoding='utf-8'))['uf']
    centro = {}
    for u, partes in geo.items():
        p = np.vstack(max(partes, key=len))
        centro[u] = p.mean(axis=0)
    centro['DF'] = np.array([-47.8, -15.8])
    centro['GO'] = centro['GO'] + np.array([-1.0, 0.6])         # tira GO de cima do DF
    return geo, centro


def fundo(ax, geo, valores=None, cmap=None, norm=None):
    from matplotlib.collections import PolyCollection
    polys, cores = [], []
    for u, partes in geo.items():
        v = None if valores is None else valores.get(u)
        for parte in partes:
            polys.append(parte)
            cores.append(cmap(norm(v)) if v is not None and v > 0 else SEM_DADO)
    ax.add_collection(PolyCollection(polys, facecolors=cores, edgecolors=FUNDO, linewidths=0.8))
    ax.set_xlim(*XLIM)
    ax.set_ylim(*YLIM)
    ax.set_aspect('equal')
    ax.axis('off')


def afastar(centros, raios, gap=0.35, passos=600):
    """Empurra as pizzas que se sobrepõem até não se tocarem (mola fraca de volta para o estado)."""
    ufs = list(centros)
    P = np.array([centros[u] for u in ufs], dtype=float)
    A = P.copy()
    R = np.array([raios[u] for u in ufs])
    for _ in range(passos):
        mov = np.zeros_like(P)
        for i in range(len(ufs)):
            for j in range(i + 1, len(ufs)):
                d = P[j] - P[i]
                dist = np.hypot(*d) or 1e-6
                falta = R[i] + R[j] + gap - dist
                if falta > 0:
                    v = d / dist * falta / 2
                    mov[i] -= v * R[j] / (R[i] + R[j])
                    mov[j] += v * R[i] / (R[i] + R[j])
        mov += 0.02 * (A - P)
        P += mov
        if np.abs(mov).max() < 1e-3:
            break
    return {u: P[k] for k, u in enumerate(ufs)}


def mapa_pizzas(geo, centro, partes, ordem, cores, nomes, titulo, sub, legenda_sin, arq, rmax=2.6, unidade='GWh',
                periodo='no ano', tmax_fixo=None):
    """partes = {uf: {chave: valor}}; uma pizza por estado com área proporcional ao total.
    unidade/periodo: textos da escala e da legenda (ex.: 'MW médios', 'às 13h de janeiro'); tmax_fixo: valor da
    maior pizza (mesma escala em vários mapas)."""
    tot = {u: sum(max(v, 0) for v in partes[u].values()) for u in partes}
    tot = {u: t for u, t in tot.items() if t > 0}
    fig = plt.figure(figsize=(13, 10.2))
    ax = fig.add_axes([0.0, 0.0, 0.72, 0.9])
    fundo(ax, geo)
    if not tot:
        ax.text(-52, -14, f'sem vertimento {periodo}', ha='center', color=TEXTO2, fontsize=12)
    else:
        tmax = tmax_fixo or max(tot.values())
        raios = {u: max(rmax * np.sqrt(t / tmax), 0.45) for u, t in tot.items()}
        # cada pizza ocupa o círculo e o rótulo embaixo: afasta pelo conjunto (centro deslocado para baixo)
        ext = {u: raios[u] + 0.55 for u in tot}
        ini = {u: (np.array(FORA[u]) if u in FORA and tot[u] >= 0.02 * tmax else centro[u]) - np.array([0, 0.55])
               for u in tot}
        pos = {u: p_ + np.array([0, 0.55]) for u, p_ in afastar(ini, ext, gap=0.15).items()}
        for u in sorted(tot, key=lambda x: -tot[x]):
            x, y = pos[u]
            cx, cy = centro[u]
            if np.hypot(x - cx, y - cy) > raios[u] * 0.6:
                ax.plot([cx, x], [cy, y], color=TEXTO2, lw=0.7, zorder=2)
                ax.plot(cx, cy, 'o', ms=2.5, color=TEXTO2, zorder=2)
            vals = [max(partes[u].get(k, 0), 0) for k in ordem]
            ax.pie(vals, colors=[cores[k] for k in ordem], center=(x, y), radius=raios[u], startangle=90,
                   counterclock=False, frame=True, wedgeprops=dict(linewidth=1.0, edgecolor=FUNDO, zorder=4))
            rot = f'{u}\n{br(tot[u])}' if tot[u] >= 0.02 * tmax else u
            ax.text(x, y - raios[u] - 0.25, rot, ha='center', va='top', fontsize=7.5, color=TEXTO,
                    fontweight='bold' if tot[u] >= 0.1 * tmax else 'normal', zorder=6)
        ax.set_xlim(*XLIM)
        ax.set_ylim(*YLIM)
        ax.set_aspect('equal')
        ax.axis('off')
        # escala de tamanho
        lx, ly = -72.0, -27.0
        for f_ in (1.0, 0.25):
            r = rmax * np.sqrt(f_)
            ax.add_patch(plt.Circle((lx, ly + r), r, fill=False, ec=TEXTO2, lw=0.8))
            ax.text(lx + rmax + 0.4, ly + 2 * r, f'{br(f_ * tmax)} {unidade}', fontsize=7.5, color=TEXTO2,
                    va='center')
        ax.text(lx - rmax, ly - 0.8, f'tamanho = {unidade} vertidos {periodo}', fontsize=7.5, color=TEXTO2, va='top')
    # legenda com os totais do SIN
    la = fig.add_axes([0.72, 0.15, 0.27, 0.65])
    la.axis('off')
    tot_sin = sum(legenda_sin.values()) or 1
    la.text(0, 1.0, 'SIN completo', fontsize=11, fontweight='bold', color=TEXTO, va='top')
    la.text(0, 0.955, f'{br(tot_sin)} {unidade} vertidos {periodo}', fontsize=9.5, color=TEXTO2, va='top')
    y = 0.87
    for k in ordem:
        v = legenda_sin.get(k, 0)
        la.add_patch(plt.Rectangle((0, y - 0.035), 0.07, 0.045, color=cores[k], transform=la.transAxes))
        la.text(0.1, y, nomes[k], fontsize=9.5, color=TEXTO, va='top')
        la.text(0.1, y - 0.04, f'{br(v)} {unidade} ({br(100 * v / tot_sin, 1)}%)', fontsize=9, color=TEXTO2, va='top')
        y -= 0.11
    fig.suptitle(titulo, x=0.01, y=0.975, ha='left', fontsize=14, fontweight='bold')
    import textwrap
    fig.text(0.01, 0.925, textwrap.fill(sub, 185), fontsize=9, color=TEXTO2, va='top')
    fig.savefig(arq, dpi=130)
    plt.close(fig)


def mosaico_meses(geo, centro, meses, ordem, cores, nomes, titulo, sub, arq, unidade='GWh', rmax=3.2):
    """12 mapas pequenos (jan a dez), todos na mesma escala de tamanho. meses = lista de 12 {uf: {chave: valor}}."""
    tots = [{u: sum(max(v, 0) for v in d[u].values()) for u in d} for d in meses]
    tmax = max([t for d in tots for t in d.values()] + [0])
    vazio = tmax <= 0
    tmax = tmax or 1.0
    fig, axs = plt.subplots(3, 4, figsize=(19, 16.5))
    for mm, ax in enumerate(axs.flat):
        fundo(ax, geo)
        d, tt = meses[mm], tots[mm]
        for u in sorted(tt, key=lambda x: -tt[x]):
            if tt[u] <= 0 or u not in centro:
                continue
            r = max(rmax * np.sqrt(tt[u] / tmax), 0.35)
            x, y = centro[u]
            ax.pie([max(d[u].get(k, 0), 0) for k in ordem], colors=[cores[k] for k in ordem], center=(x, y), radius=r,
                   startangle=90, counterclock=False, frame=True,
                   wedgeprops=dict(linewidth=0.6, edgecolor=FUNDO, zorder=4))
            if tt[u] >= 0.15 * tmax:
                ax.text(x, y - r - 0.2, u, ha='center', va='top', fontsize=6.5, color=TEXTO, zorder=6)
        ax.set_xlim(*XLIM)
        ax.set_ylim(*YLIM)
        ax.set_aspect('equal')
        ax.axis('off')
        ax.set_title(f'{MESES[mm]}: {br(sum(tt.values()))} {unidade}', fontsize=11, loc='left')
        if vazio or sum(tt.values()) <= 0:
            ax.text(-52, -14, 'sem vertimento', ha='center', color=TEXTO2, fontsize=10)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=cores[k], label=nomes[k]) for k in ordem], loc='lower center', ncol=len(ordem),
               fontsize=10, frameon=False, bbox_to_anchor=(0.5, 0.01))
    fig.suptitle(titulo, x=0.01, y=0.99, ha='left', va='top', fontsize=15, fontweight='bold')
    import textwrap
    fig.text(0.01, 0.962, textwrap.fill(sub + ('' if vazio else f' Tamanho das pizzas na mesma escala nos 12 meses '
                                                                 f'(maior = {br(tmax)} {unidade}).'), 230), va='top',
             fontsize=9.5, color=TEXTO2)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.93, bottom=0.05, wspace=0.02, hspace=0.08)
    fig.savefig(arq, dpi=110)
    plt.close(fig)
    return True


def mapas_mensais(res, geo, centro, saida, ano, horas=(13, 19)):
    """Mapas por mês (GWh no mês) e numa hora do dia em cada mês (MW médio às 13h e às 19h): tecnologia e tipo
    de curtailment do vertimento renovável e tipo do vertimento turbinável das hidrelétricas.
    Usa os CSVs mês x hora da etapa 14 da v16_3_1."""
    pc = os.path.join(res, 'classificacao_vertimento')
    mh = ler(os.path.join(pc, 'classificacao_mes_hora.csv'))
    tmh = ler(os.path.join(pc, 'vertimento_tecnologia_mes_hora.csv'))
    if not mh:
        print('  AVISO: sem classificacao_mes_hora.csv (etapa 14 da v16_3_1): mapas por mês e hora não feitos.')
        return []
    feitos = []
    ordem_t = [k for k, _, _ in TIPOS]
    ck, nk = {k: c for k, _, c in TIPOS}, {k: nm for k, nm, _ in TIPOS}
    base = 'Estado = UF da barra de conexão da usina. Média dos cenários. Dados: classificacao_vertimento (etapa 14).'
    pm, ph = os.path.join(saida, 'por_mes'), os.path.join(saida, 'por_mes_hora')
    os.makedirs(pm, exist_ok=True)
    os.makedirs(ph, exist_ok=True)
    # tipo: {fonte: {mes: {hora|0: ({uf: {tipo: v}}, {tipo: v SIN})}}}; mês (0) = soma das horas em GWh
    D = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(
        lambda: (collections.defaultdict(dict), {}))))
    nh_mes = {}
    for r in mh:
        f_, mm, hh = r['fonte'], int(r['mes']), int(r['hora'])
        vals = {k: n(r.get(f'{k}_MW_medio')) for k in ordem_t}
        if r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF:
            alvo = D[f_][mm]
            if hh in horas:
                alvo[hh][0][r['grupo']] = vals
        elif r['tipo'] == 'SIN' and hh in horas:
            D[f_][mm][hh][1].update(vals)
    # GWh no mês pelo classificacao_mensal.csv (mesma etapa 14)
    men = ler(os.path.join(pc, 'classificacao_mensal.csv')) or []
    for r in men:
        f_, mm = r['fonte'], int(r['mes'])
        vals = {k: n(r.get(f'{k}_GWh')) for k in ordem_t}
        if r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF:
            D[f_][mm][0][0][r['grupo']] = vals
        elif r['tipo'] == 'SIN':
            D[f_][mm][0][1].update(vals)
        nh_mes[mm] = True
    # tecnologia
    T = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(float)))
    T_sin = collections.defaultdict(lambda: collections.defaultdict(float))
    ts = set()
    for r in tmh or []:
        mm, hh, t = int(r['mes']), int(r['hora']), r['tecnologia']
        ts.add(t)
        chave_h = [(0, n(r['GWh_no_mes_nesta_hora']))] + ([(hh, n(r['MW_medio']))] if hh in horas else [])
        for ch, v in chave_h:
            if r['grupo'] == 'SIN':
                T_sin[(mm, ch)][t] += v
            elif r['grupo'] in ORDEM_UF:
                T[(mm, ch)][r['grupo']][t] += v
    ts = sorted(ts, key=lambda t: (ORDEM_TEC.index(t) if t in ORDEM_TEC else 99, t))
    ct = {t: TEC_COR.get(t, COR_OUTRA) for t in ts}
    nt = {t: TEC_NOME.get(t, t) for t in ts}
    meses = [m_ for m_ in range(1, 13) if m_ in nh_mes]

    def periodo(mm, hh):
        return f'em {MESES[mm - 1]}/{ano}' if hh == 0 else f'às {hh}h de {MESES[mm - 1]}/{ano}'
    for hh in [0] + list(horas):
        un = 'GWh' if hh == 0 else 'MW médios'
        pasta = pm if hh == 0 else ph
        suf = '' if hh == 0 else f'_{hh}h'
        nota = '' if hh == 0 else f' MW médio na hora {hh} (das {hh - 1}h às {hh}h) nos dias do mês.'
        # mesma escala nos 12 meses de cada tipo de mapa
        for fonte, nome_f, prefixo in (('ren', 'renovável', 'mapa_tipo_curtailment'),
                                       ('hid', 'turbinável das hidrelétricas', 'mapa_tipo_curtailment_hidro')):
            if fonte not in D:
                continue
            lista = [D[fonte][mm][hh][0] for mm in range(1, 13)]
            tmax = max([sum(max(v, 0) for v in d_.values()) for d in lista for d_ in d.values()] + [0]) or None
            for mm in meses:
                uf_d, sin_d = D[fonte][mm][hh]
                arq = os.path.join(pasta, f'{prefixo}_{mm:02d}{suf}.png')
                mapa_pizzas(geo, centro, dict(uf_d), ordem_t, ck, nk,
                            f'Vertimento {nome_f} por estado e tipo de curtailment, {periodo(mm, hh)}',
                            (TXT_REN if fonte == 'ren' else 'Vertimento turbinável (envetu). ') + base + nota,
                            sin_d, arq, unidade=un, periodo=periodo(mm, hh), tmax_fixo=tmax)
                feitos.append(os.path.relpath(arq, saida))
            arq = os.path.join(saida, f'{prefixo}_meses{suf}.png')
            if mosaico_meses(geo, centro, [dict(x) for x in lista], ordem_t, ck, nk,
                             f'Vertimento {nome_f} por estado e tipo de curtailment, mês a mês, {ano}' +
                             ('' if hh == 0 else f', às {hh}h'), (TXT_REN if fonte == 'ren' else '') + base + nota, arq,
                             unidade=un):
                feitos.append(os.path.relpath(arq, saida))
        if ts:
            lista = [T[(mm, hh)] for mm in range(1, 13)]
            tmax = max([sum(d_.values()) for d in lista for d_ in d.values()] + [0]) or None
            if True:
                for mm in meses:
                    arq = os.path.join(pasta, f'mapa_tecnologias_{mm:02d}{suf}.png')
                    mapa_pizzas(geo, centro, {u: dict(v) for u, v in T[(mm, hh)].items()}, ts, ct, nt,
                                f'Vertimento renovável por estado e tecnologia, {periodo(mm, hh)}', TXT_REN + base + nota,
                                dict(T_sin[(mm, hh)]), arq, unidade=un, periodo=periodo(mm, hh), tmax_fixo=tmax)
                    feitos.append(os.path.relpath(arq, saida))
                arq = os.path.join(saida, f'mapa_tecnologias_meses{suf}.png')
                if mosaico_meses(geo, centro, [{u: dict(v) for u, v in d.items()} for d in lista], ts, ct, nt,
                                 f'Vertimento renovável por estado e tecnologia, mês a mês, {ano}' +
                                 ('' if hh == 0 else f', às {hh}h'), TXT_REN + base + nota, arq, unidade=un):
                    feitos.append(os.path.relpath(arq, saida))
    return feitos


def mapa_paineis(geo, centro, partes, ordem, nomes, titulo, sub, arq, todos=False):
    """Um mapa por categoria, todos na mesma escala de GWh (cor sequencial de um só tom)."""
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    if not todos:
        ordem = [k for k in ordem if any(partes[u].get(k, 0) > 0 for u in partes)]
    if not ordem:
        return False
    nc = 2 if len(ordem) > 1 else 1
    nl = int(np.ceil(len(ordem) / nc))
    vmax = max([partes[u].get(k, 0) for u in partes for k in ordem] + [1e-9])
    cmap = LinearSegmentedColormap.from_list('v', ['#dbe8f8', '#9cc3ee', '#2a78d6', '#123c73'])
    norm = Normalize(0, vmax)
    fig, axs = plt.subplots(nl, nc, figsize=(7.2 * nc, 6.4 * nl + 0.9), squeeze=False)
    for j in range(len(ordem), nl * nc):                  # quadro sobrando (nº ímpar de categorias)
        axs[j // nc][j % nc].axis('off')
    for i, k in enumerate(ordem):
        ax = axs[i // nc][i % nc]
        val = {u: partes[u].get(k, 0) for u in partes}
        fundo(ax, geo, val, cmap, norm)
        ax.set_xlim(-75.5, -27.0)
        for u, v in val.items():
            if v < 0.03 * vmax:
                continue
            if u in FORA:
                x, y = FORA[u]
                ax.plot([centro[u][0], x], [centro[u][1], y], color=TEXTO2, lw=0.6)
                ax.text(x, y, f'{u} {br(v)}', ha='left' if x > -38 else 'center', va='center', fontsize=7,
                        color=TEXTO, bbox=dict(boxstyle='round,pad=0.15', fc=FUNDO, ec='none'))
            else:
                claro = norm(v) > 0.55
                ax.text(*centro[u], f'{u}\n{br(v)}', ha='center', va='center', fontsize=7,
                        color='white' if claro else TEXTO, fontweight='bold' if norm(v) > 0.3 else 'normal')
        tk = sum(val.values())
        ax.set_title(f'{nomes[k]}: {br(tk)} GWh', loc='left', fontsize=11, color=TEXTO)
    for j in range(len(ordem), nl * nc):
        axs[j // nc][j % nc].axis('off')
    sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
    cax = fig.add_axes([0.3, 0.04, 0.4, 0.014])
    cb = fig.colorbar(sm, cax=cax, orientation='horizontal')
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=8, colors=TEXTO2)
    cb.set_label('GWh vertidos no ano (mesma escala em todos os mapas)', fontsize=8.5, color=TEXTO2)
    fig.suptitle(titulo, x=0.01, y=1 - 0.2 / fig.get_figheight(), ha='left', va='top', fontsize=14,
                 fontweight='bold')
    fig.text(0.01, 1 - 0.75 / fig.get_figheight(), sub, fontsize=9, color=TEXTO2)
    fig.subplots_adjust(left=0.01, right=0.99, top=1 - 1.35 / fig.get_figheight(), bottom=0.08, wspace=0.03,
                        hspace=0.12)
    fig.savefig(arq, dpi=120)
    plt.close(fig)
    return True


# ----------------------------------------------------------------------------
def achar_resultados(pasta):
    """Pasta de resultados com a classificação. Aceita a pasta do caso (com resultados_uf), a própria
    pasta de resultados, ou uma pasta de resultados renomeada dentro do caso (ex.: resultados_uf_2026_v16)."""
    pasta = pasta.strip().strip('"')
    tem = lambda d: os.path.exists(os.path.join(d, 'classificacao_vertimento', 'classificacao_resumo.csv'))  # noqa
    for d in (os.path.join(pasta, 'resultados_uf'), pasta):
        if tem(d):
            return d
    achados = []
    if os.path.isdir(pasta):
        for nome in sorted(os.listdir(pasta)):
            for d in (os.path.join(pasta, nome), os.path.join(pasta, nome, 'resultados_uf')):
                if os.path.isdir(d) and tem(d):
                    achados.append(d)
    if len(achados) == 1:
        print(f'Resultados encontrados em: {achados[0]}')
        return achados[0]
    if len(achados) > 1:
        print('Achei mais de uma pasta de resultados com a classificação (etapa 14):')
        for d in achados:
            print('  ' + d)
        print('Rode de novo informando a pasta de resultados desejada (a que tem classificacao_vertimento).')
        return None
    print(f'Não achei classificacao_vertimento\\classificacao_resumo.csv em {pasta} nem nas pastas dentro dela: '
          'rode antes a etapa 14 (rodar_classificacao_vertimento.bat). Mapas não feitos.')
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--saida')
    p.add_argument('--sem-mensal', action='store_true', help='não faz os mapas por mês e por hora (13h e 19h)')
    a = p.parse_args()
    res = achar_resultados(a.caso)
    if res is None:
        return
    pc = os.path.join(res, 'classificacao_vertimento')
    saida = a.saida or os.path.join(res, 'mapas')
    resumo = ler(os.path.join(pc, 'classificacao_resumo.csv'))
    usinas = ler(os.path.join(pc, 'classificacao_usinas.csv')) or []
    if not resumo:
        print(f'Não achei {os.path.join(pc, "classificacao_resumo.csv")}: rode antes a etapa 14 '
              '(rodar_classificacao_vertimento.bat). Mapas não feitos.')
        return
    if 'restricao_operativa_GWh' not in resumo[0]:
        print('O classificacao_resumo.csv é de uma versão anterior à v16 (sem excesso no sistema x restrição '
              'operativa): rode de novo a etapa 14 com a v16. Mapas não feitos.')
        return
    g = carregar_geo()
    if g is None:
        print('Não achei o mapa_uf.json na pasta dos programas. Mapas não feitos.')
        return
    geo, centro = g
    os.makedirs(saida, exist_ok=True)
    feitos = []
    ck = {k: c for k, _, c in TIPOS}
    nk = {k: nm for k, nm, _ in TIPOS}
    ordem_t = [k for k, _, _ in TIPOS]
    base = 'Estado = UF da barra de conexão da usina. Média dos cenários. Dados: classificacao_vertimento (etapa 14).'

    uf_ren, sin_ren = tipos_por_estado(resumo, 'ren')
    tec = tecnologias_por_estado(usinas, 'ren')
    if uf_ren:
        mapa_pizzas(geo, centro, uf_ren, ordem_t, ck, nk,
                    f'Vertimento renovável por estado e tipo de curtailment, {a.ano}',
                    TXT_REN + base,
                    sin_ren, os.path.join(saida, 'mapa_tipo_curtailment.png'))
        feitos.append('mapa_tipo_curtailment.png')
        if mapa_paineis(geo, centro, uf_ren, ordem_t, nk,
                        f'Vertimento renovável por estado em cada tipo de curtailment, {a.ano}',
                        TXT_REN + base,
                        os.path.join(saida, 'mapa_tipo_curtailment_paineis.png'), todos=True):
            feitos.append('mapa_tipo_curtailment_paineis.png')
    if tec:
        ts = sorted({t for u in tec for t in tec[u]}, key=lambda t: (ORDEM_TEC.index(t) if t in ORDEM_TEC else 99, t))
        ct = {t: TEC_COR.get(t, COR_OUTRA) for t in ts}
        nt = {t: TEC_NOME.get(t, t) for t in ts}
        sin_t = collections.defaultdict(float)                     # SIN: todas as usinas, até as sem estado
        for r in usinas:
            if r.get('fonte') == 'ren':
                sin_t[r.get('tecnologia') or 'Outras'] += n(r.get('total_GWh'))
        mapa_pizzas(geo, centro, tec, ts, ct, nt, f'Vertimento renovável por estado e tecnologia, {a.ano}',
                    TXT_REN + base, sin_t,
                    os.path.join(saida, 'mapa_tecnologias.png'))
        feitos.append('mapa_tecnologias.png')
        if mapa_paineis(geo, centro, tec, ts, nt, f'Vertimento renovável por estado em cada tecnologia, {a.ano}',
                        TXT_REN + base,
                        os.path.join(saida, 'mapa_tecnologias_paineis.png')):
            feitos.append('mapa_tecnologias_paineis.png')
    uf_hid, sin_hid = tipos_por_estado(resumo, 'hid')
    if uf_hid and sum(sin_hid.values()) > 0:
        mapa_pizzas(geo, centro, uf_hid, ordem_t, ck, nk,
                    f'Vertimento turbinável das hidrelétricas por estado e tipo, {a.ano}',
                    'Vertimento turbinável (envetu). ' + base, sin_hid,
                    os.path.join(saida, 'mapa_tipo_curtailment_hidro.png'))
        feitos.append('mapa_tipo_curtailment_hidro.png')

    # CSV com os números dos mapas
    ts_all = sorted({t for u in tec for t in tec[u]}, key=lambda t: (ORDEM_TEC.index(t) if t in ORDEM_TEC else 99, t))
    with open(os.path.join(saida, 'mapa_vertimento_uf.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'fonte', 'total_GWh'] + [f'{k}_GWh' for k in ordem_t] +
                   [f'{TEC_NOME.get(t, t)}_GWh' for t in ts_all])
        for fonte, dados in (('ren', uf_ren), ('hid', uf_hid)):
            for u in ORDEM_UF:
                if u not in dados and not (fonte == 'ren' and u in tec):
                    continue
                d = dados.get(u, {})
                linha = [u, fonte, round(sum(d.values()), 3)] + [round(d.get(k, 0), 3) for k in ordem_t]
                linha += [round(tec.get(u, {}).get(t, 0), 3) if fonte == 'ren' else '' for t in ts_all]
                w.writerow(linha)
    feitos.append('mapa_vertimento_uf.csv')
    if not a.sem_mensal:
        print('Mapas por mês e às 13h e 19h de cada mês...')
        mens = mapas_mensais(res, geo, centro, saida, a.ano)
        print(f'  {len(mens)} mapas por mês e hora (pastas por_mes e por_mes_hora; mosaicos *_meses*.png)')
        feitos += [x for x in mens if 'meses' in x]
    print(f'Pronto: {len(feitos)} arquivos em {saida}')
    for x in feitos:
        print('  ' + x)


if __name__ == '__main__':
    main()
