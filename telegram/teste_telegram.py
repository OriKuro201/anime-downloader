#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script de teste para enviar mensagem pelo Telegram
"""

import requests
import json

# ============================================
# CONFIGURAÇÃO - SUBSTITUA PELOS SEUS DADOS
# ============================================

# Token do seu bot (obtido do @BotFather)
TOKEN = "8826829496:AAGjLeMxWwN641LHd9pAsp9RtwRerS8fASU"

# Seu Chat ID (você precisa descobrir isso - veja instruções abaixo)
CHAT_ID = "8826829496"

# Mensagem de teste
MENSAGEM_TESTE = "🧪 Teste de funcionamento! Se você está vendo isso, o bot está funcionando! ✅"

# ============================================
# COMO DESCOBRIR SEU CHAT ID:
# ============================================
# 1. Envie uma mensagem para seu bot no Telegram
# 2. Acesse no navegador: https://api.telegram.org/bot8826829496:AAGjLeMxWwN641LHd9pAsp9RtwRerS8fASU/getUpdates
# 3. Procure por "chat":{"id":12345678 - esse número é seu CHAT_ID
# 4. Cole o número abaixo na variável CHAT_ID

def descobrir_chat_id():
    """
    Tenta descobrir automaticamente o chat_id
    (só funciona se você já mandou msg pro bot)
    """
    url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
    
    try:
        print("🔍 Tentando descobrir seu Chat ID automaticamente...")
        response = requests.get(url, timeout=10)
        data = response.json()
        
        if data.get("ok") and data.get("result"):
            # Pega o último update
            last_update = data["result"][-1]
            chat_id = last_update["message"]["chat"]["id"]
            print(f"✅ Chat ID encontrado: {chat_id}")
            return str(chat_id)
        else:
            print("❌ Nenhuma mensagem encontrada.")
            print("   Envie uma mensagem para seu bot no Telegram primeiro!")
            return None
            
    except Exception as e:
        print(f"❌ Erro ao tentar descobrir Chat ID: {e}")
        return None

def enviar_mensagem(mensagem=None, chat_id=None):
    """
    Envia uma mensagem pelo Telegram
    """
    if mensagem is None:
        mensagem = MENSAGEM_TESTE
    
    if chat_id is None:
        chat_id = CHAT_ID
    
    # Verifica se o CHAT_ID foi configurado
    if chat_id == "COLOQUE_SEU_CHAT_ID_AQUI" or not chat_id:
        print("❌ ERRO: Você precisa configurar o CHAT_ID!")
        print("   Execute a função descobrir_chat_id() primeiro")
        print("   ou edite o código e coloque manualmente.")
        return False
    
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    
    payload = {
        "chat_id": chat_id,
        "text": mensagem,
        "parse_mode": "HTML"
    }
    
    try:
        print(f"📤 Enviando mensagem para Chat ID: {chat_id}...")
        response = requests.post(url, json=payload, timeout=10)
        
        if response.status_code == 200:
            print("✅ Mensagem enviada com sucesso!")
            print(f"📨 Resposta: {json.dumps(response.json(), indent=2, ensure_ascii=False)}")
            return True
        else:
            print(f"❌ Erro ao enviar mensagem!")
            print(f"   Status Code: {response.status_code}")
            print(f"   Resposta: {response.text}")
            return False
            
    except requests.exceptions.Timeout:
        print("❌ Timeout! A conexão demorou muito.")
        return False
    except Exception as e:
        print(f"❌ Erro: {e}")
        return False

def menu_interativo():
    """
    Menu simples para testar
    """
    print("=" * 50)
    print("🤖 TESTADOR DE BOT DO TELEGRAM")
    print("=" * 50)
    print()
    
    # Tenta descobrir chat_id automaticamente
    chat_id = descobrir_chat_id()
    
    if chat_id:
        print(f"\n💡 Seu Chat ID parece ser: {chat_id}")
        print("Vou usar esse valor para os testes.")
    else:
        chat_id = input("\nDigite seu Chat ID manualmente: ").strip()
    
    while True:
        print("\n" + "=" * 50)
        print("O que você quer fazer?")
        print("1️⃣  Enviar mensagem de teste padrão")
        print("2️⃣  Enviar mensagem personalizada")
        print("3️⃣  Ver informações do bot")
        print("4️⃣  Sair")
        print("=" * 50)
        
        opcao = input("Escolha (1-4): ").strip()
        
        if opcao == "1":
            enviar_mensagem(MENSAGEM_TESTE, chat_id)
            
        elif opcao == "2":
            msg = input("Digite sua mensagem: ")
            enviar_mensagem(msg, chat_id)
            
        elif opcao == "3":
            url = f"https://api.telegram.org/bot{TOKEN}/getMe"
            try:
                resp = requests.get(url, timeout=10)
                print(f"\n📋 Informações do Bot:")
                print(json.dumps(resp.json(), indent=2, ensure_ascii=False))
            except Exception as e:
                print(f"❌ Erro: {e}")
                
        elif opcao == "4":
            print("👋 Até logo!")
            break
        else:
            print("❌ Opção inválida!")

# ============================================
# EXECUÇÃO
# ============================================

if __name__ == "__main__":
    # Se rodar diretamente, inicia o menu interativo
    menu_interativo()
    
    # ALTERNATIVA: Se quiser só enviar direto sem menu,
    # comente a linha acima e descomente as abaixo:
    
    # chat = descobrir_chat_id()
    # if chat:
    #     enviar_mensagem("🎉 Funcionou!", chat)
