#!/usr/bin/env python3
"""
Anime Downloader - Sistema de Download de Animes
=================================================

Uso via linha de comando:
    python main.py                    # Inicia o painel web
    python main.py download <url>       # Baixa anime de uma URL
    python main.py add <url>            # Adiciona anime ao sistema
    python main.py list                 # Lista animes cadastrados
    python main.py monitor              # Inicia monitoramento (foreground)

Uso via painel web:
    Acesse http://localhost:5000 após iniciar o servidor.
"""

import sys
import os

# Adiciona o diretório atual ao path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from database.models import DatabaseManager, Anime, Episodio
from services.monitor import MonitorService
from services.downloader import DownloadService
from scrapers import get_scraper
from config.settings import DOWNLOADS_DIR, SUPPORTED_SITES


def cmd_help():
    print(__doc__)
    print("\nComandos disponíveis:")
    print("  web                    Inicia o painel web (padrão)")
    print("  download <url>         Baixa anime diretamente da URL")
    print("  add <url>              Adiciona anime ao monitoramento")
    print("  list                   Lista animes cadastrados")
    print("  monitor                Inicia monitoramento em foreground")
    print("  telegram-bot           Inicia o bot de comandos do Telegram")
    print("  help                   Mostra esta ajuda")


def cmd_web():
    """Inicia o painel web."""
    from app import main as web_main
    web_main()


def cmd_download(url: str):
    """Baixa anime diretamente de uma URL (modo legado)."""
    db = DatabaseManager()
    downloader = DownloadService(db)

    # Detecta site
    site = None
    for dominio, nome in SUPPORTED_SITES.items():
        if dominio in url.lower():
            site = nome
            break

    if not site:
        print(f"[ERRO] URL não reconhecida: {url}")
        print("Sites suportados:", ", ".join(SUPPORTED_SITES.keys()))
        sys.exit(1)

    print(f"[INFO] Site detectado: {site}")

    # Coleta episódios
    scraper = get_scraper(site)
    nome_anime, episodios = scraper.coletar_episodios(url)

    if not episodios:
        print("[ERRO] Nenhum episódio encontrado.")
        sys.exit(1)

    print(f"[INFO] Anime: {nome_anime}")
    print(f"[INFO] Episódios: {len(episodios)}")

    # Extrai m3u8
    print("[INFO] Extraindo streams...")
    eps_com_stream = []
    for ep in episodios:
        resultado = scraper.extrair_m3u8(ep)
        if resultado and 'm3u8' in resultado:
            eps_com_stream.append(resultado)
            print(f"  ✓ Ep {ep['numero']}: Stream OK")

    print(f"[INFO] {len(eps_com_stream)}/{len(episodios)} episódios prontos")

    if not eps_com_stream:
        print("[ERRO] Nenhum stream encontrado.")
        sys.exit(1)

    # Prepara objetos Episodio
    objetos_ep = []
    for ep in eps_com_stream:
        objetos_ep.append(Episodio(
            numero=int(ep['numero']),
            url=ep['url'],
            m3u8_url=ep['m3u8']
        ))

    # Baixa
    print("\n[INFO] Iniciando downloads...")
    resultados = downloader.baixar_multiplos(objetos_ep, nome_anime)

    sucessos = sum(1 for ok in resultados.values() if ok)
    print(f"\n[INFO] Concluído: {sucessos}/{len(objetos_ep)} episódios baixados")


def cmd_add(url: str):
    """Adiciona anime ao sistema via linha de comando."""
    db = DatabaseManager()

    # Detecta site
    site = None
    for dominio, nome in SUPPORTED_SITES.items():
        if dominio in url.lower():
            site = nome
            break

    if not site:
        print(f"[ERRO] URL não reconhecida: {url}")
        sys.exit(1)

    # Tenta extrair nome
    try:
        scraper = get_scraper(site)
        nome_anime, _ = scraper.coletar_episodios(url)
    except Exception as e:
        print(f"[AVISO] Não foi possível extrair nome: {e}")
        nome_anime = "Anime"

    # Pergunta nome se necessário
    if nome_anime == "Anime":
        nome_anime = input("Nome do anime: ").strip()

    if not nome_anime:
        nome_anime = "Anime"

    # Pergunta pasta de destino (gera automaticamente se não informar)
    from config.settings import gerar_pasta_destino
    pasta_destino = input(f"Pasta de destino (deixe em branco para padrão): ").strip()
    if not pasta_destino:
        pasta_destino = gerar_pasta_destino(nome_anime, "01")
        print(f"[INFO] Pasta destino padrão: {pasta_destino}")

    # Pergunta a partir de qual episódio baixar
    baixar_a_partir_input = input("Baixar a partir do episódio [0=todos]: ").strip()
    baixar_a_partir_do_ep = 0
    if baixar_a_partir_input:
        try:
            baixar_a_partir_do_ep = int(baixar_a_partir_input)
            if baixar_a_partir_do_ep < 0:
                baixar_a_partir_do_ep = 0
        except ValueError:
            baixar_a_partir_do_ep = 0

    # Cria anime
    anime = Anime(
        nome=nome_anime,
        url=url,
        site=site,
        pasta_destino=pasta_destino,
        baixar_a_partir_do_ep=baixar_a_partir_do_ep,
        ativo=True
    )

    anime_id = db.create_anime(anime)
    db.add_log(f"Anime adicionado via CLI: {nome_anime}", 'info', anime_id)

    print(f"[SUCESSO] Anime '{nome_anime}' adicionado com ID {anime_id}")
    print(f"[INFO] Execute 'python main.py monitor' para iniciar o monitoramento")


def cmd_list():
    """Lista animes cadastrados."""
    db = DatabaseManager()
    animes = db.get_all_animes()

    if not animes:
        print("Nenhum anime cadastrado.")
        return

    print(f"\n{'ID':<4} {'Ativo':<6} {'Site':<15} {'Nome':<30} {'Ep. Encontrados/Baixados'}")
    print("-" * 80)
    for a in animes:
        ativo_str = "[X]" if a.ativo else "[ ]"
        print(f"{a.id:<4} {ativo_str:<6} {a.site:<15} {a.nome[:28]:<30} "
              f"{a.ultimo_episodio_encontrado}/{a.ultimo_episodio_baixado}")
    print()


def cmd_monitor():
    """Inicia monitoramento em foreground."""
    db = DatabaseManager()
    monitor = MonitorService(db)

    print("=" * 60)
    print("  MONITORAMENTO AUTOMÁTICO - Anime Downloader")
    print("=" * 60)
    print("\nPressione Ctrl+C para parar\n")

    try:
        monitor.iniciar()
        while monitor.esta_rodando():
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\nParando monitoramento...")
        monitor.parar()
        print("Monitoramento encerrado.")


def cmd_telegram_bot():
    """Inicia o bot de comandos do Telegram em foreground."""
    from services.telegram import TelegramBot
    from database.models import DatabaseManager

    db = DatabaseManager()
    bot = TelegramBot(db=db)

    print("=" * 60)
    print("  BOT DO TELEGRAM - Anime Downloader")
    print("=" * 60)
    print("\nPressione Ctrl+C para parar\n")

    bot.iniciar(db=db)
    try:
        while bot.esta_rodando():
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\nParando bot do Telegram...")
        bot.parar()
        print("Bot encerrado.")


def main():
    args = sys.argv[1:]

    if not args or args[0] == 'web':
        cmd_web()
    elif args[0] == 'help' or args[0] == '--help' or args[0] == '-h':
        cmd_help()
    elif args[0] == 'download':
        if len(args) < 2:
            print("Uso: python main.py download <url>")
            sys.exit(1)
        cmd_download(args[1])
    elif args[0] == 'add':
        if len(args) < 2:
            print("Uso: python main.py add <url>")
            sys.exit(1)
        cmd_add(args[1])
    elif args[0] == 'list':
        cmd_list()
    elif args[0] == 'monitor':
        cmd_monitor()
    elif args[0] == 'telegram-bot':
        cmd_telegram_bot()
    else:
        print(f"Comando desconhecido: {args[0]}")
        print("Execute 'python main.py help' para ver os comandos disponíveis")
        sys.exit(1)


if __name__ == '__main__':
    main()
