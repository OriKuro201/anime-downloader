"""
Serviço de integração com a API TheMovieDB (TMDB) para metadados de animes.

Busca por nome e retorna pôster em alta resolução (como fallback/capas melhores).
Requer API key (grátis em themoviedb.org).
"""
import os
import requests
import time
from typing import List, Dict, Optional, Any

TMDB_API_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p"

# Cache em memória
_mem_cache: Dict[str, Any] = {}
_CACHE_TTL_SECONDS = 300


def _cache_get(key: str) -> Optional[Any]:
    entry = _mem_cache.get(key)
    if entry and (time.time() - entry["ts"]) < _CACHE_TTL_SECONDS:
        return entry["data"]
    return None


def _cache_set(key: str, data: Any):
    _mem_cache[key] = {"ts": time.time(), "data": data}


def _get_api_key() -> Optional[str]:
    """Obtém API key do TMDB: 1) env TMDB_API_KEY, 2) configurações do banco, 3) None."""
    key = os.environ.get("TMDB_API_KEY", "").strip()
    if key:
        return key
    # Tenta ler do banco via configurações (não importa models para evitar circular)
    try:
        from database.models import DatabaseManager
        db = DatabaseManager()
        key = db.get_config("tmdb_api_key", "").strip()
        if key:
            return key
    except Exception:
        pass
    return None


class TMDBService:
    """Cliente para a API REST do TheMovieDB."""

    def __init__(self, api_key: str = None):
        self.api_key = api_key or _get_api_key()
        self.url = TMDB_API_URL
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json",
            "User-Agent": "AnimeDownloader/2.0"
        })

    def _get(self, endpoint: str, params: dict = None) -> Optional[dict]:
        """Executa GET na API TMDB."""
        if not self.api_key:
            return None
        p = dict(params or {})
        p["api_key"] = self.api_key
        p["language"] = p.get("language", "pt-BR")
        try:
            r = self.session.get(f"{self.url}{endpoint}", params=p, timeout=15)
            if r.status_code == 429:
                time.sleep(2)
                r = self.session.get(f"{self.url}{endpoint}", params=p, timeout=15)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 401:
                print("[TMDB] API key inválida ou não configurada.")
            else:
                print(f"[TMDB] HTTP {r.status_code}: {r.text[:200]}")
        except requests.exceptions.Timeout:
            print("[TMDB] Timeout")
        except Exception as e:
            print(f"[TMDB] Erro: {e}")
        return None

    def buscar_por_nome(self, nome: str, limit: int = 5) -> List[Dict[str, Any]]:
        """Busca animes (ou séries) por nome."""
        cache_key = f"tmdb:search:{nome.lower()}:{limit}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

        data = self._get("/search/tv", {"query": nome, "page": 1})
        if not data or "results" not in data:
            # Tenta buscar como filme (para OVAs/Movies)
            data = self._get("/search/movie", {"query": nome, "page": 1})
            if not data or "results" not in data:
                return []

        resultados = []
        for item in data.get("results", [])[:limit]:
            resultados.append(self._normalizar_item(item, is_movie="title" in item))

        _cache_set(cache_key, resultados)
        return resultados

    def buscar_por_id(self, tmdb_id: int, is_movie: bool = False) -> Optional[Dict[str, Any]]:
        """Busca detalhes por ID TMDB."""
        cache_key = f"tmdb:id:{tmdb_id}:{is_movie}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached

        endpoint = "/movie/{tmdb_id}" if is_movie else "/tv/{tmdb_id}"
        data = self._get(endpoint, {})
        if not data:
            return None

        resultado = self._normalizar_item(data, is_movie=is_movie)
        _cache_set(cache_key, resultado)
        return resultado

    def _normalizar_item(self, item: dict, is_movie: bool = False) -> Dict[str, Any]:
        """Normaliza item TMDB para dicionário uniforme."""
        if is_movie:
            nome = item.get("title") or item.get("original_title") or "Desconhecido"
            data_lancamento = item.get("release_date", "")
        else:
            nome = item.get("name") or item.get("original_name") or "Desconhecido"
            data_lancamento = item.get("first_air_date", "")

        ano = 0
        if data_lancamento:
            try:
                ano = int(data_lancamento.split("-")[0])
            except (ValueError, IndexError):
                pass

        poster_path = item.get("poster_path") or ""
        backdrop_path = item.get("backdrop_path") or ""

        return {
            "id_tmdb": item.get("id"),
            "nome": nome,
            "nome_original": item.get("original_name") or item.get("original_title") or "",
            "sinopse": item.get("overview") or "",
            "capa_url": self._url_imagem(poster_path, "w500") if poster_path else "",
            "capa_url_hd": self._url_imagem(poster_path, "original") if poster_path else "",
            "banner_url": self._url_imagem(backdrop_path, "original") if backdrop_path else "",
            "ano": ano,
            "generos": [g["name"] for g in item.get("genres", [])] if "genres" in item else [],
            "score": int(item.get("vote_average", 0) * 10),
            "is_movie": is_movie,
            "data_lancamento": data_lancamento,
        }

    @staticmethod
    def _url_imagem(path: str, size: str = "w500") -> str:
        if not path:
            return ""
        return f"{TMDB_IMAGE_BASE}/{size}{path}"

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
            print(f"[TMDB] Erro ao baixar capa: {e}")
        return False

    @property
    def disponivel(self) -> bool:
        """Retorna True se há uma API key configurada."""
        return bool(self.api_key)


# Singleton
_tmdb_service: Optional[TMDBService] = None


def get_tmdb_service() -> TMDBService:
    global _tmdb_service
    if _tmdb_service is None:
        _tmdb_service = TMDBService()
    return _tmdb_service


def buscar_anime(nome: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Função utilitária: busca anime por nome no TMDB."""
    return get_tmdb_service().buscar_por_nome(nome, limit)


def buscar_anime_por_id(tmdb_id: int, is_movie: bool = False) -> Optional[Dict[str, Any]]:
    """Função utilitária: busca anime por ID TMDB."""
    return get_tmdb_service().buscar_por_id(tmdb_id, is_movie)
