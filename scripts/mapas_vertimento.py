"""Mapas do Brasil com o vertimento de cada estado por tipo de curtailment e por tecnologia.

Só lê CSVs que a etapa 14 (classificação do vertimento) já gravou; não abre nenhum .bin.
Por isso roda em segundos depois de uma rodada completa da v16:

  classificacao_vertimento\\classificacao_resumo.csv   GWh de cada estado em cada tipo
  classificacao_vertimento\\classificacao_usinas.csv   GWh de cada usina, com estado e tecnologia

Tipos desde a v16_4 (etapa 14 com o lado das somas pela REDE, coluna gargalo_rede_parte_soma_GWh):
  gargalo de rede: linhas e perdas     gargalo_rede_GWh - gargalo_rede_parte_soma_GWh
  gargalo de rede: somas de circuitos  gargalo_rede_parte_soma_GWh (custo marginal da soma x PTDF da barra)
  soma no limite sem queda do CMO      gargalo_soma_circuitos_GWh
Tipos com a etapa 14 da v16 a v16_3 (gargalo separado em três partes pela regra por estado):
  gargalo só de rede          CMO da barra da usina mais de 1 $/MWh abaixo do SIN e nenhuma soma de
                              circuitos no limite com o estado da usina do lado preso;
  gargalo de rede e soma      as duas coisas na mesma hora e cenário (o CMO separou E havia soma no
                              limite com o estado do lado preso): coincidentes;
  gargalo só por soma         soma de circuitos no limite com o estado do lado preso, mas o CMO da barra
                              não ficou mais de 1 $/MWh abaixo do SIN;
  excesso no sistema (CMO do SIN baixo) e restrição operativa (CMO do SIN alto).
  "Só de rede" = gargalo_rede_GWh - gargalo_rede_com_soma_no_limite_GWh; "rede e soma" =
  gargalo_rede_com_soma_no_limite_GWh; "só por soma" = gargalo_soma_circuitos_GWh (classificacao_resumo.csv).
Estado = UF da barra de conexão da usina; média dos cenários; renováveis sem geração distribuída.

Saídas em <caso>\\resultados_uf\\mapas:
  mapa_tipo_curtailment.png          uma pizza por estado: tamanho = GWh vertidos no ano,
                                     fatias = tipos de curtailment
  mapa_tipo_curtailment_paineis.png  um mapa por tipo (e o gargalo total), todos na mesma escala de cor (GWh)
  mapa_gargalos.png                  só o vertimento por gargalo: uma pizza por estado, tamanho = GWh de
                                     gargalo, fatias = só rede / rede e soma / só soma
  mapa_tecnologias.png               uma pizza por estado: fatias = tecnologias que vertem
  mapa_tecnologias_paineis.png       um mapa por tecnologia, na mesma escala de cor
  mapa_tipo_curtailment_hidro.png    o mesmo da 1ª figura para o vertimento turbinável das
                                     hidrelétricas (se a etapa 14 tiver classificado as hidrelétricas)
  mapa_vertimento_uf.csv             os números de todos os mapas (GWh por estado, tipo e tecnologia)
  e os mesmos mapas de pizzas por SUBSISTEMA (os do sistem.dat), com a terminação _subsistemas:
  mapa_tipo_curtailment_subsistemas.png, mapa_gargalos_subsistemas.png, mapa_tecnologias_subsistemas.png,
  mapa_tipo_curtailment_hidro_subsistemas.png e mapa_vertimento_subsistema.csv. Cada estado é pintado com a
  cor do subsistema que tem a maioria das barras dele (barras_uf.csv); a pizza de um subsistema grande fica
  no centro da sua região e a de um subsistema pequeno (Itaipu, Xingu, Belo Monte...) na posição mediana
  das suas barras (lat/lon do barras_uf.csv), ligada a ela por uma linha.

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
from graficos_uf import ORDEM_UF, TEXTO, TEXTO2, FUNDO, TEC_COR, TEC_NOME, plt, np  # noqa: E402
from agrega_saidas_uf import ids_subsistemas                                      # noqa: E402

TIPOS = [('gargalo_so_rede', 'gargalo só de rede (CMO)', '#e34948'),
         ('gargalo_rede_e_soma', 'gargalo de rede e soma de circuitos (coincidentes)', '#9b2a7e'),
         ('gargalo_soma_circuitos', 'gargalo só por soma de circuitos', '#6250d6'),
         ('excesso_sistema', 'excesso no sistema (CMO do SIN baixo)', '#c3c2b7'),
         ('restricao_operativa', 'restrição operativa (CMO do SIN alto)', '#eda100')]
GARGALOS = ['gargalo_so_rede', 'gargalo_rede_e_soma', 'gargalo_soma_circuitos']
EXPLICA_GARGALO = ('Só de rede: o CMO da barra da usina ficou mais de\n1 $/MWh abaixo do SIN e nenhuma soma de\n'
                   'circuitos estava no limite com o estado do lado preso.\n'
                   'Rede e soma (coincidentes): as duas coisas na\nmesma hora e cenário.\n'
                   'Só por soma: soma de circuitos no limite com o\nestado do lado preso, mas o CMO da barra não\n'
                   'ficou abaixo do SIN (diferença < 1 $/MWh).')
# desde a v16_4 a etapa 14 decide o lado das somas pela REDE (PTDF) e divide a queda do CMO entre as somas e
# o resto da rede: os nomes passam a ser estes quando o classificacao_resumo.csv tem gargalo_rede_parte_soma_GWh
TIPOS_REDE = [('gargalo_so_rede', 'gargalo de rede: linhas e perdas', '#e34948'),
              ('gargalo_rede_e_soma', 'gargalo de rede: somas de circuitos', '#9b2a7e'),
              ('gargalo_soma_circuitos', 'soma no limite sem queda do CMO', '#6250d6'),
              TIPOS[3], TIPOS[4]]
EXPLICA_REDE = ('Gargalo de rede: o CMO da barra da usina ficou mais\nde 1 $/MWh abaixo do SIN. A queda foi dividida:\n'
                '- parte das somas de circuitos = custo marginal de\n  cada soma x PTDF da barra (quanto da injeção\n'
                '  da usina passa pela soma, pelas reatâncias do deck);\n- o resto: linhas individuais no limite e perdas.\n'
                'Soma sem queda do CMO: soma no limite segurando\na usina pela rede, mas o CMO da barra não ficou\n'
                'mais de 1 $/MWh abaixo do SIN.')
ORDEM_TEC = ['Eolica', 'Solar', 'PCH', 'Biomassa']          # ordem das fatias (cores vizinhas distintas)
COR_OUTRA = '#8c8b84'
SEM_DADO = '#ecebe6'
# nome do subsistema (barras_uf.csv / sistem.dat) -> sigla, para quando o sistem.dat não estiver à mão
SIGLA_SUB = {'SUDESTE': 'SE', 'SUL': 'SU', 'NORDESTE': 'NE', 'NORTE': 'NO', 'ITAIPU': 'IT', 'AC RO': 'AR',
             'MAN AP BV': 'MA', 'B. MONTE': 'BM', 'T. PIRES': 'TP', 'PARANA': 'PA', 'TAPAJOS': 'TA',
             'IVAIPORA': 'IV', 'IMPERATRIZ': 'IM', 'XINGU': 'XI'}
NOME_SUB = {'SE': 'Sudeste', 'SU': 'Sul', 'NE': 'Nordeste', 'NO': 'Norte', 'IT': 'Itaipu', 'AR': 'Acre/Rondônia',
            'MA': 'Manaus/Amapá/Boa Vista', 'BM': 'Belo Monte', 'TP': 'Teles Pires', 'PA': 'Paraná',
            'TA': 'Tapajós', 'IV': 'Ivaiporã', 'IM': 'Imperatriz', 'XI': 'Xingu'}
# tons claros para pintar as regiões dos subsistemas (só fundo)
TONS_REGIAO = ['#dfe7f2', '#f1e6d6', '#e1ede0', '#efe0ea', '#ebe9d3', '#dcecee', '#e9e2f3', '#f3dede']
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
def separa_tipos(r):
    """GWh de cada tipo de uma linha do classificacao_resumo.csv, com o gargalo de rede separado em
    "só de rede" e "rede e soma" (gargalo_rede_com_soma_no_limite_GWh)."""
    rede = n(r.get('gargalo_rede_GWh'))
    rede_soma = n(r.get('gargalo_rede_parte_soma_GWh', r.get('gargalo_rede_com_soma_no_limite_GWh')))
    rede_soma = min(max(rede_soma, 0.0), rede)
    d = {k: n(r.get(f'{k}_GWh')) for k in ('gargalo_soma_circuitos', 'excesso_sistema', 'restricao_operativa')}
    d['gargalo_so_rede'] = rede - rede_soma
    d['gargalo_rede_e_soma'] = rede_soma
    return d


def tipos_por_estado(resumo, fonte):
    """{uf: {chave_tipo: GWh}} e {chave_tipo: GWh do SIN} a partir do classificacao_resumo.csv."""
    uf, sin = {}, {}
    for r in resumo:
        if r.get('fonte') != fonte:
            continue
        if r['tipo'] == 'estado' and r['grupo'] in ORDEM_UF:
            uf[r['grupo']] = separa_tipos(r)
        elif r['tipo'] == 'SIN':
            sin = separa_tipos(r)
    return uf, sin


def tipos_por_subsistema(resumo, fonte):
    """{sigla: {chave_tipo: GWh}} das linhas tipo = subsistema do classificacao_resumo.csv."""
    return {r['grupo']: separa_tipos(r) for r in resumo if r.get('fonte') == fonte and r['tipo'] == 'subsistema'}


def tecnologias_por_subsistema(usinas, fonte='ren'):
    d = collections.defaultdict(lambda: collections.defaultdict(float))
    for r in usinas:
        s = r.get('subsistema')
        if r.get('fonte') == fonte and s and s != '??':
            d[s][r.get('tecnologia') or 'Outras'] += n(r.get('total_GWh'))
    return {s: dict(v) for s, v in d.items()}


def geografia_subsistemas(centro, pastas_caso):
    """Pelo barras_uf.csv (todas as barras): sigla -> nome, cor de fundo de cada estado (subsistema com mais
    barras no estado), posição de cada subsistema e o texto das regiões."""
    barras = ler(os.path.join(pasta_base(), 'barras_uf.csv')) or []
    sigla = dict(SIGLA_SUB)
    for pc in pastas_caso:                                         # sistem.dat do caso, se estiver à mão
        try:
            s_, _ = ids_subsistemas(pc)
            sigla.update(s_)
        except Exception:                                          # noqa: BLE001
            pass
    def sg(nome):                                                  # noqa: E306
        nome = (nome or '').strip().upper()
        return sigla.get(nome, nome[:2]) if nome else None
    por_uf = collections.defaultdict(collections.Counter)
    coord = collections.defaultdict(list)
    nome_de = {}
    for b in barras:
        s = sg(b.get('subsistema'))
        if not s:
            continue
        nome_de.setdefault(s, NOME_SUB.get(s, b['subsistema'].strip().title()))
        if b.get('uf') in centro:
            por_uf[b['uf']][s] += 1
        try:
            coord[s].append((float(b['lon']), float(b['lat'])))
        except (KeyError, TypeError, ValueError):
            pass
    dono = {u: c.most_common(1)[0][0] for u, c in por_uf.items()}   # estado -> subsistema da maioria
    regioes_sub = collections.defaultdict(list)
    for u, s in dono.items():
        regioes_sub[s].append(u)
    ordem = sorted(regioes_sub, key=lambda s: -len(regioes_sub[s]))
    tom = {s: TONS_REGIAO[k % len(TONS_REGIAO)] for k, s in enumerate(ordem)}
    cores_uf = {u: tom[s] for u, s in dono.items()}
    pos, regioes = {}, {}
    for s in set(nome_de) | set(regioes_sub):
        if s in regioes_sub:                                       # centro da região (média dos estados)
            pos[s] = np.mean([centro[u] for u in regioes_sub[s]], axis=0)
            regioes[s] = tuple(pos[s])
        elif coord.get(s):                                         # subsistema pequeno: mediana das barras
            pos[s] = np.median(np.array(coord[s]), axis=0)
        else:                                                      # sem coordenadas: estado com mais barras dele
            ufs_s = collections.Counter({u: c[s] for u, c in por_uf.items() if c[s]})
            if ufs_s:
                pos[s] = np.array(centro[ufs_s.most_common(1)[0][0]], dtype=float)
    return dict(nome=nome_de, cores_uf=cores_uf, pos=pos, regioes=regioes, dono=dono)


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


def fundo(ax, geo, valores=None, cmap=None, norm=None, cores_uf=None):
    from matplotlib.collections import PolyCollection
    polys, cores = [], []
    for u, partes in geo.items():
        v = None if valores is None else valores.get(u)
        for parte in partes:
            polys.append(parte)
            if cores_uf is not None:
                cores.append(cores_uf.get(u, SEM_DADO))
            else:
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


def mapa_pizzas(geo, centro, partes, ordem, cores, nomes, titulo, sub, legenda_sin, arq, rmax=2.6, nota=None,
                rotulo_sin='GWh vertidos no ano', rotulo_tam='tamanho = GWh vertidos no ano', fora=None,
                cores_uf=None, rotulos=None, regioes=None):
    """partes = {grupo: {chave: GWh}}; uma pizza por grupo (estado ou subsistema) com área proporcional ao
    total, na posição centro[grupo] (ou fora[grupo] para os estados pequenos do litoral).
    cores_uf = cor de fundo de cada estado; regioes = {texto: (x, y)} escritos no fundo."""
    fora = FORA if fora is None else fora
    rotulos = rotulos or {}
    tot = {u: sum(max(v, 0) for v in partes[u].values()) for u in partes}
    tot = {u: t for u, t in tot.items() if t > 0}
    fig = plt.figure(figsize=(13, 10.2))
    ax = fig.add_axes([0.0, 0.0, 0.72, 0.9])
    fundo(ax, geo, cores_uf=cores_uf)
    for txt, (rx, ry) in (regioes or {}).items():            # sigla das regiões que ficaram sem pizza
        if txt not in tot:
            ax.text(rx, ry, f'{txt}\n(0 GWh)', ha='center', va='center', fontsize=7.5, color='#8c8b84',
                    style='italic', zorder=1)
    if not tot:
        ax.text(-52, -14, 'sem vertimento no ano', ha='center', color=TEXTO2, fontsize=12)
    else:
        tmax = max(tot.values())
        raios = {u: max(rmax * np.sqrt(t / tmax), 0.45) for u, t in tot.items()}
        # cada pizza ocupa o círculo e o rótulo embaixo: afasta pelo conjunto (centro deslocado para baixo)
        ext = {u: raios[u] + 0.55 for u in tot}
        ini = {u: (np.array(fora[u]) if u in fora and tot[u] >= 0.02 * tmax else centro[u]) - np.array([0, 0.55])
               for u in tot}
        pos = {u: p_ + np.array([0, 0.55]) for u, p_ in afastar(ini, ext, gap=0.15).items()}
        for u in sorted(tot, key=lambda x: -tot[x]):
            x, y = pos[u]
            cx, cy = centro[u]
            if np.hypot(x - cx, y - cy) > raios[u] * 0.6:
                ax.plot([cx, x], [cy, y], color=TEXTO2, lw=0.7, zorder=2)
                ax.plot(cx, cy, 'o', ms=2.5, color=TEXTO2, zorder=2)
            ks = [k for k in ordem if partes[u].get(k, 0) > 0]          # sem fatias de valor zero (risco branco)
            vals = [partes[u][k] for k in ks]
            ax.pie(vals, colors=[cores[k] for k in ks], center=(x, y), radius=raios[u], startangle=90,
                   counterclock=False, frame=True, wedgeprops=dict(linewidth=1.0, edgecolor=FUNDO, zorder=4))
            nm = rotulos.get(u, u)
            rot = f'{nm}\n{br(tot[u])}' if tot[u] >= 0.02 * tmax else nm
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
            ax.text(lx + rmax + 0.4, ly + 2 * r, f'{br(f_ * tmax)} GWh', fontsize=7.5, color=TEXTO2, va='center')
        ax.text(lx - rmax, ly - 0.8, rotulo_tam, fontsize=7.5, color=TEXTO2, va='top')
    # legenda com os totais do SIN
    la = fig.add_axes([0.72, 0.05, 0.27, 0.75])
    la.axis('off')
    tot_sin = sum(legenda_sin.values()) or 1
    la.text(0, 1.0, 'SIN completo', fontsize=11, fontweight='bold', color=TEXTO, va='top')
    la.text(0, 0.955, f'{br(tot_sin)} {rotulo_sin}', fontsize=9.5, color=TEXTO2, va='top')
    y = 0.89
    for k in ordem:
        v = legenda_sin.get(k, 0)
        nm = nomes[k].replace(' (coincidentes)', '\n(coincidentes)')
        nl = nm.count('\n')
        la.add_patch(plt.Rectangle((0, y - 0.03), 0.07, 0.038, color=cores[k], transform=la.transAxes))
        la.text(0.1, y, nm, fontsize=9.5, color=TEXTO, va='top', linespacing=1.1)
        la.text(0.1, y - 0.035 - 0.024 * nl, f'{br(v)} GWh ({br(100 * v / tot_sin, 1)}%)', fontsize=9,
                color=TEXTO2, va='top')
        y -= 0.09 + 0.028 * nl
    if nota:
        la.text(0, y - 0.01, nota, fontsize=7.8, color=TEXTO2, va='top', linespacing=1.25)
    fig.suptitle(titulo, x=0.01, y=0.975, ha='left', fontsize=14, fontweight='bold')
    fig.text(0.01, 0.935, _quebra(sub, 150), fontsize=9, color=TEXTO2, va='top', linespacing=1.3)
    fig.savefig(arq, dpi=130)
    plt.close(fig)


def mapa_paineis(geo, centro, partes, ordem, nomes, titulo, sub, arq, todos=False):
    """Um mapa por categoria, todos na mesma escala de GWh (cor sequencial de um só tom)."""
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    if not todos:
        ordem = [k for k in ordem if any(partes[u].get(k, 0) > 0 for u in partes)]
    if not ordem:
        return False
    nc = 3 if len(ordem) >= 5 else (2 if len(ordem) > 1 else 1)
    nl = int(np.ceil(len(ordem) / nc))
    vmax = max([partes[u].get(k, 0) for u in partes for k in ordem] + [1e-9])
    cmap = LinearSegmentedColormap.from_list('v', ['#dbe8f8', '#9cc3ee', '#2a78d6', '#123c73'])
    norm = Normalize(0, vmax)
    fig, axs = plt.subplots(nl, nc, figsize=(7.2 * nc, 6.4 * nl + 0.9), squeeze=False)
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
    fig.suptitle(titulo, x=0.01, ha='left', fontsize=14, fontweight='bold')
    fig.text(0.01, 1 - 0.7 / fig.get_figheight(), sub, fontsize=9, color=TEXTO2)
    fig.subplots_adjust(left=0.01, right=0.99, top=1 - 1.35 / fig.get_figheight(), bottom=0.08, wspace=0.03,
                        hspace=0.12)
    fig.savefig(arq, dpi=120)
    plt.close(fig)
    return True


def _quebra(texto, largura=52):
    """Quebra um texto em linhas de até `largura` caracteres (para a nota ao lado do mapa)."""
    linhas, atual = [], ''
    for palavra in texto.split():
        if atual and len(atual) + 1 + len(palavra) > largura:
            linhas.append(atual)
            atual = palavra
        else:
            atual = f'{atual} {palavra}'.strip()
    return '\n'.join(linhas + [atual])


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
    global TIPOS, EXPLICA_GARGALO
    pela_rede = 'gargalo_rede_parte_soma_GWh' in resumo[0]
    if pela_rede:
        TIPOS, EXPLICA_GARGALO = TIPOS_REDE, EXPLICA_REDE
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
                    'Renováveis sem geração distribuída. ' + base,
                    sin_ren, os.path.join(saida, 'mapa_tipo_curtailment.png'), nota=EXPLICA_GARGALO)
        feitos.append('mapa_tipo_curtailment.png')
        gar = {u: {k: d[k] for k in GARGALOS} for u, d in uf_ren.items()}
        if any(sum(d.values()) > 0 for d in gar.values()):
            mapa_pizzas(geo, centro, gar, GARGALOS, ck, nk,
                        (f'Vertimento renovável por gargalo: linhas, somas de circuitos e soma sem queda do CMO, '
                         f'{a.ano}' if pela_rede else
                         f'Vertimento renovável por gargalo: rede, soma de circuitos ou os dois, {a.ano}'),
                        'Só o vertimento classificado como gargalo. Renováveis sem geração distribuída. ' + base,
                        {k: sin_ren.get(k, 0) for k in GARGALOS}, os.path.join(saida, 'mapa_gargalos.png'),
                        nota=EXPLICA_GARGALO, rotulo_sin='GWh vertidos por gargalo no ano',
                        rotulo_tam='tamanho = GWh vertidos por gargalo no ano')
            feitos.append('mapa_gargalos.png')
        pain = {u: dict(d, gargalo_total=sum(d[k] for k in GARGALOS)) for u, d in uf_ren.items()}
        nk_p = dict(nk, gargalo_total=('gargalo total (rede: linhas e somas + soma sem queda do CMO)' if pela_rede
                                       else 'gargalo total (só rede + rede e soma + só soma)'))
        ordem_p = GARGALOS + ['gargalo_total', 'excesso_sistema', 'restricao_operativa']
        if mapa_paineis(geo, centro, pain, ordem_p, nk_p,
                        f'Vertimento renovável por estado em cada tipo de curtailment, {a.ano}',
                        'Renováveis sem geração distribuída. ' + base,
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
                    'Renováveis sem geração distribuída. ' + base, sin_t,
                    os.path.join(saida, 'mapa_tecnologias.png'))
        feitos.append('mapa_tecnologias.png')
        if mapa_paineis(geo, centro, tec, ts, nt, f'Vertimento renovável por estado em cada tecnologia, {a.ano}',
                        'Renováveis sem geração distribuída. ' + base,
                        os.path.join(saida, 'mapa_tecnologias_paineis.png')):
            feitos.append('mapa_tecnologias_paineis.png')
    uf_hid, sin_hid = tipos_por_estado(resumo, 'hid')
    if uf_hid and sum(sin_hid.values()) > 0:
        mapa_pizzas(geo, centro, uf_hid, ordem_t, ck, nk,
                    f'Vertimento turbinável das hidrelétricas por estado e tipo, {a.ano}',
                    'Vertimento turbinável (envetu). ' + base, sin_hid,
                    os.path.join(saida, 'mapa_tipo_curtailment_hidro.png'), nota=EXPLICA_GARGALO)
        feitos.append('mapa_tipo_curtailment_hidro.png')

    # --- os mesmos mapas por SUBSISTEMA ---------------------------------------------------------
    sub_ren, sub_hid = tipos_por_subsistema(resumo, 'ren'), tipos_por_subsistema(resumo, 'hid')
    tec_sub = tecnologias_por_subsistema(usinas, 'ren')
    G = geografia_subsistemas(centro, [a.caso, os.path.dirname(res.rstrip('\\/'))]) if sub_ren else None
    if sub_ren and not G['pos']:
        print('  AVISO: não achei o barras_uf.csv (com a coluna subsistema) na pasta dos programas: '
              'mapas por subsistema não feitos.')
    if sub_ren and G['pos']:
        sem_pos = sorted(s for s in set(sub_ren) | set(tec_sub) | set(sub_hid) if s not in G['pos'])
        if sem_pos:
            print('  AVISO: sem posição no mapa (fora dos mapas por subsistema): ' + ', '.join(sem_pos))

        def so_com_pos(d):
            return {s: v for s, v in d.items() if s in G['pos']}

        def chave(d):
            vistos = [s for s in G['pos'] if s in G['regioes'] or
                      (s in d and sum(max(x, 0) for x in d[s].values()) > 0)]
            return 'Subsistemas: ' + ', '.join(f'{s} = {G["nome"].get(s, s)}' for s in vistos) + '.'

        kw = dict(fora={}, cores_uf=G['cores_uf'], regioes=G['regioes'])
        base_s = ('Subsistema = o da barra de conexão da usina (sistem.dat). Cor de fundo = subsistema com a maioria '
                  'das barras do estado. Média dos cenários. Dados: classificacao_vertimento (etapa 14).')
        nota_s = EXPLICA_GARGALO + '\n\n'
        sr = so_com_pos(sub_ren)
        mapa_pizzas(geo, G['pos'], sr, ordem_t, ck, nk,
                    f'Vertimento renovável por subsistema e tipo de curtailment, {a.ano}',
                    'Renováveis sem geração distribuída. ' + base_s, sin_ren,
                    os.path.join(saida, 'mapa_tipo_curtailment_subsistemas.png'),
                    nota=nota_s + _quebra(chave(sr)), **kw)
        feitos.append('mapa_tipo_curtailment_subsistemas.png')
        gar_s = {s: {k: d[k] for k in GARGALOS} for s, d in sr.items()}
        if any(sum(d.values()) > 0 for d in gar_s.values()):
            mapa_pizzas(geo, G['pos'], gar_s, GARGALOS, ck, nk,
                        (f'Vertimento renovável por gargalo em cada subsistema: linhas, somas de circuitos e soma '
                         f'sem queda do CMO, {a.ano}' if pela_rede else
                         f'Vertimento renovável por gargalo em cada subsistema: rede, soma de circuitos ou os dois, '
                         f'{a.ano}'),
                        'Só o vertimento classificado como gargalo. Renováveis sem geração distribuída. ' + base_s,
                        {k: sin_ren.get(k, 0) for k in GARGALOS},
                        os.path.join(saida, 'mapa_gargalos_subsistemas.png'),
                        nota=nota_s + _quebra(chave(gar_s)), rotulo_sin='GWh vertidos por gargalo no ano',
                        rotulo_tam='tamanho = GWh vertidos por gargalo no ano', **kw)
            feitos.append('mapa_gargalos_subsistemas.png')
        ts_ = so_com_pos(tec_sub)
        if ts_:
            tss = sorted({x for s in ts_ for x in ts_[s]}, key=lambda x: (ORDEM_TEC.index(x) if x in ORDEM_TEC else 99, x))
            sin_t2 = collections.defaultdict(float)
            for r in usinas:
                if r.get('fonte') == 'ren':
                    sin_t2[r.get('tecnologia') or 'Outras'] += n(r.get('total_GWh'))
            mapa_pizzas(geo, G['pos'], ts_, tss, {x: TEC_COR.get(x, COR_OUTRA) for x in tss},
                        {x: TEC_NOME.get(x, x) for x in tss},
                        f'Vertimento renovável por subsistema e tecnologia, {a.ano}',
                        'Renováveis sem geração distribuída. ' + base_s, sin_t2,
                        os.path.join(saida, 'mapa_tecnologias_subsistemas.png'), nota=_quebra(chave(ts_)), **kw)
            feitos.append('mapa_tecnologias_subsistemas.png')
        sh = so_com_pos(sub_hid)
        if sh and sum(sin_hid.values()) > 0:
            mapa_pizzas(geo, G['pos'], sh, ordem_t, ck, nk,
                        f'Vertimento turbinável das hidrelétricas por subsistema e tipo, {a.ano}',
                        'Vertimento turbinável (envetu). ' + base_s, sin_hid,
                        os.path.join(saida, 'mapa_tipo_curtailment_hidro_subsistemas.png'),
                        nota=nota_s + _quebra(chave(sh)), **kw)
            feitos.append('mapa_tipo_curtailment_hidro_subsistemas.png')
        tsa = sorted({x for s in tec_sub for x in tec_sub[s]}, key=lambda x: (ORDEM_TEC.index(x) if x in ORDEM_TEC else 99, x))
        with open(os.path.join(saida, 'mapa_vertimento_subsistema.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['subsistema', 'nome', 'fonte', 'total_GWh'] + [f'{k}_GWh' for k in ordem_t] +
                       [f'{TEC_NOME.get(x, x)}_GWh' for x in tsa])
            for fonte, dados in (('ren', sub_ren), ('hid', sub_hid)):
                for s in sorted(set(dados) | (set(tec_sub) if fonte == 'ren' else set())):
                    d = dados.get(s, {})
                    w.writerow([s, G['nome'].get(s, s), fonte, round(sum(d.values()), 3)] +
                               [round(d.get(k, 0), 3) for k in ordem_t] +
                               [round(tec_sub.get(s, {}).get(x, 0), 3) if fonte == 'ren' else '' for x in tsa])
        feitos.append('mapa_vertimento_subsistema.csv')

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
    print(f'Pronto: {len(feitos)} arquivos em {saida}')
    for x in feitos:
        print('  ' + x)


if __name__ == '__main__':
    main()
