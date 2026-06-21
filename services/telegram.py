"""
Serviço de notificações e bot do Telegram para o Anime Downloader.

Envia notificações automáticas e responde a comandos via bot.
"""
import os
import sys
import time
import json
import threading
import requests
from typing import Optional, List, Dict

# Adiciona raiz ao path se necessário
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from config.settings import (
    BASE_DIR as SETTINGS_BASE_DIR,
    TELEGRAM_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_NOTIFICACOES_ATIVAS,
    TELEGRAM_BOT_ATIVO,
    FLASK_HOST,
    FLASK_PORT,
    DEFAULT_CHECK_INTERVAL_MINUTES,
    DATABASE_PATH,
    POLITICA_PENULTIMO,
    POLITICA_ULTIMO,
    POLITICA_ARQUIVAR,
)

# Jellyfin service (try/except para evitar circular import)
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

# ---------------------------------------------------------------------------
# Notificador (envia mensagens/fotos sem polling)
# ---------------------------------------------------------------------------

class TelegramNotificador:
    """Envia notificações para o Telegram usando a API HTTP."""

    def __init__(self, token: str = None, chat_id: str = None, ativo: bool = None):
        self.token = token or TELEGRAM_TOKEN
        self.chat_id = str(chat_id or TELEGRAM_CHAT_ID)
        self.ativo = ativo if ativo is not None else TELEGRAM_NOTIFICACOES_ATIVAS
        self.base_url = f"https://api.telegram.org/bot{self.token}"

    def _post(self, method: str, payload: dict, timeout: int = 30) -> Optional[dict]:
        if not self.ativo or not self.token or not self.chat_id:
            if self.ativo and not self.token:
                print("[TELEGRAM] Notificação ignorada: TELEGRAM_TOKEN não configurado. Defina a variável de ambiente TELEGRAM_TOKEN no arquivo de serviço (anime-downloader.service).")
            return None
        url = f"{self.base_url}/{method}"
        try:
            r = requests.post(url, json=payload, timeout=timeout)
            if r.status_code == 200:
                return r.json()
            print(f"[TELEGRAM] Erro HTTP {r.status_code}: {r.text[:200]}")
        except requests.exceptions.Timeout:
            print("[TELEGRAM] Timeout ao enviar mensagem.")
        except Exception as e:
            print(f"[TELEGRAM] Erro: {e}")
        return None

    # -- mensagens simples --------------------------------------------------

    def enviar_mensagem(self, texto: str, chat_id: str = None,
                        parse_mode: str = "HTML", disable_preview: bool = True) -> bool:
        chat = str(chat_id or self.chat_id)
        payload = {
            "chat_id": chat,
            "text": texto,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_preview,
        }
        resp = self._post("sendMessage", payload)
        return bool(resp and resp.get("ok"))

    def enviar_foto_com_legenda(self, caminho_foto: str, legenda: str,
                                 chat_id: str = None, parse_mode: str = "HTML") -> bool:
        """Envia uma foto do disco com legenda (caption)."""
        chat = str(chat_id or self.chat_id)
        if not os.path.isfile(caminho_foto):
            print(f"[TELEGRAM] Foto não encontrada: {caminho_foto}")
            # fallback: envia só texto
            return self.enviar_mensagem(legenda, chat, parse_mode)

        url = f"{self.base_url}/sendPhoto"
        try:
            with open(caminho_foto, "rb") as f:
                files = {"photo": f}
                data = {
                    "chat_id": chat,
                    "caption": legenda,
                    "parse_mode": parse_mode,
                }
                r = requests.post(url, data=data, files=files, timeout=30)
            if r.status_code == 200:
                return True
            print(f"[TELEGRAM] Erro enviando foto: {r.status_code} {r.text[:200]}")
        except Exception as e:
            print(f"[TELEGRAM] Erro ao enviar foto: {e}")
        # fallback: envia só texto
        return self.enviar_mensagem(legenda, chat, parse_mode)

    # -- notificações específicas do sistema --------------------------------

    def notificar_novo_episodio(self, anime_nome: str, ep_numero: int,
                                  capa_path: str = None, anime_id: int = None,
                                  url_ep: str = None) -> bool:
        """Notifica quando um novo episódio é encontrado."""
        legenda = (
            f"✨ <b>NOVO EPISÓDIO ENCONTRADO!</b> ✨\n\n"
            f"🌸 ━━━━━━━━━━━━━━━\n"
            f"📺 <b>{anime_nome}</b>\n"
            f"🎬 Episódio <b>{ep_numero}</b>\n"
            f"🌸 ━━━━━━━━━━━━━━━\n"
        )
        if url_ep:
            legenda += f"🔗 <a href='{url_ep}'>▶ Ver página do episódio</a>\n"
        legenda += (
            f"\n"
            f"⏳ <i>Download automático em andamento...</i>\n"
            f"🤖 Anime Downloader Bot"
        )

        caminho_foto = None
        if capa_path:
            caminho_foto = os.path.join(SETTINGS_BASE_DIR, "static", capa_path)
        if caminho_foto and os.path.isfile(caminho_foto):
            return self.enviar_foto_com_legenda(caminho_foto, legenda)
        return self.enviar_mensagem(legenda)

    def notificar_download_concluido(self, anime_nome: str, ep_numero: int,
                                      tamanho_mb: float = None, resolucao: str = None,
                                      capa_path: str = None) -> bool:
        """Notifica quando o download de um episódio termina com sucesso."""
        legenda = (
            f"🎉 <b>DOWNLOAD CONCLUÍDO!</b> 🎉\n\n"
            f"🌟 ━━━━━━━━━━━━━━━\n"
            f"📺 <b>{anime_nome}</b>\n"
            f"🎬 Episódio <b>{ep_numero}</b>\n"
            f"🌟 ━━━━━━━━━━━━━━━\n"
        )
        if resolucao:
            legenda += f"📐 Resolução: <b>{resolucao}</b>\n"
        if tamanho_mb:
            legenda += f"💾 Tamanho: <b>{tamanho_mb:.1f} MB</b>\n"
        legenda += (
            f"\n"
            f"✅ Pronto para assistir!\n"
            f"🤖 Anime Downloader Bot"
        )

        caminho_foto = None
        if capa_path:
            caminho_foto = os.path.join(SETTINGS_BASE_DIR, "static", capa_path)
        if caminho_foto and os.path.isfile(caminho_foto):
            return self.enviar_foto_com_legenda(caminho_foto, legenda)
        return self.enviar_mensagem(legenda)

    def notificar_download_falhou(self, anime_nome: str, ep_numero: int,
                                   erro_msg: str = None) -> bool:
        """Notifica quando o download de um episódio falha."""
        legenda = (
            f"🚨 <b>DOWNLOAD FALHOU!</b> 🚨\n\n"
            f"💥 ━━━━━━━━━━━━━━━\n"
            f"📺 <b>{anime_nome}</b>\n"
            f"🎬 Episódio <b>{ep_numero}</b>\n"
            f"💥 ━━━━━━━━━━━━━━━\n"
        )
        if erro_msg:
            legenda += f"⚠️ Erro: <code>{erro_msg[:200]}</code>\n"
        legenda += (
            f"\n"
            f"🔄 O sistema tentará novamente no próximo ciclo.\n"
            f"🤖 Anime Downloader Bot"
        )
        return self.enviar_mensagem(legenda)

    def notificar_resumo_ciclo(self, total_animes: int, novos_eps: int,
                                baixados: int, falhas: int, duracao_seg: float = None) -> bool:
        """Resumo enviado ao final de cada ciclo de monitoramento."""
        # Emojis de humor baseado nos resultados
        if novos_eps > 0 and falhas == 0:
            header = "🌟 <b>CICLO PERFEITO!</b> 🌟"
            footer = "🎉 Tudo certo! Aproveite seus animes!"
        elif novos_eps > 0:
            header = "✅ <b>CICLO CONCLUÍDO!</b> ✅"
            footer = "🔥 Novos episódios encontrados!"
        elif baixados > 0:
            header = "📥 <b>CICLO CONCLUÍDO!</b> 📥"
            footer = "⏳ Downloads em andamento..."
        else:
            header = "🤖 <b>CICLO CONCLUÍDO!</b> 🤖"
            footer = "😴 Nada de novo por enquanto. Aguardando próximo ciclo..."

        legenda = (
            f"{header}\n\n"
            f"📊 ━━━━━━━━━━━━━━━\n"
            f"🎌 Animes verificados: <b>{total_animes}</b>\n"
            f"🆕 Novos episódios: <b>{novos_eps}</b>\n"
            f"✅ Baixados: <b>{baixados}</b>\n"
            f"❌ Falhas: <b>{falhas}</b>\n"
            f"📊 ━━━━━━━━━━━━━━━\n"
        )
        if duracao_seg is not None:
            m, s = divmod(int(duracao_seg), 60)
            legenda += f"⏱ Duração: <b>{m}m {s}s</b>\n"
        legenda += (
            f"\n"
            f"{footer}\n"
            f"🔄 Próxima verificação em <b>{DEFAULT_CHECK_INTERVAL_MINUTES} minutos</b>.\n"
            f"🤖 Anime Downloader Bot"
        )
        return self.enviar_mensagem(legenda)

    def notificar_erro(self, mensagem: str, anime_nome: str = None) -> bool:
        texto = (
            f"🚨 <b>ERRO NO ANIME DOWNLOADER!</b> 🚨\n\n"
            f"💥 ━━━━━━━━━━━━━━━\n"
            f"{mensagem}\n"
            f"💥 ━━━━━━━━━━━━━━━\n"
        )
        if anime_nome:
            texto += f"\n📺 Anime: <b>{anime_nome}</b>"
        texto += (
            f"\n\n"
            f"⚠️ Verifique o painel web ou logs para mais detalhes.\n"
            f"🤖 Anime Downloader Bot"
        )
        return self.enviar_mensagem(texto)

    def notificar_status(self, texto: str) -> bool:
        return self.enviar_mensagem(texto)

    def notificar_novos_lancamentos(self, novos: List[Dict]) -> bool:
        """Notifica sobre novos lançamentos descobertos no TopAnimes.net."""
        if not novos:
            return True
        sucesso = True
        for item in novos:
            try:
                tipo_str = "🎬 Filme" if item.get("tipo") == "filme" else f"📺 Episódio {item.get('episodio', '?')}"
                dub_leg = item.get("dub_leg", "")
                dub_str = f" [{dub_leg}]" if dub_leg else ""
                legenda = (
                    f"🌟 <b>NOVO LANÇAMENTO!</b> 🌟\n\n"
                    f"🌸 ━━━━━━━━━━━━━━━\n"
                    f"📺 <b>{item['nome']}</b>{dub_str}\n"
                    f"{tipo_str}\n"
                    f"🌸 ━━━━━━━━━━━━━━━\n"
                )
                # Botões inline
                url_web = f"http://{FLASK_HOST}:{FLASK_PORT}/animes/novo?nome={requests.utils.quote(item['nome'])}&url={requests.utils.quote(item['url'])}&site=topanimes"
                botoes = [
                    [{"text": "➕ Adicionar ao Downloader", "url": url_web}],
                    [
                        {"text": "🗑 Ignorar", "callback_data": f"ignorar_lancamento:{item['nome']}:{item.get('episodio','')}:{dub_leg}"},
                        {"text": "📖 Ver sinopse", "callback_data": f"ver_sinopse:{item['nome']}"},
                    ],
                ]
                capa_url = item.get("capa_url", "")
                if capa_url:
                    r = self._api("sendPhoto", {
                        "chat_id": self.chat_id,
                        "photo": capa_url,
                        "caption": legenda,
                        "parse_mode": "HTML",
                        "reply_markup": {"inline_keyboard": botoes}
                    })
                    if not (r and r.get("ok")):
                        sucesso = False
                else:
                    if not self._send_message_botoes(self.chat_id, legenda, botoes=botoes):
                        sucesso = False
            except Exception as e:
                print(f"[TELEGRAM] Erro notificar lançamento: {e}")
                sucesso = False
        return sucesso

    def _send_message_botoes(self, chat_id: str, text: str, parse_mode: str = "HTML", botoes=None):
        """Envia mensagem de texto, opcionalmente com botões inline."""
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if botoes:
            payload["reply_markup"] = {"inline_keyboard": botoes}
        return self._api("sendMessage", payload)


# ---------------------------------------------------------------------------
# Bot de comandos (polling em thread separada)
# ---------------------------------------------------------------------------

class TelegramBot:
    """
    Bot de comandos que roda em background via polling.
    Responde a comandos do usuário no Telegram.
    """

    def __init__(self, token: str = None, chat_id: str = None, db=None, monitor=None):
        self.token = token or TELEGRAM_TOKEN
        self.chat_id = str(chat_id or TELEGRAM_CHAT_ID)
        self.db = db
        self.monitor = monitor
        self.base_url = f"https://api.telegram.org/bot{self.token}"
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_update_id = 0
        self._running = False
        self._notificador = TelegramNotificador(self.token, self.chat_id)
        self._error_count = 0
        self._last_error_log = 0.0
        self._backoff_seconds = 1
        self._max_backoff = 60
        # Estado para conversas interativas (ex: /jellyfin_mapear, /temporada)
        self._user_states: Dict[str, Dict] = {}

    def _api(self, method: str, payload: dict = None, timeout: int = 30) -> Optional[dict]:
        url = f"{self.base_url}/{method}"
        try:
            r = requests.post(url, json=payload or {}, timeout=timeout)
            if r.status_code == 200:
                self._error_count = 0
                self._backoff_seconds = 1
                return r.json()
            # Erros HTTP 4xx/5xx: só loga resumido de vez em quando
            self._log_error(f"HTTP {r.status_code}")
        except requests.exceptions.Timeout:
            self._log_error("timeout")
        except requests.exceptions.ConnectionError:
            self._log_error("connection error")
        except Exception as e:
            self._log_error(str(e))
        return None

    def _log_error(self, msg: str):
        """Loga erros de forma resumida para não floodar o console."""
        self._error_count += 1
        agora = time.time()
        # Só imprime no console a cada 60 segundos, ou no primeiro erro
        if agora - self._last_error_log >= 60 or self._error_count == 1:
            print(f"[TELEGRAM BOT] Problema de conexão ({self._error_count}x): {msg}. "
                  f"Tentando reconectar...")
            self._last_error_log = agora
            self._error_count = 0

    def _connection_backoff(self):
        """Aguarda tempo crescente entre falhas de conexão."""
        time.sleep(self._backoff_seconds)
        self._backoff_seconds = min(self._backoff_seconds * 2, self._max_backoff)

    def _send_message(self, chat_id: str, text: str, parse_mode: str = "HTML"):
        self._api("sendMessage", {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        })

    # -- comandos -----------------------------------------------------------

    def _cmd_start(self, chat_id: str, args: List[str]) -> str:
        return (
            f"🤖 <b>✨ ANIME DOWNLOADER BOT ✨</b> 🤖\n\n"
            f"🌸 Bem-vindo! Controle seu baixador de animes pelo Telegram! 🌸\n\n"
            f"📌 <b>CONTROLE</b>\n"
            f"  ▶️ /iniciar  – Inicia monitoramento automático\n"
            f"  ⏹ /parar    – Para monitoramento\n"
            f"  🔍 /verificar – Executa verificação manual agora\n\n"
            f"📋 <b>CONSULTA</b>\n"
            f"  📊 /status   – Status do sistema\n"
            f"  📺 /animes   – Lista todos os animes\n"
            f"  🔎 /pesquisar &lt;nome&gt; – Pesquisa anime\n"
            f"  🎬 /eps &lt;id&gt; – Episódios de um anime\n"
            f"  🌟 /novos    – Novos lançamentos descobertos\n\n"
        f"🎬 <b>JELLYFIN</b>\n"
        f"  🔗 /jellyfin_mapear       – Vincular séries não mapeadas\n"
        f"  📊 /jellyfin_status       – Status do mapeamento\n"
        f"  🔄 /jellyfin_processar    – Forçar processamento agora\n"
        f"  🔍 /jellyfin_diagnostico &lt;id&gt; – Diagnóstico de mapeamento\n\n"
            f"⚙️ <b>GERENCIAMENTO</b>\n"
            f"  ❌ /eps_erro &lt;id&gt; – Episódios com erro de um anime\n"
            f"  🔄 /reprocessar &lt;id&gt; &lt;ep&gt; – Força reprocessamento\n"
            f"  👁️ /marcar_assistido &lt;id&gt; &lt;ep&gt; – Marca ep como assistido\n"
            f"  🛡️ /politica &lt;id&gt; &lt;tipo&gt; – Altera política de exclusão\n"
            f"  🗑️ /reset_anime &lt;id&gt; – Limpa dados do anime (mantém cadastro)\n"
            f"  📦 /backup – Envia o banco de dados (animes.db)\n\n"
            f"🌸 <b>DESCUBRA</b>\n"
            f"  🌟 /temporada – Animes da temporada atual (AniList)\n"
            f"  🔮 /temporada_proxima – Animes da próxima temporada (AniList)\n"
            f"  ⭐ /favoritos – Favoritos do AniList (requer OAuth)\n"
            f"  🔍 /buscar_api &lt;nome&gt; – Busca anime na API\n\n"
            f"📈 <b>INFO</b>\n"
            f"  📈 /stats    – Estatísticas gerais\n"
            f"  📝 /logs     – Últimos 10 logs\n"
            f"  📥 /ultimos  – Últimos episódios baixados\n"
            f"  ❓ /ajuda    – Mostra esta mensagem\n\n"
            f"💻 Painel web: http://localhost:5000\n"
            f"🌸 Anime Downloader Bot 🌸"
        )

    def _cmd_iniciar(self, chat_id: str, args: List[str]) -> str:
        if not self.monitor:
            return "❌ Monitor não está disponível."
        if self.monitor.esta_rodando():
            return (
                f"ℹ️ <b>Monitoramento já está em execução!</b>\n\n"
                f"🔄 Verificando a cada {DEFAULT_CHECK_INTERVAL_MINUTES} minutos.\n"
                f"⏳ Aguarde as notificações automáticas..."
            )
        self.monitor.iniciar()
        return (
            f"✅ <b>MONITORAMENTO INICIADO!</b> ✅\n\n"
            f"🤖 Bot está de olho nos seus animes!\n"
            f"🔄 Verificando a cada <b>{DEFAULT_CHECK_INTERVAL_MINUTES} minutos</b>.\n"
            f"🔔 Você receberá notificações quando encontrar novos episódios!"
        )

    def _cmd_parar(self, chat_id: str, args: List[str]) -> str:
        if not self.monitor:
            return "❌ Monitor não está disponível."
        if not self.monitor.esta_rodando():
            return (
                f"ℹ️ <b>Monitoramento já está parado!</b>\n\n"
                f"💤 O bot está dormindo. Use /iniciar para acordar!"
            )
        self.monitor.parar()
        return (
            f"🛑 <b>MONITORAMENTO PARADO!</b> 🛑\n\n"
            f"💤 O bot está dormindo agora.\n"
            f"▶️ Use /iniciar quando quiser retomar!"
        )

    def _cmd_verificar(self, chat_id: str, args: List[str]) -> str:
        if not self.monitor:
            return "❌ Monitor não está disponível."

        def _run():
            try:
                self.monitor.executar_ciclo()
            except Exception as e:
                self._send_message(chat_id, f"🚨 Erro na verificação: {e}")

        threading.Thread(target=_run, daemon=True).start()
        return (
            f"🔍 <b>VERIFICAÇÃO MANUAL INICIADA!</b> 🔍\n\n"
            f"🤖 Estou procurando novos episódios agora...\n"
            f"⏳ Isso pode levar alguns minutos.\n"
            f"🔔 Aguarde o resumo no final!"
        )

    def _cmd_status(self, chat_id: str, args: List[str]) -> str:
        if not self.monitor:
            return (
                f"📊 <b>STATUS DO ANIME DOWNLOADER</b>\n\n"
                f"🖥 Painel web: http://localhost:5000\n"
                f"⚠️ Monitor não está disponível no momento."
            )
        status = "🟢 RODANDO" if self.monitor.esta_rodando() else "🔴 PARADO"
        status_emoji = "✅" if self.monitor.esta_rodando() else "💤"
        return (
            f"📊 <b>STATUS DO ANIME DOWNLOADER</b>\n\n"
            f"🖥 Painel web: http://localhost:5000\n"
            f"{status_emoji} Monitoramento: <b>{status}</b>\n"
            f"⏱ Intervalo: <b>{DEFAULT_CHECK_INTERVAL_MINUTES} minutos</b>\n"
            f"🤖 Anime Downloader Bot"
        )

    def _cmd_animes(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        animes = self.db.get_all_animes()
        if not animes:
            return (
                f"📭 <b>Nenhum anime cadastrado!</b>\n\n"
                f"💡 Adicione animes pelo painel web:\n"
                f"http://localhost:5000"
            )
        lines = [f"📺 <b>ANIMES CADASTRADOS</b> ({len(animes)} total)\n"]
        for a in animes:
            ativo = "🟢" if a.ativo else "🔴"
            lines.append(
                f"{ativo} <b>ID {a.id}</b> – {a.nome}\n"
                f"   📊 Encontrados: {a.ultimo_episodio_encontrado} | "
                f"✅ Baixados: {a.ultimo_episodio_baixado}"
            )
        return "\n".join(lines)

    def _cmd_pesquisar(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if not args:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/pesquisar nome do anime</code>\n\n"
                f"🔎 Exemplo: <code>/pesquisar one piece</code>"
            )
        termo = " ".join(args).lower()
        animes = self.db.get_all_animes()
        resultados = [a for a in animes if termo in a.nome.lower()]
        if not resultados:
            return (
                f'🔍 <b>Sem resultados para "{termo}"</b>\n\n'
                f"💡 Tente outro nome ou veja todos com /animes"
            )
        lines = [f'🔍 <b>RESULTADOS PARA "{termo}"</b> ({len(resultados)} encontrados)\n']
        for a in resultados:
            ativo = "🟢" if a.ativo else "🔴"
            lines.append(
                f"{ativo} <b>ID {a.id}</b> – {a.nome}\n"
                f"   🌐 Site: {a.site}\n"
                f"   📁 Pasta: {a.pasta_destino or 'Padrão'}\n"
                f"   📊 Eps: {a.ultimo_episodio_encontrado} encontrados | "
                f"{a.ultimo_episodio_baixado} baixados"
            )
        return "\n".join(lines)

    def _cmd_eps(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if not args:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/eps &lt;id do anime&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/eps 1</code>"
            )
        try:
            anime_id = int(args[0])
        except ValueError:
            return (
                f"❌ <b>ID inválido!</b>\n\n"
                f"🎬 Use um número. Exemplo: <code>/eps 1</code>"
            )
        anime = self.db.get_anime(anime_id)
        if not anime:
            return (
                f"❌ <b>Anime ID {anime_id} não encontrado!</b>\n\n"
                f"📺 Veja todos com /animes"
            )
        eps = self.db.get_episodios_by_anime(anime_id)
        if not eps:
            return (
                f"📭 <b>{anime.nome}</b>\n\n"
                f"Esse anime ainda não tem episódios cadastrados.\n"
                f"🔄 Execute uma verificação com /verificar!"
            )
        lines = [
            f"🎬 <b>{anime.nome}</b>\n"
            f"📺 {len(eps)} episódio(s) cadastrado(s)\n\n"
        ]
        for e in eps[:20]:  # limita a 20 no Telegram
            status_emoji = {
                "completo": "✅", "baixando": "⏳",
                "pendente": "⏸", "erro": "❌",
            }.get(e.status_download, "❓")
            lines.append(f"{status_emoji} EP {e.numero} – {e.status_download}")
        if len(eps) > 20:
            lines.append(f"\n... e mais {len(eps)-20} episódios.")
        return "\n".join(lines)

    def _cmd_stats(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        stats = self.db.get_stats()
        return (
            f"📈 <b>ESTATÍSTICAS GERAIS</b>\n\n"
            f"🎌 <b>Animes</b>\n"
            f"   📊 Total: {stats.get('total_animes', 0)}\n"
            f"   🟢 Ativos: {stats.get('animes_ativos', 0)}\n\n"
            f"📺 <b>Episódios</b>\n"
            f"   📊 Total: {stats.get('total_episodios', 0)}\n"
            f"   ✅ Completos: {stats.get('episodios_completos', 0)}\n"
            f"   ⏳ Baixando: {stats.get('episodios_baixando', 0)}\n"
            f"   ❌ Com erro: {stats.get('episodios_erro', 0)}\n\n"
            f"🤖 Anime Downloader Bot"
        )

    def _cmd_logs(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        logs = self.db.get_logs(limit=10)
        if not logs:
            return (
                f"📭 <b>Sem logs registrados!</b>\n\n"
                f"💡 Tudo está funcionando perfeitamente! 🌟"
            )
        lines = [f"📝 <b>ÚLTIMOS 10 LOGS</b>\n\n"]
        for log in logs:
            nivel_emoji = {
                "info": "ℹ️", "warning": "⚠️", "error": "🚨", "success": "✅",
            }.get(log.nivel, "❓")
            lines.append(f"{nivel_emoji} [{log.data[:19]}]\n   {log.mensagem}\n")
        return "\n".join(lines)

    def _cmd_ultimos(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        stats = self.db.get_stats()
        ultimos = stats.get("ultimos_baixados", [])
        if not ultimos:
            return (
                f"📭 <b>Nenhum episódio baixado recentemente!</b>\n\n"
                f"💡 Execute /verificar para encontrar novos episódios!"
            )
        lines = [f"📥 <b>ÚLTIMOS EPISÓDIOS BAIXADOS</b>\n\n"]
        for ep in ultimos[:10]:
            lines.append(
                f"✅ {ep.get('anime_nome', 'Desconhecido')} – EP {ep.get('numero', '?')}\n"
                f"   🗓 {ep.get('data_download', 'N/A')[:10]}\n"
            )
        return "\n".join(lines)

    def _cmd_buscar_api(self, chat_id: str, args: List[str]) -> None:
        """Busca anime na AniList e envia cards com capa, sinopse e botões inline."""
        if not get_anilist_service:
            self._send_message(chat_id, "❌ Serviço AniList não disponível.")
            return
        if not args:
            self._send_message(chat_id, "ℹ️ <b>Como usar:</b>\n<code>/buscar_api nome do anime</code>\n\n🔎 Exemplo: <code>/buscar_api one piece</code>")
            return

        nome_busca = " ".join(args)
        self._send_message(chat_id, f"🔍 Buscando <b>{nome_busca}</b> na AniList...")

        try:
            svc = get_anilist_service()
            resultados = svc.buscar_por_nome(nome_busca, limit=5)
            if not resultados:
                self._send_message(chat_id, f'🔍 <b>Sem resultados para "{nome_busca}"</b> na AniList.')
                return

            # Envia cada resultado como foto + legenda + botões inline
            for idx, item in enumerate(resultados):
                legenda = (
                    f"📺 <b>{item['nome']}</b>\n"
                    f"🎬 {item.get('formato', 'TV')} · {item.get('ano', '?')} · {item.get('total_eps', '?')} eps\n"
                    f"⭐ Score: {item.get('score', 'N/A')}\n"
                    f"📝 {item.get('sinopse', '')[:300]}{'...' if len(item.get('sinopse', '')) > 300 else ''}\n"
                    f"🆔 AniList: <code>{item['id_anilist']}</code>"
                )

                # Botões inline: Adicionar, Favoritar (placeholder), Próximo
                botoes = []
                # Botão "Adicionar ao Downloader" — envia callback_data (não implementado ainda, então usa link pro web)
                # Como callback requer handler extra, vamos enviar link direto para o form com query params
                url_web = f"http://{FLASK_HOST}:{FLASK_PORT}/animes/novo?nome={requests.utils.quote(item['nome'])}&id_anilist={item['id_anilist']}&sinopse={requests.utils.quote(item.get('sinopse', ''))}&ano={item.get('ano', 0)}&total_eps={item.get('total_eps', 0)}&generos={requests.utils.quote(','.join(item.get('generos', [])))}&capa_url={requests.utils.quote(item.get('capa_url', ''))}"
                botoes.append([{
                    "text": "➕ Adicionar ao Downloader",
                    "url": url_web
                }])
                if idx < len(resultados) - 1:
                    botoes.append([{
                        "text": "⏭ Próximo resultado",
                        "callback_data": "noop"
                    }])

                capa_url = item.get('capa_url', '')
                if capa_url:
                    self._send_photo_url(chat_id, capa_url, legenda, botoes)
                else:
                    self._send_message_botoes(chat_id, legenda, botoes=botoes)
        except Exception as e:
            import traceback
            print(f"[TELEGRAM] Erro /buscar_api: {e}\n{traceback.format_exc()}")
            self._send_message(chat_id, f"🚨 Erro ao buscar na API: {e}")

    def _send_photo_url(self, chat_id: str, photo_url: str, caption: str, reply_markup=None):
        """Envia uma foto via URL com legenda e botões inline opcionais."""
        payload = {
            "chat_id": chat_id,
            "photo": photo_url,
            "caption": caption,
            "parse_mode": "HTML",
        }
        if reply_markup:
            payload["reply_markup"] = {"inline_keyboard": reply_markup}
        self._api("sendPhoto", payload)

    def _send_message_botoes(self, chat_id: str, text: str, parse_mode: str = "HTML", botoes=None):
        """Envia mensagem de texto, opcionalmente com botões inline."""
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if botoes:
            payload["reply_markup"] = {"inline_keyboard": botoes}
        self._api("sendMessage", payload)

    def _cmd_novos(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        lancamentos = self.db.get_novos_lancamentos(ignorados=False, limit=20)
        if not lancamentos:
            return (
                f"📭 <b>Nenhum novo lançamento pendente!</b>\n\n"
                f"💡 O discovery roda a cada ciclo do monitor.\n"
                f"🔄 Aguarde a próxima verificação ou execute /verificar."
            )
        lines = [f"🌟 <b>NOVOS LANÇAMENTOS</b> ({len(lancamentos)} pendentes)\n\n"]
        for idx, l in enumerate(lancamentos, 1):
            tipo_str = "🎬 Filme" if l.get("tipo") == "filme" else f"📺 EP {l.get('episodio', '??')}"
            dub = l.get("dub_leg", "")
            dub_str = f" [{dub}]" if dub else ""
            lines.append(
                f"{idx}. <b>{l['nome']}</b>{dub_str}\n"
                f"   {tipo_str}\n"
                f"   🔗 {l['url_topanimes']}\n"
            )
        lines.append(
            f"\n💡 Para adicionar, acesse o painel web:\n"
            f"http://{FLASK_HOST}:{FLASK_PORT}/novos"
        )
        return "\n".join(lines)

    # ---- FASE 3: Comandos Avançados ----

    def _cmd_jellyfin_mapear(self, chat_id: str, args: List[str]) -> str:
        if not JellyfinService:
            return "❌ Serviço Jellyfin não disponível."
        if not self.db:
            return "❌ Banco de dados não disponível."
        jf = JellyfinService(self.db)
        if not jf.ativo:
            return "❌ Integração Jellyfin não está ativa ou configurada."

        mapeamento = jf.get_mapeamento_series()
        if not mapeamento.get('ok'):
            return f"❌ Erro: {mapeamento.get('erro', 'Desconhecido')}"

        nao_mapeados = mapeamento.get('nao_mapeados', [])
        if not nao_mapeados:
            return (
                f"✅ <b>TODAS AS SÉRIES MAPEADAS!</b>\n\n"
                f"📊 Total de séries no Jellyfin: {mapeamento.get('total_series', 0)}\n"
                f"🎉 Nenhuma série pendente de vinculação."
            )

        # Pega os 5 primeiros não mapeados
        chunk = nao_mapeados[:5]
        animes = self.db.get_all_animes(ativos_only=False)

        lines = [
            f"🎬 <b>JELLYFIN – SÉRIES NÃO MAPEADAS</b>\n",
            f"📊 {len(nao_mapeados)} pendentes (mostrando 5)\n",
            f"💡 Responda com o número da série + número do anime para vincular.",
            f"💡 Exemplo: <code>1 3</code> vincula série 1 ao anime ID 3\n",
            f"💡 Responda <code>0</code> para pular a série atual.\n",
        ]

        state = {
            'mode': 'jellyfin_mapear',
            'series': {},
            'animes': [{'id': a.id, 'nome': a.nome} for a in animes]
        }

        for idx, serie in enumerate(chunk, 1):
            state['series'][str(idx)] = serie
            lines.append(
                f"{idx}. <b>{serie['nome']}</b>\n"
                f"   📺 Eps: {serie.get('total_episodios', 0)} | "
                f"👁️ Assistidos: {len(serie.get('episodios_assistidos', []))}\n"
            )

        lines.append(
            f"\n📋 <b>ANIMES DISPONÍVEIS</b>\n"
        )
        for a in animes[:15]:
            lines.append(f"   <b>ID {a.id}</b> – {a.nome}")
        if len(animes) > 15:
            lines.append(f"   ... e mais {len(animes)-15}")

        self._user_states[chat_id] = state
        return "\n".join(lines)

    def _cmd_jellyfin_status(self, chat_id: str, args: List[str]) -> str:
        if not JellyfinService:
            return "❌ Serviço Jellyfin não disponível."
        if not self.db:
            return "❌ Banco de dados não disponível."
        jf = JellyfinService(self.db)
        if not jf.ativo:
            return "❌ Integração Jellyfin não está ativa."

        mapeamento = jf.get_mapeamento_series()
        if not mapeamento.get('ok'):
            return f"❌ Erro: {mapeamento.get('erro', 'Desconhecido')}"

        total = mapeamento.get('total_series', 0)
        mapeados = mapeamento.get('mapeados', [])
        nao_mapeados = mapeamento.get('nao_mapeados', [])
        com_assistidos = mapeamento.get('com_assistidos_nao_mapeados', [])

        lines = [
            f"🎬 <b>JELLYFIN STATUS</b>\n\n",
            f"📊 Total séries: <b>{total}</b>\n",
            f"✅ Mapeadas: <b>{len(mapeados)}</b>\n",
            f"❌ Não mapeadas: <b>{len(nao_mapeados)}</b>\n",
            f"⚠️ Não mapeadas com assistidos: <b>{len(com_assistidos)}</b>\n\n",
        ]

        for m in mapeados[:10]:
            anime_info = m.get('anime', {})
            politica = anime_info.get('politica_exclusao', 'N/A')
            lines.append(
                f"📺 <b>{m['nome']}</b> → ID {anime_info.get('id', '?')}\n"
                f"   ⚙️ Política: {politica}"
            )
        if len(mapeados) > 10:
            lines.append(f"\n... e mais {len(mapeados)-10} mapeados.")

        return "\n".join(lines)

    def _cmd_jellyfin_processar(self, chat_id: str, args: List[str]) -> str:
        if not JellyfinService:
            return "❌ Serviço Jellyfin não disponível."
        if not self.db:
            return "❌ Banco de dados não disponível."
        jf = JellyfinService(self.db)
        if not jf.ativo:
            return "❌ Integração Jellyfin não está ativa ou configurada."

        self._send_message(chat_id, "🔄 <b>Processando Jellyfin...</b>\n\n⏳ Isso pode levar alguns minutos...")

        try:
            resultado = jf.processar_todos()
            if not resultado.get('ok'):
                return f"❌ Erro ao processar: {resultado.get('error', 'Desconhecido')}"

            res = resultado.get('resultados', [])
            processados = [r for r in res if r.get('processado')]
            com_erro = [r for r in res if r.get('error')]
            sem_assistido = [r for r in res if r.get('motivo') == 'nenhum_assistido']

            lines = [
                f"✅ <b>JELLYFIN PROCESSADO!</b>\n\n",
                f"📊 Animes verificados: <b>{len(res)}</b>\n",
                f"✅ Com ação: <b>{len(processados)}</b>\n",
                f"😴 Sem assistidos: <b>{len(sem_assistido)}</b>\n",
                f"❌ Com erro: <b>{len(com_erro)}</b>\n\n",
            ]

            for r in res[:10]:
                emoji = "✅" if r.get('processado') else "😴" if r.get('motivo') == 'nenhum_assistido' else "❌"
                lines.append(
                    f"{emoji} <b>{r.get('anime', 'Desconhecido')}</b>\n"
                    f"   🎬 Assistidos: {len(r.get('assistidos', []))} | Processados: {r.get('processados', 0)}"
                )
                if r.get('error'):
                    lines.append(f"   ⚠️ {r['error'][:100]}")
            if len(res) > 10:
                lines.append(f"\n... e mais {len(res)-10} animes.")

            return "\n".join(lines)
        except Exception as e:
            import traceback
            print(f"[TELEGRAM] Erro /jellyfin_processar: {e}\n{traceback.format_exc()}")
            return f"🚨 Erro ao processar Jellyfin: {e}"

    def _cmd_jellyfin_diagnostico(self, chat_id: str, args: List[str]) -> str:
        if not JellyfinService:
            return "❌ Serviço Jellyfin não disponível."
        if not self.db:
            return "❌ Banco de dados não disponível."
        if not args:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/jellyfin_diagnostico &lt;id_anime&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/jellyfin_diagnostico 3</code>"
            )
        try:
            anime_id = int(args[0])
        except ValueError:
            return "❌ ID do anime deve ser um número inteiro."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        jf = JellyfinService(self.db)
        if not jf.ativo:
            return "❌ Integração Jellyfin não está ativa ou configurada."

        try:
            diag = jf.diagnosticar_anime(anime)
            if not diag.get('ok'):
                return f"❌ Erro: {diag.get('erro', 'Desconhecido')}"

            lines = [
                f"🔍 <b>JELLYFIN DIAGNÓSTICO</b>\n\n",
                f"📺 <b>{anime.nome}</b>\n",
                f"🆔 Jellyfin ID salvo: <code>{diag.get('jellyfin_id_salvo') or 'N/A'}</code>\n",
                f"📁 Pasta destino: <code>{diag.get('pasta_destino', 'N/A')}</code>\n\n",
            ]

            if diag.get('serie_encontrada'):
                lines.append(
                    f"✅ <b>Série encontrada!</b>\n"
                    f"   📺 {diag.get('serie_nome')}\n"
                    f"   🆔 <code>{diag.get('serie_id')}</code>\n"
                    f"   📊 Total eps: {diag.get('total_episodios', 0)}\n"
                    f"   👁️ Assistidos: {len(diag.get('episodios_assistidos', []))}\n\n"
                )
                # Arquivos na pasta
                arquivos = diag.get('arquivos_na_pasta', [])
                if arquivos:
                    lines.append(f"📁 Arquivos na pasta ({len(arquivos)}):\n")
                    for arq in arquivos[:15]:
                        lines.append(f"   • {arq}")
                    if len(arquivos) > 15:
                        lines.append(f"   ... e mais {len(arquivos)-15}")
                    lines.append("")
                else:
                    lines.append(f"📁 Nenhum arquivo encontrado na pasta.\n\n")

                # Arquivos de eps assistidos
                arquivos_eps = diag.get('arquivos_encontrados', [])
                if arquivos_eps:
                    encontrados = sum(1 for a in arquivos_eps if a.get('existe'))
                    lines.append(f"🎬 Episódios assistidos – arquivos encontrados: {encontrados}/{len(arquivos_eps)}\n\n")
            else:
                lines.append(f"❌ <b>Série NÃO encontrada</b>\n\n")
                candidatos = diag.get('top_candidatos', [])
                if candidatos:
                    lines.append(f"🔎 Top candidatos (fuzzy match):\n")
                    for c in candidatos[:10]:
                        score_pct = int(c.get('score', 0) * 100)
                        lines.append(f"   {score_pct}% – <b>{c.get('nome')}</b> (<code>{c.get('id')}</code>)")
                    lines.append("")
                # Arquivos na pasta mesmo se não achou série
                arquivos = diag.get('arquivos_na_pasta', [])
                if arquivos:
                    lines.append(f"📁 Arquivos na pasta ({len(arquivos)}):\n")
                    for arq in arquivos[:15]:
                        lines.append(f"   • {arq}")
                    if len(arquivos) > 15:
                        lines.append(f"   ... e mais {len(arquivos)-15}")
                    lines.append("")
                else:
                    lines.append(f"📁 Nenhum arquivo encontrado na pasta.\n\n")

            lines.append(f"⚙️ Política de exclusão: <b>{anime.politica_exclusao or 'penultimo'}</b>")
            return "\n".join(lines)
        except Exception as e:
            import traceback
            print(f"[TELEGRAM] Erro /jellyfin_diagnostico: {e}\n{traceback.format_exc()}")
            return f"🚨 Erro no diagnóstico: {e}"

    def _cmd_marcar_assistido(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if len(args) < 2:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/marcar_assistido &lt;id_anime&gt; &lt;episodio&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/marcar_assistido 5 12</code>"
            )
        try:
            anime_id = int(args[0])
            ep_numero = int(args[1])
        except ValueError:
            return "❌ ID do anime e número do episódio devem ser números inteiros."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        ep = self.db.get_episodio_by_numero(anime_id, ep_numero)
        if not ep:
            return f"❌ Episódio {ep_numero} do anime '{anime.nome}' não encontrado."

        self.db.set_episodio_assistido(ep.id, True)
        # Sincroniza com Jellyfin se possível
        if JellyfinService:
            try:
                jf = JellyfinService(self.db)
                ep_numero_jellyfin = ep.numero + (anime.episodio_inicial - 1)
                jf.marcar_assistido_jellyfin(anime, ep_numero_jellyfin, True)
            except Exception as e:
                pass  # Não falha se Jellyfin der erro

        return (
            f"👁️ <b>EPISÓDIO MARCADO COMO ASSISTIDO!</b>\n\n"
            f"📺 <b>{anime.nome}</b> – EP {ep_numero}\n"
            f"✅ Status atualizado no banco."
        )

    def _cmd_eps_erro(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if not args:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/eps_erro &lt;id_anime&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/eps_erro 3</code>"
            )
        try:
            anime_id = int(args[0])
        except ValueError:
            return "❌ ID do anime deve ser um número inteiro."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        eps = self.db.get_episodios_by_anime(anime_id, status='erro')
        if not eps:
            return (
                f"✅ <b>{anime.nome}</b>\n\n"
                f"Nenhum episódio com erro encontrado."
            )

        lines = [
            f"❌ <b>EPISÓDIOS COM ERRO – {anime.nome}</b>\n",
            f"📊 Total: {len(eps)}\n\n",
        ]
        for ep in eps:
            lines.append(
                f"EP {ep.numero} – {ep.titulo or 'Sem título'}\n"
                f"   📝 {ep.erro_msg[:200] if ep.erro_msg else 'Erro desconhecido'}\n"
                f"   💡 Use /reprocessar {anime_id} {ep.numero} para tentar novamente.\n"
            )
        return "\n".join(lines)

    def _cmd_reprocessar(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if len(args) < 2:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/reprocessar &lt;id_anime&gt; &lt;episodio&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/reprocessar 3 8</code>"
            )
        try:
            anime_id = int(args[0])
            ep_numero = int(args[1])
        except ValueError:
            return "❌ ID do anime e número do episódio devem ser números inteiros."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        ep = self.db.get_episodio_by_numero(anime_id, ep_numero)
        if not ep:
            return f"❌ Episódio {ep_numero} do anime '{anime.nome}' não encontrado."

        # Reseta status para pendente e limpa erro
        self.db.update_episodio_status(ep.id, 'pendente', erro_msg='')
        self.db.add_log(f"Episódio {ep_numero} resetado para pendente via Telegram", 'info', anime_id)

        return (
            f"🔄 <b>EPISÓDIO REPROCESSADO!</b>\n\n"
            f"📺 <b>{anime.nome}</b> – EP {ep_numero}\n"
            f"⏳ Status alterado para <b>PENDENTE</b>.\n"
            f"🤖 O monitor tentará baixar novamente no próximo ciclo."
        )

    def _cmd_temporada(self, chat_id: str, args: List[str]) -> str:
        if not get_anilist_service:
            return "❌ Serviço AniList não disponível."

        try:
            svc = get_anilist_service()
            resultados = svc.buscar_temporada_atual(limit=50)
            if not resultados:
                return "📭 Nenhum anime encontrado para a temporada atual."

            return self._enviar_pagina_temporada(chat_id, resultados, pagina=0, modo='temporada_atual')
        except Exception as e:
            return f"🚨 Erro ao buscar temporada: {e}"

    def _cmd_temporada_proxima(self, chat_id: str, args: List[str]) -> str:
        if not get_anilist_service:
            return "❌ Serviço AniList não disponível."

        try:
            svc = get_anilist_service()
            resultados = svc.buscar_temporada_proxima(limit=50)
            if not resultados:
                return "📭 Nenhum anime encontrado para a próxima temporada."

            return self._enviar_pagina_temporada(chat_id, resultados, pagina=0, modo='temporada_proxima')
        except Exception as e:
            return f"🚨 Erro ao buscar próxima temporada: {e}"

    def _enviar_pagina_temporada(self, chat_id: str, resultados: List[Dict], pagina: int, modo: str) -> str:
        """Envia uma página de resultados da temporada (5 itens por página)."""
        POR_PAGINA = 5
        total = len(resultados)
        inicio = pagina * POR_PAGINA
        fim = inicio + POR_PAGINA
        pagina_items = resultados[inicio:fim]

        if not pagina_items:
            return "📭 Não há mais animes nesta página."

        lines = [
            f"🌸 <b>ANIMES {'DA TEMPORADA ATUAL' if modo == 'temporada_atual' else 'DA PRÓXIMA TEMPORADA'}</b>\n",
            f"📊 {total} encontrados (página {pagina + 1} de {((total - 1) // POR_PAGINA) + 1})\n\n",
        ]

        state = {
            'mode': 'temporada_pagina',
            'animes': {},
            'resultados': resultados,
            'pagina': pagina,
            'modo': modo
        }

        for idx, item in enumerate(pagina_items, 1):
            num_global = inicio + idx
            state['animes'][str(num_global)] = item
            lines.append(
                f"{num_global}. <b>{item['nome']}</b>\n"
                f"   🎬 {item.get('formato', 'TV')} · {item.get('ano', '?')} · {item.get('total_eps', '?')} eps\n"
                f"   ⭐ Score: {item.get('score', 'N/A')}\n"
                f"   📝 {item.get('sinopse', '')[:120]}{'...' if len(item.get('sinopse', '')) > 120 else ''}\n"
            )

        lines.append(
            f"\n💡 Responda com o número do anime para adicionar ao downloader.\n"
            f"💡 Exemplo: <code>{inicio + 1}</code> para adicionar o primeiro da página.\n"
        )
        if pagina > 0:
            lines.append(f"💡 Responda <code>0</code> para voltar à página anterior.\n")
        if fim < total:
            lines.append(f"💡 Responda <code>00</code> para ver a próxima página.\n")

        self._user_states[chat_id] = state
        return "\n".join(lines)

    def _cmd_favoritos(self, chat_id: str, args: List[str]) -> str:
        if not get_anilist_service:
            return "❌ Serviço AniList não disponível."
        if not self.db:
            return "❌ Banco de dados não disponível."

        access_token = self.db.get_config('anilist_access_token', '').strip()
        if not access_token:
            return (
                f"⭐ <b>FAVORITOS</b>\n\n"
                f"📭 Você ainda não autorizou o AniList.\n"
                f"💡 Acesse o painel web para configurar: http://{FLASK_HOST}:{FLASK_PORT}\n\n"
                f"🌸 Use /temporada para ver animes da temporada atual!"
            )

        try:
            svc = get_anilist_service()
            favoritos = svc.buscar_favoritos(access_token, limit=50)
            if not favoritos:
                return (
                    f"⭐ <b>FAVORITOS ANILIST</b>\n\n"
                    f"📭 Nenhum anime encontrado na sua lista.\n"
                    f"💡 Adicione animes à sua lista no AniList para vê-los aqui."
                )

            lines = [
                f"⭐ <b>FAVORITOS ANILIST</b>\n",
                f"📊 {len(favoritos)} anime(s) na lista\n\n",
            ]

            state = {
                'mode': 'favoritos',
                'animes': {}
            }

            for idx, item in enumerate(favoritos[:20], 1):
                state['animes'][str(idx)] = item
                progresso = item.get('progresso_usuario', 0)
                total_eps = item.get('total_eps', 0) or '?'
                lista = item.get('lista_nome', '')
                lines.append(
                    f"{idx}. <b>{item['nome']}</b>\n"
                    f"   🎬 {item.get('formato', 'TV')} · {item.get('ano', '?')} · {total_eps} eps\n"
                    f"   ⭐ Score: {item.get('score', 'N/A')} | 📺 Progresso: {progresso}/{total_eps}\n"
                    f"   📝 {item.get('sinopse', '')[:100]}{'...' if len(item.get('sinopse', '')) > 100 else ''}\n"
                )

            if len(favoritos) > 20:
                lines.append(f"\n... e mais {len(favoritos) - 20} anime(s).\n")

            lines.append(
                f"\n💡 Responda com o número do anime para adicionar ao downloader.\n"
                f"💡 Exemplo: <code>1</code> para adicionar o primeiro anime."
            )

            self._user_states[chat_id] = state
            return "\n".join(lines)
        except Exception as e:
            return f"🚨 Erro ao buscar favoritos: {e}"

    def _cmd_politica(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if len(args) < 2:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/politica &lt;id_anime&gt; &lt;penultimo|ultimo|arquivar&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/politica 3 penultimo</code>"
            )
        try:
            anime_id = int(args[0])
        except ValueError:
            return "❌ ID do anime deve ser um número inteiro."

        politica = args[1].lower()
        if politica not in (POLITICA_PENULTIMO, POLITICA_ULTIMO, POLITICA_ARQUIVAR):
            return f"❌ Política inválida. Use: penultimo, ultimo ou arquivar."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        anime.politica_exclusao = politica
        self.db.update_anime(anime)
        self.db.add_log(f"Política alterada para '{politica}' via Telegram", 'info', anime_id)

        politica_nome = {
            POLITICA_PENULTIMO: 'Penúltimo (mantém último e penúltimo)',
            POLITICA_ULTIMO: 'Último (mantém apenas o último)',
            POLITICA_ARQUIVAR: 'Arquivar (não exclui, move para pasta de arquivo)'
        }.get(politica, politica)

        return (
            f"⚙️ <b>POLÍTICA ATUALIZADA!</b>\n\n"
            f"📺 <b>{anime.nome}</b>\n"
            f"🛡️ Nova política: <b>{politica_nome}</b>"
        )

    def _cmd_backup(self, chat_id: str, args: List[str]) -> str:
        if not os.path.isfile(DATABASE_PATH):
            return f"❌ Banco de dados não encontrado em {DATABASE_PATH}"

        try:
            url = f"{self.base_url}/sendDocument"
            with open(DATABASE_PATH, "rb") as f:
                files = {"document": f}
                data = {
                    "chat_id": chat_id,
                    "caption": "📦 Backup do banco de dados (animes.db)",
                    "parse_mode": "HTML",
                }
                r = requests.post(url, data=data, files=files, timeout=60)
            if r.status_code == 200:
                return None  # Mensagem já enviada como documento
            else:
                return f"❌ Erro ao enviar documento: HTTP {r.status_code}"
        except Exception as e:
            return f"❌ Erro ao enviar backup: {e}"

    def _cmd_reset_anime(self, chat_id: str, args: List[str]) -> str:
        if not self.db:
            return "❌ Banco de dados não disponível."
        if not args:
            return (
                f"ℹ️ <b>Como usar:</b>\n"
                f"<code>/reset_anime &lt;id_anime&gt;</code>\n\n"
                f"🎬 Exemplo: <code>/reset_anime 5</code>\n"
                f"⚠️ Isso apaga todos os episódios (exceto assistidos) e logs do anime!"
            )
        try:
            anime_id = int(args[0])
        except ValueError:
            return "❌ ID do anime deve ser um número inteiro."

        anime = self.db.get_anime(anime_id)
        if not anime:
            return f"❌ Anime ID {anime_id} não encontrado."

        self.db.reset_anime_data(anime_id)
        self.db.add_log(f"Anime resetado via Telegram (dados limpos, cadastro mantido)", 'warning', anime_id)

        return (
            f"🗑️ <b>ANIME RESETADO!</b>\n\n"
            f"📺 <b>{anime.nome}</b>\n"
            f"✅ Todos os episódios não assistidos e logs foram removidos.\n"
            f"🛡️ Episódios assistidos foram preservados.\n"
            f"🔄 O monitor recomeçará do zero para este anime."
        )

    # -- roteamento de comandos ---------------------------------------------

    _COMANDOS = {
        "/start": _cmd_start,
        "/ajuda": _cmd_start,
        "/help": _cmd_start,
        "/iniciar": _cmd_iniciar,
        "/parar": _cmd_parar,
        "/verificar": _cmd_verificar,
        "/status": _cmd_status,
        "/animes": _cmd_animes,
        "/pesquisar": _cmd_pesquisar,
        "/eps": _cmd_eps,
        "/stats": _cmd_stats,
        "/logs": _cmd_logs,
        "/ultimos": _cmd_ultimos,
        "/buscar_api": _cmd_buscar_api,
        "/novos": _cmd_novos,
        "/jellyfin_mapear": _cmd_jellyfin_mapear,
        "/jellyfin_status": _cmd_jellyfin_status,
        "/jellyfin_processar": _cmd_jellyfin_processar,
        "/jellyfin_diagnostico": _cmd_jellyfin_diagnostico,
        "/marcar_assistido": _cmd_marcar_assistido,
        "/eps_erro": _cmd_eps_erro,
        "/reprocessar": _cmd_reprocessar,
        "/temporada": _cmd_temporada,
        "/temporada_proxima": _cmd_temporada_proxima,
        "/favoritos": _cmd_favoritos,
        "/politica": _cmd_politica,
        "/backup": _cmd_backup,
        "/reset_anime": _cmd_reset_anime,
    }

    def _processar_update(self, update: dict):
        # Callback query (botões inline)
        callback = update.get("callback_query")
        if callback:
            self._processar_callback(callback)
            return

        message = update.get("message") or update.get("edited_message")
        if not message:
            return
        chat = message.get("chat", {})
        chat_id = str(chat.get("id"))
        text = message.get("text", "")
        if not text:
            return

        # Atualiza last_update_id para não reprocessar
        self._last_update_id = max(self._last_update_id, update.get("update_id", 0))

        # Só responde se for do chat_id autorizado ou se não houver chat_id configurado
        if self.chat_id and self.chat_id != chat_id:
            self._send_message(chat_id, "🚫 Não autorizado.")
            return

        # Verifica estado interativo (resposta numérica para menus)
        state = self._user_states.get(chat_id)
        if state and text.strip().isdigit():
            resposta = self._processar_estado_interativo(chat_id, text.strip(), state)
            if resposta is not None:
                self._send_message(chat_id, resposta)
            return

        partes = text.strip().split()
        comando = partes[0].lower().split("@")[0]  # remove @nome_do_bot
        args = partes[1:]

        handler = self._COMANDOS.get(comando)
        if handler:
            try:
                resposta = handler(self, chat_id, args)
            except Exception as e:
                resposta = f"🚨 Erro ao processar comando: {e}"
            if resposta:
                self._send_message(chat_id, resposta)
        else:
            # Comando desconhecido
            self._send_message(chat_id,
                f'❓ Comando "{comando}" não reconhecido!\n\n'
                f"🌸 Use /ajuda para ver a lista de comandos disponíveis.")

    def _processar_estado_interativo(self, chat_id: str, resposta_texto: str, state: Dict) -> Optional[str]:
        """Processa respostas numéricas quando o usuário está em um menu interativo."""
        modo = state.get('mode')

        if modo == 'jellyfin_mapear':
            # Formato esperado: "1 3" (série 1, anime id 3) ou "0" para pular
            partes = resposta_texto.split()
            if len(partes) < 1:
                return "ℹ️ Responda com o número da série e o ID do anime (ex: 1 3) ou 0 para pular."
            serie_num = partes[0]
            if serie_num == '0':
                self._user_states.pop(chat_id, None)
                return "⏭ Série pulada. Use /jellyfin_mapear para continuar."

            serie_info = state.get('series', {}).get(serie_num)
            if not serie_info:
                return f"❌ Série número {serie_num} não encontrada no menu atual. Use /jellyfin_mapear novamente."

            if len(partes) < 2:
                return "ℹ️ Informe também o ID do anime. Exemplo: <code>1 3</code>"

            try:
                anime_id = int(partes[1])
            except ValueError:
                return "❌ O ID do anime deve ser um número."

            anime = self.db.get_anime(anime_id)
            if not anime:
                return f"❌ Anime ID {anime_id} não encontrado."

            jellyfin_id = serie_info.get('jellyfin_id')
            if not jellyfin_id:
                return "❌ Série sem jellyfin_id."

            # Vincula
            if JellyfinService:
                try:
                    jf = JellyfinService(self.db)
                    resultado = jf.vincular_serie(jellyfin_id, anime_id)
                    if resultado.get('ok'):
                        self._user_states.pop(chat_id, None)
                        return (
                            f"✅ <b>VINCULADO!</b>\n\n"
                            f"📺 <b>{anime.nome}</b> → {serie_info['nome']}\n"
                            f"🎬 Use /jellyfin_mapear para vincular mais."
                        )
                    else:
                        return f"❌ Erro ao vincular: {resultado.get('erro', 'Desconhecido')}"
                except Exception as e:
                    return f"🚨 Erro ao vincular: {e}"
            else:
                return "❌ Serviço Jellyfin não disponível."

        elif modo == 'temporada':
            # Usuário respondeu número do anime da temporada para adicionar (modo antigo, fallback)
            anime_num = resposta_texto.strip()
            item = state.get('animes', {}).get(anime_num)
            if not item:
                return f"❌ Anime número {anime_num} não encontrado. Use /temporada novamente."
            self._user_states.pop(chat_id, None)
            return self._gerar_link_cadastro(item)

        elif modo == 'temporada_pagina':
            resultados = state.get('resultados', [])
            pagina = state.get('pagina', 0)
            resposta = resposta_texto.strip()

            if resposta == '00':
                # Próxima página
                return self._enviar_pagina_temporada(chat_id, resultados, pagina + 1, state.get('modo', 'temporada_atual'))
            elif resposta == '0':
                # Página anterior
                if pagina <= 0:
                    return "ℹ️ Você já está na primeira página."
                return self._enviar_pagina_temporada(chat_id, resultados, pagina - 1, state.get('modo', 'temporada_atual'))
            else:
                # Seleção de anime
                item = state.get('animes', {}).get(resposta)
                if not item:
                    return f"❌ Anime número {resposta} não encontrado nesta página. Use /temporada novamente."
                self._user_states.pop(chat_id, None)
                return self._gerar_link_cadastro(item)

        elif modo == 'favoritos':
            anime_num = resposta_texto.strip()
            item = state.get('animes', {}).get(anime_num)
            if not item:
                return f"❌ Anime número {anime_num} não encontrado. Use /favoritos novamente."
            self._user_states.pop(chat_id, None)
            return self._gerar_link_cadastro(item)

        return None

    def _gerar_link_cadastro(self, item: Dict) -> str:
        """Gera mensagem com link direto para o formulário de cadastro preenchido."""
        url_web = (
            f"http://{FLASK_HOST}:{FLASK_PORT}/animes/novo?"
            f"nome={requests.utils.quote(item['nome'])}&"
            f"id_anilist={item['id_anilist']}&"
            f"sinopse={requests.utils.quote(item.get('sinopse', ''))}&"
            f"ano={item.get('ano', 0)}&"
            f"total_eps={item.get('total_eps', 0)}&"
            f"generos={requests.utils.quote(','.join(item.get('generos', [])))}&"
            f"capa_url={requests.utils.quote(item.get('capa_url', ''))}"
        )
        return (
            f"✅ <b>{item['nome']}</b> selecionado!\n\n"
            f"🔗 <a href='{url_web}'>Clique aqui para abrir o formulário de cadastro</a>\n\n"
            f"💡 Complete o cadastro informando a URL do anime e a pasta de destino."
        )

    def _processar_callback(self, callback: dict):
        """Processa callback queries de botões inline."""
        data = callback.get("data", "")
        chat_id = str(callback.get("message", {}).get("chat", {}).get("id", ""))
        message_id = callback.get("message", {}).get("message_id")

        # Atualiza last_update_id
        self._last_update_id = max(self._last_update_id, callback.get("update_id", 0))

        # Responde ao callback para remover o "carregando"
        self._api("answerCallbackQuery", {"callback_query_id": callback.get("id"), "text": "Processando..."})

        if not data or not chat_id:
            return

        if data.startswith("ignorar_lancamento:"):
            try:
                _, nome, episodio, dub_leg = data.split(":", 3)
                if self.db:
                    # Encontra o lancamento pelo nome+episodio+dub_leg
                    lancamentos = self.db.get_novos_lancamentos(ignorados=True, limit=1000)
                    alvo = None
                    for l in lancamentos:
                        if l["nome"] == nome and l["episodio"] == episodio and l.get("dub_leg", "") == dub_leg:
                            alvo = l
                            break
                    if alvo and not alvo.get("ignorado") and not alvo.get("adicionado_como_anime_id"):
                        self.db.ignorar_novo_lancamento(alvo["id"])
                        self._api("editMessageText", {
                            "chat_id": chat_id,
                            "message_id": message_id,
                            "text": f"🗑 <b>{nome}</b> foi ignorado.\n\n💡 Use /novos para ver pendentes.",
                            "parse_mode": "HTML"
                        })
                        return
                self._api("editMessageText", {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "text": f"⚠️ Não foi possível ignorar <b>{nome}</b>. Já processado ou não encontrado.",
                    "parse_mode": "HTML"
                })
            except Exception as e:
                print(f"[TELEGRAM] Erro callback ignorar: {e}")
        elif data.startswith("ver_sinopse:"):
            try:
                _, nome = data.split(":", 1)
                sinopse = ""
                if get_anilist_service:
                    svc = get_anilist_service()
                    res = svc.buscar_por_nome(nome, limit=1)
                    if res:
                        sinopse = res[0].get("sinopse", "")
                if not sinopse:
                    sinopse = "Sinopse não encontrada."
                self._api("editMessageCaption", {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "caption": f"📝 <b>Sinopse:</b> {sinopse[:800]}",
                    "parse_mode": "HTML"
                })
            except Exception as e:
                print(f"[TELEGRAM] Erro callback sinopse: {e}")

    # -- polling loop -------------------------------------------------------

    def _loop(self):
        print("[TELEGRAM BOT] Polling iniciado.")
        while not self._stop_event.is_set():
            try:
                resp = self._api("getUpdates", {
                    "offset": self._last_update_id + 1,
                    "limit": 10,
                    "timeout": 30,
                }, timeout=40)
                if not resp or not resp.get("ok"):
                    self._connection_backoff()
                    continue
                for upd in resp.get("result", []):
                    self._processar_update(upd)
            except Exception as e:
                self._log_error(str(e))
            time.sleep(1)
        print("[TELEGRAM BOT] Polling encerrado.")

    # -- controle público ---------------------------------------------------

    def iniciar(self, db=None, monitor=None) -> bool:
        if self._running:
            print("[TELEGRAM BOT] Já está rodando.")
            return False
        if db:
            self.db = db
        if monitor:
            self.monitor = monitor
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        print("[TELEGRAM BOT] Iniciado.")
        return True

    def parar(self):
        if not self._running:
            return
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._running = False
        print("[TELEGRAM BOT] Parado.")

    def esta_rodando(self) -> bool:
        return self._running


# ---------------------------------------------------------------------------
# Singleton / helpers
# ---------------------------------------------------------------------------

_telegram_notificador: Optional[TelegramNotificador] = None
_telegram_bot: Optional[TelegramBot] = None


def get_notificador() -> TelegramNotificador:
    global _telegram_notificador
    if _telegram_notificador is None:
        _telegram_notificador = TelegramNotificador()
        if not _telegram_notificador.token:
            print("[TELEGRAM] Aviso: Notificador criado, mas TELEGRAM_TOKEN está vazio. Notificações não serão enviadas.")
    return _telegram_notificador


def get_bot() -> TelegramBot:
    global _telegram_bot
    if _telegram_bot is None:
        _telegram_bot = TelegramBot()
        if not _telegram_bot.token:
            print("[TELEGRAM] Aviso: Bot criado, mas TELEGRAM_TOKEN está vazio. O bot não funcionará.")
    return _telegram_bot


def iniciar_bot(db=None, monitor=None) -> bool:
    if not TELEGRAM_BOT_ATIVO:
        print("[TELEGRAM] Bot desativado em configurações (TELEGRAM_BOT_ATIVO = False).")
        return False
    bot = get_bot()
    if not bot.token:
        print("[TELEGRAM] Bot não iniciado: TELEGRAM_TOKEN não configurado. Defina a variável de ambiente TELEGRAM_TOKEN no arquivo de serviço.")
        return False
    return bot.iniciar(db, monitor)


def parar_bot():
    bot = get_bot()
    if bot.esta_rodando():
        bot.parar()
