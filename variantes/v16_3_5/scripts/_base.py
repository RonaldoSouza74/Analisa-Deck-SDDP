"""Pasta onde ficam as tabelas (.csv) e o mapa_uf.json.

Rodando normalmente (.py/.pyc): a pasta deste script.
Rodando como executável (PyInstaller ou Nuitka): a pasta do .exe.
"""
import os
import sys


def _empacotado():
    """True quando rodando como executável compilado (PyInstaller ou Nuitka)."""
    if getattr(sys, 'frozen', False):           # PyInstaller (e Nuitka recente)
        return True
    if '__compiled__' in globals():             # Nuitka
        return True
    exe = os.path.basename(sys.executable or '').lower()
    return 'python' not in exe                   # executável próprio (ex.: analisa.exe)


def pasta_base():
    if _empacotado():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


# ----------------------------------------------------------------------------
# Geração distribuída (MMGD = GD solar, OMGD = outras GD)
# ----------------------------------------------------------------------------
# INCLUIR_GD = True: a GD entra em TODAS as contas, inclusive no vertimento renovável (vergnd), na
# classificação gargalo x excesso, nos balanços, nos gráficos por tecnologia e nas apresentações.
# INCLUIR_GD = False: o vertimento da GD fica de fora (como até a v16); a geração dela sempre conta.
INCLUIR_GD = False                  # v16_3_5: só eólica e solar no vertimento (a GD fica fora; ver TECS_VERTIMENTO)
TECS_GD = ('GD Solar', 'Outras GD')
TXT_GD = 'com GD' if INCLUIR_GD else 'sem GD'
TXT_GD_LONGO = ('com a geração distribuída (MMGD/OMGD)' if INCLUIR_GD
                else 'sem a geração distribuída (MMGD/OMGD)')


def eh_gd(nome, tecnologia=''):
    """True para usina de geração distribuída (pela tecnologia da tabela ou pelo prefixo MMGD/OMGD do nome)."""
    return tecnologia in TECS_GD or str(nome).strip().upper().startswith(('MMGD', 'OMGD'))


# ----------------------------------------------------------------------------
# v16_3_5 / v16_3_6: fontes renováveis do estudo e regra do circuito no limite
# ----------------------------------------------------------------------------
VERSAO = 'v16_3_5'
# Tecnologias renováveis cujo VERTIMENTO entra nas contas, gráficos, mapas e apresentações (a geração de todas continua
# nos balanços). v16_3_5: só eólica e solar. v16_3_6: None = todas (eólica, solar, PCH, biomassa, GD solar, outras GD).
TECS_VERTIMENTO = ('Eolica', 'Solar')
TXT_REN = 'eólica e solar'                       # como os títulos chamam o vertimento renovável ('renovável' na v16_3_6)
TXT_REN_CAP = 'Eólica e solar'
# Regra do circuito no limite (teste PTDF). Corte renovável que a regra de preço classificaria como restrição operativa
# (o CMO da barra não caiu e o do SIN está acima de 20 $/MWh): procura um circuito monitorado no limite (>= 99% do
# limite) até ANEIS_PTDF barras da usina, que a usina carregue no sentido do limite: de cada MW a mais injetado na barra
# dela (e retirado na referência do SIN da hora), pelo menos PTDF_MIN passa por ele no sentido do fluxo. Achou ->
# restrição elétrica por conexão (circuito de conexão) ou por rede (os outros), e o corte vai para esse circuito.
# Não achou -> o corte fica FORA DA CLASSIFICAÇÃO: sai dos mapas, gráficos e apresentações (vai para
# classificacao_vertimento\fora_da_classificacao.csv). Vale só para as renováveis; as hidrelétricas não mudam.
if TECS_VERTIMENTO is not None:                  # v16_3_5: os textos dizem o que ficou fora
    TXT_GD_LONGO = '(sem PCH, biomassa e geração distribuída)'
    TXT_GD = 'só eólica e solar'
REGRA_LIMITE_PTDF = True
PTDF_MIN = 0.10
ANEIS_PTDF = 4
FRAC_LIMITE_PTDF = 0.99
TECS_REGRA_PTDF = None                           # None = todas as tecnologias renováveis que entram no vertimento
# Restrição elétrica por rede SEM circuito no limite (o preço separa num ramo sem limite no deck, ou por perdas): nas
# renováveis fica só a do complexo solar RALTO (PB), a separação nos pontos internos ALTT do trafo de 3 enrolamentos. As
# outras (pequenas) passam pelo mesmo teste do circuito no limite; sem circuito, saem da classificação.
MANTER_SEM_CIRCUITO = ('ALTT',)
# v16_3_5: a restrição elétrica por CONEXÃO das renováveis continua nas contas e em todas as planilhas (.csv), mas não
# aparece nas figuras, mapas e apresentações; o total mostrado nelas é sem a conexão. As hidrelétricas não mudam.
# As etapas 1 a 13 não separam o vertimento por tipo: o total delas continua com tudo.
OCULTAR_CONEXAO_REN = TECS_VERTIMENTO is not None
OCULTA_REN = ('gargalo_conexao', 'conexao', 'cx') if OCULTAR_CONEXAO_REN else ()


def _num_(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def ocultar_conexao(rows, chave_fonte='fonte'):
    """Cópia das linhas de um CSV de classificação para DESENHAR: nas renováveis (fonte 'ren'/'renovavel'), a coluna da
    conexão vira 0 e o total fica sem ela (os % são recalculados). Sem OCULTAR_CONEXAO_REN devolve as linhas como estão."""
    if not OCULTAR_CONEXAO_REN or not rows:
        return rows
    out = []
    for r in rows:
        r = dict(r)
        if str(r.get(chave_fonte, '')).lower().startswith('ren'):
            for k in list(r):
                if k.startswith('gargalo_conexao'):
                    suf = k[len('gargalo_conexao'):]
                    v = _num_(r[k])
                    if 'total' + suf in r:
                        r['total' + suf] = _num_(r['total' + suf]) - v
                    r[k] = 0.0
            for k in list(r):
                if k.startswith('pct_') and k != 'pct_gargalo_conexao':
                    base = k[4:]
                    for suf in ('_GWh', '_MW_medio'):
                        if base + suf in r and 'total' + suf in r:
                            t = _num_(r['total' + suf])
                            r[k] = 100.0 * _num_(r[base + suf]) / t if t > 0 else 0.0
                            break
            if 'pct_gargalo_conexao' in r:
                r['pct_gargalo_conexao'] = 0.0
        out.append(r)
    return out


def fora_do_vertimento(nome, tecnologia=''):
    """True se o vertimento desta usina deve ficar fora das contas: tecnologia fora de TECS_VERTIMENTO (v16_3_5: só eólica
    e solar entram) ou GD com INCLUIR_GD = False."""
    if TECS_VERTIMENTO is not None:
        tec = tecnologia or ('GD Solar' if str(nome).strip().upper().startswith('MMGD') else
                             'Outras GD' if str(nome).strip().upper().startswith('OMGD') else '')
        if tec not in TECS_VERTIMENTO:
            return True
    return (not INCLUIR_GD) and eh_gd(nome, tecnologia)


# ----------------------------------------------------------------------------
# v16_3_5: figuras editáveis. Toda figura gravada em .png é gravada também em .svg, com os textos como texto (não como
# desenho). No PowerPoint: Inserir > Imagens > o .svg; depois botão direito > Converter em Forma: textos, cores, barras e
# contornos dos mapas ficam editáveis. No Word e no Inkscape também. FIGURAS_SVG = False volta a só .png.
# ----------------------------------------------------------------------------
FIGURAS_SVG = True

# v16_3_5: com só eólica e solar no vertimento, os textos das figuras e das apresentações trocam "renovável" por
# "eólica e solar" na hora de gravar (trocar_texto). Textos que listam PCH/biomassa (fonte atrás de um circuito) ficam.
TROCAS_TEXTO = [] if TECS_VERTIMENTO is None else [
    ('Vertimento renovável', 'Vertimento eólico e solar'), ('vertimento renovável', 'vertimento eólico e solar'),
    ('Geração renovável', 'Geração eólica e solar'), ('geração renovável', 'geração eólica e solar'),
    ('energia renovável', 'energia eólica e solar'), ('excedente renovável', 'excedente eólico e solar'),
    ('usinas renováveis', 'usinas eólicas e solares'), ('GWh renováveis', 'GWh eólica e solar'),
    ('Renováveis', 'Eólica e solar'), ('renováveis', 'eólicas e solares'),
    ('Renovável', 'Eólica e solar'), ('renovável', 'eólica e solar')]


def trocar_texto(s):
    if not TROCAS_TEXTO or not isinstance(s, str) or 'enov' not in s or 'renováveis:' in s:
        return s
    for a, b in TROCAS_TEXTO:
        s = s.replace(a, b)
    return s


def _trocar_textos_figura(fig):
    if not TROCAS_TEXTO:
        return
    try:
        from matplotlib.text import Text
        for t in fig.findobj(Text):
            s = t.get_text()
            n = trocar_texto(s)
            if n != s:
                t.set_text(n)
    except Exception:
        pass


def trocar_textos_pptx(prs):
    """Aplica trocar_texto em todos os textos de uma apresentação python-pptx (antes de gravar)."""
    if not TROCAS_TEXTO:
        return
    for sl in prs.slides:
        for sh in sl.shapes:
            frames = []
            if getattr(sh, 'has_text_frame', False) and sh.has_text_frame:
                frames.append(sh.text_frame)
            if getattr(sh, 'has_table', False) and sh.has_table:
                frames += [c.text_frame for r in sh.table.rows for c in r.cells]
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        n = trocar_texto(r.text)
                        if n != r.text:
                            r.text = n
        if sl.has_notes_slide:
            for p in sl.notes_slide.notes_text_frame.paragraphs:
                for r in p.runs:
                    n = trocar_texto(r.text)
                    if n != r.text:
                        r.text = n


def _ativar_svg():
    try:
        import matplotlib
        import matplotlib.figure as mfig
    except ImportError:
        return
    if getattr(mfig.Figure.savefig, '_com_svg', False):
        return
    matplotlib.rcParams['svg.fonttype'] = 'none'          # texto continua texto no .svg
    original = mfig.Figure.savefig

    def savefig(self, fname, *args, **kw):
        _trocar_textos_figura(self)
        r = original(self, fname, *args, **kw)
        if FIGURAS_SVG and isinstance(fname, (str, os.PathLike)) and str(fname).lower().endswith('.png'):
            kw2 = {k: v for k, v in kw.items() if k not in ('dpi', 'format', 'pil_kwargs', 'metadata')}
            try:
                original(self, os.path.splitext(str(fname))[0] + '.svg', *args, format='svg', **kw2)
            except Exception as e:                       # o .png já foi gravado; o .svg é extra
                print(f'  AVISO: não gravei o .svg de {os.path.basename(str(fname))} ({e})')
        return r
    savefig._com_svg = True
    mfig.Figure.savefig = savefig


_ativar_svg()                                    # grava .svg (FIGURAS_SVG) e troca os textos (TROCAS_TEXTO)
TXT_GD_METODO = ('• A geração distribuída (MMGD/OMGD) ENTRA no vertimento e em todas as contas (no deck ela tem custo '
                 'de corte 11 $/MWh, contra 10 das centralizadas).' if INCLUIR_GD else
                 '• A geração distribuída (MMGD/OMGD) fica fora do vertimento: na operação real ela não é cortada '
                 '(no deck tem custo de corte 11 $/MWh, contra 10 das centralizadas).')
TXT_GD_METODO_CURTO = ('• A geração distribuída (MMGD/OMGD) entra no vertimento, como as outras renováveis.' if INCLUIR_GD
                       else '• A geração distribuída (MMGD/OMGD) fica fora: na operação real ela não é cortada.')
if TECS_VERTIMENTO is not None:                  # v16_3_5
    TXT_GD_METODO = ('• Só o vertimento de eólica e solar entra nas contas; o de PCH, biomassa e geração distribuída '
                     '(MMGD/OMGD) fica fora. A geração de todas continua nos balanços.')
    TXT_GD_METODO_CURTO = '• Só eólica e solar no vertimento (PCH, biomassa e geração distribuída ficam fora).'


# ----------------------------------------------------------------------------
# v16_3_3: a partir de que diferença entre o CMO do SIN e o da barra da usina há GARGALO ($/MWh). Até a v16_3_2 era 1.
# Subiu para 3 porque diferenças de 1 a 3 $/MWh são do tamanho das perdas na rede (ex.: Jupiá vertendo 1.300 MW com a barra
# 1,2 $/MWh abaixo de um SIN a 915). Vale para as etapas 6, 9, 14, 20, 23 e o raio-x. A diferença de 1 $/MWh para dizer que
# duas barras têm o "mesmo preço" (qual circuito separa preços e prende a usina) não mudou.
# ----------------------------------------------------------------------------
# O rodar_tudo.bat pergunta (1 ou 3), grava a escolha em resultados_uf_v16_3_5 e a passa às etapas pela variável de ambiente.
TOL_PADRAO = 3.0

# ----------------------------------------------------------------------------
# v16_3_4: regra da classificação DUPLA. Depois da conexão (que vem sempre antes), mede-se o efeito no CMO da barra
# da usina da soma de circuitos no limite (custo marginal x fração da energia da usina que passa por ela) e da linha ou
# trafo no limite (diferença de CMO entre as pontas). Cada um conta se for >= a tolerância (TOL_GARGALO, 3 $/MWh):
#   só a soma -> restrição elétrica por soma de circuitos; só a linha/trafo -> por rede;
#   os dois -> restrição elétrica DUPLA (soma + rede); nenhum -> por rede, sem circuito no limite.
# Sai a regra da v16_3_3 em que a soma precisava responder por pelo menos metade da queda do CMO.
# REGRA_DUPLA = False volta à regra da v16_3_3. Resultados em <caso>\resultados_uf_v16_3_5.
# ----------------------------------------------------------------------------
REGRA_DUPLA = True
# rodapé das etapas que só têm duas causas (6, 9 e 10)
TXT_DUAS_CAUSAS = 'Restrição energética, aqui, inclui a restrição operativa (separada na etapa 14).'
VAR_TOL = 'AGREGACAO_UF_TOLERANCIA'
TOL_GARGALO = float(os.environ.get(VAR_TOL) or TOL_PADRAO)
ARQ_TOL = 'tolerancia_gargalo.txt'


def tol_gravada(pasta, arquivo=ARQ_TOL):
    """Tolerância gravada numa pasta de resultados (None se não houver)."""
    try:
        with open(os.path.join(pasta, arquivo), encoding='utf-8') as f:
            return float(f.read().split()[0].replace(',', '.'))
    except (OSError, ValueError, IndexError):
        return None


def gravar_tol(pasta, tol):
    os.makedirs(pasta, exist_ok=True)
    with open(os.path.join(pasta, ARQ_TOL), 'w', encoding='utf-8') as f:
        f.write(f'{tol:g}\n')


def tol_dos_resultados(pasta_res):
    """Tolerância com que resultados_uf_v16_3_5 foi feito: a gravada; sem ela, resultados até a v16_3_2, que usavam a da etapa 14."""
    t = tol_gravada(pasta_res)
    if t is None:
        try:
            with open(os.path.join(pasta_res, 'classificacao_vertimento', 'classificacao_parametros.txt'),
                      encoding='utf-8') as f:
                t = float(dict(x.split()[:2] for x in f if len(x.split()) >= 2)['tolerancia'])
        except (OSError, ValueError, KeyError):
            t = TOL_GARGALO
    return t


# ----------------------------------------------------------------------------
# v16_3_1: horas escolhidas para os resultados por hora (perguntadas no rodar_tudo.bat)
# ----------------------------------------------------------------------------
HORAS_PADRAO = '13 19'
ARQ_HORAS = 'horas_analise.txt'          # gravado em resultados_uf_v16_3_5 pelo rodar_tudo; as etapas leem dele
MAX_PERIODOS = 4


def ler_periodos(texto):
    """Texto -> lista de períodos dict(rot, horas, idx, desc, arq).
    Horas de 1 a 24, como nos gráficos (hora 19 = das 18h às 19h). Separe por espaço, vírgula ou ponto e
    vírgula; faixa com hífen: '19' = só a hora 19; '18-22' = horas 18 a 22 (das 17h às 22h); '13 18-22' =
    os dois períodos; '22-2' passa da meia-noite (horas 22, 23, 24, 1 e 2). Até 4 períodos."""
    import re
    out, erros = [], []
    for tok in re.split(r'[\s,;]+', (texto or '').strip().lower().replace('h', '')):
        if not tok:
            continue
        m = re.fullmatch(r'(\d{1,2})(?:-(\d{1,2}))?', tok)
        if not m or not 1 <= int(m.group(1)) <= 24 or (m.group(2) and not 1 <= int(m.group(2)) <= 24):
            erros.append(tok)
            continue
        a = int(m.group(1))
        b = int(m.group(2)) if m.group(2) else a
        horas = list(range(a, b + 1)) if a <= b else list(range(a, 25)) + list(range(1, b + 1))
        rot = f'{a}h' if a == b else f'{a}-{b}h'
        desc = (f'hora {a} (das {a - 1}h às {a}h)' if a == b else
                f'horas {a} a {b} (das {a - 1}h às {b}h)')
        if rot not in [p['rot'] for p in out]:
            out.append(dict(rot=rot, horas=horas, idx=[h - 1 for h in horas], desc=desc, arq=rot.replace('-', 'a')))
    if erros:
        print(f'  AVISO: horas não entendidas e ignoradas: {" ".join(erros)} (use, por exemplo: 19  ou  18-22  ou  13 18-22)')
    if len(out) > MAX_PERIODOS:
        print(f'  AVISO: só os {MAX_PERIODOS} primeiros períodos de horas serão usados')
        out = out[:MAX_PERIODOS]
    return out


def periodos_do_caso(pasta_res, texto=None):
    """Períodos escolhidos: o texto dado; senão o gravado em <resultados_uf_v16_3_5>\\horas_analise.txt pelo rodar_tudo;
    senão o padrão (13 e 19)."""
    if texto is None:
        arq = os.path.join(pasta_res, ARQ_HORAS)
        if os.path.exists(arq):
            with open(arq, encoding='utf-8') as f:
                texto = f.readline().strip()
    p = ler_periodos(texto if texto else HORAS_PADRAO)
    return p or ler_periodos(HORAS_PADRAO)


def gravar_periodos(pasta_res, texto):
    os.makedirs(pasta_res, exist_ok=True)
    with open(os.path.join(pasta_res, ARQ_HORAS), 'w', encoding='utf-8') as f:
        f.write((texto or HORAS_PADRAO).strip() + '\n')
