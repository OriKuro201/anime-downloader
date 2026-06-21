# Plano de Melhorias - Anime Downloader v2.0

> Arquivo gerado em: 21/06/2026
> Contexto: Conversa completa de planejamento de melhorias do sistema anime-downloader
> Objetivo: Servir como referência para implementação em futuras sessões

---

## 1. Contexto do Sistema Atual

O sistema anime-downloader é um aplicativo Python (Flask) que monitora sites de anime (topanimes.net, animesdigital.org, baixaranime2.net), baixa episódios automaticamente via yt-dlp, e integra com Jellyfin.

### Estrutura de Diretórios
```
anime-downloader/
├── app/                          # Aplicação Flask (painel web)
│   ├── __init__.py               # Rotas, APIs, templates
│   └── __pycache__/
├── config/
│   └── settings.py               # Configurações centralizadas
├── database/
│   ├── models.py                 # Modelos de dados e DatabaseManager (SQLite)
│   └── animes.db                 # Banco de dados SQLite (produção)
├── scrapers/                     # Scrapers para sites de anime
│   ├── __init__.py               # Factory de scrapers
│   ├── base.py                   # BaseScraper com métodos comuns
│   ├── topanimes.py              # Scraper para topanimes.net
│   ├── animesdigital.py          # Scraper para animesdigital.org
│   └── baixaranime2.py           # Scraper para baixaranime2.net
├── services/                     # Serviços principais
│   ├── monitor.py                # Monitor automático (loop de verificação)
│   ├── downloader.py             # Download via yt-dlp e ffmpeg
│   ├── telegram.py               # Bot e notificações do Telegram
│   ├── jellyfin.py               # Integração com Jellyfin
│   └── whatsapp.py               # Notificações WhatsApp (opcional)
├── templates/                    # Templates HTML (Jinja2 + Bootstrap 5)
│   ├── base.html
│   ├── dashboard.html
│   ├── animes.html
│   ├── anime_form.html
│   ├── anime_detalhes.html
│   ├── configuracoes.html
│   ├── logs.html
│   ├── erros.html
│   ├── mapeamento_jellyfin.html
│   └── diagnostico_jellyfin.html
├── static/uploads/               # Capas de animes enviadas
├── venv/                         # Virtual environment Python
├── main.py                       # Ponto de entrada CLI (web, monitor, add, etc.)
├── requirements.txt              # Dependências Python
├── anime-downloader.service      # Systemd service para Ubuntu
├── start.sh / start.bat          # Scripts de inicialização
├── setup.sh / install-service.sh # Scripts de instalação
├── TELEGRAM_BOT.md               # Documentação do bot
├── UBUNTU_SERVER.md / UBUNTU_DEPLOY.md  # Guias de deploy
└── CHANGELOG.md
```

### Banco de Dados (SQLite) - Tabelas Existentes
| Tabela | Descrição |
|--------|-----------|
| `animes` | Cadastro dos animes monitorados |
| `episodios` | Episódios encontrados/baixados |
| `logs` | Logs do sistema |
| `configuracoes` | Configurações gerais (chave/valor) |
| `jellyfin_config` | Configuração do servidor Jellyfin |
| `horarios_agendados` | Horários para verificação de animes |
| `horarios_jellyfin` | Horários para processamento Jellyfin |
| `episodios_processados` | Histórico de exclusão/arquivamento |
| `mapeamento_excecoes` | Exceções de mapeamento Jellyfin manual |

**Schema `animes`:**
- `id` (PK), `nome`, `capa`, `url`, `site`, `pasta_destino`
- `temporada` (default '01'), `episodio_inicial` (default 1), `baixar_a_partir_do_ep` (default 0)
- `politica_exclusao` ('penultimo', 'ultimo', 'arquivar')
- `jellyfin_id` (mapeamento manual/automático)
- `ativo` (INTEGER 0/1)
- `ultimo_episodio_encontrado`, `ultimo_episodio_baixado`
- `criado_em`, `atualizado_em`

**Schema `episodios`:**
- `id` (PK), `anime_id` (FK), `numero`, `titulo`, `url`, `m3u8_url`
- `status_download`: pendente, baixando, completo, erro
- `resolucao`, `tamanho_mb`, `data_download`, `erro_msg`
- Metadados de vídeo: `duracao`, `proporcao`, `codec_video`, `codec_audio`, `fps`, `bitrate`
- Status assistido: `assistido` (0/1), `data_assistido`, `jellyfin_item_id`

**Dados atuais (produção):**
- 34 animes cadastrados
- 340 episódios no banco
- 10.313 logs registrados
- 6 horários agendados para verificação
- 2 horários para processamento Jellyfin (05:00 e 22:00)
- 67 episódios já processados (excluídos/arquivados)
- 1 exceção de mapeamento

### Monitor de Downloads (`services/monitor.py`)
- Roda em thread daemon separada
- Dois modos: intervalo (a cada N minutos) ou horários agendados (HH:MM)
- Ciclo: verifica Jellyfin → obtém animes ativos → `verificar_anime()` → `baixar_pendentes()`
- Busca eps via scraper, extrai m3u8, salva no banco como "pendente"
- Retentativa inteligente: se 404, tenta atualizar URLs; se arquivo sumiu, reseta para pendente

### Telegram (`services/telegram.py`)
**Token:** `8826829496:AAEi6wUvUWkwZjawpNJJdORdTNve3NMXgM8`
**Chat ID:** `6863408979`

**Comandos existentes (12):**
| Comando | Função |
|---------|--------|
| `/start`, `/ajuda`, `/help` | Lista todos os comandos |
| `/iniciar` | Inicia monitoramento automático |
| `/parar` | Para monitoramento |
| `/verificar` | Executa verificação manual agora |
| `/status` | Status do sistema (rodando/parado) |
| `/animes` | Lista todos os animes cadastrados |
| `/pesquisar <nome>` | Pesquisa anime por nome |
| `/eps <id>` | Lista episódios de um anime (máx 20) |
| `/stats` | Estatísticas gerais do sistema |
| `/logs` | Últimos 10 logs |
| `/ultimos` | Últimos episódios baixados |

### Jellyfin (`services/jellyfin.py`)
**URL:** `http://192.168.1.44:8096`
- Busca séries fuzzy (60% similaridade), mapeia automaticamente por nome
- Detecta episódios assistidos via `/Shows/{id}/Episodes` com `UserData.Played`
- Políticas: `penultimo`, `ultimo`, `arquivar`
- Sincronização bidirecional: web → Jellyfin e Jellyfin → banco local
- Tela de mapeamento manual: `/mapeamento-jellyfin`

### Sites Suportados
- topanimes.net
- animesdigital.org
- baixaranime2.net

---

## 2. Melhorias Já Implementadas (Histórico)

### Dashboard (já feito)
- Card "Episódios Assistidos" – contabiliza episódios já marcados como assistidos
- Card "Pendentes a Assistir" – conta episódios com download completo que ainda não foram assistidos
- Card "Erros de Downloads" – mostra quantidade total de erros e é clicável
- Ao clicar no card de erros, vai para `/erros` que lista animes com episódios em erro
- Clicar no anime na tela de erros vai para a tela de detalhes do anime

### Backend (já feito)
- `get_stats()` agora traz: `episodios_assistidos`, `episodios_pendentes_assistir`, `animes_com_erro`
- Nova rota `/erros` no Flask
- Nova tela `erros.html`

### FASE 1: Integração com APIs Externas (Metadados) — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Acabar com o cadastro manual de capa, sinopse, número de eps, etc.

#### 1.1 Serviço AniList (`services/anilist.py`)
- Criada classe `AniListService` com busca GraphQL pública (sem autenticação).
- Métodos implementados:
  - `buscar_por_nome(nome, limit=5)` — retorna título, sinopse, capa, eps, status, temporada, ano, gêneros, score, formato.
  - `buscar_por_id(id_anilist)` — busca direta por ID.
  - `buscar_temporada(season, year, limit=10)` — busca animes por temporada (WINTER/SPRING/SUMMER/FALL).
  - `buscar_temporada_atual(limit=10)` — detecta temporada atual automaticamente.
  - `baixar_capa(url, destino)` — download da imagem para arquivo local.
- Cache em memória com TTL de 5 minutos para evitar rate limit (limite do AniList: ~90 req/min).
- Singleton utilitário: `get_anilist_service()`, `buscar_anime(nome)`, `buscar_anime_por_id(id)`.

#### 1.2 Serviço TMDB (`services/tmdb.py`)
- Criada classe `TMDBService` com busca REST por nome.
- Busca em `/search/tv` e fallback para `/search/movie` (OVAs/filmes).
- Retorna pôster em alta resolução (`original` e `w500`), sinopse, ano, gêneros, score.
- API key lida de: `TMDB_API_KEY` (env) ou configuração `tmdb_api_key` no banco. Se não houver key, retorna lista vazia sem erro.
- Cache em memória com TTL de 5 minutos.
- Singleton utilitário: `get_tmdb_service()`, `buscar_anime(nome)`.

#### 1.3 Banco de Dados (`database/models.py`)
- Novos campos adicionados ao dataclass `Anime`:
  - `capa_url: str` — URL externa da capa (AniList/TMDB).
  - `sinopse: str`
  - `total_eps: int`
  - `ano: int`
  - `generos: str` — separados por vírgula.
  - `id_anilist: int`
  - `id_tmdb: int`
- Tabela `animes` recriada com as novas colunas + migrações `ALTER TABLE` para bancos existentes.
- Queries atualizadas:
  - `create_anime()` — inclui todos os novos campos.
  - `update_anime()` — inclui todos os novos campos.
  - `_row_to_anime()` — mapeia todos os novos campos com fallback para defaults.

#### 1.4 Cadastro Web com Auto-complete (`app/__init__.py` + `templates/anime_form.html`)
- **Nova rota AJAX:** `GET /api/buscar-anilist?q=nome`
  - Busca na AniList e retorna JSON com sugestões.
  - Se TMDB estiver configurado, faz fallback de capa em alta resolução.
- **Template `anime_form.html` atualizado:**
  - Ao digitar no campo "Nome do Anime", dispara busca após 400ms (debounce).
  - Resultados aparecem em lista clicável com capa, nome, ano, formato, eps e gêneros.
  - Ao clicar em um resultado, preenche automaticamente:
    - Nome, sinopse (hidden), total_eps (hidden), ano (hidden), gêneros (hidden), id_anilist (hidden), id_tmdb (hidden), capa_url (hidden).
  - Preview visual mostra capa, sinopse e metadados abaixo do campo de nome.
  - Botão "Limpar metadados da API" permite resetar os campos ocultos.
- **Rota `POST /animes/novo` e `POST /animes/<id>/editar`:**
  - Lê os novos campos do formulário e salva no banco.
  - Se houver `capa_url` mas nenhum upload local, usa a URL externa como capa.

#### 1.5 Comando `/buscar_api <nome>` no Telegram (`services/telegram.py`)
- Novo comando adicionado ao bot de polling.
- Handler `_cmd_buscar_api(chat_id, args)`:
  - Busca na AniList pelo nome.
  - Envia até 5 resultados como **foto com legenda** (se houver capa) ou **mensagem de texto**.
  - Cada card contém: nome, formato, ano, eps, score, sinopse (truncada), ID AniList.
  - Botão inline "➕ Adicionar ao Downloader" gera link direto para o formulário web (`/animes/novo`) com query params preenchidos (nome, id_anilist, sinopse, ano, total_eps, generos, capa_url).
  - Botão "⏭ Próximo resultado" (placeholder callback, pode ser ativado futuramente).
- Novo método `_send_photo_url()` envia foto via URL da API.
- Novo método `_send_message_botoes()` envia texto com inline keyboard.
- Comando registrado em `_COMANDOS`.
- **Imports adicionados** em `telegram.py` para `services.anilist` e `services.tmdb` (com `try/except` para evitar quebra circular).

#### 1.6 Imports e compatibilidade
- `app/__init__.py` ganhou imports protegidos para `get_anilist_service` e `get_tmdb_service`.
- Todos os serviços compilam sem erro (`py_compile` validado).
- Todos os imports testados com sucesso:
  - `from services.anilist import get_anilist_service`
  - `from services.tmdb import get_tmdb_service`
  - `from database.models import DatabaseManager, Anime`

---

### FASE 3: Comandos Telegram Avançados — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Controlar tudo pelo celular, sem abrir o web.

#### 3.1 Serviço Telegram (`services/telegram.py`)
- Adicionado import de `JellyfinService` (com `try/except` para evitar circular import).
- Adicionado import de `DATABASE_PATH` e constantes de política de exclusão (`POLITICA_PENULTIMO`, `POLITICA_ULTIMO`, `POLITICA_ARQUIVAR`).
- Adicionado `self._user_states: Dict[str, Dict]` no `TelegramBot` para rastrear conversas interativas (menus numéricos).
- **Método `_processar_estado_interativo()`** novo: processa respostas numéricas quando o usuário está em um menu interativo (`jellyfin_mapear` ou `temporada`).
- Atualizado `_processar_update()` para verificar estado interativo antes de tratar como comando.
- Atualizado `_cmd_start()` para listar todos os 19 comandos disponíveis, organizados por categoria (Controle, Consulta, Jellyfin, Gerenciamento, Descubra, Info).

#### 3.2 Comandos implementados (10 novos comandos)

| Comando | Implementação | Detalhes |
|---------|---------------|----------|
| `/jellyfin_mapear` | `_cmd_jellyfin_mapear` | Lista até 5 séries Jellyfin não mapeadas com número sequencial. Mostra nome, total de eps e assistidos. Exibe lista de animes disponíveis (ID + nome). Usuário responde com número da série + ID do anime (ex: `1 3`). Estado salvo em `_user_states`. |
| `/jellyfin_status` | `_cmd_jellyfin_status` | Resumo do mapeamento: total de séries, mapeadas, não mapeadas, e não mapeadas com assistidos. Lista até 10 mapeamentos com política de cada um. |
| `/marcar_assistido <id> <ep>` | `_cmd_marcar_assistido` | Marca episódio como assistido no banco local. Sincroniza com Jellyfin automaticamente (se disponível). |
| `/eps_erro <id>` | `_cmd_eps_erro` | Lista todos os episódios com erro de um anime, mostrando mensagem de erro truncada. Sugere o comando `/reprocessar` para cada um. |
| `/reprocessar <id> <ep>` | `_cmd_reprocessar` | Reseta status do episódio para `pendente` e limpa `erro_msg`. Adiciona log. Monitor tentará baixar novamente no próximo ciclo. |
| `/temporada` | `_cmd_temporada` | Busca AniList API por temporada atual (10 animes). Lista numerado com nome, formato, ano, eps, score e sinopse resumida. Usuário responde número para gerar link direto do formulário web preenchido. Estado salvo em `_user_states`. |
| `/favoritos` | `_cmd_favoritos` | Retorna mensagem informativa: requer OAuth AniList, ainda não implementado. |
| `/politica <id> <tipo>` | `_cmd_politica` | Altera política de exclusão do anime (`penultimo`, `ultimo`, `arquivar`). Valida política, atualiza banco, adiciona log. Retorna confirmação com descrição amigável. |
| `/backup` | `_cmd_backup` | Envia o arquivo `animes.db` como documento (`sendDocument`) no Telegram. Retorna mensagem de erro apenas se falhar. |
| `/reset_anime <id>` | `_cmd_reset_anime` | Chama `db.reset_anime_data(id)`. Remove episódios não assistidos e logs do anime. Preserva cadastro e eps assistidos. Adiciona log. |

#### 3.3 Integração existente reutilizada
- `JellyfinService.get_mapeamento_series()` → usado em `/jellyfin_mapear` e `/jellyfin_status`.
- `JellyfinService.vincular_serie()` → usado na resposta interativa do `/jellyfin_mapear`.
- `JellyfinService.marcar_assistido_jellyfin()` → usado em `/marcar_assistido`.
- `AniListService.buscar_temporada_atual()` → usado em `/temporada`.
- `DatabaseManager.reset_anime_data()` → usado em `/reset_anime`.
- `DatabaseManager.update_episodio_status()` → usado em `/reprocessar`.
- `DatabaseManager.set_episodio_assistido()` → usado em `/marcar_assistido`.

#### 3.4 Compatibilidade e testes
- `py_compile` validado sem erros para `services/telegram.py` e `app/__init__.py`.
- Teste de imports executado com sucesso: `TelegramBot`, `JellyfinService`, `get_anilist_service`.
- Nenhuma alteração em `app/__init__.py` necessária para esta fase (toda a lógica ficou no `services/telegram.py`).

---

### FASE 4: Integração Jellyfin via Telegram — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Vincular e controlar Jellyfin sem abrir o navegador.

#### 4.1 `/jellyfin_processar` (`services/telegram.py`)
- Novo comando `_cmd_jellyfin_processar`:
  - Chama `JellyfinService.processar_todos()` forçadamente (além dos horários agendados).
  - Envia mensagem inicial "Processando..." e depois retorna resumo:
    - Animes verificados, com ação, sem assistidos, e com erro.
  - Lista até 10 animes no resultado com emoji de status (✅/😴/❌).

#### 4.2 `/jellyfin_diagnostico <id>` (`services/telegram.py`)
- Novo comando `_cmd_jellyfin_diagnostico`:
  - Chama `JellyfinService.diagnosticar_anime(anime)`.
  - Retorna relatório rico no Telegram:
    - Série encontrada? Nome, ID, total de eps, assistidos.
    - Arquivos na pasta (lista até 15 arquivos).
    - Episódios assistidos – arquivos encontrados (existe/não existe).
    - Se não encontrou série: top 10 candidatos fuzzy match com score percentual.
    - Política de exclusão atual.

#### 4.3 Compatibilidade e testes
- Comandos adicionados ao `_COMANDOS` e à mensagem de ajuda (`/start`, `/ajuda`).
- `py_compile` validado sem erros. Templates Jinja2 (`anime_detalhes.html`, `animes.html`) validados.

---

### FASE 5: Melhorias no Web Dashboard (UX) — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Tornar o painel web mais informativo e rápido.

#### 5.1 Sinopse, gêneros e capa em alta resolução nos detalhes do anime (`templates/anime_detalhes.html`)
- **Header do anime:**
  - Se não houver capa local mas houver `capa_url` (API externa), mostra o thumbnail de 80×120 vindo da URL.
  - Badges de ano e até 3 gêneros aparecem ao lado do status.
- **Novo card "Metadados da API"** (abaixo do card Status):
  - Exibe a capa em alta resolução (`capa_url`, max-height 300px, rounded).
  - Mostra a sinopse completa (`anime.sinopse`).
  - Badges para todos os gêneros (`anime.generos` separados por vírgula).
  - Linha de detalhes: ano, total de eps, ID AniList, ID TMDB.
  - Card só aparece se houver qualquer metadado preenchido.

#### 5.2 Filtro "Só erros" na lista de animes (`templates/animes.html`)
- Novo botão toggle **"Só erros"** (outline-danger) na barra de filtros, ao lado dos botões de visualização Grade/Lista.
- Atributo `data-erros` adicionado em cada item `.anime-item` (grade e lista) com o valor `anime.ep_erro`.
- Função `filtrar()` no JavaScript atualizada para:
  - Considerar tanto a pesquisa por nome quanto o filtro de erros.
  - Só exibe animes onde `ep_erro > 0` quando o toggle está ativo.
- Funciona em ambas as visualizações (grade e lista).

#### 5.3 Compatibilidade e testes
- Templates validados com Jinja2 (`env.get_template`), sem erros de sintaxe.
- Filtro JavaScript testado logicamente: pesquisa por nome e filtro de erros funcionam combinados.

---

## 3. APIs Recomendadas para Metadados

### 3.1 AniList API (GraphQL) - **RECOMENDADA**
- Muito popular, moderna, gratuita, não exige autenticação para buscas básicas
- Busca por nome do anime, temporada, imagem (capa), sinopse, número de episódios, status, etc.
- GraphQL – pede exatamente os campos que quer
- Tem campo de "favoritos" e listas pessoais com OAuth
- Site: https://anilist.co
- **Cliente ID necessário para OAuth (favoritos)**

### 3.2 Kitsu API (REST)
- Alternativa madura com boa documentação
- Retorna capa, sinopse, título em vários idiomas, número de episódios, temporada
- Permite buscar por nome e filtrar por tipo (TV, OVA, etc.)
- Site: https://kitsu.docs.apiary.io

### 3.3 TheMovieDB (TMDB)
- API excelente, permite buscar animes também
- Retorna pôsteres em alta resolução, sinopse, data de lançamento
- API key gratuita para uso pessoal
- Site: https://www.themoviedb.org
- **Precisa de API key (grátis, cadastro em themoviedb.org)**

### 3.4 SIMKL API
- Foca em tracking de séries, filmes e animes
- Busca por anime, retorna imagens, sinopse, episódios
- Permite listas e favoritos com autenticação
- Site: https://simkl.com

### 3.5 AniDB API
- Banco de dados muito completo de animes
- API UDP é um pouco mais antiga, mas funciona bem
- Ideal para metadata técnica (estúdio, fansub, número de episódios)

**Decisão do usuário:** Conectar duas APIs – **AniList** (principal) e **TheMovieDB** (capas em alta resolução).

---

## 4. Plano de Ação Completo

### FASE 1: Integração com APIs Externas (Metadados)
**Objetivo:** Acabar com o cadastro manual de capa, sinopse, número de eps, etc.

| Tarefa | Descrição | Arquivos Afetados |
|--------|-----------|-------------------|
| 1.1 Criar serviço AniList | Classe `AniListService` com busca GraphQL por nome, temporada, ID. Retorna: título, sinopse, capa, eps, status, temporada, ano, gêneros | `services/anilist.py` |
| 1.2 Criar serviço TMDB | Classe `TMDBService` com busca REST por nome. Retorna pôster em alta resolução (melhor que AniList às vezes) | `services/tmdb.py` |
| 1.3 Adicionar campos no banco | `anime.sinopse`, `anime.total_eps`, `anime.ano`, `anime.generos`, `anime.id_anilist`, `anime.id_tmdb`, `anime.capa_url` (URL externa) | `database/models.py` |
| 1.4 Alterar cadastro web | No formulário, ao digitar o nome, fazer busca automática na AniList e sugerir: nome, sinopse, capa, temporada. Usuário só confirma e insere URL/pasta | `app/__init__.py`, `anime_form.html` |
| 1.5 Comando `/buscar_api <nome>` no Telegram | Busca na AniList, retorna cards com capa, sinopse, botões: "Adicionar ao Downloader", "Favoritar", "Próximo" | `services/telegram.py` |

---

### FASE 2: Descoberta de Novos Animes (TopAnimes.net) — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Monitorar o site de lançamentos e sugerir automaticamente novos animes.

#### 2.1 Banco de Dados (`database/models.py`)
- Criada tabela `novos_lancamentos` com campos: `id`, `nome`, `url_topanimes`, `episodio`, `tipo` (episodio/filme/ova), `site`, `data_lancamento`, `verificado_em`, `ignorado`, `adicionado_como_anime_id`, `capa_url`, `dub_leg`.
- Constraint `UNIQUE(nome, url_topanimes, episodio, dub_leg)` com `ON CONFLICT` para atualizar `verificado_em` quando re-encontrado.
- Adicionada dataclass `NovoLancamento`.
- Métodos CRUD: `create_novo_lancamento()`, `get_novos_lancamentos()`, `get_novo_lancamento()`, `ignorar_novo_lancamento()`, `vincular_novo_lancamento()`, `is_lancamento_existente()`, `get_stats_novos_lancamentos()`.

#### 2.2 Serviço de Discovery (`services/discovery.py`)
- Criada classe `TopAnimesDiscovery` com scrape da home do `https://topanimes.net/`.
- Seletores com fallbacks para robustez: `article.item.se.episodes`, `.episodes .item`, `.item`, etc.
- Extrai: nome (limpo), URL, número do episódio (ou "Filme"), tipo, capa (`.poster img`), badge DUB/LEG/CH.
- Lógica de "já verificado": compara `nome + episodio + dub_leg` no banco; se já existe, só atualiza `verificado_em`; se é novo, salva e retorna na lista de novos.
- Método `verificar_novos_lancamentos()` retorna apenas itens realmente novos.

#### 2.3 Integração ao Monitor (`services/monitor.py`)
- `MonitorService` inicializa `self.discovery = TopAnimesDiscovery(self.db)`.
- Ao final de cada `executar_ciclo()`, após processar todos os animes cadastrados, chama `discovery.verificar_novos_lancamentos()`.
- Se encontrar novos, chama `notificador.notificar_novos_lancamentos(novos)`.

#### 2.4 Notificação Rica no Telegram (`services/telegram.py`)
- Novo método `notificar_novos_lancamentos(novos)` no `TelegramNotificador`.
- Envia **foto com legenda** (se houver `capa_url`) ou **mensagem de texto**.
- Legenda contém: nome, tipo (episódio/filme), badge DUB/LEG/CH.
- Botões inline:
  - "➕ Adicionar ao Downloader" → link direto para `/animes/novo` com `nome` e `url` preenchidos.
  - "🗑 Ignorar" → callback `ignorar_lancamento` que marca o item como ignorado no banco e edita a mensagem no Telegram.
  - "📖 Ver sinopse" → callback `ver_sinopse` que busca na AniList e edita a caption da mensagem.
- Handler de `callback_query` adicionado ao `_processar_update` do bot.

#### 2.5 Comando `/novos` no Telegram
- Novo comando `_cmd_novos` listando até 20 lançamentos pendentes (não ignorados, não adicionados).
- Mostra: nome, tipo, episódio, DUB/LEG e link direto para o site.
- Incluído em `_COMANDOS` e na mensagem de ajuda (`/start`, `/ajuda`).

#### 2.6 Tela Web `/novos` (`app/__init__.py` + `templates/novos.html`)
- Nova rota `/novos` listando lançamentos pendentes em cards.
- Cada card mostra: capa, nome, tipo, episódio, badge DUB/LEG, data de verificação.
- Botões: "Adicionar" (vai para `/animes/novo` com query params), "Ignorar" (POST para API), "Abrir no site".
- Template estilizado conforme o tema escuro do sistema.
- Link "Novos" adicionado ao menu principal do `base.html`.
- API `POST /api/novos-lancamentos/<id>/ignorar` para marcar como ignorado via AJAX.

**Fluxo implementado:**
```
Monitor roda → executar_ciclo() → verifica animes cadastrados
    ↓
TopAnimesDiscovery.verificar_novos_lancamentos()
    ↓
Scrape topanimes.net → Novos eps/filmes encontrados?
    ├─ Já existe no banco? → Atualiza verificado_em, pula
    └─ Novo? → Salva em novos_lancamentos
              → Notifica Telegram (foto + botões)
              → Aparece em /novos e na tela web /novos
```

**Pontos de atenção pós-implementação:**
- A sinopse na notificação é carregada sob demanda via callback "Ver sinopse" (evita rate limit AniList).
- O botão "Adicionar" no Telegram redireciona para o formulário web preenchido (a criação interativa completa por Telegram pode ser adicionada em futura evolução).
- O discovery é executado a cada ciclo do monitor. Se o monitor estiver em modo de horários agendados, o discovery roda nesses mesmos horários.

---

### FASE 3: Comandos Telegram Avançados
**Objetivo:** Controlar tudo pelo celular, sem abrir o web.

| Tarefa | Descrição | Prioridade |
|--------|-----------|------------|
| 3.1 `/jellyfin_mapear` | Lista séries do Jellyfin não mapeadas. Para cada: "Série 'X' não mapeada. Vincular a: 1) Anime A, 2) Anime B, 3) Nenhum". Responde com número | 🔥 Alta |
| 3.2 `/jellyfin_status` | Mostra animes mapeados, políticas, último processamento | 🔥 Alta |
| 3.3 `/marcar_assistido <id> <ep>` | Marca episódio como assistido manualmente | Média |
| 3.4 `/eps_erro <id>` | Lista só os eps com erro daquele anime, com botão "Reprocessar" | 🔥 Alta |
| 3.5 `/reprocessar <id> <ep>` | Força reprocessamento (reseta status para pendente) | 🔥 Alta |
| 3.6 `/temporada` | Lista animes da temporada atual (busca AniList). Botões: "Adicionar", "Favoritar", "Próxima página" | 🔥 Alta |
| 3.7 `/favoritos` | Lista favoritos do AniList (se autenticado) | Baixa |
| 3.8 `/politica <id> <penultimo\|ultimo\|arquivar>` | Altera política de exclusão do anime | Média |
| 3.9 `/backup` | Envia o arquivo `animes.db` como documento no Telegram | Média |
| 3.10 `/reset_anime <id>` | Limpa todos os eps e logs do anime (mantém cadastro) | Baixa |

---

### FASE 4: Integração Jellyfin via Telegram — IMPLEMENTADA em 21/06/2026
**Objetivo:** Vincular Jellyfin sem abrir o navegador.

| Tarefa | Descrição | Status |
|--------|-----------|--------|
| 4.1 Reutilizar `JellyfinService` | O backend já existe em `services/jellyfin.py`. Só criar wrappers no Telegram | ✅ |
| 4.2 `/jellyfin_mapear` | Chama `get_mapeamento_series()` → lista não mapeados → envia como lista numerada → usuário responde número → chama `vincular_serie(jellyfin_id, anime_id)` | ✅ Implementado na Fase 3 |
| 4.3 `/jellyfin_processar` | Chama `processar_todos()` forçadamente (além dos horários) | ✅ |
| 4.4 `/jellyfin_diagnostico <id>` | Envia resumo de candidatos, score de fuzzy match, arquivos na pasta | ✅ |

---

### FASE 5: Melhorias no Web Dashboard (UX) — IMPLEMENTADA em 21/06/2026
**Objetivo:** Tornar o painel web mais informativo e rápido.

| Tarefa | Descrição | Status |
|--------|-----------|--------|
| 5.1 Auto-complete no cadastro | Ao digitar nome, busca AniList em tempo real (AJAX) e sugere capa/sinopse | ✅ Implementado na Fase 1 |
| 5.2 Página de "Novos Lançamentos" | Tela `/novos` que mostra o que o discovery encontrou, com botão "Adicionar ao Downloader" e "Ignorar" | ✅ Implementado na Fase 2 |
| 5.3 Sinopse nos detalhes do anime | Mostra sinopse, gêneros, capa em alta resolução (da API) | ✅ |
| 5.4 Preview de capa da URL | No cadastro, mostra preview da capa antes de salvar | ✅ Implementado na Fase 1 |
| 5.5 Filtro por erro no dashboard | O card de erros já existe. Adicionar um filtro "Só erros" na lista de animes | ✅ |

---

## 5. Ordem de Prioridade de Implementação

```
PRIORIDADE 1 (Semana 1-2):
├── Fase 2: Discovery TopAnimes (maior impacto no dia-a-dia)
│   ├── Tabela novos_lancamentos
│   ├── Scraper do discovery
│   ├── Notificação Telegram com sinopse/capa
│   └── Comando /novos
│
├── Fase 3.4 + 3.5: Comandos /eps_erro e /reprocessar (já ajuda muito)
│
└── Fase 4: /jellyfin_mapear e /jellyfin_status (backend já existe)

PRIORIDADE 2 (Semana 3-4):
├── Fase 1: APIs AniList + TMDB
│   ├── Serviços
│   ├── Campos no banco
│   └── Cadastro web com auto-complete
│
└── Fase 3.1: /buscar_api (cadastro pelo Telegram)

PRIORIDADE 3 (Semana 5-6) — CONCLUÍDA:
├── Fase 3.6: /temporada (descoberta) ✅
│
├── Fase 4: Integração Jellyfin via Telegram (/jellyfin_processar, /jellyfin_diagnostico) ✅
│
├── Fase 5: Melhorias web (sinopse nos detalhes, filtro de erros) ✅
│
├── Fase 6: OAuth AniList + favoritos + sincronização bidirecional ✅
│
└── Fase 7: /temporada_proxima + paginação /temporada ✅

PRIORIDADE 4 (Futuro):
├── Sincronização bidirecional AniList (completa: web + jellyfin + telegram) ✅ (parcial: web e jellyfin OK)
├── Backup automático no Telegram (parcial: /backup manual já existe)
├── Comandos de manutenção (/reset, /backup) ✅
└── Multi-usuário (se necessário)
```

---

## 6. Pontos de Atenção / Desafios

1. **Rate limiting AniList:** A API é gratuita mas pede para não fazer mais de 90 requisições/minuto. O discovery vai chamar a cada ciclo do monitor, então precisa de cache (ex: salvar resultado da busca por sinopse por 24h).

2. **TopAnimes.net pode mudar layout:** O HTML usa classes como `item se episodes`. Se o site mudar o layout, o scraper quebra. Recomendo usar `BeautifulSoup` com fallbacks (tenta classe A, se não acha tenta classe B).

3. **Duplicados:** "Tsue to Tsurugi no Wistoria 2" e "Tsue to Tsurugi no Wistoria 2 Dublado" são animes separados no topanimes. O discovery precisa saber que são versões diferentes (DUB vs LEG).

4. **Filmes vs Episódios:** No HTML do topanimes, filmes têm `<h3>Filme</h3>` enquanto eps têm `<h3>Episódio X</h3>`. O discovery precisa detectar isso para perguntar ao usuário: "Adicionar como Temporada ou Filme?"

5. **Jellyfin fuzzy matching:** O comando `/jellyfin_mapear` pode usar a mesma lógica de `JellyfinService.buscar_series_fuzzy()` que já existe (60% similaridade). Só precisa serializar o resultado para o formato do Telegram.

---

## 7. Perguntas Pendentes do Usuário (atualizado)

1. ✅ **TopAnimes:** Discovery roda a cada ciclo do monitor (nos horários agendados). Implementado em Fase 2.
2. ✅ **AniList:** Busca pública (sem autenticação) já implementada desde Fase 1. OAuth + Favoritos implementado em Fase 6 — requer Client ID configurado pelo usuário em `Configurações`.
3. ✅ **TMDB:** Integrado como fallback de capas em alta resolução (Fase 1). Requer `TMDB_API_KEY` (env ou configuração no banco).
4. ✅ **Jellyfin no Telegram:** `/jellyfin_mapear` mostra 5 séries não mapeadas por vez + lista de animes disponíveis (IDs). Resposta interativa via número. Implementado em Fase 3/4.
5. ✅ **Fase 2 (Discovery):** Botão "Adicionar" redireciona para o formulário web preenchido (não cria automaticamente). Implementado em Fase 2.

### Próximos passos sugeridos (não críticos):
- **Botões inline no Telegram:** Substituir navegação numérica por botões inline (⏭ Próxima, ⏮ Anterior, ➕ Adicionar) para melhor UX.
- **TMDB sinopse em português:** A API já busca `language=pt-BR`, mas sinopse em português nem sempre existe.
- **Notificação automática de backup:** Agendar `/backup` semanal/mensal no Telegram.

---

### FASE 6: Autenticação e Favoritos (AniList OAuth) — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Permitir login com AniList e sincronizar favoritos, com sincronização bidirecional de episódios assistidos.

#### 6.1 Serviço AniList OAuth (`services/anilist.py`)
- Novos métodos adicionados à classe `AniListService`:
  - `_query_autenticado(query, variables, access_token)` — executa queries GraphQL com header `Authorization: Bearer`.
  - `buscar_favoritos(access_token, limit=50)` — busca lista do usuário autenticado via `MediaListCollection` ( Viewer fallback para obter userId ).
  - `marcar_assistido(access_token, media_id, progress)` — mutation `SaveMediaListEntry` para atualizar progresso no AniList.
- Função utilitária global: `sincronizar_assistido_anilist(anilist_id, progress, access_token)` — busca token automaticamente do banco se não informado.

#### 6.2 Configurações e OAuth Web (`config/settings.py` + `app/__init__.py` + `templates/configuracoes.html`)
- **Configurações:** `ANILIST_CLIENT_ID` (env) e `ANILIST_REDIRECT_URI` (default `http://host:port/auth/anilist/callback`).
- **Tela de configurações:** novo card "AniList OAuth (Favoritos)" com campos `Client ID` e `Client Secret`.
- **Rotas Flask:**
  - `GET /auth/anilist` — redireciona para `https://anilist.co/api/v2/oauth/authorize` com `client_id` e `redirect_uri`.
  - `GET /auth/anilist/callback` — recebe `code`, troca por `access_token` via POST em `https://anilist.co/api/v2/oauth/token`, salva token no banco (`configuracoes.anilist_access_token`).
- **Status visual:** badge "Autorizado" (verde) ou "Não autorizado" (cinza) + botões "Autorizar" / "Reautorizar".

#### 6.3 Comando `/favoritos` no Telegram (`services/telegram.py`)
- `_cmd_favoritos` agora é funcional:
  - Busca `anilist_access_token` no banco.
  - Se não houver token: mensagem informativa com link para o painel web.
  - Se houver token: chama `AniListService.buscar_favoritos()` e lista até 20 animes com nome, formato, ano, eps, score, progresso e sinopse resumida.
  - Estado interativo `mode='favoritos'` permite responder com número para gerar link de cadastro no formulário web.

#### 6.4 Sincronização bidirecional AniList
- **Jellyfin → AniList:** `services/jellyfin.py` `processar_anime()` agora, ao detectar episódios assistidos e marcar localmente, chama `sincronizar_assistido_anilist(anime.id_anilist, progress=local_num)` se o anime tiver `id_anilist` configurado.
- **Web → AniList:** `app/__init__.py` rota `/episodios/<id>/toggle-assistido` agora sincroniza com AniList quando marca como assistido (`novo_status=True` e `anime.id_anilist` existir).
- **Telegram → AniList:** comando `/marcar_assistido` já marca no banco local; a sincronização AniList pode ser adicionada em futura evolução (não implementada nesta fase para evitar latência no comando).

---

### FASE 7: Comandos de Temporada ("O que assistir?") — IMPLEMENTADA em 21/06/2026

**Objetivo concluído:** Nunca perder um anime da temporada, com paginação e descoberta da próxima temporada.

#### 7.1 Paginação no `/temporada` (`services/telegram.py`)
- `_cmd_temporada` agora busca 50 animes e usa paginação interna de 5 por página.
- Novo método `_enviar_pagina_temporada(chat_id, resultados, pagina, modo)`:
  - Mostra no máximo 5 animes por mensagem.
  - Instruções: número do anime = selecionar; `00` = próxima página; `0` = página anterior.
- Estado interativo `mode='temporada_pagina'` com campos `resultados`, `pagina` e `modo`.
- `_processar_estado_interativo` atualizado para tratar `00` (avançar), `0` (voltar) e número do anime (selecionar) no modo `temporada_pagina`.

#### 7.2 Comando `/temporada_proxima`
- Novo comando `_cmd_temporada_proxima`:
  - Chama `AniListService.buscar_temporada_proxima(limit=50)`.
  - Retorna animes da próxima temporada (WINTER→SPRING→SUMMER→FALL).
  - Usa a mesma paginação de 5 itens por página.
- Adicionado ao `_COMANDOS` e à mensagem de ajuda (`/start`, `/ajuda`).

#### 7.3 Serviço AniList (`services/anilist.py`)
- Novo método `buscar_temporada_proxima(limit)`:
  - Obtém temporada atual via `temporada_atual()` e avança para a próxima.
  - Reutiliza `buscar_temporada(season, year, limit)`.

#### 7.4 Compatibilidade e testes
- `py_compile` validado sem erros para todos os arquivos modificados.
- Imports testados com sucesso: `services.anilist`, `services.jellyfin`, `services.telegram`.
- Templates Jinja2 (`configuracoes.html`) validados.

---

## 8. Comandos Telegram Planejados (Resumo Visual)

| Comando | Descrição | Fase | Status |
|---------|-----------|------|--------|
| `/buscar_api <nome>` | Busca anime na AniList e sugere cadastro | 1 | ✅ Implementado |
| `/novos` | Lista novos lançamentos do topanimes descobertos | 2 | ✅ Implementado |
| `/jellyfin_mapear` | Lista séries Jellyfin não mapeadas para vincular | 3 | ✅ Implementado |
| `/jellyfin_status` | Mostra status do mapeamento Jellyfin | 3 | ✅ Implementado |
| `/eps_erro <id>` | Lista eps com erro de um anime | 3 | ✅ Implementado |
| `/reprocessar <id> <ep>` | Força reprocessamento de um ep | 3 | ✅ Implementado |
| `/temporada` | Lista animes da temporada atual (AniList) – paginado 5 em 5 | 3/7 | ✅ Implementado |
| `/temporada_proxima` | Lista animes da próxima temporada (AniList) – paginado | 7 | ✅ Implementado |
| `/favoritos` | Lista favoritos do AniList (OAuth) | 6 | ✅ Implementado (requer OAuth ativo) |
| `/politica <id> <tipo>` | Altera política de exclusão | 3 | ✅ Implementado |
| `/backup` | Envia o banco de dados como documento | 3 | ✅ Implementado |
| `/reset_anime <id>` | Reseta dados de um anime | 3 | ✅ Implementado |
| `/marcar_assistido <id> <ep>` | Marca ep como assistido | 3 | ✅ Implementado |
| `/jellyfin_processar` | Força processamento Jellyfin agora | 4 | ✅ Implementado |
| `/jellyfin_diagnostico <id>` | Diagnóstico de mapeamento | 4 | ✅ Implementado |

---

## 9. Configurações e Tokens (NÃO COMPARTILHAR)

- **Telegram Token:** `8826829496:AAEi6wUvUWkwZjawpNJJdORdTNve3NMXgM8`
- **Telegram Chat ID:** `6863408979`
- **Jellyfin URL:** `http://192.168.1.44:8096`
- **Download Directory:** `/DATA/Media/Animes`
- **Pasta Arquivo:** `/mnt/gdrive/Dragflix/Assistidos/`
- **Modo Agendamento:** `horarios` (não intervalo)
- **Horários Monitor:** 08:00, 18:00, 12:30, 22:05, 19:25, 09:02
- **Horários Jellyfin:** 05:00, 22:00

---

*Arquivo gerado para referência em futuras implementações. Não modifique manualmente – sempre atualize via agente.*
