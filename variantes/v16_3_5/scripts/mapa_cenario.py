"""Mapa de um cenário (v16_3_4): o montante de vertimento (GWh) e o MW médio de UM cenário, num mês ou no ano, num dia ou
em todos os dias, numa hora ou num intervalo de horas, por estado e por subsistema. Nada aqui é média dos cenários: é o
que o SDDP deu naquele cenário (a média dos cenários está nos mapas da etapa 18).

Mesma regra das etapas 14, 20 e 23 (classificador.py, com a regra dupla da v16_3_4), lida direto dos .bin do SDDP.
Hora 1 = 0h às 1h; horas "12-15" = das 11h às 15h.

Perguntas (ou opções na linha de comando):
  Cenário   1 a 100; vários separados por espaço (ex.: 1 50 100) = um conjunto de mapas para cada um
  Mês       1 a 12, ou A = o ano inteiro
  Dia       1 a 31, ou T = todos os dias (com o ano inteiro, sempre todos)
  Horas     uma hora (13), um intervalo (12-15), várias (12-15 18-21 = as oito horas juntas) ou T = as 24 horas

Saídas em <caso>\\resultados_uf_v16_3_5\\mapas_cenario\\cen<NNN>_<mês ou ano>_<dia>_<horas>:
  mapa_tipo_curtailment.png, mapa_tecnologias.png, mapa_tipo_curtailment_hidro.png      uma pizza por estado
  mapa_subsistemas_tipo_curtailment.png, ..._tecnologias.png, ..._tipo_curtailment_hidro.png   uma pizza por subsistema
     (tamanho = MW médio nas horas escolhidas; rótulos e legenda com o MW médio e o montante em GWh)
  estados.csv, subsistemas.csv   GWh e MW médio por estado/subsistema, fonte e tipo de curtailment ou tecnologia
  usinas.csv                     cada usina que verteu: GWh, MW médio e o GWh de cada tipo
  resumo.txt                     o período, as horas e os totais

Tempo: cerca de 5 segundos por mês e por cenário (o ano inteiro de um cenário: cerca de 1 minuto), mais 1 minuto para
preparar a rede.

Uso:
  python mapa_cenario.py "<pasta do caso>" --ano 2036 --cenario 50 --mes 9 --dia T --horas 12-15
  python mapa_cenario.py "<pasta do caso>" --ano 2036          (pergunta e repete até você teclar só Enter)
"""
import argparse
import collections
import csv
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import TOL_GARGALO, tol_gravada, pasta_base, TXT_GD_LONGO, OCULTAR_CONEXAO_REN  # noqa: E402
from classificador import Classificador, CLS                                     # noqa: E402
import mapas_vertimento as MV                                                    # noqa: E402
from subsistemas_mapa import Subsistemas                                         # noqa: E402
from graficos_uf import MESES, ORDEM_UF, TEC_COR, TEC_NOME                       # noqa: E402

PASTA_RES = 'resultados_uf_v16_3_5'
CHAVE = {'conexao': 'gargalo_conexao', 'rede': 'gargalo_rede', 'soma': 'gargalo_soma_circuitos', 'dupla': 'gargalo_dupla',
         'excesso': 'excesso_sistema', 'operativa': 'restricao_operativa'}       # classe do classificador -> tipo do mapa
br = MV.br


def ler_horas(txt):
    """'13' / '12-15' / '12-15 18-21' / 'T' -> lista de horas 1..24 (ordenada)."""
    t = txt.strip().upper()
    if t in ('T', 'TODAS', 'TODOS'):
        return list(range(1, 25))
    hs = set()
    for parte in t.replace(',', ' ').split():
        a, _, b = parte.partition('-')
        a, b = int(a), int(b or a)
        if not (1 <= a <= 24 and 1 <= b <= 24 and a <= b):
            raise ValueError(f'horas inválidas: {parte} (use 1 a 24, ex.: 12-15)')
        hs.update(range(a, b + 1))
    if not hs:
        raise ValueError('nenhuma hora informada')
    return sorted(hs)


def desc_horas(hs):
    """Texto das horas: 'horas 12 a 15 (das 11h às 15h)'."""
    if len(hs) == 24:
        return 'as 24 horas do dia'
    blocos, ini = [], hs[0]
    for a, b in zip(hs, hs[1:] + [None]):
        if b != a + 1:
            blocos.append((ini, a))
            ini = b
    txt = [f'hora {a} (das {a - 1}h às {a}h)' if a == b else f'horas {a} a {b} (das {a - 1}h às {b}h)' for a, b in blocos]
    return ' e '.join(txt)


def arq_horas(hs):
    if len(hs) == 24:
        return 'dia_todo'
    blocos, ini = [], hs[0]
    for a, b in zip(hs, hs[1:] + [None]):
        if b != a + 1:
            blocos.append(f'{ini}h' if ini == a else f'{ini}a{a}h')
            ini = b
    return '_'.join(blocos)


def mapa_cenario(C, res, cen, mes, dia, horas, ano, SB, geo, centro):
    """cen 1..n; mes 1..12 ou None (ano); dia 1..31 ou None (todos); horas: lista 1..24. Devolve a pasta."""
    t0 = time.time()
    meses = [mes] if mes else sorted(C.estagios)
    nU = len(C.usinas)
    MWh = np.zeros((nU, len(CLS)))                                 # MWh por usina e classe
    n_h = 0                                                        # horas somadas (para o MW médio)
    for m in meses:
        e = C.estagios[m]
        nd = (C.cmg['horas'][e + 1] - C.cmg['horas'][e]) // 24
        if dia and dia > nd:
            raise ValueError(f'{MESES[m - 1]} tem {nd} dias nos resultados')
        dias = [dia] if dia else range(1, nd + 1)
        idx = [(d - 1) * 24 + h - 1 for d in dias for h in horas]
        n_h += len(idx)
        R = C.classificar(m, cen - 1, idx)
        np.add.at(MWh, (R['p'], R['cls']), R['v'])
        print(f'   cenário {cen}, {MESES[m - 1]}: ok ({time.time() - t0:.0f} s)', flush=True)
    gw = n_h / 1000.0                                              # MW médio -> GWh no período
    quando = (f'{MESES[mes - 1]}/{ano}' if mes else f'ano {ano}') + (f', dia {dia}' if dia else '')
    rot_h = desc_horas(horas)
    tit_q = f'cenário {cen}, {quando}, {rot_h}'
    pasta = os.path.join(res, 'mapas_cenario', f'cen{cen:03d}_' + (f'{mes:02d}' if mes else 'ano') +
                         (f'_dia{dia:02d}' if dia else '') + f'_{arq_horas(horas)}')
    os.makedirs(pasta, exist_ok=True)
    # agrega: MW médio por (fonte, estado ou subsistema, chave)
    fonte = np.array([u['fonte'] for u in C.usinas])
    uf = [u['uf'] for u in C.usinas]
    sub = list(C.sub_us)
    tec = [u['tec'] or 'Outras' for u in C.usinas]
    MW = MWh / max(n_h, 1)
    def agrega(ocultar):
        # ocultar (v16_3_5): sem a restrição elétrica por conexão das renováveis (só nas figuras; os CSVs têm tudo)
        E = {k: collections.defaultdict(lambda: collections.defaultdict(float)) for k in ('ren', 'hid', 'tec')}
        S = {k: collections.defaultdict(lambda: collections.defaultdict(float)) for k in ('ren', 'hid', 'tec')}
        T = {k: collections.defaultdict(float) for k in ('ren', 'hid', 'tec')}   # SIN (todas as usinas)
        for i in np.nonzero(MWh.sum(axis=1) > 0)[0]:
            f_ = fonte[i]
            fora_cx = ocultar and f_ == 'ren'
            for j, c in enumerate(CLS):
                if MW[i, j] > 0 and not (fora_cx and c == 'conexao'):
                    E[f_][uf[i]][CHAVE[c]] += MW[i, j]
                    S[f_][sub[i]][CHAVE[c]] += MW[i, j]
                    T[f_][CHAVE[c]] += MW[i, j]
            if f_ == 'ren':
                x = MW[i].sum() - (MW[i, CLS.index('conexao')] if fora_cx else 0.0)
                if x > 0:
                    E['tec'][uf[i]][tec[i]] += x
                    S['tec'][sub[i]][tec[i]] += x
                    T['tec'][tec[i]] += x
        return E, S, T
    E, S, T = agrega(False)
    Ef, Sf, Tf = agrega(OCULTAR_CONEXAO_REN) if OCULTAR_CONEXAO_REN else (E, S, T)
    ordem_t = [k for k, _, _ in MV.TIPOS]
    ck, nk = {k: c for k, _, c in MV.TIPOS}, {k: nm for k, nm, _ in MV.TIPOS}
    tecs = sorted(Tf['tec'], key=lambda t: (MV.ORDEM_TEC.index(t) if t in MV.ORDEM_TEC else 99, t))
    ct = {t: TEC_COR.get(t, MV.COR_OUTRA) for t in tecs}
    nt = {t: TEC_NOME.get(t, t) for t in tecs}
    base = (f'Um cenário do SDDP (não é média). {quando.capitalize()}, {rot_h}: {n_h} horas. Tamanho = MW médio nessas '
            f'horas; montante = MW médio x horas. Regra da v16_3_5 (só eólica e solar; circuito no limite; corte sem classe fora). ')
    txt_ren = f'Renováveis {TXT_GD_LONGO}. '
    feitos = []
    conj = [('ren', 'tipo_curtailment', 'Vertimento renovável por {} e tipo de curtailment', txt_ren, (ordem_t, ck, nk)),
            ('tec', 'tecnologias', 'Vertimento renovável por {} e tecnologia', txt_ren, (tecs, ct, nt)),
            ('hid', 'tipo_curtailment_hidro', 'Vertimento turbinável das hidrelétricas por {} e tipo de curtailment',
             'Vertimento turbinável (envetu). ', (ordem_t, ck, nk))]
    cen_sub = {s: np.array(c) for s, c in SB.centro.items()}
    v_br = dict(rot=SB.nome, cor_uf=SB.cor_uf, fora={})
    MV.REGISTRO.clear()
    for f_, pref, tit, txt, (ordem, cores, nomes) in conj:
        if sum(Tf[f_].values()) <= 0:
            continue
        d = {u: dict(v) for u, v in Ef[f_].items() if u in centro}
        arq = os.path.join(pasta, f'mapa_{pref}.png')
        MV.mapa_pizzas(geo, centro, d, ordem, cores, nomes, f'{tit.format("estado")}, {tit_q}', txt + base +
                       'Estado = UF da barra de conexão da usina.', dict(Tf[f_]), arq, unidade='MW médios',
                       periodo=f'em {quando}, {rot_h}', gwh=gw)
        feitos.append(arq)
        d = {s: dict(v) for s, v in Sf[f_].items() if s in cen_sub}
        arq = os.path.join(pasta, f'mapa_subsistemas_{pref}.png')
        MV.mapa_pizzas(geo, cen_sub, d, ordem, cores, nomes, f'{tit.format("subsistema")}, {tit_q}', txt + base +
                       'Subsistema = o da barra de conexão da usina no deck. Cor do estado = subsistema da maioria das '
                       'suas barras.', dict(Tf[f_]), arq, unidade='MW médios', periodo=f'em {quando}, {rot_h}',
                       visao=v_br, gwh=gw)
        feitos.append(arq)
    # CSVs
    for nome, D_, rot_g in (('estados.csv', E, 'uf'), ('subsistemas.csv', S, 'subsistema')):
        with open(os.path.join(pasta, nome), 'w', encoding='utf-8-sig', newline='') as fo:
            w = csv.writer(fo)
            w.writerow(['cenario', 'periodo', 'horas', 'horas_somadas', rot_g] +
                       (['nome'] if rot_g == 'subsistema' else []) + ['fonte', 'tipo_ou_tecnologia', 'GWh', 'MW_medio'])
            for f_, rot_f, nomes in (('ren', 'renovável', nk), ('hid', 'hidrelétrico turbinável', nk),
                                     ('tec', 'renovável', nt)):
                grupos = sorted(D_[f_], key=lambda g: -sum(D_[f_][g].values()))
                for g in grupos + ['SIN']:
                    v = T[f_] if g == 'SIN' else D_[f_][g]
                    for k, x in v.items():
                        if x > 0:
                            w.writerow([cen, quando, rot_h, n_h, g] + ([SB.nome.get(g, g)] if rot_g == 'subsistema' else [])
                                       + [rot_f, nomes.get(k, k), round(x * gw, 4), round(x, 2)])
    with open(os.path.join(pasta, 'usinas.csv'), 'w', encoding='utf-8-sig', newline='') as fo:
        w = csv.writer(fo)
        w.writerow(['usina', 'fonte', 'tecnologia', 'uf', 'subsistema', 'GWh', 'MW_medio'] + [f'{c}_GWh' for c in CLS])
        for i in np.argsort(-MWh.sum(axis=1)):
            if MWh[i].sum() <= 0:
                break
            u = C.usinas[i]
            w.writerow([u['nome'], u['fonte'], u['tec'], u['uf'], sub[i], round(MWh[i].sum() / 1000, 4),
                        round(MW[i].sum(), 2)] + [round(x / 1000, 4) for x in MWh[i]])
    linhas = [f'Mapa de um cenário (v16_3_5) - {tit_q}', f'Horas somadas: {n_h} (MW médio = MWh / {n_h}).', '']
    for f_, rot_f in (('ren', 'Renovável'), ('hid', 'Hidrelétrico turbinável')):
        tot = sum(T[f_].values())
        linhas.append(f'{rot_f}: {br(tot * gw, 1)} GWh vertidos ({br(tot)} MW médios)')
        for k in ordem_t:
            if T[f_].get(k, 0) > 0:
                linhas.append(f'   {nk[k]}: {br(T[f_][k] * gw, 1)} GWh ({br(100 * T[f_][k] / tot, 1)}%)')
        top = sorted(S[f_].items(), key=lambda kv: -sum(kv[1].values()))[:4]
        if top:
            linhas.append('   maiores subsistemas: ' + '; '.join(f'{SB.nome.get(s, s)} {br(sum(v.values()) * gw, 1)} GWh'
                                                            for s, v in top))
        linhas.append('')
    with open(os.path.join(pasta, 'resumo.txt'), 'w', encoding='utf-8') as fo:
        fo.write('\n'.join(linhas) + '\n')
    print('\n'.join('   ' + x for x in linhas[:-1]))
    print(f'   {len(feitos)} mapas e 3 tabelas em {pasta} ({time.time() - t0:.0f} s)')
    return pasta


def perguntar(rot, ajuda, valida):
    while True:
        t = input(f'{rot} ({ajuda}): ').strip()
        if not t:
            return None
        try:
            return valida(t)
        except ValueError as er:
            print(f'   {er}. Tente de novo, ou só Enter para sair.')


def v_cen(n):
    def f(t):
        xs = [int(x) for x in t.replace(',', ' ').split()]
        if not xs or any(not 1 <= x <= n for x in xs):
            raise ValueError(f'cenário de 1 a {n}')
        return xs
    return f


def v_mes(meses):
    def f(t):
        if t.upper() in ('A', 'ANO'):
            return 0
        if t.isdigit() and int(t) in meses:
            return int(t)
        raise ValueError(f'mês {min(meses)} a {max(meses)}, ou A')
    return f


def v_dia(t):
    if t.upper() in ('T', 'TODOS'):
        return 0
    if t.isdigit() and 1 <= int(t) <= 31:
        return int(t)
    raise ValueError('dia 1 a 31, ou T')


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2036)
    p.add_argument('--cenario', help='número do cenário, ou vários entre aspas: "1 50 100"')
    p.add_argument('--mes', help='1 a 12, ou A = o ano inteiro')
    p.add_argument('--dia', help='1 a 31, ou T = todos os dias')
    p.add_argument('--horas', help='13, 12-15, "12-15 18-21" ou T = as 24 horas')
    p.add_argument('--tolerancia', type=float, help='$/MWh (padrão: a da última rodada; sem ela, 3)')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    res = os.path.join(caso, PASTA_RES)
    dado = [a.cenario, a.mes, a.dia, a.horas]
    if any(x is not None for x in dado) and None in dado:
        p.error('informe os quatro: --cenario --mes --dia --horas (ou nenhum, para ele perguntar)')
    print('Preparando a rede e as usinas (cerca de 1 minuto)...')
    tol = a.tolerancia or tol_gravada(res) or TOL_GARGALO
    C = Classificador(caso, a.ano, tol=tol)
    print(f'Tolerância para restrição elétrica: {tol:g} $/MWh')
    g = MV.carregar_geo()
    if g is None:
        sys.exit('ERRO: não achei o mapa_uf.json na pasta dos programas')
    geo, centro = g
    SB = Subsistemas(caso, MV.ler(os.path.join(pasta_base(), 'barras_uf.csv')) or [])

    def rodar(cens, mes, dia, horas):
        if not mes and dia:
            print('   Com o ano inteiro, o dia é sempre "todos".')
            dia = 0
        pastas = [mapa_cenario(C, res, c, mes or None, dia or None, horas, a.ano, SB, geo, centro) for c in cens]
        return pastas

    if None not in dado:
        try:
            rodar(v_cen(C.n_cen)(a.cenario), v_mes(C.estagios)(a.mes), v_dia(a.dia), ler_horas(a.horas))
        except ValueError as er:
            sys.exit(f'ERRO: {er}')
        return
    while True:
        print('\nEscolha (só Enter sai):')
        cens = perguntar('Cenário', f'1 a {C.n_cen}; vários: 1 50 100', v_cen(C.n_cen))
        if cens is None:
            return
        mes = perguntar('Mês', f'{min(C.estagios)} a {max(C.estagios)}, ou A = o ano inteiro', v_mes(C.estagios))
        if mes is None:
            return
        dia = 0
        if mes:
            dia = perguntar('Dia', '1 a 31, ou T = todos os dias do mês', v_dia)
            if dia is None:
                return
        horas = perguntar('Horas', '13, ou 12-15 (das 11h às 15h), ou 12-15 18-21, ou T = as 24 horas', ler_horas)
        if horas is None:
            return
        try:
            pastas = rodar(cens, mes, dia, horas)
        except ValueError as er:
            print(f'   ERRO: {er}')
            continue
        if os.name == 'nt' and pastas:
            os.startfile(pastas[-1])


if __name__ == '__main__':
    main()
