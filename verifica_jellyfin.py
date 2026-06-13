#!/usr/bin/env python3
"""
Verifica se um arquivo de vídeo está compatível com Jellyfin
Uso: python verifica_jellyfin.py <caminho_do_arquivo>
"""

import sys
import os
import subprocess
import json

def verificar_compatibilidade(caminho):
    print(f"\n{'='*70}")
    print(f"VERIFICAÇÃO DE COMPATIBILIDADE COM JELLYFIN")
    print(f"{'='*70}")
    print(f"Arquivo: {caminho}\n")
    
    if not os.path.exists(caminho):
        print("❌ Arquivo não existe!")
        return False
    
    # Verifica com ffprobe formato JSON
    try:
        cmd = ['ffprobe', '-v', 'quiet', '-print_format', 'json', 
               '-show_format', '-show_streams', caminho]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if result.returncode != 0:
            print(f"❌ ffprobe falhou: {result.stderr[:200]}")
            return False
        
        data = json.loads(result.stdout)
        
        print("📋 INFORMAÇÕES DO CONTAINER:")
        print(f"{'─'*70}")
        
        format_info = data.get('format', {})
        print(f"  Formato: {format_info.get('format_name', 'Desconhecido')}")
        print(f"  Nome: {format_info.get('format_long_name', 'Desconhecido')}")
        print(f"  Duração: {format_info.get('duration', 'Desconhecida')} segundos")
        print(f"  Tamanho: {int(format_info.get('size', 0)) / 1024 / 1024:.2f} MB")
        print(f"  Bitrate: {format_info.get('bit_rate', 'Desconhecido')}")
        
        # Verifica streams
        print(f"\n📹 STREAMS DE VÍDEO:")
        print(f"{'─'*70}")
        
        streams_video = [s for s in data.get('streams', []) if s.get('codec_type') == 'video']
        streams_audio = [s for s in data.get('streams', []) if s.get('codec_type') == 'audio']
        
        if not streams_video:
            print("  ❌ Nenhum stream de vídeo encontrado!")
            return False
        
        for i, stream in enumerate(streams_video):
            print(f"  Stream #{i}:")
            print(f"    Codec: {stream.get('codec_name', 'Desconhecido')}")
            print(f"    Codec longo: {stream.get('codec_long_name', 'Desconhecido')}")
            print(f"    Resolução: {stream.get('width', '?')}x{stream.get('height', '?')}")
            print(f"    Pix fmt: {stream.get('pix_fmt', 'Desconhecido')}")
            print(f"    Profile: {stream.get('profile', 'Desconhecido')}")
            print(f"    Nível: {stream.get('level', 'Desconhecido')}")
            
            # Verifica compatibilidade
            codec = stream.get('codec_name', '').lower()
            if codec in ['h264', 'avc']:
                print(f"    ✅ Codec H.264 - Muito compatível com Jellyfin")
            elif codec in ['hevc', 'h265']:
                print(f"    ⚠️ Codec H.265/HEVC - Pode precisar de transcodificação")
            elif codec == 'png':
                print(f"    ❌ Isso é uma imagem PNG, não vídeo!")
                return False
            else:
                print(f"    ⚠️ Codec {codec} - Verificar compatibilidade")
        
        print(f"\n🔊 STREAMS DE ÁUDIO:")
        print(f"{'─'*70}")
        
        if not streams_audio:
            print("  ⚠️ Nenhum stream de áudio encontrado!")
        else:
            for i, stream in enumerate(streams_audio):
                print(f"  Stream #{i}:")
                print(f"    Codec: {stream.get('codec_name', 'Desconhecido')}")
                print(f"    Canais: {stream.get('channels', 'Desconhecido')}")
                print(f"    Taxa: {stream.get('sample_rate', 'Desconhecido')} Hz")
        
        # Verifica moov atom
        print(f"\n📦 ESTRUTURA DO ARQUIVO (moov atom):")
        print(f"{'─'*70}")
        
        # Lê os primeiros bytes para verificar
        with open(caminho, 'rb') as f:
            header = f.read(100)
            if b'moov' in header[:50]:
                print("  ✅ Moov atom está no INÍCIO (ótimo para streaming)")
            elif b'moov' in header:
                print("  ⚠️ Moov atom está próximo ao início (aceitável)")
            else:
                # Procura em mais partes do arquivo
                f.seek(0, 2)  # Vai para o final
                size = f.tell()
                f.seek(size // 2)  # Meio do arquivo
                mid = f.read(10000)
                if b'moov' in mid:
                    print("  ⚠️ Moov atom está no MEIO do arquivo (pode causar problemas)")
                else:
                    f.seek(-10000, 2)  # 10KB antes do final
                    end = f.read()
                    if b'moov' in end:
                        print("  ❌ Moov atom está no FINAL (pode causar buffering no Jellyfin)")
                        print("  💡 Dica: Reprocesse com 'ffmpeg -movflags +faststart'")
                    else:
                        print("  ❓ Moov atom não encontrado (arquivo pode estar corrompido)")
        
        # Testa se pode ser aberto
        print(f"\n🧪 TESTE DE REPRODUÇÃO:")
        print(f"{'─'*70}")
        
        # Tenta extrair 1 segundo do vídeo para testar
        teste_cmd = [
            'ffmpeg', '-v', 'error',
            '-i', caminho,
            '-ss', '00:00:00',
            '-t', '1',
            '-f', 'null',
            '-'
        ]
        
        result = subprocess.run(teste_cmd, capture_output=True, text=True, timeout=300)
        if result.returncode == 0:
            print("  ✅ Arquivo pode ser decodificado sem erros")
        else:
            print("  ⚠️ Erros encontrados ao decodificar:")
            for linha in result.stderr.split('\n')[:5]:
                if linha.strip():
                    print(f"    {linha[:100]}")
        
        print(f"\n{'='*70}")
        print("RESUMO")
        print(f"{'='*70}")
        
        if streams_video and streams_video[0].get('codec_name', '').lower() in ['h264', 'avc']:
            print("✅ Arquivo compatível com Jellyfin (H.264)")
            if streams_audio:
                print("✅ Com áudio")
            else:
                print("⚠️ Sem áudio detectado")
            return True
        else:
            print("⚠️ Verificar codec do vídeo")
            return False
            
    except Exception as e:
        print(f"❌ Erro ao verificar: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Uso: python verifica_jellyfin.py <caminho_do_arquivo>")
        print("\nExemplo:")
        print(r'  python3 verifica_jellyfin.py "/home/usuario/animes/S01E01.mp4"')
        sys.exit(1)
    
    caminho = sys.argv[1]
    verificar_compatibilidade(caminho)
