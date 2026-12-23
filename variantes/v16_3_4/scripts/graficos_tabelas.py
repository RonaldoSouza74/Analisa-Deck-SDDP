"""Gráficos das tabelas (.csv) das etapas que ainda não tinham gráfico. Só lê os CSVs de
<caso>\\resultados_uf_v16_3_4 (nada dos .bin): rode depois das outras etapas. O que não existir é pulado.

Gera em <caso>\\resultados_uf_v16_3_4\\graficos_tabelas:
  usinas_que_mais_vertem.png   as renováveis e as hidrelétricas com mais vertimento, por causa
                               (gargalo_cmo\\vertimento_causa_usina.csv)
  mensal_estados.png           vertimento mês a mês por causa: SIN e cada estado
                               (gargalo_cmo\\vertimento_causa_uf_mensal.csv)
  tecnologia_causa.png         vertimento por tecnologia e causa: SIN e os estados com mais vertimento
                               (gargalo_cmo\\vertimento_causa_uf_tecnologia.csv)
  mapa_calor_cmo.png           CMO médio por mês e hora do dia: SIN e cada estado (gargalo_cmo\\cmo_uf_horario.csv)
  limites_estados.png          capacidade de exportação/importação dos circuitos de divisa de cada estado e
                               capacidade entre pares de estados (limites_uf.csv, limites_pares_uf.csv)
  mensal_tecnologia_SIN.png    geração e vertimento renovável do SIN mês a mês por tecnologia
                               (gergnd_uf_mensal.csv, vergnd_uf_mensal.csv)
  gargalos_por_uf.png          circuitos no limite por estado e % das horas com restrição elétrica em que um circuito
                               do estado estava no limite (gargalo_linhas\\gargalos_por_uf.csv)

Uso:
  python graficos_tabelas.py "<pasta do caso>" [--ano 2030]
"""
import argparse
import collections
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import INCLUIR_GD, TECS_GD  # noqa: E402
from graficos_uf import (ORDEM_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np, ler_horario, hora_do_dia,  # noqa
                         TEC_COR, TEC_NOME, TEC_ORDEM)

COR_G, COR_E = '#e34948', '#c3c2b7'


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


def salvar(fig, saida, nome, feitos):
    fig.savefig(os.path.join(saida, nome), dpi=120)
    plt.close(fig)
    feitos.append(nome)


# ----------------------------------------------------------------------------
def usinas(res, saida, ano, feitos):
    rs = ler(os.path.join(res, 'gargalo_cmo', 'vertimento_causa_usina.csv'))
    if not rs:
        return
    grupos = [('renovavel', 'Renováveis', 25), ('hidro_turbinavel', 'Hidrelétricas (vertimento turbinável)', 20)]
    grupos = [g for g in grupos if any(r['fonte'] == g[0] for r in rs)]
    fig, axs = plt.subplots(1, len(grupos), figsize=(8 * len(grupos), 9.5), squeeze=False)
    for ax, (f_, rot, top) in zip(axs[0], grupos):
        lst = sorted([r for r in rs if r['fonte'] == f_],
                     key=lambda r: -(n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh'])))[:top][::-1]
        tot_f = sum(n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh']) for r in rs if r['fonte'] == f_)
        y = np.arange(len(lst))
        g = np.array([n(r['gargalo_GWh']) for r in lst])
        x = np.array([n(r['excesso_sistema_GWh']) for r in lst])
        ax.barh(y, g, color=COR_G, height=0.72, label='por restrição elétrica')
        ax.barh(y, x, left=g, color=COR_E, height=0.72, label='por restrição energética')
        for i in range(len(lst)):
            v_ = g[i] + x[i]
            ax.text(v_, i, f'  {br(v_, 0 if v_ >= 10 else 1)}  ({br(100 * v_ / max(tot_f, 1e-9), 1)}%)',
                    va='center', fontsize=7.5, color=TEXTO2)
        ax.set_yticks(y, [f'{r["usina"]} ({r["uf"]}' + (f', {r["tecnologia"]})' if f_ == 'renovavel' else ')')
                          for r in lst], fontsize=7.5)
        ax.set_xlim(0, max((g + x).max() * 1.3, 1) if len(lst) else 1)
        ax.set_xlabel('GWh no ano (média dos cenários); % = parte do vertimento total da fonte')
        ax.set_title(f'{rot}: as {len(lst)} com mais vertimento (total da fonte {br(tot_f)} GWh)', loc='left',
                     fontsize=10)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.legend(loc='lower right', fontsize=8.5, frameon=False)
    fig.suptitle(f'Usinas que mais vertem, {ano} (causa pela etapa 6: restrição elétrica pelo CMO x energética, aqui com a operativa)', x=0.01,
                 ha='left', fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    salvar(fig, saida, 'usinas_que_mais_vertem.png', feitos)


def mensal_estados(res, saida, ano, feitos):
    rs = ler(os.path.join(res, 'gargalo_cmo', 'vertimento_causa_uf_mensal.csv'))
    if not rs:
        return
    G = collections.defaultdict(lambda: np.zeros((2, 12)))
    for r in rs:
        m = int(r['mes']) - 1
        for uf in (r['uf'], 'SIN'):                       # o SIN é a soma de todos os estados
            G[uf][0, m] += n(r['gargalo_GWh'])
            G[uf][1, m] += n(r['excesso_sistema_GWh'])
    lst = ['SIN'] + sorted([u for u in ORDEM_UF if u in G and G[u].sum() >= 1], key=lambda u: -G[u].sum())
    nc = 4
    nl = int(np.ceil(len(lst) / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(18, 2.9 * nl + 1.2), squeeze=False)
    axs = axs.ravel()
    xs = np.arange(1, 13)
    for ax, u in zip(axs, lst):
        g, x = G[u]
        ax.bar(xs, g, color=COR_G, width=0.75)
        ax.bar(xs, x, bottom=g, color=COR_E, width=0.75)
        t = g.sum() + x.sum()
        ax.set_title(f'{u if u != "SIN" else "SIN completo"}: {br(t)} GWh, {br(100 * g.sum() / max(t, 1e-9))}% por '
                     'restrição elétrica', loc='left', fontsize=9.5, fontweight='bold' if u == 'SIN' else 'normal')
        ax.set_xticks(xs, [MESES[i][0].upper() for i in range(12)], fontsize=7.5)
        ax.grid(axis='y', color=GRADE, linewidth=0.5)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=7.5)
    for ax in axs[len(lst):]:
        ax.set_visible(False)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=COR_G, label='por restrição elétrica'), Patch(color=COR_E, label='por restrição energética')],
               loc='upper right', ncol=2, fontsize=9, frameon=False)
    fig.suptitle(f'Vertimento mês a mês por causa (GWh, renovável + hidrelétrico turbinável), {ano}', x=0.01,
                 ha='left', fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.6 / fig.get_figheight()))
    salvar(fig, saida, 'mensal_estados.png', feitos)


def tecnologia_causa(res, saida, ano, feitos):
    rs = ler(os.path.join(res, 'gargalo_cmo', 'vertimento_causa_uf_tecnologia.csv'))
    if not rs:
        return
    T = collections.defaultdict(lambda: collections.defaultdict(lambda: np.zeros(2)))
    for r in rs:
        tec = r['tecnologia'] if r['fonte'] == 'renovavel' else 'Hidrelétrica'
        for u in (r['uf'], 'SIN'):
            T[u][tec] += [n(r['gargalo_GWh']), n(r['excesso_sistema_GWh'])]
    ordem = [t for t in TEC_ORDEM if INCLUIR_GD or t not in TECS_GD] + ['Hidrelétrica']
    tops = sorted([u for u in ORDEM_UF if u in T], key=lambda u: -sum(v.sum() for v in T[u].values()))[:8]
    lst = ['SIN'] + tops
    fig, axs = plt.subplots(int(np.ceil(len(lst) / 3)), 3, figsize=(18, 3.6 * int(np.ceil(len(lst) / 3)) + 1),
                            squeeze=False)
    axs = axs.ravel()
    for ax, u in zip(axs, lst):
        tecs = [t for t in ordem if T[u].get(t) is not None and T[u][t].sum() > 0]
        y = np.arange(len(tecs))
        g = np.array([T[u][t][0] for t in tecs])
        x = np.array([T[u][t][1] for t in tecs])
        ax.barh(y, g, color=COR_G, height=0.7)
        ax.barh(y, x, left=g, color=COR_E, height=0.7)
        for i in range(len(tecs)):
            ax.text(g[i] + x[i], i, f' {br(g[i] + x[i])}', va='center', fontsize=7.5, color=TEXTO2)
        ax.set_yticks(y, [TEC_NOME.get(t, t) for t in tecs], fontsize=8)
        ax.set_xlim(0, max((g + x).max() * 1.25, 1) if len(tecs) else 1)
        ax.set_title('SIN completo' if u == 'SIN' else u, loc='left', fontsize=10,
                     fontweight='bold' if u == 'SIN' else 'normal')
        ax.grid(axis='x', color=GRADE, linewidth=0.5)
        ax.set_axisbelow(True)
    for ax in axs[len(lst):]:
        ax.set_visible(False)
    from matplotlib.patches import Patch
    fig.legend(handles=[Patch(color=COR_G, label='por restrição elétrica'), Patch(color=COR_E, label='por restrição energética')],
               loc='upper right', ncol=2, fontsize=9, frameon=False)
    fig.suptitle(f'Vertimento por tecnologia e causa (GWh no ano): SIN e os estados com mais vertimento, {ano}',
                 x=0.01, ha='left', fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.6 / fig.get_figheight()))
    salvar(fig, saida, 'tecnologia_causa.png', feitos)


def mapa_cmo(res, saida, ano, feitos):
    arq = os.path.join(res, 'gargalo_cmo', 'cmo_uf_horario.csv')
    if not os.path.exists(arq):
        return
    print('  lendo cmo_uf_horario.csv (pode levar alguns minutos)...')
    d = ler_horario(arq)
    m0 = d['mes_ini'] - 1 + d['estagio'] - 1
    sel = d['ano_ini'] + m0 // 12 == ano
    if not sel.any():
        return
    mes = (m0 % 12)[sel]
    hd = hora_do_dia(d)[sel]
    V = d['valores'][sel]
    cols = ['SIN'] + [u for u in ORDEM_UF if u in d['ufs']]
    meses = sorted(set(mes.tolist()))
    Ms = {}
    for u in cols:
        if u not in d['ufs']:
            continue
        x = V[:, d['ufs'].index(u)]
        M = np.full((len(meses), 24), np.nan)
        for i, m in enumerate(meses):
            mm = mes == m
            M[i] = np.bincount(hd[mm], weights=x[mm], minlength=24) / np.maximum(np.bincount(hd[mm], minlength=24), 1)
        Ms[u] = M
    vmax = np.nanpercentile(np.concatenate([M.ravel() for M in Ms.values()]), 99)
    vmin = min(0, np.nanmin([np.nanmin(M) for M in Ms.values()]))
    lst = [u for u in cols if u in Ms]
    nc = 4
    nl = int(np.ceil(len(lst) / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(18, 2.9 * nl + 1.3), squeeze=False)
    axs = axs.ravel()
    from graficos_uf import _cmap_sequencial
    cmap = _cmap_sequencial('#2a78d6')
    im = None
    for ax, u in zip(axs, lst):
        im = ax.imshow(Ms[u], aspect='auto', cmap=cmap, vmin=vmin, vmax=vmax, interpolation='nearest')
        ax.set_yticks(range(len(meses)), [MESES[m] for m in meses], fontsize=6.5)
        ax.set_xticks(range(0, 24, 2), [str(h) for h in range(1, 25, 2)], fontsize=6.5)
        ax.set_title(f'{"SIN completo" if u == "SIN" else u} · média {br(np.nanmean(Ms[u]))} $/MWh', loc='left',
                     fontsize=9.5, fontweight='bold' if u == 'SIN' else 'normal')
        for sp in ax.spines.values():
            sp.set_visible(False)
    for ax in axs[len(lst):]:
        ax.set_visible(False)
    if im is not None:
        cax = fig.add_axes([0.945, 0.12, 0.01, 0.72])
        cb = fig.colorbar(im, cax=cax)
        cb.set_label('$/MWh')
    fig.suptitle(f'CMO médio por mês (linhas) e hora do dia (colunas), {ano}: SIN (mediana de todas as barras) e cada '
                 'estado (mediana das barras do estado); mesma escala de cor para todos', x=0.01, ha='left',
                 fontsize=12.5, fontweight='bold')
    fig.subplots_adjust(left=0.04, right=0.925, top=1 - 0.75 / fig.get_figheight(), bottom=0.03, hspace=0.45,
                        wspace=0.18)
    salvar(fig, saida, 'mapa_calor_cmo.png', feitos)


def limites(res, saida, ano, feitos):
    rs = ler(os.path.join(res, 'limites_uf.csv'))
    pares = ler(os.path.join(res, 'limites_pares_uf.csv'))
    if not rs:
        return
    rs = sorted([r for r in rs if r['uf'] in ORDEM_UF], key=lambda r: n(r['limite_exportacao_MW']))
    fig, axs = plt.subplots(1, 2, figsize=(18, 9.5), gridspec_kw=dict(width_ratios=[1, 1.15]))
    ax = axs[0]
    y = np.arange(len(rs))
    ca = np.array([n(r['ca_fronteira_MW']) for r in rs]) / 1000
    cce = np.array([n(r['cc_exportacao_MW']) for r in rs]) / 1000
    mon = np.array([n(r['ca_monitorado_MW']) for r in rs]) / 1000
    ax.barh(y + 0.2, ca, height=0.38, color='#2a78d6', label='CA: todos os circuitos de divisa')
    ax.barh(y + 0.2, cce, left=ca, height=0.38, color='#6250d6', label='elos CC (exportação)')
    ax.barh(y - 0.2, mon, height=0.38, color='#9fc3ee', label='CA: só os monitorados pelo SDDP')
    for i, r in enumerate(rs):
        ax.text(ca[i] + cce[i], i + 0.2, f' {br(ca[i] + cce[i], 1)} GW · {r["circuitos_fronteira"]} circ. '
                f'({r["circuitos_sem_limite"]} sem limite)', va='center', fontsize=7, color=TEXTO2)
    ax.set_yticks(y, [r['uf'] for r in rs])
    ax.set_xlabel('GW (soma das capacidades dos circuitos que cruzam a divisa)')
    ax.set_title('Capacidade dos circuitos de divisa de cada estado (rede do SDDP no início do ano)', loc='left',
                 fontsize=10)
    ax.legend(loc='lower right', fontsize=8, frameon=False)
    ax.grid(axis='x', color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax = axs[1]
    if pares:
        ufs = [u for u in ORDEM_UF if any(u in (p['uf_a'], p['uf_b']) for p in pares)]
        M = np.full((len(ufs), len(ufs)), np.nan)
        for p in pares:
            if p['uf_a'] in ufs and p['uf_b'] in ufs:
                v = (n(p['capacidade_CA_MW']) + n(p['capacidade_CC_a_para_b_MW'])) / 1000
                i, j = ufs.index(p['uf_a']), ufs.index(p['uf_b'])
                M[i, j] = M[j, i] = v
        from graficos_uf import _cmap_sequencial
        im = ax.imshow(M, cmap=_cmap_sequencial('#2a78d6'), vmin=0, interpolation='nearest')
        for i in range(len(ufs)):
            for j in range(len(ufs)):
                if np.isfinite(M[i, j]):
                    ax.text(j, i, br(M[i, j], 1 if M[i, j] < 10 else 0), ha='center', va='center', fontsize=5.5,
                            color='white' if M[i, j] > np.nanmax(M) * 0.55 else TEXTO)
        ax.set_xticks(range(len(ufs)), ufs, fontsize=7, rotation=90)
        ax.set_yticks(range(len(ufs)), ufs, fontsize=7)
        fig.colorbar(im, ax=ax, fraction=0.04, pad=0.02).set_label('GW')
        ax.set_title('Capacidade entre pares de estados (GW, CA + elos CC)', loc='left', fontsize=10)
    else:
        ax.axis('off')
    fig.suptitle(f'Limites de exportação e importação pela rede, {ano} (a soma das capacidades não é a capacidade '
                 'real de transferência)', x=0.01, ha='left', fontsize=12.5, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    salvar(fig, saida, 'limites_estados.png', feitos)


def mensal_tecnologia(res, saida, ano, feitos):
    dados = {}
    for v in ('gergnd', 'vergnd'):
        rs = ler(os.path.join(res, f'{v}_uf_mensal.csv'))
        if rs:
            D = collections.defaultdict(lambda: np.zeros(12))
            for r in rs:
                if r.get('cenario') != 'media' or str(r.get('ano')) != str(ano):
                    continue
                tec = r.get('tecnologia', '')
                if v == 'vergnd' and not INCLUIR_GD and tec in TECS_GD:
                    continue                                  # só quando INCLUIR_GD = False (nesta versão é True)
                D[tec][int(r['mes']) - 1] += n(r.get('energia_MWh')) / 1000
            dados[v] = D
    if 'vergnd' not in dados or not dados['vergnd']:
        return
    tecs = [t for t in TEC_ORDEM if any(t in D for D in dados.values())]
    xs = np.arange(1, 13)
    npn = 3 if 'gergnd' in dados else 1
    fig, axs = plt.subplots(npn, 1, figsize=(15, 3.8 * npn + 1), squeeze=False)
    axs = axs[:, 0]
    paineis = ([('gergnd', 'Geração renovável (GWh no mês)')] if 'gergnd' in dados else []) + \
        [('vergnd', 'Vertimento renovável (GWh no mês)')]
    for ax, (v, rot) in zip(axs, paineis):
        base = np.zeros(12)
        for t in tecs:
            y = dados[v].get(t, np.zeros(12))
            if y.sum() <= 0:
                continue
            ax.bar(xs, y, bottom=base, color=TEC_COR.get(t, '#8a8984'), width=0.75, label=TEC_NOME.get(t, t),
                   edgecolor=FUNDO, linewidth=0.5)
            base += y
        for i in range(12):
            if base[i] > 0:
                ax.text(xs[i], base[i], br(base[i]), ha='center', va='bottom', fontsize=7.5, color=TEXTO2)
        ax.set_title(rot, loc='left', fontsize=10)
        ax.legend(loc='upper left', bbox_to_anchor=(1.0, 1.0), fontsize=8, frameon=False)
    if npn == 3:
        ax = axs[2]
        for t in tecs:
            g = dados['gergnd'].get(t, np.zeros(12))
            vv = dados['vergnd'].get(t, np.zeros(12))
            with np.errstate(invalid='ignore', divide='ignore'):
                p = np.where(g + vv > 0, 100 * vv / (g + vv), np.nan)
            if np.nansum(vv) > 0:
                ax.plot(xs, p, color=TEC_COR.get(t, '#8a8984'), linewidth=2, marker='o', markersize=3.5,
                        label=TEC_NOME.get(t, t))
        ax.set_title('% vertido = vertimento ÷ (geração + vertimento), por tecnologia', loc='left', fontsize=10)
        ax.set_ylabel('%')
        ax.legend(loc='upper left', bbox_to_anchor=(1.0, 1.0), fontsize=8, frameon=False)
    for ax in axs:
        ax.set_xticks(xs, MESES)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'SIN completo, {ano}: geração e vertimento renovável mês a mês por tecnologia (média dos cenários)',
                 x=0.01, ha='left', fontsize=12.5, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    salvar(fig, saida, 'mensal_tecnologia_SIN.png', feitos)


def gargalos_uf(res, saida, ano, feitos):
    rs = ler(os.path.join(res, 'gargalo_linhas', 'gargalos_por_uf.csv'))
    if not rs:
        return
    rs = [r for r in rs if n(r['circuitos_monitorados_no_limite']) + n(r['circuitos_nao_monitorados_sobrecarga']) > 0
          or n(r['horas_com_vertimento_por_gargalo']) > 0]
    if not rs:
        return
    rs.sort(key=lambda r: n(r['circuitos_monitorados_no_limite']))
    y = np.arange(len(rs))
    fig, axs = plt.subplots(1, 2, figsize=(15, 0.4 * len(rs) + 2.4))
    ax = axs[0]
    a1 = np.array([n(r['circuitos_monitorados_no_limite']) for r in rs])
    a2 = np.array([n(r['circuitos_nao_monitorados_sobrecarga']) for r in rs])
    ax.barh(y + 0.2, a1, height=0.38, color=COR_G, label='monitorados que chegaram ao limite')
    ax.barh(y - 0.2, a2, height=0.38, color='#eda100', label='não monitorados acima de 100%')
    for i in range(len(rs)):
        ax.text(a1[i], i + 0.2, f' {a1[i]:.0f}', va='center', fontsize=7.5, color=TEXTO2)
        ax.text(a2[i], i - 0.2, f' {a2[i]:.0f}', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [r['uf'] for r in rs])
    ax.set_xlabel('número de circuitos ligados ao estado')
    ax.legend(loc='lower right', fontsize=8, frameon=False)
    ax.set_title('Circuitos do estado no limite', loc='left', fontsize=10)
    ax = axs[1]
    p = np.array([n(r['pct_dessas_horas_com_circuito_da_uf_no_limite']) for r in rs])
    ax.barh(y, p, color='#2a78d6', height=0.7)
    for i, r in enumerate(rs):
        if r['pct_dessas_horas_com_circuito_da_uf_no_limite'] != '':
            ax.text(p[i], i, f' {br(p[i], 1)}% de {br(n(r["horas_com_vertimento_por_gargalo"]))} h', va='center',
                    fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [r['uf'] for r in rs])
    ax.set_xlim(0, 115)
    ax.set_xlabel('% das horas com vertimento por restrição elétrica no estado')
    ax.set_title('Horas com restrição elétrica em que algum circuito do estado estava no limite', loc='left', fontsize=10)
    for ax in axs:
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Restrição elétrica pelo CMO x circuitos no limite, por estado, {ano}', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    salvar(fig, saida, 'gargalos_por_uf.png', feitos)


def main():
    p = argparse.ArgumentParser(description='Gráficos das tabelas (.csv) que ainda não tinham gráfico.')
    p.add_argument('caso', help='pasta do caso SDDP (com resultados_uf_v16_3_4 dentro) ou a própria resultados_uf_v16_3_4')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--saida')
    a = p.parse_args()
    res = a.caso if os.path.basename(os.path.normpath(a.caso)).lower() == 'resultados_uf_v16_3_4' else \
        os.path.join(a.caso, 'resultados_uf_v16_3_4')
    if not os.path.isdir(res):
        sys.exit(f'ERRO: não achei a pasta {res}. Rode antes as outras etapas.')
    saida = a.saida or os.path.join(res, 'graficos_tabelas')
    os.makedirs(saida, exist_ok=True)
    feitos = []
    for f in (usinas, mensal_estados, tecnologia_causa, mapa_cmo, limites, mensal_tecnologia, gargalos_uf):
        try:
            f(res, saida, a.ano, feitos)
        except Exception as e:                                # um gráfico com problema não impede os outros
            print(f'  AVISO: {f.__name__} não gerado ({type(e).__name__}: {e})')
    print(f'{len(feitos)} gráficos em {saida}: {", ".join(feitos)}')


if __name__ == '__main__':
    main()
