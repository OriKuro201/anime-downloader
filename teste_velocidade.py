#!/usr/bin/env python3
"""
Testa a velocidade de coleta de episódios (otimização)
Uso: python teste_velocidade.py <url_do_anime>
"""

import sys
import time
import os

# Adiciona o diretório raiz do projeto ao path (funciona em qualquer SO)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from scrapers.topanimes import TopAnimesScraper

def testar_coleta(url):
    print(f"\n{'='*60}")
    print(f"TESTE DE VELOCIDADE - TOPANIMES")
    print(f"{'='*60}")
    print(f"URL: {url}\n")
    
    scraper = TopAnimesScraper()
    
    start = time.time()
    nome, episodios = scraper.coletar_episodios(url)
    elapsed = time.time() - start
    
    print(f"\n{'─'*60}")
    print(f"RESULTADO:")
    print(f"{'─'*60}")
    print(f"📺 Anime: {nome}")
    print(f"📊 Episódios: {len(episodios)}")
    print(f"⏱️  Tempo: {elapsed:.1f} segundos")
    
    if episodios:
        print(f"\n📝 Primeiros episódios:")
        for ep in episodios[:3]:
            print(f"   EP {ep['numero']}: {ep['url'][:60]}...")
    
    # Testa extração de m3u8 no primeiro episódio
    if episodios:
        print(f"\n{'─'*60}")
        print(f"TESTE EXTRAÇÃO M3U8 (primeiro EP):")
        print(f"{'─'*60}")
        
        start = time.time()
        resultado = scraper.extrair_m3u8(episodios[0])
        elapsed_m3u8 = time.time() - start
        
        if resultado and 'm3u8' in resultado:
            print(f"✅ m3u8 extraído em {elapsed_m3u8:.1f}s")
            print(f"   URL: {resultado['m3u8'][:70]}...")
        else:
            print(f"❌ Falha na extração ({elapsed_m3u8:.1f}s)")
    
    print(f"\n{'='*60}")
    
    # Diagnóstico
    print(f"\n🩺 DIAGNÓSTICO:")
    if elapsed > 30:
        print(f"   ⚠️ Coleta demorou mais de 30s - pode haver lentidão")
    else:
        print(f"   ✅ Tempo de coleta aceitável")
        
    if episodios:
        tempo_por_ep = elapsed / len(episodios)
        print(f"   📊 Média: {tempo_por_ep:.1f}s por episódio")
    
    print(f"\n{'='*60}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        # Testa com o anime que estava no log
        url = "https://topanimes.net/animes/tsue-to-tsurugi-no-wistoria-2/"
        print("Usando URL padrão de teste...")
    else:
        url = sys.argv[1]
    
    testar_coleta(url)
