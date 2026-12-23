"""Acrescenta notas e um slide novo na apresentação editada pelo usuário, sem alterar o que já existe."""
import copy
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Emu, Pt

ARQ = r"C:\Estudo Curtailment\Apresentação Resultados 2036.pptx"
E = 914400
SW = 13.333
ALERTA = RGBColor(0xB0, 0x2A, 0x2A)
TEXTO = RGBColor(0x40, 0x40, 0x40)
CINZA = RGBColor(0x76, 0x76, 0x76)
FUNDO = RGBColor(0xF3, 0xF5, 0xF8)
ESCURO = RGBColor(0x1F, 0x4E, 0x79)

prs = Presentation(ARQ)
assert len(prs.slides) == 41, len(prs.slides)
S = list(prs.slides)  # índices 0-based dos slides originais


def caixa(slide, x, y, w, h, linhas, tam=11, cor=TEXTO, nome="Nota", ancora=MSO_ANCHOR.TOP, alin=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Emu(int(x * E)), Emu(int(y * E)), Emu(int(w * E)), Emu(int(h * E)))
    tb.name = nome
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = ancora
    for i, ln in enumerate(linhas if isinstance(linhas, list) else [linhas]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = alin
        for txt, b in (ln if isinstance(ln, list) else [(ln, False)]):
            r = p.add_run()
            r.text = txt
            r.font.size = Pt(tam)
            r.font.bold = b
            r.font.color.rgb = cor
    return tb


def nota(slide, y, texto, h=0.4, tam=11):
    caixa(slide, 0.6, y, SW - 1.2, h, [[("Atenção: ", True), (texto, False)]], tam, ALERTA, "Nota RALTO")


REF = "ver slide 8"  # slide novo entra na posição 8

# slide 2 – funil renovável
caixa(S[1], 0.6, 6.4, SW - 1.2, 1.0, [
    [("Atenção: ", True), ("1.661 GWh (45%) do gargalo de rede vêm de 15 usinas solares do complexo RALTO (PB), que no "
                          "SDDP ficam com CMO de −10 $/MWh sem nenhum elemento no limite: indício de erro de modelagem "
                          f"no deck, a conferir ({REF}).", False)],
    [("Restrição operativa (21 GWh, 0,08%): ", True),
     ("nas renováveis é uma classe residual (corte sem gargalo com CMO do SIN alto) e não indica uma regra operativa "
      "específica; só nas hidrelétricas ela tem causa no deck (defluência mínima, restrições genéricas, reserva).", False)],
], 11, ALERTA, "Notas")

# slide 6 – tabela do ano
nota(S[5], 7.05, f"71% do \"gargalo sem elemento identificado\" (189 de 266 MW médios) é o complexo RALTO (PB), "
                  f"com indício de erro de modelagem, não um gargalo real ({REF}).")
# slide 7 – matriz mês a mês
nota(S[6], 7.17, f"a linha \"gargalo sem elemento identificado\" é sobretudo o complexo RALTO (PB): 71% no ano ({REF}).",
     h=0.3, tam=10)
# slide 8 – hora 13 por mês
nota(S[7], 7.17, "na hora 13, o complexo RALTO (PB) responde por 79% (jan), 37% (jul), 33% (set) e 74% (nov) do gargalo "
                 f"de rede renovável; é a maior parte do \"sem elemento\" ({REF}).", h=0.3, tam=10)
# slides 11, 13, 15, 17 – tabelas mensais
pct_mes = {10: ("janeiro", 64), 12: ("julho", 33), 14: ("setembro", 26), 16: ("novembro", 64)}
for i, (mes, pc) in pct_mes.items():
    y = 6.35 if i == 10 else 7.05
    nota(S[i], y, f"em {mes}, {pc}% do gargalo de rede renovável do mês vem do complexo RALTO (PB), sem elemento no "
                  f"limite: é a maior parte do \"sem elemento\" ({REF}).")
# slide 27 – tipo de curtailment por estado
nota(S[26], 6.95, "na hora 13, a parte vermelha (gargalo de rede) da PB é quase toda o complexo RALTO, com indício de "
                  f"erro de modelagem ({REF}). Na hora 19 o complexo não verte.")

# slide 21 – balanço mês a mês: legenda das faixas e nota sobre baterias
s21 = S[20]
caixa(s21, 0.25, 1.4, 1.7, 0.35, "Faixas sombreadas", 11, TEXTO, "Legenda faixas")
for k, (rot, cor) in enumerate((("hora 13 (12h–13h)", RGBColor(0xD9, 0xE6, 0xF7)),
                                 ("hora 19 (18h–19h)", RGBColor(0xFC, 0xE3, 0xD6)))):
    y = 1.8 + k * 0.45
    r = s21.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(0.3 * E)), Emu(int(y * E)), Emu(int(0.3 * E)),
                             Emu(int(0.3 * E)))
    r.fill.solid()
    r.fill.fore_color.rgb = cor
    r.line.color.rgb = RGBColor(0xBF, 0xBF, 0xBF)
    r.shadow.inherit = False
    r.name = f"Faixa {rot}"
    caixa(s21, 0.65, y - 0.02, 1.35, 0.35, rot, 10, TEXTO, f"Rótulo faixa {k + 1}")
caixa(s21, 11.4, 1.4, 1.75, 5.6, [
    [("Gargalo × baterias", True)],
    "O hachurado de gargalo é ~80% hidrelétrico (Madeira, Paulo Afonso, Belo Monte).",
    "As baterias carregam onde estão (MG, BA, GO) e não alcançam a energia presa atrás da rede (RO, PA, PB).",
    "São médias de dias e cenários: carga e gargalo podem ocorrer em momentos diferentes.",
    "Na hora 19 as baterias descarregam.",
], 10, TEXTO, "Nota baterias")

# ---------------------------------------------------------------- slide novo (vai para a posição 8)
novo = prs.slides.add_slide(S[5].slide_layout)
for sh in S[5].shapes:
    if sh.name in ("Título", "Mensagem"):
        novo.shapes._spTree.append(copy.deepcopy(sh._element))
for sh in novo.shapes:
    if sh.name == "Título":
        sh.text_frame.paragraphs[0].runs[0].text = "GARGALO SEM ELEMENTO IDENTIFICADO: COMPLEXO SOLAR RALTO (PB)"
        for r in sh.text_frame.paragraphs[0].runs[1:]:
            r.text = ""
    elif sh.name == "Mensagem":
        sh.text_frame.paragraphs[0].runs[0].text = ("1.661 GWh de gargalo de rede (45% do renovável) em 15 usinas que, no "
                                                   "SDDP, parecem desligadas da rede: indício de erro de modelagem")
        for r in sh.text_frame.paragraphs[0].runs[1:]:
            r.text = ""

# tabela das barras
linhas = [("SLUZI-UFV034", "6", "778,7", "771,7"), ("ALT12BUFV034", "3", "330,9", "328,8"),
          ("ALTB31UFV034", "2", "257,8", "255,7"), ("ALTB11UFV034", "3", "229,0", "228,4"),
          ("ALT12AUFV034", "1", "76,5", "76,3"), ("Total", "15", "1.672,9", "1.660,9")]
cab = ("Barra (34,5 kV)", "Usinas", "Vertido (GWh)", "Gargalo de rede (GWh)")
larg = (2.0, 0.9, 1.35, 1.85)
tb = novo.shapes.add_table(len(linhas) + 1, 4, Emu(int(0.5 * E)), Emu(int(1.55 * E)), Emu(int(sum(larg) * E)),
                           Emu(int(0.36 * (len(linhas) + 1) * E))).table
for j, w in enumerate(larg):
    tb.columns[j].width = Emu(int(w * E))
for i, lin in enumerate([cab] + linhas):
    for j, t in enumerate(lin):
        c = tb.cell(i, j)
        c.text = t
        c.fill.solid()
        c.fill.fore_color.rgb = ESCURO if i == 0 else (FUNDO if i % 2 else RGBColor(0xFF, 0xFF, 0xFF))
        p = c.text_frame.paragraphs[0]
        p.runs[0].font.size = Pt(11)
        p.runs[0].font.bold = i == 0 or i == len(linhas)
        p.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if i == 0 else TEXTO
        p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT

# participação na hora 13 por mês
caixa(novo, 0.5, 4.3, 6.1, 0.35, [[("Parte do gargalo de rede renovável que vem do complexo", True)]], 12, TEXTO,
      "Título participação")
part = [("Período", "Jan", "Jul", "Set", "Nov", "Ano"), ("Mês inteiro", "64%", "33%", "26%", "64%", "45%"),
        ("Hora 13", "79%", "37%", "33%", "74%", "57%"), ("Hora 19", "0%", "0%", "0%", "0%", "0%")]
tb2 = novo.shapes.add_table(4, 6, Emu(int(0.5 * E)), Emu(int(4.7 * E)), Emu(int(6.1 * E)),
                            Emu(int(0.36 * 4 * E))).table
for j, w in enumerate((1.6, 0.9, 0.9, 0.9, 0.9, 0.9)):
    tb2.columns[j].width = Emu(int(w * E))
for i, lin in enumerate(part):
    for j, t in enumerate(lin):
        c = tb2.cell(i, j)
        c.text = t
        c.fill.solid()
        c.fill.fore_color.rgb = ESCURO if i == 0 else (FUNDO if i % 2 else RGBColor(0xFF, 0xFF, 0xFF))
        p = c.text_frame.paragraphs[0]
        p.runs[0].font.size = Pt(11)
        p.runs[0].font.bold = i == 0 or j == 5
        p.runs[0].font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF) if i == 0 else TEXTO
        p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.RIGHT

# evidências
fundo = novo.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(int(7.0 * E)), Emu(int(1.55 * E)),
                              Emu(int(5.85 * E)), Emu(int(4.6 * E)))
fundo.adjustments[0] = 0.04
fundo.fill.solid()
fundo.fill.fore_color.rgb = FUNDO
fundo.line.fill.background()
fundo.shadow.inherit = False
fundo.name = "Fundo evidências"
caixa(novo, 7.2, 1.65, 5.5, 4.4, [
    [("O que o SDDP mostra", True)],
    [("Preço: ", True), ("às 13h o lado de 34,5 kV fica em −10 $/MWh (piso de vertimento) e a RALTO 500 kV no preço "
                         "do sistema (ex.: 347 $/MWh); às 19h, −0,4 × 678 $/MWh.", False)],
    [("Onde separa: ", True), ("entre os pontos ALTT12 e ALTT11 do trafo de três enrolamentos, num ramo sem "
                               "limite no deck (99.999).", False)],
    [("Fluxo: ", True), ("0,0 MW no trafo RALTO–ALTT11 em todas as horas vistas, embora cheguem 23 a 69 MW da "
                         "usina ao ALTT12.", False)],
    [("Não é capacidade: ", True), ("o ALTB31 (100 MW atrás de um trafo de 400 MW) fica preso do mesmo jeito.",
                                    False)],
    [("Suspeita: ", True), ("representação do trafo de três enrolamentos (ramos RALTO–ALTT11/31 com reatância "
                            "negativa, −0,474). Como nenhum elemento está no limite, a etapa 20 não tem o que "
                            "atribuir.", False)],
], 12, TEXTO, "Evidências")
caixa(novo, 0.5, 6.35, SW - 1.0, 0.9, [
    [("Próximo passo: ", True), ("conferir no deck a conexão das UFVs de Santa Luzia/Alto Branco à SE RALTO 500 kV. "
                                 "O restante do \"sem elemento\" (cerca de 670 GWh, sobretudo barras de 500 kV do RN e "
                                 "do CE) ainda não foi verificado; o critério aponta perdas ou circuitos não "
                                 "monitorados.", False)],
    "Fontes: cmgbus e transformer_flow do SDDP (estágios jul e set, cenários 1 e 2); dcirc.dat/dtrans.dat; "
    "classificacao_usinas_mes.csv; barras_vertimento_mapa.csv.",
], 11, CINZA, "Rodapé")

# move o slide novo para depois do slide 7
lista = prs.slides._sldIdLst
ids = list(lista)
lista.remove(ids[-1])
lista.insert(7, ids[-1])

prs.save(ARQ)
print("gravado:", len(prs.slides), "slides")
