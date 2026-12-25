"""
Elementos da rede mês a mês numa hora (ou intervalo de horas) e num cenário (v16_3_4).

É a tabela "Elementos da rede mês a mês" da apresentação, mas sem a média dos 100 cenários: para o cenário
escolhido, mostra o MW médio de vertimento de eólica e solar (com a GD solar) que cada linha, trafo ou soma de
circuitos prendeu naquela hora, em cada mês (média dos dias do mês, só nesse cenário).

A conta é a mesma da etapa 20 (motivo_restricao.py), rodada só para o cenário pedido, com a saída numa pasta à
parte. Os resultados das etapas já rodadas não mudam.

Uso: dois cliques em rodar_elementos_cenario.bat, ou
    python elementos_cenario.py <pasta do caso> --ano 2036 [--cenario 50 --horas 13]

Saída em <caso>\\resultados_uf_v16_3_5\\elementos_cenario\\cen<NNN>_<horas>\\:
  tabela_elementos_mes_<horas>.csv   elementos x meses (MW médio naquela hora, nesse cenário) + ano
  tabela_elementos_mes_<horas>.png   a mesma tabela, como a do slide (mais escuro = mais vertimento)
  motivo_restricao_*.csv / .png      os resultados completos da etapa 20 para esse cenário
"""
import argparse
import csv
import os
import subprocess
import sys
import time

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt                                                  # noqa: E402

sys.dont_write_bytecode = True
from _base import TOL_GARGALO, tol_gravada, ler_periodos                          # noqa: E402

PASTA_RES = 'resultados_uf_v16_3_5'
MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
SEM = 'sem restrição no limite'                     # classe da etapa 20: o preço separa sem circuito no limite
N_LINHAS = 25


def br(x, c=1):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def rotulo(r):
    t = r['tipo_elemento']
    if t.startswith('soma'):
        return 'Soma ' + r['elemento']
    return r['elemento']


def tabela(pasta, per, cen, ano):
    """Lê motivo_restricao_elementos_mes_hora.csv da pasta e grava a tabela elementos x meses do período."""
    arq = os.path.join(pasta, 'motivo_restricao_elementos_mes_hora.csv')
    with open(arq, encoding='utf-8-sig', newline='') as f:
        rs = [r for r in csv.DictReader(f) if r['periodo'] == per['rot']]
    val, info, sem = {}, {}, {m: 0.0 for m in MESES + ['ano']}
    for r in rs:
        m = 'ano' if r['mes'] == 'ano' else MESES[int(r['mes']) - 1]
        v = float(r['MWmed_atribuido'] or 0)
        if r['classe'] == SEM:
            sem[m] += v
            continue
        k = (r['elemento'], r['tipo_elemento'])
        val.setdefault(k, {})[m] = val.get(k, {}).get(m, 0.0) + v
        info[k] = r
    mx = {k: max(d.get(m, 0.0) for m in MESES) for k, d in val.items()}
    ks = [k for k in mx if mx[k] >= 0.05]
    ks.sort(key=lambda k: (-val[k].get('ano', 0.0), -mx[k]))
    fora = len(ks) - N_LINHAS
    ks = ks[:N_LINHAS]
    base = os.path.join(pasta, f'tabela_elementos_mes_{per["arq"]}')
    with open(base + '.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, delimiter=';')
        w.writerow([f'Cenário {cen}, {per["desc"]}, {ano}: MW médio de eólica e solar atribuído ao elemento '
                    f'(média dos dias do mês, só nesse cenário)'])
        w.writerow(['elemento', 'tipo', 'UF'] + MESES + ['ano'])
        for k in ks:
            r = info[k]
            uf = '-'.join(sorted({r['uf_de'], r['uf_para']} - {''})) or '-'
            w.writerow([rotulo(r), r['tipo_elemento'], uf] + [br(val[k].get(m, 0.0), 2) for m in MESES + ['ano']])
        w.writerow(['Sem circuito no limite (complexo solar RALTO, PB: o preço separa no trafo de 3 enrolamentos)', '', ''] +
                   [br(sem[m], 2) for m in MESES + ['ano']])
    # figura (v16_3_5: sem os elementos de conexão; o .csv acima tem todos)
    from _base import OCULTAR_CONEXAO_REN
    ks_f = [k for k in ks if not (OCULTAR_CONEXAO_REN and str(info[k].get('classe', '')).startswith('conex'))]
    linhas = [[rotulo(info[k]), '-'.join(sorted({info[k]['uf_de'], info[k]['uf_para']} - {''})) or '-'] +
              [val[k].get(m, 0.0) for m in MESES + ['ano']] for k in ks_f]
    linhas.append(['Sem circuito no limite (RALTO, PB)', ''] + [sem[m] for m in MESES + ['ano']])
    vm = max([x for L in linhas[:-1] for x in L[2:14]] + [1e-9])
    nl = len(linhas)
    H = 1.0 + 0.3 * (nl + 1)
    fig = plt.figure(figsize=(15, H))
    ax = fig.add_axes([0.01, 0.35 / H, 0.98, 0.3 * (nl + 1) / H])
    ax.axis('off')
    cab = ['Elemento', 'UF'] + MESES + ['Ano']
    txt = [[L[0], L[1]] + [('–' if x < 0.05 else br(x)) for x in L[2:]] for L in linhas]
    cores = []
    for i, L in enumerate(linhas):
        c = ['white', 'white']
        for j, x in enumerate(L[2:]):
            if j < 12 and i < nl - 1 and x >= 0.05:
                kk = min(1.0, (x / vm) ** 0.5)
                c.append(tuple((1 - kk) + kk * a for a in (0xC0 / 255, 0x2A / 255, 0x2A / 255)))
            else:
                c.append('#f3f5f8' if j == 12 or i == nl - 1 else 'white')
        cores.append(c)
    t = ax.table(cellText=txt, colLabels=cab, cellColours=cores, bbox=[0, 0, 1, 1], cellLoc='right',
                 colLoc='center', colWidths=[0.27, 0.06] + [0.052] * 12 + [0.06])
    t.auto_set_font_size(False)
    t.set_fontsize(8.5)
    for (i, j), c in t.get_celld().items():
        c.set_edgecolor('#d9d9d9')
        if i == 0:
            c.set_facecolor('#1f4e79')
            c.get_text().set_color('white')
            c.get_text().set_fontweight('bold')
        elif j == 0:
            c.get_text().set_ha('left')
            c.PAD = 0.02
        if i > 0 and 2 <= j <= 13 and i - 1 < nl - 1:
            x = linhas[i - 1][j]
            if x >= 0.05 and min(1.0, (x / vm) ** 0.5) > 0.55:
                c.get_text().set_color('white')
                c.get_text().set_fontweight('bold')
        if i == nl or j == 14:
            c.get_text().set_fontweight('bold')
    fig.suptitle(f'Elementos da rede mês a mês: cenário {cen}, {per["desc"]}, {ano}\n'
                 f'MW médio de eólica e solar (com a GD solar) atribuído a cada elemento, média dos dias do mês, só '
                 f'nesse cenário (não é média dos cenários)', x=0.01, y=0.99, ha='left', va='top', fontsize=10.5,
                 fontweight='bold')
    nota = 'Mais escuro = mais vertimento. Última linha: o CMO muda sem circuito no limite (numa linha abaixo do limite, ou perdas).'
    if fora > 0:
        nota += f' Mais {fora} elementos com menos vertimento estão só no .csv da etapa 20 nesta pasta.'
    fig.text(0.01, 0.01, nota, fontsize=8.5, color='#555555')
    fig.savefig(base + '.png', dpi=130, bbox_inches='tight')
    plt.close(fig)
    return base


def rodar(caso, ano, cen, txt_horas, tol):
    pers = ler_periodos(txt_horas)
    if not pers:
        print('   Horas não entendidas. Exemplos: 13   ou   12-15   ou   13 19')
        return None
    pasta = os.path.join(caso, PASTA_RES, 'elementos_cenario',
                         f'cen{cen:03d}_' + '_'.join(p['arq'] for p in pers))
    os.makedirs(pasta, exist_ok=True)
    print(f'\nCenário {cen}, ' + '; '.join(p['desc'] for p in pers) + ': rodando a conta da etapa 20 só nesse cenário '
          '(alguns minutos)...')
    t0 = time.time()
    aqui = os.path.dirname(os.path.abspath(__file__))
    cmd = [sys.executable, os.path.join(aqui, 'motivo_restricao.py'), caso, '--ano', str(ano), '--cenario', str(cen),
           '--horas', ' '.join(p['rot'] for p in pers), '--saida', pasta, '--tolerancia', str(tol), '--sem-mapas']
    r = subprocess.run(cmd, cwd=aqui)
    if r.returncode != 0:
        print('   ERRO na conta da etapa 20 (mensagens acima).')
        return None
    for p in pers:
        b = tabela(pasta, p, cen, ano)
        print(f'   tabela: {b}.png e .csv')
    print(f'   pronto em {time.time() - t0:.0f} s: {pasta}')
    return pasta


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2036)
    p.add_argument('--cenario', type=int, help='número do cenário (1 a 100)')
    p.add_argument('--horas', help='13, 12-15 ou "13 19" (horas de 1 a 24: hora 13 = das 12h às 13h)')
    p.add_argument('--tolerancia', type=float, help='$/MWh (padrão: a da última rodada; sem ela, 3)')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    res = os.path.join(caso, PASTA_RES)
    tol = a.tolerancia or tol_gravada(res) or TOL_GARGALO
    print(f'Tolerância para restrição elétrica: {tol:g} $/MWh')
    if a.cenario and a.horas:
        if rodar(caso, a.ano, a.cenario, a.horas, tol) is None:
            sys.exit(1)
        return
    while True:
        print('\nEscolha (só Enter sai):')
        t = input('Cenário (1 a 100; vários: 1 50 100): ').strip()
        if not t:
            return
        try:
            cens = [int(x) for x in t.replace(',', ' ').split()]
        except ValueError:
            print('   Use números, por exemplo: 50   ou   1 50 100')
            continue
        if any(not 1 <= c <= 100 for c in cens):
            print('   Cenário de 1 a 100.')
            continue
        h = input('Horas (13 = das 12h às 13h; 12-15 = das 11h às 15h; 13 19 = as duas): ').strip()
        if not h:
            return
        pasta = None
        for c in cens:
            pasta = rodar(caso, a.ano, c, h, tol) or pasta
        if os.name == 'nt' and pasta:
            os.startfile(pasta)


if __name__ == '__main__':
    main()
