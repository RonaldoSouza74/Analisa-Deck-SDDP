"""Monta a apresentação (PowerPoint .pptx) com os gráficos e números das etapas 1 a 11.

Roda depois do rodar_tudo.bat. Lê os PNGs e CSVs de <caso>\\resultados_uf_v16_3_5 e:
  - gera 2 gráficos próprios, só com dados do ano e com a geração distribuída (dos CSVs do
    gargalo_cmo): mapa_vertimento_uf.png (mapa do Brasil por estado) e tecnologia_uf.png;
  - monta os slides na ordem: mensagem principal, método, quanto e onde, quando, por quê
    (restrição elétrica x restrição energética), SIN completo, subsistemas, linhas, estados com mais vertimento, baterias,
    conclusões e anexo;
  - os títulos com números são calculados dos CSVs (nada digitado à mão); cada slide traz a
    fonte (arquivo de origem) no rodapé e um texto de apoio nas anotações do apresentador.
Slides cujo gráfico não existe são pulados (a lista sai no fim).

O mapa usa o contorno dos estados do IBGE (mapa_uf.json, nesta pasta) só para desenhar.

Uso:
  python apresentacao.py "<pasta do caso>" [--ano 2030] [--saida <pasta>]
Saída: <caso>\\resultados_uf_v16_3_5\\apresentacao\\apresentacao_vertimento_<ano>.pptx

Requer numpy, matplotlib e python-pptx (python -m pip install python-pptx).
"""
import argparse
import collections
import csv
import datetime
import json
import os
import re
import sys
from _base import pasta_base, periodos_do_caso, tol_dos_resultados  # noqa: E402

from _base import INCLUIR_GD, TXT_GD_LONGO, TXT_GD_METODO, TXT_GD_METODO_CURTO, OCULTAR_CONEXAO_REN, ocultar_conexao  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from graficos_uf import ORDEM_UF, TEXTO, TEXTO2, GRADE, FUNDO, plt, np            # noqa: E402
from gargalo_cmo import modo_referencia                                           # noqa: E402

try:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import PP_ALIGN
    from pptx.util import Inches, Pt
except ImportError:
    sys.exit('ERRO: o pacote python-pptx não está instalado. No Prompt de Comando rode:\n'
             '    python -m pip install python-pptx')

AZUL = RGBColor(0x2a, 0x78, 0xd6)
ESCURO = RGBColor(0x1f, 0x29, 0x33)
CINZA = RGBColor(0x6b, 0x72, 0x80)
CLARO = RGBColor(0xf3, 0xf5, 0xf8)
COR_GARG, COR_EXC = '#e34948', '#8a8984'
TEC_COR = {'Eolica': '#2a78d6', 'Solar': '#eb6834', 'GD Solar': '#1baf7a', 'Biomassa': '#eda100', 'PCH': '#e87ba4',
           'Outras GD': '#6250d6'}
TEC_NOME = {'Eolica': 'Eólica', 'Solar': 'Solar centralizada', 'GD Solar': 'GD solar', 'Biomassa': 'Biomassa', 'PCH': 'PCH',
            'Outras GD': 'Outras GD'}
NOME_UF = {'AC': 'Acre', 'AL': 'Alagoas', 'AM': 'Amazonas', 'AP': 'Amapá', 'BA': 'Bahia', 'CE': 'Ceará',
           'DF': 'Distrito Federal', 'ES': 'Espírito Santo', 'GO': 'Goiás', 'MA': 'Maranhão', 'MG': 'Minas Gerais',
           'MS': 'Mato Grosso do Sul', 'MT': 'Mato Grosso', 'PA': 'Pará', 'PB': 'Paraíba', 'PE': 'Pernambuco',
           'PI': 'Piauí', 'PR': 'Paraná', 'RJ': 'Rio de Janeiro', 'RN': 'Rio Grande do Norte', 'RO': 'Rondônia',
           'RR': 'Roraima', 'RS': 'Rio Grande do Sul', 'SC': 'Santa Catarina', 'SE': 'Sergipe', 'SP': 'São Paulo',
           'TO': 'Tocantins'}


def br(x, casas=0):
    """Número no formato brasileiro (1.234,5)."""
    if x is None or x != x:
        return '–'
    t = f'{x:,.{casas}f}'
    return t.replace(',', 'X').replace('.', ',').replace('X', '.')


def ler_csv(caminho):
    if not os.path.exists(caminho):
        return None
    with open(caminho, encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    # v16_3_5: nos slides, a conexão das renováveis sai dos CSVs de classificação (OCULTAR_CONEXAO_REN em _base)
    return ocultar_conexao(rows) if os.path.basename(caminho).startswith('classificacao_') else rows


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


# ----------------------------------------------------------------------------
# números (todos dos CSVs das etapas)
# ----------------------------------------------------------------------------
# explicações das baterias (usadas também na apresentação detalhada)
TEXTO_BATERIAS = [
    '• Tudo sai da própria rodada do SDDP: gerbat (geração da bateria em cada hora), batstg/batstgi (energia '
    'armazenada) e o cadastro do deck (cbattery/mbattery: barra, MW e MWh de cada bateria valendo em cada mês).',
    '• Estado e subsistema da bateria = os da barra onde ela está ligada.',
    '• Horas com vertimento = horas em que renováveis do mesmo estado (ou subsistema, ou do SIN) verteram mais de 1 MW.',
    '• Nessas horas sobrava energia renovável ali: a energia que entrou nas baterias era sobra, que sem a carga também '
    'teria de ser vertida. Por isso: absorvido pelas baterias = carga das baterias nas horas com vertimento.',
    '• % absorvido = absorvido ÷ (vertimento que sobrou + absorvido): a parte do excedente que as baterias '
    'conseguiram guardar.',
    '• O vertimento que sobrou é o do SDDP, já com as baterias operando. A situação das baterias nessas horas (cheias, '
    'carregando na potência máxima, abaixo do máximo, paradas ou descarregando) mostra por que não absorveram mais.',
    '• O número exato "com × sem baterias" pede uma segunda rodada do SDDP sem as baterias.']
LER_BAT = ['Como ler',
           '• Em cima, à esquerda: descarga (para cima) e carga (para baixo) por hora do dia; linha laranja = '
           'vertimento que sobrou.',
           '• Em cima, à direita: energia armazenada (% da capacidade).',
           '• Embaixo, à esquerda: horas com vertimento, pela situação das baterias.',
           '• Embaixo, à direita: mês a mês.']
LER_BAT_RED = ['Como ler',
               '• Esquerda: vertimento que sobrou (vermelho = restrição elétrica, laranja = restrição elétrica dentro do subsistema, cinza = '
               'restrição energética) e, em rosa, o que as baterias absorveram; % = parte absorvida.',
               '• Meio: energia carregada (nas horas com vertimento e nas outras) e descarregada.',
               '• Direita: situação das baterias nas horas com vertimento.']


def numeros(res):
    N = {}
    rows = ler_csv(os.path.join(res, 'gargalo_cmo', 'vertimento_causa_uf_mensal.csv'))
    if rows:
        g = collections.defaultdict(lambda: np.zeros(2))
        for r in rows:
            g[(r['uf'], r['fonte'])] += [fnum(r['gargalo_GWh']), fnum(r['excesso_sistema_GWh'])]
        N['uf'] = {f_: {u: g[(u, f_)] for u in ORDEM_UF if (u, f_) in g}
                   for f_ in ('renovavel', 'hidro_turbinavel')}
        for f_ in ('renovavel', 'hidro_turbinavel'):
            tot = sum(N['uf'][f_].values()) if N['uf'][f_] else np.zeros(2)
            N[f'tot_{f_}'] = tot
        ren = N['uf']['renovavel']
        cr = ler_csv(os.path.join(res, 'classificacao_vertimento', 'classificacao_resumo.csv')) if OCULTAR_CONEXAO_REN else None
        if cr:
            # v16_3_5: eólica e solar pela classificação da etapa 14, sem a conexão e sem o corte fora da classificação
            # (os mesmos números das figuras); [restrição elétrica, restrição energética]
            ren = {r['grupo']: np.array([fnum(r['gargalo_rede_GWh']) + fnum(r['gargalo_soma_circuitos_GWh']) +
                                         fnum(r.get('gargalo_dupla_GWh')) + fnum(r.get('gargalo_conexao_GWh')),
                                         fnum(r['excesso_sistema_GWh']) + fnum(r['restricao_operativa_GWh'])])
                   for r in cr if r['tipo'] == 'estado' and r['fonte'] == 'ren' and r['grupo'] in ORDEM_UF}
            ren = {u: v for u, v in ren.items() if v.sum() > 0}
            N['uf']['renovavel'] = ren
            N['tot_renovavel'] = sum(ren.values()) if ren else np.zeros(2)
        N['ordem_uf'] = sorted(ren, key=lambda u: -ren[u].sum())
    rows = ler_csv(os.path.join(res, 'gargalo_cmo', 'vertimento_causa_uf_tecnologia.csv'))
    if rows:
        t = collections.defaultdict(float)
        for r in rows:
            if r['fonte'] == 'renovavel':
                t[(r['uf'], r['tecnologia'])] += fnum(r['gargalo_GWh']) + fnum(r['excesso_sistema_GWh'])
        N['tec'] = t
    cu = ler_csv(os.path.join(res, 'classificacao_vertimento', 'classificacao_usinas.csv')) if OCULTAR_CONEXAO_REN else None
    if cu:                                   # v16_3_5: por tecnologia sem a conexão (classificacao_usinas, etapa 14)
        t = collections.defaultdict(float)
        for r in cu:
            if r['fonte'] == 'ren':
                t[(r['uf'], r['tecnologia'])] += fnum(r['total_GWh'])
        N['tec'] = t
    rows = ler_csv(os.path.join(res, 'gargalo_subsistema', 'vertimento_causa_subsistema_mensal.csv'))
    if rows:
        s = collections.defaultdict(lambda: np.zeros(3))
        nomes = {}
        for r in rows:
            if r['mes'] == 'ano':
                s[r['subsistema']] += [fnum(r['gargalo_entre_subsistemas_GWh']), fnum(r['gargalo_dentro_subsistema_GWh']),
                                       fnum(r['excesso_sistema_GWh'])]
                nomes[r['subsistema']] = r['nome']
        N['sub'] = dict(s)
        N['sub_nome'] = nomes
        N['ordem_sub'] = sorted(s, key=lambda k: -s[k].sum())
    rows = ler_csv(os.path.join(res, 'analise_semana', 'resumo_util_fds.csv'))
    if rows:
        for r in rows:
            if r['uf'] == 'BR':
                N['fds'] = (fnum(r['vertimento_util_GWh_dia']), fnum(r['vertimento_fds_GWh_dia']))
    rows = ler_csv(os.path.join(res, 'gargalo_linhas', 'circuitos_no_limite.csv'))
    if rows:
        N['circ'] = sorted([r for r in rows if r['monitorado'] == '1'],
                           key=lambda r: -fnum(r['vertimento_gargalo_coincidente_GWh']))[:5]
        N['circ_sobre'] = [r for r in rows if r['monitorado'] != '1' and fnum(r['pct_horas_sobrecarga']) > 0]
    rows = ler_csv(os.path.join(res, 'gargalo_subsistema', 'intercambios_subsistemas.csv'))
    if rows:
        N['itc'] = sorted(rows, key=lambda r: -fnum(r['pct_horas_cmo_separado']))[:5]
    return N


# ----------------------------------------------------------------------------
# gráficos próprios
# ----------------------------------------------------------------------------
def mapa(N, saida, ano):
    arq = os.path.join(pasta_base(), 'mapa_uf.json')
    if 'uf' not in N or not os.path.exists(arq):
        return None
    from matplotlib.collections import PolyCollection
    from matplotlib.colors import LinearSegmentedColormap, Normalize
    geo = json.load(open(arq, encoding='utf-8'))['uf']
    ren = N['uf']['renovavel']
    tot = {u: ren[u].sum() if u in ren else 0.0 for u in geo}
    pct = {u: 100 * ren[u][0] / ren[u].sum() if u in ren and ren[u].sum() >= 10 else np.nan for u in geo}
    fig, axs = plt.subplots(1, 2, figsize=(15, 7.6))
    paineis = ((axs[0], tot, LinearSegmentedColormap.from_list('v', ['#f1f4f9', '#9cc3ee', '#2a78d6', '#123c73']),
                Normalize(0, max(tot.values()) or 1), 'Vertimento renovável no ano (GWh)', 'GWh'),
               (axs[1], pct, LinearSegmentedColormap.from_list('g', ['#f7efe9', '#f2a3a2', '#e34948', '#8a1c1b']),
                Normalize(0, max(50, np.nanmax(list(pct.values())) if np.isfinite(list(pct.values())).any() else 50)),
                '% do vertimento renovável por restrição elétrica', '%'))
    centro = {u: np.mean(np.vstack(max(p, key=len)), axis=0) for u, p in geo.items()}
    desloc = {'DF': (0.0, 0.0), 'SE': (0.9, -0.3), 'AL': (1.3, 0.1), 'PB': (1.9, -0.2), 'RN': (0.5, 0.4),
              'PE': (0.4, 0.0), 'ES': (1.0, -0.2), 'RJ': (0.6, -0.8), 'SC': (0.6, 0.0)}
    for ax, val, cmap, norm, titulo, un in paineis:
        polys, cores = [], []
        for u, partes in geo.items():
            v = val.get(u, np.nan)
            for parte in partes:
                polys.append(parte)
                cores.append(cmap(norm(v)) if v == v else '#e6e6e3')
        ax.add_collection(PolyCollection(polys, facecolors=cores, edgecolors=FUNDO, linewidths=0.8))
        for u, (x, y) in centro.items():
            dx, dy = desloc.get(u, (0, 0))
            v = val.get(u, np.nan)
            txt = u if v != v else (f'{u}\n{br(v)}' if un == 'GWh' and v >= 50 else
                                     (f'{u}\n{br(v)}%' if un == '%' else u))
            claro = v == v and norm(v) > 0.55
            ax.text(x + dx, y + dy, txt, ha='center', va='center', fontsize=7.5,
                    color='white' if claro else TEXTO, fontweight='bold' if v == v and norm(v) > 0.3 else 'normal')
        ax.set_xlim(-74.5, -34)
        ax.set_ylim(-34.5, 6)
        ax.set_aspect('equal')
        ax.axis('off')
        ax.set_title(titulo, loc='left', fontsize=11)
        sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
        cb = fig.colorbar(sm, ax=ax, orientation='horizontal', fraction=0.035, pad=0.02, aspect=40)
        cb.outline.set_visible(False)
        cb.ax.tick_params(labelsize=8, colors=TEXTO2)
    fig.suptitle(f'Vertimento renovável por estado, {ano}', x=0.01, ha='left',
                 fontsize=14, fontweight='bold')
    fig.text(0.01, 0.01, 'Estado = UF da barra de conexão da usina. Média dos cenários. % por restrição elétrica só para estados '
             'com 10 GWh ou mais (cinza = abaixo disso). Contorno dos estados: IBGE. Dados: gargalo_cmo.',
             fontsize=8, color=TEXTO2)
    fig.subplots_adjust(left=0.01, right=0.99, top=0.9, bottom=0.08, wspace=0.04)
    nome = os.path.join(saida, 'mapa_vertimento_uf.png')
    fig.savefig(nome, dpi=130)
    plt.close(fig)
    return nome


def grafico_tecnologia(N, saida, ano):
    if 'tec' not in N or 'ordem_uf' not in N:
        return None
    t = N['tec']
    ufs = [u for u in N['ordem_uf'] if sum(t.get((u, k), 0) for k in TEC_COR) >= 1][::-1]
    if not ufs:
        return None
    fig, axs = plt.subplots(1, 2, figsize=(14, 0.34 * len(ufs) + 2))
    for ax, pct in zip(axs, (False, True)):
        esq = np.zeros(len(ufs))
        tot = np.array([sum(t.get((u, k), 0) for k in TEC_COR) for u in ufs])
        for k in TEC_COR:
            v = np.array([t.get((u, k), 0) for u in ufs])
            if pct:
                v = 100 * v / np.maximum(tot, 1e-9)
            ax.barh(range(len(ufs)), v, left=esq, color=TEC_COR[k], height=0.72, edgecolor=FUNDO, linewidth=1,
                    label=TEC_NOME[k])
            esq += v
        ax.set_yticks(range(len(ufs)), ufs)
        ax.grid(axis='x', color=GRADE, linewidth=0.6)
        ax.set_axisbelow(True)
        if pct:
            ax.set_xlim(0, 100)
            ax.set_title('Participação de cada tecnologia (%)', loc='left', fontsize=10)
        else:
            for k_, u in enumerate(ufs):
                ax.text(tot[k_], k_, f' {br(tot[k_])}', va='center', fontsize=8, color=TEXTO2)
            ax.set_xlim(0, tot.max() * 1.15)
            ax.set_title('Vertimento no ano (GWh, média dos cenários)', loc='left', fontsize=10)
            ax.legend(loc='lower right', fontsize=8, frameon=False)
    fig.suptitle(f'Vertimento renovável por estado e tecnologia, {ano}', x=0.01, ha='left',
                 fontsize=13, fontweight='bold')
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    nome = os.path.join(saida, 'tecnologia_uf.png')
    fig.savefig(nome, dpi=130)
    plt.close(fig)
    return nome


# ----------------------------------------------------------------------------
# slides
# ----------------------------------------------------------------------------
def partes_imagem(cam, pasta_tmp, alvo=0.62, n_forcado=None):
    """Divide uma figura alta em partes de proporção ~alvo (altura/largura), cortando em faixas em branco
    entre os painéis. Devolve a lista de arquivos (a própria figura se não precisar dividir)."""
    from PIL import Image
    with Image.open(cam) as im:
        w, h = im.size
        if not n_forcado and h / w <= 0.95:
            return [cam]
        g = np.asarray(im.convert('L'), dtype=np.int16)
        n = n_forcado or max(2, min(int(np.ceil((h / w) / alvo)), 3))
        branca = (g.max(axis=1) - g.min(axis=1)) <= 3           # linha toda da mesma cor (sem desenho)
        cortes = [0]
        for k in range(1, n):
            ideal = int(h * k / n)
            ini, fim = max(cortes[-1] + 50, ideal - h // 4), min(h - 50, ideal + h // 4)
            # faixas contínuas em branco na janela; corta no meio da MAIS LARGA (espaço entre painéis)
            faixas, j = [], ini
            while j < fim:
                if branca[j]:
                    j0 = j
                    while j < fim and branca[j]:
                        j += 1
                    faixas.append((j - j0, -abs((j0 + j) // 2 - ideal), (j0 + j) // 2))
                j += 1
            cortes.append(int(max(faixas)[2]) if faixas else ideal)
        cortes.append(h)
        os.makedirs(pasta_tmp, exist_ok=True)
        nome = os.path.splitext(os.path.basename(cam))[0]
        out = []
        for k in range(n):
            arq = os.path.join(pasta_tmp, f'{nome}_parte{k + 1}.png')
            im.crop((0, cortes[k], w, cortes[k + 1])).save(arq)
            out.append(arq)
        return out


class Deck:
    def __init__(self, res, tmp):
        self.res, self.tmp = res, tmp
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(13.333), Inches(7.5)
        self.vazio = self.prs.slide_layouts[6]
        self.faltando = []
        self.n = 0

    def _texto(self, slide, x, y, w, h, texto, tam=14, cor=ESCURO, negrito=False, alinhar=None):
        caixa = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = caixa.text_frame
        tf.word_wrap = True
        linhas = texto if isinstance(texto, list) else [texto]
        for i, ln in enumerate(linhas):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = ln
            p.font.size = Pt(tam)
            p.font.color.rgb = cor
            p.font.bold = negrito
            if alinhar:
                p.alignment = alinhar
            if isinstance(texto, list):
                p.space_after = Pt(8)
        return caixa

    def _base(self, titulo, fonte=None, notas=None):
        s = self.prs.slides.add_slide(self.vazio)
        self.n += 1
        barra = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(0.12), Inches(7.5))
        barra.fill.solid()
        barra.fill.fore_color.rgb = AZUL
        barra.line.fill.background()
        self._texto(s, 0.45, 0.25, 12.4, 0.9, titulo, tam=24, negrito=True)
        rod = f'Fonte: {fonte}' if fonte else ''
        self._texto(s, 0.45, 7.05, 11.5, 0.35, rod, tam=9, cor=CINZA)
        self._texto(s, 12.3, 7.05, 0.8, 0.35, str(self.n), tam=9, cor=CINZA, alinhar=PP_ALIGN.RIGHT)
        if notas:
            s.notes_slide.notes_text_frame.text = notas
        return s

    def imagem(self, titulo, caminho_rel, notas=None, lateral=None, fonte=None, partes=None):
        """Slide com um gráfico. lateral = lista de frases mostradas à direita (para figuras altas)."""
        cam = caminho_rel if os.path.isabs(caminho_rel) else os.path.join(self.res, caminho_rel)
        if not os.path.exists(cam):
            self.faltando.append(caminho_rel)
            return False
        partes = partes_imagem(cam, os.path.join(self.tmp, 'partes'), n_forcado=partes)
        for k, parte in enumerate(partes):
            tit = titulo if len(partes) == 1 else f'{titulo} ({k + 1}/{len(partes)})'
            self._slide_imagem(tit, parte, fonte or caminho_rel.replace('/', '\\'), notas, lateral)
        return True

    def _slide_imagem(self, titulo, cam, fonte, notas, lateral):
        s = self._base(titulo, fonte, notas)
        from PIL import Image
        with Image.open(cam) as im:
            w_px, h_px = im.size
        x0, y0, wmax, hmax = 0.45, 1.2, 12.45, 5.8
        if lateral:
            wmax = 9.4
        esc = min(wmax / w_px, hmax / h_px)
        w, h = w_px * esc, h_px * esc
        x = x0 + (wmax - w) / 2 if not lateral else x0
        s.shapes.add_picture(cam, Inches(x), Inches(y0 + (hmax - h) / 2), Inches(w), Inches(h))
        if lateral:
            caixa = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x0 + w + 0.3), Inches(1.4), Inches(12.9 - (x0 + w + 0.3)), Inches(5.3))
            caixa.fill.solid()
            caixa.fill.fore_color.rgb = CLARO
            caixa.line.fill.background()
            self._texto(s, x0 + w + 0.5, 1.55, 12.6 - (x0 + w + 0.5), 5.0, lateral, tam=13)

    def secao(self, titulo, subtitulo=''):
        s = self.prs.slides.add_slide(self.vazio)
        self.n += 1
        fundo = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, self.prs.slide_width, self.prs.slide_height)
        fundo.fill.solid()
        fundo.fill.fore_color.rgb = AZUL
        fundo.line.fill.background()
        self._texto(s, 0.9, 2.7, 11.5, 1.2, titulo, tam=36, cor=RGBColor(255, 255, 255), negrito=True)
        if subtitulo:
            self._texto(s, 0.9, 3.8, 11.5, 1.0, subtitulo, tam=18, cor=RGBColor(0xdc, 0xe8, 0xf8))

    def texto(self, titulo, itens, fonte=None, notas=None):
        s = self._base(titulo, fonte, notas)
        self._texto(s, 0.7, 1.4, 12.0, 5.5, itens, tam=17)

    def numeros(self, titulo, cartoes, fonte=None, notas=None):
        """cartoes = lista de (número, descrição)."""
        s = self._base(titulo, fonte, notas)
        n = len(cartoes)
        col = 3 if n > 4 else n
        lin = int(np.ceil(n / col))
        w, h = 12.3 / col - 0.25, (5.4 / lin) - 0.25
        for i, (num, desc) in enumerate(cartoes):
            x, y = 0.5 + (i % col) * (w + 0.25), 1.35 + (i // col) * (h + 0.25)
            c = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
            c.fill.solid()
            c.fill.fore_color.rgb = CLARO
            c.line.fill.background()
            self._texto(s, x + 0.25, y + 0.2, w - 0.5, h * 0.5, num, tam=34, cor=AZUL, negrito=True)
            self._texto(s, x + 0.25, y + h * 0.52, w - 0.5, h * 0.45, desc, tam=13, cor=ESCURO)

    def capa(self, titulo, subtitulo, data):
        s = self.prs.slides.add_slide(self.vazio)
        self.n += 1
        fundo = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, self.prs.slide_width, self.prs.slide_height)
        fundo.fill.solid()
        fundo.fill.fore_color.rgb = ESCURO
        fundo.line.fill.background()
        faixa = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(2.45), Inches(1.2), Inches(0.09))
        faixa.fill.solid()
        faixa.fill.fore_color.rgb = AZUL
        faixa.line.fill.background()
        self._texto(s, 0.9, 2.7, 11.5, 1.5, titulo, tam=38, cor=RGBColor(255, 255, 255), negrito=True)
        self._texto(s, 0.9, 4.1, 11.5, 1.0, subtitulo, tam=18, cor=RGBColor(0xc8, 0xd3, 0xe0))
        self._texto(s, 0.9, 6.5, 11.5, 0.5, data, tam=12, cor=RGBColor(0xa0, 0xab, 0xb8))


def main():
    p = argparse.ArgumentParser(description='Monta a apresentação .pptx com os resultados.')
    p.add_argument('caso', help='pasta do caso SDDP (com resultados_uf_v16_3_5 dentro) ou a própria resultados_uf_v16_3_5')
    p.add_argument('--ano', type=int, default=2030)
    p.add_argument('--saida')
    a = p.parse_args()
    res = a.caso if os.path.basename(os.path.normpath(a.caso)).lower() == 'resultados_uf_v16_3_5' else \
        os.path.join(a.caso, 'resultados_uf_v16_3_5')
    if not os.path.isdir(res):
        sys.exit(f'ERRO: não achei a pasta {res}. Rode antes o rodar_tudo.bat')
    saida = a.saida or os.path.join(res, 'apresentacao')
    os.makedirs(saida, exist_ok=True)
    ano = a.ano

    print('Lendo os números dos CSVs...')
    tol = tol_dos_resultados(res)
    N = numeros(res)
    ref_dem = modo_referencia(res) in ('demanda', 'demanda_sem_isoladas')
    TXT_SIN = ('• CMO do SIN = média do CMO das barras do SIN ponderada pela carga de cada barra (soma de CMO × carga ÷ '
               'carga total): o preço onde está o consumo. Barras sem carga (subestações coletoras de usinas) não puxam '
               'a referência.' if ref_dem else
               '• CMO do SIN = mediana do CMO de todas as barras do SIN (metade das barras acima, metade abaixo). '
               'Representa o preço do sistema sem ser puxado por poucas barras com valores extremos.')
    TXT_GRUPO = 'ponderado pela carga das barras' if ref_dem else 'mediana das barras'
    if 'uf' not in N:
        print('  AVISO: sem gargalo_cmo\\vertimento_causa_uf_mensal.csv (etapa 6): os números principais ficam de fora')
    print('Gerando o mapa e o gráfico de tecnologia...')
    arq_mapa = mapa(N, saida, ano)
    arq_tec = grafico_tecnologia(N, saida, ano)

    D = Deck(res, saida)
    ren = N.get('tot_renovavel', np.zeros(2))
    hid = N.get('tot_hidro_turbinavel', np.zeros(2))
    tot_ren = ren.sum()
    ordem = N.get('ordem_uf', [])
    top5 = ordem[:5]
    pct = (lambda a_, b_: 100 * a_ / b_ if b_ > 0 else 0)

    D.capa(f'Vertimento de energia renovável no SIN — {ano}',
           'Análise das saídas do SDDP (simulação horária com rede elétrica): quanto, onde, quando e por quê',
           datetime.date.today().strftime('%d/%m/%Y'))

    # mensagem principal
    cartoes = []
    if tot_ren > 0:
        cartoes.append((f'{br(tot_ren)} GWh', f'vertimento renovável em {ano}'))
        cartoes.append((f'{br(pct(ren[0], tot_ren))}%', 'do vertimento renovável ocorre com a usina atrás de um '
                                                        'restrição elétrica; o resto é restrição energética'))
    if hid.sum() > 0:
        cartoes.append((f'{br(hid.sum())} GWh', f'vertimento turbinável das hidrelétricas, '
                                                f'{br(pct(hid[0], hid.sum()))}% por restrição elétrica'))
    if top5 and tot_ren > 0:
        s5 = sum(N['uf']['renovavel'][u].sum() for u in top5)
        cartoes.append((f'{br(pct(s5, tot_ren))}%', f'do vertimento renovável em 5 estados: {", ".join(top5)}'))
    if 'sub' in N:
        st = sum(N['sub'].values())
        cartoes.append((f'{br(pct(st[0], st.sum()))}%', 'do vertimento (renovável + hidro) com o subsistema inteiro '
                                                        'abaixo do CMO do SIN (restrição elétrica entre subsistemas)'))
    if 'fds' in N:
        u_, f_ = N['fds']
        cartoes.append((f'{br(f_)} × {br(u_)}', 'GWh/dia de vertimento: fim de semana × dia útil'))
    bat_ = (ler_csv(os.path.join(res, 'baterias', 'baterias_resumo_sin.csv')) or [None])[0]
    if bat_ and fnum(bat_['carga_GWh']) > 0:
        cartoes.append((f'{br(fnum(bat_["pct_absorvido_pelas_baterias"]), 1)}%',
                        f'do excedente renovável nas horas com vertimento absorvido pelas baterias '
                        f'({br(fnum(bat_["carga_nas_horas_com_vertimento_GWh"]))} GWh)'))
    if cartoes:
        D.numeros('Mensagem principal', cartoes[:6], fonte='gargalo_cmo, gargalo_subsistema e analise_semana (CSVs)',
                  notas='Números calculados automaticamente dos CSVs das etapas. Ajuste o texto se quiser.')

    D.texto('Caso e método', [
        f'• Saídas horárias do SDDP para {ano} (simulação com rede elétrica, fluxo DC), média dos cenários.',
        '• Somente dados de entrada e saída do SDDP: vergnd, gergnd, envetu, cmgbus, businj, acline_flow, '
        'transformer_flow, interc, gerhid, gerter, demxba, gerbat, batstg/batstgi e os arquivos do deck (rede, usinas, '
        'carga, baterias).',
        '• Estado da usina = UF da barra de conexão; subsistema = o da barra (dbus.dat / sistem.dat).',
        TXT_GD_METODO,
        '• Hora 1 = 00h–01h.'])
    D.texto('O que é o CMO e por que ele mostra a restrição elétrica', [
        '• O CMO (custo marginal de operação) de uma barra é quanto custaria atender 1 MWh a mais de carga naquela '
        'barra, naquela hora. O SDDP calcula esse valor para cada barra (saída cmgbus).',
        '• Se nenhuma linha está no limite, a energia chega a qualquer barra pelo mesmo custo: o CMO é igual em todo o SIN.',
        '• Se uma linha chega ao limite, a energia de um lado não consegue passar para o outro. Do lado em que sobra '
        'energia, 1 MWh a mais não tem para onde ir e o CMO cai (fica perto de zero). Do outro lado, ele fica mais alto.',
        '• Por isso: se uma usina verte e o CMO da barra dela está ABAIXO do CMO do SIN, a energia dela está presa atrás '
        'de uma linha no limite → vertimento por RESTRIÇÃO ELÉTRICA.',
        '• Se a usina verte e o CMO da barra dela é IGUAL ao do SIN (mesmo perto de zero), sobra energia no país inteiro '
        '→ vertimento por RESTRIÇÃO ENERGÉTICA (falta de demanda).'],
        notas='CMO de cada barra: arquivo cmgbus do SDDP. Barra de cada usina: busconnection.dat e hydrounit??.dat.')
    D.texto('Como cada MW vertido é classificado', [
        '• A classificação é feita em cada hora, em cada cenário e para cada usina que verteu.',
        TXT_SIN,
        '• Por estado: CMO da barra da usina abaixo do CMO do SIN → RESTRIÇÃO ELÉTRICA (vermelho); igual → RESTRIÇÃO ENERGÉTICA (cinza).',
        f'• Por subsistema: CMO do subsistema ({TXT_GRUPO} do subsistema) abaixo do SIN → restrição elétrica ENTRE '
        'subsistemas (vermelho): o subsistema inteiro está preso. Subsistema no preço do SIN, mas a barra da usina abaixo '
        'do subsistema → restrição elétrica DENTRO do subsistema (laranja): só a rede perto da usina está no limite. Nenhum dos '
        'dois → RESTRIÇÃO ENERGÉTICA (cinza).',
        f'• "Abaixo" quer dizer mais de {tol:g} $/MWh abaixo. Diferenças menores aparecem por perdas e arredondamentos e não '
        'indicam linha no limite; por isso são tratadas como preço igual.',
        TXT_GD_METODO_CURTO])

    # SIN completo (todas as barras e usinas somadas)
    bat_sin = (ler_csv(os.path.join(res, 'baterias', 'baterias_resumo_sin.csv')) or [None])[0]
    D.secao('SIN completo', 'Vertimento, geração, balanço e baterias somando todo o sistema')
    D.imagem('SIN completo: geração e vertimento renovável por hora do dia', 'graficos/SIN.png',
             notas=f'Soma de todas as usinas renováveis do SIN (vertimento {TXT_GD_LONGO}). Caixas = variação '
                   'entre os dias e os cenários do ano.')
    D.imagem('SIN completo: vertimento por mês e hora do dia', 'graficos/mapa_calor_vergnd_sin.png')
    D.imagem('SIN completo: vertimento por tecnologia', 'graficos/vertimento_tecnologia_sin.png')
    ler_bal_sin = ['Como ler', '• Abaixo da linha preta: carga do SIN.', '• Rosa acima da carga: carga das baterias.',
                   '• Hachurado no topo: vertido (vermelho = restrição elétrica, cinza = restrição energética).',
                   '• Embaixo: térmica, hidro e baterias em cada situação da hora.']
    D.imagem('SIN completo: o que estava gerando quando houve corte', 'balanco_sin/balanco_SIN.png',
             lateral=ler_bal_sin, partes=2)
    if bat_sin:
        D.imagem(f'SIN completo: as baterias absorveram {br(fnum(bat_sin["carga_nas_horas_com_vertimento_GWh"]))} GWh '
                 f'nas horas com vertimento ({br(fnum(bat_sin["pct_absorvido_pelas_baterias"]), 1)}% do excedente)',
                 'baterias/bateria_SIN.png', lateral=LER_BAT)
    D.imagem('SIN completo: curtailment somado no ano em cada hora do dia', 'balanco_sin/balanco_SIN_total_por_hora.png',
             notas='Cada barra soma o vertimento daquela hora em todos os dias do ano (GWh, média dos cenários).')
    D.imagem('SIN completo: vertimento, CMO e linhas no limite por hora do dia', 'gargalo_linhas/por_estado/estado_SIN.png')
    D.imagem('SIN completo: vertimento, CMO e linhas por situação da hora', 'relacao_gargalo/relacao_SIN.png')
    D.imagem('SIN completo: geração e vertimento renovável mês a mês por tecnologia',
             'graficos_tabelas/mensal_tecnologia_SIN.png')
    D.imagem('CMO por mês e hora do dia: SIN e cada estado', 'graficos_tabelas/mapa_calor_cmo.png')

    # A. quanto e onde
    D.secao('Quanto e onde', 'Vertimento por estado e tecnologia')
    if arq_mapa and top5 and tot_ren > 0:
        u1 = top5[0]
        D.imagem(f'{NOME_UF.get(u1, u1)} concentra {br(pct(N["uf"]["renovavel"][u1].sum(), tot_ren))}% do '
                 f'vertimento renovável; 5 estados somam '
                 f'{br(pct(sum(N["uf"]["renovavel"][u].sum() for u in top5), tot_ren))}%', arq_mapa,
                 fonte='apresentacao\\mapa_vertimento_uf.png (dados: gargalo_cmo\\vertimento_causa_uf_mensal.csv)',
                 notas='À esquerda, GWh vertidos no ano por estado; à direita, quanto desse vertimento ocorreu com a '
                       'barra da usina atrás de uma restrição elétrica.')
    if arq_tec:
        D.imagem('Que tecnologia verte em cada estado', arq_tec,
                 fonte='apresentacao\\tecnologia_uf.png (dados: gargalo_cmo\\vertimento_causa_uf_tecnologia.csv)')
    D.imagem('Mapa: tecnologias que vertem em cada estado', 'mapas/mapa_tecnologias.png',
             notas='Tamanho da pizza = GWh vertidos no ano no estado; fatias = tecnologias. À direita, os totais do SIN.')
    D.imagem('Mapa: vertimento de cada tecnologia por estado', 'mapas/mapa_tecnologias_paineis.png', partes=1)
    D.imagem('Usinas que mais vertem', 'graficos_tabelas/usinas_que_mais_vertem.png')

    # B. quando
    D.secao('Quando', 'Mês, hora do dia e tipo de dia')
    nota_e3 = f'Gráficos das etapas 3 e 4 (vertimento {TXT_GD_LONGO}; período escolhido na etapa 3).'
    D.imagem('Vertimento por mês e hora do dia', 'graficos/mapa_calor_vergnd_estados.png', notas=nota_e3)
    D.imagem('Perfil do vertimento por hora do dia, por estado', 'graficos/boxplot_vergnd_estados.png', notas=nota_e3)
    if 'fds' in N:
        u_, f_ = N['fds']
        tit = f'Fim de semana: {br(f_)} GWh/dia de vertimento, contra {br(u_)} GWh/dia em dia útil'
    else:
        tit = 'Dia útil × fim de semana'
    D.imagem(tit, 'analise_semana/resumo_util_fds.png', notas=nota_e3)
    D.imagem('Vertimento × carga líquida', 'analise_semana/carga_liquida_x_vertimento.png', notas=nota_e3)
    D.imagem('Vertimento mês a mês por causa: SIN e cada estado', 'graficos_tabelas/mensal_estados.png')

    # C. por quê
    D.secao('Por quê', 'Restrição elétrica × restrição energética')
    if tot_ren > 0:
        tit = (f'{br(pct(ren[1], tot_ren))}% do vertimento renovável é por restrição energética; '
               f'{br(pct(ren[0], tot_ren))}% por restrição elétrica')
    else:
        tit = 'Restrição elétrica × restrição energética, por estado'
    D.imagem(tit, 'gargalo_cmo/gargalo_resumo.png')
    D.imagem('Em que horas cada estado está em restrição elétrica', 'relacao_gargalo/ocorrencias_estados.png')
    D.imagem('Restrições de intercâmbio e elos CC no limite, mês a mês', 'gargalo_cmo/restricoes_ativas.png')
    D.imagem('Vertimento por causa × injeção líquida do estado', 'gargalo_linhas/injecao_x_vertimento_causa.png')
    D.imagem('Vertimento por tecnologia e causa', 'graficos_tabelas/tecnologia_causa.png')

    # C2. classificação em duas etapas (CMO ponderado pela demanda + somas de circuitos)
    cls = ler_csv(os.path.join(res, 'classificacao_vertimento', 'classificacao_resumo.csv')) or []
    if cls:
        fora_ren_ = 0.0                                   # v16_3_5: corte fora da classificação (etapa 14)
        _arq_p = os.path.join(res, 'classificacao_vertimento', 'classificacao_parametros.txt')
        if os.path.exists(_arq_p):
            for _ln in open(_arq_p, encoding='utf-8'):
                _x = _ln.split()
                if len(_x) == 2 and _x[0] == 'fora_da_classificacao_ren_GWh':
                    fora_ren_ = float(_x[1])
        D.secao('Restrição elétrica por rede, soma de circuitos, restrição energética ou restrição operativa',
                'Classificação do vertimento em três passos')
        D.texto('Como cada MW vertido é classificado em três passos', [
            '• 1º passo: o CMO da barra da usina é comparado com o CMO do SIN, a média das barras ponderada pela carga. Mais de '
            f'{tol:g} $/MWh abaixo → há RESTRIÇÃO ELÉTRICA: a energia dali não consegue chegar ao resto do sistema.',
            '• 2º passo, quando há restrição elétrica: trafo ou linha só da usina no limite → RESTRIÇÃO ELÉTRICA POR CONEXÃO '
            '(vem antes). Senão, mede-se quanto reduzem o CMO da barra a soma de circuitos no limite (EXPNE, NE→SE, MAD→SE...) '
            f'e a linha ou trafo da rede no limite; cada um conta a partir de {tol:g} $/MWh: só a soma → POR SOMA DE CIRCUITOS; '
            'só a linha/trafo → POR REDE; os dois → RESTRIÇÃO ELÉTRICA DUPLA (soma + rede); nenhum → por rede, sem circuito no limite.',
            '• A parte de cada soma na queda de preço é o custo marginal dela (cmgsuc) × quanto da energia da usina passa pelos '
            'circuitos da soma, pela rede do deck.',
            '• 3º passo, quando não há restrição elétrica: CMO do SIN até 20 $/MWh (perto do custo de corte das renováveis) → RESTRIÇÃO ENERGÉTICA'
            '. Acima disso → RESTRIÇÃO OPERATIVA: não sobra energia, mas a usina verte por uma regra que não aparece no '
            'CMO (defluência mínima, hidrograma, limite de geração).',
            '• Nas renováveis, antes de chamar de operativa (e quando o preço caiu sem circuito no limite, fora o complexo solar '
            'RALTO na PB): procura-se um circuito monitorado no limite até 4 barras da usina que a energia dela carregue no '
            'sentido do limite (10% ou mais de cada MW a mais, pela rede do deck). Se houver → RESTRIÇÃO ELÉTRICA (por conexão '
            'ou por rede). Se não houver, o corte fica fora da classificação e não entra nos gráficos' + (f' ({br(fora_ren_, 1)} GWh no ano, {br(pct(fora_ren_, tot_ren), 2)}% '
            'do vertimento).' if fora_ren_ > 0 else '.'),
            f'• Vertimento renovável {TXT_GD_LONGO} e vertimento turbinável das hidrelétricas.'] +
            (['• Nas eólicas e solares, o corte por restrição elétrica por conexão é calculado, mas não aparece nos gráficos, '
              'mapas e totais desta apresentação (está nas planilhas da etapa 14).'] if OCULTAR_CONEXAO_REN else []))
        sin_ = [r for r in cls if r['tipo'] == 'SIN']
        t_ = sum(fnum(r['total_GWh']) for r in sin_)
        if t_ > 0:
            gc_ = sum(fnum(r.get('gargalo_conexao_GWh')) for r in sin_)
            g1_ = sum(fnum(r['gargalo_rede_GWh']) for r in sin_)
            g2_ = sum(fnum(r['gargalo_soma_circuitos_GWh']) for r in sin_)
            gd_ = sum(fnum(r.get('gargalo_dupla_GWh')) for r in sin_)               # v16_3_4
            op_ = sum(fnum(r.get('restricao_operativa_GWh')) for r in sin_)
            tit = (f'{br(pct(gc_, t_), 1)}% restrição elétrica por conexão, {br(pct(g1_, t_))}% restrição elétrica por rede, '
                   f'{br(pct(g2_, t_), 1)}% soma de circuitos, {br(pct(gd_, t_), 1)}% dupla, '
                   f'{br(pct(t_ - gc_ - g1_ - g2_ - gd_ - op_, t_))}% restrição energética'
                   f' e {br(pct(op_, t_))}% restrição operativa')
        else:
            tit = 'Classificação do vertimento em três passos'
        D.imagem(tit, 'classificacao_vertimento/funil_SIN.png')
        D.imagem('SIN: classificação por hora do dia e mês a mês', 'classificacao_vertimento/classificacao_SIN.png')
        D.imagem('Classificação por subsistema', 'classificacao_vertimento/classificacao_subsistemas.png')
        D.imagem('Classificação por estado', 'classificacao_vertimento/classificacao_estados.png')
        D.imagem('Mapa: tipo de curtailment em cada estado', 'mapas/mapa_tipo_curtailment.png',
                 notas='Tamanho da pizza = GWh vertidos no ano no estado; fatias = os tipos da classificação.')
        D.imagem('Mapa: vertimento de cada tipo por estado', 'mapas/mapa_tipo_curtailment_paineis.png', partes=1)
        D.imagem('Mapa: tipo do vertimento turbinável das hidrelétricas', 'mapas/mapa_tipo_curtailment_hidro.png')
        D.imagem('Motivo da restrição por elemento da rede (formato do painel do ONS)',
                 'motivo_restricao/motivo_restricao_SIN.png',
                 notas='Cada MWh vertido tem um único motivo: o elemento no limite que prende a usina, ligado a ela pela '
                       'rede (mesma ilha de preço; elemento radial: a usina tem de estar atrás dele). Os valores em MWmed '
                       'podem ser somados. Simulação do SDDP, não a operação real.')
        if not OCULTAR_CONEXAO_REN:
            D.imagem('Restrição por capacidade de conexão (trafo ou linha radial só de geração)',
                     'motivo_restricao/conexao/motivo_conexao_SIN.png',
                     notas='Conexão = elevador/coletor ou linha exclusiva das usinas no limite, com a usina atrás dele. Fica '
                           'separada da confiabilidade da rede. Limite do deck x potência instalada: '
                           'motivo_restricao\\conexao_limite_x_potencia.csv.')
        nota_rede = ('Barras com vertimento (tamanho = GWh; cor = tipo que mais pesou; GD = parte da geração '
                     'distribuída). REDE: elementos que mais prendem eólica e solar (MWmed atribuído pela etapa 20). '
                     'CONEXÃO de usina (quadrado ou tracejado): elevadores/coletores mais tempo no limite, marcados '
                     'UHE, UTE ou REN. Posições com * são estimadas pelas barras vizinhas na rede.')
        D.imagem('Mapa da rede: onde verte e circuitos mais carregados', 'mapas_rede/mapa_rede_SIN.png', notas=nota_rede)
        # mapas da rede dos estados que mais vertem (os 4 primeiros)
        bm = ler_csv(os.path.join(res, 'mapas_rede', 'barras_vertimento_mapa.csv')) or []
        por_uf = collections.Counter()
        for r in bm:
            if r.get('fonte') == 'ren':
                por_uf[r.get('uf', '')] += fnum(r.get('total_GWh'))
        for u, _ in por_uf.most_common(4):
            if u:
                D.imagem(f'Mapa da rede: {u}', f'mapas_rede/por_estado/mapa_rede_{u}.png', notas=nota_rede)
        D.imagem('Somas de circuitos no limite e vertimento coincidente', 'classificacao_vertimento/somas_responsaveis.png')
        # v16_3_1: mês a mês e nas horas escolhidas no rodar_tudo (os mapas de cada mês estão nas pastas)
        if os.path.exists(os.path.join(res, 'mapas', 'mapa_tipo_curtailment_meses.png')):
            D.secao('Mês a mês', 'Mapas e balanço de cada mês do ano')
            nota_m = ('Os 12 meses na mesma escala. Os mapas de cada mês em tamanho grande estão em mapas\\por_mes; '
                      'os mapas da rede de cada mês em mapas_rede\\por_mes.')
            D.imagem('Vertimento renovável por estado e tipo de curtailment, mês a mês (GWh no mês)',
                     'mapas/mapa_tipo_curtailment_meses.png', notas=nota_m)
            D.imagem('Vertimento renovável por estado e tecnologia, mês a mês (GWh no mês)',
                     'mapas/mapa_tecnologias_meses.png', notas=nota_m)
            D.imagem('Vertimento turbinável das hidrelétricas por estado e tipo, mês a mês (GWh no mês)',
                     'mapas/mapa_tipo_curtailment_hidro_meses.png', notas=nota_m)
            D.imagem('SIN completo: balanço por hora do dia em cada mês', 'balanco_sin/por_mes/balanco_SIN_meses.png',
                     notas='MW médio de cada hora do dia em cada mês; vertido = renovável + turbinável das '
                           'hidrelétricas; faixas sombreadas = horas escolhidas. Os balanços de cada estado e '
                           'subsistema estão em balanco_uf\\por_mes e balanco_subsistema\\por_mes.')
            for per in periodos_do_caso(res):
                q = per['desc']
                pa = per['arq']
                pp = f'periodos/{pa}'
                D.secao(f'Nas horas escolhidas: {q}', 'Os mesmos resultados, só nessas horas, no ano e mês a mês')
                nota_p = (f'Só a {q}' if len(per['horas']) == 1 else f'Só as {q}') + \
                    ', nos dias do ano (média dos cenários). Hora 19 = das 18h às 19h.'
                D.imagem(f'Resumo do SIN, {q}', f'{pp}/resumo_SIN.png', notas=nota_p)
                D.imagem(f'Geração e vertimento renovável mês a mês por tecnologia, {q}',
                         f'{pp}/geracao_vertimento_tecnologia_SIN.png', notas=nota_p)
                D.imagem(f'Tipo de curtailment mês a mês, {q}', f'{pp}/classificacao_mes_SIN.png', notas=nota_p)
                D.imagem(f'Vertimento renovável por estado e tecnologia, {q}',
                         f'mapas/por_periodo/mapa_tecnologias_{pa}.png', notas=nota_p)
                D.imagem(f'Estados que mais vertem, {q}', f'{pp}/classificacao_estados.png', notas=nota_p)
                D.imagem(f'Vertimento renovável por estado e tipo de curtailment, {q}',
                         f'mapas/por_periodo/mapa_tipo_curtailment_{pa}.png', notas=nota_p)
                D.imagem(f'Classificação por subsistema, {q}', f'{pp}/classificacao_subsistemas.png', notas=nota_p)
                D.imagem(f'Vertimento turbinável das hidrelétricas por estado e tipo, {q}',
                         f'mapas/por_periodo/mapa_tipo_curtailment_hidro_{pa}.png', notas=nota_p)
                D.imagem(f'Mapa da rede: onde verte e circuitos no limite, {q}',
                         f'mapas_rede/por_periodo/mapa_rede_SIN_{pa}.png', notas=nota_p)
                D.imagem(f'Hidrelétricas que mais vertem água turbinável, {q}', f'{pp}/hidreletricas.png',
                         notas=nota_p)
                D.imagem(f'Motivo da restrição por elemento da rede, {q}',
                         f'motivo_restricao/por_periodo/motivo_restricao_SIN_{pa}.png', notas=nota_p)
                if not OCULTAR_CONEXAO_REN:
                    D.imagem(f'Restrição por capacidade de conexão, {q}',
                             f'motivo_restricao/por_periodo/motivo_conexao_SIN_{pa}.png', notas=nota_p)
                for arq_m, tit in (('mapa_tipo_curtailment', 'tipo de curtailment'), ('mapa_tecnologias', 'tecnologia')):
                    D.imagem(f'Vertimento renovável por estado e {tit}, mês a mês, {q}', f'mapas/{arq_m}_meses_{pa}.png',
                             notas=nota_p + ' Os 12 meses na mesma escala.')

    # C3. diagnósticos: hidrelétricas que mais vertem e termelétricas nas horas com excesso
    dh = ler_csv(os.path.join(res, 'diagnostico_hidro', 'diagnostico_hidro_resumo.csv')) or []
    dt = os.path.exists(os.path.join(res, 'diagnostico_termicas', 'termicas_SIN.png'))
    if dh or dt:
        D.secao('Por que hidrelétricas vertem e térmicas geram', 'Diagnóstico com as saídas do SDDP e as regras do deck')
    if dh:
        D.texto('Como ler o diagnóstico das hidrelétricas', [
            '• Vertimento turbinável (envetu) = água que passou pelo vertedouro com turbina disponível.',
            '• Turbina livre = geração abaixo de 98% da potência disponível (pothid) naquela hora.',
            '• CMO do SIN quando verte: baixo (perto do custo de corte) = sobra energia (restrição energética); alto = o sistema '
            'precisava da energia e a água foi liberada por alguma regra (restrição operativa).',
            '• Regras do deck que citam a usina: restrições de geração (resger, genctr), limites de defluência em função '
            'do volume (genctr_int), retirada de água mês a mês (riegme, ex.: hidrograma de Belo Monte) e defluência '
            'mínima (chidro).'])
        D.imagem('Hidrelétricas que mais vertem água turbinável', 'diagnostico_hidro/diagnostico_hidro_resumo.png')
        for r in dh[:3]:
            arq = 'diagnostico_hidro/por_usina/hidro_' + (re.sub(r'[^A-Za-z0-9_-]+', '_', r['usina'].strip()).strip('_')
                                                           or 'usina') + '.png'
            D.imagem(f'{r["usina"]}: {br(fnum(r["vertimento_turbinavel_GWh"]))} GWh vertidos, '
                     f'{br(fnum(r["pct_horas_vertendo_com_turbina_livre"]))}% das horas vertendo com turbina livre', arq)
    if dt:
        D.texto('Como ler o diagnóstico das termelétricas', [
            '• Mínimo obrigatório de cada térmica = o maior entre a inflexibilidade do mês (gmme04??.dat) e o GerMin '
            '(ctermi/mtermi). É geração que o SDDP não pode desligar.',
            '• Nas horas com vertimento por restrição energética no SIN, a geração térmica é separada em: dentro do mínimo obrigatório '
            '(amarelo) e acima dele (vermelho).',
            '• Geração acima do mínimo com vertimento por restrição energética precisa de outra explicação: requisito de reserva '
            '(restrição genérica "Reserva", linha roxa) ou necessidade local da rede.'])
        D.imagem('Termelétricas nas horas com vertimento por restrição energética: geração × mínimo obrigatório',
                 'diagnostico_termicas/termicas_SIN.png')
        D.imagem('Térmicas que mais geram acima do mínimo nas horas com restrição energética',
                 'diagnostico_termicas/termicas_acima_do_minimo.png')

    # D. subsistemas
    D.secao('Subsistemas', 'CMO de cada subsistema × CMO do SIN e intercâmbio entre subsistemas')
    if 'sub' in N:
        st = sum(N['sub'].values())
        tit = (f'{br(pct(st[0], st.sum()))}% do vertimento é por restrição elétrica entre subsistemas, '
               f'{br(pct(st[1], st.sum()))}% dentro do subsistema')
    else:
        tit = 'Vertimento por subsistema'
    D.imagem(tit, 'gargalo_subsistema/resumo_subsistemas.png')
    D.imagem('Vertimento por subsistema, mês a mês', 'gargalo_subsistema/mensal_subsistemas.png')
    tit = 'Ligações entre subsistemas: preço separado e circuitos no limite'
    if N.get('itc'):
        r = N['itc'][0]
        tit = (f'Ligação {r["de"]}–{r["para"]}: CMO separado em {br(fnum(r["pct_horas_cmo_separado"]), 1)}% das horas')
    D.imagem(tit, 'gargalo_subsistema/intercambios_subsistemas.png')
    ler_sub = ['Como ler', '• Barras: vertimento por tipo (vermelho = entre subsistemas, laranja = dentro do '
               'subsistema, cinza = restrição energética).', '• Azul abaixo do preto tracejado = subsistema preso.',
               '• Último painel: o circuito da ligação mais perto do limite (100% = no limite).']
    D.texto('Como ler o gráfico de cada subsistema', [
        'Todos os painéis têm a hora do dia no eixo x (1 = 00h–01h) e são médias de todos os dias e cenários do ano.',
        '1. Vertimento renovável por hora (MW médio): vermelho = entre subsistemas, laranja = dentro do subsistema, '
        'cinza = restrição energética.',
        '2. O mesmo para o vertimento turbinável das hidrelétricas.',
        '3. CMO por hora em todas as horas: subsistema (azul), SIN (preto tracejado) e subsistemas ligados (pontilhados).',
        '4 e 5. CMO só nos momentos em que houve vertimento, renovável e hidrelétrico, com peso pelo MW vertido: '
        'Σ(CMO × MW vertido) ÷ Σ MW vertido. Faixa rosa = subsistema abaixo do SIN. Uma hora pode mostrar diferença de '
        'CMO e quase nenhuma barra no painel 1: é o preço de poucos MW vertidos.',
        '6. Intercâmbio médio com cada subsistema ligado (MW; positivo = exporta).',
        '7. Carregamento do circuito mais carregado de cada ligação (% do limite físico; 100% = no limite).'])
    for k in N.get('ordem_sub', [])[:3]:
        v = N['sub'][k]
        D.imagem(f'Subsistema {k} ({N["sub_nome"].get(k, "")}): {br(v.sum())} GWh vertidos, '
                 f'{br(pct(v[0], v.sum()))}% entre subsistemas', f'gargalo_subsistema/por_subsistema/subsistema_{k}.png',
                 lateral=ler_sub)

    # E. onde está o gargalo na rede
    D.secao('Onde está a restrição elétrica na rede', 'Linhas e transformadores no limite')
    tit = 'Circuitos com mais vertimento coincidente'
    if N.get('circ') and fnum(N['circ'][0]['vertimento_gargalo_coincidente_GWh']) > 0:
        r = N['circ'][0]
        tit = f'{r["nome"]} ({r["uf_de"]}–{r["uf_para"]}) é o circuito com mais vertimento coincidente'
    D.imagem(tit, 'gargalo_linhas/circuitos_vertimento.png')
    D.imagem('Circuitos mais tempo no limite', 'gargalo_linhas/circuitos_horas_no_limite.png')
    n_s = len(N.get('circ_sobre', []))
    D.imagem((f'{n_s} circuito não monitorado passa de 100% (o SDDP não o limita)' if n_s == 1 else
              f'{n_s} circuitos não monitorados passam de 100% (o SDDP não os limita)')
             if n_s else 'Circuitos não monitorados em sobrecarga',
             'gargalo_linhas/circuitos_sobrecarga_nao_monitorados.png')
    D.imagem('Margem de escoamento das barras, por estado', 'margem_barras/margem_resumo.png')
    D.imagem('Capacidade dos circuitos de divisa de cada estado', 'graficos_tabelas/limites_estados.png')
    D.imagem('Restrição elétrica pelo CMO × circuitos no limite, por estado', 'graficos_tabelas/gargalos_por_uf.png')

    # F. estados com mais vertimento
    D.secao('Estados com mais vertimento', ', '.join(top5) if top5 else '')
    D.texto('Como ler o gráfico de cada estado', [
        'Todos os painéis têm a hora do dia no eixo x (1 = 00h–01h) e são médias de todos os dias e cenários do ano.',
        '1. Vertimento renovável por hora (MW médio): vermelho = restrição elétrica, cinza = restrição energética.',
        '2. O mesmo para o vertimento turbinável das hidrelétricas.',
        f'3. CMO por hora em todas as horas: estado (azul, {TXT_GRUPO} do estado), SIN (preto tracejado) e os 3 '
        'estados com maior capacidade de divisa (pontilhados).',
        '4 e 5. CMO só nos momentos em que houve vertimento, renovável e hidrelétrico, com peso pelo MW vertido: '
        'barras das usinas que verteram (azul) × SIN e estados de divisa. Faixa rosa = barras abaixo do SIN.',
        '6. Carregamento das 4 linhas/trafos monitorados que mais limitam o estado (% do limite físico; 100% = no '
        'limite).',
        '7. Circuitos não monitorados acima de 100% (o SDDP não limita esses circuitos), se houver.'])
    ler_est = ['Como ler', '• Barras: vermelho = restrição elétrica, cinza = restrição energética.',
               '• CMO: azul (estado ou barras das usinas) abaixo do SIN (preto tracejado) = restrição elétrica.',
               '• Linhas: 100% tracejado = limite físico do deck.']
    ler_bal = ['Como ler', '• Abaixo da linha preta: consumido no estado.', '• Contorno roxo: exportado.',
               '• Hachurado no topo: vertido (vermelho = restrição elétrica, cinza = restrição energética).']
    for i, u in enumerate(top5):
        v = N['uf']['renovavel'][u]
        D.imagem(f'{NOME_UF.get(u, u)}: {br(v.sum())} GWh de vertimento renovável, {br(pct(v[0], v.sum()))}% por '
                 'restrição elétrica', f'gargalo_linhas/por_estado/estado_{u}.png', lateral=ler_est)
        D.imagem(f'{NOME_UF.get(u, u)}: o que estava gerando quando houve corte', f'balanco_uf/balanco_{u}.png',
                 lateral=ler_bal)
        if i == 0:
            D.imagem(f'{NOME_UF.get(u, u)}: vertimento, injeção, CMO e linhas por situação da hora',
                     f'relacao_gargalo/relacao_{u}.png')

    # G. baterias
    bat_uf = ler_csv(os.path.join(res, 'baterias', 'baterias_resumo_estados.csv')) or []
    bat_sub = ler_csv(os.path.join(res, 'baterias', 'baterias_resumo_subsistemas.csv')) or []
    if bat_sin or bat_uf:
        D.secao('Baterias', 'Quanto do vertimento as baterias do deck conseguem absorver')
        if bat_sin:
            D.numeros('Baterias no SIN', [
                (f'{br(fnum(bat_sin["Pmax_MW"]))} MW', f'de baterias em {ano} ({br(fnum(bat_sin["Emax_MWh"]))} MWh de '
                                                      'capacidade de armazenamento)'),
                (f'{br(fnum(bat_sin["carga_GWh"]))} GWh', f'carregados no ano; {br(fnum(bat_sin["descarga_GWh"]))} GWh '
                                                         'devolvidos na descarga'),
                (f'{br(fnum(bat_sin["carga_nas_horas_com_vertimento_GWh"]))} GWh',
                 'carregados nas horas com vertimento: energia que seria vertida'),
                (f'{br(fnum(bat_sin["pct_absorvido_pelas_baterias"]), 1)}%',
                 f'do excedente absorvido; sobraram {br(fnum(bat_sin["vertimento_que_sobrou_GWh"]))} GWh vertidos')],
                fonte='baterias\\baterias_resumo_sin.csv')
        D.texto('Como medimos o que as baterias absorvem', TEXTO_BATERIAS)
        D.imagem('Baterias × vertimento por estado', 'baterias/baterias_reducao_estados.png', lateral=LER_BAT_RED)
        D.imagem('Baterias × vertimento por subsistema', 'baterias/baterias_reducao_subsistemas.png',
                 lateral=LER_BAT_RED)
        for lst, pasta, rot in ((bat_sub, 'por_subsistema', 'subsistema'), (bat_uf, 'por_estado', 'uf')):
            top = sorted([r for r in lst if fnum(r['carga_nas_horas_com_vertimento_GWh']) > 0],
                         key=lambda r: -fnum(r['carga_nas_horas_com_vertimento_GWh']))[:3]
            for r in top:
                k = r[rot]
                onde = f'Subsistema {k}' if rot == 'subsistema' else NOME_UF.get(k, k)
                D.imagem(f'{onde}: baterias absorveram {br(fnum(r["carga_nas_horas_com_vertimento_GWh"]))} GWh '
                         f'({br(fnum(r["pct_absorvido_pelas_baterias"]), 1)}% do excedente)',
                         f'baterias/{pasta}/bateria_{k}.png', lateral=LER_BAT)

    # fechamento
    conc = []
    if tot_ren > 0:
        conc.append(f'• Quanto: {br(tot_ren)} GWh de vertimento renovável em {ano}'
                    + (f' e {br(hid.sum())} GWh de vertimento turbinável.' if hid.sum() > 0 else '.'))
        conc.append(f'• Onde: {", ".join(top5)} concentram '
                    f'{br(pct(sum(N["uf"]["renovavel"][u].sum() for u in top5), tot_ren))}%.')
        conc.append(f'• Por quê: {br(pct(ren[1], tot_ren))}% é restrição energética (falta de demanda) e '
                    f'{br(pct(ren[0], tot_ren))}% restrição elétrica.')
    if bat_sin:
        conc.append(f'• Baterias: absorveram {br(fnum(bat_sin["carga_nas_horas_com_vertimento_GWh"]))} GWh nas horas '
                    f'com vertimento ({br(fnum(bat_sin["pct_absorvido_pelas_baterias"]), 1)}% do excedente do SIN).')
    if 'fds' in N:
        conc.append(f'• Quando: fim de semana {br(N["fds"][1])} GWh/dia × dia útil {br(N["fds"][0])} GWh/dia.')
    if N.get('circ') and fnum(N['circ'][0]['vertimento_gargalo_coincidente_GWh']) > 0:
        conc.append('• Linhas: ' + '; '.join(f'{r["nome"]} ({r["uf_de"]}–{r["uf_para"]})' for r in N['circ'][:3]) + '.')
    conc.append('(Revise e complete estas conclusões.)')
    D.texto('Conclusões', conc, notas='Frases montadas a partir dos CSVs; ajuste a redação.')
    D.texto('Limitações', [
        f'• Critério de restrição elétrica: diferença de CMO maior que {tol:g} $/MWh (opção --tolerancia).',
        '• Circuitos não monitorados não têm limite no SDDP: sobrecargas neles são restrições elétricas que a simulação '
        'não representa.',
        ('• A geração distribuída tem custo de corte no deck (11 $/MWh); aqui ela ENTRA nas contas de vertimento.'
         if INCLUIR_GD else '• A geração distribuída tem custo de corte no deck; aqui ela foi retirada das contas de vertimento.'),
        '• A soma das capacidades dos circuitos de divisa não é a capacidade real de transferência.',
        '• Valores são médias dos cenários; os gráficos de caixa mostram a variação entre cenários.'])
    D.texto('Próximos passos', [
        '• Sensibilidades no deck: custo de corte da GD; monitorar os circuitos em sobrecarga.',
        '• Reforços nas ligações e circuitos que mais vezes ficam no limite.',
        '• Comparar com outros anos do horizonte.'])

    # anexo
    D.secao('Anexo', 'Gráficos por estado e por subsistema')
    for u in ordem[5:]:
        if N['uf']['renovavel'][u].sum() >= 10:
            v = N['uf']['renovavel'][u]
            D.imagem(f'{NOME_UF.get(u, u)}: {br(v.sum())} GWh, {br(pct(v[0], v.sum()))}% por restrição elétrica',
                     f'gargalo_linhas/por_estado/estado_{u}.png', lateral=ler_est)
    for k in N.get('ordem_sub', [])[3:]:
        v = N['sub'][k]
        if v.sum() >= 1:
            D.imagem(f'Subsistema {k} ({N["sub_nome"].get(k, "")}): {br(v.sum())} GWh vertidos',
                     f'gargalo_subsistema/por_subsistema/subsistema_{k}.png', lateral=ler_sub)

    for lst, pasta, rot in ((bat_sub, 'por_subsistema', 'subsistema'), (bat_uf, 'por_estado', 'uf')):
        top = sorted([r for r in lst if fnum(r['carga_GWh']) > 0],
                     key=lambda r: -fnum(r['carga_nas_horas_com_vertimento_GWh']))[3:]
        for r in top:
            k = r[rot]
            onde = f'Subsistema {k}' if rot == 'subsistema' else NOME_UF.get(k, k)
            D.imagem(f'{onde}: baterias', f'baterias/{pasta}/bateria_{k}.png', lateral=LER_BAT)

    arq = os.path.join(saida, f'apresentacao_vertimento_{ano}.pptx')
    try:
        from _base import trocar_textos_pptx
        trocar_textos_pptx(D.prs)                   # v16_3_5: "renovável" -> "eólica e solar"
        D.prs.save(arq)
    except PermissionError:
        sys.exit(f'ERRO: não consegui gravar {arq}. Ele está aberto no PowerPoint? Feche e rode de novo.')
    print(f'{D.n} slides.')
    if D.faltando:
        print(f'  AVISO: {len(D.faltando)} gráficos não encontrados (slides pulados): ' + ', '.join(D.faltando[:12]) +
              (' ...' if len(D.faltando) > 12 else ''))
    print(f'Fim. Apresentação: {arq}')


if __name__ == '__main__':
    main()
