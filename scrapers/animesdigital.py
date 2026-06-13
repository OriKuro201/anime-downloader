"""
Scraper para o site animesdigital.org
"""
import re
from typing import List, Dict, Optional, Tuple
from urllib.parse import urljoin, unquote
from bs4 import BeautifulSoup
from scrapers.base import BaseScraper


class AnimesDigitalScraper(BaseScraper):
    """Scraper para animesdigital.org"""

    def __init__(self):
        super().__init__()
        self.headers['Referer'] = 'https://animesdigital.org/'

    def coletar_episodios(self, url: str) -> Tuple[str, List[Dict]]:
        """Navega do último episódio até o primeiro."""
        self._log(f"Iniciando coleta de: {url}")

        episodios_reverso = []
        url_atual = url
        tentativas = 0
        max_tentativas = 1000
        nome_anime = "Anime"

        while url_atual and tentativas < max_tentativas:
            tentativas += 1

            soup = self.get_soup(url_atual)
            if not soup:
                break

            # Tenta extrair nome do anime
            if nome_anime == "Anime":
                nome_anime = self._extrair_nome_anime(soup)

            num_ep = self._extrair_numero_episodio(soup, tentativas)

            episodios_reverso.append({
                'numero': str(num_ep).zfill(2),
                'url': url_atual
            })

            self._log(f"Encontrado Ep {num_ep}...")

            # Procura link anterior
            link_anterior = soup.select_one('a.anteriorLink')
            if not link_anterior:
                eps_div = soup.select_one('.epsL, .linksEP, .epR')
                if eps_div:
                    for a in eps_div.find_all('a', href=True):
                        if 'anterior' in a.get_text(strip=True).lower():
                            link_anterior = a
                            break

            if link_anterior:
                href = link_anterior.get('href', '')
                if href:
                    url_proxima = urljoin(url_atual, href)
                    if url_proxima != url_atual:
                        url_atual = url_proxima
                    else:
                        break
                else:
                    break
            else:
                break

        episodios = list(reversed(episodios_reverso))
        self._log(f"Total: {len(episodios)} episódios encontrados", 'success')
        return nome_anime, episodios

    def _extrair_nome_anime(self, soup: BeautifulSoup) -> str:
        """Extrai o nome do anime da página."""
        seletores = ['h1.title_anime', 'h1.ep-title', 'h1.title', 'h2.title', 'title']

        for seletor in seletores:
            tag = soup.select_one(seletor)
            if tag:
                nome = tag.get_text(strip=True)
                nome = self.limpar_nome_anime(nome)
                if nome and len(nome) > 2:
                    return nome

        return "Anime"

    def _extrair_numero_episodio(self, soup: BeautifulSoup, fallback: int) -> int:
        """Extrai número do episódio da página."""
        seletores = ['h1.title', 'h1.ep-title', 'h1', 'h2', '.title_anime', 'title']

        for seletor in seletores:
            elemento = soup.select_one(seletor)
            if elemento:
                texto = elemento.get_text(strip=True)
                num = self.extrair_numero_episodio(texto)
                if num:
                    return num

        return fallback

    def extrair_m3u8(self, ep: Dict, ignorar_url: str = None) -> Optional[Dict]:
        """Extrai link .m3u8 da página do episódio.
        Tenta primeiro o Player FHD, depois o Player 2 como fallback."""
        try:
            soup = self.get_soup(ep['url'])
            if not soup:
                return None

            m3u8_fhd = None
            m3u8_player2 = None
            iframe_player2_src = None

            # === PLAYER FHD (Principal) ===
            iframe_fhd = (
                soup.select_one("#player1 iframe")
                or soup.select_one("iframe[src*='videohls']")
                or soup.select_one("iframe[src*='m3u8']")
            )

            if iframe_fhd:
                src = iframe_fhd.get("src", "")
                src_decoded = unquote(src)

                # Tenta extrair m3u8 do parâmetro 'd'
                match = re.search(r"[?&]d=(https?://[^&]+\.m3u8[^&]*)", src_decoded)
                if not match:
                    match = re.search(r"[?&]d=(https?://[^&]+\.m3u8[^&]*)", src)
                if not match:
                    match = re.search(r"(https?://[^\s\"']+\.m3u8[^\s\"']*)", src_decoded, re.IGNORECASE)
                if not match:
                    match = re.search(r"(https?://[^\s\"']+\.m3u8[^\s\"']*)", src, re.IGNORECASE)

                if match:
                    m3u8_fhd = unquote(match.group(1))
                    # Se precisar ignorar esta URL (ex: deu 404 antes)
                    if ignorar_url and m3u8_fhd == ignorar_url:
                        self._log(f"URL FHD está na lista de ignorados, tentando alternativas...")
                        m3u8_fhd = None

            # === PLAYER 2 (Fallback) ===
            iframe_player2 = soup.select_one("#player2 iframe")
            if iframe_player2:
                src = iframe_player2.get("src", "")
                src_decoded = unquote(src)
                iframe_player2_src = src_decoded

                # Tenta extrair m3u8 direto
                match = re.search(r"[?&]d=(https?://[^&]+\.(?:m3u8|mp4)[^&]*)", src_decoded)
                if not match:
                    match = re.search(r"[?&]d=(https?://[^&]+\.(?:m3u8|mp4)[^&]*)", src)
                if not match:
                    match = re.search(r"(https?://[^\s\"']+\.(?:m3u8|mp4)[^\s\"']*)", src_decoded, re.IGNORECASE)
                if not match:
                    match = re.search(r"(https?://[^\s\"']+\.(?:m3u8|mp4)[^\s\"']*)", src, re.IGNORECASE)

                if match:
                    m3u8_player2 = unquote(match.group(1))
                    # Se precisar ignorar esta URL
                    if ignorar_url and m3u8_player2 == ignorar_url:
                        self._log(f"URL Player2 está na lista de ignorados")
                        m3u8_player2 = None
                else:
                    # Se não achou m3u8 direto, pode ser um proxy
                    if 'animesdigital.org' in src_decoded or src_decoded.endswith('.mp4'):
                        # Não ignora se for uma URL diferente (pode ser um novo player)
                        if not ignorar_url or src_decoded != ignorar_url:
                            m3u8_player2 = src_decoded

            # Se não achou nos players específicos, tenta qualquer iframe
            if not m3u8_fhd and not m3u8_player2:
                iframe_geral = soup.select_one("iframe")
                if iframe_geral:
                    src = iframe_geral.get("src", "")
                    src_decoded = unquote(src)

                    match = re.search(r"(https?://[^\s\"']+\.m3u8[^\s\"']*)", src_decoded, re.IGNORECASE)
                    if match:
                        m3u8_fhd = unquote(match.group(1))

            # Monta resultado
            resultado = {**ep}
            if m3u8_fhd:
                resultado["m3u8"] = m3u8_fhd
                resultado["m3u8_fhd"] = m3u8_fhd
            if m3u8_player2:
                if "m3u8" not in resultado:
                    resultado["m3u8"] = m3u8_player2
                resultado["m3u8_player2"] = m3u8_player2
                resultado["iframe_player2"] = iframe_player2_src

            if "m3u8" in resultado:
                return resultado

            return None

        except Exception as e:
            self._log(f"Erro ao extrair m3u8: {e}", 'error')
            return None

    def resolver_link_player2(self, iframe_src: str) -> str:
        """Resolve o link real do vídeo a partir do iframe do Player 2.
        O Player 2 usa um proxy do animesdigital que faz redirecionamento 302."""
        try:
            session = requests.Session()

            headers_player2 = {
                "User-Agent": self.headers['User-Agent'],
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                "Referer": "https://animesdigital.org/",
                "Origin": "https://animesdigital.org"
            }

            resp = session.get(iframe_src, headers=headers_player2,
                              timeout=30, allow_redirects=True, stream=True)

            url_final = resp.url

            # Se a URL final é um vídeo direto
            if 'googlevideo.com' in url_final or '.mp4' in url_final or '.m3u8' in url_final:
                return url_final

            # Tenta extrair da página HTML
            content = resp.text

            # Procura por <video src="...">
            match = re.search(r'<video[^>]+src=["\']([^"\']+)', content, re.IGNORECASE)
            if match:
                video_url = match.group(1)
                if video_url.startswith('http'):
                    return video_url

            # Procura por location.href redirecionamento
            match = re.search(r'location\.href\s*=\s*["\']([^"\']+)', content)
            if match:
                redir_url = match.group(1)
                if redir_url.startswith('http'):
                    return redir_url

            # Procura por meta refresh
            match = re.search(r'<meta[^>]*http-equiv=["\']refresh["\'][^>]*url=([^"\'>\s]+)', content, re.IGNORECASE)
            if match:
                redir_url = match.group(1)
                if redir_url.startswith('http'):
                    return redir_url

            return url_final

        except Exception as e:
            return iframe_src
