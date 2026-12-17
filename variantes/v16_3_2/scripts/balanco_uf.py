"""Balanço por estado e por subsistema nas horas de vertimento: o que estava gerando quando houve corte.

Para cada estado, hora e cenário do ano:
  renovável gerada  (gergnd_uf_horario.csv, da etapa 1)
  hidro gerada      (gerhid, por usina -> estado pela barra)
  térmica gerada    (gerter, por usina -> estado pela barra)
  carga             (demxba, por barra -> estado; igual em todos os cenários)
  injeção líquida   (businj_uf_horario.csv, da etapa 1)
  baterias          carga e descarga (gerbat, batstg/batstgi; barra pelo cbattery??.dat), se a rodada tiver
  outros            = injeção - (renovável + hidro + térmica + baterias - carga): déficit e
                      arredondamentos (deve ser pequeno)
  vertimento        por gargalo e por excesso no sistema (gargalo_cmo, etapa 6)

e classifica cada hora do estado: com vertimento por gargalo / só com vertimento por
excesso (falta de demanda) / sem vertimento.

Hidrelétricas e térmicas ligadas à rede pelas unidades geradoras (hydrounit??.dat,
thermunit??.dat) entram pela barra das unidades.

Uso:
  python balanco_uf.py "<pasta do caso>" [--ano 2030]
Precisa: gerhid, gerter e demxba (.hdr/.bin) na pasta do caso; chidro??.dat, ctermi??.dat,
hydrounit??.dat e thermunit??.dat do deck; e, em <caso>\\resultados_uf, os resultados das
etapas 1 (gergnd/businj_uf_horario.csv) e 6 (gargalo_cmo).
Por subsistema (barras do subsistema), usa também gergnd/businj_subsistema_horario.csv (etapa 1)
e o vertimento entre/dentro/excesso do gargalo_subsistema (etapa 9).
SIN completo: gergnd/businj_sin_horario.csv (etapa 1) e o vertimento por gargalo/excesso somado dos estados.
Saída: <caso>\\resultados_uf\\balanco_uf (estados), ...\\balanco_subsistema e ...\\balanco_sin
v16_3_1: em cada uma, por_mes\\balanco_<grupo>_meses.png (balanço por hora do dia em cada um dos 12 meses,
com o vertido às 13h e às 19h) e por_mes\\balanco_mes_hora_<grupo>.csv (MW médio de cada mês e hora).
"""
import argparse
import collections
import csv
import glob
import os
import re
import sys
from _base import pasta_base, periodos_do_caso  # noqa: E402
from _base import TXT_GD_LONGO  # noqa: E402
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from agrega_saidas_uf import mes_ano, ids_subsistemas                             # noqa: E402
from gargalo_cmo import abrir, bloco, ler_tab                                     # noqa: E402
from gargalo_linhas import ler_horario_sddp, serie_ano, _caixas                   # noqa: E402
from baterias import Baterias                                                     # noqa: E402
from graficos_uf import ORDEM_UF, REGIAO_DA_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np  # noqa: E402

COR = {'ren': '#1baf7a', 'hid': '#2a78d6', 'ter': '#eda100', 'out': '#8a8984', 'batd': '#13777a', 'batc': '#d63c8f',
       'bat': '#13777a',
       'garg': '#e34948', 'exc': '#c3c2b7', 'carga': TEXTO, 'inj': '#6250d6'}
ROT = {'ren': 'renovável gerada', 'hid': 'hidrelétrica', 'ter': 'termelétrica', 'out': 'outros (baterias, déficit)',
       'batd': 'descarga das baterias', 'batc': 'carga das baterias', 'bat': 'baterias (descarga − carga)',
       'garg': 'vertimento por gargalo', 'exc': 'vertimento por excesso', 'carga': 'carga do estado',
       'inj': 'injeção líquida'}
SIT = [('garg', 'horas com vertimento por GARGALO'), ('exc', 'horas só com vertimento por EXCESSO (falta de demanda)'),
       ('sem', 'horas SEM vertimento')]


def barras_por_unidades(caso, cadastro, unidades):
    """Usinas ligadas pelas unidades geradoras: nome da usina -> lista de códigos de barra."""
    nomes = {}
    for arq in glob.glob(os.path.join(caso, f'{cadastro}??.dat')):
        sis = arq[-6:-4]
        with open(arq, encoding='latin-1') as f:
            for ln in f:
                if ln[:4].strip().isdigit():
                    nomes[(sis, int(ln[:4]))] = ln[5:17].strip()
    out = collections.defaultdict(list)
    for arq in glob.glob(os.path.join(caso, f'{unidades}??.dat')):
        sis = re.search(rf'{unidades}(..)\.dat$', arq).group(1)
        with open(arq, encoding='latin-1', newline='') as f:
            for r in csv.reader(f):
                if not r or r[0].startswith(('$', '!')):
                    continue
                try:
                    n = nomes.get((sis, int(r[2])))
                    if n:
                        out[n].append(int(r[3]))
                except (ValueError, IndexError):
                    continue
    return out


def main():
    p = argparse.ArgumentParser(description='Balanço por estado nas horas de vertimento.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    p.add_argument('--limiar-sin', type=float, default=100.0,
                   help='SIN: MW de vertimento para a hora contar como "com vertimento" (padrão 100; estados e '
                        'subsistemas: 1)')
    p.add_argument('--horas', help='horas destacadas no balanço mensal, ex.: "19", "18-22" ou "13 18-22" (padrão: as '
                                   'escolhidas no rodar_tudo; sem elas, 13 19)')
    a = p.parse_args()
    res = os.path.join(a.caso, 'resultados_uf')
    saida = a.saida or os.path.join(res, 'balanco_uf')
    os.makedirs(saida, exist_ok=True)

    print('Abrindo as saídas do SDDP...')
    hid, ter, dem = abrir(a.caso, 'gerhid'), abrir(a.caso, 'gerter'), abrir(a.caso, 'demxba')
    for h in (ter, dem):
        if h['horas'] != hid['horas']:
            sys.exit(f'ERRO: {h["nome"]} tem horas diferentes do gerhid (rodadas diferentes?)')
    estagios = [e for e in range(hid['n_estagios']) if mes_ano(hid, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = hid['n_cen']

    # --- resultados das etapas anteriores ---------------------------------------
    def csv_h(nome, obrigatorio=True):
        c = os.path.join(res, nome)
        if os.path.exists(c):
            return ler_horario_sddp(c)
        if obrigatorio:
            sys.exit(f'ERRO: não achei {nome} em {res}. Rode antes as etapas anteriores.')
        return None

    # --- usina/barra -> estado e subsistema ----------------------------------------
    barras = [b for b in ler_tab(os.path.join(a.tabelas, 'barras_uf.csv')) if b['rede'] == 'CA']
    nome_sigla, ordem_sub = ids_subsistemas(a.caso)
    sig = (lambda x: nome_sigla.get(x.upper(), x[:2].upper()) if x else '??')
    conex = collections.defaultdict(list)
    for r in ler_tab(os.path.join(a.tabelas, 'conexoes_usinas_uf.csv')):
        conex[(r['tipo_usina'], r['nome_usina'])].append(int(r['barra']))
    unid = {'H': barras_por_unidades(a.caso, 'chidro', 'hydrounit'),
            'T': barras_por_unidades(a.caso, 'ctermi', 'thermunit')}
    subs_barras = {sig(b['subsistema']) for b in barras}
    grupos = [dict(chave='uf', itens=list(ORDEM_UF), cod={int(b['codigo']): b['uf'] for b in barras},
                   nome={b['nome']: b['uf'] for b in barras}, artigo='do estado', rot='estado',
                   titulo=lambda u: f'{u} ({REGIAO_DA_UF.get(u, "")})', saida=saida,
                   ren='gergnd_uf_horario.csv', inj=('businj_uf_horario.csv', 'bus_inj_uf_horario.csv'),
                   causas=[('garg', os.path.join('gargalo_cmo', 'vertimento_gargalo_uf_horario.csv'),
                            '#e34948', 'vertimento por gargalo'),
                           ('exc', os.path.join('gargalo_cmo', 'vertimento_excesso_uf_horario.csv'),
                            '#c3c2b7', 'vertimento por excesso')],
                   csv='balanco_situacao_uf.csv'),
              dict(chave='subsistema', itens=[x for x in ordem_sub if x in subs_barras] +
                   sorted(subs_barras - set(ordem_sub)),
                   cod={int(b['codigo']): sig(b['subsistema']) for b in barras},
                   nome={b['nome']: sig(b['subsistema']) for b in barras}, artigo='do subsistema', rot='subsistema',
                   titulo=lambda u: f'Subsistema {u} ({nome_sub.get(u, "")})',
                   saida=os.path.join(res, 'balanco_subsistema'),
                   ren='gergnd_subsistema_horario.csv', inj=('businj_subsistema_horario.csv',
                                                            'bus_inj_subsistema_horario.csv'),
                   causas=[('entre', os.path.join('gargalo_subsistema',
                                                  'vertimento_gargalo_entre_subsistemas_horario.csv'),
                            '#e34948', 'vertimento por gargalo entre subsistemas'),
                           ('dentro', os.path.join('gargalo_subsistema',
                                                   'vertimento_gargalo_dentro_subsistema_horario.csv'),
                            '#eb6834', 'vertimento por gargalo dentro do subsistema'),
                           ('exc', os.path.join('gargalo_subsistema', 'vertimento_excesso_subsistema_horario.csv'),
                            '#c3c2b7', 'vertimento por excesso')],
                   csv='balanco_situacao_subsistema.csv'),
              dict(chave='sin', itens=['SIN'], cod={int(b['codigo']): 'SIN' for b in barras},
                   nome={b['nome']: 'SIN' for b in barras}, artigo='do SIN', rot='SIN',
                   titulo=lambda u: 'SIN completo', saida=os.path.join(res, 'balanco_sin'),
                   ren='gergnd_sin_horario.csv', inj=('businj_sin_horario.csv', 'bus_inj_sin_horario.csv'),
                   soma_causas=True,
                   causas=[('garg', os.path.join('gargalo_cmo', 'vertimento_gargalo_uf_horario.csv'),
                            '#e34948', 'vertimento por gargalo'),
                           ('exc', os.path.join('gargalo_cmo', 'vertimento_excesso_uf_horario.csv'),
                            '#c3c2b7', 'vertimento por excesso')],
                   csv='balanco_situacao_sin.csv')]
    nome_sub = {v: k for k, v in nome_sigla.items()}

    def indicadora(h, tipo, G):
        itens = G['itens']
        M = np.zeros((h['n_agentes'], len(itens)))
        sem = []
        for i, n in enumerate(h['nomes']):
            cods = [c for c in (conex.get((tipo, n)) or unid[tipo].get(n, [])) if c in G['cod']]
            if cods:
                u = collections.Counter(G['cod'][c] for c in cods).most_common(1)[0][0]
                if u in itens:
                    M[i, itens.index(u)] = 1
            else:
                sem.append(n)
        if sem and G['chave'] == 'uf':
            print(f'  AVISO: {len(sem)} usinas de {h["nome"]} sem barra (ficam fora do balanço): '
                  f'{", ".join(sem[:10])}{" ..." if len(sem) > 10 else ""}')
        return M

    # baterias (gerbat, batstg, batstgi e cbattery/mbattery do deck), se a rodada tiver
    B = Baterias(a.caso, a.tabelas, a.ano)
    if B.ok and (B.g['horas'] != hid['horas'] or B.estagios != estagios):
        print('  AVISO: gerbat com horas diferentes do gerhid; baterias ficam fora do balanço')
        B.ok = False
    if B.ok:
        print('  baterias: ' + B.metodo)
    ativos = []
    for G in grupos:
        G['dados'] = {'ren': csv_h(G['ren'], G['chave'] == 'uf'),
                      'inj': next((d for d in (csv_h(n_, False) for n_ in G['inj']) if d), None)}
        if G['dados']['inj'] is None and G['chave'] == 'uf':
            sys.exit(f'ERRO: não achei {G["inj"][0]} em {res}. Rode antes a etapa 1.')
        for k, arq, _, _ in G['causas']:
            G['dados'][k] = csv_h(arq, G['chave'] == 'uf')
            if G.get('soma_causas') and G['dados'][k] is not None:      # SIN: soma de todos os estados
                d_, _ = G['dados'][k]
                G['dados'][k] = ({ec: M.sum(axis=1, keepdims=True) for ec, M in d_.items()}, ['SIN'])
        falta = [k for k, v in G['dados'].items() if v is None]
        if falta:
            print(f'  AVISO: balanço por {G["rot"]} não gerado: faltam ' +
                  ', '.join(G['ren'] if k == 'ren' else G['inj'][0] if k == 'inj' else
                            dict((c[0], c[1]) for c in G['causas'])[k] for k in falta) +
                  ' (rode de novo as etapas 1 e 9)')
            continue
        G['M'] = {'hid': indicadora(hid, 'H', G), 'ter': indicadora(ter, 'T', G)}
        Md = np.zeros((dem['n_agentes'], len(G['itens'])))
        for i, n in enumerate(dem['nomes']):
            if G['nome'].get(n) in G['itens']:
                Md[i, G['itens'].index(G['nome'][n])] = 1
        G['M']['carga'] = Md
        G['agg'] = {k: {} for k in ('hid', 'ter', 'carga')}
        if B.ok:
            G['M']['bat'] = B.indicadora({'uf': B.uf, 'subsistema': B.sub}.get(G['chave'], ['SIN'] * B.n), G['itens'])
            G['agg']['batc'], G['agg']['batd'] = {}, {}
        G['com_bat'] = B.ok
        os.makedirs(G['saida'], exist_ok=True)
        ativos.append(G)

    # --- leitura das saídas (uma vez, para estados e subsistemas) ------------------------
    t0 = time.time()
    for e in estagios:
        D = bloco(dem, e, 0) * 1000.0                                  # carga (MW), igual nos cenários
        for c in range(n_cen):
            Hh, Tt = bloco(hid, e, c) * 1000.0, bloco(ter, e, c) * 1000.0
            for G in ativos:
                G['agg']['hid'][(e, c)] = Hh @ G['M']['hid']
                G['agg']['ter'][(e, c)] = Tt @ G['M']['ter']
                G['agg']['carga'][(e, c)] = D @ G['M']['carga']
            if B.ok:
                Cb, Db, _ = B.hora(e, c)
                for G in ativos:
                    G['agg']['batc'][(e, c)] = Cb @ G['M']['bat']
                    G['agg']['batd'][(e, c)] = Db @ G['M']['bat']
        print(f'  {MESES[mes_ano(hid, e)[0] - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    mes_de = {e: mes_ano(hid, e)[0] for e in estagios}
    for G in ativos:
        balanco_grupo(G, estagios, n_cen, a.ano, a.limiar_sin if G['chave'] == 'sin' else 1.0, mes_de,
                      periodos_do_caso(res, a.horas))
    print('Fim. Arquivos em', ', '.join(G['saida'] for G in ativos))


def ajustar_rotulos(fig, rotulos):
    """Troca \"gargalo + excesso\" pelo total quando o número passa do topo do gráfico ou encosta no título."""
    if not rotulos:
        return
    fig.canvas.draw()
    rend = fig.canvas.get_renderer()
    for ax, t, total in rotulos:
        bb = t.get_window_extent(rend)
        limite = ax.get_window_extent(rend).y1
        for tit in (ax.title, getattr(ax, '_left_title', None), getattr(ax, '_right_title', None)):
            if tit is not None and tit.get_text():
                tb = tit.get_window_extent(rend)
                if tb.x0 - 2 <= bb.x1 and bb.x0 <= tb.x1 + 2:
                    limite = min(limite, tb.y0 - 2)
        if bb.y1 > limite:
            t.set_text(total)


def total_por_hora(G, uf, S, hd, causas, cor, rot_c, n_cen, ano, saida, linhas):
    """Curtailment somado no ano inteiro em cada hora do dia (GWh, média dos cenários): gráfico e linhas do CSV."""
    horas = np.arange(1, 25)
    H = {c: np.array([S[c][hd == h].sum() for h in range(24)]) / n_cen / 1000 for c in causas}
    tot = sum(H.values())
    for h in range(24):
        linha = {G['chave']: uf, 'hora': h + 1}
        for c in causas:
            linha[f'{c}_GWh_ano'] = round(float(H[c][h]), 3)
        linha['total_GWh_ano'] = round(float(tot[h]), 3)
        linhas.append(linha)
    if tot.sum() <= 0:
        return
    fig, ax = plt.subplots(figsize=(14, 6.4))
    base = np.zeros(24)
    for c in causas:
        ax.bar(horas, H[c], bottom=base, width=0.8, color=cor[c], edgecolor=FUNDO, linewidth=0.6, hatch='//',
               label=f'{rot_c[c]}: {br_num(H[c].sum())} GWh no ano')
        base += H[c]
    rot = []
    casas = 1 if tot.max() < 100 else 0
    fmt = lambda v: f'{v:,.{casas}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    for h in range(24):
        if tot[h] <= 0:
            continue
        partes = [H[c][h] for c in causas]
        cheio = ' + '.join(fmt(v) for v in partes) if len([v for v in partes if fmt(v).strip('0,') != '']) > 1 \
            else fmt(tot[h])
        t = ax.text(horas[h], tot[h], ' ' + cheio, ha='center', va='bottom', rotation=90, fontsize=7.5, color=TEXTO2)
        rot.append((ax, t, ' ' + fmt(tot[h])))
    ax.set_ylim(0, tot.max() * 1.25)
    ax.set_xticks(horas, [str(h) for h in horas])
    ax.set_xlim(0.4, 24.6)
    ax.set_xlabel('Hora do dia')
    ax.set_ylabel('GWh no ano')
    ax.grid(axis='y', color=GRADE, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc='upper left', fontsize=8.5, frameon=False, ncol=len(causas), bbox_to_anchor=(0, -0.11))
    ax.set_title(f'Total vertido no ano em cada hora do dia: {br_num(tot.sum())} GWh (soma de todos os dias do ano '
                 f'na mesma hora; média dos {n_cen} cenários)', loc='left', fontsize=10)
    fig.suptitle(f'{G["titulo"](uf)} — curtailment somado no ano por hora do dia, {ano}', x=0.01, ha='left',
                 fontsize=13, fontweight='bold')
    fig.text(0.99, 0.905, 'números acima das barras = GWh no ano: ' +
             ' + '.join(rot_c[c].replace('vertimento ', '') for c in causas) + ' (só o total quando não cabe)',
             ha='right', va='bottom', fontsize=8, color=TEXTO2)
    fig.text(0.01, 0.01, f'Vertimento renovável {TXT_GD_LONGO}. Média das horas em MW, '
             'somada nos dias do ano = MWh; dividido por 1.000 = GWh.', fontsize=7.5, color=TEXTO2)
    fig.subplots_adjust(left=0.06, right=0.99, top=0.84, bottom=0.2)
    ajustar_rotulos(fig, rot)
    fig.savefig(os.path.join(saida, f'balanco_{uf}_total_por_hora.png'), dpi=115)
    plt.close(fig)


def br_num(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def balanco_mensal(G, uf, S, hd, mes, causas, bats, cor, rot_c, n_cen, ano, saida, linhas, periodos):
    """v16_3_1: o balanço médio por hora do dia em cada mês (12 painéis, mesma escala) e as linhas do CSV."""
    horas = np.arange(1, 25)
    comps = ('hid', 'ter') + bats[:1] + ('ren',) + tuple(causas)
    meses = [m_ for m_ in range(1, 13) if (mes == m_).any()]
    med = {}
    for m_ in meses:
        mm = mes == m_
        med[m_] = {k: np.array([S[k][mm & (hd == h)].mean() if (mm & (hd == h)).any() else 0.0 for h in range(24)])
                   for k in comps + ('carga',) + (('batc',) if bats else ())}
        for h in range(24):
            linha = {G['chave']: uf, 'mes': m_, 'hora': h + 1}
            for k, v in med[m_].items():
                linha[f'{k}_MW_medio'] = round(float(v[h]), 1)
            linha['vertido_GWh_no_mes_nesta_hora'] = round(
                float(sum(S[c][(mes == m_) & (hd == h)].sum() for c in causas)) / n_cen / 1000, 3)
            linhas.append(linha)
    topo = max(max(sum(med[m_][k] for k in comps).max(), (med[m_]['carga'] + med[m_].get('batc', 0)).max())
               for m_ in meses) * 1.08
    fig, axs = plt.subplots(3, 4, figsize=(20, 13.5), sharey=True)
    for i, ax in enumerate(axs.flat):
        m_ = i + 1
        if m_ not in med:
            ax.axis('off')
            continue
        d = med[m_]
        base = np.zeros(24)
        for k in comps:
            ax.bar(horas, d[k], bottom=base, width=0.82, color=cor[k], edgecolor=FUNDO, linewidth=0.4,
                   hatch='//' if k in causas else None, label=rot_c[k] if i == 0 else None)
            base += d[k]
        if bats:
            ax.bar(horas, d['batc'], bottom=d['carga'], width=0.4, color=COR['batc'],
                   label=ROT['batc'] + ' (acima da carga)' if i == 0 else None)
        ax.plot(horas, d['carga'], color=COR['carga'], lw=1.8, marker='o', ms=2,
                label=f'carga {G["artigo"]}' if i == 0 else None)
        for k_, per in enumerate(periodos):
            for h_ in per['horas']:
                ax.axvspan(h_ - 0.45, h_ + 0.45, color=('#2a78d6', '#eb6834', '#6250d6', '#1baf7a')[k_ % 4],
                           alpha=0.08, zorder=0)
        vert = sum(S[c][mes == m_].sum() for c in causas) / n_cen / 1000
        txt_p = '; '.join(f'{per["rot"]}: {br_num(np.mean([sum(d[c][h_ - 1] for c in causas) for h_ in per["horas"]]))}'
                          f' MW' for per in periodos)
        ax.set_title(f'{MESES[m_ - 1]}: vertido {br_num(vert)} GWh no mês\n{txt_p}', loc='left', fontsize=9.5)
        ax.set_xticks(horas, [str(h) if h % 3 == 1 else '' for h in horas], fontsize=8)
        ax.set_xlim(0.4, 24.6)
        ax.set_ylim(0, topo)
        from matplotlib.ticker import FuncFormatter
        ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: br_num(v)))
        ax.grid(axis='y', color=GRADE, linewidth=0.5)
        ax.set_axisbelow(True)
        if i % 4 == 0:
            ax.set_ylabel('MW médio')
    fig.legend(loc='lower center', ncol=8, fontsize=9, frameon=False, bbox_to_anchor=(0.5, 0.005))
    fig.suptitle(f'{G["titulo"](uf)} — balanço {G["artigo"]} por hora do dia em cada mês, {ano}', x=0.01, ha='left',
                 fontsize=14, fontweight='bold')
    fig.text(0.01, 0.945, f'MW médio de cada hora do dia nos dias do mês ({n_cen} cenários). Geração por fonte '
             f'empilhada; hachurado no topo = vertido (renovável + turbinável das hidrelétricas, como no balanço anual); '
             f'linha preta = carga {G["artigo"]}. Faixas sombreadas: ' + '; '.join(p_['desc'] for p_ in periodos) +
             f' (MW médio vertido nessas horas no título). Mesma escala '
             f'nos 12 meses. Renovável {TXT_GD_LONGO}.', fontsize=8.5,
             color=TEXTO2)
    fig.subplots_adjust(left=0.04, right=0.99, top=0.9, bottom=0.08, hspace=0.42, wspace=0.05)
    os.makedirs(os.path.join(saida, 'por_mes'), exist_ok=True)
    fig.savefig(os.path.join(saida, 'por_mes', f'balanco_{uf}_meses.png'), dpi=105)
    plt.close(fig)


def balanco_grupo(G, estagios, n_cen, ano, limiar=1.0, mes_de=None, periodos=()):
    """Gráficos e CSV do balanço para cada estado ou subsistema (G = configuração do grupo)."""
    itens, agg, artigo = G['itens'], G['agg'], G['artigo']
    causas = [c[0] for c in G['causas']]
    garg_c = [c for c in causas if c != 'exc']
    cor = dict(COR, **{c[0]: c[2] for c in G['causas']})
    rot_c = dict(ROT, **{c[0]: c[3] for c in G['causas']}, carga=f'carga {artigo}')
    saida = G['saida']

    def serie(chave, u):
        if chave in agg:
            return serie_ano(agg[chave], estagios, n_cen, itens.index(u))[0]
        dic, cols = G['dados'][chave]
        return serie_ano(dic, estagios, n_cen, cols.index(u))[0] if u in cols else None

    resumo = []
    tot_hora = []
    linhas_mes = []
    for uf in itens:
        bats = ('batd', 'batc') if G.get('com_bat') else ()
        chaves = ('ren', 'hid', 'ter', 'carga', 'inj') + bats + tuple(causas)
        S = {k: serie(k, uf) for k in chaves}
        if S['hid'] is None or S['ren'] is None or S['inj'] is None:
            continue
        S = {k: (v if v is not None else np.zeros_like(S['hid'])) for k, v in S.items()}
        n = min(len(v) for v in S.values())
        S = {k: np.nan_to_num(v[:n]) for k, v in S.items()}
        _, hd, est = serie_ano(agg['hid'], estagios, n_cen, itens.index(uf))
        hd, est = hd[:n], est[:n]
        if not bats:
            S['batd'] = S['batc'] = np.zeros(n)
        S['bat'] = S['batd'] - S['batc']
        S['out'] = S['inj'] - (S['ren'] + S['hid'] + S['ter'] + S['bat'] - S['carga'])
        S['gargtot'] = sum(S[c] for c in garg_c)
        sit = {'garg': S['gargtot'] > limiar}
        sit['exc'] = ~sit['garg'] & (S['exc'] > limiar)
        sit['sem'] = ~sit['garg'] & ~sit['exc']
        for s_, _ in SIT:
            m = sit[s_]
            nh = m.sum()
            linha = {G['chave']: uf, 'situacao': s_, 'pct_horas': round(100 * nh / n, 2)}
            for k in ('ren', 'hid', 'ter') + bats + ('out', 'carga', 'inj') + tuple(causas) + ('gargtot',):
                linha[f'{k}_MW_medio'] = round(float(S[k][m].mean()), 1) if nh else ''
                linha[f'{k}_GWh_ano'] = round(float(S[k][m].sum()) / n_cen / 1000, 2)
            resumo.append(linha)
        if S['gargtot'].sum() + S['exc'].sum() <= 0:
            continue

        horas = np.arange(1, 25)
        rotulos = []

        def rotular(ax, xs, topo_barra, partes_lista, fs):
            fmt = lambda v: f'{v:,.0f}'.replace(',', '.')
            for h in range(len(xs)):
                partes = [v[h] for v in partes_lista]
                tot = sum(partes)
                if tot < 1:
                    continue
                cheio = ' + '.join(fmt(v) for v in partes) if len([v for v in partes if v >= 0.5]) > 1 else fmt(tot)
                t = ax.text(xs[h], topo_barra[h], ' ' + cheio, ha='center', va='bottom', rotation=90, fontsize=fs,
                            color=TEXTO2)
                rotulos.append((ax, t, ' ' + fmt(tot)))
        fig = plt.figure(figsize=(16, 14.5))
        gs = fig.add_gridspec(3, 3, height_ratios=[1.15, 1, 1], hspace=0.62, wspace=0.18)
        ax = fig.add_subplot(gs[0, :])

        def empilhado(ax, m, larg=0.8, legenda=False):
            base = np.zeros(24)
            # horas sem nenhum caso ficam em branco (NaN), em vez de aparecer como zero
            media = lambda v: np.array([v[m & (hd == h)].mean() if (m & (hd == h)).any() else np.nan for h in range(24)])
            topo_ger = None
            vals = []
            for k in ('hid', 'ter') + bats[:1] + ('ren',) + tuple(causas):
                if k == causas[0]:
                    topo_ger = base.copy()                          # topo da geração (sem o vertimento)
                y = media(S[k])
                ax.bar(horas, np.nan_to_num(y), bottom=base, width=larg, color=cor[k], edgecolor=FUNDO, linewidth=0.6,
                       label=rot_c[k] if legenda else None, hatch='//' if k in causas else None)
                base += np.nan_to_num(y)
                if k in causas:
                    vals.append(np.nan_to_num(y))
            # MW médio vertido acima de cada barra (gargalo + excesso); se não couber, só o total
            rotular(ax, horas, base, vals, 6 if larg < 0.8 else 6.5)
            topo = np.nanmax(np.concatenate([base, np.nan_to_num(media(S['carga']))]))
            if topo > 0:
                ax.set_ylim(top=topo * 1.2)                 # espaço para os números acima das barras
            carga = media(S['carga'])
            if bats:                       # a carga das baterias é consumo: fica acima da carga do grupo
                cb = np.nan_to_num(media(S['batc']))
                ax.bar(horas, cb, bottom=np.nan_to_num(carga), width=larg * 0.45, color=COR['batc'],
                       label=ROT['batc'] + ' (acima da carga)' if legenda else None)
                carga = carga + cb
            ok = np.isfinite(carga)
            # faixa entre a carga e o topo da geração: o que sai (ou o que entra, se faltar geração)
            exp_ = np.where(ok, np.maximum(topo_ger - np.nan_to_num(carga), 0), 0)
            imp_ = np.where(ok, np.maximum(np.nan_to_num(carga) - topo_ger, 0), 0)
            for alt, base_, estilo in ((exp_, np.nan_to_num(carga), '-'), (imp_, topo_ger, '--')):
                tem = alt > 1e-6
                if tem.any():
                    ax.bar(horas[tem], alt[tem], bottom=base_[tem], width=larg + 0.06, color='none',
                           edgecolor=COR['inj'], linewidth=1.8, linestyle=estilo)
            ax.plot(horas, media(S['carga']), color=COR['carga'], linewidth=2, marker='o', markersize=3,
                    label=f'carga {artigo} (abaixo dela: consumido no {G["rot"]})' if legenda else None)
            ax.axhline(0, color=TEXTO2, linewidth=0.8)
            ax.set_xticks(horas, [str(h) if h % 2 else '' for h in horas])
            ax.set_xlim(0.4, 24.6)
            ax.grid(axis='y', color=GRADE, linewidth=0.6)
            ax.set_axisbelow(True)
        empilhado(ax, np.ones(n, bool), legenda=True)
        ax.set_title('Média de todas as horas do ano (MW): geração por fonte empilhada; abaixo da linha preta = '
                     f'consumido no {G["rot"]}; contorno roxo = exportado; hachurado no topo = vertido', loc='left',
                     fontsize=10)
        ax.set_ylabel('MW')
        fig.text(0.99, 0.972, 'números acima das barras = MW vertidos: ' +
                 ' + '.join(rot_c[c].replace('vertimento ', '') for c in causas) + ' (só o total quando não cabe)',
                 ha='right', va='center', fontsize=8, color=TEXTO2)
        from matplotlib.patches import Patch
        hs_, ls_ = ax.get_legend_handles_labels()
        hs_ += [Patch(facecolor='none', edgecolor=COR['inj'], linewidth=1.8, label='exportado (geração − carga)'),
                Patch(facecolor='none', edgecolor=COR['inj'], linewidth=1.8, linestyle='--',
                      label='importado (carga − geração)')]
        ax.legend(handles=hs_, loc='upper left', fontsize=8, frameon=False, ncol=4, bbox_to_anchor=(0, -0.1))
        rot_sit = {'garg': 'horas com vertimento por GARGALO' + (' (entre ou dentro)' if len(garg_c) > 1 else ''),
                   'exc': 'horas só com vertimento por EXCESSO (falta de demanda)', 'sem': 'horas SEM vertimento'}
        for j, (s_, _) in enumerate(SIT):
            ax = fig.add_subplot(gs[1, j])
            empilhado(ax, sit[s_], larg=0.75)
            m_ = sit[s_]
            curto = {'garg': 'gargalo', 'entre': 'entre', 'dentro': 'dentro', 'exc': 'excesso'}
            if s_ != 'sem' and m_.any():
                med = '; vertido em média: ' + ', '.join(
                    f'{curto[c]} ' + f'{S[c][m_].mean():,.0f}'.replace(',', '.') + ' MW' for c in causas)
            else:
                med = ''
            ax.set_title(f'{rot_sit[s_]}\n(' + f'{100 * m_.mean():.1f}'.replace('.', ',') + f'% das horas{med})',
                         loc='left', fontsize=8.5)
            if j == 0:
                ax.set_ylabel('MW médio')
                # a mesma legenda de cores do gráfico de cima, repetida embaixo dos três do meio
                ax.legend(handles=hs_, loc='upper left', fontsize=8, frameon=False, ncol=5,
                          bbox_to_anchor=(0, -0.1))
        terceiro = ('bat', 'Baterias: descarga (+) e carga (−)') if bats else ('out', 'Outros: baterias, déficit e diferenças')
        for j, (k, rot) in enumerate((('ter', 'Termelétrica gerada'), ('hid', 'Hidrelétrica gerada'), terceiro)):
            ax = fig.add_subplot(gs[2, j])
            for s_, cor_, off in (('garg', COR['garg'], -0.27), ('exc', '#8a8984', 0.0), ('sem', '#2a78d6', 0.27)):
                grupos_ = [S[k][sit[s_] & (hd == h)] for h in range(24)]
                ok = [i for i, g_ in enumerate(grupos_) if len(g_)]
                if ok:
                    _caixas(ax, [grupos_[i] for i in ok], horas[ok] + off, cor_, 0.24)
            ax.set_xticks(horas, [str(h) if h % 2 else '' for h in horas])
            ax.set_xlim(0.4, 24.6)
            ax.grid(axis='y', color=GRADE, linewidth=0.6)
            ax.set_axisbelow(True)
            ax.set_title(f'{rot} (MW), conforme a situação da hora', loc='left', fontsize=9)
            ax.set_xlabel('Hora do dia')
            if j == 0:
                ax.set_ylabel('MW')
        fig.legend(handles=[Patch(facecolor=COR['garg'] + '55', edgecolor=COR['garg'],
                                  label='horas com vertimento por gargalo'),
                            Patch(facecolor='#8a898455', edgecolor='#8a8984', label='horas só com vertimento por excesso'),
                            Patch(facecolor='#2a78d655', edgecolor='#2a78d6', label='horas sem vertimento')],
                   loc='lower right', ncol=3, fontsize=8.5, frameon=False, bbox_to_anchor=(0.99, 0.034))
        res_ = S['out']
        fig.suptitle(f'{G["titulo"](uf)} — balanço {artigo} nas horas de vertimento, {ano}',
                     x=0.01, ha='left', fontsize=13, fontweight='bold')
        o_txt = ('renovável + hidro + térmica + baterias − carga): déficit e diferenças' if bats else
                 'renovável + hidro + térmica − carga): baterias, déficit e diferenças')
        fig.text(0.01, 0.006, f'Médias e caixas com todas as horas do ano e os {n_cen} cenários. "Outros" = injeção − '
                 f'({o_txt} (média {res_.mean():.0f} MW, '
                 f'95% entre {np.percentile(res_, 2.5):.0f} e {np.percentile(res_, 97.5):.0f} MW).\nVertimento {TXT_GD_LONGO}. Hora "com gargalo" = mais de {limiar:g} MW de vertimento por gargalo somado {artigo}: '
                 'quando é pouco, o hachurado quase não aparece (ver o MW médio no título de cada painel).',
                 fontsize=7.5, color=TEXTO2)
        fig.subplots_adjust(left=0.05, right=0.99, top=0.93, bottom=0.1)
        ajustar_rotulos(fig, rotulos)
        fig.savefig(os.path.join(saida, f'balanco_{uf}.png'), dpi=115)
        plt.close(fig)
        total_por_hora(G, uf, S, hd, causas, cor, rot_c, n_cen, ano, saida, tot_hora)
        if mes_de:
            balanco_mensal(G, uf, S, hd, np.array([mes_de.get(x, 0) for x in est]), causas, bats, cor, rot_c, n_cen,
                           ano, saida, linhas_mes, periodos)

    if linhas_mes:
        with open(os.path.join(saida, 'por_mes', G['csv'].replace('balanco_situacao', 'balanco_mes_hora')), 'w',
                  encoding='utf-8-sig', newline='') as f:
            campos = list(dict.fromkeys(k for ln in linhas_mes for k in ln))
            w = csv.DictWriter(f, fieldnames=campos, restval='')
            w.writeheader()
            w.writerows(linhas_mes)
    if tot_hora:
        with open(os.path.join(saida, G['csv'].replace('balanco_situacao', 'curtailment_total_por_hora')), 'w',
                  encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=list(tot_hora[0].keys()))
            w.writeheader()
            w.writerows(tot_hora)
    with open(os.path.join(saida, G['csv']), 'w', encoding='utf-8-sig', newline='') as f:
        if resumo:
            w = csv.DictWriter(f, fieldnames=list(resumo[0].keys()))
            w.writeheader()
            w.writerows(resumo)

    # resumo: hidro e térmica nas horas com vertimento por gargalo e por excesso
    por = collections.defaultdict(dict)
    for r in resumo:
        por[r[G['chave']]][r['situacao']] = r
    tot_v = (lambda u: por[u]['garg']['gargtot_GWh_ano'] + por[u]['exc']['exc_GWh_ano'])
    lista = [u for u in itens if u in por and tot_v(u) >= (50 if G['chave'] == 'uf' else 1)]
    if lista:
        lista = sorted(lista, key=tot_v)
        fig, axs = plt.subplots(1, 2, figsize=(16, 0.42 * len(lista) + 2.4))
        y = np.arange(len(lista))
        for ax, (s_, rot) in zip(axs, SIT[:2]):
            ver = np.array([por[u][s_]['gargtot_GWh_ano' if s_ == 'garg' else 'exc_GWh_ano'] for u in lista])
            te = np.array([por[u][s_]['ter_GWh_ano'] for u in lista])
            hi = np.array([por[u][s_]['hid_GWh_ano'] for u in lista])
            com_b = 'batc_GWh_ano' in por[lista[0]][s_]
            pos, h_ = ((0.3, 0.1, -0.1, -0.3), 0.19) if com_b else ((0.27, 0.0, -0.27), 0.26)
            ax.barh(y + pos[0], ver, height=h_, color=COR['garg'] if s_ == 'garg' else COR['exc'], edgecolor='#8a8984',
                    label='vertimento por gargalo' if s_ == 'garg' else 'vertimento por excesso')
            ax.barh(y + pos[1], te, height=h_, color=COR['ter'], label='termelétrica gerada nessas horas')
            ax.barh(y + pos[2], hi, height=h_, color=COR['hid'], label='hidrelétrica gerada nessas horas')
            if com_b:
                ax.barh(y + pos[3], [por[u][s_]['batc_GWh_ano'] for u in lista], height=h_, color=COR['batc'],
                        label='carga das baterias nessas horas')
            ax.set_yticks(y, lista)
            ax.set_xlabel('GWh no ano (média dos cenários)')
            ax.set_title(rot, loc='left', fontsize=10)
            ax.grid(axis='x', color=GRADE, linewidth=0.6)
            ax.set_axisbelow(True)
            ax.legend(loc='lower right', fontsize=8, frameon=False)
        fig.suptitle('Vertimento × geração hidrelétrica e termelétrica' +
                     (' e carga das baterias' if G.get('com_bat') else '') + f' {artigo} nas mesmas horas, {ano}',
                     x=0.01, ha='left', fontsize=13, fontweight='bold')
        fig.tight_layout(rect=(0, 0, 1, 0.94))
        fig.savefig(os.path.join(saida, 'balanco_resumo.png'), dpi=130)
        plt.close(fig)


if __name__ == '__main__':
    main()
