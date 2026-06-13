#!/bin/bash
# ========================================================
# Anime Downloader 2 - Inicializador para Linux/Ubuntu
# ========================================================

echo "========================================"
echo "  Anime Downloader 2 - Inicializador"
echo "========================================"
echo ""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Verifica se o venv existe
if [ ! -d "$SCRIPT_DIR/venv" ]; then
    echo "[ERRO] Ambiente virtual não encontrado!"
    echo "Por favor, execute o setup.sh primeiro:"
    echo "  ./setup.sh"
    exit 1
fi

# Ativa o venv
source "$SCRIPT_DIR/venv/bin/activate"

# Verifica se Python está instalado
python3 --version > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "[ERRO] Python não encontrado!"
    echo "Por favor, instale o Python 3.8 ou superior."
    exit 1
fi

# Verifica se yt-dlp está instalado
yt-dlp --version > /dev/null 2>&1
if [ $? -ne 0 ]; then
    echo "[AVISO] yt-dlp não encontrado. Instalando..."
    pip install yt-dlp
fi

echo ""
echo "Escolha uma opção:"
echo "[1] Iniciar Painel Web"
echo "[2] Monitoramento (modo texto)"
echo "[3] Listar Animes"
echo "[4] Bot do Telegram (somente)"
echo "[5] Ajuda"
echo ""

read -p "Opção: " opcao

case "$opcao" in
    1)
        echo ""
        echo "Iniciando painel web..."
        echo "Acesse: http://$(hostname -I | awk '{print $1}'):5000"
        echo ""
        cd "$SCRIPT_DIR" && python3 main.py web
        ;;
    2)
        echo ""
        echo "Iniciando monitoramento..."
        echo "Pressione Ctrl+C para parar"
        echo ""
        cd "$SCRIPT_DIR" && python3 main.py monitor
        ;;
    3)
        echo ""
        cd "$SCRIPT_DIR" && python3 main.py list
        ;;
    4)
        echo ""
        echo "Iniciando bot do Telegram..."
        echo "Pressione Ctrl+C para parar"
        echo ""
        cd "$SCRIPT_DIR" && python3 main.py telegram-bot
        ;;
    5)
        echo ""
        cd "$SCRIPT_DIR" && python3 main.py help
        ;;
    *)
        echo "Opção inválida."
        exit 1
        ;;
esac
