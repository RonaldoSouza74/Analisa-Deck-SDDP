"""Raio-x (v16_3_3): o que aconteceu num mês, dia, hora e cenário, usina a usina. Nada aqui é média: é o valor do
SDDP naquele momento.

Mesma regra das etapas 14 e 20 (classificador.py), só com o deck e os resultados do SDDP. Hora 1 = 0h às 1h.

Quatro consultas, conforme a resposta em Hora e em Cenário (T = todos):
  hora 13, cenário 50    um momento;
  hora T,  cenário 50    as 24 horas do dia naquele cenário, cada hora detalhada (cerca de 1 minuto);
  hora 13, cenário T     o mesmo dia e hora em cada um dos 100 cenários (5 a 10 minutos);
  hora T,  cenário T     as 24 horas do dia em cada um dos 100 cenários (10 a 15 minutos).

Saídas (em <caso>\\resultados_uf_v16_3_5\\raio_x\\<ano>-<mês>-<dia>_...):
  resumo.txt        cada momento em palavras (num momento só ou no dia de um cenário, com a conta passo a passo da usina
                    que mais verteu em cada classe)
  figuras (.png)    raio_x.png, ou hora_01.png a hora_24.png, ou cenario_001.png a cenario_100.png
  As tabelas têm as colunas cenario e hora: no Excel, é só filtrar.
  usinas.csv        cada usina que verteu: MW, CMO da barra, queda, classe, elemento e a parcela de cada soma
  estados.csv       cada estado: carga, CMO (menor, mediana, maior) e o vertimento por classe
  somas.csv         cada soma de circuitos: fluxo, limite, custo marginal e o vertimento atribuído
  circuitos.csv     linhas e transformadores no limite separando preços, com o CMO nas duas pontas
  sin.csv           o SIN: CMO, carga, vertimento por classe e as somas no limite
  barras.csv        CMO e carga de todas as barras (só na consulta de um momento)
  cenarios.csv      o mesmo momento nos outros cenários (só na consulta de um momento; precisa da etapa 23)

Uso:
  python raio_x.py "<pasta do caso>" --ano 2036 --mes 6 --dia 24 --hora 9 --cenario 50     (--hora T, --cenario T)
  python raio_x.py "<pasta do caso>" --ano 2036        (pergunta o momento e repete até você teclar só Enter)
Para escolher o momento: cenarios_horas\\momentos_criticos.csv (etapa 23).
"""
import argparse
import csv
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import TOL_GARGALO, tol_gravada
from classificador import Classificador, CLS, ROT_CLS, COR_CLS, ROT_TIPO, I_EXC, I_OPE          # noqa: E402
from graficos_uf import MESES, TEXTO2, GRADE, plt                                               # noqa: E402

ROT_F = ['renovável', 'hidrelétrico turbinável']
COR_SOMA = ['#6250d6', '#2a78d6', '#1baf7a', '#eda100', '#c2185b', '#7a4b1e']


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def gravar(pasta, nome, cab, linhas):
    with open(os.path.join(pasta, nome), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(cab)
        w.writerows(linhas)


def r1(x, c=1):
    return '' if x != x else round(float(x), c)


def conta(C, R, i, somas):
    """A classificação do par i (usina numa hora) contada passo a passo."""
    u, h = C.usinas[R['p'][i]], R['h'][i]
    ref, queda, k = R['ref'][h], R['queda'][i], R['cls'][i]
    t = [f'{u["nome"]} ({u["tec"]}, {u["uf"]}), barra {u["barra"] or "não encontrada"}: verteu {br(R["v"][i], 1)} MW']
    if u['col'] < 0:
        t.append('   A barra da usina não tem CMO nos resultados: não dá para ver restrição elétrica pelo preço.')
    else:
        t.append(f'   Passo 1. CMO do SIN {br(ref, 1)}; CMO da barra {br(ref - queda, 1)}; queda de preço {br(queda, 1)} $/MWh.')
    if not R['g1'][i]:
        if k in (I_EXC, I_OPE):
            t.append(f'   Passo 2. A queda não passa de {C.tol:g} $/MWh: não há restrição elétrica. O CMO do SIN está '
                     f'{"até" if k == I_EXC else "acima de"} {C.lim_exc:g} $/MWh: {ROT_CLS[CLS[k]].lower()}.')
        else:
            t.append('   Passo 2. Usina fora da rede do deck, num estado do lado preso de uma soma no limite.')
        return t
    pc = [(-R['parc'][i, j], somas[j]) for j in range(C.S) if R['parc'][i, j] < -0.05]
    partes = [f'soma {n} {br(v, 1)}' for v, n in sorted(pc, reverse=True)]
    t.append('   Passo 2. De onde vem a queda: ' + ('; '.join(partes) + (f'; resto (circuitos e perdas) {br(R["resto"][i], 1)}.' if R['resto'][i] >= 0 else
                                  f'. Outros limites da rede empurram o preço para cima ({br(-R["resto"][i], 1)}).')
             if partes else 'nenhuma soma de circuitos baixou o preço desta barra.'))
    e = C.elems[R['elem'][i]]
    if 'dupla' in R and R['dupla'][i]:                     # v16_3_4
        t.append(f'   Passo 3. Soma de circuitos (efeito {br(R["ef_soma"][i], 1)}) e linha/trafo no limite (efeito '
                 f'{br(R["ef_rede"][i], 1)}) baixam o CMO da barra {C.tol:g} $/MWh ou mais: restrição dupla; elemento '
                 f'registrado: {e["rotulo"]}, o de maior efeito.')
    elif e['tipo'] in ('linha', 'trafo', 'cx_linha', 'cx_trafo'):
        t.append(f'   Passo 3. {e["rotulo"]} está no limite e prende a usina: {br(R["custo"][i], 1)} $/MWh entre as pontas.')
    elif e['tipo'] == 'soma':
        if C.regra_dupla:                                  # v16_3_4
            t.append(f'   Passo 3. A soma {e["nome"]} está no limite e baixa o CMO da barra em {br(R["ef_soma"][i], 1)} $/MWh; '
                     f'nenhuma linha ou trafo no limite baixa {C.tol:g} $/MWh ou mais.')
        else:
            t.append(f'   Passo 3. A maior causa é a soma {e["nome"]}, que está no limite' +
                     ('.' if R['prs'][i] else ': o preço separa num dos circuitos que fazem parte dela.'))
    elif e['tipo'] == 'sep':
        t.append(f'   Passo 3. Nenhum limite explica. O preço separa em {e["nome"]}, que não está no limite do deck: conferir.')
    else:
        t.append('   Passo 3. Nenhum circuito separa o preço: a diferença aparece aos poucos pela rede, como nas perdas.')
    t.append(f'   Resultado: {ROT_CLS[CLS[k]].lower()}.')
    return t


def momento(C, R, D, mes, dia, hora, cen, ativas, barras=False):
    """As tabelas, o resumo e os dados da figura de um momento. R: classificação do dia; D: carga do mês (horas x barras)."""
    e = C.estagios[mes]
    hm = (dia - 1) * 24 + hora - 1
    P, ref, D = R['P'], R['ref'], D[hm]
    somas = [s['nome'] for s in C.SC['somas']]
    ufs = C.ufs + ['??']
    sel = np.nonzero(R['h'] == hm)[0]
    sel = sel[np.argsort(-R['v'][sel])]
    hid, u = R['hid'], R['u']
    q0 = [cen, hora]
    tb = {}
    tb['usinas'] = (['cenario', 'hora', 'usina', 'tecnologia', 'uf', 'barra', 'vertimento_MW', 'cmo_sin', 'cmo_barra',
                     'queda_de_preco', 'classe', 'elemento', 'tipo_elemento'] + [f'parcela_{somas[j]}' for j in ativas] +
                    ['resto_da_queda'],
                    [q0 + [x['nome'], x['tec'], x['uf'], x['barra'], r1(R['v'][i], 3), r1(ref[hm], 2),
                           r1(ref[hm] - R['queda'][i], 2) if x['col'] >= 0 else '', r1(R['queda'][i], 2),
                           ROT_CLS[CLS[R['cls'][i]]], C.elems[R['elem'][i]]['nome'] if R['elem'][i] >= 0 else '',
                           ROT_TIPO[C.elems[R['elem'][i]]['tipo']] if R['elem'][i] >= 0 else ''] +
                     [r1(-R['parc'][i, j], 2) if R['g1'][i] else '' for j in ativas] +
                     [r1(R['resto'][i], 2) if R['g1'][i] else ''] for i in sel for x in [C.usinas[R['p'][i]]]])
    M = np.zeros((2, len(ufs), len(CLS)))
    np.add.at(M, (hid[sel], u[sel], R['cls'][sel]), R['v'][sel])
    cab_v = [f'{f_}_{c}_MW' for f_ in ('ren', 'hid') for c in ['total'] + CLS]
    uf_col = np.array([C.uf_barra[C.cmg['nomes'][j]] for j in C.ca])
    linhas = []
    for k, uf in enumerate(ufs):
        js = C.ca[uf_col == uf]
        if len(js):
            pr = P[hm, js]
            linhas.append(q0 + [uf, r1(D[js].sum()), r1(pr.min(), 2), r1(np.median(pr), 2), r1(pr.max(), 2)] +
                          [r1(x) for f_ in (0, 1) for x in (M[f_, k].sum(), *M[f_, k])])
    tb['estados'] = (['cenario', 'hora', 'uf', 'carga_MW', 'cmo_menor', 'cmo_mediana', 'cmo_maior'] + cab_v, linhas)
    if barras:
        tb['barras'] = (['barra', 'uf', 'cmo', 'queda_em_relacao_ao_sin', 'carga_MW'],
                        [[C.cmg['nomes'][j], C.uf_barra[C.cmg['nomes'][j]], r1(P[hm, j], 2), r1(ref[hm] - P[hm, j], 2),
                          r1(D[j], 2)] for j in C.ca])
    F = bloco_hora(C.SC['fl'], e, cen - 1, hm)[C.SC['cf']]
    b = C.SC['mapa'][mes][hm]
    vs = np.zeros(len(C.elems))
    k = sel[R['elem'][sel] >= 0]
    np.add.at(vs, R['elem'][k], R['v'][k])
    tb['somas'] = (['cenario', 'hora', 'soma', 'fluxo_MW', 'limite_inferior_MW', 'limite_superior_MW', 'no_limite',
                    'custo_marginal_$/MWh', 'vertimento_atribuido_MW'],
                   [q0 + [somas[j], r1(F[j]), r1(C.SC['LB'][mes - 1][b][j]), r1(C.SC['UB'][mes - 1][b][j]),
                          'superior' if R['nsup'][hm, j] else 'inferior' if R['ninf'][hm, j] else '',
                          r1(abs(R['NU'][hm, j]), 2), r1(vs[C.base_soma + j])] for j in range(C.S)])
    L = R['LIM']
    a0, a1 = L['ini'][hm], L['ini'][hm + 1]
    fluxo = {t: bloco_hora(ci['h'], e, cen - 1, hm) for t, ci in C.CI.items()}
    linhas = []
    for q in sorted(range(a0, a1), key=lambda q: (-vs[L['E'][q]], -L['C'][q])):
        i = L['E'][q]
        t, ci = [x for x in C.CI.items() if x[1]['base'] <= i][-1]
        kk = i - ci['base']
        x = C.elems[i]
        linhas.append(q0 + [x['nome'], ROT_TIPO[x['tipo']], x['uf_de'], x['uf_para'], r1(fluxo[t][ci['cols'][kk]]),
                            r1(ci['lim'][kk]), r1(P[hm, ci['cde'][kk]], 2), r1(P[hm, ci['cpa'][kk]], 2), r1(L['C'][q], 2),
                            r1(vs[i])])
    tb['circuitos'] = (['cenario', 'hora', 'circuito', 'tipo', 'uf_de', 'uf_para', 'fluxo_MW', 'limite_MW', 'cmo_de', 'cmo_para',
                        'diferenca_de_cmo', 'vertimento_atribuido_MW'], linhas)
    aqui = [j for j in range(C.S) if abs(R['NU'][hm, j]) > 1e-6]
    tb['sin'] = (['cenario', 'hora', 'cmo_sin', 'carga_MW', 'somas_no_limite'] + cab_v,
                 [q0 + [r1(ref[hm], 2), r1(D.sum()), ' '.join(somas[j] for j in aqui)] +
                  [r1(x) for f_ in (0, 1) for x in (M[f_].sum(), *M[f_].sum(axis=0))]])
    quando = f'{dia} de {MESES[mes - 1]}/{C.ano}, hora {hora} (das {hora - 1}h às {hora}h), cenário {cen}'
    T = [f'RAIO-X: {quando}', '', f'CMO do SIN: {br(ref[hm], 1)} $/MWh. Carga: {br(D.sum())} MW.']
    for f_ in (0, 1):
        t = M[f_].sum()
        T.append(f'Vertimento {ROT_F[f_]}: {br(t)} MW' + (' = ' + '; '.join(
            f'{ROT_CLS[c].lower()} {br(M[f_, :, q].sum())}' for q, c in enumerate(CLS) if M[f_, :, q].sum() >= 0.5)
            if t >= 0.5 else ''))
    T += ['', 'Somas de circuitos no limite:'] + ([f'   {somas[j]}: custo marginal {br(abs(R["NU"][hm, j]), 1)} $/MWh; '
                                                   f'vertimento atribuído {br(vs[C.base_soma + j])} MW' for j in aqui] or ['   nenhuma'])
    T.append(f'Linhas e transformadores no limite separando preços: {a1 - a0} (circuitos.csv)')
    curto = list(T)
    T += ['', 'A usina que mais verteu em cada classe e fonte:']
    for f_ in (0, 1):
        for q in range(5):
            s = sel[(hid[sel] == f_) & (R['cls'][sel] == q)]
            if len(s):
                T += [''] + conta(C, R, s[0], somas)
    return dict(tb=tb, T=T, curto=curto, quando=quando, M=M, sel=sel)


def raio_x(C, pasta_res, mes, dia, hora, cen):
    """hora e cen: número, ou None = todos."""
    e = C.estagios[mes]
    nd = (C.cmg['horas'][e + 1] - C.cmg['horas'][e]) // 24
    if not (1 <= dia <= nd and (hora is None or 1 <= hora <= 24) and (cen is None or 1 <= cen <= C.n_cen)):
        raise ValueError(f'momento fora dos dados (o mês tem {nd} dias; horas de 1 a 24; cenários de 1 a {C.n_cen})')
    horas = [hora] if hora else list(range(1, 25))
    cens = [cen] if cen else list(range(1, C.n_cen + 1))
    pasta = os.path.join(pasta_res, 'raio_x', f'{C.ano}-{mes:02d}-{dia:02d}_' + (f'h{hora:02d}' if hora else '24horas') +
                         (f'_cen{cen:03d}' if cen else '_todos_cenarios'))
    os.makedirs(pasta, exist_ok=True)
    somas = [s['nome'] for s in C.SC['somas']]
    ufs = C.ufs + ['??']
    unico = bool(hora and cen)
    MC = None
    arq = os.path.join(pasta_res, 'cenarios_horas', 'base', f'mes_{mes:02d}.npz')
    if cen and os.path.exists(arq) and tol_gravada(os.path.dirname(arq)) == C.tol:
        with np.load(arq) as z:
            MC, rc = z['MW'][:, (dia - 1) * 24:dia * 24].sum(axis=3), z['REF'][:, (dia - 1) * 24:dia * 24]   # cen, hora, fonte, cls
    D = None
    arqs, W = {}, {}
    resumo, t0 = [], time.time()
    try:
        for i, c in enumerate(cens):
            R = C.classificar(mes, c - 1, range((dia - 1) * 24, dia * 24))
            R['hid'] = C.eh_hid[R['p']].astype(int)
            R['u'] = np.where(C.u[R['p']] < 0, len(C.ufs), C.u[R['p']])
            if D is None:
                D = C.carga.matriz(e, 0) if C.carga.dem['n_cen'] == 1 else None
            Dc = D if D is not None else C.carga.matriz(e, c - 1)
            H = np.zeros((24, 2, len(CLS)))
            np.add.at(H, (R['h'] - (dia - 1) * 24, R['hid'], R['cls']), R['v'])
            rd = R['ref'][(dia - 1) * 24:dia * 24]
            ativas = ([j for j in range(C.S) if abs(R['NU'][(dia - 1) * 24 + hora - 1, j]) > 1e-6] if unico else list(range(C.S)))
            pior = None
            for h in horas:
                m = momento(C, R, Dc, mes, dia, h, c, ativas, barras=unico)
                for nome, (cab, linhas) in m['tb'].items():
                    if nome not in W:
                        arqs[nome] = open(os.path.join(pasta, nome + '.csv'), 'w', encoding='utf-8-sig', newline='')
                        W[nome] = csv.writer(arqs[nome])
                        W[nome].writerow(cab)
                    W[nome].writerows(linhas)
                resumo += (m['T'] if cen else m['curto']) + ([] if unico else ['', '-' * 100, ''])
                if cen:
                    figura(os.path.join(pasta, 'raio_x.png' if hora else f'hora_{h:02d}.png'), m['quando'], C, R, m['M'], H, rd, h,
                           m['sel'], ufs, somas, None if MC is None else MC[:, h - 1], c)
                elif pior is None or m['M'].sum() > pior[0]['M'].sum():
                    pior = (m, h)
            if not cen:                       # todos os cenários: uma figura por cenário (na hora pedida ou na de maior vertimento)
                m, h = pior
                figura(os.path.join(pasta, f'cenario_{c:03d}.png'), m['quando'] + ('' if hora else ' (a de maior vertimento do dia)'),
                       C, R, m['M'], H, rd, h, m['sel'], ufs, somas, None, c)
                if (i + 1) % 5 == 0 or i == 0:
                    dt = time.time() - t0
                    print(f'  cenário {c} de {len(cens)}; faltam ~{dt / (i + 1) * (len(cens) - i - 1) / 60:.0f} min', flush=True)
            if unico and MC is not None:
                gravar(pasta, 'cenarios.csv', ['cenario', 'cmo_sin'] + [f'{f_}_{k}_MW' for f_ in ('ren', 'hid')
                                                                          for k in ['total'] + CLS],
                       [[k + 1, r1(rc[k, hora - 1], 2)] + [r1(x) for f_ in (0, 1) for x in (MC[k, hora - 1, f_].sum(),
                                                                                         *MC[k, hora - 1, f_])]
                        for k in range(len(MC))])
            if cen and not hora:
                ren, hdr = H[:, 0].sum(axis=1), H[:, 1].sum(axis=1)
                print(f'\n{dia} de {MESES[mes - 1]}/{C.ano}, cenário {cen}, hora a hora (MW, valores do momento):')
                print('  hora   CMO do SIN   renovável   hidrelétrico   somas no limite')
                for h in range(24):
                    s = ' '.join(somas[j] for j in range(C.S) if abs(R['NU'][(dia - 1) * 24 + h, j]) > 1e-6)
                    print(f'  {h + 1:>4} {br(rd[h], 1):>12} {br(ren[h]):>11} {br(hdr[h]):>14}   {s}')
    finally:
        for f in arqs.values():
            f.close()
    with open(os.path.join(pasta, 'resumo.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(resumo) + '\n')
    if unico:
        print('\n' + '\n'.join(m['curto']))
    print(f'\nArquivos em {pasta}')
    return pasta


def bloco_hora(h, e, c, hm):
    """Uma hora só (linha de agentes) do .bin."""
    nc = h.get('n_cen_arq', h['n_cen'])
    i = (h['horas'][e] * nc + min(c, nc - 1) * (h['horas'][e + 1] - h['horas'][e]) + hm) * h['n_agentes']
    return np.asarray(h['dados'][i:i + h['n_agentes']], float)


def _eixo(ax, lado='y'):
    ax.grid(axis=lado, color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    getattr(ax, f'{lado}axis').set_major_formatter(lambda v, _: br(v))


def figura(arq, quando, C, R, M, H, rd, hora, sel, ufs, somas, MC, cen):
    from _base import OCULTAR_CONEXAO_REN
    if OCULTAR_CONEXAO_REN:             # v16_3_5: sem a conexão das renováveis na figura (os CSVs têm tudo)
        kc = CLS.index('conexao')
        M, H = M.copy(), H.copy()
        M[0, :, kc] = 0
        H[:, 0, kc] = 0
        if MC is not None:
            MC = MC.copy()
            MC[:, 0, kc] = 0
    u = R['u']
    hs = np.arange(1, 25)
    fig, axs = plt.subplots(2, 3, figsize=(20, 11))
    for f_, ax in ((0, axs[0, 0]), (1, axs[1, 0])):
        ax.axvspan(hora - 0.5, hora + 0.5, color='#2a78d6', alpha=0.13, linewidth=0)
        base = np.zeros(24)
        for q, c in enumerate(CLS):
            ax.bar(hs, H[:, f_, q], bottom=base, color=COR_CLS[c], label=ROT_CLS[c] if np.any(H[:, f_, q]) else None,
                   width=0.85, linewidth=0)
            base += H[:, f_, q]
        ax.set_xticks(hs, [str(h) for h in hs], fontsize=8)
        ax.set_ylim(0, max(base.max() * (1.28 if f_ == 0 else 1.05), 1))
        ax.set_title(f'O dia inteiro: vertimento {ROT_F[f_]} (MW)', loc='left', fontsize=10.5)
        _eixo(ax)
    axs[0, 0].legend(fontsize=8, frameon=False, ncol=2, loc='upper left')
    # estados no momento
    ax = axs[0, 1]
    t = M.sum(axis=(0, 2))
    o = [k for k in np.argsort(-t)[:12] if t[k] >= 0.5][::-1]
    esq = np.zeros(len(o))
    for q, c in enumerate(CLS):
        v = M[:, o, q].sum(axis=0) if o else esq
        ax.barh(range(len(o)), v, left=esq, color=COR_CLS[c], height=0.72, linewidth=0)
        esq = esq + v
    for i in range(len(o)):
        ax.text(esq[i], i, f' {br(esq[i])}', va='center', fontsize=8, color=TEXTO2)
    ax.set_yticks(range(len(o)), [ufs[k] for k in o])
    ax.set_xlim(0, max(esq.max() * 1.12, 1) if o else 1)
    ax.set_title(f'Hora {hora}: estados que mais verteram (MW, renovável + hidrelétrico)', loc='left', fontsize=10.5)
    _eixo(ax, 'x')
    # queda de preço em parcelas, média das usinas presas de cada estado (ponderada pelo MW)
    ax = axs[1, 1]
    g = sel[R['g1'][sel]]
    vu = np.bincount(u[g], weights=R['v'][g], minlength=len(ufs))
    o = [k for k in np.argsort(-vu)[:10] if vu[k] >= 0.5][::-1]
    if o:
        Q = np.zeros((len(o), C.S + 1))
        for i, k in enumerate(o):
            s = g[u[g] == k]
            w = R['v'][s] / R['v'][s].sum()
            Q[i, :C.S], Q[i, C.S] = -(R['parc'][s] * w[:, None]).sum(axis=0), (R['queda'][s] * w).sum()
        Q[:, C.S] -= Q[:, :C.S].sum(axis=1)
        js = [j for j in np.argsort(-np.abs(Q[:, :C.S]).sum(axis=0)) if np.abs(Q[:, j]).max() >= 0.5][:6]
        outras = Q[:, [j for j in range(C.S) if j not in js]].sum(axis=1)
        pos, neg = np.zeros(len(o)), np.zeros(len(o))
        for rot, v, cor in [(f'soma {somas[j]}', Q[:, j], COR_SOMA[i]) for i, j in enumerate(js)] + \
                [('circuitos no limite, perdas e outros', Q[:, C.S] + outras, '#b9b7ac')]:
            ax.barh(range(len(o)), v, left=np.where(v >= 0, pos, neg), color=cor, height=0.72, label=rot, linewidth=0)
            pos, neg = pos + np.clip(v, 0, None), neg + np.clip(v, None, 0)
        ax.axvline(0, color='#555555', linewidth=0.8)
        ax.set_yticks(range(len(o)), [f'{ufs[k]} ({br(vu[k])} MW)' for k in o], fontsize=8.5)
        ax.legend(fontsize=8, frameon=False, loc='upper center', bbox_to_anchor=(0.5, -0.07), ncol=3)
        _eixo(ax, 'x')
    else:
        ax.text(0.5, 0.5, 'Nenhuma usina com queda de preço nesta hora', ha='center', transform=ax.transAxes, color=TEXTO2)
        ax.axis('off')
    ax.set_title('Por que o preço caiu nas usinas com restrição elétrica: parcelas da queda ($/MWh)', loc='left', fontsize=10.5)
    # CMO do SIN no dia
    ax = axs[0, 2]
    ax.axvspan(hora - 0.5, hora + 0.5, color='#2a78d6', alpha=0.13, linewidth=0)
    ax.plot(hs, rd, color='#123f7a', linewidth=2, marker='o', markersize=4)
    ax.axhline(C.lim_exc, color='#8a8984', linestyle='--', linewidth=1)
    ax.text(24.4, C.lim_exc, f'{C.lim_exc:g}: até aqui, restrição energética', fontsize=8, ha='right', va='bottom', color=TEXTO2)
    ax.set_xticks(hs, [str(h) for h in hs], fontsize=8)
    ax.set_title('O dia inteiro: CMO do SIN ($/MWh)', loc='left', fontsize=10.5)
    _eixo(ax)
    # mesmo momento nos outros cenários
    ax = axs[1, 2]
    if MC is not None:
        base = np.zeros(len(MC))
        for q, c in enumerate(CLS):
            ax.bar(range(1, len(MC) + 1), MC[:, 0, q], bottom=base, color=COR_CLS[c], width=0.9, linewidth=0)
            base += MC[:, 0, q]
        ax.axvspan(cen - 0.5, cen + 0.5, color='#2a78d6', alpha=0.25, linewidth=0)
        ax.set_xlim(0, len(MC) + 1)
        ax.set_xlabel('Cenário (faixa azul = o escolhido)', fontsize=9)
        ax.set_title('O mesmo dia e hora nos outros cenários: renovável (MW)', loc='left', fontsize=10.5)
        _eixo(ax)
    else:
        ax.axis('off')
        ax.text(0.5, 0.5, 'A comparação com os outros cenários aparece na consulta\nde um cenário, depois de rodar a etapa 23 (cenarios_horas)', ha='center',
                transform=ax.transAxes, color=TEXTO2)
    fig.suptitle(f'Raio-x: {quando}', x=0.01, ha='left', fontsize=14, fontweight='bold')
    fig.text(0.01, 0.008, 'Faixa azul = hora escolhida. Classificação das etapas 14 e 20. Hora 1 = 0h às 1h.', fontsize=8.5,
             color=TEXTO2)
    fig.tight_layout(rect=(0, 0.02, 1, 0.96))
    fig.savefig(arq, dpi=100 if os.path.basename(arq) == 'raio_x.png' else 80)
    plt.close(fig)


def perguntar(rot, lo, hi, todos=None):
    """Número de lo a hi; 'T' = todos (devolve 'T'), se `todos` for dado; só Enter = None."""
    while True:
        t = input(f'{rot} ({lo} a {hi}{f", ou T = {todos}" if todos else ""}): ').strip().upper()
        if not t:
            return None
        if todos and t in ('T', 'TODAS', 'TODOS'):
            return 'T'
        if t.isdigit() and lo <= int(t) <= hi:
            return int(t)
        print(f'   Digite um número de {lo} a {hi}{", ou T" if todos else ""}, ou só Enter para sair.')


def ou_todos(t):
    return 'T' if t.strip().upper() in ('T', 'TODAS', 'TODOS') else int(t)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    for k in ('mes', 'dia'):
        p.add_argument(f'--{k}', type=int)
    p.add_argument('--tolerancia', type=float, help='$/MWh (padrão: a da última rodada; sem ela, 3)')
    p.add_argument('--hora', type=ou_todos, help='1 a 24, ou T = as 24 horas do dia')
    p.add_argument('--cenario', type=ou_todos, help='número do cenário, ou T = todos')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    dado = [a.mes, a.dia, a.hora, a.cenario]
    if any(x is not None for x in dado) and None in dado:
        p.error('informe os quatro: --mes --dia --hora --cenario (ou nenhum, para ele perguntar)')
    print('Preparando a rede e as usinas (menos de um minuto)...')
    res = os.path.join(caso, 'resultados_uf_v16_3_5')
    tol = a.tolerancia or tol_gravada(res) or TOL_GARGALO        # a da última rodada do rodar_tudo
    C = Classificador(caso, a.ano, tol=tol)
    print(f'Tolerância para restrição elétrica: {tol:g} $/MWh' + ('' if a.tolerancia else ' (a mesma da última rodada; sem rodada, 3)'))
    if None not in dado:
        if a.mes not in C.estagios:
            sys.exit(f'ERRO: mês {a.mes} fora dos dados')
        try:
            raio_x(C, res, *[None if x == 'T' else x for x in dado])
        except ValueError as er:
            sys.exit(f'ERRO: {er}')
        return
    while True:
        print('\nEscolha o momento (só Enter sai):')
        resp = []
        for rot, lo, hi, todos in (('Mês', min(C.estagios), max(C.estagios), None), ('Dia', 1, None, None),
                                   ('Hora', 1, 24, 'as 24 horas do dia'), ('Cenário', 1, C.n_cen, f'todos os {C.n_cen}')):
            if hi is None:
                e = C.estagios[resp[0]]
                hi = (C.cmg['horas'][e + 1] - C.cmg['horas'][e]) // 24
            x = perguntar(rot, lo, hi, todos)
            if x is None:
                return
            resp.append(x)
        resp = [None if x == 'T' else x for x in resp]
        pasta = raio_x(C, res, *resp)
        if os.name == 'nt':
            os.startfile(pasta)


if __name__ == '__main__':
    main()
