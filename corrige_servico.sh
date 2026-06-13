#!/bin/bash
# ========================================================
# Script COMPLETO de Correção para o Anime Downloader
# Rode no Ubuntu Server como root (sudo)
# ========================================================

set -e

PROJECT_DIR="/home/carlos/anime-downloader"
VENV_DIR="$PROJECT_DIR/venv"
VENV_PYTHON="$VENV_DIR/bin/python3"
VENV_PIP="$VENV_DIR/bin/pip"
SERVICE_FILE="/etc/systemd/system/anime-downloader.service"

echo "=========================================="
echo "  CORREÇÃO COMPLETA DO ANIME DOWNLOADER"
echo "=========================================="

# 1. Verifica diretório do projeto
if [ ! -d "$PROJECT_DIR" ]; then
    echo "[ERRO] Diretório do projeto não encontrado: $PROJECT_DIR"
    echo "Ajuste a variável PROJECT_DIR no início deste script."
    exit 1
fi

cd "$PROJECT_DIR"

# Detecta usuário real (quem rodou sudo, ou carlos como padrão)
REAL_USER=${SUDO_USER:-$USER}
if [ -z "$REAL_USER" ] || [ "$REAL_USER" = "root" ]; then
    REAL_USER="carlos"
fi

echo ""
echo "[0/7] Corrigindo permissões do projeto (owner: $REAL_USER)..."
chown -R "$REAL_USER:$REAL_USER" "$PROJECT_DIR"
chmod -R u+rwX "$PROJECT_DIR"
echo "    [OK] Permissões corrigidas."

# 2. Verifica/Cria venv
if [ ! -f "$VENV_PYTHON" ]; then
    echo ""
    echo "[AVISO] venv não encontrado ou inválido."
    echo "        Recriando venv do zero..."
    rm -rf "$VENV_DIR"
    su - "$REAL_USER" -c "cd '$PROJECT_DIR' && python3 -m venv venv"
    if [ ! -f "$VENV_PYTHON" ]; then
        echo "[ERRO] Falha ao criar venv. Verifique se python3-venv está instalado:"
        echo "       sudo apt install python3-venv python3-full -y"
        exit 1
    fi
    echo "    [OK] venv recriado."
fi

echo ""
echo "[1/7] Atualizando dependências no venv..."
"$VENV_PIP" install --upgrade pip
"$VENV_PIP" install --upgrade -r "$PROJECT_DIR/requirements.txt" 2>/dev/null || true
"$VENV_PIP" install --upgrade yt-dlp requests beautifulsoup4 flask 2>/dev/null || true
YT_VERSION=$("$VENV_PYTHON" -m yt_dlp --version 2>/dev/null || echo "desconhecido")
echo "    yt-dlp versão: $YT_VERSION"

# 3. Corrige banco de dados
echo ""
echo "[2/7] Corrigindo banco de dados (paths, órfãos, estatísticas)..."
"$VENV_PYTHON" "$PROJECT_DIR/corrige_banco.py"

# 4. Instala/Corrige o serviço systemd
echo ""
echo "[3/7] Instalando serviço systemd..."

cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Anime Downloader - Sistema de Download de Animes
After=network.target

[Service]
Type=simple
User=$REAL_USER
WorkingDirectory=$PROJECT_DIR
ExecStart=$VENV_PYTHON $PROJECT_DIR/main.py web
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=anime-downloader

Environment="PATH=$PROJECT_DIR/venv/bin:/usr/local/bin:/usr/bin:/bin"
Environment="FLASK_HOST=0.0.0.0"
Environment="FLASK_PORT=5000"
Environment="FLASK_DEBUG=False"
Environment="DOWNLOADS_DIR=/mnt/gdrive/Dragflix/Lançamentos atuais"
Environment="FLASK_SECRET_KEY=anime-downloader-secret-key-change-in-production"

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable anime-downloader

echo "    [OK] Serviço instalado em $SERVICE_FILE"

# 5. Verifica rclone / GDrive
echo ""
echo "[4/7] Verificando montagem do rclone..."
MOUNT_POINT="/mnt/gdrive"
if mount | grep -q "rclone.*$MOUNT_POINT\|$MOUNT_POINT.*fuse"; then
    echo "    [OK] rclone está montado em $MOUNT_POINT"
else
    echo "    [AVISO] rclone NÃO está montado em $MOUNT_POINT"
    echo "            Os downloads irão para o path do GDrive, mas falharão"
    echo "            se não estiver montado."
    echo ""
    echo "    Para montar manualmente:"
    echo "      rclone mount gdrive: $MOUNT_POINT --daemon --allow-other --vfs-cache-mode writes"
    echo ""
    read -p "    Deseja tentar montar agora? (s/N): " try_mount
    if [[ "$try_mount" == "s" || "$try_mount" == "S" ]]; then
        rclone mount gdrive: "$MOUNT_POINT" --daemon --allow-other --vfs-cache-mode writes || true
        if mount | grep -q "$MOUNT_POINT"; then
            echo "    [OK] Montado com sucesso!"
        else
            echo "    [AVISO] Falha ao montar. Verifique se o rclone está configurado."
        fi
    fi
fi

# 6. Verifica ffmpeg e outras dependências
echo ""
echo "[5/7] Verificando dependências do sistema..."
if command -v ffmpeg &> /dev/null; then
    echo "    [OK] ffmpeg: $(ffmpeg -version | head -1 | cut -d' ' -f3)"
else
    echo "    [ERRO] ffmpeg não encontrado! Instale: sudo apt install ffmpeg"
fi

# 7. Verifica conectividade com os sites
echo ""
echo "[6/7] Verificando sites de anime..."
for site in topanimes.net animesdigital.org baixaranime2.net; do
    status=$(curl -s --max-time 10 -o /dev/null -w "%{http_code}" "https://$site" || echo "000")
    if [ "$status" = "200" ]; then
        echo "    [OK] $site (HTTP 200)"
    else
        echo "    [AVISO] $site respondeu HTTP $status"
    fi
done

# 8. Inicia o serviço
echo ""
echo "[7/7] Iniciando serviço..."
systemctl restart anime-downloader
sleep 2
systemctl status anime-downloader --no-pager -n 5 || true

echo ""
echo "=========================================="
echo "  CORREÇÃO CONCLUÍDA!"
echo "=========================================="
echo ""
echo "Comandos úteis:"
echo "  sudo systemctl status anime-downloader"
echo "  sudo journalctl -u anime-downloader -n 50 --no-pager"
echo "  curl http://localhost:5000/api/health"
echo ""
echo "Acesse o painel: http://$(hostname -I | awk '{print $1}'):5000"
echo ""
