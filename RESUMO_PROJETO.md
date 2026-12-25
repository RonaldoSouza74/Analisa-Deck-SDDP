# Resumo do projeto: vertimento (curtailment) renovável por estado a partir do SDDP

Documento para dar continuidade ao trabalho em um novo projeto do Claude, sem perder contexto.
Atualizado em 25/12/2026 (variantes v16_3_5 e v16_3_6: circuito no limite, só o RALTO sem circuito, corte sem classe fora, figuras .svg; ver a última seção).

---

## 1. Contexto

- **Quem:** Ronaldo Souza (EPE). Estudo de **curtailment / vertimento de geração renovável** no SIN.
- **Ferramenta:** SDDP (PSR), versão **18.0.11rc**, com representação da rede elétrica (barras, linhas,
  transformadores, elos CC) e resolução **horária**.
- **Caso (deck):** `estudo_perdas_2025` (pasta no Windows: `C:\Estudo Curtailment SDDP\estudo_perdas_2025`).
  Deck do PDE (log aponta `X:\SGE-Projetos\02-Estudos\09-Diversos\Est PDE 2035 e 2036\estudo_perdas_2025`).
- **Rodada analisada (2030):** início **dez/2029**, **13 estágios mensais** (9.504 horas), **10 cenários**.
  Estágio 1 = dez/2029; **estágios 2 a 13 = jan a dez de 2030**. Futuramente o usuário quer analisar outros
  anos (ex.: 2032) com novas rodadas, trazendo os .hdr/.bin daquele ano (o deck já tem carga 2025–2040 e
  alterações de rede até 2039).
- **Objetivo geral:** quantificar o vertimento por estado (UF), entender quando/onde ocorre, e separar
  **vertimento por gargalo de transmissão** de **vertimento por excesso no sistema (falta de demanda)**,
  relacionando com injeção nas barras, CMO, fluxos e limites físicos de linhas/trafos, e com o balanço de
  geração (renovável, hidro, térmica) e carga de cada estado.

## 2. Repositório, arquivos e forma de trabalho

- **GitHub:** https://github.com/RonaldoSouza74/Analisa-Deck-SDDP — branch de trabalho
  **`claude/nice-newton-23r08d`** (o `main` tem os uploads iniciais).
- **Pacote para rodar no Windows:**
  https://github.com/RonaldoSouza74/Analisa-Deck-SDDP/raw/claude/nice-newton-23r08d/downloads/agregacao_uf.zip
  (scripts .py + .bat + tabelas + `LEIAME.txt` com passo a passo).
- **Estrutura do repositório:**
  - `scripts/` — todos os scripts Python e .bat (fonte do pacote).
  - `resultados/estudo_perdas_2025/` — tabelas de UF (barras, usinas, cargas, conexões), limites de rede
    2030, gráficos 2030 e análise de dias úteis x fins de semana (com dados reais de 2030).
  - `downloads/` — zips para baixar (pacote, gráficos, limites, metodologia).
  - Raiz: partes `estudo_perdas_2025.zip.001` a `.013` (deck + saídas de uma rodada anterior, 2025), `.hdr`
    da rodada 2030 (gergnd, vergnd, businj/bus_inj, cmgbus, acline_flow, transformer_flow, envetu, envehd,
    gerhid, gerter, demxba, cmgsuc, sumcir, lscsup, usedcl) e `.bin` pequenos (cmgsuc, sumcir, lscsup,
    usedcl). `methodology/` (manual de metodologia do SDDP, HTML) e `interface_guide.zip` (guia da interface;
    não descreve os arquivos de barras).
- **Como os arquivos chegam ao Claude:** o usuário sobe pelo GitHub (navegador). Limites: 100 arquivos por
  upload e 25 MB por arquivo no navegador; para pastas grandes, compactar com 7‑Zip em volumes de 24 MB
  (formato zip). Os `.bin` grandes (vários GB) **não** vão para o GitHub: os scripts rodam no computador do
  usuário e só os resultados (CSV/PNG pequenos) são enviados para análise.
- **Execução:** o usuário roda os `.bat` no Windows (Python 3 + numpy + matplotlib). Resultados em
  `<pasta do caso>\resultados_uf`. O `rodar_tudo.bat` grava tudo o que aparece na janela em
  `resultados_uf\log_rodar_tudo.txt`.

## 3. Preferências e regras combinadas com o usuário

- Responder em **português**, de forma didática; explicar termos (CMO, mediana, faixa 5–95%, etc.).
- Instruções sempre **passo a passo para Windows** (o usuário não programa em Python).
- **Usar apenas dados de entrada e saída do SDDP** — **sem estimativas ou hipóteses próprias** (ex.: foi
  descartada uma estimativa de fim de semana com redução de carga suposta, a pedido do usuário).
- **CSV:** vírgula como separador e **ponto decimal** (o Excel do usuário usa esse padrão). Os CSV horários
  seguem o formato dos CSV exportados pelo SDDP/Graf (3 linhas de cabeçalho + colunas `Mês,Cenários,Hora`).
- **Gráficos:** hora do dia **1 a 24** no eixo x (hora 1 = 00h–01h); **box plot dos 10 cenários**; quando há
  eixo secundário (pedido do usuário), separar visualmente (carga na faixa de cima, caixas embaixo).
- Perguntar quando houver ambiguidade; testar scripts antes de entregar (testes com dados sintéticos de
  resposta conhecida) e deixar claro que gráficos de teste **não** são resultados reais.
- Commits no branch `claude/nice-newton-23r08d`; pacote `downloads/agregacao_uf.zip` sempre atualizado.

## 4. Formatos de dados do SDDP (descobertos e validados)

- **Saídas binárias `.hdr` + `.bin` (formato PSR/Graf):**
  - `.hdr` com registros estilo Fortran (4 bytes de tamanho antes e depois de cada registro):
    registro 1 = versão; registro 2 = 10 inteiros (estágio inicial, nº de estágios, nº de cenários,
    nº de agentes, varia por cenário, varia por bloco, discretização horária, tipo de estágio (2 = mensal),
    mês inicial, ano inicial) + unidade (7 caracteres) + tamanho do nome; registro 3 (saídas horárias) =
    horas acumuladas por estágio (ex.: 0, 744, 1488, 2160, …); depois um registro por agente com o nome.
  - `.bin`: float32, ordem **estágio → cenário → hora → agente**, sem cabeçalho. Tamanho = horas × cenários ×
    agentes × 4 (os scripts conferem).
  - Energia em GWh por hora (×1000 = MWh na hora = MW médio). `demxba` não varia por cenário.
  - Alguns `.hdr` são por bloco (ex.: `lscsup`, 4 blocos/mês, sem cenário) — não usados.
- **Convenção de horas:** dentro de cada mês, hora 1 a 744; cada bloco de 24 h é um dia (hora 1 = 00h–01h);
  o SDDP não usa 29/02. Validado pelo perfil de carga (mínima ~hora 5, ponta ~hora 20).
- **CSV exportado pelo SDDP** (exemplo `vergnd_Distribuicao`): linhas `Varies per block?`, `Varies per
  sequence?`, `# of agents`, depois `Mês,Cenários,Hora,<agentes>`; ordem estágio → cenário → hora.
- **Validação cruzada:** a soma por UF do `vergnd` calculada pelos scripts bateu hora a hora com o CSV do
  SDDP por subsistema (diferença máxima 0,09 MW em 87.600 horas).

## 5. O que se sabe do deck

- **Barras:** 13.188 barras CA (`dbus.dat`) + 64 barras CC (`ddcbus.dat`, numeração própria que se repete
  com a das CA). Nomes no padrão ANAREDE `NOMEXX-UFkkk` (ex.: `S.BONF-BA138`).
- **UF de cada barra** (`scripts/barras_uf.py`): pelo nome (81,7%), pelo nome das usinas renováveis ligadas
  (10,1%, ex.: `EOLRN031759`), pela rede (vizinhos, 8,2%); barras CC pela barra CA do conversor. Acertos
  nos testes: rede 98,9%, usina 98,8%. 100% das barras com UF.
- **Usinas:** 9.398 renováveis (`cgnd??.dat`; tecnologias Eólica, Solar, GD Solar (MMGD), Outras GD (OMGD),
  Biomassa (PCT/PBI/PRS), PCH), 176 hidrelétricas, 255 térmicas. Ligação à barra por `busconnection.dat`;
  hidrelétricas grandes e 55 térmicas ligam pelas **unidades geradoras** (`hydrounit??.dat`,
  `thermunit??.dat`). 146 renováveis estão em barra de UF diferente da UF do nome (divisa).
- **Potência instalada ao longo do horizonte:** o cadastro base (`cgnd??.dat`, `ctermi??.dat`, `chidro??.dat`) não
  basta; as usinas entram e mudam de potência pelos arquivos de modificação (`mgnd??.dat` com a data na 1ª coluna;
  `mtermi??.dat`/`mhidro??.dat` com linhas `MOD: dd/mm/aaaa`). **A MMGD tem PotIns 0 no `cgnd`**, mas nos `mgnd` tem
  potência **mês a mês** de 2025 a 2040 (MMGD e OMGD); eólicas/UFV entram em 2024–2029; expansão indicativa (ENE, PSE,
  PSU, USE, PBI, PRS) com linhas anuais 2028–2039. No deck `estudo_perdas_2025`, MMGD total: 0 MW só no cgnd; 39,2 GW
  (31/12/2025), 59,1 GW (31/12/2030), 76,4 GW (31/12/2035). `rede_conexao.potencia_por_barra(caso, ano)` já aplica as
  modificações até 31/12 do ano. Agregação e classificação não usam a potência: usam vergnd/CMO do SDDP, que já
  simulou cada mês com as modificações. (Correção de 12/12/2026: antes este resumo dizia, errado, que a MMGD tinha
  PotIns 0 no deck.)
- **Renováveis — dados de entrada:** `hgndhr.dat` = histórico horário 1981–2022 de 75 estações (eólicas,
  solares, GD) usado para gerar cenários (`gndforh.dat`: 10 cenários × 8.760 h × 75 estações);
  `hrrenw.dat` = perfis horários fixos (um cenário, 2025–2039) de 228 estações (PCH, biomassa, GD, etc.).
  Ligação usina → estação em `gndsite??.dat` (coluna Datasource), `cgnd??.dat` (Stat.) e `gndrps.dat`.
- **Carga (`hrload??.dat`):** 2025–2040, por subsistema. **Padrão semanal do deck:** em todo mês, **domingos
  = dias 1, 8, 15, 22, 29** e **sábados = dias 7, 14, 21, 28** (não segue o calendário real); domingo ~10,5%
  e sábado ~4,2% abaixo da média do mês; feriados de data fixa (1/1, 1/5, 25/12) com carga menor.
  Não segue os dias da semana do calendário de 2030 (análise por calendário real foi descartada).
- **Rede:** todas as alterações (`mcirc`, `mtrans`, `circstatus`…) ocorrem em 1º de janeiro → rede
  constante no ano. **Circuitos monitorados** (limite imposto pelo SDDP): 2.540 de 10.836 linhas e 3.165 de
  7.365 transformadores (FlagMonitored). Limite 99999 = sem limite. Linhas: `Rating` (normal) e
  `EmergencyRating`; trafos: `Rn` e `Re`.
- **Restrições de intercâmbio (`csumcirc.dat`):** EXPN CA, NNSE→SE, RECNE, EXPNE, RSUL CA, RSE,
  FNS+Bip GAranha, XI→SE, XI←SE, XI→MAN, NE→N, NE→SE, TP→SE, AC/RO↔SE, MAD→SE (+ Itaipu, Madeira, Graça
  Aranha, Xingu). Limites 2030 (`lscsup`): EXPNE 19,5–21,5 GW; NE→SE 13,2–14 GW; NNSE→SE 20,5–25 GW;
  NE→N 7,5 GW; RECNE 11 GW.
- **Elos CC 2030:** Itaipu (PR→SP, 4×1.566 MW), Madeira (RO→SP, 4×1.575 MW), Xingu (PA→MG e PA→RJ),
  Graça Aranha–Silvânia (MA↔GO, novo em 2030).
- **Capacidade de divisa por estado** (soma dos limites dos circuitos que cruzam a divisa — limite
  teórico, muito acima da capacidade real de transferência): ex. MG ~140 GW, SP ~116/128 GW, BA ~94 GW,
  AC 1,6 GW. Em `resultados/estudo_perdas_2025/limites_rede_2030/`.
- **Somas de circuitos na rodada 2030 (lido dos .bin reais `sumcir`, `cmgsuc`, `lscsup`):** os limites do
  deck (`sumcircub/lb_b004m.dat` por data e patamar + `hrbmap04.dat`) batem com o `lscsup` do SDDP em todas
  as somas, meses e patamares; `lscsup` = 1e20 → sem limite; `cmgsuc` negativo no limite superior e
  positivo no inferior. O `lscsup.hdr` guarda nomes com 12 caracteres ("FNS+Bip GAra"). **Em 0,4–2,7% das
  horas o fluxo da soma passa do limite com `cmgsuc` = 0** (ex.: NE→SE 2,7%, RSUL CA 1,7%, NNSE→SE 0,9%) —
  o SDDP não impôs a restrição nessas horas; causa não identificada (no sddp.out: MTHR=1 "restrição de
  circuitos com fluxo próximo à capacidade", NOUT=1 sorteio de falhas na rede, CCNT=1 contingências).

### 5.1 Deck novo PDE 2036, ano 2030 (`C:\Estudo Curtailment\PDE 2036\PDE_2036_Ano_2030\PDE_2036_Ano_2030`)
- Rodada: 13 estágios (dez/2029–dez/2030), **100 cenários**; pasta de rodada no cluster
  `/san/cluster/publico/integracao-gt/PDE_2036_curtailment_rede_2030`.
- Rede: 13.326 barras CA (era 13.188), 72 barras CC (era 64; 8 sem UF identificada pelo barras_uf.py),
  10.867 linhas (2.434 monitoradas; eram 10.836/2.540), 7.518 trafos (3.014 monitorados; eram 7.365/3.165).
  `mcirc`/`mtrans`: alterações de 1/1/2031 a 1/1/2040 → rede constante em 2030. Mesmas colunas dos .dat.
- 16 somas de circuitos (eram 24): saíram as somas só de elos CC (Itaipu1/2, Madeira1/2, GAranha, B2B,
  X_Estreito, X_TRio) e NE→N; entrou **NE→IMP**. 213 elementos (210 linhas, 3 trafos de Ivaiporã na RSUL CA).
  Limites 2030 pelo deck (LS por patamar): NNSE→SE 22,5/19→20–22 GW ao longo do ano; EXPNE 18,2→20 GW (jul);
  NE→SE 13,5→14 GW (jul); FNS+Bip GAranha 4,6→9,6 GW e LI −5→−9,1 GW (jul); XI→SE 8→5–7 GW; AC/RO↔SE 6,75
  GW; MAD→SE 430 MW (700 em set). Em `resultados_uf\somas_circuitos\limites_somas_2030.csv` (etapa 12).
- Pós-processamento próprio do deck: `sddp.lua` → `psrio_processamento_epe.lua` (Dashboard G+T EPE×PSR,
  outro projeto): CSVs por dia típico (week/weekend, `map_td.csv`), curvas de permanência
  (`duration_circuit_sum-01..16.csv`, uma por soma de circuitos, na ordem do csumcirc). O .lua usa códigos de
  elo CC do caso antigo (DC_18205–DC_18220); neste deck os elos são DC_18387–DC_18402 e DC_ANG_1/2 — por isso
  não há `dclink*.csv` na pasta. `psrnetwork-report*.dat` = configuração do relatório de rede (contingências
  ligadas, listas vazias, sem exportar matrizes B/Beta).

## 6. Resultados já obtidos com dados reais (2030, estágios 2–13, média dos 10 cenários)

- **Vertimento renovável Brasil:** **43.254 GWh**. Por estado: BA 12.094; RN 7.385; MG 5.885; PB 4.644;
  PI 3.813; CE 2.506; PE 1.888; SP 1.575; GO 1.433; MS 791 GWh.
- **% vertido** [vertimento/(geração+vertimento)]: PB 26,7%; BA 15,2%; MG 14,7%; PI 12,0%; RN 11,9%;
  PE 11,9%; GO 11,0%; CE 10,1%.
- **Perfil:** vertimento concentrado das 8h às 16h; no NE e em MG/GO/MS mais em jul–out.
- **Injeção líquida (businj):** soma de todas as barras = 0 em todas as horas (rede sem perdas) → injeção do
  estado = saldo de intercâmbio. businj = geração de todas as fontes da barra − carga da barra.
  Ex.: MG às 13h: renovável 8,6 GW, injeção 2,4 GW (carga local consome parte).
- **Correlações horárias:** vertimento × carga líquida do SIN (carga − renovável disponível) = −0,83 (BR);
  vertimento × carga = −0,34; no NE, injeção × geração renovável ≈ 0,95–1,00.
- **Dias úteis × fins de semana** (fim de semana = 2 dias de menor carga de cada semana do mês, pelo deck):
  carga 104,0 GW × 92,2 GW (−11,4%); vertimento BR **95 × 175 GWh/dia (+84%)**; BA 28→45, RN 16→29,
  MG 12→26, PB 11→16, PI 8→16, CE 5→11 GWh/dia.
- **Restrições de intercâmbio (cmgsuc ≠ 0 = no limite):** EXPNE 0,6% das horas; NE→SE 5,4%; NNSE→SE 5,3%;
  NE→N 0,9%; FNS+Bip GAranha 11,4%; AC/RO↔SE ~30%. Só **7,9%** do vertimento do NE ocorre com alguma
  restrição do NE no limite (SE/CO 1,9%; Sul 0,6%) → a maior parte do vertimento **não** coincide com
  limites de intercâmbio entre regiões (falta separar excesso sistêmico × gargalos internos via cmgbus).
- **Margem por barra (businj × circuitos monitorados):** todas as barras deram "com margem" — esperado,
  porque o SDDP impõe os limites dos circuitos monitorados no despacho; levou à abordagem por CMO e fluxos.

## 7. Pacote de scripts (`scripts/`, etapas do `rodar_tudo.bat`)

| Etapa | .bat | Script | O que faz |
|---|---|---|---|
| 1 | `rodar_agregacao.bat` | `agrega_saidas_uf.py` | Lê gergnd, vergnd (vertimento **sem GD MMGD/OMGD**; a geração gergnd inclui a GD), businj (ou bus_inj), bus_losses (.hdr/.bin) e soma por UF, por subsistema (`<var>_subsistema_horario.csv`) e no **SIN completo** (`<var>_sin_horario.csv`): `<var>_uf_horario.csv` (formato SDDP), `_uf_mensal.csv`, `_agente_mensal.csv`, `checagem.txt` |
| 2 | `rodar_limites.bat` | `limites_uf.py` | Capacidade dos circuitos de divisa por UF (CA, trafos, elos CC) e restrições de intercâmbio: `limites_uf.csv`, `limites_pares_uf.csv`, `circuitos_fronteira_uf.csv`, `restricoes_intercambio.csv` |
| 3 | `rodar_graficos.bat` | `graficos_uf.py` | Box plots por hora (geração, vertimento, injeção) com linhas de limite de exportação/importação, painel dos 27 estados, mapas de calor mês×hora, injeção×vertimento, ranking, vertimento por tecnologia e UF da usina×UF da barra; e os mesmos ranking, tecnologia, mapa de calor do vertimento e injeção×vertimento **por subsistema** (`*_subsistemas.png`); **SIN completo**: `SIN.png` (geração e vertimento por hora), `mapa_calor_vergnd_sin.png`, `mapa_calor_gergnd_sin.png`, `vertimento_tecnologia_sin.png` |
| 4 | `rodar_analise_semana.bat` | `analise_semana_carga.py` | Dias úteis × fins de semana (2 dias de menor carga por semana): gráficos diários mês a mês e perfil horário médio mensal com carga no eixo secundário, resumo, correlações, carga líquida×vertimento |
| 5 | `rodar_margem.bat` | `margem_barras.py` | Classifica barras com/sem margem (businj × soma dos circuitos monitorados) e agrega por UF |
| 6 | `rodar_gargalo.bat` | `gargalo_cmo.py` | **Gargalo pelo CMO:** usina com vertimento cuja barra tem CMO > 1 $/MWh abaixo da mediana do SIN = gargalo; senão excesso. **A GD (MMGD/OMGD) fica fora** (no deck CurtCos = 11 $/MWh, contra 10 das centralizadas, e o SDDP a corta; na operação real ela não é cortada). Usa cmgbus, vergnd, envetu, cmgsuc, cmglnk. Gera `gargalo_mensal_<UF>.png` (vertimento por causa mês a mês), resumo, restrições ativas, CSVs horários (vertimento gargalo/excesso, CMO e diferença de CMO por UF) e `perfil_horario_uf.csv` (por UF e hora do dia: vertimento por causa, CMO do estado, do SIN, das barras das usinas que verteram, ponderado pelo MW vertido, e dos 3 vizinhos de maior capacidade de divisa) |
| 7 | `rodar_gargalo_linhas.bat` (etapas 6+7+8) | `gargalo_linhas.py` | Gráficos de circuitos (no limite, vertimento coincidente, não monitorados >100%) do Brasil e **de cada estado e subsistema com todos os circuitos** (`circuitos_por_estado`, `circuitos_por_subsistema`), 20 por figura (`_2.png`...); mapa de calor mensal na mesma ordem das barras (antes saía invertido). **Gargalo pelas linhas:** fluxos (acline_flow, transformer_flow) × limites do deck; circuitos monitorados no limite (≥99%) com lado preso e vertimento coincidente; não monitorados em sobrecarga (>100%); **gráfico padronizado por UF** `por_estado\estado_<UF>.png` (todos os painéis com hora 1–24 alinhada: vertimento renovável e hidro por causa; CMO estado × SIN × 3 vizinhos; CMO das barras das renováveis e, em outro painel, das hidrelétricas no momento em que verteram × SIN e vizinhos nesses momentos; carregamento % das 4 linhas monitoradas que mais limitam; não monitoradas >100%) e dispersão injeção×vertimento por causa |
| 8 | (no rodar_tudo / rodar_gargalo_linhas) | `relacao_gargalo.py` | Por UF, 3 colunas (horas com gargalo / só excesso / sem vertimento): nº de ocorrências, vertimento, injeção, CMO do estado/SIN/vizinhos e fluxo real × limite físico (Rating e emergência) das linhas que mais limitam; `ocorrencias_estados.png`; `relacao_por_hora.csv` |
| 9 | `rodar_gargalo_subsistema.bat` | `gargalo_subsistema.py` | **Gargalo entre subsistemas:** CMO do subsistema (mediana das barras CA do subsistema, 14 do sistem.dat) × SIN; vertimento (vergnd sem GD, envetu) em gargalo entre subsistemas / dentro do subsistema (barra < subsistema) / excesso. Intercâmbio = fluxo nos 425 circuitos de fronteira da saída `interc` (com rede DC o SDDP não usa os limites do interc.dat), somado por par e comparado com Rating/Rn e conversores CC. Gera resumo, mensal, `subsistema_<ID>.png`, `intercambios_subsistemas.png/.csv` e CSVs; `ocorrencias_subsistemas.png/.csv` (situação de cada hora do dia por subsistema) |
| 10 | `rodar_balanco.bat` | `balanco_uf.py` | Balanço por UF: renovável + hidro (gerhid) + térmica (gerter) − carga (demxba) = injeção; consumido no estado / exportado (contorno roxo) / vertido (hachurado), separado por situação da hora; também **por subsistema** (`balanco_subsistema\balanco_<ID>.png`, hachurado entre/dentro/excesso; usa `<var>_subsistema_horario.csv` da etapa 1 e a etapa 9) e do **SIN completo** (`balanco_sin\balanco_SIN.png`, gargalo/excesso = soma dos estados). **Baterias** (gerbat, batstg/batstgi, barra pelo cbattery??.dat) entram como fonte (descarga, empilhada) e consumo (carga, acima da linha da carga); painel de baixo à direita = baterias; "outros" = déficit e diferenças |
| 11 | `rodar_baterias.bat` | `baterias.py` | **Baterias** por estado, subsistema e SIN: carga e descarga (gerbat com sinal; se só positivo, carga = (batstg − batstgi + descarga/ef_d)/ef_c), capacidade do mês (cbattery + mbattery, Existing=1 conta zero), armazenado. **Absorvido = carga nas horas com vertimento (> 1 MW) no mesmo grupo**; % absorvido = absorvido ÷ (vertimento que sobrou + absorvido), repartido por causa (gargalo/excesso; entre/dentro/excesso); situação das baterias nessas horas (cheias ≥ 98% Emax, potência máxima ≥ 98% Pmax, abaixo, paradas, descarregando). Saídas em `baterias\`: cadastro, resumo e mensal por estados/subsistemas/sin, horários (formato SDDP), `baterias_reducao_*.png`, `bateria_SIN.png`, `por_estado\`, `por_subsistema\` |
| 12 | `rodar_somas_circuitos.bat` | `somas_circuitos.py` | **Somas de circuitos** (restrições de intercâmbio do deck: csumcirc + sumcircelements com coeficientes ±1 + limites por data e patamar em sumcircub/lb_b004m + hrbmap04): composição com sentido origem→destino e lados (estados/subsistemas; se as duas pontas estão no mesmo estado, usa as pontas), limites por mês × patamar (deck e lscsup/lscinf), fluxo (sumcir), no limite = cmgsuc ≠ 0 (sem cmgsuc: ≥ 99%), **acima do limite com cmgsuc = 0 contado à parte**, permanência do fluxo e do carregamento (0–100% de 0,5 em 0,5%), vertimento por gargalo do lado preso (etapa 6) nas horas no limite. Sem sumcir.bin sai só composição e limites. `--circuitos` confere Σcoef×fluxo (acline/transformer_flow) = sumcir. Saídas em `somas_circuitos\`: `composicao_somas.csv`, `limites_somas_<ano>.csv`, `resumo_somas.csv`, `perfil_horario_somas.csv`, `permanencia_somas.csv`, `por_soma\soma_<cód>_<nome>.png`, `resumo_somas.png`, `permanencia_somas.png` |
| 13 | `rodar_estados_vizinhos.bat` | `estados_vizinhos.py` | **Estado × vizinhos.** (a) CMO do estado − CMO de **cada** vizinho com divisa (limites_pares_uf, etapa 2) e − CMO do SIN, hora a hora (lê `gargalo_cmo\cmo_uf_horario.csv` da etapa 6, rápido): média/5/50/95%, % das horas mais barato (< −1 $/MWh) / igual / mais caro, % do vertimento (total e de gargalo) com o estado mais barato que cada vizinho. (b) **Fluxo real por divisa** = Σ fluxos com sinal dos circuitos de `circuitos_fronteira_uf.csv` (acline_flow, transformer_flow, dclink em GWh×1000; elo CC orientado pelos conversores dcnvlcc/ddcline) × capacidade da divisa; % horas com algum circuito da divisa ≥ 99% do Rating e qual; exportação líquida do estado × limite teórico e conferência com businj (diferença = perdas). (c) **Divisa × somas de circuitos** (composição/limites da etapa 12 + sumcir/cmgsuc + hrbmap): somas com circuitos em cada divisa, sentido, limites mín/máx orientados, % horas no limite e fluxo da divisa nessas horas (`divisas_x_somas.csv`); não há restrição "entre dois estados" no deck. (d) **Permanência 5%–100% de 5 em 5** (decrescente) do fluxo da divisa, da soma principal (mais circuitos da divisa; empate = soma mais específica) e da exportação líquida, com linhas do limite teórico e do limite da soma (máx. do ano): `permanencia_divisas.csv`, `permanencia_exportacao_uf.csv`, `permanencia\<UF>_permanencia.png`. `--sem-fluxo` faz só (a). Saídas em `estados_vizinhos\`: `cmo_estado_vizinhos.csv` (+ `_perfil_horario.csv`, `_matriz.png`), `fluxo_divisas.csv` (+ `_perfil_horario.csv`, `_resumo.png`), `exportacao_liquida_uf.csv`, `por_estado\<UF>_vizinhos.png` (SIN + 6 vizinhos: CMO e fluxo por hora, caixas dos cenários). Testado com dados sintéticos de resposta conhecida (rede do deck novo); sinal do dclink (+ = barra "de" → "para") ainda a confirmar com dados reais pela conferência com businj |
| 14 | `rodar_classificacao_vertimento.bat` | `classificacao_vertimento.py` | **Classificação em três etapas** (pedido do usuário; 3ª etapa na v16: o que sobra vira excesso no sistema se o CMO do SIN ponderado ≤ 20 $/MWh, senão restrição operativa): 1ª etapa CMO da barra da usina × CMO do SIN **ponderado pela demanda** (demxba) → gargalo de rede; 2ª etapa, para o resto, **soma de circuitos no limite** (cmgsuc ≠ 0; sem cmgsuc fluxo ≥ 99%) com o estado da usina do lado preso (origem no limite superior, destino no inferior; lados de `somas_circuitos.descrever_membros`, aproximação por estado) → gargalo por soma; resto → excesso. Saídas em `classificacao_vertimento\`: resumo/mensal/perfil horário (SIN, subsistemas, estados), por usina, somas_responsaveis; funil_SIN, classificacao_SIN/estados/subsistemas, por_estado, por_subsistema, somas_responsaveis.png; `--so-graficos` |
| 15 | `rodar_diagnostico_hidro.bat` | `diagnostico_hidro.py` | Hidrelétricas com mais `envetu`: turbina livre (gerhid < 98% pothid), qturbi/qverti × QMax e Min.V+T do deck, CMO da barra e do SIN (etapa 6) quando verte, regras do deck que citam a usina (resger, genctr, genctr_int_terms, riegme) |
| 16 | `rodar_diagnostico_termicas.bat` | `diagnostico_termicas.py` | Térmicas nas horas com vertimento por excesso no SIN (> 100 MW): `gerter` dentro × acima do mínimo obrigatório de cada usina (max(inflexibilidade `gmme04` do mês e patamar via `hrbmap`, GerMin `ctermi`/`mtermi`)) e requisito de reserva hora a hora (restrição genérica "Reserva" do `genctr.dat`, valores no binário `genctr_h.dat`: reserva hidro + TGen + reserva baterias ≥ requisito; 2026 ~6,5–7,2 GW ao meio-dia) |
| 17 | `rodar_graficos_tabelas.bat` | `graficos_tabelas.py` | Gráficos dos CSVs sem gráfico (só lê CSVs): usinas que mais vertem, mensal por estado e SIN, tecnologia × causa, mapa de calor do CMO (SIN e estados), limites de divisa e matriz de pares, geração/vertimento do SIN por tecnologia mês a mês, gargalos por UF |
| 18 | `rodar_mapas_vertimento.bat` | `mapas_vertimento.py` | Mapas do Brasil (contorno IBGE do `mapa_uf.json`) só a partir dos CSVs da etapa 14: pizzas por estado (tamanho = GWh, fatias = 4 tipos de curtailment ou tecnologias), painéis com um mapa por tipo/tecnologia na mesma escala, versão hidro, `mapa_vertimento_uf.csv`; também nos slides da apresentação (v16_1). Na v16_1 o balanço (etapa 10): números acima das barras ficam, mas viram só o total quando o 'gargalo + excesso' não cabe (checado com o renderer, `ajustar_rotulos`); nota movida para a linha do título; legenda de cores repetida embaixo dos 3 gráficos do meio; novo `balanco_<grupo>_total_por_hora.png` + `curtailment_total_por_hora_<grupo>.csv` (GWh somados no ano em cada hora, SIN/estados/subsistemas) |
| — | `rodar_sensibilidade_cmo.bat` | `sensibilidade_cmo.py` | **Sensibilidade do CMO** (à parte, fora do rodar_tudo, não altera a etapa 6; saída `sensibilidade_cmo\`): (1) refaz gargalo × excesso com a referência do SIN = média do CMO das barras ponderada pela carga (demxba) em vez da mediana, por estado e BR (`classificacao_comparada_uf.csv`, `_mensal.csv`, `.png`; `referencia_sin_comparada.csv/.png`); (2) CMO do estado e do SIN por hora: simples, ponderado pela carga e pelo vertimento, e SIN nos momentos de vertimento do estado (`cmo_ponderacoes.csv`, `cmo_ponderacoes_estados.png`). Testado com dados sintéticos de resposta conhecida |
| — | `rodar_apresentacao.bat` | `apresentacao.py` | Monta `resultados_uf\apresentacao\apresentacao_vertimento_<ano>.pptx` (python-pptx) com os PNGs das etapas e títulos calculados dos CSVs; seções **SIN completo** (após o método) e **Baterias** (antes das conclusões, com cartões, explicação do método e gráficos); gera `mapa_vertimento_uf.png` (mapa do Brasil por UF, contorno IBGE em `mapa_uf.json`) e `tecnologia_uf.png` (ano, sem GD); divide figuras altas em 2–3 slides |
| — | `rodar_apresentacao_detalhada.bat` | `apresentacao_detalhada.py` | PowerPoint só com balanço, situação das horas, circuitos e baterias: SIN completo → Brasil → subsistemas → estados, com quadro "Como ler" e notas |
| — | `rodar_exemplo_cmo.bat` | `exemplo_cmo.py` | Exemplo com dados reais: para um subsistema, hora do dia e fonte, lista todos os momentos com vertimento (MW, CMO da barra, do subsistema e do SIN, classificação) e faz Σ(CMO×MW)÷ΣMW e ΣMW÷vezes da hora, reproduzindo os pontos do `subsistema_<ID>.png` |
| — | `rodar_tudo.bat` | `com_log.py` | Roda as 18 etapas (14 = classificação em três etapas, 15/16 = diagnósticos hidro/térmicas, 17 = gráficos das tabelas, 18 = mapas) (9 = subsistemas antes de 10 = balanço; 11 = baterias, pulada se não houver gerbat.hdr; 12 = somas de circuitos; 13 = estado × vizinhos; pergunta em que etapa começar (1 a 13; S = 2), para continuar uma rodada interrompida sem refazer a etapa 1, se os resultados dela existirem; estágios em branco = etapa 3 usa os 12 meses do ano) e grava o log |
| — | `rodar_tabelas_uf.bat` | `barras_uf.py` | Refaz as tabelas de UF para outro deck (guarda as anteriores em `tabelas_anteriores`) |
| — | (sem .bat) | `barras_uf.py` | Refaz as tabelas de UF a partir do deck |

**Tabelas do pacote:** `barras_uf.csv`, `usinas_renovaveis_uf.csv`, `conexoes_usinas_uf.csv`, `limites_uf.csv`.

**Arquivos necessários na pasta do caso:**
- `.hdr` + `.bin` obrigatórios: gergnd, vergnd, businj (ou bus_inj), cmgbus, acline_flow, transformer_flow,
  gerhid, gerter, demxba. Opcionais: envetu, cmgsuc, cmglnk, bus_losses; **baterias: gerbat, batstg, batstgi**;
  **etapa 12: sumcir (+ cmgsuc, lscsup, lscinf)**. (~25 GB no total com 10 cenários; ~10× com 100 cenários.)
- `.dat` do deck: hrload??, dcirc, mcirc, circstatus_b004m, dtrans, mtrans, transtatus_b004m, ddcline,
  mdcline, dclinestatus_b004m, dcnvlcc, mcnvlcc, csumcirc, sumcircub_b004m, chidro??, hydrounit??,
  ctermi??, thermunit??, **cbattery??, mbattery??**; etapa 12: sumcircelements, sumcirclb_b004m, hrbmap04.
- **Número de cenários:** lido do .hdr em todas as etapas (10, 100…); só legendas mostram o número.

**Detalhes de uso:** estágios para 2030 = `2 13` (o .bat aproveita só os dois primeiros números digitados);
ano = 2030; para outro ano, os estágios dependem do início da rodada (rodada iniciando em dez/(A−1):
`2 13`; iniciando em jan/A: `1 12`).

**v15 (03/12/2026):** etapas 14 e 15; versões SIN de `estado_SIN.png` (etapa 7) e `relacao_SIN.png` (etapa 8); títulos "Brasil" → "SIN completo" nas etapas 4, 5 e 6; MW vertidos escritos acima das barras do balanço; situação da hora no SIN com limite de 100 MW (`--limiar-sin`, etapas 8 e 10); apresentações com seção da classificação em duas etapas, SIN e gráficos das tabelas.

**v16 (03/12/2026):** etapas 6 e 9 com CMO do SIN (e dos estados/subsistemas) **ponderado pela carga** (demxba; `--referencia mediana` volta ao antigo; `gargalo_cmo\referencia_cmo.txt` guarda a referência e os textos das etapas 7, 8, 9, exemplo e apresentações seguem); classificação em 3 etapas; etapas 15 (diagnóstico hidro) e 16 (diagnóstico térmicas); gráficos das tabelas passam a ser a etapa 17. A partir da v16 os pacotes (zip aberto, fechado e kits exe) trazem as tabelas do deck PDE 2036 ano 2026 CORRIGIDO (barras_uf, usinas_renovaveis_uf, conexoes_usinas_uf e limites_uf gerado com `limites_uf.py --ano 2026`); antes traziam as do deck anterior (13/11). Cópia também em `downloads/tabelas_PDE2036_Ano2026_corrigido` (agora com limites_uf.csv). No deck PDE 2036 ano 2026 corrigido: GerMin das 279 térmicas = 0; inflexibilidade `gmme04` 2,6–6,5 GW (jul–nov ~6 GW); `genctr.dat` tem só LB/UB Itaipu e a restrição "Reserva".

## 8. Conceitos e explicações já dadas ao usuário

- **Gargalo pelo CMO:** sem limite de rede ativo, o CMO é igual em todas as barras; quando uma linha chega
  ao limite os preços se separam — atrás do gargalo o CMO cai (energia presa). CMO da barra da usina abaixo
  do SIN → gargalo; igual → excesso no sistema (falta de demanda). Diz **se** há gargalo.
- **Gargalo pelas linhas:** fluxo do SDDP ≥ 99% do limite em circuito monitorado → no limite (lado preso =
  barra de menor CMO); não monitorado > 100% → sobrecarga que o SDDP não limita. Diz **onde** está.
- **MW médio** (vertimento): média sobre as ocorrências (dias × cenários) daquela hora naquela situação.
  **Mediana e faixa 5–95%**: valor do meio e intervalo que contém 90% das ocorrências.
- **Térmicas não têm "vertimento"**: são reduzidas até o mínimo.
- Capacidade de divisa somada ≠ capacidade de transferência (N‑1, distribuição de fluxo).
- **Três "somas" diferentes:** etapa 2 = soma dos Ratings dos circuitos da divisa (teto teórico, nunca
  atingido: BA 93,7 GW); etapa 12 = somas de circuitos do deck (cortes do planejamento com limite que o SDDP
  impõe; cmgsuc ≠ 0 = ativa); etapa 13 = fluxo REAL somado na divisa (o que de fato passou). A BA exporta
  pouco (~8 GW no máximo na rodada antiga) porque o líquido é limitado pelo excedente, não pela rede.
- **CMO de referência:** a classificação gargalo × excesso usa o SIN (pergunta "a energia chega ao resto do
  país?"); o CMO de cada vizinho (etapa 13) diz **em relação a qual divisa** o estado fica preso.
  CMO do estado = mediana das barras: gargalo dentro do estado aparece só pela barra da usina (etapa 6) e
  pelos circuitos (etapa 7).

## 9. Situação atual e próximos passos

- **Pendente do usuário:** rodar o `rodar_tudo.bat` (pacote mais recente) com os dados reais de 2030 e
  enviar: `resultados_uf\log_rodar_tudo.txt`, `gargalo_linhas\por_estado\estado_<UF>.png`, `gargalo_cmo\gargalo_resumo.png` e
  `vertimento_causa_uf_mensal.csv`, `gargalo_linhas\circuitos_no_limite.csv`, `gargalos_por_uf.csv` e PNGs,
  `relacao_gargalo\relacao_<UF>.png` (BA, RN, MG, PB, PI), `ocorrencias_estados.png`,
  `relacao_por_hora.csv`, `balanco_uf\balanco_resumo.png`, `balanco_situacao_uf.csv` e `balanco_<UF>.png`.
- Último erro relatado: etapa 3 sem `*_uf_horario.csv` (etapa 1 pulada sem ter rodado na pasta) — corrigido:
  o .bat agora roda a etapa 1 se os resultados dela não existirem.
- **Ideias/próximos passos discutidos:**
  - Interpretar os resultados reais: quanto do vertimento é gargalo × excesso por estado, quais linhas.
  - Opção de os .bat perguntarem só o **ano** e calcularem os estágios a partir do `.hdr` (não implementado).
  - Baterias: implementadas (etapa 11 e balanço). O número exato "com × sem baterias" pede uma 2ª rodada do
    SDDP sem as baterias (comparar os vertimentos); sugerido ao usuário.
  - Deck novo PDE 2036 (ano 2030) na máquina do usuário (`C:\Estudo Curtailment\PDE 2036\...`): o usuário
    instalou o Claude Code local no notebook para ler a pasta direto; scripts são os mesmos. **Pendente:**
    copiar os .bin (sumcir, cmgsuc, lscsup, lscinf, cmgbus, vergnd…) para a pasta e rodar
    `rodar_tabelas_uf.bat` (rede mudou) antes do `rodar_tudo.bat`.
  - Etapa 12 (somas de circuitos) testada com os .bin reais da rodada 2030 antiga e com dados sintéticos;
    falta rodar no deck PDE 2036 com 100 cenários e interpretar (horas no limite × vertimento do lado preso;
    horas "acima do limite" com cmgsuc = 0). Possível: incluir a etapa 12 nas apresentações (não feito).
  - Versões anteriores dos zips ficam em `downloads/versoes_anteriores/vNN/` (v12, v13, v13_1; tags git com os mesmos nomes + v14) (pedido do usuário: não
    apagar versões); pacotes locais em pastas `C:\Estudo Curtailment\agregacao_uf_vNN`.
  - Sensibilidade do CMO (mediana × ponderado pela carga) implementada em 29/11/2026; falta rodar com
    dados reais.
  - Etapa 13 (estado × vizinhos) implementada em 29/11/2026; falta rodar com dados reais, conferir na
    `exportacao_liquida_uf.csv` se a diferença com o businj é pequena (perdas) — se não for, revisar o
    sinal do dclink — e incluir nas apresentações (não feito).
  - Analisar 2032 (ou outros anos) com novas rodadas (mesmos scripts; informar o ano e os estágios).
  - Se surgirem barras/usinas novas em outro deck: rodar `barras_uf.py` para refazer as tabelas.

## 10. Lições práticas

- O Excel do usuário separa colunas por vírgula (CSV com `;` não abre direito).
- Upload no GitHub pelo navegador: até 100 arquivos e 25 MB por arquivo; usar 7‑Zip com volumes de 24 MB.
- `.bat`: o usuário pode digitar o exemplo inteiro ("2 13 para o ano de 2030") — os scripts aproveitam só
  os números; `echo texto>> arquivo` com texto terminando em dígito é interpretado como redirecionamento
  (usar `>> arquivo echo texto`).
- Rodar as etapas em ordem: 3, 4, 8 e 9 usam CSVs criados pelas etapas 1, 6 e 7.

## Variante v16 com GD (06/12/2026)
Pedido do usuário: voltar à **v16 corrigida** (commit `beaf2f2`, antes das mudanças da v16_1) e gerar um pacote com a
geração distribuída (MMGD = GD solar, OMGD = outras GD) em **todas** as contas, inclusive no vertimento renovável.
Depois de testar e esclarecer dúvidas, a ideia é levar a GD também para as versões seguintes (v16_1 em diante).
- Fonte em `variantes/v16_com_GD/scripts` (a `scripts/` principal continua na linha v16_1, sem GD).
- Chave única em `_base.py`: `INCLUIR_GD = True`; `eh_gd()`, `fora_do_vertimento()`, `TXT_GD`/`TXT_GD_LONGO`
  (rótulos "com GD"/"sem GD") e `TXT_GD_METODO*` (textos das apresentações). Com `False` volta a ser a v16.
- Pontos de exclusão trocados: `agrega_saidas_uf.py` (etapa 1, vergnd), `gargalo_cmo.mapear_usinas` (etapas 6, 7,
  9, 14, exemplo, sensibilidade, diagnóstico hidro), `graficos_uf.vertimento_tecnologia`, `graficos_tabelas`
  (tecnologia × causa e mensal por tecnologia); cores da GD na `apresentacao.py`; rótulos em todos os gráficos.
- Pacote: `downloads/v16_com_GD/agregacao_uf_v16_com_GD.zip`, montado por `variantes/monta_pacote_variante.sh`.
- Teste: caso sintético (2 meses, 2 cenários) a partir dos .hdr do deck antigo; etapas 1 e 6 dão os mesmos números
  da v16 para as tecnologias centralizadas e hidro, e a GD passa a somar.
- **Correção do pedido (06/12/2026):** o usuário queria a GD na versão **com os mapas** (v16_1). Criada a
  variante `variantes/v16_2_com_GD/scripts` (antes v16_1_com_GD) = `scripts/` (v16_1) + o mesmo patch da GD (diff v16 → v16_com_GD aplicado
  com `patch`), mais: `mapas_vertimento.py` com GD solar e outras GD nas pizzas (ordem Eólica, Solar, GD solar,
  Biomassa, Outras GD, PCH) e textos `TXT_GD_LONGO`; rodapé do `balanco_<grupo>_total_por_hora.png`.
  Pacote `downloads/v16_1_com_GD/agregacao_uf_v16_1_com_GD.zip`. É esta a variante com GD a usar; a v16_com_GD
  fica só como registro.
- **v16_2 com GD (06/12/2026)**, a pedido do usuário: (1) títulos dos gráficos e mapas SEM "com GD" (a GD fica só
  nos rodapés e nos textos de método); (2) etapa 19 nova, `mapas_rede.py` / `rodar_mapas_rede.bat`: barras com
  vertimento (classificacao_usinas.csv → barra pelas tabelas; tamanho = GWh, cor = tipo que mais pesou) e circuitos
  monitorados mais carregados (circuitos_no_limite.csv da etapa 7 → pontas pelo dcirc/dtrans do deck; cor/espessura =
  % das horas no limite; trafo/curto = losango). Coordenadas: gcbus.dat (no barras_uf.csv, ~44% das barras); as
  demais estimadas pela média das vizinhas com coordenada (BFS até 6 ligações) ou centro do estado. Mapas SIN,
  SIN hidro e 10 estados; CSVs barras_vertimento_mapa.csv e circuitos_mapa.csv; slide na apresentação.
  Pacote `downloads/v16_2_com_GD/`; o da v16_1_com_GD foi para `downloads/versoes_anteriores/v16_1_com_GD/`.
- **Etapa 20 (v16_2 com GD, 07/12/2026): `motivo_restricao.py` / `rodar_motivo_restricao.bat`**, no formato do painel do
  ONS (motivo de restrição por confiabilidade, MWmed). Atribuição EXCLUSIVA por usina, hora e cenário: razão (elétrica =
  g1 do CMO ou estado no lado preso de soma no limite; energética = resto com CMO do SIN ≤ 20; operativa = resto com CMO
  alto) e, na elétrica, o elemento de MAIOR CUSTO que prende a usina: linha/trafo monitorado ≥ 99% separando preços, com a
  barra da usina no mesmo preço (±tol) da ponta barata e no mesmo subsistema (custo = ΔCMO); soma no limite com o estado
  no lado preso (custo = |cmgsuc| × 1000 se a unidade for k$/MW). Sem elemento → "gargalo sem elemento identificado".
  Padrão eólica + solar + GD solar (`--tecnologias todas` para todas). Log mostra a escala dos dois custos; `--prioridade
  circuito|soma` se forem incomparáveis. Saídas SIN, subsistemas, 12 estados + 3 CSVs; slide na apresentação.
  Também na v16_2: `somas_circuitos.py` com permanência sobre todas as horas (sentido sem limite = 0%), portado também
  para `scripts/`; `copiar_caso_local.bat` ignora temporários do SDDP e avisa se houver *.wrk na origem.
- **Conferência automática (08/12/2026): `conferencia.py` / `rodar_conferencia.bat`**, última etapa do `rodar_tudo`
  (21 na v16_2 com GD; 19 na linha sem GD). Compara totais calculados por caminhos diferentes (etapa 1 estados/subsistemas
  = SIN, mensal = horário; recálculo do SIN e do estado que mais verteu relendo um mês do vergnd.bin; etapa 1 x 6 total
  e por tecnologia; etapa 6 x 14 gargalo pelo CMO; etapa 14 partes = total, estados + sem estado = SIN; etapa 9; balanço
  x etapa 6; mapas; etapa 20 x 1 e x 14). OK ≤ 0,5% ou 0,5 GWh; ATENÇÃO ≤ 2%; FALHOU > 2%. Saída
  `resultados_uf\conferencia\conferencia.txt/.csv`. No caso sintético: 40 OK (ATENÇÃO só nas horas, caso de 2 meses).
  Pedido após o usuário perder confiança por eu ter afirmado sem checar que o robocopy marca 1980 nos arquivos em cópia
  (não marca: o arquivo em cópia mostra a hora atual; completo = mesma data do original).
- Cópia em partes: `copiar_caso_local_em_partes.bat` (robocopy /Z) e `copiar_caso_winscp_em_partes.bat`, com
  `copiar_partes.py` (memória em `copiados_winscp.txt`; completo = mesmo tamanho e mesma data da origem). O usuário segue
  com a primeira versão (sem /Z, só tamanho): em queda de energia, apagar o .bin com data diferente da origem e rodar de novo.


## Variante v16_3_1 sem isoladas (11/12/2026)
- Base: `variantes/v16_3_sem_isoladas/scripts` do branch `claude/v16_3-sem-isoladas` (v16_2 com GD + CMO do SIN sem áreas
  isoladas) + saída horária por usina (agrega/`rodar_vertimento_usinas_horario.bat`, como na v16_2) + etapa 20 corrigida.
- Motivo: slide 16 da apresentação 2030 x 2036 mostrava o trafo elevador da UHE Paulo Afonso (PAF3-B/PAF1-1UHE013, 67 MVA,
  barra do gerador radial) como maior restrição (175 MWmed) de eólicas/solares: artefato do casamento só por preço
  (mesmo CMO + mesmo subsistema) e da escolha pelo maior ΔCMO.
- Correção (`motivo_restricao.py`): topologia da rede (dcirc/dtrans em operação + elos CC), busca de pontes (circuitos
  radiais). Linha/trafo só prende a usina se ela está na mesma parte conexa da ponta barata e, se radial, ambas no lado
  de fora (parte menor). Classe nova "capacidade de conexão" = radial com carga do lado de fora ≤ 1 MW (`--carga-conexao`).
  Razões: conexão, confiabilidade com elemento, sem elemento, energética, operativa. Gráficos de conexão em
  `motivo_restricao\conexao`. CSVs novos: `motivo_restricao_usinas.csv` e `motivo_restricao_usinas_por_elemento.csv`.
  Conferência (etapa 21) conta conexão + confiabilidade como razão elétrica e confere a soma das usinas.
- Pacote `downloads/v16_3_1_sem_isoladas/agregacao_uf_v16_3_1_sem_isoladas.zip`. Testado só no caso sintético.
- 11/12 (2ª rodada): módulo comum `rede_conexao.py` (Topologia, ConexaoNoLimite, potencia_por_barra). Etapa 14 ganhou a
  classe "gargalo de conexão" (gargalo_rede_GWh agora é só transmissão; soma dos dois = gargalo antigo); etapa 20 dá
  prioridade à conexão (mesma regra da 14; conferência confere conexão 14 = 20, fechou 1.200,0 = 1.200,0 GWh no teste).
  Novo `conexao_limite_x_potencia.csv` (limite do deck x potência instalada do lado de fora, em 31/12 do ano estudado:
  cadastro base + modificações até a data, ver seção 5; a MMGD entra com a potência dos `mgnd??.dat`).
  Mapas (18, 19), apresentação e conferência com as cinco classes. Limitação: elementos em malha ainda casam por
  preço + mesma parte conexa (sem checar outro elemento no limite no caminho).
- 11/12 (3ª rodada): etapa 20 com ILHA DE PREÇO por hora para elementos em malha (componentes conexas do grafo só com
  circuitos de |ΔCMO| ≤ tol, numpy puro `rede_conexao.componentes`, ~0,7 ms/hora; `--ilha-preco nao` volta ao anterior).
  Não muda classificação, referência, conexão nem totais. No teste sintético: elementos por usina (mediana) 64 → 4;
  "sem elemento identificado" 0,4% → 16,2% (preços sintéticos aleatórios fragmentam as ilhas; conferir no caso real).
- 13/12: etapa 19 (mapas_rede) separa circuitos em REDE (lista pelos MWmed atribuídos na etapa 20, com GD) e CONEXÃO de
  usina (lista pela % de horas no limite, marcada UHE/UTE/REN pela potência atrás; compensador síncrono sem potência
  fica fora); conexão no mapa = quadrado/tracejado; barras com % de GD. A etapa 20 refaz os mapas no fim
  (`--sem-mapas`), e grava `motivo_restricao_gd.csv`. Novo `comparar_versoes.py` + `rodar_comparar_versoes.bat`
  (G = guardar classificação v16_3, C = comparar com v16_3_1, com a GD por classe): no teste 335 OK de 335.
- 13/12 (2): MÊS A MÊS e às 13h/19h (hora 13 = 12h-13h). Etapa 14: acumuladores mês x hora → classificacao_mes_hora.csv,
  vertimento_tecnologia_mes_hora.csv, classificacao_usinas_mes.csv. Etapa 18: mapas por mês (por_mes), às 13h/19h
  (por_mes_hora) e mosaicos 12 meses (*_meses*.png), mesma escala nos 12 meses. Etapa 10: balanco_<grupo>_meses.png e
  balanco_mes_hora_*.csv em por_mes (vertido = ren + hidro, como o balanço anual: o horário da etapa 6 soma os dois).
  Etapa 20: motivo_restricao_elementos_mes_hora.csv; etapa 19: mapas da rede por mês/13h/19h (SIN + 4 estados).
  Apresentação: seção "Mês a mês e às 13h e 19h". Rodar de novo a partir da etapa 10.
- 13/12 (3): HORAS ESCOLHIDAS no rodar_tudo.bat (pergunta "Horas": 19 | 18-22 | 13 18-22; até 4; hora h = (h-1)h–h h;
  faixa com wrap 22-2). `_base.ler_periodos/periodos_do_caso/gravar_periodos`; gravado em resultados_uf\horas_analise.txt
  pelo rodar_etapas (--horas). Etapas 10 (sombreia), 14 (usinas por período, geracao_tecnologia_mes_hora.csv via gergnd,
  coluna dias), 18 (por_mes_hora, por_periodo, mosaicos _<arq>), 19 (por_mes e por_periodo), 20 (por_periodo,
  motivo_restricao_periodos.csv) e etapa 22 NOVA graficos_periodos.py (resultados_uf\periodos\<arq>: resumo_SIN,
  geracao_vertimento_tecnologia_SIN, classificacao_mes_SIN, subsistemas, estados, hidreletricas, resumo_periodo.csv).
  Apresentação: seção "Mês a mês" + uma seção por período.

## Variante v16_3_2 — somas pelo efeito no CMO e gargalo dividido pela causa (14/12/2026)

**Onde está:** fonte em `variantes/v16_3_2/scripts` (scripts auxiliares da sessão em `variantes/v16_3_2/ferramentas`:
atualização da apresentação, validação da decomposição do CMO, diagnósticos, teste com poucos cenários, medição da
tolerância e `build_2036.py`); pacote `downloads/v16_3_2/agregacao_uf_v16_3_2.zip` (78 arquivos, mesmas tabelas de
`downloads/tabelas_PDE2036_Ano2026_corrigido`). No computador do usuário: `C:\Estudo Curtailment\agregacao_uf_v16_3_2`.
Partiu de uma cópia da v16_3_1 (`variantes/v16_3_1_sem_isoladas`, idêntica à local), que não foi alterada.
Caso: `C:\Estudo Curtailment\PDE_2036_Ano_2036`, ano 2036, 100 cenários. Resultados v16_3_2 em `resultados_uf`;
backup da v16_3_1 em `resultados_uf_v16_3_1`.

### Por que (investigação do "gargalo sem elemento identificado", etapa 20, 2.328 GWh em 2036)
- **~1.661 GWh: complexo solar RALTO (PB)** — 15 usinas em 5 barras de 34,5 kV (SLUZI-UFV034, ALT12BUFV034,
  ALTB31UFV034, ALTB11UFV034, ALT12AUFV034). No `cmgbus` o lado de 34,5 kV fica em −10 $/MWh e a RALTO 500 kV no
  preço do sistema; o preço separa entre os pontos ALTT11/ALTT12 do trafo de 3 enrolamentos, num ramo **sem limite
  no deck** (99999); fluxo 0 MW no trafo RALTO–ALTT11 (`transformer_flow`). Não é capacidade (ALTB31: 100 MW atrás de
  400 MW, preso igual). Suspeita: representação do trafo de 3 enrolamentos (ramos RALTO–ALTT11/31 com X = −0,474).
  **A conferir no deck.**
- **~620 GWh: CE, RN, PB, PE e parte do PI** — presos pelas somas EXPNE / NE→SE / NE→IMP / NNSE→SE (em 100% do
  vertimento dessas usinas com barra barata havia uma soma do NE com `cmgsuc` ≠ 0), mas o lado preso das somas era
  formado só pelos **estados das pontas** dos circuitos (EXPNE → BA, PI; NE→SE → BA). Defeito da regra, não do deck.
- **~45 GWh: PI e BA de madrugada** — barra só 1–2 $/MWh abaixo do SIN, nenhuma soma do NE no limite (só MAD→SE e
  XI→MAN); padrão de perdas; efeito da tolerância de 1 $/MWh.
- Tentativas descartadas: lado preso pelo subsistema (com filtro de 25%) — o usuário pediu **nada inventado, só deck
  e resultados**; lado preso pelo corte da rede — as somas não contêm todos os caminhos paralelos (não separam a rede).

### Validação (antes de mudar o pacote)
Despacho DC: B·π = A·Y·m (π = CMO das barras; B = A·Y·Aᵀ com as reatâncias do deck; m = custo marginal dos circuitos
no limite + Σ cmgsuc × coeficiente da soma). Ajustando λ por parte conexa, ν das somas e μ dos circuitos no limite
(≥ 99%) por mínimos quadrados contra o `cmgbus`, em 32 horas de 2036 (8 delas com o CE muito barato e soma do NE no
limite): CMO de 99% das barras reproduzido a menos de 0,1–5 $/MWh; ν ajustado = `cmgsuc` (ex.: EXPNE −357,39 ×
−357,32; NE→SE −455,13 × −455,09 $/MWh). RALTO não é reproduzido (resíduo = o preço inteiro). Resíduo de 0,3–3 $/MWh
no NE crescendo com a distância (CE > RN > PB > PI > MG), padrão de perdas. O SDDP **não gravou** `cmgcir.bin`
(custo marginal dos circuitos) nem `cirflw.bin`.

### O que mudou (arquivos)
- `ptdf_somas.py` (novo): vetor de efeito de cada soma, e_s = B⁺·A·Y·c_s (rede de 1/1 do ano: `circuitos_do_ano`
  + reatâncias de dcirc/dtrans com mcirc/mtrans até a data; coeficientes de `sumcircelements.dat`). **Parcela** da
  soma no CMO da usina = cmgsuc×1000 × (e_s(barra) − e_s(referência)), referência com os mesmos pesos do CMO de
  referência do SIN (carga, sem áreas isoladas). `presas_pela_soma`: preço caiu (> tol), parcela ≤ −tol, maior
  parcela entre as somas e maior que o resto (queda − Σ parcelas das somas). Usa scipy se houver; senão numpy denso
  (~15 s, ~3 GB). Usinas sem barra na rede (6 ren, 5 hid) ou sem cmgsuc: regra antiga por estado.
- `escolha_elemento.py` (novo): `montar_circuitos`, `circuitos_no_limite`, `melhor_circuito` (código da etapa 20
  movido sem mudar a lógica), `Ilhas` (ilha de preço da hora) e `SemRestricao` (separação × perdas).
- `classificacao_vertimento.py` (etapa 14): o gargalo (fora a conexão) é dividido entre **soma** e **rede** pela mesma
  escolha da etapa 20; "soma" só quando o preço caiu (antes: preço não caiu + estado na lista). Grava
  `somas_responsaveis_estados.csv`; regrava `somas_circuitos\resumo_somas.csv/png` (etapa 12) usina a usina.
- `motivo_restricao.py` (etapa 20): usa o módulo comum; o "sem elemento" vira **"separação de preço sem limite no
  deck"** (elemento = circuito de borda da ilha de preço da usina, maior ΔCMO, não está no limite) ou **"diferença de
  preço por perdas (sem separação)"** (usina na ilha de preço principal); razão ONS renomeada "Confiabilidade
  elétrica: sem restrição no limite (separação sem limite no deck ou perdas)".
- `conferencia.py`: checagem D (etapa 6 × 14) = conexão + rede + soma. `LEIAME.txt` e `rodar_tudo.bat` (CRLF) com a
  v16_3_2. **Rodar a partir da etapa 12.**

### Resultados 2036 (v16_3_1 → v16_3_2)
- Etapa 14, SIN renovável: rede 14,6% → 8,6%; soma 1,2% → 6,1%; excesso 83,1% → 84,3%; conexão e operativa iguais.
  Hidrelétrico: rede 33,5% → 30,7%; soma 4,7% → 2,9%; excesso 19,7% → 22,1%; operativa 28,3% → 30,6% (a regra antiga
  marcava como "soma" hidrelétricas de RO com preço igual ao do SIN, pela MAD→SE).
- Por estado (renovável, GWh, rede / soma): RN 307→2 / 0→305; CE 247→1 / 0→246; PI 489→39 / 78→450;
  BA 321→46 / 192→275; PE 23→3 / 0→20; PB 1.741→1.523 (RALTO) / 0→218; MG e GO sem mudança.
- Etapa 20, SIN (GWh): sem elemento 2.328 → 0; sem restrição no limite 1.654 (RALTO 1.522 + perdas 75); elemento
  identificado 1.117 → 1.519; EXPNE 581 → 1.209 (maior elemento); NE→IMP 324 → 18.
- Conferência: 41 OK, 2 ATENÇÃO (já existiam: 8.760 × 8.784 horas; tecnologias dos mapas 0,97%), 0 FALHOU.
- Tempo: etapa 14 ~100 min (antes ~30), etapa 20 ~98 min (antes ~23); memória até ~12 GB. Uma rodada em segundo plano
  foi encerrada por falta de memória; rodar numa janela própria do Windows.

### Apresentação de resultados de 2036
- `C:\Estudo Curtailment\Apresentação Resultados 2036.pptx` (42 slides, editada pelo usuário). Gerada no início por
  `build_2036.py` (não usar mais: recria tudo e apaga as edições). Atualizada com a v16_3_2 por script que só troca
  conteúdo de formas existentes: 40 figuras, tabelas e gráficos nativos (slides 6–10, 12, 14, 16, 18, 23),
  mensagens e notas; slide 8 = "Separação de preço sem limite no deck: complexo solar RALTO (PB)". Backups
  `... - antes das notas.pptx` e `... - antes da v16_3_2.pptx`. Scripts auxiliares em
  `variantes/v16_3_2/ferramentas` (também em `agregacao_uf_v16_3_2\ferramentas\` no computador do usuário).

### Explicações dadas ao usuário nesta etapa
- CMO da barra = valor de 1 MW a mais naquele ponto; barra muito mais barata que o SIN = energia presa. A diferença
  de preço é dividida em parcelas (custo marginal de cada restrição ativa × quanto do MW extra da usina passa por
  ela); a maior parcela é a causa. Exemplo usado: jun/2036, cen. 6, Tianguá II (CE) 6 × MG 455 $/MWh; NE→SE 278,
  NE→IMP 161, resto 10 → soma NE→SE.
- Conexão (trafo/linha só da usina) × rede (linha/trafo da malha ou com carga) × soma de circuitos (limite de
  intercâmbio sobre vários circuitos): trafo pode ser conexão ou rede.
- Tolerância de 1 $/MWh: escolha de modelagem do pacote; o ONS classifica pelo motivo operativo, sem comparar preço
  por barra (o CMO/PLD oficial é por submercado).
- Os 100 cenários são classificados hora a hora e só depois somados (÷ 100).

### Pendências
1. **Tolerância:** medir o vertimento por faixa de diferença de preço (1–2, 2–3, 3–5 $/MWh…; script `tolerancia.py`,
   interrompido por memória no último mês) e decidir entre 1 e ~3 $/MWh (Jupiá/SP e Mascarenhas/MG aparecem presas
   por somas distantes em horas com diferença de 1–3 $/MWh).
2. Conferir no deck o trafo de 3 enrolamentos do complexo RALTO.
3. Cenários secos × úmidos: ENA (`enaf65`) e `inflow` não foram gravados (só .hdr); proxy ou pedir na próxima rodada;
   proposta de a etapa 14 gravar totais por cenário.
4. Script "raio-x" de um momento (mês, cenário, hora).
5. Otimizar as etapas 14 e 20; pedir `cmgcir` e `enaf65` ao SDDP.
6. Títulos dos slides 16 e 18 quebram em duas linhas (já era assim).

## Variante v16_3_3 — raio-x, cada cenário e cada hora, nomes novos e mapas por subsistema (16/12/2026)

**Onde está:** fonte em `variantes/v16_3_3/scripts`; pacote `downloads/v16_3_3/agregacao_uf_v16_3_3.zip` (84 arquivos, com as
tabelas de `downloads/tabelas_PDE2036_Ano2026_corrigido`); no computador do usuário,
`C:\Estudo Curtailment\agregacao_uf_v16_3_3\agregacao_uf`. Partiu da v16_3_2, que não foi alterada (com GD, CMO do SIN sem áreas
isoladas). **O usuário roda; não iniciar rodadas por conta própria. A rodada completa ainda não foi feita.**

### Erro da v16_3_2 corrigido (Madeira)
Jirau e Santo Antônio (RO) saíam como "gargalo de rede"/"separação sem limite", mas a soma **MAD→SE** estava no limite. Regra
nova em `escolha_elemento.py` (`MembrosDasSomas`): se o preço separa num circuito membro de uma soma no limite, com sinal
coerente, a causa é a soma. Teste com 3 cenários (GWh/ano): hidrelétrico rede 10.127 → 1.379 e soma 712 → 9.460; renovável quase
igual. **Os números de rede × soma das hidrelétricas da v16_3_2 (e dos slides 3, 4, 19, 20, 23, 24, 37–40 e 42) não valem.**

### O que mudou
- `classificador.py` (novo): classificação única usada pelas etapas 14, 20, 23 e pelo raio-x.
- `raio_x.py` + `rodar_raio_x.bat` (novos): um mês, dia, hora e cenário, sem média; Hora T = as 24 horas do dia, Cenário T =
  todos os cenários. Não depende da rodada completa, salvo a comparação entre cenários (etapa 23).
- `cenarios_horas.py` (novo, etapa 23) + `rodar_cenarios_horas.bat`: cada cenário e cada hora do dia, momentos críticos, duração
  dos eventos e `tolerancia_faixas.csv`.
- **Tolerância** para restrição elétrica: 3 $/MWh (antes 1); o `rodar_tudo.bat` pergunta 1 ou 3 e grava em
  `resultados_uf\tolerancia_gargalo.txt`. Trocar a tolerância obriga a recomeçar da etapa 6 (automático). O "mesmo preço" entre
  duas barras continua até 1 $/MWh. Teste com 3 cenários: hidrelétrico rede 1.379 → 641 e operativa 10.817 → 11.743 GWh.
- O `rodar_tudo.bat` pergunta também se quer só as médias (M: etapas 1 a 22) ou tudo (até a 23).
- **Nomes** nos gráficos e textos: gargalo → restrição elétrica (por conexão, por rede, por soma de circuitos); excesso →
  restrição energética. Arquivos, pastas e colunas dos CSVs mantêm os nomes antigos. Nas etapas 6, 9, 10 e 11 (duas causas), a
  restrição energética inclui a operativa.
- **Mapas por subsistema do deck** (`subsistemas_mapa.py`; etapas 18, 19 e 20).
- Mapa da rede das hidrelétricas: faltavam 19 usinas ligadas pelas unidades (Jupiá, Belo Monte, Jirau...); corrigido.
- Balanços (etapa 10) sem os números acima das barras.

### Testes
Classificação com a regra nova desligada = v16_3_2 (3 cenários); etapas 14 e 20 antes × depois da troca de nomes idênticas
(1 cenário); mapas com os resultados de 2036; perguntas do `rodar_tudo.bat`. **Não testados:** rodada completa com 100 cenários e
o caso 2030. `variantes/v16_3_3/ferramentas`: teste com poucos cenários e troca de nomes. Os `.bat` precisam de CRLF
(`.gitattributes` da variante).

### Pendências
1. Rodada completa pelo usuário: 2036 a partir da etapa 6; 2030 desde a etapa 1 (os `.bin` de 2030 estão na rede, no X:).
2. Conferir (etapa 21 e `cenarios_horas\conferencia.txt`) e atualizar números, figuras e nomes da apresentação de 2036.
   Cópia com figuras 2, 3, 4 e 19 corrigidas: `Apresentação Resultados 2036 - figuras corrigidas.pptx`.
3. 2026 e 2030 foram rodados com tolerância de 1 $/MWh: usar a mesma nos anos comparados.
4. Trafo de 3 enrolamentos do complexo RALTO (PB); cenários secos × úmidos.

## Variante v16_3_4 — restrição elétrica dupla e ferramentas de um cenário (21 a 23/12/2026)

**Onde está:** fonte em `variantes/v16_3_4/scripts`; pacote `downloads/v16_3_4/agregacao_uf_v16_3_4.zip` (88 arquivos); no
computador do usuário, `C:\Estudo Curtailment\agregacao_uf_v16_3_4\agregacao_uf` (com Git local). Partiu da v16_3_3, que não foi
alterada; as duas ficam lado a lado para o usuário decidir depois. Grava em `<caso>\resultados_uf_v16_3_4`. **O usuário roda;
não iniciar rodadas por conta própria.**

### Regra nova (passo 2)
Conexão primeiro. Depois: efeito da soma S = `cmgsuc` × efeito da soma na barra (ou membro da soma) e efeito da linha R = diferença
de CMO entre as pontas de um circuito no limite. S ≥ 3 e R ≥ 3 → **dupla** (índice 5, cor #b0389a; nos mapas/tabelas de
elementos da etapa 20 o MWh vai para o de maior redução); só S → soma; só R → rede; nenhum → rede sem circuito no limite. Sai a
regra da "metade da queda". `REGRA_DUPLA` em `_base.py` (False = v16_3_3, testado idêntico).

### Outras mudanças
- Etapa 18: GWh (montante) nos mapas de intervalo de horas e `mapas\mapa_periodos.csv`.
- `mapa_cenario.py` + `rodar_mapa_cenario.bat`: mapas de um cenário (mês/ano, dia, horas; estados e subsistemas).
- `elementos_cenario.py` + `rodar_elementos_cenario.bat`: tabela "elementos da rede mês a mês" (como o slide 48) para um
  cenário e uma hora/intervalo, sem média de cenários; usa a opção nova `--cenario` da etapa 20 (`motivo_restricao.py`), que sem
  essa opção funciona como antes. Saída em `resultados_uf_v16_3_4\elementos_cenario\cen<NNN>_<horas>`.
  Conferido: cenário 50, hora 13, junho, NE→SE = 208,07 + 201,11 + 4,44 = 413,6 MW, igual à classificação direta.

### Rodada completa de 2036 (22/12/2026, etapas 14 a 23, horas 14-17 e 18-22)
Renovável 25.040 GWh: conexão 246; rede 1.925; soma 1.452; dupla 74; energética 21.312; operativa 31. Hidrelétrico: conexão 4.638;
rede 918; soma 9.230; dupla 0,3; energética 8.643; operativa 11.270. A v16_3_3 foi rodada com 12-15 e 18-21 (as horas diferem).
Deck: `Apresentação Resultados 2036 - v16_3_4 (13h-17h e 17h-22h) - memoria de calculo.pptx` (100 slides).

### Pendências
1. Decidir entre v16_3_3 e v16_3_4; se as horas 14-17/18-22 não foram intencionais, rodar de novo a partir da etapa 14.
2. Rótulos "dupla" e "operativa" se sobrepõem no funil do pacote (corrigido só no deck).
3. 2030: copiar `resultados_uf` para `resultados_uf_v16_3_4` antes de rodar.

## Variantes v16_3_5 e v16_3_6 — circuito no limite, RALTO, corte sem classe fora e figuras editáveis (25/12/2026)

**Onde está:** fonte em `variantes/v16_3_5/scripts` e `variantes/v16_3_6/scripts`; pacotes em `downloads/v16_3_5` e
`downloads/v16_3_6`. Partiram da v16_3_4, que não foi alterada. Gravam em `resultados_uf_v16_3_5` e `resultados_uf_v16_3_6`.
**O usuário roda; não iniciar rodadas por conta própria.**

### Por que
O usuário viu eólicas do RN com "restrição operativa" no mapa e pediu que todo corte tenha uma causa do deck. Investigação
(2036): nenhuma restrição do deck liga as renováveis a um corte com preço alto (genctr só tem hidro, térmica e bateria; reserva
idem; `ProbFal` = 0; circuitos de conexão sem `OutageProbability` nem contingência). Em 95% do corte "operativa" das eólicas
(10 cenários) havia um circuito monitorado exatamente no limite a 2 ou 3 barras da usina, carregado por ela (PTDF): trafo
MORRO--BA034/BROTAS-BA230, LT GOURO2-BA230/LARANJ-BA230, trafo DELFIN, LT CARCAR-RN230/AMAZON-RN230.

### O que mudou (as duas)
- **Regra do circuito no limite** (`ptdf_circuitos.py`, `classificador.py`): corte renovável operativa → restrição elétrica
  (conexão ou rede) se houver circuito monitorado com fluxo ≥ 99% do limite até 4 barras e PTDF ≥ 0,10 no sentido do fluxo
  (rede DC do deck, referência = pesos do CMO do SIN da hora).
- **Rede sem circuito no limite:** fica só o RALTO (PB; separação nos pontos ALTT do trafo de 3 enrolamentos, ~1.480 GWh em
  2036); os outros casos passam pelo mesmo teste e, sem circuito, saem.
- **Corte fora da classificação:** sai dos mapas, gráficos e apresentações; `classificacao_vertimento/fora_da_classificacao.csv`
  (por usina, mês e motivo) e `classificacao_parametros.txt`; a etapa 21 soma essa parte. Teste com 3 cenários: 8,3 GWh
  (0,05%) na v16_3_5 e 37,6 GWh (0,20%) na v16_3_6. Hidrelétricas não mudam.
- **Figuras editáveis:** toda figura .png sai também em .svg com os textos como texto (PowerPoint: inserir o .svg e
  Converter em Forma).
- Legendas sem classes de total zero; conferência: corrigido erro antigo na soma das tecnologias do mapa (contava a conexão).

### Só na v16_3_5
- Só eólica e solar no vertimento em todo o pacote (`TECS_VERTIMENTO`); textos dizem "eólica e solar"; rodar desde a etapa 1.
- Restrição por conexão das renováveis nas contas e nos CSVs da classificação, mas fora das figuras, mapas e slides, com total
  mostrado sem ela (`OCULTAR_CONEXAO_REN`). As etapas 1 a 13 não separam por tipo (totais com tudo).

### Pendências
1. Rodadas completas pelo usuário (v16_3_5 desde a etapa 1; v16_3_6 desde a 1 ou copiando a v16_3_4 e rodando da 14).
2. RALTO: conferir no deck o trafo de 3 enrolamentos (reatância negativa, fluxo zero); possível erro de dado.
3. Hidrelétricas: a "operativa" deve vir das defluências mínimas (`mntome*.dat`, 160 usinas) e da faixa de Itaipu (`genctr`).
