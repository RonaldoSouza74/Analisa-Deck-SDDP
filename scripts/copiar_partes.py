"""Planeja a cópia de um caso SDDP em partes, do tamanho do espaço livre no destino, e lembra o que já
foi copiado (usado pelo copiar_caso_winscp_em_partes.bat).

Útil quando o destino não tem espaço para o caso inteiro, por exemplo uma pasta do OneDrive: copia o
que cabe, o OneDrive envia para a nuvem, você usa "Liberar espaço" e roda de novo para copiar o resto.
A memória fica em <destino>\\copiados_winscp.txt (nome e tamanho de cada .bin já copiado por inteiro).

Uso (pelos .bat):
  python copiar_partes.py planejar  <origem> <destino> <folga_GB> <arquivo_saida>
  python copiar_partes.py registrar <origem> <destino>
<origem> = a lista .xml gravada pelo WinSCP (copiar_caso_winscp_em_partes.bat) ou uma pasta do Windows
(copiar_caso_local_em_partes.bat). Com a pasta, a seleção sai separada por espaços (para o robocopy);
com o .xml, separada por ";" (máscara do WinSCP).
Códigos de saída do "planejar": 0 = há arquivos para copiar agora (máscara no arquivo de saída);
3 = falta copiar, mas nada cabe no espaço livre agora; 4 = tudo já copiado.
"""
import os
import shutil
import sys
import xml.etree.ElementTree as ET

BINS = ['gergnd.bin', 'vergnd.bin', 'businj.bin', 'bus_inj.bin', 'cmgbus.bin', 'acline_flow.bin',
        'transformer_flow.bin', 'interc.bin', 'envetu.bin', 'gerhid.bin', 'gerter.bin', 'demxba.bin', 'cmgsuc.bin',
        'cmglnk.bin', 'sumcir.bin', 'lscsup.bin', 'lscinf.bin', 'dclink.bin', 'gerbat.bin', 'batstg.bin',
        'batstgi.bin', 'bus_losses.bin', 'pothid.bin', 'qturbi.bin', 'qverti.bin']
MEMORIA = 'copiados_winscp.txt'
GB = 1024 ** 3
HORA = {}              # data de modificação de cada .bin na origem (só com origem numa pasta do Windows)


def tamanhos_no_servidor(xml):
    """{nome: bytes} dos arquivos da listagem (ls) gravada pelo WinSCP com /xmllog."""
    raiz = ET.parse(xml).getroot()
    out = {}
    for el in raiz.iter():
        if el.tag.split('}')[-1] != 'file':
            continue
        campos = {c.tag.split('}')[-1]: c.get('value') for c in el}
        if campos.get('filename') and campos.get('size') and campos.get('type', '-') == '-':
            out[campos['filename']] = int(campos['size'])
    return out


def tamanhos_na_pasta(pasta):
    """{nome: bytes} dos .bin da lista que existem numa pasta do Windows (ex.: \\\\servidor\\caso)."""
    out = {}
    for b in BINS:
        f = os.path.join(pasta, b)
        if os.path.isfile(f):
            out[b] = os.path.getsize(f)
            HORA[b] = os.path.getmtime(f)
    return out


def memoria(destino):
    arq = os.path.join(destino, MEMORIA)
    feitos = {}
    if os.path.exists(arq):
        for ln in open(arq, encoding='utf-8'):
            p = ln.strip().split(';')
            if len(p) >= 2 and p[1].isdigit():
                feitos[p[0]] = int(p[1])
    return feitos


def completo_no_destino(nome, tam, destino):
    """O arquivo do destino está inteiro? Mesmo tamanho e, com origem no Windows, a mesma data de modificação.
    (O robocopy grava a data 01/01/1980 enquanto copia e só põe a data certa no fim; o WinSCP usa um
    .filepart enquanto copia. Assim um arquivo interrompido nunca passa por inteiro.) Um arquivo do
    OneDrive com "Liberar espaço" continua com o tamanho e a data certos, só que na nuvem."""
    loc = os.path.join(destino, nome)
    if not (os.path.exists(loc) and os.path.getsize(loc) == tam):
        return False
    return nome not in HORA or abs(os.path.getmtime(loc) - HORA[nome]) <= 2


def ja_copiado(nome, tam, destino, feitos):
    return feitos.get(nome) == tam or completo_no_destino(nome, tam, destino)


def ja_ocupado(nome, destino):
    """Bytes que uma cópia interrompida deste arquivo já ocupa no destino (o arquivo ou o .filepart)."""
    t = 0
    for f in (nome, nome + '.filepart'):
        loc = os.path.join(destino, f)
        if os.path.exists(loc):
            t += os.path.getsize(loc)
    return t


def main():
    modo, origem, destino = sys.argv[1], sys.argv[2].strip().strip('"'), sys.argv[3].strip().strip('"')
    pasta = os.path.isdir(origem)
    tam = tamanhos_na_pasta(origem) if pasta else tamanhos_no_servidor(origem)
    if not tam:
        sys.exit('ERRO: não achei os .bin do caso na origem (confira o caminho da pasta do caso).')
    feitos = memoria(destino)
    lista = [b for b in BINS if b in tam]
    if modo == 'registrar':
        with open(os.path.join(destino, MEMORIA), 'a', encoding='utf-8') as f:
            for b in lista:
                if feitos.get(b) != tam[b] and completo_no_destino(b, tam[b], destino):
                    f.write(f'{b};{tam[b]}\n')
                    feitos[b] = tam[b]
        faltam = [b for b in lista if not ja_copiado(b, tam[b], destino, feitos)]
        print(f'\nCopiados por inteiro: {len(lista) - len(faltam)} de {len(lista)} arquivos .bin.')
        if faltam:
            gb = f'{sum(tam[b] for b in faltam) / GB:,.1f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
            print(f'Faltam {len(faltam)} ({gb} GB): {", ".join(faltam)}')
        return
    folga = float(sys.argv[4]) * GB
    saida = sys.argv[5]
    livre = shutil.disk_usage(destino).free - folga
    faltam = [b for b in lista if not ja_copiado(b, tam[b], destino, feitos)]
    if not faltam:
        print('Todos os .bin do caso já foram copiados por inteiro.')
        sys.exit(4)
    agora, resto = [], livre
    retomar = [b for b in faltam if ja_ocupado(b, destino) > 0]
    for b in retomar + [b for b in faltam if b not in retomar]:      # o interrompido vem primeiro
        precisa = max(tam[b] - ja_ocupado(b, destino), 0)            # o pedaço já copiado já ocupa espaço
        if precisa <= resto:
            agora.append(b)
            resto -= precisa
    br = lambda x: f'{x / GB:,.1f}'.replace(',', 'X').replace('.', ',').replace('X', '.')  # noqa: E731
    print(f'Espaço livre no destino (descontada a folga): {br(max(livre, 0))} GB')
    print(f'Já copiados: {len(lista) - len(faltam)} arquivos. Faltam {len(faltam)} ({br(sum(tam[b] for b in faltam))} GB).')
    if not agora:
        maior = min(tam[b] for b in faltam)
        print(f'Nenhum arquivo que falta cabe agora (o menor tem {br(maior)} GB).')
        sys.exit(3)
    if retomar:
        print(f'Cópia interrompida antes, retomada agora: {", ".join(retomar)}')
    print(f'Nesta rodada: {len(agora)} arquivos ({br(sum(tam[b] for b in agora))} GB): {", ".join(agora)}')
    with open(saida, 'w', encoding='utf-8') as f:
        f.write((' '.join(agora) if pasta else ';'.join(agora)) + '\n')
    sys.exit(0)


if __name__ == '__main__':
    main()
