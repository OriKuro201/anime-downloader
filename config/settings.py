"""
Configurações centralizadas do sistema de download de animes.
"""
import os

# Diretórios base
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, 'database')
LOGS_DIR = os.path.join(BASE_DIR, 'logs')
UPLOADS_DIR = os.path.join(BASE_DIR, 'static', 'uploads')

# Pasta de downloads dos animes
# Prioridade: 1) Variável de ambiente DOWNLOADS_DIR  2) Google Drive montado via rclone
# IMPORTANTE: Sempre salva no GDrive montado. Se não estiver montado, o script de correção avisa.
_GDRIVE_PATH = "/DATA/Media/Animes"
if os.environ.get('DOWNLOADS_DIR'):
    DOWNLOADS_DIR = os.environ.get('DOWNLOADS_DIR')
else:
    DOWNLOADS_DIR = _GDRIVE_PATH

# Banco de dados
DATABASE_PATH = os.path.join(DATA_DIR, 'animes.db')

# Configurações de download
MAX_PARALLEL_DOWNLOADS = 1  # Apenas 1 download por vez (melhor estabilidade)
MAX_RETRIES = 1000
DOWNLOAD_TIMEOUT = 30

# Configurações da barra de progresso no terminal
PROGRESS_BAR_WIDTH = 40  # Largura da barra em caracteres
PROGRESS_BAR_CHAR = "█"   # Caractere preenchido
PROGRESS_BAR_EMPTY = "░"  # Caractere vazio
PROGRESS_BAR_COLORS = {
    'baixando': '\033[92m',   # Verde
    'completo': '\033[92m',   # Verde (quando 100%)
    'erro': '\033[91m',       # Vermelho
    'reset': '\033[0m'        # Reset
}

# Headers HTTP padrão
DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
}

# Configurações de monitoramento
DEFAULT_CHECK_INTERVAL_MINUTES = 30

# Configurações do Flask
# Use 0.0.0.0 para permitir acesso externo (necessário em servidor/Ubuntu)
# Em desenvolvimento local, pode usar 127.0.0.1
FLASK_HOST = os.environ.get('FLASK_HOST', '0.0.0.0')
FLASK_PORT = int(os.environ.get('FLASK_PORT', '5000'))
FLASK_DEBUG = os.environ.get('FLASK_DEBUG', 'False').lower() in ('true', '1', 'yes', 'on')
# IMPORTANTE: defina uma secret key segura via variável de ambiente em produção!
FLASK_SECRET_KEY = os.environ.get('FLASK_SECRET_KEY', 'anime-downloader-secret-key-change-in-production')

# Cores para logs/console
class Colors:
    VERDE = '\033[92m'
    AMARELO = '\033[93m'
    AZUL = '\033[94m'
    MAGENTA = '\033[95m'
    VERMELHO = '\033[91m'
    BRANCO = '\033[97m'
    CINZA = '\033[90m'
    CIANO = '\033[96m'
    BOLD = '\033[1m'
    RESET = '\033[0m'

# =============================================================================
# FUNÇÃO UTILITÁRIA - Gera pasta destino padrão no GDrive
# =============================================================================
def gerar_pasta_destino(nome_anime: str, temporada: str) -> str:
    """Gera o caminho padrão de destino para um anime.

    Formato: /DATA/Media/Animes/Nome do Anime/Temporada X
    """
    import re
    base = "/DATA/Media/Animes"
    nome_limpo = re.sub(r'[\\/*?:"<>|]', "", nome_anime).strip()
    if temporada.isdigit():
        temp_str = f"Temporada {int(temporada)}"
    else:
        temp_str = temporada
    return os.path.join(base, nome_limpo, temp_str).replace('\\', '/')


# Sites suportados
SUPPORTED_SITES = {
    'topanimes.net': 'topanimes',
    'animesdigital.org': 'animesdigital',
    'baixaranime2.net': 'baixaranime2',
}

# Tamanho mínimo para vídeos válidos (em MB)
MIN_VIDEO_SIZE_MB = 50

# Timeouts para ffmpeg/ffprobe (aumentar para arquivos em rede/rclone)
FFPROBE_TIMEOUT = 300  # 5 minutos (rclone mount lento para seek)
FFMPEG_TIMEOUT = 1200  # 20 minutos para reparo/copy

# =============================================================================
# CONFIGURAÇÕES WHATSAPP (NOTIFICAÇÕES)
# =============================================================================
# Para receber notificações quando novos episódios são encontrados:
# 
# OPÇÃO 1 - CallMeBot (Recomendado para começar):
#   1. Acesse: https://www.callmebot.com/blog/free-api-whatsapp-messages/
#   2. Salve o número +34 644 32 94 92 nos seus contatos
#   3. Envie: "I allow callmebot to send me messages"
#   4. Anote sua API key e número abaixo
#
# OPÇÃO 2 - Evolution API (Mais robusto):
#   Veja o arquivo whatsapp_notificacoes.py para instruções completas

# Preencha para ativar notificações WhatsApp
WHATSAPP_NOTIFICACOES_ATIVAS = False  # Mude para True para ativar
WHATSAPP_NUMERO = ""  # Seu número com DDD (ex: 5511999999999)
WHATSAPP_API_KEY = ""  # API key do CallMeBot

# Mensagem personalizada (use {anime} e {episodio} como placeholders)
WHATSAPP_MENSAGEM = "🎌 *NOVO EPISÓDIO ENCONTRADO!* 🎌\n\n📺 *Anime:* {anime}\n🎬 *Episódio:* {episodio}\n\n✅ Disponível para download!\n🤖 Anime Downloader Bot"

# =============================================================================
# CONFIGURAÇÕES TELEGRAM (NOTIFICAÇÕES + BOT)
# =============================================================================
# 1. Crie um bot com @BotFather no Telegram e obtenha o token
# 2. Envie uma mensagem para o bot e obtenha seu chat_id via /getUpdates
# 3. Preencha as variáveis abaixo

# Token do bot (obtido do @BotFather). SEM ISSO, notificações NÃO FUNCIONAM!
TELEGRAM_TOKEN = os.environ.get('TELEGRAM_TOKEN', '')

# Seu Chat ID (número, pode ser negativo para grupos)
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '6863408979')

# Ativar notificações automáticas (quando encontra eps e ao final de cada ciclo)
TELEGRAM_NOTIFICACOES_ATIVAS = True

# Ativar bot de comandos (roda em thread separada respondendo a comandos)
TELEGRAM_BOT_ATIVO = True

# =============================================================================
# POLÍTICAS DE EXCLUSÃO APÓS ASSISTIR (JELLYFIN)
# =============================================================================
POLITICA_PENULTIMO = 'penultimo'
POLITICA_ULTIMO = 'ultimo'
POLITICA_ARQUIVAR = 'arquivar'
POLITICA_PADRAO = POLITICA_ULTIMO

# Pasta padrão para arquivamento de episódios assistidos (dentro do GDrive)
# Pode ser sobrescrita por configuração no banco de dados
ARQUIVO_PADRAO_DIR = os.environ.get('ARQUIVO_PADRAO_DIR', '/DATA/Media/Arquivo')

# =============================================================================
# CONFIGURAÇÕES ANILIST (OAuth + Favoritos)
# =============================================================================
# 1. Crie um app em https://anilist.co/settings/developer
# 2. Configure o Redirect URI para: http://seu-ip:5000/auth/anilist/callback
# 3. Preencha o Client ID abaixo (ou via variável de ambiente ANILIST_CLIENT_ID)

ANILIST_CLIENT_ID = os.environ.get('ANILIST_CLIENT_ID', '')
ANILIST_REDIRECT_URI = os.environ.get('ANILIST_REDIRECT_URI', f'http://{FLASK_HOST}:{FLASK_PORT}/auth/anilist/callback')
