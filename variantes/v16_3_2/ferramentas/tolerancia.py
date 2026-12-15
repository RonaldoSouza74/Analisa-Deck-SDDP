"""Quanto vertimento é gargalo só por uma diferença pequena de preço (PDE 2036, ano 2036).
Mesmas regras da etapa 14: CMO de referência do SIN (carga, sem áreas isoladas), CMO da barra de cada usina.
Para cada MWh vertido: diferença = referência - CMO da barra. Grava a distribuição por faixa, estado e fonte, e
separa pelo CMO do SIN (até 20 $/MWh = iria para excesso; acima = iria para restrição operativa)."""
import collections
import csv
import os
import sys
import time
import types

import numpy as np

PK = r"C:\Estudo Curtailment\agregacao_uf_v16_3_2\agregacao_uf"
CASO = r"C:\Estudo Curtailment\PDE_2036_Ano_2036"
OUT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PK)
os.chdir(PK)
from _base import pasta_base                                           # noqa: E402
from agrega_saidas_uf import mes_ano                                   # noqa: E402
from gargalo_cmo import abrir, bloco, mapear_usinas, cmo_referencia    # noqa: E402

FAIXAS = [(-1e9, 1), (1, 2), (2, 3), (3, 5), (5, 10), (10, 50), (50, 1e9)]
ROT = ['< 1', '1 a 2', '2 a 3', '3 a 5', '5 a 10', '10 a 50', '> 50']
a = types.SimpleNamespace(caso=CASO, ano=2036, tabelas=pasta_base())
cmg = abrir(CASO, 'cmgbus')
dem = abrir(CASO, 'demxba')
fontes = {'ren': abrir(CASO, 'vergnd'), 'hid': abrir(CASO, 'envetu', obrigatorio=False)}
M = mapear_usinas(a, fontes, cmg)
ca = M['ca_cols']
col_d = {n: i for i, n in enumerate(dem['nomes'])}
dcols = np.array([col_d.get(cmg['nomes'][j], -1) for j in ca])
fator_d = 1000.0 if dem['unidade'].upper().startswith('GWH') else 1.0
est = [e for e in range(cmg['n_estagios']) if mes_ano(cmg, e)[1] == 2036]
n_cen = cmg['n_cen']
ACC = collections.defaultdict(float)     # (fonte, uf, faixa, cmo_alto) -> MWh
t0 = time.time()
for e in est:
    m = mes_ano(cmg, e)[0]
    for c in range(n_cen):
        P = bloco(cmg, e, c)
        D = np.clip(bloco(dem, e, c)[:, np.clip(dcols, 0, None)] * fator_d, 0, None)
        D[:, dcols < 0] = 0
        ref = cmo_referencia(P[:, ca], D, np.arange(len(ca)), 'demanda_sem_isoladas', 10)
        alto = ref > 20
        for f_, h in fontes.items():
            us = M['usinas'][f_]
            cc = np.array([x[1] for x in us])
            V = bloco(h, e, c)[:, M['cols_fonte'].get(f_, np.arange(len(us)))] * 1000.0
            gap = np.where(cc >= 0, ref[:, None] - P[:, np.clip(cc, 0, None)], -1e9)
            ufs = np.array([x[2] for x in us])
            for k, (lo, hi) in enumerate(FAIXAS):
                msk = (gap >= lo) & (gap < hi) & (V > 0)
                if not msk.any():
                    continue
                for al in (False, True):
                    mm = msk & (alto[:, None] == al)
                    vu = (V * mm).sum(axis=0)
                    for u in np.unique(ufs[vu > 0]):
                        ACC[(f_, u, k, al)] += vu[ufs == u].sum()
    print(f'mês {m} ok - {time.time() - t0:.0f} s', flush=True)
k_ = 1 / n_cen / 1000
with open(os.path.join(OUT, 'tolerancia_faixas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['fonte', 'uf', 'faixa_diferenca_$MWh', 'cmo_sin_acima_de_20', 'GWh'])
    for (f_, u, k, al), v in sorted(ACC.items()):
        w.writerow([f_, u, ROT[k], 'sim' if al else 'não', round(v * k_, 3)])
for f_ in fontes:
    tot = sum(v for (ff, *_), v in ACC.items() if ff == f_) * k_
    print(f'\n{f_}: total {tot:,.0f} GWh')
    for k in range(len(FAIXAS)):
        v = sum(v for (ff, u, kk, al), v in ACC.items() if ff == f_ and kk == k) * k_
        print(f'  diferença {ROT[k]:>8} $/MWh: {v:10,.0f} GWh ({100 * v / tot:5.1f}%)')
