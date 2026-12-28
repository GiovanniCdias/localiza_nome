import io

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

import leitura
from conftest import montar_pdf
from letras.biblioteca import Biblioteca, Referencia
from letras.glifos import bitmap_para_texto, desenhar_glifo
from letras.identificar import analisar_pdf


def ler(caminho):
    return leitura.ler_doe(caminho, {}, avisar=lambda *_: None)


def test_duas_colunas_e_palavra_quebrada(tmp_path):
    pdf = montar_pdf(tmp_path / "a.pdf", [
        (40, 700, "F1", "ANA PAULA MEN-"), (330, 700, "F1", "coluna direita um"),
        (40, 690, "F1", "DES, matrícula 1234567-1"), (330, 690, "F1", "coluna direita dois"),
    ])
    texto = ler(pdf).plano
    assert "ANA PAULA MENDES, MATRICULA 1234567-1" in texto
    assert texto.index("MENDES") < texto.index("DIREITA UM")


def fonte_de_teste():
    """Fonte com dois desenhos diferentes (glifos 1 e 2); o 3 repete o desenho do 1."""
    desenhos = [[], [(100, 0), (100, 700), (500, 700), (500, 0)], [(100, 0), (300, 700), (500, 0)],
                [(100, 0), (100, 700), (500, 700), (500, 0)]]
    nomes = [".notdef", "g1", "g2", "g3"]
    glifos = {}
    for nome, pontos in zip(nomes, desenhos):
        caneta = TTGlyphPen(None)
        if pontos:
            caneta.moveTo(pontos[0])
            for ponto in pontos[1:]:
                caneta.lineTo(ponto)
            caneta.closePath()
        glifos[nome] = caneta.glyph()
    f = FontBuilder(1000, isTTF=True)
    f.setupGlyphOrder(nomes)
    f.setupCharacterMap({})
    f.setupGlyf(glifos)
    f.setupHorizontalMetrics({n: (600, 0) for n in nomes})
    f.setupHorizontalHeader(ascent=800, descent=-200)
    f.setupNameTable({"familyName": "Teste", "styleName": "Regular"})
    f.setupOS2()
    f.setupPost()
    saida = io.BytesIO()
    f.save(saida)
    return saida.getvalue()


def test_letra_codificada_conhecida_e_desconhecida(tmp_path):
    ttf = fonte_de_teste()
    pdf = montar_pdf(tmp_path / "b.pdf", [(40, 700, "F2", [1, 2])], ttf, {1: "\ue900", 2: "\ue901"})
    desenho = desenhar_glifo(TTFont(io.BytesIO(ttf)), "g1")
    biblioteca = Biblioteca([Referencia(
        texto="É", estilo="regular", assinatura=desenho.assinatura,
        bitmap=bitmap_para_texto(desenho.bitmap), origem="mapa_inicial")])
    analise = analisar_pdf(pdf, {}, biblioteca=biblioteca)
    assert analise.mapas_automaticos == {"AAAAAA+Teste": {"\ue900": "É"}}
    assert [r.codigo for r in analise.pendentes] == ["\ue901"]
    doc = leitura.ler_doe(pdf, analise.mapas_automaticos, avisar=lambda *_: None)
    assert "É\ue901" in doc.texto           # a desconhecida não é adivinhada
    assert doc.ilegiveis == [(1, 1)]        # e a página é sinalizada


def test_aprende_com_a_letra_legivel_do_proprio_pdf(tmp_path):
    pdf = montar_pdf(tmp_path / "c.pdf", [(40, 700, "F2", [1, 3])], fonte_de_teste(),
                     {1: "\ue900", 3: "E"})
    analise = analisar_pdf(pdf, {}, biblioteca=Biblioteca())
    assert analise.mapas_automaticos == {"AAAAAA+Teste": {"\ue900": "E"}}
