"""
Serviço de integração com Jellyfin.

Responsabilidades:
- Consultar a API do Jellyfin para descobrir séries e episódios.
- Detectar episódios marcados como assistidos (UserData.Played).
- Aplicar a política de exclusão/arquivamento configurada por anime.
- Registrar logs específicos [JELLYFIN], [EPISODE_DELETE], [EPISODE_ARCHIVE].
"""
import os
import re
import shutil
import requests
from difflib import SequenceMatcher
from typing import List, Dict, Optional, Any
from database.models import DatabaseManager, Anime, Episodio
from config.settings import (
    POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR,
    ARQUIVO_PADRAO_DIR, DOWNLOADS_DIR
)


class JellyfinService:
    """Integração com servidor Jellyfin via API REST."""

    def __init__(self, db: DatabaseManager = None):
        self.db = db or DatabaseManager()
        self._config = self.db.get_jellyfin_config()
        self._session = requests.Session()
        self._session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })

    @property
    def ativo(self) -> bool:
        """Verifica se a integração está ativa e configurada."""
        return bool(
            self._config.get('ativo') and
            self._config.get('url') and
            self._config.get('api_key')
        )

    def _url(self, path: str) -> str:
        base = self._config.get('url', '').rstrip('/')
        return f"{base}{path}"

    def _auth_params(self) -> Dict[str, str]:
        return {'api_key': self._config.get('api_key', '')}

    def _log(self, mensagem: str, nivel: str = 'info', anime_id: int = None):
        """Registra log prefixado com [JELLYFIN]."""
        self.db.add_log(f"[JELLYFIN] {mensagem}", nivel, anime_id)
        print(f"[JELLYFIN][{nivel.upper()}] {mensagem}")

    def _log_delete(self, mensagem: str, anime_id: int = None):
        self.db.add_log(f"[EPISODE_DELETE] {mensagem}", 'warning', anime_id)
        print(f"[EPISODE_DELETE] {mensagem}")

    def _log_archive(self, mensagem: str, anime_id: int = None):
        self.db.add_log(f"[EPISODE_ARCHIVE] {mensagem}", 'info', anime_id)
        print(f"[EPISODE_ARCHIVE] {mensagem}")

    def testar_conexao(self) -> Dict[str, Any]:
        """Testa conexão básica com o Jellyfin."""
        if not self.ativo:
            return {'ok': False, 'error': 'Integração Jellyfin não está ativa ou configurada'}
        try:
            r = self._session.get(
                self._url('/System/Info'),
                params=self._auth_params(),
                timeout=10
            )
            r.raise_for_status()
            data = r.json()
            return {
                'ok': True,
                'server_name': data.get('ServerName', 'Desconhecido'),
                'version': data.get('Version', 'Desconhecida')
            }
        except Exception as e:
            return {'ok': False, 'error': str(e)}

    def get_user_id(self) -> Optional[str]:
        """Retorna o primeiro user ID encontrado (simplificação para uso pessoal)."""
        try:
            r = self._session.get(
                self._url('/Users'),
                params=self._auth_params(),
                timeout=10
            )
            r.raise_for_status()
            users = r.json()
            if users:
                return users[0].get('Id')
        except Exception as e:
            self._log(f"Erro ao buscar usuários: {e}", 'error')
        return None

    def _similaridade(self, a: str, b: str) -> float:
        """Retorna similaridade entre dois textos (0.0 a 1.0)."""
        return SequenceMatcher(None, a.lower(), b.lower()).ratio()

    def buscar_serie(self, nome: str, user_id: str, jellyfin_id: str = None) -> Optional[Dict[str, Any]]:
        """Busca uma série no Jellyfin pelo nome ou pelo ID direto."""
        # Se tem jellyfin_id configurado, busca direto pelo ID
        if jellyfin_id:
            try:
                r = self._session.get(
                    self._url(f'/Items/{jellyfin_id}'),
                    params={**self._auth_params(), 'UserId': user_id},
                    timeout=15
                )
                r.raise_for_status()
                item = r.json()
                if item and item.get('Id'):
                    self._log(f"Série encontrada via jellyfin_id: {item.get('Name')}", 'info')
                    return item
            except Exception as e:
                self._log(f"jellyfin_id {jellyfin_id} não encontrado, tentando busca por nome: {e}", 'warning')

        # Busca por nome
        try:
            r = self._session.get(
                self._url('/Items'),
                params={
                    **self._auth_params(),
                    'UserId': user_id,
                    'SearchTerm': nome,
                    'IncludeItemTypes': 'Series',
                    'Limit': 20,
                    'Recursive': 'true'
                },
                timeout=15
            )
            r.raise_for_status()
            data = r.json()
            items = data.get('Items', [])
            if not items:
                return None

            nome_lower = nome.lower()
            melhor_item = None
            melhor_score = 0.0

            for item in items:
                item_name = item.get('Name', '').lower()
                # Correspondência exata
                if item_name == nome_lower:
                    return item
                # Contém o nome
                if nome_lower in item_name or item_name in nome_lower:
                    score = 0.9
                else:
                    # Similaridade fuzzy
                    score = self._similaridade(nome, item.get('Name', ''))
                if score > melhor_score:
                    melhor_score = score
                    melhor_item = item

            # Só retorna se tiver pelo menos 60% de similaridade
            if melhor_item and melhor_score >= 0.6:
                self._log(
                    f"Série encontrada por similaridade ({melhor_score:.0%}): {melhor_item.get('Name')}",
                    'info'
                )
                return melhor_item

            # Se não encontrou com boa similaridade, retorna o primeiro resultado da busca
            if items:
                self._log(
                    f"Série não encontrada com boa similaridade. Usando melhor candidato: {items[0].get('Name')}",
                    'warning'
                )
                return items[0]
            return None
        except Exception as e:
            self._log(f"Erro ao buscar série '{nome}': {e}", 'error')
            return None

    def get_episodios_serie(self, series_id: str, user_id: str) -> List[Dict[str, Any]]:
        """Retorna todos os episódios de uma série."""
        try:
            r = self._session.get(
                self._url(f'/Shows/{series_id}/Episodes'),
                params={
                    **self._auth_params(),
                    'UserId': user_id,
                    'Fields': 'UserData,CanDelete'
                },
                timeout=15
            )
            r.raise_for_status()
            data = r.json()
            return data.get('Items', [])
        except Exception as e:
            self._log(f"Erro ao buscar episódios da série {series_id}: {e}", 'error')
            return []

    def _caminho_arquivo_episodio(self, anime: Anime, ep_numero: int) -> Optional[str]:
        """Retorna o caminho esperado do arquivo de vídeo do episódio."""
        pasta = anime.pasta_destino or DOWNLOADS_DIR
        if not pasta or not os.path.exists(pasta):
            return None
        temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
        ep_arquivo = ep_numero + (anime.episodio_inicial - 1)
        nome_arquivo = f"{anime.nome} - S{temporada_fmt}E{ep_arquivo:02d}.mp4"
        caminho = os.path.join(pasta, nome_arquivo)
        if os.path.exists(caminho):
            return caminho
        # Tenta variações genéricas na pasta
        import glob as glob_mod
        for ext in ['*.mp4', '*.mkv']:
            padrao = os.path.join(pasta, f"{anime.nome} - S{temporada_fmt}E{ep_arquivo:02d}{ext}")
            matches = glob_mod.glob(padrao)
            if matches:
                return matches[0]
        return None

    def _pasta_arquivo(self, anime: Anime) -> str:
        """Retorna a pasta de arquivo configurada ou padrão."""
        pasta = self.db.get_config('pasta_arquivo', ARQUIVO_PADRAO_DIR)
        if not pasta:
            pasta = ARQUIVO_PADRAO_DIR
        return pasta

    def _arquivar_episodio(self, anime: Anime, ep_numero: int, caminho: str) -> bool:
        """Move o episódio assistido e todos os arquivos relacionados (mesmo nome base) para pasta de arquivo."""
        try:
            pasta_arquivo = self._pasta_arquivo(anime)
            temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
            pasta_destino = os.path.join(pasta_arquivo, anime.nome, f"Temporada {temporada_fmt}")
            os.makedirs(pasta_destino, exist_ok=True)

            pasta_origem = os.path.dirname(caminho)
            nome_base = os.path.splitext(os.path.basename(caminho))[0]

            # Move todos os arquivos que compartilham o mesmo nome base
            import glob as glob_mod
            padrao = os.path.join(pasta_origem, f"{nome_base}.*")
            arquivos_relacionados = glob_mod.glob(padrao)
            arquivos_relacionados.sort()

            movidos = []
            for arquivo in arquivos_relacionados:
                nome_arquivo = os.path.basename(arquivo)
                destino = os.path.join(pasta_destino, nome_arquivo)
                if os.path.exists(destino) and destino != arquivo:
                    os.remove(destino)
                shutil.move(arquivo, destino)
                movidos.append(nome_arquivo)

            if movidos:
                self._log_archive(
                    f"Arquivados {len(movidos)} arquivo(s) de {anime.nome} - S{temporada_fmt}E{ep_numero:02d}: {', '.join(movidos)}",
                    anime.id
                )
                return True
            return False
        except Exception as e:
            self._log_archive(
                f"Falha ao arquivar episódio {anime.nome} - E{ep_numero:02d}: {e}",
                anime.id
            )
            return False

    def _excluir_episodio(self, anime: Anime, ep_numero: int, caminho: str) -> bool:
        """Exclui o arquivo de vídeo e todos os arquivos relacionados (mesmo nome base) do episódio."""
        try:
            pasta_origem = os.path.dirname(caminho)
            nome_base = os.path.splitext(os.path.basename(caminho))[0]

            import glob as glob_mod
            padrao = os.path.join(pasta_origem, f"{nome_base}.*")
            arquivos_relacionados = glob_mod.glob(padrao)

            removidos = []
            for arquivo in arquivos_relacionados:
                os.remove(arquivo)
                removidos.append(os.path.basename(arquivo))

            temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
            if removidos:
                self._log_delete(
                    f"Removidos {len(removidos)} arquivo(s) de {anime.nome} - S{temporada_fmt}E{ep_numero:02d}: {', '.join(removidos)}",
                    anime.id
                )
                return True
            return False
        except Exception as e:
            self._log_delete(
                f"Falha ao remover episódio {anime.nome} - E{ep_numero:02d}: {e}",
                anime.id
            )
            return False

    def _aplicar_politica(self, anime: Anime, episodios_assistidos: List[int]) -> int:
        """Aplica a política de exclusão/arquivamento para episódios assistidos."""
        if not episodios_assistidos:
            return 0

        politica = anime.politica_exclusao or POLITICA_PENULTIMO
        if politica not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            politica = POLITICA_PENULTIMO

        max_assistido = max(episodios_assistidos)

        if politica == POLITICA_PENULTIMO:
            # Manter o último e o penúltimo assistidos; excluir os anteriores
            limite = max_assistido - 1
            eps_para_acao = [ep for ep in episodios_assistidos if ep < limite]
        elif politica == POLITICA_ULTIMO:
            # Manter apenas o último assistido; excluir os anteriores
            limite = max_assistido
            eps_para_acao = [ep for ep in episodios_assistidos if ep < limite]
        else:  # POLITICA_ARQUIVAR
            # Arquivar todos os assistidos que ainda não foram processados
            eps_para_acao = episodios_assistidos

        processados = 0
        for ep_numero in sorted(eps_para_acao):
            # Só processa uma vez por episódio
            if self.db.is_episodio_processado(anime.id, ep_numero):
                continue

            caminho = self._caminho_arquivo_episodio(anime, ep_numero)
            if not caminho or not os.path.exists(caminho):
                # Marca como processado para não tentar de novo (arquivo já sumiu)
                self.db.add_episodio_processado(anime.id, ep_numero, 'ausente')
                continue

            sucesso = False
            acao = 'excluido'
            if politica == POLITICA_ARQUIVAR:
                sucesso = self._arquivar_episodio(anime, ep_numero, caminho)
                acao = 'arquivado'
            else:
                sucesso = self._excluir_episodio(anime, ep_numero, caminho)

            if sucesso:
                self.db.add_episodio_processado(anime.id, ep_numero, acao)
                processados += 1

        return processados

    def processar_anime(self, anime: Anime, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Processa um anime: busca no Jellyfin, detecta assistidos e aplica política."""
        if not self.ativo:
            return {'processado': False, 'motivo': 'inativo'}

        if not user_id:
            user_id = self.get_user_id()
            if not user_id:
                return {'processado': False, 'motivo': 'sem_user_id'}

        serie = self.buscar_serie(anime.nome, user_id, anime.jellyfin_id)
        if not serie:
            return {'processado': False, 'motivo': 'serie_nao_encontrada'}

        episodios = self.get_episodios_serie(serie['Id'], user_id)
        if not episodios:
            return {'processado': False, 'motivo': 'sem_episodios'}

        assistidos = []
        for ep in episodios:
            userdata = ep.get('UserData', {})
            if userdata.get('Played'):
                # O número do episódio no Jellyfin é o IndexNumber
                index = ep.get('IndexNumber')
                if index is not None:
                    try:
                        assistidos.append(int(index))
                    except (ValueError, TypeError):
                        continue

        if not assistidos:
            return {'processado': True, 'motivo': 'nenhum_assistido', 'assistidos': []}

        self._log(
            f"Episódios detectados como assistidos em {anime.nome}: {sorted(assistidos)}",
            'info',
            anime.id
        )

        processados = self._aplicar_politica(anime, assistidos)
        return {
            'processado': True,
            'assistidos': sorted(assistidos),
            'processados': processados,
            'politica': anime.politica_exclusao
        }

    def processar_todos(self) -> Dict[str, Any]:
        """Processa todos os animes ativos."""
        if not self.ativo:
            return {'ok': False, 'error': 'inativo'}

        user_id = self.get_user_id()
        if not user_id:
            return {'ok': False, 'error': 'sem_user_id'}

        animes = self.db.get_all_animes(ativos_only=True)
        resultados = []
        for anime in animes:
            try:
                res = self.processar_anime(anime, user_id)
                res['anime'] = anime.nome
                resultados.append(res)
            except Exception as e:
                self._log(f"Erro ao processar anime {anime.nome}: {e}", 'error', anime.id)
                resultados.append({'anime': anime.nome, 'processado': False, 'error': str(e)})

        return {'ok': True, 'resultados': resultados}
