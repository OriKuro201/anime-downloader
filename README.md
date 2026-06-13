# Anime Downloader

Sistema completo para gerenciamento e download automático de animes.

## Arquitetura

```
baixar_anime_2/
├── app/                    # Aplicação Flask (painel web)
│   └── __init__.py         # Rotas e configuração do Flask
├── config/                 # Configurações centralizadas
│   └── settings.py         # Variáveis e constantes
├── database/               # Banco de dados e modelos
│   └── models.py           # SQLite + ORM simplificado
├── downloads/              # Pasta padrão de downloads
├── logs/                   # Logs do sistema
├── scrapers/               # Scrapers para cada site
│   ├── base.py             # Scraper base com funcionalidades comuns
│   ├── topanimes.py        # Scraper para topanimes.net
│   ├── animesdigital.py    # Scraper para animesdigital.org
│   ├── baixaranime2.py     # Scraper para baixaranime2.net
│   └── __init__.py         # Factory de scrapers
├── services/               # Serviços principais
│   ├── downloader.py       # Download via yt-dlp
│   └── monitor.py          # Monitoramento automático
├── static/                 # Arquivos estáticos
│   ├── css/                # (usado inline no template base)
│   ├── js/                 # (usado inline)
│   └── uploads/            # Capas dos animes
├── templates/              # Templates HTML
│   ├── base.html           # Template base
│   ├── dashboard.html      # Dashboard principal
│   ├── animes.html         # Lista de animes
│   ├── anime_form.html     # Formulário de cadastro/edição
│   ├── anime_detalhes.html # Detalhes do anime
│   └── logs.html           # Visualização de logs
├── database/               # Banco de dados SQLite
├── main.py                 # Ponto de entrada CLI
└── requirements.txt        # Dependências Python
```

## Instalação

### 1. Instalar dependências

```bash
pip3 install -r requirements.txt
```

### 2. Verificar yt-dlp

O sistema requer `yt-dlp` para download dos vídeos:

```bash
yt-dlp --version
```

Se não estiver instalado:

```bash
pip3 install yt-dlp
```

### 3. Instalar FFmpeg (opcional mas recomendado)

Para verificação de integridade dos vídeos:

**Ubuntu/Debian:**
```bash
sudo apt update && sudo apt install ffmpeg -y
```

**Windows:**
- Baixar de: https://ffmpeg.org/download.html
- Adicionar ao PATH do sistema

## Uso

### Modo 1: Painel Web (Recomendado)

Iniciar o servidor web:

```bash
python3 main.py
# ou
python3 main.py web
```

Acessar: http://localhost:5000 (local) ou http://IP-DO-SERVIDOR:5000 (remoto)

### Modo 2: Linha de Comando

**Adicionar anime:**
```bash
python3 main.py add "https://topanimes.net/animes/nome-do-anime/"
```

**Listar animes:**
```bash
python3 main.py list
```

**Monitoramento em foreground:**
```bash
python3 main.py monitor
```

**Download direto (sem cadastrar):**
```bash
python3 main.py download "https://topanimes.net/episodio/nome-episodio-1/"
```

## Funcionalidades

### Painel Web

1. **Dashboard**: Estatísticas em tempo real
   - Total de animes cadastrados
   - Downloads realizados
   - Status do sistema
   - Últimos erros

2. **Gerenciamento de Animes**:
   - Cadastro com nome, URL, site, capa
   - Edição de dados
   - Exclusão
   - Ativar/desativar monitoramento

3. **Monitoramento Automático**:
   - Verificação periódica por novos episódios
   - Download automático
   - Intervalo configurável (padrão: 30 minutos)

4. **Controle de Episódios**:
   - Visualização de todos os episódios
   - Status de download (pendente/baixando/completo/erro)
   - Download manual
   - Reprocessamento de erros

### Sites Suportados

| Site | Status | Observações |
|------|--------|-------------|
| topanimes.net | ✅ Funcionando | Coleta de lista ou episódio |
| animesdigital.org | ✅ Funcionando | Navegação por links |
| baixaranime2.net | 🔄 Em adaptação | Verificar estrutura atual |

## Banco de Dados

SQLite localizado em `database/animes.db` com as tabelas:

- **animes**: Cadastro de animes monitorados
- **episodios**: Episódios encontrados e status
- **logs**: Log de operações e erros

## Configurações

Editar `config/settings.py`:

```python
# Downloads paralelos
MAX_PARALLEL_DOWNLOADS = 5

# Intervalo de verificação (minutos)
DEFAULT_CHECK_INTERVAL_MINUTES = 30

# Pasta de destino padrão (Google Drive montado via rclone)
# Se não estiver montado, usa a pasta 'downloads/' local automaticamente
_GDRIVE_PATH = "/mnt/gdrive/Dragflix/Lançamentos atuais"

# Porta do servidor web
FLASK_PORT = 5000
```

## Manutenção

### Limpar logs antigos

Acesse o painel web e os logs são rotacionados automaticamente.

### Verificar erros

1. Acesse a aba "Logs" no painel
2. Filtre por nível "Error"
3. Clique no anime para ver detalhes

### Atualizar scraper

Se um site mudar sua estrutura, edite o arquivo em `scrapers/`:

- `topanimes.py` - para topanimes.net
- `animesdigital.py` - para animesdigital.org
- `baixaranime2.py` - para baixaranime2.net

Adicione logs detalhados para facilitar debugging.

## Solução de Problemas

### Erro "yt-dlp não encontrado"

Instale o yt-dlp:
```bash
pip3 install yt-dlp
```

### Downloads falhando

1. Verifique se o site está acessível no navegador
2. Atualize os headers no scraper (User-Agent, Referer)
3. Verifique os logs detalhados
4. Tente reprocessar o episódio

### Porta 5000 em uso

Altere em `config/settings.py`:
```python
FLASK_PORT = 5001  # ou outra porta
```

## Atualização de Scrapers

Para adicionar suporte a um novo site:

1. Crie um arquivo em `scrapers/novosite.py`
2. Herde de `BaseScraper`
3. Implemente `coletar_episodios()` e `extrair_m3u8()`
4. Adicione ao `__init__.py`
5. Adicione ao dicionário `SUPPORTED_SITES` em `config/settings.py`

## Licença

Uso pessoal. Respeite os termos dos sites utilizados.
