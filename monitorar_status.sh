#!/bin/bash
# ========================================================
# Monitor de Logs + Status de Animes/Episódios
# Mostra em tempo real:
#   - Logs do serviço anime-downloader (journalctl)
#   - Status dos animes ativos e episódios pendentes/baixando/erro
# ========================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PYTHON="$SCRIPT_DIR/venv/bin/python3"

# Verifica se o venv existe
if [ ! -f "$VENV_PYTHON" ]; then
    VENV_PYTHON="python3"
fi

# Limpa tela e mostra cabeçalho
clear
echo "=========================================="
echo "  MONITOR DE ANIME DOWNLOADER"
echo "=========================================="
echo ""
echo "Mostrando:"
echo "  - Logs do serviço (journalctl)"
echo "  - Status dos animes e episódios a cada 30 segundos"
echo ""
echo "Pressione Ctrl+C para sair."
echo ""

# Função para mostrar o status dos animes
carregar_status() {
    "$VENV_PYTHON" - <<'PY'
import os, sys, sqlite3
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'database', 'animes.db')

if not os.path.exists(DB_PATH):
    print("[AVISO] Banco de dados não encontrado.")
    sys.exit(0)

conn = sqlite3.connect(DB_PATH)
conn.row_factory = sqlite3.Row
cur = conn.cursor()

cur.execute('SELECT * FROM animes WHERE ativo = 1 ORDER BY nome')
animes = cur.fetchall()

if not animes:
    print("Nenhum anime ativo cadastrado.")
    sys.exit(0)

print("\n" + "="*70)
print("  STATUS DOS ANIMES ATIVOS")
print("="*70)
for anime in animes:
    cur.execute(
        'SELECT status_download, COUNT(*) as total FROM episodios WHERE anime_id = ? GROUP BY status_download',
        (anime['id'],)
    )
    status = {row['status_download']: row['total'] for row in cur.fetchall()}
    encontrados = anime['ultimo_episodio_encontrado'] or 0
    baixados = anime['ultimo_episodio_baixado'] or 0
    pendentes = status.get('pendente', 0)
    baixando = status.get('baixando', 0)
    erro = status.get('erro', 0)
    completos = status.get('completo', 0)

    print(f"\n  📺 {anime['nome']}")
    print(f"     Site: {anime['site']} | Pasta: {anime['pasta_destino'] or 'Padrão'}")
    print(f"     Encontrados: {encontrados} | Baixados: {baixados} | Pendentes: {pendentes} | Baixando: {baixando} | Erro: {erro} | Completos: {completos}")

# Episódios atualmente baixando
print("\n" + "="*70)
print("  EPISÓDIOS BAIXANDO AGORA")
print("="*70)
cur.execute('''
    SELECT e.numero, e.status_download, a.nome as anime_nome
    FROM episodios e
    JOIN animes a ON e.anime_id = a.id
    WHERE e.status_download = 'baixando'
    ORDER BY a.nome, e.numero
''')
baixando = cur.fetchall()
if baixando:
    for row in baixando:
        print(f"  ⏳ {row['anime_nome']} - EP {row['numero']}")
else:
    print("  Nenhum episódio baixando no momento.")

# Episódios com erro
print("\n" + "="*70)
print("  EPISÓDIOS COM ERRO")
print("="*70)
cur.execute('''
    SELECT e.numero, e.erro_msg, a.nome as anime_nome
    FROM episodios e
    JOIN animes a ON e.anime_id = a.id
    WHERE e.status_download = 'erro'
    ORDER BY a.nome, e.numero
    LIMIT 20
''')
erros = cur.fetchall()
if erros:
    for row in erros:
        erro = (row['erro_msg'] or 'Erro desconhecido')[:50]
        print(f"  ❌ {row['anime_nome']} - EP {row['numero']}: {erro}")
else:
    print("  Nenhum episódio com erro.")

print("\n" + "="*70)
conn.close()
PY
}

# Mostra status inicial
carregar_status

# Loop para atualizar status a cada 30 segundos (em background)
(
    while true; do
        sleep 30
        carregar_status
    done
) &
STATUS_PID=$!

# Captura Ctrl+C para matar o loop de status
trap "kill $STATUS_PID 2>/dev/null; exit 0" INT TERM

# Mostra logs em tempo real
sudo journalctl -u anime-downloader -f --no-pager

# Se journalctl parar, mata o loop de status
kill $STATUS_PID 2>/dev/null
