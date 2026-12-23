"""Classificação do vertimento em três etapas: CMO ponderado pela demanda, somas de circuitos e CMO do SIN.

Para cada usina que verteu (renovável com GD, vergnd; e vertimento turbinável das hidrelétricas,
envetu), em cada hora e cenário do ano:

  1ª ETAPA - CMO (rede elétrica)
     referência do SIN = CMO ponderado pela demanda das barras:
         soma(CMO da barra x carga da barra) / soma(carga), barras CA com carga (demxba)
         v16_3: sem as áreas isoladas (barras com CMO a mais de 10 $/MWh da mediana das barras na
         hora saem da média; mesma referência e banda da etapa 6, em gargalo_cmo\\referencia_cmo.txt)
     CMO da barra da usina mais de 1 $/MWh (--tolerancia) abaixo da referência -> gargalo, dividido em:
         GARGALO DE CONEXÃO (v16_3_1): a usina está presa pela própria conexão: um trafo ou linha RADIAL
             cujo lado de fora só tem geração (coletor/elevador, carga média até --carga-conexao MW) está
             no limite naquela hora, separando preços, e a usina está do lado de fora com o preço dele.
             Mesma regra da razão "capacidade de conexão" da etapa 20 (rede_conexao.py);
         GARGALO DE REDE (de transmissão): o resto (a energia está presa atrás de linhas no limite)
     senão -> segue para a 2ª etapa (pelo CMO não há gargalo)

  2ª ETAPA - SOMAS DE CIRCUITOS (restrições de intercâmbio do deck: EXPN, NNSE->SE, RECNE...)
     se nessa hora alguma soma de circuitos está NO LIMITE e o estado da usina está do LADO
     PRESO dessa soma -> GARGALO POR SOMA DE CIRCUITOS
     senão -> segue para a 3ª etapa

  3ª ETAPA - CMO DO SIN NO MOMENTO (o que não é gargalo de rede nem de soma de circuitos)
     CMO do SIN (ponderado pela demanda) até 20 $/MWh (--limite-excesso, perto do custo de corte das
     renováveis no deck) -> EXCESSO NO SISTEMA (sobra energia de verdade)
     CMO do SIN acima disso -> RESTRIÇÃO OPERATIVA: não sobra energia, mas a usina verte obrigada por
     uma regra que não aparece no CMO (defluência mínima, hidrograma, restrição de geração, rampa...)

  Soma no limite (igual à etapa 12): cmgsuc diferente de zero (custo marginal da restrição); se o
  cmgsuc não estiver na pasta, fluxo (sumcir) >= 99% do limite (--carregamento). Lado preso: com a
  soma no limite superior, os estados do lado de ORIGEM da soma; no inferior, os do lado de DESTINO
  (lados pelas pontas dos circuitos da soma, como na etapa 12). É uma aproximação por estado: todas
  as usinas do estado do lado preso contam como atrás da soma.

  Até a v16_3 o gargalo de conexão estava dentro do gargalo de rede; agora gargalo_rede_GWh é só o de
  transmissão e gargalo_conexao_GWh é a parte da conexão (a soma dos dois = o gargalo de rede antigo).

  O gargalo de rede também é contado "com soma de circuitos no limite" quando, além do CMO, alguma
  soma estava no limite com o estado do lado preso (confirmação pelas duas etapas).

Saídas (em <caso>\\resultados_uf\\classificacao_vertimento):
  classificacao_resumo.csv       SIN, cada subsistema e cada estado: GWh e % de cada classe, por fonte
  classificacao_mensal.csv       o mesmo, mês a mês
  classificacao_perfil_horario.csv  MW médio de cada classe por hora do dia (e o CMO de referência)
  classificacao_usinas.csv       cada usina: GWh de cada classe
  v16_3_1 (para os mapas e balanços por mês e às 13h e 19h):
  classificacao_mes_hora.csv     SIN, subsistemas e estados: MW médio de cada classe em cada mês e hora do dia
  vertimento_tecnologia_mes_hora.csv  estados e SIN: MW médio (e GWh) de cada tecnologia em cada mês e hora
  classificacao_usinas_mes.csv   cada usina: GWh de cada classe no mês e MW médio nas horas escolhidas (em cada
                                 mês e no ano: mes = ano)
  geracao_tecnologia_mes_hora.csv  SIN: geração renovável de cada tecnologia em cada mês e hora (gergnd)
  As horas escolhidas vêm do rodar_tudo.bat (resultados_uf\\horas_analise.txt) ou de --horas; padrão 13 e 19.
  somas_responsaveis.csv         cada soma: horas no limite, lado preso e o vertimento coincidente
  funil_SIN.png                  vertimento total -> 1ª etapa (CMO) -> 2ª etapa (somas) -> excesso
  classificacao_estados.png, classificacao_subsistemas.png   GWh de cada classe por estado/subsistema
  classificacao_SIN.png, por_estado\\classificacao_<UF>.png, por_subsistema\\classificacao_<ID>.png
                                 por hora do dia (MW médio) e mês a mês (GWh), com os valores
  somas_responsaveis.png         vertimento que só aparece como gargalo pela soma de circuitos, por soma

Uso:
  python classificacao_vertimento.py "<pasta do caso>" [--ano 2030] [--tolerancia 1] [--carregamento 99]
         [--carga-conexao 1]
  python classificacao_vertimento.py "<pasta do caso>" --so-graficos   (refaz só os gráficos dos CSVs)
Precisa: cmgbus, demxba, vergnd (e, se houver, envetu), sumcir, cmgsuc, acline_flow e transformer_flow
(.hdr/.bin; sem os fluxos não separa a conexão) na pasta do caso;
csumcirc.dat, sumcircelements.dat, sumcircub_b004m.dat, sumcirclb_b004m.dat, hrbmap??.dat, dcirc.dat,
dtrans.dat e ddcline.dat do deck; e as tabelas barras_uf.csv, usinas_renovaveis_uf.csv e
conexoes_usinas_uf.csv.
"""
import argparse
import csv
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _base import pasta_base, periodos_do_caso                                  # noqa: E402
from agrega_saidas_uf import mes_ano, ids_subsistemas                            # noqa: E402
from gargalo_cmo import (abrir, bloco, mapear_usinas, modo_referencia, banda_referencia,  # noqa: E402
                         cmo_referencia, TEXTO_REF)
from somas_circuitos import (ler_somas, ler_membros, mapa_blocos, limites_deck, ler_limites_tempo,  # noqa: E402
                             limites_sddp, cadastro, descrever_membros, achar_coluna)
from graficos_uf import ORDEM_UF, REGIAO_DA_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np  # noqa: E402
from ptdf_somas import EfeitoSomas, pesos_referencia, presas_pela_soma           # noqa: E402
from escolha_elemento import montar_circuitos, circuitos_no_limite, melhor_circuito, Ilhas  # noqa: E402

CLASSES = [('conexao', 'gargalo de conexão (trafo/linha radial só de geração)', '#1baf7a'),
           ('rede', 'gargalo de rede de transmissão (CMO)', '#e34948'),
           ('soma', 'gargalo por soma de circuitos', '#6250d6'),
           ('exc', 'excesso no sistema (CMO do SIN baixo)', '#c3c2b7'),
           ('oper', 'restrição operativa (CMO do SIN alto)', '#eda100')]
CHAVES = ('gargalo_conexao', 'gargalo_rede', 'gargalo_soma_circuitos', 'excesso_sistema', 'restricao_operativa')
COR = {k: c for k, _, c in CLASSES}
ESCURAS = ('conexao', 'rede', 'soma')                 # classes com texto branco por cima
FONTES = {'ren': 'renovável', 'hid': 'hidrelétrico (vertimento turbinável)'}


def br(x, c=0):
    if x is None or x != x:
        return '–'
    return f'{x:,.{c}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


# ----------------------------------------------------------------------------
# Somas de circuitos: limites do ano e lados
# ----------------------------------------------------------------------------
def preparar_somas(a, ufs, subs):
    """Lê o deck e as saídas das somas. Devolve dict com o que é preciso por estágio/cenário, ou None."""
    for arq in ('csumcirc.dat', 'sumcircelements.dat'):
        if not os.path.exists(os.path.join(a.caso, arq)):
            print(f'  AVISO: {arq} não encontrado: a 2ª etapa (somas de circuitos) fica de fora')
            return None
    if not (os.path.exists(os.path.join(a.caso, 'sumcir.hdr')) and os.path.exists(os.path.join(a.caso, 'sumcir.bin'))):
        print('  AVISO: sumcir.hdr/.bin não encontrados: a 2ª etapa (somas de circuitos) fica de fora')
        return None
    somas = ler_somas(a.caso)
    membros = ler_membros(a.caso)
    mapa, nb = mapa_blocos(a.caso, a.ano)
    UBd, LBd = limites_deck(somas, ler_limites_tempo(a.caso, 'sumcircub_b004m.dat'),
                            ler_limites_tempo(a.caso, 'sumcirclb_b004m.dat'), a.ano, nb)
    UB, LB = UBd.copy(), LBd.copy()
    for nome_, M, Md in (('lscsup', UB, UBd), ('lscinf', LB, LBd)):
        Ms, ach = limites_sddp(a.caso, nome_, somas, a.ano, nb)
        if Ms is None:
            continue
        tem = np.isfinite(Ms).any(axis=(1, 2))
        dif = tem[:, None, None] & ach[None, None, :] & \
            ~(np.isclose(Ms, Md, rtol=1e-4, atol=0.5) | (np.isnan(Ms) & np.isnan(Md)))
        if dif.any() and not (nome_ == 'lscinf' and np.allclose(np.nan_to_num(-Ms[tem]), np.nan_to_num(Md[tem]),
                                                                  rtol=1e-4, atol=0.5)):
            M[dif] = Ms[dif]
    por_cod, ca, cc = cadastro(a.caso, a.ano, a.tabelas)
    _, lados = descrever_membros(somas, membros, por_cod, ca, cc)
    fl = abrir(a.caso, 'sumcir')
    suc = abrir(a.caso, 'cmgsuc', obrigatorio=False)
    if suc is not None and (suc['horas'] != fl['horas'] or suc['n_cen'] != fl['n_cen']):
        print('  AVISO: cmgsuc com horas/cenários diferentes do sumcir: uso só o fluxo (>= carregamento)')
        suc = None
    col = [achar_coluna(fl['nomes'], s['nome']) for s in somas]
    usar = [j for j, c in enumerate(col) if c is not None]
    if not usar:
        print('  AVISO: nenhuma soma do csumcirc.dat está no sumcir: a 2ª etapa fica de fora')
        return None
    somas = [somas[j] for j in usar]
    UB, LB = UB[:, :, usar], LB[:, :, usar]
    cf = np.array([col[j] for j in usar])
    cs = np.array([(achar_coluna(suc['nomes'], s['nome']) if suc else None) for s in somas], dtype=object)
    cs = np.array([-1 if x is None else x for x in cs], dtype=int)
    S = len(somas)
    # lado preso por estado e por subsistema: [S, nUF] e [S, nSub]
    iu, isb = {u: i for i, u in enumerate(ufs)}, {s: i for i, s in enumerate(subs)}
    OU, DU = np.zeros((S, len(ufs))), np.zeros((S, len(ufs)))
    OS, DS = np.zeros((S, len(subs))), np.zeros((S, len(subs)))
    for j, s in enumerate(somas):
        ld = lados.get(s['codigo'], {})
        for u in ld.get('uf_origem', []):
            if u in iu:
                OU[j, iu[u]] = 1
        for u in ld.get('uf_destino', []):
            if u in iu:
                DU[j, iu[u]] = 1
        for x in ld.get('sub_origem', []):
            if x in isb:
                OS[j, isb[x]] = 1
        for x in ld.get('sub_destino', []):
            if x in isb:
                DS[j, isb[x]] = 1
    print(f'  {S} somas de circuitos no sumcir; limite pelo ' +
          ('cmgsuc (custo marginal da restrição)' if suc is not None else f'fluxo >= {a.carregamento:g}%'))
    return dict(somas=somas, lados=lados, mapa=mapa, UB=UB, LB=LB, fl=fl, suc=suc, cf=cf, cs=cs, S=S,
                OU=OU, DU=DU, OS=OS, DS=DS)


def somas_no_limite(SC, e, c, m, frac):
    """(no_sup, no_inf): matrizes horas x somas (bool) da soma no limite superior / inferior."""
    F = bloco(SC['fl'], e, c)[:, SC['cf']]
    b = SC['mapa'][m]
    if len(b) != F.shape[0]:
        sys.exit(f'ERRO: o hrbmap tem {len(b)} horas no mês {m} e o sumcir {F.shape[0]}')
    UBh, LBh = SC['UB'][m - 1][b], SC['LB'][m - 1][b]
    with np.errstate(invalid='ignore'):
        acima = (F > UBh + 0.01 * np.abs(UBh)) | (F < LBh - 0.01 * np.abs(LBh))
        perto_sup = (F >= UBh - (1 - frac) * np.abs(UBh)) & ~acima
        perto_inf = (F <= LBh + (1 - frac) * np.abs(LBh)) & ~acima
    no_sup, no_inf = perto_sup.copy(), perto_inf.copy()
    if SC['suc'] is not None:
        D = bloco(SC['suc'], e, c)
        for j in np.nonzero(SC['cs'] >= 0)[0]:
            at = np.abs(D[:, SC['cs'][j]]) > 1e-9
            with np.errstate(invalid='ignore'):
                du, dl = np.abs(F[:, j] - UBh[:, j]), np.abs(F[:, j] - LBh[:, j])
            sup = np.where(np.isnan(dl), True, np.where(np.isnan(du), False, du <= dl))
            no_sup[:, j] = at & sup
            no_inf[:, j] = at & ~sup
    return np.nan_to_num(no_sup).astype(bool), np.nan_to_num(no_inf).astype(bool)


# ----------------------------------------------------------------------------
def main():
    p = argparse.ArgumentParser(description='Vertimento: gargalo de rede (CMO) x soma de circuitos x excesso.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tolerancia', type=float, default=1.0)
    p.add_argument('--carregamento', type=float, default=99.0)
    p.add_argument('--limite-excesso', type=float, default=20.0,
                   help='3ª etapa: CMO do SIN ($/MWh) até o qual o que sobra é EXCESSO NO SISTEMA; acima, '
                        'RESTRIÇÃO OPERATIVA (padrão 20)')
    p.add_argument('--horas', help='horas para os resultados por hora, ex.: "19", "18-22" ou "13 18-22" (padrão: as '
                                   'escolhidas no rodar_tudo, gravadas em resultados_uf\\horas_analise.txt; sem elas, 13 19)')
    p.add_argument('--carga-conexao', type=float, default=1.0,
                   help='elemento radial é de CONEXÃO se a carga média do lado de fora da rede é até este valor (MW)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    p.add_argument('--so-graficos', action='store_true', help='só refaz os gráficos a partir dos CSVs')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf', 'classificacao_vertimento')
    os.makedirs(saida, exist_ok=True)
    if a.so_graficos:
        graficos(saida, a.ano)
        return
    tol, frac, lim_exc = a.tolerancia, a.carregamento / 100, a.limite_excesso
    with open(os.path.join(saida, 'classificacao_parametros.txt'), 'w', encoding='utf-8') as f:
        f.write(f'limite_excesso {lim_exc:g}\ntolerancia {tol:g}\ncarregamento {a.carregamento:g}\n')

    print('Abrindo as saídas do SDDP (cmgbus, demxba, vergnd, envetu)...')
    cmg = abrir(a.caso, 'cmgbus')
    dem = abrir(a.caso, 'demxba')
    fontes_todas = {'ren': abrir(a.caso, 'vergnd'), 'hid': abrir(a.caso, 'envetu', obrigatorio=False)}
    fontes = {k: v for k, v in fontes_todas.items() if v is not None}
    for h in [dem] + list(fontes.values()):
        if h['horas'] != cmg['horas']:
            sys.exit(f'ERRO: {h["nome"]} tem horas diferentes do cmgbus (rodadas diferentes?)')
    estagios = [e for e in range(cmg['n_estagios']) if mes_ano(cmg, e)[1] == a.ano]
    if not estagios:
        sys.exit(f'ERRO: a rodada não tem estágios de {a.ano}')
    n_cen = cmg['n_cen']
    fator_d = 1000.0 if dem['unidade'].upper().startswith('GWH') else 1.0
    col_d = {n: i for i, n in enumerate(dem['nomes'])}

    M = mapear_usinas(a, fontes_todas, cmg)
    ca_cols = M['ca_cols']
    dcols = np.array([col_d.get(cmg['nomes'][j], -1) for j in ca_cols])
    if (dcols < 0).any():
        print(f'  AVISO: {(dcols < 0).sum()} barras do cmgbus sem carga no demxba (carga zero)')
    # estado e subsistema de cada usina
    nome_sigla, ordem_sub = ids_subsistemas(a.caso)
    sub_barra = {b['nome']: (nome_sigla.get(b['subsistema'].upper(), b['subsistema'][:2].upper())
                             if b.get('subsistema') else '??') for b in M['barras']}
    ufs = list(ORDEM_UF)
    subs_vistos = set()
    for f_ in fontes:
        subs_vistos |= {sub_barra.get(nb, '??') for nb in M['nome_barra'][f_]}
    subs = [s for s in ordem_sub if s in subs_vistos] + sorted(subs_vistos - set(ordem_sub) - {'??'})
    iu, isb = {u: i for i, u in enumerate(ufs)}, {s: i for i, s in enumerate(subs)}
    grupos = ['SIN'] + subs + ufs
    nG = len(grupos)
    PL = {}
    for f_ in fontes:
        us = M['usinas'][f_]
        npl = len(us)
        u_idx = np.array([iu.get(x[2], -1) for x in us])
        s_idx = np.array([isb.get(sub_barra.get(nb, '??'), -1) for nb in M['nome_barra'][f_]])
        IG = np.zeros((npl, nG))                                  # usina -> grupos (SIN, sub, UF)
        IG[:, 0] = 1
        for k in range(npl):
            if s_idx[k] >= 0:
                IG[k, 1 + s_idx[k]] = 1
            if u_idx[k] >= 0:
                IG[k, 1 + len(subs) + u_idx[k]] = 1
        PL[f_] = dict(col=np.array([x[1] for x in us]), u=u_idx, IG=IG,
                      cols=M['cols_fonte'].get(f_, np.arange(npl)), nomes=[x[0] for x in us],
                      uf=[x[2] for x in us], sub=[sub_barra.get(nb, '??') for nb in M['nome_barra'][f_]],
                      tec=[x[3] for x in us])
    print('Lendo as somas de circuitos do deck e as saídas sumcir/cmgsuc...')
    SC = preparar_somas(a, ufs, subs)
    # v16_3_1: elementos de conexão (mesma regra da etapa 20)
    print('Lendo a rede (dcirc, dtrans, elos CC) e os fluxos para separar o gargalo de CONEXÃO...')
    from gargalo_cmo import Carga
    from gargalo_linhas import circuitos_do_ano
    from rede_conexao import Topologia, ConexaoNoLimite, carga_media_por_barra
    circ = circuitos_do_ano(a.caso, a.ano)
    T = Topologia(a.caso, a.ano, circ, M['barras'], carga_media_por_barra(Carga(a.caso, cmg, avisar=False), cmg,
                                                                         estagios[0]), a.carga_conexao)
    CX = ConexaoNoLimite(a.caso, a.ano, cmg, T, circ, abrir, bloco, tol, frac)
    for f_ in fontes:
        PL[f_]['nos'] = np.array([T.no_barra(nb) if nb else -1 for nb in M['nome_barra'][f_]], int)
    print(f'  {CX.n} elementos de conexão monitorados com limite (radiais, só geração do lado de fora)'
          + ('' if T.tem_carga else '; sem demxba: conexão = lado de fora com até 5 barras'))
    # v16_3_2: usina presa pela soma = a soma baixou o CMO da barra dela (pedaço = cmgsuc x efeito da soma na
    # barra, pela rede do deck) mais que a tolerância; usina fora da rede ou sem cmgsuc: regra por estado
    ES = None
    if SC and SC['suc'] is not None:
        ES = EfeitoSomas(a.caso, a.ano, SC['somas'], ler_membros(a.caso), M['barras'], cmg['nomes'])
        fator_suc = 1000.0 if SC['suc']['unidade'].lower().startswith('k') else 1.0
        for f_ in fontes:
            PL[f_]['no_ef'] = ES.nos(M['nome_barra'][f_])
            PL[f_]['sem_no'] = PL[f_]['no_ef'] < 0
            if PL[f_]['sem_no'].any():
                print(f'  {f_}: {int(PL[f_]["sem_no"].sum())} usinas sem barra na rede: lado preso das somas por estado')
    elif SC:
        print('  AVISO: sem cmgsuc: lado preso das somas por estado (regra da v16_3_1)')
    # v16_3_2: gargalo (fora a conexão) dividido entre REDE e SOMA pela mesma escolha da etapa 20: a usina com o
    # preço da barra abaixo do SIN vai para a soma se o pedaço da soma no CMO da barra dela é maior que o custo do
    # circuito no limite que a prende (escolha_elemento.py)
    if ES is not None:
        fl_c = {'linha': abrir(a.caso, 'acline_flow', obrigatorio=False),
                'trafo': abrir(a.caso, 'transformer_flow', obrigatorio=False)}
        col_cmg = {n: i for i, n in enumerate(cmg['nomes'])}
        nome_cod = {int(b['codigo']): b['nome'] for b in M['barras']}
        uf_cod = {int(b['codigo']): b['uf'] for b in M['barras']}
        sub_cod = {int(b['codigo']): sub_barra.get(b['nome'], '??') for b in M['barras']}
        _, CI = montar_circuitos(fl_c, circ, T, col_cmg, nome_cod, uf_cod, sub_cod, isb, None)
        ILH = Ilhas(T, T.colunas_cmg(cmg), tol)
        for f_ in fontes:
            PL[f_]['s'] = np.array([isb.get(sb, -1) for sb in PL[f_]['sub']])
    modo = modo_referencia(a.caso)
    if modo == 'mediana':                      # etapa 14 sempre usa a carga (demxba); só muda a exclusão
        modo = 'demanda'
    banda = banda_referencia(a.caso)
    print(f'Ano {a.ano}: {len(estagios)} meses, {n_cen} cenários; referência do SIN = {TEXTO_REF[modo]["defsin"]}; '
          f'tolerância {tol:g} $/MWh')

    # --- acumuladores --------------------------------------------------------------------------
    # classes: 0 total, 1 rede, 2 rede com soma no limite, 3 soma, 4 excesso
    NC = 8                     # 5 = excesso no sistema, 6 = restrição operativa (partes do 4 = excesso), 7 = conexão
    tot = {f_: np.zeros((nG, NC)) for f_ in fontes}                  # MWh
    men = {f_: np.zeros((nG, NC, 12)) for f_ in fontes}
    hor = {f_: np.zeros((nG, NC, 24)) for f_ in fontes}
    usi = {f_: np.zeros((len(PL[f_]['nomes']), NC)) for f_ in fontes}
    n_hd = np.zeros(24)
    # v16_3_1: mês x hora do dia (mapas e balanços por mês e às 13h e 19h)
    mh = {f_: np.zeros((nG, NC, 12, 24)) for f_ in fontes}                # MW somados por grupo, classe, mês, hora
    n_mh = np.zeros((12, 24))                                            # horas x cenários somadas
    PER = periodos_do_caso(os.path.dirname(os.path.abspath(saida)), a.horas)
    print('  horas escolhidas para os resultados por hora: ' + '; '.join(p_['desc'] for p_ in PER))
    usi_m = {f_: np.zeros((12, 1 + len(PER), len(PL[f_]['nomes']), NC)) for f_ in fontes}  # mês, (mês | períodos)
    tecs_ren = sorted({t for t in PL['ren']['tec']}) if 'ren' in PL else []
    if tecs_ren:
        it_ = np.array([tecs_ren.index(t) for t in PL['ren']['tec']])
        IT = np.zeros((len(it_), len(tecs_ren)))
        IT[np.arange(len(it_)), it_] = 1
        IUT = np.einsum('pu,pt->put', _ind_uf(PL['ren'], len(ufs)), IT).reshape(len(it_), -1)   # usina -> (UF, tec)
    tec_mh = np.zeros((len(ufs) + 1, max(len(tecs_ren), 1), 12, 24))     # UFs + SIN, tecnologia, mês, hora
    # geração renovável por tecnologia (SIN), para o gráfico "geração e vertimento mês a mês" em cada hora
    ger = abrir(a.caso, 'gergnd', obrigatorio=False)
    if ger is not None and (ger['horas'] != cmg['horas'] or ger['nomes'] != fontes_todas['ren']['nomes']):
        print('  AVISO: gergnd diferente do vergnd (rodadas diferentes?): sem a geração por tecnologia e hora')
        ger = None
    ger_mh = np.zeros((max(len(tecs_ren), 1), 12, 24))
    ref_exc = {f_: np.zeros(24) for f_ in fontes}                   # soma de ref x MW excesso (SIN)
    S = SC['S'] if SC else 0
    lim_h = np.zeros((S, 2))                                        # horas no limite (sup, inf)
    n_horas = 0
    vs_soma = {f_: np.zeros(S) for f_ in fontes}                    # vertimento só pela soma, coincidente
    vr_soma = {f_: np.zeros(S) for f_ in fontes}                    # gargalo de rede coincidente com a soma
    vg_soma = {f_: np.zeros(S) for f_ in fontes}                    # v16_3_2: gargalo das usinas presas pela soma
    uf_soma = np.zeros((S, len(ufs)))                               # v16_3_2: vertimento por soma e estado
    t0 = time.time()
    for e in estagios:
        m = mes_ano(cmg, e)[0]
        for c in range(n_cen):
            P = bloco(cmg, e, c)
            nh = P.shape[0]
            Pca = P[:, ca_cols]
            D = np.clip(bloco(dem, e, c)[:, np.clip(dcols, 0, None)] * fator_d, 0, None)
            D[:, dcols < 0] = 0
            ref = cmo_referencia(Pca, D, np.arange(Pca.shape[1]), modo, banda)
            hd = np.arange(nh) % 24
            Hd = np.zeros((24, nh))
            Hd[hd, np.arange(nh)] = 1
            n_hd += Hd.sum(axis=1)
            n_mh[m - 1] += Hd.sum(axis=1)
            if ger is not None and tecs_ren:                     # geração (mesmo com vertimento zero na hora)
                ger_mh[:, m - 1, :] += (Hd @ ((bloco(ger, e, c)[:, PL['ren']['cols']] * 1000.0) @ IT)).T
            if SC:
                nsup, ninf = somas_no_limite(SC, e, c, m, frac)
                lim_h[:, 0] += nsup.sum(axis=0)
                lim_h[:, 1] += ninf.sum(axis=0)
                PRESO_U = ((nsup.astype(float) @ SC['OU'] + ninf.astype(float) @ SC['DU']) > 0)   # horas x UF
                if ES is not None:
                    Dsuc = bloco(SC['suc'], e, c)
                    NU = np.zeros((nh, S))
                    for j in np.nonzero(SC['cs'] >= 0)[0]:
                        NU[:, j] = Dsuc[:, SC['cs'][j]] * fator_suc
                    Wref = pesos_referencia(Pca, D, np.arange(Pca.shape[1]), modo, banda)
                    LIM = circuitos_no_limite(CI, bloco, e, c, P, nh, frac, tol)
                    ILH.hora = None
            else:
                PRESO_U = np.zeros((nh, len(ufs)), bool)
            n_horas += nh
            for f_, h in fontes.items():
                pl = PL[f_]
                V = bloco(h, e, c)[:, pl['cols']] * 1000.0
                if not V.any():
                    continue
                cc = pl['col']
                g1 = (P[:, np.clip(cc, 0, None)] < ref[:, None] - tol) & (cc >= 0)[None, :]
                cxm = CX.presas(e, c, P, f_, pl['nos'], cc) & g1 if CX.n else np.zeros_like(g1)
                g1r = g1 & ~cxm                                                       # gargalo de transmissão
                pres = np.zeros_like(g1)
                ok = pl['u'] >= 0
                pres[:, ok] = PRESO_U[:, pl['u'][ok]]
                soma_g = np.zeros_like(g1)
                if ES is not None:
                    MN, ARGs, PED = ES.pedacos(NU, Wref, ca_cols, pl['no_ef'])
                    gap = ref[:, None] - P[:, np.clip(cc, 0, None)]
                    PRS = presas_pela_soma(MN, PED, gap, tol) & (cc >= 0)[None, :]
                    pres = np.where(pl['sem_no'][None, :], pres, PRS)
                    alvo = g1r & (V > 0) & ~pl['sem_no'][None, :] & PRS
                    for hh in np.nonzero(alvo.any(axis=1))[0]:
                        q = np.nonzero(alvo[hh])[0]
                        bc, _ = melhor_circuito(LIM, hh, P[hh, cc[q]], pl['s'][q], g1[hh, q], pl['nos'][q], T, P,
                                                ILH, tol, True, len(q))
                        soma_g[hh, q] = -MN[hh, q] > bc
                rede = g1r & ~soma_g
                soma_c = (~g1 & pres) | (g1r & soma_g)
                baixo = (ref <= lim_exc)[:, None]                                                # CMO do SIN baixo
                resto = ~g1 & ~pres
                X = np.stack([V, V * rede, V * (rede & pres), V * soma_c, V * resto, V * (resto & baixo),
                              V * (resto & ~baixo), V * cxm])                                      # NC x nh x np
                usi[f_] += X.sum(axis=1).T
                XG = X @ pl['IG']                                                                 # NC x nh x nG
                tot[f_] += XG.sum(axis=1).T
                men[f_][:, :, m - 1] += XG.sum(axis=1).T
                hor[f_] += np.einsum('dh,khg->gkd', Hd, XG)
                mh[f_][:, :, m - 1, :] += np.einsum('dh,khg->gkd', Hd, XG)
                usi_m[f_][m - 1, 0] += X.sum(axis=1).T
                for j_, p_ in enumerate(PER):
                    usi_m[f_][m - 1, 1 + j_] += X[:, np.isin(hd, p_['idx']), :].sum(axis=1).T
                if f_ == 'ren' and tecs_ren:
                    Y = Hd @ (V @ IUT)                                                         # 24 x (UF*tec)
                    tec_mh[:len(ufs), :, m - 1, :] += Y.reshape(24, len(ufs), len(tecs_ren)).transpose(1, 2, 0)
                    tec_mh[len(ufs), :, m - 1, :] += (Hd @ (V @ IT)).T
                ref_exc[f_] += Hd @ (ref * XG[4, :, 0])
                if SC:
                    # por soma: vertimento (por estado) do lado preso de cada soma nas horas no limite
                    R_u = (V * ~g1) @ _ind_uf(pl, len(ufs))                                       # nh x UF
                    G_u = (V * g1r) @ _ind_uf(pl, len(ufs))
                    for j in range(S):
                        pj = (nsup[:, j:j + 1] * SC['OU'][j][None, :] + ninf[:, j:j + 1] * SC['DU'][j][None, :]) > 0
                        if ES is not None:
                            # v16_3_2: por usina (a soma baixou o CMO da barra dela), e por estado só fora da rede
                            pu = ((PED[j] <= -tol) & g1) if j in PED else np.zeros_like(g1)
                            pe = np.zeros_like(g1)
                            if pl['sem_no'].any():
                                pu = pu & ~pl['sem_no'][None, :]
                                pe = pj[:, np.clip(pl['u'], 0, None)] & (pl['u'] >= 0)[None, :] & pl['sem_no'][None, :]
                                pu = pu | pe
                            # vertimento classificado como soma e atribuído a esta soma (maior pedaço)
                            dono = soma_c & (ARGs == j) & ~pl['sem_no'][None, :]
                            if pl['sem_no'].any():
                                dono = dono | (soma_c & pe)
                            if dono.any():
                                vs_soma[f_][j] += (V * dono).sum()
                                uf_soma[j] += (V * dono).sum(axis=0) @ _ind_uf(pl, len(ufs))
                            if pu.any():
                                vr_soma[f_][j] += (V * rede * pu).sum()
                                vg_soma[f_][j] += (V * (g1 | soma_c) * pu).sum()
                        elif pj.any():
                            vs_soma[f_][j] += (R_u * pj).sum()
                            vr_soma[f_][j] += (G_u * pj).sum()
        print(f'  {MESES[m - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- CSVs -------------------------------------------------------------------------------------
    k_ = 1 / n_cen / 1000                                            # MWh -> GWh por ano (média dos cenários)
    tipo_g = ['SIN'] + ['subsistema'] * len(subs) + ['estado'] * len(ufs)
    cab_cls = ['total_GWh', 'gargalo_rede_GWh', 'gargalo_rede_com_soma_no_limite_GWh', 'gargalo_soma_circuitos_GWh',
               'excesso_GWh', 'excesso_sistema_GWh', 'restricao_operativa_GWh', 'gargalo_conexao_GWh']
    with open(os.path.join(saida, 'classificacao_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte'] + cab_cls + ['pct_gargalo_rede', 'pct_gargalo_soma', 'pct_excesso',
                                                          'pct_excesso_sistema', 'pct_restricao_operativa',
                                                          'pct_gargalo_conexao'])
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                x = tot[f_][g] * k_
                if x[0] <= 1e-6:
                    continue
                w.writerow([tipo_g[g], nome, f_] + [round(v, 3) for v in x] +
                           [round(100 * x[i] / x[0], 2) for i in (1, 3, 4, 5, 6, 7)])
    with open(os.path.join(saida, 'classificacao_mensal.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte', 'mes'] + cab_cls)
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                for mm in range(12):
                    x = men[f_][g, :, mm] * k_
                    if x[0] > 1e-6:
                        w.writerow([tipo_g[g], nome, f_, mm + 1] + [round(v, 3) for v in x])
    with open(os.path.join(saida, 'classificacao_perfil_horario.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte', 'hora', 'total_MW_medio', 'gargalo_rede_MW_medio',
                    'gargalo_rede_com_soma_no_limite_MW_medio', 'gargalo_soma_circuitos_MW_medio', 'excesso_MW_medio',
                    'excesso_sistema_MW_medio', 'restricao_operativa_MW_medio', 'gargalo_conexao_MW_medio',
                    'cmo_sin_ponderado_quando_excesso'])
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                if tot[f_][g, 0] <= 1e-6:
                    continue
                for hh in range(24):
                    x = hor[f_][g, :, hh] / max(n_hd[hh], 1)
                    cref = (ref_exc[f_][hh] / hor[f_][0, 4, hh]) if g == 0 and hor[f_][0, 4, hh] > 1e-6 else ''
                    w.writerow([tipo_g[g], nome, f_, hh + 1] + [round(v, 2) for v in x] +
                               [round(cref, 2) if cref != '' else ''])
    with open(os.path.join(saida, 'classificacao_usinas.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['usina', 'fonte', 'uf', 'subsistema', 'tecnologia'] + cab_cls)
        for f_ in fontes:
            pl = PL[f_]
            for i in np.argsort(-usi[f_][:, 0]):
                x = usi[f_][i] * k_
                if x[0] <= 1e-6:
                    break
                w.writerow([pl['nomes'][i], f_, pl['uf'][i], pl['sub'][i], pl['tec'][i]] + [round(v, 4) for v in x])
    # --- mês x hora (v16_3_1) -------------------------------------------------------------------
    n_mh_ok = np.where(n_mh > 0, n_mh, 1)
    with open(os.path.join(saida, 'classificacao_mes_hora.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte', 'mes', 'hora', 'total_MW_medio', 'gargalo_rede_MW_medio',
                    'gargalo_rede_com_soma_no_limite_MW_medio', 'gargalo_soma_circuitos_MW_medio', 'excesso_MW_medio',
                    'excesso_sistema_MW_medio', 'restricao_operativa_MW_medio', 'gargalo_conexao_MW_medio', 'dias'])
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                if tot[f_][g, 0] <= 1e-6:
                    continue
                for mm in range(12):
                    if n_mh[mm].sum() == 0:
                        continue
                    for hh in range(24):
                        x = mh[f_][g, :, mm, hh] / n_mh_ok[mm, hh]
                        w.writerow([tipo_g[g], nome, f_, mm + 1, hh + 1] + [round(v, 2) for v in x] +
                                   [round(n_mh[mm, hh] / n_cen, 2)])
    if tecs_ren:
        with open(os.path.join(saida, 'vertimento_tecnologia_mes_hora.csv'), 'w', encoding='utf-8-sig',
                  newline='') as f:
            w = csv.writer(f)
            w.writerow(['grupo', 'tecnologia', 'mes', 'hora', 'MW_medio', 'GWh_no_mes_nesta_hora'])
            for gi, nome in enumerate(list(ufs) + ['SIN']):
                for ti, t in enumerate(tecs_ren):
                    if tec_mh[gi, ti].sum() <= 1e-6:
                        continue
                    for mm in range(12):
                        if n_mh[mm].sum() == 0:
                            continue
                        for hh in range(24):
                            v = tec_mh[gi, ti, mm, hh]
                            w.writerow([nome, t, mm + 1, hh + 1, round(v / n_mh_ok[mm, hh], 2), round(v * k_, 4)])
    if tecs_ren and ger is not None:
        with open(os.path.join(saida, 'geracao_tecnologia_mes_hora.csv'), 'w', encoding='utf-8-sig',
                  newline='') as f:
            w = csv.writer(f)
            w.writerow(['grupo', 'tecnologia', 'mes', 'hora', 'MW_medio', 'GWh_no_mes_nesta_hora'])
            for ti, t in enumerate(tecs_ren):
                for mm in range(12):
                    if n_mh[mm].sum() == 0:
                        continue
                    for hh in range(24):
                        v = ger_mh[ti, mm, hh]
                        w.writerow(['SIN', t, mm + 1, hh + 1, round(v / n_mh_ok[mm, hh], 2), round(v * k_, 4)])
    with open(os.path.join(saida, 'classificacao_usinas_mes.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['usina', 'fonte', 'uf', 'subsistema', 'tecnologia', 'mes', 'periodo', 'unidade'] + cab_cls)
        for f_ in fontes:
            pl = PL[f_]
            for i in np.nonzero(usi[f_][:, 0] > 0)[0]:
                for mm in list(range(12)) + ['ano']:
                    for j_, per in enumerate(['mes'] + [p_['rot'] for p_ in PER]):
                        if mm == 'ano':
                            if j_ == 0:
                                continue                                   # o ano inteiro: classificacao_usinas.csv
                            x = usi_m[f_][:, j_, i].sum(axis=0)
                            cont = n_mh[:, PER[j_ - 1]['idx']].sum()
                        else:
                            x = usi_m[f_][mm, j_, i]
                            cont = n_mh[mm, PER[j_ - 1]['idx']].sum() if j_ else 0
                        if x[0] <= 0:
                            continue
                        x = x * k_ if j_ == 0 else x / max(cont, 1)
                        w.writerow([pl['nomes'][i], f_, pl['uf'][i], pl['sub'][i], pl['tec'][i],
                                    mm if mm == 'ano' else mm + 1, per, 'GWh' if j_ == 0 else 'MW_medio'] +
                                   [round(v, 4) for v in x])
    with open(os.path.join(saida, 'somas_responsaveis.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['soma_codigo', 'soma', 'pct_horas_limite_superior', 'pct_horas_limite_inferior',
                    'estados_lado_preso_no_superior', 'estados_lado_preso_no_inferior',
                    'vertimento_so_pela_soma_GWh', 'gargalo_de_rede_coincidente_GWh'])
        if SC:
            for j, s in enumerate(SC['somas']):
                ld = SC['lados'].get(s['codigo'], {})
                if ES is not None:      # v16_3_2: principais estados com usinas presas por esta soma
                    lado_s, lado_i = _estados_principais(uf_soma[j], ufs), ''
                else:
                    lado_s, lado_i = ' '.join(ld.get('uf_origem', [])), ' '.join(ld.get('uf_destino', []))
                w.writerow([s['codigo'], s['nome'], round(100 * lim_h[j, 0] / n_horas, 2),
                            round(100 * lim_h[j, 1] / n_horas, 2), lado_s, lado_i,
                            round(sum(vs_soma[f_][j] for f_ in fontes) * k_, 3),
                            round(sum(vr_soma[f_][j] for f_ in fontes) * k_, 3)])
    if ES is not None and SC:
        atualizar_resumo_somas(a, saida, SC, {j: sum(vg_soma[f_][j] for f_ in fontes) * k_ for j in range(S)},
                               {j: _estados_principais(uf_soma[j], ufs) for j in range(S)}, n_cen)
        with open(os.path.join(saida, 'somas_responsaveis_estados.csv'), 'w', encoding='utf-8-sig', newline='') as f:
            w = csv.writer(f)
            w.writerow(['soma', 'uf', 'vertimento_gargalo_por_soma_GWh', 'pct_da_soma'])
            for j, s_ in enumerate(SC['somas']):
                t_ = uf_soma[j].sum()
                for u in np.argsort(-uf_soma[j]):
                    if uf_soma[j, u] > 0:
                        w.writerow([s_['nome'], ufs[u], round(uf_soma[j, u] * k_, 3), round(100 * uf_soma[j, u] / t_, 2)])
    print('CSVs: classificacao_resumo, classificacao_mensal, classificacao_perfil_horario, classificacao_usinas, '
          'somas_responsaveis, classificacao_mes_hora, vertimento_tecnologia_mes_hora, classificacao_usinas_mes')
    for f_ in fontes:
        x = tot[f_][0] * k_
        if x[0] > 0:
            print(f'  SIN, {FONTES[f_]}: {br(x[0])} GWh = gargalo de conexão {br(100 * x[7] / x[0], 1)}% + '
                  f'gargalo de rede {br(100 * x[1] / x[0], 1)}% + gargalo por soma de circuitos {br(100 * x[3] / x[0], 1)}% + excesso no sistema {br(100 * x[5] / x[0], 1)}% + '
                  f'restrição operativa {br(100 * x[6] / x[0], 1)}%')
    graficos(saida, a.ano)
    print(f'Fim em {time.time() - t0:.0f} s. Resultados em {saida}')


def _estados_principais(v, ufs, frac=0.95):
    """Estados, do maior para o menor, até somar 95% do vertimento por soma de circuitos atribuído à soma
    (a lista completa fica em somas_responsaveis_estados.csv)."""
    t = v.sum()
    if t <= 0:
        return ''
    out, acum = [], 0.0
    for u in np.argsort(-v):
        if acum >= frac * t:
            break
        out.append(ufs[u])
        acum += v[u]
    return ' '.join(out)


def atualizar_resumo_somas(a, saida, SC, vg, estados, n_cen):
    """v16_3_2: a etapa 12 (somas_circuitos) calcula o "vertimento por gargalo do lado preso" pelos estados das
    pontas dos circuitos. Aqui ele é refeito por usina, com a regra nova (a soma baixou o CMO da barra da usina),
    e o resumo_somas.csv/png da etapa 12 é regravado."""
    from somas_circuitos import figura_resumo
    pasta = os.path.join(os.path.dirname(os.path.abspath(saida)), 'somas_circuitos')
    arq = os.path.join(pasta, 'resumo_somas.csv')
    if not os.path.exists(arq):
        print('  AVISO: sem somas_circuitos\\resumo_somas.csv (etapa 12): resumo das somas não atualizado')
        return
    with open(arq, encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f)
        cab, rows = rd.fieldnames, list(rd)
    j_nome = {s['nome']: j for j, s in enumerate(SC['somas'])}
    for r in rows:
        j = j_nome.get(r['soma'])
        if j is not None and 'vert_gargalo_lado_preso_no_limite_GWh' in r:
            r['vert_gargalo_lado_preso_no_limite_GWh'] = round(vg[j], 3)
            r['lado_origem_uf'] = estados[j]
            r['lado_destino_uf'] = ''
            r['criterio_lados'] = 'v16_3_2: usinas cuja barra teve o CMO baixado pela soma (efeito no CMO)'
    with open(arq, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cab)
        w.writeheader()
        w.writerows(rows)
    num = ('pct_horas_no_limite_superior', 'pct_horas_no_limite_inferior', 'pct_horas_fluxo_acima_do_limite',
           'vert_gargalo_lado_preso_no_limite_GWh')
    res = []
    for r in rows:
        d = dict(r)
        for k in num:
            d[k] = float(r.get(k) or 0)
        res.append(d)
    somas = [dict(nome=r['soma']) for r in rows]
    figura_resumo(a, somas, res, 'vert_gargalo_lado_preso_no_limite_GWh' in cab, n_cen, pasta)
    print('  somas_circuitos\\resumo_somas.csv/png atualizados com a regra da v16_3_2')


def _ind_uf(pl, nU):
    """matriz usina -> estado (cache no próprio dict)."""
    if 'IU' not in pl:
        M = np.zeros((len(pl['u']), nU))
        ok = pl['u'] >= 0
        M[np.nonzero(ok)[0], pl['u'][ok]] = 1
        pl['IU'] = M
    return pl['IU']


# ----------------------------------------------------------------------------
# Gráficos (a partir dos CSVs)
# ----------------------------------------------------------------------------
def _ler(saida, nome):
    arq = os.path.join(saida, nome)
    if not os.path.exists(arq):
        return []
    with open(arq, encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def graficos(saida, ano):
    res = _ler(saida, 'classificacao_resumo.csv')
    if not res:
        sys.exit(f'ERRO: não achei classificacao_resumo.csv em {saida}')
    hor = _ler(saida, 'classificacao_perfil_horario.csv')
    men = _ler(saida, 'classificacao_mensal.csv')
    funil(res, saida, ano)
    for tipo, suf in (('estado', 'estados'), ('subsistema', 'subsistemas')):
        ranking(res, tipo, suf, saida, ano)
    grupos = [(r['tipo'], r['grupo']) for r in res]
    vistos = []
    for t, g in grupos:
        if (t, g) not in vistos:
            vistos.append((t, g))
    for t, g in vistos:
        pasta = saida if t == 'SIN' else os.path.join(saida, 'por_estado' if t == 'estado' else 'por_subsistema')
        os.makedirs(pasta, exist_ok=True)
        figura_grupo(t, g, res, hor, men, pasta, ano)
    somas = _ler(saida, 'somas_responsaveis.csv')
    if somas:
        figura_somas(somas, saida, ano)
    print('Gráficos: funil_SIN.png, classificacao_estados.png, classificacao_subsistemas.png, classificacao_SIN.png, '
          'por_estado\\, por_subsistema\\, somas_responsaveis.png')


def _v(r, k):
    """valor da coluna k; CSV de versão anterior (sem a 3ª etapa): todo o excesso conta como excesso no sistema."""
    if k in r and r[k] != '':
        return _n(r[k])
    if k.startswith('excesso_sistema'):
        return _n(r.get(k.replace('excesso_sistema', 'excesso'), 0))
    return 0.0


def _soma_fontes(rs, t, g, chaves):
    return {k: sum(_v(r, k) for r in rs if r['tipo'] == t and r['grupo'] == g) for k in chaves}


def _limite(saida):
    arq = os.path.join(saida, 'classificacao_parametros.txt')
    if os.path.exists(arq):
        for ln in open(arq, encoding='utf-8'):
            p_ = ln.split()
            if len(p_) == 2 and p_[0] == 'limite_excesso':
                return float(p_[1])
    return 20.0


def funil(res, saida, ano):
    """Vertimento total -> 1ª etapa (CMO ponderado) -> 2ª (somas de circuitos) -> 3ª (CMO do SIN), por fonte."""
    lim = _limite(saida)
    fs = [f_ for f_ in FONTES if any(r['tipo'] == 'SIN' and r['fonte'] == f_ for r in res)]
    paineis = [(f_, FONTES[f_]) for f_ in fs] + ([('todas', 'renovável + hidrelétrico')] if len(fs) > 1 else [])
    fig, axs = plt.subplots(len(paineis), 1, figsize=(15, 4.3 * len(paineis) + 0.8), squeeze=False)
    for ax, (f_, rot) in zip(axs[:, 0], paineis):
        rs = [r for r in res if r['tipo'] == 'SIN' and (f_ == 'todas' or r['fonte'] == f_)]
        t = sum(_v(r, 'total_GWh') for r in rs)
        gc = sum(_v(r, 'gargalo_conexao_GWh') for r in rs)
        g1 = sum(_v(r, 'gargalo_rede_GWh') for r in rs)
        g2 = sum(_v(r, 'gargalo_soma_circuitos_GWh') for r in rs)
        ex = sum(_v(r, 'excesso_sistema_GWh') for r in rs)
        op = sum(_v(r, 'restricao_operativa_GWh') for r in rs)
        if t <= 0:
            ax.axis('off')
            continue
        linhas = [('vertimento total', [(t, '#eb6834', 'vertimento total')]),
                  ('1ª etapa: CMO da barra x CMO do SIN\nponderado pela demanda (sem áreas isoladas)',
                   [(gc, COR['conexao'], 'gargalo de conexão'), (g1, COR['rede'], 'gargalo de rede'),
                    (t - g1 - gc, '#e5e4df', 'sem gargalo pelo CMO')]),
                  ('2ª etapa: somas de circuitos no limite\n(para o que não é gargalo pelo CMO)',
                   [(gc, COR['conexao'], 'gargalo de conexão'), (g1, COR['rede'], 'gargalo de rede'),
                    (g2, COR['soma'], 'gargalo por soma de circuitos'), (ex + op, '#e5e4df', 'sem gargalo')]),
                  (f'3ª etapa: CMO do SIN no momento\n(até {lim:g} $/MWh = sobra energia)',
                   [(gc, COR['conexao'], 'gargalo de conexão'), (g1, COR['rede'], 'gargalo de rede'),
                    (g2, COR['soma'], 'gargalo por soma de circuitos'),
                    (ex, COR['exc'], 'excesso no sistema'), (op, COR['oper'], 'restrição operativa')])]
        for i, (nome, partes) in enumerate(linhas):
            y = len(linhas) - 1 - i
            esq = 0
            acima = 0
            for v, cor, rot_p in partes:
                ax.barh(y, v, left=esq, color=cor, height=0.62, edgecolor=FUNDO, linewidth=1)
                txt = f'{rot_p}\n{br(v)} GWh ({br(100 * v / t, 1)}%)'
                if v / t >= 0.16:
                    claro = cor in ('#e5e4df', '#c3c2b7', '#eda100')
                    ax.text(esq + v / 2, y, txt, ha='center', va='center',
                            fontsize=8.5, color=TEXTO if claro else 'white', fontweight='bold')
                elif v > 0:                       # parte pequena: rótulo acima da barra, na cor da classe
                    ax.text(esq + v / 2, y + 0.34 + 0.22 * acima, txt.replace('\n', ': '), ha='center', va='bottom',
                            fontsize=8, color=cor if cor not in ('#e5e4df', '#c3c2b7') else TEXTO2, fontweight='bold')
                    acima += 1
                esq += v
        ax.set_yticks(range(len(linhas)), [n for n, _ in linhas][::-1], fontsize=9)
        ax.set_xlim(0, t * 1.01)
        ax.set_ylim(-0.5, len(linhas) - 0.1)
        ax.set_xlabel('GWh no ano (média dos cenários)')
        ax.set_title(f'Vertimento {rot}: {br(t)} GWh', loc='left', fontsize=10.5, fontweight='bold')
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'SIN, {ano}: classificação do vertimento em três etapas', x=0.01, ha='left', fontsize=13,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(os.path.join(saida, 'funil_SIN.png'), dpi=125)
    plt.close(fig)


def ranking(res, tipo, suf, saida, ano):
    nomes = []
    for r in res:
        if r['tipo'] == tipo and r['grupo'] not in nomes:
            nomes.append(r['grupo'])
    dados = {g: _soma_fontes(res, tipo, g, ['total_GWh'] + [f'{k}_GWh' for k in CHAVES]) for g in nomes}
    nomes = [g for g in nomes if dados[g]['total_GWh'] >= 0.5]
    if not nomes:
        return
    nomes.sort(key=lambda g: dados[g]['total_GWh'])
    y = np.arange(len(nomes))
    fig, axs = plt.subplots(1, 2, figsize=(16, 0.42 * len(nomes) + 2.4), gridspec_kw=dict(width_ratios=[1.6, 1]))
    for ax, pct in zip(axs, (False, True)):
        esq = np.zeros(len(nomes))
        for (k, rot, cor), chave in zip(CLASSES, CHAVES):
            v = np.array([dados[g][f'{chave}_GWh'] for g in nomes])
            if pct:
                v = 100 * v / np.array([max(dados[g]['total_GWh'], 1e-9) for g in nomes])
            ax.barh(y, v, left=esq, color=cor, height=0.72, edgecolor=FUNDO, linewidth=0.8, label=rot)
            for i in range(len(nomes)):
                ref = 100 if pct else max(dados[g]['total_GWh'] for g in nomes)
                if v[i] > 0.07 * ref:
                    ax.text(esq[i] + v[i] / 2, i, br(v[i], 0) + ('%' if pct else ''), ha='center', va='center',
                            fontsize=7.5, color='white' if k in ESCURAS else TEXTO)
            esq += v
        ax.set_yticks(y, nomes)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        if pct:
            ax.set_xlim(0, 100)
            ax.set_title('% de cada classe', loc='left', fontsize=10)
        else:
            for i, g in enumerate(nomes):
                ax.text(dados[g]['total_GWh'], i, f'  {br(dados[g]["total_GWh"])}', va='center', fontsize=8,
                        color=TEXTO2)
            ax.set_title('Vertimento no ano (GWh, média dos cenários; renovável + hidrelétrico turbinável)',
                         loc='left', fontsize=10)
            ax.legend(loc='lower right', fontsize=8.5, frameon=False)
    fig.suptitle(f'Classificação do vertimento por {tipo}, {ano}: 1ª etapa CMO ponderado pela demanda sem áreas isoladas, '
                 '2ª etapa somas de circuitos, 3ª etapa CMO do SIN no momento', x=0.01, ha='left', fontsize=12.5,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(saida, f'classificacao_{suf}.png'), dpi=125)
    plt.close(fig)


def figura_grupo(t, g, res, hor, men, pasta, ano):
    horas = np.arange(1, 25)
    H = {k: np.zeros(24) for k in CHAVES}
    for r in hor:
        if r['tipo'] == t and r['grupo'] == g:
            for k in CHAVES:
                H[k][int(r['hora']) - 1] += _v(r, f'{k}_MW_medio')
    Mm = {k: np.zeros(12) for k in CHAVES}
    for r in men:
        if r['tipo'] == t and r['grupo'] == g:
            for k in CHAVES:
                Mm[k][int(r['mes']) - 1] += _v(r, f'{k}_GWh')
    tot = sum(H[k].sum() for k in CHAVES)
    if tot <= 0:
        return
    tt = _soma_fontes(res, t, g, ['total_GWh'] + [f'{k}_GWh' for k in CHAVES])
    fig, axs = plt.subplots(2, 1, figsize=(15, 9.5), gridspec_kw=dict(height_ratios=[1.25, 1]))
    for ax, X, xs, rot_x, un in ((axs[0], H, horas, 'Hora do dia (1 = 00h-01h)', 'MW médio'),
                                  (axs[1], Mm, np.arange(1, 13), 'Mês', 'GWh no mês')):
        base = np.zeros(len(xs))
        topo = max(sum(X[k] for k in CHAVES).max(), 1e-9)
        for (k, rot, cor), ch in zip(CLASSES, CHAVES):
            ax.bar(xs, X[ch], bottom=base, color=cor, width=0.8, label=rot, edgecolor=FUNDO, linewidth=0.5,
                   hatch='//' if k in ESCURAS else None)
            for i in range(len(xs)):
                if X[ch][i] > 0.09 * topo:
                    ax.text(xs[i], base[i] + X[ch][i] / 2, br(X[ch][i]), ha='center', va='center', fontsize=7,
                            color='white' if k in ESCURAS else TEXTO, fontweight='bold',
                            bbox=dict(boxstyle='round,pad=0.15', fc=cor, ec='none', alpha=0.85))
            base += X[ch]
        for i in range(len(xs)):
            if base[i] > 0:
                ax.text(xs[i], base[i], br(base[i]), ha='center', va='bottom', fontsize=7, color=TEXTO2)
        ax.set_xticks(xs, [str(x) for x in xs] if un == 'MW médio' else MESES[:len(xs)])
        ax.set_xlabel(rot_x)
        ax.set_ylabel(un)
        ax.grid(axis='y', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        ax.set_ylim(0, topo * 1.12)
    axs[0].set_title('Vertimento médio por hora do dia (MW), todas as horas do ano e todos os cenários; os números '
                     'são os MW de cada classe', loc='left', fontsize=10)
    axs[1].set_title('Vertimento mês a mês (GWh, média dos cenários)', loc='left', fontsize=10)
    axs[0].legend(loc='upper right', fontsize=8.5, frameon=False)
    titulo = 'SIN completo' if t == 'SIN' else (f'Subsistema {g}' if t == 'subsistema' else
                                                f'{g} ({REGIAO_DA_UF.get(g, "")})')
    pc = (lambda k: br(100 * tt[f'{k}_GWh'] / tt['total_GWh'], 1) if tt['total_GWh'] > 0 else '–')
    fig.suptitle(f'{titulo} — vertimento {ano}: {br(tt["total_GWh"])} GWh = conexão {pc("gargalo_conexao")}% + '
                 f'gargalo de rede {pc("gargalo_rede")}% + soma de circuitos {pc("gargalo_soma_circuitos")}% + excesso no sistema {pc("excesso_sistema")}% + '
                 f'restrição operativa {pc("restricao_operativa")}%', x=0.01, ha='left', fontsize=11.5,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(pasta, f'classificacao_{g}.png'), dpi=115)
    plt.close(fig)


def figura_somas(somas, saida, ano):
    rs = [r for r in somas if _n(r['vertimento_so_pela_soma_GWh']) > 0.01 or _n(r['gargalo_de_rede_coincidente_GWh'])
          > 0.01 or _n(r['pct_horas_limite_superior']) + _n(r['pct_horas_limite_inferior']) > 0]
    if not rs:
        return
    rs.sort(key=lambda r: _n(r['vertimento_so_pela_soma_GWh']) + 1e-3 * _n(r['gargalo_de_rede_coincidente_GWh']))
    y = np.arange(len(rs))
    nomes = [r['soma'] for r in rs]
    fig, axs = plt.subplots(1, 2, figsize=(16, 0.42 * len(rs) + 2.6), gridspec_kw=dict(width_ratios=[1.5, 1]))
    ax = axs[0]
    v2 = np.array([_n(r['vertimento_so_pela_soma_GWh']) for r in rs])
    v1 = np.array([_n(r['gargalo_de_rede_coincidente_GWh']) for r in rs])
    ax.barh(y + 0.2, v2, height=0.38, color=COR['soma'], label='só pela soma de circuitos (o CMO não separou)')
    ax.barh(y - 0.2, v1, height=0.38, color=COR['rede'], label='gargalo de rede (CMO) na mesma hora')
    for i in range(len(rs)):
        ax.text(v2[i], i + 0.2, f' {br(v2[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
        ax.text(v1[i], i - 0.2, f' {br(v1[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [f'{n}  ({r["estados_lado_preso_no_superior"] or "-"})' for n, r in zip(nomes, rs)], fontsize=8)
    ax.set_xlabel('GWh no ano (média dos cenários), estados do lado preso nas horas em que a soma está no limite')
    ax.set_title('Vertimento dos estados do lado preso com a soma no limite (coincidência)', loc='left', fontsize=10)
    ax.legend(loc='lower right', fontsize=8, frameon=False)
    ax = axs[1]
    s1 = np.array([_n(r['pct_horas_limite_superior']) for r in rs])
    s2 = np.array([_n(r['pct_horas_limite_inferior']) for r in rs])
    ax.barh(y, s1, color='#2a78d6', height=0.7, label='no limite superior')
    ax.barh(y, s2, left=s1, color='#9fc3ee', height=0.7, label='no limite inferior')
    for i in range(len(rs)):
        ax.text(s1[i] + s2[i], i, f' {br(s1[i] + s2[i], 1)}%', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, nomes, fontsize=8)
    ax.set_xlabel('% das horas do ano (todos os cenários)')
    ax.set_title('Quanto tempo a soma fica no limite', loc='left', fontsize=10)
    ax.legend(loc='lower right', fontsize=8, frameon=False)
    for ax in axs:
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'Somas de circuitos e vertimento, {ano}', x=0.01, ha='left', fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(saida, 'somas_responsaveis.png'), dpi=125)
    plt.close(fig)


if __name__ == '__main__':
    main()
