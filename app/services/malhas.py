"""F6-14: leitura de sólidos e superfícies (OBJ e DXF 3DFACE) para o visualizador 3D.

Os ficheiros exportados do Leapfrog, Micromine, Surpac ou Datamine em OBJ ou DXF ficam guardados já
lidos: vértices nas coordenadas do projecto e faces em triângulos. Se a malha for fechada (cada aresta
partilhada por exactamente duas faces), calcula-se o volume (F6-16).

O formato .00t do Surpac é binário e não é lido aqui: exporte o sólido para DXF ou OBJ no Surpac.
"""
from __future__ import annotations

from collections import Counter

MAX_BYTES = 15 * 1024 * 1024
MAX_TRIANGULOS = 250_000
CASAS = 3  # milímetros: junta vértices repetidos (o DXF repete os cantos de cada face)


class ErroMalha(ValueError):
    pass


class _Construtor:
    def __init__(self) -> None:
        self.vertices: list[tuple[float, float, float]] = []
        self.indice: dict[tuple[float, float, float], int] = {}
        self.faces: list[tuple[int, int, int]] = []

    def vertice(self, x: float, y: float, z: float) -> int:
        chave = (round(x, CASAS), round(y, CASAS), round(z, CASAS))
        i = self.indice.get(chave)
        if i is None:
            i = self.indice[chave] = len(self.vertices)
            self.vertices.append(chave)
        return i

    def poligono(self, indices: list[int]) -> None:
        # triangulação em leque; descarta faces degeneradas
        for k in range(1, len(indices) - 1):
            a, b, c = indices[0], indices[k], indices[k + 1]
            if len({a, b, c}) == 3:
                self.faces.append((a, b, c))
        if len(self.faces) > MAX_TRIANGULOS:
            raise ErroMalha(f"A malha tem mais de {MAX_TRIANGULOS:,} triângulos: simplifique-a antes de carregar"
                            .replace(",", " "))


def _texto(conteudo: bytes) -> str:
    for codificacao in ("utf-8-sig", "latin-1"):
        try:
            return conteudo.decode(codificacao)
        except UnicodeDecodeError:
            continue
    raise ErroMalha("Não foi possível ler o ficheiro como texto")


def ler_obj(texto: str) -> _Construtor:
    c = _Construtor()
    brutos: list[tuple[float, float, float]] = []
    mapa: dict[int, int] = {}
    for numero, linha in enumerate(texto.splitlines(), start=1):
        partes = linha.split()
        if not partes:
            continue
        if partes[0] == "v":
            try:
                brutos.append((float(partes[1]), float(partes[2]), float(partes[3])))
            except (IndexError, ValueError):
                raise ErroMalha(f"Vértice inválido na linha {numero}") from None
        elif partes[0] == "f":
            indices = []
            for p in partes[1:]:
                try:
                    i = int(p.split("/")[0])
                except ValueError:
                    raise ErroMalha(f"Face inválida na linha {numero}") from None
                i = i - 1 if i > 0 else len(brutos) + i  # índices negativos contam do fim
                if not 0 <= i < len(brutos):
                    raise ErroMalha(f"A face da linha {numero} refere um vértice inexistente")
                if i not in mapa:
                    mapa[i] = c.vertice(*brutos[i])
                indices.append(mapa[i])
            c.poligono(indices)
    return c


def ler_dxf(texto: str) -> _Construtor:
    """Lê as entidades 3DFACE (o que os softwares de modelação exportam para sólidos e superfícies)."""
    linhas = [l.strip() for l in texto.splitlines()]
    pares = list(zip(linhas[0::2], linhas[1::2]))
    c = _Construtor()
    i = 0
    while i < len(pares):
        codigo, valor = pares[i]
        if codigo == "0" and valor.upper() == "3DFACE":
            cantos: dict[str, float] = {}
            i += 1
            while i < len(pares) and pares[i][0] != "0":
                cod, val = pares[i]
                if cod in ("10", "20", "30", "11", "21", "31", "12", "22", "32", "13", "23", "33"):
                    try:
                        cantos[cod] = float(val)
                    except ValueError:
                        raise ErroMalha("Coordenada inválida numa 3DFACE do DXF") from None
                i += 1
            pontos = []
            for n in "0123":
                if f"1{n}" in cantos:
                    pontos.append((cantos[f"1{n}"], cantos.get(f"2{n}", 0.0), cantos.get(f"3{n}", 0.0)))
            indices: list[int] = []
            for p in pontos:
                v = c.vertice(*p)
                if v not in indices:  # a 4.ª esquina repete a 3.ª nos triângulos
                    indices.append(v)
            if len(indices) >= 3:
                c.poligono(indices)
            continue
        i += 1
    return c


def _volume_e_fechada(c: _Construtor) -> tuple[float | None, bool]:
    arestas: Counter = Counter()
    for a, b, d in c.faces:
        for u, v in ((a, b), (b, d), (d, a)):
            arestas[(min(u, v), max(u, v))] += 1
    fechada = bool(arestas) and all(n == 2 for n in arestas.values())
    if not fechada:
        return None, False
    # volume pelo teorema da divergência, em coordenadas relativas ao primeiro vértice (evita perda de precisão UTM)
    ox, oy, oz = c.vertices[0]
    total = 0.0
    for a, b, d in c.faces:
        x1, y1, z1 = (c.vertices[a][0] - ox, c.vertices[a][1] - oy, c.vertices[a][2] - oz)
        x2, y2, z2 = (c.vertices[b][0] - ox, c.vertices[b][1] - oy, c.vertices[b][2] - oz)
        x3, y3, z3 = (c.vertices[d][0] - ox, c.vertices[d][1] - oy, c.vertices[d][2] - oz)
        total += x1 * (y2 * z3 - y3 * z2) - x2 * (y1 * z3 - y3 * z1) + x3 * (y1 * z2 - y2 * z1)
    return round(abs(total) / 6.0, 2), True


def ler(nome_ficheiro: str, conteudo: bytes) -> dict:
    if not conteudo:
        raise ErroMalha("O ficheiro está vazio")
    if len(conteudo) > MAX_BYTES:
        raise ErroMalha("O ficheiro excede 15 MB: simplifique a malha ou divida-a por domínio")
    extensao = nome_ficheiro.rsplit(".", 1)[-1].lower() if "." in nome_ficheiro else ""
    if extensao == "obj":
        c = ler_obj(_texto(conteudo))
    elif extensao == "dxf":
        c = ler_dxf(_texto(conteudo))
    elif extensao == "00t":
        raise ErroMalha("O .00t do Surpac é binário: exporte o sólido para DXF ou OBJ e carregue esse ficheiro")
    else:
        raise ErroMalha("Formato não suportado: use OBJ ou DXF (3DFACE)")
    if not c.faces:
        raise ErroMalha("O ficheiro não tem faces (triângulos) para desenhar")
    volume, fechada = _volume_e_fechada(c)
    return {
        "formato": extensao,
        "vertices": [coord for v in c.vertices for coord in v],
        "faces": [i for f in c.faces for i in f],
        "volume_m3": volume,
        "fechada": fechada,
        "num_vertices": len(c.vertices),
        "num_triangulos": len(c.faces),
    }
