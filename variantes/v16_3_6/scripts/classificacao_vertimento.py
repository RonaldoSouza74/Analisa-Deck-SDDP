"""Classificação do vertimento em três etapas: CMO ponderado pela demanda, somas de circuitos e CMO do SIN.

Para cada usina que verteu (renovável com GD, vergnd; e vertimento turbinável das hidrelétricas,
envetu), em cada hora e cenário do ano:

  1ª ETAPA - CMO (rede elétrica)
     referência do SIN = CMO ponderado pela demanda das barras:
         soma(CMO da barra x carga da barra) / soma(carga), barras CA com carga (demxba)
         v16_3: sem as áreas isoladas (barras com CMO a mais de 10 $/MWh da mediana das barras na
         hora saem da média; mesma referência e banda da etapa 6, em gargalo_cmo\\referencia_cmo.txt)
     CMO da barra da usina mais de 3 $/MWh (--tolerancia) abaixo da referência -> restrição elétrica, dividida em:
         RESTRIÇÃO ELÉTRICA POR CONEXÃO (v16_3_1): a usina está presa pela própria conexão: um trafo ou linha RADIAL
             cujo lado de fora só tem geração (coletor/elevador, carga média até --carga-conexao MW) está
             no limite naquela hora, separando preços, e a usina está do lado de fora com o preço dele.
             Mesma regra da razão "capacidade de conexão" da etapa 20 (rede_conexao.py);
         RESTRIÇÃO ELÉTRICA POR REDE (de transmissão): o resto (a energia está presa atrás de linhas no limite)
     senão -> segue para a 2ª etapa (pelo CMO não há restrição elétrica)

  2ª ETAPA - SOMAS DE CIRCUITOS (restrições de intercâmbio do deck: EXPN, NNSE->SE, RECNE...)
     se nessa hora alguma soma de circuitos está NO LIMITE e o estado da usina está do LADO
     PRESO dessa soma -> RESTRIÇÃO ELÉTRICA POR SOMA DE CIRCUITOS
     senão -> segue para a 3ª etapa

  3ª ETAPA - CMO DO SIN NO MOMENTO (o que não é restrição elétrica por rede nem por soma de circuitos)
     CMO do SIN (ponderado pela demanda) até 20 $/MWh (--limite-excesso, perto do custo de corte das
     renováveis no deck) -> RESTRIÇÃO ENERGÉTICA (sobra energia de verdade)
     CMO do SIN acima disso -> RESTRIÇÃO OPERATIVA: não sobra energia, mas a usina verte obrigada por
     uma regra que não aparece no CMO (defluência mínima, hidrograma, restrição de geração, rampa...)

  Soma no limite (igual à etapa 12): cmgsuc diferente de zero (custo marginal da restrição); se o
  cmgsuc não estiver na pasta, fluxo (sumcir) >= 99% do limite (--carregamento). Lado preso: com a
  soma no limite superior, os estados do lado de ORIGEM da soma; no inferior, os do lado de DESTINO
  (lados pelas pontas dos circuitos da soma, como na etapa 12). É uma aproximação por estado: todas
  as usinas do estado do lado preso contam como atrás da soma.

  Até a v16_3 a restrição elétrica por conexão estava dentro da restrição elétrica por rede; agora gargalo_rede_GWh é só a de
  transmissão e gargalo_conexao_GWh é a parte da conexão (a soma dos dois = a restrição elétrica por rede antiga).

  A restrição elétrica por rede também é contada "com soma de circuitos no limite" quando, além do CMO, alguma
  soma estava no limite com o estado do lado preso (confirmação pelas duas etapas).

Saídas (em <caso>\\resultados_uf_v16_3_6\\classificacao_vertimento):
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
  As horas escolhidas vêm do rodar_tudo.bat (resultados_uf_v16_3_6\\horas_analise.txt) ou de --horas; padrão 13 e 19.
  somas_responsaveis.csv         cada soma: horas no limite, lado preso e o vertimento coincidente
  funil_SIN.png                  vertimento total -> 1ª etapa (CMO) -> 2ª etapa (somas) -> restrição energética
  classificacao_estados.png, classificacao_subsistemas.png   GWh de cada classe por estado/subsistema
  classificacao_SIN.png, por_estado\\classificacao_<UF>.png, por_subsistema\\classificacao_<ID>.png
                                 por hora do dia (MW médio) e mês a mês (GWh), com os valores
  somas_responsaveis.png         vertimento que só aparece como restrição elétrica por soma de circuitos, por soma

Uso:
  python classificacao_vertimento.py "<pasta do caso>" [--ano 2030] [--tolerancia 3] [--carregamento 99]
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
from _base import TOL_GARGALO, pasta_base, periodos_do_caso, OCULTAR_CONEXAO_REN, ocultar_conexao                                  # noqa: E402
from agrega_saidas_uf import mes_ano, ids_subsistemas                            # noqa: E402
from gargalo_cmo import (abrir, bloco, mapear_usinas, modo_referencia, banda_referencia,  # noqa: E402
                         cmo_referencia, TEXTO_REF)
from somas_circuitos import (ler_somas, ler_membros, mapa_blocos, limites_deck, ler_limites_tempo,  # noqa: E402
                             limites_sddp, cadastro, descrever_membros, achar_coluna)
from graficos_uf import ORDEM_UF, REGIAO_DA_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np  # noqa: E402

CLASSES = [('conexao', 'restrição elétrica por conexão (trafo/linha radial só de geração)', '#1baf7a'),
           ('rede', 'restrição elétrica por rede (CMO)', '#e34948'),
           ('soma', 'restrição elétrica por soma de circuitos', '#6250d6'),
           ('dupla', 'restrição elétrica dupla (soma + rede)', '#b0389a'),
           ('exc', 'restrição energética (CMO do SIN baixo)', '#c3c2b7'),
           ('oper', 'restrição operativa (CMO do SIN alto)', '#eda100')]
CHAVES = ('gargalo_conexao', 'gargalo_rede', 'gargalo_soma_circuitos', 'gargalo_dupla', 'excesso_sistema',
          'restricao_operativa')
COR = {k: c for k, _, c in CLASSES}
ESCURAS = ('conexao', 'rede', 'soma', 'dupla')                 # classes com texto branco por cima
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
    p = argparse.ArgumentParser(description='Vertimento: restrição elétrica por rede (CMO) x soma de circuitos x restrição energética.')
    p.add_argument('caso')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--tolerancia', type=float, default=TOL_GARGALO)
    p.add_argument('--carregamento', type=float, default=99.0)
    p.add_argument('--limite-excesso', type=float, default=20.0,
                   help='3ª etapa: CMO do SIN ($/MWh) até o qual o que sobra é RESTRIÇÃO ENERGÉTICA; acima, '
                        'RESTRIÇÃO OPERATIVA (padrão 20)')
    p.add_argument('--horas', help='horas para os resultados por hora, ex.: "19", "18-22" ou "13 18-22" (padrão: as '
                                   'escolhidas no rodar_tudo, gravadas em resultados_uf_v16_3_6\\horas_analise.txt; sem elas, 13 19)')
    p.add_argument('--carga-conexao', type=float, default=1.0,
                   help='elemento radial é de CONEXÃO se a carga média do lado de fora da rede é até este valor (MW)')
    p.add_argument('--tabelas', default=pasta_base())
    p.add_argument('--saida')
    p.add_argument('--so-graficos', action='store_true', help='só refaz os gráficos a partir dos CSVs')
    a = p.parse_args()
    saida = a.saida or os.path.join(a.caso, 'resultados_uf_v16_3_6', 'classificacao_vertimento')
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
    # v16_3_3: classe e elemento de cada usina, hora e cenário no classificador comum às etapas 14, 20 e 23
    print('Preparando a rede e o classificador...')
    from classificador import Classificador
    CLF = Classificador(a.caso, a.ano, a.tabelas, tol, frac, lim_exc, a.carga_conexao)
    ini_f = {f_: i0 for f_, _, _, i0 in CLF.fontes}
    modo = modo_referencia(a.caso)
    if modo == 'mediana':                      # etapa 14 sempre usa a carga (demxba); só muda a exclusão
        modo = 'demanda'
    banda = banda_referencia(a.caso)
    print(f'Ano {a.ano}: {len(estagios)} meses, {n_cen} cenários; referência do SIN = {TEXTO_REF[modo]["defsin"]}; '
          f'tolerância {tol:g} $/MWh')

    # --- acumuladores --------------------------------------------------------------------------
    # classes: 0 total, 1 rede, 2 rede com soma no limite, 3 soma, 4 excesso
    NC = 9                     # 5 = excesso no sistema, 6 = restrição operativa (partes do 4 = excesso), 7 = conexão,
    #                            8 = v16_3_4: dupla (soma + rede)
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
    tec_mh_sc = np.zeros_like(tec_mh)                  # v16_3_5: o mesmo sem a restrição elétrica por conexão (figuras)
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
    # v16_3_5: corte renovável fora da classificação (restrição operativa sem circuito no limite que prenda a usina)
    fora_um = {f_: np.zeros((12, len(PL[f_]['nomes']))) for f_ in fontes}       # MWh por mês e usina
    fora_mot = {f_: np.zeros((2, len(PL[f_]['nomes']))) for f_ in fontes}      # MWh por motivo (0 operativa, 1 rede sem circuito)
    pelo_lim = {f_: 0.0 for f_ in fontes}            # MWh que a regra do circuito no limite tirou da restrição operativa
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
            n_horas += nh
            r = CLF.classificar(m, c)
            for f_, h in fontes.items():
                pl = PL[f_]
                V = bloco(h, e, c)[:, pl['cols']] * 1000.0
                if not V.any():
                    continue
                np_ = len(pl['nomes'])
                fo = r.get('fora')
                if fo is not None and len(fo['h']):
                    s2 = (fo['p'] >= ini_f[f_]) & (fo['p'] < ini_f[f_] + np_)
                    if s2.any():
                        fp_ = fo['p'][s2] - ini_f[f_]
                        np.add.at(fora_um[f_][m - 1], fp_, fo['v'][s2])
                        np.add.at(fora_mot[f_], (fo['motivo'][s2], fp_), fo['v'][s2])
                        V[fo['h'][s2], fp_] = 0.0                    # sai do total e de todas as classes
                sel = (r['p'] >= ini_f[f_]) & (r['p'] < ini_f[f_] + np_)
                rh, rp, rv, rk = r['h'][sel], r['p'][sel] - ini_f[f_], r['v'][sel], r['cls'][sel]
                if 'origem_ptdf' in r:
                    pelo_lim[f_] += float(rv[r['origem_ptdf'][sel] == 1].sum())      # só o que veio da operativa
                K = np.full(V.shape, -1, np.int8)                # classe: 0 conexão, 1 rede, 2 soma, 3 excesso, 4 operativa
                K[rh, rp] = rk
                prs = np.zeros(V.shape, bool)
                prs[rh, rp] = r['prs'][sel]
                X = np.stack([V, V * (K == 1), V * ((K == 1) & prs), V * (K == 2), V * ((K == 3) | (K == 4)), V * (K == 3),
                              V * (K == 4), V * (K == 0), V * (K == 5)])                                                      # NC x nh x np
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
                    if OCULTAR_CONEXAO_REN:
                        Vs = V * (K != 0)
                        Ys = Hd @ (Vs @ IUT)
                        tec_mh_sc[:len(ufs), :, m - 1, :] += Ys.reshape(24, len(ufs), len(tecs_ren)).transpose(1, 2, 0)
                        tec_mh_sc[len(ufs), :, m - 1, :] += (Hd @ (Vs @ IT)).T
                ref_exc[f_] += Hd @ (ref * XG[4, :, 0])
                if SC:
                    # por soma: vertimento atribuído a ela, e o gargalo coincidente das usinas cujo preço ela baixou
                    el_, parc, g1_, pu_ = r['elem'][sel], r['parc'][sel], r['g1'][sel], pl['u'][rp]
                    for j in range(S):
                        dono = (rk == 2) & (el_ == CLF.base_soma + j)
                        if dono.any():
                            vs_soma[f_][j] += rv[dono].sum()
                            np.add.at(uf_soma[j], pu_[dono & (pu_ >= 0)], rv[dono & (pu_ >= 0)])
                        pj = (parc[:, j] <= -CLF.tc) & g1_
                        vr_soma[f_][j] += rv[pj & (rk == 1)].sum()
                        vg_soma[f_][j] += rv[pj | dono].sum()
        print(f'  {MESES[m - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- CSVs -------------------------------------------------------------------------------------
    k_ = 1 / n_cen / 1000                                            # MWh -> GWh por ano (média dos cenários)
    gravar_fora(saida, fontes, PL, fora_um, k_, tot, pelo_lim, fora_mot)
    tipo_g = ['SIN'] + ['subsistema'] * len(subs) + ['estado'] * len(ufs)
    cab_cls = ['total_GWh', 'gargalo_rede_GWh', 'gargalo_rede_com_soma_no_limite_GWh', 'gargalo_soma_circuitos_GWh',
               'excesso_GWh', 'excesso_sistema_GWh', 'restricao_operativa_GWh', 'gargalo_conexao_GWh', 'gargalo_dupla_GWh']
    with open(os.path.join(saida, 'classificacao_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte'] + cab_cls + ['pct_gargalo_rede', 'pct_gargalo_soma', 'pct_excesso',
                                                          'pct_excesso_sistema', 'pct_restricao_operativa',
                                                          'pct_gargalo_conexao', 'pct_gargalo_dupla'])
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                x = tot[f_][g] * k_
                if x[0] <= 1e-6:
                    continue
                w.writerow([tipo_g[g], nome, f_] + [round(v, 3) for v in x] +
                           [round(100 * x[i] / x[0], 2) for i in (1, 3, 4, 5, 6, 7, 8)])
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
                    'gargalo_dupla_MW_medio', 'cmo_sin_ponderado_quando_excesso'])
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
                    'excesso_sistema_MW_medio', 'restricao_operativa_MW_medio', 'gargalo_conexao_MW_medio',
                    'gargalo_dupla_MW_medio', 'dias'])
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
        for arq_t, TM in (('vertimento_tecnologia_mes_hora.csv', tec_mh),) + (
                (('vertimento_tecnologia_mes_hora_sem_conexao.csv', tec_mh_sc),) if OCULTAR_CONEXAO_REN else ()):
            with open(os.path.join(saida, arq_t), 'w', encoding='utf-8-sig', newline='') as f:
                w = csv.writer(f)
                w.writerow(['grupo', 'tecnologia', 'mes', 'hora', 'MW_medio', 'GWh_no_mes_nesta_hora'])
                for gi, nome in enumerate(list(ufs) + ['SIN']):
                    for ti, t in enumerate(tecs_ren):
                        if TM[gi, ti].sum() <= 1e-6:
                            continue
                        for mm in range(12):
                            if n_mh[mm].sum() == 0:
                                continue
                            for hh in range(24):
                                v = TM[gi, ti, mm, hh]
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
                lado_s, lado_i = _estados_principais(uf_soma[j], ufs), ''    # principais estados com usinas presas por ela
                w.writerow([s['codigo'], s['nome'], round(100 * lim_h[j, 0] / n_horas, 2),
                            round(100 * lim_h[j, 1] / n_horas, 2), lado_s, lado_i,
                            round(sum(vs_soma[f_][j] for f_ in fontes) * k_, 3),
                            round(sum(vr_soma[f_][j] for f_ in fontes) * k_, 3)])
    if SC:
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
            print(f'  SIN, {FONTES[f_]}: {br(x[0])} GWh = restrição elétrica por conexão {br(100 * x[7] / x[0], 1)}% + '
                  f'restrição elétrica por rede {br(100 * x[1] / x[0], 1)}% + restrição elétrica por soma de circuitos {br(100 * x[3] / x[0], 1)}% + dupla (soma + rede) {br(100 * x[8] / x[0], 1)}% + restrição energética {br(100 * x[5] / x[0], 1)}% + '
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
    """v16_3_2: a etapa 12 (somas_circuitos) calcula o "vertimento por restrição elétrica do lado preso" pelos estados das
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
        return ocultar_conexao(list(csv.DictReader(f)))      # v16_3_5: só para desenhar (as planilhas têm tudo)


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
    """valor da coluna k; CSV de versão anterior (sem a 3ª etapa): tudo conta como restrição energética."""
    if k in r and r[k] != '':
        return _n(r[k])
    if k.startswith('excesso_sistema'):
        return _n(r.get(k.replace('excesso_sistema', 'excesso'), 0))
    return 0.0


def _soma_fontes(rs, t, g, chaves):
    return {k: sum(_v(r, k) for r in rs if r['tipo'] == t and r['grupo'] == g) for k in chaves}


def gravar_fora(saida, fontes, PL, fora_um, k_, tot, pelo_lim, fora_mot):
    """v16_3_5: fora_da_classificacao.csv (por usina e mês) e o total no classificacao_parametros.txt."""
    linhas, total = [], {}
    for f_ in fontes:
        pl = PL[f_]
        x = fora_um[f_] * k_                                          # GWh por mês e usina
        total[f_] = float(x.sum())
        for i in np.nonzero(x.sum(axis=0) > 1e-6)[0]:
            linhas.append([f_, pl['nomes'][i], pl['tec'][i], pl['uf'][i], pl['sub'][i], round(float(x[:, i].sum()), 4),
                           round(float(fora_mot[f_][0, i] * k_), 4), round(float(fora_mot[f_][1, i] * k_), 4)]
                          + [round(float(v), 4) for v in x[:, i]])
    linhas.sort(key=lambda r: -r[5])
    with open(os.path.join(saida, 'fora_da_classificacao.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['fonte', 'usina', 'tecnologia', 'uf', 'subsistema', 'GWh_ano', 'GWh_operativa_sem_circuito_no_limite',
                    'GWh_rede_sem_circuito_no_limite'] + [f'GWh_mes{m:02d}' for m in range(1, 13)])
        w.writerows(linhas)
    with open(os.path.join(saida, 'classificacao_parametros.txt'), 'a', encoding='utf-8') as f:
        for f_ in fontes:
            cl = float(tot[f_][0, 0] * k_) if f_ in tot else 0.0
            f.write(f'fora_da_classificacao_{f_}_GWh {total[f_]:.4f}\n')
            f.write(f'classificado_{f_}_GWh {cl:.4f}\n')
            f.write(f'eletrica_pelo_circuito_no_limite_{f_}_GWh {pelo_lim[f_] * k_:.4f}\n')
            f.write(f'fora_operativa_{f_}_GWh {float(fora_mot[f_][0].sum() * k_):.4f}\n')
            f.write(f'fora_rede_sem_circuito_{f_}_GWh {float(fora_mot[f_][1].sum() * k_):.4f}\n')
    for f_ in fontes:
        if total[f_] > 0:
            cl = float(tot[f_][0, 0] * k_)
            print(f'  {f_}: {total[f_]:.2f} GWh/ano fora da classificação ({float(fora_mot[f_][0].sum() * k_):.2f} de restrição '
                  f'operativa e {float(fora_mot[f_][1].sum() * k_):.2f} de rede sem circuito no limite, fora o RALTO, sem circuito '
                  f'no limite que prenda a usina), {100 * total[f_] / max(cl + total[f_], 1e-9):.3f}% do vertimento; detalhes em '
                  f'fora_da_classificacao.csv')


def texto_fora(saida, fonte='ren'):
    """Nota de rodapé dos gráficos de classificação: quanto ficou fora (vazio se nada)."""
    arq = os.path.join(saida, 'classificacao_parametros.txt')
    v = cl = 0.0
    if os.path.exists(arq):
        for ln in open(arq, encoding='utf-8'):
            p_ = ln.split()
            if len(p_) == 2 and p_[0] == f'fora_da_classificacao_{fonte}_GWh':
                v = float(p_[1])
            if len(p_) == 2 and p_[0] == f'classificado_{fonte}_GWh':
                cl = float(p_[1])
    if v <= 0:
        return ''
    return (f'Fora da classificação: {br(v, 1)} GWh/ano ({br(100 * v / max(cl + v, 1e-9), 2)}% do vertimento), cortes sem '
            f'restrição elétrica nem energética identificada (ver fora_da_classificacao.csv).')


def _limite(saida):
    arq = os.path.join(saida, 'classificacao_parametros.txt')
    if os.path.exists(arq):
        for ln in open(arq, encoding='utf-8'):
            p_ = ln.split()
            if len(p_) == 2 and p_[0] == 'limite_excesso':
                return float(p_[1])
    return 20.0


def funil(res, saida, ano):
    """Vertimento total -> 1º passo (o preço da barra caiu?) -> 2º (a causa) -> 3º (CMO do SIN), por fonte."""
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
        gd = sum(_v(r, 'gargalo_dupla_GWh') for r in rs)            # v16_3_4
        ex = sum(_v(r, 'excesso_sistema_GWh') for r in rs)
        op = sum(_v(r, 'restricao_operativa_GWh') for r in rs)
        if t <= 0:
            ax.axis('off')
            continue
        pa = [(gc, COR['conexao'], 'restrição elétrica por conexão'), (g1, COR['rede'], 'restrição elétrica por rede'),
              (g2, COR['soma'], 'restrição elétrica por soma de circuitos'),
              (gd, COR['dupla'], 'restrição elétrica dupla (soma + rede)')]
        linhas = [('vertimento total', [(t, '#eb6834', 'vertimento total')]),
                  ('1º passo: o preço da barra caiu em relação ao do SIN\n(ou há circuito no limite que prende a usina)?',
                   [(gc + g1 + g2 + gd, '#8f2d2c', 'sim: restrição elétrica'), (ex + op, '#e5e4df', 'não: sem restrição elétrica')]),
                  ('2º passo: o que reduziu o CMO\nda barra (soma, rede ou as duas)?', pa + [(ex + op, '#e5e4df', 'sem restrição elétrica')]),
                  (f'3º passo: sem restrição elétrica, o preço do SIN\nestá baixo (até {lim:g} $/MWh)?',
                   pa + [(ex, COR['exc'], 'sim: restrição energética'), (op, COR['oper'], 'não: restrição operativa')])]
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
                elif v >= 0.5:                    # parte pequena: rótulo acima da barra, em fila, na cor da classe
                    txt = txt.replace('\n', ': ').replace('restrição elétrica por', 'por').replace('restrição elétrica dupla', 'dupla')
                    dir_ = esq + v / 2 > 0.6 * t
                    ax.text(t if dir_ else max(acima, esq), y + 0.34, txt, ha='right' if dir_ else 'left', va='bottom',
                            fontsize=8, color=cor if cor not in ('#e5e4df', '#c3c2b7') else TEXTO2, fontweight='bold')
                    if not dir_:
                        acima = max(acima, esq) + (len(txt) + 3) * 0.0058 * t
                esq += v
        ax.set_yticks(range(len(linhas)), [n for n, _ in linhas][::-1], fontsize=9)
        ax.set_xlim(0, t * 1.01)
        ax.set_ylim(-0.5, len(linhas) - 0.1)
        ax.set_xlabel('GWh no ano (média dos cenários)')
        ax.set_title(f'Vertimento {rot}: {br(t)} GWh', loc='left', fontsize=10.5, fontweight='bold')
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
    fig.suptitle(f'SIN, {ano}: classificação do vertimento em três passos', x=0.01, ha='left', fontsize=13,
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
            ax.barh(y, v, left=esq, color=cor, height=0.72, edgecolor=FUNDO, linewidth=0.8, label=rot if np.any(v) else None)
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
    fig.suptitle(f'Classificação do vertimento por {tipo}, {ano}: o preço da barra caiu? Se caiu, qual a causa; '
                 'se não, restrição energética ou restrição operativa', x=0.01, ha='left', fontsize=12.5,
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
            ax.bar(xs, X[ch], bottom=base, color=cor, width=0.8, label=rot if np.any(X[ch]) else None, edgecolor=FUNDO, linewidth=0.5,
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
    fig.suptitle(f'{titulo} — vertimento {ano}: {br(tt["total_GWh"])} GWh = restrição elétrica (conexão {pc("gargalo_conexao")}% + '
                 f'rede {pc("gargalo_rede")}% + soma {pc("gargalo_soma_circuitos")}% + dupla {pc("gargalo_dupla")}%) + energética {pc("excesso_sistema")}% + '
                 f'operativa {pc("restricao_operativa")}%', x=0.01, ha='left', fontsize=11.5,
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
    ax.barh(y + 0.2, v2, height=0.38, color=COR['soma'], label='atribuído a esta soma: ela é a maior causa da queda de preço')
    ax.barh(y - 0.2, v1, height=0.38, color=COR['rede'], label='restrição elétrica por rede em que esta soma também baixou o preço')
    for i in range(len(rs)):
        ax.text(v2[i], i + 0.2, f' {br(v2[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
        ax.text(v1[i], i - 0.2, f' {br(v1[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [f'{n}  ({r["estados_lado_preso_no_superior"] or "-"})' for n, r in zip(nomes, rs)], fontsize=8)
    ax.set_xlabel('GWh no ano (média dos cenários); entre parênteses, os principais estados com usinas presas pela soma')
    ax.set_title('Vertimento das usinas presas por cada soma (renovável + hidrelétrico)', loc='left', fontsize=10)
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
