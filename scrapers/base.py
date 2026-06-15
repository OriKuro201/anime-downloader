"""
Scraper base com funcionalidades comuns.
"""
import re
import requests
from abc import ABC, abstractmethod
from typing import List, Dict, Optional, Tuple
from urllib.parse import urljoin, unquote, urlparse
from bs4 import BeautifulSoup
from config.settings import DEFAULT_HEADERS, Colors


class BaseScraper(ABC):
    """Classe base para todos os scrapers de animes."""

    def __init__(self, headers: Dict = None):
        self.headers = headers or DEFAULT_HEADERS.copy()
        self.session = requests.Session()
        self.session.headers.update(self.headers)

    def get_soup(self, url: str, timeout: int = 15, retries: int = 2) -> Optional[BeautifulSoup]:
        """Faz uma requisição GET e retorna o BeautifulSoup.
        
        Args:
            url: URL para acessar
            timeout: Timeout em segundos (padrão: 15)
            retries: Número de tentativas em caso de falha (padrão: 2)
        """
        import time
        
        last_error = None
        for attempt in range(retries):
            try:
                resp = self.session.get(url, timeout=timeout)
                resp.raise_for_status()
                return BeautifulSoup(resp.text, 'html.parser')
            except Exception as e:
                last_error = e
                if attempt < retries - 1:
                    wait_time = 2 ** attempt  # Backoff: 1s, 2s, 4s...
                    self._log(f"Erro ao acessar {url[:50]}... (tentativa {attempt+1}/{retries}), retry em {wait_time}s: {e}", 'warning')
                    time.sleep(wait_time)
                else:
                    break
        
        self._log(f"Erro ao acessar {url[:50]}... após {retries} tentativas: {last_error}", 'error')
        return None

    @abstractmethod
    def coletar_episodios(self, url: str) -> Tuple[str, List[Dict]]:
        """
        Coleta todos os episódios a partir de uma URL.
        Retorna: (nome_anime, lista_de_episodios)
        """
        pass

    @abstractmethod
    def extrair_m3u8(self, ep: Dict, ignorar_url: str = None) -> Optional[Dict]:
        """
        Extrai a URL do stream m3u8 para um episódio.
        Retorna o episódio com a chave 'm3u8' adicionada, ou None.
        
        Args:
            ep: Dicionário com dados do episódio (url, numero)
            ignorar_url: URL específica para ignorar (útil quando uma URL deu erro)
        """
        pass

    def detectar_site(self, url: str) -> str:
        """Detecta qual site a URL pertence."""
        url_lower = url.lower()
        if 'topanimes.net' in url_lower:
            return 'topanimes'
        elif 'animesdigital.org' in url_lower:
            return 'animesdigital'
        elif 'baixaranime2.net' in url_lower:
            return 'baixaranime2'
        return 'unknown'

    def extrair_numero_episodio(self, texto: str, padroes: List[str] = None) -> Optional[int]:
        """Extrai o número do episódio de um texto."""
        padroes = padroes or [
            r'epis[oó]dio\s*(\d+)',
            r'ep\s*[:#]?\s*(\d+)',
            r'\b(\d+)\s*º?\s*ep',
            r'[#:](\d+)\s*-',
            r'EP\s*(\d+)',
            r'episodio-(\d+)',
        ]
        for padrao in padroes:
            match = re.search(padrao, texto, re.IGNORECASE)
            if match:
                return int(match.group(1))
        return None

    def limpar_nome_anime(self, nome: str) -> str:
        """Remove sufixos comuns e caracteres inválidos do nome do anime."""
        import re
        # Remove padrões de episódios
        nome = re.sub(r'\s*[-–—]?\s*Epis[oó]dio\s*\d+.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*[-–—]?\s*EP\s*\d+.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*[-–—]\s*TopAnimes\.net.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*-\s*Animes?.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*\|\s*.*$', '', nome, flags=re.IGNORECASE)
        # Remove caracteres inválidos para arquivo
        nome = re.sub(r'[\\/*?:"<>|]', "", nome).strip()
        # Remove espaços e traços extras no final
        nome = re.sub(r'\s+[-–—]\s*$', '', nome).strip()
        return nome

    def tentar_extrair_m3u8_do_iframe(self, iframe_src: str) -> Optional[str]:
        """Tenta extrair URL m3u8 de um iframe src - método comum."""
        if not iframe_src:
            return None

        src = iframe_src
        src_decoded = unquote(iframe_src)
        parsed = urlparse(src)
        base_url = f"{parsed.scheme}://{parsed.netloc}"
        
        self._log(f"Analisando iframe: {src[:80]}...")
        self._log(f"  Base URL: {base_url}")
        self._log(f"  Path: {parsed.path}")
        if parsed.query:
            self._log(f"  Query: {parsed.query[:80]}...")

        # --- Player pages que precisam de tratamento especial ---

        # 1. Aviso redirect page - extrai URL real do parametro 'url'
        if '/aviso/' in src_decoded.lower():
            aviso_url_match = re.search(r'[?&]url=([^&]+)', src_decoded)
            if aviso_url_match:
                inner_url = unquote(aviso_url_match.group(1))
                self._log(f"  Aviso redirect -> URL interna: {inner_url[:60]}...")
                # Se inner_url é um player conhecido, processa recursivamente
                if 'csst.online' in inner_url.lower():
                    csst_inner = re.search(r'csst\.online/embed/(\d+)', inner_url, re.IGNORECASE)
                    if csst_inner:
                        m3u8 = self._extrair_csst_online(csst_inner.group(1), iframe_src)
                        if m3u8:
                            return m3u8
                elif 'abyssplayer.com' in inner_url.lower():
                    m3u8 = self._extrair_abyssplayer(inner_url)
                    if m3u8:
                        return m3u8
                # Tenta extrair genericamente da URL interna
                m3u8 = self._extrair_do_player_embed(inner_url)
                if m3u8:
                    return m3u8

        # 2. Antivirus3 - Zuplay-like player: tenta extrair da página.
        #    NÃO retorna a URL do iframe como fallback pois o yt-dlp não consegue
        #    processar a página do antivirus3 (Unsupported URL).
        if '/antivirus3/' in src_decoded.lower():
            m3u8 = self._extrair_do_player_embed(iframe_src)
            if m3u8:
                return m3u8
            self._log(f"  Player antivirus3 não retornou vídeo direto, ignorando", 'warning')
            return None

        # 2b. Antivirus2/yes (OdaCDN) - A PÁGINA INTERMEDIÁRIA contém a URL real do CDN
        #    O parâmetro id contém um path relativo, mas a URL real está no jwplayer setup da página
        if '/antivirus2/' in src_decoded.lower() and '/yes/' in src_decoded.lower():
            m3u8 = self._extrair_do_player_embed(iframe_src)
            if m3u8:
                return m3u8
            # Fallback: tenta extrair do parametro id (comportamento antigo)
            match = re.search(r'[?&]id=([^&]+\.m3u8[^&]*)', src_decoded, re.IGNORECASE)
            if match:
                m3u8_path = unquote(match.group(1))
                if m3u8_path.startswith('http'):
                    return m3u8_path
                else:
                    if not m3u8_path.startswith('/'):
                        m3u8_path = '/' + m3u8_path
                    m3u8_url = f"{base_url}{m3u8_path}"
                    self._log(f"URL relativo detectado, construindo URL completa: {m3u8_url[:60]}...")
                    return m3u8_url

        # --- Fim tratamento especial ---

        # Player Chplay/Ruplay (api.anivideo.net, png.strp2p.com, etc)
        match = re.search(r'[?&]d=(https?://[^&]+\.m3u8[^&]*)', src_decoded, re.IGNORECASE)
        if match:
            result = unquote(match.group(1))
            self._log(f"Encontrado m3u8 no parametro 'd': {result[:60]}...")
            return result

        # OdaCDN DRM - URLs do tipo /drm/a/271607/8/png.m3u8
        match = re.search(r'(/drm/[^\s"\'&]+\.m3u8)', src_decoded, re.IGNORECASE)
        if match:
            return f"{base_url}{match.group(1)}"

        # OdaCDN com paths diretos /sbt/f-cdn/.../cdn_stream.m3u8
        match = re.search(r'(/sbt/[^\s"\'&]+\.m3u8)', src_decoded, re.IGNORECASE)
        if match:
            return f"{base_url}{match.group(1)}"

        # CSST.online embed (player externo)
        csst_match = re.search(r'csst\.online/embed/(\d+)', src_decoded, re.IGNORECASE)
        if csst_match:
            video_id = csst_match.group(1)
            m3u8 = self._extrair_csst_online(video_id, iframe_src)
            if m3u8:
                return m3u8

        # Abyssplayer (player externo)
        abyss_match = re.search(r'abyssplayer\.com/([^?&/]+)', src_decoded, re.IGNORECASE)
        if abyss_match:
            m3u8 = self._extrair_abyssplayer(iframe_src)
            if m3u8:
                return m3u8

        # Zuplay - arquivo MP4 direto (apenas se for URL direto, não player page)
        # Player pages como antivirus3, aviso, etc não devem ser retornadas diretamente
        is_player_page = '/antivirus' in src_decoded.lower() or '/aviso/' in src_decoded.lower()
        if not is_player_page:
            mp4_match = re.search(r'https?://[^\s"?&<>]+\.mp4(?:\?[^\s"<>]*)?', src_decoded, re.IGNORECASE)
            if mp4_match:
                self._log(f"Encontrado MP4 direto: {mp4_match.group(0)[:60]}...")
                return mp4_match.group(0)

        # Tenta capturar m3u8 direto no src (fallback)
        match = re.search(r'(https?://[^\s"\'&]+\.m3u8[^\s"\'&]*)', src_decoded, re.IGNORECASE)
        if match:
            return match.group(1)

        # Se chegou aqui, pode ser um player que precisa ser acessado
        # Tenta fazer uma requisição ao iframe
        self._log(f"Nenhum padrão direto encontrado, acessando iframe: {src[:40]}...")
        return self._extrair_do_player_embed(iframe_src)

    def _extrair_csst_online(self, video_id: str, referer: str = None) -> Optional[str]:
        """Extrai m3u8 do player csst.online."""
        try:
            # O csst.online geralmente retorna um embed que redireciona
            headers = self.headers.copy()
            headers['Referer'] = referer or 'https://topanimes.net/'

            resp = self.session.get(f"https://csst.online/embed/{video_id}",
                                   headers=headers, timeout=30, allow_redirects=True)

            # Procura m3u8 na resposta
            m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', resp.text)
            if m3u8_match:
                return m3u8_match.group(1)

            # Procura URL de player secundário
            iframe_match = re.search(r'<iframe[^>]+src=["\']([^"\']+)', resp.text, re.IGNORECASE)
            if iframe_match:
                return self._extrair_do_player_embed(iframe_match.group(1))

            return None
        except Exception as e:
            self._log(f"Erro ao extrair csst.online: {e}", 'warning')
            return None

    def _extrair_abyssplayer(self, iframe_src: str) -> Optional[str]:
        """Extrai m3u8 do abyssplayer."""
        try:
            headers = self.headers.copy()
            headers['Referer'] = 'https://topanimes.net/'

            resp = self.session.get(iframe_src, headers=headers, timeout=30)

            # Procura por configuração de vídeo
            m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', resp.text)
            if m3u8_match:
                return m3u8_match.group(1)

            # Procura em scripts
            script_match = re.search(r'sources\s*:\s*(\[[^\]]+\])', resp.text, re.IGNORECASE)
            if script_match:
                try:
                    import json
                    sources = json.loads(script_match.group(1))
                    for source in sources:
                        if isinstance(source, dict) and 'file' in source:
                            return source['file']
                        elif isinstance(source, str):
                            return source
                except:
                    pass

            return None
        except Exception as e:
            self._log(f"Erro ao extrair abyssplayer: {e}", 'warning')
            return None

    def _extrair_do_player_embed(self, iframe_src: str) -> Optional[str]:
        """Acessa um player embed e tenta extrair o m3u8/MP4."""
        try:
            headers = self.headers.copy()
            headers['Referer'] = 'https://topanimes.net/'

            resp = self.session.get(iframe_src, headers=headers, timeout=30,
                                   allow_redirects=True)

            # 1. Procura em tags <video> ou <source> (src attribute)
            video_match = re.search(r'<(?:video|source)[^>]+src=["\']([^"\']+\.(?:mp4|m3u8))["\']', resp.text, re.IGNORECASE)
            if video_match:
                self._log(f"Encontrado video/source tag: {video_match.group(1)[:60]}...")
                return video_match.group(1)

            # 2. Procura em data-* attributes (data-url, data-file, data-src, data-video)
            data_match = re.search(r'data-(?:url|file|src|video)\s*=\s*["\']([^"\']+\.(?:mp4|m3u8))["\']', resp.text, re.IGNORECASE)
            if data_match:
                self._log(f"Encontrado data-* attribute: {data_match.group(1)[:60]}...")
                return data_match.group(1)

            # 3. Procura m3u8 em qualquer lugar do HTML
            m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', resp.text)
            if m3u8_match:
                return m3u8_match.group(1)

            # 4. Procura formato Playerjs: file:"[360p]URL1/,[720p]URL2/,[1080p]URL3/"
            #    DEVE vir antes do MP4 genérico para não capturar a string toda com vírgulas
            playerjs_match = re.search(r'file\s*:\s*["\']((?:\[[^\]]+\]https?://[^"\'\s]+/?,?)*)["\']', resp.text, re.IGNORECASE)
            if playerjs_match:
                raw_file = playerjs_match.group(1)
                # Extrai todas as URLs com qualidade
                qualidades = re.findall(r'\[([^\]]+)\](https?://[^,\s]+)', raw_file, re.IGNORECASE)
                if qualidades:
                    # Ordena por qualidade (tenta pegar a maior)
                    # 1080p > 720p > 480p > 360p
                    ordem = {'1080p': 4, '720p': 3, '480p': 2, '360p': 1, '240p': 0}
                    qualidades.sort(key=lambda x: ordem.get(x[0].lower(), 0), reverse=True)
                    self._log(f"Encontrado Playerjs com {len(qualidades)} qualidades, melhor: {qualidades[0][0]}")
                    return qualidades[0][1].rstrip('/')
                # Se não encontrou com qualidade, tenta extrair URLs simples
                urls = re.findall(r'https?://[^,\s]+', raw_file, re.IGNORECASE)
                if urls:
                    return urls[-1].rstrip('/')  # Pega a última (geralmente a maior)

            # 5. Procura MP4 em qualquer lugar do HTML
            mp4_match = re.search(r'(https?://[^\s"\'<>]+\.mp4[^\s"\'<>]*)', resp.text)
            if mp4_match:
                return mp4_match.group(1)

            # 6. Procura em scripts (sources: [...]) - jwplayer style
            import json
            # Tenta capturar array completo de sources com objetos aninhados
            script_match = re.search(r'sources\s*:\s*(\[.*?\])\s*,', resp.text, re.IGNORECASE | re.DOTALL)
            if not script_match:
                script_match = re.search(r'sources\s*:\s*(\[.*?\])\s*\}', resp.text, re.IGNORECASE | re.DOTALL)
            if script_match:
                try:
                    raw_sources = script_match.group(1)
                    # Tenta extrair URLs diretamente do raw primeiro
                    file_urls = re.findall(r'["\']file["\']\s*:\s*["\'](https?://[^"\']+)["\']', raw_sources, re.IGNORECASE)
                    if file_urls:
                        self._log(f"Encontrado sources jwplayer com {len(file_urls)} URL(s)")
                        return file_urls[0]
                    # Tenta parsear como JSON
                    sources = json.loads(raw_sources)
                    for source in sources:
                        if isinstance(source, dict) and 'file' in source:
                            return source['file']
                        elif isinstance(source, str):
                            return source
                except Exception as e:
                    pass

            # 6b. Procura sources como array de objetos {file: "..."} com aspas simples
            script_match2 = re.search(r'sources\s*:\s*\[(.*?)\]', resp.text, re.IGNORECASE | re.DOTALL)
            if script_match2:
                try:
                    # Tenta substituir aspas simples por duplas e parsear
                    raw = script_match2.group(1)
                    # Procura file: "URL" ou file: 'URL'
                    file_match = re.search(r'file\s*:\s*["\'](https?://[^"\']+)["\']', raw, re.IGNORECASE)
                    if file_match:
                        return file_match.group(1)
                except:
                    pass

            # 7. Procura por file: ou url: com .mp4/.m3u8 em scripts
            js_match = re.search(r'(?:file|url|src)\s*:\s*["\']([^"\']+\.(?:mp4|m3u8))["\']', resp.text, re.IGNORECASE)
            if js_match:
                self._log(f"Encontrado URL em JS: {js_match.group(1)[:60]}...")
                return js_match.group(1)

            # 7b. Procura console.log("Vídeo Encontrado:", "URL") - padrão do antivirus3
            console_match = re.search(
                r'console\.log\s*\(\s*["\'][^"\']*(?:[Vv][íi]deo|[Ff]ound|[Ee]ncontrado)[^"\']*["\']\s*,\s*["\'](https?://[^"\']+)["\']\s*\)',
                resp.text, re.IGNORECASE
            )
            if console_match:
                self._log(f"Encontrado console.log com URL: {console_match.group(1)[:60]}...")
                return console_match.group(1)

            # 7c. Procura console.log sem texto específico: console.log("...", "https://...mp4")
            console_match2 = re.search(
                r'console\.log\s*\(\s*["\'][^"\']*["\']\s*,\s*["\'](https?://[^"\']+\.(?:mp4|m3u8)[^"\']*)["\']\s*\)',
                resp.text, re.IGNORECASE
            )
            if console_match2:
                self._log(f"Encontrado console.log genérico com URL: {console_match2.group(1)[:60]}...")
                return console_match2.group(1)

            # 8. Procura redirecionamento meta refresh
            meta_match = re.search(r'<meta[^>]*http-equiv=["\']refresh["\'][^>]*url=([^"\'>\s]+)',
                                  resp.text, re.IGNORECASE)
            if meta_match:
                return meta_match.group(1)

            # 8. Procura variáveis JavaScript com URLs de vídeo
            js_var_match = re.search(r'var\s+(?:src|url|file|videoUrl|source)\s*=\s*["\'](https?://[^"\']+\.(?:mp4|m3u8))["\']', resp.text, re.IGNORECASE)
            if js_var_match:
                self._log(f"Encontrado JS var com URL: {js_var_match.group(1)[:60]}...")
                return js_var_match.group(1)

            # 9. Procura video.src ou player.src em JavaScript
            player_src_match = re.search(r'(?:video|player|source)\.src\s*=\s*["\'](https?://[^"\']+\.(?:mp4|m3u8))["\']', resp.text, re.IGNORECASE)
            if player_src_match:
                self._log(f"Encontrado player.src: {player_src_match.group(1)[:60]}...")
                return player_src_match.group(1)

            # 10. Procura iframe aninhado
            nested_iframe_match = re.search(r'<iframe[^>]+src=["\'](https?://[^"\']+)["\']', resp.text, re.IGNORECASE)
            if nested_iframe_match:
                nested_url = nested_iframe_match.group(1)
                if nested_url != iframe_src:
                    self._log(f"Encontrado iframe aninhado: {nested_url[:60]}...")
                    return self._extrair_do_player_embed(nested_url)

            # 11. Se a resposta é um redirect 302/307, obtém a URL final
            if resp.history and any(r.status_code in (301, 302, 307, 308) for r in resp.history):
                final_url = resp.url
                self._log(f"Redirect detectado para: {final_url[:60]}...")
                if final_url.endswith(('.mp4', '.m3u8')) or 'video' in final_url.lower():
                    return final_url

            # 12. Tenta pegar qualquer URL que pareça ser vídeo no JavaScript
            any_video_match = re.search(r'https?://[^\s"\'<>]+\.(?:mp4|m3u8)(?:\?[^\s"\'<>]*)?', resp.text, re.IGNORECASE)
            if any_video_match:
                self._log(f"Encontrado URL de vídeo no HTML: {any_video_match.group(0)[:60]}...")
                return any_video_match.group(0)

            # 13. Tenta pegar URLs de CDN conhecidos (doce-de-leite-vegano, etc)
            cdn_match = re.search(r'https?://[^\s"\'<>]+/sbt/f-cdn/[^\s"\'<>]+\.m3u8(?:\?[^\s"\'<>]*)?', resp.text, re.IGNORECASE)
            if cdn_match:
                self._log(f"Encontrado CDN m3u8: {cdn_match.group(0)[:60]}...")
                return cdn_match.group(0)

            # 14. Tenta pegar URLs do discord CDN (usado por antivirus3)
            discord_match = re.search(r'https?://media\.discordapp\.net/[^\s"\'<>]+\.mp4(?:\?[^\s"\'<>]*)?', resp.text, re.IGNORECASE)
            if discord_match:
                self._log(f"Encontrado Discord CDN MP4: {discord_match.group(0)[:60]}...")
                return discord_match.group(0)

            return None
        except Exception as e:
            self._log(f"Erro ao extrair do embed: {e}", 'warning')
            return None

    def _log(self, mensagem: str, nivel: str = 'info'):
        """Log simples para console."""
        cor = Colors.BRANCO
        if nivel == 'error':
            cor = Colors.VERMELHO
        elif nivel == 'warning':
            cor = Colors.AMARELO
        elif nivel == 'success':
            cor = Colors.VERDE
        print(f"{cor}[{nivel.upper()}] {mensagem}{Colors.RESET}")
