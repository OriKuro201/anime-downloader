# 🤖 Bot do Telegram - Anime Downloader

## Como ativar

1. **Criar o bot:**
   - No Telegram, procure por `@BotFather`
   - Envie `/newbot` e siga as instruções
   - Anote o **token** fornecido

2. **Obter seu Chat ID:**
   - Envie uma mensagem para seu bot no Telegram
   - Acesse no navegador: `https://api.telegram.org/bot<TOKEN>/getUpdates`
   - Procure por `"chat":{"id":12345678` — esse número é seu **Chat ID**

3. **Configurar no projeto:**
   - Edite `config/settings.py`:
     ```python
     TELEGRAM_TOKEN = "123456:ABC..."
     TELEGRAM_CHAT_ID = "12345678"
     TELEGRAM_NOTIFICACOES_ATIVAS = True   # notificações automáticas
     TELEGRAM_BOT_ATIVO = True             # bot de comandos
     ```

## Comandos do Bot

| Comando | O que faz |
|---------|-----------|
| `/start` ou `/ajuda` | Lista todos os comandos disponíveis |
| `/iniciar` | Inicia o monitoramento automático (igual botão "Iniciar Monitoramento" do painel) |
| `/parar` | Para o monitoramento automático |
| `/verificar` | Executa uma verificação manual agora (procura novos episódios) |
| `/status` | Mostra se o monitoramento está rodando, porta do painel, etc. |
| `/animes` | Lista todos os animes cadastrados com ID, nome e status |
| `/pesquisar <nome>` | Pesquisa anime por nome (ex: `/pesquisar one piece`) |
| `/eps <id>` | Mostra episódios de um anime (ex: `/eps 1`) |
| `/stats` | Estatísticas gerais: total de animes, eps completos, baixando, erros |
| `/logs` | Últimos 10 logs do sistema (info, warning, error) |
| `/ultimos` | Últimos episódios baixados recentemente |

## Notificações automáticas

Quando o monitoramento está rodando, você recebe:

- **🎌 Novo Episódio Encontrado:**
  - Foto do anime (capa cadastrada no painel)
  - Nome do anime e número do episódio
  - Link para a página do episódio (se disponível)

- **📊 Resumo do Ciclo (a cada 30 min):**
  - Quantos animes foram verificados
  - Quantos episódios novos foram encontrados
  - Quantos foram baixados
  - Tempo de duração do ciclo

## Como usar

### Modo 1 - Junto com o painel web (recomendado)
```bash
python3 main.py
```
O bot já inicia automaticamente junto com o servidor web.

### Modo 2 - Somente o bot (sem painel web)
```bash
python3 main.py telegram-bot
```

### Modo 3 - Monitoramento + bot (CLI)
```bash
python3 main.py monitor
```

> ⚠️ O bot roda em uma **thread separada**, então não interfere nos downloads.

## Segurança

- Apenas o `TELEGRAM_CHAT_ID` configurado pode interagir com o bot
- Outros usuários que tentarem comandos receberão "🚫 Não autorizado."
- Nunca compartilhe seu token do bot em lugares públicos!

## Dicas

- Use `/pesquisar` para encontrar o ID de um anime, depois `/eps <id>` para ver detalhes
- Se a foto não aparecer na notificação, verifique se a capa está cadastrada no painel web
- O bot responde mesmo se o painel web estiver rodando (eles trabalham juntos)
