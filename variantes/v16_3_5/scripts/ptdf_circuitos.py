"""v16_3_5: regra do circuito no limite (teste PTDF) para o corte renovável que a regra de preço chamaria de restrição
operativa. Ver REGRA_LIMITE_PTDF em _base.py.

Por que existe: em parte das horas o SDDP corta eólica e solar com o CMO da barra igual ao do SIN e alto, sem nenhuma
restrição do deck (genérica, reserva, falha) ligada às usinas. Medido em 2036 (10 cenários): em 95% do corte "operativa"
das eólicas há um circuito monitorado exatamente no limite a 2 ou 3 barras da usina (ex.: trafo MORRO--BA034/BROTAS-BA230
em 90/90 MW; LT GOURO2-BA230/LARANJ-BA230), que a energia da usina carrega no sentido do limite. É restrição elétrica que
não aparece no preço da barra.

Teste, para cada par hora x usina com classe operativa:
  - circuitos monitorados com limite até ANEIS_PTDF barras da usina, com |fluxo| >= FRAC_LIMITE_PTDF x limite na hora;
  - ptdf = (e_k(barra da usina) - e_k(referência do SIN da hora)) x sinal do fluxo, com e_k = B⁺·A·Y·c_k (rede DC do
    deck, mesma matriz B de ptdf_somas.py) e a referência ponderada pela carga, como o CMO de referência do SIN;
  - o circuito de maior ptdf, se >= PTDF_MIN, prende a usina: restrição elétrica por conexão (circuito de conexão) ou
    por rede; senão o par fica fora da classificação.
"""
import collections
import time

import numpy as np

from ptdf_somas import _reatancias


class PTDFCircuitos:
    def __init__(self, caso, ano, circ, CI, elems, alvo_nos, nome_cod, conexao, aneis, log=print):
        """circ: circuitos_do_ano; CI: circuitos monitorados (escolha_elemento.montar_circuitos); elems: lista de elementos;
        alvo_nos: código da barra de cada usina-alvo (dict índice da usina -> código); conexao: tipos de elemento de
        conexão. Monta, para cada usina, os circuitos monitorados até `aneis` barras e o vetor e_k de cada um."""
        t0 = time.time()
        # circuitos monitorados (os de CI) -> (elemento, tipo, coluna no fluxo, limite, código de/para)
        mon = {}
        for tipo, ci in CI.items():
            nomes = ci['h']['nomes']
            for k, col in enumerate(ci['cols']):
                nome = nomes[col]
                c = circ.get((tipo, nome))
                if c and 'de' in c:
                    mon[(tipo, nome)] = (ci['base'] + k, tipo, int(col), float(ci['lim'][k]), c['de'], c['para'])
        # vizinhança: todos os circuitos em operação
        por_barra = collections.defaultdict(list)
        for (tipo, nome), c in circ.items():
            if c.get('opera') and 'de' in c:
                por_barra[c['de']].append(((tipo, nome), c['para']))
                por_barra[c['para']].append(((tipo, nome), c['de']))
        self.cand = {}                      # usina -> lista (chave do circuito, distância)
        usados = {}
        for p, cod in alvo_nos.items():
            vis, fr, lst, ja = {cod}, [cod], [], set()
            for d in range(1, aneis + 1):
                nfr = []
                for b in fr:
                    for key, outro in por_barra.get(b, []):
                        if key in mon and key not in ja:
                            ja.add(key)
                            lst.append((key, d))
                            usados[key] = True
                        if outro not in vis:
                            vis.add(outro)
                            nfr.append(outro)
                fr = nfr
            if lst:
                self.cand[p] = lst
        # rede DC do deck (igual a ptdf_somas.EfeitoSomas: mesmos nós, na mesma ordem)
        X = _reatancias(caso, ano)
        ed = []
        for (tipo, nome), c in circ.items():
            if not c.get('opera') or 'de' not in c:
                continue
            x = X.get((tipo, c['codigo']), np.nan)
            if np.isfinite(x):
                ed.append(((tipo, nome), c['de'], c['para'], x if abs(x) >= 1e-4 else 1e-4))
        nos = sorted({e[1] for e in ed} | {e[2] for e in ed})
        ino = {b: i for i, b in enumerate(nos)}
        nN = len(nos)
        de = np.array([ino[e[1]] for e in ed])
        pa = np.array([ino[e[2]] for e in ed])
        y = np.array([100.0 / e[3] for e in ed])
        iedge = {e[0]: k for k, e in enumerate(ed)}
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
        pos = -np.ones(nN, int)
        pos[livre] = np.arange(len(livre))
        lista = [k for k in usados if k in iedge]
        self.icol = {k: j for j, k in enumerate(lista)}
        RHS = np.zeros((nN, len(lista)))
        for j, k in enumerate(lista):
            e_ = iedge[k]
            RHS[de[e_], j] += y[e_]
            RHS[pa[e_], j] -= y[e_]
        E = np.zeros((nN, len(lista)), np.float32)
        if lista:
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
        del RHS
        self.E, self.ino, self.mon, self.elems, self.conexao = E, ino, mon, elems, set(conexao)
        self.no_us = {p: ino.get(cod, -1) for p, cod in alvo_nos.items()}
        self.nome_cod = nome_cod
        log(f'  regra do circuito no limite: {len(self.cand)} usinas, {len(lista)} circuitos monitorados até '
            f'{aneis} barras; PTDF pela rede do deck ({nN} barras); {time.time() - t0:.0f} s')

    def no_cmg(self, nomes_cmg, nome_para_cod):
        return np.array([self.ino.get(nome_para_cod.get(n.strip(), -1), -1) for n in nomes_cmg])

    def testar(self, pares, h, p, fluxos, Wn, nref, frac, ptdf_min):
        """pares: índices (em h, p) a testar. fluxos: dict tipo -> matriz horas x colunas do fluxo (com sinal).
        Wn: pesos da referência por hora (horas x len(nref)), somando 1; nref: nó de cada coluna da referência.
        Devolve (elemento, ptdf) por par; elemento -1 = nenhum circuito prende."""
        elem = np.full(len(pares), -1)
        ptdf = np.zeros(len(pares))
        cache = {}
        for i, k in enumerate(pares):
            hh, pp = int(h[k]), int(p[k])
            nu = self.no_us.get(pp, -1)
            melhor, quem = -1.0, -1
            for key, d in self.cand.get(pp, []):
                e_idx, tipo, col, lim, _, _ = self.mon[key]
                f = fluxos[tipo][hh, col]
                if not (abs(f) >= frac * lim) or key not in self.icol:
                    continue
                j = self.icol[key]
                if (hh, j) not in cache:
                    cache[(hh, j)] = float(Wn[hh] @ self.E[nref, j])
                pt = ((float(self.E[nu, j]) if nu >= 0 else 0.0) - cache[(hh, j)]) * np.sign(f)
                if pt > melhor:
                    melhor, quem = pt, e_idx
            if quem >= 0 and melhor >= ptdf_min:
                elem[i], ptdf[i] = quem, melhor
        return elem, ptdf
