"""Compara a classificação do vertimento (etapa 14) da v16_3 com a da v16_3_1 no MESMO caso, e mostra a parte
da geração distribuída (GD) em cada classe.

O que tem que dar igual (a v16_3_1 só dividiu a restrição elétrica em conexão + rede):
  total vertido, restrição elétrica (v16_3: restrição elétrica por rede = v16_3_1: restrição elétrica por conexão + restrição elétrica por rede),
  restrição elétrica por soma de circuitos, restrição energética e restrição operativa,
  no SIN, em cada subsistema e em cada estado, para o renovável e para as hidrelétricas.
Critério (o mesmo da conferência): OK = diferença até 0,5% (ou 0,5 GWh); ATENÇÃO = 0,5% a 2%; DIFERENTE = acima.

Como a v16_3_1 grava na mesma pasta resultados_uf_v16_3_4, guarde antes a classificação da v16_3:
  1) GUARDAR (antes de rodar a etapa 14 da v16_3_1): copia resultados_uf_v16_3_4\\classificacao_vertimento para
     resultados_uf_v16_3_4\\classificacao_vertimento_v16_3
  2) COMPARAR (depois da etapa 14 da v16_3_1): compara as duas pastas e grava em
     resultados_uf_v16_3_4\\comparacao_v16_3_x_v16_3_1:
       comparacao_classificacao.csv   cada grupo, fonte e classe: v16_3, v16_3_1, diferença e situação
       comparacao_gd.csv              GD e não GD em cada classe, nas duas versões (SIN, renovável)
       comparacao.txt                 resumo

Uso:
  python comparar_versoes.py "<pasta do caso>" --guardar [--substituir]
  python comparar_versoes.py "<pasta do caso>" [--antiga "<pasta da classificação da v16_3>"]
"""
import argparse
import csv
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import eh_gd                                                           # noqa: E402

PASTA_ANTIGA = 'classificacao_vertimento_v16_3'
CLASSES = [('total', 'total vertido', ['total_GWh'], ['total_GWh']),
           ('gargalo', 'restrição elétrica (v16_3: rede; v16_3_1: conexão + rede)', ['gargalo_rede_GWh'],
            ['gargalo_conexao_GWh', 'gargalo_rede_GWh']),
           ('soma', 'restrição elétrica por soma de circuitos', ['gargalo_soma_circuitos_GWh'], ['gargalo_soma_circuitos_GWh']),
           ('excesso', 'restrição energética', ['excesso_sistema_GWh'], ['excesso_sistema_GWh']),
           ('operativa', 'restrição operativa', ['restricao_operativa_GWh'], ['restricao_operativa_GWh'])]
NOVAS = [('gargalo_conexao_GWh', 'v16_3_1: restrição elétrica por conexão'), ('gargalo_rede_GWh', 'v16_3_1: restrição elétrica por rede')]


def br(x, c=1):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def ler(arq):
    if not os.path.exists(arq):
        return None
    with open(arq, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def situacao(a, b):
    d = abs(a - b)
    if d <= 0.5 or d <= 0.005 * max(abs(a), abs(b)):
        return 'OK'
    return 'ATENÇÃO' if d <= 0.02 * max(abs(a), abs(b)) else 'DIFERENTE'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--guardar', action='store_true', help='copia a classificação atual para a pasta da v16_3')
    p.add_argument('--substituir', action='store_true', help='com --guardar: substitui uma cópia que já exista')
    p.add_argument('--antiga', help=f'pasta da classificação da v16_3 (padrão: resultados_uf_v16_3_4\\{PASTA_ANTIGA})')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    res = caso if os.path.basename(caso.rstrip('\\/')) == 'resultados_uf_v16_3_4' else os.path.join(caso, 'resultados_uf_v16_3_4')
    atual = os.path.join(res, 'classificacao_vertimento')
    antiga = (a.antiga or os.path.join(res, PASTA_ANTIGA)).strip().strip('"')

    if a.guardar:
        resumo = ler(os.path.join(atual, 'classificacao_resumo.csv'))
        if resumo is None:
            sys.exit(f'ERRO: não achei {os.path.join(atual, "classificacao_resumo.csv")}: não há o que guardar.')
        if resumo and 'gargalo_conexao_GWh' in resumo[0]:
            sys.exit('ERRO: a classificação que está em resultados_uf_v16_3_4 já é da v16_3_1 (tem a restrição elétrica por conexão).\n'
                     'Para comparar, rode a etapa 14 da v16_3 (rodar_classificacao_vertimento.bat do pacote v16_3),\n'
                     'guarde com esta opção e depois rode a etapa 14 da v16_3_1.')
        if os.path.exists(antiga):
            if not a.substituir:
                sys.exit(f'ERRO: já existe {antiga}. Para substituir, escolha a opção de substituir.')
            shutil.rmtree(antiga)
        shutil.copytree(atual, antiga)
        print(f'Classificação da v16_3 guardada em:\n  {antiga}')
        print('Agora rode a etapa 14 da v16_3_1 e depois a opção COMPARAR.')
        return

    r_old = ler(os.path.join(antiga, 'classificacao_resumo.csv'))
    r_new = ler(os.path.join(atual, 'classificacao_resumo.csv'))
    if r_old is None:
        sys.exit(f'ERRO: não achei a classificação da v16_3 em {antiga}. Use antes a opção GUARDAR.')
    if r_new is None:
        sys.exit(f'ERRO: não achei {os.path.join(atual, "classificacao_resumo.csv")}. Rode a etapa 14 da v16_3_1.')
    if not r_new or 'gargalo_conexao_GWh' not in r_new[0]:
        sys.exit('ERRO: a classificação em resultados_uf_v16_3_4\\classificacao_vertimento não é da v16_3_1 (não tem o '
                 'restrição elétrica por conexão). Rode a etapa 14 da v16_3_1.')
    if r_old and 'gargalo_conexao_GWh' in r_old[0]:
        sys.exit(f'ERRO: a pasta {antiga} já é da v16_3_1. Ela tem que ter a classificação da v16_3.')
    saida = os.path.join(res, 'comparacao_v16_3_x_v16_3_1')
    os.makedirs(saida, exist_ok=True)

    old = {(r['tipo'], r['grupo'], r['fonte']): r for r in r_old}
    new = {(r['tipo'], r['grupo'], r['fonte']): r for r in r_new}
    linhas, cont = [], {'OK': 0, 'ATENÇÃO': 0, 'DIFERENTE': 0}
    so_um = sorted(set(old) ^ set(new))
    for k in sorted(set(old) & set(new), key=lambda k: (['SIN', 'subsistema', 'estado'].index(k[0])
                                                         if k[0] in ('SIN', 'subsistema', 'estado') else 9, k[1], k[2])):
        ro, rn = old[k], new[k]
        for cod, rot, co, cn in CLASSES:
            vo, vn = sum(n(ro.get(c)) for c in co), sum(n(rn.get(c)) for c in cn)
            st = situacao(vo, vn)
            cont[st] += 1
            linhas.append(list(k) + [rot, round(vo, 3), round(vn, 3), round(vn - vo, 3),
                                     round(100 * (vn - vo) / vo, 3) if vo else '', st])
        for c, rot in NOVAS:
            linhas.append(list(k) + [rot + ' (informativo)', '', round(n(rn.get(c)), 3), '', '', ''])
    with open(os.path.join(saida, 'comparacao_classificacao.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte', 'classe', 'v16_3_GWh', 'v16_3_1_GWh', 'diferenca_GWh', 'diferenca_pct',
                    'situacao'])
        w.writerows(linhas)

    # GD em cada classe (pelas usinas)
    u_old = ler(os.path.join(antiga, 'classificacao_usinas.csv')) or []
    u_new = ler(os.path.join(atual, 'classificacao_usinas.csv')) or []

    def por_gd(us, cols):
        tot, gd = 0.0, 0.0
        for r in us:
            if r.get('fonte') != 'ren':
                continue
            v = sum(n(r.get(c)) for c in cols)
            tot += v
            if eh_gd(r.get('usina', ''), r.get('tecnologia', '')):
                gd += v
        return tot, gd
    linhas_gd = []
    for cod, rot, co, cn in CLASSES + [('conexao', 'v16_3_1: restrição elétrica por conexão', [], ['gargalo_conexao_GWh']),
                                       ('rede', 'v16_3_1: restrição elétrica por rede', [], ['gargalo_rede_GWh'])]:
        to, go = por_gd(u_old, co) if co else ('', '')
        tn, gn = por_gd(u_new, cn)
        linhas_gd.append([rot, '' if to == '' else round(to, 3), '' if go == '' else round(go, 3),
                          round(100 * go / to, 2) if to else '', round(tn, 3), round(gn, 3),
                          round(100 * gn / tn, 2) if tn else ''])
    with open(os.path.join(saida, 'comparacao_gd.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['classe (SIN, renovável)', 'v16_3_total_GWh', 'v16_3_GD_GWh', 'v16_3_pct_GD', 'v16_3_1_total_GWh',
                    'v16_3_1_GD_GWh', 'v16_3_1_pct_GD'])
        w.writerows(linhas_gd)

    # resumo
    txt = ['COMPARAÇÃO DA CLASSIFICAÇÃO (ETAPA 14): v16_3 x v16_3_1', '',
           f'v16_3  : {antiga}', f'v16_3_1: {atual}', '',
           f'Resultado: {cont["OK"]} OK, {cont["ATENÇÃO"]} ATENÇÃO, {cont["DIFERENTE"]} DIFERENTE '
           f'({len(set(old) & set(new))} grupos x {len(CLASSES)} classes)', '']
    if so_um:
        txt.append(f'AVISO: {len(so_um)} grupos aparecem só em uma das versões: '
                   + ', '.join('/'.join(k) for k in so_um[:8]))
        txt.append('')
    for fonte, nome in (('ren', 'renovável'), ('hid', 'hidrelétricas')):
        ro, rn = old.get(('SIN', 'SIN', fonte)), new.get(('SIN', 'SIN', fonte))
        if not ro or not rn:
            continue
        txt.append(f'SIN, {nome} (GWh):')
        for cod, rot, co, cn in CLASSES:
            vo, vn = sum(n(ro.get(c)) for c in co), sum(n(rn.get(c)) for c in cn)
            txt.append(f'  {rot:<50} v16_3 {br(vo):>14}   v16_3_1 {br(vn):>14}   {situacao(vo, vn)}')
        txt.append(f'  {"   dos quais restrição elétrica por conexão (v16_3_1)":<50} {"":>20}   v16_3_1 '
                   f'{br(n(rn.get("gargalo_conexao_GWh"))):>14}')
        txt.append('')
    txt.append('Geração distribuída (GD) no vertimento renovável do SIN, v16_3_1 (GWh e % de cada classe):')
    for rot, _, _, _, tn, gn, pg in linhas_gd:
        txt.append(f'  {rot:<50} GD {br(gn):>12} de {br(tn):>14}  ({br(pg) if pg != "" else "-"}%)')
    txt.append('')
    if cont['DIFERENTE'] or cont['ATENÇÃO']:
        txt.append('Há diferenças: confira se as duas classificações são do MESMO caso e ano, e se as duas foram '
                   'rodadas depois da mesma etapa 6 (mesma referência e banda das áreas isoladas). Veja as linhas '
                   'em comparacao_classificacao.csv.')
    else:
        txt.append('As classes são as mesmas nas duas versões: a v16_3_1 só dividiu a restrição elétrica em conexão + rede.')
    with open(os.path.join(saida, 'comparacao.txt'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(txt) + '\n')
    print('\n'.join(txt))
    print(f'\nArquivos em {saida}: comparacao.txt, comparacao_classificacao.csv, comparacao_gd.csv')


if __name__ == '__main__':
    main()
