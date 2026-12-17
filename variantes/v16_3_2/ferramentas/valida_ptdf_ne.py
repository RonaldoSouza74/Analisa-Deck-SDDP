"""Validação: o CMO das barras do SDDP (cmgbus) é reproduzido pelas restrições ativas da rede (fluxo DC)?

Condição de otimalidade do despacho DC (em relação aos ângulos):  B·π = A·Y·m
  π = CMO das barras; B = A·Y·Aᵀ (rede do deck, reatâncias); m_k = "custo marginal" do circuito k =
  μ_k (circuito no seu limite) + Σ_s ν_s·coef_{s,k} (soma s no limite; ν_s = cmgsuc).
Logo π = λ (constante por parte conexa) + B⁺·A·Y·m.

Teste por hora:
  (0) só λ                              -> quanto do CMO é só o preço do sistema
  (1) λ + somas com ν = cmgsuc (fixo)   -> efeito das somas como o SDDP gravou
  (2) λ + ν livre + μ dos circuitos monitorados no limite (≥99%), ajustados por mínimos quadrados
      -> erro que sobra (perdas, rede diferente da do deck...) e ν ajustado comparado ao cmgsuc.
Não altera nada no caso nem no pacote.
"""
import collections
import csv
import os
import sys
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spl

PK = r"C:\Estudo Curtailment\agregacao_uf_v16_3_1_sem_isoladas\agregacao_uf"
CASO = r"C:\Estudo Curtailment\PDE_2036_Ano_2036"
sys.path.insert(0, PK)
from gargalo_cmo import abrir, bloco          # noqa: E402
from gargalo_linhas import circuitos_do_ano    # noqa: E402

OUT = os.path.dirname(os.path.abspath(__file__))
ANO = 2036
FRAC = 0.99


def ler_dat(arq):
    for ln in open(os.path.join(CASO, arq), encoding="latin-1"):
        if not ln.startswith(("$", "!")) and ln.strip():
            yield ln.rstrip("\n").split(",")


# --- rede: circuitos em operação em 2036, com reatância -----------------------------------------
circ = circuitos_do_ano(CASO, ANO)
X = {}
for r in ler_dat("dcirc.dat"):
    X[("linha", int(r[0]))] = float(r[9])
for r in ler_dat("dtrans.dat"):
    X[("trafo", int(r[0]))] = float(r[13])
ed = []   # (tipo, nome, codigo, de, para, x, limite, mon)
for (tipo, nome), c in circ.items():
    if not c.get("opera") or "de" not in c:
        continue
    x = X.get((tipo, c["codigo"]), np.nan)
    if not np.isfinite(x):
        continue
    if abs(x) < 1e-4:
        x = 1e-4
    ed.append((tipo, nome, c["codigo"], c["de"], c["para"], x, c.get("limite", np.nan), c.get("mon", 0)))
nos = sorted({e[3] for e in ed} | {e[4] for e in ed})
ino = {b: i for i, b in enumerate(nos)}
nN, nE = len(nos), len(ed)
A = sp.csr_matrix((np.r_[np.ones(nE), -np.ones(nE)],
                   (np.r_[[ino[e[3]] for e in ed], [ino[e[4]] for e in ed]], np.r_[np.arange(nE), np.arange(nE)])),
                  shape=(nN, nE))
Y = sp.diags(np.array([100.0 / e[5] for e in ed]))
B = (A @ Y @ A.T).tocsc()
# partes conexas (sem elos CC) e aterramento de um nó em cada parte
ncomp, lab = sp.csgraph.connected_components(abs(A @ A.T) > 0, directed=False)
terra = [np.nonzero(lab == k)[0][0] for k in range(ncomp)]
livre = np.setdiff1d(np.arange(nN), terra)
lu = spl.splu(B[livre][:, livre].tocsc())
print(f"rede 2036: {nN} barras, {nE} circuitos em operação, {ncomp} partes conexas (sem os elos CC)")


def resolve(rhs):
    """x com B·x = rhs (nós de terra = 0)."""
    x = np.zeros(nN)
    x[livre] = lu.solve(rhs[livre])
    return x


# --- somas: membros (circuito, coeficiente) -------------------------------------------------------
idx_ed = {(e[0], e[2]): k for k, e in enumerate(ed)}
comp = list(csv.DictReader(open(os.path.join(CASO, r"resultados_uf\somas_circuitos\composicao_somas.csv"),
                                encoding="utf-8-sig")))
memb = collections.defaultdict(list)
for r in comp:
    t = "linha" if "linha" in r["tipo"] else "trafo" if "trafo" in r["tipo"] or "transf" in r["tipo"] else None
    k = idx_ed.get((t, int(r["elemento_codigo"]))) if t and r["elemento_codigo"] else None
    if k is not None:
        memb[r["soma"]].append((k, float(r["coeficiente"])))

# --- saídas do SDDP ---------------------------------------------------------------------------------
cmg, suc = abrir(CASO, "cmgbus"), abrir(CASO, "cmgsuc")
fl = {"linha": abrir(CASO, "acline_flow"), "trafo": abrir(CASO, "transformer_flow")}
nomes_bus = {}
for b in csv.DictReader(open(os.path.join(PK, "barras_uf.csv"), encoding="utf-8-sig")):
    if b["rede"] == "CA":
        nomes_bus[int(b["codigo"])] = b["nome"]
col_cmg = {n.strip(): i for i, n in enumerate(cmg["nomes"])}
col_no = np.array([col_cmg.get(nomes_bus.get(b, ""), -1) for b in nos])
tem = col_no >= 0
print(f"barras da rede com CMO no cmgbus: {tem.sum()} de {nN}")
col_fl = {}
for t, h in fl.items():
    pos = {n.strip(): i for i, n in enumerate(h["nomes"])}
    col_fl[t] = np.array([pos.get(e[1], -1) if e[0] == t else -1 for e in ed])
lim = np.array([e[6] for e in ed], float)
mon = np.array([e[7] == 1 for e in ed]) & np.isfinite(lim) & (lim > 0) & (lim < 99999)
Yd = Y.diagonal()

# colunas "efeito no CMO" de cada soma (fixas no ano) -----------------------------------------------
col_soma = {}
for s, mm in memb.items():
    g = np.zeros(nE)
    for k, c in mm:
        g[k] += c
    col_soma[s] = resolve(A @ (Yd * g))
nomes_suc = [n.strip() for n in suc["nomes"]]
ALVO = ["TIANG2-CE500", "SAGOST-RN500", "S.SERI-PB500", "CNOVO2-PI500", "SLUZI-UFV034", "JAIBA--MG500"]
i_alvo = {}
for nm in ALVO:
    for b, n in nomes_bus.items():
        if n == nm and b in ino:
            i_alvo[nm] = ino[b]


def ajusta(pi, cols, msk):
    """mínimos quadrados: pi ≈ Σ λ_comp + Σ coef·col  (só barras com CMO)."""
    M = [np.eye(ncomp)[lab] for _ in [0]][0]
    M = np.column_stack([M] + cols) if cols else M
    sol, *_ = np.linalg.lstsq(M[msk], pi[msk], rcond=None)
    return M @ sol, sol[ncomp:]


linhas = []
i_t = col_cmg["TIANG2-CE500"]
NE_S = [nomes_suc.index(x) for x in ("EXPNE", "NE->SE", "NE->IMP", "NNSE->SE")]
casos = []
for e in (6, 7, 8, 9, 10):
    for c in range(0, 20):
        P, S = bloco(cmg, e, c), bloco(suc, e, c)
        med = np.median(P, axis=1)
        h_ok = np.nonzero((P[:, i_t] < med - 50) & (np.abs(S[:, NE_S]) > 1e-9).any(axis=1))[0]
        if len(h_ok):
            casos.append((e, c, int(h_ok[len(h_ok) // 2]) + 1))
    if len(casos) >= 8:
        break
casos = casos[:8]
print("horas com CE barato e soma do NE no limite:", casos)
for e, c, hh in casos:
    P, S = bloco(cmg, e, c), bloco(suc, e, c) * 1000.0
    F = {t: np.abs(bloco(h, e, c)) for t, h in fl.items()}
    for hh in [hh]:
        hi = hh - 1
        pi = np.where(tem, P[hi, np.clip(col_no, 0, None)], np.nan)
        msk = np.isfinite(pi)
        # circuitos monitorados no limite nessa hora
        fk = np.full(nE, np.nan)
        for t in fl:
            j = col_fl[t] >= 0
            fk[j] = F[t][hi, col_fl[t][j]]
        nolim = mon & (fk >= FRAC * lim)
        ativos = [s for s in col_soma if s in nomes_suc and abs(S[hi, nomes_suc.index(s)]) > 1e-6]
        # (0) só λ
        p0, _ = ajusta(pi, [], msk)
        # (1) somas com ν = cmgsuc (testa os dois sinais)
        best1 = None
        for sg in (1, -1):
            fixo = sum(sg * S[hi, nomes_suc.index(s)] * col_soma[s] for s in ativos) if ativos else np.zeros(nN)
            p1, _ = ajusta(pi - fixo, [], msk)
            r1 = np.sqrt(np.nanmean((pi - fixo - p1)[msk] ** 2))
            if best1 is None or r1 < best1[0]:
                best1 = (r1, sg)
        # (2) ν livre + μ dos circuitos no limite
        cols = [col_soma[s] for s in ativos]
        kk = np.nonzero(nolim)[0]
        cols += [resolve(A @ (Yd * np.eye(1, nE, k).ravel())) for k in kk]
        p2, coef = ajusta(pi, cols, msk)
        res2 = (pi - p2)
        nu = coef[:len(ativos)]
        r0 = np.sqrt(np.nanmean((pi - p0)[msk] ** 2))
        r2 = np.sqrt(np.nanmean(res2[msk] ** 2))
        p99 = np.nanpercentile(np.abs(res2[msk]), 99)
        lin = (f"est {e:2d} cen {c} hora {hh:2d}: CMO mediana {np.nanmedian(pi):7.1f}; dispersão (só λ) {r0:7.2f} | "
               f"somas c/ cmgsuc (sinal {best1[1]:+d}) {best1[0]:7.2f} | ajuste completo {r2:6.2f} (p99 {p99:6.2f}) "
               f"$/MWh; {len(ativos)} somas e {len(kk)} circuitos no limite")
        linhas.append(lin)
        for s, v in zip(ativos, nu):
            linhas.append(f"      soma {s:10s}: ν ajustado {v:9.2f}  x  cmgsuc {S[hi, nomes_suc.index(s)]:9.2f} $/MWh")
        ref_i = i_alvo["JAIBA--MG500"]
        for s, v in zip(ativos, nu):
            linhas.append(f"      efeito da soma {s} no CMO (relativo a JAIBA-MG500, com ν ajustado): " + "; ".join(
                f"{n} {v * (col_soma[s][i] - col_soma[s][ref_i]):+.1f}" for n, i in i_alvo.items() if n != "JAIBA--MG500"))
        linhas.append("      resíduo nas barras: " + "; ".join(
            f"{n} {res2[i]:+.2f} (CMO {pi[i]:.1f})" for n, i in i_alvo.items() if np.isfinite(pi[i])))
        print(linhas[-2 - len(ativos)] if False else lin, flush=True)
open(os.path.join(OUT, "valida_ptdf_ne.txt"), "w", encoding="utf-8").write("\n".join(linhas))
print("\n".join(linhas))
