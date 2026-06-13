#!/usr/bin/env python3
"""
Script de correção do banco de dados SQLite para o Anime Downloader.
Rode no Ubuntu Server dentro da pasta do projeto, com o venv ativado ou não.
"""
import sqlite3
import os
import re
import sys

# Detecta pasta do projeto automaticamente
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(SCRIPT_DIR, 'database', 'animes.db')

if not os.path.exists(DB_PATH):
    print(f"[ERRO] Banco de dados não encontrado: {DB_PATH}")
    sys.exit(1)

conn = sqlite3.connect(DB_PATH)
c = conn.cursor()

print("[1/5] Removendo episódios órfãos (anime deletado)...")
c.execute("DELETE FROM episodios WHERE anime_id NOT IN (SELECT id FROM animes)")
orphans = c.rowcount
if orphans:
    print(f"    [OK] Removidos {orphans} episódios órfãos.")
else:
    print("    [OK] Nenhum episódio órfão encontrado.")

print("\n[2/5] Corrigindo caminhos Windows -> Linux...")
# Importa a função do settings (que está no mesmo projeto)
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config.settings import gerar_pasta_destino

# Seleciona todos os animes
c.execute("SELECT id, nome, temporada, pasta_destino FROM animes")
animes = c.fetchall()
fixed = 0
for anime_id, nome, temporada, pasta_destino in animes:
    # Se já está correto (começa com /mnt/gdrive), ainda assim verifica se está no formato novo
    if pasta_destino and pasta_destino.startswith('/mnt/gdrive'):
        # Já está no GDrive, mas pode não ter a subpasta Temporada X
        # Vamos garantir que esteja no formato padrão: .../Nome/Temporada X
        if '/Temporada ' not in pasta_destino:
            novo_path = gerar_pasta_destino(nome, temporada)
            c.execute("UPDATE animes SET pasta_destino = ? WHERE id = ?", (novo_path, anime_id))
            fixed += 1
            print(f"    #{anime_id}: {nome} -> {novo_path} (reformatado)")
        continue

    # Caso antigo: gera do zero pelo nome + temporada
    novo_path = gerar_pasta_destino(nome, temporada or '01')
    c.execute("UPDATE animes SET pasta_destino = ? WHERE id = ?", (novo_path, anime_id))
    fixed += 1
    print(f"    #{anime_id}: {nome} -> {novo_path}")

if fixed:
    print(f"    [OK] {fixed} animes corrigidos.")
else:
    print("    [OK] Nenhum anime precisou de correção.")

print("\n[3/5] Atualizando estatísticas de ultimo_episodio_baixado...")
c.execute("""
UPDATE animes SET ultimo_episodio_baixado = (
    SELECT COALESCE(MAX(numero), 0) FROM episodios
    WHERE episodios.anime_id = animes.id AND status_download = 'completo'
)
WHERE (
    SELECT COUNT(*) FROM episodios
    WHERE episodios.anime_id = animes.id AND status_download = 'completo'
) > 0;
""")
print(f"    [OK] Estatísticas atualizadas.")

print("\n[4/5] Resetando status 'baixando' para 'pendente' (evita travamentos)...")
c.execute("UPDATE episodios SET status_download = 'pendente' WHERE status_download = 'baixando'")
resetados = c.rowcount
print(f"    [OK] {resetados} episódios resetados de 'baixando' para 'pendente'.")

print("\n[5/5] Limpando logs antigos (mais de 30 dias)...")
c.execute("DELETE FROM logs WHERE data < datetime('now', '-30 days')")
logs_limpados = c.rowcount
print(f"    [OK] {logs_limpados} logs antigos removidos.")

conn.commit()
conn.close()

print("\n========================================")
print("  BANCO DE DADOS CORRIGIDO COM SUCESSO!")
print("========================================")
