"""Roda a etapa 14 ou 20 de um pacote (v16_3_1 ou v16_3_2) com poucos cenários, gravando no scratchpad.
Uso: python teste_versao.py <pasta do pacote> <14|20> <n cenários> <pasta de saída>"""
import os
import sys

pk, etapa, ncen, saida = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
CASO = r"C:\Estudo Curtailment\PDE_2036_Ano_2036"
arq = {"14": "classificacao_vertimento.py", "20": "motivo_restricao.py"}[etapa]
sys.path.insert(0, pk)
os.chdir(pk)
src = open(os.path.join(pk, arq), encoding="utf-8").read()
alvo = "        for c in range(n_cen):\n"
assert src.count(alvo) == 1
src = src.replace(alvo, f"        for c in range(min(n_cen, {ncen})):\n")
# reescala para a média dos cenários usados
src = src.replace("k_ = 1 / n_cen / 1000", f"k_ = 1 / min(n_cen, {ncen}) / 1000")
src = src.replace("k_mw = 1 / n_cen / (n_horas / n_cen)", f"k_mw = 1 / min(n_cen, {ncen}) / (n_horas / min(n_cen, {ncen}))")
src = src.replace("if __name__ == '__main__':", "if False:")
import classificador as _c; _o=_c.Classificador.__init__
def _i(self,*a,**k):
    k["membros"]=False; _o(self,*a,**k)
if os.environ.get("SEM_MEMBROS"): _c.Classificador.__init__=_i
ns = {"__name__": "teste", "__file__": os.path.join(pk, arq)}
exec(compile(src, arq, "exec"), ns)
os.makedirs(saida, exist_ok=True)
args = [CASO, "--ano", "2036", "--saida", saida, "--horas", "13 19"]
if etapa == "20":
    args.append("--sem-mapas")
sys.argv = [arq] + args
ns["main"]()
