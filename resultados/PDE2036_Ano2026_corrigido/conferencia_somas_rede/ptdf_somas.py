"""Teste de viabilidade: PTDF de cada soma de circuitos em cada barra da rede CA (fluxo DC sem perdas).

PTDF_k,i = quanto o valor da soma k (MW) muda quando a barra i injeta 1 MW a mais e a barra de referência
consome esse 1 MW. Só usa o deck: reatâncias de linhas (dcirc/mcirc), trafos (dtrans/mtrans), capacitores
série controláveis (dseriescap, com Xmax) e a situação de cada elemento em 1/1 do ano.

Uso: python ptdf_somas.py <deck> <tabelas> <scripts> <saída> [--ano 2026] [--ref CODIGO_BARRA]
"""
import collections
import csv
import datetime
import os
import sys

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

caso, tabelas, scripts, saida = sys.argv[1:5]
ano = int(sys.argv[sys.argv.index('--ano') + 1]) if '--ano' in sys.argv else 2026
sys.path.insert(0, scripts)
from limites_uf import situacao, em_operacao, ler                       # noqa: E402
from somas_circuitos import ler_somas, ler_membros                       # noqa: E402

data = datetime.date(ano, 1, 1)
os.makedirs(saida, exist_ok=True)


def num(x):
    try:
        return float(x)
    except ValueError:
        return float('nan')


def elementos(base, mod, st_arq, i_x, i_x_mod, i_ex, i_des, i_ex_mod=7, i_des_mod=8):
    el = {}
    for r in ler(os.path.join(caso, base)):
        el[int(r[0])] = dict(nome=r[1].strip(), de=int(r[2]), para=int(r[3]), x=num(r[i_x]),
                             ex=int(r[i_ex] or 0), des=int(r[i_des] or 0))
    for r in sorted(ler(os.path.join(caso, mod)), key=lambda r: (int(r[2]), int(r[1]), int(r[0]))):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) > data:
            continue
        e = el.setdefault(int(r[3]), dict(nome=r[4].strip()))
        e.update(de=int(r[5]), para=int(r[6]), x=num(r[i_x_mod]), ex=int(r[i_ex_mod] or 0), des=int(r[i_des_mod] or 0))
    st = situacao(os.path.join(caso, st_arq), data)
    return {k: e for k, e in el.items() if e['ex'] == 0 and e['des'] == 0 and em_operacao(st, k)}


linhas = elementos('dcirc.dat', 'mcirc.dat', 'circstatus_b004m.dat', 9, 10, 6, 7)
trafos = elementos('dtrans.dat', 'mtrans.dat', 'transtatus_b004m.dat', 13, 13, 7, 8)
capser = elementos('dseriescap.dat', 'mseriescap.dat', 'seriescapstatus_b004m.dat', 8, 8, 5, 6)
ramos = [(8, k, e) for k, e in linhas.items()] + [(9, k, e) for k, e in trafos.items()] + \
        [('cs', k, e) for k, e in capser.items()]
X_MIN = 1e-4
sem_x = [(t, k, e['nome']) for t, k, e in ramos if not np.isfinite(e['x']) or abs(e['x']) < X_MIN]
print(f'Ramos CA em operação em 1/1/{ano}: {len(ramos)} (linhas {len(linhas)}, trafos {len(trafos)}, '
      f'cap. série {len(capser)}); com |X| < {X_MIN}: {len(sem_x)}')

barras = {}
with open(os.path.join(tabelas, 'barras_uf.csv'), encoding='utf-8-sig', newline='') as f:
    for b in csv.DictReader(f):
        if b['rede'] == 'CA':
            barras[int(b['codigo'])] = b

# ---- maior ilha CA
viz = collections.defaultdict(list)
for t, k, e in ramos:
    viz[e['de']].append(e['para'])
    viz[e['para']].append(e['de'])
comp = {}
for s in list(viz):
    if s in comp:
        continue
    comp[s] = s
    pilha = [s]
    while pilha:
        x = pilha.pop()
        for y in viz[x]:
            if y not in comp:
                comp[y] = s
                pilha.append(y)
tam = collections.Counter(comp.values())
ilha = tam.most_common(1)[0][0]
nos = sorted(n for n, c in comp.items() if c == ilha)
idx = {n: i for i, n in enumerate(nos)}
print(f'Maior ilha CA: {len(nos)} barras ({len(tam)} ilhas)')

ref = int(sys.argv[sys.argv.index('--ref') + 1]) if '--ref' in sys.argv else None
if ref is None:   # a barra de 500 kV do SE com mais ramos
    cand = [n for n in nos if barras.get(n, {}).get('uf') == 'SP' and barras[n].get('tensao_kv') in ('500', '500.0')]
    ref = max(cand, key=lambda n: len(viz[n]))
print('Barra de referência:', ref, barras.get(ref, {}).get('nome'), barras.get(ref, {}).get('uf'))

# ---- matriz B (susceptâncias 1/X, X em % na base 100 MVA: a escala não muda o PTDF)
dentro = [(t, k, e) for t, k, e in ramos if e['de'] in idx and e['para'] in idx and e['de'] != e['para']]
f_ = np.array([idx[e['de']] for _, _, e in dentro])
t_ = np.array([idx[e['para']] for _, _, e in dentro])
x = np.array([e['x'] for _, _, e in dentro])
x = np.where(np.abs(x) < X_MIN, np.where(x < 0, -X_MIN, X_MIN), x)
b = 1.0 / x
n = len(nos)
B = sp.coo_matrix((np.r_[b, b, -b, -b], (np.r_[f_, t_, f_, t_], np.r_[f_, t_, t_, f_])), shape=(n, n)).tocsc()
manter = np.array([i for i in range(n) if i != idx[ref]])
Br = B[manter][:, manter].tocsc()
lu = spl.splu(Br)
pos_ramo = {(t if t != 'cs' else 'cs', k): j for j, (t, k, _) in enumerate(dentro)}

# ---- PTDF de cada soma: P_k = B^-1 a_k, a_k = soma(coef * b_l * (e_de - e_para))
somas = ler_somas(caso)
membros = ler_membros(caso)
ptdf = {}
for s in somas:
    a = np.zeros(n)
    usados = 0
    for c_, tp, coef in membros.get(s['codigo'], []):
        j = pos_ramo.get((tp, c_))
        if j is None:
            continue
        usados += 1
        a[f_[j]] += coef * b[j]
        a[t_[j]] -= coef * b[j]
    v = np.zeros(n)
    v[manter] = lu.solve(a[manter])
    ptdf[s['nome']] = v
    print(f"  soma {s['codigo']:>3} {s['nome']:<16} membros na ilha: {usados}/{len(membros.get(s['codigo'], []))}")

# ---- teste: PTDF de um ramo calculado pelo método direto (injeção 1 MW numa barra) confere com o adjunto
i_teste = idx[nos[len(nos) // 3]]
e_ = np.zeros(n)
e_[i_teste] = 1.0
th = np.zeros(n)
th[manter] = lu.solve(e_[manter])
fluxo = b * (th[f_] - th[t_])
for s in somas[:3]:
    direto = sum(coef * fluxo[pos_ramo[(tp, c_)]] for c_, tp, coef in membros.get(s['codigo'], [])
                 if (tp, c_) in pos_ramo)
    print(f"  conferência {s['nome']}: direto {direto:.6f}  adjunto {ptdf[s['nome']][i_teste]:.6f}")
# soma das injeções do ramo = 0 => fluxos conservados (lei de Kirchhoff) na injeção de teste
bal = np.bincount(f_, fluxo, n) - np.bincount(t_, fluxo, n)
print('  maior desbalanço de Kirchhoff (fora da injeção e da referência):',
      np.abs(np.delete(bal, [i_teste, idx[ref]])).max())

# ---- PTDF por usina (renováveis sem GD) e resumo por estado
GD = {'GD Solar', 'Outras GD'}
usinas = []
with open(os.path.join(tabelas, 'usinas_renovaveis_uf.csv'), encoding='utf-8-sig', newline='') as fh:
    for u in csv.DictReader(fh):
        if u['tecnologia'] not in GD and u['barra'] and int(u['barra']) in idx:
            usinas.append(u)
nomes = [s['nome'] for s in somas]
with open(os.path.join(saida, 'ptdf_somas_barras.csv'), 'w', encoding='utf-8', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['barra', 'nome', 'uf'] + nomes)
    for nb in nos:
        bb = barras.get(nb, {})
        w.writerow([nb, bb.get('nome', ''), bb.get('uf', '')] + [f'{ptdf[m][idx[nb]]:.4f}' for m in nomes])
por_uf = collections.defaultdict(list)
for u in usinas:
    por_uf[u['uf_barra']].append(idx[int(u['barra'])])
with open(os.path.join(saida, 'ptdf_somas_por_uf.csv'), 'w', encoding='utf-8', newline='') as fh:
    w = csv.writer(fh)
    w.writerow(['uf', 'usinas'] + [f'{m} (mediana)' for m in nomes])
    for uf in sorted(por_uf):
        ii = por_uf[uf]
        w.writerow([uf, len(ii)] + [f'{np.median(ptdf[m][ii]):.3f}' for m in nomes])
print('\nMediana do PTDF nas usinas renováveis (MW na soma por MW injetado na usina, consumido na referência):')
mostrar = ['NNSE->SE', 'RECNE', 'EXPNE', 'NE->SE', 'NE->IMP', 'EXPN CA', 'RSUL CA', 'RSE']
print(f"{'UF':<4}{'usinas':>7}" + ''.join(f'{m:>10}' for m in mostrar))
for uf in sorted(por_uf):
    ii = por_uf[uf]
    print(f'{uf:<4}{len(ii):>7}' + ''.join(f'{np.median(ptdf[m][ii]):>10.3f}' for m in mostrar))

# ---- PTDF de ramos isolados (linhas, código do dcirc): --ramos 5504,5503
if '--ramos' in sys.argv:
    cods = [int(c) for c in sys.argv[sys.argv.index('--ramos') + 1].split(',')]
    print('\nPTDF de linhas isoladas (mediana nas usinas do estado):')
    pr = {}
    for c in cods:
        j = pos_ramo[(8, c)]
        a = np.zeros(n)
        a[f_[j]] += b[j]
        a[t_[j]] -= b[j]
        v = np.zeros(n)
        v[manter] = lu.solve(a[manter])
        pr[c] = v
    print(f"{'UF':<4}" + ''.join(f'{linhas[c]["nome"][:24]:>26}' for c in cods) + f"{'NE->SE':>10}{'NE->SE+5504':>13}")
    for uf in ['BA', 'PI', 'RN', 'CE', 'PB', 'PE', 'AL', 'SE']:
        ii = por_uf[uf]
        ne = ptdf['NE->SE'][ii]
        print(f'{uf:<4}' + ''.join(f'{np.median(pr[c][ii]):>26.3f}' for c in cods) +
              f'{np.median(ne):>10.3f}{np.median(ne + pr[cods[0]][ii]):>13.3f}')
    print('\nCom a linha 5504 incluída (coeficiente do deck antigo: +1, e -1 na RECNE):')
    print(f"{'UF':<4}" + ''.join(f'{m:>12}{"+5504":>8}' for m in ['NNSE->SE', 'RECNE', 'EXPNE', 'NE->SE']))
    for uf in ['BA', 'PI', 'RN', 'CE', 'PB', 'PE', 'MA', 'TO', 'MG']:
        ii = por_uf[uf]
        p = pr[cods[0]][ii]
        print(f'{uf:<4}' + ''.join(f'{np.median(ptdf[m][ii]):>12.3f}{np.median(ptdf[m][ii] + sg * p):>8.3f}'
                                   for m, sg in [('NNSE->SE', 1), ('RECNE', -1), ('EXPNE', 1), ('NE->SE', 1)]))
