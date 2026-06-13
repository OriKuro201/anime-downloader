"""
Factory para criar scrapers baseado no site.
"""
from scrapers.topanimes import TopAnimesScraper
from scrapers.animesdigital import AnimesDigitalScraper
from scrapers.baixaranime2 import BaixarAnime2Scraper
from scrapers.base import BaseScraper


def get_scraper(site: str) -> BaseScraper:
    """Retorna o scraper apropriado para o site."""
    scrapers = {
        'topanimes': TopAnimesScraper,
        'animesdigital': AnimesDigitalScraper,
        'baixaranime2': BaixarAnime2Scraper,
    }

    scraper_class = scrapers.get(site)
    if scraper_class:
        return scraper_class()

    # Tenta detectar pelo domínio
    if 'topanimes' in site.lower():
        return TopAnimesScraper()
    elif 'animesdigital' in site.lower():
        return AnimesDigitalScraper()
    elif 'baixaranime' in site.lower():
        return BaixarAnime2Scraper()

    raise ValueError(f"Site não suportado: {site}")
