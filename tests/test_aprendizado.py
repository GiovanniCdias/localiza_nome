import openpyxl
import pytest

import main
from conftest import montar_pdf
from letras.biblioteca import Biblioteca
from letras.identificar import analisar_pdf
from test_leitura import fonte_de_teste


def pdf_com_letra(caminho, legivel="E", texto="um", numeros=None, titulo=None):
    """
    Glifo 1 codificado e glifo 3 (mesmo desenho) legível. 'numeros' é o conteúdo
    do PDF; sem ele, cada 'texto' diferente gera um conjunto diferente.
    """
    if numeros is None:
        inicio = 1_000_000 + 1000 * sum(map(ord, texto))
        numeros = range(inicio, inicio + 60)
    linhas = [(40 + 60 * (i % 8), 500 - 10 * (i // 8), "F1", str(n)) for i, n in enumerate(numeros)]
    linhas.append((40, 780, "F1", f"DIARIO OFICIAL N\u00ba 36.{sum(map(ord, texto)):03}"))
    return montar_pdf(caminho, [(40, 700, "F2", [1, 3])] + linhas,
                      fonte_de_teste(), {1: "\ue900", 3: legivel}, titulo)


def test_mesmo_conteudo_com_metadados_diferentes_conta_uma_vez(tmp_path):
    a = pdf_com_letra(tmp_path / "a.pdf", titulo="Original")
    b = pdf_com_letra(tmp_path / "b.pdf", titulo="Regravado")
    assert a.read_bytes() != b.read_bytes()
    for pdf in (a, b):
        assert not analisar_pdf(pdf, {}).aprendidas
    assert len(Biblioteca.carregar()) == 0


@pytest.mark.parametrize("variante", [
    range(1_000_000, 1_000_040),                        # recorte
    range(1_000_059, 999_999, -1),                      # mesma informação em outra ordem
    [*range(1_000_000, 1_000_060), 5550001, 5550002],   # pequeno acréscimo
])
def test_recorte_reordenacao_ou_acrescimo_nao_sao_outra_evidencia(tmp_path, variante):
    analisar_pdf(pdf_com_letra(tmp_path / "a.pdf", numeros=range(1_000_000, 1_000_060)), {})
    assert not analisar_pdf(pdf_com_letra(tmp_path / "b.pdf", numeros=variante), {}).aprendidas


def test_pdf_quase_sem_numeros_nao_conta(tmp_path):
    for n in (1, 2):
        pdf = pdf_com_letra(tmp_path / f"{n}.pdf", numeros=[n * 100000])
        analise = analisar_pdf(pdf, {})
        assert analise.mapas_automaticos and not analise.aprendidas


def test_anotacao_nao_guarda_os_numeros_do_documento(tmp_path, biblioteca_isolada):
    analisar_pdf(pdf_com_letra(tmp_path / "a.pdf", numeros=range(57195689, 57195749)), {})
    assert "57195689" not in (biblioteca_isolada.parent / "aprendizado_pendente.json").read_text()


def test_um_pdf_nao_basta_nem_repetido_com_outro_nome(tmp_path):
    pdf = pdf_com_letra(tmp_path / "a.pdf")
    copia = tmp_path / "copia.pdf"
    copia.write_bytes(pdf.read_bytes())
    for arquivo in (pdf, pdf, copia):
        analise = analisar_pdf(arquivo, {})
        assert analise.mapas_automaticos    # vale na execução
        assert not analise.aprendidas
    assert len(Biblioteca.carregar()) == 0


def test_dois_pdfs_diferentes_gravam(tmp_path):
    analisar_pdf(pdf_com_letra(tmp_path / "a.pdf"), {})
    analise = analisar_pdf(pdf_com_letra(tmp_path / "b.pdf", texto="dois"), {})
    assert analise.aprendidas == ["E"]
    assert [r.origem for r in Biblioteca.carregar().referencias] == ["automatico"]


def test_pdfs_que_discordam_nao_gravam(tmp_path):
    for nome, letra in (("a", "E"), ("b", "F"), ("c", "E")):
        analise = analisar_pdf(pdf_com_letra(tmp_path / f"{nome}.pdf", letra, nome), {})
        assert not analise.aprendidas
    assert len(Biblioteca.carregar()) == 0


def test_falha_ao_salvar_biblioteca_gera_aviso_e_nova_tentativa(tmp_path, monkeypatch):
    analisar_pdf(pdf_com_letra(tmp_path / "a.pdf"), {})
    segundo = pdf_com_letra(tmp_path / "b.pdf", texto="dois")
    with monkeypatch.context() as m:
        def sem_permissao(self, caminho=None):
            raise PermissionError
        m.setattr(Biblioteca, "salvar", sem_permissao)
        analise = analisar_pdf(segundo, {})
    assert analise.mapas_automaticos and not analise.aprendidas
    assert "NÃO foram salvas" in analise.avisos_aprendizado[0]
    assert analisar_pdf(segundo, {}).aprendidas == ["E"]


def test_anotacao_danificada_gera_aviso_e_nao_e_sobrescrita(tmp_path, biblioteca_isolada):
    pendente = biblioteca_isolada.parent / "aprendizado_pendente.json"
    pendente.write_text("{danificado")
    analise = analisar_pdf(pdf_com_letra(tmp_path / "a.pdf"), {})
    assert analise.mapas_automaticos and "NÃO foram salvas" in analise.avisos_aprendizado[0]
    assert pendente.read_text() == "{danificado"


def test_aviso_chega_ao_excel_e_os_demais_pdfs_seguem(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    monkeypatch.chdir(tmp_path)
    for pasta in ("entrada", "BASE_DADOS"):
        (tmp_path / pasta).mkdir()
    for n in range(2):
        pdf_com_letra(tmp_path / "entrada" / f"{n}.pdf", texto=str(n))
    (tmp_path / "BASE_DADOS" / "b.csv").write_text("Nome;Matricula\nAna Lima;1\n", encoding="utf-8")

    def sem_permissao(self, caminho=None):
        raise PermissionError

    monkeypatch.setattr(Biblioteca, "salvar", sem_permissao)
    main.main()
    livro = openpyxl.load_workbook(tmp_path / "saida" / "1_resultado.xlsx")
    assert any("NÃO foram salvas" in linha[0] for linha in livro["Avisos"].values)
