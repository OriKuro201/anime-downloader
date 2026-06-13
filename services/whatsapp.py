"""
Módulo de notificações WhatsApp.
Envia alertas quando novos episódios são encontrados.
"""
import requests
import urllib.parse
from config.settings import (
    WHATSAPP_NOTIFICACOES_ATIVAS,
    WHATSAPP_NUMERO,
    WHATSAPP_API_KEY,
    WHATSAPP_MENSAGEM
)


def notificar_novo_episodio(anime_nome: str, ep_numero: int) -> bool:
    """
    Envia notificação WhatsApp quando um novo episódio é encontrado.
    
    Usa CallMeBot API (mais simples e gratuito).
    
    Args:
        anime_nome: Nome do anime
        ep_numero: Número do episódio encontrado
        
    Returns:
        True se enviado com sucesso, False caso contrário
    """
    # Verifica se notificações estão ativadas e configuradas
    if not WHATSAPP_NOTIFICACOES_ATIVAS:
        return False
    
    if not WHATSAPP_NUMERO or not WHATSAPP_API_KEY:
        print("[WhatsApp] ⚠ Notificações ativas mas número/API key não configurados")
        print("[WhatsApp] ℹ Configure em config/settings.py")
        return False
    
    try:
        # Prepara a mensagem
        mensagem = WHATSAPP_MENSAGEM.format(
            anime=anime_nome,
            episodio=ep_numero
        )
        
        # Codifica para URL
        mensagem_codificada = urllib.parse.quote(mensagem)
        
        # Monta a URL
        url = (
            f"https://api.callmebot.com/whatsapp.php?"
            f"phone={WHATSAPP_NUMERO}&"
            f"text={mensagem_codificada}&"
            f"apikey={WHATSAPP_API_KEY}"
        )
        
        # Envia a notificação
        response = requests.get(url, timeout=30)
        
        # Verifica resposta
        if response.status_code == 200:
            if "Message queued" in response.text or "sent" in response.text.lower():
                print(f"[WhatsApp] ✓ Notificação enviada: {anime_nome} Ep {ep_numero}")
                return True
            else:
                print(f"[WhatsApp] ⚠ Resposta inesperada: {response.text[:100]}")
                return False
        else:
            print(f"[WhatsApp] ✗ Erro HTTP {response.status_code}: {response.text[:100]}")
            return False
            
    except requests.exceptions.Timeout:
        print("[WhatsApp] ✗ Timeout ao enviar mensagem")
        return False
    except requests.exceptions.ConnectionError:
        print("[WhatsApp] ✗ Erro de conexão (verifique sua internet)")
        return False
    except Exception as e:
        print(f"[WhatsApp] ✗ Erro: {e}")
        return False


def notificar_download_concluido(anime_nome: str, ep_numero: int, tamanho_mb: float) -> bool:
    """
    Envia notificação quando um download é concluído.
    
    Args:
        anime_nome: Nome do anime
        ep_numero: Número do episódio
        tamanho_mb: Tamanho do arquivo em MB
        
    Returns:
        True se enviado com sucesso, False caso contrário
    """
    if not WHATSAPP_NOTIFICACOES_ATIVAS:
        return False
    
    if not WHATSAPP_NUMERO or not WHATSAPP_API_KEY:
        return False
    
    try:
        mensagem = (
            f"✅ *DOWNLOAD CONCLUÍDO!* ✅\n\n"
            f"📺 {anime_nome}\n"
            f"🎬 Episódio {ep_numero}\n"
            f"💾 Tamanho: {tamanho_mb:.1f} MB\n\n"
            f"🎉 Pronto para assistir!"
        )
        
        mensagem_codificada = urllib.parse.quote(mensagem)
        
        url = (
            f"https://api.callmebot.com/whatsapp.php?"
            f"phone={WHATSAPP_NUMERO}&"
            f"text={mensagem_codificada}&"
            f"apikey={WHATSAPP_API_KEY}"
        )
        
        response = requests.get(url, timeout=30)
        return response.status_code == 200 and ("Message queued" in response.text or "sent" in response.text.lower())
        
    except Exception as e:
        print(f"[WhatsApp] Erro ao notificar download concluído: {e}")
        return False
