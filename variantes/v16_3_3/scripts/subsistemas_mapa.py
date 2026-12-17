"""Subsistemas do deck para os mapas (mapas_vertimento.py e mapas_rede.py).

A divisão é a do deck: cada barra tem o seu subsistema (dbus.dat, na tabela barras_uf.csv) e o sistem.dat dá a sigla e o nome.
O pacote só escreve o nome por extenso nos gráficos. ATENÇÃO às siglas iguais às de estados: PA = Paraná, SE = Sudeste,
MA = Manaus/Amapá/Boa Vista, AR = Acre-Rondônia.
"""
import collections
import os
import statistics

EXTENSO = {'SUDESTE': 'Sudeste', 'SUL': 'Sul', 'NORDESTE': 'Nordeste', 'NORTE': 'Norte', 'PARANA': 'Paraná', 'ITAIPU': 'Itaipu',
           'AC RO': 'Acre-Rondônia', 'MAN AP BV': 'Manaus-Amapá-Boa Vista', 'B. MONTE': 'Belo Monte', 'T. PIRES': 'Teles Pires',
           'TAPAJOS': 'Tapajós', 'IVAIPORA': 'Ivaiporã', 'IMPERATRIZ': 'Imperatriz', 'XINGU': 'Xingu'}
CLAROS = {'SU': '#dfe9d8', 'SE': '#e9e2d3', 'NE': '#f2e3d5', 'NO': '#d9e6e3', 'AR': '#e4deea', 'MA': '#dde3ee'}


class Subsistemas:
    """nome[sigla], barras[sigla] = códigos, centro[sigla] = (lon, lat) mediana das barras, ufs[sigla] = estados em que ele é o
    subsistema da maioria das barras, cor_uf[uf]."""

    def __init__(self, deck, barras):
        self.sigla = {}                                        # nome no deck -> sigla
        arq = os.path.join(deck, 'sistem.dat')
        if os.path.exists(arq):
            with open(arq, encoding='latin-1') as f:
                for ln in f:
                    p = ln.split()
                    if len(p) >= 4 and p[0].isdigit():
                        self.sigla[' '.join(p[1:-2])] = p[-2].upper()
        for b in barras:
            if b['subsistema'] and b['subsistema'] not in self.sigla:
                self.sigla[b['subsistema']] = b['subsistema'][:2].upper()
        self.nome = {s: EXTENSO.get(n, n.title()) for n, s in self.sigla.items()}
        self.barras = collections.defaultdict(set)
        xs, cont = collections.defaultdict(list), collections.defaultdict(collections.Counter)
        for b in barras:
            s = self.sigla.get(b['subsistema'])
            if b['rede'] != 'CA' or not s:
                continue
            self.barras[s].add(int(b['codigo']))
            cont[b['uf']][s] += 1
            if b.get('lat') and b.get('lon'):
                xs[s].append((float(b['lon']), float(b['lat'])))
        self.centro = {s: (statistics.median(x for x, _ in v), statistics.median(y for _, y in v)) for s, v in xs.items()}
        maior = {u: c.most_common(1)[0][0] for u, c in cont.items()}
        self.ufs = collections.defaultdict(set)
        for u, s in maior.items():
            self.ufs[s].add(u)
        self.cor_uf = {u: CLAROS.get(s, '#e6e5df') for u, s in maior.items()}

    def pasta(self, s):
        """Nome de pasta sem acento nem espaço: SE_Sudeste."""
        import unicodedata
        t = unicodedata.normalize('NFD', self.nome.get(s, s))
        return s + '_' + ''.join(c for c in t if not unicodedata.combining(c)).replace(' ', '_').replace('-', '_')
