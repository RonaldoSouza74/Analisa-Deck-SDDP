# Analisa-Deck-SDDP

Análise do vertimento (curtailment) de renováveis e hidrelétricas no SIN a partir das saídas horárias do SDDP
(estudos do PDE), por estado, subsistema, tecnologia e causa.

- **Histórico, decisões e próximos passos:** [`RESUMO_PROJETO.md`](RESUMO_PROJETO.md) (ler antes de continuar o
  trabalho; a última seção é a mais recente).
- **Pacote de scripts:** `scripts/` (linha principal) e `variantes/` (variantes); passo a passo em
  `scripts/LEIAME.txt`. Pacotes para baixar em `downloads/`.
- **Situação em 25/12/2026:** duas versões novas, a partir da v16_3_4 (que continua disponível):
  **v16_3_5** (só eólica e solar no vertimento) e **v16_3_6** (todas as fontes renováveis). As duas trazem a regra do
  circuito no limite (teste PTDF), deixam só o RALTO na restrição elétrica por rede sem circuito no limite, retiram dos
  gráficos o corte sem classe e gravam toda figura também em .svg editável. Na v16_3_5 a restrição por conexão das
  renováveis fica nas contas e nos CSVs, mas não aparece nas figuras. Fonte em `variantes/v16_3_5/scripts` e
  `variantes/v16_3_6/scripts`; pacotes em `downloads/v16_3_5` e `downloads/v16_3_6`. Testadas com 3 cenários;
  rodada completa ainda não feita.

## Classificação do vertimento (v16_3_3; v16_3_4 no fim)

Para cada usina, hora e cenário:
1. O CMO da barra da usina está abaixo da referência do SIN em mais que a tolerância (3 $/MWh, ou 1 se escolhido no
   `rodar_tudo.bat`)? Referência = média do CMO das barras ponderada pela carga, sem as áreas isoladas. Se não → passo 3.
2. Se está: conexão da própria usina no limite → **restrição elétrica por conexão**; senão a queda de preço é dividida em
   parcelas (cada soma de circuitos no limite = `cmgsuc` × efeito da soma na barra, calculado com a rede do deck; mais o
   resto) e a maior causa decide: soma → **restrição elétrica por soma de circuitos**; linha/trafo → **restrição elétrica
   por rede**. Se o preço separa num circuito que é membro de uma soma no limite, a causa é a soma.
3. Preço não caiu: CMO do SIN ≤ 20 $/MWh → **restrição energética**; > 20 → **restrição operativa**.

Na **v16_3_4** o passo 2 muda: depois da conexão, calcula-se o efeito da soma no limite (`cmgsuc` × efeito da soma na barra)
e o da linha/trafo no limite (diferença de CMO entre as pontas do circuito). Só a soma ≥ 3 → **soma**; só a linha ≥ 3 →
**rede**; as duas → **dupla** (nos mapas e tabelas de elementos o MWh vai para o elemento de maior redução); nenhuma →
**rede sem circuito no limite**. A regra da "metade da queda" deixa de existir.

Até a v16_3_2 os nomes eram gargalo de conexão / de rede / por soma de circuitos e excesso no sistema.
Os totais somam todas as horas e cenários e dividem pelo número de cenários.
