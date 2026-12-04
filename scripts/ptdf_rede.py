"""PTDF das somas de circuitos: quanto de 1 MW injetado em cada barra CA passa por cada soma.

Fluxo DC sem perdas, montado só com o deck: reatâncias das linhas (dcirc/mcirc), dos trafos (dtrans/mtrans)
e dos capacitores série controláveis (dseriescap/mseriescap, com o Xmax), com a situação de cada elemento
na data (circstatus/transtatus/seriescapstatus). Só a maior ilha CA entra (as outras barras ficam sem PTDF).

PTDF[b, k] = MW a mais na soma k (soma dos coeficientes x fluxo dos circuitos dela) quando a barra b injeta
1 MW e a barra de referência consome esse 1 MW. Só as DIFERENÇAS entre barras importam, então a barra de
referência não muda nada nas contas da etapa 14 (que usam PTDF da barra - PTDF médio do SIN).

Usado pela etapa 14 (classificacao_vertimento.py). Precisa do pacote scipy (python -m pip install scipy,
ou o instalar_scipy.bat do scipy_python_3.XX.zip, sem internet); sem ele, a etapa 14 volta para a regra por estado.
"""
import collections
import datetime
import os

import numpy as np

from limites_uf import situacao, em_operacao, ler

X_MIN = 1e-4          # reatância mínima (% na base 100 MVA) para não dividir por zero


def scipy_disponivel():
    try:
        import scipy.sparse.linalg  # noqa: F401
        return True
    except ImportError:
        return False


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float('nan')


def _inteiro(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return 0


class DeckRede:
    """Lê uma vez os elementos CA do deck (base + modificações); monta a rede de qualquer data."""

    ARQS = {  # tipo: (base, modificação, situação, col X base, col X mod, col Existing base, col Decom. base)
        8: ('dcirc.dat', 'mcirc.dat', 'circstatus_b004m.dat', 9, 10, 6, 7),
        9: ('dtrans.dat', 'mtrans.dat', 'transtatus_b004m.dat', 13, 13, 7, 8),
        'cs': ('dseriescap.dat', 'mseriescap.dat', 'seriescapstatus_b004m.dat', 8, 8, 5, 6),
    }

    def __init__(self, caso):
        self.caso = caso
        self.base, self.mods, self.st_arq = {}, {}, {}
        for tipo, (b, m, st, ix, ixm, iex, ides) in self.ARQS.items():
            el = {}
            for r in ler(os.path.join(caso, b)):
                el[int(r[0])] = (int(r[2]), int(r[3]), _num(r[ix]), _inteiro(r[iex]), _inteiro(r[ides]))
            self.base[tipo] = el
            mods = []
            for r in ler(os.path.join(caso, m)):
                try:
                    d = datetime.date(int(r[2]), int(r[1]), int(r[0]))
                except ValueError:
                    continue
                mods.append((d, int(r[3]), (int(r[5]), int(r[6]), _num(r[ixm]), _inteiro(r[7]), _inteiro(r[8]))))
            self.mods[tipo] = sorted(mods, key=lambda x: x[0])
            self.st_arq[tipo] = os.path.join(caso, st)

    def ramos(self, data):
        """[(tipo, código, de, para, X)] em operação na data."""
        out = []
        for tipo in self.ARQS:
            el = dict(self.base[tipo])
            for d, cod, v in self.mods[tipo]:
                if d <= data:
                    el[cod] = v
            st = situacao(self.st_arq[tipo], data)
            for cod, (de, pa, x, ex, des) in el.items():
                if ex == 0 and des == 0 and de != pa and em_operacao(st, cod):
                    out.append((tipo, cod, de, pa, x))
        return out


def calcular_ptdf(ramos, membros_somas):
    """ramos: [(tipo, código, de, para, X)]; membros_somas: [[(código, tipo, coef), ...] por soma].
    Devolve dict(barras={código: linha}, P=[n_barras, n_somas], ref, n_ilhas, membros_achados=[...])."""
    import scipy.sparse as sp
    import scipy.sparse.linalg as spl

    viz = collections.defaultdict(list)
    for _, _, de, pa, _ in ramos:
        viz[de].append(pa)
        viz[pa].append(de)
    comp = {}
    for s in viz:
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
    nos = sorted(nb for nb, c in comp.items() if c == ilha)
    idx = {nb: i for i, nb in enumerate(nos)}
    n = len(nos)
    dentro = [r for r in ramos if r[2] in idx and r[3] in idx]
    f_ = np.array([idx[r[2]] for r in dentro], dtype=int)
    t_ = np.array([idx[r[3]] for r in dentro], dtype=int)
    x = np.array([r[4] for r in dentro], dtype=float)
    x = np.where(~np.isfinite(x), 1.0, x)
    x = np.where(np.abs(x) < X_MIN, np.where(x < 0, -X_MIN, X_MIN), x)
    b = 1.0 / x
    B = sp.coo_matrix((np.r_[b, b, -b, -b], (np.r_[f_, t_, f_, t_], np.r_[f_, t_, t_, f_])), shape=(n, n)).tocsc()
    ref = max(range(n), key=lambda i: len(viz[nos[i]]))            # barra com mais ramos (só para fixar o ângulo)
    manter = np.array([i for i in range(n) if i != ref])
    lu = spl.splu(B[manter][:, manter].tocsc())
    pos = {}
    for j, r in enumerate(dentro):
        pos.setdefault((r[0], r[1]), []).append(j)
    S = len(membros_somas)
    A = np.zeros((n, S))
    achados = []
    for k, mem in enumerate(membros_somas):
        nk = 0
        for cod, tipo, coef in mem:
            for j in pos.get((tipo, cod), []):
                nk += 1
                A[f_[j], k] += coef * b[j]
                A[t_[j], k] -= coef * b[j]
        achados.append(nk)
    P = np.zeros((n, S))
    if S:
        P[manter] = lu.solve(np.ascontiguousarray(A[manter]))
    return dict(barras=idx, P=P, ref=nos[ref], n_ilhas=len(tam), n_ramos=len(dentro), membros_achados=achados)


class PTDFPorData:
    """Guarda o PTDF de cada configuração da rede: só recalcula quando a rede muda."""

    def __init__(self, caso, membros_somas):
        self.deck = DeckRede(caso)
        self.membros = membros_somas
        self.cache = {}
        self.ultimo = None

    def em(self, data):
        ramos = self.deck.ramos(data)
        chave = hash(tuple(sorted((str(t), c, d, p, round(x, 6)) for t, c, d, p, x in ramos)))
        if chave not in self.cache:
            self.cache[chave] = calcular_ptdf(ramos, self.membros)
        self.ultimo = self.cache[chave]
        return self.ultimo
