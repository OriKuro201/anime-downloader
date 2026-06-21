"""
Serviço de monitoramento automático de animes.
Verifica periodicamente por novos episódios e baixa automaticamente.
"""
import os
import glob
import time
import threading
from datetime import datetime
from typing import Dict, Callable, Optional, List, Set
from database.models import DatabaseManager, Anime, Episodio
from services.downloader import DownloadService
from scrapers import get_scraper
from config.settings import DEFAULT_CHECK_INTERVAL_MINUTES, BASE_DIR as SETTINGS_BASE_DIR

# Notificações Telegram
try:
    from services.telegram import get_notificador, TelegramNotificador
except ImportError:
    get_notificador = None
    TelegramNotificador = None

# Integração Jellyfin
try:
    from services.jellyfin import JellyfinService
except ImportError:
    JellyfinService = None

# Descoberta de novos lançamentos
try:
    from services.discovery import TopAnimesDiscovery
except ImportError:
    TopAnimesDiscovery = None


class MonitorService:
    """Serviço de monitoramento automático de animes."""

    def __init__(self, db: DatabaseManager = None, interval_minutes: int = None):
        self.db = db or DatabaseManager()
        self.interval_minutes = interval_minutes or DEFAULT_CHECK_INTERVAL_MINUTES
        self.downloader = DownloadService(self.db)
        self.jellyfin = JellyfinService(self.db) if JellyfinService else None
        self.discovery = TopAnimesDiscovery(self.db) if TopAnimesDiscovery else None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._status_callback: Optional[Callable] = None
        self._running = False
        self._ultimo_processamento_jellyfin = None
        self._recarregar_config()

    def _recarregar_config(self):
        """Carrega configurações de agendamento e intervalo do banco."""
        if self.db is None:
            return
        try:
            modo = self.db.get_config('modo_agendamento', 'intervalo')
            if modo == 'intervalo':
                intervalo_str = self.db.get_config('intervalo_minutos', str(self.interval_minutes))
                try:
                    self.interval_minutes = int(intervalo_str)
                except (ValueError, TypeError):
                    self.interval_minutes = DEFAULT_CHECK_INTERVAL_MINUTES
            self.modo_agendamento = modo
        except Exception as e:
            self.modo_agendamento = 'intervalo'
            print(f"[MONITOR] Erro ao carregar config: {e}")

    def _log(self, mensagem: str, nivel: str = 'info', anime_id: int = None, prefixo: str = 'MONITOR'):
        """Registra log no banco de dados."""
        self.db.add_log(f"[{prefixo}] {mensagem}", nivel, anime_id)
        print(f"[{prefixo}][{nivel.upper()}] {mensagem}")

    def set_status_callback(self, callback: Callable):
        """Define callback para atualização de status."""
        self._status_callback = callback

    def _atualizar_status(self, anime_id: int, status: str):
        """Notifica callback de status."""
        if self._status_callback:
            self._status_callback(anime_id, status)

    def verificar_anime(self, anime: Anime, atualizar_todos: bool = False) -> int:
        """Verifica um anime por novos episódios e atualiza URLs existentes.
        
        Args:
            anime: Objeto Anime a ser verificado
            atualizar_todos: Se True, re-extrai URLs de todos os episódios (novos e existentes)
        
        Retorna: Quantidade de novos episódios encontrados.
        """
        self._log(f"Verificando anime: {anime.nome}", anime_id=anime.id)
        self._atualizar_status(anime.id, 'verificando')

        # 1) Verificar arquivos já existentes na pasta (GDrive local ou remoto)
        #    Sempre faz isso para manter os metadados e status atualizados
        self.verificar_arquivos_locais(anime)

        # 2) Resetar episódios completos cujo arquivo foi excluído da pasta
        resetados = self._resetar_episodios_faltantes(anime)
        if resetados > 0:
            self._log(f"Resetados {resetados} episódios para re-download (arquivo removido)", 'warning', anime.id)

        try:
            # Obtém o scraper apropriado
            scraper = get_scraper(anime.site)

            # Coleta episódios
            try:
                nome_anime, episodios = scraper.coletar_episodios(anime.url)
            except Exception as e:
                if '404' in str(e):
                    self._log(f"URL principal do anime deu 404: {e}", 'warning', anime.id)
                    self._log(f"Tentando re-extrair URLs dos episódios existentes...", 'info', anime.id)
                    
                    # Se deu 404 na URL principal, tenta atualizar os episódios existentes um por um
                    if atualizar_todos:
                        return self._atualizar_episodios_existentes(anime, scraper)
                    return 0
                raise

            if not episodios:
                self._log(f"Nenhum episódio encontrado para {anime.nome}", 'warning', anime.id)
                return 0

            # Atualiza nome se necessário
            if anime.nome == "Anime" and nome_anime != "Anime":
                anime.nome = nome_anime
                self.db.update_anime(anime)

            # Encontra o maior número de episódio
            maior_num = max(int(ep['numero']) for ep in episodios)

            # Atualiza estatísticas
            self.db.update_anime_stats(anime.id, ultimo_encontrado=maior_num)

            novos_count = 0
            atualizados_count = 0

            # Busca episódios existentes uma vez
            ep_existentes = self.db.get_episodios_by_anime(anime.id)
            ep_dict = {e.numero: e for e in ep_existentes}
            
            # Log de progresso
            total_eps = len(episodios)
            self._log(f"Processando {total_eps} episódios...")

            # Processa cada episódio
            for idx, ep_data in enumerate(episodios, 1):
                num_ep = int(ep_data['numero'])

                # Progresso a cada 3 episódios
                if idx % 3 == 0 or idx == 1:
                    print(f"   [Progresso] EP {idx}/{total_eps} ({num_ep})...")

                # Verifica se é novo ou precisa atualizar ANTES de extrair m3u8
                is_novo = num_ep not in ep_dict
                needs_update = atualizar_todos and num_ep in ep_dict
                
                if not is_novo and not needs_update:
                    # Já existe e não precisa atualizar - pula
                    continue
                
                # Se é novo, verifica filtro baixar_a_partir_do_ep
                if is_novo and anime.baixar_a_partir_do_ep > 0 and num_ep < anime.baixar_a_partir_do_ep:
                    continue

                # Extrai m3u8 SOMENTE se for necessário (novo ou atualização)
                ep_completo = scraper.extrair_m3u8(ep_data)

                if not ep_completo or 'm3u8' not in ep_completo:
                    self._log(f"Não foi possível extrair URL do episódio {num_ep}",
                             'warning', anime.id)
                    continue

                # Verifica se já foi assistido ou processado (apenas para definir status, não para pular)
                ja_assistido_ou_processado = (
                    self.db.is_episodio_assistido(anime.id, num_ep) or
                    self.db.is_episodio_processado(anime.id, num_ep)
                )

                if is_novo:
                    # Episódio novo - cria registro para aparecer no painel,
                    # mesmo que já tenha sido assistido/processado pelo Jellyfin.
                    if ja_assistido_ou_processado:
                        self._log(
                            f"Episódio {num_ep} já assistido/processado, cadastrando como completo no painel",
                            'info',
                            anime.id
                        )
                        status = 'completo'
                    else:
                        # Episódio novo realmente pendente
                        self._log(f"Novo episódio encontrado: {nome_anime} Ep {num_ep}", anime_id=anime.id)

                        # Envia notificação WhatsApp (se configurado)
                        try:
                            from services.whatsapp import notificar_novo_episodio
                            notificar_novo_episodio(nome_anime, num_ep)
                        except Exception as e:
                            pass

                        # Envia notificação Telegram (se configurado)
                        try:
                            if get_notificador:
                                notificador = get_notificador()
                                notificador.notificar_novo_episodio(
                                    anime_nome=nome_anime,
                                    ep_numero=num_ep,
                                    capa_path=anime.capa,
                                    anime_id=anime.id,
                                    url_ep=ep_completo.get('url', '')
                                )
                        except Exception as e:
                            self._log(f"Erro ao notificar Telegram: {e}", 'warning', anime.id)

                        status = 'pendente'

                    episodio = Episodio(
                        anime_id=anime.id,
                        numero=num_ep,
                        titulo=f"Episódio {num_ep}",
                        url=ep_completo['url'],
                        m3u8_url=ep_completo['m3u8'],
                        status_download=status
                    )
                    self.db.create_or_update_episodio(episodio)
                    novos_count += 1
                elif needs_update:
                    # Episódio existe mas queremos atualizar a URL
                    ep_existente = ep_dict[num_ep]

                    # Verifica se a URL mudou ou se estava com erro
                    url_mudou = ep_existente.m3u8_url != ep_completo['m3u8']
                    tinha_erro = ep_existente.status_download in ['erro', 'pendente']

                    if url_mudou or tinha_erro:
                        ep_existente.url = ep_completo['url']
                        ep_existente.m3u8_url = ep_completo['m3u8']

                        # Se tinha erro, reseta para pendente (mas não se já processado/assistido)
                        if tinha_erro and not ja_assistido_ou_processado:
                            ep_existente.status_download = 'pendente'
                            self._log(f"Ep {num_ep}: URL atualizada e status resetado para pendente",
                                     'info', anime.id)
                        else:
                            self._log(f"Ep {num_ep}: URL atualizada", 'info', anime.id)

                        self.db.create_or_update_episodio(ep_existente)
                        atualizados_count += 1

            # Verifica arquivos existentes na pasta de destino
            nums_encontrados = set(int(ep['numero']) for ep in episodios)
            existentes_na_pasta = self._verificar_arquivos_existentes(anime, nums_encontrados)

            # Mostra resumo da verificação
            print(f"\n   [RESUMO DA VERIFICACAO]")
            print(f"      - Novos episodios encontrados: {novos_count}")
            print(f"      - URLs atualizadas: {atualizados_count}")
            if existentes_na_pasta > 0:
                print(f"      - Ja existiam na pasta: {existentes_na_pasta}")
            print(f"      - Total no site: {len(episodios)}")
            
            total_msg = f"{novos_count} novos, {atualizados_count} atualizados"
            if existentes_na_pasta > 0:
                total_msg += f", {existentes_na_pasta} na pasta"
            self._log(f"Verificação concluída: {total_msg}",
                     'success' if novos_count > 0 or atualizados_count > 0 or existentes_na_pasta > 0 else 'info', anime.id)
            return novos_count

        except Exception as e:
            self._log(f"Erro ao verificar anime: {str(e)}", 'error', anime.id)
            return 0

    def verificar_arquivos_locais(self, anime: Anime) -> int:
        """Verifica apenas arquivos existentes na pasta, sem acessar o site.

        Útil quando os arquivos já estão no GDrive mas o banco não tem
        os metadados ou marca os episódios como pendentes.
        """
        self._log(f"Verificando arquivos locais: {anime.nome}", anime_id=anime.id)

        # 1) Resetar episódios que o arquivo sumiu
        resetados = self._resetar_episodios_faltantes(anime)
        if resetados > 0:
            self._log(f"Resetados {resetados} episódios (arquivo removido)", 'warning', anime.id)

        # 2) Verificar todos os arquivos na pasta e marcar como completo
        encontrados = self._verificar_arquivos_existentes(anime)

        if encontrados > 0:
            self._log(f"{encontrados} episódio(s) encontrado(s) na pasta e atualizado(s)", 'success', anime.id)
        else:
            self._log("Nenhum arquivo de vídeo encontrado na pasta", 'info', anime.id)

        return encontrados

    def _atualizar_episodios_existentes(self, anime: Anime, scraper) -> int:
        """Atualiza URLs dos episódios existentes quando a URL principal falha."""
        ep_existentes = self.db.get_episodios_by_anime(anime.id)
        
        if not ep_existentes:
            self._log("Nenhum episódio cadastrado para atualizar", 'warning', anime.id)
            return 0
        
        atualizados = 0
        
        for ep in ep_existentes:
            # Pular apenas se status é completo E tem resolucao (já baixado e verificado)
            if ep.status_download == 'completo' and getattr(ep, 'resolucao', None):
                continue

            if not ep.url:
                continue
            
            try:
                self._log(f"Atualizando EP {ep.numero}: {ep.url[:50]}...", 'info', anime.id)
                
                ep_data = {'numero': str(ep.numero).zfill(2), 'url': ep.url}
                resultado = scraper.extrair_m3u8(ep_data)
                
                if resultado and 'm3u8' in resultado:
                    nova_url = resultado['m3u8']
                    
                    if nova_url != ep.m3u8_url:
                        ep.url = resultado['url']
                        ep.m3u8_url = nova_url
                        
                        if ep.status_download == 'erro':
                            ep.status_download = 'pendente'
                            self._log(f"EP {ep.numero}: URL atualizada e status resetado", 'success', anime.id)
                        else:
                            self._log(f"EP {ep.numero}: URL atualizada", 'info', anime.id)
                        
                        self.db.create_or_update_episodio(ep)
                        atualizados += 1
                    else:
                        self._log(f"EP {ep.numero}: URL já está atualizada", 'info', anime.id)
                else:
                    self._log(f"EP {ep.numero}: Não foi possível extrair nova URL", 'warning', anime.id)
                    
            except Exception as e:
                self._log(f"EP {ep.numero}: Erro ao atualizar - {e}", 'error', anime.id)
        
        self._log(f"Atualização individual concluída. {atualizados}/{len(ep_existentes)} episódios atualizados",
                 'success' if atualizados > 0 else 'info', anime.id)
        return 0  # Retorna 0 novos, pois só atualizamos existentes

    def _resetar_episodios_faltantes(self, anime: Anime) -> int:
        """Verifica episódios marcados como 'completo' no banco e reseta para 'pendente'
        se o arquivo correspondente não existir mais na pasta.

        Retorna: Quantidade de episódios resetados para pendente.
        """
        pasta_destino = anime.pasta_destino
        if not pasta_destino or not os.path.exists(pasta_destino):
            return 0

        temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada

        # Busca todos os episódios do anime com status 'completo'
        ep_completos = self.db.get_episodios_by_anime(anime.id, status='completo')
        if not ep_completos:
            return 0

        resetados = 0
        for ep in ep_completos:
            # Não reseta episódios que já foram assistidos ou processados pelo Jellyfin
            if self.db.is_episodio_assistido(anime.id, ep.numero) or self.db.is_episodio_processado(anime.id, ep.numero):
                continue

            # Calcula o número do arquivo baseado no episodio_inicial
            ep_num_arquivo = ep.numero + (anime.episodio_inicial - 1)
            nome_arquivo = f"{anime.nome} - S{temporada_fmt}E{ep_num_arquivo:02d}.mp4"
            caminho_arquivo = os.path.join(pasta_destino, nome_arquivo)

            if not os.path.exists(caminho_arquivo):
                # Arquivo foi excluído da pasta, resetar para pendente
                self.db.update_episodio_status(ep.id, 'pendente',
                                                resolucao='', tamanho_mb=0.0,
                                                duracao='', proporcao='', codec_video='',
                                                codec_audio='', fps='', bitrate='')
                resetados += 1
                self._log(f"Ep {ep.numero}: Arquivo não encontrado na pasta (E{ep_num_arquivo:02d}), "
                         f"status resetado para pendente", 'warning', anime.id)

        if resetados > 0:
            self._log(f"{resetados} episódio(s) resetado(s) para pendente (arquivo excluído da pasta)",
                     'warning', anime.id)
        return resetados

    def _extrair_e_salvar_metadados(self, anime: Anime, ep: Episodio, caminho_arquivo: str):
        """Extrai metadados do arquivo de vídeo e salva no banco."""
        try:
            meta = self.downloader.extrair_metadados_video(caminho_arquivo)
            if meta['valido']:
                self.db.update_episodio_status(
                    ep.id, 'completo',
                    resolucao=meta['resolucao'],
                    tamanho_mb=meta['tamanho_mb'],
                    duracao=meta['duracao'],
                    proporcao=meta['proporcao'],
                    codec_video=meta['codec_video'],
                    codec_audio=meta['codec_audio'],
                    fps=meta['fps'],
                    bitrate=meta['bitrate']
                )
                self._log(
                    f"Ep {ep.numero}: Metadados extraídos -> "
                    f"Res {meta['resolucao'] or '?'}, "
                    f"{meta['duracao'] or '?'}, "
                    f"{meta['tamanho_mb']:.1f}MB, "
                    f"Codec {meta['codec_video'] or '?'}, "
                    f"Audio {meta['codec_audio'] or '?'}, "
                    f"FPS {meta['fps'] or '?'}, "
                    f"Bitrate {meta['bitrate'] or '?'}"[:300],
                    'info', anime.id
                )
        except Exception as e:
            self._log(f"Ep {ep.numero}: Erro ao extrair metadados: {e}", 'warning', anime.id)

    def _verificar_arquivos_existentes(self, anime: Anime, ep_numeros: Set[int] = None) -> int:
        """Verifica na pasta de destino se já existem arquivos baixados.
        Extrai metadados dos arquivos existentes e salva no banco.
        Se a pasta exata não existe, tenta variações do nome no diretório pai.

        Args:
            anime: Objeto Anime
            ep_numeros: Set com números de episódios a verificar (opcional)

        Retorna: Quantidade de episódios marcados como completos.
        """
        pasta_destino = anime.pasta_destino
        if not pasta_destino:
            return 0

        # Se a pasta não existe, tenta encontrar variações do nome no diretório pai
        if not os.path.exists(pasta_destino):
            dir_pai = os.path.dirname(pasta_destino)
            nome_pasta = os.path.basename(pasta_destino)
            if os.path.exists(dir_pai):
                # Lista pastas no diretório pai e procura similaridades
                try:
                    pastas = [d for d in os.listdir(dir_pai) if os.path.isdir(os.path.join(dir_pai, d))]
                except (OSError, PermissionError):
                    pastas = []

                # Tenta encontrar uma pasta que comece com o nome do anime (sem números finais)
                nome_base = anime.nome.rstrip('0123456789 ').strip()
                pasta_encontrada = None
                for p in pastas:
                    if p == nome_pasta:
                        pasta_encontrada = p
                        break
                    if p.lower().startswith(nome_base.lower()) or nome_base.lower().startswith(p.lower()):
                        pasta_encontrada = p
                        break

                if pasta_encontrada:
                    pasta_destino = os.path.join(dir_pai, pasta_encontrada)
                    self._log(f"Pasta encontrada: {pasta_destino}", 'info', anime.id)
                else:
                    return 0
            else:
                return 0

        # Padrão do arquivo: "Nome Anime - S01E*.mp4"
        temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
        padrao_busca = os.path.join(pasta_destino, f"{anime.nome} - S{temporada_fmt}E*.mp4")

        try:
            arquivos = glob.glob(padrao_busca)
        except Exception as e:
            self._log(f"Erro ao buscar arquivos em {pasta_destino}: {e}", 'warning', anime.id)
            return 0

        # Se não encontrou com o nome exato, tenta variações (sem números no nome)
        if not arquivos:
            nome_base = anime.nome.rstrip('0123456789 ').strip()
            if nome_base != anime.nome:
                padrao_busca_alt = os.path.join(pasta_destino, f"{nome_base} - S{temporada_fmt}E*.mp4")
                try:
                    arquivos_alt = glob.glob(padrao_busca_alt)
                    if arquivos_alt:
                        arquivos = arquivos_alt
                        self._log(f"Arquivos encontrados com nome base: {nome_base}", 'info', anime.id)
                except Exception:
                    pass

            # Tenta ainda mais genérico: qualquer mp4 na pasta
            if not arquivos:
                try:
                    arquivos_mp4 = glob.glob(os.path.join(pasta_destino, "*.mp4"))
                    if arquivos_mp4:
                        arquivos = arquivos_mp4
                        self._log(f"Arquivos encontrados genéricamente na pasta", 'info', anime.id)
                except Exception:
                    pass

        if not arquivos:
            return 0

        # Extrai números de episódio dos nomes de arquivo
        ep_encontrados = set()
        for arquivo in arquivos:
            nome_arquivo = os.path.basename(arquivo)
            # Padrão: "Anime - S01E05.mp4" -> extrai 05
            try:
                # Procura por E seguido de número antes de .mp4
                import re
                match = re.search(rf'S{temporada_fmt}E(\d+)\.mp4$', nome_arquivo)
                if match:
                    ep_num = int(match.group(1))
                    ep_encontrados.add(ep_num)
            except Exception:
                continue

        if not ep_encontrados:
            return 0

        # Se forneceu números específicos, filtra apenas esses
        if ep_numeros:
            ep_verificar = ep_encontrados.intersection(ep_numeros)
        else:
            ep_verificar = ep_encontrados

        if not ep_verificar:
            return 0

        # Busca episódios existentes no banco
        ep_existentes = self.db.get_episodios_by_anime(anime.id)
        ep_dict = {e.numero: e for e in ep_existentes}

        marcados_completos = 0
        for ep_num in ep_verificar:
            # Calcula o número do site baseado no episodio_inicial
            ep_site_num = ep_num - (anime.episodio_inicial - 1) if anime.episodio_inicial > 1 else ep_num

            if ep_site_num in ep_dict:
                ep = ep_dict[ep_site_num]
                if ep.status_download != 'completo':
                    # Atualiza status para completo
                    self.db.update_episodio_status(ep.id, 'completo')
                    marcados_completos += 1
                    self._log(f"Ep {ep_site_num}: Arquivo já existe na pasta (E{ep_num:02d}), marcado como completo",
                             'info', anime.id)
                # Sempre extrai/atualiza metadados do arquivo existente
                caminho_arquivo = os.path.join(pasta_destino, f"{anime.nome} - S{temporada_fmt}E{ep_num:02d}.mp4")
                self._extrair_e_salvar_metadados(anime, ep, caminho_arquivo)
            else:
                # Episódio existe na pasta mas não no banco - cria registro
                # Tenta descobrir a URL ou deixa sem
                novo_ep = Episodio(
                    anime_id=anime.id,
                    numero=ep_site_num,
                    titulo=f"Episódio {ep_site_num}",
                    url='',
                    m3u8_url='',
                    status_download='completo'
                )
                self.db.create_or_update_episodio(novo_ep)
                marcados_completos += 1
                self._log(f"Ep {ep_site_num}: Criado registro para arquivo existente (E{ep_num:02d})",
                         'info', anime.id)
                # Extrai metadados para o novo registro
                caminho_arquivo = os.path.join(pasta_destino, f"{anime.nome} - S{temporada_fmt}E{ep_num:02d}.mp4")
                # Recupera o episódio recém-criado para extrair metadados
                ep_criado = self.db.get_episodio_by_numero(anime.id, ep_site_num)
                if ep_criado:
                    self._extrair_e_salvar_metadados(anime, ep_criado, caminho_arquivo)

        if marcados_completos > 0:
            self._log(f"{marcados_completos} episódio(s) encontrado(s) na pasta e marcado(s) como completo(s)",
                     'success', anime.id)

        return marcados_completos

    def baixar_pendentes(self, anime: Anime) -> int:
        """Baixa todos os episódios pendentes de um anime."""
        pendentes = self.db.get_episodios_by_anime(anime.id, status='pendente')

        # Ignora episódios já assistidos ou processados pelo Jellyfin
        pendentes = [
            ep for ep in pendentes
            if not self.db.is_episodio_assistido(anime.id, ep.numero)
            and not self.db.is_episodio_processado(anime.id, ep.numero)
        ]

        if not pendentes:
            print(f"   [OK] Nenhum episodio pendente para baixar\n")
            return 0

        # Mostra quais episódios serão baixados
        nums_pendentes = [ep.numero for ep in pendentes]
        print(f"\n   [BAIXANDO {len(pendentes)} EPISODIO(S)]")
        print(f"      Numeros: {', '.join(str(n) for n in sorted(nums_pendentes))}")
        print(f"{'-'*60}")

        self._log(f"Baixando {len(pendentes)} episódios pendentes de {anime.nome}",
                 anime_id=anime.id)
        self._atualizar_status(anime.id, 'baixando')

        # Atualiza status para baixando
        for ep in pendentes:
            self.db.update_episodio_status(ep.id, 'baixando')

        # Baixa episódios
        resultados = self.downloader.baixar_multiplos(
            pendentes, anime.nome, anime.pasta_destino or None,
            temporada=anime.temporada or "01",
            episodio_inicial=anime.episodio_inicial or 1
        )

        # Conta sucessos e atualiza estatísticas
        sucessos = sum(1 for ok in resultados.values() if ok)
        falhas = len(pendentes) - sucessos
        maior_baixado = max((ep.numero for ep in pendentes if resultados.get(ep.id)), default=0)

        if maior_baixado > anime.ultimo_episodio_baixado:
            self.db.update_anime_stats(anime.id, ultimo_baixado=maior_baixado)

        # Extrai metadados dos episódios baixados com sucesso
        temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
        for ep in pendentes:
            if resultados.get(ep.id):
                ep_num_arquivo = ep.numero + (anime.episodio_inicial - 1)
                caminho_arquivo = os.path.join(
                    anime.pasta_destino or DOWNLOADS_DIR,
                    f"{anime.nome} - S{temporada_fmt}E{ep_num_arquivo:02d}.mp4"
                )
                if os.path.exists(caminho_arquivo):
                    self._extrair_e_salvar_metadados(anime, ep, caminho_arquivo)

        # Mostra resumo do download
        print(f"\n   [RESUMO DO DOWNLOAD]")
        print(f"      - Baixados com sucesso: {sucessos}")
        if falhas > 0:
            print(f"      - Falhas: {falhas}")
        print(f"      - Total: {len(pendentes)}")
        print(f"{'='*60}\n")

        self._log(f"Download concluído: {sucessos}/{len(pendentes)} sucessos",
                 'success' if sucessos > 0 else 'warning', anime.id)
        self._atualizar_status(anime.id, 'ativo')

        return sucessos

    def _mostrar_info_anime(self, anime: Anime):
        """Mostra informações detalhadas do anime no console."""
        # Obtém estatísticas do anime
        episodios = self.db.get_episodios_by_anime(anime.id)
        eps_completos = [e for e in episodios if e.status_download == 'completo']
        eps_pendentes = [e for e in episodios if e.status_download == 'pendente']
        eps_baixando = [e for e in episodios if e.status_download == 'baixando']
        eps_erro = [e for e in episodios if e.status_download == 'erro']
        
        # Formata temporada
        temp_fmt = f"S{anime.temporada.zfill(2)}" if anime.temporada.isdigit() else f"S{anime.temporada}"
        
        # Calcula episódio inicial/final baseado no offset
        ep_inicial = anime.episodio_inicial if anime.episodio_inicial > 1 else 1

        print(f"\n{'='*60}")
        print(f"[ANIME] {anime.nome}")
        print(f"{'='*60}")
        print(f"   ID: {anime.id}")
        print(f"   URL: {anime.url}")
        print(f"   Site: {anime.site}")
        print(f"   Pasta de destino: {anime.pasta_destino or 'Padrão'}")
        print(f"   Temporada: {temp_fmt}")
        print(f"   Episódio inicial (offset): {ep_inicial}")
        if anime.baixar_a_partir_do_ep > 0:
            print(f"   Baixar a partir do ep: {anime.baixar_a_partir_do_ep} (ignorando anteriores)")
        print(f"   Status: {'Ativo' if anime.ativo else 'Inativo'}")
        print(f"{'-'*60}")
        print(f"   ESTATISTICAS DE EPISODIOS:")
        print(f"      - Total cadastrados: {len(episodios)}")
        print(f"      - Completos (baixados): {len(eps_completos)}")
        print(f"      - Pendentes: {len(eps_pendentes)}")
        print(f"      - Baixando: {len(eps_baixando)}")
        print(f"      - Com erro: {len(eps_erro)}")
        print(f"   Ultimo encontrado no site: {anime.ultimo_episodio_encontrado or 'N/A'}")
        print(f"   Ultimo baixado: {anime.ultimo_episodio_baixado or 'N/A'}")
        print(f"{'='*60}\n")
        
        # Log também no banco
        self._log(f"Iniciando processamento - Total: {len(episodios)} eps, "
                  f"Completos: {len(eps_completos)}, Pendentes: {len(eps_pendentes)}", 
                  'info', anime.id)

    def _processar_jellyfin(self):
        """Processa a integração com Jellyfin (mover/excluir assistidos)."""
        if not self.jellyfin or not self.jellyfin.ativo:
            return
        try:
            self._log("Verificando episódios assistidos no Jellyfin", prefixo='JELLYFIN')
            res = self.jellyfin.processar_todos()
            if res.get('ok'):
                total_processados = sum(
                    r.get('processados', 0) for r in res.get('resultados', [])
                )
                if total_processados > 0:
                    self._log(
                        f"Jellyfin: {total_processados} episódio(s) processado(s)",
                        'success',
                        prefixo='JELLYFIN'
                    )
                else:
                    self._log("Jellyfin: nenhum episódio para processar", 'info', prefixo='JELLYFIN')
        except Exception as e:
            self._log(f"Erro na integração Jellyfin: {e}", 'error', prefixo='JELLYFIN')

    def _deve_processar_jellyfin(self) -> bool:
        """Verifica se é hora de processar Jellyfin baseado nos horários agendados."""
        if not self.jellyfin or not self.jellyfin.ativo:
            return False

        horarios = self.db.get_horarios_jellyfin()

        # Se não tem horários agendados, processa em todo ciclo (comportamento padrão)
        if not horarios:
            return True

        agora = datetime.now()
        hora_atual = agora.strftime('%H:%M')

        # Evita processar duas vezes no mesmo minuto
        if self._ultimo_processamento_jellyfin == hora_atual:
            return False

        for h in horarios:
            horario = h.get('horario', '') if isinstance(h, dict) else h
            if str(horario) == hora_atual:
                return True

        return False

    def executar_ciclo(self):
        """Executa um ciclo completo de verificação e download."""
        import time
        ciclo_start = time.time()
        
        self._log("Iniciando ciclo de monitoramento")

        # Processa integração Jellyfin se estiver na hora
        if self._deve_processar_jellyfin():
            self._processar_jellyfin()
            self._ultimo_processamento_jellyfin = datetime.now().strftime('%H:%M')

        # Obtém todos os animes ativos
        animes = self.db.get_all_animes(ativos_only=True)

        if not animes:
            self._log("Nenhum anime ativo para monitorar")
            return

        total_novos = 0
        total_baixados = 0

        for idx, anime in enumerate(animes, 1):
            if self._stop_event.is_set():
                break
            
            anime_start = time.time()
            self._log(f"[{idx}/{len(animes)}] Processando anime: {anime.nome}")

            # Mostra informações do anime antes de processar
            self._mostrar_info_anime(anime)

            # Verifica por novos episódios
            novos = self.verificar_anime(anime)
            total_novos += novos

            # Baixa episódios pendentes
            if self._stop_event.is_set():
                break

            baixados = self.baixar_pendentes(anime)
            total_baixados += baixados
            
            anime_elapsed = time.time() - anime_start
            self._log(f"Anime {anime.nome} processado em {anime_elapsed:.1f}s")

        ciclo_elapsed = time.time() - ciclo_start
        self._log(f"Ciclo concluído em {ciclo_elapsed:.1f}s. Novos: {total_novos}, Baixados: {total_baixados}")

        # Notificação Telegram ao final do ciclo
        try:
            if get_notificador:
                notificador = get_notificador()
                notificador.notificar_resumo_ciclo(
                    total_animes=len(animes),
                    novos_eps=total_novos,
                    baixados=total_baixados,
                    falhas=0,  # TODO: contar falhas se disponível
                    duracao_seg=ciclo_elapsed
                )
        except Exception as e:
            self._log(f"Erro ao notificar resumo Telegram: {e}", 'warning')

        # Discovery de novos lançamentos (Fase 2)
        if self.discovery:
            try:
                self._log("Verificando novos lançamentos no TopAnimes.net...")
                novos_lancamentos = self.discovery.verificar_novos_lancamentos()
                if novos_lancamentos:
                    self._log(f"{len(novos_lancamentos)} novo(s) lançamento(s) descoberto(s)!")
                    try:
                        if get_notificador:
                            notificador = get_notificador()
                            notificador.notificar_novos_lancamentos(novos_lancamentos)
                    except Exception as e:
                        self._log(f"Erro ao notificar novos lançamentos Telegram: {e}", 'warning')
            except Exception as e:
                self._log(f"Erro no discovery de novos lançamentos: {e}", 'warning')

    def _loop_monitoramento(self):
        """Loop principal do monitoramento."""
        while not self._stop_event.is_set():
            self._recarregar_config()

            try:
                self.executar_ciclo()
            except Exception as e:
                self._log(f"Erro no ciclo de monitoramento: {e}", 'error')

            if self._stop_event.is_set():
                break

            if getattr(self, 'modo_agendamento', 'intervalo') == 'horarios':
                # Modo horários agendados: dorme até o próximo horário programado
                self._aguardar_proximo_horario()
            else:
                # Modo intervalo: dorme por N minutos
                self._aguardar_intervalo()

    def _aguardar_intervalo(self):
        """Aguarda o intervalo configurado entre ciclos."""
        segundos = max(1, self.interval_minutes * 60)
        self._log(f"Aguardando {self.interval_minutes} minuto(s) até o próximo ciclo", prefixo='SCHEDULE')
        for _ in range(segundos):
            if self._stop_event.is_set():
                break
            time.sleep(1)

    def _aguardar_proximo_horario(self):
        """Aguarda até o próximo horário agendado."""
        try:
            horarios = self.db.get_horarios_agendados()
        except Exception:
            horarios = []

        if not horarios:
            self._log("Nenhum horário agendado configurado. Usando intervalo padrão de 30 minutos.", 'warning', prefixo='SCHEDULE')
            for _ in range(30 * 60):
                if self._stop_event.is_set():
                    break
                time.sleep(1)
            return

        from datetime import datetime, timedelta
        agora = datetime.now()
        hoje = agora.date()
        proximos = []
        for item in horarios:
            h = item.get('horario', '') if isinstance(item, dict) else item
            try:
                hora, minuto = map(int, str(h).split(':'))
                dt = datetime(hoje.year, hoje.month, hoje.day, hora, minuto)
                if dt <= agora:
                    dt += timedelta(days=1)
                proximos.append((dt, h))
            except Exception:
                continue

        if not proximos:
            self._log("Horários inválidos configurados", 'error', prefixo='SCHEDULE')
            time.sleep(60)
            return

        proximo_dt, proximo_h = min(proximos, key=lambda x: x[0])
        segundos_espera = max(1, int((proximo_dt - agora).total_seconds()))
        self._log(f"Próximo ciclo agendado para {proximo_h} (em {segundos_espera//60} minutos)", prefixo='SCHEDULE')
        for _ in range(segundos_espera):
            if self._stop_event.is_set():
                break
            time.sleep(1)

    def iniciar(self):
        """Inicia o serviço de monitoramento em thread separada."""
        if self._running:
            self._log("Monitoramento já está em execução", 'warning')
            return False

        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(target=self._loop_monitoramento, daemon=True)
        self._thread.start()
        self._log(f"Monitoramento iniciado (intervalo: {self.interval_minutes} minutos)")
        return True

    def parar(self):
        """Para o serviço de monitoramento."""
        if not self._running:
            return

        self._stop_event.set()
        self.downloader.parar()

        if self._thread:
            self._thread.join(timeout=5)

        self._running = False
        self._log("Monitoramento parado")

    def esta_rodando(self) -> bool:
        """Verifica se o monitoramento está ativo."""
        return self._running

    def verificar_agora(self):
        """Executa uma verificação manual imediata."""
        if not self._running:
            # Executa uma vez sem iniciar o loop
            self.executar_ciclo()
        else:
            self._log("Já está rodando, aguarde o próximo ciclo")
