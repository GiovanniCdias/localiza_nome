import io
import os
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cruzamento  # noqa: E402
import leitura  # noqa: E402
from letras import biblioteca as biblioteca_modulo  # noqa: E402


@pytest.fixture(autouse=True)
def biblioteca_isolada(tmp_path_factory, monkeypatch):
    """Nenhum teste lê ou altera a biblioteca real de mapas/."""
    caminho = tmp_path_factory.mktemp("mapas") / "biblioteca_glifos.json"
    monkeypatch.setattr(biblioteca_modulo, "CAMINHO_PADRAO", str(caminho))
    return caminho


@pytest.fixture
def cruzar():
    """cruzar(linhas, nome, matricula) -> lista de status."""
    def rodar(linhas, nome, matricula=""):
        doc = leitura.Documento()
        for linha in linhas:
            doc.acrescentar(linha)
        doc.fechar()
        doc.paginas = [(0, (1, 1))]
        base = pd.DataFrame([{"nome": nome, "matricula": matricula}])
        return list(cruzamento.cruzar(base, doc)["Status de correspondência"])
    return rodar


def montar_pdf(caminho, textos, fonte_ttf=None, codigos=None, titulo=None):
    """PDF mínimo de uma página. textos: (x, y, fonte, conteúdo); fonte 'F1' = Helvetica,
    'F2' = fonte TrueType de teste, cujo conteúdo são índices de glifo."""
    fluxo = b""
    for x, y, fonte, conteudo in textos:
        if fonte == "F1":
            escrito = b"(" + conteudo.encode("cp1252").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"
        else:
            escrito = ("<" + "".join(f"{g:04X}" for g in conteudo) + ">").encode()
        fluxo += b"BT /%s 8 Tf %d %d Td %s Tj ET\n" % (fonte.encode(), x, y, escrito)

    def stream(dados, extra=b""):
        return b"<< /Length %d %s>>\nstream\n%s\nendstream" % (len(dados), extra, dados)

    recursos = b"/F1 4 0 R" + (b" /F2 6 0 R" if fonte_ttf else b"")
    objetos = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 5 0 R "
        b"/Resources << /Font << " + recursos + b" >> >> >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        stream(fluxo),
    ]
    if fonte_ttf:
        mapa = "".join(f"<{g:04X}> <{ord(c):04X}>\n" for g, c in codigos.items())
        cmap = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap "
                "1 begincodespacerange <0000> <FFFF> endcodespacerange "
                f"{len(codigos)} beginbfchar\n{mapa}endbfchar endcmap end end").encode()
        objetos += [
            b"<< /Type /Font /Subtype /Type0 /BaseFont /AAAAAA+Teste /Encoding /Identity-H "
            b"/DescendantFonts [7 0 R] /ToUnicode 10 0 R >>",
            b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /AAAAAA+Teste /CIDToGIDMap /Identity "
            b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
            b"/FontDescriptor 8 0 R /DW 600 >>",
            b"<< /Type /FontDescriptor /FontName /AAAAAA+Teste /Flags 4 /FontBBox [0 0 600 800] "
            b"/ItalicAngle 0 /Ascent 800 /Descent -200 /CapHeight 700 /StemV 80 /FontFile2 9 0 R >>",
            stream(fonte_ttf),
            stream(cmap),
        ]
    info = b""
    if titulo:   # metadados: mudam os bytes do arquivo, não o conteúdo
        objetos.append(b"<< /Title (%s) /CreationDate (D:20261225) >>" % titulo.encode("ascii"))
        info = b" /Info %d 0 R" % len(objetos)
    saida = io.BytesIO()
    saida.write(b"%PDF-1.5\n")
    posicoes = []
    for numero, objeto in enumerate(objetos, 1):
        posicoes.append(saida.tell())
        saida.write(b"%d 0 obj\n%s\nendobj\n" % (numero, objeto))
    tabela = saida.tell()
    saida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1))
    saida.write(b"".join(b"%010d 00000 n \n" % p for p in posicoes))
    saida.write(b"trailer\n<< /Size %d /Root 1 0 R%s >>\nstartxref\n%d\n%%%%EOF" % (len(objetos) + 1, info, tabela))
    caminho.write_bytes(saida.getvalue())
    return caminho
