"""Quando dois PDFs contam como evidências independentes para o aprendizado."""
import json

import pytest

from conftest import montar_pdf
from letras import identificar as I
from letras.biblioteca import Biblioteca
from letras.identificar import analisar_pdf
from test_leitura import fonte_de_teste

BASE = list(range(1_000_000, 1_000_060))


def pdf(caminho, numeros, extras=(), titulo=None, edicao="36.001"):
    linhas = [(40 + 60 * (i % 8), 500 - 10 * (i // 8), "F1", str(n)) for i, n in enumerate(numeros)]
    linhas += [(40, 40 - 10 * i, "F1", t) for i, t in enumerate(extras)]
    if edicao:
        linhas.append((40, 780, "F1", f"DIARIO OFICIAL N\u00ba {edicao}"))
    return montar_pdf(caminho, [(40, 700, "F2", [1, 3])] + linhas,
                      fonte_de_teste(), {1: "\ue900", 3: "E"}, titulo)


def aprende_com_o_segundo(tmp_path, primeiro, segundo):
    analisar_pdf(pdf(tmp_path / "a.pdf", **primeiro), {})
    return bool(analisar_pdf(pdf(tmp_path / "b.pdf", **segundo), {}).aprendidas)


@pytest.mark.parametrize("variante", [
    dict(numeros=BASE, titulo="outros metadados"),
    dict(numeros=BASE, extras=["Recebido em 25/12/2026 14:32"]),
    dict(numeros=BASE, extras=["Pagina 000123", "fl. 456789"]),
    dict(numeros=BASE[:35]),
    dict(numeros=BASE[:45] + list(range(9_000_000, 9_000_015))),   # 75% em comum
    dict(numeros=BASE[:29]),                                        # poucos números
    dict(numeros=[]),
])
def test_nao_conta_como_independente(tmp_path, variante):
    assert not aprende_com_o_segundo(tmp_path, dict(numeros=BASE), variante)
    assert len(Biblioteca.carregar()) == 0


@pytest.mark.parametrize("numeros", [
    list(range(2_000_000, 2_000_060)),                      # nada em comum
    BASE[:20] + list(range(2_000_000, 2_000_040)),          # um terço em comum
])
def test_documentos_diferentes_contam(tmp_path, numeros):
    assert aprende_com_o_segundo(tmp_path, dict(numeros=BASE),
                                 dict(numeros=numeros, edicao="36.002"))


def letras_de(texto, top=100):
    return [{"text": c, "top": top, "x0": 10 + 5 * i, "x1": 15 + 5 * i} for i, c in enumerate(texto)]


@pytest.mark.parametrize("texto, esperado", [
    ("em 25/12/2026", set()),
    ("vigencia 2023-2027", set()),
    ("Pagina 123456", set()),
    ("fls. 654321", set()),
    ("matricula 57208226-1", {"572082261"}),
    ("processo 2026/3825561", {"20263825561"}),
    ("Protocolo: 1405265", {"1405265"}),
    ("CNPJ 26.343.380/0002-31", {"26343380000231"}),
])
def test_extracao_dos_numeros(texto, esperado):
    assert I._numeros_da_pagina(letras_de(texto)) == esperado


def test_cabecalho_fica_de_fora_e_rodape_fica(tmp_path):
    assert I._numeros_da_pagina(letras_de("36.883", top=20)) == set()
    assert I._numeros_da_pagina(letras_de("1405169", top=820)) == {"1405169"}


def test_anotacao_usa_resumo_completo_com_chave_local(tmp_path, biblioteca_isolada):
    analisar_pdf(pdf(tmp_path / "a.pdf", BASE), {})
    pasta = biblioteca_isolada.parent
    dados = json.loads((pasta / "aprendizado_pendente.json").read_text())
    assert all(len(r) == 64 for r in dados["documentos"][0] if not r.startswith("edicao:"))
    assert str(BASE[0]) not in json.dumps(dados)
    assert len((pasta / "chave_aprendizado.key").read_bytes()) == 32


@pytest.mark.parametrize("estrago", ["chave_perdida", "formato_antigo"])
def test_anotacao_incomparavel_nao_serve_de_prova(tmp_path, biblioteca_isolada, estrago):
    analisar_pdf(pdf(tmp_path / "a.pdf", BASE), {})
    pasta = biblioteca_isolada.parent
    if estrago == "chave_perdida":
        (pasta / "chave_aprendizado.key").unlink()
    else:
        (pasta / "aprendizado_pendente.json").write_text('{"documentos": [["abcd"]], "letras": []}')
    assert not analisar_pdf(pdf(tmp_path / "b.pdf", range(2_000_000, 2_000_060),
                                edicao="36.002"), {}).aprendidas


def test_chave_danificada_avisa_e_nao_grava(tmp_path, biblioteca_isolada):
    (biblioteca_isolada.parent / "chave_aprendizado.key").write_bytes(b"curta")
    analise = analisar_pdf(pdf(tmp_path / "a.pdf", BASE), {})
    assert analise.mapas_automaticos and not analise.aprendidas
    assert "NÃO foram salvas" in analise.avisos_aprendizado[0]


@pytest.mark.parametrize("edicao_a, edicao_b, conta", [
    ("36.001", "36.001", False),   # partes diferentes da mesma edição
    ("36.001", "36.002", True),
    ("36.001", None, False),       # sem edição não há como saber
    (None, None, False),
])
def test_numero_da_edicao(tmp_path, edicao_a, edicao_b, conta):
    outros = range(2_000_000, 2_000_060)
    assert aprende_com_o_segundo(tmp_path, dict(numeros=BASE, edicao=edicao_a),
                                 dict(numeros=outros, edicao=edicao_b)) is conta
