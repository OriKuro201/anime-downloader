# Changelog - Anime Downloader

> Histórico de versões e alterações do projeto.
> **REGRA:** toda vez que o código for alterado, deve ser criada uma nova versão neste arquivo explicando o que foi modificado.
> Sempre que uma alteração for publicada, atualize este arquivo com a nova versão ANTES de fazer o `git push`.

---

## [1.2.5] - 2026-06-14

### Serviço systemd
- Atualizado `anime-downloader.service` para usar `DOWNLOADS_DIR=/DATA/Media/Animes`.
- Serviço agora inicia com o novo caminho padrão de downloads.

### Arquivos alterados
- `anime-downloader.service`
- `CHANGELOG.md`

---

## [1.2.4] - 2026-06-14

### Configurações padrão
- Política de exclusão padrão alterada de **penúltimo** para **último assistido**.
  - Novos animes cadastrados agora excluem o arquivo logo após o último episódio assistido, mantendo menos episódios no disco.
- Caminho padrão de destino dos animes alterado para `/DATA/Media/Animes`.
  - Formato: `/DATA/Media/Animes/Nome do Anime/Temporada X`.
  - O caminho antigo `/mnt/gdrive/Dragflix/Lançamentos atuais` era usado para arquivamento; agora o padrão de download está separado.

### Arquivos alterados
- `config/settings.py`
- `CHANGELOG.md`

---

## [1.2.3] - 2026-06-14

### Mapeamento Jellyfin
- Voltado o limite de similaridade para **60%** (era 40% temporariamente).
- Ao desvincular uma série, ela agora **volta para "Não mapeados"** corretamente.
- Criada tabela `mapeamento_excecoes` para impedir que séries desvinculadas sejam remapeadas automaticamente pelo mesmo anime.
- O mapeamento automático por nome exato/fuzzy respeita as exceções de desvinculação.

### Arquivos alterados
- `services/jellyfin.py`
- `database/models.py`
- `app/__init__.py`
- `CHANGELOG.md`

---

## [1.2.2] - 2026-06-14

### Mapeamento Jellyfin
- Corrigido botão **Desvincular** com event delegation para garantir funcionamento.
- Mapeados divididos em **3 subseções por política**:
  - Excluir último assistido
  - Excluir penúltimo assistido
  - Arquivar
- Isso facilita visualizar quais séries estão com cada política de exclusão.

### Arquivos alterados
- `app/__init__.py`
- `templates/mapeamento_jellyfin.html`
- `CHANGELOG.md`

---

## [1.2.1] - 2026-06-14

### Mapeamento Jellyfin
- Adicionado botão **Desvincular** na tabela de séries mapeadas.
- Rota `/mapeamento-jellyfin/desvincular` remove o `jellyfin_id` do anime local, permitindo corrigir mapeamentos feitos com similaridade baixa.

### Arquivos alterados
- `app/__init__.py`
- `templates/mapeamento_jellyfin.html`
- `CHANGELOG.md`

---

## [1.2.0] - 2026-06-14

### Mapeamento Jellyfin
- Reduzido o limite mínimo de similaridade para mapeamento automático de **60% para 40%**.
- Animes já vinculados a uma série do Jellyfin **não aparecem mais** no dropdown de vinculação, evitando duplicidade.

### Git / Versionamento
- Banco de dados `database/animes.db` **removido do rastreamento do Git**.
  - O banco local não será mais enviado para o GitHub, evitando conflitos entre Windows e Ubuntu.
  - Cada ambiente mantém seu próprio banco.

### Arquivos alterados
- `services/jellyfin.py`
- `templates/mapeamento_jellyfin.html`
- `.gitignore`
- `CHANGELOG.md`

---

## [1.1.0] - 2026-06-14

### Episódios assistidos
- Adicionada coluna `assistido` na tabela `episodios` (com `data_assistido` e `jellyfin_item_id`).
- Episódios marcados como assistidos **não são excluídos** em reset de anime ou reset completo.
- Animes com episódios assistidos **não podem mais ser excluídos** sem desmarcar os episódios primeiro.
- Monitoramento não baixa, não reprocessa e não reseta episódios já assistidos.

### Integração Jellyfin
- Quando o processamento Jellyfin detecta episódios assistidos, eles são marcados automaticamente como assistidos no web.
- Botão de olho na tela de detalhes do anime permite marcar/desmarcar episódios manualmente.
- Marcar/desmarcar manualmente sincroniza o status com o Jellyfin (via API `PlayedItems`).

### Arquivos alterados
- `database/models.py`
- `app/__init__.py`
- `services/jellyfin.py`
- `services/monitor.py`
- `templates/anime_detalhes.html`

---

## [1.0.0] - Versão base

- Versão inicial unificada do anime-downloader para Ubuntu Server.
- Integração com Jellyfin, políticas de exclusão/arquivamento, agendamento, bot Telegram e painel web.

---

## Regras para novas versões

Toda alteração no código **DEVE** gerar uma nova entrada neste `CHANGELOG.md`.

Passo a passo ao alterar o código:

1. Decida a próxima versão seguindo o versionamento semântico abaixo.
2. Edite este arquivo e adicione a nova versão no topo (logo abaixo desta seção).
3. Liste os arquivos alterados e explique o que mudou de forma clara.
4. Faça o `git add CHANGELOG.md` junto com os outros arquivos alterados.
5. Commit e push para o GitHub.

> **Nunca suba código sem atualizar o CHANGELOG primeiro.**
> Isso garante que qualquer IA ou pessoa que leia os arquivos saiba examente o que foi alterado e por quê.

## Como versionar

Use versionamento semântico: `MAJOR.MINOR.PATCH`.

- **MAJOR**: alteração grande que muda comportamento crítico (ex: mudança de banco, refactor total).
- **MINOR**: nova funcionalidade (ex: novo botão, nova integração, nova proteção).
- **PATCH**: correção de bug pequeno.

Exemplo: nova funcionalidade vira `1.3.0`; correção de bug vira `1.2.1`.

## Como criar uma release no GitHub

O Git salva todo o histórico automaticamente a cada `commit`. Para criar uma "versão" oficial (release/tag):

```bash
# Cria uma tag de versão

git tag -a v1.2.0 -m "Versão 1.2.0 - Melhorias no mapeamento e gitignore"

# Envia a tag para o GitHub

git push origin v1.2.0
```

Depois, no GitHub, é possível criar uma Release a partir dessa tag em **Releases > Draft a new release**.

---

> **Nota:** mantenha este arquivo sempre atualizado junto com cada alteração publicada.
