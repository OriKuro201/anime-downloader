#!/usr/bin/env python3
"""
Verifica a resolução real de um arquivo de vídeo
Compara diferentes métodos de detecção
"""

import sys
import subprocess
import json

def verificar_resolucao(arquivo):
    print(f"\n{'='*60}")
    print(f"VERIFICAÇÃO DE RESOLUÇÃO")
    print(f"{'='*60}")
    print(f"Arquivo: {arquivo}\n")
    
    # Método 1: ffprobe CSV simples
    print("MÉTODO 1: ffprobe CSV (width,height)")
    print("─"*60)
    cmd1 = ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
            '-show_entries', 'stream=width,height', '-of', 'csv=p=0', arquivo]
    result1 = subprocess.run(cmd1, capture_output=True, text=True)
    if result1.returncode == 0:
        print(f"  Saída: {result1.stdout.strip()}")
    else:
        print(f"  Erro: {result1.stderr}")
    
    # Método 2: ffprobe JSON completo
    print(f"\nMÉTODO 2: ffprobe JSON completo")
    print("─"*60)
    cmd2 = ['ffprobe', '-v', 'quiet', '-print_format', 'json', 
            '-show_streams', arquivo]
    result2 = subprocess.run(cmd2, capture_output=True, text=True)
    if result2.returncode == 0:
        data = json.loads(result2.stdout)
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'video':
                w = stream.get('width')
                h = stream.get('height')
                codec = stream.get('codec_name')
                print(f"  Codec: {codec}")
                print(f"  Width: {w}")
                print(f"  Height: {h}")
                print(f"  Resolução: {w}x{h}")
                
                # Verifica aspect ratio
                if w and h:
                    aspect = w / h
                    print(f"  Aspect Ratio: {aspect:.2f}")
                    if 1.7 <= aspect <= 1.8:
                        print(f"  ✅ Parece ser 16:9 (Full HD)")
                    elif 0.5 <= aspect <= 0.6:
                        print(f"  ⚠️ Aspecto estranho - pode estar trocado!")
    
    # Método 3: MediaInfo (se disponível)
    print(f"\nMÉTODO 3: MediaInfo")
    print("─"*60)
    try:
        cmd3 = ['mediainfo', '--Inform=Video;%Width%x%Height%', arquivo]
        result3 = subprocess.run(cmd3, capture_output=True, text=True)
        if result3.returncode == 0:
            print(f"  Resolução: {result3.stdout.strip()}")
        else:
            print(f"  MediaInfo não disponível")
    except:
        print(f"  MediaInfo não encontrado")
    
    # Resumo
    print(f"\n{'='*60}")
    print(f"RESUMO")
    print(f"{'='*60}")
    print(f"Resolução correta deve ser: 1920x1080 (para Full HD)")
    print(f"Se aparecer 1080x1920 ou 1080x1425, está TROCADO!")
    print(f"{'='*60}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python verifica_resolucao.py <arquivo.mp4>")
        sys.exit(1)
    
    verificar_resolucao(sys.argv[1])
