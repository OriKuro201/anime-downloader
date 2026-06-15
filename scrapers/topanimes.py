"""
Scraper para o site topanimes.net
"""
import re
from typing import List, Dict, Optional, Tuple
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from scrapers.base import BaseScraper


class TopAnimesScraper(BaseScraper):
    """Scraper para topanimes.net"""

    def __init__(self):
        super().__init__()
        self.headers['Referer'] = 'https://topanimes.net/'

    def coletar_episodios(self, url: str) -> Tuple[str, List[Dict]]:
        """Coleta episódios do topanimes.net."""
        self._log(f"Iniciando coleta de: {url}")

        # Verifica se é página de episódio ou página do anime
        if '/episodio/' in url:
            self._log("Detectada URL de episódio único - usando modo navegação")
            return self._coletar_da_pagina_episodio(url)
        elif '/animes/' in url:
            self._log("Detectada URL de página do anime - usando modo lista rápido")
            return self._coletar_da_pagina_anime(url)
        else:
            self._log("URL não reconhecida, tentando modo navegação...")
            return self._coletar_da_pagina_episodio(url)

    def _coletar_da_pagina_episodio(self, url: str) -> Tuple[str, List[Dict]]:
        """Navega de episódio em episódio coletando todos. MODO LENTO - use apenas como fallback."""
        import time
        start_time = time.time()
        
        self._log("⚠️ MODO LENTO: Coletando episódios um por um...", 'warning')
        
        episodios_reverso = []
        url_atual = url
        tentativas = 0
        max_tentativas = 100  # Reduzido de 1000 para 100
        urls_visitados = set()
        nome_anime = "Anime"
        
        # Timeout menor para modo lento (10s)
        timeout_req = 10

        while url_atual and tentativas < max_tentativas:
            if url_atual in urls_visitados:
                break
            urls_visitados.add(url_atual)
            tentativas += 1

            # Log de progresso a cada 5 episódios
            if tentativas % 5 == 0:
                elapsed = time.time() - start_time
                self._log(f"Progresso: {len(episodios_reverso)} eps coletados em {elapsed:.0f}s...")

            soup = self.get_soup(url_atual, timeout=timeout_req)
            if not soup:
                self._log(f"Falha ao carregar página {tentativas}, parando coleta", 'warning')
                break

            # Tenta extrair nome do anime
            if nome_anime == "Anime":
                nome_anime = self._extrair_nome_anime(soup)

            # Extrai número do episódio
            num_ep = None

            # Tenta da URL primeiro
            match_url = re.search(r'episodio[-/](\d+)', url_atual, re.IGNORECASE)
            if match_url:
                num_ep = int(match_url.group(1))

            # Se não conseguiu, tenta do HTML
            if not num_ep:
                h1 = soup.select_one('h1')
                if h1:
                    texto = h1.get_text(strip=True)
                    num_ep = self.extrair_numero_episodio(texto)

            # Tenta do meta title
            if not num_ep:
                meta = soup.select_one('meta[property="og:title"]')
                if meta:
                    texto = meta.get('content', '')
                    num_ep = self.extrair_numero_episodio(texto)

            if not num_ep:
                num_ep = tentativas

            ep_num_str = str(num_ep).zfill(2)
            if not any(ep['numero'] == ep_num_str for ep in episodios_reverso):
                episodios_reverso.append({
                    'numero': ep_num_str,
                    'url': url_atual
                })
                # Só loga os primeiros e últimos para não poluir
                if len(episodios_reverso) <= 3 or len(episodios_reverso) % 10 == 0:
                    self._log(f"Encontrado Ep {num_ep}...", 'info')

            # Procura link para episódio anterior
            link_anterior = None
            pag_episodes = soup.select_one('.pag_episodes')
            if pag_episodes:
                for a in pag_episodes.find_all('a', href=True):
                    texto = a.get_text(strip=True).lower()
                    if 'anterior' in texto or 'previous' in texto or 'anterior' in a.get('class', []):
                        link_anterior = a
                        break

            # Se não encontrou, tenta pelo padrão da URL
            if not link_anterior and num_ep > 1:
                url_anterior = re.sub(r'episodio[-/](\d+)', f'episodio-{num_ep - 1}', url_atual, flags=re.IGNORECASE)
                if url_anterior != url_atual:
                    link_anterior = type('obj', (object,), {'get': lambda x, y: url_anterior})()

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
        elapsed = time.time() - start_time
        self._log(f"Total: {len(episodios)} episódios encontrados em {elapsed:.1f}s (modo lento)", 'success')
        return nome_anime, episodios

    def _coletar_da_pagina_anime(self, url: str) -> Tuple[str, List[Dict]]:
        """Coleta episódios da página principal do anime."""
        import time
        start_time = time.time()
        
        soup = self.get_soup(url, timeout=10)
        if not soup:
            return "Anime", []

        nome_anime = self._extrair_nome_anime(soup)
        episodios = []
        
        # Tenta múltiplos seletores comuns para lista de episódios
        seletores_lista = [
            'ul.episodios',
            '#episodios ul',
            '.episodios ul',
            'ul[class*="episodio"]',
            '.list-episodes',
            '#lista-episodios',
            '.episodes-list',
        ]
        
        lista_episodios = None
        for seletor in seletores_lista:
            lista_episodios = soup.select_one(seletor)
            if lista_episodios:
                self._log(f"Lista encontrada com seletor: {seletor}")
                break
        
        # Se não encontrou lista, tenta buscar links diretos
        if not lista_episodios:
            self._log("Buscando links diretos de episódios...")
            links_eps = soup.find_all('a', href=re.compile(r'episodio[-/]\d+', re.I))
            
            for link in links_eps:
                href = link.get('href', '')
                if not href:
                    continue
                    
                # Extrai número do href
                match = re.search(r'episodio[-/](\d+)', href, re.I)
                if match:
                    ep_num = int(match.group(1))
                    href_completo = urljoin(url, href)
                    
                    # Evita duplicados
                    if not any(ep['numero'] == str(ep_num).zfill(2) for ep in episodios):
                        episodios.append({
                            'numero': str(ep_num).zfill(2),
                            'url': href_completo
                        })
        else:
            # Processa a lista encontrada
            itens = lista_episodios.find_all('li', class_=True) or lista_episodios.find_all('li')
            self._log(f"Processando {len(itens)} itens da lista...")
            
            for li in itens:
                # Extrai número do episódio
                ep_num = None
                
                # Tenta do data-episode (geralmente contém o número real do episódio)
                data_ep = li.get('data-episode')
                if data_ep and data_ep.isdigit():
                    ep_num = int(data_ep)
                
                # Tenta da classe mark-X
                if not ep_num:
                    classes = li.get('class', [])
                    for classe in classes:
                        match = re.search(r'mark-(\d+)', classe)
                        if match:
                            ep_num = int(match.group(1))
                            break
                
                # Tenta do data-id (cuidado: pode ser ID interno do banco, não número do ep)
                # Só usa se for um número razoável (<= 1000)
                if not ep_num:
                    data_id = li.get('data-id')
                    if data_id and data_id.isdigit():
                        val = int(data_id)
                        if val <= 1000:
                            ep_num = val
                
                # Tenta extrair do texto do link (ex: "Episódio 9")
                if not ep_num:
                    texto_li = li.get_text(strip=True)
                    ep_num = self.extrair_numero_episodio(texto_li)

                # Extrai o link do episódio
                link = li.select_one('a[href*="episodio"]') or li.select_one('.episodiotitle a') or li.find('a')
                if link:
                    href = link.get('href', '')
                    if href:
                        href_completo = urljoin(url, href)
                        
                        # Tenta extrair número do link se não achou antes
                        if not ep_num:
                            match = re.search(r'episodio[-/](\d+)', href, re.IGNORECASE)
                            if match:
                                ep_num = int(match.group(1))

                        if not ep_num:
                            ep_num = len(episodios) + 1

                        # Evita duplicados
                        ep_num_str = str(ep_num).zfill(2)
                        if not any(ep['numero'] == ep_num_str for ep in episodios):
                            episodios.append({
                                'numero': ep_num_str,
                                'url': href_completo
                            })

        # Ordena por número
        episodios.sort(key=lambda x: int(x['numero']))
        elapsed = time.time() - start_time
        self._log(f"Total: {len(episodios)} episódios encontrados em {elapsed:.1f}s", 'success')
        return nome_anime, episodios

    def _extrair_nome_anime(self, soup: BeautifulSoup) -> str:
        """Extrai o nome do anime da página."""
        # Tenta da meta tag
        meta_title = soup.select_one('meta[property="og:title"]')
        if meta_title:
            nome = meta_title.get('content', '')
            nome = self.limpar_nome_anime(nome)
            if nome and len(nome) > 2:
                return nome

        # Tenta do h1
        h1 = soup.select_one('h1')
        if h1:
            nome = h1.get_text(strip=True)
            nome = self.limpar_nome_anime(nome)
            if nome and len(nome) > 2:
                return nome

        return "Anime"

    def extrair_m3u8(self, ep: Dict, ignorar_url: str = None) -> Optional[Dict]:
        """Extrai link .m3u8 da página do episódio.
        
        Args:
            ep: Dicionário com dados do episódio (url, numero, etc)
            ignorar_url: URL específica para ignorar (útil quando uma URL expirou)
        """
        import time
        start_time = time.time()
        ep_num = ep.get('numero', '?')
        
        try:
            # Timeout menor para extração de m3u8 (8s) - mais rápido pois são muitas páginas
            soup = self.get_soup(ep['url'], timeout=8, retries=1)
            if not soup:
                return None

            # Lista de players na ordem de preferência (atualizado para HTML 2026)
            # Player 3 (csst/incvideo1) e Player 2 (antivirus3/Discord) são
            # os mais confiáveis para download (MP4 direto). OdaCDN (player 1)
            # usa esteganografia PNG e nem sempre é baixável. Abyssplayer (player 4)
            # é fallback.
            players = [
                '#source-player-3',  # CSST/Ruplay - incvideo1 MP4 direto (mais confiável)
                '#source-player-2',  # Zuplay/antivirus3 - Discord MP4 direto
                '#source-player-4',  # Aniplay/Abyssplayer - fallback
                '#source-player-1',  # OdaCDN - m3u8 (fallback)
            ]

            # Tenta cada player (com múltiplas variações de seletor)
            for player_id in players:
                # Variações de seletor para maior compatibilidade
                seletores_player = [
                    f'{player_id}.source-box.on',
                    f'{player_id}.source-box',
                    f'{player_id} .source-box.on',
                    f'{player_id} .source-box',
                    f'{player_id}',
                ]
                player = None
                for sel in seletores_player:
                    player = soup.select_one(sel)
                    if player:
                        break

                if player:
                    # Variações de seletor para iframe
                    iframe = (
                        player.select_one('iframe.metaframe')
                        or player.select_one('iframe')
                        or soup.select_one(f'{player_id} iframe')
                        or soup.select_one(f'{player_id} iframe.metaframe')
                    )
                    if iframe:
                        src = iframe.get("src", "")
                        m3u8_url = self.tentar_extrair_m3u8_do_iframe(src)
                        if m3u8_url:
                            # Se temos uma URL para ignorar, verifica se é diferente
                            if ignorar_url and m3u8_url == ignorar_url:
                                self._log(f"EP {ep_num} - Player {player_id}: URL igual à que deu erro, tentando próximo...", 'warning')
                                continue
                            elapsed = time.time() - start_time
                            self._log(f"EP {ep_num} - m3u8 extraído em {elapsed:.1f}s", 'success')
                            return {**ep, "m3u8": m3u8_url}

            # Se não achou nos players específicos ou todos deram URL igual,
            # tenta qualquer iframe na página que contenha um player conhecido
            all_iframes = soup.find_all('iframe')
            self._log(f"EP {ep_num} - Buscando em {len(all_iframes)} iframe(s) genérico(s)...")
            for iframe in all_iframes:
                src = iframe.get("src", "")
                if src and ('player' in src.lower() or 'embed' in src.lower() or 'video' in src.lower() or 'cdn' in src.lower()):
                    m3u8_url = self.tentar_extrair_m3u8_do_iframe(src)
                    if m3u8_url:
                        if ignorar_url and m3u8_url == ignorar_url:
                            continue
                        elapsed = time.time() - start_time
                        self._log(f"EP {ep_num} - m3u8 extraído (iframe genérico) em {elapsed:.1f}s", 'success')
                        return {**ep, "m3u8": m3u8_url}

            # Fallback: busca qualquer source-box na página
            all_players = soup.select('.source-box.on, .source-box, .player-box, .video-box, [class*="player"]')
            self._log(f"EP {ep_num} - Buscando em {len(all_players)} player(s) alternativo(s)...")
            for player in all_players:
                iframe = player.select_one('iframe.metaframe') or player.select_one('iframe')
                if iframe:
                    src = iframe.get("src", "")
                    m3u8_url = self.tentar_extrair_m3u8_do_iframe(src)
                    if m3u8_url:
                        if ignorar_url and m3u8_url == ignorar_url:
                            continue
                        elapsed = time.time() - start_time
                        self._log(f"EP {ep_num} - m3u8 extraído (player alternativo) em {elapsed:.1f}s", 'success')
                        return {**ep, "m3u8": m3u8_url}

            elapsed = time.time() - start_time
            self._log(f"EP {ep_num} - Nenhum m3u8 encontrado em {elapsed:.1f}s", 'warning')
            return None

        except Exception as e:
            elapsed = time.time() - start_time
            self._log(f"EP {ep_num} - Erro ao extrair m3u8 após {elapsed:.1f}s: {e}", 'error')
            return None
