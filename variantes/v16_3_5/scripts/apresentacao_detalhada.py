"""Apresentação detalhada (.pptx): balanço, situação de cada hora e circuitos no limite, para o
Brasil, cada subsistema e cada estado, com explicações em cada slide.

Usa só os gráficos (SIN completo: balanco_sin, graficos\\*_sin.png/SIN.png e baterias\\bateria_SIN.png):
  graficos\\ranking_*.png, vertimento_tecnologia*.png, mapa_calor_vergnd_*.png, injecao_x_vertimento*.png
  (por estado e por subsistema)
  balanco_uf\\balanco_<UF>.png, balanco_subsistema\\balanco_<ID>.png (+ balanco_resumo.png)
  relacao_gargalo\\ocorrencias_estados.png, gargalo_subsistema\\ocorrencias_subsistemas.png
  gargalo_linhas\\circuitos_horas_no_limite*.png, circuitos_sobrecarga_nao_monitorados*.png,
  circuitos_vertimento*.png (Brasil) e os mesmos em circuitos_por_estado\\ e circuitos_por_subsistema\\
  baterias\\baterias_reducao_*.png e baterias\\por_subsistema|por_estado\\bateria_<ID>.png
Cada slide traz à direita um quadro "Como ler" e, nas anotações do apresentador, a explicação
completa. Os estados e subsistemas aparecem na ordem do vertimento (do maior para o menor).

Uso:
  python apresentacao_detalhada.py "<pasta do caso>" [--ano 2030] [--saida <pasta>]
Saída: <caso>\\resultados_uf_v16_3_5\\apresentacao\\apresentacao_detalhada_<ano>.pptx
Requer python-pptx (python -m pip install python-pptx).
"""
import argparse
import datetime
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import TXT_GD_LONGO, tol_dos_resultados  # noqa: E402
from apresentacao import Deck, numeros, br, NOME_UF, LER_BAT, LER_BAT_RED, TEXTO_BATERIAS   # noqa: E402
from graficos_uf import ORDEM_UF                                                  # noqa: E402
from gargalo_cmo import modo_referencia                                           # noqa: E402

# --- textos de explicação de cada tipo de gráfico ------------------------------------
LER = {
    'balanco': ['Como ler',
                '• Barras empilhadas: o que gerou em cada hora do dia (média do ano): hidrelétrica, '
                'termelétrica, descarga das baterias e renovável.',
                '• Rosa acima da linha preta: carga das baterias (consumo).',
                '• Linha preta: carga. Abaixo dela, o que foi consumido no próprio local.',
                '• Contorno roxo: o que foi exportado (tracejado = importado).',
                '• Hachurado no topo: o que foi vertido (vermelho = restrição elétrica, cinza = restrição energética).',
                '• Meio: o mesmo separado pela situação da hora. Embaixo: térmica, hidro e baterias em caixas.'],
    'balanco_sub': ['Como ler',
                    '• Igual ao balanço do estado, somando todas as barras do subsistema.',
                    '• Hachurado: vermelho = restrição elétrica entre subsistemas (subsistema inteiro abaixo do SIN); laranja = '
                    'restrição elétrica dentro do subsistema; cinza = restrição energética.',
                    '• Contorno roxo: exportado para outros subsistemas.'],
    'ocorrencias': ['Como ler',
                    '• Cada barra é uma hora do dia (1 = 00h–01h).',
                    '• A altura mostra quanto % dos dias × cenários caiu em cada situação.',
                    '• Vermelho: houve vertimento por restrição elétrica. Cinza: só por restrição energética. Azul-claro: sem vertimento.',
                    '• No título: % de todas as horas do ano com restrição elétrica.'],
    'ocorrencias_sub': ['Como ler',
                        '• Cada barra é uma hora do dia; a altura é o % dos dias × cenários em cada situação.',
                        '• Vermelho: subsistema inteiro abaixo do CMO do SIN (restrição elétrica entre subsistemas).',
                        '• Laranja: só barras dentro do subsistema presas. Cinza: só restrição energética. Azul-claro: sem '
                        'vertimento.'],
    'horas': ['Como ler',
              '• Esquerda: % das horas do ano com fluxo ≥ 99% do limite físico do deck (Rating/Rn).',
              '• Lado preso: a ponta de CMO mais baixo, onde a energia fica presa.',
              '• Direita: % das horas de cada mês no limite, na mesma ordem das barras.',
              '• Só circuitos monitorados (o SDDP respeita o limite deles).'],
    'sobre': ['Como ler',
              '• Circuitos que o SDDP NÃO monitora: o fluxo pode passar do limite sem custo.',
              '• Esquerda: % das horas acima de 100% do limite; texto: carregamento máximo e limite.',
              '• Direita: % das horas de cada mês acima do limite.',
              '• São restrições elétricas que a simulação não representa.'],
    'vert': ['Como ler',
             '• Vertimento por restrição elétrica do estado do lado preso, somado nas horas em que o circuito estava no limite.',
             '• É coincidência, não divisão: vários circuitos podem estar no limite na mesma hora.',
             '• Direita: % das horas de cada mês com o circuito no limite.'],
}
LER.update({
    'ranking': ['Como ler',
                '• Esquerda: vertimento renovável no período (GWh, média dos cenários).',
                '• Direita: vertimento / (geração + vertimento): quanto da energia renovável disponível foi cortada.',
                '• Ordenado do maior para o menor vertimento.'],
    'tecnologia': ['Como ler',
                   '• Esquerda: vertimento no período (GWh) por tecnologia.',
                   '• Direita: participação de cada tecnologia no vertimento (%).',
                   '• Local da usina = o da barra de conexão. ' + TXT_GD_LONGO[0].upper() + TXT_GD_LONGO[1:] + '.'],
    'mapa': ['Como ler',
             '• Linhas = meses; colunas = hora do dia (1 = 00h–01h).',
             '• Cor = vertimento médio (MW) naquele mês e hora, média dos dias e cenários.',
             '• Cada painel tem a sua escala de cor (ver o máximo no título).'],
    'injecao': ['Como ler',
                '• Cada ponto = uma hora de um cenário: injeção líquida (x, positivo = exporta) × vertimento (y).',
                '• Cor = quantidade de horas (escala log). Linha laranja = vertimento médio por faixa de injeção.',
                '• Vertimento subindo com a injeção até uma "parede" vertical indica limite de exportação.',
                '• Pontilhado: injeção no percentil 95.'],
})
NOTAS = {
    'balanco': 'Balanço hora a hora: renovável gerada (gergnd) + hidrelétrica (gerhid) + termelétrica (gerter) − carga '
               '(demxba) + descarga − carga das baterias (gerbat) = injeção líquida (businj). "Outros" é a diferença (déficit, '
               'arredondamentos). '
               f'O vertimento (vergnd {TXT_GD_LONGO} e envetu) aparece hachurado no topo, separado em restrição elétrica '
               '(CMO da barra da usina mais de @TOL@ $/MWh abaixo do SIN) e restrição energética. A segunda linha repete o '
               'balanço só nas horas com restrição elétrica, só com restrição energética e sem vertimento.',
    'ocorrencias': 'Para cada hora do dia são contados todos os dias do ano × cenários. Cada um é classificado em: '
                   'com vertimento por restrição elétrica, só com vertimento por restrição energética, ou sem vertimento. A barra mostra a '
                   'proporção de cada situação.',
    'horas': 'Fluxo dos arquivos acline_flow e transformer_flow do SDDP comparado com o limite físico do deck (Rating '
             'das linhas, Rn dos transformadores) na rede de 1º de janeiro do ano. No limite = fluxo ≥ 99% do limite. '
             'Lado preso = ponta do circuito com CMO mais baixo.',
    'sobre': 'Circuitos não monitorados (FlagMonitored = 0) não têm limite no problema do SDDP; o fluxo pode passar do '
             'limite físico. A lista mostra os que passaram de 100% e por quanto tempo.',
    'vert': 'Para cada circuito monitorado no limite, soma o vertimento por restrição elétrica do estado do lado preso nas horas em '
            'que o circuito estava no limite. Indica quais circuitos coincidem com o vertimento; não é uma divisão '
            'exclusiva do vertimento entre os circuitos.',
}
TIPOS_CIRC = [('horas', 'circuitos_horas_no_limite', 'circuitos monitorados mais tempo no limite'),
              ('vert', 'circuitos_vertimento', 'circuitos no limite com mais vertimento coincidente'),
              ('sobre', 'circuitos_sobrecarga_nao_monitorados', 'circuitos NÃO monitorados acima de 100%')]


def paginas(pasta, base):
    """Arquivos base.png, base_2.png, ... na ordem das páginas."""
    arqs = [a for a in glob.glob(os.path.join(pasta, base + '*.png'))
            if re.fullmatch(re.escape(base) + r'(_\d+)?\.png', os.path.basename(a))]
    return sorted(arqs, key=lambda a: int(re.search(r'_(\d+)\.png$', a).group(1)) if re.search(r'_(\d+)\.png$', a)
                  and os.path.basename(a) != base + '.png' else 1)


def main():
    p = argparse.ArgumentParser(description='Apresentação detalhada: balanço, situação das horas e circuitos.')
    p.add_argument('caso', help='pasta do caso SDDP (com resultados_uf_v16_3_5 dentro) ou a própria resultados_uf_v16_3_5')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--saida')
    a = p.parse_args()
    res = a.caso if os.path.basename(os.path.normpath(a.caso)).lower() == 'resultados_uf_v16_3_5' else \
        os.path.join(a.caso, 'resultados_uf_v16_3_5')
    if not os.path.isdir(res):
        sys.exit(f'ERRO: não achei a pasta {res}. Rode antes o rodar_tudo.bat')
    tol = tol_dos_resultados(res)
    NOTAS['balanco'] = NOTAS['balanco'].replace('@TOL@', f'{tol:g}')
    saida = a.saida or os.path.join(res, 'apresentacao')
    os.makedirs(saida, exist_ok=True)
    N = numeros(res)
    ref_txt = {'demanda': 'ponderado pela carga das barras',
               'demanda_sem_isoladas': 'ponderado pela carga das barras, sem áreas isoladas'}.get(
        modo_referencia(res), 'mediana das barras')
    D = Deck(res, saida)
    gl = os.path.join(res, 'gargalo_linhas')

    def circuitos(pasta, prefixo, onde):
        for chave, base, rot in TIPOS_CIRC:
            arqs = paginas(pasta, prefixo + base)
            for k, arq in enumerate(arqs):
                parte = f' ({k + 1}/{len(arqs)})' if len(arqs) > 1 else ''
                D.imagem(f'{onde}: {rot}{parte}', arq, lateral=LER[chave], notas=NOTAS[chave],
                         fonte=os.path.relpath(arq, res))

    D.capa(f'Balanço, situação das horas e linhas no limite — {a.ano}',
           'Brasil, subsistemas e estados: o que gerava quando houve vertimento, em que horas houve restrição elétrica e quais '
           'linhas e transformadores ficaram no limite',
           datetime.date.today().strftime('%d/%m/%Y'))
    D.texto('O que tem nesta apresentação', [
        '• Balanço: geração por fonte, carga, exportação e vertimento, hora a hora (média do ano).',
        '• Situação de cada hora do dia: com restrição elétrica, só com restrição energética ou sem vertimento.',
        '• Circuitos: monitorados no limite, com mais vertimento coincidente, e não monitorados acima de 100%.',
        '• Baterias: carga, descarga e quanto do vertimento absorveram, no SIN, em cada subsistema e estado.',
        '• Ordem: SIN completo → Brasil → subsistemas → estados (do maior para o menor vertimento).',
        f'• Restrição elétrica (estado) = CMO da barra da usina mais de {tol:g} $/MWh abaixo do CMO do SIN ({ref_txt}).',
        f'• Restrição elétrica entre subsistemas = CMO do subsistema ({ref_txt} do subsistema) abaixo do SIN.',
        f'• Vertimento {TXT_GD_LONGO}. Só dados de entrada e saída do SDDP.'])

    # --- SIN completo ----------------------------------------------------------------------
    D.secao('SIN completo', 'Tudo somado: balanço, vertimento e baterias')
    D.imagem('SIN completo: balanço nas horas de vertimento', 'balanco_sin/balanco_SIN.png', lateral=LER['balanco'],
             notas=NOTAS['balanco'], partes=2)
    D.imagem('SIN completo: geração e vertimento renovável por hora do dia', 'graficos/SIN.png',
             notas=f'Soma de todas as usinas renováveis do SIN (vertimento {TXT_GD_LONGO}).')
    D.imagem('SIN completo: vertimento por mês e hora do dia', 'graficos/mapa_calor_vergnd_sin.png', lateral=LER['mapa'])
    D.imagem('SIN completo: vertimento por tecnologia', 'graficos/vertimento_tecnologia_sin.png',
             lateral=LER['tecnologia'])
    D.texto('Baterias: como medimos o que elas absorvem', TEXTO_BATERIAS)
    D.imagem('SIN completo: baterias', 'baterias/bateria_SIN.png', lateral=LER_BAT)
    D.imagem('SIN completo: classificação do vertimento em três etapas (CMO ponderado, somas de circuitos, CMO do SIN)',
             'classificacao_vertimento/funil_SIN.png')
    D.imagem('SIN completo: restrição elétrica por conexão, por rede, por soma de circuitos, restrição energética e restrição operativa por hora e mês',
             'classificacao_vertimento/classificacao_SIN.png')
    D.imagem('SIN completo: vertimento, CMO e linhas por hora do dia', 'gargalo_linhas/por_estado/estado_SIN.png')
    D.imagem('SIN completo: situação de cada hora', 'relacao_gargalo/relacao_SIN.png')

    # --- Brasil -------------------------------------------------------------------------
    D.secao('Brasil', 'Visão geral de todos os estados e subsistemas')
    D.imagem('Em que situação cada hora do dia ocorreu, por estado', 'relacao_gargalo/ocorrencias_estados.png',
             lateral=LER['ocorrencias'], notas=NOTAS['ocorrencias'])
    D.imagem('Em que situação cada hora do dia ocorreu, por subsistema', 'gargalo_subsistema/ocorrencias_subsistemas.png',
             lateral=LER['ocorrencias_sub'], notas=NOTAS['ocorrencias'])
    D.imagem('Vertimento × geração hidrelétrica e termelétrica do estado nas mesmas horas', 'balanco_uf/balanco_resumo.png',
             notas='Para cada estado: vertimento por restrição elétrica (esquerda) e por restrição energética (direita) e quanto a hidrelétrica e '
                   'a termelétrica do próprio estado geravam nessas horas.')
    D.imagem('Vertimento × geração hidrelétrica e termelétrica do subsistema nas mesmas horas',
             'balanco_subsistema/balanco_resumo.png',
             notas='Igual ao gráfico por estado, somando as barras de cada subsistema.')
    gr = 'graficos'
    for chave, base, rot in (('ranking', 'ranking', 'Vertimento renovável por {}'),
                             ('tecnologia', 'vertimento_tecnologia', 'Vertimento renovável por {} e tecnologia'),
                             ('mapa', 'mapa_calor_vergnd', 'Vertimento renovável: média por mês e hora do dia, por {}'),
                             ('injecao', 'injecao_x_vertimento', 'Vertimento × injeção líquida, hora a hora, por {}')):
        for grupo, suf in (('estado', '_estados' if chave in ('ranking', 'mapa') else ''),
                           ('subsistema', '_subsistemas')):
            D.imagem(rot.format(grupo), f'{gr}/{base}{suf}.png', lateral=LER[chave],
                     notas='Gráfico da etapa 3, a partir dos arquivos horários por ' + grupo + ' da etapa 1 (vertimento '
                           f'{TXT_GD_LONGO}).')
    for grupo, suf in (('estado', 'estados'), ('subsistema', 'subsistemas')):
        D.imagem(f'Baterias × vertimento por {grupo}', f'baterias/baterias_reducao_{suf}.png', lateral=LER_BAT_RED)
    circuitos(gl, '', 'Brasil')

    # --- subsistemas ----------------------------------------------------------------------
    D.secao('Subsistemas', 'Balanço e circuitos de cada subsistema')
    pasta_bs = os.path.join(res, 'balanco_subsistema')
    pasta_cs = os.path.join(gl, 'circuitos_por_subsistema')
    subs = list(N.get('ordem_sub', []))
    for arq in sorted(glob.glob(os.path.join(pasta_bs, 'balanco_*.png')) + glob.glob(os.path.join(pasta_cs, '*_*.png'))):
        k = os.path.basename(arq).split('_')[1 if arq.startswith(pasta_bs) else 0].replace('.png', '')
        if k != 'resumo' and k not in subs:
            subs.append(k)
    for k in subs:
        nome = N.get('sub_nome', {}).get(k, '')
        onde = f'Subsistema {k}' + (f' ({nome})' if nome else '')
        v = N.get('sub', {}).get(k)
        tit = f'{onde}: balanço nas horas de vertimento' + (f' — {br(v.sum())} GWh vertidos' if v is not None else '')
        D.imagem(tit, os.path.join(pasta_bs, f'balanco_{k}.png'), lateral=LER['balanco_sub'], notas=NOTAS['balanco'],
                 fonte=f'balanco_subsistema\\balanco_{k}.png', partes=2)
        D.imagem(f'{onde}: baterias', os.path.join(res, 'baterias', 'por_subsistema', f'bateria_{k}.png'),
                 lateral=LER_BAT, fonte=f'baterias\\por_subsistema\\bateria_{k}.png')
        D.imagem(f'{onde}: restrição elétrica por conexão, por rede, por soma de circuitos, restrição energética e restrição operativa',
                 os.path.join(res, 'classificacao_vertimento', 'por_subsistema', f'classificacao_{k}.png'),
                 fonte=f'classificacao_vertimento\\por_subsistema\\classificacao_{k}.png')
        circuitos(pasta_cs, f'{k}_', onde)

    # --- estados -----------------------------------------------------------------------------
    D.secao('Estados', 'Balanço e circuitos de cada estado')
    pasta_bu = os.path.join(res, 'balanco_uf')
    pasta_cu = os.path.join(gl, 'circuitos_por_estado')
    ufs = list(N.get('ordem_uf', [])) + [u for u in ORDEM_UF if u not in N.get('ordem_uf', [])]
    for u in ufs:
        onde = f'{NOME_UF.get(u, u)} ({u})'
        v = N.get('uf', {}).get('renovavel', {}).get(u)
        tit = f'{onde}: balanço nas horas de vertimento' + \
            (f' — {br(v.sum())} GWh de vertimento renovável, {br(100 * v[0] / v.sum())}% por restrição elétrica'
             if v is not None and v.sum() > 0 else '')
        D.imagem(tit, os.path.join(pasta_bu, f'balanco_{u}.png'), lateral=LER['balanco'], notas=NOTAS['balanco'],
                 fonte=f'balanco_uf\\balanco_{u}.png', partes=2)
        D.imagem(f'{onde}: baterias', os.path.join(res, 'baterias', 'por_estado', f'bateria_{u}.png'),
                 lateral=LER_BAT, fonte=f'baterias\\por_estado\\bateria_{u}.png')
        D.imagem(f'{onde}: restrição elétrica por conexão, por rede, por soma de circuitos, restrição energética e restrição operativa',
                 os.path.join(res, 'classificacao_vertimento', 'por_estado', f'classificacao_{u}.png'),
                 fonte=f'classificacao_vertimento\\por_estado\\classificacao_{u}.png')
        circuitos(pasta_cu, f'{u}_', onde)

    arq = os.path.join(saida, f'apresentacao_detalhada_{a.ano}.pptx')
    try:
        from _base import trocar_textos_pptx
        trocar_textos_pptx(D.prs)                   # v16_3_5: "renovável" -> "eólica e solar"
        D.prs.save(arq)
    except PermissionError:
        sys.exit(f'ERRO: não consegui gravar {arq}. Ele está aberto no PowerPoint? Feche e rode de novo.')
    falt = [f for f in D.faltando if 'balanco_' in f or 'ocorrencias' in f]
    print(f'{D.n} slides.')
    if falt:
        print(f'  AVISO: {len(falt)} gráficos não encontrados (slides pulados; estados/subsistemas sem vertimento '
              f'não têm balanço): ' + ', '.join(os.path.basename(f) for f in falt[:12]) + (' ...' if len(falt) > 12 else ''))
    print(f'Fim. Apresentação: {arq}')


if __name__ == '__main__':
    main()
