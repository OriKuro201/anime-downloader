#!/bin/bash
# ========================================================
# Setup - Anime Downloader para Ubuntu Server
# ========================================================
# Este script instala todas as dependências necessárias
# para rodar o Anime Downloader no Ubuntu Server
# Usa VENV (virtual environment) para evitar o erro PEP 668
#
# IMPORTANTE: Execute este script DENTRO da pasta do projeto local
# (ex: /home/carlos/anime-downloader/)
# NAO execute de dentro do Google Drive montado via rclone.
# Se o venv falhar por falta de permissão, copie a pasta de /tmp para /home/carlos:
#   cp -r "/tmp/Baixador de Animes - Ubuntu" "/home/carlos/anime-downloader"
#   cd "/home/carlos/anime-downloader" && bash setup.sh

set -e

echo "=========================================="
echo "  ANIME DOWNLOADER - Setup Ubuntu Server"
echo "=========================================="
echo ""

# Detecta diretório do script (funciona com espaços no nome)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "[INFO] Pasta do projeto: $SCRIPT_DIR"
echo "[INFO] Downloads serão salvos em: /mnt/gdrive/Dragflix/Lançamentos atuais"
echo ""

# Aviso se estiver rodando de /tmp (pode dar erro de permissão no venv)
if [[ "$SCRIPT_DIR" == /tmp/* ]]; then
    echo "⚠️  AVISO: Você está rodando de /tmp."
    echo "    O /tmp pode ter permissões restritas e o venv pode falhar."
    echo "    Recomendado: copie a pasta para /home/carlos antes de continuar:"
    echo ""
    echo "    cp -r \"$SCRIPT_DIR\" \"/home/carlos/anime-downloader\""
    echo "    cd \"/home/carlos/anime-downloader\""
    echo "    bash setup.sh"
    echo ""
    read -p "Deseja continuar mesmo assim? (s/N): " resposta
    if [[ "$resposta" != "s" && "$resposta" != "S" ]]; then
        echo "Cancelado. Mova a pasta e tente novamente."
        exit 1
    fi
    echo ""
fi

echo "[1/7] Atualizando pacotes do sistema..."
sudo apt update && sudo apt upgrade -y

echo ""
echo "[2/7] Instalando dependências do sistema..."
sudo apt install -y \
    python3 \
    python3-pip \
    python3-venv \
    ffmpeg \
    curl \
    wget \
    git \
    sqlite3 \
    libsqlite3-dev

echo ""
echo "[3/7] Verificando instalação do Python..."
python3 --version
pip3 --version
ffmpeg -version | head -1

echo ""
echo "[4/7] Criando ambiente virtual (venv)..."
VENV_DIR="$SCRIPT_DIR/venv"
python3 -m venv "$VENV_DIR"
source "$VENV_DIR/bin/activate"

echo ""
echo "[5/7] Instalando dependências Python no venv..."
pip install --upgrade pip
pip install -r "$SCRIPT_DIR/requirements.txt"

echo ""
echo "[6/7] Instalando yt-dlp no venv..."
pip install -U yt-dlp

echo ""
echo "[7/7] Criando diretórios necessárias..."
mkdir -p "$SCRIPT_DIR/downloads"
mkdir -p "$SCRIPT_DIR/logs"
mkdir -p "$SCRIPT_DIR/database"
mkdir -p "$SCRIPT_DIR/static/uploads"

echo ""
echo "=========================================="
echo "  INSTALAÇÃO CONCLUÍDA!"
echo "=========================================="
echo ""
echo "IMPORTANTE: O venv foi criado em: $VENV_DIR"
echo ""
echo "Para rodar manualmente:"
echo "  cd \"$SCRIPT_DIR\" && source venv/bin/activate && python3 main.py web"
echo ""
echo "Para instalar como serviço 24/7 (recomendado):"
echo "  sudo bash install-service.sh"
echo ""
echo "Acesse: http://$(hostname -I | awk '{print $1}'):5000"
echo "=========================================="
