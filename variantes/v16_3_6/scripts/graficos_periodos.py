"""Gráficos dos slides principais nas HORAS ESCOLHIDAS (etapa 22, v16_3_1).

As horas vêm do rodar_tudo.bat (gravadas em resultados_uf_v16_3_6\\horas_analise.txt) ou de --horas: uma hora ("19"),
uma faixa ("18-22") ou várias ("13 18-22"). Horas de 1 a 24, como nos gráficos: hora 19 = das 18h às 19h;
faixa 18-22 = das 17h às 22h. Só lê CSVs que as etapas 14 e 20 já gravaram (não abre nenhum .bin).

Para cada período de horas, em <caso>\\resultados_uf_v16_3_6\\periodos\\<horas>:
  resumo_SIN.png                        vertimento renovável e hidrelétrico nessas horas, por tipo e tecnologia
                                        (como os slides "Resumo do SIN" e "Vertimento por tecnologia")
  geracao_vertimento_tecnologia_SIN.png geração e vertimento renovável mês a mês por tecnologia, só nessas
                                        horas, e o % vertido (como o slide "Geração e vertimento mês a mês")
  classificacao_mes_SIN.png             tipo de curtailment mês a mês nessas horas (renovável e hidrelétrico)
  classificacao_subsistemas.png         tipo de curtailment por subsistema nessas horas (como o slide 8)
  classificacao_estados.png             os estados que mais vertem nessas horas, por tipo (como o slide 6)
  hidreletricas.png                     as hidrelétricas que mais vertem nessas horas (como o slide 14)
  resumo_periodo.csv                    os números de todos esses gráficos
Os outros resultados nas mesmas horas ficam nas pastas de cada etapa: mapas\\por_periodo e por_mes_hora
(etapa 18), mapas_rede\\por_periodo e por_mes (etapa 19), motivo_restricao\\por_periodo (etapa 20) e o
balanço de cada mês com essas horas destacadas (balanco_*\\por_mes, etapa 10).

GWh nessas horas = soma, nos dias do ano, só das horas do período (média dos cenários). MW médio = média
dessas horas nos dias do ano.

Uso:
  python graficos_periodos.py "<pasta do caso>" [--ano 2030] [--horas "18-22"]
"""
import argparse
import collections
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import periodos_do_caso, TXT_GD_LONGO, OCULTAR_CONEXAO_REN, ocultar_conexao                                # noqa: E402
from graficos_uf import MESES, TEXTO, TEXTO2, GRADE, FUNDO, TEC_COR, TEC_NOME, plt, np  # noqa: E402
from classificacao_vertimento import CLASSES, CHAVES                             # noqa: E402

ORDEM_TEC = ['Eolica', 'Solar', 'GD Solar', 'Biomassa', 'Outras GD', 'PCH']
COR = {ch: c for (_, _, c), ch in zip(CLASSES, CHAVES)}
NOME = {ch: nm for (_, nm, _), ch in zip(CLASSES, CHAVES)}
CURTO = {'gargalo_conexao': 'restrição elétrica por conexão', 'gargalo_rede': 'restrição elétrica por rede', 'gargalo_soma_circuitos':
         'restrição elétrica por soma de circuitos', 'excesso_sistema': 'restrição energética', 'restricao_operativa':
         'restrição operativa', 'gargalo_dupla': 'restrição elétrica dupla (soma + rede)'}


def br(x, c=0):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def ler(caminho):
    # v16_3_5: para DESENHAR, a conexão das renováveis sai dos CSVs de classificação (ver OCULTAR_CONEXAO_REN em _base)
    if OCULTAR_CONEXAO_REN and os.path.basename(caminho) == 'vertimento_tecnologia_mes_hora.csv':
        alt = caminho[:-4] + '_sem_conexao.csv'
        if os.path.exists(alt):
            caminho = alt
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    return ocultar_conexao(rows) if os.path.basename(caminho).startswith('classificacao_') else rows


def n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def ordem_tec(ts):
    return sorted(ts, key=lambda t: (ORDEM_TEC.index(t) if t in ORDEM_TEC else 99, t))


def formato(ax, eixo):
    from matplotlib.ticker import FuncFormatter
    (ax.xaxis if eixo == 'x' else ax.yaxis).set_major_formatter(FuncFormatter(lambda v, _: br(v)))


def barras_empilhadas(ax, rotulos, dados, chaves, cores, nomes, horizontal=True, fmt_total=True):
    """dados[chave] = array por rótulo."""
    pos = np.arange(len(rotulos))
    base = np.zeros(len(rotulos))
    tot = sum(dados[k] for k in chaves) if chaves else base
    for k in chaves:
        v = dados[k]
        if horizontal:
            ax.barh(pos, v, left=base, color=cores[k], height=0.72, edgecolor=FUNDO, linewidth=0.6,
                    label=nomes[k] if np.any(np.asarray(v)) else None)        # v16_3_5: classe zero fora da legenda
        else:
            ax.bar(pos, v, bottom=base, color=cores[k], width=0.75, edgecolor=FUNDO, linewidth=0.6,
                   label=nomes[k] if np.any(np.asarray(v)) else None)
        base += v
    if fmt_total:
        for i, t in enumerate(tot):
            if t > 0:
                if horizontal:
                    ax.text(t, i, f'  {br(t)}', va='center', fontsize=8, color=TEXTO2)
                else:
                    ax.text(i, t, br(t), ha='center', va='bottom', fontsize=7.5, color=TEXTO2)
    if horizontal:
        ax.set_yticks(pos, rotulos)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        formato(ax, 'x')
    else:
        ax.set_xticks(pos, rotulos)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        formato(ax, 'y')
    ax.set_axisbelow(True)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    return tot


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--horas', help='ex.: "19", "18-22" ou "13 18-22" (padrão: as escolhidas no rodar_tudo; sem elas, 13 19)')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    res = caso if os.path.basename(caso.rstrip('\\/')) == 'resultados_uf_v16_3_6' else os.path.join(caso, 'resultados_uf_v16_3_6')
    pc = os.path.join(res, 'classificacao_vertimento')
    mh = ler(os.path.join(pc, 'classificacao_mes_hora.csv'))
    if not mh:
        sys.exit('ERRO: não achei classificacao_vertimento\\classificacao_mes_hora.csv: rode antes a etapa 14 da v16_3_1.')
    if 'dias' not in mh[0]:
        sys.exit('ERRO: o classificacao_mes_hora.csv é de uma versão anterior: rode de novo a etapa 14 da v16_3_1.')
    tv = ler(os.path.join(pc, 'vertimento_tecnologia_mes_hora.csv')) or []
    tg = ler(os.path.join(pc, 'geracao_tecnologia_mes_hora.csv')) or []
    um = ler(os.path.join(pc, 'classificacao_usinas_mes.csv')) or []
    PER = periodos_do_caso(res, a.horas)
    print('Horas: ' + '; '.join(p_['desc'] for p_ in PER))
    meses = sorted({int(r['mes']) for r in mh})
    feitos = []
    for per in PER:
        H = set(per['horas'])
        quando = f'{per["desc"]}, {a.ano}'
        saida = os.path.join(res, 'periodos', per['arq'])
        os.makedirs(saida, exist_ok=True)
        linhas_csv = []
        # --- classes por grupo (GWh nessas horas) e mês ---------------------------------------------
        G = collections.defaultdict(lambda: collections.defaultdict(float))     # (tipo, grupo, fonte) -> chave -> GWh
        Gm = collections.defaultdict(lambda: collections.defaultdict(float))    # (fonte, mês) -> chave -> GWh (SIN)
        horas_ano = 0.0
        for r in mh:
            if int(r['hora']) not in H:
                continue
            d = n(r['dias'])
            k = (r['tipo'], r['grupo'], r['fonte'])
            for ch in CHAVES + ('total',):
                v = n(r.get(f'{ch}_MW_medio')) * d / 1000.0
                G[k][ch] += v
                if r['tipo'] == 'SIN':
                    Gm[(r['fonte'], int(r['mes']))][ch] += v
            if r['tipo'] == 'SIN' and r['fonte'] == 'ren':
                horas_ano += d
        for k, v in sorted(G.items()):
            linhas_csv.append(dict(tabela='classes', tipo=k[0], grupo=k[1], fonte=k[2], mes='ano',
                                   **{f'{ch}_GWh': round(v[ch], 3) for ch in ('total',) + CHAVES}))
        # --- tecnologia (vertimento e geração) por mês -----------------------------------------------
        TV = collections.defaultdict(lambda: collections.defaultdict(float))    # mês -> tec -> GWh (SIN)
        TVu = collections.defaultdict(lambda: collections.defaultdict(float))   # UF -> tec -> GWh
        TG = collections.defaultdict(lambda: collections.defaultdict(float))
        for r in tv:
            if int(r['hora']) in H:
                if r['grupo'] == 'SIN':
                    TV[int(r['mes'])][r['tecnologia']] += n(r['GWh_no_mes_nesta_hora'])
                else:
                    TVu[r['grupo']][r['tecnologia']] += n(r['GWh_no_mes_nesta_hora'])
        for r in tg:
            if int(r['hora']) in H:
                TG[int(r['mes'])][r['tecnologia']] += n(r['GWh_no_mes_nesta_hora'])
        ts = ordem_tec({t for d in list(TV.values()) + list(TG.values()) for t in d})
        cor_t = {t: TEC_COR.get(t, '#8c8b84') for t in ts}
        nome_t = {t: TEC_NOME.get(t, t) for t in ts}
        for mm in meses:
            for t in ts:
                linhas_csv.append(dict(tabela='tecnologia_SIN', tipo='SIN', grupo='SIN', fonte='ren', mes=mm,
                                       tecnologia=t, vertimento_GWh=round(TV[mm][t], 3), geracao_GWh=round(TG[mm][t], 3)))

        # 1) resumo do SIN ------------------------------------------------------------------------------
        fig, axs = plt.subplots(1, 3, figsize=(18, 6.2), gridspec_kw=dict(width_ratios=[1.1, 1.1, 1]))
        for ax, fonte, tit in ((axs[0], 'ren', 'Vertimento renovável'), (axs[1], 'hid', 'Hidrelétrico turbinável')):
            g = G.get(('SIN', 'SIN', fonte), {})
            chs = [ch for ch in CHAVES if not (fonte == 'ren' and ch in ('restricao_operativa', 'gargalo_conexao') and not g.get(ch, 0))]
            vals = [g.get(ch, 0) for ch in chs]                # v16_3_5: sem a operativa (zero) nas renováveis
            tot = sum(vals)
            y = np.arange(len(chs))[::-1]
            ax.barh(y, vals, color=[COR[ch] for ch in chs], height=0.65)
            for yy, v in zip(y, vals):
                ax.text(v, yy, f'  {br(v)} GWh ({br(100 * v / tot, 1) if tot else "0"}%)', va='center', fontsize=8.5,
                        color=TEXTO)
            ax.set_yticks(y, [CURTO[ch] for ch in chs], fontsize=8.5)
            formato(ax, 'x')
            ax.set_xlim(0, max(vals + [1e-9]) * 1.5)
            ax.set_title(f'{tit}: {br(tot)} GWh nessas horas', loc='left', fontsize=10.5)
            ax.grid(axis='x', color=GRADE, linewidth=0.6)
            ax.set_axisbelow(True)
            for sp in ('top', 'right'):
                ax.spines[sp].set_visible(False)
        tt = {t: sum(TV[mm][t] for mm in meses) for t in ts}
        tg_t = {t: sum(TG[mm][t] for mm in meses) for t in ts}
        y = np.arange(len(ts))[::-1]
        axs[2].barh(y, [tt[t] for t in ts], color=[cor_t[t] for t in ts], height=0.65)
        for yy, t in zip(y, ts):
            pct = 100 * tt[t] / (tt[t] + tg_t[t]) if tt[t] + tg_t[t] > 0 else 0
            axs[2].text(tt[t], yy, f'  {br(tt[t])} GWh' + (f' ({br(pct, 1)}% vertido)' if tg else ''), va='center',
                        fontsize=8.5, color=TEXTO)
        axs[2].set_yticks(y, [nome_t[t] for t in ts], fontsize=8.5)
        formato(axs[2], 'x')
        axs[2].set_xlim(0, max(list(tt.values()) + [1e-9]) * 1.6)
        axs[2].set_title('Vertimento renovável por tecnologia', loc='left', fontsize=10.5)
        axs[2].grid(axis='x', color=GRADE, linewidth=0.6)
        for sp in ('top', 'right'):
            axs[2].spines[sp].set_visible(False)
        fig.suptitle(f'Resumo do SIN nas horas escolhidas: {quando}', x=0.01, ha='left', fontsize=14,
                     fontweight='bold')
        fig.text(0.01, 0.9, f'GWh = soma só dessas horas nos dias do ano (média dos cenários); {br(horas_ano)} horas no '
                 f'ano. Renovável {TXT_GD_LONGO}. % vertido = vertimento ÷ (geração + vertimento).', fontsize=8.5,
                 color=TEXTO2)
        fig.subplots_adjust(left=0.155, right=0.97, top=0.82, bottom=0.08, wspace=0.78)   # v16_3_5: rótulos inteiros
        arq = os.path.join(saida, 'resumo_SIN.png')
        fig.savefig(arq, dpi=120)
        plt.close(fig)
        feitos.append(arq)

        # 2) geração e vertimento mês a mês por tecnologia ---------------------------------------------
        if ts:
            fig, axs = plt.subplots(3, 1, figsize=(15, 12.5), gridspec_kw=dict(height_ratios=[1, 1, 0.8]))
            rot_m = [MESES[mm - 1] for mm in meses]
            for ax, D, tit in ((axs[0], TG, 'Geração renovável (GWh no mês, só nessas horas)'),
                               (axs[1], TV, 'Vertimento renovável (GWh no mês, só nessas horas)')):
                if not any(sum(D[mm].values()) for mm in meses):
                    ax.text(0.5, 0.5, 'sem dados (gergnd não encontrado)' if D is TG else 'sem vertimento nessas horas',
                            transform=ax.transAxes, ha='center', color=TEXTO2)
                barras_empilhadas(ax, rot_m, {t: np.array([D[mm][t] for mm in meses]) for t in ts}, ts, cor_t, nome_t,
                                  horizontal=False)
                ax.set_title(tit, loc='left', fontsize=10.5)
                ax.legend(loc='upper left', bbox_to_anchor=(1.0, 1.0), fontsize=8.5, frameon=False)
            for t in ts:
                v = np.array([TV[mm][t] for mm in meses])
                g = np.array([TG[mm][t] for mm in meses])
                with np.errstate(invalid='ignore', divide='ignore'):
                    pct = np.where(v + g > 0, 100 * v / (v + g), np.nan)
                axs[2].plot(rot_m, pct, marker='o', ms=3.5, color=cor_t[t], label=nome_t[t])
            axs[2].set_title('% vertido = vertimento ÷ (geração + vertimento), por tecnologia, nessas horas', loc='left',
                             fontsize=10.5)
            axs[2].set_ylabel('%')
            axs[2].grid(axis='y', color=GRADE, linewidth=0.6)
            axs[2].legend(loc='upper left', bbox_to_anchor=(1.0, 1.0), fontsize=8.5, frameon=False)
            for sp in ('top', 'right'):
                axs[2].spines[sp].set_visible(False)
            fig.suptitle(f'SIN: geração e vertimento renovável mês a mês por tecnologia, {quando}', x=0.01, ha='left',
                         fontsize=13.5, fontweight='bold')
            fig.subplots_adjust(left=0.06, right=0.86, top=0.93, bottom=0.04, hspace=0.32)
            arq = os.path.join(saida, 'geracao_vertimento_tecnologia_SIN.png')
            fig.savefig(arq, dpi=115)
            plt.close(fig)
            feitos.append(arq)

        # 3) tipo de curtailment mês a mês (SIN) ---------------------------------------------------------
        fig, axs = plt.subplots(1, 2, figsize=(17, 6.2))
        rot_m = [MESES[mm - 1] for mm in meses]
        for ax, fonte, tit in ((axs[0], 'ren', 'Renovável'), (axs[1], 'hid', 'Hidrelétrico turbinável')):
            barras_empilhadas(ax, rot_m, {ch: np.array([Gm[(fonte, mm)][ch] for mm in meses]) for ch in CHAVES},
                              list(CHAVES), COR, NOME, horizontal=False)
            ax.set_title(f'{tit}: GWh no mês nessas horas, por tipo', loc='left', fontsize=10.5)
        axs[0].legend(loc='upper left', fontsize=8, frameon=False)
        fig.suptitle(f'SIN: tipo de curtailment mês a mês, {quando}', x=0.01, ha='left', fontsize=13.5,
                     fontweight='bold')
        fig.subplots_adjust(left=0.05, right=0.99, top=0.86, bottom=0.08, wspace=0.12)
        arq = os.path.join(saida, 'classificacao_mes_SIN.png')
        fig.savefig(arq, dpi=115)
        plt.close(fig)
        feitos.append(arq)

        # 4) subsistemas e 5) estados -----------------------------------------------------------------------
        for tipo, nome_arq, rot, top in (('subsistema', 'classificacao_subsistemas.png', 'subsistema', 20),
                                         ('estado', 'classificacao_estados.png', 'estado (os que mais vertem)', 15)):
            grupos = collections.defaultdict(lambda: collections.defaultdict(float))
            for (t_, g_, f_), v in G.items():
                if t_ == tipo:
                    for ch in CHAVES + ('total',):
                        grupos[g_][ch] += v[ch]                  # renovável + hidrelétrico, como o slide 8
            lista = sorted([g_ for g_ in grupos if grupos[g_]['total'] > 0.05], key=lambda g_: grupos[g_]['total'])
            lista = lista[-top:]
            if not lista:
                continue
            fig, axs = plt.subplots(1, 2, figsize=(17, 0.42 * len(lista) + 2.6), gridspec_kw=dict(width_ratios=[1.6, 1]))
            barras_empilhadas(axs[0], lista, {ch: np.array([grupos[g_][ch] for g_ in lista]) for ch in CHAVES},
                              list(CHAVES), COR, NOME)
            axs[0].set_title('GWh nessas horas no ano (renovável + hidrelétrico turbinável)', loc='left', fontsize=10)
            axs[0].legend(loc='lower right', fontsize=8, frameon=False)
            pct = {ch: np.array([100 * grupos[g_][ch] / grupos[g_]['total'] for g_ in lista]) for ch in CHAVES}
            barras_empilhadas(axs[1], lista, pct, list(CHAVES), COR, NOME, fmt_total=False)
            axs[1].set_xlim(0, 100)
            axs[1].set_title('% de cada tipo', loc='left', fontsize=10)
            fig.suptitle(f'Tipo de curtailment por {rot}, {quando}', x=0.01, ha='left', fontsize=13.5,
                         fontweight='bold')
            fig.tight_layout(rect=(0, 0, 1, 0.94))
            arq = os.path.join(saida, nome_arq)
            fig.savefig(arq, dpi=115)
            plt.close(fig)
            feitos.append(arq)

        # 6) hidrelétricas que mais vertem nessas horas --------------------------------------------------------
        hid = [r for r in um if r.get('fonte') == 'hid' and r.get('mes') == 'ano' and r.get('periodo') == per['rot']]
        if hid:
            hid = sorted(hid, key=lambda r: n(r['total_GWh']))[-15:]
            fig, ax = plt.subplots(figsize=(13, 0.42 * len(hid) + 2.4))
            barras_empilhadas(ax, [r['usina'] for r in hid],
                              {ch: np.array([n(r.get(f'{ch}_GWh')) for r in hid]) for ch in CHAVES}, list(CHAVES), COR,
                              NOME)
            ax.set_xlabel('MW médio vertido nessas horas (média do ano e dos cenários)')
            ax.legend(loc='lower right', fontsize=8, frameon=False)
            fig.suptitle(f'Hidrelétricas que mais vertem água turbinável, {quando}', x=0.01, ha='left', fontsize=13.5,
                         fontweight='bold')
            fig.tight_layout(rect=(0, 0, 1, 0.93))
            arq = os.path.join(saida, 'hidreletricas.png')
            fig.savefig(arq, dpi=115)
            plt.close(fig)
            feitos.append(arq)
            for r in reversed(hid):
                linhas_csv.append(dict(tabela='hidreletricas', tipo='usina', grupo=r['usina'], fonte='hid', mes='ano',
                                       total_GWh=r['total_GWh'], obs='MW médio nessas horas (coluna total_GWh)'))
        # estados por tecnologia (renovável)
        for u, d in sorted(TVu.items()):
            for t, v in d.items():
                linhas_csv.append(dict(tabela='tecnologia_estado', tipo='estado', grupo=u, fonte='ren', mes='ano',
                                       tecnologia=t, vertimento_GWh=round(v, 3)))
        campos = list(dict.fromkeys(k for ln in linhas_csv for k in ln))
        with open(os.path.join(saida, 'resumo_periodo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.DictWriter(f, fieldnames=campos, restval='')
            w.writeheader()
            w.writerows(linhas_csv)
        print(f'  {per["desc"]}: {len([x for x in feitos if os.path.dirname(x) == saida])} gráficos em {saida}')
    print(f'Fim: {len(feitos)} gráficos.')


if __name__ == '__main__':
    main()
