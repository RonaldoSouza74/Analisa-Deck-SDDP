"""Baterias: carga e descarga por estado, por subsistema e no SIN completo, e quanto do vertimento
renovável elas absorvem.

Tudo vem da própria rodada do SDDP (nada estimado):
  cbattery??.dat / mbattery??.dat (deck)  nome, barra, potência (Pmax, MW), energia (Emax, MWh) e
                                          rendimentos de cada bateria, valendo na data de cada mês
  gerbat  (.hdr/.bin)  geração da bateria em cada hora (MWh na hora = MW médio)
  batstg  (.hdr/.bin)  energia armazenada no fim da hora (MWh)        - opcional
  batstgi (.hdr/.bin)  energia armazenada no início da hora (MWh)     - opcional
  barras_uf.csv        barra -> estado e subsistema
  resultados da etapa 1 (vergnd_uf/_subsistema/_sin_horario.csv) e, se existirem, das etapas 6 e 9
  (vertimento por restrição elétrica e por restrição energética).

Carga e descarga em cada hora:
  se o gerbat tem valores negativos, ele é o saldo da bateria: positivo = descarga, negativo = carga;
  se o gerbat só tem valores positivos (só a descarga), a carga sai do balanço da própria bateria:
     carga = (armazenado no fim − armazenado no início + descarga ÷ rend. descarga) ÷ rend. carga.
O método usado aparece na tela e no arquivo baterias_metodo.txt.

Quanto do vertimento as baterias absorvem (em cada estado, subsistema e no SIN):
  carga nas horas com vertimento = energia que as baterias do estado carregaram nas horas em que
  renováveis do MESMO estado estavam sendo vertidas (vertimento > 1 MW). Nessas horas a energia
  que entrou na bateria era sobra: sem a carga, ela também teria de ser vertida.
  % absorvido = carga nas horas com vertimento ÷ (vertimento que sobrou + carga nas horas com vertimento)
O vertimento que sobrou é o do SDDP (já com as baterias operando). A situação das baterias nessas
horas (cheias, carregando na potência máxima, carregando abaixo do máximo, paradas ou descarregando)
mostra por que não absorveram mais.

Uso:
  python baterias.py "<pasta do caso>" [--ano 2030]
Saída: <caso>\\resultados_uf_v16_3_5\\baterias
  baterias_cadastro.csv                     cada bateria: barra, estado, subsistema, MW, MWh, carga e descarga
  baterias_resumo_estados.csv / _subsistemas.csv / _sin.csv   os números de cada estado/subsistema/SIN
  baterias_mensal_estados.csv / _subsistemas.csv / _sin.csv   o mesmo, mês a mês
  bateria_carga_<uf|subsistema|sin>_horario.csv, bateria_descarga_..., bateria_armazenado_...
                                            hora a hora, no formato dos CSV do SDDP
  baterias_reducao_estados.png / _subsistemas.png   vertimento que sobrou x carga das baterias
  bateria_SIN.png, por_estado\\bateria_<UF>.png, por_subsistema\\bateria_<ID>.png
"""
import argparse
import collections
import csv
import glob
import os
import sys
import time
from _base import pasta_base  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agrega_saidas_uf import mes_ano, ids_subsistemas, num                         # noqa: E402
from gargalo_cmo import abrir, bloco, ler_tab                                       # noqa: E402
from gargalo_linhas import ler_horario_sddp, _caixas                                # noqa: E402
from graficos_uf import ORDEM_UF, REGIAO_DA_UF, MESES, TEXTO2, GRADE, FUNDO, plt, np  # noqa: E402

LIMIAR_MW = 1.0                         # hora "com vertimento": mais de 1 MW vertido no estado/subsistema
COR = {'carga': '#d63c8f', 'desc': '#13777a', 'vert': '#eb6834', 'garg': '#e34948', 'entre': '#e34948',
       'dentro': '#eb6834', 'exc': '#c3c2b7', 'arm': '#2a78d6'}
SITUACOES = [('cheia', 'cheias (armazenado ≥ 98% da capacidade)', '#2a78d6'),
             ('pmax', 'carregando na potência máxima (≥ 98%)', '#d63c8f'),
             ('parcial', 'carregando abaixo da potência máxima', '#efa7cd'),
             ('parada', 'paradas (nem carga nem descarga)', '#c3c2b7'),
             ('desc', 'descarregando', '#13777a')]


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


# ----------------------------------------------------------------------------
# Cadastro das baterias (deck)
# ----------------------------------------------------------------------------
def _linhas_csv(arq):
    """Linhas de um .dat em formato CSV do SDDP (!cabeçalho) como dicionários."""
    cab, out = None, []
    with open(arq, encoding='latin-1', newline='') as f:
        for r in csv.reader(f):
            if not r:
                continue
            if r[0].startswith('!'):
                cab = [c.strip().lstrip('!') for c in r]
                continue
            if r[0].startswith('$') or cab is None:
                continue
            out.append({k: v.strip() for k, v in zip(cab, r)})
    return out


def _f(x, padrao=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return padrao


def cadastro_baterias(caso):
    """nome -> dict(codigo, barra, sistema, emax, pmax, ef_c, ef_d, existente, mods=[(data, dict)])."""
    bats = {}
    for arq in sorted(glob.glob(os.path.join(caso, 'cbattery??.dat'))):
        sis = arq[-6:-4]
        for r in _linhas_csv(arq):
            nome = r.get('Name', '')
            if not nome:
                continue
            bats[nome] = dict(codigo=r.get('Code', ''), barra=int(_f(r.get('Bus'), -1)), sistema=sis,
                              emax=_f(r.get('Emax')), pmax=_f(r.get('Pmax')), ef_c=_f(r.get('ChargeEffic'), 1) or 1,
                              ef_d=_f(r.get('DischargeEffic'), 1) or 1, existente=int(_f(r.get('Existing'), 0)),
                              mods=[])
    for arq in sorted(glob.glob(os.path.join(caso, 'mbattery??.dat'))):
        for r in _linhas_csv(arq):
            nome = r.get('Name', '')
            if nome not in bats:
                continue
            data = (int(_f(r.get('Year'))), int(_f(r.get('Month'), 1)), int(_f(r.get('Day'), 1)))
            bats[nome]['mods'].append((data, r))
    for b in bats.values():
        b['mods'].sort(key=lambda x: x[0])
    return bats


def capacidade_no_mes(b, mes, ano):
    """(Pmax MW, Emax MWh, rend. carga, rend. descarga) da bateria valendo no mês (última alteração do
    mbattery com data até o dia 1 do mês). Existing = 1 (futura) conta como capacidade zero."""
    pmax, emax, ef_c, ef_d, exist = b['pmax'], b['emax'], b['ef_c'], b['ef_d'], b['existente']
    for data, r in b['mods']:
        if data > (ano, mes, 1):
            break
        if r.get('Pmax', '') != '':
            pmax = _f(r['Pmax'])
        if r.get('Emax', '') != '':
            emax = _f(r['Emax'])
        if r.get('ChargeEffic', '') != '':
            ef_c = _f(r['ChargeEffic'], 1) or 1
        if r.get('DischargeEffic', '') != '':
            ef_d = _f(r['DischargeEffic'], 1) or 1
        if r.get('Existing', '') != '':
            exist = int(_f(r['Existing']))
    if exist == 1 and b['mods']:
        return 0.0, 0.0, ef_c, ef_d
    return pmax, emax, ef_c, ef_d


# ----------------------------------------------------------------------------
# Saídas do SDDP: carga e descarga de cada bateria
# ----------------------------------------------------------------------------
def _abrir_opcional(caso, nome, ref):
    hdr_p, bin_p = os.path.join(caso, nome + '.hdr'), os.path.join(caso, nome + '.bin')
    if not (os.path.exists(hdr_p) and os.path.exists(bin_p)):
        return None
    try:
        h = abrir(caso, nome)
    except SystemExit as e:
        print(f'  AVISO: {nome} não usado ({e})')
        return None
    if h['horas'] != ref['horas'] or h['nomes'] != ref['nomes']:
        print(f'  AVISO: {nome} tem horas ou baterias diferentes do gerbat; não usado')
        return None
    return h


class Baterias:
    """Lê gerbat (e batstg/batstgi) e devolve, por estágio e cenário, carga, descarga e armazenado
    (horas x baterias, em MW e MWh), além de barra/estado/subsistema e capacidade de cada bateria."""

    def __init__(self, caso, tabelas, ano, avisar=True):
        self.ok = False
        if not (os.path.exists(os.path.join(caso, 'gerbat.hdr')) and os.path.exists(os.path.join(caso, 'gerbat.bin'))):
            if avisar:
                print('  AVISO: gerbat.hdr/.bin não encontrados no caso: baterias ficam de fora')
            return
        self.g = abrir(caso, 'gerbat')
        un = self.g['unidade'].upper()
        self.fator = 1000.0 if un.startswith('GWH') else 1.0
        self.stg, self.stgi = _abrir_opcional(caso, 'batstg', self.g), _abrir_opcional(caso, 'batstgi', self.g)
        self.f_stg = {k: (1000.0 if h and h['unidade'].upper().startswith('GWH') else 1.0)
                      for k, h in (('stg', self.stg), ('stgi', self.stgi))}
        self.estagios = [e for e in range(self.g['n_estagios']) if mes_ano(self.g, e)[1] == ano]
        self.n_cen = self.g['n_cen']
        self.nomes = self.g['nomes']
        cad = cadastro_baterias(caso)
        barras = [b for b in ler_tab(os.path.join(tabelas, 'barras_uf.csv')) if b.get('rede', 'CA') == 'CA']
        nome_sigla, self.ordem_sub = ids_subsistemas(caso)
        sig = (lambda x: nome_sigla.get(x.upper(), x[:2].upper()) if x else '??')
        uf_cod = {int(b['codigo']): b['uf'] for b in barras}
        sub_cod = {int(b['codigo']): sig(b['subsistema']) for b in barras}
        self.cad, self.barra, self.uf, self.sub, sem = [], [], [], [], []
        for n in self.nomes:
            b = cad.get(n) or next((v for k, v in cad.items() if k.startswith(n) or n.startswith(k)), None)
            if b is None:
                sem.append(n)
            self.cad.append(b)
            cod = b['barra'] if b else -1
            self.barra.append(cod)
            self.uf.append(uf_cod.get(cod, '??'))
            self.sub.append(sub_cod.get(cod, '??'))
        if sem and avisar:
            print(f'  AVISO: {len(sem)} baterias do gerbat sem cadastro no deck (cbattery??.dat): '
                  f'{", ".join(sem[:8])}{" ..." if len(sem) > 8 else ""}')
        fora = [n for n, u in zip(self.nomes, self.uf) if u == '??']
        if fora and avisar:
            print(f'  AVISO: {len(fora)} baterias com barra fora do barras_uf.csv (entram só no SIN): '
                  f'{", ".join(fora[:8])}{" ..." if len(fora) > 8 else ""}')
        # capacidade de cada bateria em cada estágio do ano
        n = len(self.nomes)
        self.pmax, self.emax = {}, {}
        self.ef_c, self.ef_d = {}, {}
        for e in self.estagios:
            mes, a_ = mes_ano(self.g, e)
            cap = [capacidade_no_mes(b, mes, a_) if b else (0.0, 0.0, 1.0, 1.0) for b in self.cad]
            self.pmax[e] = np.array([c[0] for c in cap])
            self.emax[e] = np.array([c[1] for c in cap])
            self.ef_c[e] = np.array([c[2] for c in cap])
            self.ef_d[e] = np.array([c[3] for c in cap])
        # método: o gerbat tem negativos (saldo) ou só a descarga?
        neg = False
        for e in self.estagios:
            for c in range(self.n_cen):
                if (bloco(self.g, e, c) < -1e-9).any():
                    neg = True
                    break
            if neg:
                break
        if neg:
            self.metodo = ('gerbat com valores positivos e negativos: positivo = descarga, negativo = carga')
        elif self.stg is not None and self.stgi is not None:
            self.metodo = ('gerbat só com valores positivos (descarga); carga calculada pelo balanço da bateria: '
                           '(batstg − batstgi + descarga ÷ rend. descarga) ÷ rend. carga')
        else:
            self.metodo = ('gerbat só com valores positivos e sem batstg/batstgi: só a descarga é conhecida, '
                           'a carga fica zero (copie batstg e batstgi para a pasta do caso)')
        self.saldo = neg
        self.n = n
        self.ok = True

    def hora(self, e, c):
        """carga (MW), descarga (MW), armazenado no fim da hora (MWh): matrizes horas x baterias."""
        g = bloco(self.g, e, c) * self.fator
        S = bloco(self.stg, e, c) * self.f_stg['stg'] if self.stg is not None else None
        if self.saldo:
            D, C = np.maximum(g, 0), np.maximum(-g, 0)
        else:
            D = np.maximum(g, 0)
            if S is not None and self.stgi is not None:
                Si = bloco(self.stgi, e, c) * self.f_stg['stgi']
                C = np.maximum(S - Si + D / self.ef_d[e], 0) / self.ef_c[e]
            else:
                C = np.zeros_like(D)
        if S is None:                     # sem batstg: armazenado reconstruído a partir de zero no mês
            S = np.cumsum(C * self.ef_c[e] - D / self.ef_d[e], axis=0)
            S = S - min(S.min(), 0)
        return C, D, S

    def indicadora(self, rotulos, itens):
        """matriz baterias x itens (1 onde a bateria pertence ao item)."""
        M = np.zeros((self.n, len(itens)))
        for i, r in enumerate(rotulos):
            if r in itens:
                M[i, itens.index(r)] = 1
        return M


# ----------------------------------------------------------------------------
def grava_horario(caminho, unidade, h, itens, blocos, estagios, n_cen):
    with open(caminho, 'w', encoding='latin-1', newline='') as f:
        w = csv.writer(f, delimiter=',', lineterminator='\r\n')
        w.writerow(['Varies per block?       ', 2, 'Unit    ', unidade.ljust(7), h['tipo_estagio'],
                    h['mes_ini'], h['ano_ini']] + [''] * max(len(itens) - 4, 0))
        w.writerow(['Varies per sequence?    ', 1 if n_cen > 1 else 0] + [''] * (len(itens) + 1))
        w.writerow(['# of agents             ', len(itens)] + [''] * (len(itens) + 1))
        w.writerow(['Mês', 'Cenários', 'Hora'] + [u.ljust(12) for u in itens])
        for e in estagios:
            for c in range(n_cen):
                X = blocos[(e, c)]
                for k in range(X.shape[0]):
                    w.writerow([e + 1, c + 1, k + 1] + [num(v) for v in X[k]])


def _ler_opcional(res, nome):
    c = os.path.join(res, nome)
    return ler_horario_sddp(c) if os.path.exists(c) else None


def main():
    p = argparse.ArgumentParser(description='Baterias: carga, descarga e vertimento absorvido.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    res = os.path.join(a.caso, 'resultados_uf_v16_3_5')
    saida = a.saida or os.path.join(res, 'baterias')
    os.makedirs(saida, exist_ok=True)

    print('Abrindo as saídas do SDDP (gerbat, batstg, batstgi) e o cadastro das baterias...')
    B = Baterias(a.caso, a.tabelas, a.ano)
    if not B.ok:
        sys.exit('ERRO: sem gerbat.hdr/.bin na pasta do caso, não há o que analisar.')
    if not B.estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    print('  ' + B.metodo)
    with open(os.path.join(saida, 'baterias_metodo.txt'), 'w', encoding='utf-8') as f:
        f.write(B.metodo + '\n')
    estagios, n_cen = B.estagios, B.n_cen

    nome_sigla, ordem_sub = ids_subsistemas(a.caso)
    nome_sub = {v: k for k, v in nome_sigla.items()}
    subs = [x for x in ordem_sub if x in set(B.sub)] + sorted(set(B.sub) - set(ordem_sub) - {'??'})
    vert_sub = _ler_opcional(res, 'vergnd_subsistema_horario.csv')
    if vert_sub:
        subs = [x for x in ordem_sub if x in vert_sub[1] or x in B.sub] + \
            sorted((set(vert_sub[1]) | set(B.sub)) - set(ordem_sub) - {'??'})
    grupos = [
        dict(chave='uf', rot='estado', plural='estados', sufixo='estados', artigo='do estado',
             itens=list(ORDEM_UF), rotulos=B.uf, titulo=lambda u: f'{u} ({REGIAO_DA_UF.get(u, "")})',
             vert='vergnd_uf_horario.csv', pasta=os.path.join(saida, 'por_estado'),
             causas=[('garg', os.path.join('gargalo_cmo', 'vertimento_gargalo_uf_horario.csv'), 'por restrição elétrica'),
                     ('exc', os.path.join('gargalo_cmo', 'vertimento_excesso_uf_horario.csv'), 'por restrição energética')]),
        dict(chave='subsistema', rot='subsistema', plural='subsistemas', sufixo='subsistemas',
             artigo='do subsistema', itens=subs, rotulos=B.sub,
             titulo=lambda u: f'Subsistema {u} ({nome_sub.get(u, "")})',
             vert='vergnd_subsistema_horario.csv', pasta=os.path.join(saida, 'por_subsistema'),
             causas=[('entre', os.path.join('gargalo_subsistema', 'vertimento_gargalo_entre_subsistemas_horario.csv'),
                      'restrição elétrica entre subsistemas'),
                     ('dentro', os.path.join('gargalo_subsistema', 'vertimento_gargalo_dentro_subsistema_horario.csv'),
                      'restrição elétrica dentro do subsistema'),
                     ('exc', os.path.join('gargalo_subsistema', 'vertimento_excesso_subsistema_horario.csv'),
                      'restrição energética')]),
        dict(chave='sin', rot='SIN', plural='SIN', sufixo='sin', artigo='do SIN', itens=['SIN'],
             rotulos=['SIN'] * B.n, titulo=lambda u: 'SIN completo', vert='vergnd_sin_horario.csv', pasta=saida,
             causas=[('garg', os.path.join('gargalo_cmo', 'vertimento_gargalo_uf_horario.csv'), 'por restrição elétrica'),
                     ('exc', os.path.join('gargalo_cmo', 'vertimento_excesso_uf_horario.csv'), 'por restrição energética')])]

    for G in grupos:
        G['M'] = B.indicadora(G['rotulos'], G['itens'])
        G['C'], G['D'], G['S'], G['P'], G['E'] = {}, {}, {}, {}, {}
        G['V'] = _ler_opcional(res, G['vert'])
        if G['V'] is None:
            print(f'  AVISO: {G["vert"]} não encontrado em {res} (rode de novo a etapa 1): '
                  f'por {G["rot"]} sai só a carga e a descarga, sem o vertimento')
        G['causa'] = {}
        for k, arq, _ in G['causas']:
            d = _ler_opcional(res, arq)
            if d is not None and G['chave'] == 'sin':          # SIN: soma dos estados
                d = ({ec: M.sum(axis=1, keepdims=True) for ec, M in d[0].items()}, ['SIN'])
            if d is not None:
                G['causa'][k] = d
        if len(G['causa']) != len(G['causas']):
            G['causa'] = {}

    # --- leitura das baterias ------------------------------------------------------
    t0 = time.time()
    tot_bat = {k: np.zeros(B.n) for k in ('C', 'D')}
    for e in estagios:
        for c in range(n_cen):
            C, D, S = B.hora(e, c)
            tot_bat['C'] += C.sum(axis=0) / n_cen
            tot_bat['D'] += D.sum(axis=0) / n_cen
            for G in grupos:
                G['C'][(e, c)], G['D'][(e, c)], G['S'][(e, c)] = C @ G['M'], D @ G['M'], S @ G['M']
        for G in grupos:
            G['P'][e], G['E'][e] = B.pmax[e] @ G['M'], B.emax[e] @ G['M']
        print(f'  {MESES[mes_ano(B.g, e)[0] - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- cadastro com os totais -------------------------------------------------------
    with open(os.path.join(saida, 'baterias_cadastro.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['bateria', 'codigo', 'barra', 'uf', 'subsistema', 'Pmax_MW_max_no_ano', 'Emax_MWh_max_no_ano',
                    'horas_de_armazenamento', 'rend_carga', 'rend_descarga', 'carga_GWh_ano', 'descarga_GWh_ano',
                    'ciclos_no_ano'])
        for i, n in enumerate(B.nomes):
            pm = max(B.pmax[e][i] for e in estagios)
            em = max(B.emax[e][i] for e in estagios)
            w.writerow([n, B.cad[i]['codigo'] if B.cad[i] else '', B.barra[i], B.uf[i], B.sub[i], round(pm, 2),
                        round(em, 2), round(em / pm, 2) if pm > 0 else '', B.ef_c[estagios[-1]][i],
                        B.ef_d[estagios[-1]][i], round(tot_bat['C'][i] / 1000, 3), round(tot_bat['D'][i] / 1000, 3),
                        round(tot_bat['D'][i] / em, 1) if em > 0 else ''])

    for G in grupos:
        processa_grupo(G, B, estagios, n_cen, a.ano, saida)
    print('Fim. Arquivos em', saida)


# ----------------------------------------------------------------------------
def processa_grupo(G, B, estagios, n_cen, ano, saida):
    itens, chave = G['itens'], G['chave']
    for k, rot in (('C', 'carga'), ('D', 'descarga'), ('S', 'armazenado')):
        grava_horario(os.path.join(saida, f'bateria_{rot}_{chave}_horario.csv'), 'MWh' if k == 'S' else 'MW',
                      B.g, itens, G[k], estagios, n_cen)
    os.makedirs(G['pasta'], exist_ok=True)
    causas = [c for c in G['causas'] if c[0] in G['causa']]

    def col(dados, u, e, c, nh):
        if dados is None or u not in dados[1]:
            return np.zeros(nh)
        M = dados[0].get((e, c))
        return np.zeros(nh) if M is None else np.nan_to_num(M[:nh, dados[1].index(u)])

    resumo, mensal, series = [], [], {}
    for j, u in enumerate(itens):
        L = collections.defaultdict(list)
        for e in estagios:
            for c in range(n_cen):
                Cm = G['C'][(e, c)][:, j]
                nh = len(Cm)
                L['C'].append(Cm)
                L['D'].append(G['D'][(e, c)][:, j])
                L['S'].append(G['S'][(e, c)][:, j])
                L['E'].append(np.full(nh, G['E'][e][j]))
                L['P'].append(np.full(nh, G['P'][e][j]))
                L['V'].append(col(G['V'], u, e, c, nh))
                for k, _, _ in causas:
                    L[k].append(col(G['causa'][k], u, e, c, nh))
                L['hd'].append(np.arange(nh) % 24)
                L['mes'].append(np.full(nh, mes_ano(B.g, e)[0]))
        S = {k: np.concatenate(v) for k, v in L.items()}
        tem_bat = S['E'].max() > 0 or S['C'].sum() > 0 or S['D'].sum() > 0
        if not tem_bat and S['V'].sum() <= 0:
            continue
        cv = S['V'] > LIMIAR_MW
        S['cv'] = cv
        # situação das baterias em cada hora
        Pm = np.where(S['P'] > 0, S['P'], max(S['C'].max(), 1e-9))
        sit = np.full(len(S['C']), 'parada', dtype=object)
        sit[S['D'] > 0.5] = 'desc'
        sit[S['C'] > 0.5] = 'parcial'
        sit[S['C'] >= 0.98 * Pm] = 'pmax'
        sit[(S['E'] > 0) & (S['S'] >= 0.98 * S['E'])] = 'cheia'
        S['sit'] = sit
        series[u] = S
        g = lambda x: float(x.sum()) / n_cen / 1000                       # GWh no ano, média dos cenários
        linha = {G['chave'] if chave != 'sin' else 'grupo': u, 'n_baterias': int((G['M'][:, j] > 0).sum()),
                 'Pmax_MW': round(float(S['P'].max()), 1), 'Emax_MWh': round(float(S['E'].max()), 1),
                 'vertimento_que_sobrou_GWh': round(g(S['V']), 2),
                 'carga_GWh': round(g(S['C']), 2), 'descarga_GWh': round(g(S['D']), 2),
                 'perdas_GWh': round(g(S['C']) - g(S['D']), 2),
                 'carga_nas_horas_com_vertimento_GWh': round(g(S['C'][cv]), 2),
                 'carga_nas_outras_horas_GWh': round(g(S['C'][~cv]), 2),
                 'descarga_nas_horas_com_vertimento_GWh': round(g(S['D'][cv]), 2)}
        base = g(S['V']) + g(S['C'][cv])
        linha['pct_absorvido_pelas_baterias'] = round(100 * g(S['C'][cv]) / base, 2) if base > 0 else ''
        for k, _, rot in causas:            # carga nas horas com vertimento, repartida pela causa do vertimento
            part = np.where(cv, S['C'] * S[k] / np.maximum(S['V'], 1e-9), 0)
            linha[f'carga_nas_horas_com_vertimento_{k}_GWh'] = round(g(part), 2)
            linha[f'vertimento_que_sobrou_{k}_GWh'] = round(g(S[k]), 2)
        linha['pct_horas_com_vertimento'] = round(100 * cv.mean(), 2)
        for s_, _, _ in SITUACOES:
            linha[f'pct_horas_vert_baterias_{s_}'] = (round(100 * (sit[cv] == s_).mean(), 1)
                                                     if cv.any() and tem_bat else '')
        resumo.append(linha)
        for m in sorted(set(S['mes'])):
            mm = S['mes'] == m
            mensal.append({G['chave'] if chave != 'sin' else 'grupo': u, 'mes': m,
                           'vertimento_que_sobrou_GWh': round(g(S['V'][mm]), 2), 'carga_GWh': round(g(S['C'][mm]), 2),
                           'descarga_GWh': round(g(S['D'][mm]), 2),
                           'carga_nas_horas_com_vertimento_GWh': round(g(S['C'][mm & cv]), 2)})
        if tem_bat:
            figura_item(G, u, S, n_cen, ano, causas)

    for nome, lst in (('resumo', resumo), ('mensal', mensal)):
        with open(os.path.join(saida, f'baterias_{nome}_{G["sufixo"]}.csv'), 'w', encoding='utf-8-sig',
                  newline='') as f:
            if lst:
                w = csv.DictWriter(f, fieldnames=list(lst[0].keys()))
                w.writeheader()
                w.writerows(lst)
    if chave != 'sin' and resumo:
        figura_reducao(G, resumo, series, ano, saida, causas)
    tot = next((r for r in resumo), None)
    if chave == 'sin' and tot:
        print(f'  SIN: carga {br(tot["carga_GWh"])} GWh, descarga {br(tot["descarga_GWh"])} GWh, carga nas horas com '
              f'vertimento {br(tot["carga_nas_horas_com_vertimento_GWh"])} GWh, vertimento que sobrou '
              f'{br(tot["vertimento_que_sobrou_GWh"])} GWh')


# ----------------------------------------------------------------------------
def figura_item(G, u, S, n_cen, ano, causas):
    horas = np.arange(1, 25)
    hd = S['hd']
    med = lambda v, m=None: np.array([v[(hd == h) & (m if m is not None else True)].mean()
                                      if ((hd == h) & (m if m is not None else True)).any() else 0.0
                                      for h in range(24)])
    fig = plt.figure(figsize=(16, 11))
    gs = fig.add_gridspec(2, 2, hspace=0.38, wspace=0.16)

    # 1) perfil médio: descarga (+), carga (-), vertimento que sobrou e carga nas horas com vertimento
    ax = fig.add_subplot(gs[0, 0])
    ax.bar(horas, med(S['D']), color=COR['desc'], width=0.8, label='descarga das baterias (MW)')
    c_cv = med(np.where(S['cv'], S['C'], 0))
    c_out = med(np.where(S['cv'], 0, S['C']))
    ax.bar(horas, -c_cv, color=COR['carga'], width=0.8, label='carga nas horas com vertimento')
    ax.bar(horas, -c_out, bottom=-c_cv, color='#efa7cd', width=0.8, label='carga nas outras horas')
    ax.plot(horas, med(S['V']), color=COR['vert'], linewidth=2, marker='o', markersize=3,
            label='vertimento que sobrou (MW)')
    ax.axhline(0, color=TEXTO2, linewidth=0.8)
    ax.set_title('Média de todas as horas do ano por hora do dia (MW): descarga para cima, carga para baixo',
                 loc='left', fontsize=9.5)
    ax.set_ylabel('MW médio')
    ax.legend(loc='upper left', fontsize=7.5, frameon=False, ncol=2)

    # 2) energia armazenada (% da capacidade)
    ax = fig.add_subplot(gs[0, 1])
    E = np.where(S['E'] > 0, S['E'], np.nan)
    pct = 100 * S['S'] / E
    grupos_ = [pct[(hd == h) & np.isfinite(pct)] for h in range(24)]
    ok = [i for i, g_ in enumerate(grupos_) if len(g_)]
    if ok:
        _caixas(ax, [grupos_[i] for i in ok], horas[ok], COR['arm'], 0.6)
    ax.set_ylim(-3, max(103, float(np.nanmax(pct)) + 3) if np.isfinite(pct).any() else 103)
    ax.set_title('Energia armazenada no fim da hora (% da capacidade em MWh): todas as horas do ano',
                 loc='left', fontsize=9.5)
    ax.set_ylabel('% da capacidade')

    # 3) situação das baterias nas horas com vertimento: altura = % das horas com vertimento
    ax = fig.add_subplot(gs[1, 0])
    cv = S['cv']
    base = np.zeros(24)
    for s_, rot, cor in SITUACOES:
        y = np.array([100 * ((S['sit'] == s_) & cv & (hd == h)).sum() / max((hd == h).sum(), 1) for h in range(24)])
        ax.bar(horas, y, bottom=base, color=cor, width=0.8, label=rot, edgecolor=FUNDO, linewidth=0.5)
        base += y
    ax.set_ylim(0, 100)
    ax.set_ylabel('% das horas')
    ax.set_title('Horas com vertimento (% das horas de cada hora do dia), pela situação das baterias nessas horas',
                 loc='left', fontsize=9.5)
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.13), ncol=3, fontsize=7.5, frameon=False)

    # 4) mês a mês
    ax = fig.add_subplot(gs[1, 1])
    meses = sorted(set(S['mes']))
    x = np.arange(len(meses))
    gm = lambda v, m: float(v[S['mes'] == m].sum()) / n_cen / 1000
    larg = 0.2
    for k, (rot, v, cor) in enumerate((('vertimento que sobrou', S['V'], COR['vert']),
                                       ('carga nas horas com vertimento', np.where(cv, S['C'], 0), COR['carga']),
                                       ('carga total', S['C'], '#efa7cd'),
                                       ('descarga', S['D'], COR['desc']))):
        ax.bar(x + (k - 1.5) * larg, [gm(v, m) for m in meses], width=larg, color=cor, label=rot)
    ax.set_xticks(x, [MESES[m - 1] for m in meses])
    ax.set_ylabel('GWh no mês (média dos cenários)')
    ax.set_title('Mês a mês (GWh)', loc='left', fontsize=9.5)
    ax.legend(loc='upper left', fontsize=7.5, frameon=False, ncol=2)
    for ax_ in fig.axes:
        if ax_ is not ax:
            ax_.set_xticks(horas, [str(h) if h % 2 else '' for h in horas])
            ax_.set_xlim(0.4, 24.6)
            ax_.set_xlabel('Hora do dia')
        ax_.grid(axis='y', color=GRADE, linewidth=0.6)
        ax_.set_axisbelow(True)

    g = lambda v: float(v.sum()) / n_cen / 1000
    absorv, sobra = g(S['C'][cv]), g(S['V'])
    pct_abs = 100 * absorv / (absorv + sobra) if absorv + sobra > 0 else 0
    fig.suptitle(f'{G["titulo"](u)} — baterias {G["artigo"]}, {ano}: {br(S["P"].max())} MW / {br(S["E"].max())} MWh',
                 x=0.01, ha='left', fontsize=13, fontweight='bold')
    fig.text(0.01, 0.935, f'Carga {br(g(S["C"]))} GWh e descarga {br(g(S["D"]))} GWh no ano  ·  nas horas com vertimento '
             f'carregaram {br(absorv)} GWh ({br(pct_abs, 1)}% do excedente) e sobraram {br(sobra)} GWh vertidos',
             fontsize=10.5, color=TEXTO2)
    fig.subplots_adjust(left=0.05, right=0.98, top=0.9, bottom=0.1)
    nome = 'bateria_SIN.png' if G['chave'] == 'sin' else f'bateria_{u}.png'
    fig.savefig(os.path.join(G['pasta'], nome), dpi=115)
    plt.close(fig)


def figura_reducao(G, resumo, series, ano, saida, causas):
    k_ = G['chave']
    lst = [r for r in resumo if r['vertimento_que_sobrou_GWh'] + r['carga_nas_horas_com_vertimento_GWh'] >= 1
           or r['carga_GWh'] >= 1]
    if not lst:
        return
    lst.sort(key=lambda r: r['vertimento_que_sobrou_GWh'] + r['carga_nas_horas_com_vertimento_GWh'])
    nomes = [r[k_] for r in lst]
    y = np.arange(len(lst))
    fig, axs = plt.subplots(1, 3, figsize=(18, 0.42 * len(lst) + 2.6), gridspec_kw=dict(width_ratios=[1.3, 1, 1]))
    ax = axs[0]
    esq = np.zeros(len(lst))
    if causas:
        for k, _, rot in causas:
            v = np.array([r[f'vertimento_que_sobrou_{k}_GWh'] for r in lst])
            ax.barh(y, v, left=esq, color=COR[k], height=0.7, label=f'vertimento que sobrou: {rot}',
                    edgecolor=FUNDO, linewidth=0.6)
            esq += v
    else:
        v = np.array([r['vertimento_que_sobrou_GWh'] for r in lst])
        ax.barh(y, v, color=COR['vert'], height=0.7, label='vertimento que sobrou')
        esq += v
    v = np.array([r['carga_nas_horas_com_vertimento_GWh'] for r in lst])
    ax.barh(y, v, left=esq, color=COR['carga'], height=0.7, label='absorvido: carga das baterias nas horas com vertimento')
    for i, r in enumerate(lst):
        pc = r['pct_absorvido_pelas_baterias']
        ax.text(esq[i] + v[i], i, f'  {br(pc, 1)}%' if pc != '' else '', va='center', fontsize=8, color=TEXTO2)
    ax.set_yticks(y, nomes)
    ax.set_xlabel('GWh no ano (média dos cenários)')
    ax.set_title('Vertimento que sobrou + o que as baterias absorveram (% = parte absorvida)', loc='left', fontsize=9.5)
    ax.legend(loc='lower right', fontsize=7.5, frameon=False)

    ax = axs[1]
    a1 = np.array([r['carga_nas_horas_com_vertimento_GWh'] for r in lst])
    a2 = np.array([r['carga_nas_outras_horas_GWh'] for r in lst])
    ds = np.array([r['descarga_GWh'] for r in lst])
    ax.barh(y + 0.2, a1, height=0.38, color=COR['carga'], label='carga nas horas com vertimento')
    ax.barh(y + 0.2, a2, left=a1, height=0.38, color='#efa7cd', label='carga nas outras horas')
    ax.barh(y - 0.2, ds, height=0.38, color=COR['desc'], label='descarga')
    ax.set_yticks(y, nomes)
    ax.set_xlabel('GWh no ano (média dos cenários)')
    ax.set_title('Energia carregada e descarregada pelas baterias', loc='left', fontsize=9.5)
    ax.legend(loc='lower right', fontsize=7.5, frameon=False)

    ax = axs[2]
    esq = np.zeros(len(lst))
    for s_, rot, cor in SITUACOES:
        v = np.array([r[f'pct_horas_vert_baterias_{s_}'] or 0 for r in lst], dtype=float)
        ax.barh(y, v, left=esq, color=cor, height=0.7, label=rot, edgecolor=FUNDO, linewidth=0.5)
        esq += v
    ax.set_yticks(y, nomes)
    ax.set_xlim(0, 100)
    ax.set_xlabel('% das horas com vertimento')
    ax.set_title('Situação das baterias nas horas com vertimento', loc='left', fontsize=9.5)
    ax.legend(loc='lower right', fontsize=7, frameon=True, facecolor=FUNDO, edgecolor=GRADE)
    for ax in axs:
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Baterias × vertimento renovável por {G["rot"]}, {ano}', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(saida, f'baterias_reducao_{G["sufixo"]}.png'), dpi=125)
    plt.close(fig)


if __name__ == '__main__':
    main()
