#!/usr/bin/env python3
"""
Corrige arquivos MP4 para Jellyfin (move moov atom para o início)
Uso: python corrige_jellyfin.py <caminho_arquivo_ou_pasta>
"""

import sys
import os
import subprocess
import glob

def corrigir_arquivo(caminho):
    """Corrige um arquivo MP4 para Jellyfin."""
    print(f"\nCorrigindo: {caminho}")
    
    arquivo_temp = caminho + '.jellyfin.mp4'
    
    cmd = [
        'ffmpeg', '-y',
        '-fflags', '+genpts+discardcorrupt',
        '-i', caminho,
        '-c', 'copy',
        '-map_chapters', '-1',  # Remove capítulos
        '-movflags', '+faststart',
        '-avoid_negative_ts', 'make_zero',
        '-use_editlist', '0',  # ESSENCIAL: remove edit lists que quebram seek no Jellyfin
        '-max_muxing_queue_size', '9999',
        '-bsf:a', 'aac_adtstoasc',
        arquivo_temp
    ]
    
    print(f"  Executando ffmpeg...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    
    if result.returncode == 0 and os.path.exists(arquivo_temp):
        tamanho_original = os.path.getsize(caminho)
        tamanho_novo = os.path.getsize(arquivo_temp)
        
        if tamanho_novo > 50 * 1024 * 1024:  # Pelo menos 50MB
            # Substitui o arquivo original
            os.remove(caminho)
            os.rename(arquivo_temp, caminho)
            print(f"  ✅ Corrigido! {tamanho_original/1024/1024:.1f}MB -> {tamanho_novo/1024/1024:.1f}MB")
            return True
        else:
            print(f"  ❌ Arquivo corrigido muito pequeno")
            os.remove(arquivo_temp)
            return False
    else:
        print(f"  ❌ Falha ao corrigir")
        if os.path.exists(arquivo_temp):
            os.remove(arquivo_temp)
        return False

def processar_pasta(pasta):
    """Processa todos os MP4 em uma pasta."""
    print(f"\nProcessando pasta: {pasta}")
    
    # Encontra todos os MP4
    padrao = os.path.join(pasta, '**', '*.mp4')
    arquivos = glob.glob(padrao, recursive=True)
    
    print(f"Encontrados {len(arquivos)} arquivos MP4")
    
    corrigidos = 0
    for arquivo in arquivos:
        # Verifica se precisa corrigir (moov atom no final)
        with open(arquivo, 'rb') as f:
            # Lê primeiro e último MB
            f.seek(0)
            inicio = f.read(1024 * 1024)
            
            f.seek(-1024 * 1024, 2)
            fim = f.read()
            
            if b'moov' not in inicio and b'moov' in fim:
                print(f"\n  Detectado moov atom no final: {os.path.basename(arquivo)}")
                if corrigir_arquivo(arquivo):
                    corrigidos += 1
            else:
                print(f"  ✅ Já está ok: {os.path.basename(arquivo)}")
    
    print(f"\n{'='*60}")
    print(f"Total corrigidos: {corrigidos}/{len(arquivos)}")
    print(f"{'='*60}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python corrige_jellyfin.py <arquivo.mp4> ou <pasta>")
        print("\nExemplos:")
        print(r'  python3 corrige_jellyfin.py "/home/usuario/animes/S01E01.mp4"')
        print(r'  python3 corrige_jellyfin.py "/home/usuario/animes/"')
        sys.exit(1)
    
    caminho = sys.argv[1]
    
    if os.path.isfile(caminho):
        corrigir_arquivo(caminho)
    elif os.path.isdir(caminho):
        processar_pasta(caminho)
    else:
        print(f"Caminho não encontrado: {caminho}")
