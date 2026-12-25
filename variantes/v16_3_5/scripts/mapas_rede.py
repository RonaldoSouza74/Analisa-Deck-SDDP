"""Mapas da rede: onde ficam as barras com vertimento e os circuitos mais carregados.

Só lê CSVs que as outras etapas já gravaram e o cadastro da rede do deck; não abre nenhum .bin:
  classificacao_vertimento\\classificacao_usinas.csv  vertimento de cada usina por tipo (etapa 14)
  gargalo_linhas\\circuitos_no_limite.csv             % das horas no limite de cada circuito (etapa 7)
  motivo_restricao\\motivo_restricao_elementos.csv, motivo_restricao_usinas_por_elemento.csv e
  conexao_limite_x_potencia.csv (etapa 20)           vertimento renovável ATRIBUÍDO a cada circuito (MWmed,
                                                     com a parte da GD) e quais são de CONEXÃO de usina

v16_3_1: os circuitos são separados em
  REDE     linhas e trafos da rede; a lista mostra os que mais prendem eólica e solar (MWmed que a etapa 20
           atribuiu a eles), com a % das horas no limite;
  CONEXÃO  trafo ou linha radial só de geração (elevador/coletor), marcado como de hidrelétrica, térmica ou
           renovável (REN) pela potência instalada atrás dele; a lista mostra os que mais ficam no limite.
  No mapa, os de conexão aparecem como quadrados (ou traço tracejado). A etapa 20 refaz estes mapas no fim;
  sem a etapa 20, os mapas saem como antes (só a % das horas no limite).
  Nas barras, a parte do vertimento que é da geração distribuída (GD) aparece na lista.
  usinas_renovaveis_uf.csv, conexoes_usinas_uf.csv   barra de cada usina (tabelas do pacote)
  barras_uf.csv                                      estado e coordenadas de cada barra (gcbus.dat do deck)
  dcirc/mcirc/dtrans/mtrans.dat do deck              barras de cada ponta dos circuitos

POSIÇÃO DAS BARRAS: as coordenadas vêm do gcbus.dat do deck (só parte das barras tem). Para as outras,
a posição é ESTIMADA pela média das barras vizinhas mais próximas na rede que têm coordenada
(até 6 ligações de distância); sem nenhuma, fica no centro do estado. Nos mapas, barra com posição
estimada aparece com contorno tracejado e circuito com alguma ponta estimada aparece em traço mais fino.

Saídas em <caso>\\resultados_uf_v16_3_5\\mapas_rede:
  mapa_rede_SIN.png                barras com vertimento renovável (tamanho = GWh no ano; cor = tipo que
                                   mais pesou: restrição elétrica por conexão, por rede, por soma de circuitos, restrição energética ou
                                   restrição operativa) e os circuitos mais carregados (cor = % das horas
                                   no limite); à direita, as listas numeradas das barras e dos circuitos
  mapa_rede_SIN_hidro.png          o mesmo para o vertimento turbinável das hidrelétricas
  por_estado\\mapa_rede_<UF>.png    o mesmo, aproximado em cada estado com vertimento relevante
  barras_vertimento_mapa.csv       barra, estado, coordenadas (e se é do deck ou estimada), GWh por tipo
  por_mes\\mapa_rede_<SIN|UF>_MM.png e _MM_<horas>.png   v16_3_1: o mesmo em cada mês (GWh no mês) e nas horas
                                   escolhidas no rodar_tudo (MW médio), para o SIN e os 4 estados que mais vertem;
  por_periodo\\mapa_rede_<SIN|UF>_<horas>.png   o mesmo nas horas escolhidas, média do ano inteiro;
                                   circuitos: % das horas no limite separando preços e MWmed atribuído (etapa 20)
  circuitos_mapa.csv               circuito, estados, coordenadas das pontas, % horas no limite,
                                   carregamento máximo e vertimento coincidente

Uso:
  python mapas_rede.py "<pasta do caso>" [--ano 2030] [--circuitos 30] [--estados 10]
"""
import argparse
import collections
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base, eh_gd, periodos_do_caso, OCULTAR_CONEXAO_REN, ocultar_conexao                             # noqa: E402
from graficos_uf import ORDEM_UF, MESES, TEXTO, TEXTO2, plt, np                    # noqa: E402
from subsistemas_mapa import Subsistemas                                           # noqa: E402
from gargalo_cmo import hidro_por_unidades                                         # noqa: E402
from gargalo_linhas import circuitos_do_ano                                        # noqa: E402

TIPOS = [('gargalo_conexao', 'restrição elétrica por conexão (radial só de geração)', '#1baf7a'),
         ('gargalo_rede', 'restrição elétrica por rede (CMO)', '#e34948'),
         ('gargalo_soma_circuitos', 'restrição elétrica por soma de circuitos', '#6250d6'),
         ('gargalo_dupla', 'restrição elétrica dupla (soma + rede)', '#b0389a'),
         ('excesso_sistema', 'restrição energética (CMO do SIN baixo)', '#a3a29a'),
         ('restricao_operativa', 'restrição operativa (CMO do SIN alto)', '#eda100')]
SEM_DADO = '#ecebe6'
CIRC_CMAP = ['#f4c9a8', '#eb6834', '#b8321f', '#6b1608']     # % das horas no limite: claro -> escuro


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def ler(caminho):
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        primeira = f.readline()
        f.seek(0)
        sep = ';' if primeira.count(';') > primeira.count(',') else ','
        rows = list(csv.DictReader(f, delimiter=sep))
    # v16_3_5: para DESENHAR, a conexão das renováveis sai dos CSVs de classificação (OCULTAR_CONEXAO_REN em _base)
    return ocultar_conexao(rows) if os.path.basename(caminho).startswith('classificacao_') else rows


def n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def achar_resultados(pasta, precisa):
    """Pasta de resultados: a do caso (resultados_uf_v16_3_5), a própria pasta, ou uma pasta renomeada dentro do caso."""
    pasta = pasta.strip().strip('"')
    tem = lambda d: os.path.exists(os.path.join(d, precisa))  # noqa: E731
    for d in (os.path.join(pasta, 'resultados_uf_v16_3_5'), pasta):
        if tem(d):
            return d
    achados = [d for nome in sorted(os.listdir(pasta)) if os.path.isdir(os.path.join(pasta, nome))
               for d in (os.path.join(pasta, nome), os.path.join(pasta, nome, 'resultados_uf_v16_3_5')) if tem(d)] \
        if os.path.isdir(pasta) else []
    if len(achados) == 1:
        print(f'Resultados encontrados em: {achados[0]}')
        return achados[0]
    if len(achados) > 1:
        print('Achei mais de uma pasta de resultados; informe a pasta de resultados desejada:')
        for d in achados:
            print('  ' + d)
    return None


# ----------------------------------------------------------------------------
# posição das barras
# ----------------------------------------------------------------------------
def posicoes(barras, circ, centro_uf):
    """{codigo: (lon, lat, origem)}; origem = 'deck' (gcbus), 'estimada' (vizinhas na rede) ou 'estado'."""
    pos = {}
    for b in barras:
        if b.get('lat') not in ('', None) and b.get('lon') not in ('', None):
            pos[int(b['codigo'])] = (float(b['lon']), float(b['lat']), 'deck')
    viz = collections.defaultdict(set)
    for c in circ.values():
        if 'de' in c and 'para' in c:
            viz[c['de']].add(c['para'])
            viz[c['para']].add(c['de'])
    uf = {int(b['codigo']): b['uf'] for b in barras}
    for b in barras:
        cod = int(b['codigo'])
        if cod in pos:
            continue
        # busca em largura: as barras com coordenada mais próximas em número de ligações
        visto, fronteira, achou = {cod}, [cod], []
        for _ in range(6):
            nova = []
            for x in fronteira:
                for y in viz.get(x, ()):
                    if y not in visto:
                        visto.add(y)
                        nova.append(y)
            achou = [pos[y] for y in nova if y in pos and pos[y][2] == 'deck']
            if achou or not nova:
                break
            fronteira = nova
        if achou:
            pos[cod] = (float(np.mean([p[0] for p in achou])), float(np.mean([p[1] for p in achou])), 'estimada')
        elif uf.get(cod) in centro_uf:
            cx, cy = centro_uf[uf[cod]]
            pos[cod] = (cx, cy, 'estado')
    return pos


def carregar_geo():
    arq = os.path.join(pasta_base(), 'mapa_uf.json')
    if not os.path.exists(arq):
        return None, {}
    geo = json.load(open(arq, encoding='utf-8'))['uf']
    centro = {u: tuple(np.vstack(max(p, key=len)).mean(axis=0)) for u, p in geo.items()}
    centro['DF'] = (-47.8, -15.8)
    return geo, centro


def fundo(ax, geo, destaque=None):
    from matplotlib.collections import PolyCollection
    polys, cores = [], []
    for u, partes in geo.items():
        for parte in partes:
            polys.append(parte)
            cores.append('#e4e3dd' if destaque and u in destaque else SEM_DADO)
    ax.add_collection(PolyCollection(polys, facecolors=cores, edgecolors='white', linewidths=0.9, zorder=0))
    ax.set_aspect('equal')
    ax.axis('off')


# ----------------------------------------------------------------------------
# dados
# ----------------------------------------------------------------------------
def barras_com_vertimento(usinas, ren, hid, fonte, avisar=True):
    """{codigo da barra: dict(GWh por tipo, total, n_usinas)} somando as usinas da fonte."""
    d = {}
    sem = 0
    for r in usinas:
        if r.get('fonte') != fonte:
            continue
        nome = r['usina'].strip().upper()
        barra = ren.get(nome) if fonte == 'ren' else hid.get(nome)
        if barra is None:
            sem += 1
            continue
        x = d.setdefault(barra, dict({k: 0.0 for k, _, _ in TIPOS}, total=0.0, n_usinas=0, gd=0.0))
        for k, _, _ in TIPOS:
            x[k] += n(r.get(f'{k}_GWh'))
        x['total'] += n(r.get('total_GWh'))
        x['n_usinas'] += 1
        if eh_gd(r['usina'], r.get('tecnologia', '')):
            x['gd'] += n(r.get('total_GWh'))
    if sem and avisar:
        print(f'  AVISO: {sem} usinas ({fonte}) sem barra nas tabelas: ficam fora do mapa')
    return d


def ler_etapa20(res):
    """{nome do circuito: dict(mw, mw_gd, classe, fonte_cx)} a partir dos CSVs da etapa 20 (None se não rodou).
    classe: 'conexao' ou 'rede'; fonte_cx: hidrelétrica, térmica, renovável (cgnd: eólica, solar, PCH, biomassa,
    GD) ou sem potência no deck."""
    pasta = os.path.join(res, 'motivo_restricao')
    el = ler(os.path.join(pasta, 'motivo_restricao_elementos.csv'))
    cx = ler(os.path.join(pasta, 'conexao_limite_x_potencia.csv'))
    if el is None or cx is None:
        return None
    info = collections.defaultdict(lambda: dict(mw=0.0, mw_gd=0.0, classe='rede', fonte_cx=''))
    for r in el:
        if r.get('tipo_grupo') == 'SIN':
            info[r['elemento']]['mw'] = n(r['MWmed'])
    for r in ler(os.path.join(pasta, 'motivo_restricao_usinas_por_elemento.csv')) or []:
        if eh_gd(r.get('usina', ''), r.get('tecnologia', '')):
            info[r['elemento']]['mw_gd'] += n(r['MWmed'])
    for r in cx:
        pr, ph, pt = n(r.get('potencia_renovavel_MW')), n(r.get('potencia_hidreletrica_MW')), n(r.get('potencia_termica_MW'))
        fonte = ('sem potência no deck' if pr + ph + pt <= 0 else
                 max((('hidrelétrica', ph), ('térmica', pt), ('renovável', pr)), key=lambda t: t[1])[0])
        info[r['elemento']].update(classe='conexao', fonte_cx=fonte)
    return info


ROT_FONTE = {'hidrelétrica': 'UHE', 'térmica': 'UTE', 'renovável': 'REN', 'sem potência no deck': 'sem pot.'}


def circuitos_carregados(rs, circ, pos, e20=None):
    """Circuitos monitorados com limite, com a posição das duas pontas, do mais ao menos carregado (com a
    classe e o vertimento atribuído pela etapa 20, se ela já rodou)."""
    tipo_deck = {'linha': 'linha', 'transformador': 'trafo', 'trafo': 'trafo'}
    lista = []
    for r in rs:
        if r.get('monitorado') != '1' or n(r.get('pct_horas_no_limite')) <= 0:
            continue
        c = circ.get((tipo_deck.get(r['tipo'], r['tipo']), r['nome']))
        if not c or c.get('de') not in pos or c.get('para') not in pos:
            continue
        p1, p2 = pos[c['de']], pos[c['para']]
        lista.append(dict(r, de=c['de'], para=c['para'], x1=p1[0], y1=p1[1], x2=p2[0], y2=p2[1],
                          estimada=p1[2] != 'deck' or p2[2] != 'deck',
                          pct=n(r['pct_horas_no_limite']), vert=n(r.get('vertimento_gargalo_coincidente_GWh'))))
        x = e20.get(r['nome']) if e20 is not None and r['nome'] in e20 else None
        lista[-1].update(mw=x['mw'] if x else (0.0 if e20 is not None else None), mw_gd=x['mw_gd'] if x else 0.0,
                         classe=x['classe'] if x else 'rede', fonte_cx=x['fonte_cx'] if x else '')
    lista.sort(key=lambda r: (-r['pct'], -r['vert']))
    return lista


# ----------------------------------------------------------------------------
# desenho
# ----------------------------------------------------------------------------
def desenhar(geo, pos, nome_barra, uf_barra, B, C, titulo, sub, arq, uf=None, n_circ=30, n_barras=10, unidade='GWh',
             periodo='no ano', rot_pct='% das horas do ano no limite', sub_=None, ocultar_cx=False):
    # sub_: mapa de um subsistema do deck = dict(barras={códigos}, ufs={estados})
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    from matplotlib.lines import Line2D
    cmap = LinearSegmentedColormap.from_list('c', CIRC_CMAP)
    norm = Normalize(0, 100)
    if sub_:
        B = {b: v for b, v in B.items() if b in sub_['barras']}
        C = [c for c in C if c['de'] in sub_['barras'] or c['para'] in sub_['barras']]
    if uf:
        B = {b: v for b, v in B.items() if uf_barra.get(b) == uf}
        C = [c for c in C if c.get('uf_de') == uf or c.get('uf_para') == uf]
    B = {b: v for b, v in B.items() if b in pos and v['total'] > 0}
    if ocultar_cx:                     # v16_3_5: sem os elementos de conexão no mapa das renováveis
        C = [c for c in C if c.get('classe') != 'conexao']
    # listas: com a etapa 20, REDE pelos MWmed atribuídos e CONEXÃO pela % das horas no limite; sem ela, como antes
    tem20 = any(c.get('mw') is not None for c in C)
    if tem20:
        L_rede = sorted([c for c in C if c['classe'] == 'rede' and c['mw'] > 0.005], key=lambda c: (-c['mw'], -c['pct']))[:5]
        # conexão SEM potência instalada atrás (ex.: compensador síncrono) não é conexão de usina: fica fora da lista
        L_cx = [c for c in C if c['classe'] == 'conexao' and c['fonte_cx'] != 'sem potência no deck'][:4]
    else:
        L_rede, L_cx = C[:10], []
    rot = {id(c): f'C{i + 1}' for i, c in enumerate(L_rede)}
    rot.update({id(c): f'U{i + 1}' for i, c in enumerate(L_cx)})
    ids = {id(c) for c in C[:n_circ]} | set(rot)
    C = [c for c in C if id(c) in ids]
    fig = plt.figure(figsize=(16, 10.5))
    ax = fig.add_axes([0.0, 0.03, 0.62, 0.86])
    area = {uf} if uf else sub_['ufs'] if sub_ else set()
    fundo(ax, geo, area)
    # limites do mapa
    if uf or sub_:
        xs = [pos[b][0] for b in B] + [c[k] for c in C for k in ('x1', 'x2')]
        ys = [pos[b][1] for b in B] + [c[k] for c in C for k in ('y1', 'y2')]
        pu = np.vstack([p for u in area for p in geo.get(u, [])]) if any(u in geo for u in area) else None
        if pu is not None:
            pu = pu[pu[:, 0] < -34.0]                        # sem as ilhas oceânicas
            xs += list(pu[:, 0])
            ys += list(pu[:, 1])
        if pu is not None and len(pu):                       # barra com coordenada fora do lugar no deck não estica o mapa
            g_ = 1.5
            xs = [x for x in xs if pu[:, 0].min() - g_ <= x <= pu[:, 0].max() + g_]
            ys = [y_ for y_ in ys if pu[:, 1].min() - g_ <= y_ <= pu[:, 1].max() + g_]
        if not xs:
            xs, ys = [-60.0, -40.0], [-25.0, -5.0]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        m = max(x1 - x0, y1 - y0) * 0.08 + 0.5
        ax.set_xlim(x0 - m, x1 + m)
        ax.set_ylim(y0 - m, y1 + m)
    else:
        ax.set_xlim(-75.5, -33)
        ax.set_ylim(-34.5, 6)
    # circuitos (do menos ao mais carregado, para o mais carregado ficar por cima)
    escala = (ax.get_xlim()[1] - ax.get_xlim()[0]) / 42          # 1 = largura do mapa do Brasil inteiro
    curto = 0.012 * (ax.get_xlim()[1] - ax.get_xlim()[0])   # elemento mais curto que isso vira um losango
    for i in range(len(C) - 1, -1, -1):
        c = C[i]
        lw = 1.2 + 3.3 * c['pct'] / 100
        cx = c.get('classe') == 'conexao'
        if np.hypot(c['x2'] - c['x1'], c['y2'] - c['y1']) < curto:
            ax.scatter((c['x1'] + c['x2']) / 2, (c['y1'] + c['y2']) / 2, marker='s' if cx else 'D',
                       s=(24 if cx else 30) + 70 * c['pct'] / 100, color=cmap(norm(c['pct'])),
                       edgecolors=TEXTO if cx else 'white', linewidths=0.8 if cx else 0.6, zorder=5)
        else:
            ax.plot([c['x1'], c['x2']], [c['y1'], c['y2']], color=cmap(norm(c['pct'])), ls='--' if cx else '-',
                    lw=lw * (0.6 if c['estimada'] else 1), solid_capstyle='round', zorder=5, alpha=0.95)
    usados = []                                          # rótulos já postos: empilha os que caem no mesmo lugar

    def desloc(x, y):
        perto = sum(1 for (u, v) in usados if abs(u - x) < 0.6 * escala and abs(v - y) < 0.6 * escala)
        usados.append((x, y))
        return perto * 11
    for c in L_rede + L_cx:
        dy = desloc((c['x1'] + c['x2']) / 2, (c['y1'] + c['y2']) / 2)
        ax.annotate(rot[id(c)], ((c['x1'] + c['x2']) / 2, (c['y1'] + c['y2']) / 2), xytext=(6, -10 - dy),
                    textcoords='offset points', fontsize=7.5, fontweight='bold', color='white', zorder=8,
                    bbox=dict(boxstyle='round,pad=0.18', fc=cmap(norm(c['pct'])), ec='white', lw=0.6))
    # barras: tamanho = GWh; cor = tipo que mais pesou
    if B:
        tmax = max(v['total'] for v in B.values())
        ordem = sorted(B, key=lambda b: -B[b]['total'])
        for b in reversed(ordem):
            v = B[b]
            k = max(TIPOS, key=lambda t: v[t[0]])
            s = 12 + 520 * (v['total'] / tmax)
            est = pos[b][2] != 'deck'
            ax.scatter(pos[b][0], pos[b][1], s=s, color=k[2], alpha=0.55 if est else 0.8,
                       edgecolors=TEXTO if est else 'white', linewidths=0.8, linestyle='--' if est else '-', zorder=3)
        for i, b in enumerate(ordem[:n_barras]):
            dy = desloc(pos[b][0], pos[b][1])
            ax.annotate(f'B{i + 1}', (pos[b][0], pos[b][1]), xytext=(4, 4 + dy), textcoords='offset points', fontsize=7.5,
                        color=TEXTO, fontweight='bold', zorder=7)
    # painel da direita: legenda e escala de cor em cima, listas numeradas embaixo
    la = fig.add_axes([0.63, 0.03, 0.36, 0.86])
    la.axis('off')
    hs = [Line2D([], [], marker='o', ls='', color=c_, markersize=8, label=nm) for k_, nm, c_ in TIPOS
          if any(v[k_] > 0 for v in B.values())]                    # v16_3_5: classe zero fora da legenda
    hs += [Line2D([], [], marker='D', ls='', color=CIRC_CMAP[2], markersize=6,
                  label='transformador ou circuito curto da REDE (cor = % das horas no limite)')]
    if tem20 and not ocultar_cx:
        hs += [Line2D([], [], marker='s', ls='--', color=CIRC_CMAP[2], markeredgecolor=TEXTO, markersize=6,
                      label='CONEXÃO de usina: quadrado ou traço tracejado (radial só de geração)')]
    la.legend(handles=hs, loc='upper left', bbox_to_anchor=(0, 1.0), fontsize=7.8, frameon=False, ncol=1,
              title=f'Barra: cor = tipo de vertimento que mais pesou; tamanho = {unidade}', title_fontsize=8,
              alignment='left')
    cax = fig.add_axes([0.635, 0.725, 0.22, 0.011])
    cb = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), cax=cax, orientation='horizontal')
    cb.outline.set_visible(False)
    cb.ax.tick_params(labelsize=7.5, colors=TEXTO2)
    cb.set_label(f'Circuito: {rot_pct} (traço mais grosso = mais horas)', fontsize=7.8, color=TEXTO2)
    y = 0.745
    la.text(0, y, f'Barras que mais vertem ({unidade} {periodo})', fontsize=10, fontweight='bold', color=TEXTO,
            va='top')
    y -= 0.032
    if B:
        for i, b in enumerate(ordem[:n_barras]):
            v = B[b]
            k = max(TIPOS, key=lambda t: v[t[0]])
            la.text(0, y + 0.004, '●', color=k[2], fontsize=10, va='top')
            est = '' if pos[b][2] == 'deck' else ' *'
            gd = f', GD {br(100 * v["gd"] / v["total"])}%' if v.get('gd', 0) > 0 and v['total'] > 0 else ''
            la.text(0.03, y, f'B{i + 1}  {nome_barra.get(b, b)} ({uf_barra.get(b, "?")}){est}: {br(v["total"], 1)} {unidade}, '
                    f'{v["n_usinas"]} usina{"s" if v["n_usinas"] > 1 else ""}{gd}', fontsize=7.6, color=TEXTO, va='top')
            y -= 0.022
    else:
        la.text(0, y, 'nenhuma barra com vertimento', fontsize=8, color=TEXTO2, va='top')
        y -= 0.03
    y -= 0.015

    def item(c, linha2):
        nonlocal y
        est = ' *' if c['estimada'] else ''
        nome = c['nome'] if len(c['nome']) <= 38 else c['nome'][:37] + '…'
        tag = f' [{ROT_FONTE.get(c["fonte_cx"], "")}]' if c.get('classe') == 'conexao' else ''
        la.text(0, y, f'{rot[id(c)]}  {nome} ({c.get("uf_de", "?")}–{c.get("uf_para", "?")}){est}{tag}', fontsize=7.6,
                color=TEXTO, va='top')
        la.text(0.04, y - 0.019, linha2, fontsize=7.2, color=TEXTO2, va='top')
        y -= 0.04

    def atrib(c):
        if not c['mw']:
            return 'nenhum vertimento renovável atribuído'
        gd = f' (GD {br(c["mw_gd"], 1)})' if c['mw_gd'] > 0.05 else ''
        return f'{br(c["mw"], 1)} MWmed atribuídos{gd}'
    if tem20:
        la.text(0, y, 'REDE: elementos que mais prendem eólica e solar', fontsize=10, fontweight='bold', color=TEXTO,
                va='top')
        la.text(0, y - 0.022, 'MWmed de vertimento atribuído pela etapa 20 (no SIN) e % das horas no limite',
                fontsize=7.2, color=TEXTO2, va='top')
        y -= 0.05
        for c in L_rede:
            item(c, f'{atrib(c)}; {br(c["pct"], 1)}% das horas no limite')
        if not L_rede:
            la.text(0, y, 'nenhum circuito de rede com vertimento atribuído', fontsize=8, color=TEXTO2, va='top')
            y -= 0.03
        y -= 0.01
        if not ocultar_cx:
            la.text(0, y, 'CONEXÃO de usina mais tempo no limite', fontsize=10, fontweight='bold', color=TEXTO, va='top')
            y -= 0.032
            for c in L_cx:
                item(c, f'{br(c["pct"], 1)}% das horas no limite; {atrib(c)}')
            if not L_cx:
                la.text(0, y, 'nenhum elemento de conexão no limite', fontsize=8, color=TEXTO2, va='top')
    else:
        la.text(0, y, 'Circuitos mais carregados (% das horas no limite)', fontsize=10, fontweight='bold', color=TEXTO,
                va='top')
        y -= 0.032
        for c in L_rede:
            item(c, f'{br(c["pct"], 1)}% das horas no limite; vertimento coincidente {br(c["vert"])} GWh')
        if not C:
            la.text(0, y, 'nenhum circuito monitorado no limite', fontsize=8, color=TEXTO2, va='top')
    fig.suptitle(titulo, x=0.01, y=0.975, ha='left', fontsize=14, fontweight='bold')
    fig.text(0.01, 0.93, sub, fontsize=8.5, color=TEXTO2)
    fig.text(0.01, 0.008, f'Tamanho da barra = {unidade} vertidos {periodo} (média dos cenários)' +
             ('' if OCULTAR_CONEXAO_REN else '; GD = parte da geração distribuída') + '. * = posição estimada pelas barras vizinhas na rede (contorno tracejado; circuito em traço '
             'fino), pois o gcbus.dat do deck não tem a coordenada dela. Circuitos: só os monitorados com limite.' +
             ('\nMWmed atribuídos (etapa 20): cada MWh vertido vai para um único elemento; as somas de circuitos '
              '(EXPNE, NE→SE...) não aparecem no mapa: estão no gráfico motivo_restricao.' +
              ('' if ocultar_cx else ' Conexão: UHE, UTE ou REN (renováveis: eólica, solar, PCH, biomassa, GD) = fonte '
               'da maior potência instalada atrás do elemento.') if tem20 else ''), fontsize=7.3, color=TEXTO2)
    fig.savefig(arq, dpi=120)
    plt.close(fig)
    return len(B), len(C)


# ----------------------------------------------------------------------------
def mapas_mensais_rede(res, saida, geo, pos, nome_barra, uf_barra, ren, hid, circ, e20, ano, estados, periodos, SB=None, subs=()):
    """v16_3_1: mapas da rede em cada mês (GWh no mês) e nas horas escolhidas (MW médio, em cada mês e no ano), para o SIN e os
    estados da lista. Barras: classificacao_usinas_mes.csv (etapa 14). Circuitos: % das horas no limite separando
    preços e MWmed atribuído em cada mês e hora (motivo_restricao_elementos_mes_hora.csv, etapa 20)."""
    um = ler(os.path.join(res, 'classificacao_vertimento', 'classificacao_usinas_mes.csv'))
    if not um:
        print('  AVISO: sem classificacao_usinas_mes.csv (etapa 14 da v16_3_1): mapas da rede por mês não feitos.')
        return []
    em = ler(os.path.join(res, 'motivo_restricao', 'motivo_restricao_elementos_mes_hora.csv'))
    if em is None:
        print('  AVISO: sem motivo_restricao_elementos_mes_hora.csv (etapa 20): mapas por mês só com as barras.')
    por_b = collections.defaultdict(list)
    for r in um:
        por_b[(0 if r['mes'] == 'ano' else int(r['mes']), r['periodo'])].append(r)
    por_c = collections.defaultdict(list)
    for r in em or []:
        td = 'linha' if r['tipo_elemento'].startswith(('linha', 'Linha')) else \
            'trafo' if r['tipo_elemento'].startswith(('transformador', 'Transformador')) else None
        c = circ.get((td, r['elemento'])) if td else None
        if not c or c.get('de') not in pos or c.get('para') not in pos:
            continue
        p1, p2 = pos[c['de']], pos[c['para']]
        x = e20.get(r['elemento']) if e20 is not None and r['elemento'] in e20 else None
        por_c[(0 if r['mes'] == 'ano' else int(r['mes']), r['periodo'])].append(dict(
            tipo=td, nome=r['elemento'], de=c['de'], para=c['para'], uf_de=r['uf_de'], uf_para=r['uf_para'],
            x1=p1[0], y1=p1[1], x2=p2[0], y2=p2[1], estimada=p1[2] != 'deck' or p2[2] != 'deck',
            pct=n(r['pct_horas_no_limite_separando_precos']), vert=0.0, mw=n(r['MWmed_atribuido']), mw_gd=0.0,
            classe=x['classe'] if x else ('conexao' if r['classe'].startswith('conex') else 'rede'),
            fonte_cx=x['fonte_cx'] if x else ''))
    for v in por_c.values():
        v.sort(key=lambda c: (-c['pct'], -c['mw']))
    pasta = os.path.join(saida, 'por_mes')
    pasta_p = os.path.join(saida, 'por_periodo')
    os.makedirs(pasta, exist_ok=True)
    os.makedirs(pasta_p, exist_ok=True)
    feitos = []
    meses = sorted({k[0] for k in por_b if k[0] > 0})
    for mm in meses + [0]:
        nome_m = f'{MESES[mm - 1]}/{ano}' if mm else f'ano {ano}'
        for per in ([None] if mm else []) + list(periodos):
            chave = 'mes' if per is None else per['rot']
            B = barras_com_vertimento(por_b.get((mm, chave), []), ren, hid, 'ren', avisar=False)
            C = por_c.get((mm, chave), [])
            if per is None:
                un, periodo, quando, suf = 'GWh', f'em {nome_m}', nome_m, ''
                rot_pct = '% das horas do mês no limite separando preços'
            else:
                un, quando, suf = 'MW médios', f'{nome_m}, {per["desc"]}', '_' + per['arq']
                periodo = f'na {per["desc"]}, {nome_m}' if len(per['horas']) == 1 else f'nas {per["desc"]}, {nome_m}'
                rot_pct = '% dessas horas no limite separando preços'
            sub = (f'Vertimento renovável {periodo}. Barras: vertimento das usinas ligadas a cada barra (etapa 14). '
                   'Circuitos: % das horas no limite separando preços e MWmed atribuído (etapa 20).')
            for uf, s_ in [(None, None)] + [(u, None) for u in estados] + [(None, s) for s in subs]:
                nome_g = f'subsistema {SB.nome[s_]}' if s_ else 'SIN completo' if uf is None else uf
                g_ = f'sub_{s_}' if s_ else 'SIN' if uf is None else uf
                arq = (os.path.join(pasta, f'mapa_rede_{g_}_{mm:02d}{suf}.png') if mm else
                       os.path.join(pasta_p, f'mapa_rede_{g_}{suf}.png'))
                desenhar(geo, pos, nome_barra, uf_barra, B, C, f'Onde verte e circuitos no limite: {nome_g}, {quando}',
                         sub, arq, uf=uf, n_circ=30 if uf is None and not s_ else 15, unidade=un, periodo=periodo,
                         rot_pct=rot_pct, sub_=dict(barras=SB.barras[s_], ufs=SB.ufs.get(s_, set())) if s_ else None,
                         ocultar_cx=OCULTAR_CONEXAO_REN)
                feitos.append(os.path.relpath(arq, saida))
    return feitos


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--circuitos', type=int, default=30, help='quantos circuitos mais carregados desenhar (padrão 30)')
    p.add_argument('--estados', type=int, default=10, help='mapas aproximados dos N estados com mais vertimento')
    p.add_argument('--deck', help='pasta do deck (padrão: a do caso)')
    p.add_argument('--meses-estados', type=int, default=4,
                   help='mapas por mês e às 13h e 19h: SIN e os N estados que mais vertem (padrão 4; 0 = só o SIN)')
    p.add_argument('--sem-mensal', action='store_true', help='não faz os mapas por mês e por hora')
    p.add_argument('--horas', help='horas dos mapas por hora, ex.: "19", "18-22" ou "13 18-22" (padrão: as escolhidas '
                                   'no rodar_tudo; sem elas, 13 19)')
    a = p.parse_args(argv)
    caso = a.caso.strip().strip('"')
    res = achar_resultados(caso, os.path.join('classificacao_vertimento', 'classificacao_usinas.csv'))
    if res is None:
        print('Não achei classificacao_vertimento\\classificacao_usinas.csv: rode antes a etapa 14. Mapas não feitos.')
        return
    deck = a.deck or (caso if os.path.exists(os.path.join(caso, 'dcirc.dat')) else os.path.dirname(res))
    if not os.path.exists(os.path.join(deck, 'dcirc.dat')):
        print(f'Não achei o dcirc.dat do deck em {deck} (informe --deck). Mapas não feitos.')
        return
    geo, centro = carregar_geo()
    if geo is None:
        print('Não achei o mapa_uf.json na pasta dos programas. Mapas não feitos.')
        return
    saida = os.path.join(res, 'mapas_rede')
    os.makedirs(os.path.join(saida, 'por_estado'), exist_ok=True)

    print('Lendo as tabelas, o cadastro da rede do deck e os resultados das etapas 7 e 14...')
    barras = [b for b in ler(os.path.join(a.tabelas, 'barras_uf.csv')) if b['rede'] == 'CA']
    nome_barra = {int(b['codigo']): b['nome'] for b in barras}
    uf_barra = {int(b['codigo']): b['uf'] for b in barras}
    ren = {r['nome_usina'].strip().upper(): int(r['barra']) for r in ler(os.path.join(a.tabelas, 'usinas_renovaveis_uf.csv'))
           if r.get('barra')}
    hid = {r['nome_usina'].strip().upper(): int(r['barra'])
           for r in (ler(os.path.join(a.tabelas, 'conexoes_usinas_uf.csv')) or [])
           if r.get('tipo_usina') == 'H' and r.get('barra')}
    # v16_3_3: usinas que só têm a barra pelas unidades (hydrounit??.dat: Belo Monte, Jirau, Jupiá, Itaipu...), como na etapa 14
    for nome_, cods in hidro_por_unidades(deck).items():
        cods = [c for c in cods if c in nome_barra]
        if cods:
            hid.setdefault(nome_.strip().upper(), collections.Counter(cods).most_common(1)[0][0])
    circ = circuitos_do_ano(deck, a.ano)
    pos = posicoes(barras, circ, centro)
    n_deck = sum(1 for p_ in pos.values() if p_[2] == 'deck')
    print(f'  {len(barras)} barras CA: {n_deck} com coordenada do deck, '
          f'{sum(1 for p_ in pos.values() if p_[2] == "estimada")} estimadas pelas vizinhas, '
          f'{sum(1 for p_ in pos.values() if p_[2] == "estado")} no centro do estado')
    usinas = ler(os.path.join(res, 'classificacao_vertimento', 'classificacao_usinas.csv')) or []
    rs_c = ler(os.path.join(res, 'gargalo_linhas', 'circuitos_no_limite.csv'))
    if rs_c is None:
        print('  AVISO: sem gargalo_linhas\\circuitos_no_limite.csv (etapa 7): mapas só com as barras')
        rs_c = []
    e20 = ler_etapa20(res)
    if e20 is None:
        print('  AVISO: sem os resultados da etapa 20 (motivo_restricao): circuitos sem a separação rede/conexão e '
              'sem o vertimento atribuído. A etapa 20 refaz estes mapas no fim.')
    C = circuitos_carregados(rs_c, circ, pos, e20)
    feitos = []
    sub = 'Média dos cenários. Barras: vertimento das usinas ligadas a cada barra (etapa 14). Circuitos: % das horas ' \
          'do ano no limite (etapa 7).'
    B_ren = barras_com_vertimento(usinas, ren, hid, 'ren')
    if B_ren:
        nb, nc = desenhar(geo, pos, nome_barra, uf_barra, B_ren, C,
                          f'Onde verte e circuitos mais carregados: SIN completo, {a.ano}', 'Vertimento renovável. ' + sub,
                          os.path.join(saida, 'mapa_rede_SIN.png'), n_circ=a.circuitos, ocultar_cx=OCULTAR_CONEXAO_REN)
        feitos.append('mapa_rede_SIN.png')
        print(f'  SIN: {nb} barras com vertimento renovável, {nc} circuitos desenhados')
    B_hid = barras_com_vertimento(usinas, ren, hid, 'hid')
    if B_hid:
        desenhar(geo, pos, nome_barra, uf_barra, B_hid, C,
                 f'Onde as hidrelétricas vertem e circuitos mais carregados: SIN completo, {a.ano}',
                 'Vertimento turbinável das hidrelétricas. ' + sub, os.path.join(saida, 'mapa_rede_SIN_hidro.png'),
                 n_circ=a.circuitos)
        feitos.append('mapa_rede_SIN_hidro.png')
    # estados com mais vertimento renovável
    tot_uf = collections.Counter()
    for b, v in B_ren.items():
        tot_uf[uf_barra.get(b, '??')] += v['total']
    for u, t in tot_uf.most_common(a.estados):
        if u not in ORDEM_UF or t <= 0:
            continue
        desenhar(geo, pos, nome_barra, uf_barra, B_ren, C, f'Onde verte e circuitos mais carregados: {u}, {a.ano}',
                 'Vertimento renovável das usinas do estado; circuitos com pelo menos uma ponta no estado. ' + sub,
                 os.path.join(saida, 'por_estado', f'mapa_rede_{u}.png'), uf=u, n_circ=15, ocultar_cx=OCULTAR_CONEXAO_REN)
        feitos.append(f'por_estado\\mapa_rede_{u}.png')

    # v16_3_3: cada subsistema do deck (barras do subsistema; circuitos com pelo menos uma ponta nele)
    SB = Subsistemas(deck, barras)
    sub_b = {b: s for s, v in SB.barras.items() for b in v}
    os.makedirs(os.path.join(saida, 'por_subsistema'), exist_ok=True)
    tot_s = {}
    for B, rot_v, suf in ((B_ren, 'Vertimento renovável', ''), (B_hid, 'Vertimento turbinável das hidrelétricas', '_hidro')):
        t_ = collections.Counter()
        for b, v in B.items():
            if b in sub_b:
                t_[sub_b[b]] += v['total']
        tot_s[suf] = t_
        for s, t in t_.most_common():
            if t < 1:                                   # menos de 1 GWh no ano: sem mapa próprio
                continue
            arq = f'mapa_rede_{SB.pasta(s)}{suf}.png'
            desenhar(geo, pos, nome_barra, uf_barra, B, C,
                     ('Onde verte' if not suf else 'Onde as hidrelétricas vertem') +
                     f' e circuitos mais carregados: subsistema {SB.nome[s]}, {a.ano}',
                     f'{rot_v} das usinas do subsistema; circuitos com pelo menos uma ponta nele. ' + sub,
                     os.path.join(saida, 'por_subsistema', arq), n_circ=15,
                     sub_=dict(barras=SB.barras[s], ufs=SB.ufs.get(s) or {uf_barra[b] for b, v in B.items()
                                                                          if sub_b.get(b) == s and v['total'] > 0}),
                     ocultar_cx=OCULTAR_CONEXAO_REN and not suf)
            feitos.append(f'por_subsistema\\{arq}')

    # CSVs
    with open(os.path.join(saida, 'barras_vertimento_mapa.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['fonte', 'codigo_barra', 'nome_barra', 'uf', 'lon', 'lat', 'posicao', 'n_usinas', 'total_GWh'] +
                   [f'{k}_GWh' for k, _, _ in TIPOS] + ['GD_GWh'])
        for fonte, B in (('ren', B_ren), ('hid', B_hid)):
            for b in sorted(B, key=lambda x: -B[x]['total']):
                v = B[b]
                p_ = pos.get(b, ('', '', 'sem posição'))
                w.writerow([fonte, b, nome_barra.get(b, ''), uf_barra.get(b, ''),
                            round(p_[0], 5) if p_[0] != '' else '', round(p_[1], 5) if p_[1] != '' else '', p_[2],
                            v['n_usinas'], round(v['total'], 3)] + [round(v[k], 3) for k, _, _ in TIPOS] +
                           [round(v.get('gd', 0), 3)])
    with open(os.path.join(saida, 'circuitos_mapa.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'nome', 'uf_de', 'uf_para', 'barra_de', 'barra_para', 'lon_de', 'lat_de', 'lon_para',
                    'lat_para', 'posicao', 'pct_horas_no_limite', 'carregamento_max_pct', 'vertimento_coincidente_GWh',
                    'classe', 'fonte_da_conexao', 'vertimento_atribuido_MWmed', 'atribuido_GD_MWmed'])
        for c in C:
            w.writerow([c['tipo'], c['nome'], c.get('uf_de', ''), c.get('uf_para', ''), c['de'], c['para'],
                        round(c['x1'], 5), round(c['y1'], 5), round(c['x2'], 5), round(c['y2'], 5),
                        'estimada' if c['estimada'] else 'deck', round(c['pct'], 2),
                        n(c.get('carregamento_max_pct')), round(c['vert'], 3),
                        c.get('classe', '') if c.get('mw') is not None else '', c.get('fonte_cx', ''),
                        round(c['mw'], 3) if c.get('mw') is not None else '', round(c.get('mw_gd', 0), 3)])
    feitos += ['barras_vertimento_mapa.csv', 'circuitos_mapa.csv']
    if not a.sem_mensal:
        est_m = [u for u, t in tot_uf.most_common(a.meses_estados) if u in ORDEM_UF and t > 0]
        subs_m = [s for s, t in tot_s[''].most_common(4) if t >= 1]        # os 4 subsistemas que mais vertem renovável
        print(f'Mapas da rede por mês e nas horas escolhidas (SIN{", " + ", ".join(est_m) if est_m else ""})...')
        mens = mapas_mensais_rede(res, saida, geo, pos, nome_barra, uf_barra, ren, hid, circ, e20, a.ano, est_m,
                                  periodos_do_caso(res, a.horas), SB, subs_m)
        print(f'  {len(mens)} mapas em {os.path.join(saida, "por_mes")} e {os.path.join(saida, "por_periodo")}')
    print(f'Pronto: {len(feitos)} arquivos em {saida}')
    for x in feitos:
        print('  ' + x)


if __name__ == '__main__':
    main()
