"""Topologia da rede e elementos de CONEXÃO (v16_3_1), usados pelas etapas 14 e 20.

Elemento RADIAL = linha ou transformador que, se aberto, divide a rede em duas partes (uma "ponte" do
grafo da rede, com os elos CC contando como ligação). O LADO DE FORA é a parte menor (o "bolsão" que o
elemento liga à rede principal).
Elemento de CONEXÃO = radial cujo lado de fora só tem geração: carga média (demxba) até --carga-conexao MW
(padrão 1 MW). É o trafo coletor/elevador ou a linha de conexão exclusiva das usinas. Sem o demxba: lado de
fora com até 5 barras.

Uma usina está presa por um elemento de conexão numa hora quando: o elemento está no limite (fluxo >= 99%
do limite, monitorado), a ponta do lado de fora tem CMO mais de 1 $/MWh abaixo da ponta do lado de dentro,
a barra da usina está no lado de fora e o CMO dela é igual (até 1 $/MWh) ao da ponta do lado de fora.
As duas etapas usam exatamente esta regra, para que os números de conexão fechem entre si.

Também lê do deck a potência instalada ligada a cada barra (renováveis: cgnd/mgnd; térmicas: ctermi/mtermi;
hidrelétricas: chidro/mhidro, dividida entre as barras das unidades do hydrounit pelo número de unidades).
"""
import collections
import csv
import datetime
import glob
import os
import re

import numpy as np

from limites_uf import ler, SEM_LIMITE

N_BARRAS_SEM_CARGA = 5


# ----------------------------------------------------------------------------
# grafo da rede
# ----------------------------------------------------------------------------
def elos_cc_barras(caso, ano):
    """[(barra CA de uma ponta, barra CA da outra)] dos elos CC no início do ano (sem os arquivos: [])."""
    data = datetime.date(ano, 1, 1)
    conv = {}
    for r in ler(os.path.join(caso, 'dcnvlcc.dat')):
        conv[int(r[0])] = dict(ac=int(r[2]), dc=int(r[3]), exist=int(r[8]), desat=int(r[9]))
    for r in ler(os.path.join(caso, 'mcnvlcc.dat')):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data:
            conv[int(r[3])] = dict(ac=int(r[5]), dc=int(r[6]), exist=int(r[8]), desat=int(r[9]))
    por_dc = {c['dc']: c for c in conv.values() if c['exist'] == 0 and c['desat'] == 0}
    linhas = {}
    for r in ler(os.path.join(caso, 'ddcline.dat')):
        linhas[int(r[0])] = (int(r[2]), int(r[3]))
    for r in ler(os.path.join(caso, 'mdcline.dat')):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data:
            linhas[int(r[3])] = (int(r[5]), int(r[6]))
    return [(por_dc[d]['ac'], por_dc[p]['ac']) for d, p in linhas.values() if d in por_dc and p in por_dc]


def pontes(n, arestas):
    """Busca em profundidade na rede (multigrafo: circuitos em paralelo não são ponte).
    Devolve tin, tout (a subárvore de v são os nós com tin[v] <= tin <= tout[v]), comp (parte conexa de
    cada nó) e {índice da aresta ponte: nó filho}: abrindo a ponte, a subárvore do filho fica separada."""
    adj = [[] for _ in range(n)]
    for i, (u, v) in enumerate(arestas):
        if u != v:
            adj[u].append((v, i))
            adj[v].append((u, i))
    tin, low, tout, comp = [-1] * n, [0] * n, [0] * n, [-1] * n
    filho = {}
    t = 0
    for r in range(n):
        if tin[r] >= 0:
            continue
        tin[r] = low[r] = t
        t += 1
        comp[r] = r
        pilha = [(r, -1, iter(adj[r]))]
        while pilha:
            u, pe, it = pilha[-1]
            desceu = False
            for v, i in it:
                if i == pe:
                    continue
                if tin[v] < 0:
                    tin[v] = low[v] = t
                    t += 1
                    comp[v] = r
                    pilha.append((v, i, iter(adj[v])))
                    desceu = True
                    break
                low[u] = min(low[u], tin[v])
            if not desceu:
                pilha.pop()
                tout[u] = t - 1
                if pilha:
                    pai = pilha[-1][0]
                    low[pai] = min(low[pai], low[u])
                    if low[u] > tin[pai]:
                        filho[pe] = u
    return np.array(tin, int), np.array(tout, int), np.array(comp, int), filho


def componentes(n, u, v):
    """Partes conexas do grafo (n nós, arestas u-v), só com numpy: rótulo = menor nó da parte."""
    lab = np.arange(n)
    while True:
        lu, lv = lab[u], lab[v]
        m = np.minimum(lu, lv)
        novo = lab.copy()
        np.minimum.at(novo, lu, m)
        np.minimum.at(novo, lv, m)
        while True:
            nn = novo[novo]
            if (nn == novo).all():
                break
            novo = nn
        if (novo == lab).all():
            return lab
        lab = novo


class Topologia:
    """Grafo da rede no início do ano: circuitos em operação (dcirc/dtrans, monitorados ou não) + elos CC.

    carga_nome: {nome da barra: carga média em MW} (do demxba) ou None (sem demxba)."""

    def __init__(self, caso, ano, circ, barras, carga_nome=None, carga_conexao=1.0):
        self.cod_nome = {b['nome']: int(b['codigo']) for b in barras}
        chaves = [k for k, c in circ.items() if c.get('opera') and 'de' in c and 'para' in c]
        dc = elos_cc_barras(caso, ano)
        ar_cod = [(circ[k]['de'], circ[k]['para']) for k in chaves] + dc
        nos = sorted({x for par in ar_cod for x in par} | set(self.cod_nome.values()))
        self.ino = {x: i for i, x in enumerate(nos)}
        self.tin, self.tout, self.comp, self.filho = pontes(len(nos), [(self.ino[u], self.ino[v]) for u, v in ar_cod])
        self.eu = np.array([self.ino[u] for u, _ in ar_cod], int)          # pontas de cada circuito (nós)
        self.ev = np.array([self.ino[v] for _, v in ar_cod], int)
        self.aresta = {k: i for i, k in enumerate(chaves)}
        self.n_nos, self.n_circ, self.n_dc = len(nos), len(ar_cod), len(dc)
        self.tem_carga = carga_nome is not None
        self.carga_conexao = carga_conexao
        carga_no = np.zeros(len(nos))
        for nb, mw in (carga_nome or {}).items():
            i = self.ino.get(self.cod_nome.get(nb, -1), -1)
            if i >= 0:
                carga_no[i] += mw
        por_tin = np.zeros(len(nos))
        por_tin[self.tin] = carga_no
        self.acum = np.concatenate([[0.0], np.cumsum(por_tin)])
        self.tam_comp = np.bincount(self.comp, minlength=len(nos))
        self.carga_comp = np.bincount(self.comp, weights=carga_no, minlength=len(nos))
        self.n_partes = int((self.tam_comp > 0).sum())
        # versões com uma posição extra no fim: índice -1 = "sem nó"
        self.tinS, self.toutS, self.compS = (np.append(x, v) for x, v in ((self.tin, 0), (self.tout, -1),
                                                                         (self.comp, -9)))

    def colunas_cmg(self, cmg):
        """Coluna do cmgbus de cada nó (-1 = barra sem CMO)."""
        col = {n: i for i, n in enumerate(cmg['nomes'])}
        nome = {c: n for n, c in self.cod_nome.items()}
        inv = {i: c for c, i in self.ino.items()}
        return np.array([col.get(nome.get(inv[i], ''), -1) for i in range(self.n_nos)], int)

    def ilhas_de_preco(self, preco_no, tol):
        """Ilha de preço da hora: barras ligadas por circuitos com CMO igual (até tol) nas duas pontas, ou seja,
        sem atravessar um circuito que separa preços. preco_no: CMO de cada nó (nan = sem CMO, liga).
        Devolve o rótulo da ilha de cada nó (com uma posição extra no fim para o índice -1)."""
        pu, pv = preco_no[self.eu], preco_no[self.ev]
        with np.errstate(invalid='ignore'):
            k = ~(np.abs(pu - pv) > tol)
        lab = componentes(self.n_nos, self.eu[k], self.ev[k])
        return np.append(lab, -7)

    def no_barra(self, nome_barra):
        return self.ino.get(self.cod_nome.get(nome_barra, -1), -1)

    def no_cod(self, cod):
        return self.ino.get(cod, -1)

    def radial(self, tipo, nome):
        """(nó filho da ponte ou -1, lado de fora = subárvore do filho?, barras do lado de fora, carga média do
        lado de fora em MW, é conexão)."""
        i = self.aresta.get((tipo, nome))
        v = self.filho.get(i, -1) if i is not None else -1
        if v < 0:
            return -1, True, 0, 0.0, False
        n_sub = self.tout[v] - self.tin[v] + 1
        c_sub = self.acum[self.tout[v] + 1] - self.acum[self.tin[v]]
        n_out, c_out = self.tam_comp[self.comp[v]] - n_sub, self.carga_comp[self.comp[v]] - c_sub
        n_fora, c_fora = (n_sub, c_sub) if n_sub <= n_out else (n_out, c_out)
        cx = c_fora <= self.carga_conexao if self.tem_carga else n_fora <= N_BARRAS_SEM_CARGA
        return v, bool(n_sub <= n_out), int(n_fora), float(c_fora), bool(cx)

    def acumulado(self, valores_no):
        """Prepara a soma de um valor por nó (ex.: potência) para soma_fora."""
        por_tin = np.zeros(self.n_nos)
        por_tin[self.tin] = valores_no
        return np.concatenate([[0.0], np.cumsum(por_tin)]), np.bincount(self.comp, weights=valores_no,
                                                                        minlength=self.n_nos)

    def soma_fora(self, ac, v, fora_sub):
        """Soma do valor (preparado por acumulado) nos nós do lado de fora do elemento radial (filho v)."""
        acum, tot = ac
        sub = acum[self.tout[v] + 1] - acum[self.tin[v]]
        return float(sub if fora_sub else tot[self.comp[v]] - sub)

    def do_lado_de_fora(self, nos, v, fora_sub):
        """nós (array, -1 = sem nó) que estão no lado de fora do elemento radial (filho v)."""
        nos = np.asarray(nos)
        dentro_sub = (self.tinS[v] <= self.tinS[nos]) & (self.tinS[nos] <= self.toutS[v])
        return (nos >= 0) & (self.compS[nos] == self.comp[v]) & (dentro_sub == fora_sub)

    def casa(self, pq, ln, bv, fs, cx):
        """Regra de ligação pela rede da etapa 20 (arrays que se combinam por broadcast): usina no nó pq e ponta
        barata no nó ln na mesma parte conexa; elemento radial (bv >= 0): as duas no lado de fora. Usina ou
        ponta sem nó: vale só o preço, menos para elemento de conexão (aí não casa)."""
        liga = self.compS[pq] == self.compS[ln]
        fora_u = ((self.tinS[bv] <= self.tinS[pq]) & (self.tinS[pq] <= self.toutS[bv])) == fs
        fora_l = ((self.tinS[bv] <= self.tinS[ln]) & (self.tinS[ln] <= self.toutS[bv])) == fs
        rede = liga & ((bv < 0) | (fora_u & fora_l))
        return np.where((pq >= 0) & (ln >= 0), rede, ~cx)


def carga_media_por_barra(carga, cmg, estagio):
    """{nome da barra: carga média em MW} no estágio (1º cenário), ou None sem demxba."""
    if carga is None or not carga.ok:
        return None
    Dm = carga.matriz(estagio, 0).mean(axis=0)
    out = collections.defaultdict(float)
    for j, nb in enumerate(cmg['nomes']):
        out[nb] += float(Dm[j])
    return out


# ----------------------------------------------------------------------------
# elementos de conexão no limite (etapa 14)
# ----------------------------------------------------------------------------
class ConexaoNoLimite:
    """Elementos de conexão monitorados com limite e a regra de "usina presa pela conexão" (etapa 14)."""

    def __init__(self, caso, ano, cmg, T, circ, abrir, bloco, tol=1.0, frac=0.99):
        self.bloco, self.tol, self.frac, self.T = bloco, tol, frac, T
        col_cmg = {n: i for i, n in enumerate(cmg['nomes'])}
        nome_cod = {v: k for k, v in T.cod_nome.items()}
        self.grupos = []
        self.n = 0
        for tipo, arq in (('linha', 'acline_flow'), ('trafo', 'transformer_flow')):
            h = abrir(caso, arq, obrigatorio=False)
            if h is None:
                continue
            if h['horas'] != cmg['horas'] or h['n_cen'] != cmg['n_cen']:
                print(f'  AVISO: {arq} com horas/cenários diferentes do cmgbus: sem a separação da conexão')
                continue
            cols, lim, p_fora, p_dentro, vv, ff = [], [], [], [], [], []
            for k, nome in enumerate(h['nomes']):
                c = circ.get((tipo, nome))
                if not (c and c.get('opera') and c.get('mon') == 1 and 0 < c.get('limite', 0) < SEM_LIMITE):
                    continue
                v, fs, _, _, cx = T.radial(tipo, nome)
                if not cx:
                    continue
                n_de, n_pa = T.no_cod(c['de']), T.no_cod(c['para'])
                de_fora = bool(T.do_lado_de_fora([n_de], v, fs)[0])
                cf = col_cmg.get(nome_cod.get(c['de'] if de_fora else c['para'], ''), -1)
                cd = col_cmg.get(nome_cod.get(c['para'] if de_fora else c['de'], ''), -1)
                if cf < 0 or cd < 0 or n_de < 0 or n_pa < 0:
                    continue
                cols.append(k)
                lim.append(c['limite'])
                p_fora.append(cf)
                p_dentro.append(cd)
                vv.append(v)
                ff.append(fs)
            if cols:
                self.grupos.append(dict(h=h, cols=np.array(cols), lim=np.array(lim), cf=np.array(p_fora),
                                        cd=np.array(p_dentro), v=np.array(vv), fs=np.array(ff)))
                self.n += len(cols)
        self._memb = {}

    def membros(self, chave, nos_usinas):
        """Para cada grupo: matriz usinas x elementos (usina no lado de fora do elemento)."""
        if chave not in self._memb:
            nos = np.asarray(nos_usinas)
            self._memb[chave] = [np.stack([self.T.do_lado_de_fora(nos, v, fs) for v, fs in zip(g['v'], g['fs'])],
                                          axis=1) if len(g['v']) else np.zeros((len(nos), 0), bool)
                                 for g in self.grupos]
        return self._memb[chave]

    def presas(self, e, c, P, chave, nos_usinas, col_usinas):
        """horas x usinas: True se a usina está presa por um elemento de conexão no limite naquela hora."""
        col = np.asarray(col_usinas)
        out = np.zeros((P.shape[0], len(col)), bool)
        for g, B in zip(self.grupos, self.membros(chave, nos_usinas)):
            F = np.abs(self.bloco(g['h'], e, c)[:, g['cols']])
            with np.errstate(invalid='ignore'):
                A = (F >= self.frac * g['lim']) & (P[:, g['cd']] - P[:, g['cf']] > self.tol)
            for k in np.nonzero(A.any(axis=0) & B.any(axis=0))[0]:
                hh = np.nonzero(A[:, k])[0]
                uu = np.nonzero(B[:, k] & (col >= 0))[0]
                if len(hh) and len(uu):
                    ok = np.abs(P[np.ix_(hh, col[uu])] - P[hh, g['cf'][k]][:, None]) <= self.tol
                    out[np.ix_(hh, uu)] |= ok
        return out


# ----------------------------------------------------------------------------
# potência instalada ligada a cada barra (deck)
# ----------------------------------------------------------------------------
def _campos(cab):
    return [(m.group(0).strip('.!'), m.start(), m.end()) for m in re.finditer(r'\S+', cab)]


def _linha(ln, cab):
    return {n: ln[(cab[i - 1][2] if i else 0):b].strip() for i, (n, _, b) in enumerate(cab)}


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _data(s):
    try:
        d_, m_, a_ = (int(x) for x in s.split('/'))
        return (a_, m_, d_)
    except (ValueError, AttributeError):
        return None


def _cadastro(caso, prefixo, mod, campo_num, campo_pot, ate):
    """{(sistema, código): potência} do arquivo base de largura fixa e das modificações até a data `ate`
    (mgnd: data na 1ª coluna; mtermi/mhidro: linhas 'MOD: dd/mm/aaaa')."""
    pot = {}
    for arq in glob.glob(os.path.join(caso, f'{prefixo}??.dat')):
        sis, cab = arq[-6:-4], None
        for ln in open(arq, encoding='latin-1'):
            ln = ln.rstrip('\n')
            if ln.startswith('!'):
                cab = _campos(ln)
                continue
            if ln.startswith('$') or cab is None or not ln[:4].strip().isdigit():
                continue
            r = _linha(ln, cab)
            pot[(sis, int(r[campo_num]))] = _f(r.get(campo_pot))
    for arq in glob.glob(os.path.join(caso, f'{mod}??.dat')):
        sis, cab, data, mods = arq[-6:-4], None, None, []
        for ln in open(arq, encoding='latin-1'):
            ln = ln.rstrip('\n')
            if ln.startswith('MOD:'):
                data = _data(ln.split()[1]) if len(ln.split()) > 1 else None
                continue
            if ln.startswith('!'):
                cab = _campos(ln)
                continue
            if ln.startswith('$') or cab is None or not ln.strip():
                continue
            r = _linha(ln, cab)
            d = _data(r['d/mm/yyyy']) if 'd/mm/yyyy' in r else data
            if d is None or d > ate or not r.get(campo_num, '').isdigit() or not r.get(campo_pot):
                continue
            mods.append((d, int(r[campo_num]), _f(r[campo_pot])))
        for d, cod, p in sorted(mods):
            pot[(sis, cod)] = p
    return pot


def potencia_por_barra(caso, ano):
    """{código da barra: [renovável, hidrelétrica, térmica] em MW} no fim do ano (com as entradas do ano)."""
    ate = (ano, 12, 31)
    ren = _cadastro(caso, 'cgnd', 'mgnd', 'Num', 'PotIns', ate)
    ter = _cadastro(caso, 'ctermi', 'mtermi', 'Num', 'PotIns', ate)
    hid = _cadastro(caso, 'chidro', 'mhidro', 'NUM', 'Pot', ate)
    out = collections.defaultdict(lambda: [0.0, 0.0, 0.0])
    ligada = set()
    for r in ler(os.path.join(caso, 'busconnection.dat')):
        if len(r) < 4 or not r[1].strip().lstrip('-').isdigit():
            continue
        sis, bus, tp, cod = r[0].strip().lower(), int(r[1]), r[2].strip().upper(), int(r[3])
        if tp == 'R':
            out[bus][0] += ren.get((sis, cod), 0.0)
        elif tp == 'T':
            out[bus][2] += ter.get((sis, cod), 0.0)
        elif tp == 'H':
            ligada.add((sis, cod))
            out[bus][1] += hid.get((sis, cod), 0.0)
    # hidrelétricas ligadas pelas unidades: potência dividida pelo número de unidades de cada grupo
    unid = collections.defaultdict(list)
    for arq in glob.glob(os.path.join(caso, 'hydrounit??.dat')):
        sis = re.search(r'hydrounit(..)\.dat$', arq).group(1)
        with open(arq, encoding='latin-1', newline='') as f:
            for r in csv.reader(f):
                if not r or r[0].startswith(('$', '!')):
                    continue
                try:
                    unid[(sis, int(r[2]))].append((int(r[3]), max(_f(r[5]), 1.0)))
                except (ValueError, IndexError):
                    continue
    for chave, lst in unid.items():
        if chave in ligada:
            continue
        tot = sum(n for _, n in lst)
        for bus, n in lst:
            out[bus][1] += hid.get(chave, 0.0) * n / tot
    return out
