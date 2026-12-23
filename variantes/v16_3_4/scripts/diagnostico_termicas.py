"""Diagnóstico das termelétricas nas horas com vertimento: geração do SDDP x geração mínima obrigatória.

Pergunta: quando há vertimento por restrição energética (sobra energia), a térmica que continua gerando está só no
mínimo obrigatório do deck ou gera acima dele? E quanto o requisito de reserva pode explicar?

Só dados do SDDP:
  gerter (.hdr/.bin)       geração de cada térmica, hora a hora e cenário a cenário
  gmme04??.dat             inflexibilidade de cada térmica, mês a mês e por patamar (geração mínima
                           obrigatória: nucleares, gás com take-or-pay, carvão...)
  ctermi??.dat / mtermi    GerMin e GerMax de cada térmica (o maior entre GerMin e a inflexibilidade vale
                           como mínimo obrigatório)
  hrbmap??.dat             patamar de cada hora (para a inflexibilidade por patamar)
  genctr.dat + genctr_h.dat  requisito de reserva hora a hora (restrição "Reserva": reserva das
                           hidrelétricas + geração das térmicas + reserva das baterias >= requisito), se houver
  gargalo_cmo\\vertimento_excesso_uf_horario.csv e vertimento_gargalo_uf_horario.csv (etapa 6): hora
                           com vertimento por restrição energética no SIN = mais de --limiar-sin MW (padrão 100)

Saídas em <caso>\\resultados_uf_v16_3_4\\diagnostico_termicas:
  termicas_resumo.csv        cada térmica: potência, mínimo obrigatório médio, geração média nas horas com
                             restrição energética e nas outras, MW médio acima do mínimo nas horas com restrição energética
  termicas_SIN_horario.csv   SIN por hora do dia: geração térmica, mínimo obrigatório, acima do mínimo e
                             requisito de reserva, nas horas com restrição energética e em todas as horas
  termicas_SIN_mensal.csv    o mesmo mês a mês
  termicas_SIN.png           por hora do dia e mês a mês, nas horas com vertimento por restrição energética
  termicas_acima_do_minimo.png  as térmicas que mais geram acima do mínimo nas horas com restrição energética

Uso:
  python diagnostico_termicas.py "<pasta do caso>" [--ano 2030] [--limiar-sin 100]
"""
import argparse
import csv
import glob
import os
import re
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agrega_saidas_uf import mes_ano                                            # noqa: E402
from gargalo_cmo import abrir, bloco                                            # noqa: E402
from gargalo_linhas import ler_horario_sddp                                     # noqa: E402
from graficos_uf import MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np              # noqa: E402

COR_MIN, COR_ACIMA, COR_RES, COR_TODAS = '#eda100', '#e34948', '#6250d6', '#52514e'


def br(x, c=0):
    if x is None or x != x:
        return '–'
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def _campos(cab):
    return [(m.group(0).strip('.!'), m.start(), m.end()) for m in re.finditer(r'\S+', cab)]


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# Deck
# ----------------------------------------------------------------------------
def cadastro_termicas(caso, ano):
    """(sis, cod) -> dict(nome, germin[12], germax[12]) com ctermi + mtermi valendo em cada mês do ano."""
    def ler(arq, mods):
        cab, data = None, None
        for ln in open(arq, encoding='latin-1'):
            ln = ln.rstrip('\n')
            if ln.startswith('MOD:'):
                d_, m_, a_ = (int(x) for x in ln.split()[1].split('/'))
                data = (a_, m_, d_)
                continue
            if ln.startswith('!'):
                cab = _campos(ln)
                continue
            if ln.startswith('$') or not ln.strip() or cab is None or not ln[:4].strip().isdigit():
                continue
            r = {n: ln[(cab[i - 1][2] if i else 0):b].strip() for i, (n, _, b) in enumerate(cab)}
            mods.append((data, r))
    cad = {}
    for arq in glob.glob(os.path.join(caso, 'ctermi??.dat')):
        sis, lst = arq[-6:-4], []
        ler(arq, lst)
        for _, r in lst:
            cad[(sis, int(r['Num']))] = dict(nome=r['Nombre'], germin=[_f(r.get('GerMin'))] * 12,
                                             germax=[_f(r.get('GerMax'))] * 12)
    for arq in glob.glob(os.path.join(caso, 'mtermi??.dat')):
        sis, lst = arq[-6:-4], []
        ler(arq, lst)
        for data, r in sorted(lst, key=lambda x: x[0] or (0, 0, 0)):
            d = cad.get((sis, int(r['Num'])))
            if d is None or data is None:
                continue
            for m in range(12):
                if data <= (ano, m + 1, 1):
                    if r.get('GerMin'):
                        d['germin'][m] = _f(r['GerMin'])
                    if r.get('GerMax'):
                        d['germax'][m] = _f(r['GerMax'])
    return cad


def inflexibilidade(caso, ano):
    """(sis, cod) -> matriz [12 meses x patamares] em MW (gmme04??.dat)."""
    out = {}
    for arq in glob.glob(os.path.join(caso, 'gmme04??.dat')):
        sis, pl = arq[-6:-4], None
        for ln in open(arq, encoding='latin-1'):
            if ln.startswith('****'):
                pl = int(ln.split()[2])
                continue
            p = ln.split()
            if len(p) == 14 and p[0].isdigit() and int(p[0]) == ano and pl is not None:
                blk = int(p[1]) - 1
                M = out.setdefault((sis, pl), np.zeros((12, 8)))
                M[:, blk] = [float(x) for x in p[2:]]
    return out


def patamares(caso, ano):
    """{mês: vetor com o patamar (0..) de cada hora} do hrbmap; sem o arquivo: None."""
    arqs = sorted(glob.glob(os.path.join(caso, 'hrbmap*.dat')))
    if not arqs:
        return None
    por = {}
    with open(arqs[0], encoding='latin-1') as f:
        for ln in f:
            p = ln.strip().split(',')
            if len(p) >= 4 and p[0].strip().isdigit() and int(p[0]) == ano:
                por.setdefault(int(p[1]), []).append((int(p[2]), int(p[3]) - 1))
    return {m: np.array([b for _, b in sorted(v)]) for m, v in por.items()}


def requisito_reserva(caso, ano):
    """{mês: vetor horário do requisito de reserva (MW)} da restrição genérica de reserva, ou None."""
    arq_c, arq_h = os.path.join(caso, 'genctr.dat'), os.path.join(caso, 'genctr_h.dat')
    if not (os.path.exists(arq_c) and os.path.exists(arq_h)):
        return None, None
    nome_res = None
    for ln in open(arq_c, encoding='latin-1'):
        p = ln.split(',')
        if len(p) > 3 and p[0].strip().isdigit() and p[2].strip() == '>=' and 'RESERV' in p[1].upper():
            nome_res = p[1].strip()
    if nome_res is None:
        return None, None
    b = open(arq_h, 'rb').read()
    pos, recs = 0, []
    while pos + 4 <= len(b):
        n = struct.unpack_from('<i', b, pos)[0]
        if n < 0 or pos + 8 + n > len(b) or b[pos + 4 + n:pos + 8 + n] != b[pos:pos + 4]:
            break
        recs.append(b[pos + 4:pos + 4 + n])
        pos += 8 + n
    try:
        ints = struct.unpack_from('<10i', recs[1], 0)
        n_est, n_cen, n_ag, mes_ini, ano_ini = ints[1], ints[2], ints[3], ints[8], ints[9]
        off = struct.unpack('<%di' % (len(recs[2]) // 4), recs[2])
        nomes = [r.decode('latin-1').strip() for r in recs[3:3 + n_ag]]
        v = np.frombuffer(b[pos:], '<f4')
        if len(v) != off[-1] * max(n_cen, 1) * n_ag:
            print('  AVISO: genctr_h.dat com tamanho inesperado: requisito de reserva fica de fora')
            return None, None
    except (struct.error, IndexError, ValueError):
        print('  AVISO: não consegui ler o genctr_h.dat: requisito de reserva fica de fora')
        return None, None
    j = next((k for k, n in enumerate(nomes) if n.upper() == nome_res.upper()), 0)
    out = {}
    for m in range(1, 13):
        e = (ano - ano_ini) * 12 + (m - mes_ini)
        if 0 <= e < n_est:
            blk = v[off[e] * n_cen * n_ag:off[e + 1] * n_cen * n_ag].reshape(n_cen, off[e + 1] - off[e], n_ag)
            out[m] = np.asarray(blk[0][:, j], dtype=np.float64)
    return (out or None), nome_res


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description='Térmicas nas horas com vertimento: geração x mínimo obrigatório.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--limiar-sin', type=float, default=100.0,
                   help='MW de vertimento por restrição energética no SIN para a hora contar como "com restrição energética" (padrão 100)')
    p.add_argument('--saida')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_4', 'diagnostico_termicas')
    os.makedirs(saida, exist_ok=True)

    print('Abrindo o gerter e lendo o deck (ctermi, mtermi, gmme04, hrbmap, genctr)...')
    ger = abrir(a.caso, 'gerter', obrigatorio=False)
    if ger is None:
        print('Sem gerter.hdr/.bin na pasta do caso: diagnóstico das térmicas não feito.')
        return
    estagios = [e for e in range(ger['n_estagios']) if mes_ano(ger, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = ger['n_cen']
    fg = 1000.0 if ger['unidade'].upper().startswith('GWH') else 1.0
    cad = cadastro_termicas(a.caso, a.ano)
    infl = inflexibilidade(a.caso, a.ano)
    pat = patamares(a.caso, a.ano)
    res, nome_res = requisito_reserva(a.caso, a.ano)
    print(f'  {len(cad)} térmicas no deck, {sum(1 for v in infl.values() if v.max() > 0)} com inflexibilidade em '
          f'{a.ano}; requisito de reserva: ' + (f'restrição "{nome_res}"' if res else 'não encontrado'))
    por_nome = {d['nome'].strip().upper(): k for k, d in cad.items()}
    chaves = [por_nome.get(n.strip().upper()) for n in ger['nomes']]
    sem = [n for n, k in zip(ger['nomes'], chaves) if k is None]
    if sem:
        print(f'  AVISO: {len(sem)} térmicas do gerter sem cadastro no deck (mínimo = 0): {", ".join(sem[:8])}')
    nT = len(ger['nomes'])

    # horas com vertimento por excesso no SIN (etapa 6)
    pasta_g = os.path.join(a.caso, 'resultados_uf_v16_3_4', 'gargalo_cmo')
    exc = None
    arq_x = os.path.join(pasta_g, 'vertimento_excesso_uf_horario.csv')
    if os.path.exists(arq_x):
        print('Lendo o vertimento por restrição energética da etapa 6...')
        d_, _ = ler_horario_sddp(arq_x)
        exc = {k: M.sum(axis=1) for k, M in d_.items()}
    else:
        print('  AVISO: sem gargalo_cmo\\vertimento_excesso_uf_horario.csv (rode a etapa 6): todas as horas juntas')

    # acumuladores: [hora do dia] e [mês], separando horas com excesso (1) e todas (0)
    A = {k: np.zeros((2, 24)) for k in ('ger', 'min', 'dentro', 'acima', 'res', 'n', 'exc')}
    B = {k: np.zeros((2, 12)) for k in A}
    U = {k: np.zeros((2, nT)) for k in ('ger', 'min', 'acima', 'n', 'n_acima')}
    gmax = np.zeros(nT)
    t0 = time.time()
    for e in estagios:
        mes = mes_ano(ger, e)[0]
        m = mes - 1
        for c in range(n_cen):
            G = bloco(ger, e, c) * fg                                       # horas x térmicas (MW)
            nh = G.shape[0]
            hd = np.arange(nh) % 24
            b_ = pat.get(mes) if pat else None
            if b_ is None or len(b_) != nh:
                b_ = np.zeros(nh, dtype=int)
            Mn = np.zeros((nh, nT))
            for j, k in enumerate(chaves):
                if k is None:
                    continue
                gm = cad[k]['germin'][m]
                fx = infl.get(k)
                v = fx[m][np.clip(b_, 0, fx.shape[1] - 1)] if fx is not None else np.zeros(nh)
                Mn[:, j] = np.maximum(v, gm)
                gmax[j] = max(gmax[j], cad[k]['germax'][m])
            acima = np.maximum(G - Mn, 0)                                  # por usina: o que passa do mínimo
            dentro = G - acima                                             # por usina: o que está dentro do mínimo
            R = res.get(mes) if res else None
            if R is not None and len(R) != nh:
                R = None
            x = exc.get((e, c)) if exc is not None else None
            xv = x if (x is not None and len(x) == nh) else np.zeros(nh)
            com = xv > a.limiar_sin
            for s_, mask in ((0, np.ones(nh, bool)), (1, com)):
                if not mask.any():
                    continue
                for k, vv in (('ger', G.sum(axis=1)), ('min', Mn.sum(axis=1)), ('acima', acima.sum(axis=1)),
                              ('dentro', dentro.sum(axis=1)),
                              ('res', R if R is not None else np.zeros(nh)), ('n', np.ones(nh)),
                              ('exc', xv)):
                    np.add.at(A[k][s_], hd[mask], vv[mask])
                    B[k][s_, m] += vv[mask].sum()
                U['ger'][s_] += G[mask].sum(axis=0)
                U['min'][s_] += Mn[mask].sum(axis=0)
                U['acima'][s_] += acima[mask].sum(axis=0)
                U['n'][s_] += mask.sum()
                U['n_acima'][s_] += (acima[mask] > 1).sum(axis=0)
        print(f'  {MESES[m]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- CSVs ------------------------------------------------------------------------------
    with np.errstate(invalid='ignore', divide='ignore'):
        med = {k: A[k] / A['n'] for k in A if k != 'n'}
        medm = {k: B[k] / B['n'] for k in B if k != 'n'}
    for nome_csv, Mx, eixo, rot in (('termicas_SIN_horario.csv', med, range(24), 'hora'),
                                    ('termicas_SIN_mensal.csv', medm, range(12), 'mes')):
        with open(os.path.join(saida, nome_csv), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow([rot, 'horas', 'geracao_termica_MW', 'minimo_obrigatorio_MW', 'geracao_dentro_do_minimo_MW',
                        'acima_do_minimo_MW', 'requisito_reserva_MW', 'vertimento_excesso_SIN_MW'])
            for s_, rot_s in ((1, 'com vertimento por restrição energética'), (0, 'todas')):
                for t in eixo:
                    if np.isfinite(Mx['ger'][s_, t]):
                        w.writerow([t + 1, rot_s] + [round(float(Mx[k][s_, t]), 1) for k in
                                                     ('ger', 'min', 'dentro', 'acima', 'res', 'exc')])
    linhas = []
    for j, n in enumerate(ger['nomes']):
        nn1, nn0 = U['n'][1][j], U['n'][0][j]
        linhas.append(dict(
            termica=n, sistema=chaves[j][0] if chaves[j] else '', potencia_MW=round(gmax[j], 1),
            minimo_obrigatorio_medio_MW=round(U['min'][0][j] / max(nn0, 1), 1),
            geracao_media_todas_as_horas_MW=round(U['ger'][0][j] / max(nn0, 1), 1),
            geracao_media_horas_com_excesso_MW=round(U['ger'][1][j] / nn1, 1) if nn1 else '',
            acima_do_minimo_horas_com_excesso_MW=round(U['acima'][1][j] / nn1, 1) if nn1 else '',
            pct_horas_com_excesso_acima_do_minimo=round(100 * U['n_acima'][1][j] / nn1, 1) if nn1 else '',
            acima_do_minimo_horas_com_excesso_GWh=round(U['acima'][1][j] / n_cen / 1000, 2)))
    linhas.sort(key=lambda r: -(r['acima_do_minimo_horas_com_excesso_GWh'] or 0))
    with open(os.path.join(saida, 'termicas_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)
    figura_sin(med, medm, saida, a.ano, a.limiar_sin, res is not None, exc is not None,
               100 * A['n'][1].sum() / max(A['n'][0].sum(), 1))
    figura_usinas(linhas, saida, a.ano)
    t1, t2 = B['ger'][1].sum(), B['acima'][1].sum()
    if t1 > 0:
        print(f'Horas com vertimento por restrição energética: térmica média {br(t1 / B["n"][1].sum())} MW, dos quais '
              f'{br(t2 / B["n"][1].sum())} MW acima do mínimo obrigatório ({br(100 * t2 / t1, 1)}%)')
    print(f'Fim em {time.time() - t0:.0f} s. Resultados em {saida}')


def figura_sin(med, medm, saida, ano, lim, tem_res, tem_exc, pct_exc):
    fig, axs = plt.subplots(2, 1, figsize=(15, 10))
    for ax, X, xs, rotx in ((axs[0], med, np.arange(1, 25), 'Hora do dia (1 = 00h-01h)'),
                            (axs[1], medm, np.arange(1, 13), 'Mês')):
        s_ = 1 if tem_exc else 0
        mn = X['dentro'][s_]
        ac = X['acima'][s_]
        ax.bar(xs, np.nan_to_num(mn), color=COR_MIN, width=0.8, label='geração dentro do mínimo obrigatório de cada '
                                                                       'usina (inflexibilidade / GerMin)')
        ax.bar(xs, np.nan_to_num(ac), bottom=np.nan_to_num(mn), color=COR_ACIMA, width=0.8, hatch='//',
               edgecolor=FUNDO, label='geração ACIMA do mínimo obrigatório')
        for i in range(len(xs)):
            t = np.nan_to_num(mn[i]) + np.nan_to_num(ac[i])
            if t > 0:
                ax.text(xs[i], t, f'{br(np.nan_to_num(ac[i]))}\n{br(t)}', ha='center', va='bottom', fontsize=6.5,
                        color=TEXTO2)
        ax.plot(xs, X['min'][s_], color=TEXTO, linewidth=1.6, linestyle='--', marker='o', markersize=3,
                label='mínimo obrigatório total (inflexibilidade do mês)')
        if tem_exc:
            ax.plot(xs, X['ger'][0], color=COR_TODAS, linewidth=1.3, linestyle=':', marker='.',
                    label='geração térmica em TODAS as horas (comparação)')
        if tem_res:
            ax.plot(xs, X['res'][s_], color=COR_RES, linewidth=2, marker='s', markersize=3,
                    label='requisito de reserva (genctr: reserva hidro + térmicas + baterias >=)')
        ax.set_xticks(xs, [str(x) for x in xs] if len(xs) == 24 else MESES)
        ax.set_xlabel(rotx)
        ax.set_ylabel('MW médio')
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        top = np.nanmax([np.nanmax(np.nan_to_num(mn) + np.nan_to_num(ac)),
                         np.nanmax(np.nan_to_num(X['res'][s_])) if tem_res else 0, 1])
        ax.set_ylim(0, top * 1.22)
        ax.legend(loc='upper left', fontsize=7.5, frameon=False, ncol=2)
    quais = f'nas horas com vertimento por RESTRIÇÃO ENERGÉTICA no SIN (> {lim:g} MW; {br(pct_exc, 1)}% das horas)' if tem_exc \
        else 'em todas as horas (sem os resultados da etapa 6)'
    axs[0].set_title(f'Por hora do dia, {quais}; números = MW acima do mínimo / total', loc='left', fontsize=10)
    axs[1].set_title(f'Mês a mês, {quais}', loc='left', fontsize=10)
    fig.suptitle(f'Termelétricas do SIN, {ano}: geração do SDDP x mínimo obrigatório do deck', x=0.01, ha='left',
                 fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(saida, 'termicas_SIN.png'), dpi=120)
    plt.close(fig)


def figura_usinas(linhas, saida, ano):
    rs = [r for r in linhas if (r['acima_do_minimo_horas_com_excesso_GWh'] or 0) > 0.01][:25][::-1]
    if not rs:
        return
    y = np.arange(len(rs))
    fig, axs = plt.subplots(1, 2, figsize=(17, 0.42 * len(rs) + 2.6), gridspec_kw=dict(width_ratios=[1.4, 1]))
    ax = axs[0]
    mn = np.array([r['minimo_obrigatorio_medio_MW'] for r in rs], dtype=float)
    gx = np.array([r['geracao_media_horas_com_excesso_MW'] or 0 for r in rs], dtype=float)
    ac = np.array([r['acima_do_minimo_horas_com_excesso_MW'] or 0 for r in rs], dtype=float)
    pot = np.array([r['potencia_MW'] for r in rs], dtype=float)
    ax.barh(y, gx - ac, color=COR_MIN, height=0.7, label='dentro do mínimo obrigatório')
    ax.barh(y, ac, left=gx - ac, color=COR_ACIMA, height=0.7, label='acima do mínimo')
    ax.scatter(pot, y, marker='|', s=180, color=TEXTO, label='potência (GerMax)')
    ax.scatter(mn, y, marker='d', s=25, color=TEXTO2, label='mínimo obrigatório médio do ano', zorder=5)
    for i in range(len(rs)):
        ax.text(max(gx[i], pot[i]), i, f'  {br(ac[i])} MW acima', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [f'{r["termica"]} ({r["sistema"]})' for r in rs], fontsize=8)
    ax.set_xlabel('MW médio nas horas com vertimento por restrição energética')
    ax.set_title('Geração nas horas com restrição energética: dentro e acima do mínimo obrigatório', loc='left', fontsize=10)
    ax.legend(loc='lower right', fontsize=7.5, frameon=False)
    ax = axs[1]
    pc = np.array([r['pct_horas_com_excesso_acima_do_minimo'] or 0 for r in rs], dtype=float)
    gw = np.array([r['acima_do_minimo_horas_com_excesso_GWh'] for r in rs], dtype=float)
    ax.barh(y, gw, color=COR_ACIMA, height=0.7)
    for i in range(len(rs)):
        ax.text(gw[i], i, f'  {br(gw[i], 1)} GWh · {br(pc[i], 0)}% das horas', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [r['termica'] for r in rs], fontsize=8)
    ax.set_xlim(0, max(gw.max() * 1.5, 1e-3))
    ax.set_xlabel('GWh no ano acima do mínimo, nas horas com restrição energética (média dos cenários)')
    ax.set_title('Energia acima do mínimo e % das horas com restrição energética em que gera acima', loc='left', fontsize=10)
    for ax in axs:
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Termelétricas que mais geram acima do mínimo obrigatório nas horas com vertimento por restrição energética, {ano}',
                 x=0.01, ha='left', fontsize=12.5, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(saida, 'termicas_acima_do_minimo.png'), dpi=120)
    plt.close(fig)


if __name__ == '__main__':
    main()
