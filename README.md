# Analisa-Deck-SDDP

Análise do vertimento (curtailment) de renováveis e hidrelétricas no SIN a partir das saídas horárias do SDDP
(estudos do PDE), por estado, subsistema, tecnologia e causa.

- **Histórico, decisões e próximos passos:** [`RESUMO_PROJETO.md`](RESUMO_PROJETO.md) (ler antes de continuar o
  trabalho; a última seção é a mais recente).
- **Pacote de scripts:** `scripts/` (linha principal) e `variantes/` (variantes); passo a passo em
  `scripts/LEIAME.txt`. Pacotes para baixar em `downloads/`.
- **Situação em 16/12/2026:** versão mais recente **v16_3_3** (raio-x de um momento, cada cenário e cada hora, correção
  do Madeira, tolerância de 1 ou 3 $/MWh, nomes novos e mapas por subsistema). Testada com poucos cenários; **a rodada
  completa com 100 cenários ainda não foi feita**. Fonte em `variantes/v16_3_3/scripts`; pacote em
  `downloads/v16_3_3/agregacao_uf_v16_3_3.zip`. Última rodada completa do PDE 2036: v16_3_2 (14/12/2026), com a divisão
  rede × soma das hidrelétricas errada em RO (ver o resumo).

## Classificação do vertimento (v16_3_3)

Para cada usina, hora e cenário:
1. O CMO da barra da usina está abaixo da referência do SIN em mais que a tolerância (3 $/MWh, ou 1 se escolhido no
   `rodar_tudo.bat`)? Referência = média do CMO das barras ponderada pela carga, sem as áreas isoladas. Se não → passo 3.
2. Se está: conexão da própria usina no limite → **restrição elétrica por conexão**; senão a queda de preço é dividida em
   parcelas (cada soma de circuitos no limite = `cmgsuc` × efeito da soma na barra, calculado com a rede do deck; mais o
   resto) e a maior causa decide: soma → **restrição elétrica por soma de circuitos**; linha/trafo → **restrição elétrica
   por rede**. Se o preço separa num circuito que é membro de uma soma no limite, a causa é a soma.
3. Preço não caiu: CMO do SIN ≤ 20 $/MWh → **restrição energética**; > 20 → **restrição operativa**.

Até a v16_3_2 os nomes eram gargalo de conexão / de rede / por soma de circuitos e excesso no sistema.
Os totais somam todas as horas e cenários e dividem pelo número de cenários.
