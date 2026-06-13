#!/usr/bin/env python3
"""
Script de teste para verificar extração de m3u8 do TopAnimes
Uso: python teste_extracao.py <url_do_episodio>
"""

import sys
import os

# Adiciona o diretório raiz do projeto ao path (funciona em qualquer SO)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from scrapers.topanimes import TopAnimesScraper

def testar_extracao(url):
    print(f"\n{'='*70}")
    print(f"TESTANDO EXTRAÇÃO DE M3U8")
    print(f"{'='*70}")
    print(f"URL: {url}\n")
    
    scraper = TopAnimesScraper()
    
    # Cria estrutura de episódio fake para teste
    ep = {
        'numero': '01',
        'url': url
    }
    
    print("Extraindo m3u8...")
    resultado = scraper.extrair_m3u8(ep)
    
    if resultado and 'm3u8' in resultado:
        m3u8_url = resultado['m3u8']
        print(f"\n✅ SUCESSO!")
        print(f"M3U8 URL: {m3u8_url}")
        
        # Verifica se é uma URL válida de m3u8
        if '.m3u8' in m3u8_url:
            print(f"\n✓ URL contém '.m3u8'")
        else:
            print(f"\n⚠️ URL NÃO contém '.m3u8' - pode ser um proxy!")
            
        # Verifica se não é um proxy/problemático
        if 'antivirus2' in m3u8_url or '/yes/?id=' in m3u8_url:
            print(f"⚠️ ALERTA: URL parece ser um proxy que retorna PNG!")
            print(f"   Isso precisa ser corrigido no scraper.")
        else:
            print(f"✓ URL parece ser um m3u8 real")
            
    else:
        print(f"\n❌ FALHA!")
        print(f"Não foi possível extrair m3u8")
        
    print(f"\n{'='*70}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python teste_extracao.py <url_do_episodio>")
        print("\nExemplo:")
        print('  python teste_extracao.py "https://topanimes.net/episodio/kanan-sama-wa-akumade-choroi-episodio-10"')
        sys.exit(1)
    
    url = sys.argv[1]
    testar_extracao(url)
