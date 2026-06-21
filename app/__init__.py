"""
Aplicação Flask para gerenciamento de animes.
"""
import os
import re
import sys
import threading
import time

# Adiciona o diretório raiz ao path (necessário quando executa de app/)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from datetime import datetime
from typing import Dict
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from database.models import DatabaseManager, Anime, Episodio, Log
from services.monitor import MonitorService
from config.settings import (
    UPLOADS_DIR, FLASK_SECRET_KEY, FLASK_HOST, FLASK_PORT, FLASK_DEBUG,
    SUPPORTED_SITES, DOWNLOADS_DIR, TELEGRAM_BOT_ATIVO, gerar_pasta_destino,
    POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR, POLITICA_PADRAO,
    ARQUIVO_PADRAO_DIR,
    ANILIST_CLIENT_ID, ANILIST_REDIRECT_URI
)

# Bot do Telegram (inicializado junto com o web server)
try:
    from services.telegram import get_bot, iniciar_bot, parar_bot
except ImportError:
    get_bot = None
    iniciar_bot = None
    parar_bot = None

# Integração Jellyfin
try:
    from services.jellyfin import JellyfinService
except ImportError:
    JellyfinService = None

# Serviços de APIs externas (metadados)
try:
    from services.anilist import get_anilist_service
except ImportError:
    get_anilist_service = None

try:
    from services.tmdb import get_tmdb_service
except ImportError:
    get_tmdb_service = None

# Garante que os diretórios existam (tolerante a permissão/ponto de montagem ausente)
try:
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
except (PermissionError, OSError) as e:
    print(f"[AVISO] Não foi possível criar/verificar diretório de downloads '{DOWNLOADS_DIR}': {e}")
    print("[AVISO] Verifique se o ponto de montagem existe ou ajuste DOWNLOADS_DIR em config/settings.py")

# Inicialização - define pastas explicitamente (pois app está em subpasta)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app = Flask(__name__,
            template_folder=os.path.join(BASE_DIR, 'templates'),
            static_folder=os.path.join(BASE_DIR, 'static'))
app.secret_key = FLASK_SECRET_KEY
app.config['UPLOAD_FOLDER'] = UPLOADS_DIR
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}

db = DatabaseManager()
monitor = MonitorService(db)

# Controle de tarefas assíncronas (verificar/baixar anime) para evitar timeout do navegador
_tarefas_lock = threading.Lock()
_tarefas_em_andamento: Dict[str, Dict] = {}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ===== Rotas Principais =====

@app.route('/')
def dashboard():
    """Dashboard principal com estatísticas."""
    stats = db.get_stats()
    return render_template('dashboard.html', stats=stats)


@app.route('/erros')
def erros_downloads():
    """Tela com animes que possuem episódios com erro de download."""
    stats = db.get_stats()
    animes_com_erro = stats.get('animes_com_erro', [])
    return render_template('erros.html', animes_com_erro=animes_com_erro)


@app.route('/novos')
def novos_lancamentos():
    """Tela com novos lançamentos descobertos no TopAnimes.net."""
    lancamentos = db.get_novos_lancamentos(ignorados=False, limit=100)
    stats = db.get_stats_novos_lancamentos()
    return render_template('novos.html', lancamentos=lancamentos, stats=stats)


@app.route('/animes')
def listar_animes():
    """Lista todos os animes cadastrados."""
    animes = db.get_all_animes()

    # Enriquece com dados de episódios
    for anime in animes:
        eps = db.get_episodios_by_anime(anime.id)
        anime.total_episodios = len(eps)
        anime.ep_completos = sum(1 for e in eps if e.status_download == 'completo')
        anime.ep_erro = sum(1 for e in eps if e.status_download == 'erro')

    return render_template('animes.html', animes=animes)


@app.route('/animes/novo', methods=['GET', 'POST'])
def novo_anime():
    """Cadastra um novo anime."""
    if request.method == 'POST':
        nome = request.form.get('nome', '').strip()
        url = request.form.get('url', '').strip()
        site = request.form.get('site', '').strip()
        pasta_destino = request.form.get('pasta_destino', '').strip()
        ativo = request.form.get('ativo') == 'on'

        if not nome or not url:
            flash('Nome e URL são obrigatórios!', 'error')
            return redirect(url_for('novo_anime'))

        # Detecta site automaticamente se não informado
        if not site:
            url_lower = url.lower()
            for dominio, site_nome in SUPPORTED_SITES.items():
                if dominio in url_lower:
                    site = site_nome
                    break

        if not site:
            flash('Não foi possível detectar o site. Selecione manualmente.', 'error')
            return redirect(url_for('novo_anime'))

        # Processa temporada
        temporada = request.form.get('temporada', '01')
        if temporada == 'outra':
            temporada = request.form.get('temporada_custom', '01').strip() or '01'
        # Garante que temporada numérica tenha 2 dígitos
        if temporada.isdigit():
            temporada = temporada.zfill(2)

        # Processa episódio inicial
        try:
            episodio_inicial = int(request.form.get('episodio_inicial', 1))
            if episodio_inicial < 0:
                episodio_inicial = 1
        except (ValueError, TypeError):
            episodio_inicial = 1

        # Processa baixar a partir do episódio
        try:
            baixar_a_partir_do_ep = int(request.form.get('baixar_a_partir_do_ep', 0))
            if baixar_a_partir_do_ep < 0:
                baixar_a_partir_do_ep = 0
        except (ValueError, TypeError):
            baixar_a_partir_do_ep = 0

        # Processa política de exclusão após assistir
        politica_exclusao = request.form.get('politica_exclusao', POLITICA_PADRAO)
        if politica_exclusao not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            politica_exclusao = POLITICA_PADRAO

        # Jellyfin ID (opcional, para mapeamento direto)
        jellyfin_id = request.form.get('jellyfin_id', '').strip()

        # Upload da capa
        capa = ''
        if 'capa' in request.files:
            file = request.files['capa']
            if file and file.filename and allowed_file(file.filename):
                filename = secure_filename(f"{datetime.now().timestamp()}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                capa = f"uploads/{filename}"

        # Gera pasta destino automaticamente se não informada
        if not pasta_destino:
            pasta_destino = gerar_pasta_destino(nome, temporada)

        # Campos de metadados APIs (preenchidos pelo auto-complete ou manualmente)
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

        # Se o usuário enviou capa_url mas não fez upload, usa a URL externa
        if not capa and capa_url:
            capa = capa_url

        # Cria anime
        anime = Anime(
            nome=nome,
            capa=capa,
            capa_url=capa_url,
            url=url,
            site=site,
            pasta_destino=pasta_destino,
            temporada=temporada,
            episodio_inicial=episodio_inicial,
            baixar_a_partir_do_ep=baixar_a_partir_do_ep,
            politica_exclusao=politica_exclusao,
            jellyfin_id=jellyfin_id,
            sinopse=sinopse,
            total_eps=total_eps,
            ano=ano,
            generos=generos,
            id_anilist=id_anilist,
            id_tmdb=id_tmdb,
            ativo=ativo
        )

        anime_id = db.create_anime(anime)
        db.add_log(f"Anime cadastrado: {nome}", 'info', anime_id)

        flash(f'Anime "{nome}" cadastrado com sucesso!', 'success')
        return redirect(url_for('detalhes_anime', anime_id=anime_id))

    return render_template(
        'anime_form.html',
        anime=None,
        sites=SUPPORTED_SITES,
        politica_padrao=POLITICA_PADRAO,
        politica_penultimo=POLITICA_PENULTIMO,
        politica_ultimo=POLITICA_ULTIMO,
        politica_arquivar=POLITICA_ARQUIVAR
    )


@app.route('/animes/<int:anime_id>/editar', methods=['GET', 'POST'])
def editar_anime(anime_id):
    """Edita um anime existente."""
    anime = db.get_anime(anime_id)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('listar_animes'))

    if request.method == 'POST':
        anime.nome = request.form.get('nome', '').strip()
        anime.url = request.form.get('url', '').strip()
        anime.site = request.form.get('site', '').strip()
        anime.pasta_destino = request.form.get('pasta_destino', '').strip()
        anime.ativo = request.form.get('ativo') == 'on'

        # Campos de metadados APIs (mantidos do cadastro, podem ser editados)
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

        # Processa temporada
        temporada = request.form.get('temporada', anime.temporada or '01')
        if temporada == 'outra':
            temporada = request.form.get('temporada_custom', anime.temporada or '01').strip() or anime.temporada or '01'
        # Garante que temporada numérica tenha 2 dígitos
        if temporada.isdigit():
            temporada = temporada.zfill(2)
        anime.temporada = temporada

        # Processa episódio inicial
        try:
            anime.episodio_inicial = int(request.form.get('episodio_inicial', anime.episodio_inicial or 1))
            if anime.episodio_inicial < 0:
                anime.episodio_inicial = 1
        except (ValueError, TypeError):
            anime.episodio_inicial = 1

        # Processa baixar a partir do episódio
        try:
            anime.baixar_a_partir_do_ep = int(request.form.get('baixar_a_partir_do_ep', anime.baixar_a_partir_do_ep or 0))
            if anime.baixar_a_partir_do_ep < 0:
                anime.baixar_a_partir_do_ep = 0
        except (ValueError, TypeError):
            anime.baixar_a_partir_do_ep = 0

        # Processa política de exclusão após assistir
        politica_exclusao = request.form.get('politica_exclusao', anime.politica_exclusao or POLITICA_PADRAO)
        if politica_exclusao not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            politica_exclusao = POLITICA_PADRAO
        anime.politica_exclusao = politica_exclusao

        # Jellyfin ID (opcional, para mapeamento direto)
        anime.jellyfin_id = request.form.get('jellyfin_id', anime.jellyfin_id or '').strip()

        # Gera pasta destino automaticamente se não informada (ou foi limpa)
        if not anime.pasta_destino:
            anime.pasta_destino = gerar_pasta_destino(anime.nome, anime.temporada)

        if not anime.nome or not anime.url:
            flash('Nome e URL são obrigatórios!', 'error')
            return redirect(url_for('editar_anime', anime_id=anime_id))

        # Upload da nova capa se fornecida
        if 'capa' in request.files:
            file = request.files['capa']
            if file and file.filename and allowed_file(file.filename):
                # Remove capa antiga
                if anime.capa:
                    old_path = os.path.join(os.path.dirname(UPLOADS_DIR), anime.capa)
                    if os.path.exists(old_path):
                        os.remove(old_path)

                filename = secure_filename(f"{datetime.now().timestamp()}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                anime.capa = f"uploads/{filename}"

        db.update_anime(anime)
        db.add_log(f"Anime atualizado: {anime.nome}", 'info', anime_id)

        flash(f'Anime "{anime.nome}" atualizado com sucesso!', 'success')
        return redirect(url_for('listar_animes'))

    return render_template(
        'anime_form.html',
        anime=anime,
        sites=SUPPORTED_SITES,
        politica_padrao=POLITICA_PADRAO,
        politica_penultimo=POLITICA_PENULTIMO,
        politica_ultimo=POLITICA_ULTIMO,
        politica_arquivar=POLITICA_ARQUIVAR
    )


@app.route('/animes/<int:anime_id>/excluir', methods=['POST'])
def excluir_anime(anime_id):
    """Remove um anime. Não remove se houver episódios assistidos."""
    anime = db.get_anime(anime_id)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('listar_animes'))

    # Remove capa
    if anime.capa:
        capa_path = os.path.join(os.path.dirname(UPLOADS_DIR), anime.capa)
        if os.path.exists(capa_path):
            os.remove(capa_path)

    sucesso = db.delete_anime(anime_id)
    if sucesso:
        flash(f'Anime "{anime.nome}" removido com sucesso!', 'success')
    else:
        flash(
            f'Não foi possível remover "{anime.nome}" porque possui episódios assistidos. '
            'Desmarque os episódios como assistidos primeiro se desejar excluir.',
            'error'
        )
    return redirect(url_for('listar_animes'))


@app.route('/animes/<int:anime_id>/reset', methods=['POST'])
def reset_anime(anime_id):
    """Reseta todos os dados de um anime (episódios e logs) mantendo o cadastro."""
    anime = db.get_anime(anime_id)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('listar_animes'))

    db.reset_anime_data(anime_id)
    db.add_log(f"Anime resetado: episódios não assistidos e logs foram limpos", 'info', anime_id)
    flash(f'Dados do anime "{anime.nome}" foram resetados. Episódios assistidos foram preservados.', 'success')
    return redirect(url_for('detalhes_anime', anime_id=anime_id))


@app.route('/reset-completo', methods=['POST'])
def reset_completo():
    """Reseta todos os dados de todos os animes (episódios e logs) mantendo os cadastros.

    Episódios marcados como assistido são preservados no banco.
    """
    try:
        with db._get_connection() as conn:
            cursor = conn.cursor()
            # Deleta todos os episódios EXCETO os assistidos
            cursor.execute('DELETE FROM episodios WHERE assistido = 0')
            episodios_deletados = cursor.rowcount
            # Deleta todos os logs
            cursor.execute('DELETE FROM logs')
            logs_deletados = cursor.rowcount
            # Recalcula estatísticas de todos os animes com base nos episódios restantes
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


@app.route('/animes/<int:anime_id>')
def detalhes_anime(anime_id):
    """Mostra detalhes de um anime com seus episódios."""
    anime = db.get_anime(anime_id)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('listar_animes'))

    episodios = db.get_episodios_by_anime(anime_id)
    logs = db.get_logs(anime_id, limit=20)
    eps_processados = db.get_episodios_processados(anime_id)
    numeros_processados = {ep['numero'] for ep in eps_processados}

    return render_template('anime_detalhes.html', anime=anime, episodios=episodios, logs=logs, numeros_processados=numeros_processados)


@app.route('/animes/<int:anime_id>/diagnostico-jellyfin')
def diagnostico_jellyfin(anime_id):
    """Mostra diagnóstico da integração com Jellyfin para um anime."""
    anime = db.get_anime(anime_id)
    if not anime:
        flash('Anime não encontrado!', 'error')
        return redirect(url_for('listar_animes'))

    from services.jellyfin import JellyfinService
    jf = JellyfinService(db)
    resultado = jf.diagnosticar_anime(anime)
    return render_template('diagnostico_jellyfin.html', anime=anime, resultado=resultado)


def _executar_verificacao_async(anime_id: int, tarefa_id: str):
    """Executa verificação em background e armazena resultado."""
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

        # Passa atualizar_todos=True para re-extrair URLs de todos os episódios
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


@app.route('/animes/<int:anime_id>/verificar', methods=['POST'])
def verificar_anime_route(anime_id):
    """Inicia verificação assíncrona por novos episódios e atualiza URLs existentes."""
    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    tarefa_id = f'verificar_{anime_id}'
    with _tarefas_lock:
        # Se já existe uma tarefa rodando, não inicia outra
        tarefa = _tarefas_em_andamento.get(tarefa_id)
        if tarefa and tarefa.get('status') == 'rodando':
            return jsonify({'success': True, 'async': True, 'status': 'rodando', 'message': 'Verificação já está em andamento'})
        _tarefas_em_andamento[tarefa_id] = {'status': 'iniciando', 'inicio': time.time()}

    threading.Thread(target=_executar_verificacao_async, args=(anime_id, tarefa_id), daemon=True).start()
    return jsonify({'success': True, 'async': True, 'status': 'iniciando', 'message': 'Verificação iniciada em background'})


@app.route('/animes/<int:anime_id>/status', methods=['GET'])
def status_anime_route(anime_id):
    """Retorna status de tarefas assíncronas (verificar/baixar) de um anime."""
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


@app.route('/animes/<int:anime_id>/verificar-arquivos', methods=['POST'])
def verificar_arquivos_locais_route(anime_id):
    """Verifica apenas arquivos existentes na pasta, sem acessar o site."""
    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        encontrados = monitor.verificar_arquivos_locais(anime)
        return jsonify({'success': True, 'encontrados': encontrados})
    except Exception as e:
        import traceback
        error_msg = f"{str(e)}\n{traceback.format_exc()}"
        print(f"[ERRO] Verificação arquivos locais anime {anime_id}:\n{error_msg}")
        return jsonify({'success': False, 'error': str(e)})


@app.route('/animes/<int:anime_id>/extrair-metadados', methods=['POST'])
def extrair_metadados_anime(anime_id):
    """Extrai metadados dos vídeos já baixados do anime."""
    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    try:
        from services.downloader import DownloadService
        downloader = DownloadService(db)
        ep_completos = db.get_episodios_by_anime(anime_id, status='completo')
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
        print(f"[ERRO] Extrair metadados anime {anime_id}:\n{error_msg}")
        return jsonify({'success': False, 'error': str(e)})


def _executar_download_async(anime_id: int, tarefa_id: str):
    """Executa download de pendentes em background e armazena resultado."""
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


@app.route('/animes/<int:anime_id>/baixar', methods=['POST'])
def baixar_anime(anime_id):
    """Inicia download assíncrono dos episódios pendentes."""
    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    tarefa_id = f'baixar_{anime_id}'
    with _tarefas_lock:
        tarefa = _tarefas_em_andamento.get(tarefa_id)
        if tarefa and tarefa.get('status') == 'rodando':
            return jsonify({'success': True, 'async': True, 'status': 'rodando', 'message': 'Download já está em andamento'})
        _tarefas_em_andamento[tarefa_id] = {'status': 'iniciando', 'inicio': time.time()}

    threading.Thread(target=_executar_download_async, args=(anime_id, tarefa_id), daemon=True).start()
    return jsonify({'success': True, 'async': True, 'status': 'iniciando', 'message': 'Download iniciado em background'})


@app.route('/episodios/<int:episodio_id>/baixar', methods=['POST'])
def baixar_episodio(episodio_id):
    """Baixa um episódio específico."""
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


@app.route('/episodios/<int:episodio_id>/reprocessar', methods=['POST'])
def reprocessar_episodio(episodio_id):
    """Tenta extrair novamente o m3u8 do episódio."""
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
            # Atualiza m3u8 no banco
            ep.m3u8_url = resultado['m3u8']
            db.create_or_update_episodio(ep)
            return jsonify({'success': True, 'm3u8': resultado['m3u8']})
        else:
            return jsonify({'success': False, 'error': 'Não foi possível extrair m3u8'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


@app.route('/episodios/<int:episodio_id>/toggle-assistido', methods=['POST'])
def toggle_assistido_episodio(episodio_id):
    """Marca/desmarca um episódio como assistido manualmente e sincroniza com Jellyfin."""
    ep = db.get_episodio(episodio_id)
    if not ep:
        return jsonify({'success': False, 'error': 'Episódio não encontrado'})

    anime = db.get_anime(ep.anime_id)
    if not anime:
        return jsonify({'success': False, 'error': 'Anime não encontrado'})

    novo_status = not bool(ep.assistido)
    db.set_episodio_assistido(ep.id, novo_status)

    # Sincroniza com Jellyfin (ambas as direções)
    jellyfin_result = None
    if JellyfinService:
        try:
            service = JellyfinService(db)
            # Número do arquivo no Jellyfin (considerando episodio_inicial)
            ep_numero_jellyfin = ep.numero + (anime.episodio_inicial - 1)
            jellyfin_result = service.marcar_assistido_jellyfin(anime, ep_numero_jellyfin, novo_status)
        except Exception as e:
            jellyfin_result = {'ok': False, 'error': str(e)}

    # Sincroniza com AniList (se autenticado e anime tiver id_anilist)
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


# ===== Rotas de Configurações =====

@app.route('/configuracoes', methods=['GET', 'POST'])
def configuracoes():
    """Página de configurações do sistema."""
    if request.method == 'POST':
        # Configurações gerais
        db.set_config('modo_agendamento', request.form.get('modo_agendamento', 'intervalo'))
        db.set_config('intervalo_minutos', request.form.get('intervalo_minutos', '30'))
        db.set_config('pasta_arquivo', request.form.get('pasta_arquivo', ARQUIVO_PADRAO_DIR))

        # Configurações AniList OAuth
        anilist_client_id = request.form.get('anilist_client_id', '').strip()
        if anilist_client_id:
            db.set_config('anilist_client_id', anilist_client_id)
        anilist_client_secret = request.form.get('anilist_client_secret', '').strip()
        if anilist_client_secret:
            db.set_config('anilist_client_secret', anilist_client_secret)

        # Configurações Jellyfin
        if JellyfinService:
            url = request.form.get('jellyfin_url', '').strip()
            api_key = request.form.get('jellyfin_api_key', '').strip()
            biblioteca_id = request.form.get('jellyfin_biblioteca_id', '').strip()
            ativo = request.form.get('jellyfin_ativo') == 'on'
            db.save_jellyfin_config(url, api_key, biblioteca_id, ativo)
            # Recarrega configuração do monitor
            monitor.jellyfin = JellyfinService(db)
            monitor._recarregar_config()

        db.add_log("Configurações atualizadas", 'info')
        flash('Configurações salvas com sucesso!', 'success')
        return redirect(url_for('configuracoes'))

    configs = db.get_all_configs()
    jellyfin = db.get_jellyfin_config()
    horarios = db.get_horarios_agendados()
    horarios_jellyfin = db.get_horarios_jellyfin()
    politicas = {
        'penultimo': 'Excluir desde o penúltimo episódio',
        'ultimo': 'Excluir desde o último episódio',
        'arquivar': 'Não excluir (Arquivar no Google Drive)'
    }
    anilist_config = {
        'client_id': db.get_config('anilist_client_id', ANILIST_CLIENT_ID),
        'client_secret': db.get_config('anilist_client_secret', ''),
        'access_token': db.get_config('anilist_access_token', ''),
        'redirect_uri': ANILIST_REDIRECT_URI,
    }
    return render_template(
        'configuracoes.html',
        configs=configs,
        jellyfin=jellyfin,
        horarios=horarios,
        horarios_jellyfin=horarios_jellyfin,
        politicas=politicas,
        politica_padrao=POLITICA_PADRAO,
        arquivo_padrao=ARQUIVO_PADRAO_DIR,
        anilist=anilist_config
    )


@app.route('/configuracoes/horarios', methods=['POST'])
def adicionar_horario():
    """Adiciona um horário agendado."""
    horario = request.form.get('horario', '').strip()
    if not horario or not re.match(r'^\d{2}:\d{2}$', horario):
        return jsonify({'success': False, 'error': 'Horário inválido. Use HH:MM'})
    try:
        h, m = map(int, horario.split(':'))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError
    except ValueError:
        return jsonify({'success': False, 'error': 'Horário fora do intervalo válido'})

    db.add_horario_agendado(f"{h:02d}:{m:02d}")
    db.add_log(f"Horário agendado adicionado: {horario}", 'info')
    return jsonify({'success': True})


@app.route('/configuracoes/horarios/<int:horario_id>/excluir', methods=['POST'])
def excluir_horario(horario_id):
    """Remove um horário agendado."""
    sucesso = db.delete_horario_agendado(horario_id)
    if sucesso:
        db.add_log(f"Horário agendado removido (id {horario_id})", 'info')
    return jsonify({'success': sucesso})


@app.route('/configuracoes/horarios-jellyfin', methods=['POST'])
def adicionar_horario_jellyfin():
    """Adiciona um horário agendado para processamento Jellyfin."""
    horario = request.form.get('horario', '').strip()
    if not horario or not re.match(r'^\d{2}:\d{2}$', horario):
        return jsonify({'success': False, 'error': 'Horário inválido. Use HH:MM'})
    try:
        h, m = map(int, horario.split(':'))
        if not (0 <= h <= 23 and 0 <= m <= 59):
            raise ValueError
    except ValueError:
        return jsonify({'success': False, 'error': 'Horário fora do intervalo válido'})

    db.add_horario_jellyfin(f"{h:02d}:{m:02d}")
    db.add_log(f"Horário Jellyfin agendado: {horario}", 'info')
    return jsonify({'success': True})


@app.route('/configuracoes/horarios-jellyfin/<int:horario_id>/excluir', methods=['POST'])
def excluir_horario_jellyfin(horario_id):
    """Remove um horário agendado do Jellyfin."""
    sucesso = db.delete_horario_jellyfin(horario_id)
    if sucesso:
        db.add_log(f"Horário Jellyfin removido (id {horario_id})", 'info')
    return jsonify({'success': sucesso})


@app.route('/configuracoes/testar-jellyfin', methods=['POST'])
def testar_jellyfin():
    """Testa conexão com o Jellyfin."""
    if not JellyfinService:
        return jsonify({'ok': False, 'error': 'Serviço Jellyfin não disponível'})

    service = JellyfinService(db)
    resultado = service.testar_conexao()
    return jsonify(resultado)


@app.route('/configuracoes/processar-jellyfin', methods=['POST'])
def processar_jellyfin():
    """Executa processamento manual da integração Jellyfin."""
    if not JellyfinService:
        return jsonify({'ok': False, 'error': 'Serviço Jellyfin não disponível'})

    service = JellyfinService(db)
    resultado = service.processar_todos()
    return jsonify(resultado)


@app.route('/mapeamento-jellyfin')
def mapeamento_jellyfin():
    """Mostra tela de mapeamento entre séries do Jellyfin e animes locais."""
    if not JellyfinService:
        flash('Serviço Jellyfin não disponível', 'error')
        return redirect(url_for('configuracoes'))

    service = JellyfinService(db)
    resultado = service.get_mapeamento_series()
    return render_template('mapeamento_jellyfin.html', resultado=resultado)


@app.route('/mapeamento-jellyfin/vincular', methods=['POST'])
def vincular_jellyfin():
    """Vincula uma série do Jellyfin a um anime local."""
    if not JellyfinService:
        return jsonify({'ok': False, 'erro': 'Serviço Jellyfin não disponível'})

    data = request.get_json() or request.form
    jellyfin_id = data.get('jellyfin_id')
    anime_id = data.get('anime_id')

    if not jellyfin_id or not anime_id:
        return jsonify({'ok': False, 'erro': 'jellyfin_id e anime_id são obrigatórios'})

    try:
        anime_id = int(anime_id)
    except ValueError:
        return jsonify({'ok': False, 'erro': 'anime_id inválido'})

    service = JellyfinService(db)
    resultado = service.vincular_serie(jellyfin_id, anime_id)
    return jsonify(resultado)


@app.route('/mapeamento-jellyfin/desvincular', methods=['POST'])
def desvincular_jellyfin():
    """Remove o vínculo entre uma série do Jellyfin e um anime local."""
    data = request.get_json() or request.form
    anime_id = data.get('anime_id')

    if not anime_id:
        return jsonify({'ok': False, 'erro': 'anime_id é obrigatório'})

    try:
        anime_id = int(anime_id)
    except ValueError:
        return jsonify({'ok': False, 'erro': 'anime_id inválido'})

    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'ok': False, 'erro': 'Anime não encontrado'})

    if not anime.jellyfin_id:
        return jsonify({'ok': False, 'erro': 'Anime não possui vínculo com Jellyfin'})

    jellyfin_id_anterior = anime.jellyfin_id
    anime.jellyfin_id = ''
    db.update_anime(anime)
    # Registra exceção para evitar remapeamento automático desta série para este anime
    db.add_mapeamento_excecao(jellyfin_id_anterior, anime.id)
    db.add_log(
        f"Vínculo Jellyfin removido de '{anime.nome}' (jellyfin_id: {jellyfin_id_anterior})",
        'info',
        anime.id
    )
    return jsonify({'ok': True, 'anime': anime.nome})


@app.route('/mapeamento-jellyfin/politica', methods=['POST'])
def alterar_politica_jellyfin():
    """Altera a política de exclusão de um anime local."""
    data = request.get_json() or request.form
    anime_id = data.get('anime_id')
    politica = data.get('politica')

    if not anime_id or not politica:
        return jsonify({'ok': False, 'erro': 'anime_id e politica são obrigatórios'})

    if politica not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
        return jsonify({'ok': False, 'erro': 'politica inválida'})

    try:
        anime_id = int(anime_id)
    except ValueError:
        return jsonify({'ok': False, 'erro': 'anime_id inválido'})

    anime = db.get_anime(anime_id)
    if not anime:
        return jsonify({'ok': False, 'erro': 'Anime não encontrado'})

    try:
        anime.politica_exclusao = politica
        db.update_anime(anime)
        db.add_log(f"Política de exclusão alterada para '{politica}' em '{anime.nome}'", 'info', anime.id)
        return jsonify({'ok': True, 'anime': anime.nome, 'politica': politica})
    except Exception as e:
        return jsonify({'ok': False, 'erro': str(e)})


# ===== Rotas de Monitoramento =====

@app.route('/monitor/status')
def monitor_status():
    """Retorna status do monitoramento."""
    return jsonify({
        'rodando': monitor.esta_rodando(),
        'intervalo': monitor.interval_minutes,
        'modo_agendamento': getattr(monitor, 'modo_agendamento', 'intervalo')
    })


@app.route('/monitor/iniciar', methods=['POST'])
def monitor_iniciar():
    """Inicia o monitoramento automático."""
    sucesso = monitor.iniciar()
    return jsonify({'success': sucesso})


@app.route('/monitor/parar', methods=['POST'])
def monitor_parar():
    """Para o monitoramento automático."""
    monitor.parar()
    return jsonify({'success': True})


@app.route('/monitor/verificar', methods=['POST'])
def monitor_verificar():
    """Executa verificação manual."""
    try:
        monitor.verificar_agora()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)})


# ===== Rotas de Logs =====

@app.route('/logs')
def ver_logs():
    """Visualiza logs do sistema."""
    nivel = request.args.get('nivel')
    anime_id = request.args.get('anime_id', type=int)
    logs = db.get_logs(anime_id, nivel, limit=100)
    return render_template('logs.html', logs=logs)


# ===== AniList OAuth =====

@app.route('/auth/anilist')
def auth_anilist():
    """Redireciona o usuário para a autorização OAuth do AniList."""
    client_id = db.get_config('anilist_client_id', ANILIST_CLIENT_ID).strip()
    if not client_id:
        flash('Client ID do AniList não configurado. Configure em Configurações primeiro.', 'error')
        return redirect(url_for('configuracoes'))
    redirect_uri = ANILIST_REDIRECT_URI
    auth_url = (
        f"https://anilist.co/api/v2/oauth/authorize"
        f"?client_id={client_id}"
        f"&redirect_uri={requests.utils.quote(redirect_uri)}"
        f"&response_type=code"
    )
    return redirect(auth_url)


@app.route('/auth/anilist/callback')
def auth_anilist_callback():
    """Recebe o código OAuth do AniList e troca por access_token."""
    code = request.args.get('code')
    error = request.args.get('error')
    if error:
        flash(f'Erro na autorização AniList: {error}', 'error')
        return redirect(url_for('configuracoes'))
    if not code:
        flash('Código de autorização não recebido.', 'error')
        return redirect(url_for('configuracoes'))

    client_id = db.get_config('anilist_client_id', ANILIST_CLIENT_ID).strip()
    client_secret = db.get_config('anilist_client_secret', '').strip()
    redirect_uri = ANILIST_REDIRECT_URI

    try:
        resp = requests.post(
            "https://anilist.co/api/v2/oauth/token",
            json={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret if client_secret else None,
                "redirect_uri": redirect_uri,
                "code": code
            },
            headers={"Content-Type": "application/json"},
            timeout=15
        )
        data = resp.json()
        if resp.status_code == 200 and data.get("access_token"):
            db.set_config('anilist_access_token', data["access_token"])
            # Salva refresh token se existir
            if data.get("refresh_token"):
                db.set_config('anilist_refresh_token', data["refresh_token"])
            db.add_log("AniList OAuth autorizado com sucesso", 'success')
            flash('AniList autorizado com sucesso! Agora você pode usar /favoritos no Telegram.', 'success')
        else:
            error_msg = data.get("error", "Erro desconhecido")
            flash(f'Erro ao trocar código por token: {error_msg}', 'error')
    except Exception as e:
        flash(f'Erro na comunicação com AniList: {e}', 'error')
    return redirect(url_for('configuracoes'))


# ===== API JSON =====

@app.route('/api/buscar-anilist')
def api_buscar_anilist():
    """Busca animes na AniList API via AJAX (auto-complete no cadastro)."""
    q = request.args.get('q', '').strip()
    if not q or len(q) < 3:
        return jsonify([])
    try:
        svc = get_anilist_service()
        if not svc:
            return jsonify({'error': 'Serviço indisponível'}), 503
        resultados = svc.buscar_por_nome(q, limit=5)
        # Adiciona capa TMDB se disponível
        try:
            tmdb = get_tmdb_service()
            if tmdb and tmdb.disponivel:
                for r in resultados:
                    if not r.get('capa_url'):
                        tmdb_res = tmdb.buscar_por_nome(r['nome'], limit=1)
                        if tmdb_res:
                            r['capa_url'] = tmdb_res[0].get('capa_url_hd') or tmdb_res[0].get('capa_url')
                            r['id_tmdb'] = tmdb_res[0].get('id_tmdb', 0)
        except Exception as e:
            print(f"[API] Erro TMDB fallback: {e}")
        return jsonify(resultados)
    except Exception as e:
        import traceback
        print(f"[API] Erro buscar AniList: {e}\n{traceback.format_exc()}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/health')
def api_health():
    """Verifica conectividade com sites de anime e serviços."""
    import requests
    from config.settings import SUPPORTED_SITES

    results = {
        'sites': {},
        'rclone_mounted': False,
        'downloads_dir': DOWNLOADS_DIR,
        'yt_dlp_available': False
    }

    # Verifica sites
    for domain, name in SUPPORTED_SITES.items():
        try:
            r = requests.get(f'https://{domain}', timeout=10)
            results['sites'][name] = {'online': r.status_code == 200, 'status': r.status_code}
        except Exception as e:
            results['sites'][name] = {'online': False, 'error': str(e)}

    # Verifica rclone
    import os
    results['rclone_mounted'] = os.path.ismount('/mnt/gdrive') or os.path.exists('/mnt/gdrive/Dragflix')

    # Verifica yt-dlp
    try:
        import shutil, subprocess
        ytd = shutil.which('yt-dlp') or shutil.which('yt_dlp')
        if ytd:
            results['yt_dlp_available'] = True
            results['yt_dlp_version'] = subprocess.check_output([ytd, '--version'], text=True).strip()
        else:
            # Tenta via módulo Python
            import importlib
            importlib.import_module('yt_dlp')
            results['yt_dlp_available'] = True
            results['yt_dlp_version'] = 'módulo Python'
    except Exception:
        pass

    return jsonify(results)


@app.route('/api/novos-lancamentos/<int:lancamento_id>/ignorar', methods=['POST'])
def ignorar_lancamento(lancamento_id):
    """Marca um novo lançamento como ignorado."""
    sucesso = db.ignorar_novo_lancamento(lancamento_id)
    if sucesso:
        db.add_log(f"Lançamento ignorado (id {lancamento_id})", 'info')
    return jsonify({'success': sucesso})


@app.route('/api/stats')
def api_stats():
    """Retorna estatísticas em JSON."""
    return jsonify(db.get_stats())


@app.route('/api/animes')
def api_animes():
    """Retorna lista de animes em JSON."""
    animes = db.get_all_animes()
    return jsonify([a.to_dict() for a in animes])


@app.route('/api/animes/<int:anime_id>/episodios')
def api_episodios(anime_id):
    """Retorna episódios de um anime em JSON."""
    episodios = db.get_episodios_by_anime(anime_id)
    return jsonify([e.to_dict() for e in episodios])


# ===== Uploads =====

@app.route('/static/uploads/<path:filename>')
def uploaded_file(filename):
    """Serve arquivos de upload."""
    return send_from_directory(UPLOADS_DIR, filename)


# ===== Context Processors =====

@app.context_processor
def inject_globals():
    """Variáveis globais para templates."""
    return {
        'now': datetime.now(),
        'monitor_rodando': monitor.esta_rodando()
    }


# ===== CLI =====

@app.cli.command('init-db')
def init_db_command():
    """Inicializa o banco de dados."""
    DatabaseManager()
    print('Banco de dados inicializado.')


@app.cli.command('run-monitor')
def run_monitor_command():
    """Executa o monitoramento em modo foreground."""
    print('Iniciando monitoramento... Pressione Ctrl+C para parar.')
    monitor.iniciar()
    try:
        while monitor.esta_rodando():
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print('\nParando monitoramento...')
        monitor.parar()


# ===== Main =====

def main():
    """Função principal para executar a aplicação."""
    # Inicia bot do Telegram em background se configurado
    if TELEGRAM_BOT_ATIVO and iniciar_bot:
        try:
            iniciar_bot(db=db, monitor=monitor)
        except Exception as e:
            print(f"[AVISO] Não foi possível iniciar o bot do Telegram: {e}")

    print(f"""
========================================
  ANIME DOWNLOADER 2 - Painel Web
========================================

Acesse: http://{FLASK_HOST}:{FLASK_PORT}

Pressione Ctrl+C para encerrar.
""")
    try:
        app.run(host=FLASK_HOST, port=FLASK_PORT, debug=FLASK_DEBUG, threaded=True)
    finally:
        if parar_bot:
            parar_bot()


if __name__ == '__main__':
    main()
