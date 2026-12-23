"""v16_3_2: efeito de cada soma de circuitos no CMO de cada barra (etapas 14 e 20).

No despacho DC do SDDP, a condição de otimalidade em relação aos ângulos dá, para o CMO das barras:
    CMO(barra) = preço do sistema + Σ_s  ν_s · e_s(barra)  + (termos dos circuitos no limite e perdas)
  ν_s     = custo marginal da soma s (cmgsuc do SDDP, em $/MWh; diferente de zero só com a soma no limite);
  e_s     = vetor fixo da rede: e_s = B⁺·A·Y·c_s, com B = A·Y·Aᵀ (matriz de susceptâncias do deck, dcirc/dtrans
            em operação em 1/1 do ano, reatâncias com as modificações de mcirc/mtrans até essa data) e c_s os
            coeficientes dos circuitos da soma (sumcircelements.dat).
Validado contra o cmgbus em 2036 (julho a novembro): ajustando ν livremente, o valor obtido bate com o cmgsuc
(ex.: EXPNE -357,39 x -357,32 $/MWh) e o CMO de 99% das barras é reproduzido a menos de 0,1 a 5 $/MWh.

"Pedaço" da soma s no CMO da usina, na hora h:
    pedaço_s = ν_s(h) · (e_s(barra da usina) - e_s(referência))
  com e_s(referência) = média de e_s ponderada pelos MESMOS pesos do CMO de referência do SIN da hora
  (carga das barras, sem as áreas isoladas). Pedaço negativo = a soma baixou o preço da barra da usina.
Regra: a usina está presa pela soma se pedaço_s <= -tolerância; entre as somas, a de pedaço mais negativo.

Usa scipy (fatoração esparsa) se estiver instalado; senão resolve com numpy (matriz densa: ~1 min e ~3 GB).
"""
import collections
import csv
import datetime
import os
import time

import numpy as np

from gargalo_linhas import circuitos_do_ano

TIPO_MEMBRO = {8: 'linha', 9: 'trafo'}          # 19 = elo CC (não entra na matriz B; avisado)


def _ler(arq):
    if not os.path.exists(arq):
        return
    with open(arq, encoding='latin-1') as f:
        for ln in f:
            if ln.strip() and not ln.startswith(('$', '!')):
                yield [x.strip() for x in ln.rstrip('\n').split(',')]


def _reatancias(caso, ano):
    """{('linha'|'trafo', código): reatância (%)} na data 1/1 do ano (base + modificações até essa data)."""
    data = datetime.date(ano, 1, 1)
    X = {}
    for r in _ler(os.path.join(caso, 'dcirc.dat')):
        X[('linha', int(r[0]))] = float(r[9])
    for r in _ler(os.path.join(caso, 'dtrans.dat')):
        X[('trafo', int(r[0]))] = float(r[13])
    for arq, tipo, ix in (('mcirc.dat', 'linha', 10), ('mtrans.dat', 'trafo', 13)):
        mods = sorted(_ler(os.path.join(caso, arq)) or [], key=lambda r: (int(r[2]), int(r[1]), int(r[0])))
        for r in mods:
            if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data and len(r) > ix and r[ix]:
                X[(tipo, int(r[3]))] = float(r[ix])
    return X


def pesos_referencia(P, D, cols, modo, banda):
    """Pesos (horas x len(cols)), somando 1 por hora, do CMO de referência do SIN (mesma regra de
    gargalo_cmo.cmo_referencia): carga das barras, sem as que se afastam mais de `banda` da mediana."""
    Pc = P[:, cols]
    if modo == 'mediana' or D is None:
        W = np.ones_like(Pc)
    else:
        W = np.clip(D[:, cols] if D.shape[1] == P.shape[1] else D, 0, None).astype(float)
        if modo == 'demanda_sem_isoladas':
            med = np.median(Pc, axis=1)
            W = np.where(np.abs(Pc - med[:, None]) > banda, 0.0, W)
        sem = W.sum(axis=1) <= 0
        W[sem] = 1.0
    return W / W.sum(axis=1, keepdims=True)


class EfeitoSomas:
    """Vetores e_s da rede e o pedaço de cada soma no CMO das usinas."""

    def __init__(self, caso, ano, somas, membros, barras, nomes_cmg, log=print):
        t0 = time.time()
        circ = circuitos_do_ano(caso, ano)
        X = _reatancias(caso, ano)
        ed = []
        for (tipo, nome), c in circ.items():
            if not c.get('opera') or 'de' not in c:
                continue
            x = X.get((tipo, c['codigo']), np.nan)
            if not np.isfinite(x):
                continue
            ed.append((tipo, c['codigo'], c['de'], c['para'], x if abs(x) >= 1e-4 else 1e-4))
        nos = sorted({e[2] for e in ed} | {e[3] for e in ed})
        ino = {b: i for i, b in enumerate(nos)}
        nN, nE = len(nos), len(ed)
        de = np.array([ino[e[2]] for e in ed])
        pa = np.array([ino[e[3]] for e in ed])
        y = np.array([100.0 / e[4] for e in ed])
        iedge = {(e[0], e[1]): k for k, e in enumerate(ed)}
        # partes conexas (union-find) e um nó de terra em cada uma
        pai = np.arange(nN)

        def raiz(i):
            while pai[i] != i:
                pai[i] = pai[pai[i]]
                i = pai[i]
            return i
        for a_, b_ in zip(de, pa):
            ra, rb = raiz(a_), raiz(b_)
            if ra != rb:
                pai[ra] = rb
        lab = np.array([raiz(i) for i in range(nN)])
        terra = np.unique(lab, return_index=True)[1]
        livre = np.setdiff1d(np.arange(nN), terra)
        # lado direito de cada soma: A·Y·c_s
        S = len(somas)
        RHS = np.zeros((nN, S))
        n_cc, n_falta = 0, 0
        for j, s in enumerate(somas):
            for cod, tipo, coef in membros.get(s['codigo'], []):
                t = TIPO_MEMBRO.get(tipo)
                k = iedge.get((t, cod)) if t else None
                if k is None:
                    n_cc += tipo == 19
                    n_falta += tipo != 19
                    continue
                RHS[de[k], j] += coef * y[k]
                RHS[pa[k], j] -= coef * y[k]
        # B reduzida (sem os nós de terra) e solução
        pos = -np.ones(nN, int)
        pos[livre] = np.arange(len(livre))
        ok = (pos[de] >= 0) & (pos[pa] >= 0)
        E = np.zeros((nN, S))
        try:
            import scipy.sparse as sp
            import scipy.sparse.linalg as spl
            r_ = np.r_[pos[de][ok], pos[pa][ok], pos[de][ok], pos[pa][ok]]
            c_ = np.r_[pos[pa][ok], pos[de][ok], pos[de][ok], pos[pa][ok]]
            v_ = np.r_[-y[ok], -y[ok], y[ok], y[ok]]
            d1 = pos[de] >= 0
            d2 = pos[pa] >= 0
            r_ = np.r_[r_, pos[de][d1 & ~ok], pos[pa][d2 & ~ok]]
            c_ = np.r_[c_, pos[de][d1 & ~ok], pos[pa][d2 & ~ok]]
            v_ = np.r_[v_, y[d1 & ~ok], y[d2 & ~ok]]
            Bl = sp.csc_matrix((v_, (r_, c_)), shape=(len(livre), len(livre)))
            E[livre] = spl.splu(Bl).solve(RHS[livre])
            metodo = 'scipy (esparsa)'
        except ImportError:
            Bl = np.zeros((len(livre), len(livre)))
            for a_, b_, yy in zip(pos[de], pos[pa], y):
                if a_ >= 0:
                    Bl[a_, a_] += yy
                if b_ >= 0:
                    Bl[b_, b_] += yy
                if a_ >= 0 and b_ >= 0:
                    Bl[a_, b_] -= yy
                    Bl[b_, a_] -= yy
            E[livre] = np.linalg.solve(Bl, RHS[livre])
            del Bl
            metodo = 'numpy (densa)'
        self.E, self.S, self.somas = E, S, somas
        # barra (nome) -> nó
        cod_nome = {b['nome']: int(b['codigo']) for b in barras if b.get('rede', 'CA') == 'CA'}
        self.no_nome = {n: ino[c] for n, c in cod_nome.items() if c in ino}
        self.no_cmg = np.array([self.no_nome.get(n.strip(), -1) for n in nomes_cmg])
        log(f'  efeito das somas no CMO (v16_3_2): rede {nN} barras, {nE} circuitos, {len(terra)} partes conexas; '
            f'{S} somas; {metodo}; {time.time() - t0:.0f} s'
            + (f'; AVISO: {n_cc} membros elo CC e {n_falta} circuitos fora da rede de {ano} não entram'
               if n_cc or n_falta else ''))

    def nos(self, nomes_barra):
        return np.array([self.no_nome.get((n or '').strip(), -1) for n in nomes_barra])

    def pedacos(self, nu, W, cols_ref, nos_us, ativas=None):
        """nu: horas x S ($/MWh); W: pesos da referência (horas x len(cols_ref)); cols_ref: colunas do cmgbus
        da referência; nos_us: nó de cada usina (-1 = fora da rede).
        Devolve (mínimo, soma do mínimo, dict j -> matriz horas x usinas do pedaço) só das somas ativas."""
        nh, nU = nu.shape[0], len(nos_us)
        tem = nos_us >= 0
        nref = self.no_cmg[cols_ref]
        okr = nref >= 0
        Wr = W[:, okr] / np.maximum(W[:, okr].sum(axis=1, keepdims=True), 1e-12)
        mn = np.zeros((nh, nU))
        arg = np.full((nh, nU), -1)
        out = {}
        js = range(self.S) if ativas is None else ativas
        for j in js:
            if not np.any(nu[:, j]):
                continue
            ej = self.E[:, j]
            eref = Wr @ ej[nref[okr]]                                        # horas
            pj = np.zeros((nh, nU))
            pj[:, tem] = nu[:, j:j + 1] * (ej[nos_us[tem]][None, :] - eref[:, None])
            out[j] = pj
            m = pj < mn
            mn[m] = pj[m]
            arg[m] = j
        return mn, arg, out


def presas_pela_soma(MN, PED, gap, tol):
    """Usinas (horas x usinas) em que uma soma é a MAIOR causa da queda de preço da barra:
      - o preço caiu: gap = CMO de referência do SIN - CMO da barra > tol;
      - o pedaço da soma (MN, o mais negativo) baixou o preço em pelo menos tol;
      - e é maior que o resto da queda, que não vem de nenhuma soma: gap - Σ pedaços negativos das somas
        (o resto é o que os circuitos, a conexão ou as perdas explicam).
    O custo do circuito no limite que prende a usina é comparado depois (escolha_elemento)."""
    soma_neg = np.zeros_like(MN)
    for pj in PED.values():
        soma_neg += np.clip(-pj, 0, None)
    resto = gap - soma_neg
    with np.errstate(invalid='ignore'):
        return (gap > tol) & (MN <= -tol) & (-MN >= resto)

