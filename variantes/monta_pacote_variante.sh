#!/bin/bash
# Monta o pacote aberto (agregacao_uf/) de uma variante: .py, .bat, LEIAME, mapa e as tabelas corrigidas.
# Uso: bash variantes/monta_pacote_variante.sh v16_com_GD
set -e
V=$1; R=$(cd "$(dirname "$0")/.." && pwd); SRC=$R/variantes/$V/scripts; TAB=$R/downloads/tabelas_PDE2036_Ano2026_corrigido
OUT=$R/downloads/$V; TMP=$(mktemp -d)
mkdir -p $TMP/agregacao_uf $OUT
cp $SRC/*.py $SRC/*.bat $SRC/LEIAME.txt $SRC/mapa_uf.json $TMP/agregacao_uf/
for t in barras_uf usinas_renovaveis_uf conexoes_usinas_uf limites_uf cargas_uf resumo_uf; do cp $TAB/$t.csv $TMP/agregacao_uf/; done
rm -f $OUT/agregacao_uf_$V.zip
(cd $TMP && zip -qr -X $OUT/agregacao_uf_$V.zip agregacao_uf)
rm -rf $TMP
unzip -l $OUT/agregacao_uf_$V.zip | tail -1
