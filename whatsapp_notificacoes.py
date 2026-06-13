"""
NOTIFICAÇÕES WHATSAPP - GUIA DE IMPLEMENTAÇÃO
==============================================

Este arquivo explica 3 formas de enviar notificações de novos episódios via WhatsApp.

================================================================================
OPÇÃO 1: CallMeBot (RECOMENDADO PARA COMEÇAR)
================================================================================

✅ VANTAGENS:
   - Gratuito
   - Muito simples (apenas uma requisição HTTP)
   - Não precisa manter programa rodando em background
   - Funciona imediatamente

❌ DESVANTAGENS:
   - Limite de ~50 mensagens por dia
   - Número precisa estar salvo nos contatos do destinatário
   - Mensagens vêm de um número estrangeiro (UK)

📋 PASSO A PASSO PARA CONFIGURAR:

1. Acesse: https://www.callmebot.com/blog/free-api-whatsapp-messages/

2. Salve o número +34 644 32 94 92 nos seus contatos do celular
   (Nome sugerido: "CallMeBot" ou "Anime Bot")

3. No WhatsApp, envie esta mensagem EXATA para o número:
      I allow callmebot to send me messages
   
   (Ou em português, mas o inglês é mais confiável)

4. Você receberá uma mensagem com sua API Key (número tipo: 1234567)
   Guarde essa API Key!

5. Pronto! Agora pode enviar mensagens via código.

💻 CÓDIGO PYTHON:

import requests
import urllib.parse

def notificar_whatsapp_callmebot(anime_nome, ep_numero, api_key, seu_numero):
    '''
    Envia notificação de novo episódio via CallMeBot
    
    Args:
        anime_nome: Nome do anime
        ep_numero: Número do episódio
        api_key: Sua API key do CallMeBot
        seu_numero: Seu número com DDD (ex: 5511999999999)
    '''
    mensagem = f"🎌 *NOVO EPISÓDIO ENCONTRADO!*\n\n"
    mensagem += f"📺 Anime: {anime_nome}\n"
    mensagem += f"🎬 Episódio: {ep_numero}\n\n"
    mensagem += f"✅ Já está disponível para download!"
    
    # Codifica a mensagem para URL
    mensagem_codificada = urllib.parse.quote(mensagem)
    
    url = f"https://api.callmebot.com/whatsapp.php?phone={seu_numero}&text={mensagem_codificada}&apikey={api_key}"
    
    try:
        response = requests.get(url, timeout=30)
        if response.status_code == 200:
            print(f"[WhatsApp] Notificação enviada com sucesso!")
            return True
        else:
            print(f"[WhatsApp] Erro ao enviar: {response.text}")
            return False
    except Exception as e:
        print(f"[WhatsApp] Erro: {e}")
        return False


# EXEMPLO DE USO:
# notificar_whatsapp_callmebot(
#     "Yomi no Tsugai", 
#     "11", 
#     api_key="1234567",
#     seu_numero="5511999999999"
# )


================================================================================
OPÇÃO 2: Evolution API (MELHOR PARA USO CONTÍNUO)
================================================================================

✅ VANTAGENS:
   - Não tem limite de mensagens
   - Usa seu próprio número do WhatsApp
   - Mais profissional
   - Pode enviar para múltiplos números

❌ DESVANTAGENS:
   - Precisa instalar e manter rodando
   - Precisa conectar via QR code
   - Requer Docker ou Node.js

📋 PASSO A PASSO PARA INSTALAR:

1. Instale o Docker Desktop:
   https://www.docker.com/products/docker-desktop

2. Crie uma pasta para o Evolution API

3. Crie um arquivo docker-compose.yml com este conteúdo:

```yaml
version: '3'
services:
  evolution-api:
    image: atendai/evolution-api:latest
    ports:
      - "8080:8080"
    environment:
      - SERVER_TYPE=http
      - PORT=8080
      - AUTHENTICATION_TYPE=apikey
      - AUTHENTICATION_API_KEY=sua-chave-secreta-aqui
    volumes:
      - ./evolution:/evolution
    restart: always
```

4. Execute no terminal:
   docker-compose up -d

5. Acesse http://localhost:8080 no navegador

6. Clique em "Manager" e depois "Create Instance"
   - Dê um nome (ex: "AnimeBot")
   - Escolha "whatsapp" como provedor

7. Escaneie o QR code com seu WhatsApp
   (Configurações > Aparelhos Conectados)

8. Anote a URL da API: http://localhost:8080/message/sendText/nome-da-instancia

💻 CÓDIGO PYTHON:

import requests

def notificar_whatsapp_evolution(anime_nome, ep_numero, api_key, seu_numero):
    '''
    Envia notificação usando Evolution API (rodando localmente)
    
    Args:
        anime_nome: Nome do anime
        ep_numero: Número do episódio
        api_key: Chave configurada no docker-compose
        seu_numero: Número com DDD (ex: 5511999999999)
    '''
    url = "http://localhost:8080/message/sendText/AnimeBot"
    
    headers = {
        "apikey": api_key,
        "Content-Type": "application/json"
    }
    
    data = {
        "number": seu_numero,
        "text": f"🎌 NOVO EPISÓDIO!\n\n📺 {anime_nome}\n🎬 Ep {ep_numero}",
        "delay": 1200
    }
    
    try:
        response = requests.post(url, json=data, headers=headers, timeout=30)
        return response.status_code == 200
    except Exception as e:
        print(f"[WhatsApp] Erro: {e}")
        return False


================================================================================
OPÇÃO 3: WhatsApp Business API (OFICIAL META)
================================================================================

✅ VANTAGENS:
   - Oficial do WhatsApp
   - Muito confiável
   - Badge de "Business"

❌ DESVANTAGENS:
   - Pago após limite gratuito
   - Processo burocrático de aprovação
   - Requer verificação de empresa

📋 PASSO A PASSO:

1. Crie uma conta em: https://business.facebook.com/

2. Acesse: https://developers.facebook.com/

3. Crie um aplicativo do tipo "Business"

4. Adicione o produto "WhatsApp Business API"

5. Complete a verificação de empresa (CNPJ, site, etc)

6. Configure um número de telefone

7. Use a API com as credenciais geradas

💻 CÓDIGO PYTHON (simplificado):

import requests

def notificar_whatsapp_meta(anime_nome, ep_numero, access_token, phone_number_id, seu_numero):
    url = f"https://graph.facebook.com/v18.0/{phone_number_id}/messages"
    
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }
    
    data = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": seu_numero,
        "type": "text",
        "text": {
            "body": f"🎌 Novo episódio: {anime_nome} - Ep {ep_numero}"
        }
    }
    
    response = requests.post(url, json=data, headers=headers)
    return response.status_code == 200


================================================================================
RECOMENDAÇÃO FINAL
================================================================================

🥇 PARA TESTAR HOJE: Use CallMeBot
   - Leva 5 minutos para configurar
   - Funciona imediatamente
   - Perfeito para testar o sistema

🥈 PARA USAR SEMANAS/MESES: Use Evolution API
   - Melhor experiência
   - Usa seu próprio número
   - Mais confiável longo prazo

🥉 PARA PRODUÇÃO PROFISSIONAL: Use Meta API
   - Apenas se for um serviço comercial
   - Muito burocrático para uso pessoal

================================================================================
"""

# Exemplo pronto para usar (CallMeBot):
import requests
import urllib.parse

def notificar_novo_episodio(anime_nome, ep_numero, api_key, seu_numero):
    """
    Função pronta para enviar notificação de novo episódio
    
    COMO USAR:
    1. Configure sua API key e número abaixo
    2. Chame esta função quando encontrar novo episódio
    """
    mensagem = f"🎌 *NOVO EPISÓDIO ENCONTRADO!* 🎌\n\n"
    mensagem += f"📺 *Anime:* {anime_nome}\n"
    mensagem += f"🎬 *Episódio:* {ep_numero}\n\n"
    mensagem += f"⬇️ *Status:* Disponível para download\n\n"
    mensagem += f"🤖 _Anime Downloader Bot_"
    
    mensagem_codificada = urllib.parse.quote(mensagem)
    
    url = f"https://api.callmebot.com/whatsapp.php?phone={seu_numero}&text={mensagem_codificada}&apikey={api_key}"
    
    try:
        response = requests.get(url, timeout=30)
        if "Message queued" in response.text or response.status_code == 200:
            print(f"[WhatsApp] ✓ Notificação enviada para {seu_numero}")
            return True
        else:
            print(f"[WhatsApp] ✗ Erro: {response.text}")
            return False
    except Exception as e:
        print(f"[WhatsApp] ✗ Erro na conexão: {e}")
        return False


# CONFIGURAÇÃO - PREENCHA AQUI:
MEU_NUMERO = "5511999999999"  # Seu número com DDD (55 = Brasil)
MINHA_API_KEY = "1234567"      # Sua API key do CallMeBot

# EXEMPLO:
# notificar_novo_episodio("Yomi no Tsugai", "11", MINHA_API_KEY, MEU_NUMERO)
