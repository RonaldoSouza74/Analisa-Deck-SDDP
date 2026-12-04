"""Conferência no deck: os circuitos de cada soma de circuitos cortam a rede em dois lados?

Rede de 1/1 do ano: linhas (dcirc/mcirc/circstatus), trafos (dtrans/mtrans/transtatus), capacitores série
(dseriescap/mseriescap), elos CC (ddcline/mdcline) e conversores LCC/VSC (dcnvlcc/mcnvlcc, dcnvvsc/mcnvvsc)
ligando a barra CC à barra CA. Para cada soma: tira da rede os circuitos dela e vê se alguma ponta de
origem continua ligada a alguma ponta de destino por outro caminho.

Uso: python corte_somas.py <pasta do deck> <pasta das tabelas> <pasta dos scripts> <saída> [--ano 2026]
"""
import collections
import csv
import datetime
import os
import sys

caso, tabelas, scripts, saida = sys.argv[1:5]
ano = int(sys.argv[sys.argv.index('--ano') + 1]) if '--ano' in sys.argv else 2026
sys.path.insert(0, scripts)
from gargalo_linhas import circuitos_do_ano                                     # noqa: E402
from limites_uf import situacao, em_operacao, ler                                # noqa: E402
from somas_circuitos import ler_somas, ler_membros, cadastro, descrever_membros   # noqa: E402

data = datetime.date(ano, 1, 1)
os.makedirs(saida, exist_ok=True)


def tab(nome):
    with open(os.path.join(tabelas, nome), encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


# ---------------------------------------------------------------- rede do ano
arestas = []                       # (id, nó a, nó b, descrição)
circ = circuitos_do_ano(caso, ano)
for (tipo, nome), e in circ.items():
    if e['opera']:
        arestas.append(((8 if tipo == 'linha' else 9, e['codigo']), ('A', e['de']), ('A', e['para']), f'{tipo} {nome}'))


def com_mod(base, mod, i_ex, i_des, i_ex_m, i_des_m, i_de=2, i_para=3, i_de_m=5, i_para_m=6):
    """Elementos de um .dat base + modificações até a data: {código: (de, para, opera, nome)}."""
    el = {}
    if os.path.exists(os.path.join(caso, base)):
        for r in ler(os.path.join(caso, base)):
            el[int(r[0])] = [int(r[i_de]), int(r[i_para]), int(r[i_ex] or 0), int(r[i_des] or 0), r[1].strip()]
    if os.path.exists(os.path.join(caso, mod)):
        for r in sorted(ler(os.path.join(caso, mod)), key=lambda r: (int(r[2]), int(r[1]), int(r[0]))):
            if datetime.date(int(r[2]), int(r[1]), int(r[0])) > data:
                continue
            e = el.setdefault(int(r[3]), [0, 0, 1, 0, r[4].strip()])
            e[:4] = [int(r[i_de_m]), int(r[i_para_m]), int(r[i_ex_m] or 0), int(r[i_des_m] or 0)]
    return {k: (v[0], v[1], v[2] == 0 and v[3] == 0, v[4]) for k, v in el.items()}


st_sc = situacao(os.path.join(caso, 'seriescapstatus_b004m.dat'), data)
for k, (de, pa, op, nm) in com_mod('dseriescap.dat', 'mseriescap.dat', 5, 6, 7, 8).items():
    if op and em_operacao(st_sc, k):
        arestas.append((('cs', k), ('A', de), ('A', pa), f'cap. série {nm}'))
st_dc = situacao(os.path.join(caso, 'dclinestatus_b004m.dat'), data)
for k, (de, pa, op, nm) in com_mod('ddcline.dat', 'mdcline.dat', 5, 6, 7, 8).items():
    if op and em_operacao(st_dc, k):
        arestas.append(((19, k), ('D', de), ('D', pa), f'elo CC {nm}'))
for base, mod, ie, idd, iem, idm, st in (('dcnvlcc.dat', 'mcnvlcc.dat', 8, 9, 8, 9, 'cnvlccstatus_b004m.dat'),
                                          ('dcnvvsc.dat', 'mcnvvsc.dat', 7, 8, 8, 9, 'cnvvscstatus_b004m.dat')):
    s_ = situacao(os.path.join(caso, st), data)
    for k, (ac, dc, op, nm) in com_mod(base, mod, ie, idd, iem, idm).items():
        if op and em_operacao(s_, k):
            arestas.append((('cv', base, k), ('A', ac), ('D', dc), f'conversor {nm}'))

barras = {('A' if b['rede'] == 'CA' else 'D', int(b['codigo'])): b for b in tab('barras_uf.csv')}
viz = collections.defaultdict(list)
for i, (_, a, b, _) in enumerate(arestas):
    viz[a].append((b, i))
    viz[b].append((a, i))
nos = set(barras) | set(viz)


def componentes(fora):
    comp, n = {}, 0
    for s in nos:
        if s in comp:
            continue
        comp[s] = n
        pilha = [s]
        while pilha:
            x = pilha.pop()
            for y, i in viz.get(x, ()):
                if i not in fora and y not in comp:
                    comp[y] = n
                    pilha.append(y)
        n += 1
    return comp


base_comp = componentes(set())
tam = collections.Counter(base_comp.values())
principal = tam.most_common(1)[0][0]

# ---------------------------------------------------------------- usinas
GD = {'GD Solar', 'Outras GD'}
usinas = [(u['nome_usina'], ('A', int(u['barra'])), u['uf_barra'], u['tecnologia'])
          for u in tab('usinas_renovaveis_uf.csv') if u['tecnologia'] not in GD and u['barra']]
conex = tab('conexoes_usinas_uf.csv')
for c in conex:
    if c['tipo_usina'] == 'H' and c['barra']:
        usinas.append((c['nome_usina'], ('A', int(c['barra'])), c['uf'], 'Hidrelétrica'))

# ---------------------------------------------------------------- somas
somas = ler_somas(caso)
membros = ler_membros(caso)
por_cod, ca, cc = cadastro(caso, ano, tabelas)
_, lados = descrever_membros(somas, membros, por_cod, ca, cc)
idx_aresta = collections.defaultdict(list)
for i, (ident, _, _, _) in enumerate(arestas):
    idx_aresta[ident].append(i)


def caminho(comp_fora, origens, destinos, fora):
    """Um caminho (lista de descrições de circuitos) de uma ponta de origem até uma de destino sem a soma."""
    alvo = set(destinos)
    pai = {o: None for o in origens}
    fila = collections.deque(origens)
    while fila:
        x = fila.popleft()
        if x in alvo:
            out = []
            while pai[x] is not None:
                x, i = pai[x]
                out.append(arestas[i][3])
            return out[::-1]
        for y, i in viz.get(x, ()):
            if i not in fora and y not in pai:
                pai[y] = (x, i)
                fila.append(y)
    return []


def nome_b(n):
    b = barras.get(n)
    return f"{b['nome']} ({b['uf']})" if b else str(n)


res, det, caminhos = [], [], []
for s in somas:
    cod = s['codigo']
    fora, ori, des, fora_op = set(), [], [], 0
    for c_, tp, coef in membros.get(cod, []):
        ids = idx_aresta.get((tp, c_), [])
        if not ids:
            fora_op += 1
            continue
        for i in ids:
            fora.add(i)
            _, a, b, _ = arestas[i]
            (o, d) = (a, b) if coef > 0 else (b, a)
            ori.append(o)
            des.append(d)
    comp = componentes(fora)
    co, cd = {comp[o] for o in ori}, {comp[d] for d in des}
    corta = not (co & cd)
    lado_o = {n for n, k in comp.items() if k in co and k not in cd}
    lado_d = {n for n, k in comp.items() if k in cd and k not in co}
    # tamanho dos lados (barras)
    l = lados.get(cod, {})
    uf_o, uf_d = set(l.get('uf_origem', [])), set(l.get('uf_destino', []))
    cont = collections.Counter()
    por_uf = collections.defaultdict(collections.Counter)
    for nome, nb, uf, tec in usinas:
        rede = 'origem' if nb in lado_o else ('destino' if nb in lado_d else 'ligado aos dois' if not corta else 'fora')
        estado = 'origem' if uf in uf_o else ('destino' if uf in uf_d else 'nenhum')
        cont[(rede, estado)] += 1
        por_uf[uf][(rede, estado)] += 1
    linha = dict(soma_codigo=cod, soma=s['nome'], circuitos=len(membros.get(cod, [])),
                 circuitos_fora_de_operacao=fora_op, corta_a_rede='sim' if corta else 'não',
                 barras_lado_origem=len(lado_o), barras_lado_destino=len(lado_d),
                 estados_origem_regra_atual=' '.join(sorted(uf_o)), estados_destino_regra_atual=' '.join(sorted(uf_d)))
    if corta:
        n_o = sum(v for (r, e), v in cont.items() if r == 'origem')
        linha.update(usinas_lado_origem_rede=n_o,
                     usinas_lado_origem_rede_e_estado=cont[('origem', 'origem')],
                     usinas_origem_so_pela_rede=n_o - cont[('origem', 'origem')],
                     usinas_origem_so_pelo_estado=sum(v for (r, e), v in cont.items() if e == 'origem' and r != 'origem'),
                     usinas_lado_destino_rede=sum(v for (r, e), v in cont.items() if r == 'destino'),
                     usinas_destino_so_pelo_estado=sum(v for (r, e), v in cont.items() if e == 'destino' and r != 'destino'))
        for uf, c in sorted(por_uf.items()):
            for (r, e), v in sorted(c.items()):
                det.append(dict(soma=s['nome'], uf=uf, lado_pela_rede=r, lado_pelo_estado=e, usinas=v))
    else:
        cam = caminho(comp, ori, des, fora)
        linha['caminho_paralelo_circuitos'] = len(cam)
        caminhos.append((s['nome'], cam))
    res.append(linha)

cab = list(dict.fromkeys(k for r in res for k in r))
with open(os.path.join(saida, 'corte_somas_resumo.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, cab)
    w.writeheader()
    w.writerows(res)
with open(os.path.join(saida, 'corte_somas_usinas_por_estado.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.DictWriter(f, ['soma', 'uf', 'lado_pela_rede', 'lado_pelo_estado', 'usinas'])
    w.writeheader()
    w.writerows(det)
with open(os.path.join(saida, 'corte_somas_caminhos.txt'), 'w', encoding='utf-8') as f:
    for nome, cam in caminhos:
        f.write(f'{nome}: {len(cam)} circuitos no caminho paralelo (sem passar pela soma)\n')
        for c_ in cam:
            f.write(f'    {c_}\n')

print(f'Rede de 1/1/{ano}: {len(nos)} nós, {len(arestas)} ramos; {len(tam)} ilhas sem tirar nada '
      f'(maior com {tam[principal]} nós)')
print(f'Usinas analisadas (renováveis sem GD + hidrelétricas): {len(usinas)}')
for r in res:
    print(r)
