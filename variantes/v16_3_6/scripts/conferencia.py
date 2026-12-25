"""Conferência automática dos resultados de uma rodada (rode depois do rodar_tudo.bat).

Compara números que as etapas calculam por caminhos diferentes e que, se tudo estiver certo, têm que
bater. Cada verificação sai como:
  OK            diferença até 0,5% (ou até 0,5 GWh, para valores pequenos);
  ATENÇÃO       diferença entre 0,5% e 2%;
  FALHOU        diferença acima de 2%;
  NÃO CONFERIDO o arquivo da etapa não existe (a etapa não rodou ou é de outra versão).

O que é conferido:
  A. Etapa 1 (agregação): soma dos estados = SIN, soma dos subsistemas = SIN e totais mensais
     (por tecnologia) = soma das horas, para o vertimento (vergnd) e a geração (gergnd); número de
     horas e de cenários do ano.
  B. Etapa 1 x .bin do SDDP (recálculo independente): relê o vergnd.bin de um mês e um cenário e
     compara, hora a hora, com o SIN e com o estado que mais verteu na etapa 1.
  C. Etapa 1 x etapa 6: vertimento renovável total e por tecnologia.
  D. Etapa 6 x etapa 14: restrição elétrica pelo CMO (mesmo critério nas duas etapas; v16_3_2: conexão + rede + soma).
  E. Etapa 14 (classificação): as partes somam o total; sem restrição elétrica = restrição energética + restrição
     operativa; soma dos estados e dos subsistemas = SIN; soma das usinas = SIN; totais = etapas 1 e 6.
  F. Etapa 9 (subsistemas): entre + dentro + restrição energética = total, e total = etapa 1.
  G. Etapa 10 (balanço do SIN): vertimento por restrição elétrica + por restrição energética = etapa 6.
  H. Etapa 18 (mapas): total por estado = etapa 14; soma das tecnologias = total.
  I. Etapa 20 (motivo da restrição): total = etapa 1 (das tecnologias da etapa 20); razões = etapa 14;
     soma dos elementos = razão elétrica.

Saídas em <caso>\\resultados_uf_v16_3_6\\conferencia: conferencia.txt (relatório) e conferencia.csv.

Uso:
  python conferencia.py "<pasta do caso>" [--ano 2030] [--sem-bin]
"""
import argparse
import collections
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base, tol_dos_resultados                                                      # noqa: E402

try:
    from _base import fora_do_vertimento                                          # versões com a chave da GD
except ImportError:                                                               # versões sem GD no vertimento
    def fora_do_vertimento(nome, tecnologia=''):
        return tecnologia in ('GD Solar', 'Outras GD') or str(nome).strip().upper().startswith(('MMGD', 'OMGD'))

TOL_OK, TOL_ATENCAO, TOL_ABS = 0.5, 2.0, 0.5            # %, %, GWh
UFS = ['RO', 'AC', 'AM', 'RR', 'PA', 'AP', 'TO', 'MA', 'PI', 'CE', 'RN', 'PB', 'PE', 'AL', 'SE', 'BA', 'MG', 'ES', 'RJ',
       'SP', 'PR', 'SC', 'RS', 'MS', 'MT', 'GO', 'DF']
EOLICA_SOLAR = ('Eolica', 'Solar', 'GD Solar')


def n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def ler(caminho):
    if not caminho or not os.path.exists(caminho):
        return None
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def br(x, c=1):
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def achar_resultados(pasta):
    pasta = pasta.strip().strip('"')
    tem = lambda d: os.path.exists(os.path.join(d, 'vergnd_uf_mensal.csv'))  # noqa: E731
    for d in (os.path.join(pasta, 'resultados_uf_v16_3_6'), pasta):
        if tem(d):
            return d
    if os.path.isdir(pasta):
        achados = [os.path.join(pasta, x) for x in sorted(os.listdir(pasta)) if tem(os.path.join(pasta, x))]
        if len(achados) == 1:
            return achados[0]
    return None


def ler_horario(caminho, ano):
    """Arquivo horário no formato do SDDP (etapa 1) -> (colunas, soma em MWh por coluna no ano, n_cen,
    horas por cenário no ano, dicionário (estágio, cenário) -> lista de linhas)."""
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding='latin-1', newline='') as f:
        linhas = list(csv.reader(f))
    cab1 = linhas[0]
    mes_ini, ano_ini = int(cab1[5]), int(cab1[6])
    cols = [c.strip() for c in linhas[3][3:] if c.strip()]
    soma = [0.0] * len(cols)
    cen, horas = set(), collections.Counter()
    por_bloco = collections.defaultdict(list)
    for r in linhas[4:]:
        if len(r) < 3 or not r[0].strip():
            continue
        e = int(r[0])
        m0 = mes_ini - 1 + e - 1
        if ano_ini + m0 // 12 != ano:
            continue
        c = int(r[1])
        cen.add(c)
        horas[c] += 1
        v = [n(x) for x in r[3:3 + len(cols)]]
        for j, x in enumerate(v):
            soma[j] += x
        por_bloco[(e, c)].append(v)
    return dict(cols=cols, soma=soma, n_cen=len(cen), horas=horas, blocos=por_bloco, mes_ini=mes_ini, ano_ini=ano_ini)


class Relatorio:
    def __init__(self):
        self.itens = []

    def comparar(self, grupo, nome, a, b, rot_a, rot_b, explica=''):
        if a is None or b is None:
            self.itens.append(dict(grupo=grupo, nome=nome, a='', b='', dif='', status='NÃO CONFERIDO',
                                   rot_a=rot_a, rot_b=rot_b, explica=explica or 'arquivo da etapa não encontrado'))
            return
        dif_abs = abs(a - b)
        base = max(abs(a), abs(b), 1e-9)
        dif = 100 * dif_abs / base
        if dif <= TOL_OK or dif_abs <= TOL_ABS:
            st = 'OK'
        elif dif <= TOL_ATENCAO:
            st = 'ATENÇÃO'
        else:
            st = 'FALHOU'
        self.itens.append(dict(grupo=grupo, nome=nome, a=a, b=b, dif=dif, status=st, rot_a=rot_a, rot_b=rot_b,
                               explica=explica))

    def info(self, grupo, nome, texto, status='OK'):
        self.itens.append(dict(grupo=grupo, nome=nome, a='', b='', dif='', status=status, rot_a='', rot_b='',
                               explica=texto))


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--sem-bin', action='store_true', help='não relê o vergnd.bin (pula a verificação B)')
    a = p.parse_args()
    caso = a.caso.strip().strip('"')
    res = achar_resultados(caso)
    if res is None:
        sys.exit(f'ERRO: não achei os resultados da etapa 1 (vergnd_uf_mensal.csv) em {caso}')
    saida = os.path.join(res, 'conferencia')
    os.makedirs(saida, exist_ok=True)
    R = Relatorio()
    J = lambda *x: os.path.join(res, *x)  # noqa: E731
    gwh = lambda mwh, ncen: mwh / max(ncen, 1) / 1000  # noqa: E731
    print(f'Conferindo os resultados em {res} (ano {a.ano})...')

    # --- A. etapa 1 ---------------------------------------------------------------------------------
    T1 = {}                                   # var -> {(uf, tec): GWh}
    n_cen_mensal = {}
    for var in ('vergnd', 'gergnd'):
        rs = ler(J(f'{var}_uf_mensal.csv'))
        if rs is None:
            continue
        d = collections.defaultdict(float)
        cens = set()
        for r in rs:
            if str(r.get('ano')) != str(a.ano):
                continue
            if r.get('cenario') == 'media':
                d[(r['uf'], r.get('tecnologia', ''))] += n(r['energia_MWh']) / 1000
            else:
                cens.add(r.get('cenario'))
        T1[var] = d
        n_cen_mensal[var] = len(cens)
    H = {}
    for var in ('vergnd', 'gergnd'):
        hs = ler_horario(J(f'{var}_sin_horario.csv'), a.ano)
        hu = ler_horario(J(f'{var}_uf_horario.csv'), a.ano)
        hb = ler_horario(J(f'{var}_subsistema_horario.csv'), a.ano)
        H[var] = (hs, hu, hb)
        nome = 'vertimento' if var == 'vergnd' else 'geração'
        if hs and hu:
            R.comparar('A. Etapa 1', f'{nome}: soma dos estados = SIN (horário)', gwh(sum(hu['soma']), hu['n_cen']),
                       gwh(sum(hs['soma']), hs['n_cen']), 'soma dos estados (GWh)', 'SIN (GWh)')
        else:
            R.comparar('A. Etapa 1', f'{nome}: soma dos estados = SIN (horário)', None, None, '', '')
        if hs and hb:
            R.comparar('A. Etapa 1', f'{nome}: soma dos subsistemas = SIN (horário)', gwh(sum(hb['soma']), hb['n_cen']),
                       gwh(sum(hs['soma']), hs['n_cen']), 'soma dos subsistemas (GWh)', 'SIN (GWh)',
                       'usinas em barras sem subsistema ficam fora da soma dos subsistemas')
        if hs and var in T1:
            R.comparar('A. Etapa 1', f'{nome}: total mensal por tecnologia = soma das horas', sum(T1[var].values()),
                       gwh(sum(hs['soma']), hs['n_cen']), 'mensal (GWh)', 'horário do SIN (GWh)')
    hs = H['vergnd'][0]
    if hs:
        hcen = sorted(set(hs['horas'].values()))
        anual = 8784 if (a.ano % 4 == 0 and (a.ano % 100 != 0 or a.ano % 400 == 0)) else 8760
        R.info('A. Etapa 1', 'horas do ano e cenários',
               f'{hs["n_cen"]} cenários; horas por cenário no ano: {", ".join(map(str, hcen))} (esperado {anual})',
               'OK' if hcen == [anual] else 'ATENÇÃO')
        if n_cen_mensal.get('vergnd'):
            R.comparar('A. Etapa 1', 'nº de cenários: mensal = horário', n_cen_mensal['vergnd'], hs['n_cen'],
                       'cenários no mensal', 'cenários no horário')

    # --- B. recálculo a partir do vergnd.bin -----------------------------------------------------------
    if not a.sem_bin and hs:
        try:
            from gargalo_cmo import abrir, bloco
            from agrega_saidas_uf import mes_ano
            ver = abrir(caso if os.path.exists(os.path.join(caso, 'vergnd.hdr')) else os.path.dirname(res), 'vergnd',
                        obrigatorio=False)
        except SystemExit:
            ver = None
        if ver is None:
            R.info('B. Etapa 1 x .bin', 'recálculo a partir do vergnd.bin', 'vergnd.hdr/.bin não encontrados na pasta '
                   'do caso: verificação não feita', 'NÃO CONFERIDO')
        else:
            us = {r['nome_usina']: r for r in (ler(os.path.join(a.tabelas, 'usinas_renovaveis_uf.csv')) or [])}
            usar = [not fora_do_vertimento(nm, us.get(nm, {}).get('tecnologia', '')) for nm in ver['nomes']]
            uf_ag = [us.get(nm, {}).get('uf_barra', '??') for nm in ver['nomes']]
            fator = 1000.0 if ver['unidade'].upper().startswith('GWH') else 1.0
            est = [e for e in range(ver['n_estagios']) if mes_ano(ver, e)[1] == a.ano]
            # o mês do ano com mais vertimento no SIN (pela etapa 1), cenário 1
            tot_e = {e: sum(sum(v) for v in hs['blocos'].get((e + 1, 1), [])) for e in est}
            e = max(tot_e, key=tot_e.get) if tot_e else est[0]
            B = bloco(ver, e, 0) * fator
            sin_bin = [float(sum(x for x, u in zip(row, usar) if u)) for row in B]
            sin_csv = [v[0] for v in hs['blocos'].get((e + 1, 1), [])]
            m_, a_ = mes_ano(ver, e)
            if len(sin_csv) == len(sin_bin):
                dif = max(abs(x - y) for x, y in zip(sin_bin, sin_csv))
                R.comparar('B. Etapa 1 x .bin', f'SIN, {m_:02d}/{a_}, cenário 1: soma das horas',
                           sum(sin_bin) / 1000, sum(sin_csv) / 1000, 'relido do .bin (GWh)', 'etapa 1 (GWh)',
                           f'maior diferença numa hora: {br(dif)} MW')
            hu = H['vergnd'][1]
            if hu:
                linhas = hu['blocos'].get((e + 1, 1), [])
                tot_uf = {c: sum(v[j] for v in linhas) for j, c in enumerate(hu['cols'])}
                u = max((c for c in tot_uf if c in UFS), key=lambda c: tot_uf[c], default=None)
                if u:
                    ju = hu['cols'].index(u)
                    uf_bin = [float(sum(x for x, ok, uu in zip(row, usar, uf_ag) if ok and uu == u)) for row in B]
                    R.comparar('B. Etapa 1 x .bin', f'{u} (estado que mais verteu), {m_:02d}/{a_}, cenário 1',
                               sum(uf_bin) / 1000, sum(v[ju] for v in linhas) / 1000, 'relido do .bin (GWh)',
                               'etapa 1 (GWh)', 'estado da usina pela barra de conexão (usinas_renovaveis_uf.csv)')

    # --- C/D. etapa 6 ------------------------------------------------------------------------------------
    t6 = ler(J('gargalo_cmo', 'vertimento_causa_uf_tecnologia.csv'))
    v1 = T1.get('vergnd', {})
    v1_ufs = {k: x for k, x in v1.items() if k[0] in UFS}
    if t6 is not None and v1:
        ren6 = [r for r in t6 if r['fonte'].startswith('renov')]
        tot6 = sum(n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh']) for r in ren6)
        R.comparar('C. Etapa 1 x etapa 6', 'vertimento renovável total (estados)', sum(v1_ufs.values()), tot6,
                   'etapa 1 (GWh)', 'etapa 6: restrição elétrica + restrição energética (GWh)')
        por_tec6 = collections.defaultdict(float)
        for r in ren6:
            por_tec6[r['tecnologia']] += n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh'])
        por_tec1 = collections.defaultdict(float)
        for (u, t), x in v1_ufs.items():
            por_tec1[t] += x
        for t in sorted(set(por_tec1) | set(por_tec6)):
            R.comparar('C. Etapa 1 x etapa 6', f'por tecnologia: {t}', por_tec1.get(t, 0.0), por_tec6.get(t, 0.0),
                       'etapa 1 (GWh)', 'etapa 6 (GWh)')
    else:
        R.comparar('C. Etapa 1 x etapa 6', 'vertimento renovável total', None, None, '', '')
    c14 = ler(J('classificacao_vertimento', 'classificacao_resumo.csv'))
    # v16_3_5: corte fora da classificação e restrição elétrica achada pela regra do circuito no limite (etapa 14)
    par14 = {}
    arq_p = J('classificacao_vertimento', 'classificacao_parametros.txt')
    if os.path.exists(arq_p):
        for ln in open(arq_p, encoding='utf-8'):
            x_ = ln.split()
            if len(x_) == 2:
                try:
                    par14[x_[0]] = float(x_[1])
                except ValueError:
                    pass
    fora_ren = par14.get('fora_da_classificacao_ren_GWh', 0.0)
    lim_ren = par14.get('eletrica_pelo_circuito_no_limite_ren_GWh', 0.0)
    sem_ren = par14.get('fora_rede_sem_circuito_ren_GWh', 0.0)      # elétrica pelo CMO que saiu (rede sem circuito)
    if t6 is not None and c14 is not None:
        g6 = sum(n(r['gargalo_GWh']) for r in t6 if r['fonte'].startswith('renov'))
        # v16_3_2: o gargalo pelo CMO da etapa 14 é conexão + rede + soma de circuitos (a soma só é atribuída
        # quando o CMO da barra caiu; as usinas fora da rede ainda seguem a regra por estado)
        g14 = sum(n(r['gargalo_rede_GWh']) + n(r.get('gargalo_conexao_GWh')) + n(r['gargalo_soma_circuitos_GWh']) + n(r.get('gargalo_dupla_GWh'))
                  for r in c14 if r['tipo'] == 'estado' and r['fonte'] == 'ren')
        R.comparar('D. Etapa 6 x etapa 14', 'restrição elétrica pelo CMO, renovável (estados)', g6, g14 - lim_ren + sem_ren,
                   'etapa 6 (GWh)', 'etapa 14, restrição elétrica (conexão + rede + soma + dupla) sem a achada pelo circuito no '
                   'limite e com a rede sem circuito que saiu da classificação (GWh)',
                   f'mesmo critério: CMO da barra mais de {tol_dos_resultados(res):g} $/MWh abaixo do SIN'
                   + (f'; a regra do circuito no limite achou mais {br(lim_ren, 1)} GWh' if lim_ren else ''))
        gh6 = sum(n(r['gargalo_GWh']) for r in t6 if r['fonte'].startswith('hidro'))
        gh14 = sum(n(r['gargalo_rede_GWh']) + n(r.get('gargalo_conexao_GWh')) + n(r['gargalo_soma_circuitos_GWh']) + n(r.get('gargalo_dupla_GWh'))
                   for r in c14 if r['tipo'] == 'estado' and r['fonte'] == 'hid')
        if gh6 or gh14:
            R.comparar('D. Etapa 6 x etapa 14', 'restrição elétrica pelo CMO, hidrelétricas (estados)', gh6, gh14,
                       'etapa 6 (GWh)', 'etapa 14 (GWh)')
    else:
        R.comparar('D. Etapa 6 x etapa 14', 'restrição elétrica pelo CMO', None, None, '', '')

    # --- E. etapa 14 -----------------------------------------------------------------------------------
    if c14 is not None:
        for fonte, rot in (('ren', 'renovável'), ('hid', 'hidrelétricas')):
            rs = [r for r in c14 if r['fonte'] == fonte]
            if not rs:
                continue
            partes = (lambda r: n(r.get('gargalo_conexao_GWh')) + n(r['gargalo_rede_GWh']) +  # noqa: E731
                      n(r['gargalo_soma_circuitos_GWh']) + n(r.get('gargalo_dupla_GWh')) + n(r['excesso_GWh']))
            pior = max(rs, key=lambda r: abs(partes(r) - n(r['total_GWh'])))
            R.comparar('E. Etapa 14', f'{rot}: conexão + rede + soma + dupla + sem restrição elétrica = total (pior grupo: {pior["grupo"]})',
                       partes(pior), n(pior['total_GWh']), 'soma das partes (GWh)', 'total (GWh)')
            pior = max(rs, key=lambda r: abs(n(r['excesso_sistema_GWh']) + n(r['restricao_operativa_GWh']) -
                                             n(r['excesso_GWh'])))
            R.comparar('E. Etapa 14', f'{rot}: restrição energética + restrição operativa = sem restrição elétrica '
                       f'(pior grupo: {pior["grupo"]})', n(pior['excesso_sistema_GWh']) + n(pior['restricao_operativa_GWh']),
                       n(pior['excesso_GWh']), 'soma (GWh)', 'sem restrição elétrica (GWh)')
            sin = next((r for r in rs if r['tipo'] == 'SIN'), None)
            us_f = [r for r in (ler(J('classificacao_vertimento', 'classificacao_usinas.csv')) or []) if r['fonte'] == fonte]
            sem_uf = [r for r in us_f if r['uf'] not in UFS]
            sem_sub = [r for r in us_f if r['subsistema'] in ('', '??')]
            if sin:
                g_uf = sum(n(r['total_GWh']) for r in sem_uf)
                g_sub = sum(n(r['total_GWh']) for r in sem_sub)
                R.comparar('E. Etapa 14', f'{rot}: soma dos estados + usinas sem estado = SIN',
                           sum(n(r['total_GWh']) for r in rs if r['tipo'] == 'estado') + g_uf, n(sin['total_GWh']),
                           'estados + sem estado (GWh)', 'SIN (GWh)',
                           f'{len(sem_uf)} usinas sem estado na tabela, com {br(g_uf)} GWh (entram no SIN, '
                           f'não em um estado)' + (f': {", ".join(r["usina"] for r in sem_uf[:6])}' if sem_uf else ''))
                R.comparar('E. Etapa 14', f'{rot}: soma dos subsistemas + usinas sem subsistema = SIN',
                           sum(n(r['total_GWh']) for r in rs if r['tipo'] == 'subsistema') + g_sub, n(sin['total_GWh']),
                           'subsistemas + sem subsistema (GWh)', 'SIN (GWh)',
                           f'{len(sem_sub)} usinas sem subsistema, com {br(g_sub)} GWh')
        us14 = ler(J('classificacao_vertimento', 'classificacao_usinas.csv'))
        sin_ren = next((r for r in c14 if r['tipo'] == 'SIN' and r['fonte'] == 'ren'), None)
        sin_hid = next((r for r in c14 if r['tipo'] == 'SIN' and r['fonte'] == 'hid'), None)
        if us14 is not None:
            for fonte, sin, rot in (('ren', sin_ren, 'renovável'), ('hid', sin_hid, 'hidrelétricas')):
                if sin:
                    R.comparar('E. Etapa 14', f'{rot}: soma das usinas = SIN',
                               sum(n(r['total_GWh']) for r in us14 if r['fonte'] == fonte), n(sin['total_GWh']),
                               'usinas (GWh)', 'SIN (GWh)')
        if sin_ren and v1:
            R.comparar('E. Etapa 14', 'renovável: SIN + fora da classificação = etapa 1', n(sin_ren['total_GWh']) + fora_ren,
                       sum(v1.values()), 'etapa 14 + fora da classificação (GWh)', 'etapa 1 (GWh)',
                       f'fora da classificação: {br(fora_ren, 2)} GWh' if fora_ren else '')
        if sin_hid and t6 is not None:
            h6 = sum(n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh']) for r in t6 if r['fonte'].startswith('hidro'))
            R.comparar('E. Etapa 14', 'hidrelétricas: soma dos estados = etapa 6',
                       sum(n(r['total_GWh']) for r in c14 if r['tipo'] == 'estado' and r['fonte'] == 'hid'), h6,
                       'etapa 14 (GWh)', 'etapa 6 (GWh)')
    else:
        R.comparar('E. Etapa 14', 'classificação', None, None, '', '')

    # --- F. etapa 9 ------------------------------------------------------------------------------------
    s9 = ler(J('gargalo_subsistema', 'vertimento_causa_subsistema_mensal.csv'))
    if s9 is not None:
        ano9 = [r for r in s9 if r.get('mes') == 'ano']
        if ano9:
            pior = max(ano9, key=lambda r: abs(n(r['gargalo_entre_subsistemas_GWh']) + n(r['gargalo_dentro_subsistema_GWh'])
                                               + n(r['excesso_sistema_GWh']) - n(r['total_GWh'])))
            R.comparar('F. Etapa 9', f'entre + dentro + restrição energética = total (pior: {pior["subsistema"]}, {pior["fonte"]})',
                       n(pior['gargalo_entre_subsistemas_GWh']) + n(pior['gargalo_dentro_subsistema_GWh']) +
                       n(pior['excesso_sistema_GWh']), n(pior['total_GWh']), 'soma das partes (GWh)', 'total (GWh)')
            ren9 = sum(n(r['total_GWh']) for r in ano9 if r['fonte'].lower().startswith('renov'))
            if v1:
                R.comparar('F. Etapa 9', 'renovável: soma dos subsistemas = etapa 1', ren9, sum(v1.values()),
                           'etapa 9 (GWh)', 'etapa 1 (GWh)', 'usinas em barras sem subsistema ficam fora da etapa 9')
    else:
        R.comparar('F. Etapa 9', 'subsistemas', None, None, '', '')

    # --- G. etapa 10 -----------------------------------------------------------------------------------
    b10 = ler(J('balanco_sin', 'balanco_situacao_sin.csv'))
    if b10 is not None and t6 is not None:
        vb = sum(n(r.get('garg_GWh_ano')) + n(r.get('exc_GWh_ano')) for r in b10)
        v6 = sum(n(r['gargalo_GWh']) + n(r['excesso_sistema_GWh']) for r in t6)
        R.comparar('G. Etapa 10', 'balanço do SIN: restrição elétrica + restrição energética = etapa 6 (renovável + hidrelétricas)', vb, v6,
                   'balanço (GWh)', 'etapa 6 (GWh)')
    else:
        R.comparar('G. Etapa 10', 'balanço do SIN', None, None, '', '')

    # --- H. etapa 18 -----------------------------------------------------------------------------------
    m18 = ler(J('mapas', 'mapa_vertimento_uf.csv'))
    if m18 is not None and c14 is not None:
        e14 = {r['grupo']: n(r['total_GWh']) for r in c14 if r['tipo'] == 'estado' and r['fonte'] == 'ren'}
        tot18 = sum(n(r['total_GWh']) for r in m18 if r['fonte'] == 'ren')
        from _base import OCULTAR_CONEXAO_REN
        cx18 = (sum(n(r.get('gargalo_conexao_GWh')) for r in c14 if r['tipo'] == 'estado' and r['fonte'] == 'ren')
                if OCULTAR_CONEXAO_REN else 0.0)     # v16_3_5: os mapas mostram as renováveis sem a conexão
        R.comparar('H. Etapa 18', 'mapas: total dos estados = etapa 14' + (' (mapas + conexão, que não aparece)' if cx18 else ''),
                   tot18 + cx18, sum(e14.values()), 'mapas (GWh)', 'etapa 14 (GWh)')
        cols_t = [c for c in m18[0] if c.endswith('_GWh') and c not in ('total_GWh', 'gargalo_rede_GWh', 'gargalo_conexao_GWh',
                                                                         'gargalo_soma_circuitos_GWh',
                                                                         'excesso_sistema_GWh', 'restricao_operativa_GWh',
                                                                         'gargalo_dupla_GWh')]
        if cols_t:
            R.comparar('H. Etapa 18', 'mapas: soma das tecnologias = total',
                       sum(n(r[c]) for r in m18 if r['fonte'] == 'ren' for c in cols_t), tot18,
                       'tecnologias (GWh)', 'total (GWh)')
    else:
        R.comparar('H. Etapa 18', 'mapas', None, None, '', '')

    # --- I. etapa 20 -----------------------------------------------------------------------------------
    r20 = ler(J('motivo_restricao', 'motivo_restricao_razao.csv'))
    e20 = ler(J('motivo_restricao', 'motivo_restricao_elementos.csv'))
    us14 = ler(J('classificacao_vertimento', 'classificacao_usinas.csv'))
    if r20 is not None and v1:
        raz = [r for r in r20 if r['tipo_grupo'] == 'SIN']
        tot20 = sum(n(r['GWh']) for r in raz)
        es = sum(x for (u, t), x in v1.items() if t in EOLICA_SOLAR)
        todas = sum(v1.values())
        usou = 'eolica_solar' if abs(tot20 - es) <= abs(tot20 - todas) else 'todas'
        R.comparar('I. Etapa 20', f'total = etapa 1 ({"eólica + fotovoltaica" if usou == "eolica_solar" else "todas"})',
                   tot20, es if usou == 'eolica_solar' else todas, 'etapa 20 (GWh)', 'etapa 1 (GWh)')
        if us14 is not None:
            sel = [r for r in us14 if r['fonte'] == 'ren' and (usou == 'todas' or r['tecnologia'] in EOLICA_SOLAR)]
            el14 = sum(n(r['gargalo_rede_GWh']) + n(r['gargalo_soma_circuitos_GWh']) + n(r.get('gargalo_dupla_GWh')) + n(r.get('gargalo_conexao_GWh'))
                       for r in sel)
            cx14 = sum(n(r.get('gargalo_conexao_GWh')) for r in sel)
            cx20 = sum(n(r['GWh']) for r in raz if r['razao'].startswith('Capacidade'))
            en14 = sum(n(r['excesso_sistema_GWh']) for r in sel)
            op14 = sum(n(r['restricao_operativa_GWh']) for r in sel)
            el20 = sum(n(r['GWh']) for r in raz if r['razao'].startswith(('Confiabilidade', 'Capacidade')))
            en20 = sum(n(r['GWh']) for r in raz if r['razao'].startswith('Energ'))
            op20 = sum(n(r['GWh']) for r in raz if r['razao'].startswith('Restri'))
            R.comparar('I. Etapa 20', 'razão elétrica = etapa 14 (restrição elétrica por conexão + rede + soma + dupla)', el20, el14,
                       'etapa 20 (GWh)', 'etapa 14 (GWh)')
            if us14 and 'gargalo_conexao_GWh' in us14[0]:
                R.comparar('I. Etapa 20', 'capacidade de conexão = etapa 14 (restrição elétrica por conexão)', cx20, cx14,
                           'etapa 20 (GWh)', 'etapa 14 (GWh)', 'as duas etapas usam a mesma regra (rede_conexao.py)')
            R.comparar('I. Etapa 20', 'razão energética = etapa 14 (restrição energética)', en20, en14, 'etapa 20 (GWh)',
                       'etapa 14 (GWh)')
            R.comparar('I. Etapa 20', 'restrição operativa = etapa 14', op20, op14, 'etapa 20 (GWh)', 'etapa 14 (GWh)')
        if e20 is not None:
            el = sum(n(r['GWh']) for r in e20 if r['tipo_grupo'] == 'SIN')
            el20 = sum(n(r['GWh']) for r in raz if r['razao'].startswith(('Confiabilidade', 'Capacidade')))
            R.comparar('I. Etapa 20', 'soma dos elementos = razão elétrica (SIN)', el, el20, 'elementos (GWh)',
                       'razão elétrica (GWh)', 'cada MWh vai para um único elemento, então tem que fechar')
        u20 = ler(J('motivo_restricao', 'motivo_restricao_usinas.csv'))
        if u20 is not None:
            k_gwh = tot20 / max(sum(n(r['MWmed']) for r in raz), 1e-12)      # MWmed -> GWh do período
            R.comparar('I. Etapa 20', 'soma das usinas = total (SIN)', sum(n(r['vertimento_MWmed']) for r in u20) * k_gwh,
                       tot20, 'usinas (GWh)', 'razões (GWh)', 'motivo_restricao_usinas.csv')
    else:
        R.comparar('I. Etapa 20', 'motivo da restrição', None, None, '', '')

    # --- relatório ---------------------------------------------------------------------------------------
    cont = collections.Counter(i['status'] for i in R.itens)
    with open(os.path.join(saida, 'conferencia.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['grupo', 'verificacao', 'status', 'valor_A', 'descricao_A', 'valor_B', 'descricao_B',
                    'diferenca_pct', 'observacao'])
        for i in R.itens:
            w.writerow([i['grupo'], i['nome'], i['status'], '' if i['a'] == '' else round(i['a'], 4), i['rot_a'],
                        '' if i['b'] == '' else round(i['b'], 4), i['rot_b'],
                        '' if i['dif'] == '' else round(i['dif'], 4), i['explica']])
    linhas = [f'CONFERÊNCIA AUTOMÁTICA DOS RESULTADOS - ano {a.ano}', f'Pasta: {res}', '',
              f'Resumo: {cont["OK"]} OK, {cont["ATENÇÃO"]} ATENÇÃO, {cont["FALHOU"]} FALHOU, '
              f'{cont["NÃO CONFERIDO"]} NÃO CONFERIDO', '',
              'OK = diferença até 0,5% (ou 0,5 GWh); ATENÇÃO = 0,5% a 2%; FALHOU = acima de 2%; '
              'NÃO CONFERIDO = arquivo da etapa não existe.', '']
    grupo = None
    for i in R.itens:
        if i['grupo'] != grupo:
            grupo = i['grupo']
            linhas += ['', grupo, '-' * len(grupo)]
        if i['a'] != '':
            linhas.append(f'[{i["status"]}] {i["nome"]}: {i["rot_a"]} = {br(i["a"])}; {i["rot_b"]} = {br(i["b"])}; '
                          f'diferença {br(i["dif"], 2)}%')
        else:
            linhas.append(f'[{i["status"]}] {i["nome"]}' + (f': {i["explica"]}' if i['explica'] else ''))
            continue
        if i['explica']:
            linhas.append(f'      ({i["explica"]})')
    texto = '\n'.join(linhas) + '\n'
    with open(os.path.join(saida, 'conferencia.txt'), 'w', encoding='utf-8') as f:
        f.write(texto)
    print(texto)
    print(f'Relatório em {os.path.join(saida, "conferencia.txt")} e conferencia.csv')


if __name__ == '__main__':
    main()
