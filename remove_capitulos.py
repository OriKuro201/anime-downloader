#!/usr/bin/env python3
"""
Remove capítulos de arquivos MP4 (útil para Jellyfin)
Isso resolve problemas de navegação quando o arquivo volta pro início

Uso: python remove_capitulos.py <arquivo.mp4> ou <pasta>
"""

import sys
import os
import subprocess
import glob

def remover_capitulos_arquivo(arquivo):
    """Remove capítulos de um arquivo MP4."""
    print(f"\nProcessando: {arquivo}")
    
    if not os.path.exists(arquivo):
        print(f"  ❌ Arquivo não encontrado")
        return False
    
    arquivo_temp = arquivo + '.nochapters.mp4'
    
    cmd = [
        'ffmpeg', '-y',
        '-i', arquivo,
        '-c', 'copy',           # Copia sem re-encode
        '-map_chapters', '-1',  # Remove capítulos
        '-movflags', '+faststart',  # Moov no início
        arquivo_temp
    ]
    
    print(f"  Executando ffmpeg...")
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    
    if result.returncode == 0 and os.path.exists(arquivo_temp):
        tamanho_original = os.path.getsize(arquivo)
        tamanho_novo = os.path.getsize(arquivo_temp)
        
        print(f"  Tamanho original: {tamanho_original / 1024 / 1024:.1f} MB")
        print(f"  Tamanho novo: {tamanho_novo / 1024 / 1024:.1f} MB")
        
        if tamanho_novo > 50 * 1024 * 1024:  # Pelo menos 50MB
            # Backup do original
            arquivo_backup = arquivo + '.com_capitulos.bak'
            try:
                os.rename(arquivo, arquivo_backup)
                os.rename(arquivo_temp, arquivo)
                print(f"  ✅ Capítulos removidos!")
                print(f"  Backup salvo em: {arquivo_backup}")
                return True
            except Exception as e:
                print(f"  ❌ Erro ao substituir arquivo: {e}")
                if os.path.exists(arquivo_temp):
                    os.remove(arquivo_temp)
                return False
        else:
            print(f"  ❌ Arquivo gerado muito pequeno")
            os.remove(arquivo_temp)
            return False
    else:
        print(f"  ❌ ffmpeg falhou")
        if result.stderr:
            print(f"  Erro: {result.stderr[:200]}")
        return False

def processar_pasta(pasta):
    """Processa todos os MP4 em uma pasta."""
    print(f"\n{'='*60}")
    print(f"REMOVENDO CAPÍTULOS DE TODOS OS MP4")
    print(f"Pasta: {pasta}")
    print(f"{'='*60}\n")
    
    # Encontra todos os MP4
    padrao = os.path.join(pasta, '**', '*.mp4')
    arquivos = glob.glob(padrao, recursive=True)
    
    # Filtra arquivos temporários/backups
    arquivos = [f for f in arquivos if '.nochapters.' not in f and '.com_capitulos.' not in f and '.reparado.' not in f and '.original.' not in f]
    
    print(f"Encontrados {len(arquivos)} arquivos MP4\n")
    
    sucessos = 0
    falhas = 0
    
    for i, arquivo in enumerate(arquivos, 1):
        print(f"[{i}/{len(arquivos)}] ", end="")
        if remover_capitulos_arquivo(arquivo):
            sucessos += 1
        else:
            falhas += 1
    
    print(f"\n{'='*60}")
    print(f"RESUMO")
    print(f"{'='*60}")
    print(f"Total processados: {len(arquivos)}")
    print(f"Sucessos: {sucessos}")
    print(f"Falhas: {falhas}")
    print(f"{'='*60}\n")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python remove_capitulos.py <arquivo.mp4> ou <pasta>")
        print("\nExemplos:")
        print(r'  python3 remove_capitulos.py "/home/usuario/animes/S01E01.mp4"')
        print(r'  python3 remove_capitulos.py "/home/usuario/animes/"')
        sys.exit(1)
    
    caminho = sys.argv[1]
    
    if os.path.isfile(caminho):
        if remover_capitulos_arquivo(caminho):
            print(f"\n✅ CAPÍTULOS REMOVIDOS COM SUCESSO!")
            sys.exit(0)
        else:
            print(f"\n❌ FALHA AO REMOVER CAPÍTULOS")
            sys.exit(1)
    elif os.path.isdir(caminho):
        processar_pasta(caminho)
    else:
        print(f"❌ Caminho não encontrado: {caminho}")
        sys.exit(1)
