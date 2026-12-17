"""Diagnóstico do 'gargalo sem elemento identificado' (etapa 20), sem gravar nada em resultados_uf.

Roda a própria lógica do motivo_restricao.py (código lido do arquivo e com um gancho inserido antes da
atribuição) e, para cada MWh que cai em 'sem elemento', registra em qual teste ele falhou.
Uso: python diag_sem_elemento.py <n_cenarios>
"""
import collections
import os
import sys
import numpy as np

PASTA = r"C:\Estudo Curtailment\agregacao_uf_v16_3_1_sem_isoladas\agregacao_uf"
CASO = r"C:\Estudo Curtailment\PDE_2036_Ano_2036"
N_CEN = int(sys.argv[1]) if len(sys.argv) > 1 else 20
RALTO = {"SLUZI-UFV034", "ALT12BUFV034", "ALTB31UFV034", "ALTB11UFV034", "ALT12AUFV034"}
OUT = os.path.dirname(os.path.abspath(__file__))
ALVO = {"CNOVO2-PI500", "VSROQU-PI500", "FUTURA-BA500", "CPOFR2-BA500"}
SOM = collections.defaultdict(float)   # situação das somas -> MWh
GAPB = collections.defaultdict(list)
PLB = collections.defaultdict(float)   # (barra, hora) -> MWh
sys.path.insert(0, PASTA)
os.chdir(PASTA)

src = open(os.path.join(PASTA, "motivo_restricao.py"), encoding="utf-8").read()
src = src.replace("        for c in range(n_cen):\n", "        for c in range(min(n_cen, N_CEN)):\n", 1)
gancho = "                somar(x, q, idx_elem=best_e)\n"
assert src.count(gancho) == 1
src = src.replace(gancho, "                DIAG(locals())\n" + gancho, 1)
fim = "    # razões elétricas a partir da atribuição\n"
assert src.count(fim) == 1
src = src.replace(fim, "    RESULTADO(locals())\n    return\n" + fim, 1)
src = src.replace("if __name__ == '__main__':", "if False:")

CAT = collections.defaultdict(float)                   # categoria -> MWh
BAR = collections.defaultdict(lambda: collections.defaultdict(float))  # barra -> categoria -> MWh
GAP = collections.defaultdict(list)                    # categoria -> [(gap $/MWh, MWh)]
PERTO = collections.defaultdict(lambda: collections.defaultdict(float))  # cat -> elemento mais próximo -> MWh
DPRECO = collections.defaultdict(list)                 # (cat B) diferença entre a usina e a ponta barata mais próxima
HORA = collections.defaultdict(lambda: np.zeros(24))
MES = collections.defaultdict(lambda: np.zeros(12))
INFO = {}


def DIAG(L):
    q, x, best_e, i_sem = L["q"], L["x"], L["best_e"], L["i_sem"]
    sem = best_e == i_sem
    if not sem.any():
        return
    hh, Pp, ref, T, a = L["hh"], L["Pp"], L["ref"], L["T"], L["a"]
    nb_us, us = L["nb_us"], L["us"]
    a0, a1 = L["ini"][hh], L["ini"][hh + 1]
    tol = L["tol"]
    m = L["m"]
    if "elems" not in INFO:
        INFO["elems"] = L["elems"]
    for k in np.nonzero(sem)[0]:
        u = q[k]
        barra = nb_us[u]
        if barra in RALTO:
            continue
        mwh = float(x[k])
        if barra in ALVO:
            SC, uf = L["SC"], us[u][2]
            iuf = L["iu"].get(uf, -1)
            gapb = float(ref[hh] - Pp[hh, u])
            GAPB[barra].append((gapb, mwh))
            PLB[(barra, hh % 24, m)] += mwh
            if SC is None or not (L["nsup"][hh].any() or L["ninf"][hh].any()):
                sit = "nenhuma soma no limite"
            else:
                desc = []
                for j in np.nonzero(L["nsup"][hh] | L["ninf"][hh])[0]:
                    sup = bool(L["nsup"][hh, j])
                    lado = SC["OU"][j] if sup else SC["DU"][j]
                    desc.append(f"{SC['somas'][j]['nome']}({'sup' if sup else 'inf'}, {uf} {'preso' if lado[iuf] > 0 else 'livre'})")
                sit = "; ".join(sorted(desc))
            SOM[(barra, sit)] += mwh
        gap = float(ref[hh] - Pp[hh, u])
        if a1 <= a0:
            cat = "A: nenhum circuito monitorado no limite separando preços nessa hora"
            perto = "-"
        else:
            pl, sl, cx = L["PL_"][a0:a1], L["SL_"][a0:a1], L["CX_"][a0:a1]
            ee = L["E_"][a0:a1]
            dp = np.abs(Pp[hh, u] - pl)
            j = int(dp.argmin())
            perto = INFO["elems"][ee[j]]["rotulo"]
            p_ok = dp <= tol
            s_ok = p_ok & ((L["s_us"][u] == sl) | cx)
            if not p_ok.any():
                cat = "B: há circuitos no limite, mas nenhuma ponta barata com o preço da usina (±1 $/MWh)"
                DPRECO[barra].append((float(dp[j]), mwh))
            elif not s_ok.any():
                cat = "C: preço casa, mas a ponta barata é de outro subsistema"
            else:
                pn = L["pn_us"][u]
                cs = T.casa(np.array([[pn]]), L["LN_"][a0:a1][None, :], L["BV_"][a0:a1][None, :],
                            L["FS_"][a0:a1][None, :], cx[None, :])[0] & s_ok
                if not cs.any():
                    cat = "D: preço e subsistema casam, mas a usina não está ligada pela rede à ponta barata"
                else:
                    cat = "E: falhou na ilha de preço (elemento em malha)"
                j2 = int(np.nonzero(s_ok)[0][0])
                perto = INFO["elems"][ee[j2]]["rotulo"]
        CAT[cat] += mwh
        BAR[(barra, us[u][2])][cat] += mwh
        GAP[cat].append((gap, mwh))
        PERTO[cat][perto] += mwh
        HORA[cat][hh % 24] += mwh
        MES[cat][m - 1] += mwh


def RESULTADO(L):
    n = min(L["n_cen"], N_CEN)
    k = 1 / n / 1000  # MWh somados nos cenários -> GWh médios
    linhas = []
    tot = sum(CAT.values())
    linhas.append(f"Cenários usados: {n} de {L['n_cen']}. 'Sem elemento' fora do complexo RALTO: {tot * k:,.1f} GWh "
                  f"(média dos cenários usados)\n")
    for c, v in sorted(CAT.items(), key=lambda kv: -kv[1]):
        g = np.array(GAP[c])
        w = g[:, 1]
        q = lambda p: float(np.interp(p, np.cumsum(w[np.argsort(g[:, 0])]) / w.sum(), np.sort(g[:, 0])))  # noqa
        linhas.append(f"{c}\n   {v * k:,.1f} GWh ({100 * v / tot:.1f}%); diferença CMO do SIN - CMO da barra "
                      f"(ponderada pelo MWh): mediana {q(.5):.2f}, p10 {q(.1):.2f}, p90 {q(.9):.2f} $/MWh")
        linhas.append("   hora do dia (GWh): " + " ".join(f"{h + 1}:{HORA[c][h] * k:.0f}" for h in range(24)
                                                     if HORA[c][h] * k >= 0.5))
        linhas.append("   mês (GWh): " + " ".join(f"{mm + 1}:{MES[c][mm] * k:.0f}" for mm in range(12)))
        for e, vv in sorted(PERTO[c].items(), key=lambda kv: -kv[1])[:8]:
            linhas.append(f"      elemento mais próximo: {e}: {vv * k:,.1f} GWh")
        linhas.append("")
    linhas.append("Barras (GWh por categoria):")
    for (b, uf), d in sorted(BAR.items(), key=lambda kv: -sum(kv[1].values()))[:25]:
        linhas.append(f"   {b} ({uf}): {sum(d.values()) * k:,.1f} = " +
                      "; ".join(f"{c[0]} {v * k:,.1f}" for c, v in sorted(d.items(), key=lambda kv: -kv[1])))
    linhas.append("\nCategoria B: diferença entre o preço da usina e a ponta barata mais próxima ($/MWh, por barra):")
    for b, lst in sorted(DPRECO.items(), key=lambda kv: -sum(x[1] for x in kv[1]))[:12]:
        arr = np.array(lst)
        linhas.append(f"   {b}: mediana {np.median(np.repeat(arr[:, 0], 1)):.2f}; {arr[:, 1].sum() * k:,.1f} GWh")
    linhas.append("\n=== PI e BA ===")
    for b in sorted(ALVO):
        g = np.array(GAPB.get(b, [(0, 0)]))
        linhas.append(f"{b}: {g[:, 1].sum() * k:,.1f} GWh; gap SIN-barra mediana {np.median(g[:, 0]):.1f}, "
                      f"min {g[:, 0].min():.1f}, max {g[:, 0].max():.1f}")
        for (bb, sit), v in sorted(SOM.items(), key=lambda kv: -kv[1]):
            if bb == b and v * k >= 0.2:
                linhas.append(f"    {v * k:6.1f} GWh  {sit}")
    for b in sorted(ALVO):
        hs = collections.defaultdict(float); ms = collections.defaultdict(float)
        for (bb, h, mm), v in PLB.items():
            if bb == b:
                hs[h + 1] += v; ms[mm] += v
        linhas.append(f"{b} horas: " + " ".join(f"{h}:{v * k:.1f}" for h, v in sorted(hs.items()) if v * k >= 0.2)
                      + " | meses: " + " ".join(f"{mm}:{v * k:.1f}" for mm, v in sorted(ms.items()) if v * k >= 0.2))
    txt = "\n".join(linhas)
    open(os.path.join(OUT, "diag_pi_ba.txt"), "w", encoding="utf-8").write(txt)
    print(txt)


ns = {"__name__": "motivo_diag", "__file__": os.path.join(PASTA, "motivo_restricao.py"),
      "DIAG": DIAG, "RESULTADO": RESULTADO, "N_CEN": N_CEN}
exec(compile(src, "motivo_restricao_diag", "exec"), ns)
sys.argv = ["motivo_restricao.py", CASO, "--ano", "2036", "--saida", os.path.join(OUT, "saida_descartavel"),
            "--sem-mapas"]
ns["main"]()
