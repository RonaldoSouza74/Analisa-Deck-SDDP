# Analisa-Deck-SDDP

Análise do vertimento (curtailment) de renováveis e hidrelétricas no SIN a partir das saídas horárias do SDDP
(estudos do PDE), por estado, subsistema, tecnologia e causa.

- **Histórico, decisões e próximos passos:** [`RESUMO_PROJETO.md`](RESUMO_PROJETO.md) (ler antes de continuar o
  trabalho; a última seção é a mais recente).
- **Pacote de scripts:** `scripts/` (linha principal) e `variantes/` (variantes); passo a passo em
  `scripts/LEIAME.txt`. Pacotes para baixar em `downloads/`.
- **Situação em 23/12/2026:** versão mais recente **v16_3_4** (v16_3_3 + classe **restrição elétrica dupla**, quando a
  soma de circuitos e uma linha/trafo no limite reduzem, cada uma, o CMO da barra em 3 $/MWh ou mais). Rodada completa do
  PDE 2036 (100 cenários) feita a partir da etapa 14 em 22/12/2026, com as horas 14-17 e 18-22. Fonte em
  `variantes/v16_3_4/scripts`; pacote em `downloads/v16_3_4/agregacao_uf_v16_3_4.zip`. A v16_3_3 continua disponível
  (`variantes/v16_3_3`) para comparação; a escolha entre as duas ainda não foi feita.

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
