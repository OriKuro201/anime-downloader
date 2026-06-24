"""
Modelos de dados e gerenciamento do banco de dados SQLite.
"""
import sqlite3
import os
from contextlib import contextmanager
from datetime import datetime
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any
from config.settings import DATABASE_PATH, DATA_DIR


@dataclass
class Anime:
    id: Optional[int] = None
    nome: str = ""
    capa: str = ""  # Capa local (upload)
    capa_url: str = ""  # URL externa da capa (AniList/TMDB)
    url: str = ""
    site: str = ""
    pasta_destino: str = ""
    temporada: str = "01"  # Formato: 01, 02, 03, OVA, Especial
    episodio_inicial: int = 1
    baixar_a_partir_do_ep: int = 0
    politica_exclusao: str = "penultimo"  # penultimo, ultimo, arquivar
    jellyfin_id: str = ""  # ID da série no Jellyfin para mapeamento direto
    sinopse: str = ""
    total_eps: int = 0
    ano: int = 0
    generos: str = ""  # separados por vírgula
    id_anilist: int = 0
    id_tmdb: int = 0
    ativo: bool = True
    ultimo_episodio_encontrado: int = 0
    ultimo_episodio_baixado: int = 0
    criado_em: str = ""
    atualizado_em: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Episodio:
    id: Optional[int] = None
    anime_id: int = 0
    numero: int = 0  # Número relativo ao anime (começa em 1)
    titulo: str = ""
    url: str = ""
    m3u8_url: str = ""
    status_download: str = "pendente"  # pendente, baixando, completo, erro
    resolucao: str = ""
    tamanho_mb: float = 0.0
    data_download: str = ""
    criado_em: str = ""
    erro_msg: str = ""
    # Metadados do vídeo (extraídos via ffprobe)
    duracao: str = ""          # Ex: "23:45" ou "1425s"
    proporcao: str = ""        # Ex: "16:9"
    codec_video: str = ""      # Ex: "h264"
    codec_audio: str = ""      # Ex: "aac"
    fps: str = ""              # Ex: "23.976"
    bitrate: str = ""          # Ex: "2500 kbps"
    # Status de assistido (protegido contra reset/exclusão)
    assistido: int = 0         # 0 = não assistido, 1 = assistido
    data_assistido: str = ""   # ISO timestamp
    jellyfin_item_id: str = "" # ID do episódio no Jellyfin (para sincronização)
    # Cache de URLs m3u8 (Melhoria 3): timestamp de expiração do cache
    m3u8_expira_em: str = ""   # ISO timestamp quando o cache da URL expira

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Log:
    id: Optional[int] = None
    anime_id: Optional[int] = None
    mensagem: str = ""
    nivel: str = "info"  # info, warning, error, success
    data: str = ""
    anime_nome: str = ""  # Nome do anime para exibição

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class NovoLancamento:
    id: Optional[int] = None
    nome: str = ""
    url_topanimes: str = ""
    episodio: str = ""  # "8", "Filme", etc.
    tipo: str = "episodio"  # episodio, filme, ova
    site: str = "topanimes"
    data_lancamento: str = ""
    verificado_em: str = ""
    ignorado: int = 0  # 0/1
    adicionado_como_anime_id: Optional[int] = None
    capa_url: str = ""  # URL da capa do topanimes
    dub_leg: str = ""  # DUB, LEG, CH, ou vazio

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DatabaseManager:
    def __init__(self, db_path: str = DATABASE_PATH):
        self.db_path = db_path
        self._ensure_db_directory()
        self._init_db()

    def _ensure_db_directory(self):
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)

    @contextmanager
    def _get_connection(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Tabela de animes
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS animes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    capa TEXT DEFAULT '',
                    capa_url TEXT DEFAULT '',
                    url TEXT NOT NULL,
                    site TEXT NOT NULL,
                    pasta_destino TEXT DEFAULT '',
                    temporada TEXT DEFAULT '01',
                    episodio_inicial INTEGER DEFAULT 1,
                    baixar_a_partir_do_ep INTEGER DEFAULT 0,
                    politica_exclusao TEXT DEFAULT 'penultimo',
                    jellyfin_id TEXT DEFAULT '',
                    sinopse TEXT DEFAULT '',
                    total_eps INTEGER DEFAULT 0,
                    ano INTEGER DEFAULT 0,
                    generos TEXT DEFAULT '',
                    id_anilist INTEGER DEFAULT 0,
                    id_tmdb INTEGER DEFAULT 0,
                    ativo INTEGER DEFAULT 1,
                    ultimo_episodio_encontrado INTEGER DEFAULT 0,
                    ultimo_episodio_baixado INTEGER DEFAULT 0,
                    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
                    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Adicionar coluna temporada se não existir (migração)
            try:
                cursor.execute("SELECT temporada FROM animes LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE animes ADD COLUMN temporada TEXT DEFAULT '01'")

            # Adicionar coluna episodio_inicial se não existir (migração)
            try:
                cursor.execute("SELECT episodio_inicial FROM animes LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE animes ADD COLUMN episodio_inicial INTEGER DEFAULT 1")

            # Adicionar coluna baixar_a_partir_do_ep se não existir (migração)
            try:
                cursor.execute("SELECT baixar_a_partir_do_ep FROM animes LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE animes ADD COLUMN baixar_a_partir_do_ep INTEGER DEFAULT 0")

            # Adicionar coluna politica_exclusao se não existir (migração)
            try:
                cursor.execute("SELECT politica_exclusao FROM animes LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE animes ADD COLUMN politica_exclusao TEXT DEFAULT 'penultimo'")

            # Adicionar coluna jellyfin_id se não existir (migração)
            try:
                cursor.execute("SELECT jellyfin_id FROM animes LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE animes ADD COLUMN jellyfin_id TEXT DEFAULT ''")

            # Migrações Fase 1: metadados APIs
            for coluna, tipo in [
                ('capa_url', 'TEXT DEFAULT ""'),
                ('sinopse', 'TEXT DEFAULT ""'),
                ('total_eps', 'INTEGER DEFAULT 0'),
                ('ano', 'INTEGER DEFAULT 0'),
                ('generos', 'TEXT DEFAULT ""'),
                ('id_anilist', 'INTEGER DEFAULT 0'),
                ('id_tmdb', 'INTEGER DEFAULT 0'),
            ]:
                try:
                    cursor.execute(f"SELECT {coluna} FROM animes LIMIT 1")
                except sqlite3.OperationalError:
                    cursor.execute(f"ALTER TABLE animes ADD COLUMN {coluna} {tipo}")

            # Tabela de episódios
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS episodios (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    anime_id INTEGER NOT NULL,
                    numero INTEGER NOT NULL,
                    titulo TEXT DEFAULT '',
                    url TEXT DEFAULT '',
                    m3u8_url TEXT DEFAULT '',
                    status_download TEXT DEFAULT 'pendente',
                    resolucao TEXT DEFAULT '',
                    tamanho_mb REAL DEFAULT 0.0,
                    data_download TEXT,
                    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
                    erro_msg TEXT DEFAULT '',
                    FOREIGN KEY (anime_id) REFERENCES animes (id) ON DELETE CASCADE,
                    UNIQUE(anime_id, numero)
                )
            """)

            # Adicionar coluna erro_msg se não existir (migração)
            try:
                cursor.execute("SELECT erro_msg FROM episodios LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE episodios ADD COLUMN erro_msg TEXT DEFAULT ''")

            # Adicionar colunas de metadados de vídeo (migração)
            for coluna, tipo in [
                ('duracao', 'TEXT DEFAULT ""'),
                ('proporcao', 'TEXT DEFAULT ""'),
                ('codec_video', 'TEXT DEFAULT ""'),
                ('codec_audio', 'TEXT DEFAULT ""'),
                ('fps', 'TEXT DEFAULT ""'),
                ('bitrate', 'TEXT DEFAULT ""'),
            ]:
                try:
                    cursor.execute(f"SELECT {coluna} FROM episodios LIMIT 1")
                except sqlite3.OperationalError:
                    cursor.execute(f"ALTER TABLE episodios ADD COLUMN {coluna} {tipo}")

            # Adicionar colunas de status assistido (migração)
            for coluna, tipo in [
                ('assistido', 'INTEGER DEFAULT 0'),
                ('data_assistido', 'TEXT DEFAULT ""'),
                ('jellyfin_item_id', 'TEXT DEFAULT ""'),
            ]:
                try:
                    cursor.execute(f"SELECT {coluna} FROM episodios LIMIT 1")
                except sqlite3.OperationalError:
                    cursor.execute(f"ALTER TABLE episodios ADD COLUMN {coluna} {tipo}")

            # Tabela de logs
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    anime_id INTEGER,
                    mensagem TEXT NOT NULL,
                    nivel TEXT DEFAULT 'info',
                    data TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (anime_id) REFERENCES animes (id) ON DELETE CASCADE
                )
            """)

            # Índices
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_animes_ativo ON animes(ativo)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_episodios_anime ON episodios(anime_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_logs_anime ON logs(anime_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_logs_data ON logs(data)')

            # Tabela de configurações gerais
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS configuracoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    chave TEXT UNIQUE NOT NULL,
                    valor TEXT DEFAULT '',
                    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Tabela de configurações do Jellyfin
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS jellyfin_config (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT DEFAULT '',
                    api_key TEXT DEFAULT '',
                    biblioteca_id TEXT DEFAULT '',
                    ativo INTEGER DEFAULT 0,
                    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Tabela de horários agendados
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS horarios_agendados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    horario TEXT NOT NULL,
                    criado_em TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Tabela de horários específicos para processamento Jellyfin
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS horarios_jellyfin (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    horario TEXT NOT NULL,
                    criado_em TEXT DEFAULT CURRENT_TIMESTAMP
                )
            """)

            # Tabela de episódios já processados (excluídos/arquivados após assistir)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS episodios_processados (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    anime_id INTEGER NOT NULL,
                    numero INTEGER NOT NULL,
                    acao TEXT DEFAULT 'excluido',
                    data TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (anime_id) REFERENCES animes (id) ON DELETE CASCADE,
                    UNIQUE(anime_id, numero)
                )
            """)

            # Tabela de exceções de mapeamento (séries desvinculadas manualmente)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS mapeamento_excecoes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    jellyfin_id TEXT NOT NULL,
                    anime_id INTEGER NOT NULL,
                    data TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(jellyfin_id, anime_id)
                )
            """)

            # Tabela de novos lançamentos descobertos (Fase 2)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS novos_lancamentos (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    nome TEXT NOT NULL,
                    url_topanimes TEXT NOT NULL,
                    episodio TEXT DEFAULT '',
                    tipo TEXT DEFAULT 'episodio',
                    site TEXT DEFAULT 'topanimes',
                    data_lancamento TEXT DEFAULT '',
                    verificado_em TEXT DEFAULT CURRENT_TIMESTAMP,
                    ignorado INTEGER DEFAULT 0,
                    adicionado_como_anime_id INTEGER DEFAULT NULL,
                    capa_url TEXT DEFAULT '',
                    dub_leg TEXT DEFAULT '',
                    UNIQUE(nome, url_topanimes, episodio, dub_leg)
                )
            """)

            # Tabela de fila de retentativa (Dead Letter Queue) — Melhoria 1
            # Registra episódios com erro de download para retentativa com backoff exponencial
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS fila_retentativa (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episodio_id INTEGER NOT NULL,
                    anime_id INTEGER NOT NULL,
                    tentativas INTEGER DEFAULT 0,
                    ultimo_erro TEXT DEFAULT '',
                    proxima_tentativa TEXT DEFAULT '',
                    criado_em TEXT DEFAULT CURRENT_TIMESTAMP,
                    atualizado_em TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (episodio_id) REFERENCES episodios (id) ON DELETE CASCADE,
                    FOREIGN KEY (anime_id) REFERENCES animes (id) ON DELETE CASCADE,
                    UNIQUE(episodio_id)
                )
            """)

            # Migração: adicionar coluna m3u8_expira_em em episodios (Melhoria 3 - cache de URLs)
            try:
                cursor.execute("SELECT m3u8_expira_em FROM episodios LIMIT 1")
            except sqlite3.OperationalError:
                cursor.execute("ALTER TABLE episodios ADD COLUMN m3u8_expira_em TEXT DEFAULT ''")

            # Índice para fila de retentativa
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_fila_retentativa_proxima ON fila_retentativa(proxima_tentativa)')

            conn.commit()

    # ===== Operações com Animes =====

    def create_anime(self, anime: Anime) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO animes (nome, capa, capa_url, url, site, pasta_destino, temporada, episodio_inicial, baixar_a_partir_do_ep, politica_exclusao, jellyfin_id, sinopse, total_eps, ano, generos, id_anilist, id_tmdb, ativo, criado_em, atualizado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """, (anime.nome, anime.capa, anime.capa_url, anime.url, anime.site, anime.pasta_destino, anime.temporada, anime.episodio_inicial, anime.baixar_a_partir_do_ep, anime.politica_exclusao, anime.jellyfin_id, anime.sinopse, anime.total_eps, anime.ano, anime.generos, anime.id_anilist, anime.id_tmdb, 1 if anime.ativo else 0))
            conn.commit()
            return cursor.lastrowid

    def get_anime(self, anime_id: int) -> Optional[Anime]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM animes WHERE id = ?', (anime_id,))
            row = cursor.fetchone()
            return self._row_to_anime(row) if row else None

    def get_anime_by_url(self, url: str) -> Optional[Anime]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM animes WHERE url = ?', (url,))
            row = cursor.fetchone()
            return self._row_to_anime(row) if row else None

    def get_anime_by_slug(self, slug: str) -> Optional[Anime]:
        """Busca um anime pelo slug do nome (URL-friendly).

        Tenta correspondência exata do slug primeiro, depois fuzzy.
        """
        from config.settings import slugify as _slugify
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM animes ORDER BY nome')
            rows = cursor.fetchall()
            for row in rows:
                if _slugify(row['nome']) == slug:
                    return self._row_to_anime(row)
            # Se não encontrou exato, tenta correspondência parcial
            for row in rows:
                if slug in _slugify(row['nome']) or _slugify(row['nome']) in slug:
                    return self._row_to_anime(row)
            return None

    def get_anime_by_ref(self, ref: str) -> Optional[Anime]:
        """Busca anime por slug OU por ID (para compatibilidade).

        Se ref for numérico, busca por ID.
        Caso contrário, busca por slug.
        """
        if ref.isdigit():
            return self.get_anime(int(ref))
        return self.get_anime_by_slug(ref)

    def get_all_animes(self, ativos_only: bool = False) -> List[Anime]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if ativos_only:
                cursor.execute('SELECT * FROM animes WHERE ativo = 1 ORDER BY nome')
            else:
                cursor.execute('SELECT * FROM animes ORDER BY nome')
            rows = cursor.fetchall()
            return [self._row_to_anime(row) for row in rows]

    def update_anime(self, anime: Anime) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE animes SET
                    nome = ?, capa = ?, capa_url = ?, url = ?, site = ?, pasta_destino = ?, temporada = ?, episodio_inicial = ?, baixar_a_partir_do_ep = ?, politica_exclusao = ?, jellyfin_id = ?,
                    sinopse = ?, total_eps = ?, ano = ?, generos = ?, id_anilist = ?, id_tmdb = ?,
                    ativo = ?, ultimo_episodio_encontrado = ?, ultimo_episodio_baixado = ?,
                    atualizado_em = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (anime.nome, anime.capa, anime.capa_url, anime.url, anime.site, anime.pasta_destino, anime.temporada, anime.episodio_inicial, anime.baixar_a_partir_do_ep, anime.politica_exclusao, anime.jellyfin_id,
                  anime.sinopse, anime.total_eps, anime.ano, anime.generos, anime.id_anilist, anime.id_tmdb,
                  1 if anime.ativo else 0, anime.ultimo_episodio_encontrado, anime.ultimo_episodio_baixado, anime.id))
            conn.commit()
            return cursor.rowcount > 0

    def delete_anime(self, anime_id: int, force: bool = False) -> bool:
        """Remove um anime. Retorna False se houver episódios assistidos (protegidos).

        Args:
            anime_id: ID do anime a remover.
            force: Se True, ignora a proteção de episódios assistidos e remove tudo.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if not force:
                # Impede exclusão se houver episódios assistidos
                cursor.execute('SELECT COUNT(*) FROM episodios WHERE anime_id = ? AND assistido = 1', (anime_id,))
                if cursor.fetchone()[0] > 0:
                    return False
            cursor.execute('DELETE FROM animes WHERE id = ?', (anime_id,))
            conn.commit()
            return cursor.rowcount > 0

    def reset_anime_data(self, anime_id: int) -> bool:
        """Reseta todos os dados de um anime (episódios e logs) mas mantém o cadastro.

        Episódios marcados como assistido são preservados no banco.
        """
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # Deleta todos os episódios EXCETO os assistidos
            cursor.execute('DELETE FROM episodios WHERE anime_id = ? AND assistido = 0', (anime_id,))
            episodios_deletados = cursor.rowcount
            # Deleta todos os logs
            cursor.execute('DELETE FROM logs WHERE anime_id = ?', (anime_id,))
            logs_deletados = cursor.rowcount
            # Recalcula estatísticas com base nos episódios restantes (assistidos)
            cursor.execute('SELECT COALESCE(MAX(numero), 0) FROM episodios WHERE anime_id = ?', (anime_id,))
            ultimo_encontrado = cursor.fetchone()[0]
            cursor.execute(
                'SELECT COALESCE(MAX(numero), 0) FROM episodios WHERE anime_id = ? AND status_download = "completo"',
                (anime_id,)
            )
            ultimo_baixado = cursor.fetchone()[0]
            cursor.execute("""
                UPDATE animes SET
                    ultimo_episodio_encontrado = ?,
                    ultimo_episodio_baixado = ?,
                    atualizado_em = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (ultimo_encontrado, ultimo_baixado, anime_id))
            conn.commit()
            return True

    def update_anime_stats(self, anime_id: int, ultimo_encontrado: int = None, ultimo_baixado: int = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            updates = []
            params = []
            if ultimo_encontrado is not None:
                updates.append('ultimo_episodio_encontrado = ?')
                params.append(ultimo_encontrado)
            if ultimo_baixado is not None:
                updates.append('ultimo_episodio_baixado = ?')
                params.append(ultimo_baixado)
            if updates:
                params.append(anime_id)
                cursor.execute(f"UPDATE animes SET {', '.join(updates)}, atualizado_em = CURRENT_TIMESTAMP WHERE id = ?", params)
                conn.commit()

    # ===== Operações com Configurações =====

    def get_config(self, chave: str, default: str = '') -> str:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT valor FROM configuracoes WHERE chave = ?', (chave,))
            row = cursor.fetchone()
            return row['valor'] if row else default

    def set_config(self, chave: str, valor: str):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO configuracoes (chave, valor, atualizado_em)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(chave) DO UPDATE SET
                    valor = excluded.valor,
                    atualizado_em = CURRENT_TIMESTAMP
            """, (chave, valor))
            conn.commit()

    def get_all_configs(self) -> Dict[str, str]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT chave, valor FROM configuracoes')
            return {row['chave']: row['valor'] for row in cursor.fetchall()}

    # ===== Configurações do Jellyfin =====

    def get_jellyfin_config(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM jellyfin_config LIMIT 1')
            row = cursor.fetchone()
            if row:
                return {
                    'id': row['id'],
                    'url': row['url'] or '',
                    'api_key': row['api_key'] or '',
                    'biblioteca_id': row['biblioteca_id'] or '',
                    'ativo': bool(row['ativo'])
                }
            return {'id': None, 'url': '', 'api_key': '', 'biblioteca_id': '', 'ativo': False}

    def save_jellyfin_config(self, url: str, api_key: str, biblioteca_id: str, ativo: bool):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT id FROM jellyfin_config LIMIT 1')
            row = cursor.fetchone()
            if row:
                cursor.execute("""
                    UPDATE jellyfin_config SET
                        url = ?, api_key = ?, biblioteca_id = ?, ativo = ?, atualizado_em = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (url, api_key, biblioteca_id, 1 if ativo else 0, row['id']))
            else:
                cursor.execute("""
                    INSERT INTO jellyfin_config (url, api_key, biblioteca_id, ativo, atualizado_em)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (url, api_key, biblioteca_id, 1 if ativo else 0))
            conn.commit()

    # ===== Horários Agendados =====

    def get_horarios_agendados(self) -> List[Dict[str, Any]]:
        """Retorna horários agendados com id e horario."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT id, horario FROM horarios_agendados ORDER BY horario')
            return [{'id': row['id'], 'horario': row['horario']} for row in cursor.fetchall()]

    def add_horario_agendado(self, horario: str) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('INSERT INTO horarios_agendados (horario) VALUES (?)', (horario,))
                conn.commit()
                return True
        except sqlite3.IntegrityError:
            return False

    def delete_horario_agendado(self, horario_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM horarios_agendados WHERE id = ?', (horario_id,))
            conn.commit()
            return cursor.rowcount > 0

    # ===== Horários Jellyfin =====

    def get_horarios_jellyfin(self) -> List[Dict[str, Any]]:
        """Retorna horários agendados para processamento Jellyfin."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT id, horario FROM horarios_jellyfin ORDER BY horario')
            return [{'id': row['id'], 'horario': row['horario']} for row in cursor.fetchall()]

    def add_horario_jellyfin(self, horario: str) -> bool:
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute('INSERT INTO horarios_jellyfin (horario) VALUES (?)', (horario,))
                conn.commit()
                return True
        except sqlite3.IntegrityError:
            return False

    def delete_horario_jellyfin(self, horario_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM horarios_jellyfin WHERE id = ?', (horario_id,))
            conn.commit()
            return cursor.rowcount > 0

    # ===== Episódios Processados (Jellyfin) =====

    def add_episodio_processado(self, anime_id: int, numero: int, acao: str):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO episodios_processados (anime_id, numero, acao, data)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(anime_id, numero) DO UPDATE SET
                    acao = excluded.acao,
                    data = CURRENT_TIMESTAMP
            """, (anime_id, numero, acao))
            conn.commit()

    def is_episodio_processado(self, anime_id: int, numero: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM episodios_processados WHERE anime_id = ? AND numero = ?', (anime_id, numero))
            return cursor.fetchone() is not None

    # ===== Exceções de Mapeamento Jellyfin =====

    def add_mapeamento_excecao(self, jellyfin_id: str, anime_id: int) -> bool:
        """Registra que uma série do Jellyfin não deve ser mapeada automaticamente para um anime."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    INSERT INTO mapeamento_excecoes (jellyfin_id, anime_id, data)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(jellyfin_id, anime_id) DO UPDATE SET
                        data = CURRENT_TIMESTAMP
                """, (jellyfin_id, anime_id))
                conn.commit()
                return True
        except Exception as e:
            print(f"[ERRO] add_mapeamento_excecao: {e}")
            return False

    def is_mapeamento_excecao(self, jellyfin_id: str, anime_id: int) -> bool:
        """Verifica se uma série do Jellyfin está na lista de exceções para um anime."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT 1 FROM mapeamento_excecoes WHERE jellyfin_id = ? AND anime_id = ?',
                (jellyfin_id, anime_id)
            )
            return cursor.fetchone() is not None

    def delete_mapeamento_excecao(self, jellyfin_id: str, anime_id: int) -> bool:
        """Remove uma exceção de mapeamento."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'DELETE FROM mapeamento_excecoes WHERE jellyfin_id = ? AND anime_id = ?',
                (jellyfin_id, anime_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    def get_mapeamento_excecoes(self, jellyfin_id: str = None) -> List[Dict[str, Any]]:
        """Retorna exceções de mapeamento, opcionalmente filtradas por jellyfin_id."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if jellyfin_id:
                cursor.execute(
                    'SELECT * FROM mapeamento_excecoes WHERE jellyfin_id = ? ORDER BY data DESC',
                    (jellyfin_id,)
                )
            else:
                cursor.execute('SELECT * FROM mapeamento_excecoes ORDER BY data DESC')
            return [dict(row) for row in cursor.fetchall()]

    def get_episodios_processados(self, anime_id: int = None) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if anime_id:
                cursor.execute('SELECT * FROM episodios_processados WHERE anime_id = ? ORDER BY data DESC', (anime_id,))
            else:
                cursor.execute('SELECT * FROM episodios_processados ORDER BY data DESC')
            return [dict(row) for row in cursor.fetchall()]

    # ===== Episódios Assistidos (protegidos) =====

    def set_episodio_assistido(self, episodio_id: int, assistido: bool, data_assistido: str = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if assistido:
                if data_assistido is None:
                    data_assistido = datetime.now().isoformat()
                cursor.execute(
                    'UPDATE episodios SET assistido = 1, data_assistido = ? WHERE id = ?',
                    (data_assistido, episodio_id)
                )
            else:
                cursor.execute(
                    'UPDATE episodios SET assistido = 0, data_assistido = "" WHERE id = ?',
                    (episodio_id,)
                )
            conn.commit()

    def is_episodio_assistido(self, anime_id: int, numero: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT 1 FROM episodios WHERE anime_id = ? AND numero = ? AND assistido = 1',
                (anime_id, numero)
            )
            return cursor.fetchone() is not None

    def get_episodios_assistidos(self, anime_id: int) -> List[int]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                'SELECT numero FROM episodios WHERE anime_id = ? AND assistido = 1 ORDER BY numero',
                (anime_id,)
            )
            return [row[0] for row in cursor.fetchall()]

    def _row_to_anime(self, row: sqlite3.Row) -> Anime:
        # sqlite3.Row não tem .get(), então usamos try/except ou verificamos keys
        keys = row.keys()
        return Anime(
            id=row['id'],
            nome=row['nome'],
            capa=row['capa'],
            capa_url=row['capa_url'] if 'capa_url' in keys else '',
            url=row['url'],
            site=row['site'],
            pasta_destino=row['pasta_destino'],
            temporada=row['temporada'] if 'temporada' in keys else '01',
            episodio_inicial=row['episodio_inicial'] if 'episodio_inicial' in keys else 1,
            baixar_a_partir_do_ep=row['baixar_a_partir_do_ep'] if 'baixar_a_partir_do_ep' in keys else 0,
            politica_exclusao=row['politica_exclusao'] if 'politica_exclusao' in keys else 'penultimo',
            jellyfin_id=row['jellyfin_id'] if 'jellyfin_id' in keys else '',
            sinopse=row['sinopse'] if 'sinopse' in keys else '',
            total_eps=row['total_eps'] if 'total_eps' in keys else 0,
            ano=row['ano'] if 'ano' in keys else 0,
            generos=row['generos'] if 'generos' in keys else '',
            id_anilist=row['id_anilist'] if 'id_anilist' in keys else 0,
            id_tmdb=row['id_tmdb'] if 'id_tmdb' in keys else 0,
            ativo=bool(row['ativo']),
            ultimo_episodio_encontrado=row['ultimo_episodio_encontrado'],
            ultimo_episodio_baixado=row['ultimo_episodio_baixado'],
            criado_em=row['criado_em'],
            atualizado_em=row['atualizado_em']
        )

    # ===== Operações com Episódios =====

    def create_or_update_episodio(self, episodio: Episodio) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO episodios (anime_id, numero, titulo, url, m3u8_url, status_download, resolucao, tamanho_mb,
                                      duracao, proporcao, codec_video, codec_audio, fps, bitrate, criado_em)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(anime_id, numero) DO UPDATE SET
                    titulo = excluded.titulo,
                    url = excluded.url,
                    m3u8_url = excluded.m3u8_url,
                    status_download = excluded.status_download,
                    resolucao = excluded.resolucao,
                    tamanho_mb = excluded.tamanho_mb,
                    duracao = excluded.duracao,
                    proporcao = excluded.proporcao,
                    codec_video = excluded.codec_video,
                    codec_audio = excluded.codec_audio,
                    fps = excluded.fps,
                    bitrate = excluded.bitrate
            """, (episodio.anime_id, episodio.numero, episodio.titulo, episodio.url, episodio.m3u8_url,
                  episodio.status_download, episodio.resolucao, episodio.tamanho_mb,
                  episodio.duracao, episodio.proporcao, episodio.codec_video, episodio.codec_audio,
                  episodio.fps, episodio.bitrate))
            conn.commit()
            return cursor.lastrowid or episodio.id

    def get_episodios_by_anime(self, anime_id: int, status: str = None) -> List[Episodio]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if status:
                cursor.execute("SELECT * FROM episodios WHERE anime_id = ? AND status_download = ? ORDER BY numero", (anime_id, status))
            else:
                cursor.execute("SELECT * FROM episodios WHERE anime_id = ? ORDER BY numero", (anime_id,))
            rows = cursor.fetchall()
            return [self._row_to_episodio(row) for row in rows]

    def get_episodio(self, episodio_id: int) -> Optional[Episodio]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM episodios WHERE id = ?', (episodio_id,))
            row = cursor.fetchone()
            return self._row_to_episodio(row) if row else None

    def get_episodio_by_numero(self, anime_id: int, numero: int) -> Optional[Episodio]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM episodios WHERE anime_id = ? AND numero = ?', (anime_id, numero))
            row = cursor.fetchone()
            return self._row_to_episodio(row) if row else None

    def update_episodio_status(self, episodio_id: int, status: str, resolucao: str = None, tamanho_mb: float = None,
                               erro_msg: str = None, duracao: str = None, proporcao: str = None,
                               codec_video: str = None, codec_audio: str = None, fps: str = None, bitrate: str = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            updates = ['status_download = ?']
            params = [status]
            if resolucao is not None:
                updates.append('resolucao = ?')
                params.append(resolucao)
            if tamanho_mb is not None:
                updates.append('tamanho_mb = ?')
                params.append(tamanho_mb)
            if erro_msg is not None:
                updates.append('erro_msg = ?')
                params.append(erro_msg)
            if duracao is not None:
                updates.append('duracao = ?')
                params.append(duracao)
            if proporcao is not None:
                updates.append('proporcao = ?')
                params.append(proporcao)
            if codec_video is not None:
                updates.append('codec_video = ?')
                params.append(codec_video)
            if codec_audio is not None:
                updates.append('codec_audio = ?')
                params.append(codec_audio)
            if fps is not None:
                updates.append('fps = ?')
                params.append(fps)
            if bitrate is not None:
                updates.append('bitrate = ?')
                params.append(bitrate)
            if status == 'completo':
                updates.append("data_download = CURRENT_TIMESTAMP")
            params.append(episodio_id)
            cursor.execute(f"UPDATE episodios SET {', '.join(updates)} WHERE id = ?", params)
            conn.commit()

    def delete_episodio(self, episodio_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM episodios WHERE id = ?', (episodio_id,))
            conn.commit()
            return cursor.rowcount > 0

    def _row_to_episodio(self, row: sqlite3.Row) -> Episodio:
        keys = row.keys()
        return Episodio(
            id=row['id'],
            anime_id=row['anime_id'],
            numero=row['numero'],
            titulo=row['titulo'],
            url=row['url'],
            m3u8_url=row['m3u8_url'],
            status_download=row['status_download'],
            resolucao=row['resolucao'] if 'resolucao' in keys else '',
            tamanho_mb=row['tamanho_mb'] if 'tamanho_mb' in keys else 0.0,
            data_download=row['data_download'] if row['data_download'] else '',
            criado_em=row['criado_em'],
            erro_msg=row['erro_msg'] if 'erro_msg' in keys else '',
            duracao=row['duracao'] if 'duracao' in keys else '',
            proporcao=row['proporcao'] if 'proporcao' in keys else '',
            codec_video=row['codec_video'] if 'codec_video' in keys else '',
            codec_audio=row['codec_audio'] if 'codec_audio' in keys else '',
            fps=row['fps'] if 'fps' in keys else '',
            bitrate=row['bitrate'] if 'bitrate' in keys else '',
            assistido=row['assistido'] if 'assistido' in keys else 0,
            data_assistido=row['data_assistido'] if 'data_assistido' in keys else '',
            jellyfin_item_id=row['jellyfin_item_id'] if 'jellyfin_item_id' in keys else '',
            m3u8_expira_em=row['m3u8_expira_em'] if 'm3u8_expira_em' in keys else ''
        )

    # ===== Operações com Logs =====

    def add_log(self, mensagem: str, nivel: str = 'info', anime_id: int = None):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO logs (anime_id, mensagem, nivel, data)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            """, (anime_id, mensagem, nivel))
            conn.commit()

    def get_logs(self, anime_id: int = None, nivel: str = None, limit: int = 100) -> List[Log]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            query = 'SELECT l.*, a.nome as anime_nome FROM logs l LEFT JOIN animes a ON l.anime_id = a.id WHERE 1=1'
            params = []
            if anime_id:
                query += ' AND l.anime_id = ?'
                params.append(anime_id)
            if nivel:
                query += ' AND l.nivel = ?'
                params.append(nivel)
            query += ' ORDER BY l.data DESC LIMIT ?'
            params.append(limit)
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [self._row_to_log(row) for row in rows]

    def clear_old_logs(self, days: int = 30):
        with self._get_connection() as conn:
            cursor = conn.cursor()
            query = f"DELETE FROM logs WHERE data < datetime('now', '-{days} days')"
            cursor.execute(query)
            conn.commit()

    def _row_to_log(self, row: sqlite3.Row) -> Log:
        keys = row.keys()
        return Log(
            id=row['id'],
            anime_id=row['anime_id'],
            mensagem=row['mensagem'],
            nivel=row['nivel'],
            data=row['data'],
            anime_nome=row['anime_nome'] if 'anime_nome' in keys else ''
        )

    # ===== Estatísticas =====

    def get_stats(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()

            # Total de animes
            cursor.execute('SELECT COUNT(*) FROM animes')
            total_animes = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM animes WHERE ativo = 1')
            animes_ativos = cursor.fetchone()[0]

            # Total de episódios
            cursor.execute('SELECT COUNT(*) FROM episodios')
            total_episodios = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM episodios WHERE status_download = "completo"')
            episodios_completos = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM episodios WHERE status_download = "baixando"')
            episodios_baixando = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM episodios WHERE status_download = "erro"')
            episodios_erro = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM episodios WHERE assistido = 1')
            episodios_assistidos = cursor.fetchone()[0]

            cursor.execute('SELECT COUNT(*) FROM episodios WHERE status_download = "completo" AND assistido = 0')
            episodios_pendentes_assistir = cursor.fetchone()[0]

            # Animes com erros (para filtro rápido na tela de erros)
            cursor.execute("""
                SELECT DISTINCT a.id, a.nome, a.capa, COUNT(e.id) as qtd_erros
                FROM animes a
                JOIN episodios e ON a.id = e.anime_id
                WHERE e.status_download = 'erro'
                GROUP BY a.id, a.nome, a.capa
                ORDER BY qtd_erros DESC
            """)
            animes_com_erro = cursor.fetchall()

            # Últimos episódios baixados
            cursor.execute("""
                SELECT e.*, a.nome as anime_nome FROM episodios e
                JOIN animes a ON e.anime_id = a.id
                WHERE e.status_download = 'completo'
                ORDER BY e.data_download DESC LIMIT 5
            """)
            ultimos_baixados = cursor.fetchall()

            # Últimos erros
            cursor.execute("""
                SELECT l.*, a.nome as anime_nome FROM logs l
                LEFT JOIN animes a ON l.anime_id = a.id
                WHERE l.nivel = 'error'
                ORDER BY l.data DESC LIMIT 5
            """)
            ultimos_erros = cursor.fetchall()

            return {
                'total_animes': total_animes,
                'animes_ativos': animes_ativos,
                'total_episodios': total_episodios,
                'episodios_completos': episodios_completos,
                'episodios_baixando': episodios_baixando,
                'episodios_erro': episodios_erro,
                'episodios_assistidos': episodios_assistidos,
                'episodios_pendentes_assistir': episodios_pendentes_assistir,
                'animes_com_erro': [dict(row) for row in animes_com_erro],
                'ultimos_baixados': [dict(row) for row in ultimos_baixados],
                'ultimos_erros': [dict(row) for row in ultimos_erros]
            }


    # ===== Operações com Novos Lançamentos (Discovery) =====

    def create_novo_lancamento(self, lancamento: NovoLancamento) -> int:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO novos_lancamentos (nome, url_topanimes, episodio, tipo, site, data_lancamento, verificado_em, ignorado, adicionado_como_anime_id, capa_url, dub_leg)
                VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?, ?, ?, ?)
                ON CONFLICT(nome, url_topanimes, episodio, dub_leg) DO UPDATE SET
                    verificado_em = excluded.verificado_em,
                    data_lancamento = excluded.data_lancamento,
                    capa_url = excluded.capa_url
            """, (lancamento.nome, lancamento.url_topanimes, lancamento.episodio, lancamento.tipo, lancamento.site, lancamento.data_lancamento, lancamento.ignorado, lancamento.adicionado_como_anime_id, lancamento.capa_url, lancamento.dub_leg))
            conn.commit()
            return cursor.lastrowid or lancamento.id

    def get_novos_lancamentos(self, ignorados: bool = False, limit: int = 100) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if ignorados:
                cursor.execute('SELECT * FROM novos_lancamentos ORDER BY verificado_em DESC LIMIT ?', (limit,))
            else:
                cursor.execute('SELECT * FROM novos_lancamentos WHERE ignorado = 0 AND adicionado_como_anime_id IS NULL ORDER BY verificado_em DESC LIMIT ?', (limit,))
            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_novo_lancamento(self, lancamento_id: int) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM novos_lancamentos WHERE id = ?', (lancamento_id,))
            row = cursor.fetchone()
            return dict(row) if row else None

    def ignorar_novo_lancamento(self, lancamento_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE novos_lancamentos SET ignorado = 1 WHERE id = ?', (lancamento_id,))
            conn.commit()
            return cursor.rowcount > 0

    def vincular_novo_lancamento(self, lancamento_id: int, anime_id: int) -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE novos_lancamentos SET adicionado_como_anime_id = ? WHERE id = ?', (anime_id, lancamento_id))
            conn.commit()
            return cursor.rowcount > 0

    def is_lancamento_existente(self, nome: str, episodio: str, dub_leg: str = '') -> bool:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT 1 FROM novos_lancamentos WHERE nome = ? AND episodio = ? AND dub_leg = ?', (nome, episodio, dub_leg))
            return cursor.fetchone() is not None

    def get_stats_novos_lancamentos(self) -> Dict[str, Any]:
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM novos_lancamentos')
            total = cursor.fetchone()[0]
            cursor.execute('SELECT COUNT(*) FROM novos_lancamentos WHERE ignorado = 0 AND adicionado_como_anime_id IS NULL')
            pendentes = cursor.fetchone()[0]
            cursor.execute('SELECT COUNT(*) FROM novos_lancamentos WHERE adicionado_como_anime_id IS NOT NULL')
            adicionados = cursor.fetchone()[0]
            return {'total': total, 'pendentes': pendentes, 'adicionados': adicionados, 'ignorados': total - pendentes - adicionados}

    # ===== Fila de Retentativa (Dead Letter Queue) — Melhoria 1 =====

    def adicionar_fila_retentativa(self, episodio_id: int, anime_id: int, erro_msg: str = '') -> bool:
        """Adiciona ou atualiza um episódio na fila de retentativa com backoff exponencial."""
        from config.settings import RETRY_BACKOFF_HOURS
        with self._get_connection() as conn:
            cursor = conn.cursor()
            # Verifica se já existe
            cursor.execute('SELECT tentativas FROM fila_retentativa WHERE episodio_id = ?', (episodio_id,))
            row = cursor.fetchone()
            tentativas = (row[0] if row else 0) + 1
            # Calcula próxima tentativa com backoff exponencial
            from datetime import datetime, timedelta
            idx_backoff = min(tentativas - 1, len(RETRY_BACKOFF_HOURS) - 1)
            horas_espera = RETRY_BACKOFF_HOURS[idx_backoff]
            proxima = (datetime.now() + timedelta(hours=horas_espera)).strftime('%Y-%m-%d %H:%M:%S')
            if row:
                cursor.execute("""
                    UPDATE fila_retentativa SET
                        tentativas = ?, ultimo_erro = ?, proxima_tentativa = ?,
                        atualizado_em = CURRENT_TIMESTAMP
                    WHERE episodio_id = ?
                """, (tentativas, erro_msg[:500], proxima, episodio_id))
            else:
                cursor.execute("""
                    INSERT INTO fila_retentativa (episodio_id, anime_id, tentativas, ultimo_erro, proxima_tentativa)
                    VALUES (?, ?, ?, ?, ?)
                """, (episodio_id, anime_id, tentativas, erro_msg[:500], proxima))
            conn.commit()
            return True

    def remover_fila_retentativa(self, episodio_id: int) -> bool:
        """Remove um episódio da fila de retentativa (após sucesso ou reset manual)."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM fila_retentativa WHERE episodio_id = ?', (episodio_id,))
            conn.commit()
            return cursor.rowcount > 0

    def get_episodios_para_retentativa(self) -> List[Dict[str, Any]]:
        """Retorna episódios na fila de retentativa cuja próxima tentativa já chegou."""
        from datetime import datetime
        agora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT fr.*, e.numero as ep_numero, e.status_download, e.erro_msg,
                       a.nome as anime_nome, a.site as anime_site, a.url as anime_url,
                       a.pasta_destino, a.temporada, a.episodio_inicial
                FROM fila_retentativa fr
                JOIN episodios e ON fr.episodio_id = e.id
                JOIN animes a ON fr.anime_id = a.id
                WHERE fr.proxima_tentativa <= ? AND e.status_download = 'erro'
                ORDER BY fr.proxima_tentativa ASC
            """, (agora,))
            return [dict(row) for row in cursor.fetchall()]

    def get_fila_retentativa_completa(self) -> List[Dict[str, Any]]:
        """Retorna toda a fila de retentativa para visualização no painel."""
        from config.settings import RETRY_MAX_ATTEMPTS
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT fr.*, e.numero as ep_numero, e.status_download,
                       a.nome as anime_nome
                FROM fila_retentativa fr
                JOIN episodios e ON fr.episodio_id = e.id
                JOIN animes a ON fr.anime_id = a.id
                ORDER BY fr.proxima_tentativa ASC
            """)
            rows = [dict(row) for row in cursor.fetchall()]
            for r in rows:
                r['max_tentativas'] = RETRY_MAX_ATTEMPTS
                r['esgotado'] = r['tentativas'] >= RETRY_MAX_ATTEMPTS
            return rows

    def get_stats_fila_retentativa(self) -> Dict[str, Any]:
        """Retorna estatísticas da fila de retentativa."""
        from config.settings import RETRY_MAX_ATTEMPTS
        from datetime import datetime
        agora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT COUNT(*) FROM fila_retentativa')
            total = cursor.fetchone()[0]
            cursor.execute('SELECT COUNT(*) FROM fila_retentativa WHERE proxima_tentativa <= ?', (agora,))
            prontos = cursor.fetchone()[0]
            cursor.execute(f'SELECT COUNT(*) FROM fila_retentativa WHERE tentativas >= {RETRY_MAX_ATTEMPTS}')
            esgotados = cursor.fetchone()[0]
            return {'total': total, 'prontos': prontos, 'esgotados': esgotados, 'max_tentativas': RETRY_MAX_ATTEMPTS}

    def limpar_fila_retentativa_esgotada(self) -> int:
        """Remove episódios da fila que atingiram o máximo de tentativas."""
        from config.settings import RETRY_MAX_ATTEMPTS
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(f'DELETE FROM fila_retentativa WHERE tentativas >= {RETRY_MAX_ATTEMPTS}')
            conn.commit()
            return cursor.rowcount


# Instância global do banco de dados
db = DatabaseManager()