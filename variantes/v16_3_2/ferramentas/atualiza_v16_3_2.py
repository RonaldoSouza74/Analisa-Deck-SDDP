"""Atualiza a apresentação do usuário (42 slides) com os resultados da v16_3_2, sem mudar layout nem slides.
- Figuras: troca a imagem (mesmo tamanho em pixels) pela nova; funis e balanço: recorta de novo.
- Tabelas e gráficos nativos: recalcula com os CSVs novos e escreve no lugar (mesma formatação).
- Mensagens e notas com números: reescreve.
"""
import collections
import csv
import hashlib
import io
import os

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData

ARQ = r"C:\Estudo Curtailment\Apresentação Resultados 2036.pptx"
R1 = r"C:\Estudo Curtailment\PDE_2036_Ano_2036\resultados_uf_v16_3_1"
R2 = r"C:\Estudo Curtailment\PDE_2036_Ano_2036\resultados_uf"
MESES = [1, 7, 9, 11]
NOME_MES = {1: "Janeiro", 7: "Julho", 9: "Setembro", 11: "Novembro"}
ABR = {m: NOME_MES[m][:3].lower() for m in MESES}
RALTO = {"SLUZI-UFV034", "ALT12BUFV034", "ALTB31UFV034", "ALTB11UFV034", "ALT12AUFV034"}
SEM_TIPOS = ("separação de preço sem limite no deck", "diferença de preço por perdas (sem separação)",
             "gargalo sem elemento identificado")
DIAS = {1: 31, 7: 31, 9: 30, 11: 30}
log = []


def ler(rel, base=R2):
    with open(os.path.join(base, rel), encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def f(x):
    return float(x or 0)


def num(x, c=0):
    return f"{x:,.{c}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------------------------------------------------------- dados novos
cls = {(r["tipo"], r["grupo"], r["fonte"]): r for r in ler("classificacao_vertimento/classificacao_resumo.csv")}
REN, HID = cls[("SIN", "SIN", "ren")], cls[("SIN", "SIN", "hid")]
EL = [r for r in ler("motivo_restricao/motivo_restricao_elementos.csv") if r["tipo_grupo"] == "SIN"]
el_ano = {r["elemento"]: r for r in EL}
EMH = collections.defaultdict(dict)
EL_INFO = {}
for r in ler("motivo_restricao/motivo_restricao_elementos_mes_hora.csv"):
    EMH[(r["mes"], r["periodo"])][r["elemento"]] = (f(r["MWmed_atribuido"]), f(r["pct_horas_no_limite_separando_precos"]))
    EL_INFO[r["elemento"]] = r
PH_ANO = {r["nome"]: f(r["pct_horas_no_limite"]) for r in ler("mapas_rede/circuitos_mapa.csv")}
CMH = {}
for r in ler("classificacao_vertimento/classificacao_mes_hora.csv"):
    if r["tipo"] == "SIN":
        CMH[(r["fonte"], int(r["mes"]), r["hora"])] = r


def eh_sem(nome):
    i = EL_INFO.get(nome) or el_ano.get(nome) or {}
    return i.get("tipo_elemento", "") in SEM_TIPOS


def sem_mw(mes, per):
    return sum(v for n, (v, _) in EMH[(mes, per)].items() if eh_sem(n))


def sem_partes_ano():
    sep = sum(f(r["MWmed"]) for r in EL if r["tipo_elemento"].startswith("separação"))
    per = sum(f(r["MWmed"]) for r in EL if r["tipo_elemento"].startswith("diferença"))
    out = sum(f(r["MWmed"]) for r in EL if r["tipo_elemento"].startswith("gargalo sem"))
    return sep, per, out


def info_el(n):
    i = EL_INFO.get(n) or el_ano.get(n) or {}
    ufs = "-".join(sorted({i.get("uf_de", ""), i.get("uf_para", "")} - {""})) or "-"
    tipo = i.get("tipo_elemento", "").replace("soma de circuitos (intercâmbio)", "soma de circuitos") \
        .replace(" (radial, só geração)", "")
    return tipo, ufs


def rotulo_el(n):
    tipo, ufs = info_el(n)
    if tipo.startswith("soma"):
        return "Soma " + n
    pre = "TR" if "transformador" in tipo else "LT"
    return f"{pre} {n.replace(' 01', '').replace(' 02', ' (2)')} ({ufs})"


def ranking(mes, per, k):
    d = EMH[(mes, per)]
    return [n for n, (v, _) in sorted(d.items(), key=lambda kv: -kv[1][0]) if not eh_sem(n) and v >= 0.05][:k]


# ---------------------------------------------------------------- utilidades pptx
def texto(shape, novo):
    """Troca o texto mantendo a formatação do primeiro run de cada parágrafo (parágrafos -> linhas)."""
    tf = shape.text_frame
    linhas = novo if isinstance(novo, list) else [novo]
    ps = list(tf.paragraphs)
    for i, ln in enumerate(linhas):
        if i < len(ps):
            p = ps[i]
        else:
            p = copy_par(tf, ps[-1])
        partes = ln if isinstance(ln, list) else [(ln, None)]
        runs = p.runs
        while len(runs) < len(partes):
            runs[-1]._r.addnext(__import__("copy").deepcopy(runs[-1]._r))
            runs = p.runs
        for r, (t, b) in zip(runs, partes):
            r.text = t
            if b is not None:
                r.font.bold = b
        for r in p.runs[len(partes):]:
            r._r.getparent().remove(r._r)
    for p in list(tf.paragraphs)[len(linhas):]:
        p._p.getparent().remove(p._p)


def copy_par(tf, p_modelo):
    import copy
    novo = copy.deepcopy(p_modelo._p)
    tf._txBody.append(novo)
    return tf.paragraphs[-1]


def cel(c, t):
    p = c.text_frame.paragraphs[0]
    if p.runs:
        p.runs[0].text = t
        for r in p.runs[1:]:
            r._r.getparent().remove(r._r)
    else:
        p.text = t


def shape(slide, nome):
    for sh in slide.shapes:
        if sh.name == nome:
            return sh
    return None


def troca_imagem(pic, novo_bytes):
    pic.image  # garante que é imagem
    part = pic.part.related_part(pic._element.blip_rId)
    part._blob = novo_bytes


def recorte(rel, box):
    im = Image.open(os.path.join(R2, rel))
    l, t, r, b = box
    im = im.crop((l, t, r or im.width, b or im.height))
    bio = io.BytesIO()
    im.save(bio, format="PNG")
    return bio.getvalue()


prs = Presentation(ARQ)
S = list(prs.slides)
assert len(S) == 42, len(S)

# ---------------------------------------------------------------- 1. figuras
mapa = {}
for fpath in __import__("glob").glob(R1 + r"\**\*.png", recursive=True):
    mapa.setdefault(hashlib.md5(open(fpath, "rb").read()).hexdigest(), fpath[len(R1) + 1:])
RECORTES = {2: ("classificacao_vertimento/funil_SIN.png", (0, 70, None, 640)),
            3: ("classificacao_vertimento/funil_SIN.png", (0, 640, None, 1170)),
            4: ("classificacao_vertimento/funil_SIN.png", (0, 1170, None, None)),
            21: ("balanco_sin/balanco_SIN.png", (0, 70, None, 580))}
n_img = n_igual = 0
for i, s in enumerate(S, 1):
    for sh in s.shapes:
        if sh.shape_type != 13:
            continue
        h = hashlib.md5(sh.image.blob).hexdigest()
        if h in mapa:
            novo = open(os.path.join(R2, mapa[h]), "rb").read()
        elif i in RECORTES:
            novo = recorte(*RECORTES[i])
        else:
            log.append(f"slide {i}: imagem sem origem conhecida, mantida")
            continue
        if novo == sh.image.blob:
            n_igual += 1
            continue
        troca_imagem(sh, novo)
        n_img += 1
log.append(f"figuras trocadas: {n_img}; iguais (sem mudança): {n_igual}")

# ---------------------------------------------------------------- 2. funis (slides 2 e 3)
tot_r = f(REN["total_GWh"])
texto(shape(S[1], "Mensagem"), f"Excesso no sistema: {num(f(REN['excesso_sistema_GWh']))} GWh; gargalo de rede: "
                               f"{num(f(REN['gargalo_rede_GWh']))} GWh; por soma de circuitos: "
                               f"{num(f(REN['gargalo_soma_circuitos_GWh']))} GWh")
us14 = ler("classificacao_vertimento/classificacao_usinas.csv")
usinas_ralto = {x["usina"] for x in ler("motivo_restricao/motivo_restricao_usinas.csv") if x["barra"] in RALTO}
ralto_rede = sum(f(x["gargalo_rede_GWh"]) for x in us14 if x["usina"] in usinas_ralto and x["fonte"] == "ren")
pct_ralto = 100 * ralto_rede / f(REN["gargalo_rede_GWh"])
texto(shape(S[1], "Notas"), [
    [("Atenção: ", True), (f"{num(ralto_rede)} GWh ({num(pct_ralto)}%) do gargalo de rede vêm de 15 usinas solares do "
                           f"complexo RALTO (PB), que no SDDP ficam com CMO de −10 $/MWh sem nenhum circuito no limite: "
                           f"separação de preço sem limite no deck, a conferir (ver slide 8).", False)],
    [("Restrição operativa (" + num(f(REN["restricao_operativa_GWh"])) + " GWh, "
      + num(100 * f(REN["restricao_operativa_GWh"]) / tot_r, 2) + "%): ", True),
     ("nas renováveis é uma classe residual (corte sem gargalo com CMO do SIN alto) e não indica uma regra operativa "
      "específica; só nas hidrelétricas ela tem causa no deck (defluência mínima, restrições genéricas, reserva).", False)]])
texto(shape(S[2], "Mensagem"), f"Gargalo de rede {num(f(HID['gargalo_rede_GWh']))} GWh e restrição operativa "
                               f"{num(f(HID['restricao_operativa_GWh']))} GWh pesam mais que no renovável")

# ---------------------------------------------------------------- 3. tabela do ano (slide 6)
s6 = S[5]
tb = [sh for sh in s6.shapes if sh.has_table][0].table
nlin = len(tb.rows) - 1
nomes = [r["elemento"] for r in EL if not eh_sem(r["elemento"])]
for p in ("13h", "19h"):
    for n in ranking("ano", p, 8):
        if n not in nomes:
            nomes.append(n)
nomes = sorted(nomes, key=lambda n: -f(el_ano.get(n, {}).get("MWmed", 0)))[:nlin]
for i, n in enumerate(nomes, 1):
    r = el_ano.get(n) or {}
    tipo, ufs = info_el(n)
    v13 = EMH[("ano", "13h")].get(n, (0, 0))[0]
    v19 = EMH[("ano", "19h")].get(n, (0, 0))[0]
    ph = PH_ANO.get(n)
    for j, t in enumerate([n, tipo, ufs, num(f(r.get("MWmed", 0)), 1), num(f(r.get("GWh", 0))), num(v13, 1),
                           num(v19, 1), "-" if ph is None else num(ph, 1)]):
        cel(tb.cell(i, j), t)
sep, per, out = sem_partes_ano()
texto(shape(s6, "TextBox 11"), "MW médio de vertimento renovável atribuído a cada elemento (etapa 20); fora da tabela: "
      f"sem restrição no limite ({num(sep + per + out)} MW médios no ano: separação de preço sem limite no deck "
      f"{num(sep)}, quase toda o complexo RALTO, ver slide 8; perdas {num(per)}). % h limite = % das horas do ano no "
      "limite separando preços.")
l13, l19 = ranking("ano", "13h", 2), ranking("ano", "19h", 3)
texto(shape(s6, "Mensagem"), f"{rotulo_el(nomes[0])} é o maior elemento; na hora 13 lideram "
                             f"{rotulo_el(l13[0])} e {rotulo_el(l13[1])}; na hora 19, {rotulo_el(l19[0])}")

# ---------------------------------------------------------------- 4. matriz mês a mês (slide 7)
s7 = S[6]
tb = [sh for sh in s7.shapes if sh.has_table][0].table
nl = len(tb.rows) - 2                       # última linha = sem restrição no limite
mx = collections.defaultdict(float)
for m in range(1, 13):
    for n, (v, _) in EMH[(str(m), "mes")].items():
        if not eh_sem(n):
            mx[n] = max(mx[n], v)
top10 = nomes[:10]
nomes_mx = sorted(set(top10) | {n for n, v in sorted(mx.items(), key=lambda kv: -kv[1])[:nl]},
                  key=lambda n: -f(el_ano.get(n, {}).get("MWmed", 0)))[:nl]
vmax = max(EMH[(str(m), "mes")].get(n, (0, 0))[0] for m in range(1, 13) for n in nomes_mx) or 1


def tom(v):
    from pptx.dml.color import RGBColor
    k = min(1.0, (v / vmax) ** 0.5) if v > 0 else 0.0
    base, alvo = (0xFF, 0xFF, 0xFF), (0xC0, 0x2A, 0x2A)
    return RGBColor(*[int(b + (a - b) * k) for b, a in zip(base, alvo)]), k


from pptx.dml.color import RGBColor  # noqa: E402
for i, n in enumerate(nomes_mx, 1):
    tipo, ufs = info_el(n)
    cel(tb.cell(i, 0), ("Soma " + n) if tipo.startswith("soma") else n)
    cel(tb.cell(i, 1), ufs)
    for j, m in enumerate(range(1, 13), 2):
        v = EMH[(str(m), "mes")].get(n, (0, 0))[0]
        c = tb.cell(i, j)
        cel(c, num(v, 1) if v >= 0.05 else "–")
        fundo, k = tom(v)
        c.fill.solid()
        c.fill.fore_color.rgb = fundo
        r0 = c.text_frame.paragraphs[0].runs[0]
        r0.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if k > 0.55 else RGBColor(0x40, 0x40, 0x40)
        r0.font.bold = k > 0.55
    cel(tb.cell(i, 14), num(f(el_ano.get(n, {}).get("MWmed", 0)), 1))
i = len(tb.rows) - 1
cel(tb.cell(i, 0), "Sem restrição no limite (RALTO e perdas)")
for j, m in enumerate(range(1, 13), 2):
    cel(tb.cell(i, j), num(sem_mw(str(m), "mes")))
cel(tb.cell(i, 14), num(sep + per + out))
texto(shape(s7, "Nota RALTO"), [[("Atenção: ", True),
      ("a última linha (sem restrição no limite) é quase toda o complexo RALTO (PB), separação de preço sem limite "
       "no deck (ver slide 8); o resto é diferença de preço por perdas.", False)]])

# ---------------------------------------------------------------- 5. slide 8 (RALTO)
s8 = S[7]
texto(shape(s8, "Título"), "SEPARAÇÃO DE PREÇO SEM LIMITE NO DECK: COMPLEXO SOLAR RALTO (PB)")
bar = {r["nome_barra"]: r for r in ler("mapas_rede/barras_vertimento_mapa.csv") if r["fonte"] == "ren"}
tot_v = sum(f(bar[b]["total_GWh"]) for b in RALTO)
texto(shape(s8, "Mensagem"), f"{num(ralto_rede)} GWh de gargalo de rede ({num(pct_ralto)}% do renovável) em 15 usinas "
                             "que, no SDDP, parecem desligadas da rede")
t1, t2 = [sh.table for sh in s8.shapes if sh.has_table]
ordem = ["SLUZI-UFV034", "ALT12BUFV034", "ALTB31UFV034", "ALTB11UFV034", "ALT12AUFV034"]
for i, b in enumerate(ordem, 1):
    cel(t1.cell(i, 2), num(f(bar[b]["total_GWh"]), 1))
    cel(t1.cell(i, 3), num(f(bar[b]["gargalo_rede_GWh"]), 1))
cel(t1.cell(6, 2), num(tot_v, 1))
cel(t1.cell(6, 3), num(sum(f(bar[b]["gargalo_rede_GWh"]) for b in RALTO), 1))
um = ler("classificacao_vertimento/classificacao_usinas_mes.csv")
part = {}
for per_ in ("mes", "13h", "19h"):
    for m in MESES:
        sel = [x for x in um if x["fonte"] == "ren" and x["periodo"] == per_ and x["mes"] == str(m)]
        t = sum(f(x["gargalo_rede_GWh"]) for x in sel)
        rr = sum(f(x["gargalo_rede_GWh"]) for x in sel if x["usina"] in usinas_ralto)
        part[(per_, m)] = 100 * rr / t if t > 0 else 0.0
    sel = [x for x in um if x["fonte"] == "ren" and x["periodo"] == per_]
    t = sum(f(x["gargalo_rede_GWh"]) for x in sel)
    rr = sum(f(x["gargalo_rede_GWh"]) for x in sel if x["usina"] in usinas_ralto)
    part[(per_, "ano")] = 100 * rr / t if t > 0 else 0.0
for i, per_ in enumerate(("mes", "13h", "19h"), 1):
    for j, m in enumerate(MESES + ["ano"], 1):
        cel(t2.cell(i, j), f"{num(part[(per_, m)])}%")
rod = shape(s8, "Rodapé")
texto(rod, [[("Próximo passo: ", True), ("conferir no deck a conexão das UFVs de Santa Luzia/Alto Branco à SE RALTO "
                                         "500 kV. Na v16_3_2 o vertimento desse complexo aparece na etapa 20 como "
                                         "\"separação de preço sem limite no deck\", com o nome dos ramos do trafo "
                                         "onde o preço separa (ALTT12/ALTT13, ALTT13/ALTT14, ALTT32/ALTT33).", False)],
            [("Fontes: cmgbus e transformer_flow do SDDP (estágios jul e set, cenários 1 e 2); dcirc.dat/dtrans.dat; "
              "classificacao_usinas_mes.csv; barras_vertimento_mapa.csv.", None)]])

# ---------------------------------------------------------------- 6. gráficos por hora (slides 9 e 10)
for idx, h in ((8, "13h"), (9, "19h")):
    s = S[idx]
    ch = [sh for sh in s.shapes if sh.has_chart][0].chart
    tot = collections.defaultdict(float)
    for m in MESES:
        for n, (v, _) in EMH[(str(m), h)].items():
            if not eh_sem(n):
                tot[n] += v
    top = [n for n, v in sorted(tot.items(), key=lambda kv: -kv[1]) if v > 0.05][:10]
    cd = CategoryChartData()
    cd.categories = list(reversed([rotulo_el(n) for n in top]))
    for m in MESES:
        cd.add_series(NOME_MES[m], list(reversed([EMH[(str(m), h)].get(n, (0, 0))[0] for n in top])))
    ch.replace_data(cd)
    lider = top[0]
    m_max = max(MESES, key=lambda m: EMH[(str(m), h)].get(lider, (0, 0))[0])
    texto(shape(s, "Mensagem"), f"{rotulo_el(lider)} é o maior, com pico em {NOME_MES[m_max].lower()} "
                                f"({num(EMH[(str(m_max), h)][lider][0], 1)} MW médios)")
    texto(shape(s, "TextBox 11"), "MW médio atribuído na hora (média dos dias do mês e dos cenários). Sem restrição no "
          "limite (RALTO e perdas), fora do gráfico: " + "; ".join(f"{ABR[m]} {num(sem_mw(str(m), h))}" for m in MESES)
          + " MW médios.")
nr = shape(S[8], "Nota RALTO")
if nr is not None:
    pc = [part[("13h", m)] for m in MESES]
    texto(nr, [[("Atenção: ", True), (f"na hora 13, o complexo RALTO (PB) responde por {num(pc[0])}% (jan), "
                                      f"{num(pc[1])}% (jul), {num(pc[2])}% (set) e {num(pc[3])}% (nov) do gargalo de "
                                      "rede renovável; no gráfico ele está fora, como separação de preço sem limite "
                                      "(ver slide 8).", False)]])

# ---------------------------------------------------------------- 7. meses: mapas (msg) e tabelas
for k, m in enumerate(MESES):
    s_map, s_tab = S[10 + 2 * k], S[11 + 2 * k]
    e13, e19 = ranking(str(m), "13h", 1), ranking(str(m), "19h", 1)
    texto(shape(s_map, "Mensagem"), f"Maior elemento na hora 13: {rotulo_el(e13[0])} "
                                    f"({num(EMH[(str(m), '13h')][e13[0]][0], 1)} MW médios); na hora 19: "
                                    f"{rotulo_el(e19[0])} ({num(EMH[(str(m), '19h')][e19[0]][0], 1)})")
    tb = [sh for sh in s_tab.shapes if sh.has_table][0].table
    nlin = len(tb.rows) - 1
    dm = EMH[(str(m), "mes")]
    rank = ranking(str(m), "mes", 40)
    for p in ("13h", "19h"):
        for n in ranking(str(m), p, 5):
            if n not in rank:
                rank.append(n)
    rank = sorted(rank, key=lambda n: -dm.get(n, (0, 0))[0])[:nlin]
    for i in range(1, nlin + 1):
        if i <= len(rank):
            n = rank[i - 1]
            tipo, ufs = info_el(n)
            v, ph = dm.get(n, (0, 0))
            vals = [n, tipo, ufs, num(v, 1), num(v * 24 * DIAS[m] / 1000, 1),
                    num(EMH[(str(m), "13h")].get(n, (0, 0))[0], 1), num(EMH[(str(m), "19h")].get(n, (0, 0))[0], 1),
                    "-" if tipo.startswith("soma") else num(ph, 1)]
        else:
            vals = [""] * 8
        for j, t in enumerate(vals):
            cel(tb.cell(i, j), t)
    texto(shape(s_tab, "Mensagem"), f"No mês: {rotulo_el(rank[0])}; na hora 13: {rotulo_el(e13[0])}; na hora 19: "
                                    f"{rotulo_el(e19[0])}")
    texto(shape(s_tab, "TextBox 11"), "MW médio atribuído no mês (todas as horas), na hora 13 e na hora 19; GWh = no "
          f"mês inteiro. Fora da tabela: sem restrição no limite, RALTO e perdas ({num(sem_mw(str(m), 'mes'))} MW médios "
          "no mês). % h limite = % das horas do mês no limite separando preços.")

# ---------------------------------------------------------------- 8. classes nos meses (slide 23)
s23 = S[22]
CL = [("Gargalo de conexão", "gargalo_conexao"), ("Gargalo de rede", "gargalo_rede"),
      ("Soma de circuitos", "gargalo_soma_circuitos"), ("Excesso no sistema", "excesso_sistema"),
      ("Restrição operativa", "restricao_operativa")]
cats = [f"{ABR[m]} {h}h" for m in MESES for h in ("13", "19")]
for sh, fonte in zip([x for x in s23.shapes if x.has_chart], ("ren", "hid")):
    cd = CategoryChartData()
    cd.categories = cats
    for nome, k in CL:
        cd.add_series(nome, [f(CMH[(fonte, m, h)][k + "_MW_medio"]) for m in MESES for h in ("13", "19")])
    sh.chart.replace_data(cd)

# ---------------------------------------------------------------- 9. tipo de curtailment por mês (33 a 36)
for k, m in enumerate(MESES):
    c13, c19 = CMH[("ren", m, "13")], CMH[("ren", m, "19")]
    texto(shape(S[32 + k], "Mensagem"),
          f"Hora 13: gargalo de rede {num(f(c13['gargalo_rede_MW_medio']))}, soma de circuitos "
          f"{num(f(c13['gargalo_soma_circuitos_MW_medio']))}, excesso {num(f(c13['excesso_sistema_MW_medio']))} MW "
          f"médios; hora 19: gargalo de rede {num(f(c19['gargalo_rede_MW_medio']))}, conexão "
          f"{num(f(c19['gargalo_conexao_MW_medio']))}")
s28 = shape(S[27], "Nota RALTO")
if s28 is not None:
    texto(s28, [[("Atenção: ", True), ("na hora 13, a parte vermelha (gargalo de rede) da PB é quase toda o complexo "
                                       "RALTO, separação de preço sem limite no deck (ver slide 8); a parte roxa (soma "
                                       "de circuitos) do NE é a EXPNE e a NE→SE. Na hora 19 o complexo não verte.", False)]])

prs.save(ARQ)
log.append("gravado")
print("\n".join(log))
print(f"RALTO: {ralto_rede:.1f} GWh de gargalo de rede = {pct_ralto:.1f}% ; partes hora 13: "
      + ", ".join(f"{m}:{part[('13h', m)]:.0f}%" for m in MESES))
