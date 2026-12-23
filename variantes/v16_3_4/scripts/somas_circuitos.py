"""Somas de circuitos (restrições de intercâmbio do deck): composição, limites, fluxo, horas no
limite, curvas de permanência e vertimento coincidente.

O que é uma "soma de circuitos" no SDDP:
  - csumcirc.dat           lista as restrições (código, nome, limite inferior/superior fixos);
  - sumcircelements.dat    quais linhas (tipo 8), transformadores (tipo 9) e elos CC (tipo 19)
                           entram em cada soma e com que coeficiente (+1 ou -1, para acertar o
                           sentido do fluxo de cada circuito);
  - sumcircub_b004m.dat /  limites superior / inferior que mudam com a data e com o patamar de
    sumcirclb_b004m.dat    carga (bloco 1 a 4);
  - hrbmap??.dat           o patamar (bloco) de cada hora do ano;
  - saídas do SDDP: sumcir (fluxo da soma = soma de coeficiente x fluxo de cada circuito, MW),
    cmgsuc (custo marginal da restrição: diferente de zero = restrição no limite; negativo no
    limite superior, positivo no inferior) e lscsup / lscinf (limites usados pelo SDDP, por bloco).

Para cada soma, hora e cenário do ano:
  carregamento = fluxo / limite do sentido do fluxo (superior se o fluxo é positivo, inferior se
                 é negativo), em %;
  NO LIMITE    = cmgsuc diferente de zero (se o cmgsuc não estiver na pasta: fluxo >= 99% do
                 limite, opção --carregamento);
  ACIMA        = fluxo passa mais de 1% do limite (o SDDP não impôs a restrição nessa hora; o
                 cmgsuc fica zero). É contado à parte, não entra como "no limite".

Lado de origem e de destino de cada soma: o fluxo positivo de um circuito vai da barra "de" para
a barra "para" (BusFrom -> BusTo); com coeficiente -1 o sentido se inverte. Os estados (e
subsistemas) que aparecem mais vezes como origem do que como destino formam o LADO DE ORIGEM; o
contrário, o LADO DE DESTINO. Com a soma no limite superior a energia "presa" fica no lado de
origem; no limite inferior, no lado de destino.

Vertimento coincidente (precisa da etapa 6, gargalo_cmo.py): soma o vertimento por restrição elétrica
(renovável com GD + hidro turbinável) dos estados do lado preso nas horas em que a soma está no
limite. Como várias somas e circuitos podem estar no limite na mesma hora, é coincidência, não
uma divisão exclusiva do vertimento entre as somas.

Opção --circuitos: lê também acline_flow e transformer_flow (vários GB) para conferir se a soma
dos fluxos dos circuitos (com os coeficientes) reproduz o sumcir e para mostrar o carregamento de
cada circuito da soma nas horas em que ela está no limite. Leva bem mais tempo.

Uso:
  python somas_circuitos.py "<pasta do caso>" [--ano 2030] [--carregamento 99] [--circuitos]
Padrão de saída: <pasta do caso>\\resultados_uf_v16_3_4\\somas_circuitos
"""
import argparse
import collections
import csv
import datetime
import glob
import os
import re
import struct
import sys
import time
from _base import pasta_base  # noqa: E402

from _base import TXT_GD  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agrega_saidas_uf import mes_ano, ids_subsistemas                           # noqa: E402
from limites_uf import ler, SEM_LIMITE                                         # noqa: E402
from gargalo_cmo import abrir, bloco, ler_tab                                  # noqa: E402
from gargalo_linhas import circuitos_do_ano                                    # noqa: E402
from graficos_uf import MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np             # noqa: E402

TIPOS = {8: 'linha', 9: 'transformador', 19: 'elo CC'}
SEM = 1e19                    # o SDDP grava 1e20 quando a soma não tem limite
COR_FLUXO, COR_LIM, COR_OUTRAS, COR_ACIMA = '#2a78d6', '#e34948', '#8a8984', '#eda100'
PCT_PERM = np.round(np.arange(0, 100.0001, 0.5), 1)     # pontos da curva de permanência (% do tempo)


# ----------------------------------------------------------------------------
# Leitura do deck
# ----------------------------------------------------------------------------
def numf(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return float('nan')


def ler_somas(caso):
    """csumcirc.dat -> lista de dict(codigo, nome, lb, ub) com NaN onde a flag está desligada."""
    arq = os.path.join(caso, 'csumcirc.dat')
    if not os.path.exists(arq):
        sys.exit(f'ERRO: não achei csumcirc.dat em {caso}')
    somas = []
    for r in ler(arq):
        r = [x.strip() for x in r] + [''] * 6
        somas.append(dict(codigo=int(r[0]), nome=r[1],
                          lb=numf(r[3]) if r[2] == '1' else float('nan'),
                          ub=numf(r[5]) if r[4] == '1' else float('nan')))
    return somas


def ler_membros(caso):
    """sumcircelements.dat -> {código da soma: [(código do elemento, tipo, coeficiente)]}."""
    out = collections.defaultdict(list)
    for r in ler(os.path.join(caso, 'sumcircelements.dat')):
        out[int(r[0])].append((int(r[1]), int(r[2]), numf(r[3])))
    return out


def ler_limites_tempo(caso, arq):
    """sumcircub/lb_b004m.dat -> {código: [(data, bloco, valor)]}."""
    out = collections.defaultdict(list)
    for r in ler(os.path.join(caso, arq)):
        try:
            d = datetime.date(*map(int, r[1].strip().split('/')))
        except ValueError:
            continue
        out[int(r[0])].append((d, int(r[2]), numf(r[3])))
    return out


def mapa_blocos(caso, ano):
    """hrbmap??.dat -> {mês: vetor com o bloco (0 a nb-1) de cada hora do mês}, nº de blocos."""
    arqs = sorted(glob.glob(os.path.join(caso, 'hrbmap*.dat')))
    if not arqs:
        sys.exit(f'ERRO: não achei hrbmap??.dat (patamar de cada hora) em {caso}')
    por_mes = collections.defaultdict(list)
    for r in ler(arqs[0]):
        if int(r[0]) == ano:
            por_mes[int(r[1])].append((int(r[2]), int(r[3])))
    if not por_mes:
        sys.exit(f'ERRO: {os.path.basename(arqs[0])} não tem horas de {ano}')
    mapa = {m: np.array([b for _, b in sorted(v)], dtype=int) - 1 for m, v in por_mes.items()}
    nb = int(max(v.max() for v in mapa.values())) + 1
    return mapa, nb


def limites_deck(somas, ub_t, lb_t, ano, nb):
    """Limite de cada soma em cada mês e bloco do ano, pelo deck: o valor de sumcircub/lb mais
    recente com data <= 1º dia do mês; sem registro, o valor fixo do csumcirc.dat (ou sem limite).
    Devolve UB, LB [12, nb, n_somas] com NaN = sem limite."""
    UB = np.full((12, nb, len(somas)), np.nan)
    LB = np.full((12, nb, len(somas)), np.nan)
    for j, s in enumerate(somas):
        for M, tab, base in ((UB, ub_t, s['ub']), (LB, lb_t, s['lb'])):
            regs = tab.get(s['codigo'], [])
            for m in range(12):
                d0 = datetime.date(ano, m + 1, 1)
                for b in range(nb):
                    val = [(d, v) for d, bb, v in regs if bb == b + 1 and d <= d0]
                    M[m, b, j] = max(val)[1] if val else base
    return UB, LB


def ler_hdr_bloco(caminho):
    """Cabeçalho de saída POR BLOCO (ex.: lscsup): devolve dict com n_estagios, n_cenarios,
    n_agentes, varia_cenario, blocos (acumulados por estágio), nomes, mes_ini, ano_ini."""
    b = open(caminho, 'rb').read()
    pos, regs = 0, []
    while pos < len(b):
        n = struct.unpack_from('<i', b, pos)[0]
        regs.append(b[pos + 4:pos + 4 + n])
        pos += 8 + n
    (_, n_est, n_cen, n_ag, varia_cen, _, _, _, mes_ini, ano_ini) = struct.unpack_from('<10i', regs[1], 0)
    blocos = list(struct.unpack('<%di' % (len(regs[2]) // 4), regs[2]))
    nomes = [r.decode('latin-1').strip() for r in regs[3:3 + n_ag]]
    if len(blocos) != n_est + 1 or len(nomes) != n_ag:
        raise ValueError(f'{caminho}: formato inesperado')
    return dict(n_estagios=n_est, n_cenarios=n_cen, n_agentes=n_ag, varia_cenario=varia_cen,
                blocos=blocos, nomes=nomes, mes_ini=mes_ini, ano_ini=ano_ini)


def achar_coluna(nomes_hdr, nome):
    """Coluna do agente `nome` num .hdr. Alguns .hdr guardam o nome com só 12 caracteres
    (ex.: 'FNS+Bip GAra'): sem o nome inteiro, aceita o nome truncado se for o único que casa."""
    alvo = nome.strip().upper()
    for i, n in enumerate(nomes_hdr):
        if n.strip().upper() == alvo:
            return i
    cand = [i for i, n in enumerate(nomes_hdr) if len(n.strip()) >= 8 and alvo.startswith(n.strip().upper())]
    return cand[0] if len(cand) == 1 else None


def limites_sddp(caso, nome, somas, ano, nb):
    """lscsup / lscinf (limites usados pelo SDDP, por estágio e bloco) -> ([12, nb, n_somas], achadas) ou
    (None, None). `achadas` marca as somas que existem no arquivo."""
    hdr_p, bin_p = os.path.join(caso, nome + '.hdr'), os.path.join(caso, nome + '.bin')
    if not (os.path.exists(hdr_p) and os.path.exists(bin_p)):
        return None, None
    try:
        h = ler_hdr_bloco(hdr_p)
    except Exception as e:                                      # noqa: BLE001
        print(f'  AVISO: não consegui ler {nome}.hdr ({e}); sigo sem ele')
        return None, None
    n_cen = h['n_cenarios'] if h['varia_cenario'] else 1
    if os.path.getsize(bin_p) != h['blocos'][-1] * n_cen * h['n_agentes'] * 4:
        print(f'  AVISO: tamanho de {nome}.bin não bate com {nome}.hdr; sigo sem ele')
        return None, None
    D = np.fromfile(bin_p, dtype='<f4').astype(np.float64)
    cols = [achar_coluna(h['nomes'], s['nome']) for s in somas]
    achadas = np.array([c is not None for c in cols])
    out = np.full((12, nb, len(somas)), np.nan)
    for e in range(h['n_estagios']):
        m0 = h['mes_ini'] - 1 + e
        if h['ano_ini'] + m0 // 12 != ano:
            continue
        m = m0 % 12
        b0, b1 = h['blocos'][e], h['blocos'][e + 1]
        if b1 - b0 != nb:
            print(f'  AVISO: {nome} tem {b1 - b0} blocos no estágio {e + 1} e o hrbmap tem {nb}; sigo sem ele')
            return None, None
        # ordem estágio -> (cenário) -> bloco -> agente; o limite não varia por cenário: usa o 1º
        blk = D[b0 * n_cen * h['n_agentes']:b1 * n_cen * h['n_agentes']].reshape(nb, n_cen, h['n_agentes'])[:, 0, :] \
            if n_cen > 1 else D[b0 * h['n_agentes']:b1 * h['n_agentes']].reshape(nb, h['n_agentes'])
        for j, i in enumerate(cols):
            if i is not None:
                v = blk[:, i]
                out[m, :, j] = np.where(np.abs(v) >= SEM, np.nan, v)
    return out, achadas


def cadastro(caso, ano, tabelas):
    """Elementos da rede por (tipo, código): nome, barras, UF e subsistema de cada ponta, limite."""
    circ = circuitos_do_ano(caso, ano)
    por_cod = {}
    for (tipo, _), e in circ.items():
        por_cod[(8 if tipo == 'linha' else 9, e['codigo'])] = e
    for r in ler(os.path.join(caso, 'ddcline.dat')):
        por_cod[(19, int(r[0]))] = dict(nome=r[1].strip(), de=int(r[2]), para=int(r[3]), limite=numf(r[9]),
                                        emergencia=numf(r[10]) if len(r) > 10 else float('nan'),
                                        mon=0, opera=int(r[5]) == 0 and int(r[6]) == 0, codigo=int(r[0]), cc=True)
    barras = ler_tab(os.path.join(tabelas, 'barras_uf.csv'))
    nome_sigla, _ = ids_subsistemas(caso)

    def sig(b):
        s = (b.get('subsistema') or '').upper()
        return nome_sigla.get(s, s[:2]) if s else '??'
    ca = {int(b['codigo']): (b['uf'], sig(b), b['nome']) for b in barras if b['rede'] == 'CA'}
    cc = {int(b['codigo']): (b['uf'], sig(b), b['nome']) for b in barras if b['rede'] == 'CC'}
    return por_cod, ca, cc


def descrever_membros(somas, membros, por_cod, ca, cc):
    """Uma linha por elemento de cada soma, com o sentido (origem -> destino) e os lados da soma."""
    linhas, lados = [], {}
    for s in somas:
        cont_uf, cont_sub = collections.Counter(), collections.Counter()
        pontas = {k: collections.Counter() for k in ('uo', 'ud', 'so', 'sd')}   # estado/subsistema das pontas
        for cod, tipo, coef in membros.get(s['codigo'], []):
            e = por_cod.get((tipo, cod))
            barras_ = cc if tipo == 19 else ca
            if e is None:
                linhas.append(dict(soma_codigo=s['codigo'], soma=s['nome'], elemento_codigo=cod,
                                   tipo=TIPOS.get(tipo, f'tipo {tipo}'), coeficiente=coef, nome='(não achado no deck)'))
                continue
            ufde, subde, nde = barras_.get(e['de'], ('??', '??', ''))
            ufpa, subpa, npa = barras_.get(e['para'], ('??', '??', ''))
            # fluxo positivo do circuito vai de "de" para "para"; coeficiente negativo inverte
            (uo, so), (ud, sd) = ((ufde, subde), (ufpa, subpa)) if coef > 0 else ((ufpa, subpa), (ufde, subde))
            for k, v in (('uo', uo), ('ud', ud), ('so', so), ('sd', sd)):
                pontas[k][v] += 1
            if uo != ud:
                cont_uf[uo] += 1
                cont_uf[ud] -= 1
            if so != sd:
                cont_sub[so] += 1
                cont_sub[sd] -= 1
            lim = e.get('limite', float('nan'))
            linhas.append(dict(soma_codigo=s['codigo'], soma=s['nome'], elemento_codigo=cod,
                               tipo=TIPOS.get(tipo, f'tipo {tipo}'), coeficiente=coef, nome=e['nome'],
                               barra_de=e['de'], barra_para=e['para'], uf_de=ufde, uf_para=ufpa,
                               sub_de=subde, sub_para=subpa, uf_origem=uo, uf_destino=ud,
                               limite_MW='' if not np.isfinite(lim) or lim >= SEM_LIMITE else lim,
                               emergencia_MW='' if not np.isfinite(e.get('emergencia', float('nan')))
                               or e['emergencia'] >= SEM_LIMITE else e['emergencia'],
                               monitorado=e.get('mon', 0), em_operacao=int(bool(e.get('opera', True)))))
        lado = dict(criterio='divisa',
                    uf_origem=sorted(u for u, v in cont_uf.items() if v > 0 and u != '??'),
                    uf_destino=sorted(u for u, v in cont_uf.items() if v < 0 and u != '??'),
                    sub_origem=sorted(u for u, v in cont_sub.items() if v > 0 and u != '??'),
                    sub_destino=sorted(u for u, v in cont_sub.items() if v < 0 and u != '??'))
        # soma cujos circuitos têm as duas pontas no mesmo estado (ex.: Xingu, PA-PA): sem divisa para
        # separar os lados, usa os estados das pontas de origem e de destino
        if not lado['uf_origem'] and not lado['uf_destino']:
            lado.update(criterio='pontas no mesmo estado',
                        uf_origem=sorted(u for u in pontas['uo'] if u != '??'),
                        uf_destino=sorted(u for u in pontas['ud'] if u != '??'))
        if not lado['sub_origem'] and not lado['sub_destino']:
            lado.update(sub_origem=sorted(u for u in pontas['so'] if u != '??'),
                        sub_destino=sorted(u for u in pontas['sd'] if u != '??'))
        lados[s['codigo']] = lado
    return linhas, lados


# ----------------------------------------------------------------------------
# Vertimento por estado (etapa 6)
# ----------------------------------------------------------------------------
def ler_uf_horario(caminho):
    """CSV no formato do SDDP (gargalo_cmo.py) -> (chaves (estágio-1, cenário-1, hora-1), matriz, UFs)."""
    with open(caminho, encoding='latin-1') as f:
        linhas = f.readlines()
    ufs = [c.strip() for c in linhas[3].split(',')][3:]
    try:
        d = np.loadtxt(linhas[4:], delimiter=',', ndmin=2, dtype=np.float64)
    except ValueError:
        d = np.atleast_2d(np.genfromtxt(linhas[4:], delimiter=',', dtype=np.float64))
    del linhas
    chaves = d[:, :3].astype(np.int64) - 1
    return chaves, np.nan_to_num(d[:, 3:]).astype(np.float32), ufs


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description='Somas de circuitos: limites, fluxo, horas no limite e permanência.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--carregamento', type=float, default=99.0,
                   help='%% do limite para considerar "no limite" quando não há cmgsuc (padrão 99)')
    p.add_argument('--circuitos', action='store_true',
                   help='lê também acline_flow e transformer_flow (confere a soma; demora bem mais)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--gargalo', help='pasta com vertimento_gargalo_uf_horario.csv (padrão: '
                                     '<caso>\\resultados_uf_v16_3_4\\gargalo_cmo)')
    p.add_argument('--saida')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_4', 'somas_circuitos')
    os.makedirs(saida, exist_ok=True)
    frac = a.carregamento / 100

    # --- deck ------------------------------------------------------------------------
    print('Lendo as somas de circuitos do deck...')
    somas = ler_somas(a.caso)
    membros = ler_membros(a.caso)
    mapa, nb = mapa_blocos(a.caso, a.ano)
    UBd, LBd = limites_deck(somas, ler_limites_tempo(a.caso, 'sumcircub_b004m.dat'),
                            ler_limites_tempo(a.caso, 'sumcirclb_b004m.dat'), a.ano, nb)
    (UBs, ach_u), (LBs, ach_l) = limites_sddp(a.caso, 'lscsup', somas, a.ano, nb), \
        limites_sddp(a.caso, 'lscinf', somas, a.ano, nb)
    por_cod, ca, cc = cadastro(a.caso, a.ano, a.tabelas)
    linhas_memb, lados = descrever_membros(somas, membros, por_cod, ca, cc)
    tipos = collections.Counter(TIPOS.get(t, f'tipo {t}') for v in membros.values() for _, t, _ in v)
    print(f'  {len(somas)} somas, {sum(len(v) for v in membros.values())} elementos ({dict(tipos)}), {nb} blocos')

    # limites: o deck é a referência; se o SDDP gravou lscsup/lscinf, confere e usa o do SDDP onde diferir
    UB, LB = UBd.copy(), LBd.copy()
    for nome_, Ms, Md, M, ach in (('lscsup', UBs, UBd, UB, ach_u), ('lscinf', LBs, LBd, LB, ach_l)):
        if Ms is None:
            print(f'  {nome_}.hdr/.bin não encontrados: limites só pelo deck')
            continue
        if not ach.all():
            print(f'  AVISO: somas que não estão no {nome_}: '
                  f'{", ".join(s["nome"] for s, ok in zip(somas, ach) if not ok)} (fica o limite do deck)')
        tem = np.isfinite(Ms).any(axis=(1, 2))                 # meses com dado do SDDP
        dif = tem[:, None, None] & ach[None, None, :] & \
            ~(np.isclose(Ms, Md, rtol=1e-4, atol=0.5) | (np.isnan(Ms) & np.isnan(Md)))
        if dif.any():
            # o lscinf pode vir com o sinal trocado em relação ao deck: confere antes de usar
            if nome_ == 'lscinf' and np.allclose(np.nan_to_num(-Ms[tem]), np.nan_to_num(Md[tem]), rtol=1e-4, atol=0.5):
                print('  lscinf: mesmo valor do deck com o sinal trocado; uso o do deck (fluxo negativo)')
                continue
            j_dif = sorted({somas[j]['nome'] for j in np.nonzero(dif.any(axis=(0, 1)))[0]})
            print(f'  AVISO: {nome_} (SDDP) difere do deck em {int(dif.sum())} combinações mês x bloco x soma '
                  f'({", ".join(j_dif)}); uso o valor do SDDP nessas')
            M[dif] = Ms[dif]
        else:
            print(f'  {nome_} (SDDP) confere com o deck em todos os meses e blocos')

    # --- tabelas: composição e limites -------------------------------------------------
    cab_m = ['soma_codigo', 'soma', 'elemento_codigo', 'tipo', 'coeficiente', 'nome', 'barra_de', 'barra_para',
             'uf_de', 'uf_para', 'sub_de', 'sub_para', 'uf_origem', 'uf_destino', 'limite_MW', 'emergencia_MW',
             'monitorado', 'em_operacao']
    with open(os.path.join(saida, 'composicao_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cab_m, extrasaction='ignore')
        w.writeheader()
        w.writerows(linhas_memb)
    horas_bloco = np.zeros((12, nb), dtype=int)
    for m, v in mapa.items():
        horas_bloco[m - 1] = np.bincount(v, minlength=nb)
    with open(os.path.join(saida, f'limites_somas_{a.ano}.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['soma_codigo', 'soma', 'mes', 'bloco', 'horas_no_mes', 'limite_inferior_deck_MW',
                    'limite_superior_deck_MW', 'limite_inferior_sddp_MW', 'limite_superior_sddp_MW',
                    'limite_inferior_usado_MW', 'limite_superior_usado_MW'])

        def v_(x):
            return '' if not np.isfinite(x) else round(float(x), 2)
        for j, s in enumerate(somas):
            for m in range(12):
                for b in range(nb):
                    w.writerow([s['codigo'], s['nome'], m + 1, b + 1, horas_bloco[m, b], v_(LBd[m, b, j]),
                                v_(UBd[m, b, j]), v_(LBs[m, b, j]) if LBs is not None else '',
                                v_(UBs[m, b, j]) if UBs is not None else '', v_(LB[m, b, j]), v_(UB[m, b, j])])

    print(f'  composicao_somas.csv e limites_somas_{a.ano}.csv gravados em {saida}')

    # --- saídas do SDDP ------------------------------------------------------------------
    if not (os.path.exists(os.path.join(a.caso, 'sumcir.hdr')) and os.path.exists(os.path.join(a.caso, 'sumcir.bin'))):
        print('AVISO: não achei sumcir.hdr e sumcir.bin na pasta do caso: saem só a composição e os limites das somas.\n'
              '       Copie o sumcir (e o cmgsuc) .hdr/.bin para a pasta do caso e rode de novo para ter o fluxo,\n'
              '       as horas no limite e as curvas de permanência.')
        return
    print('Abrindo as saídas do SDDP...')
    fl = abrir(a.caso, 'sumcir')
    suc = abrir(a.caso, 'cmgsuc', obrigatorio=False)
    if suc is not None and (suc['horas'] != fl['horas'] or suc['n_cen'] != fl['n_cen']):
        sys.exit('ERRO: cmgsuc tem horas/cenários diferentes do sumcir (rodadas diferentes?)')
    estagios = [e for e in range(fl['n_estagios']) if mes_ano(fl, e)[1] == a.ano]
    if not estagios:
        anos = sorted({mes_ano(fl, e)[1] for e in range(fl['n_estagios'])})
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}. Anos disponíveis: {anos}')
    n_cen = fl['n_cen']
    col_fl = [achar_coluna(fl['nomes'], s['nome']) for s in somas]
    usar = [j for j, c in enumerate(col_fl) if c is not None]
    faltam = [s['nome'] for s, c in zip(somas, col_fl) if c is None]
    if faltam:
        print(f'  AVISO: somas do csumcirc.dat que não estão no sumcir: {", ".join(faltam)}')
    somas = [somas[j] for j in usar]
    UB, LB = UB[:, :, usar], LB[:, :, usar]
    S = len(somas)
    cf = np.array([col_fl[j] for j in usar])
    cs = np.array([(achar_coluna(suc['nomes'], s['nome']) if suc else None) for s in somas], dtype=object)
    cs = np.array([-1 if c is None else c for c in cs], dtype=int)
    print(f'Ano {a.ano}: estágios {estagios[0] + 1} a {estagios[-1] + 1}, {n_cen} cenários, {S} somas')
    for e in estagios:
        m = mes_ano(fl, e)[0]
        nh = fl['horas'][e + 1] - fl['horas'][e]
        if len(mapa.get(m, [])) != nh:
            sys.exit(f'ERRO: o hrbmap tem {len(mapa.get(m, []))} horas em {MESES[m - 1]}/{a.ano} e o sumcir {nh}')

    n_tot = sum(fl['horas'][e + 1] - fl['horas'][e] for e in estagios) * n_cen
    FL = np.zeros((S, n_tot), dtype=np.float32)
    UBh = np.zeros((S, n_tot), dtype=np.float32)
    LBh = np.zeros((S, n_tot), dtype=np.float32)
    ATV = np.zeros((S, n_tot), dtype=np.int8)       # +1 = no limite superior, -1 = inferior (cmgsuc)
    MES = np.zeros(n_tot, dtype=np.int8)
    HD = np.zeros(n_tot, dtype=np.int8)
    pos_ec = {}
    pos = 0
    t0 = time.time()
    for e in estagios:
        m = mes_ano(fl, e)[0]
        b = mapa[m]
        for c in range(n_cen):
            F = bloco(fl, e, c)[:, cf]
            nh = F.shape[0]
            sl = slice(pos, pos + nh)
            pos_ec[(e, c)] = pos
            FL[:, sl] = F.T
            UBh[:, sl] = UB[m - 1][b].T
            LBh[:, sl] = LB[m - 1][b].T
            MES[sl] = m - 1
            HD[sl] = np.arange(nh) % 24
            if suc is not None:
                D = bloco(suc, e, c)
                for j in np.nonzero(cs >= 0)[0]:
                    at = np.abs(D[:, cs[j]]) > 1e-9
                    # lado do limite: o mais próximo do fluxo (o cmgsuc é negativo no superior, positivo no inferior)
                    du = np.abs(F[:, j] - UBh[j, sl])
                    dl = np.abs(F[:, j] - LBh[j, sl])
                    sup = np.where(np.isnan(dl), True, np.where(np.isnan(du), False, du <= dl))
                    ATV[j, sl] = np.where(at, np.where(sup, 1, -1), 0)
            pos += nh
        print(f'  {MESES[m - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- classificação ----------------------------------------------------------------------
    with np.errstate(invalid='ignore', divide='ignore'):
        car = np.where(FL >= 0, FL / UBh, FL / LBh) * 100           # % do limite no sentido do fluxo
        car[~np.isfinite(car)] = np.nan
        # soma com limite num sentido só: hora com o fluxo no sentido SEM limite conta como 0% (não carrega a
        # restrição). Assim a curva de permanência cobre todas as horas do ano, e não só as do sentido limitado.
        car[np.isnan(car) & (np.isfinite(UBh) | np.isfinite(LBh))] = 0.0
        perto_sup = FL >= UBh - (1 - frac) * np.abs(UBh)
        perto_inf = FL <= LBh + (1 - frac) * np.abs(LBh)
        acima = (FL > UBh + 0.01 * np.abs(UBh)) | (FL < LBh - 0.01 * np.abs(LBh))
    tem_suc = (cs >= 0) & (suc is not None)
    no_sup = np.where(tem_suc[:, None], ATV == 1, perto_sup & ~acima)
    no_inf = np.where(tem_suc[:, None], ATV == -1, perto_inf & ~acima)
    criterio = ['cmgsuc' if t else f'fluxo >= {a.carregamento:g}%' for t in tem_suc]

    # --- vertimento por gargalo dos estados de cada lado (etapa 6) ------------------------------
    pasta_g = a.gargalo or os.path.join(a.caso, 'resultados_uf_v16_3_4', 'gargalo_cmo')
    arq_g = os.path.join(pasta_g, 'vertimento_gargalo_uf_horario.csv')
    arq_x = os.path.join(pasta_g, 'vertimento_excesso_uf_horario.csv')
    VO = VD = VBR = None
    if os.path.exists(arq_g):
        print('Lendo o vertimento por restrição elétrica por estado (etapa 6)...')
        VO = np.zeros((S, n_tot), dtype=np.float32)
        VD = np.zeros((S, n_tot), dtype=np.float32)
        VBR = np.zeros(n_tot, dtype=np.float32)
        for arq, garg in ((arq_g, True), (arq_x, False)):
            if not os.path.exists(arq):
                print(f'  AVISO: não achei {arq}')
                continue
            chaves, G, ufs_g = ler_uf_horario(arq)
            idx = np.array([pos_ec.get((int(e), int(c)), -1) for e, c in zip(chaves[:, 0], chaves[:, 1])]) + chaves[:, 2]
            ok = (idx >= 0) & (np.array([(int(e), int(c)) in pos_ec for e, c in zip(chaves[:, 0], chaves[:, 1])]))
            if ok.sum() != n_tot:
                print(f'  AVISO: {os.path.basename(arq)} tem {int(ok.sum())} horas do ano e o sumcir {n_tot} '
                      f'(rodadas diferentes?); sigo com as horas em comum')
            idx, G = idx[ok], G[ok]
            np.add.at(VBR, idx, G.sum(axis=1))
            if garg:
                for j, s in enumerate(somas):
                    lo = [ufs_g.index(u) for u in lados[s['codigo']]['uf_origem'] if u in ufs_g]
                    ld = [ufs_g.index(u) for u in lados[s['codigo']]['uf_destino'] if u in ufs_g]
                    if lo:
                        VO[j, idx] = G[:, lo].sum(axis=1)
                    if ld:
                        VD[j, idx] = G[:, ld].sum(axis=1)
            del G, chaves
    else:
        print(f'  AVISO: não achei {arq_g}; rode antes a etapa 6 (gargalo_cmo). Sigo sem o vertimento coincidente.')

    # --- conferência pelos fluxos dos circuitos (opcional) -------------------------------------
    memb_res = None
    if a.circuitos:
        memb_res = conferir_circuitos(a, somas, membros, por_cod, estagios, n_cen, pos_ec, FL, no_sup, no_inf)

    # --- CSV: resumo, perfil horário, permanência ---------------------------------------------
    horas_mes = np.bincount(MES, minlength=12).astype(float)
    resumo = []
    for j, s in enumerate(somas):
        F = FL[j]
        lado = lados[s['codigo']]
        r = dict(codigo=s['codigo'], soma=s['nome'], n_elementos=len(membros.get(s['codigo'], [])),
                 lado_origem_uf=' '.join(lado['uf_origem']), lado_destino_uf=' '.join(lado['uf_destino']),
                 lado_origem_sub=' '.join(lado['sub_origem']), lado_destino_sub=' '.join(lado['sub_destino']),
                 criterio_lados=lado['criterio'], criterio_no_limite=criterio[j],
                 limite_superior_min_MW=np.nanmin(UB[..., j]) if np.isfinite(UB[..., j]).any() else '',
                 limite_superior_max_MW=np.nanmax(UB[..., j]) if np.isfinite(UB[..., j]).any() else '',
                 limite_inferior_min_MW=np.nanmin(LB[..., j]) if np.isfinite(LB[..., j]).any() else '',
                 limite_inferior_max_MW=np.nanmax(LB[..., j]) if np.isfinite(LB[..., j]).any() else '',
                 fluxo_medio_MW=F.mean(), fluxo_min_MW=F.min(), fluxo_P5_MW=np.percentile(F, 5),
                 fluxo_P50_MW=np.percentile(F, 50), fluxo_P95_MW=np.percentile(F, 95), fluxo_max_MW=F.max(),
                 pct_horas_no_limite_superior=100 * no_sup[j].mean(), pct_horas_no_limite_inferior=100 * no_inf[j].mean(),
                 pct_horas_fluxo_acima_do_limite=100 * acima[j].mean(),
                 pct_horas_carregamento_acima_99=100 * np.mean(np.nan_to_num(car[j]) >= 99))
        if VO is not None:
            preso_lim = (VO[j] * no_sup[j]).sum() + (VD[j] * no_inf[j]).sum()
            r.update(vert_gargalo_lado_preso_no_limite_GWh=preso_lim / n_cen / 1000,
                     vert_gargalo_lado_origem_total_GWh=VO[j].sum() / n_cen / 1000,
                     pct_vert_gargalo_origem_com_soma_no_limite_sup=100 * (VO[j] * no_sup[j]).sum() / VO[j].sum()
                     if VO[j].sum() > 0 else '',
                     vert_total_BR_com_soma_no_limite_GWh=(VBR * (no_sup[j] | no_inf[j])).sum() / n_cen / 1000)
        for mm in range(12):
            sel = MES == mm
            r[f'pct_horas_no_limite_{MESES[mm]}'] = 100 * (no_sup[j][sel] | no_inf[j][sel]).mean() if sel.any() else ''
        resumo.append(r)
    with open(os.path.join(saida, 'resumo_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(resumo[0].keys()))
        w.writeheader()
        for r in resumo:
            w.writerow({k: (round(v, 3) if isinstance(v, (float, np.floating)) else v) for k, v in r.items()})

    with open(os.path.join(saida, 'perfil_horario_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        cab = ['soma_codigo', 'soma', 'hora', 'ocorrencias', 'fluxo_medio_MW', 'fluxo_P5_MW', 'fluxo_P25_MW',
               'fluxo_P50_MW', 'fluxo_P75_MW', 'fluxo_P95_MW', 'limite_superior_medio_MW', 'limite_inferior_medio_MW',
               'pct_no_limite_superior', 'pct_no_limite_inferior', 'pct_fluxo_acima_do_limite']
        if VO is not None:
            cab += ['vert_gargalo_lado_preso_com_soma_no_limite_MW', 'vert_gargalo_lado_origem_demais_horas_MW']
        w.writerow(cab)
        for j, s in enumerate(somas):
            for h in range(24):
                sel = HD == h
                F = FL[j][sel]
                q = np.percentile(F, [5, 25, 50, 75, 95])
                lin = [s['codigo'], s['nome'], h + 1, int(sel.sum()), round(float(F.mean()), 1)] + \
                      [round(float(x), 1) for x in q] + \
                      [round(float(np.nanmean(UBh[j][sel])), 1) if np.isfinite(UBh[j][sel]).any() else '',
                       round(float(np.nanmean(LBh[j][sel])), 1) if np.isfinite(LBh[j][sel]).any() else '',
                       round(100 * float(no_sup[j][sel].mean()), 2), round(100 * float(no_inf[j][sel].mean()), 2),
                       round(100 * float(acima[j][sel].mean()), 2)]
                if VO is not None:
                    lim_ = no_sup[j][sel] | no_inf[j][sel]
                    preso = np.where(no_sup[j][sel], VO[j][sel], 0) + np.where(no_inf[j][sel], VD[j][sel], 0)
                    lin += [round(float(preso.sum() / sel.sum()), 2),
                            round(float(np.where(lim_, 0, VO[j][sel]).sum() / sel.sum()), 2)]
                w.writerow(lin)

    perm = {}
    with open(os.path.join(saida, 'permanencia_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['soma_codigo', 'soma', 'pct_do_tempo', 'fluxo_MW', 'carregamento_pct_do_limite'])
        for j, s in enumerate(somas):
            Fo = np.sort(FL[j])[::-1]
            Co = np.sort(car[j][np.isfinite(car[j])])[::-1]
            iF = np.round(PCT_PERM / 100 * (len(Fo) - 1)).astype(int)
            fF = Fo[iF]
            fC = Co[np.round(PCT_PERM / 100 * (len(Co) - 1)).astype(int)] if len(Co) else np.full(len(PCT_PERM), np.nan)
            perm[j] = (fF, fC)
            for k, pc in enumerate(PCT_PERM):
                w.writerow([s['codigo'], s['nome'], pc, round(float(fF[k]), 1),
                            '' if not np.isfinite(fC[k]) else round(float(fC[k]), 2)])

    # --- gráficos -------------------------------------------------------------------------
    pasta_s = os.path.join(saida, 'por_soma')
    os.makedirs(pasta_s, exist_ok=True)
    for j, s in enumerate(somas):
        figura_soma(a, j, s, lados[s['codigo']], FL[j], UBh[j], LBh[j], no_sup[j], no_inf[j], acima[j], MES, HD,
                    perm[j], VO[j] if VO is not None else None, VD[j] if VD is not None else None, n_cen, criterio[j],
                    len(membros.get(s['codigo'], [])), horas_mes, pasta_s)
    figura_resumo(a, somas, resumo, VO is not None, n_cen, saida)
    figura_permanencia(a, somas, perm, saida, resumo, UB, LB)
    print(f'Gráficos em {pasta_s} e {saida}')
    for r in sorted(resumo, key=lambda r: -(r['pct_horas_no_limite_superior'] + r['pct_horas_no_limite_inferior'])):
        extra = (f', vertimento por restrição elétrica do lado preso com a soma no limite '
                 f'{r["vert_gargalo_lado_preso_no_limite_GWh"]:,.0f} GWh'.replace(',', '.')) if VO is not None else ''
        print(f'  {r["soma"]:18s} no limite {r["pct_horas_no_limite_superior"] + r["pct_horas_no_limite_inferior"]:5.1f}% '
              f'das horas (acima do limite {r["pct_horas_fluxo_acima_do_limite"]:.1f}%){extra}')
    if memb_res is not None:
        print('Conferência pelos circuitos em membros_somas.csv e conferencia_somas.csv')
    print('Fim. Arquivos em', saida)


# ----------------------------------------------------------------------------
def conferir_circuitos(a, somas, membros, por_cod, estagios, n_cen, pos_ec, FL, no_sup, no_inf):
    """Soma coeficiente x fluxo de cada circuito (acline_flow, transformer_flow) e compara com o sumcir;
    carregamento de cada circuito nas horas em que a soma está no limite."""
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_4', 'somas_circuitos')
    arqs = {8: abrir(a.caso, 'acline_flow', obrigatorio=False), 9: abrir(a.caso, 'transformer_flow', obrigatorio=False)}
    col = {t: {n: i for i, n in enumerate(h['nomes'])} for t, h in arqs.items() if h is not None}
    item = []                         # (j da soma, tipo, coluna no arquivo, coeficiente, limite, nome)
    sem = collections.Counter()
    for j, s in enumerate(somas):
        for cod, tipo, coef in membros.get(s['codigo'], []):
            e = por_cod.get((tipo, cod))
            if e is None or tipo not in col or e['nome'] not in col[tipo]:
                sem[s['nome']] += 1
                item.append((j, tipo, -1, coef, float('nan'), e['nome'] if e else str(cod)))
                continue
            lim = e.get('limite', float('nan'))
            item.append((j, tipo, col[tipo][e['nome']], coef, lim if 0 < lim < SEM_LIMITE else float('nan'), e['nome']))
    if sem:
        print('  AVISO: elementos sem fluxo nos arquivos (elos CC ou não achados): ' +
              ', '.join(f'{k} {v}' for k, v in sem.items()))
    soma_c = np.zeros_like(FL)
    n_it = len(item)
    car_lim = np.zeros(n_it)          # soma do carregamento nas horas com a soma no limite
    n_lim = np.zeros(n_it)
    h99_lim = np.zeros(n_it)
    t0 = time.time()
    for e in estagios:
        for c in range(n_cen):
            p0 = pos_ec[(e, c)]
            blocos_ = {t: bloco(h, e, c) for t, h in arqs.items() if h is not None}
            nh = next(iter(blocos_.values())).shape[0]
            sl = slice(p0, p0 + nh)
            for k, (j, tipo, cc, coef, lim, _) in enumerate(item):
                if cc < 0:
                    continue
                f = blocos_[tipo][:, cc]
                soma_c[j, sl] += coef * f
                lim_h = no_sup[j, sl] | no_inf[j, sl]
                if np.isfinite(lim) and lim_h.any():
                    cl = np.abs(f[lim_h]) / lim
                    car_lim[k] += cl.sum()
                    n_lim[k] += lim_h.sum()
                    h99_lim[k] += (cl >= 0.99).sum()
        print(f'  circuitos: estágio {e + 1} ok - {time.time() - t0:.0f} s')
    with open(os.path.join(saida, 'conferencia_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['soma_codigo', 'soma', 'elementos_sem_fluxo', 'diferenca_media_abs_MW', 'diferenca_max_abs_MW',
                    'fluxo_medio_abs_sumcir_MW'])
        for j, s in enumerate(somas):
            d = np.abs(soma_c[j] - FL[j])
            w.writerow([s['codigo'], s['nome'], sem.get(s['nome'], 0), round(float(d.mean()), 2),
                        round(float(d.max()), 2), round(float(np.abs(FL[j]).mean()), 1)])
    with open(os.path.join(saida, 'membros_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['soma_codigo', 'soma', 'circuito', 'coeficiente', 'limite_MW',
                    'carregamento_medio_pct_com_soma_no_limite', 'pct_horas_acima_99_com_soma_no_limite'])
        for k, (j, tipo, cc, coef, lim, nome) in enumerate(item):
            w.writerow([somas[j]['codigo'], somas[j]['nome'], nome, coef, '' if not np.isfinite(lim) else lim,
                        round(100 * car_lim[k] / n_lim[k], 1) if n_lim[k] else '',
                        round(100 * h99_lim[k] / n_lim[k], 1) if n_lim[k] else ''])
    return True


# ----------------------------------------------------------------------------
def nome_arq(s):
    return f'soma_{s["codigo"]:03d}_' + re.sub(r'[^A-Za-z0-9]+', '_', s['nome']).strip('_')


def _fmt(x):
    return f'{x:,.0f}'.replace(',', '.')


def figura_soma(a, j, s, lado, F, UBh, LBh, nsup, ninf, acima, MES, HD, perm, VO, VD, n_cen, criterio, n_el,
                horas_mes, pasta):
    """Um gráfico por soma: fluxo por hora do dia x limite, % das horas no limite (mês x hora),
    curva de permanência do fluxo e do carregamento e vertimento do lado preso."""
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    horas = np.arange(1, 25)
    fig = plt.figure(figsize=(15, 15))
    gs = fig.add_gridspec(3, 2, height_ratios=[1.15, 1, 1], hspace=0.34, wspace=0.18)
    ax1 = fig.add_subplot(gs[0, :])
    # 1) fluxo por hora do dia (caixas: 5% a 95% de todos os dias x cenários) e limites
    dados = [F[HD == h] for h in range(24)]
    ax1.boxplot(dados, positions=horas, widths=0.6, whis=(5, 95), showfliers=False, patch_artist=True,
                manage_ticks=False, boxprops=dict(facecolor=COR_FLUXO + '55', edgecolor=COR_FLUXO, linewidth=0.9),
                whiskerprops=dict(color=COR_FLUXO, linewidth=0.9), capprops=dict(color=COR_FLUXO, linewidth=0.9),
                medianprops=dict(color=TEXTO, linewidth=1.3))
    hand = [Patch(facecolor=COR_FLUXO + '55', edgecolor=COR_FLUXO, label='fluxo da soma (caixa 25-75%,\n'
                  'linha = mediana, hastes 5-95%)')]
    for M, rot, ls in ((UBh, 'limite superior', '--'), (LBh, 'limite inferior', ':')):
        if np.isfinite(M).any():
            med = np.array([np.nanmean(M[HD == h]) for h in range(24)])
            lo = np.array([np.nanmin(M[HD == h]) for h in range(24)])
            hi = np.array([np.nanmax(M[HD == h]) for h in range(24)])
            ax1.fill_between(horas, lo, hi, color=TEXTO2, alpha=0.10, linewidth=0, step='mid')
            ax1.plot(horas, med, color=TEXTO, linewidth=1.6, linestyle=ls, drawstyle='steps-mid')
            hand.append(Line2D([], [], color=TEXTO, linestyle=ls, linewidth=1.6,
                               label=f'{rot} (média; faixa cinza =\nmenor e maior valor do ano)'))
    ax1.axhline(0, color=GRADE, linewidth=0.8)
    ax1.set_xticks(horas, [str(h) for h in horas])
    ax1.set_xlim(0.4, 24.6)
    ax1.set_xlabel('Hora do dia (1 = 00h-01h)')
    ax1.set_ylabel('MW')
    ax1.set_title('Fluxo da soma por hora do dia — todas as horas do ano e todos os cenários', loc='left', fontsize=10)
    ax1.legend(handles=hand, loc='upper left', bbox_to_anchor=(1.005, 1.0), frameon=False, fontsize=8)
    # 2) % das horas no limite, mês x hora do dia
    ax2 = fig.add_subplot(gs[1, 0])
    lim = nsup | ninf
    Mx = np.full((12, 24), np.nan)
    for m in range(12):
        for h in range(24):
            sel = (MES == m) & (HD == h)
            if sel.any():
                Mx[m, h] = 100 * lim[sel].mean()
    cmap = LinearSegmentedColormap.from_list('seq', [FUNDO, COR_LIM, '#5a1414'])
    im = ax2.imshow(Mx, aspect='auto', cmap=cmap, vmin=0, vmax=max(np.nanmax(Mx), 1), interpolation='nearest',
                    extent=(0.5, 24.5, 12.5, 0.5))
    ax2.set_yticks(range(1, 13), MESES)
    ax2.set_xticks(horas[::2], [str(h) for h in horas[::2]])
    ax2.set_xlabel('Hora do dia')
    cb = fig.colorbar(im, ax=ax2, fraction=0.04, pad=0.02)
    cb.outline.set_visible(False)
    cb.ax.set_title('%', fontsize=8, color=TEXTO2)
    for sp in ax2.spines.values():
        sp.set_visible(False)
    ax2.set_title(f'% das horas com a soma no limite (critério: {criterio})', loc='left', fontsize=10)
    # 3) vertimento por gargalo do lado preso por hora do dia
    ax3 = fig.add_subplot(gs[1, 1])
    if VO is not None:
        n_h = np.array([max((HD == h).sum(), 1) for h in range(24)])
        preso = np.where(nsup, VO, 0) + np.where(ninf, VD, 0)
        v_lim = np.array([preso[HD == h].sum() for h in range(24)]) / n_h
        v_out = np.array([np.where(lim, 0, VO)[HD == h].sum() for h in range(24)]) / n_h
        ax3.bar(horas, v_lim, color=COR_LIM, width=0.75, edgecolor=FUNDO, linewidth=0.8,
                label='com a soma no limite (lado preso)')
        ax3.bar(horas, v_out, bottom=v_lim, color=COR_OUTRAS, width=0.75, edgecolor=FUNDO, linewidth=0.8,
                label='demais horas (lado de origem)')
        ax3.set_xticks(horas[::2], [str(h) for h in horas[::2]])
        ax3.set_xlim(0.4, 24.6)
        topo = (v_lim + v_out).max()
        ax3.set_ylim(0, topo * 1.3 if topo > 0 else 1)
        ax3.set_xlabel('Hora do dia')
        ax3.set_ylabel('MW médio')
        ax3.legend(loc='upper left', fontsize=8, frameon=False, ncol=2)
        ufs = ' '.join(lado['uf_origem']) or '—'
        ax3.set_title(f'Vertimento por restrição elétrica dos estados do lado de origem ({ufs})', loc='left', fontsize=10)
    else:
        ax3.axis('off')
        ax3.text(0.5, 0.5, 'sem o vertimento por estado da etapa 6\n(rode antes o gargalo_cmo)', ha='center',
                 va='center', color=TEXTO2, transform=ax3.transAxes)
    # 4) e 5) permanência do fluxo (MW) e do carregamento (% do limite)
    fF, fC = perm
    ax4 = fig.add_subplot(gs[2, 0])
    ax4.plot(PCT_PERM, fF, color=COR_FLUXO, linewidth=2)
    for M, ls, rot in ((UBh, '--', 'limite superior'), (LBh, ':', 'limite inferior')):
        if np.isfinite(M).any():
            ax4.axhspan(np.nanmin(M), np.nanmax(M), color=TEXTO2, alpha=0.10, linewidth=0)
            ax4.axhline(np.nanmax(M) if rot.endswith('superior') else np.nanmin(M), color=TEXTO, linestyle=ls,
                        linewidth=1.3, label=f'{rot} (faixa = menor e maior valor do ano)')
    ax4.axhline(0, color=GRADE, linewidth=0.8)
    ax4.set_xlabel('% do tempo em que o fluxo é maior ou igual ao valor')
    ax4.set_ylabel('MW')
    ax4.set_xlim(0, 100)
    ax4.set_title('Curva de permanência do fluxo (todas as horas x cenários do ano)', loc='left', fontsize=10)
    if ax4.get_legend_handles_labels()[0]:
        ax4.legend(loc='upper right', fontsize=7.5, frameon=False)
    ax5 = fig.add_subplot(gs[2, 1])
    if np.isfinite(fC).any():
        ax5.plot(PCT_PERM, fC, color=COR_FLUXO, linewidth=2)
        ax5.axhline(100, color=TEXTO, linestyle='--', linewidth=1.3)
        ax5.text(99, 101, '100% = no limite', ha='right', va='bottom', fontsize=8, color=TEXTO2)
        ax5.set_ylim(0, max(110, np.nanmax(fC) * 1.05))
    else:
        ax5.text(0.5, 0.5, 'soma sem limite no deck', ha='center', va='center', color=TEXTO2, transform=ax5.transAxes)
    ax5.set_xlim(0, 100)
    ax5.set_xlabel('% do tempo (todas as horas do ano) em que o carregamento é maior ou igual ao valor')
    ax5.set_ylabel('% do limite')
    ax5.set_title('Permanência do carregamento (fluxo ÷ limite do sentido do fluxo, hora a hora)', loc='left',
                  fontsize=10)
    for ax in (ax1, ax3, ax4, ax5):
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    pct_lim = 100 * lim.mean()
    sub = (f'{n_el} elementos · origem {" ".join(lado["uf_origem"]) or "—"} ({" ".join(lado["sub_origem"]) or "—"})'
           f' → destino {" ".join(lado["uf_destino"]) or "—"} ({" ".join(lado["sub_destino"]) or "—"}) · '
           f'no limite {pct_lim:.1f}% das horas · fluxo acima do limite {100 * acima.mean():.1f}% das horas'
           ).replace('.', ',')
    fig.suptitle(f'{s["nome"]} (soma de circuitos {s["codigo"]}) — {a.ano}', x=0.01, y=0.995, ha='left',
                 fontsize=14, fontweight='bold')
    fig.text(0.01, 0.968, sub, fontsize=9.5, color=TEXTO2)
    fig.text(0.01, 0.004, f'{n_cen} cenários. Fluxo positivo = sentido origem → destino da soma. No limite = '
             f'{criterio}; "acima do limite" = fluxo mais de 1% além do limite sem a restrição ativa (contado à '
             f'parte). Carregamento: horas com o fluxo no sentido sem limite contam como 0%. Vertimento: renovável '
             f'{TXT_GD} + hidro turbinável, por restrição elétrica (etapa 6); coincidência, não divisão exclusiva.', fontsize=7.5, color=TEXTO2, wrap=True)
    fig.subplots_adjust(left=0.06, right=0.82, top=0.945, bottom=0.05)
    fig.savefig(os.path.join(pasta, nome_arq(s) + '.png'), dpi=110)
    plt.close(fig)


def figura_resumo(a, somas, resumo, com_vert, n_cen, saida):
    """% das horas no limite (superior e inferior) e acima do limite por soma; vertimento coincidente."""
    com_lim = [j for j in range(len(somas)) if resumo[j]['limite_superior_max_MW'] != '' or
               resumo[j]['limite_inferior_min_MW'] != '']
    ordem = sorted(com_lim, key=lambda j: resumo[j]['pct_horas_no_limite_superior'] +
                   resumo[j]['pct_horas_no_limite_inferior'])
    if not ordem:
        return
    nomes = [somas[j]['nome'] for j in ordem]
    y = np.arange(len(ordem))
    ncol = 2 if com_vert else 1
    fig, axs = plt.subplots(1, ncol, figsize=(7.5 * ncol, 0.42 * len(ordem) + 2.2), squeeze=False)
    ax = axs[0, 0]
    sup = np.array([resumo[j]['pct_horas_no_limite_superior'] for j in ordem])
    inf = np.array([resumo[j]['pct_horas_no_limite_inferior'] for j in ordem])
    ac = np.array([resumo[j]['pct_horas_fluxo_acima_do_limite'] for j in ordem])
    ax.barh(y, sup, height=0.62, color=COR_LIM, edgecolor=FUNDO, linewidth=1, label='no limite superior')
    ax.barh(y, inf, left=sup, height=0.62, color='#f0a19f', edgecolor=FUNDO, linewidth=1, label='no limite inferior')
    ax.barh(y, ac, left=sup + inf, height=0.62, color=COR_ACIMA, edgecolor=FUNDO, linewidth=1,
            label='fluxo acima do limite (restrição não ativa)')
    for k in range(len(ordem)):
        t = sup[k] + inf[k] + ac[k]
        ax.text(t, k, f'  {sup[k] + inf[k]:.1f}%'.replace('.', ','), va='center', fontsize=8, color=TEXTO2)
    ax.set_yticks(y, nomes)
    ax.set_xlabel('% das horas do ano (todos os cenários)')
    ax.set_title('Horas com a soma no limite', loc='left', fontsize=10)
    ax.legend(loc='lower right', fontsize=8, frameon=False)
    ax.grid(axis='x', color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    if com_vert:
        ax = axs[0, 1]
        v = np.array([resumo[j]['vert_gargalo_lado_preso_no_limite_GWh'] for j in ordem])
        ax.barh(y, v, height=0.62, color=COR_LIM, edgecolor=FUNDO, linewidth=1)
        for k in range(len(ordem)):
            if v[k] > 0:
                ax.text(v[k], k, '  ' + _fmt(v[k]), va='center', fontsize=8, color=TEXTO2)
        ax.set_yticks(y, nomes)
        ax.set_xlabel(f'GWh no ano (média de {n_cen} cenários)')
        ax.set_title('Vertimento por restrição elétrica do lado preso nas horas com a soma no limite', loc='left', fontsize=10)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Somas de circuitos (restrições de intercâmbio do deck), {a.ano}', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    sem = [somas[j]['nome'] for j in range(len(somas)) if j not in com_lim]
    fig.text(0.01, 0.005, 'O vertimento coincidente não é exclusivo: várias somas podem estar no limite na mesma hora.' +
             (f' Fora do gráfico (sem limite no deck): {", ".join(sem)}.' if sem else ''),
             fontsize=7.5, color=TEXTO2, wrap=True)
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    fig.savefig(os.path.join(saida, 'resumo_somas.png'), dpi=130)
    plt.close(fig)


def figura_permanencia(a, somas, perm, saida, resumo=None, UB=None, LB=None):
    """Curvas de permanência do carregamento das somas com limite (uma por painel, mesma escala até 150%;
    o máximo de cada soma vai escrito no painel)."""
    com = [j for j in range(len(somas)) if np.isfinite(perm[j][1]).any()]
    sem = [somas[j]['nome'] for j in range(len(somas)) if j not in com]
    if not com:
        return
    n = len(com)
    nc = 4
    nl = int(np.ceil(n / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(16, 2.9 * nl + 1.3), squeeze=False, sharex=True)
    YMAX = 150
    for k in range(nl * nc):
        ax = axs[k // nc, k % nc]
        if k >= n:
            ax.axis('off')
            continue
        j = com[k]
        fC = perm[j][1]
        ax.set_title(somas[j]['nome'], loc='left', fontsize=9.5)
        ax.plot(PCT_PERM, np.minimum(fC, YMAX), color=COR_FLUXO, linewidth=1.8)
        ax.axhline(100, color=TEXTO, linestyle='--', linewidth=1)
        ax.set_ylim(0, YMAX * 1.04)
        mx = np.nanmax(fC)
        ax.text(99, YMAX * 0.97, f'máx. {mx:.0f}%', ha='right', va='top', fontsize=8, color=TEXTO2)
        if UB is not None:
            tem_s, tem_i = np.isfinite(UB[..., j]).any(), np.isfinite(LB[..., j]).any()
            sentido = ('limite nos 2 sentidos' if tem_s and tem_i else
                       'limite só no sentido origem → destino' if tem_s else 'limite só no sentido destino → origem')
            r = resumo[j]
            info = (f'{sentido}\nno limite {r["pct_horas_no_limite_superior"] + r["pct_horas_no_limite_inferior"]:.1f}% '
                    f'do ano · acima do limite {r["pct_horas_fluxo_acima_do_limite"]:.1f}%').replace('.', ',')
            ax.text(99, YMAX * 0.80, info, ha='right', va='top', fontsize=7, color=TEXTO2, zorder=5,
                    bbox=dict(boxstyle='round,pad=0.2', fc='white', ec='none', alpha=0.85))
        ax.set_xlim(0, 100)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        if k % nc == 0:
            ax.set_ylabel('% do limite')
        if k // nc == nl - 1 or k + nc >= n:
            ax.set_xlabel('% do tempo')
            ax.tick_params(labelbottom=True)
    fig.suptitle(f'Permanência do carregamento das somas de circuitos (fluxo ÷ limite do sentido do fluxo), {a.ano}',
                 x=0.01, ha='left', fontsize=13, fontweight='bold')
    nota = ('Cada curva: todas as horas x cenários do ano, do maior para o menor carregamento (fluxo ÷ limite do '
            'sentido do fluxo).\nNas somas com limite num sentido só, as horas com o fluxo no outro sentido contam como 0%. '
            f'Tracejado = 100% (no limite). Eixo cortado em {YMAX}%: o máximo de cada soma está escrito no painel.\n'
            '"No limite" = restrição ativa no SDDP (cmgsuc); "acima do limite" = fluxo mais de 1% além do limite sem a '
            'restrição ativa (o SDDP não impôs o limite nessa hora).')
    if sem:
        nota += f'\nSomas sem limite no deck (só fluxo, ver por_soma): {", ".join(sem)}.'
    fig.text(0.01, 0.005, nota, fontsize=8, color=TEXTO2)
    fig.tight_layout(rect=(0, 0.045, 1, 0.96))
    fig.savefig(os.path.join(saida, 'permanencia_somas.png'), dpi=120)
    plt.close(fig)


if __name__ == '__main__':
    main()
