"""
Serviço de download de episódios usando yt-dlp.
Adaptado do código original para integração com o novo sistema.
"""
import os
import re
import glob
import shutil
import subprocess
import sys
import threading
import time
from typing import Dict, List, Callable, Optional

# Força UTF-8 no stdout/stderr para evitar erros de encoding com caracteres unicode
# (barras de progresso, emoji, etc.)
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
from database.models import DatabaseManager, Episodio
from config.settings import (
    MAX_PARALLEL_DOWNLOADS, MIN_VIDEO_SIZE_MB,
    Colors, DOWNLOADS_DIR, FFPROBE_TIMEOUT, FFMPEG_TIMEOUT
)


class DownloadService:
    """Gerencia o download de episódios com suporte a múltiplas threads."""

    def __init__(self, db: DatabaseManager = None, progress_callback: Callable = None):
        self.db = db or DatabaseManager()
        self.progress_callback = progress_callback
        self._lock = threading.Lock()
        self._active_downloads: Dict[str, Dict] = {}
        self._stop_event = threading.Event()

    def _log(self, mensagem: str, nivel: str = 'info', anime_id: int = None):
        """Registra log no banco de dados e no console."""
        self.db.add_log(mensagem, nivel, anime_id)
        cor = Colors.BRANCO
        if nivel == 'error':
            cor = Colors.VERMELHO
        elif nivel == 'warning':
            cor = Colors.AMARELO
        elif nivel == 'success':
            cor = Colors.VERDE
        print(f"{cor}[{nivel.upper()}] {mensagem}{Colors.RESET}")

    def _notificar_jellyfin(self, anime_id: int = None):
        """Dispara scan no Jellyfin para indexar o episódio novo imediatamente."""
        try:
            import subprocess
            subprocess.run([
                'curl', '-s', '-o', '/dev/null',
                '-X', 'POST',
                'http://localhost:8096/Items/18022a550192ef73f9919b1a5ce407d1/Refresh',
                '-H', 'Content-Type: application/json',
                '-d', '{"Recursive": true}'
            ], timeout=15, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass  # Silencioso - não deve interromper o download

    def verificar_integridade_video(self, caminho_arquivo: str) -> tuple:
        """Verifica se o arquivo de vídeo está íntegro e reproduzível."""
        try:
            if not os.path.exists(caminho_arquivo):
                return False, "Arquivo não encontrado", None

            tamanho = os.path.getsize(caminho_arquivo)
            tamanho_mb = tamanho / (1024 * 1024)

            if tamanho_mb < MIN_VIDEO_SIZE_MB:
                return False, f"Arquivo muito pequeno ({tamanho_mb:.1f} MB)", None

            # Tenta verificar com ffprobe se disponível
            resolucao = None
            tem_video_stream = False
            tem_audio_stream = False
            
            try:
                # Primeiro, verifica todos os streams do arquivo (debug)
                resultado_geral = subprocess.run(
                    ['ffprobe', '-v', 'quiet', '-print_format', 'json',
                     '-show_streams', caminho_arquivo],
                    capture_output=True,
                    text=True,
                    timeout=FFPROBE_TIMEOUT
                )
                print(f"[DEBUG] ffprobe streams JSON (primeiros 500 chars): {resultado_geral.stdout[:500]}")
                print(f"[DEBUG] ffprobe stderr: {resultado_geral.stderr[:200]}")
                
                # Verifica se tem stream de vídeo válido
                resultado_video = subprocess.run(
                    ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                     '-show_entries', 'stream=width,height,duration,codec_name', '-of',
                     'csv=p=0', caminho_arquivo],
                    capture_output=True,
                    text=True,
                    timeout=FFPROBE_TIMEOUT
                )
                print(f"[DEBUG] ffprobe video stdout: '{resultado_video.stdout.strip()}'")
                print(f"[DEBUG] ffprobe video stderr: '{resultado_video.stderr.strip()}'")
                print(f"[DEBUG] ffprobe video returncode: {resultado_video.returncode}")
                
                if resultado_video.returncode == 0 and resultado_video.stdout.strip():
                    linhas = resultado_video.stdout.strip().split('\n')
                    for linha in linhas:
                        partes = linha.split(',')
                        print(f"[DEBUG] Partes do CSV: {partes}")
                        # Formato: width,height,duration,codec_name
                        # ou: codec_name,width,height,duration
                        # CORREÇÃO: Procura por dois valores que parecem width x height
                        # Width e height são inteiros (1920, 1080), duration tem decimal (1425.000000)
                        
                        candidatos = []
                        for p in partes:
                            p = p.strip()
                            # Valores inteiros (sem ponto decimal) são provavelmente width/height
                            if p.isdigit():
                                candidatos.append(int(p))
                            # Valores float podem ser duration - ignora se parecer tempo ( > 100 e tem decimal)
                            elif '.' in p:
                                try:
                                    val = float(p)
                                    # Se for maior que 100, provavelmente é duration em segundos
                                    if val < 100:  # Pode ser height estranho
                                        candidatos.append(int(val))
                                except:
                                    pass
                        
                        print(f"[DEBUG] Candidatos a dimensões (inteiros): {candidatos}")
                        
                        # Procura por dois valores que parecem width x height
                        # Geralmente são os dois primeiros inteiros ou os que fazem sentido como resolução
                        for i in range(len(candidatos) - 1):
                            w = candidatos[i]
                            h = candidatos[i + 1]
                            print(f"[DEBUG] Testando par: {w}x{h}")
                            # Valida como resolução de vídeo
                            if 100 <= w <= 7680 and 100 <= h <= 4320:
                                # Proporção deve fazer sentido (16:9, 4:3, etc)
                                aspect = w / h if h > 0 else 0
                                if 0.5 <= aspect <= 3.0:  # Proporções razoáveis
                                    resolucao = f"{w}x{h}"
                                    tem_video_stream = True
                                    print(f"[DEBUG] Stream de vídeo válido detectado: {resolucao}")
                                    break
                        if tem_video_stream:
                            break
                else:
                    # ffprobe não retornou dados de vídeo - tenta ver se é um container vazio
                    print(f"[DEBUG] ffprobe não detectou stream de vídeo. Tentando reparar...")
                    # Tenta usar ffmpeg para verificar e reparar
                    resultado_ffmpeg_check = subprocess.run(
                        ['ffmpeg', '-v', 'error', '-i', caminho_arquivo, '-f', 'null', '-'],
                        capture_output=True,
                        text=True,
                        timeout=FFPROBE_TIMEOUT
                    )
                    print(f"[DEBUG] ffmpeg check stderr: {resultado_ffmpeg_check.stderr[:300]}")
                
                # Verifica se tem stream de áudio
                resultado_audio = subprocess.run(
                    ['ffprobe', '-v', 'error', '-select_streams', 'a:0',
                     '-show_entries', 'stream=codec_name', '-of',
                     'csv=p=0', caminho_arquivo],
                    capture_output=True,
                    text=True,
                    timeout=FFPROBE_TIMEOUT
                )
                if resultado_audio.returncode == 0 and resultado_audio.stdout.strip():
                    tem_audio_stream = True
                    
            except (subprocess.TimeoutExpired, FileNotFoundError) as e:
                print(f"[DEBUG] ffprobe não disponível ou timeout: {e}")
                # Se ffprobe não está disponível, assume que está ok pelo tamanho
                return True, f"OK ({tamanho_mb:.1f} MB - sem ffprobe)", None

            # Se tem ffprobe mas não detectou streams de vídeo, pode ser:
            # 1. Arquivo corrompido
            # 2. Formato de saída diferente do esperado
            # Vamos verificar o JSON completo que já temos
            if not tem_video_stream:
                print(f"[DEBUG] Verificando JSON completo do ffprobe...")
                try:
                    resultado_completo = subprocess.run(
                        ['ffprobe', '-v', 'quiet', '-print_format', 'json',
                         '-show_streams', caminho_arquivo],
                        capture_output=True,
                        text=True,
                        timeout=FFPROBE_TIMEOUT
                    )
                    if resultado_completo.returncode == 0:
                        import json
                        data = json.loads(resultado_completo.stdout)
                        for stream in data.get('streams', []):
                            if stream.get('codec_type') == 'video':
                                width = stream.get('width')
                                height = stream.get('height')
                                if width and height and width > 100 and height > 100:
                                    resolucao = f"{width}x{height}"
                                    tem_video_stream = True
                                    print(f"[DEBUG] Vídeo encontrado no JSON: {resolucao}")
                                    break
                except Exception as e3:
                    print(f"[DEBUG] Erro ao verificar JSON: {e3}")
                
                if not tem_video_stream:
                    return False, f"Arquivo sem stream de vídeo válido ({tamanho_mb:.1f} MB)", None
                
            status = f"OK ({tamanho_mb:.1f} MB)"
            if not tem_audio_stream:
                status += " [SEM ÁUDIO]"
                
            return True, status, resolucao
        except Exception as e:
            print(f"[DEBUG] Erro na verificação de integridade: {e}")
            import traceback
            traceback.print_exc()
            return False, "Erro na verificação: " + str(e), None

    def formatar_tempo(self, segundos: float) -> str:
        """Formata segundos para tempo legível."""
        if segundos < 60:
            return f"{int(segundos)}s"
        minutos = int(segundos // 60)
        secs = int(segundos % 60)
        if minutos < 60:
            return f"{minutos}m{secs:02d}s"
        horas = minutos // 60
        mins = minutos % 60
        return f"{horas}h{mins:02d}m"

    def extrair_metadados_video(self, caminho_arquivo: str) -> dict:
        """Extrai metadados completos do vídeo usando ffprobe.

        Retorna dict com: resolucao, duracao, tamanho_mb, proporcao,
        codec_video, codec_audio, fps, bitrate, valido.
        """
        resultado = {
            'valido': False,
            'resolucao': '',
            'duracao': '',
            'tamanho_mb': 0.0,
            'proporcao': '',
            'codec_video': '',
            'codec_audio': '',
            'fps': '',
            'bitrate': '',
            'mensagem': ''
        }
        try:
            if not os.path.exists(caminho_arquivo):
                resultado['mensagem'] = 'Arquivo não encontrado'
                return resultado

            tamanho = os.path.getsize(caminho_arquivo)
            tamanho_mb = tamanho / (1024 * 1024)
            resultado['tamanho_mb'] = round(tamanho_mb, 2)

            if tamanho_mb < MIN_VIDEO_SIZE_MB:
                resultado['mensagem'] = f'Arquivo muito pequeno ({tamanho_mb:.1f} MB)'
                return resultado

            # Executa ffprobe em formato JSON
            cmd = [
                'ffprobe', '-v', 'quiet',
                '-print_format', 'json',
                '-show_format',
                '-show_streams',
                caminho_arquivo
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
            if proc.returncode != 0 or not proc.stdout.strip():
                resultado['mensagem'] = 'ffprobe falhou ou retornou vazio'
                return resultado

            import json
            data = json.loads(proc.stdout)

            # Procura stream de vídeo
            video_stream = None
            audio_stream = None
            for stream in data.get('streams', []):
                if stream.get('codec_type') == 'video':
                    video_stream = stream
                elif stream.get('codec_type') == 'audio':
                    audio_stream = stream

            if not video_stream:
                resultado['mensagem'] = 'Nenhum stream de vídeo encontrado'
                return resultado

            # Resolução
            width = video_stream.get('width')
            height = video_stream.get('height')
            if width and height:
                resultado['resolucao'] = f"{width}x{height}"
                # Proporção (aspect ratio)
                aspect_ratio = video_stream.get('display_aspect_ratio') or video_stream.get('sample_aspect_ratio')
                if not aspect_ratio and width and height:
                    # Calcula a partir do SAR/DAR se disponível, senão simples
                    aspect_ratio = f"{width}:{height}"
                resultado['proporcao'] = aspect_ratio or ''

            # Codec de vídeo
            codec_name = video_stream.get('codec_name', '')
            resultado['codec_video'] = codec_name

            # FPS
            fps_str = video_stream.get('r_frame_rate', '') or video_stream.get('avg_frame_rate', '')
            if fps_str and '/' in fps_str:
                try:
                    num, den = fps_str.split('/')
                    fps_val = float(num) / float(den)
                    resultado['fps'] = f"{fps_val:.3f}"
                except (ValueError, ZeroDivisionError):
                    resultado['fps'] = fps_str
            elif fps_str:
                resultado['fps'] = fps_str

            # Duração (formato)
            duration = None
            # Tenta do formato primeiro (mais confiável)
            format_info = data.get('format', {})
            duration_str = format_info.get('duration') or video_stream.get('duration')
            if duration_str:
                try:
                    duration = float(duration_str)
                except ValueError:
                    pass

            if duration:
                mins = int(duration // 60)
                secs = int(duration % 60)
                horas = mins // 60
                mins = mins % 60
                if horas > 0:
                    resultado['duracao'] = f"{horas}h{mins:02d}m{secs:02d}s"
                else:
                    resultado['duracao'] = f"{mins}m{secs:02d}s"

            # Bitrate (formato)
            bitrate_str = format_info.get('bit_rate') or video_stream.get('bit_rate')
            if bitrate_str:
                try:
                    bitrate = int(bitrate_str)
                    kbps = bitrate // 1000
                    if kbps >= 1000:
                        resultado['bitrate'] = f"{kbps / 1000:.2f} Mbps"
                    else:
                        resultado['bitrate'] = f"{kbps} kbps"
                except ValueError:
                    pass

            # Codec de áudio
            if audio_stream:
                resultado['codec_audio'] = audio_stream.get('codec_name', '')

            resultado['valido'] = True
            resultado['mensagem'] = f'OK ({tamanho_mb:.1f} MB)'
            return resultado

        except Exception as e:
            resultado['mensagem'] = f'Erro ao extrair metadados: {str(e)}'
            import traceback
            traceback.print_exc()
            return resultado

    def _extrair_info_download(self, linha: str, tempo_inicio: float) -> Dict:
        """Extrai informações da linha de progresso do yt-dlp.
        
        Formato esperado: "12.3% of ~ 156.45MiB at 2.15MiB/s ETA 01:23"
        """
        import re
        info = {
            'tamanho_total': '-',
            'tamanho_baixado': '-',
            'velocidade': '-',
            'eta': '-',
            'tempo_decorrido': '-'
        }
        
        # Tamanho total (ex: "of ~ 156.45MiB" ou "of 156.45MiB")
        total_match = re.search(r'of\s+(?:~\s+)?([\d\.]+\s*[KMGT]?iB)', linha)
        if total_match:
            info['tamanho_total'] = total_match.group(1)
        
        # Tamanho baixado (calculado do percentual)
        pct_match = re.search(r'(\d+\.?\d*)%', linha)
        if pct_match and total_match:
            pct = float(pct_match.group(1)) / 100
            total_str = total_match.group(1)
            # Converte para número e calcula
            try:
                total_val = self._parse_tamanho(total_str)
                baixado_val = total_val * pct
                info['tamanho_baixado'] = self._formatar_tamanho(baixado_val)
            except:
                pass
        
        # Velocidade (ex: "at 2.15MiB/s")
        vel_match = re.search(r'at\s+([\d\.]+\s*[KMGT]?iB/s)', linha)
        if vel_match:
            info['velocidade'] = vel_match.group(1)
        
        # ETA (ex: "ETA 01:23")
        eta_match = re.search(r'ETA\s+(\d+:\d+)', linha)
        if eta_match:
            info['eta'] = eta_match.group(1)
        
        # Tempo decorrido
        tempo_decorrido = time.time() - tempo_inicio
        info['tempo_decorrido'] = self._formatar_tempo_simples(tempo_decorrido)
        
        return info
    
    def _parse_tamanho(self, tamanho_str: str) -> float:
        """Converte string de tamanho (ex: "156.45MiB") para bytes."""
        import re
        match = re.match(r'([\d\.]+)\s*([KMGT]?)iB', tamanho_str)
        if not match:
            return 0
        valor = float(match.group(1))
        unidade = match.group(2)
        multiplicadores = {'': 1, 'K': 1024, 'M': 1024**2, 'G': 1024**3, 'T': 1024**4}
        return valor * multiplicadores.get(unidade, 1)
    
    def _formatar_tamanho(self, bytes_val: float) -> str:
        """Formata bytes para string legível."""
        for unidade in ['B', 'KiB', 'MiB', 'GiB', 'TiB']:
            if bytes_val < 1024:
                return f"{bytes_val:.2f}{unidade}"
            bytes_val /= 1024
        return f"{bytes_val:.2f}PiB"
    
    def _formatar_tempo_simples(self, segundos: float) -> str:
        """Formata segundos para MM:SS."""
        mins = int(segundos // 60)
        secs = int(segundos % 60)
        return f"{mins:02d}:{secs:02d}"
    
    def _criar_barra_progresso(self, pct: int, width: int = 40) -> str:
        """Cria uma barra de progresso visual com caracteres unicode.
        
        Args:
            pct: Percentual de 0 a 100
            width: Largura da barra em caracteres
            
        Returns:
            String com a barra de progresso colorida
        """
        from config.settings import PROGRESS_BAR_CHAR, PROGRESS_BAR_EMPTY, PROGRESS_BAR_COLORS
        
        filled = int(width * pct / 100)
        empty = width - filled
        
        bar = PROGRESS_BAR_CHAR * filled + PROGRESS_BAR_EMPTY * empty
        
        # Cor baseada no progresso
        if pct >= 100:
            color = PROGRESS_BAR_COLORS['completo']  # Verde brilhante
        elif pct >= 75:
            color = PROGRESS_BAR_COLORS['baixando']    # Verde
        elif pct >= 50:
            color = '\033[93m'  # Amarelo
        elif pct >= 25:
            color = '\033[93m'  # Amarelo
        else:
            color = '\033[96m'  # Ciano
        
        reset = PROGRESS_BAR_COLORS['reset']
        
        return f"{color}[{bar}]{reset}"
    
    def _formatar_progresso_console(self, ep_num: str, pct: float, info: Dict) -> str:
        """Formata a mensagem de progresso para o console com barra visual."""
        from config.settings import Colors
        
        # Garante que o número do episódio tenha 2 dígitos
        ep_num_fmt = str(ep_num).zfill(2) if len(str(ep_num)) < 2 else ep_num
        
        # Cria a barra de progresso (converte pct para int para a barra)
        barra = self._criar_barra_progresso(int(pct))
        
        # Status colorido - usa 2 casas decimais para o percentual
        if pct >= 100:
            status = f"{Colors.VERDE}COMPLETO{Colors.RESET}"
        else:
            status = f"{pct:.2f}%"
        
        # Monta a linha de informações
        info_parts = []
        
        # Tamanho
        if info.get('tamanho_baixado') != '-' and info.get('tamanho_total') != '-':
            info_parts.append(f"{info['tamanho_baixado']} / {info['tamanho_total']}")
        elif info.get('tamanho_total') != '-':
            info_parts.append(f"~{info['tamanho_total']}")
        
        # Velocidade
        if info.get('velocidade') != '-':
            info_parts.append(f"{info['velocidade']}")
        
        # Tempo
        tempo_info = ""
        if info.get('tempo_decorrido') != '-':
            tempo_info += f"⏱ {info['tempo_decorrido']}"
        if info.get('eta') != '-' and pct < 100:
            tempo_info += f" | ETA {info['eta']}"
        if tempo_info:
            info_parts.append(tempo_info)
        
        # Linha principal: Episódio + Barra + Info
        if info_parts:
            info_str = " | ".join(info_parts)
            return f"\n[EP {ep_num_fmt}] {status}\n{barra}\n  └─ {info_str}\n"
        else:
            return f"\n[EP {ep_num_fmt}] {status}\n{barra}\n"

    def _get_resolucao_ffprobe(self, arquivo: str) -> Optional[str]:
        """Extrai resolução do vídeo usando ffprobe."""
        try:
            import subprocess
            # Tenta primeiro o método simples
            cmd = [
                "ffprobe",
                "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=s=x:p=0",
                arquivo
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
            if result.returncode == 0 and result.stdout.strip():
                resolucao = result.stdout.strip()
                # Valida o formato
                match = re.match(r'^(\d+)x(\d+)$', resolucao)
                if match:
                    width = int(match.group(1))
                    height = int(match.group(2))
                    if 100 <= width <= 7680 and 100 <= height <= 4320:
                        return resolucao
            
            # Se falhou, tenta extrair do formato JSON
            cmd2 = [
                "ffprobe",
                "-v", "quiet",
                "-print_format", "json",
                "-show_streams",
                arquivo
            ]
            result2 = subprocess.run(cmd2, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
            if result2.returncode == 0:
                import json
                data = json.loads(result2.stdout)
                for stream in data.get('streams', []):
                    if stream.get('codec_type') == 'video':
                        width = stream.get('width')
                        height = stream.get('height')
                        if width and height:
                            return f"{width}x{height}"
                        
        except Exception as e:
            print(f"[DEBUG] Erro ao extrair resolução via ffprobe: {e}")
        return None

    def _reparar_mp4(self, arquivo: str) -> bool:
        """Repara um MP4 corrompido usando ffmpeg (útil para moov atom no final)."""
        try:
            arquivo_temp = arquivo + '.reparando.mp4'
            cmd = [
                'ffmpeg', '-y',
                '-fflags', '+genpts+discardcorrupt',  # Gera PTS e descarta corrompidos
                '-i', arquivo,
                '-c', 'copy',
                '-map_chapters', '-1',  # Remove capítulos
                '-movflags', '+faststart',  # Moov atom no início
                '-avoid_negative_ts', 'make_zero',  # Zera timestamps negativos
                '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
                '-max_muxing_queue_size', '9999',
                '-bsf:a', 'aac_adtstoasc',  # Converte ADTS para ASC
                arquivo_temp
            ]
            print(f"[DEBUG] Reparando MP4 (moov/edit list): {' '.join(cmd)}")
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
            if result.returncode == 0 and os.path.exists(arquivo_temp):
                # Verifica se o arquivo reparado tem tamanho válido
                tamanho_original = os.path.getsize(arquivo)
                tamanho_novo = os.path.getsize(arquivo_temp)
                if tamanho_novo > 10 * 1024 * 1024:  # Pelo menos 10MB
                    os.remove(arquivo)
                    os.rename(arquivo_temp, arquivo)
                    print(f"[DEBUG] MP4 reparado: {tamanho_original/1024/1024:.1f}MB -> {tamanho_novo/1024/1024:.1f}MB")
                    return True
                else:
                    print(f"[DEBUG] Arquivo reparado muito pequeno, descartando")
                    os.remove(arquivo_temp)
                    return False
            else:
                if result.stderr:
                    print(f"[DEBUG] ffmpeg falhou: {result.stderr[:200]}")
                if os.path.exists(arquivo_temp):
                    os.remove(arquivo_temp)
                return False
        except Exception as e:
            print(f"[DEBUG] Erro ao reparar MP4: {e}")
            return False

    def _verificar_e_reparar_timeline(self, arquivo: str) -> bool:
        """Verifica e repara timeline do vídeo (evita 'voltar pro início' no Jellyfin).

        Retorna True se o arquivo está OK ou foi reparado com sucesso.
        """
        try:
            print(f"[DEBUG] Verificando integridade de timeline: {arquivo}")

            # 1. Verifica duração do arquivo
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                   '-of', 'default=noprint_wrappers=1:nokey=1', arquivo]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)

            if result.returncode != 0:
                print(f"[DEBUG] Não foi possível verificar timeline, assumindo OK")
                return True

            duracao_str = result.stdout.strip()
            duracao_ok = True

            try:
                duracao = float(duracao_str)
                duracao_min = duracao / 60
                if duracao < 60:
                    print(f"[DEBUG] ⚠️ Timeline suspeita: {duracao:.1f} segundos - Arquivo pode estar incompleto!")
                    duracao_ok = False
                elif duracao > 3600:
                    print(f"[DEBUG] ⚠️ Timeline suspeita: {duracao_min:.1f} minutos - Timeline pode estar corrompida")
                    duracao_ok = False
                else:
                    print(f"[DEBUG] ✅ Duração OK: {duracao_min:.1f} minutos")
            except ValueError:
                print(f"[DEBUG] Não foi possível parsear duração: {duracao_str}")
                duracao_ok = False

            # 2. Verifica MOOV atom no início (crucial para seek no Jellyfin)
            print(f"[DEBUG] Verificando posição do moov atom...")
            moov_no_inicio = False
            try:
                with open(arquivo, 'rb') as f:
                    header = f.read(200 * 1024)
                    if b'moov' in header[:100 * 1024]:
                        moov_no_inicio = True
                        print(f"[DEBUG] ✅ Moov atom está no início")
                    else:
                        print(f"[DEBUG] ❌ Moov atom NÃO está no início (causa seek falho no Jellyfin)")
            except Exception as e:
                print(f"[DEBUG] Não foi possível verificar moov: {e}")

            # 3. Verifica se consegue fazer seek (testa em 3 pontos diferentes)
            print(f"[DEBUG] Testando seek no arquivo...")
            seek_ok = True
            test_points = ['00:30', '05:00', '15:00']
            for point in test_points:
                test_cmd = [
                    'ffmpeg', '-y', '-v', 'error',
                    '-ss', point,
                    '-i', arquivo,
                    '-t', '1',
                    '-f', 'null',
                    '-'
                ]
                result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
                if result.returncode != 0:
                    print(f"[DEBUG] ❌ Seek falhou em {point}: {result.stderr[:100]}")
                    seek_ok = False
                    break
            if seek_ok:
                print(f"[DEBUG] ✅ Seek test OK - arquivo navegável")
            else:
                print(f"[DEBUG] ⚠️ Seek falhou - arquivo tem problemas de navegação!")

            # 4. Verifica timestamps (PTS/DTS) nos primeiros segundos
            print(f"[DEBUG] Verificando timestamps...")
            pts_cmd = [
                'ffprobe', '-v', 'error',
                '-select_streams', 'v:0',
                '-show_entries', 'frame=pts,dts,pkt_pts_time,pkt_dts_time',
                '-of', 'csv=p=0',
                '-read_intervals', '%+5',
                arquivo
            ]
            result = subprocess.run(pts_cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
            pts_ok = result.returncode == 0 and result.stdout.strip()
            if pts_ok:
                print(f"[DEBUG] ✅ Timestamps detectados")
            else:
                print(f"[DEBUG] ⚠️ Problemas nos timestamps detectados")

            # Decide se precisa reparar
            precisa_reparar = not duracao_ok or not seek_ok or not pts_ok or not moov_no_inicio

            if not precisa_reparar:
                print(f"[DEBUG] ✅ Arquivo parece OK, sem reparo necessário")
                return True

            # REPARO NÍVEL 1: Reparo rápido (sem re-encode) - remove edit lists e reconstrói container
            print(f"[DEBUG] 🛠️ Reparo nível 1: Correção rápida de timeline...")

            arquivo_temp = arquivo + '.timeline_fix.mp4'
            cmd_reparo = [
                'ffmpeg', '-y',
                '-fflags', '+genpts+discardcorrupt',  # Gera PTS e descarta corrompidos
                '-i', arquivo,
                '-c', 'copy',                         # Sem re-encode (rápido)
                '-map_chapters', '-1',                # Remove capítulos
                '-movflags', '+faststart',            # Moov atom no início
                '-avoid_negative_ts', 'make_zero',    # Zera timestamps negativos
                '-use_editlist', '0',                 # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
                '-max_muxing_queue_size', '9999',
                '-bsf:a', 'aac_adtstoasc',            # Converte áudio ADTS para ASC
                arquivo_temp
            ]

            result = subprocess.run(cmd_reparo, capture_output=True, text=True, timeout=600)

            if result.returncode == 0 and os.path.exists(arquivo_temp):
                print(f"[DEBUG] Verificando arquivo reparado...")
                seek_reparado_ok = True
                for point in test_points:
                    test_cmd = [
                        'ffmpeg', '-y', '-v', 'error',
                        '-ss', point,
                        '-i', arquivo_temp,
                        '-t', '1',
                        '-f', 'null',
                        '-'
                    ]
                    result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
                    if result.returncode != 0:
                        seek_reparado_ok = False
                        break

                if seek_reparado_ok:
                    tamanho_original = os.path.getsize(arquivo)
                    tamanho_reparado = os.path.getsize(arquivo_temp)
                    if tamanho_reparado > MIN_VIDEO_SIZE_MB * 1024 * 1024:
                        print(f"[DEBUG] ✅ Reparo nível 1 funcionou! {tamanho_original/1024/1024:.1f}MB -> {tamanho_reparado/1024/1024:.1f}MB")
                        try:
                            arquivo_backup = arquivo + '.original.bak'
                            os.rename(arquivo, arquivo_backup)
                            os.rename(arquivo_temp, arquivo)
                            print(f"[DEBUG] ✅ Arquivo reparado salvo (backup: {arquivo_backup})")
                            return True
                        except Exception as e:
                            print(f"[DEBUG] ❌ Erro ao substituir: {e}")
                            os.remove(arquivo_temp)
                            return False
                    else:
                        print(f"[DEBUG] ⚠️ Arquivo reparado muito pequeno, descartando")
                        os.remove(arquivo_temp)
                else:
                    print(f"[DEBUG] ❌ Seek ainda falha após reparo nível 1")
                    os.remove(arquivo_temp)
            else:
                print(f"[DEBUG] ❌ Reparo nível 1 falhou: {result.stderr[:200] if result.stderr else 'unknown error'}")
                if os.path.exists(arquivo_temp):
                    os.remove(arquivo_temp)

            # REPARO NÍVEL 2: Re-encode leve (mais lento mas mais efetivo)
            print(f"[DEBUG] 🛠️ Reparo nível 2: Re-encode para corrigir timeline...")

            arquivo_temp2 = arquivo + '.reencode.mp4'
            cmd_reparo2 = [
                'ffmpeg', '-y',
                '-i', arquivo,
                '-c:v', 'libx264',           # Re-encode vídeo para H.264
                '-preset', 'fast',           # Equilíbrio entre velocidade e qualidade
                '-crf', '23',                # Qualidade padrão
                '-c:a', 'aac',               # Áudio AAC
                '-b:a', '192k',              # Bitrate de áudio
                '-movflags', '+faststart',   # Moov no início
                '-pix_fmt', 'yuv420p',       # Pixel format compatível
                '-fflags', '+genpts',        # Gera novos timestamps
                '-use_editlist', '0',        # Remove edit lists
                '-max_muxing_queue_size', '9999',
                arquivo_temp2
            ]

            result = subprocess.run(cmd_reparo2, capture_output=True, text=True, timeout=3600)

            if result.returncode == 0 and os.path.exists(arquivo_temp2):
                seek_reparado2_ok = True
                for point in test_points:
                    test_cmd = [
                        'ffmpeg', '-y', '-v', 'error',
                        '-ss', point,
                        '-i', arquivo_temp2,
                        '-t', '1',
                        '-f', 'null',
                        '-'
                    ]
                    result = subprocess.run(test_cmd, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
                    if result.returncode != 0:
                        seek_reparado2_ok = False
                        break

                if seek_reparado2_ok:
                    tamanho_reparado2 = os.path.getsize(arquivo_temp2)
                    if tamanho_reparado2 > MIN_VIDEO_SIZE_MB * 1024 * 1024:
                        print(f"[DEBUG] ✅ Reparo nível 2 funcionou!")
                        try:
                            arquivo_backup = arquivo + '.original.bak'
                            if os.path.exists(arquivo):
                                os.rename(arquivo, arquivo_backup)
                            os.rename(arquivo_temp2, arquivo)
                            print(f"[DEBUG] ✅ Arquivo reparado com re-encode salvo")
                            return True
                        except Exception as e:
                            print(f"[DEBUG] ❌ Erro ao substituir: {e}")
                            os.remove(arquivo_temp2)
                            return False
                    else:
                        os.remove(arquivo_temp2)
                else:
                    print(f"[DEBUG] ❌ Seek ainda falha após re-encode")
                    os.remove(arquivo_temp2)
            else:
                print(f"[DEBUG] ❌ Reparo nível 2 falhou: {result.stderr[:200] if result.stderr else 'unknown error'}")
                if os.path.exists(arquivo_temp2):
                    os.remove(arquivo_temp2)

            print(f"[DEBUG] ⚠️ Não foi possível reparar completamente, mantendo arquivo original")
            return True  # Não falha o download

        except Exception as e:
            print(f"[DEBUG] ❌ Erro ao verificar/reparar timeline: {e}")
            import traceback
            traceback.print_exc()
            return True  # Não falha o download por isso

    def _reparar_video_corrompido(self, arquivo: str) -> Optional[str]:
        """Tenta reparar um vídeo corrompido usando ffmpeg.
        
        Retorna o caminho do arquivo reparado ou None se falhar.
        """
        try:
            arquivo_reparado = arquivo + '.reparado.mp4'
            print(f"[DEBUG] Reparando vídeo: {arquivo}")
            print(f"[DEBUG] Saída: {arquivo_reparado}")
            
            # Tenta reparar com ffmpeg - reconstruindo o container para máxima compatibilidade
            cmd = [
                'ffmpeg', '-y',
                '-fflags', '+genpts+discardcorrupt',  # Gera timestamps e descarta pacotes corrompidos
                '-i', arquivo,
                '-c', 'copy',  # Copia streams sem re-encode
                '-map_chapters', '-1',  # Remove capítulos (evita problemas no Jellyfin)
                '-movflags', '+faststart',  # Move moov atom para o início
                '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
                '-bsf:a', 'aac_adtstoasc',  # Converte ADTS para ASC para compatibilidade MP4
                '-avoid_negative_ts', 'make_zero',
                '-max_muxing_queue_size', '9999',  # Evita erros de queue
                arquivo_reparado
            ]
            
            print(f"[DEBUG] Executando ffmpeg para reparar...")
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
            
            print(f"[DEBUG] ffmpeg returncode: {result.returncode}")
            if result.stderr:
                print(f"[DEBUG] ffmpeg stderr: {result.stderr[:500]}")
            
            if result.returncode == 0 and os.path.exists(arquivo_reparado):
                # Verifica se o arquivo reparado tem tamanho válido
                tamanho_original = os.path.getsize(arquivo)
                tamanho_reparado = os.path.getsize(arquivo_reparado)
                
                print(f"[DEBUG] Tamanho original: {tamanho_original/1024/1024:.1f} MB")
                print(f"[DEBUG] Tamanho reparado: {tamanho_reparado/1024/1024:.1f} MB")
                
                if tamanho_reparado > MIN_VIDEO_SIZE_MB * 1024 * 1024:
                    # Remove o arquivo original e retorna o reparado
                    try:
                        os.remove(arquivo)
                        print(f"[DEBUG] Arquivo original removido")
                    except Exception as e:
                        print(f"[DEBUG] Não foi possível remover arquivo original: {e}")
                    return arquivo_reparado
                else:
                    print(f"[DEBUG] Arquivo reparado muito pequeno, descartando")
                    os.remove(arquivo_reparado)
                    return None
            else:
                print(f"[DEBUG] ffmpeg falhou ao reparar")
                if os.path.exists(arquivo_reparado):
                    os.remove(arquivo_reparado)
                return None
                
        except Exception as e:
            print(f"[DEBUG] Erro ao reparar vídeo: {e}")
            import traceback
            traceback.print_exc()
            return None

    def _atualizar_progresso(self, ep_num: str, dados: Dict):
        """Atualiza o progresso do download."""
        with self._lock:
            self._active_downloads[ep_num] = dados
        if self.progress_callback:
            self.progress_callback(ep_num, dados)

    def baixar_episodio(self, episodio: Episodio, nome_anime: str,
                       pasta_destino: str = None, temporada: str = "01",
                       episodio_inicial: int = 1) -> bool:
        """Baixa um único episódio."""
        ep_num_site = episodio.numero  # Número do episódio no site
        ep_num_arquivo = ep_num_site + episodio_inicial - 1  # Número no arquivo (com offset)
        ep_num = str(ep_num_arquivo).zfill(2)  # Formata com 2 dígitos
        tempo_inicio = time.time()

        from config.settings import Colors
        
        # Formato da temporada
        if temporada.isdigit():
            temporada_fmt = f"S{temporada.zfill(2)}"
        else:
            temporada_fmt = f"S{temporada}"
        
        print(f"\n{Colors.BOLD}{'═'*70}{Colors.RESET}")
        print(f"{Colors.CIANO}  ▶ INICIANDO DOWNLOAD{Colors.RESET}")
        print(f"{Colors.BOLD}{'─'*70}{Colors.RESET}")
        print(f"  {Colors.AMARELO}Anime:{Colors.RESET}     {nome_anime}")
        print(f"  {Colors.AMARELO}Episódio:{Colors.RESET}  {temporada_fmt}E{ep_num}")
        print(f"  {Colors.AMARELO}Pasta:{Colors.RESET}     {pasta_destino or DOWNLOADS_DIR}")
        print(f"{Colors.BOLD}{'═'*70}{Colors.RESET}\n")
        
        # Inicializa a barra de progresso em 0%
        barra_inicial = self._criar_barra_progresso(0)
        print(f"[EP {ep_num}] 00%")
        print(barra_inicial)
        print(f"  └─ Iniciando...\n")

        # Atualiza status no banco
        self.db.update_episodio_status(episodio.id, 'baixando')
        self._atualizar_progresso(ep_num, {'status': 'baixando', 'progresso': 0, 'mensagem': 'Iniciando...'})

        self._log(f"Iniciando download do episódio {ep_num}", anime_id=episodio.anime_id)

        # Determina pasta de destino
        if pasta_destino:
            os.makedirs(pasta_destino, exist_ok=True)
            output_dir = pasta_destino
        else:
            output_dir = DOWNLOADS_DIR
            os.makedirs(output_dir, exist_ok=True)
        
        # Formato Jellyfin: Nome do Anime - SXXEYY
        # onde S = Season (Temporada), E = Episode
        # Se temporada for numérica, usa formato S01, S02, etc
        # Se for texto (OVA, Especial), usa diretamente
        if temporada.isdigit():
            temporada_fmt = f"S{temporada.zfill(2)}"
        else:
            temporada_fmt = f"S{temporada}"
        
        ep_fmt = f"E{ep_num}"
        nome_arquivo = os.path.join(output_dir, f"{nome_anime} - {temporada_fmt}{ep_fmt}.%(ext)s")

        # Verifica URL - tenta re-extrair se necessário (links podem expirar)
        m3u8_url = episodio.m3u8_url
        self._log(f"Episódio {ep_num}: URL cadastrada: {m3u8_url[:80] if m3u8_url else 'N/A'}...", 
                 'info', episodio.anime_id)
        
        if not m3u8_url:
            self._log(f"Episódio {ep_num}: Sem URL de vídeo cadastrada, tentando re-extrair...", 
                     'warning', episodio.anime_id)
            # Tenta re-extrair o m3u8
            from scrapers import get_scraper
            from database.models import Anime
            
            anime = self.db.get_anime(episodio.anime_id)
            if anime:
                try:
                    scraper = get_scraper(anime.site)
                    ep_data = {'numero': str(episodio.numero).zfill(2), 'url': episodio.url}
                    resultado = scraper.extrair_m3u8(ep_data)
                    if resultado and 'm3u8' in resultado:
                        m3u8_url = resultado['m3u8']
                        # Atualiza no banco
                        episodio.m3u8_url = m3u8_url
                        self.db.create_or_update_episodio(episodio)
                        self._log(f"Episódio {ep_num}: URL re-extraída: {m3u8_url[:80]}...", 'success', episodio.anime_id)
                    else:
                        self._log(f"Episódio {ep_num}: Não foi possível re-extrair URL", 'error', episodio.anime_id)
                except Exception as e:
                    self._log(f"Episódio {ep_num}: Erro ao re-extrair: {e}", 'error', episodio.anime_id)
        
        if not m3u8_url:
            self._log(f"Episódio {ep_num}: Sem URL de vídeo", 'error', episodio.anime_id)
            self.db.update_episodio_status(episodio.id, 'erro', erro_msg='Sem URL de vídeo')
            self._atualizar_progresso(ep_num, {'status': 'erro', 'mensagem': 'Sem URL de vídeo'})
            return False

        try:
            sucesso, resolucao = self._executar_download(
                m3u8_url, nome_arquivo, ep_num, tempo_inicio, episodio.anime_id
            )

            # Se falhou com erro 404 ou Unsupported URL, tenta re-extrair a URL automaticamente
            if not sucesso and resolucao in ("URL_404", "URL_UNSUPPORTED"):
                motivo = "404" if resolucao == "URL_404" else "Unsupported URL"
                self._log(f"Episódio {ep_num}: Erro {motivo} detectado, tentando re-extrair URL...", 
                         'warning', episodio.anime_id)
                print(f"\n[DEBUG] EP {ep_num} - URL da página: {episodio.url}")
                print(f"[DEBUG] EP {ep_num} - URL m3u8 antiga: {m3u8_url[:60]}...")
                
                # Busca anime para obter o site
                anime = self.db.get_anime(episodio.anime_id)
                if anime and episodio.url:
                    try:
                        from scrapers import get_scraper
                        scraper = get_scraper(anime.site)
                        ep_data = {'numero': str(episodio.numero).zfill(2), 'url': episodio.url}
                        print(f"[DEBUG] EP {ep_num} - Tentando extrair de: {episodio.url}")
                        print(f"[DEBUG] EP {ep_num} - Ignorando URL que deu erro: {m3u8_url[:60]}...")
                        # Passa a URL que deu erro para tentar extrair de outro player
                        resultado = scraper.extrair_m3u8(ep_data, ignorar_url=m3u8_url)
                        
                        if resultado and 'm3u8' in resultado:
                            novo_m3u8_url = resultado['m3u8']
                            print(f"[DEBUG] EP {ep_num} - Nova URL encontrada: {novo_m3u8_url[:60]}...")
                            if novo_m3u8_url != m3u8_url:
                                self._log(f"Episódio {ep_num}: Nova URL de player alternativo encontrada!", 
                                         'info', episodio.anime_id)
                                # Atualiza no banco
                                episodio.m3u8_url = novo_m3u8_url
                                self.db.create_or_update_episodio(episodio)
                                # Tenta download novamente
                                sucesso, resolucao = self._executar_download(
                                    novo_m3u8_url, nome_arquivo, ep_num, tempo_inicio, episodio.anime_id
                                )
                            else:
                                self._log(f"Episódio {ep_num}: Apenas a URL quebrada disponível, tentando mesmo assim...", 
                                         'warning', episodio.anime_id)
                        else:
                            self._log(f"Episódio {ep_num}: Não foi possível extrair URL alternativa", 
                                     'error', episodio.anime_id)
                            print(f"[DEBUG] EP {ep_num} - scraper.extrair_m3u8 retornou: {resultado}")
                    except Exception as e:
                        self._log(f"Episódio {ep_num}: Erro ao re-extrair: {e}", 
                                 'error', episodio.anime_id)
                        print(f"[DEBUG] EP {ep_num} - Exceção: {e}")
                        import traceback
                        traceback.print_exc()
                else:
                    print(f"[DEBUG] EP {ep_num} - Não pode re-extrair: anime={anime}, url={episodio.url}")

            tempo_decorrido = self.formatar_tempo(time.time() - tempo_inicio)

            if sucesso:
                # Aguarda um momento para garantir que o processo finalizou e arquivo foi fechado
                time.sleep(5)  # Aumentado para garantir muxagem completa
                
                # Verifica arquivo baixado - tenta múltiplos padrões
                # O yt-dlp pode criar arquivos com extensão diferente ou nomes temporários
                base_pattern = nome_arquivo.replace('%(ext)s', '*')
                
                # Procura por arquivos com o nome base (sem extensão)
                nome_base = os.path.splitext(nome_arquivo.replace('%(ext)s', ''))[0]
                patterns = [
                    base_pattern,  # Pattern original
                    nome_base + '*.mp4',  # MP4 final
                    nome_base + '*.mkv',  # MKV intermediário
                    nome_base + '*.part',  # Arquivo parcial (se falhou)
                    nome_base + '*.ts',    # MPEG-TS (se não converteu)
                ]
                
                arquivos_encontrados = []
                for pattern in patterns:
                    arquivos_encontrados.extend(glob.glob(pattern))
                
                # Remove duplicatas
                arquivos_encontrados = list(set(arquivos_encontrados))
                print(f"[DEBUG] Arquivos encontrados: {arquivos_encontrados}")

                # Filtra apenas arquivos de vídeo (ignora .nfo, .jpg, .part, etc)
                extensoes_video = ['.mp4', '.mkv', '.avi', '.mov', '.webm', '.m4v', '.ts']
                arquivos_video = [f for f in arquivos_encontrados 
                                  if any(f.lower().endswith(ext) for ext in extensoes_video)
                                  and not f.endswith('.part')]
                
                # Ordena por tamanho (maior primeiro) e depois por preferência de extensão (.mp4 > .mkv > outros)
                def sort_preferencia(arquivo):
                    tamanho = os.path.getsize(arquivo)
                    ext = os.path.splitext(arquivo)[1].lower()
                    # Preferência: mp4 (3), mkv (2), outros (1)
                    pref = {'mp4': 3, '.mp4': 3, 'mkv': 2, '.mkv': 2}.get(ext, 1)
                    return (tamanho, pref)
                
                arquivos_video.sort(key=sort_preferencia, reverse=True)
                print(f"[DEBUG] Arquivos de vídeo filtrados (ordenados): {arquivos_video}")

                valido = False
                arquivo_final = None
                arquivo_validado = None
                
                if arquivos_video:
                    # Testa cada arquivo até encontrar um vídeo válido
                    for candidato in arquivos_video:
                        print(f"[DEBUG] Verificando integridade de: {candidato}")
                        valido, msg, res = self.verificar_integridade_video(candidato)
                        print(f"[DEBUG] Resultado verificação: valido={valido}, msg={msg}, res={res}")
                        if valido:
                            arquivo_validado = candidato
                            resolucao = res or resolucao
                            break
                        else:
                            # Se não é válido mas tem tamanho, tenta reparar com ffmpeg
                            tamanho_mb_cand = os.path.getsize(candidato) / (1024 * 1024)
                            if tamanho_mb_cand > MIN_VIDEO_SIZE_MB:
                                print(f"[DEBUG] Tentando reparar arquivo inválido: {candidato}")
                                arquivo_reparado = self._reparar_video_corrompido(candidato)
                                if arquivo_reparado:
                                    # Verifica se o reparado é válido
                                    valido_rep, msg_rep, res_rep = self.verificar_integridade_video(arquivo_reparado)
                                    if valido_rep:
                                        print(f"[DEBUG] Arquivo reparado com sucesso: {arquivo_reparado}")
                                        arquivo_validado = arquivo_reparado
                                        resolucao = res_rep or resolucao
                                        break
                
                # Se encontrou um arquivo válido, processa conforme extensão
                if arquivo_validado:
                    ext = os.path.splitext(arquivo_validado)[1].lower()
                    if ext != '.mp4':
                        # Converte para MP4 usando ffmpeg
                        arquivo_mp4 = arquivo_validado.rsplit('.', 1)[0] + '.mp4'
                        print(f"[DEBUG] Convertendo {ext} para MP4: {arquivo_mp4}")
                        try:
                            cmd_conv = [
                                'ffmpeg', '-y',
                                '-fflags', '+genpts+discardcorrupt',
                                '-i', arquivo_validado,
                                '-c', 'copy', '-map_chapters', '-1',
                                '-movflags', '+faststart',
                                '-avoid_negative_ts', 'make_zero',
                                '-use_editlist', '0',
                                '-max_muxing_queue_size', '9999',
                                '-bsf:a', 'aac_adtstoasc',
                                arquivo_mp4
                            ]
                            result = subprocess.run(cmd_conv, capture_output=True, text=True, timeout=FFPROBE_TIMEOUT)
                            if result.returncode == 0 and os.path.exists(arquivo_mp4):
                                # Verifica se o MP4 convertido é válido
                                valido_conv, _, _ = self.verificar_integridade_video(arquivo_mp4)
                                if valido_conv:
                                    # Remove arquivo original se conversão deu certo
                                    try:
                                        os.remove(arquivo_validado)
                                    except:
                                        pass
                                    arquivo_final = arquivo_mp4
                                    print(f"[DEBUG] Conversão concluída e validada: {arquivo_mp4}")
                                else:
                                    # MP4 convertido está inválido
                                    os.remove(arquivo_mp4)
                                    arquivo_final = arquivo_validado
                                    print(f"[DEBUG] MP4 convertido inválido, mantendo original: {arquivo_validado}")
                            else:
                                # Se falhou conversão, mantém o original
                                arquivo_final = arquivo_validado
                                print(f"[DEBUG] Conversão falhou, mantendo original: {arquivo_validado}")
                        except Exception as e:
                            arquivo_final = arquivo_validado
                            print(f"[DEBUG] Erro na conversão: {e}, mantendo original")
                    else:
                        arquivo_final = arquivo_validado
                        # Para MP4, tenta reparar caso o moov atom esteja no final
                        print(f"[DEBUG] Verificando/reparando MP4: {arquivo_final}")
                        self._reparar_mp4(arquivo_final)
                        
                        # Também verifica/repara timeline (evita "voltar pro início" no Jellyfin)
                        print(f"[DEBUG] Verificando timeline do arquivo...")
                        self._verificar_e_reparar_timeline(arquivo_final)
                        
                elif arquivos_encontrados:
                    # Se não achou vídeo válido, tenta o primeiro arquivo encontrado
                    arquivo_final = arquivos_encontrados[0]
                    print(f"[DEBUG] Nenhum arquivo de vídeo válido, tentando: {arquivo_final}")
                    valido, msg, res = self.verificar_integridade_video(arquivo_final)
                    print(f"[DEBUG] Resultado verificação: valido={valido}, msg={msg}, res={res}")
                else:
                    print(f"[ERROR] Nenhum arquivo encontrado nos padrões de busca")

                if valido:
                    tamanho_mb = os.path.getsize(arquivo_final) / (1024 * 1024)
                    
                    # Verifica/repara timeline antes de finalizar (importante para Jellyfin)
                    print(f"[DEBUG] Verificação final de timeline antes de salvar...")
                    self._verificar_e_reparar_timeline(arquivo_final)
                    
                    # Recalcula tamanho após possível reparo
                    tamanho_mb = os.path.getsize(arquivo_final) / (1024 * 1024)
                    
                    # Valida a resolução - não salva valores inválidos como "1x1"
                    resolucao_valida = None
                    if resolucao and resolucao != '1x1':
                        # Verifica se é uma resolução válida
                        match = re.match(r'^(\d+)x(\d+)$', resolucao)
                        if match:
                            w, h = int(match.group(1)), int(match.group(2))
                            if w >= 100 and h >= 100:
                                resolucao_valida = resolucao
                    
                    # Se não tem resolução válida, tenta extrair do arquivo
                    if not resolucao_valida:
                        resolucao_valida = self._get_resolucao_ffprobe(arquivo_final)
                        
                    # Se ainda não tem, mas o arquivo é grande o suficiente, assume que está ok
                    if not resolucao_valida and tamanho_mb > MIN_VIDEO_SIZE_MB:
                        resolucao_valida = "1920x1080"  # Valor padrão para evitar erro
                        print(f"[DEBUG] Usando resolução padrão: {resolucao_valida}")
                    
                    self.db.update_episodio_status(
                        episodio.id, 'completo', resolucao_valida, tamanho_mb
                    )
                    
                    # Formata nome do arquivo para mensagem de sucesso
                    # Formato: Nome Anime - SXXEXX
                    if temporada.isdigit():
                        temp_fmt = f"S{temporada.zfill(2)}"
                    else:
                        temp_fmt = f"S{temporada}"
                    nome_formatado = f"{nome_anime} - {temp_fmt}E{ep_num}"
                    
                    # Barra de progresso completa (100% verde)
                    barra_completa = self._criar_barra_progresso(100)
                    
                    # Mensagem de sucesso visual
                    print(f"\n{Colors.BOLD}{'═'*70}{Colors.RESET}")
                    print(f"{Colors.VERDE}  ✓ DOWNLOAD CONCLUÍDO COM SUCESSO{Colors.RESET}")
                    print(f"{Colors.BOLD}{'─'*70}{Colors.RESET}")
                    print(f"  {Colors.AMARELO}Arquivo:{Colors.RESET}   {nome_formatado}")
                    print(f"  {Colors.AMARELO}Tamanho:{Colors.RESET}   {tamanho_mb:.1f} MB")
                    print(f"  {Colors.AMARELO}Resolução:{Colors.RESET} {resolucao_valida or 'desconhecida'}")
                    print(f"  {Colors.AMARELO}Tempo:{Colors.RESET}     {tempo_decorrido}")
                    print(f"  {barra_completa}")
                    print(f"{Colors.BOLD}{'═'*70}{Colors.RESET}\n")
                    
                    self._log(
                        f"Episódio {ep_num} baixado com sucesso em {tempo_decorrido} "
                        f"({tamanho_mb:.1f} MB, {resolucao_valida or 'res desconhecida'})",
                        'success', episodio.anime_id
                    )
                    
                    # Notifica via WhatsApp (se configurado)
                    try:
                        from services.whatsapp import notificar_download_concluido
                        notificar_download_concluido(nome_anime, int(ep_num), tamanho_mb)
                    except Exception:
                        pass  # Não interrompe se notificação falhar

                    # Notifica via Telegram (se configurado)
                    try:
                        from services.telegram import get_notificador
                        notificador = get_notificador()
                        anime_info = self.db.get_anime(episodio.anime_id)
                        capa_path = anime_info.capa if anime_info else None
                        notificador.notificar_download_concluido(
                            anime_nome=nome_anime,
                            ep_numero=int(ep_num),
                            tamanho_mb=tamanho_mb,
                            resolucao=resolucao_valida,
                            capa_path=capa_path
                        )
                    except Exception:
                        pass  # Não interrompe se notificação falhar

                    self._atualizar_progresso(ep_num, {
                        'status': 'completo',
                        'mensagem': f'Completo em {tempo_decorrido}',
                        'resolucao': resolucao_valida,
                        'tamanho_mb': tamanho_mb
                    })
                    self._notificar_jellyfin(episodio.anime_id)
                    return True

                self._log(f"Episódio {ep_num}: Arquivo não verificado", 'warning', episodio.anime_id)
                self.db.update_episodio_status(episodio.id, 'erro', erro_msg='Arquivo não verificado')
                self._atualizar_progresso(ep_num, {'status': 'erro', 'mensagem': 'Arquivo não verificado'})
                return False
            else:
                self._log(f"Episódio {ep_num}: Download falhou", 'error', episodio.anime_id)
                self.db.update_episodio_status(episodio.id, 'erro', erro_msg='Download falhou')
                self._atualizar_progresso(ep_num, {'status': 'erro', 'mensagem': 'Download falhou'})

                # Notifica via Telegram (se configurado)
                try:
                    from services.telegram import get_notificador
                    notificador = get_notificador()
                    notificador.notificar_download_falhou(
                        anime_nome=nome_anime,
                        ep_numero=int(ep_num),
                        erro_msg='Download falhou'
                    )
                except Exception:
                    pass

                return False

        except Exception as e:
            self._log(f"Episódio {ep_num}: Erro - {str(e)}", 'error', episodio.anime_id)
            self.db.update_episodio_status(episodio.id, 'erro', erro_msg=str(e))
            self._atualizar_progresso(ep_num, {'status': 'erro', 'mensagem': str(e)})
            return False

    def _executar_download_ffmpeg(self, video_url: str, nome_arquivo: str, ep_num: str,
                                   tempo_inicio: float, anime_id: int) -> tuple:
        """Fallback: Executa download direto usando ffmpeg (para MP4/URLs que yt-dlp não consegue)."""
        import time, subprocess
        try:
            self._log(f"Episódio {ep_num}: Fallback ffmpeg para URL: {video_url[:60]}...", 'info', anime_id)
            print(f"\n[DEBUG] EP {ep_num} - Usando ffmpeg fallback para download direto")

            # Headers para o ffmpeg
            url_lower = video_url.lower()
            if 'incvideo1' in url_lower or 'filevideo' in url_lower:
                referer = "https://incvideo1.online/"
            elif 'topanimes' in url_lower or '/sbt/' in url_lower or 'doce-de-leite' in url_lower:
                referer = "https://topanimes.net/"
            elif 'discord' in url_lower:
                referer = None
            else:
                referer = "https://topanimes.net/"

            output_file = nome_arquivo.replace('%(ext)s', 'mp4')

            cmd = [
                'ffmpeg', '-y', '-v', 'error',
                '-reconnect', '1', '-reconnect_streamed', '1', '-reconnect_delay_max', '5',
                '-headers', f"User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36\r\n",
            ]
            if referer:
                cmd[-1] += f"Referer: {referer}\r\n"

            cmd.extend([
                '-i', video_url,
                '-c', 'copy',
                '-movflags', '+faststart',
                '-avoid_negative_ts', 'make_zero',
                '-use_editlist', '0',
                '-max_muxing_queue_size', '9999',
                '-map_chapters', '-1',
                '-fflags', '+genpts+discardcorrupt',
                '-bsf:a', 'aac_adtstoasc',
                output_file
            ])

            print(f"[DEBUG] Comando ffmpeg:\n{' '.join([c if ' ' not in c else f'\"{c}\"' for c in cmd])}\n")

            self._atualizar_progresso(ep_num, {
                'status': 'baixando', 'progresso': 50,
                'mensagem': 'Baixando via ffmpeg fallback...'
            })

            kwargs = {
                'stdout': subprocess.PIPE,
                'stderr': subprocess.STDOUT,
                'universal_newlines': True,
                'bufsize': 1,
                'encoding': 'utf-8',
                'errors': 'replace'
            }
            if sys.platform == 'win32':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

            proc = subprocess.Popen(cmd, **kwargs)

            for linha in proc.stdout:
                if self._stop_event.is_set():
                    proc.terminate()
                    return False, None
                linha = linha.rstrip()
                if linha:
                    print(f"[ffmpeg] {linha[:100]}")

            proc.wait()

            # Verifica se arquivo foi criado
            if os.path.exists(output_file):
                tamanho = os.path.getsize(output_file)
                tamanho_mb = tamanho / (1024 * 1024)
                if tamanho_mb > MIN_VIDEO_SIZE_MB:
                    self._log(f"Episódio {ep_num}: FFmpeg fallback concluído ({tamanho_mb:.1f} MB)", 'success', anime_id)
                    # Tenta extrair resolução
                    resolucao = self._get_resolucao_ffprobe(output_file)
                    return True, resolucao
                else:
                    self._log(f"Episódio {ep_num}: Arquivo muito pequeno após ffmpeg fallback ({tamanho_mb:.1f} MB)", 'warning', anime_id)
                    try:
                        os.remove(output_file)
                    except:
                        pass
            else:
                self._log(f"Episódio {ep_num}: Arquivo não criado após ffmpeg fallback", 'error', anime_id)

            return False, None
        except Exception as e:
            self._log(f"Episódio {ep_num}: Erro no ffmpeg fallback: {e}", 'error', anime_id)
            print(f"[DEBUG] Erro ffmpeg fallback: {e}")
            import traceback
            traceback.print_exc()
            return False, None

    def _executar_download(self, m3u8_url: str, nome_arquivo: str, ep_num: str,
                          tempo_inicio: float, anime_id: int) -> tuple:
        """Executa o download usando yt-dlp."""
        try:
            import sys

            # Encontra o caminho correto do yt-dlp (venv ou sistema)
            yt_dlp_path = shutil.which('yt-dlp')
            if not yt_dlp_path:
                # Fallback: usar via módulo Python
                yt_dlp_path = [sys.executable, '-m', 'yt_dlp']
            else:
                yt_dlp_path = [yt_dlp_path]

            cmd = yt_dlp_path + [
                "--no-warnings",
                "--newline",
                "--progress",
                "--no-colors",
                "--no-part",
                "--hls-prefer-native",
                "--no-hls-split-discontinuity",
                "--retries", "20",
                "--fragment-retries", "20",
                "--abort-on-unavailable-fragment",
                "--concurrent-fragments", "1",
                "--socket-timeout", "60",
                "--fixup", "detect_or_warn",
                "--merge-output-format", "mp4",
                "--remux-video", "mp4",
                "--no-check-certificates",
                "--buffer-size", "16K",
                "--http-chunk-size", "10M",
                # CORREÇÃO: Argumentos para garantir timeline correta e compatibilidade com Jellyfin
                "--postprocessor-args", "ffmpeg:-fflags +genpts+igndts+discardcorrupt -movflags +faststart -max_muxing_queue_size 9999 -map_chapters -1 -avoid_negative_ts make_zero -use_editlist 0 -bsf:a aac_adtstoasc",
                # NÃO usar --hls-use-mpegts: evita MPEG-TS intermediário que gera edit lists
                # problemáticos no remux para MP4 no Jellyfin
            ]

            # Determina o referer baseado na URL
            url_lower = m3u8_url.lower()
            if 'topanimes' in url_lower:
                referer = "https://topanimes.net/"
            elif 'googlevideo' in url_lower:
                referer = "https://www.blogger.com/"
            else:
                referer = "https://animesdigital.org/"

            # Headers específicos - apenas básicos para m3u8 direto
            # Se der erro 403, o yt-dlp tentará automaticamente
            cmd.extend([
                "--user-agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
                "--no-check-certificates",
            ])
            
            # Se for URL específica que precisa de referer
            if 'topanimes.net' in url_lower or '/sbt/' in url_lower or '/drm/' in url_lower:
                cmd.extend([
                    "--referer", "https://topanimes.net/",
                    "--add-header", "Referer:https://topanimes.net/",
                ])
            # incvideo1.online precisa de referer próprio ou nenhum (retorna 403 com referer topanimes)
            elif 'incvideo1.online' in url_lower or 'incvideo' in url_lower:
                cmd.extend([
                    "--referer", "https://incvideo1.online/",
                    "--add-header", "Referer:https://incvideo1.online/",
                ])
            # Discord CDN (usado por antivirus3) - sem referer específico, mas pode precisar de user-agent
            elif 'media.discordapp.net' in url_lower or 'cdn.discordapp.com' in url_lower:
                # Discord não precisa de referer, mas precisa de user-agent real
                pass

            # Verifica se a URL é válida
            if not m3u8_url.startswith('http'):
                self._log(f"Episódio {ep_num}: URL inválida (não começa com http): {m3u8_url[:50]}...", 
                         'error', anime_id)
                return False, None
            
            # Log do comando que será executado
            self._log(f"Episódio {ep_num}: Iniciando download de {m3u8_url[:60]}...", 
                     'info', anime_id)
            
            # Log do comando completo para debug
            cmd_str = ' '.join([f'"{c}"' if ' ' in c else c for c in cmd])
            print(f"\n[DEBUG] Comando yt-dlp:\n{cmd_str}\n")
            
            cmd.extend(["-o", nome_arquivo, m3u8_url])

            # Configuração do processo
            kwargs = {
                'stdout': subprocess.PIPE,
                'stderr': subprocess.STDOUT,
                'universal_newlines': True,
                'bufsize': 1,
                'encoding': 'utf-8',
                'errors': 'replace'
            }

            if sys.platform == 'win32':
                kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW

            proc = subprocess.Popen(cmd, **kwargs)

            ultimo_pct = 0
            ultima_linha = ""
            erro_404_detectado = False  # Flag para detectar erro 404 em qualquer linha
            erro_unsupported_detectado = False  # Flag para detectar "Unsupported URL"

            # Lê saída em tempo real
            ultimo_pct_reportado = 0
            for linha in proc.stdout:
                if self._stop_event.is_set():
                    proc.terminate()
                    return False, None

                linha = linha.rstrip()
                if not linha:
                    continue

                # Parse linha de progresso
                if '[download]' in linha:
                    pct_match = re.search(r'(\d+\.?\d*)%', linha)
                    if pct_match:
                        ultimo_pct = float(pct_match.group(1))
                        linha_limpa = re.sub(r'^\[download\]\s*', '', linha)
                        ultima_linha = linha_limpa
                        
                        # Extrair informações da linha do yt-dlp
                        # Formato: "12.3% of ~ 156.45MiB at 2.15MiB/s ETA 01:23"
                        info_extraida = self._extrair_info_download(linha_limpa, tempo_inicio)
                        
                        self._atualizar_progresso(ep_num, {
                            'status': 'baixando',
                            'progresso': ultimo_pct,
                            'mensagem': linha_limpa,
                            **info_extraida
                        })
                        
                        # Atualiza o console apenas quando o percentual mudar significativamente
                        # Só mostra a barra quando tiver pelo menos 0.10% de progresso (para ter dados significativos)
                        # Atualiza a cada 0.01% após atingir 0.10%
                        
                        # Só mostra se já atingiu 0.10% OU se já tinha começado a mostrar antes
                        deve_mostrar = ultimo_pct >= 0.10 or ultimo_pct_reportado > 0
                        
                        if deve_mostrar and (abs(ultimo_pct - ultimo_pct_reportado) >= 0.01 or ultimo_pct >= 100):
                            # Formata mensagem com informacoes extras e barra visual
                            msg_info = self._formatar_progresso_console(ep_num, ultimo_pct, info_extraida)
                            # Limpa linhas anteriores se nao for o primeiro progresso
                            if ultimo_pct_reportado > 0:
                                # Move cursor para cima e limpa (4 linhas: ep, barra, info, linha em branco)
                                print("\033[4A\033[J", end="")
                            print(msg_info, end="\n" if ultimo_pct >= 100 else "")
                            ultimo_pct_reportado = ultimo_pct

                elif 'ERROR' in linha or 'error' in linha.lower():
                    self._log(f"Ep {ep_num}: {linha[:100]}", 'warning', anime_id)
                    print(f"[Ep {ep_num} ERRO] {linha}")
                    # Detecta erro 404 em linhas de erro
                    if '404' in linha or 'Not Found' in linha:
                        erro_404_detectado = True
                        print(f"[DEBUG] Erro 404 detectado na linha de ERROR")
                    # Detecta Unsupported URL
                    if 'Unsupported URL' in linha or 'unsupported' in linha.lower():
                        erro_unsupported_detectado = True
                        print(f"[DEBUG] Unsupported URL detectado na linha de ERROR")
                elif 'WARNING' in linha:
                    print(f"[Ep {ep_num} AVISO] {linha}")
                    # Detecta erro 404 também em linhas de warning (yt-dlp às vezes coloca aqui)
                    if '404' in linha or 'Not Found' in linha:
                        erro_404_detectado = True
                        print(f"[DEBUG] Erro 404 detectado na linha de WARNING")
                    # Detecta Unsupported URL em warnings
                    if 'Unsupported URL' in linha or 'unsupported' in linha.lower():
                        erro_unsupported_detectado = True
                        print(f"[DEBUG] Unsupported URL detectado na linha de WARNING")

            proc.wait()
            
            # Aguarda mais um pouco para garantir que o arquivo foi fechado e muxado completamente
            import time
            time.sleep(3)
            
            # Verifica se ainda há processos do ffmpeg rodando (muxagem)
            print(f"[DEBUG] Verificando se arquivo foi finalizado...")
            tentativas = 0
            max_tentativas = 10
            while tentativas < max_tentativas:
                # Verifica se o arquivo existe e está acessível
                arquivo_pattern = nome_arquivo.replace('%(ext)s', '*.mp4')
                arquivos = glob.glob(arquivo_pattern)
                if arquivos:
                    # Tenta abrir o arquivo para ver se está pronto
                    try:
                        with open(arquivos[0], 'rb') as f:
                            # Lê alguns bytes para ver se o arquivo está acessível
                            f.read(1024)
                            f.seek(-1024, 2)
                            f.read()
                        print(f"[DEBUG] Arquivo pronto e acessível")
                        break
                    except:
                        pass
                time.sleep(2)
                tentativas += 1
                print(f"[DEBUG] Aguardando arquivo finalizar... ({tentativas}/{max_tentativas})")

            # Log do resultado em linhas separadas
            print(f"[Ep {ep_num}] Processo terminou - Código: {proc.returncode}, Progresso: {ultimo_pct}%")

            # Sucesso se: returncode 0 e progresso > 98%
            sucesso = (proc.returncode == 0 and ultimo_pct > 98)
            
            # Se falhou com erro 404, pode ser URL antiga/quebrada
            # Verifica na flag (erro em qualquer linha) ou na última linha
            if not sucesso and (erro_404_detectado or '404' in ultima_linha or 'Not Found' in ultima_linha):
                print(f"[DEBUG] Erro 404 detectado (flag={erro_404_detectado}), URL pode estar quebrada: {m3u8_url[:60]}...")
                # Não retorna ainda - deixa a função chamadora tentar re-extrair
                return False, "URL_404"

            # Se falhou com Unsupported URL, tenta re-extrair (pode ser player page em vez de stream)
            if not sucesso and (erro_unsupported_detectado or 'Unsupported URL' in ultima_linha):
                print(f"[DEBUG] Unsupported URL detectado (flag={erro_unsupported_detectado}), URL pode ser player page: {m3u8_url[:60]}...")
                return False, "URL_UNSUPPORTED"

            # Se falhou e a URL parece ser um vídeo direto (MP4), tenta ffmpeg fallback
            if not sucesso and m3u8_url.lower().endswith('.mp4'):
                print(f"[DEBUG] yt-dlp falhou para MP4 direto, tentando ffmpeg fallback: {m3u8_url[:60]}...")
                sucesso_fallback, resolucao_fallback = self._executar_download_ffmpeg(
                    m3u8_url, nome_arquivo, ep_num, tempo_inicio, anime_id
                )
                if sucesso_fallback:
                    return sucesso_fallback, resolucao_fallback

            # Se falhou e a URL é m3u8 do OdaCDN (doce-de-leite), tenta ffmpeg fallback também
            if not sucesso and ('cdn_stream.m3u8' in m3u8_url or '.m3u8' in m3u8_url):
                print(f"[DEBUG] yt-dlp falhou para m3u8, tentando ffmpeg fallback: {m3u8_url[:60]}...")
                sucesso_fallback, resolucao_fallback = self._executar_download_ffmpeg(
                    m3u8_url, nome_arquivo, ep_num, tempo_inicio, anime_id
                )
                if sucesso_fallback:
                    return sucesso_fallback, resolucao_fallback

            # Tenta extrair resolução do log
            resolucao = None
            # Procura por resolução no formato "1920x1080" ou similar nas linhas do download
            # Válido: largura entre 640-7680 e altura entre 360-4320 (resoluções de vídeo reais)
            if sucesso:
                # Primeiro, tenta extrair da última linha
                res_match = re.search(r'\b(\d{3,4})x(\d{3,4})\b', ultima_linha)
                
                # Se não encontrou ou é uma resolução muito pequena, procura em todo o stdout
                if not res_match:
                    # Recria o processo para capturar a saída completa e procurar resolução
                    # Ou usa ffprobe no arquivo final
                    pass
                
                if res_match:
                    width = int(res_match.group(1))
                    height = int(res_match.group(2))
                    # Valida se é uma resolução de vídeo válida
                    # Mínimo: 640x360 (nHD), Máximo: 7680x4320 (8K UHD)
                    if 640 <= width <= 7680 and 360 <= height <= 4320:
                        aspect_ratio = width / height
                        # Proporções válidas: 4:3 (1.33), 16:9 (1.78), 21:9 (2.33), etc
                        if 1.2 <= aspect_ratio <= 2.5:
                            resolucao = f"{width}x{height}"
                            print(f"[DEBUG] Resolução extraída do log: {resolucao}")
                
                # Se não conseguiu extrair do log, usa ffprobe no arquivo baixado
                if not resolucao:
                    arquivo_pattern = nome_arquivo.replace('%(ext)s', '*')
                    arquivos = glob.glob(arquivo_pattern)
                    
                    # Aguarda um momento para garantir que o arquivo foi fechado completamente
                    time.sleep(0.5)
                    
                    if arquivos:
                        # Filtra apenas arquivos de vídeo
                        extensoes_video = ['.mp4', '.mkv', '.avi', '.mov', '.webm', '.m4v']
                        arquivos_video = [f for f in arquivos 
                                         if any(f.lower().endswith(ext) for ext in extensoes_video)]
                        
                        if arquivos_video:
                            # Pega o maior arquivo (provavelmente o vídeo completo)
                            arquivo_maior = max(arquivos_video, key=os.path.getsize)
                            print(f"[DEBUG] Tentando extrair resolução via ffprobe de: {arquivo_maior}")
                            resolucao = self._get_resolucao_ffprobe(arquivo_maior)
                            if resolucao:
                                print(f"[DEBUG] Resolução extraída via ffprobe: {resolucao}")
                            else:
                                print(f"[DEBUG] ffprobe não retornou resolução válida")
                        else:
                            print(f"[DEBUG] Nenhum arquivo de vídeo encontrado em: {arquivos}")

            return sucesso, resolucao

        except Exception as e:
            self._log(f"Erro na execução do download: {e}", 'error', anime_id)
            print(f"[DEBUG] Exceção no download: {e}")
            import traceback
            traceback.print_exc()
            return False, None

    def baixar_multiplos(self, episodios: List[Episodio], nome_anime: str,
                        pasta_destino: str = None, max_paralelo: int = None,
                        temporada: str = "01", episodio_inicial: int = 1) -> Dict[int, bool]:
        """Baixa múltiplos episódios em paralelo."""
        max_paralelo = max_paralelo or MAX_PARALLEL_DOWNLOADS

        resultados = {}
        fila = list(episodios)
        threads = []
        lock = threading.Lock()

        def worker():
            while True:
                ep = None
                with lock:
                    if fila:
                        ep = fila.pop(0)
                if ep is None:
                    break

                sucesso = self.baixar_episodio(ep, nome_anime, pasta_destino, temporada, episodio_inicial)
                with lock:
                    resultados[ep.id] = sucesso

        # Inicia workers
        for _ in range(min(max_paralelo, len(episodios))):
            t = threading.Thread(target=worker)
            t.start()
            threads.append(t)

        # Aguarda todos terminarem
        for t in threads:
            t.join()

        return resultados

    def parar(self):
        """Sinaliza para parar downloads ativos."""
        self._stop_event.set()
