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
  v16_3_1 (com os CSVs mês x hora da etapa 14; horas escolhidas no rodar_tudo, padrão 13 e 19):
  por_mes\\mapa_tipo_curtailment_MM.png, mapa_tipo_curtailment_hidro_MM.png, mapa_tecnologias_MM.png
                                     os mesmos mapas para cada mês (GWh no mês)
  por_mes_hora\\..._MM_<horas>.png   o mesmo em cada período de horas de cada mês (MW médio nessas horas)
  por_periodo\\..._<horas>.png       o mesmo em cada período de horas, média do ano inteiro
  *_meses.png e *_meses_<horas>.png  os 12 meses num quadro só (mesma escala de tamanho)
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
from _base import pasta_base, periodos_do_caso                                    # noqa: E402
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


def mapas_mensais(res, geo, centro, saida, ano, periodos):
    """Mapas por mês (GWh no mês) e nas horas escolhidas (MW médio nas horas de cada período: em cada mês e no
    ano inteiro): tecnologia e tipo de curtailment do vertimento renovável e tipo do vertimento turbinável das
    hidrelétricas. Usa os CSVs mês x hora da etapa 14 da v16_3_1. periodos: ver _base.ler_periodos."""
    pc = os.path.join(res, 'classificacao_vertimento')
    mh = ler(os.path.join(pc, 'classificacao_mes_hora.csv'))
    tmh = ler(os.path.join(pc, 'vertimento_tecnologia_mes_hora.csv')) or []
    if not mh:
        print('  AVISO: sem classificacao_mes_hora.csv (etapa 14 da v16_3_1): mapas por mês e hora não feitos.')
        return []
    feitos = []
    ordem_t = [k for k, _, _ in TIPOS]
    ck, nk = {k: c for k, _, c in TIPOS}, {k: nm for k, nm, _ in TIPOS}
    base = 'Estado = UF da barra de conexão da usina. Média dos cenários. Dados: classificacao_vertimento (etapa 14).'
    pm, ph, pp = (os.path.join(saida, x) for x in ('por_mes', 'por_mes_hora', 'por_periodo'))
    for x in (pm, ph, pp):
        os.makedirs(x, exist_ok=True)
    # por hora: V[(fonte, grupo)][(mês, hora)] = ({tipo: MW médio}, dias); grupo = UF ou SIN
    V = collections.defaultdict(dict)
    for r in mh:
        if (r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF) or r['tipo'] == 'SIN':
            V[(r['fonte'], r['grupo'])][(int(r['mes']), int(r['hora']))] = (
                {k: n(r.get(f'{k}_MW_medio')) for k in ordem_t}, n(r.get('dias')) or 1.0)
    dias = {k: v[1] for k, v in V.get(('ren', 'SIN'), {}).items()}
    TV = collections.defaultdict(dict)
    ts = set()
    for r in tmh:
        ts.add(r['tecnologia'])
        TV[r['grupo']].setdefault((int(r['mes']), int(r['hora'])), {})[r['tecnologia']] = n(r['MW_medio'])
    ts = sorted(ts, key=lambda t: (ORDEM_TEC.index(t) if t in ORDEM_TEC else 99, t))
    ct = {t: TEC_COR.get(t, COR_OUTRA) for t in ts}
    nt = {t: TEC_NOME.get(t, t) for t in ts}
    meses = sorted({k[0] for d in V.values() for k in d})

    def media(d, mm_lista, horas, com_dias):
        """Média nas horas e meses dados, ponderada pelos dias de cada mês."""
        tot, peso = collections.defaultdict(float), 0.0
        for mm in mm_lista:
            for h in horas:
                x = d.get((mm, h))
                if x is None:
                    continue
                vals, di = x if com_dias else (x, dias.get((mm, h), 1.0))
                for k, v in vals.items():
                    tot[k] += v * di
                peso += di
        return {k: v / peso for k, v in tot.items()} if peso else {}

    # GWh no mês: classificacao_mensal.csv (mesma etapa 14)
    G = collections.defaultdict(lambda: collections.defaultdict(lambda: (dict(), {})))
    for r in ler(os.path.join(pc, 'classificacao_mensal.csv')) or []:
        vals = {k: n(r.get(f'{k}_GWh')) for k in ordem_t}
        if r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF:
            G[r['fonte']][int(r['mes'])][0][r['grupo']] = vals
        elif r['tipo'] == 'SIN':
            G[r['fonte']][int(r['mes'])][1].update(vals)
    GT = collections.defaultdict(lambda: collections.defaultdict(lambda: collections.defaultdict(float)))
    for r in tmh:
        GT[int(r['mes'])][r['grupo']][r['tecnologia']] += n(r['GWh_no_mes_nesta_hora'])
    fontes = [('ren', 'renovável', 'mapa_tipo_curtailment'), ('hid', 'turbinável das hidrelétricas',
                                                              'mapa_tipo_curtailment_hidro')]

    def um_conjunto(dados_mes, dado_ano, sin_mes, sin_ano, ordem, cores, nomes, titulo, sub, prefixo, un, per):
        """dados_mes[mm] = {uf: {chave: v}}; desenha os 12 meses, o quadro dos 12 e (per) o ano no período."""
        tmax = max([sum(max(v, 0) for v in d_.values()) for d in dados_mes.values() for d_ in d.values()] + [0]) or None
        suf = '' if per is None else '_' + per['arq']
        pasta = pm if per is None else ph
        for mm in meses:
            quando = f'{MESES[mm - 1]}/{ano}' if per is None else f'{per["desc"]}, {MESES[mm - 1]}/{ano}'
            arq = os.path.join(pasta, f'{prefixo}_{mm:02d}{suf}.png')
            mapa_pizzas(geo, centro, dados_mes.get(mm, {}), ordem, cores, nomes, f'{titulo}, {quando}', sub,
                        sin_mes.get(mm, {}), arq, unidade=un, periodo=f'em {quando}', tmax_fixo=tmax)
            feitos.append(os.path.relpath(arq, saida))
        arq = os.path.join(saida, f'{prefixo}_meses{suf}.png')
        if mosaico_meses(geo, centro, [dados_mes.get(mm, {}) for mm in range(1, 13)], ordem, cores, nomes,
                         f'{titulo}, mês a mês, {ano}' + ('' if per is None else f', {per["desc"]}'), sub, arq,
                         unidade=un):
            feitos.append(os.path.relpath(arq, saida))
        if per is not None:
            arq = os.path.join(pp, f'{prefixo}_{per["arq"]}.png')
            mapa_pizzas(geo, centro, dado_ano, ordem, cores, nomes, f'{titulo}, {per["desc"]}, ano {ano}', sub,
                        sin_ano, arq, unidade=un, periodo=f'na {per["desc"]}, média do ano'
                        if len(per['horas']) == 1 else f'nas {per["desc"]}, média do ano')
            feitos.append(os.path.relpath(arq, saida))

    # 1) GWh no mês (todas as horas)
    for fonte, nome_f, prefixo in fontes:
        if fonte in G:
            um_conjunto({mm: G[fonte][mm][0] for mm in meses}, None, {mm: G[fonte][mm][1] for mm in meses}, None,
                        ordem_t, ck, nk, f'Vertimento {nome_f} por estado e tipo de curtailment',
                        (TXT_REN if fonte == 'ren' else 'Vertimento turbinável (envetu). ') + base, prefixo, 'GWh', None)
    if ts:
        um_conjunto({mm: {u: dict(v) for u, v in GT[mm].items() if u in ORDEM_UF} for mm in meses}, None,
                    {mm: dict(GT[mm]['SIN']) for mm in meses}, None, ts, ct, nt,
                    'Vertimento renovável por estado e tecnologia', TXT_REN + base, 'mapa_tecnologias', 'GWh', None)
    # 2) cada período de horas: MW médio nessas horas, em cada mês e no ano
    for per in periodos:
        nota = f' MW médio na {per["desc"]}' if len(per['horas']) == 1 else f' MW médio nas {per["desc"]}'
        nota += ' (média dos dias e dos cenários).'
        for fonte, nome_f, prefixo in fontes:
            ufs_f = [u for (f_, u) in V if f_ == fonte and u in ORDEM_UF]
            if not ufs_f:
                continue
            dm = {mm: {u: media(V[(fonte, u)], [mm], per['horas'], True) for u in ufs_f} for mm in meses}
            da = {u: media(V[(fonte, u)], meses, per['horas'], True) for u in ufs_f}
            sm = {mm: media(V[(fonte, 'SIN')], [mm], per['horas'], True) for mm in meses}
            sa = media(V[(fonte, 'SIN')], meses, per['horas'], True)
            um_conjunto(dm, da, sm, sa, ordem_t, ck, nk, f'Vertimento {nome_f} por estado e tipo de curtailment',
                        (TXT_REN if fonte == 'ren' else 'Vertimento turbinável (envetu). ') + base + nota, prefixo,
                        'MW médios', per)
        if ts:
            ufs_t = [u for u in TV if u in ORDEM_UF]
            dm = {mm: {u: media(TV[u], [mm], per['horas'], False) for u in ufs_t} for mm in meses}
            da = {u: media(TV[u], meses, per['horas'], False) for u in ufs_t}
            sm = {mm: media(TV['SIN'], [mm], per['horas'], False) for mm in meses}
            sa = media(TV['SIN'], meses, per['horas'], False)
            um_conjunto(dm, da, sm, sa, ts, ct, nt, 'Vertimento renovável por estado e tecnologia',
                        TXT_REN + base + nota, 'mapa_tecnologias', 'MW médios', per)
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
    p.add_argument('--sem-mensal', action='store_true', help='não faz os mapas por mês e nas horas escolhidas')
    p.add_argument('--horas', help='horas dos mapas por hora, ex.: "19", "18-22" ou "13 18-22" (padrão: as escolhidas '
                                   'no rodar_tudo, em resultados_uf\\horas_analise.txt; sem elas, 13 19)')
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
        print('Mapas por mês e nas horas escolhidas...')
        mens = mapas_mensais(res, geo, centro, saida, a.ano, periodos_do_caso(res, a.horas))
        print(f'  {len(mens)} mapas por mês e hora (pastas por_mes, por_mes_hora e por_periodo; quadros *_meses*.png)')
        feitos += [x for x in mens if 'meses' in x]
    print(f'Pronto: {len(feitos)} arquivos em {saida}')
    for x in feitos:
        print('  ' + x)


if __name__ == '__main__':
    main()
