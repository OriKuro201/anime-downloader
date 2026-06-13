# RELATÓRIO FINAL - Atualização do Anime Downloader

## Resumo

Projeto atualizado: `I:\Meu Drive\Dragflix\Novo codigo` (código que será movido para `/home/carlos/anime-downloader` no Ubuntu Server).

O código foi mantido 100% compatível com Linux/Ubuntu Server. Nenhum código específico para Windows foi adicionado.

---

## Arquivos alterados

- `app/__init__.py`
  - Adicionada rota `/reset-completo` (migração do Windows).
  - Adicionadas rotas de configurações (`/configuracoes`, `/configuracoes/horarios`, `/configuracoes/testar-jellyfin`, `/configuracoes/processar-jellyfin`).
  - Adicionado processamento da política de exclusão no cadastro/edição de animes.
  - Adicionado import da integração Jellyfin.

- `config/settings.py`
  - Ajustado `MAX_RETRIES = 1000` (migração do Windows).
  - Adicionadas constantes de políticas de exclusão (`POLITICA_PENULTIMO`, `POLITICA_ULTIMO`, `POLITICA_ARQUIVAR`, `POLITICA_PADRAO`).
  - Adicionada constante `ARQUIVO_PADRAO_DIR` para pasta de arquivamento.

- `database/models.py`
  - Adicionada coluna `politica_exclusao` na tabela `animes` (com migração automática).
  - Criadas tabelas: `configuracoes`, `jellyfin_config`, `horarios_agendados`, `episodios_processados`.
  - Adicionados métodos de gerenciamento das novas tabelas.

- `services/monitor.py`
  - Adicionado carregamento dinâmico de configurações (`modo_agendamento`, `intervalo_minutos`).
  - Adicionado suporte ao modo de horários agendados (`_aguardar_proximo_horario`).
  - Integração Jellyfin no início de cada ciclo de monitoramento.
  - Filtro para não recriar episódios já processados pelo Jellyfin.
  - Logs específicos `[SCHEDULE]` e `[JELLYFIN]`.

- `templates/base.html`
  - Adicionado botão "Reset Completo" no menu (migração do Windows).
  - Adicionado link para a aba "Configurações".

- `templates/anime_form.html`
  - Adicionada seleção de política de exclusão após assistir.

- `templates/anime_detalhes.html`
  - Adicionada exibição da política de exclusão do anime.

---

## Arquivos criados

- `services/jellyfin.py`
  - Serviço completo de integração com Jellyfin.
  - Busca séries, lista episódios, detecta assistidos, aplica política de exclusão/arquivamento.
  - Emite logs `[JELLYFIN]`, `[EPISODE_DELETE]`, `[EPISODE_ARCHIVE]`.

- `templates/configuracoes.html`
  - Nova aba de configurações com agendamento, Jellyfin e arquivamento.

---

## Funcionalidades adicionadas

1. **Aba "Configurações" na interface web**
   - Acesso via `/configuracoes`.
   - Configuração de modo de execução (intervalo ou horários agendados).
   - Configuração de intervalo automático (5 min, 10 min, 15 min, 30 min, 1h, 2h, 6h, 12h, 24h).
   - Gerenciamento de horários agendados (adicionar/remover HH:MM).
   - Configuração da pasta de arquivamento.

2. **Integração completa com Jellyfin**
   - Configuração de URL, API Key e biblioteca monitorada.
   - Teste de conexão com o servidor.
   - Processamento manual via botão na interface.
   - Processamento automático no início de cada ciclo de monitoramento.
   - Detecta episódios marcados como assistidos via `UserData.Played`.

3. **Política de exclusão por anime**
   - Opção padrão: "Excluir desde o penúltimo episódio".
   - Opção: "Excluir desde o último episódio".
   - Opção: "Não excluir (Arquivar no Google Drive)".
   - Configurável no cadastro e edição de cada anime.

4. **Arquivamento no Google Drive**
   - Quando a política "Arquivar" está ativa, episódios assistidos são movidos para pasta de arquivo configurada.
   - Mantém estrutura `Anime/Temporada X/`.

5. **Persistência em banco de dados**
   - Tabela `configuracoes`: modo de execução, intervalo, pasta de arquivo.
   - Tabela `jellyfin_config`: URL, API Key, biblioteca, ativo.
   - Tabela `horarios_agendados`: horários programados.
   - Tabela `episodios_processados`: episódios já excluídos/arquivados (evita download/reprocessamento).

6. **Logs específicos**
   - `[JELLYFIN]` - detecção de episódios assistidos e operações da API.
   - `[EPISODE_DELETE]` - remoção de arquivos após assistir.
   - `[EPISODE_ARCHIVE]` - movimentação de arquivos para pasta de arquivo.
   - `[SCHEDULE]` - operações de agendamento (próximo ciclo, intervalo).

7. **Migração de melhorias do Windows**
   - Botão e rota "Reset Completo".
   - `MAX_RETRIES = 1000`.

---

## Mudanças no banco de dados

### Tabela `animes`
- Nova coluna: `politica_exclusao TEXT DEFAULT 'penultimo'`.

### Novas tabelas
- `configuracoes(id, chave UNIQUE, valor, atualizado_em)`.
- `jellyfin_config(id, url, api_key, biblioteca_id, ativo, atualizado_em)`.
- `horarios_agendados(id, horario, criado_em)`.
- `episodios_processados(id, anime_id, numero, acao, data, UNIQUE(anime_id, numero))`.

As migrações são aplicadas automaticamente na inicialização do `DatabaseManager`.

---

## Possíveis melhorias futuras

1. **Notificação Jellyfin após download**
   - Atualmente o `downloader.py` ainda usa scan hardcoded (`_notificar_jellyfin`).
   - Pode ser substituído por uma chamada genérica usando a configuração salva no banco.

2. **Mapeamento de IDs Jellyfin por anime**
   - Hoje a busca é feita por nome. Para animes com nomes muito diferentes, pode falhar.
   - Pode-se adicionar uma coluna `jellyfin_id` na tabela `animes` para mapeamento direto.

3. **Uso do `biblioteca_id` configurado**
   - O campo está salvo no banco mas ainda não é utilizado nas consultas.
   - Pode ser usado para otimizar a busca de séries dentro de uma biblioteca específica.

4. **Tratamento de episódios com offset (`episodio_inicial`)**
   - A lógica de detecção de assistidos usa o `IndexNumber` do Jellyfin. Para animes com offset, pode ser necessário ajustar o mapeamento.

5. **Utilitário de diagnóstico de metadados**
   - O Windows possuía `verifica_metadados.py`. Pode ser reintroduzido como uma opção na interface web.

6. **Path de download padrão**
   - `DOWNLOADS_DIR` está `/DATA/Media/Animes` e `gerar_pasta_destino` usa `/mnt/gdrive/Dragflix/Lançamentos atuais`. Recomendado alinhar ambos ou usar variável de ambiente `DOWNLOADS_DIR`.

---

## Funcionalidades encontradas apenas no Windows

- `app/__init__.py` - rota `/reset-completo` → **migrada**.
- `templates/base.html` - botão "Reset Completo" → **migrado**.
- `config/settings.py` - `MAX_RETRIES = 1000` → **migrado**.
- `config/settings.py` - path de download Windows (`I:\Meu Drive\...`) → **não migrado** (código mantido para Linux).
- `config/settings.py` - `TELEGRAM_TOKEN` hardcoded → **não migrado** (mantido uso de variável de ambiente por segurança).
- `services/patch_server.py` - script de patch manual → **não migrado** (funcionalidades já incorporadas no código).
- `verifica_metadados.py` - utilitário de diagnóstico → **não migrado** (não era funcionalidade da aplicação web).

---

## Funcionalidades migradas

- Reset completo (rota e botão).
- `MAX_RETRIES = 1000`.

## Funcionalidades já presentes no Linux (mantidas)

- Timeouts configuráveis para `ffprobe`/`ffmpeg` (`FFPROBE_TIMEOUT`, `FFMPEG_TIMEOUT`).
- Notificação de scan Jellyfin após download (`_notificar_jellyfin`).
- `SKIP_ALREADY_CHECKED` para pular arquivos já verificados.

---

## Testes realizados

- Verificação de sintaxe de todos os arquivos Python (`py_compile`).
- Importação do `app` com sucesso.
- Renderização das páginas `/configuracoes`, `/animes/novo`, `/animes/{id}/editar`, `/animes/{id}`.
- Salvamento de configurações e horários agendados no banco.
- Cadastro de anime com política `arquivar`.
- Inicialização do `MonitorService` e `JellyfinService` sem erros.

---

## Observação importante

O código foi testado em ambiente Windows apenas para validação de sintaxe e lógica. Como utiliza paths Linux e comandos como `ffprobe`, `ffmpeg` e `curl`, ele deve ser executado no Ubuntu Server. Recomenda-se:

1. Copiar a pasta `Novo codigo` para `/home/carlos/anime-downloader`.
2. Ajustar `DOWNLOADS_DIR` e `ARQUIVO_PADRAO_DIR` conforme o ambiente (ou usar variáveis de ambiente).
3. Garantir que o banco antigo seja atualizado automaticamente na primeira execução.
4. Configurar o Jellyfin na aba "Configurações" antes de ativar o monitoramento.
