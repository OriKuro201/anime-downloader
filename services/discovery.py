"""
Serviço de descoberta de novos lançamentos no TopAnimes.net.

Faz scrape da seção "Novos Lançamentos" e identifica animes/episódios/filmes novos.
"""
import re
import requests
from typing import List, Dict, Optional, Any
from bs4 import BeautifulSoup
from datetime import datetime
from config.settings import DEFAULT_HEADERS


class TopAnimesDiscovery:
    """Descobre novos lançamentos no topanimes.net."""

    URL_BASE = "https://topanimes.net/"

    def __init__(self, db=None):
        self.db = db
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        self.session.headers.update({"Referer": self.URL_BASE})

    def _get_soup(self, url: str, timeout: int = 15) -> Optional[BeautifulSoup]:
        try:
            resp = self.session.get(url, timeout=timeout)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "html.parser")
        except Exception as e:
            print(f"[DISCOVERY] Erro ao acessar {url}: {e}")
            return None

    def verificar_novos_lancamentos(self) -> List[Dict[str, Any]]:
        """
        Scrape da home do topanimes.net na seção "Novos Lançamentos".
        Retorna apenas itens que ainda não estão no banco (ou foram atualizados).
        """
        soup = self._get_soup(self.URL_BASE, timeout=15)
        if not soup:
            return []

        itens = self._extrair_itens(soup)
        novos = []

        for item in itens:
            # Verifica se já existe no banco (nome + episódio + dub_leg)
            if self.db and self.db.is_lancamento_existente(
                item["nome"], item["episodio"], item.get("dub_leg", "")
            ):
                # Já existe: atualiza verificado_em implicitamente pelo ON CONFLICT
                # Salvamos para atualizar timestamp, mas não consideramos "novo"
                if self.db:
                    from database.models import NovoLancamento
                    l = NovoLancamento(
                        nome=item["nome"],
                        url_topanimes=item["url"],
                        episodio=item["episodio"],
                        tipo=item["tipo"],
                        site="topanimes",
                        data_lancamento=item.get("data_lancamento", ""),
                        capa_url=item.get("capa_url", ""),
                        dub_leg=item.get("dub_leg", ""),
                    )
                    self.db.create_novo_lancamento(l)
                continue

            # Novo item
            if self.db:
                from database.models import NovoLancamento
                l = NovoLancamento(
                    nome=item["nome"],
                    url_topanimes=item["url"],
                    episodio=item["episodio"],
                    tipo=item["tipo"],
                    site="topanimes",
                    data_lancamento=item.get("data_lancamento", ""),
                    capa_url=item.get("capa_url", ""),
                    dub_leg=item.get("dub_leg", ""),
                )
                self.db.create_novo_lancamento(l)

            novos.append(item)

        print(f"[DISCOVERY] {len(novos)} novo(s) lançamento(s) encontrado(s) de {len(itens)} total")
        return novos

    def _extrair_itens(self, soup: BeautifulSoup) -> List[Dict[str, Any]]:
        """Extrai itens da seção de novos lançamentos."""
        itens = []

        # Seletores com fallback para maior robustez
        seletores_item = [
            "article.item.se.episodes",
            "article.item.episodes",
            "article.item",
            ".se.episodes",
            ".episodes .item",
            ".novos-lancamentos .item",
            ".latest_episodes .item",
        ]

        elementos = []
        for seletor in seletores_item:
            elementos = soup.select(seletor)
            if elementos:
                print(f"[DISCOVERY] Itens encontrados com seletor: {seletor} ({len(elementos)})")
                break

        if not elementos:
            # Fallback: procura qualquer article com link para episodio ou filmes
            elementos = [
                tag for tag in soup.find_all("article")
                if tag.find("a", href=re.compile(r"/episodio/|/filmes/"))
            ]
            print(f"[DISCOVERY] Fallback article: {len(elementos)} itens")

        for art in elementos:
            try:
                item = self._parse_item(art)
                if item and item.get("nome"):
                    itens.append(item)
            except Exception as e:
                print(f"[DISCOVERY] Erro ao parsear item: {e}")
                continue

        return itens

    def _parse_item(self, art: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Parseia um article de lançamento."""
        # Link principal
        link = art.select_one("a[href*='episodio/']") or art.select_one("a[href*='filmes/']") or art.find("a", href=True)
        if not link:
            return None

        href = link.get("href", "")
        if not href:
            return None

        # Nome do anime
        nome = ""
        h3 = art.select_one(".data h3")
        if h3:
            nome = h3.get_text(strip=True)
        else:
            # Fallback: extrai do title/alt da imagem ou do próprio link
            img = art.select_one("img")
            if img:
                nome = img.get("alt", img.get("title", "")).strip()
            if not nome:
                nome = link.get_text(strip=True)

        # Limpar nome: remove sufixos de episódio ou "filme"
        nome = self._limpar_nome(nome)
        if not nome:
            return None

        # URL completa
        url = href if href.startswith("http") else f"https://topanimes.net{href}"

        # Tipo: episódio ou filme
        tipo = "filme" if "/filmes/" in href.lower() else "episodio"

        # Número do episódio (ou "Filme")
        episodio = "Filme"
        if tipo == "episodio":
            # Tenta extrair do texto do link ou do article
            ep_match = re.search(r'Episodio\s*(\d+)', link.get_text(strip=True), re.IGNORECASE)
            if not ep_match:
                ep_match = re.search(r'episodio[-/](\d+)', href, re.IGNORECASE)
            if not ep_match:
                # Tenta de qualquer texto dentro do article
                ep_match = re.search(r'Episodio\s*(\d+)', art.get_text(strip=True), re.IGNORECASE)
            if ep_match:
                episodio = ep_match.group(1)
            else:
                episodio = "?"

        # Capa
        capa_url = ""
        img = art.select_one(".poster img") or art.select_one("img")
        if img:
            capa_url = img.get("data-src") or img.get("src") or img.get("data-lazy-src") or ""
            if capa_url and capa_url.startswith("//"):
                capa_url = "https:" + capa_url

        # DUB/LEG/CH
        dub_leg = ""
        badge = art.select_one(".buttonextra.dub-ep") or art.select_one(".dub-ep")
        if badge:
            dub_leg = "DUB"
        else:
            badge = art.select_one(".buttonextra.leg-ep") or art.select_one(".leg-ep")
            if badge:
                dub_leg = "LEG"
            else:
                badge = art.select_one(".buttonextra.ch-ep") or art.select_one(".ch-ep")
                if badge:
                    dub_leg = "CH"

        # Data: usamos data atual como aproximação (o site não mostra data exata no card)
        data_lancamento = datetime.now().strftime("%Y-%m-%d")

        return {
            "nome": nome,
            "url": url,
            "episodio": episodio,
            "tipo": tipo,
            "capa_url": capa_url,
            "dub_leg": dub_leg,
            "data_lancamento": data_lancamento,
        }

    def _limpar_nome(self, nome: str) -> str:
        """Remove sufixos comuns e limpa o nome do anime."""
        if not nome:
            return ""
        # Remove padrões de episódios
        nome = re.sub(r'\s*[-–—]?\s*Episodio\s*\d+.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*[-–—]?\s*EP\s*\d+.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*[-–—]\s*TopAnimes\.net.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*-\s*Animes?.*$', '', nome, flags=re.IGNORECASE)
        nome = re.sub(r'\s*\|\s*.*$', '', nome, flags=re.IGNORECASE)
        # Remove caracteres inválidos para arquivo
        nome = re.sub(r'[\\/*?:"<>|]', "", nome).strip()
        # Remove espaços e traços extras no final
        nome = re.sub(r'\s+[-–—]\s*$', '', nome).strip()
        # Remove sufixo "Dublado" se estiver no nome (para evitar duplicados)
        nome = re.sub(r'\s+Dublado$', '', nome, flags=re.IGNORECASE).strip()
        return nome
