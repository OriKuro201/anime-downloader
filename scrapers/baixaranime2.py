"""
Scraper para o site baixaranime2.net
Implementação com suporte a múltiplos players e tratamento de proteções.
"""
import re
import json
from typing import List, Dict, Optional, Tuple
from urllib.parse import urljoin, unquote, urlparse
from bs4 import BeautifulSoup
from scrapers.base import BaseScraper


class BaixarAnime2Scraper(BaseScraper):
    """Scraper para baixaranime2.net"""

    def __init__(self):
        super().__init__()
        self.headers['Referer'] = 'https://baixaranime2.net/'
        self.base_url = 'https://baixaranime2.net'

    def coletar_episodios(self, url: str) -> Tuple[str, List[Dict]]:
        """Coleta episódios do baixaranime2.net."""
        self._log(f"Iniciando coleta de: {url}")

        # Verifica se é página de episódio ou página do anime
        if '/episodio/' in url or '/ep/' in url:
            return self._coletar_da_pagina_episodio(url)
        else:
            return self._coletar_da_pagina_anime(url)

    def _coletar_da_pagina_anime(self, url: str) -> Tuple[str, List[Dict]]:
        """Coleta episódios da página principal do anime."""
        soup = self.get_soup(url)
        if not soup:
            self._log("Não foi possível acessar a página do anime", 'error')
            return "Anime", []

        nome_anime = self._extrair_nome_anime(soup)
        self._log(f"Anime identificado: {nome_anime}")

        episodios = []

        # Estratégia 1: Lista de episódios em elementos com classe específica
        # Padrões comuns: .episodios, .lista-episodios, .ep-list
        listas = soup.select('.episodios, .lista-episodios, .ep-list, .list-episodes, [class*="episodio"]')

        for lista in listas:
            items = lista.find_all(['li', 'a', 'div'], class_=True)
            for item in items:
                ep_data = self._extrair_dados_episodio(item, url)
                if ep_data and ep_data not in episodios:
                    episodios.append(ep_data)

        # Estratégia 2: Links diretos para episódios
        if not episodios:
            links = soup.find_all('a', href=re.compile(r'/episodio/|/ep/|/epis?-\d+', re.IGNORECASE))
            for link in links:
                href = link.get('href', '')
                if href:
                    ep_url = urljoin(url, href)
                    # Extrai número do texto ou da URL
                    texto = link.get_text(strip=True)
                    num_ep = self.extrair_numero_episodio(texto)
                    if not num_ep:
                        match = re.search(r'/(?:episodio|ep|epis?)-?(\d+)', href, re.IGNORECASE)
                        if match:
                            num_ep = int(match.group(1))

                    if num_ep:
                        ep_data = {
                            'numero': str(num_ep).zfill(2),
                            'url': ep_url,
                            'titulo': texto
                        }
                        if ep_data not in episodios:
                            episodios.append(ep_data)

        # Estratégia 3: Scripts com dados JSON
        if not episodios:
            scripts = soup.find_all('script')
            for script in scripts:
                if script.string:
                    # Procura por JSON com episódios
                    json_match = re.search(r'var\s+episodios\s*=\s*(\[.*?\]);', script.string, re.DOTALL)
                    if not json_match:
                        json_match = re.search(r'"episodios":\s*(\[.*?\])', script.string, re.DOTALL)
                    if json_match:
                        try:
                            eps_data = json.loads(json_match.group(1))
                            for ep in eps_data:
                                if isinstance(ep, dict):
                                    num = ep.get('numero', ep.get('ep', ep.get('id')))
                                    ep_url = ep.get('url', ep.get('link', ''))
                                    if num and ep_url:
                                        episodios.append({
                                            'numero': str(int(num)).zfill(2),
                                            'url': urljoin(url, ep_url),
                                            'titulo': ep.get('titulo', '')
                                        })
                        except json.JSONDecodeError:
                            pass

        # Remove duplicatas e ordena
        episodios_unicos = []
        numeros_vistos = set()
        for ep in episodios:
            if ep['numero'] not in numeros_vistos:
                numeros_vistos.add(ep['numero'])
                episodios_unicos.append(ep)

        episodios_unicos.sort(key=lambda x: int(x['numero']))

        self._log(f"Total: {len(episodios_unicos)} episódios encontrados", 'success')
        return nome_anime, episodios_unicos

    def _coletar_da_pagina_episodio(self, url: str) -> Tuple[str, List[Dict]]:
        """Navega de episódio em episódio coletando todos."""
        episodios_reverso = []
        url_atual = url
        tentativas = 0
        max_tentativas = 1000
        urls_visitados = set()
        nome_anime = "Anime"

        while url_atual and tentativas < max_tentativas:
            if url_atual in urls_visitados:
                break
            urls_visitados.add(url_atual)
            tentativas += 1

            soup = self.get_soup(url_atual)
            if not soup:
                break

            if nome_anime == "Anime":
                nome_anime = self._extrair_nome_anime(soup)

            # Extrai número do episódio
            num_ep = self._extrair_numero_episodio_pagina(soup, url_atual, tentativas)
            ep_num_str = str(num_ep).zfill(2)

            if not any(ep['numero'] == ep_num_str for ep in episodios_reverso):
                episodios_reverso.append({
                    'numero': ep_num_str,
                    'url': url_atual
                })

            self._log(f"Encontrado Ep {num_ep}...")

            # Procura link anterior
            url_anterior = self._encontrar_link_anterior(soup, url_atual, num_ep)

            if url_anterior and url_anterior != url_atual:
                url_atual = url_anterior
            else:
                break

        episodios = list(reversed(episodios_reverso))
        self._log(f"Total: {len(episodios)} episódios encontrados", 'success')
        return nome_anime, episodios

    def _extrair_nome_anime(self, soup: BeautifulSoup) -> str:
        """Extrai o nome do anime da página."""
        # Tenta vários seletores comuns
        seletores = [
            'h1.entry-title',
            'h1.title',
            'h1',
            'h2',
            '.anime-title',
            '.titulo-anime',
            'meta[property="og:title"]'
        ]

        for seletor in seletores:
            elemento = soup.select_one(seletor)
            if elemento:
                if seletor.startswith('meta'):
                    nome = elemento.get('content', '')
                else:
                    nome = elemento.get_text(strip=True)

                nome = self.limpar_nome_anime(nome)
                if nome and len(nome) > 2:
                    return nome

        # Tenta extrair do título da página
        title = soup.select_one('title')
        if title:
            nome = title.get_text(strip=True)
            nome = self.limpar_nome_anime(nome)
            if nome and len(nome) > 2:
                return nome

        return "Anime"

    def _extrair_numero_episodio_pagina(self, soup: BeautifulSoup, url: str, fallback: int) -> int:
        """Extrai número do episódio da página de episódio."""
        # Tenta da URL primeiro
        match = re.search(r'/(?:episodio|ep|e)-?(\d+)', url, re.IGNORECASE)
        if match:
            return int(match.group(1))

        # Tenta do HTML
        seletores = ['h1', 'h2', '.ep-title', '.titulo-episodio']
        for seletor in seletores:
            elemento = soup.select_one(seletor)
            if elemento:
                texto = elemento.get_text(strip=True)
                num = self.extrair_numero_episodio(texto)
                if num:
                    return num

        # Tenta de meta tags
        meta = soup.select_one('meta[property="og:title"]')
        if meta:
            texto = meta.get('content', '')
            num = self.extrair_numero_episodio(texto)
            if num:
                return num

        return fallback

    def _encontrar_link_anterior(self, soup: BeautifulSoup, url_atual: str, num_atual: int) -> Optional[str]:
        """Encontra o link para o episódio anterior."""
        # Procura links de navegação
        nav_selectors = ['.nav-previous a', '.prev-ep a', '.ep-anterior a', 'a[rel="prev"]']

        for selector in nav_selectors:
            link = soup.select_one(selector)
            if link and link.get('href'):
                return urljoin(url_atual, link['href'])

        # Tenta inferir pela URL
        if num_atual > 1:
            # Padrões comuns: episodio-5, ep-5, e5
            padroes = [
                (r'(episodio-|ep-?|e)(\d+)', num_atual - 1),
                (r'/ep(\d+)', num_atual - 1),
            ]

            for padrao, novo_num in padroes:
                match = re.search(padrao, url_atual, re.IGNORECASE)
                if match:
                    prefixo = match.group(1)
                    novo_url = re.sub(
                        re.escape(match.group(0)),
                        f"{prefixo}{novo_num}",
                        url_atual,
                        count=1
                    )
                    return novo_url

        return None

    def _extrair_dados_episodio(self, item, base_url: str) -> Optional[Dict]:
        """Extrai dados de um item de episódio."""
        # Tenta encontrar link
        link = item if item.name == 'a' else item.find('a')
        if not link:
            return None

        href = link.get('href', '')
        if not href:
            return None

        ep_url = urljoin(base_url, href)
        texto = link.get_text(strip=True) or item.get_text(strip=True)

        # Extrai número
        num_ep = self.extrair_numero_episodio(texto)
        if not num_ep:
            match = re.search(r'/(?:episodio|ep|epis?)-?(\d+)', href, re.IGNORECASE)
            if match:
                num_ep = int(match.group(1))

        if not num_ep:
            return None

        return {
            'numero': str(num_ep).zfill(2),
            'url': ep_url,
            'titulo': texto
        }

    def extrair_m3u8(self, ep: Dict, ignorar_url: str = None) -> Optional[Dict]:
        """Extrai link .m3u8 da página do episódio."""
        try:
            soup = self.get_soup(ep['url'])
            if not soup:
                self._log(f"Não foi possível acessar: {ep['url']}", 'warning')
                return None

            self._log(f"Analisando players do episódio {ep['numero']}...")

            # Estratégia 1: iframes com players de vídeo
            iframes = soup.find_all('iframe')
            for iframe in iframes:
                src = iframe.get('src', '')
                if not src:
                    continue

                # Tenta extrair m3u8 direto do src
                m3u8 = self.tentar_extrair_m3u8_do_iframe(src)
                if m3u8 and m3u8 != ignorar_url:
                    self._log(f"Encontrado m3u8 em iframe: {m3u8[:60]}...", 'success')
                    return {**ep, "m3u8": m3u8}
                elif m3u8 == ignorar_url:
                    self._log(f"URL ignorada (deu erro anteriormente): {m3u8[:60]}...")

                # Se é um player embed, tenta acessar
                if 'player' in src.lower() or 'embed' in src.lower():
                    m3u8 = self._extrair_do_player_embed(src)
                    if m3u8 and m3u8 != ignorar_url:
                        return {**ep, "m3u8": m3u8}

            # Estratégia 2: Scripts com dados de vídeo
            scripts = soup.find_all('script')
            for script in scripts:
                if not script.string:
                    continue

                # Procura por URLs m3u8 no script
                m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                if m3u8_match:
                    m3u8 = m3u8_match.group(1)
                    if m3u8 != ignorar_url:
                        self._log(f"Encontrado m3u8 em script", 'success')
                        return {**ep, "m3u8": m3u8}

                # Procura por JSON com dados de vídeo
                json_matches = [
                    r'var\s+video\s*=\s*(\{.*?\});',
                    r'var\s+source\s*=\s*(\{.*?\});',
                    r'"sources":\s*(\[.*?\])',
                    r'"file":\s*"([^"]+)"',
                ]

                for pattern in json_matches:
                    match = re.search(pattern, script.string, re.DOTALL)
                    if match:
                        try:
                            if pattern.endswith('"'):  # É uma URL direta
                                url = match.group(1)
                                if ('.m3u8' in url or '.mp4' in url) and url != ignorar_url:
                                    return {**ep, "m3u8": url}
                            else:  # É JSON
                                data = json.loads(match.group(1))
                                if isinstance(data, list):
                                    for source in data:
                                        if isinstance(source, dict):
                                            file_url = source.get('file', source.get('src', ''))
                                            if '.m3u8' in file_url and file_url != ignorar_url:
                                                return {**ep, "m3u8": file_url}
                                        elif isinstance(source, str) and '.m3u8' in source and source != ignorar_url:
                                            return {**ep, "m3u8": source}
                                elif isinstance(data, dict):
                                    file_url = data.get('file', data.get('src', ''))
                                    if '.m3u8' in file_url and file_url != ignorar_url:
                                        return {**ep, "m3u8": file_url}
                        except (json.JSONDecodeError, AttributeError):
                            pass

            # Estratégia 3: Links diretos de download
            download_links = soup.find_all('a', href=re.compile(r'\.m3u8|\.mp4', re.IGNORECASE))
            for link in download_links:
                href = link.get('href', '')
                if href and ('.m3u8' in href or '.mp4' in href):
                    full_url = urljoin(ep['url'], href)
                    if full_url != ignorar_url:
                        return {**ep, "m3u8": full_url}

            # Estratégia 4: Botões de player/abas
            player_buttons = soup.select('[data-player], .tab-player, .player-option')
            for button in player_buttons:
                data_id = button.get('data-id', '') or button.get('data-player', '')
                if data_id:
                    # Tenta buscar no POST ou AJAX
                    post_url = button.get('data-post', '')
                    if post_url:
                        m3u8 = self._extrair_via_ajax(post_url, data_id, ep['url'])
                        if m3u8 and m3u8 != ignorar_url:
                            return {**ep, "m3u8": m3u8}

            self._log(f"Não foi possível extrair m3u8 para episódio {ep['numero']}", 'warning')
            return None

        except Exception as e:
            self._log(f"Erro ao extrair m3u8: {e}", 'error')
            return None

    def _extrair_do_player_embed(self, iframe_src: str) -> Optional[str]:
        """Acessa um player embed e tenta extrair o m3u8."""
        try:
            soup = self.get_soup(iframe_src)
            if not soup:
                return None

            # Procura no HTML do iframe
            m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', soup.text)
            if m3u8_match:
                return m3u8_match.group(1)

            # Procura em scripts
            scripts = soup.find_all('script')
            for script in scripts:
                if script.string:
                    m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', script.string)
                    if m3u8_match:
                        return m3u8_match.group(1)

                    # Procura por sources JSON
                    sources_match = re.search(r'sources\s*:\s*(\[[^\]]+\])', script.string)
                    if sources_match:
                        try:
                            sources = json.loads(sources_match.group(1))
                            for source in sources:
                                if isinstance(source, dict) and 'file' in source:
                                    if '.m3u8' in source['file']:
                                        return source['file']
                                elif isinstance(source, str) and '.m3u8' in source:
                                    return source
                        except json.JSONDecodeError:
                            pass

            return None
        except Exception as e:
            self._log(f"Erro ao extrair do player embed: {e}", 'warning')
            return None

    def _extrair_via_ajax(self, post_url: str, data_id: str, referer: str) -> Optional[str]:
        """Tenta extrair m3u8 via requisição AJAX."""
        try:
            headers = self.headers.copy()
            headers['Referer'] = referer
            headers['X-Requested-With'] = 'XMLHttpRequest'

            data = {'id': data_id}

            resp = self.session.post(post_url, data=data, headers=headers, timeout=30)
            if resp.status_code == 200:
                try:
                    result = resp.json()
                    if 'url' in result and '.m3u8' in result['url']:
                        return result['url']
                except ValueError:
                    # Resposta não é JSON, procura m3u8 no texto
                    m3u8_match = re.search(r'(https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*)', resp.text)
                    if m3u8_match:
                        return m3u8_match.group(1)

            return None
        except Exception as e:
            self._log(f"Erro na requisição AJAX: {e}", 'warning')
            return None
