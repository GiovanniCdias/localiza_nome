import openpyxl
import pytest

import main
from conftest import montar_pdf


@pytest.mark.parametrize("extensao", ["xlsx", "xlsm", "csv"])
def test_fluxo_completo_com_varios_pdfs(tmp_path, monkeypatch, extensao):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    for pasta in ("entrada", "BASE_DADOS", "saida"):
        (tmp_path / pasta).mkdir()
    for nome in ("um", "dois"):
        montar_pdf(tmp_path / "entrada" / f"{nome}.pdf",
                   [(40, 700, "F1", "ANA PAULA LIMA, matrícula 1234567-1")])
    linhas = [["Nome", "Matrícula"], ["Ana Paula Lima", "1234567-1"], ["Nome Ausente", "1"]]
    planilha = tmp_path / "BASE_DADOS" / f"base.{extensao}"
    if extensao == "csv":
        planilha.write_text("\n".join(";".join(l) for l in linhas), encoding="utf-8")
    else:
        livro = openpyxl.Workbook()
        for linha in linhas:
            livro.active.append(linha)
        livro.save(planilha)

    main.main()

    for nome in ("um", "dois"):
        livro = openpyxl.load_workbook(tmp_path / "saida" / f"{nome}_resultado.xlsx")
        resultado = list(livro["Resultado"].values)
        assert resultado[0] == ("Nome", "Matrícula", "BASE DE ORIGEM", "Página", "Tema",
                                "Status de correspondência")
        assert [(l[0], l[2], l[5]) for l in resultado[1:]] == [
            ("Ana Paula Lima", f"base.{extensao}", "Confirmado")]
        assert [l[1] for l in livro["Resumo"].values][1:] == [2, 1, 0, 1]
        assert "Não localizados" not in livro.sheetnames
        assert not (tmp_path / "saida" / f"{nome}_texto").exists()


def test_planilha_com_defeito_nao_derruba_as_outras(tmp_path):
    (tmp_path / "ruim.xlsx").write_text("isto nao e um excel")
    (tmp_path / "boa.csv").write_text("Nome;Matricula\nAna Lima;1\n", encoding="utf-8")
    base, avisos = main.ler_base(tmp_path)
    assert list(base["nome"]) == ["Ana Lima"]
    assert "ruim.xlsx: não foi possível abrir" in avisos[0]


def test_resultado_aberto_no_excel_grava_com_outro_nome(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))
    for pasta in ("entrada", "BASE_DADOS"):
        (tmp_path / pasta).mkdir()
    montar_pdf(tmp_path / "entrada" / "um.pdf", [(40, 700, "F1", "ANA PAULA LIMA")])
    (tmp_path / "BASE_DADOS" / "b.csv").write_text("Nome;Matricula\nAna Paula Lima;1\n", encoding="utf-8")
    original = main.salvar

    def salvar(caminho, *resto):
        if caminho.name == "um_resultado.xlsx":
            raise PermissionError
        original(caminho, *resto)

    monkeypatch.setattr(main, "salvar", salvar)
    main.main()
    assert len(list((tmp_path / "saida").glob("um_resultado_*.xlsx"))) == 1
