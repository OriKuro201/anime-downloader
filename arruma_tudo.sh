#!/bin/bash
# ========================================================
# CORRIGE VIDEOS PARA JELLYFIN - Linux/Ubuntu
# ========================================================

echo "==========================================="
echo "   CORRIGE VIDEOS PARA JELLYFIN"
echo "==========================================="
echo ""
echo "Este script corrige problemas de navegacao"
echo "(voltar pro inicio ao avancar) no Jellyfin"
echo ""
echo ""
echo "MODO DE USO:"
echo ""
echo "1. ARRUMAR UM ARQUIVO ESPECIFICO:"
echo '   ./arruma_tudo.sh "/caminho/para/video.mp4"'
echo ""
echo "2. ARRUMAR TODA UMA PASTA:"
echo '   ./arruma_tudo.sh "/caminho/para/pasta"'
echo ""
echo ""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ -z "$1" ]; then
    echo "ERRO: Nenhum arquivo ou pasta especificado!"
    echo ""
    exit 1
fi

CAMINHO="$1"

if [ ! -e "$CAMINHO" ]; then
    echo "ERRO: Caminho nao encontrado: $CAMINHO"
    echo ""
    exit 1
fi

echo "Processando: $CAMINHO"
echo ""

if [ -d "$CAMINHO" ]; then
    echo "Detectado: PASTA"
    echo "   Corrigindo todos os MP4..."
    echo ""
    python3 "$SCRIPT_DIR/verifica_e_corrige_navegacao.py" "$CAMINHO"
else
    echo "Detectado: ARQUIVO"
    echo "   Corrigindo arquivo..."
    echo ""
    python3 "$SCRIPT_DIR/verifica_e_corrige_navegacao.py" "$CAMINHO"
fi

echo ""
echo "==========================================="
echo "    PROCESSO CONCLUIDO"
echo "==========================================="
echo ""
