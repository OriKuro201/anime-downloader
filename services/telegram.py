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
)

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
            f"  🎬 /eps &lt;id&gt; – Episódios de um anime\n\n"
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
    }

    def _processar_update(self, update: dict):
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
    return _telegram_notificador


def get_bot() -> TelegramBot:
    global _telegram_bot
    if _telegram_bot is None:
        _telegram_bot = TelegramBot()
    return _telegram_bot


def iniciar_bot(db=None, monitor=None) -> bool:
    if not TELEGRAM_BOT_ATIVO:
        print("[TELEGRAM] Bot desativado em configurações (TELEGRAM_BOT_ATIVO = False).")
        return False
    return get_bot().iniciar(db, monitor)


def parar_bot():
    bot = get_bot()
    if bot.esta_rodando():
        bot.parar()
