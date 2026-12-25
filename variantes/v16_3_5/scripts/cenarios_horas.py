"""Etapa 23 (v16_3_3): vertimento de CADA CENÁRIO e CADA HORA, sem tirar a média.

1) BASE (lê os .bin uma vez; ~1 h para 100 cenários): para cada cenário e hora do ano, o vertimento por classe, estado,
   fonte, tecnologia e elemento responsável (mesma regra das etapas 14 e 20, em classificador.py). Fica em
   cenarios_horas\\base\\mes_MM.npz. Se a rodada parar, é só rodar de novo: continua do mês que faltou.
2) RELATÓRIOS (minutos, a partir da base; refazer só eles: --so-relatorios).

Saídas (em <caso>\\resultados_uf_v16_3_5\\cenarios_horas):
  por_cenario\\cenario_001.png ... um quadro por cenário: 24 horas, 12 meses e mês x hora
  por_hora\\hora_01.png ...        um quadro por hora do dia: os 100 cenários lado a lado
  mapa_cenario_x_hora.png         os 100 cenários x 24 horas numa figura só (média do ano)
  faixa_entre_cenarios.png        por hora do dia: média, faixa de 80% dos cenários (P10-P90), mínimo e máximo
  cenarios_ano.csv                cada cenário: GWh por classe e a hidrelétrica disponível (gerada + turbinável vertida)
  cenario_hora_SIN.csv            cenário x mês x hora do dia, SIN (MW médio por classe); mes = ano: ano inteiro
  cenario_hora_estados.csv        cenário x estado x hora do dia, ano inteiro (MW médio por classe)
  cenario_mes_estados.csv         cenário x estado x mês (GWh por classe)
  elementos_cenarios.csv          cada elemento: em quantos cenários aparece e a faixa de GWh entre eles
  momentos_criticos.csv           os momentos de maior vertimento (mês, dia, hora, cenário), para usar no raio_x
  duracao_eventos.csv             quantas horas seguidas dura o vertimento, por estado
  valor_somas.csv                 cada soma: horas no limite e o custo marginal acumulado no ano
  tolerancia_faixas.csv           vertimento por faixa de diferença entre o CMO do SIN e o da barra
  conferencia.txt                 totais x etapas 14 e 20

Uso: python cenarios_horas.py "<pasta do caso>" --ano 2036 [--so-relatorios] [--refazer] [--minimo 10]
"""
import argparse
import csv
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import TOL_GARGALO, VAR_TOL, tol_gravada, gravar_tol                            # noqa: E402
from graficos_uf import ORDEM_UF, MESES, TEXTO2, GRADE, FUNDO, plt                         # noqa: E402

UFS = list(ORDEM_UF) + ['??']
CLS = ['conexao', 'rede', 'soma', 'excesso', 'operativa', 'dupla']     # v16_3_4: mesma ordem do classificador
NK = len(CLS)
GAR = [0, 1, 2, 5]                                                        # classes de restrição elétrica
FONTES = ['ren', 'hid']
ROT_F = {'ren': 'renovável', 'hid': 'hidrelétrico turbinável'}
FAIXAS = [1, 2, 3, 5, 10, 50]
ROT_FX = ['até 1', '1 a 2', '2 a 3', '3 a 5', '5 a 10', '10 a 50', 'mais de 50']


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def arq_mes(pasta, m):
    return os.path.join(pasta, 'base', f'mes_{m:02d}.npz')


# ----------------------------------------------------------------------------
# 1) base
# ----------------------------------------------------------------------------
def montar_base(caso, ano, pasta, refazer, n_cen=None):
    base = os.path.join(pasta, 'base')
    os.makedirs(base, exist_ok=True)
    # a mesma tolerância das outras etapas: a desta rodada ou, com o .bat próprio, a gravada pela última rodada
    tol = (None if os.environ.get(VAR_TOL) else tol_gravada(os.path.join(caso, 'resultados_uf_v16_3_5'))) or TOL_GARGALO
    print(f'Tolerância para restrição elétrica: {tol:g} $/MWh')
    if tol_gravada(base) != tol:
        refazer = True                    # base de outra tolerância: não serve
    if refazer:
        for m in range(1, 13):
            if os.path.exists(arq_mes(pasta, m)):
                os.remove(arq_mes(pasta, m))
    gravar_tol(base, tol)
    falta = [m for m in range(1, 13) if refazer or not os.path.exists(arq_mes(pasta, m))]
    if not falta:
        print('Base completa (12 meses): indo para os relatórios')
        return
    from classificador import Classificador
    from gargalo_cmo import abrir, bloco
    C = Classificador(caso, ano, tol=tol)
    n_cen = min(n_cen or C.n_cen, C.n_cen)
    gh = abrir(caso, 'gerhid', obrigatorio=False)
    f_us, u_us = C.eh_hid.astype(int), np.where(C.u < 0, len(UFS) - 1, C.u)
    tecs = sorted({x['tec'] for x in C.usinas})
    t_us = np.array([tecs.index(x['tec']) for x in C.usinas])
    nU, nT = len(UFS), len(tecs)
    print(f'Base: meses {", ".join(map(str, falta))}; {n_cen} cenários')
    t0 = time.time()
    for i, m in enumerate(falta):
        if m not in C.estagios:
            continue
        e = C.estagios[m]
        nh = C.cmg['horas'][e + 1] - C.cmg['horas'][e]
        MW = np.zeros((n_cen, nh, 2, nU, NK), np.float32)
        TEC = np.zeros((n_cen, nh, nT, NK), np.float32)
        REF, HG = np.zeros((n_cen, nh), np.float32), np.zeros((n_cen, nh), np.float32)
        CUS = np.zeros((n_cen, nh, C.S), np.float32)
        FX = np.zeros((2, nU, len(ROT_FX), 2))
        EL = []
        for c in range(n_cen):
            r = C.classificar(m, c)
            h, p, v, k = r['h'], r['p'], r['v'], r['cls']
            MW[c] = np.bincount(np.ravel_multi_index((h, f_us[p], u_us[p], k), (nh, 2, nU, NK)), weights=v,
                                minlength=nh * 2 * nU * NK).reshape(nh, 2, nU, NK)
            TEC[c] = np.bincount(np.ravel_multi_index((h, t_us[p], k), (nh, nT, NK)), weights=v,
                                 minlength=nh * nT * NK).reshape(nh, nT, NK)
            REF[c], CUS[c] = r['ref'], r['NU']
            if gh is not None:
                HG[c] = bloco(gh, e, c).sum(axis=1) * 1000.0
            np.add.at(FX, (f_us[p], u_us[p], np.searchsorted(FAIXAS, r['queda'], side='left'),
                           (r['ref'][h] > C.lim_exc).astype(int)), v)
            g = np.nonzero(r['elem'] >= 0)[0]
            if len(g):
                nE = len(C.elems)
                ch = np.ravel_multi_index((h[g], f_us[p[g]], u_us[p[g]], r['elem'][g]), (nh, 2, nU, nE))
                uq, inv = np.unique(ch, return_inverse=True)
                hh, ff, uu, ee = np.unravel_index(uq, (nh, 2, nU, nE))
                EL.append(np.stack([np.full(len(uq), c), hh, ff, uu, ee,
                                    np.bincount(inv, weights=v[g])], axis=1).astype(np.float32))
        tmp = arq_mes(pasta, m)[:-4] + '_tmp.npz'
        np.savez_compressed(tmp, MW=MW, TEC=TEC, REF=REF, HG=HG, CUS=CUS, FX=FX,
                            EL=np.concatenate(EL) if EL else np.zeros((0, 6), np.float32), tecs=np.array(tecs),
                            somas=np.array([s['nome'] for s in C.SC['somas']]),
                            el_nome=np.array([x['nome'] for x in C.elems]),
                            el_tipo=np.array([x['tipo'] for x in C.elems]))
        os.replace(tmp, arq_mes(pasta, m))
        dt = time.time() - t0
        print(f'  {MESES[m - 1]}/{ano} ok - {dt / 60:.0f} min; faltam ~{dt / (i + 1) * (len(falta) - i - 1) / 60:.0f} min',
              flush=True)


# ----------------------------------------------------------------------------
# 2) relatórios
# ----------------------------------------------------------------------------
def gravar(pasta, nome, cab, linhas):
    with open(os.path.join(pasta, nome), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(cab)
        w.writerows(linhas)


def dia_hora(hm):
    return int(hm) // 24 + 1, int(hm) % 24 + 1


def duracoes(x):
    """x: cenários x horas (bool, na ordem do ano) -> duração de cada sequência de horas seguidas."""
    z = np.zeros((x.shape[0], 1), np.int8)
    d = np.diff(np.concatenate([z, x.astype(np.int8), z], axis=1), axis=1)
    return np.nonzero(d == -1)[1] - np.nonzero(d == 1)[1]


def relatorios(caso, ano, pasta, minimo, minimo_sin):
    from classificador import COR_CLS, ROT_CLS, ROT_TIPO
    meses = [m for m in range(1, 13) if os.path.exists(arq_mes(pasta, m))]
    if not meses:
        sys.exit('ERRO: a base não foi montada (rode sem --so-relatorios)')
    res = os.path.dirname(pasta)
    nU = len(UFS)
    HM, GM, HG, HT, FX, CUST, REFs, TOP = {}, {}, 0, 0, 0, 0, {}, {}
    dias, liga, acE, tot_h = {}, [], {}, 0
    serie = []                                              # MW por estado, hora a hora (ren): total e gargalo
    for m in meses:
        z = np.load(arq_mes(pasta, m))
        MW = z['MW']
        nc, nh = MW.shape[:2]
        dias[m] = nh / 24
        tot_h += nh
        HM[m] = MW.reshape(nc, nh // 24, 24, 2, nU, NK).mean(axis=1)                       # cen, hora, fonte, uf, classe
        GM[m] = MW.sum(axis=1) / 1000                                                      # GWh: cen, fonte, uf, classe
        HG = HG + z['HG'].sum(axis=1) / 1000
        FX = FX + z['FX']
        CUST = CUST + np.abs(z['CUS']).sum(axis=1)
        liga.append((np.abs(z['CUS']) > 1e-6).sum(axis=(0, 1)))
        somas = [str(x) for x in z['somas']]
        # elementos por cenário
        E, en, et = z['EL'], z['el_nome'], z['el_tipo']
        if len(E):
            ch = (E[:, 2].astype(int) * len(en) + E[:, 4].astype(int)) * nc + E[:, 0].astype(int)
            s = np.bincount(ch, weights=E[:, 5].astype(float), minlength=2 * len(en) * nc).reshape(2, len(en), nc)
            for f_, i in zip(*np.nonzero(s.sum(axis=2) > 0)):
                k = (int(f_), str(en[i]), str(et[i]))
                acE[k] = acE.get(k, 0) + s[f_, i] / 1000
        # momentos críticos: o maior de cada dia e cenário
        ref = z['REF']
        idx = np.argsort(E[:, 0] * nh + E[:, 1], kind='stable') if len(E) else np.zeros(0, int)
        Es, chE = (E[idx], (E[idx, 0] * nh + E[idx, 1]).astype(int)) if len(E) else (E, np.zeros(0, int))
        for f_ in (0, 1):
            X = MW[:, :, f_]
            for nome, ks in (('total', slice(0, NK)), ('gargalo', GAR)):
                A = X[..., ks].sum(axis=-1)                                                 # cen, hora, uf
                for g in range(-1, nU - 1):
                    a = A.sum(axis=2) if g < 0 else A[:, :, g]
                    D = a.reshape(nc, nh // 24, 24)
                    hi = D.argmax(axis=2)
                    mx = D.max(axis=2).ravel()
                    for q in np.argsort(-mx)[:20]:
                        if mx[q] < minimo:
                            break
                        c, d = divmod(int(q), nh // 24)
                        hm = d * 24 + int(hi[c, d])
                        x = X[c, hm].sum(axis=0) if g < 0 else X[c, hm, g]
                        i0, i1 = np.searchsorted(chE, [c * nh + hm, c * nh + hm + 1])
                        L = Es[i0:i1]
                        L = L[(L[:, 2] == f_) & ((g < 0) | (L[:, 3] == g))]
                        el = ''
                        if len(L):
                            b = np.bincount(L[:, 4].astype(int), weights=L[:, 5])
                            el = f'{en[b.argmax()]} ({ROT_TIPO.get(str(et[b.argmax()]), "")}): {b.max():.0f} MW'
                        TOP.setdefault((f_, nome, g), []).append(
                            (float(mx[q]), m, d + 1, int(hi[c, d]) + 1, c + 1, float(ref[c, hm]), x, el))
        serie.append(np.stack([MW[:, :, 0].sum(axis=3), MW[:, :, 0][..., GAR].sum(axis=3)]))     # (2, cen, hora, uf)
    print(f'  base lida: {len(meses)} meses, {nc} cenários')
    Da = sum(dias.values())
    HA = sum(HM[m] * dias[m] for m in meses) / Da                                          # média do ano
    GA = sum(GM.values())                                                                  # GWh no ano
    cab_c = ['total'] + CLS
    com_tot = (lambda x, c=3: [round(float(x.sum()), c)] + [round(float(v), c) for v in x])
    disp = HG + GA[:, 1].sum(axis=(1, 2))
    linhas = []
    for f_ in (0, 1):
        t = GA[:, f_].sum(axis=(1, 2))
        pos = (-t).argsort().argsort() + 1
        linhas += [[c + 1, FONTES[f_], int(pos[c])] + com_tot(GA[c, f_].sum(axis=0), 1) + [round(float(disp[c]), 0)]
                   for c in range(nc)]
    gravar(pasta, 'cenarios_ano.csv', ['cenario', 'fonte', 'posicao_1_maior'] + [f'{k}_GWh' for k in cab_c] +
           ['hidreletrica_gerada_mais_turbinavel_vertida_GWh'], linhas)
    gravar(pasta, 'cenario_hora_SIN.csv', ['cenario', 'mes', 'hora', 'fonte'] + [f'{k}_MW_medio' for k in cab_c],
           ([c + 1, m, h + 1, FONTES[f_]] + com_tot(X[c, h, f_].sum(axis=0), 1)
            for m, X in [('ano', HA)] + [(m, HM[m]) for m in meses]
            for c in range(nc) for h in range(24) for f_ in (0, 1)))
    gravar(pasta, 'cenario_hora_estados.csv', ['cenario', 'uf', 'hora', 'fonte'] + [f'{k}_MW_medio' for k in cab_c],
           ([c + 1, UFS[u], h + 1, FONTES[f_]] + com_tot(HA[c, h, f_, u], 1)
            for c in range(nc) for u in range(nU) for f_ in (0, 1) for h in range(24) if HA[c, h, f_, u].sum() >= 0.05))
    gravar(pasta, 'cenario_mes_estados.csv', ['cenario', 'uf', 'mes', 'fonte'] + [f'{k}_GWh' for k in cab_c],
           ([c + 1, UFS[u], m, FONTES[f_]] + com_tot(GM[m][c, f_, u], 3)
            for c in range(nc) for u in range(nU) for f_ in (0, 1) for m in meses if GM[m][c, f_, u].sum() >= 0.0005))
    gravar(pasta, 'elementos_cenarios.csv',
           ['fonte', 'elemento', 'tipo', 'cenarios_em_que_aparece', 'media_GWh', 'minimo_GWh', 'P10_GWh', 'mediana_GWh',
            'P90_GWh', 'maximo_GWh', 'cenario_do_maximo'],
           [[FONTES[k[0]], k[1], ROT_TIPO.get(k[2], k[2]), int((v > 0).sum()), round(v.mean(), 3)] +
            [round(float(q), 3) for q in (v.min(), *np.percentile(v, [10, 50, 90]), v.max())] + [int(v.argmax()) + 1]
            for k, v in sorted(acE.items(), key=lambda kv: (kv[0][0], -kv[1].mean())) if v.mean() >= 0.0005])
    linhas = []
    for (f_, nome, g), L in sorted(TOP.items()):
        for i, (mw, m, d, h, c, rf, x, el) in enumerate(sorted(L, key=lambda t: -t[0])[:20]):
            linhas.append([FONTES[f_], nome, 'SIN' if g < 0 else UFS[g], i + 1, m, d, h, c, round(mw, 1), round(rf, 1)] +
                          [round(float(v), 1) for v in x] + [el])
    gravar(pasta, 'momentos_criticos.csv', ['fonte', 'criterio', 'grupo', 'posicao', 'mes', 'dia', 'hora', 'cenario',
                                            'vertimento_MW', 'cmo_sin'] + [f'{k}_MW' for k in CLS] + ['maior_elemento'],
           linhas)
    Z = np.concatenate(serie, axis=2)
    linhas = []
    for i, nome in enumerate(('total', 'gargalo')):
        for g in range(-1, nU - 1):
            lim = minimo_sin if g < 0 else minimo
            a = (Z[i].sum(axis=2) if g < 0 else Z[i, :, :, g]) >= lim
            d = duracoes(a)
            if len(d):
                linhas.append([nome, 'SIN' if g < 0 else UFS[g], lim, round(len(d) / nc, 1), round(float(d.mean()), 1),
                               int(np.median(d)), int(np.percentile(d, 90)), int(d.max()),
                               round(100 * a.mean(), 1)] + [round(100 * float(((d >= lo) & (d <= hi)).mean()), 1)
                                                            for lo, hi in ((1, 2), (3, 4), (5, 8), (9, 12), (13, 10**6))])
    gravar(pasta, 'duracao_eventos.csv',
           ['criterio', 'grupo', 'conta_a_partir_de_MW', 'eventos_por_ano', 'duracao_media_h', 'mediana_h', 'P90_h', 'maxima_h',
            'pct_das_horas_com_vertimento', 'pct_1a2h', 'pct_3a4h', 'pct_5a8h', 'pct_9a12h', 'pct_13h_ou_mais'], linhas)
    L_ = sum(liga)
    gravar(pasta, 'valor_somas.csv', ['soma', 'pct_horas_no_limite', 'custo_medio_quando_no_limite_$/MWh',
                                      'custo_acumulado_no_ano_$/MW', 'minimo_entre_cenarios', 'maximo_entre_cenarios'],
           [[s, round(100 * L_[j] / (nc * tot_h), 2), round(float(CUST[:, j].sum() / max(L_[j], 1)), 1),
             round(float(CUST[:, j].mean()), 0), round(float(CUST[:, j].min()), 0), round(float(CUST[:, j].max()), 0)]
            for j, s in sorted(enumerate(somas), key=lambda t: -CUST[:, t[0]].sum())])
    gravar(pasta, 'tolerancia_faixas.csv', ['fonte', 'grupo', 'diferenca_$/MWh', 'GWh_cmo_sin_ate_20', 'GWh_cmo_sin_acima_20',
                                            'GWh_total', 'pct'],
           [[FONTES[f_], 'SIN' if g < 0 else UFS[g], ROT_FX[k], *[round(v / nc / 1000, 2) for v in (a[k, 0], a[k, 1], a[k].sum())],
             round(100 * a[k].sum() / a.sum(), 2)]
            for f_ in (0, 1) for g in range(-1, nU) for a in [FX[f_].sum(axis=0) if g < 0 else FX[f_, g]] if a.sum() > 0
            for k in range(len(ROT_FX))])
    print('  CSVs gravados')
    conferir(res, pasta, GA, acE, nc, len(meses))
    figuras(pasta, ano, meses, HM, HA, GM, GA, disp, COR_CLS, ROT_CLS)


def conferir(res, pasta, GA, acE, nc, n_meses):
    txt = []
    if n_meses < 12:
        txt.append(f'Base com {n_meses} meses: conferência só com o ano completo')
    else:
        try:
            R = list(csv.DictReader(open(os.path.join(res, 'classificacao_vertimento', 'classificacao_resumo.csv'),
                                         encoding='utf-8-sig')))
            ks = ['gargalo_conexao_GWh', 'gargalo_rede_GWh', 'gargalo_soma_circuitos_GWh', 'excesso_sistema_GWh',
                  'restricao_operativa_GWh', 'gargalo_dupla_GWh']
            for f_ in (0, 1):
                pior = 0
                for r in R:
                    if r['fonte'] == FONTES[f_] and r['tipo'] in ('SIN', 'estado'):
                        a = GA[:, f_].sum(axis=1) if r['tipo'] == 'SIN' else GA[:, f_, UFS.index(r['grupo'])]
                        for k, n in enumerate(ks):
                            d = a[:, k].sum() / nc - float(r[n])
                            pior = max(pior, abs(d))
                            if r['tipo'] == 'SIN':
                                txt.append(f'{FONTES[f_]} SIN {CLS[k]}: base {br(a[:, k].sum() / nc, 1)}; etapa 14 '
                                           f'{br(float(r[n]), 1)} GWh')
                txt.append(f'[{"OK" if pior < 0.5 else "FALHOU"}] {ROT_F[FONTES[f_]]}: maior diferença com a etapa 14 (SIN e '
                           f'estados, todas as classes) = {br(pior, 3)} GWh')
        except OSError as er:
            txt.append(f'NÃO CONFERIDO: {er}')
    with open(os.path.join(pasta, 'conferencia.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(txt) + '\n')
    print('  ' + '\n  '.join(txt))


def _pilha(ax, x, Y, cor, rot, leg=False, larg=0.85):
    base = np.zeros(len(x))
    for k, n in enumerate(CLS):
        ax.bar(x, Y[:, k], bottom=base, width=larg, color=cor[n], label=rot[n] if leg and np.any(Y[:, k]) else None, linewidth=0)
        base += Y[:, k]
    ax.grid(axis='y', color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.yaxis.set_major_formatter(lambda v, _: br(v))


def _mapa(ax, A, ext, vmax, rot):
    im = ax.imshow(A, aspect='auto', cmap='YlOrRd', vmin=0, vmax=max(vmax, 1e-9), extent=ext, interpolation='nearest')
    cb = ax.figure.colorbar(im, ax=ax, pad=0.01, fraction=0.04)
    cb.set_label(rot, fontsize=8)
    cb.ax.yaxis.set_major_formatter(lambda v, _: br(v))
    cb.ax.tick_params(labelsize=8)


def figuras(pasta, ano, meses, HM, HA, GM, GA, disp, cor, rot):
    from _base import OCULTAR_CONEXAO_REN
    if OCULTAR_CONEXAO_REN:              # v16_3_5: a conexão das renováveis não aparece nas figuras (os CSVs têm tudo)
        kc = CLS.index('conexao')
        HM = {m: a.copy() for m, a in HM.items()}
        GM = {m: a.copy() for m, a in GM.items()}
        HA, GA = HA.copy(), GA.copy()
        for a_ in list(HM.values()) + [HA]:
            a_[:, :, 0, :, kc] = 0
        for a_ in list(GM.values()) + [GA]:
            a_[:, 0, :, kc] = 0
    nc = GA.shape[0]
    hs = np.arange(1, 25)
    for p_ in ('por_cenario', 'por_hora'):
        os.makedirs(os.path.join(pasta, p_), exist_ok=True)
    # 100 cenários x 24 horas
    fig, axs = plt.subplots(1, 2, figsize=(16, 10))
    for f_, ax in enumerate(axs):
        A = HA[:, :, f_].sum(axis=(2, 3))
        _mapa(ax, A, (0.5, 24.5, nc + 0.5, 0.5), A.max(), 'MW médio vertido')
        ax.set(xlabel='Hora do dia (1 = 0h às 1h)', ylabel='Cenário', xticks=hs)
        ax.set_yticks(range(10, nc + 1, 10) if nc >= 10 else range(1, nc + 1))
        ax.tick_params(labelsize=8)
        ax.set_title(f'Vertimento {ROT_F[FONTES[f_]]}', loc='left', fontsize=11)
    fig.suptitle(f'SIN, {ano}: vertimento de cada cenário em cada hora do dia (média do ano)', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(os.path.join(pasta, 'mapa_cenario_x_hora.png'), dpi=110)
    plt.close(fig)
    # faixa entre cenários
    fig, axs = plt.subplots(2, 2, figsize=(16, 9))
    MA = np.stack([GM[m] for m in meses], axis=1)                                           # cen, mês, fonte, uf, classe
    for f_ in (0, 1):
        for ax, A, x, xr, un in ((axs[f_, 0], HA[:, :, f_].sum(axis=(2, 3)), hs, [str(h) for h in hs], 'MW médio no ano'),
                                 (axs[f_, 1], MA[:, :, f_].sum(axis=(2, 3)), np.arange(len(meses)),
                                  [MESES[m - 1] for m in meses], 'GWh no mês')):
            p10, p90 = np.percentile(A, [10, 90], axis=0)
            ax.fill_between(x, A.min(axis=0), A.max(axis=0), color='#cfe0f5', label='mínimo a máximo', linewidth=0)
            ax.fill_between(x, p10, p90, color='#7fb0e6', label='80% dos cenários (P10 a P90)', linewidth=0)
            ax.plot(x, A.mean(axis=0), color='#123f7a', linewidth=2, label='média')
            ax.set_xticks(x, xr, fontsize=8)
            ax.set_ylim(0)
            ax.yaxis.set_major_formatter(lambda v, _: br(v))
            ax.grid(axis='y', color=GRADE, linewidth=0.6)
            ax.set_title(f'{ROT_F[FONTES[f_]].capitalize()}: {"por hora do dia" if un[0] == "M" else "por mês"} ({un})',
                         loc='left', fontsize=10.5)
    axs[0, 0].legend(fontsize=9, frameon=False, loc='upper right')
    fig.suptitle(f'SIN, {ano}: quanto o vertimento muda de um cenário para outro', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(pasta, 'faixa_entre_cenarios.png'), dpi=110)
    plt.close(fig)
    # um quadro por cenário (mesma escala nos 100)
    H2, G2 = HA.sum(axis=3), MA.sum(axis=3)                                                # cen,hora,fonte,cls | cen,mês,fonte,cls
    MHm = np.stack([HM[m].sum(axis=(3, 4)) for m in meses], axis=1)                        # cen, mês, hora, fonte
    tot = GA.sum(axis=(2, 3))
    pos = (-tot).argsort(axis=0).argsort(axis=0) + 1
    pd = (-disp).argsort().argsort() + 1
    for c in range(nc):
        fig, axs = plt.subplots(2, 3, figsize=(18, 9), gridspec_kw=dict(width_ratios=[1.15, 1, 1.05]))
        for f_ in (0, 1):
            _pilha(axs[f_, 0], hs, H2[c, :, f_], cor, rot, leg=f_ == 0)
            axs[f_, 0].set_ylim(0, H2[:, :, f_].sum(axis=2).max() * 1.03)
            axs[f_, 0].set_xticks(hs, [str(h) for h in hs], fontsize=7.5)
            axs[f_, 0].set_title(f'{ROT_F[FONTES[f_]].capitalize()}: hora do dia (MW médio no ano)', loc='left', fontsize=10)
            _pilha(axs[f_, 1], np.arange(len(meses)), G2[c, :, f_], cor, rot)
            axs[f_, 1].set_ylim(0, G2[:, :, f_].sum(axis=2).max() * 1.03)
            axs[f_, 1].set_xticks(range(len(meses)), [MESES[m - 1] for m in meses], fontsize=8)
            axs[f_, 1].set_title('Mês a mês (GWh)', loc='left', fontsize=10)
            _mapa(axs[f_, 2], MHm[c, :, :, f_], (0.5, 24.5, len(meses) + 0.5, 0.5), np.percentile(MHm[..., f_], 99.5),
                  'MW médio')
            axs[f_, 2].set_yticks(range(1, len(meses) + 1), [MESES[m - 1] for m in meses], fontsize=8)
            axs[f_, 2].set_xticks(range(1, 25, 2))
            axs[f_, 2].set_title('Mês x hora do dia', loc='left', fontsize=10)
        axs[0, 0].legend(fontsize=8, frameon=False, loc='upper left')
        fig.suptitle(f'Cenário {c + 1} de {nc}, {ano}: {br(tot[c, 0])} GWh renováveis ({pos[c, 0]}º maior) e {br(tot[c, 1])} GWh '
                     f'hidrelétricos turbináveis ({pos[c, 1]}º maior)', x=0.01, ha='left', fontsize=13, fontweight='bold')
        fig.text(0.01, 0.008, f'Mesma escala nos {nc} cenários. Hidrelétrica disponível (gerada + turbinável vertida): '
                 f'{br(disp[c] / 1000)} TWh, {pd[c]}º maior. Hora 1 = 0h às 1h.', fontsize=8.5, color=TEXTO2)
        fig.tight_layout(rect=(0, 0.025, 1, 0.96))
        fig.savefig(os.path.join(pasta, 'por_cenario', f'cenario_{c + 1:03d}.png'), dpi=90)
        plt.close(fig)
    # um quadro por hora do dia
    for h in range(24):
        fig, axs = plt.subplots(2, 1, figsize=(17, 9))
        for f_, ax in enumerate(axs):
            Y = H2[:, h, f_]
            t = Y.sum(axis=1)
            _pilha(ax, np.arange(1, nc + 1), Y, cor, rot, leg=f_ == 0)
            ax.axhline(t.mean(), color='#222222', linewidth=1.2, linestyle='--')
            ax.set_xlim(0, nc + 1)
            ax.set_ylim(0, max(t.max() * 1.1, 1))
            ax.set_title(f'{ROT_F[FONTES[f_]].capitalize()}: média {br(t.mean())} MW (tracejado); menor {br(t.min())} (cenário '
                         f'{t.argmin() + 1}); maior {br(t.max())} (cenário {t.argmax() + 1})', loc='left', fontsize=10.5)
            ax.set_ylabel('MW médio no ano')
        axs[1].set_xlabel('Cenário')
        axs[0].legend(fontsize=8.5, frameon=False, ncol=5, loc='upper right')
        fig.suptitle(f'SIN, {ano}, hora {h + 1} (das {h}h às {h + 1}h): vertimento em cada cenário', x=0.01, ha='left',
                     fontsize=13, fontweight='bold')
        fig.tight_layout(rect=(0, 0, 1, 0.96))
        fig.savefig(os.path.join(pasta, 'por_hora', f'hora_{h + 1:02d}.png'), dpi=90)
        plt.close(fig)
    print(f'  figuras: {nc} cenários, 24 horas, mapa_cenario_x_hora e faixa_entre_cenarios')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--so-relatorios', action='store_true', help='não lê os .bin: só refaz os CSVs e figuras da base')
    p.add_argument('--refazer', action='store_true', help='refaz a base mesmo dos meses já gravados')
    p.add_argument('--minimo', type=float, default=10.0,
                   help='MW a partir dos quais uma hora conta como vertimento nas durações e momentos críticos (padrão 10)')
    p.add_argument('--minimo-sin', type=float, default=500.0, help='o mesmo, para as durações do SIN (padrão 500)')
    p.add_argument('--cenarios', type=int, help='só os primeiros N cenários (teste)')
    p.add_argument('--saida')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    pasta = a.saida or os.path.join(caso, 'resultados_uf_v16_3_5', 'cenarios_horas')
    os.makedirs(pasta, exist_ok=True)
    t0 = time.time()
    if not a.so_relatorios:
        montar_base(caso, a.ano, pasta, a.refazer, a.cenarios)
    print('Relatórios...')
    relatorios(caso, a.ano, pasta, a.minimo, a.minimo_sin)
    print(f'Fim em {(time.time() - t0) / 60:.0f} min. Resultados em {pasta}')


if __name__ == '__main__':
    main()
