"""Sensibilidade do CMO de referência: mediana das barras x média ponderada pela demanda.

Não altera a etapa 6 (gargalo_cmo.py); grava em resultados_uf\\sensibilidade_cmo.

(1) REFERÊNCIA DO SIN NA CLASSIFICAÇÃO GARGALO x EXCESSO. A etapa 6 compara o CMO da barra de cada
    usina que verteu com o CMO do SIN = MEDIANA do CMO de todas as barras CA. Aqui a mesma
    classificação é refeita com uma segunda referência:
      CMO do SIN ponderado pela demanda = soma(CMO da barra x carga da barra) / soma(carga),
      sobre as barras CA com carga positiva (demxba do SDDP), hora a hora e cenário a cenário
    (o "preço onde está o consumo"). Gargalo = CMO da barra da usina < referência - tolerância.
    Sai, por estado e para o Brasil, o vertimento por gargalo com cada referência e quanto muda.

(2) PONDERAÇÃO NO TEMPO. Para cada estado e para o SIN, o CMO médio por hora do dia (e no ano) de
    três formas:
      simples                 média de todas as horas (dias x cenários);
      ponderado pela demanda  soma(CMO x carga do estado) / soma(carga do estado): o preço médio da
                              energia consumida (custo médio para quem compra);
      ponderado pelo vertimento  soma(CMO x MW vertido no estado) / soma(MW vertido): o preço nos
                              momentos em que o estado jogou energia fora (o mesmo da etapa 6).
    CMO do estado = mediana das barras CA do estado (como na etapa 6).

Uso:
  python sensibilidade_cmo.py "<pasta do caso>" [--ano 2030] [--tolerancia 1]
Precisa: cmgbus, demxba, vergnd (e, se houver, envetu) .hdr/.bin na pasta do caso e as tabelas
barras_uf.csv, usinas_renovaveis_uf.csv e conexoes_usinas_uf.csv (mesmas da etapa 6).
"""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base                                                    # noqa: E402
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
    p.add_argument('--tolerancia', type=float, default=1.0)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf', 'sensibilidade_cmo')
    os.makedirs(saida, exist_ok=True)
    tol = a.tolerancia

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
    figura_classificacao(cls, ufs, n_cen, saida, tol)
    figura_referencia(dif, ref_med_all, ref_dem_all, hd_all, saida, n_cen)
    figura_ponderacoes(rot_all, simples, p_dem, p_vert, p_rv, s_v, saida)
    print(f'Concluído em {time.time() - t0:.0f} s. Resultados em: {saida}')


def figura_classificacao(cls, ufs, n_cen, saida, tol):
    fs = list(cls)
    fig, axs = plt.subplots(1, len(fs), figsize=(7.5 * len(fs), 9), squeeze=False)
    for ax, f_ in zip(axs[0], fs):
        X = cls[f_] / n_cen / 1000
        lst = [(u, X[i]) for i, u in enumerate(ufs) if X[i, 0] > 1e-3]
        lst.sort(key=lambda t: -t[1][0])
        lst = [('BR', X.sum(axis=0))] + lst
        y = np.arange(len(lst))[::-1]
        pm = [100 * x[1] / x[0] for _, x in lst]
        pdm = [100 * x[2] / x[0] for _, x in lst]
        ax.barh(y + 0.2, pm, height=0.38, color=COR_MED, label='referência = mediana das barras do SIN (etapa 6)')
        ax.barh(y - 0.2, pdm, height=0.38, color=COR_DEM, label='referência = CMO do SIN ponderado pela demanda')
        for yy, a_, b_ in zip(y, pm, pdm):
            ax.text(max(a_, b_) + 0.5, yy, f'{a_:.1f} → {b_:.1f}', va='center', fontsize=7, color=TEXTO2)
        ax.set_yticks(y)
        ax.set_yticklabels([f'{u} ({x[0]:,.0f} GWh)'.replace(',', '.') for u, x in lst], fontsize=8)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_xlabel('% do vertimento classificado como gargalo')
        ax.set_title(f'Vertimento {NOMES_F[f_].replace("_", " ")}: % por gargalo com cada referência', fontsize=10,
                     loc='left')
        ax.legend(loc='lower right', fontsize=8, frameon=False)
        ax.set_xlim(0, max(max(pm + pdm) * 1.25, 5))
    fig.suptitle(f'Sensibilidade: gargalo = CMO da barra da usina mais de {tol:g} $/MWh abaixo da referência do SIN',
                 fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(saida, 'classificacao_comparada.png'), dpi=120)
    plt.close(fig)


def figura_referencia(dif, ref_med, ref_dem, hd, saida, n_cen):
    fig, axs = plt.subplots(2, 1, figsize=(13, 8.5))
    horas = np.arange(1, 25)
    ax = axs[0]
    ax.plot(horas, [ref_med[hd == h].mean() for h in range(24)], color=COR_MED, linewidth=2.2, marker='o',
            markersize=3.5, label='mediana das barras (etapa 6)')
    ax.plot(horas, [ref_dem[hd == h].mean() for h in range(24)], color=COR_DEM, linewidth=2.2, marker='s',
            markersize=3.5, linestyle='--', label='ponderado pela demanda das barras')
    ax.set_title('CMO do SIN por hora do dia ($/MWh) — média de todos os dias e cenários', loc='left', fontsize=10)
    ax.legend(fontsize=8.5, frameon=False)
    ax = axs[1]
    dados = [dif[hd == h] for h in range(24)]
    ax.boxplot(dados, positions=horas, widths=0.6, whis=(5, 95), showfliers=False, showmeans=True, patch_artist=True,
               manage_ticks=False, boxprops=dict(facecolor=COR_DEM + '55', edgecolor=COR_DEM, linewidth=0.9),
               whiskerprops=dict(color=COR_DEM, linewidth=0.9), capprops=dict(color=COR_DEM, linewidth=0.9),
               medianprops=dict(color=TEXTO, linewidth=1.3),
               meanprops=dict(marker='D', markersize=3, markerfacecolor=TEXTO, markeredgecolor=FUNDO))
    ax.axhline(0, color=TEXTO2, linewidth=0.8)
    ax.set_title(f'Diferença hora a hora: ponderado pela demanda − mediana ($/MWh); caixas = {n_cen} cenários x dias '
                 '(25-75%), bigodes 5-95%, losango = média', loc='left', fontsize=10)
    for ax in axs:
        ax.set_xticks(horas)
        ax.set_xlim(0.3, 24.7)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_xlabel('hora do dia')
        ax.set_ylabel('$/MWh')
    fig.tight_layout()
    fig.savefig(os.path.join(saida, 'referencia_sin_comparada.png'), dpi=120)
    plt.close(fig)


def figura_ponderacoes(rot_all, simples, p_dem, p_vert, p_rv, s_v, saida):
    """SIN e os estados com vertimento (os 15 de maior vertimento): CMO por hora do dia com as três ponderações."""
    vt = s_v.sum(axis=1)
    est = [i for i in np.argsort(-vt[:-1]) if vt[i] > 1e-6][:15]
    lst = [len(rot_all) - 1] + list(est)
    nc = 4
    nl = int(np.ceil(len(lst) / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(5.2 * nc, 3.2 * nl + 1.2), squeeze=False)
    axs = axs.ravel()
    horas = np.arange(1, 25)
    for ax, i in zip(axs, lst):
        ax.plot(horas, simples[i], color=COR_SIMPLES, linewidth=1.8, marker='o', markersize=2.5)
        ax.plot(horas, p_dem[i], color=COR_DEM, linewidth=1.8, linestyle='--', marker='s', markersize=2.5)
        ax.plot(horas, p_vert[i], color=COR_VERT, linewidth=2.2, marker='D', markersize=3)
        if rot_all[i] != 'SIN':
            ax.plot(horas, p_rv[i], color=TEXTO, linewidth=1.4, linestyle=':', marker='.', markersize=4)
        ax.set_title(rot_all[i] if rot_all[i] != 'SIN' else 'SIN (mediana de todas as barras)', loc='left', fontsize=9.5)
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
