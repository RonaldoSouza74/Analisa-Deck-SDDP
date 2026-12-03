"""Estado x vizinhos: diferença de CMO e fluxo real em cada divisa.

(a) CMO de cada estado comparado com o de CADA estado vizinho e com o do SIN, hora a hora.
    CMO do estado e CMO do SIN = as séries que a etapa 6 grava em gargalo_cmo\\cmo_uf_horario.csv:
    desde a v16, média do CMO das barras CA ponderada pela carga (demxba); a mediana das barras se a
    etapa 6 rodou com --referencia mediana ou sem o demxba (gargalo_cmo\\referencia_cmo.txt).
    diferença = CMO do estado - CMO do vizinho (ou do SIN):
      < -tolerância : o estado está MAIS BARATO que o vizinho (sobra energia de um lado da divisa que
                      não consegue passar para o outro: há um limite de rede entre os dois, em algum
                      ponto do caminho);
      dentro da tolerância : mesmo preço (nada separa os dois nessa hora);
      > +tolerância : o estado está mais caro que o vizinho.
    Também diz quanto do vertimento do estado (total e só o classificado como gargalo na etapa 6)
    aconteceu nas horas em que o estado estava mais barato que cada vizinho.

(b) Fluxo real em cada divisa entre dois estados = soma, hora a hora, dos fluxos do SDDP nos
    circuitos que cruzam a divisa (circuitos_fronteira_uf.csv da etapa 2):
      linhas CA (acline_flow), transformadores (transformer_flow) e elos CC (dclink);
    com sinal: positivo = do primeiro estado do par para o segundo (fluxo líquido; circuitos da
    mesma divisa em sentidos opostos se compensam). Comparado com a capacidade da divisa (soma dos
    Ratings, limites_pares_uf.csv da etapa 2). Também a exportação líquida de cada estado (soma das
    suas divisas) frente ao limite de exportação/importação (limites_uf.csv) e, como conferência, frente
    à injeção líquida das barras do estado (businj da etapa 1; a diferença são as perdas).

Uso:
  python estados_vizinhos.py "<pasta do caso>" [--ano 2030] [--tolerancia 1] [--sem-fluxo]
Padrão de saída: <pasta do caso>\\resultados_uf\\estados_vizinhos

Precisa (na pasta resultados_uf do caso): da etapa 2 limites_pares_uf.csv, limites_uf.csv e
circuitos_fronteira_uf.csv; da etapa 6 gargalo_cmo\\cmo_uf_horario.csv,
vertimento_gargalo_uf_horario.csv e vertimento_excesso_uf_horario.csv. Para a parte (b), na pasta
do caso: acline_flow, transformer_flow e dclink (.hdr/.bin) e os arquivos dcnvlcc/mcnvlcc/ddcline/
mdcline.dat do deck. businj_uf_horario.csv (etapa 1) é opcional (só a conferência).
"""
import argparse
import collections
import csv
import datetime
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base                                                    # noqa: E402
from agrega_saidas_uf import mes_ano                                            # noqa: E402
from limites_uf import ler, num, SEM_LIMITE                                     # noqa: E402
from gargalo_cmo import abrir, bloco, ler_tab                                    # noqa: E402
from graficos_uf import ORDEM_UF, TEXTO, TEXTO2, GRADE, FUNDO, plt, np           # noqa: E402

COR_SIN = '#8a8984'
CORES = ['#2a78d6', '#eb6834', '#1baf7a', '#6250d6', '#e87ba4', '#eda100']     # ordem fixa
N_VIZ_FIG = 6                     # vizinhos mostrados no gráfico de cada estado (os de maior capacidade)
LIM_FRAC = 0.99                   # circuito "no limite": |fluxo| >= 99% do Rating
PCT_PERM = np.arange(5, 101, 5)   # pontos das curvas de permanência (% do tempo), de 5 em 5%
COR_FLUXO, COR_SOMA, COR_LIM = '#2a78d6', '#eb6834', '#52514e'


# ----------------------------------------------------------------------------
def ler_csv_horario(caminho):
    """CSV no formato do SDDP (etapas 1 e 6) -> ({(estágio, cenário): matriz horas x colunas}, colunas).
    Estágio e cenário a partir de 0. Campos vazios viram NaN."""
    with open(caminho, encoding='latin-1') as f:
        linhas = f.readlines()
    cols = [c.strip() for c in linhas[3].split(',')][3:]
    corpo = []
    for ln in linhas[4:]:
        ln = ln.rstrip('\r\n')
        if not ln:
            continue
        while ',,' in ln:
            ln = ln.replace(',,', ',nan,')
        if ln.endswith(','):
            ln += 'nan'
        corpo.append(ln)
    del linhas
    dados = np.loadtxt(corpo, delimiter=',', dtype=np.float64, ndmin=2)
    del corpo
    out = {}
    chave = dados[:, 0].astype(np.int64) * 100000 + dados[:, 1].astype(np.int64)
    quebras = np.nonzero(np.diff(chave))[0] + 1
    for ini, fim in zip(np.r_[0, quebras], np.r_[quebras, len(dados)]):
        b = dados[ini:fim]
        b = b[np.argsort(b[:, 2], kind='stable')]
        out[(int(b[0, 0]) - 1, int(b[0, 1]) - 1)] = b[:, 3:].astype(np.float32)
    return out, cols


def ler_pares(arq):
    """limites_pares_uf.csv -> {(a, b): dict(ca, cc_ab, cc_ba)} com a < b (ordem alfabética)."""
    pares = collections.defaultdict(lambda: dict(ca=0.0, cc_ab=0.0, cc_ba=0.0))
    for r in ler_tab(arq):
        ua, ub = r['uf_a'], r['uf_b']
        ca, cc = float(r['capacidade_CA_MW'] or 0), float(r['capacidade_CC_a_para_b_MW'] or 0)
        a, b = sorted((ua, ub))
        p = pares[(a, b)]
        p['ca'] = max(p['ca'], ca)            # o CA aparece numa linha só; o CC pode vir em duas (um por sentido)
        p['cc_ab' if ua == a else 'cc_ba'] += cc
    return dict(pares)


def capacidade(pares, u, v):
    """Capacidade (MW) de u para v: CA + CC no sentido u -> v."""
    a, b = sorted((u, v))
    p = pares.get((a, b))
    if p is None:
        return 0.0
    return p['ca'] + (p['cc_ab'] if u == a else p['cc_ba'])


def elos_cc(caso, ano, uf_ca):
    """Nome do elo CC -> (UF do lado 'de', UF do lado 'para'), pelos conversores (barra CA de cada ponta)."""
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
        linhas[int(r[0])] = dict(nome=r[1].strip(), de=int(r[2]), para=int(r[3]))
    for r in ler(os.path.join(caso, 'mdcline.dat')):
        if datetime.date(int(r[2]), int(r[1]), int(r[0])) <= data:
            linhas[int(r[3])] = dict(nome=r[4].strip(), de=int(r[5]), para=int(r[6]))
    out = {}
    for cod, l_ in linhas.items():
        ca, cb = por_dc.get(l_['de']), por_dc.get(l_['para'])
        if ca and cb:
            out[cod] = (l_['nome'], uf_ca.get(ca['ac']), uf_ca.get(cb['ac']))
    return out


def pct(x, q):
    return float(np.nanpercentile(x, q)) if np.isfinite(x).any() else float('nan')


def r1(x, n=1):
    return '' if x is None or x != x else round(float(x), n)


def caixas(ax, series_h, cor, larg=0.6):
    """Box plot por hora do dia (1 a 24): caixa 25-75%, bigodes 5-95%, mediana e média."""
    dados = [s[np.isfinite(s)] if len(s) else np.array([np.nan]) for s in series_h]
    dados = [d if len(d) else np.array([np.nan]) for d in dados]
    ax.boxplot(dados, positions=np.arange(1, 25), widths=larg, whis=(5, 95), showfliers=False, showmeans=True,
               patch_artist=True, manage_ticks=False,
               boxprops=dict(facecolor=cor + '55', edgecolor=cor, linewidth=0.9),
               whiskerprops=dict(color=cor, linewidth=0.9), capprops=dict(color=cor, linewidth=0.9),
               medianprops=dict(color=TEXTO, linewidth=1.3),
               meanprops=dict(marker='D', markersize=3, markerfacecolor=TEXTO, markeredgecolor=FUNDO))
    ax.set_xlim(0.3, 24.7)
    ax.set_xticks(range(1, 25))
    ax.tick_params(axis='x', labelsize=7)
    ax.grid(axis='y', color=GRADE, linewidth=0.6)
    ax.axhline(0, color=TEXTO2, linewidth=0.8)


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description='Estado x vizinhos: diferença de CMO e fluxo real em cada divisa.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tolerancia', type=float, default=1.0,
                   help='diferença mínima de CMO ($/MWh) para dizer que um estado está mais barato (padrão 1)')
    p.add_argument('--sem-fluxo', action='store_true',
                   help='faz só a parte (a), de CMO (não lê acline_flow/transformer_flow, que têm vários GB)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    a = p.parse_args()
    res = os.path.join(a.caso, 'resultados_uf')
    saida = a.saida or os.path.join(res, 'estados_vizinhos')
    pasta_fig = os.path.join(saida, 'por_estado')
    os.makedirs(pasta_fig, exist_ok=True)
    tol = a.tolerancia

    # --- divisas (etapa 2) ----------------------------------------------------------
    arq_pares = os.path.join(res, 'limites_pares_uf.csv')
    if not os.path.exists(arq_pares):
        sys.exit(f'ERRO: não achei {arq_pares}. Rode antes a etapa 2 (rodar_limites.bat) para este caso.')
    pares = ler_pares(arq_pares)
    vizinhos = collections.defaultdict(list)                      # UF -> [(capacidade u->v, v)]
    for (u, v) in pares:
        vizinhos[u].append(v)
        vizinhos[v].append(u)
    for u in vizinhos:
        vizinhos[u] = sorted(set(vizinhos[u]), key=lambda v: -(capacidade(pares, u, v) + capacidade(pares, v, u)))
    lim_uf = {}
    arq_lim = os.path.join(res, 'limites_uf.csv')
    if os.path.exists(arq_lim):
        for r in ler_tab(arq_lim):
            lim_uf[r['uf']] = (float(r['limite_exportacao_MW'] or 0), float(r['limite_importacao_MW'] or 0))

    # --- CMO e vertimento por estado (etapa 6) --------------------------------------
    pg = os.path.join(res, 'gargalo_cmo')
    arq_cmo = os.path.join(pg, 'cmo_uf_horario.csv')
    if not os.path.exists(arq_cmo):
        sys.exit(f'ERRO: não achei {arq_cmo}. Rode antes a etapa 6 (rodar_gargalo.bat) para este caso.')
    t0 = time.time()
    print('Lendo o CMO por estado da etapa 6...')
    CMO, cols_cmo = ler_csv_horario(arq_cmo)
    VG, VE = {}, {}
    cols_v = []
    for nome_, D in (('vertimento_gargalo_uf_horario.csv', VG), ('vertimento_excesso_uf_horario.csv', VE)):
        arq = os.path.join(pg, nome_)
        if os.path.exists(arq):
            d_, cols_v = ler_csv_horario(arq)
            D.update(d_)
        else:
            print(f'  AVISO: não achei {arq}; sem o vertimento coincidente')
    chaves = sorted(CMO)                                         # (estágio, cenário) do ano analisado
    n_cen = len({c for _, c in chaves})
    print(f'  {len({e for e, _ in chaves})} estágios x {n_cen} cenários - {time.time() - t0:.0f} s')

    n_h = {k: len(CMO[k]) for k in chaves}

    def serie(D, cols, nome):
        if nome not in cols or not D:
            return None
        j = cols.index(nome)
        return np.concatenate([D[k][:, j] if k in D else np.full(n_h[k], np.nan, np.float32) for k in chaves])

    hd = np.concatenate([np.arange(n_h[k]) % 24 for k in chaves])
    idx_h = [np.nonzero(hd == h)[0] for h in range(24)]
    ufs = [u for u in ORDEM_UF if u in cols_cmo and np.isfinite(serie(CMO, cols_cmo, u)).any()]
    cmo = {u: serie(CMO, cols_cmo, u) for u in ufs + ['SIN']}
    vg = {u: serie(VG, cols_v, u) for u in ufs}
    ve = {u: serie(VE, cols_v, u) for u in ufs}
    del CMO, VG, VE

    # --- (a) diferença de CMO: estado x cada vizinho e x SIN --------------------------
    linhas_a, perfil_a = [], []
    dif = {}                                                     # (u, v) -> série CMO_u - CMO_v
    for u in ufs:
        vg_u = np.nan_to_num(vg[u]) if vg[u] is not None else None
        vt_u = vg_u + np.nan_to_num(ve[u]) if vg_u is not None and ve[u] is not None else None
        for v in ['SIN'] + [x for x in vizinhos.get(u, []) if x in cmo]:
            d = cmo[u] - cmo[v]
            dif[(u, v)] = d
            ok = np.isfinite(d)
            barato, caro = ok & (d < -tol), ok & (d > tol)
            lin = dict(uf=u, comparado_com=v,
                       capacidade_divisa_MW='' if v == 'SIN' else round(capacidade(pares, u, v)),
                       capacidade_divisa_vizinho_para_estado_MW='' if v == 'SIN' else round(capacidade(pares, v, u)),
                       dif_media=r1(np.nanmean(d), 2), dif_p5=r1(pct(d, 5), 2), dif_p50=r1(pct(d, 50), 2),
                       dif_p95=r1(pct(d, 95), 2),
                       pct_horas_estado_mais_barato=r1(100 * barato.sum() / max(ok.sum(), 1), 2),
                       pct_horas_mesmo_cmo=r1(100 * (ok & ~barato & ~caro).sum() / max(ok.sum(), 1), 2),
                       pct_horas_estado_mais_caro=r1(100 * caro.sum() / max(ok.sum(), 1), 2))
            if vt_u is not None:
                tot, totg = vt_u.sum(), vg_u.sum()
                lin.update(vertimento_estado_GWh=r1(tot / n_cen / 1000, 1),
                           pct_vertimento_com_estado_mais_barato=r1(100 * vt_u[barato].sum() / tot, 1) if tot > 0 else '',
                           vertimento_gargalo_estado_GWh=r1(totg / n_cen / 1000, 1),
                           pct_vert_gargalo_com_estado_mais_barato=r1(100 * vg_u[barato].sum() / totg, 1)
                           if totg > 0 else '',
                           dif_media_quando_estado_verte=r1((d[ok] * vt_u[ok]).sum() / vt_u[ok].sum(), 2)
                           if vt_u[ok].sum() > 0 else '')
            linhas_a.append(lin)
            for h in range(24):
                x = d[idx_h[h]]
                x = x[np.isfinite(x)]
                if len(x):
                    q = np.percentile(x, [5, 25, 50, 75, 95])
                    perfil_a.append([u, v, h + 1, round(float(x.mean()), 2)] + [round(float(y), 2) for y in q] +
                                    [round(100 * float((x < -tol).mean()), 2)])
    cab_a = ['uf', 'comparado_com', 'capacidade_divisa_MW', 'capacidade_divisa_vizinho_para_estado_MW',
             'dif_media', 'dif_p5', 'dif_p50', 'dif_p95', 'pct_horas_estado_mais_barato', 'pct_horas_mesmo_cmo',
             'pct_horas_estado_mais_caro', 'vertimento_estado_GWh', 'pct_vertimento_com_estado_mais_barato',
             'vertimento_gargalo_estado_GWh', 'pct_vert_gargalo_com_estado_mais_barato',
             'dif_media_quando_estado_verte']
    with open(os.path.join(saida, 'cmo_estado_vizinhos.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cab_a, restval='')
        w.writeheader()
        w.writerows(linhas_a)
    with open(os.path.join(saida, 'cmo_estado_vizinhos_perfil_horario.csv'), 'w', encoding='utf-8-sig',
              newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'comparado_com', 'hora', 'dif_media', 'dif_p5', 'dif_p25', 'dif_p50', 'dif_p75', 'dif_p95',
                    'pct_horas_estado_mais_barato'])
        w.writerows(perfil_a)
    print(f'(a) diferença de CMO: {len(linhas_a)} comparações (estado x vizinho e estado x SIN) - '
          f'{time.time() - t0:.0f} s')
    matriz_cmo(ufs, linhas_a, saida, tol)

    # --- (b) fluxo real em cada divisa ------------------------------------------------
    fluxo_par, exp_uf = None, None
    if a.sem_fluxo:
        print('(b) fluxo por divisa: pulado (--sem-fluxo)')
    elif not os.path.exists(os.path.join(a.caso, 'acline_flow.bin')):
        print(f'(b) fluxo por divisa: acline_flow.bin não está em {a.caso}; parte pulada')
    else:
        fluxo_par, exp_uf = fluxos(a, res, saida, pares, chaves, ufs, hd, idx_h, vg, dif, tol, lim_uf)

    # --- gráficos por estado -----------------------------------------------------------
    for u in ufs:
        figura_estado(u, [v for v in vizinhos.get(u, []) if v in cmo][:N_VIZ_FIG], dif, fluxo_par, exp_uf,
                      pares, lim_uf, idx_h, pasta_fig, tol)
    print(f'Concluído em {time.time() - t0:.0f} s. Resultados em: {saida}')


# ----------------------------------------------------------------------------
def fluxos(a, res, saida, pares, chaves, ufs, hd, idx_h, vg, dif, tol, lim_uf):
    arq_fr = os.path.join(res, 'circuitos_fronteira_uf.csv')
    if not os.path.exists(arq_fr):
        print(f'(b) AVISO: não achei {arq_fr} (etapa 2); parte pulada')
        return None, None
    t0 = time.time()
    print('(b) Abrindo os fluxos do SDDP (acline_flow, transformer_flow, dclink)...')
    fl = {'linha CA': abrir(a.caso, 'acline_flow'),
          'transformador': abrir(a.caso, 'transformer_flow', obrigatorio=False),
          'elo CC': abrir(a.caso, 'dclink', obrigatorio=False)}
    ref = fl['linha CA']
    for h in fl.values():
        if h is not None and (h['horas'] != ref['horas'] or h['n_cen'] != ref['n_cen']):
            sys.exit(f'ERRO: {h["nome"]} tem horas/cenários diferentes do acline_flow (rodadas diferentes?)')
    est_ano = [e for e in range(ref['n_estagios']) if mes_ano(ref, e)[1] == a.ano]
    if sorted({e for e, _ in chaves}) != est_ano or ref['n_cen'] != len({c for _, c in chaves}):
        sys.exit('ERRO: os fluxos e o cmo_uf_horario.csv da etapa 6 não têm os mesmos estágios/cenários '
                 '(a etapa 6 foi rodada com outro caso ou outro ano?)')
    fator = {t: (1000.0 if h is not None and h['unidade'].upper().startswith('GWH') else 1.0) for t, h in fl.items()}

    barras = [b for b in ler_tab(os.path.join(a.tabelas, 'barras_uf.csv')) if b['rede'] == 'CA']
    uf_ca = {int(b['codigo']): b['uf'] for b in barras}
    nome_cc = elos_cc(a.caso, a.ano, uf_ca)
    lista_pares = sorted(pares, key=lambda k: -(pares[k]['ca'] + pares[k]['cc_ab'] + pares[k]['cc_ba']))
    i_par = {k: i for i, k in enumerate(lista_pares)}

    # elementos de cada arquivo de fluxo: (coluna, índice do par, sinal, capacidade no sentido +, no sentido -)
    elem = {t: [] for t in fl}
    nomes_circ = []
    sem_fluxo = collections.Counter()
    n_circ_par = collections.Counter()
    vistos_cc = {}
    for r in ler_tab(arq_fr):
        t = r['tipo']
        ua, ub = r['uf_de'], r['uf_para']
        par = tuple(sorted((ua, ub)))
        if par not in i_par:
            continue
        cap = num(r['capacidade_MW'], SEM_LIMITE)
        if t == 'elo CC':
            cod = int(r['codigo'])
            if cod not in nome_cc:
                sem_fluxo[t] += 1
                continue
            nome, u_de, u_para = nome_cc[cod]
            # o elo pode aparecer duas vezes (uma por sentido): junta numa entrada só, com o limite de cada sentido
            ent = vistos_cc.setdefault(cod, dict(nome=nome, u_de=u_de, u_para=u_para, cap_dp=0.0, cap_pd=0.0))
            if (ua, ub) == (u_de, u_para):
                ent['cap_dp'] = cap
            else:
                ent['cap_pd'] = cap
            continue
        h = fl.get(t)
        if h is None:
            sem_fluxo[t] += 1
            continue
        if '_col' not in h:
            h['_col'] = {n.strip(): k for k, n in enumerate(h['nomes'])}
        j = h['_col'].get(r['nome'].strip())
        nome = r['nome'].strip()
        if j is None:
            sem_fluxo[t] += 1
            continue
        sinal = 1.0 if ua == par[0] else -1.0
        elem[t].append((j, i_par[par], sinal, cap, cap, len(nomes_circ)))
        nomes_circ.append((t, nome, par))
        n_circ_par[par] += 1
    if vistos_cc:
        h = fl['elo CC']
        col_cc = {n.strip(): k for k, n in enumerate(h['nomes'])} if h is not None else {}
        for cod, ent in vistos_cc.items():
            j = col_cc.get(ent['nome'])
            if j is None or not (ent['u_de'] and ent['u_para']):
                sem_fluxo['elo CC'] += 1
                continue
            par = tuple(sorted((ent['u_de'], ent['u_para'])))
            sinal = 1.0 if ent['u_de'] == par[0] else -1.0
            cap_mais, cap_menos = (ent['cap_dp'], ent['cap_pd']) if sinal > 0 else (ent['cap_pd'], ent['cap_dp'])
            elem['elo CC'].append((j, i_par[par], sinal, cap_mais, cap_menos, len(nomes_circ)))
            nomes_circ.append(('elo CC', ent['nome'], par))
            n_circ_par[par] += 1
    for t, n in sem_fluxo.items():
        print(f'  AVISO: {n} {t}(s) de fronteira sem coluna no arquivo de fluxo (ficam de fora da soma)')
    print('  circuitos de fronteira lidos: ' + ', '.join(f'{len(v)} {t}' for t, v in elem.items()))

    N = len(hd)
    n_par = len(lista_pares)
    F = np.zeros((n_par, N), dtype=np.float32)                  # fluxo líquido do par (a -> b), MW
    n_el = len(nomes_circ)
    h_lim = np.zeros(n_el)                                       # horas de cada circuito no limite
    algum_lim = np.zeros((n_par, N), dtype=bool)
    k0 = 0
    for k, (e, c) in enumerate(chaves):
        nh = ref['horas'][e + 1] - ref['horas'][e]
        for t, lst in elem.items():
            if not lst:
                continue
            X = bloco(fl[t], e, c) * fator[t]
            cols_ = np.array([x[0] for x in lst])
            ip = np.array([x[1] for x in lst])
            sg = np.array([x[2] for x in lst])
            cm = np.array([x[3] for x in lst])
            cn = np.array([x[4] for x in lst])
            iel = np.array([x[5] for x in lst])
            Y = X[:, cols_] * sg                                 # fluxo no sentido a -> b do par
            Fi = np.zeros((n_par, nh))
            np.add.at(Fi, ip, Y.T)
            F[:, k0:k0 + nh] += Fi
            capv = np.where(Y >= 0, cm, cn)
            with np.errstate(invalid='ignore', divide='ignore'):
                nl = (capv > 0) & (capv < SEM_LIMITE) & (np.abs(Y) >= LIM_FRAC * capv)
            h_lim[iel] += nl.sum(axis=0)
            Li = np.zeros((n_par, nh), dtype=np.int32)
            np.add.at(Li, ip, nl.T.astype(np.int32))
            algum_lim[:, k0:k0 + nh] |= Li > 0
        k0 += nh
        if k + 1 == len(chaves) or chaves[k + 1][0] != e:
            print(f'  estágio {e + 1} ({mes_ano(ref, e)[0]:02d}/{a.ano}) ok - {time.time() - t0:.0f} s')
    n_cen = len({c for _, c in chaves})

    # circuito que mais fica no limite em cada divisa
    pior = {}
    for i_el, (t, nome, par) in enumerate(nomes_circ):
        q = i_par[par]
        if h_lim[i_el] > pior.get(q, ('', -1))[1]:
            pior[q] = (f'{nome} ({t})', h_lim[i_el])

    # --- somas de circuitos (restrições de intercâmbio do deck) que passam por cada divisa ---------
    SM = somas_divisas(a, res, chaves, lista_pares, n_circ_par, ref)

    # --- tabela por divisa ---------------------------------------------------------------
    linhas = []
    for q, (ua, ub) in enumerate(lista_pares):
        x = F[q].astype(np.float64)
        cab, cba = capacidade(pares, ua, ub), capacidade(pares, ub, ua)
        lin = dict(uf_a=ua, uf_b=ub, n_circuitos_lidos=n_circ_par[(ua, ub)],
                   capacidade_a_para_b_MW=round(cab), capacidade_b_para_a_MW=round(cba),
                   fluxo_medio_a_para_b_MW=r1(x.mean(), 0), fluxo_p5_MW=r1(pct(x, 5), 0),
                   fluxo_p50_MW=r1(pct(x, 50), 0), fluxo_p95_MW=r1(pct(x, 95), 0),
                   fluxo_max_a_para_b_MW=r1(max(x.max(), 0), 0), fluxo_max_b_para_a_MW=r1(max(-x.min(), 0), 0),
                   pct_horas_a_exporta_para_b=r1(100 * (x > 0).mean(), 1),
                   max_a_para_b_pct_capacidade=r1(100 * max(x.max(), 0) / cab, 1) if cab > 0 else '',
                   max_b_para_a_pct_capacidade=r1(100 * max(-x.min(), 0) / cba, 1) if cba > 0 else '',
                   pct_horas_algum_circuito_da_divisa_no_limite=r1(100 * algum_lim[q].mean(), 2),
                   circuito_que_mais_fica_no_limite=pior[q][0] if q in pior and pior[q][1] > 0 else '',
                   pct_horas_desse_circuito_no_limite=r1(100 * pior[q][1] / N, 2) if q in pior and pior[q][1] > 0
                   else '')
        lin.update(p95_a_para_b_pct_capacidade=r1(100 * max(pct(x, 95), 0) / cab, 1) if cab > 0 else '',
                   p95_b_para_a_pct_capacidade=r1(100 * max(-pct(x, 5), 0) / cba, 1) if cba > 0 else '')
        lst = SM.get(q, [])
        if lst:
            lin['somas_que_passam_pela_divisa'] = '; '.join(
                f'{z["nome"]} ({z["n_div"]} de {n_circ_par[(ua, ub)]} circuitos)' for z in lst)
            z = lst[0]
            la, lb = lim_max(z['lim_ab']), lim_max(z['lim_ba'])
            lin.update(soma_principal=z['nome'],
                       limite_soma_principal_a_para_b_max_MW=r1(la, 0) if la is not None else '',
                       limite_soma_principal_b_para_a_max_MW=r1(lb, 0) if lb is not None else '',
                       pct_horas_soma_principal_no_limite=r1(100 * z['atv'].mean(), 2) if z['atv'] is not None else '')
        for u, rot in ((ua, 'a'), (ub, 'b')):
            if u in vg and vg[u] is not None:
                m = np.nan_to_num(vg[u]) > 0
                lin[f'fluxo_medio_a_para_b_quando_{rot}_verte_por_gargalo_MW'] = r1(x[m].mean(), 0) if m.any() else ''
        d = dif.get((ua, ub))
        if d is not None:
            ok = np.isfinite(d)
            lin['pct_horas_a_mais_barato_que_b'] = r1(100 * (ok & (d < -tol)).sum() / max(ok.sum(), 1), 2)
            lin['pct_horas_b_mais_barato_que_a'] = r1(100 * (ok & (d > tol)).sum() / max(ok.sum(), 1), 2)
        linhas.append(lin)
    cab = ['uf_a', 'uf_b', 'n_circuitos_lidos', 'capacidade_a_para_b_MW', 'capacidade_b_para_a_MW',
           'fluxo_medio_a_para_b_MW', 'fluxo_p5_MW', 'fluxo_p50_MW', 'fluxo_p95_MW', 'fluxo_max_a_para_b_MW',
           'fluxo_max_b_para_a_MW', 'pct_horas_a_exporta_para_b', 'max_a_para_b_pct_capacidade',
           'max_b_para_a_pct_capacidade', 'p95_a_para_b_pct_capacidade', 'p95_b_para_a_pct_capacidade',
           'somas_que_passam_pela_divisa', 'soma_principal', 'limite_soma_principal_a_para_b_max_MW',
           'limite_soma_principal_b_para_a_max_MW', 'pct_horas_soma_principal_no_limite',
           'pct_horas_algum_circuito_da_divisa_no_limite',
           'circuito_que_mais_fica_no_limite', 'pct_horas_desse_circuito_no_limite',
           'fluxo_medio_a_para_b_quando_a_verte_por_gargalo_MW', 'fluxo_medio_a_para_b_quando_b_verte_por_gargalo_MW',
           'pct_horas_a_mais_barato_que_b', 'pct_horas_b_mais_barato_que_a']
    with open(os.path.join(saida, 'fluxo_divisas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cab, restval='')
        w.writeheader()
        w.writerows(linhas)
    with open(os.path.join(saida, 'fluxo_divisas_perfil_horario.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf_a', 'uf_b', 'hora', 'fluxo_medio_a_para_b_MW', 'p5', 'p25', 'p50', 'p75', 'p95'])
        for q, (ua, ub) in enumerate(lista_pares):
            for h in range(24):
                x = F[q, idx_h[h]].astype(np.float64)
                w.writerow([ua, ub, h + 1, round(x.mean())] + [round(float(y)) for y in np.percentile(x, [5, 25, 50, 75, 95])])

    # --- exportação líquida por estado ------------------------------------------------------
    exp_uf = {}
    for u in ufs:
        tot = np.zeros(N)
        n = 0
        for q, (ua, ub) in enumerate(lista_pares):
            if u == ua:
                tot += F[q]
                n += 1
            elif u == ub:
                tot -= F[q]
                n += 1
        if n:
            exp_uf[u] = tot
    inj = None
    arq_inj = os.path.join(res, 'businj_uf_horario.csv')
    if os.path.exists(arq_inj):
        I, cols_i = ler_csv_horario(arq_inj)
        if all(k in I for k in chaves):
            inj = {u: np.concatenate([I[k][:, cols_i.index(u)] for k in chaves]) for u in exp_uf if u in cols_i}
        del I
    with open(os.path.join(saida, 'exportacao_liquida_uf.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'limite_exportacao_MW', 'limite_importacao_MW', 'exportacao_media_MW', 'exportacao_p5_MW',
                    'exportacao_p50_MW', 'exportacao_p95_MW', 'exportacao_max_MW', 'importacao_max_MW',
                    'max_exportacao_pct_limite', 'max_importacao_pct_limite', 'pct_horas_exportando',
                    'conferencia_injecao_liquida_barras_media_MW', 'conferencia_diferenca_media_MW'])
        for u, x in exp_uf.items():
            le, li = lim_uf.get(u, (0, 0))
            ij = inj.get(u) if inj else None
            w.writerow([u, round(le), round(li), round(x.mean()), round(pct(x, 5)), round(pct(x, 50)), round(pct(x, 95)),
                        round(max(x.max(), 0)), round(max(-x.min(), 0)),
                        r1(100 * max(x.max(), 0) / le, 1) if le > 0 else '',
                        r1(100 * max(-x.min(), 0) / li, 1) if li > 0 else '', r1(100 * (x > 0).mean(), 1),
                        r1(np.nanmean(ij), 0) if ij is not None else '',
                        r1(np.nanmean(ij - x), 0) if ij is not None else ''])
    print(f'(b) fluxo por divisa: {n_par} divisas, {N} horas x cenários; arquivos fluxo_divisas.csv e '
          f'exportacao_liquida_uf.csv')
    tabela_divisas_somas(lista_pares, F, pares, SM, n_circ_par, saida)
    permanencias(lista_pares, F, pares, SM, exp_uf, lim_uf, ufs, saida)
    resumo_divisas(lista_pares, F, pares, saida, n_cen)
    return dict(F=F, pares=lista_pares), exp_uf


# ----------------------------------------------------------------------------
def somas_divisas(a, res, chaves, lista_pares, n_circ_par, ref):
    """Somas de circuitos do deck que têm circuitos cruzando cada divisa (composição e limites da etapa 12,
    fluxo do sumcir, cmgsuc). Devolve {índice do par: [dict por soma, a que tem mais circuitos da divisa
    primeiro]}, com o fluxo e os limites da soma orientados no sentido a -> b do par."""
    import glob
    from somas_circuitos import mapa_blocos, achar_coluna
    ps = os.path.join(res, 'somas_circuitos')
    arq_c, arq_l = os.path.join(ps, 'composicao_somas.csv'), os.path.join(ps, f'limites_somas_{a.ano}.csv')
    falta = [x for x in (arq_c, arq_l) if not os.path.exists(x)]
    if falta:
        print(f'  AVISO: não achei {", ".join(falta)} (etapa 12); sem a comparação com as somas de circuitos')
        return {}
    if not glob.glob(os.path.join(a.caso, 'hrbmap*.dat')):
        print('  AVISO: não achei hrbmap??.dat no caso; sem a comparação com as somas de circuitos')
        return {}
    sfl = abrir(a.caso, 'sumcir', obrigatorio=False)
    if sfl is None:
        return {}
    suc = abrir(a.caso, 'cmgsuc', obrigatorio=False)
    for h in (sfl, suc):
        if h is not None and (h['horas'] != ref['horas'] or h['n_cen'] != ref['n_cen']):
            print(f'  AVISO: {h["nome"]} tem horas/cenários diferentes do acline_flow; sem a comparação com as somas')
            return {}
    i_par = {k: i for i, k in enumerate(lista_pares)}
    memb = collections.defaultdict(list)
    nomes = {}
    for r in ler_tab(arq_c):
        if str(r.get('em_operacao', '1')).strip() not in ('1', 'True', 'true'):
            continue
        cod = int(r['soma_codigo'])
        nomes[cod] = r['soma']
        memb[cod].append(r)

    def f_(v):
        return float(v) if v not in ('', None) else np.nan
    lim = collections.defaultdict(dict)                        # código -> {(mês, bloco): (inferior, superior)}
    for r in ler_tab(arq_l):
        lim[int(r['soma_codigo'])][(int(r['mes']), int(r['bloco']))] = (f_(r['limite_inferior_usado_MW']),
                                                                       f_(r['limite_superior_usado_MW']))
    mapa, _ = mapa_blocos(a.caso, a.ano)
    out = collections.defaultdict(list)
    for cod, ms in memb.items():
        votos = collections.defaultdict(list)                  # par -> sinais (+1: soma positiva = a -> b)
        for r in ms:
            ua, ub = r['uf_de'], r['uf_para']
            if not ua or not ub or ua == ub or '?' in ua or '?' in ub:
                continue
            par = tuple(sorted((ua, ub)))
            if par in i_par:
                coef = float(r['coeficiente'] or 0)
                votos[par].append((1 if coef > 0 else -1) * (1 if ua == par[0] else -1))
        if not votos:
            continue
        j_f = achar_coluna(sfl['nomes'], nomes[cod])
        if j_f is None:
            print(f'  AVISO: soma {nomes[cod]} não está no sumcir; fica fora da comparação')
            continue
        j_s = achar_coluna(suc['nomes'], nomes[cod]) if suc is not None else None
        fl_, ub_, lb_, at_ = [], [], [], []
        for (e, c) in chaves:
            m = mes_ano(ref, e)[0]
            b = mapa[m]
            fl_.append(bloco(sfl, e, c)[:, j_f])
            L = np.array([lim[cod].get((m, bb + 1), (np.nan, np.nan)) for bb in range(int(b.max()) + 1)])
            lb_.append(L[b, 0])
            ub_.append(L[b, 1])
            if j_s is not None:
                at_.append(np.abs(bloco(suc, e, c)[:, j_s]) > 1e-9)
        fl_, ub_, lb_ = (np.concatenate(x).astype(np.float32) for x in (fl_, ub_, lb_))
        atv = np.concatenate(at_) if at_ else None
        for par, vs in votos.items():
            sg = 1 if sum(vs) >= 0 else -1
            out[i_par[par]].append(dict(
                codigo=cod, nome=nomes[cod], sinal=sg, misto=len(set(vs)) > 1, n_div=len(vs), n_soma=len(ms),
                so_divisa=len(vs) == len(ms), fl=sg * fl_,
                lim_ab=ub_ if sg > 0 else -lb_, lim_ba=-lb_ if sg > 0 else ub_, atv=atv))
    for q in out:
        out[q].sort(key=lambda z: (-z['n_div'], z['n_soma'], z['codigo']))   # empate: a soma mais específica
    print(f'  somas de circuitos que passam por divisas entre estados: '
          f'{len({z["codigo"] for v in out.values() for z in v})} somas em {len(out)} divisas')
    return dict(out)


def lim_max(L):
    return float(np.nanmax(L)) if L is not None and np.isfinite(L).any() else None


def tabela_divisas_somas(lista_pares, F, pares, SM, n_circ_par, saida):
    """Uma linha por divisa x soma de circuitos que tem circuitos nela."""
    cab = ['uf_a', 'uf_b', 'capacidade_a_para_b_MW', 'capacidade_b_para_a_MW', 'soma_codigo', 'soma',
           'sentido_positivo_da_soma', 'circuitos_da_divisa_na_soma', 'circuitos_da_divisa_lidos',
           'circuitos_da_soma', 'soma_so_com_circuitos_desta_divisa',
           'limite_soma_a_para_b_min_MW', 'limite_soma_a_para_b_max_MW', 'limite_soma_b_para_a_min_MW',
           'limite_soma_b_para_a_max_MW', 'fluxo_soma_a_para_b_p95_MW', 'fluxo_soma_max_a_para_b_MW',
           'fluxo_soma_max_b_para_a_MW', 'fluxo_divisa_p95_MW', 'fluxo_divisa_max_a_para_b_MW',
           'fluxo_divisa_max_b_para_a_MW', 'pct_horas_soma_no_limite',
           'fluxo_divisa_medio_com_soma_no_limite_MW', 'fluxo_divisa_com_soma_no_limite_pct_capacidade']
    with open(os.path.join(saida, 'divisas_x_somas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cab, restval='')
        w.writeheader()
        for q, (ua, ub) in enumerate(lista_pares):
            x = F[q].astype(np.float64)
            cab_, cba_ = capacidade(pares, ua, ub), capacidade(pares, ub, ua)
            for z in SM.get(q, []):
                y = z['fl'].astype(np.float64)
                lin = dict(uf_a=ua, uf_b=ub, capacidade_a_para_b_MW=round(cab_), capacidade_b_para_a_MW=round(cba_),
                           soma_codigo=z['codigo'], soma=z['nome'],
                           sentido_positivo_da_soma=(f'{ua} -> {ub}' if z['sinal'] > 0 else f'{ub} -> {ua}') +
                           (' (circuitos da divisa nos dois sentidos)' if z['misto'] else ''),
                           circuitos_da_divisa_na_soma=z['n_div'], circuitos_da_divisa_lidos=n_circ_par[(ua, ub)],
                           circuitos_da_soma=z['n_soma'],
                           soma_so_com_circuitos_desta_divisa='sim' if z['so_divisa'] else 'não',
                           fluxo_soma_a_para_b_p95_MW=r1(pct(y, 95), 0), fluxo_soma_max_a_para_b_MW=r1(max(y.max(), 0), 0),
                           fluxo_soma_max_b_para_a_MW=r1(max(-y.min(), 0), 0), fluxo_divisa_p95_MW=r1(pct(x, 95), 0),
                           fluxo_divisa_max_a_para_b_MW=r1(max(x.max(), 0), 0),
                           fluxo_divisa_max_b_para_a_MW=r1(max(-x.min(), 0), 0))
                for rot, L in (('a_para_b', z['lim_ab']), ('b_para_a', z['lim_ba'])):
                    if np.isfinite(L).any():
                        lin[f'limite_soma_{rot}_min_MW'] = r1(np.nanmin(L), 0)
                        lin[f'limite_soma_{rot}_max_MW'] = r1(np.nanmax(L), 0)
                if z['atv'] is not None:
                    at = z['atv']
                    lin['pct_horas_soma_no_limite'] = r1(100 * at.mean(), 2)
                    if at.any():
                        xa = x[at]
                        lin['fluxo_divisa_medio_com_soma_no_limite_MW'] = r1(xa.mean(), 0)
                        cap_h = np.where(xa >= 0, cab_, cba_)
                        with np.errstate(invalid='ignore', divide='ignore'):
                            lin['fluxo_divisa_com_soma_no_limite_pct_capacidade'] = r1(
                                100 * np.nanmean(np.where(cap_h > 0, np.abs(xa) / cap_h, np.nan)), 1)
                w.writerow(lin)


def curva(x):
    """Curva de permanência: valor superado em p% do tempo (p = 5, 10, ..., 100; 100% = mínimo)."""
    x = np.asarray(x, dtype=np.float64)
    x = np.sort(x[np.isfinite(x)])[::-1]
    if not len(x):
        return np.full(len(PCT_PERM), np.nan)
    return x[np.round(PCT_PERM / 100 * (len(x) - 1)).astype(int)]


def carreg_soma(z):
    """Carregamento da soma, hora a hora, em % do limite do sentido do fluxo (+ a -> b, - b -> a)."""
    with np.errstate(invalid='ignore', divide='ignore'):
        c = np.where(z['fl'] >= 0, 100 * z['fl'] / z['lim_ab'], -100 * (-z['fl']) / z['lim_ba'])
    c[~np.isfinite(c)] = np.nan
    return c


def permanencias(lista_pares, F, pares, SM, exp_uf, lim_uf, ufs, saida):
    pasta = os.path.join(saida, 'permanencia')
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(saida, 'permanencia_divisas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf_a', 'uf_b', 'pct_do_tempo', 'fluxo_a_para_b_MW', 'capacidade_a_para_b_MW',
                    'capacidade_b_para_a_MW', 'fluxo_pct_da_capacidade', 'soma_principal', 'fluxo_soma_a_para_b_MW',
                    'limite_soma_a_para_b_max_MW', 'limite_soma_b_para_a_max_MW', 'carregamento_soma_pct_do_limite'])
        for q, (ua, ub) in enumerate(lista_pares):
            cab_, cba_ = capacidade(pares, ua, ub), capacidade(pares, ub, ua)
            cx = curva(F[q])
            z = SM.get(q, [None])[0]
            cs = curva(z['fl']) if z else None
            cc = curva(carreg_soma(z)) if z else None
            la, lb = (lim_max(z['lim_ab']), lim_max(z['lim_ba'])) if z else (None, None)
            for k, p_ in enumerate(PCT_PERM):
                v = cx[k]
                capd = cab_ if v >= 0 else cba_
                w.writerow([ua, ub, int(p_), r1(v, 0), round(cab_), round(cba_),
                            r1(100 * v / capd, 1) if capd > 0 else '',
                            z['nome'] if z else '', r1(cs[k], 0) if z else '',
                            r1(la, 0) if la is not None else '', r1(lb, 0) if lb is not None else '',
                            r1(cc[k], 1) if z else ''])
    with open(os.path.join(saida, 'permanencia_exportacao_uf.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['uf', 'pct_do_tempo', 'exportacao_liquida_MW', 'limite_exportacao_MW', 'limite_importacao_MW',
                    'pct_do_limite'])
        for u, x in exp_uf.items():
            ce = curva(x)
            le, li = lim_uf.get(u, (0, 0))
            for k, p_ in enumerate(PCT_PERM):
                v = ce[k]
                lm = le if v >= 0 else li
                w.writerow([u, int(p_), r1(v, 0), round(le), round(li), r1(100 * v / lm, 1) if lm > 0 else ''])
    for u in ufs:
        if u not in exp_uf:
            continue
        viz = []
        for q, (ua, ub) in enumerate(lista_pares):
            if u in (ua, ub):
                viz.append((q, ub if u == ua else ua, 1 if u == ua else -1))
        viz.sort(key=lambda t: -(capacidade(pares, u, t[1]) + capacidade(pares, t[1], u)))
        figura_permanencia(u, viz, F, exp_uf[u], lim_uf.get(u, (0, 0)), pares, SM, pasta)
    print('  curvas de permanência (5% a 100%): permanencia_divisas.csv, permanencia_exportacao_uf.csv e '
          'permanencia\\<UF>_permanencia.png')


def figura_permanencia(u, viz, F, exp_u, lim, pares, SM, pasta):
    """Um painel para a exportação líquida do estado e um para cada divisa, no sentido u -> vizinho."""
    from matplotlib.lines import Line2D
    n = 1 + len(viz)
    nc = 3 if n > 4 else 2
    nl = int(np.ceil(n / nc))
    fig, axs = plt.subplots(nl, nc, figsize=(6.2 * nc, 3.7 * nl + 1.3), squeeze=False)
    axs = axs.ravel()

    def fmt(v):
        return f'{v:,.0f}'.replace(',', '.')

    def painel(ax, curva_, cor, cap_mais, cap_menos, titulo):
        ax.plot(PCT_PERM, curva_, color=cor, linewidth=2.2, marker='o', markersize=3)
        if cap_mais > 0:
            ax.axhline(cap_mais, color=COR_LIM, linestyle='--', linewidth=1.2)
        if cap_menos > 0:
            ax.axhline(-cap_menos, color=COR_LIM, linestyle='--', linewidth=1.2)
        ax.axhline(0, color=TEXTO2, linewidth=0.7)
        ax.set_xlim(3, 102)
        ax.set_xticks(range(10, 101, 10))
        ax.set_xticks(PCT_PERM, minor=True)
        ax.grid(color=GRADE, linewidth=0.6)
        ax.grid(which='minor', axis='x', color=GRADE, linewidth=0.4)
        ax.set_title(titulo, fontsize=8.3, loc='left')
        ax.tick_params(labelsize=7.5)

    le, li = lim
    painel(axs[0], curva(exp_u), TEXTO, le, li,
           f'{u}: exportação líquida total (MW)\nlimite teórico: exportação {fmt(le)} / importação {fmt(li)}')
    for i, (q, v, sg) in enumerate(viz):
        ax = axs[i + 1]
        cuv, cvu = capacidade(pares, u, v), capacidade(pares, v, u)
        tit = f'{u} → {v} (MW)  limite teórico da divisa: {fmt(cuv)} ({u}→{v}) / {fmt(cvu)} ({v}→{u})'
        painel(ax, curva(sg * F[q]), COR_FLUXO, cuv, cvu, tit)
        z = SM.get(q, [None])[0]
        if z is not None:
            l_mais = lim_max(z['lim_ab'] if sg > 0 else z['lim_ba'])
            l_menos = lim_max(z['lim_ba'] if sg > 0 else z['lim_ab'])
            ax.plot(PCT_PERM, curva(sg * z['fl']), color=COR_SOMA, linewidth=1.6, marker='s', markersize=2.5)
            if l_mais is not None:
                ax.axhline(l_mais, color=COR_SOMA, linestyle=':', linewidth=1.6)
            if l_menos is not None:
                ax.axhline(-l_menos, color=COR_SOMA, linestyle=':', linewidth=1.6)
            ax.set_title(tit + f'\nsoma "{z["nome"]}": {z["n_div"]} circuitos desta divisa, {z["n_soma"]} no total; '
                         'limite ' + (f'{u}→{v} {fmt(l_mais)}' if l_mais is not None else f'{u}→{v} sem limite') +
                         (f' / {v}→{u} {fmt(l_menos)}' if l_menos is not None else ''), fontsize=8.3, loc='left')
    for ax in axs[n:]:
        ax.set_visible(False)
    for ax in axs[:n]:
        ax.set_xlabel('% do tempo em que o fluxo é superado', fontsize=8)
    fig.legend(handles=[Line2D([], [], color=COR_FLUXO, linewidth=2.2, marker='o', markersize=3,
                               label='fluxo líquido real pela divisa (soma dos circuitos que a cruzam)'),
                        Line2D([], [], color=COR_LIM, linestyle='--',
                               label='limite teórico entre os estados (soma dos Ratings da divisa)'),
                        Line2D([], [], color=COR_SOMA, linewidth=1.6, marker='s', markersize=2.5,
                               label='fluxo da soma de circuitos (restrição entre regiões) com mais circuitos da divisa'),
                        Line2D([], [], color=COR_SOMA, linestyle=':', linewidth=1.6,
                               label='limite dessa soma (maior valor do ano; varia por mês e patamar)')],
               loc='lower center', ncol=2, fontsize=8.5, frameon=False)
    fig.suptitle(f'{u}: curvas de permanência dos fluxos — todas as horas x cenários do ano, de 5% em 5%, do maior '
                 f'para o menor (positivo = sai de {u})', fontsize=11)
    fig.tight_layout(rect=(0, 0.05, 1, 0.97))
    fig.savefig(os.path.join(pasta, f'{u}_permanencia.png'), dpi=110)
    plt.close(fig)


# ----------------------------------------------------------------------------
def matriz_cmo(ufs, linhas_a, saida, tol):
    """Mapa: % das horas em que o estado (linha) está mais barato que o vizinho (coluna) ou que o SIN."""
    cols = ['SIN'] + ufs
    M = np.full((len(ufs), len(cols)), np.nan)
    for r in linhas_a:
        if r['uf'] in ufs and r['comparado_com'] in cols and r['pct_horas_estado_mais_barato'] != '':
            M[ufs.index(r['uf']), cols.index(r['comparado_com'])] = r['pct_horas_estado_mais_barato']
    fig, ax = plt.subplots(figsize=(13, 9.5))
    cmap = plt.get_cmap('Reds').copy()
    cmap.set_bad(FUNDO)
    im = ax.imshow(M, cmap=cmap, vmin=0, vmax=max(5, np.nanmax(M) if np.isfinite(M).any() else 5), aspect='auto')
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if np.isfinite(M[i, j]):
                ax.text(j, i, f'{M[i, j]:.0f}' if M[i, j] >= 1 else (f'{M[i, j]:.1f}' if M[i, j] > 0 else '0'),
                        ha='center', va='center', fontsize=7,
                        color='white' if M[i, j] > 0.6 * im.get_clim()[1] else TEXTO)
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, fontsize=8)
    ax.set_yticks(range(len(ufs)))
    ax.set_yticklabels(ufs, fontsize=8)
    ax.axvline(0.5, color=TEXTO2, linewidth=1)
    ax.set_xlabel('comparado com (SIN ou estado vizinho; célula vazia = sem divisa)')
    ax.set_ylabel('estado')
    ax.set_title(f'% das horas em que o estado (linha) está MAIS BARATO que o vizinho (coluna) — '
                 f'CMO mais baixo em mais de {tol:g} $/MWh\n(sinal de que há um limite de rede entre os dois; '
                 f'todos os cenários e horas do ano)', fontsize=10)
    cb = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cb.ax.set_title('%', fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(saida, 'cmo_estado_vizinhos_matriz.png'), dpi=130)
    plt.close(fig)


def resumo_divisas(lista_pares, F, pares, saida, n_cen):
    """Barras por divisa: capacidade (soma dos Ratings) x fluxo máximo e P95 em cada sentido."""
    n = len(lista_pares)
    fig, ax = plt.subplots(figsize=(12, max(5, 0.32 * n + 1.5)))
    y = np.arange(n)[::-1]
    rot = []
    for q, (ua, ub) in enumerate(lista_pares):
        x = F[q].astype(np.float64)
        cab, cba = capacidade(pares, ua, ub), capacidade(pares, ub, ua)
        ax.barh(y[q] + 0.2, cab, height=0.38, color='#2a78d6' + '30', edgecolor='#2a78d6', linewidth=0.6)
        ax.barh(y[q] - 0.2, -cba, height=0.38, color='#eb6834' + '30', edgecolor='#eb6834', linewidth=0.6)
        ax.barh(y[q] + 0.2, max(x.max(), 0), height=0.38, color='#2a78d6')
        ax.barh(y[q] - 0.2, -max(-x.min(), 0), height=0.38, color='#eb6834')
        p95a, p95b = np.percentile(x, 95), np.percentile(x, 5)
        ax.plot([max(p95a, 0)] * 2, [y[q] + 0.01, y[q] + 0.39], color=TEXTO, linewidth=1.4)
        ax.plot([min(p95b, 0)] * 2, [y[q] - 0.39, y[q] - 0.01], color=TEXTO, linewidth=1.4)
        rot.append(f'{ua} → {ub}  /  {ub} → {ua}')
    ax.set_yticks(y)
    ax.set_yticklabels(rot, fontsize=7)
    ax.axvline(0, color=TEXTO2, linewidth=0.8)
    ax.grid(axis='x', color=GRADE, linewidth=0.6)
    ax.set_xlabel('MW  (direita: do 1º estado para o 2º; esquerda: do 2º para o 1º)')
    from matplotlib.patches import Patch
    from matplotlib.lines import Line2D
    ax.legend(handles=[Patch(facecolor='#2a78d630', edgecolor='#2a78d6', label='capacidade da divisa (soma dos Ratings)'),
                       Patch(facecolor='#2a78d6', label='maior fluxo líquido do ano (1º → 2º)'),
                       Patch(facecolor='#eb6834', label='maior fluxo líquido do ano (2º → 1º)'),
                       Line2D([], [], color=TEXTO, linewidth=1.4, label='95% das horas abaixo (P95 / P5)')],
              loc='lower right', fontsize=8, frameon=False)
    ax.set_title(f'Fluxo real em cada divisa entre estados x capacidade da divisa — todas as horas do ano, '
                 f'{n_cen} cenários', fontsize=10)
    fig.tight_layout()
    fig.savefig(os.path.join(saida, 'fluxo_divisas_resumo.png'), dpi=130)
    plt.close(fig)


def figura_estado(u, viz, dif, fluxo_par, exp_uf, pares, lim_uf, idx_h, pasta, tol):
    """Uma linha por comparação (SIN e cada vizinho): à esquerda a diferença de CMO por hora do dia,
    à direita o fluxo líquido pela divisa (ou a exportação líquida total, na linha do SIN)."""
    linhas = ['SIN'] + viz
    tem_fluxo = fluxo_par is not None
    fig, axs = plt.subplots(len(linhas), 2 if tem_fluxo else 1, figsize=(16 if tem_fluxo else 9, 2.5 * len(linhas) + 0.8),
                            squeeze=False)
    for i, v in enumerate(linhas):
        cor = COR_SIN if v == 'SIN' else CORES[(i - 1) % len(CORES)]
        ax = axs[i, 0]
        d = dif.get((u, v))
        if d is not None:
            caixas(ax, [d[ix] for ix in idx_h], cor)
            ok = np.isfinite(d)
            pb = 100 * (ok & (d < -tol)).sum() / max(ok.sum(), 1)
            ax.axhspan(-tol, tol, color=GRADE, alpha=0.6, linewidth=0)
            ax.set_title(f'CMO {u} − CMO {v} ($/MWh): {u} mais barato em {pb:.1f}% das horas', fontsize=9, loc='left')
        ax.set_ylabel('$/MWh', fontsize=8)
        if not tem_fluxo:
            continue
        ax = axs[i, 1]
        if v == 'SIN':
            x = exp_uf.get(u) if exp_uf else None
            le, li = lim_uf.get(u, (0, 0))
            tit = f'Exportação líquida de {u} (MW, + exporta / − importa) — limite teórico: exp. {le:,.0f} / imp. {li:,.0f}'
        else:
            a_, b_ = sorted((u, v))
            q = fluxo_par['pares'].index((a_, b_)) if (a_, b_) in fluxo_par['pares'] else None
            x = None if q is None else (fluxo_par['F'][q] if u == a_ else -fluxo_par['F'][q])
            tit = (f'Fluxo líquido {u} → {v} (MW) — capacidade da divisa: {capacidade(pares, u, v):,.0f} '
                   f'({u}→{v}) / {capacidade(pares, v, u):,.0f} ({v}→{u})')
        if x is not None:
            caixas(ax, [x[ix].astype(np.float64) for ix in idx_h], cor)
            mx, mn = float(np.max(x)), float(np.min(x))
            ax.set_title(tit.replace(',', '.') + f'\nmaior no ano: {mx:,.0f} / menor: {mn:,.0f}'.replace(',', '.'),
                         fontsize=8.5, loc='left')
        ax.set_ylabel('MW', fontsize=8)
    for ax in axs[-1]:
        ax.set_xlabel('hora do dia')
    fig.suptitle(f'{u}: CMO frente ao SIN e a cada estado vizinho' + (' e fluxo real em cada divisa' if tem_fluxo else '') +
                 '\ncaixa = 25-75% das horas x cenários do ano; bigodes = 5-95%; traço = mediana; losango = média; '
                 f'faixa cinza = ±{tol:g} $/MWh (mesmo preço)', fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(os.path.join(pasta, f'{u}_vizinhos.png'), dpi=110)
    plt.close(fig)


if __name__ == '__main__':
    main()
