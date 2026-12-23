"""v16_3_2: escolha do elemento que prende cada usina numa hora, usada pelas etapas 14 e 20.

O código dos circuitos é o mesmo que a etapa 20 tinha até a v16_3_1 (só foi tirado de dentro do
motivo_restricao.py para a etapa 14 usar a mesma regra):
  linha ou trafo monitorado com fluxo >= 99% do limite e CMO diferente nas duas pontas (> tol); prende a usina
  se o CMO da barra dela é igual (até tol) ao da ponta barata, mesmo subsistema (ou elemento de conexão), ligada
  pela rede à ponta barata (radial: no lado de fora) e, em malha, na mesma ilha de preço; custo = diferença de
  CMO entre as pontas. Conexão saturada da própria usina vem antes de tudo.
Somas: o pedaço da soma no CMO da barra da usina (ptdf_somas.py); presa se o pedaço <= -tol; custo = -pedaço.
Ganha o elemento de maior custo ($/MWh).

Quando nada prende a usina (o "sem elemento" até a v16_3_1), a hora é separada pelo que os preços mostram:
  'perdas': a barra da usina está na ilha de preço principal da hora (ligada ao resto do SIN sem atravessar
            nenhum circuito que separa preços): a diferença para o CMO do SIN vem da variação gradual do preço
            pela rede (perdas), não de um circuito ou soma no limite;
  'sep'   : a barra está numa ilha de preço separada, mas o circuito na borda da ilha (o de maior diferença de
            CMO) não está no limite do deck (sem limite ou abaixo de 99%): separação de preço sem restrição no
            limite no deck (ex.: complexo RALTO, PB, 2036); o elemento recebe o nome desse circuito;
  'sem'   : sem barra na rede (não dá para saber).
"""
import time

import numpy as np

from limites_uf import SEM_LIMITE

CONEXAO = ('cx_linha', 'cx_trafo')


def montar_circuitos(fl, circ, T, col_cmg, nome_cod, uf_cod, sub_cod, isb, ac_pot=None, log=print):
    """Linhas e trafos monitorados com limite: (lista de elementos, CI por tipo)."""
    elems, CI = [], {}
    for tipo, h in fl.items():
        if h is None:
            continue
        info = [circ.get((tipo, n)) for n in h['nomes']]
        lim = np.array([c['limite'] if c and c['opera'] and 0 < c['limite'] < SEM_LIMITE else np.nan for c in info])
        mon = np.array([bool(c and c['mon'] == 1) for c in info])
        usar = np.nonzero(mon & np.isfinite(lim))[0]
        de = [info[k]['de'] for k in usar]
        pa = [info[k]['para'] for k in usar]
        base = len(elems)
        bv, fs = [], []
        for k, d_, p_ in zip(usar, de, pa):
            ufs_ = f'{uf_cod.get(d_, "?")}–{uf_cod.get(p_, "?")}'
            v, fora_sub, n_fora, c_fora, cx = T.radial(tipo, h['nomes'][k])
            bv.append(v)
            fs.append(fora_sub)
            pot = [T.soma_fora(ac, v, fora_sub) for ac in ac_pot] if (v >= 0 and ac_pot) else [0.0, 0.0, 0.0]
            elems.append(dict(nome=h['nomes'][k], tipo=('cx_' + tipo) if cx else tipo, uf_de=uf_cod.get(d_, ''),
                              uf_para=uf_cod.get(p_, ''), radial=v >= 0, n_fora=n_fora, c_fora=c_fora,
                              limite=float(lim[k]), pot=pot,
                              emergencia=circ[(tipo, h['nomes'][k])].get('emergencia', float('nan')),
                              rotulo=f'{"LT" if tipo == "linha" else "TR"} {h["nomes"][k]} ({ufs_})'))
        CI[tipo] = dict(h=h, cols=usar, lim=lim[usar], bv=np.array(bv, int), fs=np.array(fs, bool),
                        cx=np.array([x['tipo'] in CONEXAO for x in elems[base:]], bool),
                        nde=np.array([T.no_cod(d_) for d_ in de], int),
                        npa=np.array([T.no_cod(p_) for p_ in pa], int),
                        cde=np.array([col_cmg.get(nome_cod.get(d_, ''), -1) for d_ in de]),
                        cpa=np.array([col_cmg.get(nome_cod.get(p_, ''), -1) for p_ in pa]),
                        sde=np.array([isb.get(sub_cod.get(d_, '??'), -2) for d_ in de]),
                        spa=np.array([isb.get(sub_cod.get(p_, '??'), -3) for p_ in pa]),
                        base=base)
        n_rad = sum(1 for x in elems[base:] if x['radial'])
        n_cx = sum(1 for x in elems[base:] if x['tipo'] in CONEXAO)
        log(f'  {h["nome"]}: {len(usar)} {tipo}s monitorados com limite ({n_rad} radiais, {n_cx} de conexão)')
    return elems, CI


def circuitos_no_limite(CI, bloco, e, c, P, nh, frac, tol):
    """Circuitos no limite separando preços no estágio/cenário: dict de arrays ordenados por hora e `ini`."""
    H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = [], [], [], [], [], [], [], [], []
    for tipo, ci in CI.items():
        F = np.abs(bloco(ci['h'], e, c)[:, ci['cols']])
        with np.errstate(invalid='ignore'):
            no_lim = F >= frac * ci['lim']
        hh, kk = np.nonzero(no_lim)
        if not len(hh):
            continue
        pde = np.where(ci['cde'][kk] >= 0, P[hh, np.clip(ci['cde'][kk], 0, None)], np.nan)
        ppa = np.where(ci['cpa'][kk] >= 0, P[hh, np.clip(ci['cpa'][kk], 0, None)], np.nan)
        sep = np.abs(pde - ppa) > tol
        hh, kk, pde, ppa = hh[sep], kk[sep], pde[sep], ppa[sep]
        baixo_de = pde <= ppa
        LN_.append(np.where(baixo_de, ci['nde'][kk], ci['npa'][kk]))
        BV_.append(ci['bv'][kk])
        FS_.append(ci['fs'][kk])
        CX_.append(ci['cx'][kk])
        H_.append(hh)
        E_.append(ci['base'] + kk)
        PL_.append(np.where(baixo_de, pde, ppa))
        SL_.append(np.where(baixo_de, ci['sde'][kk], ci['spa'][kk]))
        C_.append(np.abs(pde - ppa))
    if H_:
        H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = (np.concatenate(x) for x in (H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_))
        o = np.argsort(H_, kind='stable')
        H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = (x[o] for x in (H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_))
        ini = np.searchsorted(H_, np.arange(nh + 1))
    else:
        z = np.zeros(0)
        H_, E_, PL_, SL_, C_, LN_, BV_, FS_, CX_ = (z.astype(int), z.astype(int), z, z.astype(int), z, z.astype(int),
                                                    z.astype(int), z.astype(bool), z.astype(bool))
        ini = np.zeros(nh + 1, int)
    return dict(H=H_, E=E_, PL=PL_, SL=SL_, C=C_, LN=LN_, BV=BV_, FS=FS_, CX=CX_, ini=ini)


class MembrosDasSomas:
    """v16_3_3: circuitos que fazem parte de uma soma no limite. Se a soma está no limite e o CMO das duas pontas de um
    circuito dela é diferente, no sentido em que a soma limita, é a soma que separa o preço ali, mesmo com o circuito
    abaixo do próprio limite (ex.: MAD->SE: Jirau e Santo Antônio x coletora do elo CC). Vale para a usina do lado barato,
    com a mesma regra dos circuitos no limite (melhor_circuito); custo = menor entre a diferença de CMO das pontas e o
    custo marginal da soma x coeficiente do circuito."""

    def __init__(self, somas, membros, circ, T, col_cmg, nome_cod, sub_cod, isb):
        cod = {(t, c['codigo']): (n, c) for (t, n), c in circ.items() if c.get('opera') and 'de' in c}
        L = []
        for j, s in enumerate(somas):
            for cd, tipo, coef in membros.get(s['codigo'], []):
                t = {8: 'linha', 9: 'trafo'}.get(tipo)
                n, c = cod.get((t, cd), (None, None))
                if n is None or not coef:
                    continue
                v, fs = T.radial(t, n)[:2]
                L.append((j, coef, T.no_cod(c['de']), T.no_cod(c['para']), col_cmg.get(nome_cod.get(c['de'], ''), -1),
                          col_cmg.get(nome_cod.get(c['para'], ''), -1), isb.get(sub_cod.get(c['de'], '??'), -2),
                          isb.get(sub_cod.get(c['para'], '??'), -3), v, fs))
        L = [x for x in L if x[4] >= 0 and x[5] >= 0]
        A = np.array([x[:9] for x in L], float).reshape(-1, 9)
        self.coef = A[:, 1]
        self.j, self.nde, self.npa, self.cde, self.cpa, self.sde, self.spa, self.bv = A[:, [0, 2, 3, 4, 5, 6, 7, 8]].T.astype(int)
        self.fs = np.array([x[9] for x in L], bool)

    def no_limite(self, NU, P, nh, tol):
        """Mesmo formato de circuitos_no_limite; E = índice da soma. NU: horas x somas ($/MWh, com o sinal do SDDP)."""
        hh, kk = np.nonzero(np.abs(NU[:, self.j]) > 1e-6) if len(self.j) else (np.zeros(0, int),) * 2
        pde, ppa, m = P[hh, self.cde[kk]], P[hh, self.cpa[kk]], NU[hh, self.j[kk]] * self.coef[kk]
        ok = (np.abs(pde - ppa) > tol) & (np.sign(pde - ppa) == np.sign(m))
        hh, kk, pde, ppa, m = hh[ok], kk[ok], pde[ok], ppa[ok], m[ok]
        b = pde <= ppa
        return dict(H=hh, E=self.j[kk], PL=np.where(b, pde, ppa), SL=np.where(b, self.sde[kk], self.spa[kk]),
                    C=np.minimum(np.abs(pde - ppa), np.abs(m)), LN=np.where(b, self.nde[kk], self.npa[kk]), BV=self.bv[kk],
                    FS=self.fs[kk], CX=np.zeros(len(hh), bool), ini=np.searchsorted(hh, np.arange(nh + 1)))


class Ilhas:
    """Ilhas de preço da hora (calculadas uma vez por hora, só quando precisa)."""

    def __init__(self, T, col_no, tol):
        self.T, self.col_no, self.tol = T, col_no, tol
        self.hora, self.IL, self.tempo, self.n = None, None, 0.0, 0

    def de(self, P, hh):
        if self.hora != hh or self.IL is None:
            t = time.time()
            self.IL = self.T.ilhas_de_preco(np.where(self.col_no >= 0, P[hh, np.clip(self.col_no, 0, None)], np.nan),
                                            self.tol)
            self.tempo += time.time() - t
            self.n += 1
            self.hora = hh
        return self.IL


def melhor_circuito(LIM, hh, Pp_q, s_q, g1_q, pn_q, T, P, ilhas, tol, ilha_preco, n_q):
    """Melhor circuito (maior custo) que prende cada usina q na hora hh: (custo, elemento; -1 = nenhum)."""
    best_c = np.full(n_q, -1.0)
    best_e = np.full(n_q, -1)
    a0, a1 = LIM['ini'][hh], LIM['ini'][hh + 1]
    if a1 <= a0:
        return best_c, best_e
    pl, sl, cc_, ee, cx_ = LIM['PL'][a0:a1], LIM['SL'][a0:a1], LIM['C'][a0:a1], LIM['E'][a0:a1], LIM['CX'][a0:a1][None, :]
    Mx = (np.abs(Pp_q[:, None] - pl[None, :]) <= tol) & ((s_q[:, None] == sl[None, :]) | cx_) & g1_q[:, None]
    # a usina tem de estar ligada pela rede à ponta barata (mesma parte conexa); se o elemento é radial, a usina e
    # a ponta barata têm de estar no lado de FORA dele; usina ou ponta sem nó: só o preço (menos conexão)
    if Mx.any():
        Mx &= T.casa(pn_q[:, None], LIM['LN'][a0:a1][None, :], LIM['BV'][a0:a1][None, :], LIM['FS'][a0:a1][None, :], cx_)
    # elemento em malha: a usina tem de estar na mesma ILHA DE PREÇO da ponta barata naquela hora
    malha = (LIM['BV'][a0:a1] < 0)[None, :]
    if ilha_preco and (Mx & malha).any():
        IL = ilhas.de(P, hh)
        pq, ln = pn_q[:, None], LIM['LN'][a0:a1][None, :]
        mesma = IL[pq] == IL[ln]
        Mx &= ~malha | np.where((pq >= 0) & (ln >= 0), mesma, True)
    if Mx.any():
        # a conexão saturada da própria usina vem antes de qualquer outro elemento (mesma regra da etapa 14)
        W = np.where(Mx, cc_[None, :] + np.where(cx_, 1e12, 0.0), -1.0)
        k = W.argmax(axis=1)
        tem = W[np.arange(n_q), k] > best_c
        best_c[tem] = W[np.arange(n_q), k][tem]
        best_e[tem] = ee[k][tem]
    return best_c, best_e


class SemRestricao:
    """Classifica as usinas sem elemento: 'perdas' (ilha de preço principal) ou 'sep' (circuito de borda da ilha,
    sem limite no deck ou abaixo do limite). Devolve, por usina, -1 (perdas), -2 (sem nó) ou o índice da aresta."""

    def __init__(self, T):
        self.T = T
        self.nome_aresta = {i: k for k, i in T.aresta.items()}

    def classificar(self, IL, P_no, pn_q):
        out = np.full(len(pn_q), -2)
        tem = pn_q >= 0
        if not tem.any():
            return out
        lab = IL[:-1]
        principal = np.bincount(lab).argmax()
        out[tem & (IL[np.clip(pn_q, 0, None)] == principal)] = -1
        resto = np.nonzero(tem & (out == -2))[0]
        if not len(resto):
            return out
        eu, ev = self.T.eu, self.T.ev
        dif = np.abs(P_no[eu] - P_no[ev])
        for L in np.unique(IL[pn_q[resto]]):
            borda = np.nonzero((lab[eu] == L) != (lab[ev] == L))[0]
            if len(borda):
                k = borda[np.nanargmax(np.where(np.isfinite(dif[borda]), dif[borda], -1))]
                out[resto[IL[pn_q[resto]] == L]] = k
            else:
                out[resto[IL[pn_q[resto]] == L]] = -1
        return out

    def rotulo(self, k):
        tipo, nome = self.nome_aresta.get(k, ('?', f'aresta {k}'))
        return tipo, nome
