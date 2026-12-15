# Analisa-Deck-SDDP

Análise do vertimento (curtailment) de renováveis e hidrelétricas no SIN a partir das saídas horárias do SDDP
(estudos do PDE), por estado, subsistema, tecnologia e causa.

- **Histórico, decisões e próximos passos:** [`RESUMO_PROJETO.md`](RESUMO_PROJETO.md) (ler antes de continuar o
  trabalho; a última seção é a mais recente).
- **Pacote de scripts:** `scripts/` (linha principal) e `variantes/` (variantes); passo a passo em
  `scripts/LEIAME.txt`. Pacotes para baixar em `downloads/`.
- **Situação em 14/12/2026:** versão em uso **v16_3_2** (somas de circuitos pelo efeito no CMO de cada barra, etapa 14
  com o gargalo dividido em conexão / rede / soma pela mesma regra da etapa 20, e o antigo "sem elemento
  identificado" com nome). Rodada completa do PDE 2036 (ano 2036, 100 cenários) feita e conferida. Fonte em
  `variantes/v16_3_2/scripts`; pacote em `downloads/v16_3_2/agregacao_uf_v16_3_2.zip`.

## Classificação do vertimento (v16_3_2)

Para cada usina, hora e cenário:
1. O CMO da barra da usina está mais de 1 $/MWh abaixo da referência do SIN (média do CMO das barras ponderada pela
   carga, sem as áreas isoladas)? Se não → passo 3.
2. Se está: conexão da própria usina no limite → **gargalo de conexão**; senão a queda de preço é dividida em
   parcelas (cada soma de circuitos no limite = `cmgsuc` × efeito da soma na barra, calculado com a rede do deck;
   mais o resto) e a maior causa decide: soma → **gargalo por soma de circuitos**; linha/trafo → **gargalo de rede**.
3. Preço não caiu: CMO do SIN ≤ 20 $/MWh → **excesso no sistema**; > 20 → **restrição operativa**.

Os totais somam todas as horas e cenários e dividem pelo número de cenários.
