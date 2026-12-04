"""Classificação do vertimento em três etapas: CMO ponderado pela demanda, somas de circuitos e CMO do SIN.

Para cada usina que verteu (renovável sem GD, vergnd; e vertimento turbinável das hidrelétricas,
envetu), em cada hora e cenário do ano:

  1ª ETAPA - CMO (rede elétrica)
     referência do SIN = CMO ponderado pela demanda das barras:
         soma(CMO da barra x carga da barra) / soma(carga), barras CA com carga (demxba)
     CMO da barra da usina mais de 1 $/MWh (--tolerancia) abaixo da referência
         -> GARGALO DE REDE (a energia está presa atrás de linhas no limite)
     senão -> segue para a 2ª etapa (pelo CMO não há gargalo)

  SOMAS DE CIRCUITOS PELA REDE (desde a v16_4; restrições de intercâmbio do deck: EXPN, NNSE->SE...)
     PTDF (ptdf_rede.py) = quanto de 1 MW injetado na barra passa por cada soma (fluxo DC com as
     reatâncias do deck). Parte da queda do CMO da barra que vem das somas:
         - soma_k custo marginal da soma k (cmgsuc, $/MWh) x (PTDF_k da barra - PTDF_k médio do SIN)
     No gargalo de rede, essa parte / (CMO do SIN - CMO da barra), entre 0 e 1, é a fração do
     vertimento que vai para "gargalo de rede: somas de circuitos" (o resto: linhas e perdas).

  2ª ETAPA - SOMA NO LIMITE SEM QUEDA DO CMO (para o que não é gargalo pelo CMO)
     parte das somas > tolerância -> GARGALO POR SOMA DE CIRCUITOS (a soma segura a usina pela rede,
     mas o CMO da barra não separou do SIN)
     senão -> segue para a 3ª etapa
     Sem scipy, com --lado estado ou se a conferência da unidade do cmgsuc falhar (validacao_ptdf.txt):
     regra por ESTADO da v16_3 - soma no limite e o estado da usina do LADO PRESO dela.

  3ª ETAPA - CMO DO SIN NO MOMENTO (o que não é gargalo de rede nem de soma de circuitos)
     CMO do SIN (ponderado pela demanda) até 20 $/MWh (--limite-excesso, perto do custo de corte das
     renováveis no deck) -> EXCESSO NO SISTEMA (sobra energia de verdade)
     CMO do SIN acima disso -> RESTRIÇÃO OPERATIVA: não sobra energia, mas a usina verte obrigada por
     uma regra que não aparece no CMO (defluência mínima, hidrograma, restrição de geração, rampa...)

  Soma no limite (igual à etapa 12): cmgsuc diferente de zero (custo marginal da restrição); se o
  cmgsuc não estiver na pasta, fluxo (sumcir) >= 99% do limite (--carregamento) e, pela rede, a usina
  conta como atrás da soma se PTDF da barra - PTDF do SIN >= --ptdf-minimo (0,5). Pela regra por
  estado: com a soma no limite superior, os estados do lado de ORIGEM da soma; no inferior, os do lado
  de DESTINO (pelas pontas dos circuitos da soma, como na etapa 12).

Saídas (em <caso>\\resultados_uf\\classificacao_vertimento):
  classificacao_resumo.csv       SIN, cada subsistema e cada estado: GWh e % de cada classe, por fonte
  classificacao_mensal.csv       o mesmo, mês a mês
  classificacao_perfil_horario.csv  MW médio de cada classe por hora do dia (e o CMO de referência)
  classificacao_usinas.csv       cada usina: GWh de cada classe
  somas_responsaveis.csv         cada soma: horas no limite, estados atrás dela e o vertimento atribuído
  somas_responsaveis_por_estado.csv   (pela rede) cada soma x estado: PTDF mediano e GWh atribuídos
  validacao_ptdf.txt             conferência da unidade do cmgsuc e do fluxo das somas (pela rede)
  funil_SIN.png                  vertimento total -> 1ª etapa (CMO) -> 2ª etapa (somas) -> excesso
  classificacao_estados.png, classificacao_subsistemas.png   GWh de cada classe por estado/subsistema
  classificacao_SIN.png, por_estado\\classificacao_<UF>.png, por_subsistema\\classificacao_<ID>.png
                                 por hora do dia (MW médio) e mês a mês (GWh), com os valores
  somas_responsaveis.png         vertimento que só aparece como gargalo pela soma de circuitos, por soma

Uso:
  python classificacao_vertimento.py "<pasta do caso>" [--ano 2030] [--tolerancia 1] [--carregamento 99]
  python classificacao_vertimento.py "<pasta do caso>" --so-graficos   (refaz só os gráficos dos CSVs)
Precisa: cmgbus, demxba, vergnd (e, se houver, envetu), sumcir e cmgsuc (.hdr/.bin) na pasta do caso;
csumcirc.dat, sumcircelements.dat, sumcircub_b004m.dat, sumcirclb_b004m.dat, hrbmap??.dat, dcirc.dat,
dtrans.dat e ddcline.dat do deck; e as tabelas barras_uf.csv, usinas_renovaveis_uf.csv e
conexoes_usinas_uf.csv.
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
from agrega_saidas_uf import mes_ano, ids_subsistemas                            # noqa: E402
from gargalo_cmo import abrir, bloco, mapear_usinas                              # noqa: E402
from somas_circuitos import (ler_somas, ler_membros, mapa_blocos, limites_deck, ler_limites_tempo,  # noqa: E402
                             limites_sddp, cadastro, descrever_membros, achar_coluna)
from ptdf_rede import PTDFPorData, scipy_disponivel                            # noqa: E402
from graficos_uf import ORDEM_UF, REGIAO_DA_UF, MESES, TEXTO, TEXTO2, GRADE, FUNDO, plt, np  # noqa: E402

CLASSES = [('rede', 'gargalo de rede (CMO)', '#e34948'),
           ('soma', 'gargalo por soma de circuitos', '#6250d6'),
           ('exc', 'excesso no sistema (CMO do SIN baixo)', '#c3c2b7'),
           ('oper', 'restrição operativa (CMO do SIN alto)', '#eda100')]
CHAVES = ('gargalo_rede', 'gargalo_soma_circuitos', 'excesso_sistema', 'restricao_operativa')
FONTES = {'ren': 'renovável (sem GD)', 'hid': 'hidrelétrico (vertimento turbinável)'}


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
                OU=OU, DU=DU, OS=OS, DS=DS, membros=[membros.get(s['codigo'], []) for s in somas])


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
# Lado da soma pela REDE (PTDF x custo marginal da soma) - desde a v16_4
# ----------------------------------------------------------------------------
def preparar_rede(a, SC, cmg, M):
    """PTDF das somas em cada coluna do cmgbus, por mês. None se não der (sem scipy ou sem rede)."""
    if not scipy_disponivel():
        print('  AVISO: o pacote scipy não está instalado: o lado das somas volta a ser decidido pelo ESTADO '
              '(regra da v16_3). Para instalar: python -m pip install scipy (ou, sem internet, o instalar_scipy.bat do '
              'scipy_python_3.XX.zip da sua versão do Python).')
        return None
    try:
        pp = PTDFPorData(a.caso, SC['membros'])
    except Exception as ex:                                       # noqa: BLE001
        print(f'  AVISO: não consegui ler a rede do deck para o PTDF ({ex}): volto para a regra por estado')
        return None
    cod = {b['nome']: int(b['codigo']) for b in M['barras']}
    col_cod = [cod.get(nm, -1) for nm in cmg['nomes']]
    cache = {}

    def pcol(m):
        r = pp.em(datetime.date(a.ano, m, 1))
        if id(r) not in cache:
            P = np.full((len(col_cod), SC['S']), np.nan)
            for j, c_ in enumerate(col_cod):
                i = r['barras'].get(c_)
                if i is not None:
                    P[j] = r['P'][i]
            cache[id(r)] = P
            print(f"  PTDF das somas com a rede de 1/{m}/{a.ano}: {len(r['barras'])} barras na maior ilha CA, "
                  f"{r['n_ramos']} ramos; {int(np.isfinite(P[:, 0]).sum()) if SC['S'] else 0} barras do cmgbus "
                  'com PTDF')
            sem = [s['nome'] for s, nk, mem in zip(SC['somas'], r['membros_achados'], SC['membros']) if mem and not nk]
            if sem:
                print('  AVISO: somas sem linha ou trafo em operação na maior ilha CA (só elos CC?), sem PTDF; o efeito '
                      'delas fica em "linhas e perdas": ' + ', '.join(sem))
        return cache[id(r)]

    suc = SC['suc']
    fsuc = (1000.0 if suc['unidade'].strip().lower().startswith('k') else 1.0) if suc is not None else 1.0
    return dict(pcol=pcol, precos=suc is not None, fsuc=fsuc, unidade=suc['unidade'].strip() if suc else '')


def precos_somas(SC, R, e, c, nh):
    """Custo marginal de cada soma ($/MWh), horas x somas (zero sem cmgsuc ou fora do limite)."""
    Dz = np.zeros((nh, SC['S']))
    if R['precos']:
        B = bloco(SC['suc'], e, c)
        ok = SC['cs'] >= 0
        Dz[:, ok] = B[:, SC['cs'][ok]] * R['fsuc']
    return Dz


def ptdf_sin(Pca, D):
    """PTDF médio do SIN em cada hora, ponderado pela carga das barras (o mesmo peso do CMO do SIN)."""
    v = np.isfinite(Pca[:, 0]) if Pca.shape[1] else np.zeros(Pca.shape[0], bool)
    Dv = D[:, v]
    dt = Dv.sum(axis=1)
    media = Pca[v].mean(axis=0) if v.any() else np.zeros(Pca.shape[1])
    return np.where(dt[:, None] > 0, (Dv @ Pca[v]) / np.where(dt > 0, dt, 1)[:, None], media[None, :])


def validar_rede(a, SC, R, cmg, dem, dcols, fator_d, ca_cols, estagios, saida):
    """Confere, no 1º cenário, se o PTDF do deck e o custo marginal das somas explicam o CMO das barras.
    (1) unidade/sinal: nas horas com soma no limite, queda do CMO da barra (SIN - barra) dividida pela parte
        atribuída às somas, nas barras em que essa parte é grande: a mediana deve ficar perto de 1;
    (2) se houver businj: soma calculada = PTDF x injeção das barras, comparada com o sumcir do SDDP.
    Devolve (ok, texto)."""
    linhas = []
    inj = None
    for nm in ('businj', 'bus_inj'):
        if os.path.exists(os.path.join(a.caso, nm + '.hdr')) and os.path.exists(os.path.join(a.caso, nm + '.bin')):
            inj = abrir(a.caso, nm)
            if inj['horas'] != cmg['horas']:
                inj = None
            break
    col_inj = {n_: i for i, n_ in enumerate(inj['nomes'])} if inj else {}
    razoes, n_h = [], 0
    err = [[] for _ in range(SC['S'])]
    ref_f = [[] for _ in range(SC['S'])]
    for e in estagios:
        if n_h >= 300:
            break
        m = mes_ano(cmg, e)[0]
        Pcol = R['pcol'](m)
        P = bloco(cmg, e, 0)
        nh = P.shape[0]
        Dz = precos_somas(SC, R, e, 0, nh)
        at = np.abs(Dz).max(axis=1) > 1e-9 if SC['S'] else np.zeros(nh, bool)
        if not at.any():
            continue
        Pca = P[:, ca_cols]
        D = np.clip(bloco(dem, e, 0)[:, np.clip(dcols, 0, None)] * fator_d, 0, None)
        D[:, dcols < 0] = 0
        dt = D.sum(axis=1)
        ref = np.where(dt > 0, (Pca * D).sum(axis=1) / np.where(dt > 0, dt, 1), np.median(Pca, axis=1))
        Pc = Pcol[ca_cols]
        Ps = ptdf_sin(Pc, D)
        v = np.isfinite(Pc[:, 0])
        for hh in np.nonzero(at)[0]:
            x = -(Pc[v] - Ps[hh]) @ Dz[hh]                       # parte da queda atribuída às somas, por barra
            y = ref[hh] - Pca[hh, v]                             # queda do CMO da barra em relação ao SIN
            xm = np.abs(x).max() if x.size else 0.0
            s = np.abs(x) >= 0.2 * xm
            if xm > 0 and s.sum() >= 3:
                razoes.append((xm, np.median(y[s] / x[s])))
                n_h += 1
        if inj is not None:
            ci = np.array([col_inj.get(cmg['nomes'][j], -1) for j in np.asarray(ca_cols)[v]])
            I = bloco(inj, e, 0)[at][:, np.clip(ci, 0, None)]
            I[:, ci < 0] = 0
            calc = I @ Pc[v]
            F = bloco(SC['fl'], e, 0)[at][:, SC['cf']]
            for j in range(SC['S']):
                err[j].extend(np.abs(calc[:, j] - F[:, j]))
                ref_f[j].extend(np.abs(F[:, j]))
    ok = True
    if n_h:
        razoes.sort(key=lambda z: -z[0])                    # as horas em que as somas pesam mais no CMO
        rz = float(np.median([z[1] for z in razoes[:max(1, (len(razoes) + 1) // 2)]]))
        linhas.append(f'(1) {n_h} horas do 1º cenário com soma no limite: queda do CMO da barra / parte das somas '
                      f'= {rz:.2f} (mediana; 1 = o custo marginal das somas x PTDF explica a queda; unidade do '
                      f'cmgsuc: {R["unidade"]}, multiplicado por {R["fsuc"]:g})')
        if not 0.67 <= rz <= 1.5:
            ok = False
            linhas.append('    FORA da faixa 0,67 a 1,5: a unidade ou o sinal do cmgsuc não batem com o cmgbus. '
                          'A divisão pela rede NÃO foi usada; o lado das somas ficou pela regra por ESTADO.')
    elif R['precos']:
        linhas.append('(1) nenhuma hora do 1º cenário com soma no limite (cmgsuc diferente de zero): '
                      'nada a conferir na unidade')
    else:
        pm = a.ptdf_minimo
        linhas.append(f'(1) sem cmgsuc: o lado de cada soma é decidido só pelo PTDF (>= {pm:g} no limite superior, '
                      f'<= -{pm:g} no inferior), sem dividir pelo preço')
    if inj is not None and any(ref_f):
        linhas.append('(2) soma calculada (PTDF x injeção das barras, businj) x sumcir do SDDP, horas com soma no '
                      'limite do 1º cenário (diferença mediana em MW e em % do fluxo mediano):')
        for j, s in enumerate(SC['somas']):
            if err[j]:
                fm = float(np.median(ref_f[j]))
                em = float(np.median(err[j]))
                linhas.append(f'      {s["nome"]:<18} diferença {em:9.1f} MW  ({100 * em / fm if fm > 0 else 0:5.1f}% '
                              f'de {fm:,.0f} MW)'.replace(',', '.'))
        linhas.append('    Diferenças grandes numa soma: perto dela há elo CC ou perdas que o fluxo DC sem perdas não '
                      'vê; o PTDF dessa soma deve ser lido com cuidado.')
    else:
        linhas.append('(2) businj não encontrado: conferência do fluxo das somas não feita')
    return ok, linhas


def lado_rede(R, Pcol, cc, g1, Pb, ref, Ps, Dz, nsup, ninf, tol, pmin):
    """Para as usinas de uma fonte (colunas cc do cmgbus), numa hora x cenário:
    Pp [usinas x somas] PTDF da barra da usina (0 fora da ilha principal) e okp (tem PTDF);
    pres  [horas x usinas] soma de circuitos no limite segurando a usina, SEM o CMO ter separado (roxo);
    frac  [horas x usinas] parte do gargalo de rede (CMO) que vem das somas, de 0 a 1 (vinho).
    Com cmgsuc: parte das somas na queda do CMO = - soma_k custo_k x (PTDF_k da barra - PTDF_k médio do SIN);
    frac = essa parte / (CMO do SIN - CMO da barra); roxo = essa parte > tolerância sem o CMO ter separado.
    Sem cmgsuc: a usina está atrás da soma no limite superior se PTDF - PTDF do SIN >= pmin (no inferior,
    <= -pmin); frac = 1 nessas horas."""
    S = Pcol.shape[1]
    Pp = Pcol[np.clip(cc, 0, None)].copy()
    okp = (cc >= 0) & (np.isfinite(Pp[:, 0]) if S else False)
    Pp[~okp] = 0
    if R['precos']:
        SD = -(Dz @ Pp.T) + (Dz * Ps).sum(axis=1)[:, None]
        SD[:, ~okp] = 0
        queda = ref[:, None] - Pb
        frac = np.where(g1, np.clip(SD / np.where(queda > 0, queda, 1.0), 0, 1), 0.0)
        pres = ~g1 & (SD > tol)
    else:
        atras = np.zeros_like(g1)
        for j in np.nonzero(nsup.any(axis=0) | ninf.any(axis=0))[0]:
            dP = Pp[None, :, j] - Ps[:, j:j + 1]
            atras |= (nsup[:, j:j + 1] & (dP >= pmin)) | (ninf[:, j:j + 1] & (dP <= -pmin))
        atras[:, ~okp] = False
        frac = (g1 & atras).astype(float)
        pres = ~g1 & atras
    return Pp, okp, pres, frac


def atribuir_somas(R, Pp, okp, Ps, Dz, nsup, ninf, W1, W2, u_idx, pmin, vr, vs, vr_uf, vs_uf):
    """Reparte, entre as somas, o vinho (W1 = MWh da parte das somas no gargalo de rede) e o roxo (W2), na
    proporção da contribuição de cada soma (custo x PTDF; sem cmgsuc, em partes iguais entre as somas que
    seguram a usina). Acumula por soma (vr, vs) e por soma x estado (vr_uf, vs_uf)."""
    hh, pp_ = np.nonzero((W1 + W2) > 0)
    if not hh.size:
        return
    S = Pp.shape[1]
    if R['precos']:
        ativos = [j for j in range(S) if np.abs(Dz[:, j]).max() > 0]
    else:
        ativos = [j for j in range(S) if nsup[:, j].any() or ninf[:, j].any()]
    if not ativos:
        return
    C = np.zeros((hh.size, len(ativos)))
    for q, j in enumerate(ativos):
        dP = Pp[pp_, j] - Ps[hh, j]
        if R['precos']:
            C[:, q] = np.clip(-Dz[hh, j] * dP, 0, None)
        else:
            C[:, q] = ((nsup[hh, j] & (dP >= pmin)) | (ninf[hh, j] & (dP <= -pmin))).astype(float)
    C[~okp[pp_]] = 0
    tc = C.sum(axis=1)
    k = tc > 0
    if not k.any():
        return
    sh = C[k] / tc[k, None]
    w1, w2, uu = W1[hh[k], pp_[k]], W2[hh[k], pp_[k]], u_idx[pp_[k]]
    m_ = uu >= 0
    for q, j in enumerate(ativos):
        a1, a2 = w1 * sh[:, q], w2 * sh[:, q]
        vr[j] += a1.sum()
        vs[j] += a2.sum()
        np.add.at(vr_uf[j], uu[m_], a1[m_])
        np.add.at(vs_uf[j], uu[m_], a2[m_])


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
    p.add_argument('--lado', choices=['rede', 'estado'], default='rede',
                   help='como decidir se a usina está atrás de uma soma de circuitos: pela REDE (PTDF do deck x '
                        'custo marginal da soma, padrão desde a v16_4) ou pelo ESTADO das pontas (até a v16_3)')
    p.add_argument('--ptdf-minimo', type=float, default=0.5,
                   help='só sem cmgsuc: PTDF mínimo (barra - média do SIN) para a usina contar como atrás da soma')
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
    print(f'Ano {a.ano}: {len(estagios)} meses, {n_cen} cenários; referência do SIN = CMO ponderado pela demanda; '
          f'tolerância {tol:g} $/MWh')
    R = None
    val = []
    if SC and a.lado == 'rede':
        print('Lado das somas pela REDE: PTDF do deck (fluxo DC) x custo marginal das somas (cmgsuc)...')
        R = preparar_rede(a, SC, cmg, M)
        if R is not None:
            ok_v, val = validar_rede(a, SC, R, cmg, dem, dcols, fator_d, ca_cols, estagios, saida)
            for ln in val:
                print('  ' + ln)
            if not ok_v:
                R = None
    lado = 'rede' if R is not None else 'estado'
    if SC:
        print('  Lado das somas: ' + ('pela REDE (PTDF)' if lado == 'rede' else 'pelo ESTADO das pontas (regra da v16_3)'))
    with open(os.path.join(saida, 'classificacao_parametros.txt'), 'a', encoding='utf-8') as f:
        f.write(f'lado {lado}\nprecos_somas {int(bool(R and R["precos"]))}\nptdf_minimo {a.ptdf_minimo:g}\n')
    with open(os.path.join(saida, 'validacao_ptdf.txt'), 'w', encoding='utf-8') as f:
        f.write('CONFERÊNCIA DO LADO DAS SOMAS PELA REDE (PTDF)\n')
        f.write(f'Lado usado: {"REDE (PTDF x custo marginal da soma)" if lado == "rede" else "ESTADO (regra da v16_3)"}'
                '\n\n')
        f.write('\n'.join(val) + '\n' if val else 'Não feita (sem somas, sem scipy ou --lado estado).\n')

    # --- acumuladores --------------------------------------------------------------------------
    # classes: 0 total, 1 rede, 2 rede com soma no limite, 3 soma, 4 excesso
    NC = 7                     # 5 = excesso no sistema, 6 = restrição operativa (partes do 4 = excesso)
    tot = {f_: np.zeros((nG, NC)) for f_ in fontes}                  # MWh
    men = {f_: np.zeros((nG, NC, 12)) for f_ in fontes}
    hor = {f_: np.zeros((nG, NC, 24)) for f_ in fontes}
    usi = {f_: np.zeros((len(PL[f_]['nomes']), NC)) for f_ in fontes}
    n_hd = np.zeros(24)
    ref_exc = {f_: np.zeros(24) for f_ in fontes}                   # soma de ref x MW excesso (SIN)
    S = SC['S'] if SC else 0
    lim_h = np.zeros((S, 2))                                        # horas no limite (sup, inf)
    n_horas = 0
    vs_soma = {f_: np.zeros(S) for f_ in fontes}                    # vertimento só pela soma, coincidente
    vr_soma = {f_: np.zeros(S) for f_ in fontes}                    # gargalo de rede coincidente com a soma
    vs_uf = {f_: np.zeros((S, len(ufs))) for f_ in fontes}          # o mesmo por estado (lado pela rede)
    vr_uf = {f_: np.zeros((S, len(ufs))) for f_ in fontes}
    Ps_soma, Ps_n, Pcol = np.zeros(S), 0, None
    t0 = time.time()
    for e in estagios:
        m = mes_ano(cmg, e)[0]
        for c in range(n_cen):
            P = bloco(cmg, e, c)
            nh = P.shape[0]
            Pca = P[:, ca_cols]
            D = np.clip(bloco(dem, e, c)[:, np.clip(dcols, 0, None)] * fator_d, 0, None)
            D[:, dcols < 0] = 0
            dt = D.sum(axis=1)
            ref = np.where(dt > 0, (Pca * D).sum(axis=1) / np.where(dt > 0, dt, 1), np.median(Pca, axis=1))
            hd = np.arange(nh) % 24
            Hd = np.zeros((24, nh))
            Hd[hd, np.arange(nh)] = 1
            n_hd += Hd.sum(axis=1)
            if SC:
                nsup, ninf = somas_no_limite(SC, e, c, m, frac)
                lim_h[:, 0] += nsup.sum(axis=0)
                lim_h[:, 1] += ninf.sum(axis=0)
                PRESO_U = ((nsup.astype(float) @ SC['OU'] + ninf.astype(float) @ SC['DU']) > 0)   # horas x UF
            else:
                PRESO_U = np.zeros((nh, len(ufs)), bool)
            if R is not None:
                Pcol = R['pcol'](m)                                      # PTDF de cada coluna do cmgbus
                Ps = ptdf_sin(Pcol[ca_cols], D)                           # horas x somas
                Dz = precos_somas(SC, R, e, c, nh)                        # $/MWh, horas x somas
                Ps_soma += Ps.sum(axis=0)
                Ps_n += nh
            n_horas += nh
            for f_, h in fontes.items():
                pl = PL[f_]
                V = bloco(h, e, c)[:, pl['cols']] * 1000.0
                if not V.any():
                    continue
                cc = pl['col']
                Pb = P[:, np.clip(cc, 0, None)]
                g1 = (Pb < ref[:, None] - tol) & (cc >= 0)[None, :]
                baixo = (ref <= lim_exc)[:, None]                                                # CMO do SIN baixo
                if R is not None:
                    Pp, okp, pres, fr_soma = lado_rede(R, Pcol, cc, g1, Pb, ref, Ps, Dz, nsup, ninf, tol,
                                                      a.ptdf_minimo)
                    parte_soma = V * fr_soma
                else:
                    pres = np.zeros_like(g1)
                    ok = pl['u'] >= 0
                    pres[:, ok] = PRESO_U[:, pl['u'][ok]]
                    parte_soma = V * (g1 & pres)
                resto = ~g1 & ~pres
                X = np.stack([V, V * g1, parte_soma, V * (~g1 & pres), V * resto, V * (resto & baixo),
                              V * (resto & ~baixo)])                                               # NC x nh x np
                usi[f_] += X.sum(axis=1).T
                XG = X @ pl['IG']                                                                 # NC x nh x nG
                tot[f_] += XG.sum(axis=1).T
                men[f_][:, :, m - 1] += XG.sum(axis=1).T
                hor[f_] += np.einsum('dh,khg->gkd', Hd, XG)
                ref_exc[f_] += Hd @ (ref * XG[4, :, 0])
                if R is not None:
                    atribuir_somas(R, Pp, okp, Ps, Dz, nsup, ninf, parte_soma, V * pres, pl['u'], a.ptdf_minimo,
                                   vr_soma[f_], vs_soma[f_], vr_uf[f_], vs_uf[f_])
                elif SC:
                    # por soma: vertimento (por estado) do lado preso de cada soma nas horas no limite
                    R_u = (V * ~g1) @ _ind_uf(pl, len(ufs))                                       # nh x UF
                    G_u = (V * g1) @ _ind_uf(pl, len(ufs))
                    for j in range(S):
                        pj = (nsup[:, j:j + 1] * SC['OU'][j][None, :] + ninf[:, j:j + 1] * SC['DU'][j][None, :]) > 0
                        if pj.any():
                            vs_soma[f_][j] += (R_u * pj).sum()
                            vr_soma[f_][j] += (G_u * pj).sum()
        print(f'  {MESES[m - 1]}/{a.ano} ok - {time.time() - t0:.0f} s')

    # --- CSVs -------------------------------------------------------------------------------------
    k_ = 1 / n_cen / 1000                                            # MWh -> GWh por ano (média dos cenários)
    tipo_g = ['SIN'] + ['subsistema'] * len(subs) + ['estado'] * len(ufs)
    col2 = 'gargalo_rede_parte_soma' if lado == 'rede' else 'gargalo_rede_com_soma_no_limite'
    cab_cls = ['total_GWh', 'gargalo_rede_GWh', f'{col2}_GWh', 'gargalo_soma_circuitos_GWh',
               'excesso_GWh', 'excesso_sistema_GWh', 'restricao_operativa_GWh']
    with open(os.path.join(saida, 'classificacao_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['tipo', 'grupo', 'fonte'] + cab_cls + ['pct_gargalo_rede', 'pct_gargalo_soma', 'pct_excesso',
                                                          'pct_excesso_sistema', 'pct_restricao_operativa'])
        for f_ in fontes:
            for g, nome in enumerate(grupos):
                x = tot[f_][g] * k_
                if x[0] <= 1e-6:
                    continue
                w.writerow([tipo_g[g], nome, f_] + [round(v, 3) for v in x] +
                           [round(100 * x[i] / x[0], 2) for i in (1, 3, 4, 5, 6)])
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
                    f'{col2}_MW_medio', 'gargalo_soma_circuitos_MW_medio', 'excesso_MW_medio',
                    'excesso_sistema_MW_medio', 'restricao_operativa_MW_medio', 'cmo_sin_ponderado_quando_excesso'])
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
    with open(os.path.join(saida, 'somas_responsaveis.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        if lado == 'rede':
            w.writerow(['soma_codigo', 'soma', 'pct_horas_limite_superior', 'pct_horas_limite_inferior',
                        'estados_lado_preso_no_superior', 'estados_lado_preso_no_inferior',
                        'soma_sem_queda_de_preco_GWh', 'gargalo_rede_parte_soma_GWh'])
        else:
            w.writerow(['soma_codigo', 'soma', 'pct_horas_limite_superior', 'pct_horas_limite_inferior',
                        'estados_lado_preso_no_superior', 'estados_lado_preso_no_inferior',
                        'vertimento_so_pela_soma_GWh', 'gargalo_de_rede_coincidente_GWh'])
        ptdf_uf = {}
        if lado == 'rede' and Pcol is not None and Ps_n:
            # PTDF típico das usinas de cada estado (mediana; barra - média do SIN no ano), todas as fontes
            ps = Ps_soma / Ps_n
            dp = collections.defaultdict(list)
            for f_ in fontes:
                pl = PL[f_]
                cc = pl['col']
                Pp = Pcol[np.clip(cc, 0, None)]
                for i in range(len(cc)):
                    if cc[i] >= 0 and np.isfinite(Pp[i, 0]) and pl['uf'][i] in iu:
                        dp[pl['uf'][i]].append(Pp[i] - ps)
            ptdf_uf = {u: np.median(np.array(v), axis=0) for u, v in dp.items()}
        if SC:
            for j, s in enumerate(SC['somas']):
                ld = SC['lados'].get(s['codigo'], {})
                if lado == 'rede':
                    lo = ' '.join(u for u in ufs if u in ptdf_uf and ptdf_uf[u][j] >= a.ptdf_minimo)
                    ldd = ' '.join(u for u in ufs if u in ptdf_uf and ptdf_uf[u][j] <= -a.ptdf_minimo)
                else:
                    lo, ldd = ' '.join(ld.get('uf_origem', [])), ' '.join(ld.get('uf_destino', []))
                w.writerow([s['codigo'], s['nome'], round(100 * lim_h[j, 0] / n_horas, 2),
                            round(100 * lim_h[j, 1] / n_horas, 2), lo, ldd,
                            round(sum(vs_soma[f_][j] for f_ in fontes) * k_, 3),
                            round(sum(vr_soma[f_][j] for f_ in fontes) * k_, 3)])
    if lado == 'rede' and SC:
        with open(os.path.join(saida, 'somas_responsaveis_por_estado.csv'), 'w', encoding='utf-8-sig',
                  newline='') as f:
            w = csv.writer(f)
            w.writerow(['soma_codigo', 'soma', 'uf', 'ptdf_usinas_menos_sin_mediana', 'gargalo_rede_parte_soma_GWh',
                        'soma_sem_queda_de_preco_GWh'])
            for j, s in enumerate(SC['somas']):
                for i, u in enumerate(ufs):
                    g_r = sum(vr_uf[f_][j, i] for f_ in fontes) * k_
                    g_s = sum(vs_uf[f_][j, i] for f_ in fontes) * k_
                    pt = ptdf_uf[u][j] if u in ptdf_uf else float('nan')
                    if g_r > 1e-4 or g_s > 1e-4 or (pt == pt and abs(pt) >= 0.1):
                        w.writerow([s['codigo'], s['nome'], u, round(pt, 3) if pt == pt else '', round(g_r, 3),
                                    round(g_s, 3)])
    print('CSVs: classificacao_resumo, classificacao_mensal, classificacao_perfil_horario, classificacao_usinas, '
          'somas_responsaveis' + (', somas_responsaveis_por_estado' if lado == 'rede' and SC else ''))
    for f_ in fontes:
        x = tot[f_][0] * k_
        if x[0] > 0:
            print(f'  SIN, {FONTES[f_]}: {br(x[0])} GWh = gargalo de rede {br(100 * x[1] / x[0], 1)}% (das quais '
                  f'{br(100 * x[2] / x[0], 1)}% ' +
                  ('pela parte das somas de circuitos' if lado == 'rede' else 'com soma no limite e o estado do lado '
                   'preso') + ') + gargalo por '
                  f'soma de circuitos {br(100 * x[3] / x[0], 1)}% + excesso no sistema {br(100 * x[5] / x[0], 1)}% + '
                  f'restrição operativa {br(100 * x[6] / x[0], 1)}%')
    graficos(saida, a.ano)
    print(f'Fim em {time.time() - t0:.0f} s. Resultados em {saida}')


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
        g1 = sum(_v(r, 'gargalo_rede_GWh') for r in rs)
        g2 = sum(_v(r, 'gargalo_soma_circuitos_GWh') for r in rs)
        ex = sum(_v(r, 'excesso_sistema_GWh') for r in rs)
        op = sum(_v(r, 'restricao_operativa_GWh') for r in rs)
        if t <= 0:
            ax.axis('off')
            continue
        linhas = [('vertimento total', [(t, '#eb6834', 'vertimento total')]),
                  ('1ª etapa: CMO da barra x CMO do SIN\nponderado pela demanda',
                   [(g1, CLASSES[0][2], 'gargalo de rede'), (t - g1, '#e5e4df', 'sem gargalo pelo CMO')]),
                  ('2ª etapa: somas de circuitos no limite\n(para o que não é gargalo pelo CMO)',
                   [(g1, CLASSES[0][2], 'gargalo de rede'), (g2, CLASSES[1][2], 'gargalo por soma de circuitos'),
                    (ex + op, '#e5e4df', 'sem gargalo')]),
                  (f'3ª etapa: CMO do SIN no momento\n(até {lim:g} $/MWh = sobra energia)',
                   [(g1, CLASSES[0][2], 'gargalo de rede'), (g2, CLASSES[1][2], 'gargalo por soma de circuitos'),
                    (ex, CLASSES[2][2], 'excesso no sistema'), (op, CLASSES[3][2], 'restrição operativa')])]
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
                            fontsize=7.5, color='white' if k in ('rede', 'soma') else TEXTO)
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
            ax.set_title('Vertimento no ano (GWh, média dos cenários; renovável sem GD + hidrelétrico turbinável)',
                         loc='left', fontsize=10)
            ax.legend(loc='lower right', fontsize=8.5, frameon=False)
    fig.suptitle(f'Classificação do vertimento por {tipo}, {ano}: 1ª etapa CMO ponderado pela demanda, '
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
                   hatch='//' if k in ('rede', 'soma') else None)
            for i in range(len(xs)):
                if X[ch][i] > 0.09 * topo:
                    ax.text(xs[i], base[i] + X[ch][i] / 2, br(X[ch][i]), ha='center', va='center', fontsize=7,
                            color='white' if k in ('rede', 'soma') else TEXTO, fontweight='bold',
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
    fig.suptitle(f'{titulo} — vertimento {ano}: {br(tt["total_GWh"])} GWh = gargalo de rede {pc("gargalo_rede")}% + '
                 f'soma de circuitos {pc("gargalo_soma_circuitos")}% + excesso no sistema {pc("excesso_sistema")}% + '
                 f'restrição operativa {pc("restricao_operativa")}%', x=0.01, ha='left', fontsize=11.5,
                 fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(os.path.join(pasta, f'classificacao_{g}.png'), dpi=115)
    plt.close(fig)


def figura_somas(somas, saida, ano):
    rede = 'soma_sem_queda_de_preco_GWh' in somas[0]              # lado pela rede (v16_4) ou pelo estado
    c2, c1 = (('soma_sem_queda_de_preco_GWh', 'gargalo_rede_parte_soma_GWh') if rede else
              ('vertimento_so_pela_soma_GWh', 'gargalo_de_rede_coincidente_GWh'))
    rs = [r for r in somas if _n(r[c2]) > 0.01 or _n(r[c1]) > 0.01 or
          _n(r['pct_horas_limite_superior']) + _n(r['pct_horas_limite_inferior']) > 0]
    if not rs:
        return
    rs.sort(key=lambda r: _n(r[c2]) + 1e-3 * _n(r[c1]))
    y = np.arange(len(rs))
    nomes = [r['soma'] for r in rs]
    fig, axs = plt.subplots(1, 2, figsize=(16, 0.42 * len(rs) + 2.6), gridspec_kw=dict(width_ratios=[1.5, 1]))
    ax = axs[0]
    v2 = np.array([_n(r[c2]) for r in rs])
    v1 = np.array([_n(r[c1]) for r in rs])
    if rede:
        ax.barh(y + 0.2, v2, height=0.38, color=CLASSES[1][2],
                label='soma segurando a usina, sem queda do CMO da barra (roxo)')
        ax.barh(y - 0.2, v1, height=0.38, color='#9b2a7e',
                label='parte da soma no gargalo de rede (custo da soma x PTDF; vinho)')
    else:
        ax.barh(y + 0.2, v2, height=0.38, color=CLASSES[1][2], label='só pela soma de circuitos (o CMO não separou)')
        ax.barh(y - 0.2, v1, height=0.38, color=CLASSES[0][2], label='gargalo de rede (CMO) na mesma hora')
    for i in range(len(rs)):
        ax.text(v2[i], i + 0.2, f' {br(v2[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
        ax.text(v1[i], i - 0.2, f' {br(v1[i], 1)}', va='center', fontsize=7.5, color=TEXTO2)
    ax.set_yticks(y, [f'{n}  ({r["estados_lado_preso_no_superior"] or "-"})' for n, r in zip(nomes, rs)], fontsize=8)
    if rede:
        ax.set_xlabel('GWh no ano (média dos cenários); entre parênteses, os estados cujas usinas ficam atrás da soma '
                      'pela rede (PTDF)')
        ax.set_title('Vertimento atribuído a cada soma (pela rede: custo marginal da soma x PTDF da barra da usina)',
                     loc='left', fontsize=10)
    else:
        ax.set_xlabel('GWh no ano (média dos cenários), estados do lado preso nas horas em que a soma está no limite')
        ax.set_title('Vertimento dos estados do lado preso com a soma no limite (coincidência)', loc='left',
                     fontsize=10)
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
