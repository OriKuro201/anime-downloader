"""
Blueprint de rotas para animes: dashboard, CRUD, episódios, verificações.
"""
import os
import re
import sys
import time
import threading
import shutil
from datetime import datetime
from typing import Dict

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, send_from_directory
from werkzeug.utils import secure_filename

from database.models import DatabaseManager, Anime, Episodio, Log
from services.monitor import MonitorService
from config.settings import (
    UPLOADS_DIR, FLASK_SECRET_KEY, FLASK_HOST, FLASK_PORT, FLASK_DEBUG,
    SUPPORTED_SITES, DOWNLOADS_DIR, TELEGRAM_BOT_ATIVO, gerar_pasta_destino,
    POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR, POLITICA_PADRAO,
    ARQUIVO_PADRAO_DIR,
    ANILIST_CLIENT_ID, ANILIST_REDIRECT_URI,
    slugify as _slugify,
)

# Jellyfin
try:
    from services.jellyfin import JellyfinService
except ImportError:
    JellyfinService = None

# AniList
try:
    from services.anilist import get_anilist_service
except ImportError:
    get_anilist_service = None

try:
    from services.tmdb import get_tmdb_service
except ImportError:
    get_tmdb_service = None

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

# Controle de tarefas assíncronas
_tarefas_lock = threading.Lock()
_tarefas_em_andamento: Dict[str, Dict] = {}


animes_bp = Blueprint('animes', __name__)


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_tarefas():
    """Retorna referência ao dict de tarefas (compartilhado com app)."""
    return _tarefas_em_andamento


def get_tarefas_lock():
    return _tarefas_lock


# ===== Dashboard e páginas principais =====

@animes_bp.route('/')
def dashboard():
    """Dashboard principal com estatísticas."""
    from app import db, monitor
    stats = db.get_stats()
    stats['fila_retentativa'] = db.get_stats_fila_retentativa()
    return render_template('dashboard.html', stats=stats)


@animes_bp.route('/erros')
def erros_downloads():
    """Tela com animes que possuem episódios com erro de download."""
    from app import db
    stats = db.get_stats()
    animes_com_erro = stats.get('animes_com_erro', [])
    return render_template('erros.html', animes_com_erro=animes_com_erro)


@animes_bp.route('/novos')
def novos_lancamentos():
    """Tela com novos lançamentos descobertos no TopAnimes.net."""
    from app import db
    lancamentos = db.get_novos_lancamentos(ignorados=False, limit=100)
    stats = db.get_stats_novos_lancamentos()
    return render_template('novos.html', lancamentos=lancamentos, stats=stats)


@animes_bp.route('/fila-retentativa')
def fila_retentativa():
    """Tela com a fila de retentativa (Dead Letter Queue)."""
    from app import db
    fila = db.get_fila_retentativa_completa()
    stats = db.get_stats_fila_retentativa()
    return render_template('erros.html', animes_com_erro=[], fila_retentativa=fila, stats_fila=stats)


# ===== CRUD de Animes =====

@animes_bp.route('/animes')
def listar_animes():
    """Lista todos os animes cadastrados."""
    from app import db
    animes = db.get_all_animes()

    for anime in animes:
        eps = db.get_episodios_by_anime(anime.id)
        anime.total_episodios = len(eps)
        anime.ep_completos = sum(1 for e in eps if e.status_download == 'completo')
        anime.ep_erro = sum(1 for e in eps if e.status_download == 'erro')

    return render_template('animes.html', animes=animes)


@animes_bp.route('/animes/novo', methods=['GET', 'POST'])
def novo_anime():
    """Cadastra um novo anime."""
    from app import db
    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        url = request.form.get('url', '').strip()
        site = request.form.get('site', '').strip()
        pasta_destino = request.form.get('pasta_destino', '').strip()
        ativo = request.form.get('ativo') == 'on'

        if not nome or not url:
            flash('Nome e URL são obrigatórios!', 'error')
            return redirect(url_for('animes.novo_anime'))

        if not site:
            url_lower = url.lower()
            for dominio, site_nome in SUPPORTED_SITES.items():
                if dominio in url_lower:
                    site = site_nome
                    break

        if not site:
            flash('Não foi possível detectar o site. Selecione manualmente.', 'error')
            return redirect(url_for('animes.novo_anime'))

        temporada = request.form.get('temporada', '01')
        if temporada == 'outra':
            temporada = request.form.get('temporada_custom', '01').strip() or '01'
        if temporada.isdigit():
            temporada = temporada.zfill(2)

        try:
            episodio_inicial = int(request.form.get('episodio_inicial', 1))
            if episodio_inicial < 0:
                episodio_inicial = 1
        except (ValueError, TypeError):
            episodio_inicial = 1

        try:
            baixar_a_partir_do_ep = int(request.form.get('baixar_a_partir_do_ep', 0))
            if baixar_a_partir_do_ep < 0:
                baixar_a_partir_do_ep = 0
        except (ValueError, TypeError):
            baixar_a_partir_do_ep = 0

        politica_exclusao = request.form.get('politica_exclusao', POLITICA_PADRAO)
        if politica_exclusao not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            politica_exclusao = POLITICA_PADRAO

        jellyfin_id = request.form.get('jellyfin_id', '').strip()

        capa = ''
        if 'capa' in request.files:
            file = request.files['capa']
            if file and file.filename and _allowed_file(file.filename):
                filename = secure_filename(f"{datetime.now().timestamp()}_{file.filename}")
                file.save(os.path.join(UPLOADS_DIR, filename))
                capa = f"uploads/{filename}"

        if not pasta_destino:
            pasta_destino = gerar_pasta_destino(nome, temporada)

        sinopse = request.form.get('sinopse', '').strip()
        total_eps = 0
        try:
            total_eps = int(request.form.get('total_eps', 0))
        except (ValueError, TypeError):
            total_eps = 0
        ano = 0
        try:
            ano = int(request.form.get('ano', 0))
        except (ValueError, TypeError):
            ano = 0
        generos = request.form.get('generos', '').strip()
        id_anilist = 0
        try:
            id_anilist = int(request.form.get('id_anilist', 0))
        except (ValueError, TypeError):
            id_anilist = 0
        id_tmdb = 0
        try:
            id_tmdb = int(request.form.get('id_tmdb', 0))
        except (ValueError, TypeError):
            id_tmdb = 0
        capa_url = request.form.get('capa_url', '').strip()

        if not capa and capa_url:
            capa = capa_url

        anime = Anime(
            nome=nome, capa=capa, capa_url=capa_url, url=url, site=site,
            pasta_destino=pasta_destino, temporada=temporada,
            episodio_inicial=episodio_inicial,
            baixar_a_partir_do_ep=baixar_a_partir_do_ep,
            politica_exclusao=politica_exclusao, jellyfin_id=jellyfin_id,
            sinopse=sinopse, total_eps=total_eps, ano=ano, generos=generos,
            id_anilist=id_anilist, id_tmdb=id_tmdb, ativo=ativo
        )

        anime_id = db.create_anime(anime)
        db.add_log(f"Anime cadastrado: {nome}", 'info', anime_id)

        flash(f'Anime "{nome}" cadastrado com sucesso!', 'success')
        return redirect(url_for('animes.detalhes_anime', anime_ref=_slugify(nome)))

    return render_template(
        'anime_form.html', anime=None, sites=SUPPORTED_SITES,
        politica_padrao=POLITICA_PADRAO, politica_penultimo=POLITICA_PENULTIMO,
        politica_ultimo=POLITICA_ULTIMO, politica_arquivar=POLITICA_ARQUIVAR
    )


@animes_bp.route('/animes/<anime_ref>/editar', methods=['GET', 'POST'])
def editar_anime(anime_ref):
    """Edita um anime existente."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('animes.listar_animes'))

    if request.method == 'POST':
        anime.nome = request.form.get('nome', '').strip()
        anime.url = request.form.get('url', '').strip()
        anime.site = request.form.get('site', '').strip()
        anime.pasta_destino = request.form.get('pasta_destino', '').strip()
        anime.ativo = request.form.get('ativo') == 'on'

        anime.sinopse = request.form.get('sinopse', anime.sinopse or '').strip()
        try:
            anime.total_eps = int(request.form.get('total_eps', anime.total_eps or 0))
        except (ValueError, TypeError):
            pass
        try:
            anime.ano = int(request.form.get('ano', anime.ano or 0))
        except (ValueError, TypeError):
            pass
        anime.generos = request.form.get('generos', anime.generos or '').strip()
        try:
            anime.id_anilist = int(request.form.get('id_anilist', anime.id_anilist or 0))
        except (ValueError, TypeError):
            pass
        try:
            anime.id_tmdb = int(request.form.get('id_tmdb', anime.id_tmdb or 0))
        except (ValueError, TypeError):
            pass
        anime.capa_url = request.form.get('capa_url', anime.capa_url or '').strip()

        temporada = request.form.get('temporada', anime.temporada or '01')
        if temporada == 'outra':
            temporada = request.form.get('temporada_custom', anime.temporada or '01').strip() or anime.temporada or '01'
        if temporada.isdigit():
            temporada = temporada.zfill(2)
        anime.temporada = temporada

        try:
            anime.episodio_inicial = int(request.form.get('episodio_inicial', anime.episodio_inicial or 1))
            if anime.episodio_inicial < 0:
                anime.episodio_inicial = 1
        except (ValueError, TypeError):
            anime.episodio_inicial = 1

        try:
            anime.baixar_a_partir_do_ep = int(request.form.get('baixar_a_partir_do_ep', anime.baixar_a_partir_do_ep or 0))
            if anime.baixar_a_partir_do_ep < 0:
                anime.baixar_a_partir_do_ep = 0
        except (ValueError, TypeError):
            anime.baixar_a_partir_do_ep = 0

        politica_exclusao = request.form.get('politica_exclusao', anime.politica_exclusao or POLITICA_PADRAO)
        if politica_exclusao not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            politica_exclusao = POLITICA_PADRAO
        anime.politica_exclusao = politica_exclusao

        anime.jellyfin_id = request.form.get('jellyfin_id', anime.jellyfin_id or '').strip()

        if not anime.pasta_destino:
            anime.pasta_destino = gerar_pasta_destino(anime.nome, anime.temporada)

        if not anime.nome or not anime.url:
            flash('Nome e URL são obrigatórios!', 'error')
            return redirect(url_for('animes.editar_anime', anime_ref=anime_ref))

        if 'capa' in request.files:
            file = request.files['capa']
            if file and file.filename and _allowed_file(file.filename):
                if anime.capa:
                    old_path = os.path.join(os.path.dirname(UPLOADS_DIR), anime.capa)
                    if os.path.exists(old_path):
                        os.remove(old_path)

                filename = secure_filename(f"{datetime.now().timestamp()}_{file.filename}")
                file.save(os.path.join(UPLOADS_DIR, filename))
                anime.capa = f"uploads/{filename}"

        db.update_anime(anime)
        db.add_log(f"Anime atualizado: {anime.nome}", 'info', anime.id)

        flash(f'Anime "{anime.nome}" atualizado com sucesso!', 'success')
        return redirect(url_for('animes.listar_animes'))

    return render_template(
        'anime_form.html', anime=anime, sites=SUPPORTED_SITES,
        politica_padrao=POLITICA_PADRAO, politica_penultimo=POLITICA_PENULTIMO,
        politica_ultimo=POLITICA_ULTIMO, politica_arquivar=POLITICA_ARQUIVAR
    )


def _processar_pasta_anime(anime):
    """Processa a pasta do anime ao excluir: remove arquivos ou move para arquivamento.

    - Se política for 'arquivar': move todos os arquivos restantes para a pasta
      de arquivamento (ARQUIVO_PADRAO_DIR) e remove a pasta de origem vazia.
    - Caso contrário: exclui toda a pasta do anime (mp4, jpg, nfo, tudo).

    Retorna (ok, mensagem).
    """
    if not anime.pasta_destino or not os.path.exists(anime.pasta_destino):
        return True, 'Pasta do anime não encontrada'

    pasta_destino = anime.pasta_destino

    # Segurança: só processa se estiver dentro de diretórios de media conhecidos
    dir_permitidos = [DOWNLOADS_DIR, ARQUIVO_PADRAO_DIR]
    permitido = False
    pasta_destino_abs = os.path.abspath(pasta_destino)
    for d in dir_permitidos:
        if d and os.path.exists(d):
            d_abs = os.path.abspath(d)
            try:
                if os.path.commonpath([pasta_destino_abs, d_abs]) == d_abs:
                    permitido = True
                    break
            except ValueError:
                continue
    if not permitido:
        return False, f'Pasta fora dos diretórios permitidos: {pasta_destino}'

    # Se política for arquivar, move os arquivos para a pasta de arquivamento
    if anime.politica_exclusao == POLITICA_ARQUIVAR:
        try:
            temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
            pasta_arquivo = os.path.join(ARQUIVO_PADRAO_DIR, anime.nome, f"Temporada {temporada_fmt}")
            os.makedirs(pasta_arquivo, exist_ok=True)

            movidos = 0
            for item in os.listdir(pasta_destino):
                src = os.path.join(pasta_destino, item)
                dst = os.path.join(pasta_arquivo, item)
                if os.path.exists(dst):
                    if os.path.isdir(dst):
                        shutil.rmtree(dst)
                    else:
                        os.remove(dst)
                shutil.move(src, dst)
                movidos += 1

            # Remove pasta vazia da temporada
            try:
                os.rmdir(pasta_destino)
                # Tenta remover pasta do anime se ficar vazia
                pasta_anime = os.path.dirname(pasta_destino)
                if os.path.exists(pasta_anime) and not os.listdir(pasta_anime):
                    os.rmdir(pasta_anime)
            except OSError:
                pass

            return True, f'{movidos} arquivo(s) movido(s) para arquivo'
        except Exception as e:
            return False, f'Erro ao mover arquivos: {e}'

    # Para outras políticas: exclui tudo
    try:
        shutil.rmtree(pasta_destino, ignore_errors=True)
        # Tenta remover pasta do anime se ficar vazia
        try:
            pasta_anime = os.path.dirname(pasta_destino)
            if os.path.exists(pasta_anime) and not os.listdir(pasta_anime):
                os.rmdir(pasta_anime)
        except OSError:
            pass
        return True, 'Pasta e arquivos excluídos'
    except Exception as e:
        return False, f'Erro ao excluir pasta: {e}'


@animes_bp.route('/animes/<anime_ref>/excluir', methods=['POST'])
def excluir_anime(anime_ref):
    """Remove um anime. Não remove se houver episódios assistidos.

    Também exclui a pasta de arquivos do anime (mp4, jpg, nfo, etc.)
    ou move para arquivamento se a política for 'arquivar'.
    """
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('animes.listar_animes'))

    if anime.capa:
        capa_path = os.path.join(os.path.dirname(UPLOADS_DIR), anime.capa)
        if os.path.exists(capa_path):
            os.remove(capa_path)

    # Processa a pasta de arquivos do anime (exclui ou move para arquivo)
    pasta_ok, pasta_msg = _processar_pasta_anime(anime)

    sucesso = db.delete_anime(anime.id, force=True)
    if sucesso:
        if pasta_ok and pasta_msg != 'Pasta do anime não encontrada':
            flash(f'Anime "{anime.nome}" removido. {pasta_msg}.', 'success')
        else:
            flash(f'Anime "{anime.nome}" removido com sucesso!', 'success')
    else:
        flash(
            f'Não foi possível remover "{anime.nome}" porque possui episódios assistidos. '
            'Desmarque os episódios como assistidos primeiro se desejar excluir.',
            'error'
        )
    return redirect(url_for('animes.listar_animes'))


@animes_bp.route('/animes/<anime_ref>/reset', methods=['POST'])
def reset_anime(anime_ref):
    """Reseta todos os dados de um anime (episódios e logs) mantendo o cadastro."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('animes.listar_animes'))

    db.reset_anime_data(anime.id)
    # Limpa fila de retentativa deste anime
    try:
        eps = db.get_episodios_by_anime(anime.id)
        for ep in eps:
            db.remover_fila_retentativa(ep.id)
    except Exception:
        pass
    db.add_log(f"Anime resetado: episódios não assistidos e logs foram limpos", 'info', anime.id)
    flash(f'Dados do anime "{anime.nome}" foram resetados. Episódios assistidos foram preservados.', 'success')
    return redirect(url_for('animes.detalhes_anime', anime_ref=_slugify(anime.nome)))


@animes_bp.route('/reset-completo', methods=['POST'])
def reset_completo():
    """Reseta todos os dados de todos os animes (episódios e logs) mantendo os cadastros."""
    from app import db
    try:
        with db._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM episodios WHERE assistido = 0')
            episodios_deletados = cursor.rowcount
            cursor.execute('DELETE FROM logs')
            logs_deletados = cursor.rowcount
            cursor.execute('DELETE FROM fila_retentativa')
            cursor.execute('SELECT id FROM animes')
            anime_ids = [row[0] for row in cursor.fetchall()]
            for anime_id in anime_ids:
                cursor.execute('SELECT COALESCE(MAX(numero), 0) FROM episodios WHERE anime_id = ?', (anime_id,))
                ultimo_encontrado = cursor.fetchone()[0]
                cursor.execute(
                    'SELECT COALESCE(MAX(numero), 0) FROM episodios WHERE anime_id = ? AND status_download = "completo"',
                    (anime_id,)
                )
                ultimo_baixado = cursor.fetchone()[0]
                cursor.execute("""
                    UPDATE animes SET
                        ultimo_episodio_encontrado = ?,
                        ultimo_episodio_baixado = ?,
                        atualizado_em = CURRENT_TIMESTAMP
                    WHERE id = ?
                """, (ultimo_encontrado, ultimo_baixado, anime_id))
            conn.commit()

        db.add_log("Reset completo executado: episódios assistidos preservados", 'warning')
        return jsonify({'success': True, 'episodios_deletados': episodios_deletados, 'logs_deletados': logs_deletados})
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Reset completo:\n{error_msg}")
        return jsonify({'success': False, 'error': str(e)})


@animes_bp.route('/animes/<anime_ref>')
def detalhes_anime(anime_ref):
    """Mostra detalhes de um anime com seus episódios."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('animes.listar_animes'))

    episodios = db.get_episodios_by_anime(anime.id)
    logs = db.get_logs(anime.id, limit=20)
    eps_processados = db.get_episodios_processados(anime.id)
    numeros_processados = {ep['numero'] for ep in eps_processados}

    return render_template('anime_detalhes.html', anime=anime, episodios=episodios, logs=logs, numeros_processados=numeros_processados)


@animes_bp.route('/animes/<anime_ref>/diagnostico-jellyfin')
def diagnostico_jellyfin(anime_ref):
    """Mostra diagnóstico da integração com Jellyfin para um anime."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('animes.listar_animes'))

    from services.jellyfin import JellyfinService
    jf = JellyfinService(db)
    resultado = jf.diagnosticar_anime(anime)
    return render_template('diagnostico_jellyfin.html', anime=anime, resultado=resultado)


# ===== Tarefas Assíncronas (verificar/baixar) =====

def _executar_verificacao_async(anime_id: int, tarefa_id: str):
    """Executa verificação em background e armazena resultado."""
    from app import db, monitor
    try:
        anime = db.get_anime(anime_id)
        if not anime:
            with _tarefas_lock:
                _tarefas_em_andamento[tarefa_id] = {
                    'status': 'erro', 'error': 'Anime não encontrado', 'finalizado_em': time.time()
                }
            return

        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id]['status'] = 'rodando'
            _tarefas_em_andamento[tarefa_id]['inicio'] = time.time()

        novos = monitor.verificar_anime(anime, atualizar_todos=True)

        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id] = {
                'status': 'concluido', 'success': True, 'novos': novos,
                'finalizado_em': time.time()
            }
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Verificação assíncrona anime {anime_id}:\n{error_msg}")
        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id] = {
                'status': 'erro', 'success': False, 'error': str(e),
                'finalizado_em': time.time()
            }


@animes_bp.route('/animes/<anime_ref>/verificar', methods=['POST'])
def verificar_anime_route(anime_ref):
    """Inicia verificação assíncrona por novos episódios."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    anime_id = anime.id
    tarefa_id = f'verificar_{anime_id}'
    with _tarefas_lock:
        tarefa = _tarefas_em_andamento.get(tarefa_id)
        if tarefa and tarefa.get('status') == 'rodando':
            return jsonify({'success': True, 'async': True, 'status': 'rodando', 'message': 'Verificação já está em andamento'})
        _tarefas_em_andamento[tarefa_id] = {'status': 'iniciando', 'inicio': time.time()}

    threading.Thread(target=_executar_verificacao_async, args=(anime_id, tarefa_id), daemon=True).start()
    return jsonify({'success': True, 'async': True, 'status': 'iniciando', 'message': 'Verificação iniciada em background'})


@animes_bp.route('/animes/<anime_ref>/status', methods=['GET'])
def status_anime_route(anime_ref):
    """Retorna status de tarefas assíncronas de um anime."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})
    anime_id = anime.id
    resultado = {}
    with _tarefas_lock:
        for tarefa_id in [f'verificar_{anime_id}', f'baixar_{anime_id}']:
            tarefa = _tarefas_em_andamento.get(tarefa_id)
            if tarefa:
                resultado[tarefa_id] = {
                    'status': tarefa.get('status'),
                    'success': tarefa.get('success'),
                    'novos': tarefa.get('novos'),
                    'baixados': tarefa.get('baixados'),
                    'error': tarefa.get('error')
                }
    return jsonify({'success': True, 'tarefas': resultado})


@animes_bp.route('/animes/<anime_ref>/verificar-arquivos', methods=['POST'])
def verificar_arquivos_locais_route(anime_ref):
    """Verifica apenas arquivos existentes na pasta, sem acessar o site."""
    from app import db, monitor
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        encontrados = monitor.verificar_arquivos_locais(anime)
        return jsonify({'success': True, 'encontrados': encontrados})
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Verificação arquivos locais anime {anime.id}:\n{error_msg}")
        return jsonify({'success': False, 'error': str(e)})


@animes_bp.route('/animes/<anime_ref>/extrair-metadados', methods=['POST'])
def extrair_metadados_anime(anime_ref):
    """Extrai metadados dos vídeos já baixados do anime."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        from services.downloader import DownloadService
        downloader = DownloadService(db)
        ep_completos = db.get_episodios_by_anime(anime.id, status='completo')
        extraidos = 0
        temporada_fmt = anime.temporada.zfill(2) if anime.temporada.isdigit() else anime.temporada
        for ep in ep_completos:
            ep_num_arquivo = ep.numero + (anime.episodio_inicial - 1)
            caminho = os.path.join(
                anime.pasta_destino or DOWNLOADS_DIR,
                f"{anime.nome} - S{temporada_fmt}E{ep_num_arquivo:02d}.mp4"
            )
            if os.path.exists(caminho):
                meta = downloader.extrair_metadados_video(caminho)
                if meta['valido']:
                    db.update_episodio_status(
                        ep.id, 'completo',
                        resolucao=meta['resolucao'],
                        tamanho_mb=meta['tamanho_mb'],
                        duracao=meta['duracao'],
                        proporcao=meta['proporcao'],
                        codec_video=meta['codec_video'],
                        codec_audio=meta['codec_audio'],
                        fps=meta['fps'],
                        bitrate=meta['bitrate']
                    )
                    extraidos += 1
        return jsonify({'success': True, 'extraidos': extraidos})
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Extrair metadados anime {anime.id}:\n{error_msg}")
        return jsonify({'success': False, 'error': str(e)})


def _executar_download_async(anime_id: int, tarefa_id: str):
    """Executa download de pendentes em background."""
    from app import db, monitor
    try:
        anime = db.get_anime(anime_id)
        if not anime:
            with _tarefas_lock:
                _tarefas_em_andamento[tarefa_id] = {
                    'status': 'erro', 'error': 'Anime não encontrado', 'finalizado_em': time.time()
                }
            return

        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id]['status'] = 'rodando'
            _tarefas_em_andamento[tarefa_id]['inicio'] = time.time()

        baixados = monitor.baixar_pendentes(anime)

        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id] = {
                'status': 'concluido', 'success': True, 'baixados': baixados,
                'finalizado_em': time.time()
            }
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Download assíncrono anime {anime_id}:\n{error_msg}")
        with _tarefas_lock:
            _tarefas_em_andamento[tarefa_id] = {
                'status': 'erro', 'success': False, 'error': str(e),
                'finalizado_em': time.time()
            }


@animes_bp.route('/animes/<anime_ref>/baixar', methods=['POST'])
def baixar_anime(anime_ref):
    """Inicia download assíncrono dos episódios pendentes."""
    from app import db
    anime = db.get_anime_by_ref(anime_ref)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    anime_id = anime.id
    tarefa_id = f'baixar_{anime_id}'
    with _tarefas_lock:
        tarefa = _tarefas_em_andamento.get(tarefa_id)
        if tarefa and tarefa.get('status') == 'rodando':
            return jsonify({'success': True, 'async': True, 'status': 'rodando', 'message': 'Download já está em andamento'})
        _tarefas_em_andamento[tarefa_id] = {'status': 'iniciando', 'inicio': time.time()}

    threading.Thread(target=_executar_download_async, args=(anime_id, tarefa_id), daemon=True).start()
    return jsonify({'success': True, 'async': True, 'status': 'iniciando', 'message': 'Download iniciado em background'})


@animes_bp.route('/episodios/<int:episodio_id>/baixar', methods=['POST'])
def baixar_episodio(episodio_id):
    """Baixa um episódio específico."""
    from app import db
    ep = db.get_episodio(episodio_id)
    if not ep:
        return jsonify({'success': False, 'error': 'Episódio não encontrado'})

    anime = db.get_anime(ep.anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        from services.downloader import DownloadService
        downloader = DownloadService(db)
        sucesso = downloader.baixar_episodio(ep, anime.nome, anime.pasta_destino or None,
                                              temporada=anime.temporada or "01",
                                              episodio_inicial=anime.episodio_inicial or 1)
        return jsonify({'success': sucesso})
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Download episódio {episodio_id}:\n{error_msg}")
        return jsonify({'success': False, 'error': error_msg})


@animes_bp.route('/episodios/<int:episodio_id>/reprocessar', methods=['POST'])
def reprocessar_episodio(episodio_id):
    """Tenta extrair novamente o m3u8 do episódio."""
    from app import db
    ep = db.get_episodio(episodio_id)
    if not ep:
        return jsonify({'success': False, 'error': 'Episódio não encontrado'})

    anime = db.get_anime(ep.anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        from scrapers import get_scraper
        scraper = get_scraper(anime.site)

        ep_data = {'numero': str(ep.numero).zfill(2), 'url': ep.url}
        resultado = scraper.extrair_m3u8(ep_data)

        if resultado and 'm3u8' in resultado:
            db.update_episodio_status(episodio_id, 'pendente')
            ep.m3u8_url = resultado['m3u8']
            db.create_or_update_episodio(ep)
            # Remove da fila de retentativa
            db.remover_fila_retentativa(episodio_id)
            return jsonify({'success': True, 'm3u8': resultado['m3u8']})
        else:
            return jsonify({'success': False, 'error': 'Não foi possível extrair m3u8'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@animes_bp.route('/episodios/<int:episodio_id>/toggle-assistido', methods=['POST'])
def toggle_assistido_episodio(episodio_id):
    """Marca/desmarca um episódio como assistido e sincroniza com Jellyfin."""
    from app import db
    ep = db.get_episodio(episodio_id)
    if not ep:
        return jsonify({'success': False, 'error': 'Episódio não encontrado'})

    anime = db.get_anime(ep.anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    novo_status = not bool(ep.assistido)
    db.set_episodio_assistido(ep.id, novo_status)

    jellyfin_result = None
    if JellyfinService:
        try:
            service = JellyfinService(db)
            ep_numero_jellyfin = ep.numero + (anime.episodio_inicial - 1)
            jellyfin_result = service.marcar_assistido_jellyfin(anime, ep_numero_jellyfin, novo_status)
        except Exception as e:
            jellyfin_result = {'ok': False, 'error': str(e)}

    anilist_result = None
    if novo_status and anime.id_anilist:
        try:
            from services.anilist import sincronizar_assistido_anilist
            anilist_result = sincronizar_assistido_anilist(anime.id_anilist, progress=ep.numero)
        except Exception as e:
            anilist_result = False

    status_str = 'assistido' if novo_status else 'não assistido'
    db.add_log(f"Episódio {ep.numero} marcado como {status_str} manualmente", 'info', anime.id)
    return jsonify({'success': True, 'assistido': novo_status, 'jellyfin': jellyfin_result, 'anilist': anilist_result})


# ===== Uploads =====

@animes_bp.route('/static/uploads/<path:filename>')
def uploaded_file(filename):
    """Serve arquivos de upload."""
    return send_from_directory(UPLOADS_DIR, filename)
