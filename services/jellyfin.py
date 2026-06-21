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

# Notificador Telegram
try:
    from services.telegram import get_notificador
except ImportError:
    get_notificador = None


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

    def _normalizar_nome(self, nome: str) -> str:
        """Remove partes comuns para melhorar comparação fuzzy."""
        nome = nome.lower()
        # Remove temporadas comuns: (Season 2), 2nd Season, etc.
        nome = re.sub(r'\s*\(season\s+\d+\)', '', nome)
        nome = re.sub(r'\s+\d+nd\s+season', '', nome)
        nome = re.sub(r'\s+\d+rd\s+season', '', nome)
        nome = re.sub(r'\s+\d+th\s+season', '', nome)
        nome = re.sub(r'\s+part\s+\d+', '', nome)
        nome = nome.strip()
        return nome

    def _salvar_jellyfin_id(self, anime: Anime, jellyfin_id: str) -> None:
        """Salva o mapeamento encontrado automaticamente no banco."""
        if not anime or not jellyfin_id or anime.jellyfin_id == jellyfin_id:
            return
        try:
            anime.jellyfin_id = jellyfin_id
            self.db.update_anime(anime)
            self._log(f"Mapeamento automático salvo: '{anime.nome}' -> {jellyfin_id}", 'info')
        except Exception as e:
            self._log(f"Erro ao salvar jellyfin_id mapeado: {e}", 'warning')

    def get_todas_series(self, user_id: str) -> List[Dict[str, Any]]:
        """Retorna todas as séries do Jellyfin."""
        try:
            r = self._session.get(
                self._url('/Items'),
                params={
                    **self._auth_params(),
                    'UserId': user_id,
                    'IncludeItemTypes': 'Series',
                    'Recursive': 'true',
                    'Limit': 10000
                },
                timeout=30
            )
            r.raise_for_status()
            data = r.json()
            return data.get('Items', [])
        except Exception as e:
            self._log(f"Erro ao listar séries do Jellyfin: {e}", 'error')
            return []

    def buscar_serie(self, nome: str, user_id: str, anime: Anime = None) -> Optional[Dict[str, Any]]:
        """Busca uma série no Jellyfin pelo nome, usando ID salvo ou busca fuzzy."""
        # 1. Se tem jellyfin_id configurado, busca direto pelo ID
        if anime and anime.jellyfin_id:
            try:
                r = self._session.get(
                    self._url(f'/Items/{anime.jellyfin_id}'),
                    params={**self._auth_params(), 'UserId': user_id},
                    timeout=15
                )
                r.raise_for_status()
                item = r.json()
                if item and item.get('Id'):
                    self._log(f"Série encontrada via jellyfin_id salvo: {item.get('Name')}", 'info')
                    return item
            except Exception as e:
                self._log(f"jellyfin_id {anime.jellyfin_id} não encontrado, refazendo busca: {e}", 'warning')

        # 2. Busca fuzzy comparando com todas as séries
        series = self.get_todas_series(user_id)
        if not series:
            return None

        nome_normalizado = self._normalizar_nome(nome)
        melhor_item = None
        melhor_score = 0.0

        for item in series:
            item_name = item.get('Name', '')
            item_name_normalizado = self._normalizar_nome(item_name)

            # Correspondência exata (com ou sem normalização)
            if item_name.lower() == nome.lower() or item_name_normalizado == nome_normalizado:
                self._log(f"Série encontrada com nome exato: {item_name}", 'info')
                self._salvar_jellyfin_id(anime, item.get('Id'))
                return item

            # Calcula similaridade fuzzy
            score = self._similaridade(nome_normalizado, item_name_normalizado)
            if score > melhor_score:
                melhor_score = score
                melhor_item = item

        # Só aceita correspondência com pelo menos 60% de similaridade
        if melhor_item and melhor_score >= 0.6:
            self._log(
                f"Série encontrada por similaridade ({melhor_score:.0%}): '{melhor_item.get('Name')}'",
                'info'
            )
            self._salvar_jellyfin_id(anime, melhor_item.get('Id'))
            return melhor_item

        self._log(
            f"Nenhuma série do Jellyfin parece ser '{nome}'. Melhor similaridade: {melhor_score:.0%} (limite: 60%)",
            'warning'
        )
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

    def get_jellyfin_episode_id(self, anime: Anime, ep_numero: int) -> Optional[str]:
        """Busca o ID do episódio no Jellyfin pelo número do arquivo (IndexNumber)."""
        if not self.ativo:
            return None
        user_id = self.get_user_id()
        if not user_id:
            return None
        serie = self.buscar_serie(anime.nome, user_id, anime)
        if not serie:
            return None
        episodios = self.get_episodios_serie(serie['Id'], user_id)
        for ep in episodios:
            index = ep.get('IndexNumber')
            if index is not None and int(index) == ep_numero:
                return ep.get('Id')
        return None

    def marcar_assistido_jellyfin(self, anime: Anime, ep_numero: int, assistido: bool = True) -> Dict[str, Any]:
        """Marca ou desmarca um episódio como assistido no Jellyfin.

        Args:
            anime: Anime local.
            ep_numero: Número do episódio no arquivo (IndexNumber no Jellyfin).
            assistido: True para marcar como assistido, False para desmarcar.
        """
        if not self.ativo:
            return {'ok': False, 'error': 'Integração Jellyfin não está ativa ou configurada'}
        user_id = self.get_user_id()
        if not user_id:
            return {'ok': False, 'error': 'Não foi possível obter o UserId do Jellyfin'}
        ep_id = self.get_jellyfin_episode_id(anime, ep_numero)
        if not ep_id:
            return {'ok': False, 'error': 'Episódio não encontrado no Jellyfin'}
        try:
            if assistido:
                r = self._session.post(
                    self._url(f'/Users/{user_id}/PlayedItems/{ep_id}'),
                    params=self._auth_params(),
                    timeout=10
                )
            else:
                r = self._session.delete(
                    self._url(f'/Users/{user_id}/PlayedItems/{ep_id}'),
                    params=self._auth_params(),
                    timeout=10
                )
            r.raise_for_status()
            status = 'assistido' if assistido else 'não assistido'
            self._log(f"Episódio {ep_numero} de '{anime.nome}' sincronizado como {status} no Jellyfin", 'info', anime.id)
            return {'ok': True}
        except Exception as e:
            self._log(f"Erro ao sincronizar episódio {ep_numero} no Jellyfin: {e}", 'error', anime.id)
            return {'ok': False, 'error': str(e)}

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
            # (incluindo sufixos como -thumb.jpg, -fanart.jpg, .nfo, etc.)
            import glob as glob_mod
            padrao = os.path.join(pasta_origem, f"{nome_base}*")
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

            # Exclui todos os arquivos que começam com o mesmo nome base
            # (incluindo sufixos como -thumb.jpg, -fanart.jpg, .nfo, etc.)
            import glob as glob_mod
            padrao = os.path.join(pasta_origem, f"{nome_base}*")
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
        notificacoes = []
        for ep_numero in sorted(eps_para_acao):
            # Só processa uma vez por episódio
            if self.db.is_episodio_processado(anime.id, ep_numero):
                continue

            caminho = self._caminho_arquivo_episodio(anime, ep_numero)
            if not caminho or not os.path.exists(caminho):
                # Arquivo não existe mais - não marca como processado, apenas loga.
                # O monitor vai resetar o episódio para pendente no próximo ciclo
                # para que seja baixado novamente.
                self._log(
                    f"Episódio {ep_numero} não encontrado na pasta (arquivo ausente), "
                    f"pulando processamento. Será baixado novamente.",
                    'warning',
                    anime.id
                )
                continue

            sucesso = False
            acao = 'excluido'
            acao_label = '🗑️ EXCLUÍDO'
            if politica == POLITICA_ARQUIVAR:
                sucesso = self._arquivar_episodio(anime, ep_numero, caminho)
                acao = 'arquivado'
                acao_label = '📦 ARQUIVADO'
            else:
                sucesso = self._excluir_episodio(anime, ep_numero, caminho)

            if sucesso:
                self.db.add_episodio_processado(anime.id, ep_numero, acao)
                processados += 1
                # Guarda informação para notificação
                notificacoes.append((ep_numero, acao_label))

        # Notifica via Telegram sobre episódios processados
        if notificacoes and get_notificador:
            try:
                notificador = get_notificador()
                # Agrupa notificações para não floodar (máximo 10 por mensagem)
                for i in range(0, len(notificacoes), 10):
                    chunk = notificacoes[i:i+10]
                    self._notificar_telegram_processamento(anime, chunk, politica)
            except Exception as e:
                self._log(f"Erro ao notificar Telegram: {e}", 'warning', anime.id)

        return processados

    def _notificar_telegram_processamento(self, anime: Anime, notificacoes: List[tuple], politica: str):
        """Envia notificação no Telegram sobre episódios processados pelo Jellyfin."""
        if not get_notificador:
            return
        try:
            notificador = get_notificador()
            politica_nome = {
                POLITICA_PENULTIMO: 'Penúltimo',
                POLITICA_ULTIMO: 'Último',
                POLITICA_ARQUIVAR: 'Arquivar'
            }.get(politica, politica)

            eps_lines = []
            for ep_num, acao_label in notificacoes:
                eps_lines.append(f"  {acao_label} – EP {ep_num}")

            mensagem = (
                f"🎬 <b>JELLYFIN – EPISÓDIOS PROCESSADOS</b>\n\n"
                f"📺 <b>{anime.nome}</b>\n"
                f"⚙️ Política: <b>{politica_nome}</b>\n\n"
                f"📝 Ações realizadas:\n"
                f"{chr(10).join(eps_lines)}\n\n"
                f"🤖 Anime Downloader Bot"
            )
            notificador.enviar_mensagem(mensagem)
        except Exception as e:
            self._log(f"Erro ao enviar notificação Telegram: {e}", 'warning', anime.id)

    def _notificar_telegram_assistidos(self, anime: Anime, assistidos: List[int]):
        """Envia notificação no Telegram sobre episódios detectados como assistidos no Jellyfin."""
        if not get_notificador or not assistidos:
            return
        try:
            notificador = get_notificador()
            # Agrupa para não floodar (máximo 15 por mensagem)
            for i in range(0, len(assistidos), 15):
                chunk = sorted(assistidos[i:i+15])
                eps_str = ", ".join(str(ep) for ep in chunk)
                mensagem = (
                    f"👁️ <b>JELLYFIN – EPISÓDIOS ASSISTIDOS</b>\n\n"
                    f"📺 <b>{anime.nome}</b>\n"
                    f"🎬 Episódios: <b>{eps_str}</b>\n\n"
                    f"⏳ Aguardando processamento conforme política de exclusão...\n"
                    f"🤖 Anime Downloader Bot"
                )
                notificador.enviar_mensagem(mensagem)
        except Exception as e:
            self._log(f"Erro ao notificar Telegram (assistidos): {e}", 'warning', anime.id)

    def processar_anime(self, anime: Anime, user_id: Optional[str] = None) -> Dict[str, Any]:
        """Processa um anime: busca no Jellyfin, detecta assistidos e aplica política."""
        if not self.ativo:
            return {'processado': False, 'motivo': 'inativo'}

        if not user_id:
            user_id = self.get_user_id()
            if not user_id:
                return {'processado': False, 'motivo': 'sem_user_id'}

        serie = self.buscar_serie(anime.nome, user_id, anime)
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
                        idx = int(index)
                        assistidos.append(idx)
                        # Marca como assistido localmente (converte para número do site)
                        local_num = idx
                        if anime.episodio_inicial > 1:
                            local_num = idx - (anime.episodio_inicial - 1)
                        ep_local = self.db.get_episodio_by_numero(anime.id, local_num)
                        if ep_local:
                            self.db.set_episodio_assistido(ep_local.id, True)
                            # Garante que o status no painel fique 'completo' se já foi assistido
                            if ep_local.status_download not in ('completo', 'baixando'):
                                self.db.update_episodio_status(ep_local.id, 'completo')
                            # Sincroniza com AniList se houver id_anilist configurado
                            if anime.id_anilist:
                                try:
                                    from services.anilist import sincronizar_assistido_anilist
                                    sincronizar_assistido_anilist(anime.id_anilist, progress=local_num)
                                except Exception as e:
                                    self._log(f"Erro ao sincronizar AniList para ep {local_num}: {e}", 'warning', anime.id)
                    except (ValueError, TypeError):
                        continue

        if not assistidos:
            return {'processado': True, 'motivo': 'nenhum_assistido', 'assistidos': []}

        self._log(
            f"Episódios detectados como assistidos em {anime.nome}: {sorted(assistidos)}",
            'info',
            anime.id
        )

        # Notifica no Telegram quais episódios foram detectados como assistidos
        self._notificar_telegram_assistidos(anime, assistidos)

        processados = self._aplicar_politica(anime, assistidos)
        return {
            'processado': True,
            'assistidos': sorted(assistidos),
            'processados': processados,
            'politica': anime.politica_exclusao
        }

    def diagnosticar_anime(self, anime: Anime) -> Dict[str, Any]:
        """Retorna informações detalhadas para diagnosticar problemas de integração."""
        if not self.ativo:
            return {'ok': False, 'erro': 'Integração Jellyfin não está ativa ou configurada'}

        user_id = self.get_user_id()
        if not user_id:
            return {'ok': False, 'erro': 'Não foi possível obter o UserId do Jellyfin'}

        # Testa conexão
        conexao = self.testar_conexao()
        if not conexao.get('ok'):
            return {'ok': False, 'erro': conexao.get('error', 'Falha na conexão com Jellyfin')}

        # Busca série
        todas_series = self.get_todas_series(user_id)
        candidatos = []
        nome_normalizado = self._normalizar_nome(anime.nome)
        for serie in todas_series:
            score = self._similaridade(nome_normalizado, self._normalizar_nome(serie.get('Name', '')))
            candidatos.append({'nome': serie.get('Name'), 'id': serie.get('Id'), 'score': round(score, 2)})
        candidatos.sort(key=lambda x: x['score'], reverse=True)

        todas_series_simples = [
            {'nome': s.get('Name'), 'id': s.get('Id')}
            for s in todas_series
        ]

        animes_disponiveis = [
            {'id': a.id, 'nome': a.nome}
            for a in self.db.get_all_animes(ativos_only=False)
        ]

        serie = self.buscar_serie(anime.nome, user_id, anime)

        if not serie:
            return {
                'ok': True,
                'anime': anime.nome,
                'conexao': conexao,
                'serie_encontrada': False,
                'jellyfin_id_salvo': anime.jellyfin_id,
                'total_series_biblioteca': len(todas_series),
                'top_candidatos': candidatos[:10],
                'todas_series': todas_series_simples,
                'animes_disponiveis': animes_disponiveis,
                'erro': 'Não encontrou série com similaridade >= 60%'
            }

        # Episódios
        episodios = self.get_episodios_serie(serie['Id'], user_id)
        assistidos = []
        detalhes_episodios = []
        for ep in episodios:
            userdata = ep.get('UserData', {})
            index = ep.get('IndexNumber')
            path = ep.get('Path', '')
            played = bool(userdata.get('Played'))
            detalhes_episodios.append({
                'numero': index,
                'nome': ep.get('Name'),
                'path': path,
                'assistido': played,
                'jellyfin_id': ep.get('Id')
            })
            if played and index is not None:
                try:
                    assistidos.append(int(index))
                except (ValueError, TypeError):
                    continue

        # Verifica arquivos no disco
        arquivos_na_pasta = []
        pasta = anime.pasta_destino or DOWNLOADS_DIR
        if pasta and os.path.exists(pasta):
            try:
                arquivos_na_pasta = sorted(os.listdir(pasta))
            except Exception as e:
                arquivos_na_pasta = [f'erro ao listar: {e}']

        # Mapeia episódios assistidos com arquivos
        arquivos_encontrados = []
        for ep_num in sorted(assistidos):
            caminho = self._caminho_arquivo_episodio(anime, ep_num)
            arquivos_encontrados.append({
                'episodio': ep_num,
                'caminho': caminho,
                'existe': bool(caminho and os.path.exists(caminho))
            })

        return {
            'ok': True,
            'anime': anime.nome,
            'conexao': conexao,
            'serie_encontrada': True,
            'serie_nome': serie.get('Name'),
            'serie_id': serie.get('Id'),
            'jellyfin_id_salvo': anime.jellyfin_id,
            'total_episodios': len(episodios),
            'episodios_assistidos': sorted(assistidos),
            'detalhes_episodios': detalhes_episodios,
            'pasta_destino': pasta,
            'arquivos_na_pasta': arquivos_na_pasta,
            'arquivos_encontrados': arquivos_encontrados,
            'politica_exclusao': anime.politica_exclusao,
            'todas_series': todas_series_simples,
            'animes_disponiveis': animes_disponiveis
        }

    def get_mapeamento_series(self) -> Dict[str, Any]:
        """Lista todas as séries do Jellyfin e vincula automaticamente com animes locais."""
        if not self.ativo:
            return {'ok': False, 'erro': 'Integração Jellyfin não está ativa ou configurada'}

        user_id = self.get_user_id()
        if not user_id:
            return {'ok': False, 'erro': 'Não foi possível obter o UserId do Jellyfin'}

        conexao = self.testar_conexao()
        if not conexao.get('ok'):
            return {'ok': False, 'erro': conexao.get('error', 'Falha na conexão com Jellyfin')}

        series = self.get_todas_series(user_id)
        animes = self.db.get_all_animes(ativos_only=False)

        # Cria índice por jellyfin_id e por nome
        animes_por_jellyfin_id = {a.jellyfin_id: a for a in animes if a.jellyfin_id}
        animes_por_nome = {a.nome.lower(): a for a in animes}

        mapeados = []
        nao_mapeados = []
        com_assistidos_nao_mapeados = []

        for serie in series:
            serie_id = serie.get('Id')
            serie_name = serie.get('Name', '')
            serie_name_lower = serie_name.lower()

            # Verifica se já está mapeado por ID
            anime = animes_por_jellyfin_id.get(serie_id)
            tipo_mapeamento = 'manual' if anime else None
            score = None

            # Se não, tenta mapear por nome exato (respeitando exceções de desvinculação)
            if not anime:
                anime = animes_por_nome.get(serie_name_lower)
                if anime and self.db.is_mapeamento_excecao(serie_id, anime.id):
                    anime = None
                if anime:
                    tipo_mapeamento = 'nome_exato'
                    self._salvar_jellyfin_id(anime, serie_id)

            # Se não, tenta fuzzy (respeitando exceções de desvinculação)
            if not anime:
                nome_normalizado = self._normalizar_nome(serie_name)
                melhor_anime = None
                melhor_score = 0.0
                for a in animes:
                    score_local = self._similaridade(
                        self._normalizar_nome(a.nome),
                        nome_normalizado
                    )
                    if score_local > melhor_score:
                        melhor_score = score_local
                        melhor_anime = a

                if melhor_anime and melhor_score >= 0.6 and not self.db.is_mapeamento_excecao(serie_id, melhor_anime.id):
                    anime = melhor_anime
                    tipo_mapeamento = 'fuzzy'
                    score = melhor_score
                    self._salvar_jellyfin_id(anime, serie_id)

            # Conta episódios assistidos
            episodios = self.get_episodios_serie(serie_id, user_id)
            assistidos = []
            for ep in episodios:
                userdata = ep.get('UserData', {})
                if userdata.get('Played'):
                    index = ep.get('IndexNumber')
                    if index is not None:
                        try:
                            assistidos.append(int(index))
                        except (ValueError, TypeError):
                            continue

            item = {
                'jellyfin_id': serie_id,
                'nome': serie_name,
                'episodios_assistidos': sorted(assistidos),
                'total_episodios': len(episodios),
                'anime': None,
                'tipo_mapeamento': tipo_mapeamento,
                'score': round(score, 2) if score else None
            }

            if anime:
                item['anime'] = {
                    'id': anime.id,
                    'nome': anime.nome,
                    'pasta_destino': anime.pasta_destino,
                    'politica_exclusao': anime.politica_exclusao
                }
                mapeados.append(item)
            else:
                nao_mapeados.append(item)
                if assistidos:
                    com_assistidos_nao_mapeados.append(item)

        return {
            'ok': True,
            'conexao': conexao,
            'total_series': len(series),
            'mapeados': mapeados,
            'nao_mapeados': nao_mapeados,
            'com_assistidos_nao_mapeados': com_assistidos_nao_mapeados,
            'animes_disponiveis': [
                {'id': a.id, 'nome': a.nome, 'jellyfin_id': a.jellyfin_id}
                for a in animes
            ]
        }

    def vincular_serie(self, jellyfin_id: str, anime_id: int) -> Dict[str, Any]:
        """Vincula uma série do Jellyfin a um anime local manualmente."""
        anime = self.db.get_anime(anime_id)
        if not anime:
            return {'ok': False, 'erro': 'Anime não encontrado'}

        try:
            anime.jellyfin_id = jellyfin_id
            self.db.update_anime(anime)
            self._log(f"Mapeamento manual salvo: '{anime.nome}' -> {jellyfin_id}", 'info')
            return {'ok': True, 'anime': anime.nome, 'jellyfin_id': jellyfin_id}
        except Exception as e:
            return {'ok': False, 'erro': str(e)}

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
