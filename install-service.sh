#!/bin/bash
# ========================================================
# Instala o Anime Downloader como serviço systemd
# ========================================================
# Este script detecta automaticamente o usuário e caminho
# e instala o serviço no sistema.
# O venv DEVE estar dentro da pasta do projeto (criado pelo setup.sh).

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CURRENT_USER=$(whoami)
PYTHON_PATH="$SCRIPT_DIR/venv/bin/python3"

SERVICE_NAME="anime-downloader"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

echo "=========================================="
echo "  Instalador do serviço systemd"
echo "=========================================="
echo ""
echo "Detectado:"
echo "  Usuário: $CURRENT_USER"
echo "  Python:  $PYTHON_PATH"
echo "  Pasta:   $SCRIPT_DIR"
echo ""

# Verifica se o venv existe
if [ ! -f "$PYTHON_PATH" ]; then
    echo "[ERRO] Python do venv não encontrado: $PYTHON_PATH"
    echo "Execute o setup.sh primeiro:"
    echo "  bash setup.sh"
    exit 1
fi

# Verifica se está rodando como root (necessário para systemctl)
if [ "$EUID" -ne 0 ]; then
    echo "Este script precisa ser executado com sudo."
    echo "Execute: sudo bash install-service.sh"
    exit 1
fi

# Gera uma secret key aleatória se não estiver definida
if [ -z "$FLASK_SECRET_KEY" ]; then
    SECRET_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    echo "[INFO] FLASK_SECRET_KEY não definida. Gerando automaticamente..."
else
    SECRET_KEY="$FLASK_SECRET_KEY"
fi

echo "[INFO] Criando arquivo de serviço em $SERVICE_FILE..."

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Anime Downloader - Sistema de Download de Animes
After=network.target

[Service]
Type=simple
User=$CURRENT_USER
WorkingDirectory=$SCRIPT_DIR
ExecStart="$PYTHON_PATH" "$SCRIPT_DIR/main.py" web
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=anime-downloader

# Variáveis de ambiente
Environment="FLASK_HOST=0.0.0.0"
Environment="FLASK_PORT=5000"
Environment="FLASK_DEBUG=False"
Environment="FLASK_SECRET_KEY=$SECRET_KEY"

[Install]
WantedBy=multi-user.target
EOF

echo "[INFO] Recarregando systemd..."
systemctl daemon-reload

echo "[INFO] Habilitando serviço para iniciar no boot..."
systemctl enable "$SERVICE_NAME"

echo "[INFO] Iniciando serviço..."
systemctl start "$SERVICE_NAME"

echo ""
echo "=========================================="
echo "  SERVIÇO INSTALADO E INICIADO!"
echo "=========================================="
echo ""
echo "Comandos úteis:"
echo "  sudo systemctl start $SERVICE_NAME    # Iniciar agora"
echo "  sudo systemctl stop $SERVICE_NAME     # Parar"
echo "  sudo systemctl restart $SERVICE_NAME  # Reiniciar"
echo "  sudo systemctl status $SERVICE_NAME   # Ver status"
echo "  sudo journalctl -u $SERVICE_NAME -f   # Ver logs em tempo real"
echo ""
echo "Acesse o painel web em:"
echo "  http://$(hostname -I | awk '{print $1}'):5000"
echo ""
echo "=========================================="
