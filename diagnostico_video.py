#!/usr/bin/env python3
"""
Script de diagnóstico para verificar arquivos de vídeo baixados.
Uso: python diagnostico_video.py <caminho_do_arquivo>
"""

import sys
import os
import subprocess
import re

def verificar_arquivo(caminho):
    print(f"\n{'='*60}")
    print(f"DIAGNÓSTICO: {caminho}")
    print(f"{'='*60}\n")
    
    if not os.path.exists(caminho):
        print("❌ Arquivo não existe!")
        return False
    
    tamanho = os.path.getsize(caminho)
    print(f"✓ Arquivo existe")
    print(f"  Tamanho: {tamanho / 1024 / 1024:.2f} MB ({tamanho} bytes)")
    
    # Verifica se pode ser lido
    try:
        with open(caminho, 'rb') as f:
            header = f.read(20)
            print(f"  Header (hex): {header.hex()}")
            
            # Detecta formato pelo header
            if header[:4] == b'\x00\x00\x00\x1c' or b'ftyp' in header[:20]:
                print(f"  Formato detectado: MP4/ISO")
            elif header[:4] == b'\x1aE\xdf\xa3':
                print(f"  Formato detectado: MKV (Matroska)")
            elif header[:3] == b'\x00\x00\x01' or header[:4] == b'\x00\x00\x00\x01':
                print(f"  Formato detectado: MPEG-TS")
            else:
                print(f"  Formato: Desconhecido ou corrompido")
    except Exception as e:
        print(f"  ❌ Erro ao ler arquivo: {e}")
    
    # Verifica com ffprobe
    print(f"\n{'─'*60}")
    print("Verificação com ffprobe:")
    print(f"{'─'*60}")
    
    try:
        # Verificação completa
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', '-show_streams', caminho]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode == 0 and result.stdout:
            import json
            data = json.loads(result.stdout)
            streams = data.get('streams', [])
            
            print(f"  ✓ ffprobe conseguiu analisar o arquivo")
            print(f"  Total de streams: {len(streams)}")
            
            for stream in streams:
                codec_type = stream.get('codec_type', 'unknown')
                codec = stream.get('codec_name', 'unknown')
                
                if codec_type == 'video':
                    width = stream.get('width', '?')
                    height = stream.get('height', '?')
                    duration = stream.get('duration', '?')
                    print(f"  📹 Vídeo: {codec} {width}x{height} (duração: {duration})")
                elif codec_type == 'audio':
                    print(f"  🔊 Áudio: {codec}")
                else:
                    print(f"  📦 Outro ({codec_type}): {codec}")
        else:
            print(f"  ❌ ffprobe falhou (returncode: {result.returncode})")
            if result.stderr:
                print(f"  Erro: {result.stderr[:200]}")
    except Exception as e:
        print(f"  ❌ Erro ao executar ffprobe: {e}")
    
    # Verifica com ffmpeg
    print(f"\n{'─'*60}")
    print("Verificação com ffmpeg:")
    print(f"{'─'*60}")
    
    try:
        cmd = ['ffmpeg', '-v', 'error', '-i', caminho, '-f', 'null', '-']
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        stderr = result.stderr
        
        # Extrai informações do stderr
        print(f"  Return code: {result.returncode}")
        
        if 'Stream #' in stderr:
            print(f"  ✓ ffmpeg detectou streams")
            
            # Procura por vídeo
            video_match = re.search(r'Stream #\d+:\d+: Video: (\w+).*?(\d+)x(\d+)', stderr)
            if video_match:
                codec = video_match.group(1)
                w = video_match.group(2)
                h = video_match.group(3)
                print(f"  📹 Vídeo detectado: {codec} {w}x{h}")
            
            # Procura por áudio
            audio_match = re.search(r'Stream #\d+:\d+: Audio: (\w+)', stderr)
            if audio_match:
                print(f"  🔊 Áudio detectado: {audio_match.group(1)}")
        else:
            print(f"  ⚠️ ffmpeg não detectou streams claramente")
            
        # Mostra erros se houver
        if result.returncode != 0 and stderr:
            print(f"\n  Erros detectados:")
            linhas_erro = [l for l in stderr.split('\n') if l.strip() and 'error' in l.lower()]
            for linha in linhas_erro[:5]:
                print(f"    - {linha[:100]}")
                
    except Exception as e:
        print(f"  ❌ Erro ao executar ffmpeg: {e}")
    
    # Tentativa de reparo
    print(f"\n{'─'*60}")
    print("Teste de reparo com ffmpeg:")
    print(f"{'─'*60}")
    
    arquivo_reparado = caminho + '.teste_reparo.mp4'
    try:
        cmd = [
            'ffmpeg', '-y', '-fflags', '+genpts+discardcorrupt',
            '-i', caminho, '-c', 'copy', '-movflags', 'faststart',
            '-avoid_negative_ts', 'make_zero',
            arquivo_reparado
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode == 0 and os.path.exists(arquivo_reparado):
            tamanho_rep = os.path.getsize(arquivo_reparado)
            print(f"  ✓ Reparo concluído")
            print(f"    Arquivo: {arquivo_reparado}")
            print(f"    Tamanho: {tamanho_rep / 1024 / 1024:.2f} MB")
            
            # Limpa arquivo de teste
            os.remove(arquivo_reparado)
            print(f"    (arquivo de teste removido)")
        else:
            print(f"  ❌ Reparo falhou")
            if result.stderr:
                print(f"    Erro: {result.stderr[:200]}")
    except Exception as e:
        print(f"  ❌ Erro no reparo: {e}")
    
    print(f"\n{'='*60}")
    print("DIAGNÓSTICO CONCLUÍDO")
    print(f"{'='*60}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python diagnostico_video.py <caminho_do_arquivo>")
        print("\nExemplo:")
        print('  python3 diagnostico_video.py "/home/usuario/animes/Anime - S01E01.mp4"')
        sys.exit(1)
    
    caminho = sys.argv[1]
    verificar_arquivo(caminho)
