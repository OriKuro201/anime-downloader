# 🐧 Anime Downloader - Guia de Instalação no Ubuntu Server

Este documento descreve como instalar e configurar o **Anime Downloader** em um servidor Ubuntu (ou qualquer Linux) para rodar 24/7 como serviço, com integração ao Jellyfin.

---

## 📋 Índice

1. [O que foi adaptado](#o-que-foi-adaptado)
2. [Requisitos](#requisitos)
3. [Instalação rápida (setup.sh)](#instalação-rápida)
4. [Instalação manual passo a passo](#instalação-manual)
5. [Configuração do sistema](#configuração)
6. [Rodando como serviço 24/7 (systemd)](#systemd)
7. [Configuração do Jellyfin](#jellyfin)
8. [Segurança](#segurança)
9. [Comandos úteis](#comandos)
10. [Solução de problemas](#problemas)

---

## <a name="o-que-foi-adaptado"></a> 🔧 O que foi adaptado do código original

Para que o programa funcione corretamente no **Ubuntu Server**, foram feitas as seguintes alterações no código original:

### 1. `config/settings.py`
- **Host do Flask**: alterado de `127.0.0.1` (localhost apenas) para `0.0.0.0` (permite acesso externo).
- **Porta e Debug**: agora podem ser configurados via **variáveis de ambiente** (`FLASK_HOST`, `FLASK_PORT`, `FLASK_DEBUG`).
- **Secret Key**: agora pode ser definida via variável de ambiente `FLASK_SECRET_KEY` (muito mais seguro para produção).

### 2. `services/downloader.py`
- O código já estava com tratamento condicional para `subprocess.CREATE_NO_WINDOW` (Windows-only). **Não precisou de alteração** — funciona nativamente no Linux.

### 3. Scripts auxiliares com `sys.path` hardcoded Windows
- `corrige_resolucoes_banco.py`
- `teste_extracao.py`
- `teste_velocidade.py`

**Correção**: os caminhos absolutos `I:\Meu Drive\...` foram substituídos por detecção automática do diretório do script (`BASE_DIR = os.path.dirname(os.path.abspath(__file__))`), funcionando em **qualquer sistema operacional**.

### 4. Novos scripts para Linux
Foram criados equivalentes `.sh` para os scripts `.bat` do Windows:
- `start.sh` → substitui `start.bat`
- `arruma_tudo.sh` → substitui `arruma_tudo.bat`
- `setup.sh` → script de instalação automática

### 5. Serviço systemd
- `anime-downloader.service` → arquivo pronto para instalar como serviço do sistema, permitindo que o programa rode **automaticamente ao ligar o servidor** e **reinicie em caso de falha**.

### 6. Documentação atualizada
- Todos os exemplos de comandos em `.md` e nos scripts foram atualizados de `python` para `python3` e de caminhos Windows (`C:\...`) para caminhos Linux (`/home/...`).

---

## <a name="requisitos"></a> 🖥 Requisitos

- **Ubuntu Server 20.04+** (ou Debian, Mint, etc.)
- **Python 3.8+**
- **pip3**
- **ffmpeg**
- **yt-dlp**
- **Acesso root/sudo** (para instalar pacotes do sistema e configurar systemd)
- **Conexão com a internet** (para download dos animes e dependências)

---

## <a name="instalação-rápida"></a> 🚀 Instalação Rápida (Automática)

### ⚠️ Muito importante: pasta local vs. Google Drive

O **código do projeto** deve ficar em uma **pasta local do disco do Ubuntu** (ex: `/home/carlos/anime-downloader`).

Os **animes baixados** vão para o **Google Drive** montado via rclone em `/mnt/gdrive/Dragflix/Lançamentos atuais`.

**NUNCA** execute o projeto de dentro do Google Drive montado — o rclone bloqueia execução de scripts e criação de symlinks (venv quebra).

> 💡 **Se você já copiou para `/tmp` e deu erro de permissão**: copie para `/home/carlos` (`mv` pode falhar por permissão no rclone):
> ```bash
> cp -r "/tmp/Baixador de Animes - Ubuntu" "/home/carlos/anime-downloader"
> cd "/home/carlos/anime-downloader"
> ```

---

### Passo 1: Copiar o projeto para pasta local

```bash
# Copiar do Google Drive para pasta local
cp -r "/mnt/gdrive/Dragflix/Baixador de Animes - Ubuntu" "/home/carlos/anime-downloader"

# Entrar na pasta local
cd "/home/carlos/anime-downloader"
```

> 💡 **Dica**: Se seu usuário não for `carlos`, troque `/home/carlos` pelo seu diretório home.

### Passo 2: Rodar o setup

```bash
cd "/home/carlos/anime-downloader"
bash setup.sh
```

O script `setup.sh` vai:
1. Atualizar os pacotes do sistema (`apt update && apt upgrade`)
2. Instalar `python3`, `pip3`, `ffmpeg`, `sqlite3`
3. Instalar as dependências Python do `requirements.txt`
4. Instalar `yt-dlp`
5. Criar as pastas locais necessárias (`downloads/` como fallback, `logs/`, `database/`, `static/uploads/`)
6. Dar permissão de execução aos scripts `.sh`

> 💡 **Nota sobre o Google Drive**: o `setup.sh` não monta o rclone — ele assume que o Google Drive já está montado em `/mnt/gdrive/Dragflix/Lançamentos atuais`. Se não estiver, o sistema usa a pasta `downloads/` local como fallback.

---

## <a name="instalação-manual"></a> 🛠 Instalação Manual Passo a Passo

Se preferir fazer manualmente (ou o script automático falhar), siga estes passos:

### Passo 1: Atualizar o sistema
```bash
sudo apt update && sudo apt upgrade -y
```
> **O que faz**: atualiza a lista de pacotes e instala atualizações de segurança. Sempre faça isso antes de instalar novos programas.

### Passo 2: Instalar dependências do sistema
```bash
sudo apt install -y python3 python3-pip python3-venv ffmpeg curl wget git sqlite3 libsqlite3-dev
```
> **O que instala**:
> - `python3` + `pip3`: interpretador Python e gerenciador de pacotes
> - `ffmpeg`: ferramenta essencial para reparar/verificar vídeos e fazer downloads via yt-dlp
> - `curl` / `wget`: ferramentas de download (úteis para testes)
> - `git`: caso queira versionar o código
> - `sqlite3`: banco de dados local usado pelo sistema

### Passo 3: Criar venv e instalar dependências Python
```bash
cd /caminho/para/Baixador\ de\ Animes\ -\ Ubuntu
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```
> **O que faz**: cria um ambiente virtual isolado (venv) dentro da pasta do projeto e instala o Flask, BeautifulSoup4, Requests e outras bibliotecas Python necessárias.

### Passo 4: Instalar yt-dlp
```bash
pip3 install --user -U yt-dlp
```
> **O que faz**: instala o `yt-dlp`, que é o programa que efetivamente baixa os vídeos dos sites de anime. Ele é uma evolução do `youtube-dl` e funciona melhor com os sites suportados.

### Passo 5: Verificar instalações
```bash
python3 --version
pip3 --version
ffmpeg -version | head -1
yt-dlp --version
```
> **O que faz**: confirma que tudo foi instalado corretamente.

---

## <a name="configuração"></a> ⚙️ Configuração do Sistema

### Google Drive (rclone) — Pasta de downloads padrão

Este sistema está configurado para usar um **Google Drive montado via rclone** como pasta padrão de downloads. O caminho é:

```
/mnt/gdrive/Dragflix/Lançamentos atuais
```

**O que isso significa:** os episódios baixados vão direto para o seu Google Drive, que provavelmente está compartilhado com o Jellyfin (ou outro media server). Não ocupam espaço no disco local do servidor (além do cache temporário durante o download).

**Requisito**: o Google Drive **precisa estar montado** antes de iniciar o sistema. Verifique:
```bash
ls -la "/mnt/gdrive/Dragflix/Lançamentos atuais"
```

Se o rclone não estiver montado, o sistema usa automaticamente a pasta `downloads/` local como **fallback**.

#### Para alterar o caminho do Google Drive
Edite o arquivo `config/settings.py` e mude a linha:
```python
_GDRIVE_PATH = "/mnt/gdrive/Dragflix/Lançamentos atuais"
```

Ou use a variável de ambiente (prioridade máxima):
```bash
export DOWNLOADS_DIR="/seu/caminho/personalizado"
```

### Variáveis de ambiente (recomendado para produção)

### Variáveis de ambiente (recomendado para produção)

Para não precisar editar arquivos de código, você pode definir configurações via variáveis de ambiente. Adicione no arquivo `~/.bashrc` ou `~/.profile` do usuário que vai rodar o programa:

```bash
# Anime Downloader - Configurações
export FLASK_HOST=0.0.0.0
export FLASK_PORT=5000
export FLASK_DEBUG=False
export FLASK_SECRET_KEY="sua-chave-secreta-super-segura-aqui-mude-isso"
```

> **O que cada uma faz**:
> - `FLASK_HOST=0.0.0.0`: permite acessar o painel web de qualquer computador da rede (não só localmente)
> - `FLASK_PORT=5000`: porta do painel web
> - `FLASK_DEBUG=False`: desativa o modo debug (mais seguro e estável para 24/7)
> - `FLASK_SECRET_KEY`: chave usada para criptografar sessões do Flask. **Mude para uma string aleatória longa!**

Depois de editar, aplique:
```bash
source ~/.bashrc
```

### Configurar Telegram (opcional)
Edite o arquivo `config/settings.py` e preencha:
```python
TELEGRAM_TOKEN = "123456:ABC..."
TELEGRAM_CHAT_ID = "12345678"
TELEGRAM_NOTIFICACOES_ATIVAS = True
TELEGRAM_BOT_ATIVO = True
```

> **Segurança**: o token do bot é como uma senha. **Nunca compartilhe** em lugares públicos.

---

## <a name="systemd"></a> 🔄 Rodando como Serviço 24/7 (systemd)

Para que o Anime Downloader inicie automaticamente quando o servidor ligar, e reinicie em caso de falha, vamos criar um **serviço systemd**.

### Passo 1: Instalar o serviço

O script `install-service.sh` detecta automaticamente seu usuário, o caminho do venv e gera o arquivo de serviço corretamente.

> ⚠️ **Importante**: o venv deve ter sido criado pelo `setup.sh` dentro da pasta local do projeto.

```bash
cd "/home/carlos/anime-downloader"
sudo bash install-service.sh
```

> O que cada passo faz:
> - Detecta o usuário atual e o caminho do Python dentro do venv (`venv/bin/python3`)
> - Cria o arquivo de serviço em `/etc/systemd/system/anime-downloader.service`
> - Recarrega o systemd, habilita o serviço no boot e inicia agora

### Passo 2: Verificar se está rodando
```bash
sudo systemctl status anime-downloader
```

Se estiver tudo certo, você verá uma mensagem verde com `active (running)`.

> **O que cada comando faz**:
> - `daemon-reload`: recarrega a lista de serviços
> - `enable`: marca o serviço para iniciar automaticamente no boot
> - `start`: inicia o serviço agora

### Comandos úteis do systemd
```bash
# Ver status (ver logs, se está rodando, etc)
sudo systemctl status anime-downloader

# Iniciar o serviço
sudo systemctl start anime-downloader

# Parar o serviço
sudo systemctl stop anime-downloader

# Reiniciar o serviço (após alterar código, por exemplo)
sudo systemctl restart anime-downloader

# Ver logs em tempo real
sudo journalctl -u anime-downloader -f

# Ver logs desde o início
sudo journalctl -u anime-downloader --no-pager
```

---

## <a name="jellyfin"></a> 🎬 Configuração com o Jellyfin

O sistema já baixa os vídeos com nomes no formato **Jellyfin-compatible**:
```
Nome do Anime - S01E01.mp4
Nome do Anime - S01E02.mp4
```

### Recomendação de estrutura de pastas (Google Drive + rclone)

Como você está usando o **rclone** para montar o Google Drive, o sistema já está configurado para salvar diretamente em:

```
/mnt/gdrive/Dragflix/Lançamentos atuais/
├── Nome do Anime A/
│   ├── Nome do Anime A - S01E01.mp4
│   ├── Nome do Anime A - S01E02.mp4
└── Nome do Anime B/
    ├── Nome do Anime B - S01E01.mp4
```

Isso significa que o **Jellyfin pode acessar os animes diretamente do Google Drive**, sem ocupar espaço no disco local do servidor (além do cache durante o download). O Jellyfin deve ser configurado para monitorar a pasta `/mnt/gdrive/Dragflix/Lançamentos atuais` (ou a pasta raiz do seu Google Drive, se preferir organizar por lá).

> ⚠️ **Importante**: o rclone precisa estar montado **antes** de iniciar o Anime Downloader. Se o GDrive não estiver acessível, o sistema usa a pasta `downloads/` local como fallback, e os vídeos ficam no servidor até você mover manualmente.

O sistema já aplica correções automáticas nos vídeos durante o download para evitar problemas de navegação (seek) no Jellyfin. Se precisar corrigir vídeos antigos manualmente:

```bash
# Corrigir um arquivo
python3 verifica_e_corrige_navegacao.py "/caminho/para/arquivo.mp4"

# Corrigir uma pasta inteira
python3 verifica_e_corrige_navegacao.py "/caminho/para/pasta"

# Ou use o script facilitador
./arruma_tudo.sh "/caminho/para/pasta"
```

---

## <a name="segurança"></a> 🔒 Segurança

### 1. Firewall (UFW)
Se o servidor estiver exposto à internet, **limite as portas**:
```bash
# Permitir SSH (para você acessar)
sudo ufw allow 22/tcp

# Permitir acesso ao painel web APENAS da sua rede local
# Exemplo: se sua rede é 192.168.1.x
sudo ufw allow from 192.168.1.0/24 to any port 5000

# Ativar firewall
sudo ufw enable
```

> **Atenção**: por padrão o Flask não tem autenticação no painel web. Se expor para a internet, use um proxy reverso (Nginx) com senha ou VPN.

### 2. Nginx como proxy reverso (opcional mas recomendado)
Para ter HTTPS e proteção básica, instale o Nginx:
```bash
sudo apt install nginx
```

E configure um virtual host para redirecionar a porta 5000 para a 80/443.

### 3. Variáveis de ambiente
Nunca deixe `FLASK_SECRET_KEY` ou `TELEGRAM_TOKEN` hardcoded em repositórios públicos. Sempre use variáveis de ambiente ou arquivos `.env` fora do versionamento.

---

## <a name="comandos"></a> 📝 Comandos Úteis

```bash
# Iniciar painel web manualmente
python3 main.py web

# Iniciar monitoramento (verifica e baixa automaticamente)
python3 main.py monitor

# Iniciar bot do Telegram
python3 main.py telegram-bot

# Listar animes cadastrados
python3 main.py list

# Adicionar anime manualmente
python3 main.py add "https://topanimes.net/animes/nome-do-anime/"

# Baixar direto sem cadastrar
python3 main.py download "https://topanimes.net/episodio/nome-episodio-1/"

# Verificar integridade de um vídeo
python3 verifica_jellyfin.py "/caminho/para/video.mp4"

# Corrigir vídeo para Jellyfin
python3 repara_timeline.py "/caminho/para/video.mp4" 1

# Diagnóstico completo de vídeo
python3 diagnostico_video.py "/caminho/para/video.mp4"
```

---

## <a name="problemas"></a> 🐛 Solução de Problemas

### "yt-dlp não encontrado"
```bash
pip3 install --user -U yt-dlp
# ou
sudo apt install yt-dlp
```

### "ffmpeg não encontrado"
```bash
sudo apt install ffmpeg -y
```

### "Permission denied" ao rodar scripts `.sh`
```bash
chmod +x start.sh arruma_tudo.sh setup.sh
```

### Porta 5000 já em uso
```bash
# Verifique o que está usando
sudo lsof -i :5000

# Mude a porta via variável de ambiente
export FLASK_PORT=5001
python3 main.py web
```

### Serviço systemd não inicia
```bash
# Veja o erro exato
sudo journalctl -u anime-downloader -n 50 --no-pager

# Verifique permissões da pasta
sudo chown -R SEU_USUARIO:SEU_USUARIO /caminho/para/o/projeto
```

### Erro de encoding/caracteres estranhos nos logs
O Ubuntu Server já usa UTF-8 por padrão. Se houver problemas:
```bash
export LANG=pt_BR.UTF-8
export LC_ALL=pt_BR.UTF-8
```

### Vídeos baixados não funcionam no Jellyfin
O sistema já aplica correções automáticas. Se um vídeo antigo der problema:
```bash
python3 verifica_e_corrige_navegacao.py "/caminho/para/a/pasta"
```

---

## ✅ Resumo do que precisa ser feito no servidor

1. **Copiar o código** para o servidor (via `scp`, `rsync`, `git clone`, etc.)
2. **Rodar `./setup.sh`** (ou instalar manualmente `python3`, `ffmpeg`, `pip3`, `yt-dlp`)
3. **Configurar variáveis de ambiente** (`FLASK_SECRET_KEY`, etc.)
4. **Configurar `config/settings.py`** (pasta de destino, Telegram, etc.)
5. **Instalar o serviço systemd** (`sudo cp anime-downloader.service /etc/systemd/system/`)
6. **Iniciar o serviço** (`sudo systemctl start anime-downloader`)
7. **Acessar o painel** no navegador: `http://IP-DO-SERVIDOR:5000`
8. **Adicionar animes** pelo painel e ativar o monitoramento

Pronto! O servidor vai baixar os animes automaticamente e você só precisa aproveitar no Jellyfin. 🎉

---

*Documento gerado para Ubuntu Server. Última atualização: 2026.*
