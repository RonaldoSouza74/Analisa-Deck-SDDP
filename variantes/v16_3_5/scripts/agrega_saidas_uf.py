"""Agrega por UF (estado) as saídas binárias do SDDP (.hdr + .bin).

Lê os arquivos grandes aos poucos (sem carregar tudo na memória) e gera CSVs
pequenos, prontos para o Excel:

  <var>_uf_horario.csv        mês x cenário x hora, uma coluna por UF, no mesmo
                              formato dos CSV exportados pelo SDDP/Graf
  <var>_subsistema_horario.csv  o mesmo, uma coluna por subsistema (sistem.dat)
  <var>_sin_horario.csv         o mesmo, uma coluna só com o SIN completo (soma de tudo)
  <var>_uf_mensal.csv         cenário (e média) x mês x UF [x tecnologia]
  <var>_agente_mensal.csv     cada usina/barra x mês, média dos cenários

Variáveis procuradas na pasta do caso (as que existirem):
  gergnd  geração renovável      (por usina renovável)
  vergnd  vertimento renovável   (por usina renovável, COM a geração distribuída MMGD/OMGD;
                                  ver INCLUIR_GD em _base.py)
  businj / bus_inj  injeção líquida por barra CA
  bus_losses        perdas por barra CA

Uso:
  python agrega_saidas_uf.py "C:\\caminho\\da\\pasta\\do\\caso"

Opções:
  --tabelas PASTA   onde estão barras_uf.csv e usinas_renovaveis_uf.csv
                    (padrão: a mesma pasta deste script)
  --saida PASTA     onde gravar os CSVs (padrão: <caso>\\resultados_uf_v16_3_5)
  --uf-usina nome   usa a UF do nome da usina em vez da UF da barra de conexão
  --arquivos A B    processa só estes arquivos (ex.: --arquivos gergnd vergnd)
  --estagios I F    processa só os estágios de I a F (ex.: --estagios 2 13)

Os CSV usam vírgula como separador e ponto decimal, como os do SDDP.

Requer Python 3 e numpy.
"""
import argparse
import csv
import os
import re
import struct
import sys
from _base import pasta_base, INCLUIR_GD, eh_gd, fora_do_vertimento, TECS_VERTIMENTO  # noqa: E402
import time

try:
    import numpy as np
except ImportError:
    sys.exit('ERRO: o pacote numpy não está instalado. Rode:  python -m pip install numpy')

VARIAVEIS = ['gergnd', 'vergnd', 'businj', 'bus_inj', 'bus_losses']
MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']
DIAS_MES = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]


# ----------------------------------------------------------------------------
# Leitura do cabeçalho .hdr (formato binário PSR, registros estilo Fortran)
# ----------------------------------------------------------------------------
def ler_hdr(caminho):
    b = open(caminho, 'rb').read()
    pos = 0

    def registro():
        nonlocal pos
        n = struct.unpack_from('<i', b, pos)[0]
        dado = b[pos + 4:pos + 4 + n]
        if b[pos + 4 + n:pos + 8 + n] != b[pos:pos + 4]:
            raise ValueError(f'{caminho}: cabeçalho em formato inesperado (posição {pos})')
        pos += 8 + n
        return dado

    versao = struct.unpack('<i', registro())[0]
    r = registro()
    (estagio_ini, n_estagios, n_cenarios, n_agentes, varia_cenario, varia_bloco,
     discret_hora, tipo_estagio, mes_ini, ano_ini) = struct.unpack_from('<10i', r, 0)
    unidade = r[40:47].decode('latin-1').strip()
    tam_nome = struct.unpack_from('<i', r, 47)[0]

    horas = None
    if len(b) - pos != n_agentes * (tam_nome + 8):
        r = registro()
        horas = list(struct.unpack('<%di' % (len(r) // 4), r))  # horas acumuladas por estágio
    nomes = [registro().decode('latin-1').strip() for _ in range(n_agentes)]
    if pos != len(b):
        raise ValueError(f'{caminho}: sobraram {len(b) - pos} bytes no cabeçalho')

    if horas is None or len(horas) != n_estagios + 1:
        raise ValueError(f'{caminho}: este script trata apenas saídas horárias '
                         f'(não achei a tabela de horas por estágio)')
    return dict(versao=versao, n_estagios=n_estagios, n_cenarios=n_cenarios,
                n_agentes=n_agentes, varia_cenario=varia_cenario, varia_bloco=varia_bloco,
                tipo_estagio=tipo_estagio, mes_ini=mes_ini, ano_ini=ano_ini,
                unidade=unidade, horas=horas, nomes=nomes)


def mes_ano(h, estagio):
    """Mês e ano do estágio (0 = primeiro), para estágios mensais."""
    m = h['mes_ini'] - 1 + estagio
    return m % 12 + 1, h['ano_ini'] + m // 12


# ----------------------------------------------------------------------------
# Tabelas de UF
# ----------------------------------------------------------------------------
def ler_tabela(caminho):
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        primeira = f.readline()
        f.seek(0)
        sep = ';' if primeira.count(';') > primeira.count(',') else ','
        return list(csv.DictReader(f, delimiter=sep))


def num(x):
    """Número com ponto decimal, como nos CSV do SDDP (6 algarismos significativos)."""
    if x == 0:
        return '0'
    if abs(x) >= 1e5:
        return '%.1f' % x
    if abs(x) < 1e-4:
        return ('%.8f' % x).rstrip('0').rstrip('.') or '0'
    return '%.6g' % x


def gravar(caminho, **kw):
    """open(caminho, 'w') com uma mensagem clara quando o arquivo está aberto em outro programa (ex.: Excel)."""
    try:
        return open(caminho, 'w', **kw)
    except PermissionError:
        sys.exit(f'ERRO: não consegui gravar {caminho}\n'
                 'O arquivo está aberto em outro programa (provavelmente o Excel). Feche-o e rode de novo.')


def escrever_csv(caminho, cabecalho, linhas):
    with gravar(caminho, encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f, delimiter=',')
        w.writerow(cabecalho)
        w.writerows(linhas)


# ----------------------------------------------------------------------------
# Processamento de uma variável
# ----------------------------------------------------------------------------
def ids_subsistemas(caso):
    """Nome do subsistema -> sigla (sistem.dat: SUDESTE -> SE ...), na ordem do número do subsistema."""
    arq = os.path.join(caso, 'sistem.dat')
    lista = []
    if os.path.exists(arq):
        with open(arq, encoding='latin-1') as f:
            for ln in f:
                p = ln.split()
                if len(p) >= 4 and p[0].isdigit():
                    lista.append((int(p[0]), ' '.join(p[1:-2]).upper(), p[-2].upper()))
    return {nome: sigla for _, nome, sigla in sorted(lista)}, [sigla for _, _, sigla in sorted(lista)]


def processar(var, caso, saida, usinas, barras, uf_usina, estagios=None, cenario_usinas=0):
    hdr = ler_hdr(os.path.join(caso, var + '.hdr'))
    arq_bin = os.path.join(caso, var + '.bin')
    if not os.path.exists(arq_bin):
        print(f'  [{var}] AVISO: {var}.hdr existe, mas {var}.bin não. Pulando.')
        return

    n_est, n_ag, unidade = hdr['n_estagios'], hdr['n_agentes'], hdr['unidade']
    n_cen = hdr['n_cenarios'] if hdr['varia_cenario'] else 1
    total_h = hdr['horas'][-1]
    esperado = total_h * n_cen * n_ag * 4
    tamanho = os.path.getsize(arq_bin)
    print(f'  [{var}] {n_ag} agentes, {n_est} estágios ({total_h} horas), {n_cen} cenários, '
          f'unidade {unidade}, {tamanho / 1e9:.2f} GB')
    if tamanho != esperado:
        sys.exit(f'ERRO em {var}: o .bin tem {tamanho} bytes, mas o .hdr indica {esperado}.\n'
                 f'Copie esta mensagem e envie para análise.')

    # --- agente -> UF (e tecnologia, para usinas) ----------------------------
    nomes = hdr['nomes']
    if var in ('gergnd', 'vergnd'):
        tab = {u['nome_usina']: u for u in usinas}
        col_uf = 'uf_nome_usina' if uf_usina == 'nome' else 'uf_barra'
        uf_ag = [tab[n][col_uf] if n in tab else '??' for n in nomes]
        tec_ag = [tab[n]['tecnologia'] if n in tab else '??' for n in nomes]
        tipo_agente = 'usina'
    else:
        tab = {b['nome']: b for b in barras}
        uf_ag = [tab[n]['uf'] if n in tab else '??' for n in nomes]
        tec_ag = None
        tipo_agente = 'barra'
    sem_uf = sum(1 for u in uf_ag if u == '??')
    if sem_uf:
        print(f'  [{var}] AVISO: {sem_uf} agentes sem UF na tabela (somados como "??")')
    # geração distribuída (MMGD = GD solar, OMGD = outras GD): com INCLUIR_GD = True (_base.py) o vertimento
    # dela entra em todas as contas; com False fica de fora. A GERAÇÃO dela (gergnd) sempre conta.
    usar = [True] * n_ag
    if var == 'vergnd':
        usar = [not fora_do_vertimento(n, t) for n, t in zip(nomes, tec_ag)]
        n_gd = sum(1 for n, t in zip(nomes, tec_ag) if eh_gd(n, t))
        if INCLUIR_GD:
            print(f'  [{var}] {n_gd} usinas de geração distribuída (MMGD/OMGD) incluídas no vertimento')
        else:
            print(f'  [{var}] {usar.count(False)} usinas fora do vertimento ({n_gd} de geração distribuída MMGD/OMGD'
                  + (f'; só entram {", ".join(TECS_VERTIMENTO)}' if TECS_VERTIMENTO is not None else '') + ')')

    ufs = sorted(set(uf_ag))                          # todos os estados (com zero onde só havia GD)
    M_uf = np.zeros((n_ag, len(ufs)))
    for i, u in enumerate(uf_ag):
        if usar[i]:
            M_uf[i, ufs.index(u)] = 1
    # subsistema de cada agente (pela barra), para o arquivo horário por subsistema
    nome_sigla, ordem_sub = ids_subsistemas(caso)
    sub_nome = {}
    for b_ in barras:
        if b_.get('rede', 'CA') == 'CA':
            sub_nome[b_['nome']] = sub_nome[b_['codigo']] = b_.get('subsistema', '').upper()
    if var in ('gergnd', 'vergnd'):
        sub_ag = [sub_nome.get(tab[n]['barra'], '') if n in tab else '' for n in nomes]
    else:
        sub_ag = [sub_nome.get(n, '') for n in nomes]
    sub_ag = [nome_sigla.get(x, x[:2]) if x else '??' for x in sub_ag]
    subs = [x for x in ordem_sub if x in set(sub_ag)] + sorted(set(sub_ag) - set(ordem_sub))
    M_sub = np.zeros((n_ag, len(subs)))
    for i, x in enumerate(sub_ag):
        if usar[i]:
            M_sub[i, subs.index(x)] = 1
    if tec_ag:
        grupos = sorted({g for g, ok in zip(zip(uf_ag, tec_ag), usar) if ok})
        M_grp = np.zeros((n_ag, len(grupos)))
        for i, g in enumerate(zip(uf_ag, tec_ag)):
            if usar[i]:
                M_grp[i, grupos.index(g)] = 1
    else:
        grupos, M_grp = [(u,) for u in ufs], M_uf

    # Energia (GWh por hora) vira MWh; potência (MW) fica em MW
    energia = unidade.upper().startswith(('GWH', 'MWH'))
    fator = 1000.0 if unidade.upper().startswith('GWH') else 1.0
    un_saida = 'MWh' if energia else unidade

    ini, fim = estagios or (1, n_est)
    if not 1 <= ini <= fim <= n_est:
        sys.exit(f'ERRO: --estagios {ini} {fim} fora do intervalo 1 a {n_est} de {var}')
    lista_est = list(range(ini - 1, fim))

    # Arquivo horário no formato dos CSV do SDDP/Graf: 3 linhas de cabeçalho,
    # colunas Mês,Cenários,Hora e uma coluna por UF. Em base horária, MWh na
    # hora = MW médio, por isso a unidade aparece como MW.
    dados = np.memmap(arq_bin, dtype='<f4', mode='r')
    un_hora = 'MW' if energia else unidade
    n_col = 3 + len(ufs)
    vazio = [''] * n_col
    f_hora = gravar(os.path.join(saida, f'{var}_uf_horario.csv'), encoding='latin-1', newline='')
    w_hora = csv.writer(f_hora, delimiter=',', lineterminator='\r\n')
    w_hora.writerow((['Varies per block?       ', 2, 'Unit    ', un_hora.ljust(7), hdr['tipo_estagio'],
                      hdr['mes_ini'], hdr['ano_ini']] + vazio)[:n_col])
    w_hora.writerow((['Varies per sequence?    ', 1 if hdr['varia_cenario'] else 0] + vazio)[:n_col])
    w_hora.writerow((['# of agents             ', len(ufs)] + vazio)[:n_col])
    w_hora.writerow(['Mês', 'Cenários', 'Hora'] + [u.ljust(12) for u in ufs])
    f_sub = gravar(os.path.join(saida, f'{var}_subsistema_horario.csv'), encoding='latin-1', newline='')
    w_sub = csv.writer(f_sub, delimiter=',', lineterminator='\r\n')
    n_col_s = 3 + len(subs)
    vazio_s = [''] * n_col_s
    w_sub.writerow((['Varies per block?       ', 2, 'Unit    ', un_hora.ljust(7), hdr['tipo_estagio'],
                     hdr['mes_ini'], hdr['ano_ini']] + vazio_s)[:n_col_s])
    w_sub.writerow((['Varies per sequence?    ', 1 if hdr['varia_cenario'] else 0] + vazio_s)[:n_col_s])
    w_sub.writerow((['# of agents             ', len(subs)] + vazio_s)[:n_col_s])
    w_sub.writerow(['Mês', 'Cenários', 'Hora'] + [u.ljust(12) for u in subs])
    # SIN completo: soma de todos os agentes (GD no vertimento conforme INCLUIR_GD), uma coluna só
    v_sin = np.array([1.0 if ok else 0.0 for ok in usar])
    f_sin = gravar(os.path.join(saida, f'{var}_sin_horario.csv'), encoding='latin-1', newline='')
    w_sin = csv.writer(f_sin, delimiter=',', lineterminator='\r\n')
    w_sin.writerow(['Varies per block?       ', 2, 'Unit    ', un_hora.ljust(7), hdr['tipo_estagio'],
                    hdr['mes_ini'], hdr['ano_ini']])
    w_sin.writerow(['Varies per sequence?    ', 1 if hdr['varia_cenario'] else 0, '', ''])
    w_sin.writerow(['# of agents             ', 1, '', ''])
    w_sin.writerow(['Mês', 'Cenários', 'Hora', 'SIN'.ljust(12)])

    # vertimento de cada usina e de cada barra, hora a hora (média dos cenários, ou o cenário escolhido)
    por_usina = var == 'vergnd' and tec_ag is not None
    if por_usina:
        idx_us = np.array([i for i in range(n_ag) if usar[i]], dtype=int)
        cod_b = [str(tab[nomes[i]].get('barra', '')) if nomes[i] in tab else '' for i in idx_us]
        nome_b = [tab[nomes[i]].get('nome_barra', '') if nomes[i] in tab else '' for i in idx_us]
        rot_us = [f'{nomes[i]} (barra {cb} {nb})'.replace(',', ' ') for i, cb, nb in zip(idx_us, cod_b, nome_b)]
        chaves_b = sorted({(cb, nb, uf_ag[i]) for i, cb, nb in zip(idx_us, cod_b, nome_b)},
                          key=lambda t: (int(t[0]) if t[0].isdigit() else 10 ** 9, t[1]))
        ib = {k[:2]: j for j, k in enumerate(chaves_b)}
        M_bar = np.zeros((len(idx_us), len(chaves_b)))
        for k, (cb, nb) in enumerate(zip(cod_b, nome_b)):
            M_bar[k, ib[(cb, nb)]] = 1
        rot_b = [f'{cb} {nb} ({u})'.replace(',', ' ') for cb, nb, u in chaves_b]
        suf = '' if not cenario_usinas else f'_cenario{cenario_usinas}'
        f_us = gravar(os.path.join(saida, f'vergnd_usina_horario{suf}.csv'), encoding='utf-8-sig', newline='')
        f_bar = gravar(os.path.join(saida, f'vergnd_barra_horario{suf}.csv'), encoding='utf-8-sig', newline='')
        cab_h = 'estagio,ano,mes,dia,hora'
        f_us.write(cab_h + ',' + ','.join(rot_us) + '\r\n')
        f_bar.write(cab_h + ',' + ','.join(rot_b) + '\r\n')
        tot_us = np.zeros(len(idx_us))
        if cenario_usinas and not 1 <= cenario_usinas <= n_cen:
            sys.exit(f'ERRO: --cenario-usinas {cenario_usinas} fora do intervalo 1 a {n_cen}')

    def escrever_horas(f, e, mes, ano, M):
        txt = np.where(M == 0, '0', np.char.mod('%.2f', M))
        for h in range(M.shape[0]):
            f.write(f'{e + 1},{ano},{mes},{h // 24 + 1},{h % 24 + 1},' + ','.join(txt[h]) + '\r\n')

    mensal = np.zeros((n_cen, n_est, len(grupos)))   # soma (energia) ou média (MW)
    agente = np.zeros((n_est, n_ag))                  # média dos cenários
    inicio = time.time()
    for e in lista_est:
        h0, h1 = hdr['horas'][e], hdr['horas'][e + 1]
        nh = h1 - h0
        mes, ano = mes_ano(hdr, e)
        bloco = dados[h0 * n_cen * n_ag:h1 * n_cen * n_ag].reshape(n_cen, nh, n_ag)
        acc_us = np.zeros((nh, len(idx_us))) if por_usina else None
        for c in range(n_cen):
            x = np.asarray(bloco[c], dtype=np.float64) * fator        # horas x agentes
            if por_usina and (not cenario_usinas or c + 1 == cenario_usinas):
                acc_us += x[:, idx_us]
            por_uf = x @ M_uf
            por_sub = x @ M_sub
            por_sin = x @ v_sin
            for h in range(nh):
                w_hora.writerow([e + 1, c + 1, h + 1] + [num(v) for v in por_uf[h]])
                w_sub.writerow([e + 1, c + 1, h + 1] + [num(v) for v in por_sub[h]])
                w_sin.writerow([e + 1, c + 1, h + 1, num(por_sin[h])])
            red = x.sum(axis=0) if energia else x.mean(axis=0)        # por agente no mês
            mensal[c, e] = red @ M_grp
            agente[e] += red / n_cen
        if por_usina:
            Mu = acc_us / (1 if cenario_usinas else n_cen)
            escrever_horas(f_us, e, mes, ano, Mu)
            escrever_horas(f_bar, e, mes, ano, Mu @ M_bar)
            tot_us += Mu.sum(axis=0)
        dec = time.time() - inicio
        print(f'  [{var}] estágio {e + 1} de {ini} a {fim} ({MESES[mes - 1]}/{ano}) ok - {dec:.0f} s')
    f_hora.close()
    f_sub.close()
    f_sin.close()
    if por_usina:
        f_us.close()
        f_bar.close()
        with gravar(os.path.join(saida, 'vergnd_usinas_barras.csv'), encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['usina', 'tecnologia', 'uf', 'subsistema', 'codigo_barra', 'nome_barra', 'total_MWh'])
            for k, i in enumerate(idx_us):
                w.writerow([nomes[i], tec_ag[i], uf_ag[i], sub_ag[i], cod_b[k], nome_b[k], num(tot_us[k])])
        print(f'  [{var}] vertimento hora a hora por usina ({len(idx_us)}) e por barra ({len(chaves_b)}): '
              f'vergnd_usina_horario{suf}.csv, vergnd_barra_horario{suf}.csv, vergnd_usinas_barras.csv')

    # --- mensal por UF (e tecnologia) ---------------------------------------
    medida = 'energia_MWh' if energia else f'media_{un_saida}'
    cab = ['estagio', 'ano', 'mes', 'cenario', 'uf'] + (['tecnologia'] if tec_ag else []) + [medida]
    linhas = []
    for e in lista_est:
        mes, ano = mes_ano(hdr, e)
        for c in list(range(n_cen)) + ['media']:
            valores = mensal.mean(axis=0) if c == 'media' else mensal[c]
            for g, grp in enumerate(grupos):
                linhas.append([e + 1, ano, mes, c + 1 if c != 'media' else 'media', *grp,
                               num(valores[e, g])])
    escrever_csv(os.path.join(saida, f'{var}_uf_mensal.csv'), cab, linhas)

    # --- por agente, média dos cenários -------------------------------------
    cols = [f'{MESES[mes_ano(hdr, e)[0] - 1]}/{mes_ano(hdr, e)[1]}' for e in lista_est]
    medida = f'total_MWh' if energia else f'media_{un_saida}'
    cab = [tipo_agente, 'uf'] + (['tecnologia'] if tec_ag else []) + cols + [medida]
    horas_est = np.diff(hdr['horas'])[lista_est]
    linhas = []
    for i, n in enumerate(nomes):
        if not usar[i]:
            continue
        v = agente[lista_est, i]
        tot = v.sum() if energia else (v * horas_est).sum() / horas_est.sum()
        linhas.append([n, uf_ag[i]] + ([tec_ag[i]] if tec_ag else []) + [num(x) for x in v] + [num(tot)])
    escrever_csv(os.path.join(saida, f'{var}_agente_mensal.csv'), cab, linhas)

    # --- checagem: perfil da solar no 1º dia (deve ser zero à noite) --------
    if tec_ag and 'Solar' in tec_ag:
        idx = [i for i, t in enumerate(tec_ag) if t == 'Solar']
        dia = np.asarray(dados[:24 * n_cen * n_ag].reshape(n_cen, 24, n_ag)[0][:, idx], dtype=np.float64)
        perfil = dia.sum(axis=1) * fator
        txt = ' '.join(f'{h:02d}h:{v:.0f}' for h, v in enumerate(perfil))
        print(f'  [{var}] checagem - solar centralizada, 1º dia, cenário 1 ({un_saida}): {txt}')
        with open(os.path.join(saida, 'checagem.txt'), 'a', encoding='utf-8') as f:
            f.write(f'{var} solar 1o dia cenario 1 ({un_saida}): {txt}\n')
    print(f'  [{var}] concluído em {time.time() - inicio:.0f} s')


def main():
    p = argparse.ArgumentParser(description='Agrega saídas do SDDP por UF.')
    p.add_argument('caso', help='pasta com os arquivos .hdr/.bin do SDDP')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    p.add_argument('--uf-usina', choices=['barra', 'nome'], default='barra')
    p.add_argument('--arquivos', nargs='+')
    p.add_argument('--cenario-usinas', type=int, default=0,
                   help='vertimento hora a hora por usina/barra: 0 = média dos cenários (padrão) ou o nº de um cenário')
    p.add_argument('--estagios', nargs='+', metavar='N',
                   help='estágio inicial e final (ex.: 2 13); textos extras são ignorados')
    a = p.parse_args()
    if a.estagios:
        # aproveita só os dois primeiros números (ex.: "2 13 para o ano de 2030" -> 2 13)
        nums = [int(x) for x in re.findall(r'\d+', ' '.join(a.estagios))][:2]
        if len(nums) != 2:
            sys.exit(f'ERRO: --estagios precisa de dois números (ex.: 2 13); recebido: {" ".join(a.estagios)}')
        a.estagios = nums

    caso = os.path.abspath(a.caso)
    saida = a.saida or os.path.join(caso, 'resultados_uf_v16_3_5')
    os.makedirs(saida, exist_ok=True)
    for t in ('barras_uf.csv', 'usinas_renovaveis_uf.csv'):
        if not os.path.exists(os.path.join(a.tabelas, t)):
            sys.exit(f'ERRO: não achei {t} em {a.tabelas}. Coloque-o na mesma pasta do script.')
    usinas = ler_tabela(os.path.join(a.tabelas, 'usinas_renovaveis_uf.csv'))
    barras = ler_tabela(os.path.join(a.tabelas, 'barras_uf.csv'))

    variaveis = a.arquivos or [v for v in VARIAVEIS if os.path.exists(os.path.join(caso, v + '.hdr'))]
    if not variaveis:
        sys.exit(f'ERRO: nenhum arquivo .hdr de {VARIAVEIS} encontrado em {caso}')
    print(f'Pasta do caso: {caso}\nResultados em: {saida}\nArquivos: {", ".join(variaveis)}')
    if os.path.exists(os.path.join(saida, 'checagem.txt')):
        os.remove(os.path.join(saida, 'checagem.txt'))
    for v in variaveis:
        processar(v, caso, saida, usinas, barras, a.uf_usina, a.estagios, a.cenario_usinas)
    print('Fim. Arquivos gerados em', saida)


if __name__ == '__main__':
    main()
