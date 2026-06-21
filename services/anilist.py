"""
Serviço de integração com a API AniList (GraphQL) para metadados de animes.

Busca pública (sem autenticação) por nome, temporada, ID.
Retorna: título, sinopse, capa, eps, status, temporada, ano, gêneros.
"""
import requests
import time
from typing import List, Dict, Optional, Any
from functools import lru_cache

ANILIST_API_URL = "https://graphql.anilist.co"

# Cache em memória para buscas recentes (evita rate limit)
_mem_cache: Dict[str, Any] = {}
_CACHE_TTL_SECONDS = 300  # 5 minutos


def _cache_get(key: str) -> Optional[Any]:
    entry = _mem_cache.get(key)
    if entry and (time.time() - entry["ts"]) < _CACHE_TTL_SECONDS:
        return entry["data"]
    return None


def _cache_set(key: str, data: Any):
    _mem_cache[key] = {"ts": time.time(), "data": data}


class AniListService:
    """Cliente para a API GraphQL do AniList (busca pública)."""

    def __init__(self):
        self.url = ANILIST_API_URL
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "AnimeDownloader/2.0"
        })

    def _query(self, query: str, variables: dict = None) -> Optional[dict]:
        """Executa uma query GraphQL no AniList."""
        payload = {"query": query, "variables": variables or {}}
        try:
            r = self.session.post(self.url, json=payload, timeout=15)
            if r.status_code == 429:
                # Rate limit: aguarda 2s e tenta mais uma vez
                time.sleep(2)
                r = self.session.post(self.url, json=payload, timeout=15)
            if r.status_code == 200:
                data = r.json()
                if "errors" in data:
                    print(f"[AniList] GraphQL errors: {data['errors']}")
                    return None
                return data.get("data")
            print(f"[AniList] HTTP {r.status_code}: {r.text[:200]}")
        except requests.exceptions.Timeout:
            print("[AniList] Timeout")
        except Exception as e:
            print(f"[AniList] Erro: {e}")
        return None

    def buscar_por_nome(self, nome: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Busca animes por nome (título em qualquer idioma)."""
        cache_key = f"search:{nome.lower()}:{limit}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

        query = """
        query ($search: String, $limit: Int) {
          Page(page: 1, perPage: $limit) {
            media(search: $search, type: ANIME, sort: POPULARITY_DESC) {
              id
              title { romaji english native }
              description
              coverImage { large medium }
              bannerImage
              episodes
              status
              season
              seasonYear
              genres
              averageScore
              format
              startDate { year month day }
            }
          }
        }
        """
        data = self._query(query, {"search": nome, "limit": limit})
        if not data or not data.get("Page"):
            return []

        resultados = []
        for media in data["Page"].get("media", []):
            resultados.append(self._normalizar_media(media))

        _cache_set(cache_key, resultados)
        return resultados

    def buscar_por_id(self, anilist_id: int) -> Optional[Dict[str, Any]]:
        """Busca um anime específico pelo ID AniList."""
        cache_key = f"id:{anilist_id}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

        query = """
        query ($id: Int) {
          Media(id: $id, type: ANIME) {
            id
            title { romaji english native }
            description
            coverImage { large medium }
            bannerImage
            episodes
            status
            season
            seasonYear
            genres
            averageScore
            format
            startDate { year month day }
          }
        }
        """
        data = self._query(query, {"id": anilist_id})
        if not data or not data.get("Media"):
            return None

        resultado = self._normalizar_media(data["Media"])
        _cache_set(cache_key, resultado)
        return resultado

    def buscar_temporada(self, season: str, year: int, limit: int = 10) -> List[Dict[str, Any]]:
        """Busca animes de uma temporada específica (WINTER, SPRING, SUMMER, FALL)."""
        cache_key = f"season:{season}:{year}:{limit}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

        query = """
        query ($season: MediaSeason, $year: Int, $limit: Int) {
          Page(page: 1, perPage: $limit) {
            media(season: $season, seasonYear: $year, type: ANIME, sort: POPULARITY_DESC) {
              id
              title { romaji english native }
              description
              coverImage { large medium }
              bannerImage
              episodes
              status
              season
              seasonYear
              genres
              averageScore
              format
              startDate { year month day }
            }
          }
        }
        """
        data = self._query(query, {"season": season, "year": year, "limit": limit})
        if not data or not data.get("Page"):
            return []

        resultados = []
        for media in data["Page"].get("media", []):
            resultados.append(self._normalizar_media(media))

        _cache_set(cache_key, resultados)
        return resultados

    def _normalizar_media(self, media: dict) -> Dict[str, Any]:
        """Normaliza os campos da API para um dicionário uniforme."""
        title = media.get("title", {})
        nome = title.get("romaji") or title.get("english") or title.get("native") or "Desconhecido"
        cover = media.get("coverImage", {})
        capa_url = cover.get("large") or cover.get("medium") or ""
        start = media.get("startDate", {})
        ano = media.get("seasonYear") or start.get("year") or 0

        return {
            "id_anilist": media.get("id"),
            "nome": nome,
            "nome_ingles": title.get("english") or "",
            "nome_japones": title.get("native") or "",
            "sinopse": self._limpar_html(media.get("description", "")),
            "capa_url": capa_url,
            "banner_url": media.get("bannerImage") or "",
            "total_eps": media.get("episodes") or 0,
            "status": media.get("status") or "UNKNOWN",
            "temporada": media.get("season") or "",
            "ano": ano,
            "generos": media.get("genres") or [],
            "score": media.get("averageScore") or 0,
            "formato": media.get("format") or "TV",
        }

    @staticmethod
    def _limpar_html(texto: str) -> str:
        """Remove tags HTML básicas da sinopse."""
        if not texto:
            return ""
        import re
        texto = re.sub(r"<[^>]+>", "", texto)
        texto = texto.replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        return texto.strip()

    def baixar_capa(self, capa_url: str, destino: str) -> bool:
        """Baixa a imagem da capa para um arquivo local."""
        if not capa_url:
            return False
        try:
            r = self.session.get(capa_url, timeout=20)
            if r.status_code == 200:
                with open(destino, "wb") as f:
                    f.write(r.content)
                return True
        except Exception as e:
            print(f"[AniList] Erro ao baixar capa: {e}")
        return False

    def temporada_atual(self) -> tuple:
        """Retorna a temporada atual (season, year) baseada na data de hoje."""
        from datetime import datetime
        now = datetime.now()
        month = now.month
        year = now.year
        if month in (12, 1, 2):
            season = "WINTER"
        elif month in (3, 4, 5):
            season = "SPRING"
        elif month in (6, 7, 8):
            season = "SUMMER"
        else:
            season = "FALL"
        # Dezembro já conta como próxima temporada (inverno do ano seguinte)
        if month == 12:
            year += 1
        return season, year

    def buscar_temporada_atual(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Busca animes da temporada atual."""
        season, year = self.temporada_atual()
        return self.buscar_temporada(season, year, limit)

    def buscar_temporada_proxima(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Busca animes da próxima temporada."""
        season, year = self.temporada_atual()
        # Avança para próxima temporada
        if season == "WINTER":
            season = "SPRING"
        elif season == "SPRING":
            season = "SUMMER"
        elif season == "SUMMER":
            season = "FALL"
        else:  # FALL
            season = "WINTER"
            year += 1
        return self.buscar_temporada(season, year, limit)

    # ===== OAuth / Favoritos =====

    def _query_autenticado(self, query: str, variables: dict = None, access_token: str = None) -> Optional[dict]:
        """Executa uma query GraphQL autenticada no AniList."""
        if not access_token:
            return None
        payload = {"query": query, "variables": variables or {}}
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
            "User-Agent": "AnimeDownloader/2.0"
        }
        try:
            r = self.session.post(self.url, json=payload, headers=headers, timeout=15)
            if r.status_code == 429:
                time.sleep(2)
                r = self.session.post(self.url, json=payload, headers=headers, timeout=15)
            if r.status_code == 200:
                data = r.json()
                if "errors" in data:
                    print(f"[AniList OAuth] GraphQL errors: {data['errors']}")
                    return None
                return data.get("data")
            if r.status_code == 401:
                print("[AniList OAuth] Token inválido ou expirado.")
            else:
                print(f"[AniList OAuth] HTTP {r.status_code}: {r.text[:200]}")
        except requests.exceptions.Timeout:
            print("[AniList OAuth] Timeout")
        except Exception as e:
            print(f"[AniList OAuth] Erro: {e}")
        return None

    def buscar_favoritos(self, access_token: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Busca lista de animes favoritos do usuário autenticado."""
        if not access_token:
            return []
        query = """
        query ($limit: Int) {
          MediaListCollection(userId: @me, type: ANIME, status: COMPLETED, perPage: $limit) {
            lists {
              entries {
                media {
                  id
                  title { romaji english native }
                  description
                  coverImage { large medium }
                  bannerImage
                  episodes
                  status
                  season
                  seasonYear
                  genres
                  averageScore
                  format
                  startDate { year month day }
                }
                score
                progress
              }
            }
          }
        }
        """
        # AniList não suporta @me diretamente em queries; precisamos buscar pelo Viewer
        data = self._query_autenticado(query, {"limit": limit}, access_token)
        if not data or not data.get("MediaListCollection"):
            # Tenta buscar lista geral (CURRENT, COMPLETED, etc)
            alt_query = """
            query ($limit: Int) {
              Viewer {
                id
                mediaListOptions {}
              }
              MediaListCollection(userName: "", type: ANIME, perPage: $limit) {
                lists {
                  name
                  entries {
                    media {
                      id
                      title { romaji english native }
                      description
                      coverImage { large medium }
                      bannerImage
                      episodes
                      status
                      season
                      seasonYear
                      genres
                      averageScore
                      format
                      startDate { year month day }
                    }
                    score
                    progress
                  }
                }
              }
            }
            """
            # Buscar via Viewer para obter userId
            viewer_data = self._query_autenticado("""
            query { Viewer { id name } }
            """, {}, access_token)
            if viewer_data and viewer_data.get("Viewer"):
                user_id = viewer_data["Viewer"]["id"]
                list_query = """
                query ($userId: Int, $limit: Int) {
                  MediaListCollection(userId: $userId, type: ANIME, perPage: $limit) {
                    lists {
                      name
                      entries {
                        media {
                          id
                          title { romaji english native }
                          description
                          coverImage { large medium }
                          bannerImage
                          episodes
                          status
                          season
                          seasonYear
                          genres
                          averageScore
                          format
                          startDate { year month day }
                        }
                        score
                        progress
                      }
                    }
                  }
                }
                """
                data = self._query_autenticado(list_query, {"userId": user_id, "limit": limit}, access_token)

        if not data or not data.get("MediaListCollection"):
            return []

        resultados = []
        for lista in data["MediaListCollection"].get("lists", []):
            for entry in lista.get("entries", []):
                media = entry.get("media")
                if media:
                    norm = self._normalizar_media(media)
                    norm["progresso_usuario"] = entry.get("progress", 0)
                    norm["score_usuario"] = entry.get("score", 0)
                    norm["lista_nome"] = lista.get("name", "")
                    resultados.append(norm)
        return resultados

    def marcar_assistido(self, access_token: str, media_id: int, progress: int = None) -> bool:
        """Marca um anime como assistido (atualiza progresso) no AniList do usuário."""
        if not access_token:
            return False
        mutation = """
        mutation ($mediaId: Int, $progress: Int) {
          SaveMediaListEntry(mediaId: $mediaId, progress: $progress) {
            id
            progress
            status
          }
        }
        """
        variables = {"mediaId": media_id}
        if progress is not None:
            variables["progress"] = progress
        data = self._query_autenticado(mutation, variables, access_token)
        if data and data.get("SaveMediaListEntry"):
            return True
        return False


def sincronizar_assistido_anilist(anilist_id: int, progress: int = None, access_token: str = None) -> bool:
    """Sincroniza episódio assistido no AniList (se autenticado). Busca token do banco se não informado."""
    if not access_token:
        try:
            from database.models import DatabaseManager
            db = DatabaseManager()
            access_token = db.get_config('anilist_access_token', '').strip()
        except Exception:
            pass
    if not access_token or not anilist_id:
        return False
    svc = get_anilist_service()
    return svc.marcar_assistido(access_token, anilist_id, progress=progress)


# Singleton para conveniência
_anilist_service: Optional[AniListService] = None


def get_anilist_service() -> AniListService:
    global _anilist_service
    if _anilist_service is None:
        _anilist_service = AniListService()
    return _anilist_service


def buscar_anime(nome: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Função utilitária: busca anime por nome."""
    return get_anilist_service().buscar_por_nome(nome, limit)


def buscar_anime_por_id(anilist_id: int) -> Optional[Dict[str, Any]]:
    """Função utilitária: busca anime por ID AniList."""
    return get_anilist_service().buscar_por_id(anilist_id)
