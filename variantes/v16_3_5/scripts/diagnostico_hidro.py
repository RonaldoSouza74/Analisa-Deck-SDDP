"""Diagnóstico das hidrelétricas que mais vertem água turbinável (envetu).

Para as usinas com mais vertimento turbinável no ano (--usinas, padrão 12), hora a hora e cenário a
cenário, só com saídas do SDDP:
  envetu   energia vertida turbinável (água que passou pelo vertedouro com turbina disponível)
  gerhid   geração;  pothid  potência disponível (se existir)
  qturbi / qverti   vazão turbinada e vertida (m3/s, se existirem)
  cmgbus   CMO da barra da usina;  CMO do SIN da etapa 6 (gargalo_cmo\\cmo_uf_horario.csv, coluna SIN)
e do deck: turbinamento máximo (QMax) e potência (chidro/mhidro), defluência mínima (Min.V+T),
retirada de água (riegme, ex.: hidrograma de Belo Monte), restrições de geração (resger, genctr) e
limites de defluência em função do volume (genctr_int_terms) que citam a usina.

Pergunta que responde: a usina verte com turbina livre (geração abaixo da potência disponível)? Em
que meses e horas? Com o CMO do SIN baixo (sobra energia: restrição energética) ou alto (o sistema precisava da
energia: a água é liberada por alguma regra = restrição operativa)? E que regras do deck citam a usina.

Saídas em <caso>\\resultados_uf_v16_3_5\\diagnostico_hidro:
  diagnostico_hidro_resumo.csv    por usina: GWh vertidos e gerados, % das horas vertendo, % delas com
                                  turbina livre, CMO da barra e do SIN quando verte, % do vertimento com
                                  o CMO do SIN acima do limite, QMax e potência do deck, regras do deck
  diagnostico_hidro_mensal.csv, diagnostico_hidro_horario.csv   o mesmo por mês e por hora do dia
  diagnostico_hidro_resumo.png    as usinas lado a lado
  por_usina\\hidro_<usina>.png    por hora do dia e mês a mês

Uso:
  python diagnostico_hidro.py "<pasta do caso>" [--ano 2030] [--usinas 12] [--limite-excesso 20]
Rode antes a etapa 6 (gargalo_cmo) para ter o CMO do SIN; sem ela, só o CMO da barra.
"""
import argparse
import csv
import glob
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base                                                    # noqa: E402
from agrega_saidas_uf import mes_ano                                            # noqa: E402
from gargalo_cmo import abrir, bloco, mapear_usinas                              # noqa: E402
from gargalo_linhas import ler_horario_sddp                                     # noqa: E402
from graficos_uf import MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np              # noqa: E402

COR_GER, COR_POT, COR_VERT, COR_Q, COR_SIN, COR_BAR = '#2a78d6', '#9fc3ee', '#eb6834', '#1baf7a', TEXTO, '#e34948'


def br(x, c=0):
    if x is None or x != x:
        return '–'
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def nome_arq(n):
    return re.sub(r'[^A-Za-z0-9_-]+', '_', n.strip()).strip('_') or 'usina'


# ----------------------------------------------------------------------------
# Deck: QMax, potência, defluência mínima e regras que citam a usina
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


def cadastro_hidro(caso, ano, mes=1):
    """nome -> dict(sis, cod, qmax, pot, minvt) valendo em mes/ano (chidro + mhidro)."""
    base, por_cod = {}, {}
    for arq in glob.glob(os.path.join(caso, 'chidro??.dat')):
        sis, cab = arq[-6:-4], None
        for ln in open(arq, encoding='latin-1'):
            ln = ln.rstrip('\n')
            if ln.startswith('!'):
                cab = _campos(ln)
                continue
            if ln.startswith('$') or not ln.strip() or cab is None or not ln[:4].strip().isdigit():
                continue
            r = _linha(ln, cab)
            d = dict(sis=sis, cod=int(r['NUM']), nome=r['Nombre'], qmax=_f(r.get('QMax')), pot=_f(r.get('Pot')),
                     minvt=_f(r.get('Min.V+T')))
            base[r['Nombre'].upper()] = d
            por_cod[(sis, int(r['NUM']))] = d
    for arq in glob.glob(os.path.join(caso, 'mhidro??.dat')):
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
            if ln.startswith('$') or not ln.strip() or cab is None or data is None or data > (ano, mes, 1):
                continue
            r = _linha(ln, cab)
            d = base.get(r.get('Nombre', '').upper())
            if d is None:
                continue
            for k_, c_ in (('qmax', 'QMax'), ('pot', 'Pot'), ('minvt', 'Min.V+T')):
                if r.get(c_):
                    d[k_] = _f(r[c_])
    return base, por_cod


def regras_do_deck(caso, ano, por_cod):
    """nome da usina (maiúsculas) -> lista de textos curtos das regras do deck que a citam."""
    regras = {}

    def add(n, t):
        regras.setdefault(n.strip().upper(), [])
        if t not in regras[n.strip().upper()]:
            regras[n.strip().upper()].append(t)
    for arq in glob.glob(os.path.join(caso, 'resger??.dat')):
        sis, nome_r = arq[-6:-4], ''
        for ln in open(arq, encoding='latin-1'):
            if ln.startswith('NUM:'):
                nome_r = ln[13:37].strip()
                continue
            p = ln.split()
            if len(p) == 3 and p[2] == 'H' and p[1].isdigit():
                d = por_cod.get((sis, int(p[1])))
                if d:
                    add(d['nome'], f'restrição de geração "{nome_r}" (resger)')
    arq = os.path.join(caso, 'genctr.dat')
    if os.path.exists(arq):
        nome_c = ''
        for ln in open(arq, encoding='latin-1'):
            p = ln.rstrip('\n').split(',')
            if len(p) > 3 and p[0].strip().isdigit() and p[2].strip() in ('>=', '<=', '='):
                nome_c = f'{p[1].strip()} {p[2].strip()}'
            elif len(p) >= 4 and p[2].strip().startswith('H') and nome_c:
                add(p[0], f'restrição genérica "{nome_c}" ({p[2].strip()}) (genctr)')
    arq = os.path.join(caso, 'genctr_int_terms.dat')
    if os.path.exists(arq):
        for ln in open(arq, encoding='latin-1'):
            p = ln.rstrip('\n').split(',')
            if len(p) >= 6 and p[0].strip().isdigit() and p[3].strip() == 'HOutf':
                add(p[1], f'defluência {"máxima" if "<" in p[5] else "mínima"} em função do volume (genctr_int)')
    for arq in glob.glob(os.path.join(caso, 'riegme??.dat')):
        nome_r = ''
        for ln in open(arq, encoding='latin-1'):
            if ln.startswith('NUM:'):
                nome_r = ln[9:31].strip()
                continue
            if ln[:4].strip() == str(ano):
                vals = [_f(ln[4 + 6 * k:10 + 6 * k]) for k in range(12)]     # 12 meses, 6 colunas cada
                if max(vals) > 0 and nome_r:
                    cs_ = 0 if max(vals) >= 10 else 2
                    add(nome_r, f'retirada de água de {br(min(vals), cs_)} a {br(max(vals), cs_)} m³/s no ano '
                                '(riegme: irrigação/hidrograma)')
    # genctr: junta as variáveis da mesma restrição numa linha só
    for n, lst in regras.items():
        junt, outras = {}, []
        for t in lst:
            m_ = re.match(r'restrição genérica "(.*)" \((\w+)\) \(genctr\)', t)
            if m_:
                junt.setdefault(m_.group(1), []).append(m_.group(2))
            else:
                outras.append(t)
        regras[n] = [f'restrição genérica "{k}" ({", ".join(v)}) (genctr)' for k, v in junt.items()] + outras
    return regras


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description='Diagnóstico das hidrelétricas que mais vertem água turbinável.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--usinas', type=int, default=12, help='quantas usinas analisar (as de maior vertimento)')
    p.add_argument('--limite-excesso', type=float, default=20.0,
                   help='CMO do SIN ($/MWh) até o qual o vertimento é restrição energética; acima, restrição operativa')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_5', 'diagnostico_hidro')
    os.makedirs(os.path.join(saida, 'por_usina'), exist_ok=True)
    lim = a.limite_excesso

    print('Abrindo as saídas do SDDP...')
    env = abrir(a.caso, 'envetu', obrigatorio=False)
    if env is None:
        print('Sem envetu.hdr/.bin na pasta do caso: diagnóstico das hidrelétricas não feito.')
        return
    ger = abrir(a.caso, 'gerhid')
    pot = abrir(a.caso, 'pothid', obrigatorio=False)
    qt = abrir(a.caso, 'qturbi', obrigatorio=False)
    qv = abrir(a.caso, 'qverti', obrigatorio=False)
    cmg = abrir(a.caso, 'cmgbus')
    for h in (ger, pot, qt, qv, cmg):
        if h is not None and h['horas'] != env['horas']:
            sys.exit(f'ERRO: {h["nome"]} tem horas diferentes do envetu (rodadas diferentes?)')
    estagios = [e for e in range(env['n_estagios']) if mes_ano(env, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = env['n_cen']
    fe = 1000.0 if env['unidade'].upper().startswith('GWH') else 1.0
    fg = 1000.0 if ger['unidade'].upper().startswith('GWH') else 1.0

    # usinas com mais vertimento turbinável no ano
    print('Somando o vertimento turbinável de cada usina...')
    tot = np.zeros(env['n_agentes'])
    for e in estagios:
        for c in range(n_cen):
            tot += bloco(env, e, c).sum(axis=0) * fe
    tot /= n_cen
    sel = [int(i) for i in np.argsort(-tot)[:a.usinas] if tot[i] > 0]
    if not sel:
        print('Nenhuma hidrelétrica com vertimento turbinável no ano: nada a diagnosticar.')
        return
    nomes = [env['nomes'][i] for i in sel]
    print('  ' + ', '.join(f'{n} ({br(tot[i] / 1000)} GWh)' for n, i in zip(nomes, sel)))

    def cols(h):
        if h is None:
            return None
        idx = {n: i for i, n in enumerate(h['nomes'])}
        return np.array([idx.get(n, -1) for n in nomes])
    c_ger, c_pot, c_qt, c_qv = cols(ger), cols(pot), cols(qt), cols(qv)
    # barra de cada usina no cmgbus
    fontes = {'ren': abrir(a.caso, 'vergnd'), 'hid': env}
    M = mapear_usinas(a, fontes, cmg)
    barra = {x[0]: x[1] for x in M['usinas']['hid']}
    uf = {x[0]: x[2] for x in M['usinas']['hid']}
    c_bar = np.array([barra.get(n, -1) for n in nomes])
    # CMO do SIN da etapa 6
    arq_cmo = os.path.join(a.caso, 'resultados_uf_v16_3_5', 'gargalo_cmo', 'cmo_uf_horario.csv')
    sin = None
    if os.path.exists(arq_cmo):
        print('Lendo o CMO do SIN da etapa 6 (cmo_uf_horario.csv)...')
        d_, cols_ = ler_horario_sddp(arq_cmo)
        if 'SIN' in cols_:
            j_ = cols_.index('SIN')
            sin = {k: M_[:, j_] for k, M_ in d_.items()}
    if sin is None:
        print('  AVISO: sem o CMO do SIN da etapa 6 (rode o gargalo_cmo antes): só o CMO da barra')
    cad, por_cod = cadastro_hidro(a.caso, a.ano)
    regras = regras_do_deck(a.caso, a.ano, por_cod)

    # --- acumuladores: [usina, hora do dia] e [usina, mês] -------------------------------
    U = len(nomes)
    K = ['env', 'ger', 'pot', 'qt', 'qv', 'n', 'n_vert', 'n_livre', 'cb_v', 'cs_v', 'env_alto', 'cs_n']
    Hh = {k: np.zeros((U, 24)) for k in K}
    Mm = {k: np.zeros((U, 12)) for k in K}
    t0 = time.time()
    for e in estagios:
        m = mes_ano(env, e)[0] - 1
        for c in range(n_cen):
            E = bloco(env, e, c)[:, sel] * fe
            nh = E.shape[0]
            hd = np.arange(nh) % 24
            G = bloco(ger, e, c)[:, np.clip(c_ger, 0, None)] * fg
            Pd = bloco(pot, e, c)[:, np.clip(c_pot, 0, None)] if pot is not None else None
            Qt = bloco(qt, e, c)[:, np.clip(c_qt, 0, None)] if qt is not None else None
            Qv = bloco(qv, e, c)[:, np.clip(c_qv, 0, None)] if qv is not None else None
            n_ag = cmg['n_agentes']
            h0, h1 = cmg['horas'][e], cmg['horas'][e + 1]
            ncq = cmg.get('n_cen_arq', cmg['n_cen'])
            blk = cmg['dados'][h0 * ncq * n_ag:h1 * ncq * n_ag].reshape(ncq, h1 - h0, n_ag)
            Cb = np.asarray(blk[min(c, ncq - 1)][:, np.clip(c_bar, 0, None)], dtype=np.float64)
            Cb[:, c_bar < 0] = np.nan
            Cs = sin.get((e, c)) if sin is not None else None
            if Cs is not None and len(Cs) != nh:
                Cs = None
            for X_, c_ in ((G, c_ger), (Pd, c_pot), (Qt, c_qt), (Qv, c_qv)):
                if X_ is not None:
                    X_[:, c_ < 0] = np.nan if X_ is Pd else 0.0             # usina que não está nesse arquivo
            vert = E > 1e-3
            if Pd is not None:
                livre = ~(G >= 0.98 * Pd)                               # sem potência (NaN): conta como livre
            else:
                pot_d = np.array([cad.get(n.upper(), {}).get('pot', 0) for n in nomes])
                livre = G < 0.98 * np.where(pot_d > 0, pot_d, np.inf)
            dados = dict(env=E, ger=G, pot=np.nan_to_num(Pd) if Pd is not None else np.zeros_like(E),
                         qt=Qt if Qt is not None else np.zeros_like(E), qv=Qv if Qv is not None else np.zeros_like(E),
                         n=np.ones_like(E), n_vert=vert.astype(float), n_livre=(vert & livre).astype(float),
                         cb_v=np.nan_to_num(Cb) * E)
            if Cs is not None:
                dados['cs_v'] = Cs[:, None] * E
                dados['env_alto'] = E * (Cs[:, None] > lim)
                dados['cs_n'] = np.repeat(Cs[:, None], U, axis=1)
            for k, X in dados.items():
                np.add.at(Hh[k].T, hd, X)
                Mm[k][:, m] += X.sum(axis=0)
        print(f'  {MESES[m]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- CSVs -------------------------------------------------------------------------------
    k_ = 1 / n_cen / 1000

    def div(a_, b_):
        with np.errstate(invalid='ignore', divide='ignore'):
            return np.where(b_ > 0, a_ / b_, np.nan)
    linhas = []
    for i, n in enumerate(nomes):
        tv, tg = Mm['env'][i].sum(), Mm['ger'][i].sum()
        nv, nn = Mm['n_vert'][i].sum(), Mm['n'][i].sum()
        d = cad.get(n.upper(), {})
        linhas.append(dict(
            usina=n, uf=uf.get(n, ''), vertimento_turbinavel_GWh=round(tv * k_, 2), geracao_GWh=round(tg * k_, 2),
            pct_horas_vertendo=round(100 * nv / max(nn, 1), 2),
            pct_horas_vertendo_com_turbina_livre=round(100 * Mm['n_livre'][i].sum() / nv, 1) if nv else '',
            cmo_barra_quando_verte=round(float(div(Mm['cb_v'][i].sum(), tv)), 1) if tv else '',
            cmo_sin_quando_verte=round(float(div(Mm['cs_v'][i].sum(), tv)), 1) if tv and sin is not None else '',
            pct_vertimento_com_cmo_sin_acima_do_limite=round(100 * Mm['env_alto'][i].sum() / tv, 1)
            if tv and sin is not None else '',
            qmax_deck_m3s=d.get('qmax', ''), potencia_deck_MW=d.get('pot', ''), defluencia_minima_deck_m3s=d.get('minvt', ''),
            regras_do_deck=' | '.join(regras.get(n.upper(), []))))
    with open(os.path.join(saida, 'diagnostico_hidro_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
        w.writeheader()
        w.writerows(linhas)
    for nome_csv, A, eixo, rot in (('diagnostico_hidro_mensal.csv', Mm, range(12), 'mes'),
                                    ('diagnostico_hidro_horario.csv', Hh, range(24), 'hora')):
        with open(os.path.join(saida, nome_csv), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['usina', rot, 'vertimento_turbinavel_MW_medio', 'geracao_MW_medio', 'potencia_disponivel_MW_medio',
                        'vazao_turbinada_m3s', 'vazao_vertida_m3s', 'pct_horas_vertendo', 'pct_horas_com_turbina_livre_vertendo',
                        'cmo_barra_quando_verte', 'cmo_sin_quando_verte', 'cmo_sin_medio'])
            for i, n in enumerate(nomes):
                for t in eixo:
                    nn = A['n'][i, t]
                    if nn <= 0:
                        continue
                    ev = A['env'][i, t]
                    w.writerow([n, t + 1, round(ev / nn, 1), round(A['ger'][i, t] / nn, 1), round(A['pot'][i, t] / nn, 1),
                                round(A['qt'][i, t] / nn, 1), round(A['qv'][i, t] / nn, 1),
                                round(100 * A['n_vert'][i, t] / nn, 1),
                                round(100 * A['n_livre'][i, t] / nn, 1),
                                round(A['cb_v'][i, t] / ev, 1) if ev > 0 else '',
                                round(A['cs_v'][i, t] / ev, 1) if ev > 0 and sin is not None else '',
                                round(A['cs_n'][i, t] / nn, 1) if sin is not None else ''])
    figura_resumo(linhas, saida, a.ano, lim, sin is not None)
    for i, n in enumerate(nomes):
        figura_usina(n, i, Hh, Mm, linhas[i], cad.get(n.upper(), {}), saida, a.ano, lim, sin is not None,
                     qt is not None, pot is not None)
    print(f'Fim em {time.time() - t0:.0f} s. Resultados em {saida}')


def figura_resumo(linhas, saida, ano, lim, tem_sin):
    rs = linhas[::-1]
    y = np.arange(len(rs))
    fig, axs = plt.subplots(1, 3, figsize=(19, 0.5 * len(rs) + 3.8), gridspec_kw=dict(width_ratios=[1.3, 1, 1]))
    ax = axs[0]
    v = np.array([r['vertimento_turbinavel_GWh'] for r in rs], dtype=float)
    alto = np.array([(r['pct_vertimento_com_cmo_sin_acima_do_limite'] or 0) for r in rs], dtype=float) / 100 * v
    ax.barh(y, v - alto, color='#c3c2b7', height=0.7, label=f'com o CMO do SIN até {lim:g} $/MWh (sobra energia)')
    ax.barh(y, alto, left=v - alto, color='#eda100', height=0.7,
            label=f'com o CMO do SIN acima de {lim:g} $/MWh (restrição operativa)')
    for i in range(len(rs)):
        ax.text(v[i], i, f' {br(v[i])} GWh', va='center', fontsize=8, color=TEXTO2)
    ax.set_yticks(y, [f'{r["usina"]} ({r["uf"]})' for r in rs], fontsize=8.5)
    ax.set_title('Vertimento turbinável no ano (GWh, média dos cenários)', loc='left', fontsize=10)
    if tem_sin:
        ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.12), fontsize=7.5, frameon=False, ncol=1)
    ax = axs[1]
    p1 = np.array([r['pct_horas_vertendo'] for r in rs], dtype=float)
    p2 = np.array([(r['pct_horas_vertendo_com_turbina_livre'] or 0) for r in rs], dtype=float)
    ax.barh(y + 0.2, p1, height=0.38, color='#eb6834', label='% das horas do ano vertendo')
    ax.barh(y - 0.2, p2, height=0.38, color='#2a78d6', label='% dessas horas com turbina livre (geração < 98% da '
                                                             'potência disponível)')
    for i in range(len(rs)):
        ax.text(p1[i], i + 0.2, f' {br(p1[i], 1)}%', va='center', fontsize=7.5, color=TEXTO2)
        ax.text(p2[i], i - 0.2, f' {br(p2[i], 0)}%', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [r['usina'] for r in rs], fontsize=8.5)
    ax.set_xlim(0, 115)
    ax.set_title('Quanto tempo verte e se a turbina estava livre', loc='left', fontsize=10)
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.12), fontsize=7.5, frameon=False, ncol=1)
    ax = axs[2]
    cb = np.array([r['cmo_barra_quando_verte'] if r['cmo_barra_quando_verte'] != '' else np.nan for r in rs], dtype=float)
    cs = np.array([r['cmo_sin_quando_verte'] if r['cmo_sin_quando_verte'] != '' else np.nan for r in rs], dtype=float)
    ax.barh(y + 0.2, cb, height=0.38, color=COR_BAR, label='CMO da barra da usina')
    if tem_sin:
        ax.barh(y - 0.2, cs, height=0.38, color='#52514e', label='CMO do SIN')
        ax.axvline(lim, color='#eda100', linewidth=1.5, linestyle='--', label=f'limite {lim:g} $/MWh')
    for i in range(len(rs)):
        if np.isfinite(cb[i]):
            ax.text(cb[i], i + 0.2, f' {br(cb[i])}', va='center', fontsize=7.5, color=TEXTO2)
        if np.isfinite(cs[i]):
            ax.text(cs[i], i - 0.2, f' {br(cs[i])}', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [r['usina'] for r in rs], fontsize=8.5)
    ax.set_title('CMO quando verte ($/MWh, ponderado pelo MW vertido)', loc='left', fontsize=10)
    ax.legend(loc='upper center', bbox_to_anchor=(0.5, -0.12), fontsize=7.5, frameon=False, ncol=1)
    for ax in axs:
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Hidrelétricas que mais vertem água turbinável, {ano}', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(saida, 'diagnostico_hidro_resumo.png'), dpi=120)
    plt.close(fig)


def _legenda_abaixo(ax, ax_dir):
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax_dir.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc='upper center', bbox_to_anchor=(0.5, -0.17), ncol=3, fontsize=7.5, frameon=False)


def figura_usina(n, i, Hh, Mm, r, d, saida, ano, lim, tem_sin, tem_q, tem_pot):
    horas, meses = np.arange(1, 25), np.arange(1, 13)

    def med(A, k):
        return np.where(A['n'][i] > 0, A[k][i] / np.maximum(A['n'][i], 1), np.nan)
    fig, axs = plt.subplots(2, 2, figsize=(17, 11.5))
    for col_, (A, xs, rotx) in enumerate(((Hh, horas, 'Hora do dia (1 = 00h-01h)'), (Mm, meses, 'Mês'))):
        ax = axs[0, col_]
        ax.bar(xs, med(A, 'ger'), color=COR_GER, width=0.8, label='geração (MW médio)')
        ax.bar(xs, med(A, 'env'), bottom=med(A, 'ger'), color=COR_VERT, width=0.8, hatch='//', edgecolor=FUNDO,
               label='vertimento turbinável (MW médio)')
        if tem_pot:
            ax.plot(xs, med(A, 'pot'), color=TEXTO, linewidth=1.8, linestyle='--', marker='o', markersize=3,
                    label='potência disponível (pothid)')
        elif d.get('pot'):
            ax.axhline(d['pot'], color=TEXTO, linewidth=1.5, linestyle='--', label=f'potência do deck ({br(d["pot"])} MW)')
        ax.set_ylabel('MW')
        ax2 = ax.twinx()
        ax2.plot(xs, 100 * med(A, 'n_vert'), color='#6250d6', linewidth=1.6, marker='s', markersize=3,
                 label='% das horas vertendo')
        ax2.plot(xs, 100 * med(A, 'n_livre'), color='#6250d6', linewidth=1.2, linestyle=':',
                 label='% das horas vertendo com turbina livre')
        ax2.set_ylim(0, 105)
        ax2.set_ylabel('% das horas', fontsize=8)
        ax2.spines['right'].set_visible(True)
        _legenda_abaixo(ax, ax2)
        ax.set_title(('Por hora do dia' if col_ == 0 else 'Mês a mês') + ': geração, vertimento turbinável e potência',
                     loc='left', fontsize=10)
        ax = axs[1, col_]
        if tem_q:
            ax.plot(xs, med(A, 'qt'), color=COR_Q, linewidth=2, marker='o', markersize=3, label='vazão turbinada (m³/s)')
            ax.plot(xs, med(A, 'qv'), color=COR_VERT, linewidth=2, marker='o', markersize=3, label='vazão vertida (m³/s)')
            if d.get('qmax'):
                ax.axhline(d['qmax'], color=TEXTO, linewidth=1.3, linestyle='--',
                           label=f'turbinamento máximo do deck ({br(d["qmax"])} m³/s)')
            if d.get('minvt'):
                ax.axhline(d['minvt'], color=TEXTO2, linewidth=1.1, linestyle=':',
                           label=f'defluência mínima do deck ({br(d["minvt"])} m³/s)')
            ax.set_ylabel('m³/s')
        else:
            ax.text(0.5, 0.5, 'sem qturbi/qverti na pasta do caso', ha='center', va='center', color=TEXTO2,
                    transform=ax.transAxes)
        ax3 = ax.twinx()
        with np.errstate(invalid='ignore', divide='ignore'):
            cbv = np.where(A['env'][i] > 0, A['cb_v'][i] / A['env'][i], np.nan)
            csv_ = np.where(A['env'][i] > 0, A['cs_v'][i] / A['env'][i], np.nan)
        ax3.plot(xs, cbv, color=COR_BAR, linewidth=1.4, linestyle='-.', marker='^', markersize=3,
                 label='CMO da barra quando verte')
        if tem_sin:
            ax3.plot(xs, csv_, color=COR_SIN, linewidth=1.4, linestyle='--', marker='v', markersize=3,
                     label='CMO do SIN quando verte')
            ax3.axhline(lim, color='#eda100', linewidth=1.2, linestyle=':', label=f'limite {lim:g} $/MWh')
        ax3.set_ylabel('$/MWh', fontsize=8)
        ax3.spines['right'].set_visible(True)
        _legenda_abaixo(ax, ax3)
        ax.set_title(('Por hora do dia' if col_ == 0 else 'Mês a mês') + ': vazões e CMO quando a usina verte',
                     loc='left', fontsize=10)
        for ax_ in (axs[0, col_], axs[1, col_]):
            ax_.set_xticks(xs, [str(x) for x in xs] if col_ == 0 else MESES)
            ax_.set_xlabel(rotx)
            ax_.grid(axis='y', color=GRADE, linewidth=0.6)
            ax_.set_axisbelow(True)
    reg = r['regras_do_deck'] or 'nenhuma regra específica encontrada no deck'
    fig.suptitle(f'{n} ({r["uf"]}) — {ano}: {br(r["vertimento_turbinavel_GWh"])} GWh vertidos (turbinável), '
                 f'{br(r["geracao_GWh"])} GWh gerados', x=0.01, ha='left', fontsize=12.5, fontweight='bold')
    fig.text(0.01, 0.935, 'Regras do deck que citam a usina: ' + reg, fontsize=8.5, color=TEXTO2, wrap=True)
    fig.tight_layout(rect=(0, 0, 1, 0.92), h_pad=3.5)
    fig.savefig(os.path.join(saida, 'por_usina', f'hidro_{nome_arq(n)}.png'), dpi=110)
    plt.close(fig)


if __name__ == '__main__':
    main()
