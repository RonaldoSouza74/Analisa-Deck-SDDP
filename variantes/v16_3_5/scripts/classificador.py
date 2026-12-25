"""v16_3_5: regra do circuito no limite (teste PTDF) para o corte renovável chamado de operativa e retirada do corte
sem classe (ver REGRA_LIMITE_PTDF em _base.py e ptdf_circuitos.py).
v16_3_4: regra da classificação DUPLA (soma + rede), ver _base.REGRA_DUPLA.
v16_3_3: classificação do vertimento de um estágio e cenário, hora a hora e usina a usina.

Mesma regra das etapas 14 (classe) e 20 (elemento), com as mesmas funções (ptdf_somas, escolha_elemento), mas só nos
pares hora x usina com vertimento: serve para o raio-x de um momento (raio_x.py) e para a base com os cenários e as
horas separados (cenarios_horas.py). Os totais têm de fechar com as etapas 14 e 20 (o cenarios_horas.py confere).
"""
import types

import numpy as np

from _base import pasta_base, TOL_GARGALO, REGRA_DUPLA
from _base import REGRA_LIMITE_PTDF, PTDF_MIN, ANEIS_PTDF, FRAC_LIMITE_PTDF, TECS_REGRA_PTDF, MANTER_SEM_CIRCUITO
from agrega_saidas_uf import mes_ano, ids_subsistemas
from classificacao_vertimento import preparar_somas, somas_no_limite
from escolha_elemento import (montar_circuitos, circuitos_no_limite, melhor_circuito, MembrosDasSomas, Ilhas, SemRestricao,
                              CONEXAO)
from gargalo_cmo import (abrir, bloco, mapear_usinas, Carga, modo_referencia, banda_referencia, MODOS_COM_CARGA)
from gargalo_linhas import circuitos_do_ano
from graficos_uf import ORDEM_UF
from ptdf_somas import EfeitoSomas
from rede_conexao import Topologia, carga_media_por_barra
from somas_circuitos import ler_membros

CLS = ['conexao', 'rede', 'soma', 'excesso', 'operativa', 'dupla']
ROT_CLS = {'conexao': 'Restrição elétrica por conexão', 'rede': 'Restrição elétrica por rede', 'soma': 'Restrição elétrica por soma de circuitos',
           'excesso': 'Restrição energética', 'operativa': 'Restrição operativa',
           'dupla': 'Restrição elétrica dupla (soma + rede)'}
COR_CLS = {'conexao': '#1baf7a', 'rede': '#e34948', 'soma': '#6250d6', 'excesso': '#c3c2b7', 'operativa': '#eda100',
           'dupla': '#b0389a'}
I_CX, I_REDE, I_SOMA, I_EXC, I_OPE, I_DUPLA = range(6)      # v16_3_4: I_DUPLA = soma + rede
ROT_TIPO = {'linha': 'linha de transmissão', 'trafo': 'transformador', 'cx_linha': 'linha de conexão',
            'cx_trafo': 'transformador de conexão', 'soma': 'soma de circuitos',
            'sep': 'separação de preço sem limite no deck', 'perdas': 'diferença de preço por perdas',
            'sem': 'sem barra na rede'}


class Classificador:
    def __init__(self, caso, ano, tabelas=None, tol=TOL_GARGALO, frac=0.99, lim_exc=20.0, carga_conexao=1.0,
                 membros=True, tol_circ=1.0, regra_dupla=REGRA_DUPLA, regra_ptdf=REGRA_LIMITE_PTDF):
        # tol: CMO do SIN - CMO da barra a partir do qual há gargalo; tol_circ: até quanto dois CMOs são o "mesmo preço"
        a = types.SimpleNamespace(caso=caso, ano=ano, tabelas=tabelas or pasta_base(), carregamento=100 * frac)
        self.caso, self.ano, self.tol, self.tc, self.frac, self.lim_exc = caso, ano, tol, tol_circ, frac, lim_exc
        self.regra_dupla = regra_dupla
        cmg = self.cmg = abrir(caso, 'cmgbus')
        self.n_cen = cmg['n_cen']
        self.estagios = {mes_ano(cmg, e)[0]: e for e in range(cmg['n_estagios']) if mes_ano(cmg, e)[1] == ano}
        if not self.estagios:
            raise SystemExit(f'ERRO: a rodada não tem estágios de {ano}')
        fontes = {'ren': abrir(caso, 'vergnd'), 'hid': abrir(caso, 'envetu', obrigatorio=False)}
        self.carga = Carga(caso, cmg)
        modo = modo_referencia(caso)
        self.modo = 'demanda' if modo == 'mediana' else modo
        self.banda = banda_referencia(caso)
        if not self.carga.ok or self.modo not in MODOS_COM_CARGA:
            raise SystemExit('ERRO: falta o demxba (carga das barras) para o CMO de referência do SIN')
        M = mapear_usinas(a, fontes, cmg)
        barras = M['barras']
        self.ca = M['ca_cols']
        nome_sigla, ordem = ids_subsistemas(caso)
        sub_barra = {b['nome']: (nome_sigla.get(b['subsistema'].upper(), b['subsistema'][:2].upper())
                                 if b.get('subsistema') else '??') for b in barras}
        self.ufs = list(ORDEM_UF)
        # usinas das duas fontes numa lista só
        self.usinas, self.fontes = [], []
        nb = []
        for f_, h in fontes.items():
            if h is None:
                continue
            us = M['usinas'][f_]
            self.fontes.append((f_, h, M['cols_fonte'].get(f_, np.arange(len(us))), len(self.usinas)))
            self.usinas += [dict(nome=x[0], col=x[1], uf=x[2], tec=x[3], fonte=f_, barra=b or '')
                            for x, b in zip(us, M['nome_barra'][f_])]
            nb += M['nome_barra'][f_]
        self.col = np.array([u['col'] for u in self.usinas])
        self.u = np.array([self.ufs.index(u['uf']) if u['uf'] in self.ufs else -1 for u in self.usinas])
        self.eh_hid = np.array([u['fonte'] == 'hid' for u in self.usinas])
        sub_us = [sub_barra.get(x, '??') for x in nb]
        subs = [s for s in ordem if s in set(sub_us)] + sorted(set(sub_us) - set(ordem) - {'??'})
        self.sub_us, self.subs = sub_us, subs                # v16_3_4: subsistema (sigla) de cada usina (mapa_cenario.py)
        isb = {s: i for i, s in enumerate(subs)}
        self.s = np.array([isb.get(x, -1) for x in sub_us])
        circ = self.circ = circuitos_do_ano(caso, ano)
        e0 = min(self.estagios.values())
        T = self.T = Topologia(caso, ano, circ, barras, carga_media_por_barra(self.carga, cmg, e0), carga_conexao)
        self.pn = np.array([T.no_barra(x) if x else -1 for x in nb], int)
        self.col_no = T.colunas_cmg(cmg)
        self.col_cmg = {n: i for i, n in enumerate(cmg['nomes'])}
        self.nome_cod = {int(b['codigo']): b['nome'] for b in barras}
        self.uf_cod = {int(b['codigo']): b['uf'] for b in barras}
        self.uf_barra = {b['nome']: b['uf'] for b in barras}
        sub_cod = {int(b['codigo']): sub_barra.get(b['nome'], '??') for b in barras}
        fl = {'linha': abrir(caso, 'acline_flow'), 'trafo': abrir(caso, 'transformer_flow', obrigatorio=False)}
        self.elems, self.CI = montar_circuitos(fl, circ, T, self.col_cmg, self.nome_cod, self.uf_cod, sub_cod, isb)
        SC = self.SC = preparar_somas(a, self.ufs, subs)
        if not SC or SC['suc'] is None:
            raise SystemExit('ERRO: faltam o sumcir/cmgsuc ou as somas de circuitos do deck')
        self.S = SC['S']
        self.base_soma = len(self.elems)
        self.elems += [dict(nome=s['nome'], tipo='soma', uf_de='', uf_para='', rotulo=f'Soma {s["nome"]}',
                            limite=float('nan')) for s in SC['somas']]
        self.fator = 1000.0 if SC['suc']['unidade'].lower().startswith('k') else 1.0
        self.MS = (MembrosDasSomas(SC['somas'], ler_membros(caso), circ, T, self.col_cmg, self.nome_cod, sub_cod, isb)
                   if membros else None)
        self.ES = EfeitoSomas(caso, ano, SC['somas'], ler_membros(caso), barras, cmg['nomes'])
        self.no_ef = self.ES.nos(nb)
        self.nref = self.ES.no_cmg[self.ca]
        self.i_sem = len(self.elems)
        self.elems.append(dict(nome='sem barra na rede', tipo='sem', uf_de='', uf_para='', limite=float('nan'),
                               rotulo='Sem barra na rede'))
        self.i_perdas = len(self.elems)
        self.elems.append(dict(nome='diferença de preço por perdas', tipo='perdas', uf_de='', uf_para='',
                               limite=float('nan'), rotulo='Diferença de preço por perdas'))
        self.slot = {}
        self.SR, self.ILH = SemRestricao(T), Ilhas(T, self.col_no, tol_circ)
        # v16_3_5: regra do circuito no limite (renováveis) e retirada do corte sem classe
        self.regra_ptdf = regra_ptdf
        self.PT = None
        if regra_ptdf:
            from ptdf_circuitos import PTDFCircuitos
            nome_para_cod = {v: k for k, v in self.nome_cod.items()}
            alvo = {i: nome_para_cod[u['barra']] for i, u in enumerate(self.usinas)
                    if u['fonte'] == 'ren' and u['barra'] in nome_para_cod
                    and (TECS_REGRA_PTDF is None or u['tec'] in TECS_REGRA_PTDF)}
            self.alvo_ptdf = np.zeros(len(self.usinas), bool)
            self.alvo_ptdf[list(alvo)] = True
            self.PT = PTDFCircuitos(caso, ano, circ, self.CI, self.elems, alvo, self.nome_cod, CONEXAO, ANEIS_PTDF)
            self.no_ref_pt = self.PT.no_cmg(cmg['nomes'], nome_para_cod)[self.ca]
            # renováveis que a regra alcança (as outras, com restrição operativa, também ficam fora da classificação)
            self.ren_regra = np.array([u['fonte'] == 'ren' and (TECS_REGRA_PTDF is None or u['tec'] in TECS_REGRA_PTDF)
                                       for u in self.usinas], bool)

    # ------------------------------------------------------------------------------------------
    def _elem_sep(self, k):
        """Elemento 'separação de preço sem limite' do circuito k da topologia (criado no primeiro uso)."""
        if k not in self.slot:
            tipo, nome = self.SR.rotulo(k)
            ci = self.circ.get((tipo, nome), {})
            u1, u2 = self.uf_cod.get(ci.get('de'), ''), self.uf_cod.get(ci.get('para'), '')
            self.slot[k] = len(self.elems)
            self.elems.append(dict(nome=nome, tipo='sep', uf_de=u1, uf_para=u2,
                                   limite=float(ci.get('limite', float('nan'))),
                                   rotulo=f'Separação sem limite: {nome} ({u1}–{u2})'))
        return self.slot[k]

    def referencia(self, P, D):
        """CMO de referência do SIN por hora e os pesos (gargalo_cmo.cmo_referencia e pesos_referencia juntas)."""
        Pc, W = P[:, self.ca], np.clip(D[:, self.ca], 0, None)
        med = np.median(Pc, axis=1)
        if self.modo == 'demanda_sem_isoladas':
            W = np.where(np.abs(Pc - med[:, None]) > self.banda, 0.0, W)
        t = W.sum(axis=1)
        ref = np.where(t > 0, (Pc * W).sum(axis=1) / np.where(t > 0, t, 1), med)
        W[t <= 0] = 1.0
        return ref, W

    def classificar(self, mes, cen, horas=None):
        """mes 1-12, cen 0.., horas: lista de horas do mês (0 = primeira) ou None = todas.
        Devolve dict com arrays por par hora x usina com vertimento: h, p (usina), v (MW), queda (ref - CMO da barra),
        cls (índice em CLS), elem (índice em self.elems; -1 = sem restrição elétrica), parc (parcela de cada soma, só nos
        pares com queda de preço; 0 nos outros) e ref (CMO do SIN por hora), NU, nsup, ninf, LIM, P."""
        e, tc = self.estagios[mes], self.tc
        P = bloco(self.cmg, e, cen)
        nh = P.shape[0]
        ref, W = self.referencia(P, self.carga.matriz(e, cen))
        V = np.concatenate([bloco(h, e, cen)[:, cols] for _, h, cols, _ in self.fontes], axis=1) * 1000.0
        if horas is not None:
            fora = np.ones(nh, bool)
            fora[list(horas)] = False
            V[fora] = 0
        h, p = np.nonzero(V)
        v = V[h, p]
        col = self.col[p]
        queda = np.where(col >= 0, ref[h] - P[h, np.clip(col, 0, None)], 0.0)
        g1 = (col >= 0) & (P[h, np.clip(col, 0, None)] < ref[h] - self.tol)
        nsup, ninf = somas_no_limite(self.SC, e, cen, mes, self.frac)
        Ds = bloco(self.SC['suc'], e, cen)
        NU = np.zeros((nh, self.S))
        for j in np.nonzero(self.SC['cs'] >= 0)[0]:
            NU[:, j] = Ds[:, self.SC['cs'][j]] * self.fator
        # parcelas das somas nos pares com queda de preço
        okr = self.nref >= 0
        W = W[:, okr]
        eref = (W @ self.ES.E[self.nref[okr]]) / np.maximum(W.sum(axis=1, keepdims=True), 1e-12)     # horas x S
        sem_no = self.no_ef[p] < 0
        parc = np.zeros((len(h), self.S))
        k = np.nonzero(g1 & ~sem_no)[0]
        parc[k] = NU[h[k]] * (self.ES.E[self.no_ef[p[k]]] - eref[h[k]])
        MN = np.minimum(parc.min(axis=1), 0) if self.S else np.zeros(len(h))
        ARG = parc.argmin(axis=1) if self.S else np.zeros(len(h), int)
        resto = queda - np.clip(-parc, 0, None).sum(axis=1)
        prs = g1 & ~sem_no & (MN <= -tc) & (-MN >= resto)
        # usina sem barra na rede de fluxo: somas pelo estado, como nas etapas 14 e 20
        PU = (nsup.astype(float) @ self.SC['OU'] + ninf.astype(float) @ self.SC['DU']) > 0
        u = self.u[p]
        pu = sem_no & (u >= 0) & PU[h, np.clip(u, 0, None)]
        # elemento: circuito de maior custo, soma de maior parcela, ou o que os preços mostram
        LIM = circuitos_no_limite(self.CI, bloco, e, cen, P, nh, self.frac, tc)
        LMS = self.MS.no_limite(NU, P, nh, tc) if self.MS else None
        self.ILH.hora = None
        elem = np.full(len(h), -1)
        custo = np.full(len(h), -1.0)
        n_circ = self.base_soma
        if not hasattr(self, '_cx'):
            self._cx = np.array([x['tipo'] in CONEXAO for x in self.elems[:n_circ]], bool)
        dupla = np.zeros(len(h), bool)                 # v16_3_4: soma e linha/trafo no limite ao mesmo tempo
        via_lms = np.zeros(len(h), bool)               # soma achada pelo circuito dela onde o preço separa
        ef_soma = np.zeros(len(h))                     # v16_3_4: maior efeito de soma no CMO da barra ($/MWh)
        ef_rede = np.zeros(len(h))                     # v16_3_4: maior efeito de linha/trafo no limite ($/MWh)
        ativo = np.nonzero((g1 | pu) & (v > 0))[0]
        cortes = np.nonzero(np.diff(h[ativo]))[0] + 1 if len(ativo) else []
        for g in np.split(ativo, cortes) if len(ativo) else []:
            hh = h[g[0]]
            Pp = np.where(self.col[p[g]] >= 0, P[hh, np.clip(self.col[p[g]], 0, None)], ref[hh])
            bc, be = melhor_circuito(LIM, hh, Pp, self.s[p[g]], g1[g], self.pn[p[g]], self.T, P, self.ILH, tc, True,
                                     len(g))
            if self.regra_dupla:
                # v16_3_4: a conexão vem antes; depois, soma e linha/trafo no limite com efeito >= tolerância cada:
                # as duas -> dupla; só uma -> ela; nenhuma -> rede sem circuito no limite (o que os preços mostram)
                cx_g = (be >= 0) & (be < n_circ)
                cx_g[cx_g] = self._cx[be[cx_g]]
                rc = np.where(cx_g | (be < 0), 0.0, bc)
                ok = g1[g] & ~sem_no[g]
                sv = np.where(ok, np.clip(-MN[g], 0, None), 0.0)
                sj = self.base_soma + ARG[g]
                lm = np.zeros(len(g), bool)
                if LMS is not None and LMS['ini'][hh + 1] > LMS['ini'][hh] and ok.any():
                    sc, sj2 = melhor_circuito(LMS, hh, Pp, self.s[p[g]], ok, self.pn[p[g]], self.T, P, self.ILH, tc, True,
                                              len(g))
                    t = ok & (sj2 >= 0) & (sc > sv)
                    sv[t], sj[t], lm[t] = sc[t], self.base_soma + sj2[t], True
                dS, dR = ok & ~cx_g & (sv >= self.tol), ok & ~cx_g & (rc >= self.tol)
                ef_soma[g], ef_rede[g] = sv, rc
                nb, ne = np.where(cx_g, bc, -1.0), np.where(cx_g, be, -1)
                t = dS & dR                                       # dupla: o elemento é o de maior efeito
                ps = t & (sv >= rc)
                nb[ps], ne[ps] = sv[ps], sj[ps]
                nb[t & ~ps], ne[t & ~ps] = rc[t & ~ps], be[t & ~ps]
                t2 = dS & ~dR
                nb[t2], ne[t2] = sv[t2], sj[t2]
                t3 = dR & ~dS
                nb[t3], ne[t3] = rc[t3], be[t3]
                dupla[g] = t
                via_lms[g] = lm & (ne >= self.base_soma) & (ne < self.base_soma + self.S) & (ne == sj)
                bc, be = nb, ne
            else:
                t = prs[g] & (-MN[g] > bc)
                bc[t], be[t] = -MN[g][t], self.base_soma + ARG[g][t]
                if LMS is not None and LMS['ini'][hh + 1] > LMS['ini'][hh] and (~prs[g] & g1[g]).any():
                    # v16_3_3: o preço separa num circuito de uma soma no limite: quem prende é a soma
                    sc, sj = melhor_circuito(LMS, hh, Pp, self.s[p[g]], g1[g] & ~prs[g], self.pn[p[g]], self.T, P, self.ILH,
                                             tc, True, len(g))
                    t = (sj >= 0) & (sc > bc)
                    bc[t], be[t] = sc[t], self.base_soma + sj[t]
                    via_lms[g[t]] = True
            if pu[g].any():
                for j in np.nonzero(nsup[hh] | ninf[hh])[0]:
                    lado = self.SC['OU'][j] if nsup[hh, j] else self.SC['DU'][j]
                    t = pu[g] & (lado[np.clip(u[g], 0, None)] > 0) & (abs(NU[hh, j]) > bc)
                    bc[t], be[t] = abs(NU[hh, j]), self.base_soma + j
            falta = np.nonzero(be < 0)[0]
            if len(falta):
                IL = self.ILH.de(P, hh)
                Pno = np.where(self.col_no >= 0, P[hh, np.clip(self.col_no, 0, None)], np.nan)
                cl = self.SR.classificar(IL, Pno, self.pn[p[g[falta]]])
                be[falta] = [self.i_perdas if x == -1 else self.i_sem if x < 0 else self._elem_sep(x) for x in cl]
            elem[g], custo[g] = be, bc
        eh_soma = (elem >= n_circ) & (elem < n_circ + self.S)
        eh_cx = np.zeros(len(h), bool)
        k = (elem >= 0) & (elem < n_circ)
        eh_cx[k] = self._cx[elem[k]]
        custo[eh_cx] -= 1e12                        # bônus da conexão em melhor_circuito
        # soma achada pelo circuito que separa o preço: a parcela dela é o custo nesse circuito
        k = np.nonzero(eh_soma & g1 & via_lms & ~sem_no)[0]
        parc[k, elem[k] - self.base_soma] = -custo[k]
        resto = queda - np.clip(-parc, 0, None).sum(axis=1)
        baixo = ref[h] <= self.lim_exc
        cls = np.where(baixo, I_EXC, I_OPE)
        cls[g1] = I_REDE
        cls[g1 & ~sem_no & eh_soma] = I_SOMA
        cls[~g1 & pu] = I_SOMA
        cls[g1 & eh_cx] = I_CX
        cls[g1 & dupla & ~eh_cx] = I_DUPLA
        R = dict(h=h, p=p, v=v, queda=queda, cls=cls, elem=elem, custo=custo, parc=parc, resto=resto, ref=ref, NU=NU,
                 nsup=nsup, ninf=ninf, LIM=LIM, P=P, g1=g1, prs=prs, dupla=dupla, ef_soma=ef_soma, ef_rede=ef_rede)
        if self.regra_ptdf:
            self._regra_ptdf(R, e, cen, W, okr)
        return R

    # ------------------------------------------------------------------------------------------
    POR_PAR = ('h', 'p', 'v', 'queda', 'cls', 'elem', 'custo', 'parc', 'resto', 'g1', 'prs', 'dupla', 'ef_soma', 'ef_rede',
               'ptdf')

    def _sem_circuito(self, elem):
        """Pares cujo elemento é 'sem circuito no limite' (separação de preço sem limite no deck, perdas, sem barra)."""
        tipos = np.array([x['tipo'] for x in self.elems] + [''])
        return np.isin(tipos[np.where(elem >= 0, elem, len(self.elems))], ('sep', 'perdas', 'sem'))

    def _eh_mantido(self, elem):
        """v16_3_5: separação sem circuito no limite que fica na classificação (MANTER_SEM_CIRCUITO, ex.: RALTO)."""
        nomes = np.array([x['nome'].upper() for x in self.elems] + [''])
        n = nomes[np.where(elem >= 0, elem, len(self.elems))]
        ok = np.zeros(len(elem), bool)
        for pref in MANTER_SEM_CIRCUITO:
            ok |= np.char.find(n.astype(str), pref.upper()) >= 0
        return ok

    def _regra_ptdf(self, R, e, cen, W, okr):
        """v16_3_5 (renováveis; as hidrelétricas não mudam):
        - corte com classe operativa, e corte por rede SEM circuito no limite (fora o RALTO, MANTER_SEM_CIRCUITO):
          restrição elétrica (conexão ou rede) se um circuito monitorado no limite até ANEIS_PTDF barras é carregado pela
          usina no sentido do limite (ptdf >= PTDF_MIN);
        - os que continuam sem classe saem da classificação: R['fora'] (h, p, v, motivo: 0 = operativa sem circuito,
          1 = rede sem circuito no limite). R['origem_ptdf']: 1 = veio da operativa, 2 = veio da rede sem circuito."""
        h, p, cls = R['h'], R['p'], R['cls']
        R['ptdf'] = np.zeros(len(h))
        R['origem_ptdf'] = np.zeros(len(h), np.int8)
        ren = ~self.eh_hid[p]
        ope = (cls == I_OPE) & ren
        sem = (cls == I_REDE) & ren & self._sem_circuito(R['elem']) & ~self._eh_mantido(R['elem'])
        teste = np.nonzero((ope | sem) & self.alvo_ptdf[p])[0]
        if len(teste):
            fl = {t: bloco(ci['h'], e, cen) for t, ci in self.CI.items()}
            Wn = W / np.maximum(W.sum(axis=1, keepdims=True), 1e-12)          # W: pesos da referência nas colunas okr
            nref = self.no_ref_pt[okr]
            ok = nref >= 0
            Wn = Wn[:, ok] / np.maximum(Wn[:, ok].sum(axis=1, keepdims=True), 1e-12)
            el, pt = self.PT.testar(teste, h, p, fl, Wn, nref[ok], FRAC_LIMITE_PTDF, PTDF_MIN)
            achou = el >= 0
            k = teste[achou]
            R['origem_ptdf'][k] = np.where(ope[k], 1, 2)
            R['elem'][k] = el[achou]
            R['ptdf'][k] = pt[achou]
            R['custo'][k] = 0.0
            cx = np.array([self.elems[x]['tipo'] in CONEXAO for x in el[achou]], bool)
            cls[k] = np.where(cx, I_CX, I_REDE)
            sem[k] = False
            ope[k] = False
        fora = ope | sem                                        # renováveis que continuam sem classe
        R['fora'] = dict(h=h[fora], p=p[fora], v=R['v'][fora], motivo=np.where(sem[fora], 1, 0).astype(np.int8))
        if fora.any():
            manter = ~fora
            for kk in self.POR_PAR + ('origem_ptdf',):
                R[kk] = R[kk][manter]
