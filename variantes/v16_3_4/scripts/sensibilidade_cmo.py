"""Sensibilidade do CMO de referência: mediana das barras x média ponderada pela demanda.

Não altera a etapa 6 (gargalo_cmo.py); grava em resultados_uf_v16_3_4\\sensibilidade_cmo.

(1) REFERÊNCIA DO SIN NA CLASSIFICAÇÃO RESTRIÇÃO ELÉTRICA x RESTRIÇÃO ENERGÉTICA. A etapa 6 compara o CMO da barra de cada
    usina que verteu com o CMO do SIN = MEDIANA do CMO de todas as barras CA. Aqui a mesma
    classificação é refeita com uma segunda referência:
      CMO do SIN ponderado pela demanda = soma(CMO da barra x carga da barra) / soma(carga),
      sobre as barras CA com carga positiva (demxba do SDDP), hora a hora e cenário a cenário
    (o "preço onde está o consumo"). Restrição elétrica = CMO da barra da usina < referência - tolerância.
    Sai, por estado e para o Brasil, o vertimento por restrição elétrica com cada referência e quanto muda.

(2) PONDERAÇÃO NO TEMPO. Para cada estado e para o SIN, o CMO médio por hora do dia (e no ano) de
    três formas:
      simples                 média de todas as horas (dias x cenários);
      ponderado pela demanda  soma(CMO x carga do estado) / soma(carga do estado): o preço médio da
                              energia consumida (custo médio para quem compra);
      ponderado pelo vertimento  soma(CMO x MW vertido no estado) / soma(MW vertido): o preço nos
                              momentos em que o estado jogou energia fora (o mesmo da etapa 6).
    CMO do estado = mediana das barras CA do estado (como nas etapas 6 e 9 até a v15).

Uso:
  python sensibilidade_cmo.py "<pasta do caso>" [--ano 2030] [--tolerancia 3]
  python sensibilidade_cmo.py "<pasta do caso>" --so-graficos    (só refaz os gráficos a partir dos CSVs)
Precisa: cmgbus, demxba, vergnd (e, se houver, envetu) .hdr/.bin na pasta do caso e as tabelas
barras_uf.csv, usinas_renovaveis_uf.csv e conexoes_usinas_uf.csv (mesmas da etapa 6).
"""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import TOL_GARGALO, pasta_base                                                    # noqa: E402
from agrega_saidas_uf import mes_ano                                            # noqa: E402
from gargalo_cmo import abrir, bloco, mapear_usinas                              # noqa: E402
from graficos_uf import ORDEM_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np    # noqa: E402

COR_MED, COR_DEM, COR_VERT, COR_SIMPLES = '#2a78d6', '#eb6834', '#e34948', '#8a8984'
NOMES_F = {'ren': 'renovavel', 'hid': 'hidro_turbinavel'}


def r1(x, n=1):
    return '' if x is None or x != x else round(float(x), n)


def main():
    p = argparse.ArgumentParser(description='Sensibilidade: CMO do SIN pela mediana x ponderado pela demanda.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tolerancia', type=float, default=TOL_GARGALO)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    p.add_argument('--so-graficos', action='store_true',
                   help='só refaz os gráficos a partir dos CSVs já gravados (não lê os .bin)')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_4', 'sensibilidade_cmo')
    os.makedirs(saida, exist_ok=True)
    tol = a.tolerancia
    if a.so_graficos:
        graficos(saida, tol)
        return

    print('Abrindo as saídas do SDDP...')
    cmg = abrir(a.caso, 'cmgbus')
    dem = abrir(a.caso, 'demxba')
    fontes = {'ren': abrir(a.caso, 'vergnd'), 'hid': abrir(a.caso, 'envetu', obrigatorio=False)}
    for h in [dem, fontes['ren'], fontes['hid']]:
        if h is not None and h['horas'] != cmg['horas']:
            sys.exit(f'ERRO: {h["nome"]} tem horas diferentes do cmgbus (rodadas diferentes?)')
    for h in [fontes['ren'], fontes['hid']]:
        if h is not None and h['n_cen'] != cmg['n_cen']:
            sys.exit(f'ERRO: {h["nome"]} tem cenários diferentes do cmgbus')
    estagios = [e for e in range(cmg['n_estagios']) if mes_ano(cmg, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = cmg['n_cen']
    fator_d = 1000.0 if dem['unidade'].upper().startswith('GWH') else 1.0
    # coluna do demxba de cada barra do cmgbus (pelo nome)
    col_d = {n: i for i, n in enumerate(dem['nomes'])}
    mesma_ordem = list(dem['nomes']) == list(cmg['nomes'])

    M = mapear_usinas(a, fontes, cmg)
    ca_cols, cols_por_uf, usinas, cols_fonte = M['ca_cols'], M['cols_por_uf'], M['usinas'], M['cols_fonte']
    ufs = [u for u in ORDEM_UF if cols_por_uf.get(u) is not None and len(cols_por_uf[u])]
    iu = {u: i for i, u in enumerate(ufs)}
    if mesma_ordem:
        dcols = ca_cols
    else:
        dcols = np.array([col_d.get(cmg['nomes'][j], -1) for j in ca_cols])
        if (dcols < 0).any():
            print(f'  AVISO: {(dcols < 0).sum()} barras do cmgbus sem carga no demxba (carga zero)')
    uf_de_ca = np.full(len(ca_cols), -1)
    pos_ca = {j: k for k, j in enumerate(ca_cols)}
    for u in ufs:
        for j in cols_por_uf[u]:
            if j in pos_ca:
                uf_de_ca[pos_ca[j]] = iu[u]
    IND = np.zeros((len(ca_cols), len(ufs)))                    # barra CA -> estado
    ok = uf_de_ca >= 0
    IND[np.nonzero(ok)[0], uf_de_ca[ok]] = 1
    ind_us, col_us = {}, {}
    for f_ in usinas:
        Mi = np.zeros((len(usinas[f_]), len(ufs)))
        for k, x in enumerate(usinas[f_]):
            if x[2] in iu:
                Mi[k, iu[x[2]]] = 1
        ind_us[f_] = Mi
        col_us[f_] = np.array([x[1] for x in usinas[f_]])
    print(f'Ano {a.ano}: estágios {estagios[0] + 1} a {estagios[-1] + 1}, {n_cen} cenários, '
          f'{len(ca_cols)} barras CA, tolerância {tol} $/MWh')

    # --- acumuladores ------------------------------------------------------------------
    nU = len(ufs)
    # classificação: [fonte][estado, tipo] em MWh; tipo 0 = total, 1 = gargalo pela mediana,
    # 2 = gargalo pela ponderada, 3 = nas duas, 4 = só na mediana, 5 = só na ponderada
    cls = {f_: np.zeros((nU, 6)) for f_ in usinas}
    cls_h = {f_: np.zeros((3, nU, 24)) for f_ in usinas}        # total, gargalo mediana, gargalo ponderada
    cls_m = {f_: np.zeros((3, nU, 12)) for f_ in usinas}
    # ponderações no tempo: somas por hora do dia; índice nU = SIN
    s_cmo = np.zeros((nU + 1, 24))
    n_h = np.zeros(24)
    s_cd, s_d = np.zeros((nU + 1, 24)), np.zeros((nU + 1, 24))
    s_cv, s_v = np.zeros((nU + 1, 24)), np.zeros((nU + 1, 24))
    s_rv = np.zeros((nU + 1, 24))                               # CMO do SIN x MW vertido do estado
    s_ref_dem = np.zeros(24)                                     # SIN ponderado pela demanda (média simples)
    ref_med_all, ref_dem_all, hd_all = [], [], []
    t0 = time.time()
    for e in estagios:
        m = mes_ano(cmg, e)[0] - 1
        for c in range(n_cen):
            P = bloco(cmg, e, c)
            Pca = P[:, ca_cols]
            D = np.clip(bloco(dem, e, c)[:, np.clip(dcols, 0, None)] * fator_d, 0, None)
            if not mesma_ordem:
                D[:, dcols < 0] = 0
            nh = P.shape[0]
            hd = np.arange(nh) % 24
            Hd = np.zeros((24, nh))
            Hd[hd, np.arange(nh)] = 1
            ref_med = np.median(Pca, axis=1)
            dt = D.sum(axis=1)
            ref_dem = np.where(dt > 0, (Pca * D).sum(axis=1) / np.where(dt > 0, dt, 1), ref_med)
            ref_med_all.append(ref_med.astype(np.float32))
            ref_dem_all.append(ref_dem.astype(np.float32))
            hd_all.append(hd.astype(np.int8))
            cmo_uf = np.column_stack([np.median(P[:, cols_por_uf[u]], axis=1) for u in ufs] + [ref_med])
            dem_uf = np.column_stack([D @ IND, dt])
            s_cmo += (Hd @ cmo_uf).T
            n_h += Hd.sum(axis=1)
            s_cd += (Hd @ (cmo_uf * dem_uf)).T
            s_d += (Hd @ dem_uf).T
            s_ref_dem += Hd @ ref_dem
            vert_uf = np.zeros((nh, nU))
            for f_, h in fontes.items():
                if h is None:
                    continue
                V = bloco(h, e, c)
                if f_ in cols_fonte:
                    V = V[:, cols_fonte[f_]]
                V = V * 1000.0
                cc = col_us[f_]
                Pp = P[:, np.clip(cc, 0, None)]
                sem_barra = cc < 0                                     # sem barra: excesso nas duas (como na etapa 6)
                g_med = (Pp < ref_med[:, None] - tol) & ~sem_barra
                g_dem = (Pp < ref_dem[:, None] - tol) & ~sem_barra
                Iu = ind_us[f_]
                for k, X in enumerate((V, V * g_med, V * g_dem, V * (g_med & g_dem), V * (g_med & ~g_dem),
                                       V * (~g_med & g_dem))):
                    cls[f_][:, k] += X.sum(axis=0) @ Iu
                    if k < 3:
                        Xu = X @ Iu
                        cls_h[f_][k] += (Hd @ Xu).T
                        cls_m[f_][k, :, m] += Xu.sum(axis=0)
                vert_uf += V @ Iu
            vt = np.column_stack([vert_uf, vert_uf.sum(axis=1)])
            s_cv += (Hd @ (cmo_uf * vt)).T
            s_v += (Hd @ vt).T
            s_rv += (Hd @ (ref_med[:, None] * vt)).T
        print(f'  {MESES[m]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- (1) classificação comparada -------------------------------------------------------
    with open(os.path.join(saida, 'classificacao_comparada_uf.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'fonte', 'vertimento_GWh', 'gargalo_ref_mediana_GWh', 'pct_gargalo_ref_mediana',
                    'gargalo_ref_ponderada_demanda_GWh', 'pct_gargalo_ref_ponderada_demanda', 'diferenca_pontos_pct',
                    'gargalo_nas_duas_GWh', 'gargalo_so_pela_mediana_GWh', 'gargalo_so_pela_ponderada_GWh'])
        for f_ in cls:
            X = cls[f_] / n_cen / 1000
            for rot, x in [(u, X[i]) for i, u in enumerate(ufs)] + [('BR', X.sum(axis=0))]:
                if x[0] <= 1e-6:
                    continue
                pm, pd_ = 100 * x[1] / x[0], 100 * x[2] / x[0]
                w.writerow([rot, NOMES_F[f_], r1(x[0], 2), r1(x[1], 2), r1(pm, 1), r1(x[2], 2), r1(pd_, 1),
                            r1(pd_ - pm, 1), r1(x[3], 2), r1(x[4], 2), r1(x[5], 2)])
    with open(os.path.join(saida, 'classificacao_comparada_mensal.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'fonte', 'mes', 'vertimento_GWh', 'pct_gargalo_ref_mediana',
                    'pct_gargalo_ref_ponderada_demanda'])
        for f_ in cls_m:
            X = cls_m[f_] / n_cen / 1000
            for rot, x in [(u, X[:, i]) for i, u in enumerate(ufs)] + [('BR', X.sum(axis=1))]:
                for mm in range(12):
                    if x[0, mm] > 1e-6:
                        w.writerow([rot, NOMES_F[f_], mm + 1, r1(x[0, mm], 2), r1(100 * x[1, mm] / x[0, mm], 1),
                                    r1(100 * x[2, mm] / x[0, mm], 1)])

    # referência: diferença entre as duas, hora a hora
    ref_med_all, ref_dem_all = np.concatenate(ref_med_all), np.concatenate(ref_dem_all)
    hd_all = np.concatenate(hd_all)
    dif = ref_dem_all.astype(np.float64) - ref_med_all
    with open(os.path.join(saida, 'referencia_sin_comparada.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['hora', 'cmo_sin_mediana_medio', 'cmo_sin_ponderado_demanda_medio', 'diferenca_media',
                    'diferenca_p5', 'diferenca_p50', 'diferenca_p95', 'pct_horas_diferenca_maior_que_tolerancia'])
        for h in list(range(24)) + [None]:
            sel = hd_all == h if h is not None else np.ones(len(dif), bool)
            x = dif[sel]
            w.writerow(['ano' if h is None else h + 1, r1(ref_med_all[sel].mean(), 2), r1(ref_dem_all[sel].mean(), 2),
                        r1(x.mean(), 2)] + [r1(v, 2) for v in np.percentile(x, [5, 50, 95])] +
                       [r1(100 * (np.abs(x) > tol).mean(), 2)])

    # --- (2) ponderações no tempo -----------------------------------------------------------------
    rot_all = ufs + ['SIN']
    with np.errstate(invalid='ignore', divide='ignore'):
        simples = s_cmo / n_h
        p_dem = s_cd / s_d
        p_vert = np.where(s_v > 1e-6, s_cv / s_v, np.nan)
        p_rv = np.where(s_v > 1e-6, s_rv / s_v, np.nan)
        ano_rv = np.where(s_v.sum(axis=1) > 1e-6, s_rv.sum(axis=1) / s_v.sum(axis=1), np.nan)
        ano_s = s_cmo.sum(axis=1) / n_h.sum()
        ano_d = s_cd.sum(axis=1) / s_d.sum(axis=1)
        ano_v = np.where(s_v.sum(axis=1) > 1e-6, s_cv.sum(axis=1) / s_v.sum(axis=1), np.nan)
    with open(os.path.join(saida, 'cmo_ponderacoes.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'hora', 'cmo_simples', 'cmo_ponderado_demanda', 'cmo_ponderado_vertimento',
                    'cmo_sin_simples', 'cmo_sin_ponderado_demanda_do_sin', 'cmo_sin_ponderado_vertimento_do_estado'])
        for i, u in enumerate(rot_all):
            for h in list(range(24)) + [None]:
                if h is None:
                    lin = [u, 'ano', r1(ano_s[i], 2), r1(ano_d[i], 2), r1(ano_v[i], 2),
                           r1(ano_s[-1], 2), r1(ano_d[-1], 2), r1(ano_rv[i], 2)]
                else:
                    lin = [u, h + 1, r1(simples[i, h], 2), r1(p_dem[i, h], 2), r1(p_vert[i, h], 2),
                           r1(simples[-1, h], 2), r1(p_dem[-1, h], 2), r1(p_rv[i, h], 2)]
                w.writerow(lin)
    print('(1) classificacao_comparada_uf.csv, classificacao_comparada_mensal.csv, referencia_sin_comparada.csv')
    print('(2) cmo_ponderacoes.csv')

    # --- gráficos -----------------------------------------------------------------------------------
    graficos(saida, tol)
    print(f'Concluído em {time.time() - t0:.0f} s. Resultados em: {saida}')


def _ler(saida, nome):
    arq = os.path.join(saida, nome)
    if not os.path.exists(arq):
        sys.exit(f'ERRO: não achei {arq}. Rode a sensibilidade completa (sem --so-graficos).')
    with open(arq, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _num(x):
    try:
        v = float(x)
        return v if np.isfinite(v) else np.nan
    except (TypeError, ValueError):
        return np.nan


def graficos(saida, tol):
    """Os três gráficos, lidos dos CSVs gravados (também serve para refazê-los sem ler os .bin)."""
    cls = _ler(saida, 'classificacao_comparada_uf.csv')
    ref = _ler(saida, 'referencia_sin_comparada.csv')
    pond = _ler(saida, 'cmo_ponderacoes.csv')
    figura_classificacao(cls, saida, tol)
    figura_referencia(ref, saida, tol)
    figura_ponderacoes(pond, cls, saida)
    print('Gráficos: classificacao_comparada.png, referencia_sin_comparada.png, cmo_ponderacoes_estados.png')


def figura_classificacao(cls, saida, tol):
    fs = [f_ for f_ in NOMES_F.values() if any(r['fonte'] == f_ and _num(r['vertimento_GWh']) > 1e-3 for r in cls)]
    if not fs:
        print('  AVISO: sem vertimento no ano: classificacao_comparada.png não gerado')
        return
    fig, axs = plt.subplots(1, len(fs), figsize=(7.5 * len(fs), 9), squeeze=False)
    for ax, f_ in zip(axs[0], fs):
        rs = [r for r in cls if r['fonte'] == f_ and _num(r['vertimento_GWh']) > 1e-3]
        br = [r for r in rs if r['uf'] == 'BR']
        rs = br + sorted([r for r in rs if r['uf'] != 'BR'], key=lambda r: -_num(r['vertimento_GWh']))
        y = np.arange(len(rs))[::-1]
        pm = np.nan_to_num([_num(r['pct_gargalo_ref_mediana']) for r in rs])
        pdm = np.nan_to_num([_num(r['pct_gargalo_ref_ponderada_demanda']) for r in rs])
        ax.barh(y + 0.2, pm, height=0.38, color=COR_MED, label='referência = mediana das barras do SIN (etapas 6 e 9 até a v15)')
        ax.barh(y - 0.2, pdm, height=0.38, color=COR_DEM, label='referência = CMO do SIN ponderado pela demanda')
        for yy, a_, b_ in zip(y, pm, pdm):
            ax.text(max(a_, b_) + 0.5, yy, f'{a_:.1f} → {b_:.1f}'.replace('.', ','), va='center', fontsize=7,
                    color=TEXTO2)
        ax.set_yticks(y)
        ax.set_yticklabels([f'{r["uf"]} ({_num(r["vertimento_GWh"]):,.0f} GWh)'.replace(',', '.') for r in rs],
                           fontsize=8)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_xlabel('% do vertimento classificado como restrição elétrica')
        ax.set_title(f'Vertimento {f_.replace("_", " ")}: % por restrição elétrica com cada referência', fontsize=10, loc='left')
        ax.legend(loc='lower right', fontsize=8, frameon=False)
        ax.set_xlim(0, max(float(np.max(np.concatenate([pm, pdm]))) * 1.25, 5))
    fig.suptitle(f'Sensibilidade: restrição elétrica = CMO da barra da usina mais de {tol:g} $/MWh abaixo da referência do SIN',
                 fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(saida, 'classificacao_comparada.png'), dpi=120)
    plt.close(fig)


def figura_referencia(ref, saida, tol):
    rs = sorted([r for r in ref if r['hora'] != 'ano'], key=lambda r: int(r['hora']))
    horas = np.array([int(r['hora']) for r in rs])
    g = lambda c: np.array([_num(r[c]) for r in rs])
    fig, axs = plt.subplots(2, 1, figsize=(13, 8.5))
    ax = axs[0]
    ax.plot(horas, g('cmo_sin_mediana_medio'), color=COR_MED, linewidth=2.2, marker='o', markersize=3.5,
            label='mediana das barras (etapas 6 e 9 até a v15)')
    ax.plot(horas, g('cmo_sin_ponderado_demanda_medio'), color=COR_DEM, linewidth=2.2, marker='s', markersize=3.5,
            linestyle='--', label='ponderado pela demanda das barras')
    ax.set_title('CMO do SIN por hora do dia ($/MWh): média de todos os dias e cenários', loc='left', fontsize=10)
    ax.legend(fontsize=8.5, frameon=False)
    ax = axs[1]
    p5, p50, p95, med = g('diferenca_p5'), g('diferenca_p50'), g('diferenca_p95'), g('diferenca_media')
    ax.vlines(horas, p5, p95, color=COR_DEM, linewidth=5, alpha=0.35, label='faixa de 5% a 95% das horas')
    ax.plot(horas, p50, linestyle='none', marker='_', markersize=14, color=TEXTO, label='mediana')
    ax.plot(horas, med, linestyle='none', marker='D', markersize=4, color=TEXTO, markerfacecolor=FUNDO, label='média')
    ax.axhline(0, color=TEXTO2, linewidth=0.8)
    ax2 = ax.twinx()
    ax2.plot(horas, g('pct_horas_diferenca_maior_que_tolerancia'), color=COR_VERT, linewidth=1.5, marker='.',
             label=f'% das horas com diferença maior que {tol:g} $/MWh (eixo da direita)')
    ax2.set_ylim(0, 105)
    ax2.set_ylabel('% das horas')
    ax2.spines['right'].set_visible(True)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=8, frameon=True, facecolor=FUNDO, edgecolor=GRADE, loc='best')
    ax.set_title('Diferença hora a hora: ponderado pela demanda − mediana ($/MWh), todos os dias e cenários',
                 loc='left', fontsize=10)
    for ax in axs:
        ax.set_xticks(horas)
        ax.set_xlim(0.3, 24.7)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_xlabel('hora do dia')
        ax.set_ylabel('$/MWh')
    fig.tight_layout()
    fig.savefig(os.path.join(saida, 'referencia_sin_comparada.png'), dpi=120)
    plt.close(fig)


def figura_ponderacoes(pond, cls, saida):
    """SIN e os estados com vertimento (os 15 de maior vertimento renovável): CMO por hora do dia nas três formas."""
    vert = {r['uf']: _num(r['vertimento_GWh']) for r in cls if r['fonte'] == NOMES_F['ren'] and r['uf'] != 'BR'}
    est = [u for u in sorted(vert, key=lambda u: -vert[u]) if vert[u] > 1e-3][:15]
    lst = ['SIN'] + est
    por = {}
    for r in pond:
        if r['hora'] != 'ano':
            por.setdefault(r['uf'], []).append(r)
    lst = [u for u in lst if u in por]
    nc = 4
    nl = int(np.ceil(len(lst) / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(5.2 * nc, 3.2 * nl + 1.2), squeeze=False)
    axs = axs.ravel()
    for ax, u in zip(axs, lst):
        rs = sorted(por[u], key=lambda r: int(r['hora']))
        horas = [int(r['hora']) for r in rs]
        g = lambda c: [_num(r[c]) for r in rs]
        ax.plot(horas, g('cmo_simples'), color=COR_SIMPLES, linewidth=1.8, marker='o', markersize=2.5)
        ax.plot(horas, g('cmo_ponderado_demanda'), color=COR_DEM, linewidth=1.8, linestyle='--', marker='s',
                markersize=2.5)
        ax.plot(horas, g('cmo_ponderado_vertimento'), color=COR_VERT, linewidth=2.2, marker='D', markersize=3)
        if u != 'SIN':
            ax.plot(horas, g('cmo_sin_ponderado_vertimento_do_estado'), color=TEXTO, linewidth=1.4, linestyle=':',
                    marker='.', markersize=4)
        ax.set_title(u if u != 'SIN' else 'SIN (mediana de todas as barras)', loc='left', fontsize=9.5)
        ax.set_xticks(range(1, 25, 2))
        ax.set_xlim(0.5, 24.5)
        ax.grid(color=GRADE, linewidth=0.5)
        ax.tick_params(labelsize=7.5)
    for ax in axs[len(lst):]:
        ax.set_visible(False)
    from matplotlib.lines import Line2D
    fig.legend(handles=[Line2D([], [], color=COR_SIMPLES, marker='o', markersize=3, label='simples (todas as horas)'),
                        Line2D([], [], color=COR_DEM, linestyle='--', marker='s', markersize=3,
                               label='ponderado pela demanda do estado (preço da energia consumida)'),
                        Line2D([], [], color=COR_VERT, linewidth=2.2, marker='D', markersize=3,
                               label='ponderado pelo vertimento do estado (preço quando verteu)'),
                        Line2D([], [], color=TEXTO, linestyle=':', marker='.', markersize=4,
                               label='SIN nos mesmos momentos (ponderado pelo vertimento do estado)')],
               loc='lower center', ncol=2, fontsize=9, frameon=False)
    fig.suptitle('CMO do estado por hora do dia ($/MWh): três formas de fazer a média (CMO do estado = mediana das '
                 'suas barras)', fontsize=11)
    fig.tight_layout(rect=(0, 0.06, 1, 0.96))
    fig.savefig(os.path.join(saida, 'cmo_ponderacoes_estados.png'), dpi=115)
    plt.close(fig)


if __name__ == '__main__':
    main()
