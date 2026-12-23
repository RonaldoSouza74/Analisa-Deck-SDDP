"""Apresentação de resultados de 2036 (PDE 2036), no estilo da comparativa 2030 x 2036.

Só o ano de 2036 (v16_3_1, CMO do SIN ponderado pela carga, sem as áreas isoladas), com a parte horária:
hora 13 (das 12h às 13h) e hora 19 (das 18h às 19h), no ano e nos meses de janeiro, julho, setembro e novembro.
Figuras do resultados_uf e gráficos/tabelas nativos do PowerPoint com os números dos CSVs.
Uso: python build_2036.py
"""
import copy
import csv
import os
from collections import defaultdict

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_LABEL_POSITION
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Pt

MODELO = r"C:\Estudo Curtailment\Apresentação Resultados2026.pptx"
SAIDA = r"C:\Estudo Curtailment\Apresentação Resultados 2036.pptx"
RES = r"C:\Estudo Curtailment\PDE_2036_Ano_2036\resultados_uf"
TMP = os.path.join(os.environ.get("TEMP", "."), "resultados_2036")
os.makedirs(TMP, exist_ok=True)

MESES = [1, 7, 9, 11]
NOME_MES = {1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril", 5: "Maio", 6: "Junho", 7: "Julho",
            8: "Agosto", 9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro"}
ABR = {m: NOME_MES[m][:3].lower() for m in NOME_MES}
HORAS = ["13", "19"]
DESC_H = {"13": "hora 13 (12h–13h)", "19": "hora 19 (18h–19h)"}

E = 914400
SW, SH = 13.333, 7.5
COR = {"con": RGBColor(0x1B, 0xAF, 0x7A), "garg": RGBColor(0xE3, 0x4A, 0x4A), "soma": RGBColor(0x66, 0x50, 0xD8),
       "exc": RGBColor(0xB8, 0xB6, 0xA8), "op": RGBColor(0xEF, 0xA0, 0x00),
       "13": RGBColor(0xEF, 0x8A, 0x1E), "19": RGBColor(0x1F, 0x4E, 0x79),
       "ano": RGBColor(0x9D, 0xB4, 0xCC), "escuro": RGBColor(0x1F, 0x4E, 0x79),
       "texto": RGBColor(0x40, 0x40, 0x40), "cinza": RGBColor(0x76, 0x76, 0x76),
       "fundo": RGBColor(0xF3, 0xF5, 0xF8)}
COR_TEC = {"Eólica": RGBColor(0x2A, 0x78, 0xD6), "Solar centralizada": RGBColor(0xEC, 0x68, 0x34),
           "GD solar": RGBColor(0x1B, 0xAF, 0x7A), "Biomassa": RGBColor(0xEF, 0xA0, 0x00),
           "PCH": RGBColor(0xE8, 0x7D, 0xA6)}
COR_MES = {1: RGBColor(0xC6, 0xDB, 0xEF), 7: RGBColor(0x6B, 0xAE, 0xD6), 9: RGBColor(0x21, 0x71, 0xB5),
           11: RGBColor(0x08, 0x30, 0x6B)}

CLASSES = [("Gargalo de conexão", "gargalo_conexao", COR["con"]),
           ("Gargalo de rede", "gargalo_rede", COR["garg"]),
           ("Soma de circuitos", "gargalo_soma_circuitos", COR["soma"]),
           ("Excesso no sistema", "excesso_sistema", COR["exc"]),
           ("Restrição operativa", "restricao_operativa", COR["op"])]


# ---------------------------------------------------------------- dados
def ler(rel):
    with open(os.path.join(RES, rel), encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def f(x):
    return float(x or 0)


def num(x, casas=0):
    s = f"{x:,.{casas}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(a, b):
    return 100.0 * a / b if b else 0.0


def resumo(fonte, tipo="SIN", grupo="SIN"):
    for r in ler("classificacao_vertimento/classificacao_resumo.csv"):
        if r["tipo"] == tipo and r["grupo"] == grupo and r["fonte"] == fonte:
            d = {k: f(r[k + "_GWh"]) for _, k, _ in CLASSES}
            d["total"] = f(r["total_GWh"])
            return d


REN, HID = resumo("ren"), resumo("hid")

# períodos (hora 13 e 19, ano)
PER = {}
for h in HORAS:
    for r in ler(f"periodos/{h}h/resumo_periodo.csv"):
        if r["tabela"] == "classes" and r["tipo"] == "SIN" and r["mes"] == "ano":
            d = {k: f(r[k + "_GWh"]) for _, k, _ in CLASSES}
            d["total"] = f(r["total_GWh"])
            PER[(h, r["fonte"])] = d
PER_UF = defaultdict(dict)
for h in HORAS:
    for r in ler(f"periodos/{h}h/resumo_periodo.csv"):
        if r["tabela"] == "classes" and r["tipo"] == "estado" and r["mes"] == "ano" and r["fonte"] == "ren":
            PER_UF[h][r["grupo"]] = f(r["total_GWh"])
HID_USINA = defaultdict(dict)
for h in HORAS:
    for r in ler(f"periodos/{h}h/resumo_periodo.csv"):
        if r["tabela"] == "hidreletricas" and r["mes"] == "ano":
            HID_USINA[h][r["grupo"]] = f(r["total_GWh"])  # MW médio nessas horas

# classificação por mês e hora (MW médio)
CMH = {}
for r in ler("classificacao_vertimento/classificacao_mes_hora.csv"):
    if r["tipo"] == "SIN":
        d = {k: f(r[k + "_MW_medio"]) for _, k, _ in CLASSES}
        d["total"] = f(r["total_MW_medio"])
        CMH[(r["fonte"], int(r["mes"]), r["hora"])] = d
PERFIL = {}
for r in ler("classificacao_vertimento/classificacao_perfil_horario.csv"):
    if r["tipo"] == "SIN":
        d = {k: f(r[k + "_MW_medio"]) for _, k, _ in CLASSES}
        d["total"] = f(r["total_MW_medio"])
        PERFIL[(r["fonte"], int(r["hora"]))] = d

# tecnologias
TECS = ["Eólica", "Solar centralizada", "GD solar", "Biomassa", "PCH"]
TEC_CSV = {"Eolica": "Eólica", "Solar": "Solar centralizada", "GD Solar": "GD solar", "Biomassa": "Biomassa",
           "PCH": "PCH"}
UF = {r["uf"]: r for r in ler("mapas/mapa_vertimento_uf.csv") if r["fonte"] == "ren"}
TEC = {t: sum(f(r[t + "_GWh"]) for r in UF.values()) for t in TECS}
VT = defaultdict(float)   # (tec, mes, hora) -> MW médio
VT_ANO = defaultdict(float)  # tec -> GWh
for r in ler("classificacao_vertimento/vertimento_tecnologia_mes_hora.csv"):
    if r["grupo"] == "SIN" and r["tecnologia"] in TEC_CSV:
        t = TEC_CSV[r["tecnologia"]]
        VT[(t, int(r["mes"]), r["hora"])] = f(r["MW_medio"])
        VT_ANO[t] += f(r["GWh_no_mes_nesta_hora"])
GT_ANO = defaultdict(float)
GT = defaultdict(float)
for r in ler("classificacao_vertimento/geracao_tecnologia_mes_hora.csv"):
    if r["grupo"] == "SIN" and r["tecnologia"] in TEC_CSV:
        t = TEC_CSV[r["tecnologia"]]
        GT_ANO[t] += f(r["GWh_no_mes_nesta_hora"])
        GT[(t, int(r["mes"]), r["hora"])] = f(r["MW_medio"])
PCT_TEC = {t: pct(VT_ANO[t], VT_ANO[t] + GT_ANO[t]) for t in TECS}

# formato ONS e elementos
ONS = {r["razao"]: (f(r["MWmed"]), f(r["pct"])) for r in ler("motivo_restricao/motivo_restricao_razao.csv")
       if r["tipo_grupo"] == "SIN"}
EL = [r for r in ler("motivo_restricao/motivo_restricao_elementos.csv") if r["tipo_grupo"] == "SIN"]
EMH = defaultdict(dict)  # (mes, periodo) -> elemento -> (MWmed, pct horas)
EL_INFO = {}
for r in ler("motivo_restricao/motivo_restricao_elementos_mes_hora.csv"):
    EMH[(r["mes"], r["periodo"])][r["elemento"]] = (f(r["MWmed_atribuido"]),
                                                    f(r["pct_horas_no_limite_separando_precos"]))
    EL_INFO[r["elemento"]] = r
SEM = "gargalo sem elemento identificado"

BAT = ler("baterias/baterias_resumo_sin.csv")[0]
PH_ANO = {r["nome"]: f(r["pct_horas_no_limite"]) for r in ler("mapas_rede/circuitos_mapa.csv")}


def img(rel, crop=None, nome=None):
    p = os.path.join(RES, rel)
    if crop is None:
        return p
    im = Image.open(p)
    l, t, r, b = crop
    im = im.crop((l, t, r or im.width, b or im.height))
    out = os.path.join(TMP, f"{nome or os.path.basename(rel)[:-4]}_{t}.png")
    im.save(out)
    return out


def rotulo_el(nome):
    if nome in EL_INFO and EL_INFO[nome]["tipo_elemento"].startswith("soma"):
        return "Soma " + nome
    i = EL_INFO.get(nome)
    if i is None:
        return nome
    pre = "TR" if "transformador" in i["tipo_elemento"] else "LT"
    ufs = "-".join(sorted({i["uf_de"], i["uf_para"]} - {""}))
    return f"{pre} {nome.replace(' 01', '').replace(' 02', ' (2)')} ({ufs})"


# ---------------------------------------------------------------- apresentação
prs = Presentation(MODELO)
slides = list(prs.slides)
layout_branco = slides[1].slide_layout
titulo_tpl = copy.deepcopy([sh for sh in slides[1].shapes if sh.has_text_frame][0]._element)

for p_ in slides[0].shapes[0].text_frame.paragraphs:
    for r in p_.runs:
        if "2026" in r.text:
            r.text = r.text.replace("2026", "2036")

lista = prs.slides._sldIdLst
for sid in list(lista)[1:]:
    prs.part.drop_rel(sid.rId)
    lista.remove(sid)


def caixa(slide, x, y, w, h, texto, tam=14, negrito=False, cor=None, alin=PP_ALIGN.LEFT, ancora=MSO_ANCHOR.TOP,
          nome=None):
    tb = slide.shapes.add_textbox(Emu(int(x * E)), Emu(int(y * E)), Emu(int(w * E)), Emu(int(h * E)))
    if nome:
        tb.name = nome
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = ancora
    linhas = texto if isinstance(texto, list) else [texto]
    for i, ln in enumerate(linhas):
        par = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        par.alignment = alin
        partes = ln if isinstance(ln, list) else [(ln, negrito)]
        for txt, b in partes:
            r = par.add_run()
            r.text = txt
            r.font.size = Pt(tam)
            r.font.bold = b
            r.font.color.rgb = cor or COR["texto"]
        if len(linhas) > 1:
            par.space_after = Pt(6)
    return tb


def novo(titulo, mensagem=None):
    s = prs.slides.add_slide(layout_branco)
    el = copy.deepcopy(titulo_tpl)
    s.shapes._spTree.append(el)
    sh = s.shapes[-1]
    sh.name = "Título"
    sh.left, sh.top, sh.width = Emu(int(0.4 * E)), Emu(int(0.3 * E)), Emu(int((SW - 0.8) * E))
    sh.text_frame.paragraphs[0].runs[0].text = titulo
    if mensagem:
        caixa(s, 0.6, 0.9, SW - 1.2, 0.45, mensagem, 15, cor=COR["cinza"], alin=PP_ALIGN.CENTER, nome="Mensagem")
    return s


def retangulo(slide, x, y, w, h, cor, raio=0.08, forma=MSO_SHAPE.ROUNDED_RECTANGLE):
    r = slide.shapes.add_shape(forma, Emu(int(x * E)), Emu(int(y * E)), Emu(int(w * E)), Emu(int(h * E)))
    if forma == MSO_SHAPE.ROUNDED_RECTANGLE:
        r.adjustments[0] = raio
    r.fill.solid()
    r.fill.fore_color.rgb = cor
    r.line.fill.background()
    r.shadow.inherit = False
    return r


def secao(titulo, subtitulo):
    s = novo(titulo)
    retangulo(s, 0, 2.6, SW, 2.3, COR["fundo"], forma=MSO_SHAPE.RECTANGLE)
    retangulo(s, 0.6, 2.95, 0.12, 1.6, COR["escuro"], forma=MSO_SHAPE.RECTANGLE)
    caixa(s, 1.0, 2.85, SW - 2.0, 0.8, titulo, 32, True, COR["escuro"], ancora=MSO_ANCHOR.MIDDLE)
    caixa(s, 1.0, 3.7, SW - 2.0, 1.0, subtitulo, 16, cor=COR["cinza"])
    # o título do topo some na seção (fica só o bloco central)
    s.shapes[0]._element.getparent().remove(s.shapes[0]._element)
    return s


def figura(slide, path, x, y, w, h):
    iw, ih = Image.open(path).size
    k = min(w / iw, h / ih)
    pw, ph = iw * k, ih * k
    slide.shapes.add_picture(path, Emu(int((x + (w - pw) / 2) * E)), Emu(int((y + (h - ph) / 2) * E)),
                             Emu(int(pw * E)), Emu(int(ph * E)))


def uma(titulo, mensagem, rel, crop=None, nome=None):
    s = novo(titulo, mensagem)
    y0 = 1.45 if mensagem else 1.05
    figura(s, img(rel, crop, nome), 0.4, y0, SW - 0.8, SH - y0 - 0.15)
    return s


def par(titulo, mensagem, rels, rotulos, cores=None, crops=(None, None)):
    """Duas figuras lado a lado (ou empilhadas, se forem muito largas), com rótulo em cima de cada uma."""
    s = novo(titulo, mensagem)
    y0 = 1.45 if mensagem else 1.05
    caminhos = [img(r, c, f"{os.path.basename(r)[:-4]}_{i}") for i, (r, c) in enumerate(zip(rels, crops))]
    iw, ih = Image.open(caminhos[0]).size
    larg, alt = (SW - 0.6) / 2 - 0.1, SH - y0 - 0.55
    k_lado = min(larg / iw, alt / ih)
    alt_p = (SH - y0 - 0.25) / 2 - 0.1
    k_pilha = min((SW - 1.6) / iw, alt_p / ih)
    cores = cores or [COR["13"], COR["19"]]
    for i, (c, rot) in enumerate(zip(caminhos, rotulos)):
        if k_lado >= k_pilha:
            x = 0.3 + i * (larg + 0.1)
            caixa(s, x, y0, larg, 0.4, rot, 18, True, cores[i], PP_ALIGN.CENTER, nome=f"Rótulo {i + 1}")
            figura(s, c, x, y0 + 0.42, larg, alt)
        else:
            y = y0 + i * (alt_p + 0.1)
            caixa(s, 0.3, y, 0.9, alt_p, rot, 16, True, cores[i], PP_ALIGN.CENTER, MSO_ANCHOR.MIDDLE,
                  nome=f"Rótulo {i + 1}")
            figura(s, c, 1.2, y, SW - 1.6, alt_p)
    return s


def grade4(titulo, mensagem, rels, rotulos, cores):
    s = novo(titulo, mensagem)
    y0 = 1.45 if mensagem else 1.05
    w, h = (SW - 0.6) / 2 - 0.05, (SH - y0 - 0.1) / 2 - 0.05
    for i, (r, rot) in enumerate(zip(rels, rotulos)):
        x, y = 0.3 + (i % 2) * (w + 0.1), y0 + (i // 2) * (h + 0.1)
        figura(s, img(r), x + 0.6, y, w - 0.6, h)
        caixa(s, x, y + 0.1, 1.5, 0.4, rot, 13, True, cores[i], nome=f"Rótulo {rot}")
    return s


def grafico(slide, x, y, w, h, cats, series, cores, tipo="col", empilhado=False, legenda=True, rotulos=True,
            fmt='#,##0', titulo=None, tam=12, eixo_titulo=None):
    horizontal = tipo == "bar"
    if horizontal:
        cats = list(reversed(cats))
        series = [(n, list(reversed(v))) for n, v in series]
    cd = CategoryChartData()
    cd.categories = cats
    for nome, vals in series:
        cd.add_series(nome, vals)
    if tipo == "linha":
        t = XL_CHART_TYPE.LINE_MARKERS
    elif horizontal:
        t = XL_CHART_TYPE.BAR_STACKED if empilhado else XL_CHART_TYPE.BAR_CLUSTERED
    else:
        t = XL_CHART_TYPE.COLUMN_STACKED if empilhado else XL_CHART_TYPE.COLUMN_CLUSTERED
    gf = slide.shapes.add_chart(t, Emu(int(x * E)), Emu(int(y * E)), Emu(int(w * E)), Emu(int(h * E)), cd)
    ch = gf.chart
    ch.font.size = Pt(tam)
    ch.font.color.rgb = COR["texto"]
    ch.has_title = bool(titulo)
    if titulo:
        ch.chart_title.text_frame.text = titulo
        ch.chart_title.text_frame.paragraphs[0].runs[0].font.size = Pt(14)
        ch.chart_title.text_frame.paragraphs[0].runs[0].font.bold = True
    ch.has_legend = legenda
    if legenda:
        ch.legend.position = XL_LEGEND_POSITION.BOTTOM
        ch.legend.include_in_layout = False
    va = ch.value_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = RGBColor(0xE2, 0xE2, 0xE2)
    va.format.line.fill.background()
    va.tick_labels.number_format = fmt
    va.tick_labels.number_format_is_linked = False
    if eixo_titulo:
        va.has_title = True
        va.axis_title.text_frame.text = eixo_titulo
        va.axis_title.text_frame.paragraphs[0].runs[0].font.size = Pt(tam - 1)
        va.axis_title.text_frame.paragraphs[0].runs[0].font.bold = False
    ch.category_axis.format.line.color.rgb = RGBColor(0xBF, 0xBF, 0xBF)
    ch.category_axis.has_major_gridlines = False
    plot = ch.plots[0]
    if tipo == "linha":
        for ser, c in zip(plot.series, cores):
            ser.format.line.color.rgb = c
            ser.format.line.width = Pt(2.25)
            ser.smooth = False
            ser.marker.format.fill.solid()
            ser.marker.format.fill.fore_color.rgb = c
            ser.marker.format.line.color.rgb = c
            ser.marker.size = 5
        return ch
    plot.gap_width = 60 if empilhado else 80
    if empilhado:
        plot.overlap = 100
    for ser, c in zip(plot.series, cores):
        ser.format.fill.solid()
        ser.format.fill.fore_color.rgb = c
        ser.invert_if_negative = False
    if rotulos:
        plot.has_data_labels = True
        dl = plot.data_labels
        dl.number_format = fmt
        dl.number_format_is_linked = False
        dl.font.size = Pt(tam - 1)
        dl.position = XL_LABEL_POSITION.CENTER if empilhado else XL_LABEL_POSITION.OUTSIDE_END
    return ch


def cartao(slide, x, y, w, h, rotulo, valor, unidade, nota=None, cor=None):
    r = retangulo(slide, x, y, w, h, COR["fundo"])
    r.name = f"Cartão {rotulo}"
    caixa(slide, x + 0.2, y + 0.12, w - 0.4, 0.4, rotulo, 14, True, COR["texto"])
    caixa(slide, x + 0.2, y + 0.5, w - 0.4, 0.75, [[(valor, True), (f"  {unidade}", False)]], 30,
          cor=cor or COR["escuro"])
    if nota:
        caixa(slide, x + 0.2, y + 1.3, w - 0.4, h - 1.4, nota, 13, cor=COR["texto"])


def tabela(slide, x, y, larguras, cab, linhas, tam=12, alt_linha=0.36, alinhar_dir_desde=1, negrito_col=None):
    tb = slide.shapes.add_table(len(linhas) + 1, len(cab), Emu(int(x * E)), Emu(int(y * E)),
                                Emu(int(sum(larguras) * E)), Emu(int(alt_linha * (len(linhas) + 1) * E))).table
    for j, wd in enumerate(larguras):
        tb.columns[j].width = Emu(int(wd * E))
    for j, t in enumerate(cab):
        c = tb.cell(0, j)
        c.text = t
        c.fill.solid()
        c.fill.fore_color.rgb = COR["escuro"]
        p_ = c.text_frame.paragraphs[0]
        p_.runs[0].font.size = Pt(tam + 1)
        p_.runs[0].font.bold = True
        p_.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        p_.alignment = PP_ALIGN.RIGHT if j >= alinhar_dir_desde else PP_ALIGN.LEFT
    for i, lin in enumerate(linhas, 1):
        for j, t in enumerate(lin):
            c = tb.cell(i, j)
            c.text = t
            c.fill.solid()
            c.fill.fore_color.rgb = COR["fundo"] if i % 2 else RGBColor(0xFF, 0xFF, 0xFF)
            p_ = c.text_frame.paragraphs[0]
            p_.runs[0].font.size = Pt(tam)
            p_.runs[0].font.color.rgb = COR["texto"]
            p_.alignment = PP_ALIGN.RIGHT if j >= alinhar_dir_desde else PP_ALIGN.LEFT
            if negrito_col is not None and j == negrito_col:
                p_.runs[0].font.bold = True
    return tb


def nota(slide, texto, y=7.05):
    caixa(slide, 0.6, y, SW - 1.2, 0.35, texto, 11, cor=COR["cinza"])


# ======================================================== 2. critério
s = novo("CRITÉRIO DA CLASSIFICAÇÃO", "PDE 2036, ano de 2036, processado com o pacote v16_3_1 (CMO do SIN ponderado "
                                      "pela carga, sem as áreas isoladas)")
etapas = [("1", "Conexão e CMO da barra",
           "Trafo ou linha radial só de geração no limite → gargalo de conexão. Barra da usina mais de 1 $/MWh "
           "abaixo do CMO do SIN → gargalo de rede."),
          ("2", "Somas de circuitos no limite",
           "Usina no lado preso de uma soma de circuitos do deck no limite (EXPNE, NE→IMP...) "
           "→ gargalo por soma de circuitos."),
          ("3", "CMO do SIN no momento",
           "CMO do SIN até 20 $/MWh → excesso no sistema (sobra energia). Acima disso → restrição operativa "
           "(regra que não aparece no CMO).")]
for i, (n, t, d) in enumerate(etapas):
    x = 0.6 + i * 4.1
    retangulo(s, x, 1.8, 3.8, 3.0, COR["fundo"], 0.06)
    c = retangulo(s, x + 0.25, 2.05, 0.6, 0.6, [COR["garg"], COR["soma"], RGBColor(0x7A, 0x78, 0x6C)][i],
                  forma=MSO_SHAPE.OVAL)
    c.text_frame.text = n
    c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    c.text_frame.paragraphs[0].runs[0].font.size = Pt(20)
    c.text_frame.paragraphs[0].runs[0].font.bold = True
    c.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    caixa(s, x + 1.0, 2.05, 2.65, 0.65, t, 16, True, ancora=MSO_ANCHOR.MIDDLE)
    caixa(s, x + 0.25, 2.9, 3.35, 2.2, d, 14)
caixa(s, 0.6, 5.2, SW - 1.2, 1.8,
      ["Base: média de 100 cenários do SDDP; renovável inclui a geração distribuída (MMGD/OMGD); "
       "hidrelétrico = vertimento turbinável.",
       "Parte horária: hora 13 (das 12h às 13h, pico solar) e hora 19 (das 18h às 19h, ponta sem sol), no ano e "
       "em janeiro, julho, setembro e novembro. Nessas horas os valores são a soma só dessas horas (GWh) ou a "
       "média delas (MW médio)."], 13, cor=COR["cinza"])

# ======================================================== 3. resumo SIN
s = novo("RESUMO DO SIN EM 2036",
         f"{num(REN['total'] / 1000, 1)} TWh de vertimento renovável, {num(pct(REN['excesso_sistema'], REN['total']))}% "
         f"por excesso no sistema; o gargalo de rede responde por {num(pct(REN['gargalo_rede'], REN['total']), 1)}%")
w = (SW - 1.2 - 0.6) / 3
cartao(s, 0.6, 1.55, w, 2.6, "Vertimento renovável", num(REN["total"] / 1000, 1), "TWh no ano",
       f"gargalo de rede {num(REN['gargalo_rede'])} GWh; soma de circuitos {num(REN['gargalo_soma_circuitos'])} GWh;"
       f" conexão {num(REN['gargalo_conexao'])} GWh")
cartao(s, 0.6 + w + 0.3, 1.55, w, 2.6, "Hidrelétrico turbinável", num(HID["total"] / 1000, 1), "TWh no ano",
       f"gargalo de rede {num(pct(HID['gargalo_rede'], HID['total']))}%; restrição operativa "
       f"{num(pct(HID['restricao_operativa'], HID['total']))}%")
r13, r19 = PER[("13", "ren")], PER[("19", "ren")]
cartao(s, 0.6 + 2 * (w + 0.3), 1.55, w, 2.6, "Renovável vertido na hora 13", num(pct(r13["total"], REN["total"])),
       "% do ano", f"{num(r13['total'])} GWh em 365 horas; na hora 19 são só {num(r19['total'])} GWh",
       COR["13"])
cats = ["Renovável", "Hidrelétrico"]
grafico(s, 0.5, 4.3, SW - 1.0, 3.0, cats, [(n, [REN[k], HID[k]]) for n, k, _ in CLASSES],
        [c for _, _, c in CLASSES], tipo="bar", empilhado=True, rotulos=False, tam=12)

# ======================================================== 4-6. funis
FUNIL = "classificacao_vertimento/funil_SIN.png"
uma("CLASSIFICAÇÃO DO VERTIMENTO RENOVÁVEL",
    f"Excesso no sistema: {num(REN['excesso_sistema'])} GWh; gargalo de rede: {num(REN['gargalo_rede'])} GWh",
    FUNIL, (0, 70, None, 640), "funil_ren")
uma("CLASSIFICAÇÃO DO VERTIMENTO HIDRELÉTRICO",
    f"Gargalo de rede {num(HID['gargalo_rede'])} GWh e restrição operativa {num(HID['restricao_operativa'])} GWh "
    f"pesam mais que no renovável", FUNIL, (0, 640, None, 1170), "funil_hid")
uma("CLASSIFICAÇÃO DO VERTIMENTO TOTAL (RENOVÁVEL + HIDRELÉTRICO)", None, FUNIL, (0, 1170, None, None), "funil_tot")

# ======================================================== tecnologias
secao("TECNOLOGIAS", "Quanto cada fonte verte, por qual causa, em que mês e em que estado")
s = novo("VERTIMENTO RENOVÁVEL POR TECNOLOGIA",
         f"Solar centralizada ({num(TEC['Solar centralizada'])} GWh) e eólica ({num(TEC['Eólica'])} GWh) somam "
         f"{num(pct(TEC['Solar centralizada'] + TEC['Eólica'], sum(TEC.values())))}% do vertimento renovável")
grafico(s, 0.5, 1.5, 7.6, 5.7, TECS, [("GWh vertidos no ano", [TEC[t] for t in TECS])], [COR["escuro"]],
        legenda=False, titulo="GWh vertidos no ano", tam=12)
grafico(s, 8.3, 1.5, 4.6, 5.7, TECS, [("% vertido", [PCT_TEC[t] for t in TECS])], [COR["13"]], tipo="bar",
        legenda=False, fmt='0.0"%"', titulo="% vertido = vertimento ÷ (geração + vertimento)", tam=11)
uma("VERTIMENTO POR TECNOLOGIA E CAUSA: SIN E ESTADOS QUE MAIS VERTEM",
    "Vermelho = gargalo; cinza = excesso. PB verte solar quase só por gargalo; BA e RN vertem eólica sobretudo por "
    "excesso", "graficos_tabelas/tecnologia_causa.png")
uma("GERAÇÃO E VERTIMENTO RENOVÁVEL MÊS A MÊS POR TECNOLOGIA", None, "graficos_tabelas/mensal_tecnologia_SIN.png")
uma("VERTIMENTO RENOVÁVEL POR ESTADO E TECNOLOGIA (ANO)", None, "mapas/mapa_tecnologias.png")
uma("VERTIMENTO RENOVÁVEL POR ESTADO E TECNOLOGIA, MÊS A MÊS", None, "mapas/mapa_tecnologias_meses.png")

# tecnologias por mês nas horas 13 e 19 (gráfico nativo)
s = novo("TECNOLOGIAS NAS HORAS 13 E 19, MESES SELECIONADOS (MW MÉDIO)",
         "Na hora 13 o vertimento é solar e eólico; na hora 19 sobra pouca coisa (sobretudo PCH no verão e eólica "
         "no inverno)")
cats = [f"{ABR[m]} {h}h" for m in MESES for h in HORAS]
series = [(t, [VT[(t, m, h)] for m in MESES for h in HORAS]) for t in TECS]
grafico(s, 0.5, 1.5, SW - 1.0, 5.6, cats, series, [COR_TEC[t] for t in TECS], empilhado=True, rotulos=False,
        tam=12, eixo_titulo="MW médio vertido")
nota(s, "MW médio na hora (média dos dias do mês e dos 100 cenários). Fonte: vertimento_tecnologia_mes_hora.csv.")

# ======================================================== estados
secao("ESTADOS E SUBSISTEMAS", "Onde verte e por qual causa")
s = novo("VERTIMENTO RENOVÁVEL NOS ESTADOS QUE MAIS VERTEM (GWh)",
         None)
top = sorted(UF, key=lambda u: f(UF[u]["total_GWh"]), reverse=True)[:12]
series = [(n, [f(UF[u][k + "_GWh"]) for u in top]) for n, k, _ in CLASSES]
grafico(s, 0.5, 1.05, SW - 1.0, 6.3, top, series, [c for _, _, c in CLASSES], tipo="bar", empilhado=True,
        rotulos=False, tam=12)
lider = top[0]
garg_uf = max(UF, key=lambda u: f(UF[u]["gargalo_rede_GWh"]))
caixa(s, 0.6, 0.9, SW - 1.2, 0.45,
      f"{lider} lidera com {num(f(UF[lider]['total_GWh']))} GWh; {garg_uf} tem o maior gargalo de rede "
      f"({num(f(UF[garg_uf]['gargalo_rede_GWh']))} GWh)", 15, cor=COR["cinza"], alin=PP_ALIGN.CENTER)
uma("VERTIMENTO RENOVÁVEL POR ESTADO E TIPO DE CURTAILMENT", None, "mapas/mapa_tipo_curtailment.png")
uma("TIPO DE CURTAILMENT POR ESTADO, MÊS A MÊS", None, "mapas/mapa_tipo_curtailment_meses.png")
uma("CLASSIFICAÇÃO POR SUBSISTEMA (RENOVÁVEL + HIDRELÉTRICO)", None,
    "classificacao_vertimento/classificacao_subsistemas.png")

# ======================================================== hidro
uma("VERTIMENTO TURBINÁVEL DAS HIDRELÉTRICAS POR ESTADO E TIPO", None, "mapas/mapa_tipo_curtailment_hidro.png")
hd = ler("diagnostico_hidro/diagnostico_hidro_resumo.csv")
hd = sorted(hd, key=lambda r: -f(r["vertimento_turbinavel_GWh"]))
uma("HIDRELÉTRICAS QUE MAIS VERTEM ÁGUA TURBINÁVEL",
    ", ".join(f"{r['usina'].title()} ({num(f(r['vertimento_turbinavel_GWh']))})" for r in hd[:4]) + " GWh",
    "diagnostico_hidro/diagnostico_hidro_resumo.png")

# ======================================================== rede
secao("ELEMENTOS DA REDE", "Linhas, transformadores e somas de circuitos que mais prendem eólica e solar "
                           "(formato ONS)")
uma("ONDE VERTE E CIRCUITOS MAIS CARREGADOS (ANO)", None, "mapas_rede/mapa_rede_SIN.png")
k_el = "Confiabilidade elétrica: elemento da rede identificado"
k_sem = "Confiabilidade elétrica: sem elemento identificado"
k_con = "Capacidade de conexão: trafo ou linha radial só de geração"
uma("MOTIVO DA RESTRIÇÃO NO FORMATO ONS (SIN)",
    f"Razão energética {num(ONS['Energética (excesso no sistema, CMO do SIN baixo)'][1], 1) if 'Energética (excesso no sistema, CMO do SIN baixo)' in ONS else ''}%"
    f"; elemento identificado {num(ONS[k_el][1], 1)}%; sem elemento {num(ONS[k_sem][1], 1)}%; "
    f"conexão {num(ONS[k_con][1], 1)}%", "motivo_restricao/motivo_restricao_SIN.png")

# tabela: elementos que mais restringem, no ano e nas horas 13 e 19
s = novo("ELEMENTOS DA REDE QUE MAIS PROVOCAM VERTIMENTO (SIN, MW MÉDIO)",
         "Somas EXPNE e NE→IMP dominam na hora 13; na hora 19 prendem as conexões radiais da BA")
nomes = [r["elemento"] for r in EL if r["elemento"] != SEM]
for p in ("13h", "19h"):
    for n, (v, _) in sorted(EMH[("ano", p)].items(), key=lambda kv: -kv[1][0])[:8]:
        if n != SEM and n not in nomes:
            nomes.append(n)
el_ano = {r["elemento"]: r for r in EL}
nomes = sorted(nomes, key=lambda n: -f(el_ano.get(n, {}).get("MWmed", 0)))[:13]
linhas = []
for n in nomes:
    r = el_ano.get(n) or {}
    i = EL_INFO.get(n, r)
    ufs = "-".join(sorted({i.get("uf_de", ""), i.get("uf_para", "")} - {""})) or "-"
    tipo = i.get("tipo_elemento", "").replace("soma de circuitos (intercâmbio)", "soma de circuitos") \
        .replace(" (radial, só geração)", "")
    v13 = EMH[("ano", "13h")].get(n, (0, 0))[0]
    v19 = EMH[("ano", "19h")].get(n, (0, 0))[0]
    ph = PH_ANO.get(n)
    linhas.append([n, tipo, ufs, num(f(r.get("MWmed", 0)), 1), num(f(r.get("GWh", 0))), num(v13, 1), num(v19, 1),
                   "-" if ph is None else num(ph, 1)])
tabela(s, 0.4, 1.45, [3.6, 2.45, 0.9, 1.05, 1.05, 1.15, 1.15, 1.2],
       ["Elemento", "Tipo", "UF", "Ano", "GWh", "Hora 13", "Hora 19", "% h limite"], linhas, tam=11,
       alt_linha=0.36, alinhar_dir_desde=3, negrito_col=3)
nota(s, f"MW médio de vertimento renovável atribuído a cada elemento (etapa 20); fora da tabela: gargalo sem elemento "
        f"identificado ({num(f(el_ano[SEM]['MWmed']))} MW médios no ano). % h limite = % das horas do ano no limite "
        f"separando preços.", y=1.55 + 0.36 * (len(linhas) + 1) + 0.1)


def info_el(n):
    i = EL_INFO.get(n) or el_ano.get(n) or {}
    ufs = "-".join(sorted({i.get("uf_de", ""), i.get("uf_para", "")} - {""})) or "-"
    tipo = i.get("tipo_elemento", "").replace("soma de circuitos (intercâmbio)", "soma de circuitos") \
        .replace(" (radial, só geração)", "")
    return tipo, ufs


# matriz: elementos × 12 meses (MW médio no dia todo), cor pela intensidade
TODOS_MESES = list(range(1, 13))
DIAS = {1: 31, 2: 29, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}  # 2036 é bissexto
mx_tot = defaultdict(float)
for m in TODOS_MESES:
    for n, (v, _) in EMH[(str(m), "mes")].items():
        if n != SEM:
            mx_tot[n] = max(mx_tot[n], v)
nomes_mx = sorted(set(nomes[:10]) | {n for n, v in sorted(mx_tot.items(), key=lambda kv: -kv[1])[:14]},
                  key=lambda n: -f(el_ano.get(n, {}).get("MWmed", 0)))[:14]
s = novo("ELEMENTOS DA REDE MÊS A MÊS (SIN, MW MÉDIO NO DIA TODO)",
         "Quanto mais escura a célula, mais vertimento o elemento prende naquele mês")
cab = ["Elemento", "UF"] + [ABR[m] for m in TODOS_MESES] + ["Ano"]
larg = [3.45, 0.75] + [0.66] * 12 + [0.75]
alt_l = 0.33
tb = s.shapes.add_table(len(nomes_mx) + 2, len(cab), Emu(int(0.35 * E)), Emu(int(1.45 * E)),
                        Emu(int(sum(larg) * E)), Emu(int(alt_l * (len(nomes_mx) + 2) * E))).table
for j, wd in enumerate(larg):
    tb.columns[j].width = Emu(int(wd * E))
vmax = max(EMH[(str(m), "mes")].get(n, (0, 0))[0] for m in TODOS_MESES for n in nomes_mx) or 1


def cel(i, j, txt, fundo, cor_txt=None, negrito=False, dir_=True, tam=10):
    c = tb.cell(i, j)
    c.text = txt
    c.fill.solid()
    c.fill.fore_color.rgb = fundo
    c.margin_left = c.margin_right = Emu(int(0.04 * E))
    p_ = c.text_frame.paragraphs[0]
    p_.runs[0].font.size = Pt(tam)
    p_.runs[0].font.bold = negrito
    p_.runs[0].font.color.rgb = cor_txt or COR["texto"]
    p_.alignment = PP_ALIGN.RIGHT if dir_ else PP_ALIGN.LEFT


def tom(v):
    k = min(1.0, (v / vmax) ** 0.5) if v > 0 else 0.0
    base, alvo = (0xFF, 0xFF, 0xFF), (0xC0, 0x2A, 0x2A)
    return RGBColor(*[int(b + (a - b) * k) for b, a in zip(base, alvo)]), k


for j, t in enumerate(cab):
    cel(0, j, t, COR["escuro"], RGBColor(0xFF, 0xFF, 0xFF), True, j >= 2, 11)
for i, n in enumerate(nomes_mx, 1):
    tipo, ufs = info_el(n)
    rot = ("Soma " + n) if tipo.startswith("soma") else n
    zebra = COR["fundo"] if i % 2 else RGBColor(0xFF, 0xFF, 0xFF)
    cel(i, 0, rot, zebra, dir_=False)
    cel(i, 1, ufs, zebra, dir_=False)
    for j, m in enumerate(TODOS_MESES, 2):
        v = EMH[(str(m), "mes")].get(n, (0, 0))[0]
        fundo, k = tom(v)
        cel(i, j, num(v, 1) if v >= 0.05 else "–", fundo,
            RGBColor(0xFF, 0xFF, 0xFF) if k > 0.55 else COR["texto"], k > 0.55)
    cel(i, len(cab) - 1, num(f(el_ano.get(n, {}).get("MWmed", 0)), 1), zebra, negrito=True)
i = len(nomes_mx) + 1
cel(i, 0, "Gargalo sem elemento identificado", COR["fundo"], COR["cinza"], dir_=False)
cel(i, 1, "-", COR["fundo"], COR["cinza"], dir_=False)
for j, m in enumerate(TODOS_MESES, 2):
    cel(i, j, num(EMH[(str(m), "mes")].get(SEM, (0, 0))[0]), COR["fundo"], COR["cinza"])
cel(i, len(cab) - 1, num(f(el_ano[SEM]["MWmed"])), COR["fundo"], COR["cinza"], negrito=True)
nota(s, "MW médio de vertimento renovável atribuído ao elemento no mês (média de todas as horas do mês e dos 100 "
        "cenários), etapa 20.", y=1.55 + alt_l * (len(nomes_mx) + 2) + 0.1)

# uma tabela por mês selecionado, no mesmo formato da tabela do ano
for m in MESES:
    dm = EMH[(str(m), "mes")]
    rank = [n for n, (v, _) in sorted(dm.items(), key=lambda kv: -kv[1][0]) if n != SEM and v >= 0.05]
    for p in ("13h", "19h"):  # garante que os maiores das horas 13 e 19 também entrem
        for n, (v, _) in sorted(EMH[(str(m), p)].items(), key=lambda kv: -kv[1][0])[:5]:
            if n != SEM and v >= 0.05 and n not in rank:
                rank.append(n)
    rank = sorted(rank, key=lambda n: -dm.get(n, (0, 0))[0])[:13]
    linhas = []
    for n in rank:
        tipo, ufs = info_el(n)
        v, ph = dm.get(n, (0, 0))
        v13 = EMH[(str(m), "13h")].get(n, (0, 0))[0]
        v19 = EMH[(str(m), "19h")].get(n, (0, 0))[0]
        linhas.append([n, tipo, ufs, num(v, 1), num(v * 24 * DIAS[m] / 1000, 1), num(v13, 1), num(v19, 1),
                       "-" if tipo.startswith("soma") else num(ph, 1)])
    t1 = rank[0]
    t13 = max((n for n in EMH[(str(m), "13h")] if n != SEM), key=lambda n: EMH[(str(m), "13h")][n][0])
    t19 = max((n for n in EMH[(str(m), "19h")] if n != SEM), key=lambda n: EMH[(str(m), "19h")][n][0])
    s = novo(f"{NOME_MES[m].upper()}: ELEMENTOS DA REDE QUE MAIS PROVOCAM VERTIMENTO (MW MÉDIO)",
             f"No mês: {rotulo_el(t1)}; na hora 13: {rotulo_el(t13)}; na hora 19: {rotulo_el(t19)}")
    tabela(s, 0.4, 1.45, [3.6, 2.45, 0.9, 1.05, 1.05, 1.15, 1.15, 1.2],
           ["Elemento", "Tipo", "UF", "Mês", "GWh", "Hora 13", "Hora 19", "% h limite"], linhas, tam=11,
           alt_linha=0.36, alinhar_dir_desde=3, negrito_col=3)
    nota(s, f"MW médio atribuído no mês (todas as horas), na hora 13 e na hora 19; GWh = no mês inteiro. Fora da "
            f"tabela: gargalo sem elemento identificado ({num(dm.get(SEM, (0, 0))[0])} MW médios no mês). "
            f"% h limite = % das horas do mês no limite separando preços.",
         y=1.55 + 0.36 * (len(linhas) + 1) + 0.1)

# gráfico: elementos nos meses, hora 13 e hora 19
for h in HORAS:
    p = f"{h}h"
    tot = defaultdict(float)
    for m in MESES:
        for n, (v, _) in EMH[(str(m), p)].items():
            if n != SEM:
                tot[n] += v
    top_el = [n for n, v in sorted(tot.items(), key=lambda kv: -kv[1]) if v > 0.05][:10]
    sem = {m: EMH[(str(m), p)].get(SEM, (0, 0))[0] for m in MESES}
    lider = top_el[0]
    m_max = max(MESES, key=lambda m: EMH[(str(m), p)].get(lider, (0, 0))[0])
    s = novo(f"ELEMENTOS QUE MAIS PROVOCAM VERTIMENTO, {DESC_H[h].upper()}, POR MÊS",
             f"{rotulo_el(lider)} é o maior, com pico em {NOME_MES[m_max].lower()} "
             f"({num(EMH[(str(m_max), p)][lider][0], 1)} MW médios)")
    grafico(s, 0.5, 1.45, SW - 1.0, 5.45, [rotulo_el(n) for n in top_el],
            [(NOME_MES[m], [EMH[(str(m), p)].get(n, (0, 0))[0] for n in top_el]) for m in MESES],
            [COR_MES[m] for m in MESES], tipo="bar", rotulos=True, fmt='#,##0.0', tam=11)
    nota(s, "MW médio atribuído na hora (média dos dias do mês e dos cenários). Sem elemento identificado, fora do "
            "gráfico: " + "; ".join(f"{ABR[m]} {num(sem[m])}" for m in MESES) + " MW médios.", y=6.95)

uma("SOMAS DE CIRCUITOS RESPONSÁVEIS PELO VERTIMENTO", None, "classificacao_vertimento/somas_responsaveis.png")
uma("SOMAS DE CIRCUITOS: CARREGAMENTO E LIMITES", None, "somas_circuitos/resumo_somas.png")
uma("MOTIVO DA RESTRIÇÃO NO FORMATO ONS (NORDESTE)", None, "motivo_restricao/motivo_restricao_NE.png")
uma("CAPACIDADE DE CONEXÃO: TRAFOS E LINHAS RADIAIS (SIN)", None, "motivo_restricao/conexao/motivo_conexao_SIN.png")

# ======================================================== parte horária
secao("ANÁLISE HORÁRIA: HORA 13 × HORA 19",
      "Pico solar (12h–13h) e ponta sem sol (18h–19h), no ano e em janeiro, julho, setembro e novembro")

# perfil horário (nativo)
s = novo("PERFIL HORÁRIO DO VERTIMENTO (MÉDIA DO ANO, MW MÉDIO)",
         f"O renovável verte de dia, com pico na hora {max(range(1, 25), key=lambda h: PERFIL[('ren', h)]['total'])}"
         f"; o hidrelétrico verte o dia todo e "
         f"chega a {num(PERFIL[('hid', 19)]['total'])} MW médios na hora 19")
horas = list(range(1, 25))
grafico(s, 0.4, 1.45, 7.9, 5.8, [str(h) for h in horas],
        [(n, [PERFIL[("ren", h)][k] for h in horas]) for n, k, _ in CLASSES], [c for _, _, c in CLASSES],
        empilhado=True, rotulos=False, tam=11, titulo="Renovável por classe")
grafico(s, 8.4, 1.45, 4.6, 5.8, [str(h) for h in horas],
        [("Renovável", [PERFIL[("ren", h)]["total"] for h in horas]),
         ("Hidrelétrico", [PERFIL[("hid", h)]["total"] for h in horas])],
        [COR["13"], COR["19"]], tipo="linha", tam=11, titulo="Total por fonte")
nota(s, "Hora h = intervalo das (h−1)h às h h. Fonte: classificacao_perfil_horario.csv.")

uma("BALANÇO DO SIN HORA A HORA (MÉDIA DO ANO)", None, "balanco_sin/balanco_SIN.png", (0, 70, None, 580),
    "bal_topo")
uma("BALANÇO DO SIN HORA A HORA, MÊS A MÊS", None, "balanco_sin/por_mes/balanco_SIN_meses.png")

# resumo 13 × 19 (nativo)
h13, h19 = PER[("13", "hid")], PER[("19", "hid")]
s = novo("HORA 13 × HORA 19 NO ANO (GWh NESSAS HORAS)",
         f"Renovável: {num(r13['total'])} GWh na hora 13 contra {num(r19['total'])} na hora 19. Hidrelétrico: "
         f"{num(h13['total'])} contra {num(h19['total'])} GWh, com outra causa")
cats = ["Renovável 13h", "Renovável 19h", "Hidrelétrico 13h", "Hidrelétrico 19h"]
dados = [r13, r19, h13, h19]
grafico(s, 0.5, 1.5, 7.4, 5.6, cats, [(n, [d[k] for d in dados]) for n, k, _ in CLASSES],
        [c for _, _, c in CLASSES], tipo="bar", empilhado=True, rotulos=False, tam=12)
pontos = [
    [("Hora 13: ", True), (f"{num(pct(r13['excesso_sistema'], r13['total']))}% do renovável é excesso no sistema; "
                           f"gargalo de rede {num(r13['gargalo_rede'])} GWh.", False)],
    [("Hora 19: ", True), (f"renovável quase zero; o pouco que sobra é gargalo de rede "
                           f"({num(r19['gargalo_rede'], 1)} GWh) e conexão ({num(r19['gargalo_conexao'], 1)} GWh).",
                           False)],
    [("Hidrelétrico na hora 19: ", True),
     (f"excesso cai para {num(h19['excesso_sistema'])} GWh; ficam restrição operativa "
      f"({num(h19['restricao_operativa'])}), gargalo de rede ({num(h19['gargalo_rede'])}) e conexão "
      f"({num(h19['gargalo_conexao'])} GWh).", False)],
]
caixa(s, 8.2, 1.7, 4.7, 5.2, pontos, 14)
par("RESUMO DO SIN: HORA 13 × HORA 19", None, ["periodos/13h/resumo_SIN.png", "periodos/19h/resumo_SIN.png"],
    ["Hora 13", "Hora 19"])

# classes por mês nas horas (nativo)
s = novo("VERTIMENTO RENOVÁVEL NOS MESES SELECIONADOS (MW MÉDIO NA HORA)",
         f"Na hora 13 julho e setembro passam de {num(min(CMH[('ren', 7, '13')]['total'], CMH[('ren', 9, '13')]['total']) / 1000, 1)}"
         f" GW médios; na hora 19 nenhum mês passa de {num(max(CMH[('ren', m, '19')]['total'] for m in MESES))} MW")
cats = [f"{ABR[m]} {h}h" for m in MESES for h in HORAS]
grafico(s, 0.4, 1.45, 6.3, 5.6, cats, [(n, [CMH[("ren", m, h)][k] for m in MESES for h in HORAS])
                                       for n, k, _ in CLASSES], [c for _, _, c in CLASSES], empilhado=True,
        rotulos=False, tam=11, titulo="Renovável")
grafico(s, 6.8, 1.45, 6.2, 5.6, cats, [(n, [CMH[("hid", m, h)][k] for m in MESES for h in HORAS])
                                       for n, k, _ in CLASSES], [c for _, _, c in CLASSES], empilhado=True,
        rotulos=False, tam=11, titulo="Hidrelétrico turbinável")
nota(s, "MW médio na hora (média dos dias do mês e dos 100 cenários). Fonte: classificacao_mes_hora.csv.")

par("CLASSIFICAÇÃO MÊS A MÊS: HORA 13 × HORA 19", None,
    ["periodos/13h/classificacao_mes_SIN.png", "periodos/19h/classificacao_mes_SIN.png"], ["13h", "19h"])
uma("GERAÇÃO E VERTIMENTO POR TECNOLOGIA, HORA 13",
    "Na hora 13 a solar centralizada é a que mais verte; eólica vem logo atrás nos meses de vento",
    "periodos/13h/geracao_vertimento_tecnologia_SIN.png")
uma("GERAÇÃO E VERTIMENTO POR TECNOLOGIA, HORA 19",
    "Na hora 19 a geração renovável é eólica, PCH e biomassa, e quase nada é vertido",
    "periodos/19h/geracao_vertimento_tecnologia_SIN.png")
top13 = sorted(PER_UF["13"], key=PER_UF["13"].get, reverse=True)[:3]
par("CLASSIFICAÇÃO POR ESTADO: HORA 13 × HORA 19",
    "Na hora 13 lideram " + ", ".join(f"{u} ({num(PER_UF['13'][u])} GWh)" for u in top13),
    ["periodos/13h/classificacao_estados.png", "periodos/19h/classificacao_estados.png"], ["13h", "19h"])
par("CLASSIFICAÇÃO POR SUBSISTEMA: HORA 13 × HORA 19", None,
    ["periodos/13h/classificacao_subsistemas.png", "periodos/19h/classificacao_subsistemas.png"], ["13h", "19h"])

# mapas no ano
par("TECNOLOGIAS POR ESTADO: HORA 13 × HORA 19 (ANO)", None,
    ["mapas/por_periodo/mapa_tecnologias_13h.png", "mapas/por_periodo/mapa_tecnologias_19h.png"],
    ["Hora 13", "Hora 19"])
par("TIPO DE CURTAILMENT POR ESTADO: HORA 13 × HORA 19 (ANO)", None,
    ["mapas/por_periodo/mapa_tipo_curtailment_13h.png", "mapas/por_periodo/mapa_tipo_curtailment_19h.png"],
    ["Hora 13", "Hora 19"])
par("HIDRELÉTRICAS POR ESTADO E TIPO: HORA 13 × HORA 19 (ANO)", None,
    ["mapas/por_periodo/mapa_tipo_curtailment_hidro_13h.png",
     "mapas/por_periodo/mapa_tipo_curtailment_hidro_19h.png"], ["Hora 13", "Hora 19"])

# meses: tecnologias e tipo, 13 × 19
for m in MESES:
    mm = f"{m:02d}"
    t13 = {t: VT[(t, m, "13")] for t in TECS}
    t_top = max(t13, key=t13.get)
    c13, c19 = CMH[("ren", m, "13")], CMH[("ren", m, "19")]
    par(f"{NOME_MES[m].upper()}: TECNOLOGIAS POR ESTADO, HORA 13 × HORA 19",
        f"Hora 13: {num(c13['total'])} MW médios vertidos, {num(pct(t13[t_top], c13['total']))}% {t_top.lower()}; "
        f"hora 19: {num(c19['total'])} MW médios",
        [f"mapas/por_mes_hora/mapa_tecnologias_{mm}_13h.png", f"mapas/por_mes_hora/mapa_tecnologias_{mm}_19h.png"],
        ["Hora 13", "Hora 19"])
for m in MESES:
    mm = f"{m:02d}"
    c13 = CMH[("ren", m, "13")]
    c19 = CMH[("ren", m, "19")]
    par(f"{NOME_MES[m].upper()}: TIPO DE CURTAILMENT POR ESTADO, HORA 13 × HORA 19",
        f"Hora 13: gargalo de rede {num(c13['gargalo_rede'])} MW médios, excesso {num(c13['excesso_sistema'])}; "
        f"hora 19: gargalo {num(c19['gargalo_rede'])}, conexão {num(c19['gargalo_conexao'])}",
        [f"mapas/por_mes_hora/mapa_tipo_curtailment_{mm}_13h.png",
         f"mapas/por_mes_hora/mapa_tipo_curtailment_{mm}_19h.png"], ["Hora 13", "Hora 19"])
for h in HORAS:
    grade4(f"HIDRELÉTRICAS POR ESTADO E TIPO, HORA {h}, MESES SELECIONADOS",
           " · ".join(f"{ABR[m]} {num(CMH[('hid', m, h)]['total'])}" for m in MESES) + " MW médios turbináveis",
           [f"mapas/por_mes_hora/mapa_tipo_curtailment_hidro_{m:02d}_{h}h.png" for m in MESES],
           [NOME_MES[m] for m in MESES], [COR["escuro"]] * 4)

# rede nas horas
par("REDE: ONDE VERTE E CIRCUITOS NO LIMITE, HORA 13 × HORA 19 (ANO)", None,
    ["mapas_rede/por_periodo/mapa_rede_SIN_13h.png", "mapas_rede/por_periodo/mapa_rede_SIN_19h.png"],
    ["Hora 13", "Hora 19"])
par("MOTIVO DA RESTRIÇÃO NO FORMATO ONS: HORA 13 × HORA 19", None,
    ["motivo_restricao/por_periodo/motivo_restricao_SIN_13h.png",
     "motivo_restricao/por_periodo/motivo_restricao_SIN_19h.png"], ["Hora 13", "Hora 19"])
par("CAPACIDADE DE CONEXÃO: HORA 13 × HORA 19", None,
    ["motivo_restricao/por_periodo/motivo_conexao_SIN_13h.png",
     "motivo_restricao/por_periodo/motivo_conexao_SIN_19h.png"], ["Hora 13", "Hora 19"])
for m in MESES:
    mm = f"{m:02d}"
    e13 = sorted(((n, v) for n, (v, _) in EMH[(str(m), "13h")].items() if n != SEM), key=lambda kv: -kv[1])
    e19 = sorted(((n, v) for n, (v, _) in EMH[(str(m), "19h")].items() if n != SEM), key=lambda kv: -kv[1])
    msg = (f"Maior elemento na hora 13: {rotulo_el(e13[0][0])} ({num(e13[0][1], 1)} MW médios); na hora 19: "
           f"{rotulo_el(e19[0][0])} ({num(e19[0][1], 1)})")
    par(f"{NOME_MES[m].upper()}: REDE E CIRCUITOS NO LIMITE, HORA 13 × HORA 19", msg,
        [f"mapas_rede/por_mes/mapa_rede_SIN_{mm}_13h.png", f"mapas_rede/por_mes/mapa_rede_SIN_{mm}_19h.png"],
        ["Hora 13", "Hora 19"])

# estados com mais gargalo: rede 13 × 19
for u in ["BA", "PB"]:
    par(f"REDE NA {'BAHIA' if u == 'BA' else 'PARAÍBA'}: HORA 13 × HORA 19 (ANO)", None,
        [f"mapas_rede/por_periodo/mapa_rede_{u}_13h.png", f"mapas_rede/por_periodo/mapa_rede_{u}_19h.png"],
        ["Hora 13", "Hora 19"])

par("HIDRELÉTRICAS QUE MAIS VERTEM: HORA 13 × HORA 19", None,
    ["periodos/13h/hidreletricas.png", "periodos/19h/hidreletricas.png"], ["13h", "19h"])

# ======================================================== carga e baterias
uma("CARGA LÍQUIDA × VERTIMENTO", None, "analise_semana/carga_liquida_x_vertimento.png")

# ======================================================== conclusões
s = novo("PRINCIPAIS RESULTADOS DE 2036")
e13a = sorted(((n, v) for n, (v, _) in EMH[("ano", "13h")].items() if n != SEM), key=lambda kv: -kv[1])[:2]
e19a = sorted(((n, v) for n, (v, _) in EMH[("ano", "19h")].items() if n != SEM), key=lambda kv: -kv[1])[:2]
pontos = [
    [("Vertimento renovável é sobretudo excesso: ", True),
     (f"{num(REN['total'] / 1000, 1)} TWh no ano, {num(pct(REN['excesso_sistema'], REN['total']))}% com CMO do SIN "
      f"baixo; gargalo de rede {num(REN['gargalo_rede'])} GWh, liderado por {garg_uf}.", False)],
    [("Concentrado no pico solar: ", True),
     (f"a hora 13 sozinha tem {num(r13['total'])} GWh ({num(pct(r13['total'], REN['total']))}% do ano); "
      f"a hora 19 só {num(r19['total'])} GWh. Julho e setembro são os meses mais críticos.", False)],
    [("Solar e eólica: ", True),
     (f"solar centralizada {num(TEC['Solar centralizada'])} GWh e eólica {num(TEC['Eólica'])} GWh; "
      f"% vertido {num(PCT_TEC['Solar centralizada'], 1)}% e {num(PCT_TEC['Eólica'], 1)}%.", False)],
    [("Elementos da rede: ", True),
     (f"na hora 13, {rotulo_el(e13a[0][0])} e {rotulo_el(e13a[1][0])}; na hora 19, conexões radiais da BA "
      f"({rotulo_el(e19a[0][0])}, {rotulo_el(e19a[1][0])}).", False)],
    [("Hidrelétricas: ", True),
     (f"{num(HID['total'] / 1000, 1)} TWh turbináveis; na hora 19 o vertimento hidrelétrico segue "
      f"({num(h19['total'])} GWh), por restrição operativa, rede e conexão, não por excesso.", False)],
]
for i, ptxt in enumerate(pontos):
    y = 1.2 + i * 1.2
    c = retangulo(s, 0.7, y + 0.15, 0.5, 0.5, COR["escuro"], forma=MSO_SHAPE.OVAL)
    c.text_frame.text = str(i + 1)
    c.text_frame.paragraphs[0].alignment = PP_ALIGN.CENTER
    c.text_frame.paragraphs[0].runs[0].font.size = Pt(16)
    c.text_frame.paragraphs[0].runs[0].font.bold = True
    c.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    caixa(s, 1.45, y, SW - 2.1, 1.1, [ptxt], 15, ancora=MSO_ANCHOR.MIDDLE)

prs.save(SAIDA)
print("gravado:", SAIDA, "-", len(prs.slides), "slides")
