"""Coluna BASE DE ORIGEM."""
import openpyxl

import cruzamento
import exportacao
import leitura


def gravar(caminho, linhas, abas=1):
    linhas = [["Nome", "Matrícula"]] + linhas
    if caminho.suffix == ".csv":
        caminho.write_text("\n".join(";".join(l) for l in linhas), encoding="utf-8")
        return
    livro = openpyxl.Workbook()
    folhas = [livro.active] + [livro.create_sheet() for _ in range(abas - 1)]
    for folha in folhas:
        for linha in linhas:
            folha.append(linha)
    livro.save(caminho)


def resultado(tmp_path, bases, texto="ANA PAULA LIMA, matrícula 1234567-1", abas=1):
    pasta = tmp_path / "bases"
    pasta.mkdir()
    for nome, linhas in bases.items():
        gravar(pasta / nome, linhas, abas)
    base, avisos = cruzamento.ler_base(pasta)
    doc = leitura.Documento()
    doc.acrescentar(texto)
    doc.fechar()
    doc.paginas = [(0, (1, 1))]
    exportacao.salvar(tmp_path / "r.xlsx", base, cruzamento.cruzar(base, doc), avisos)
    linhas = list(openpyxl.load_workbook(tmp_path / "r.xlsx")["Resultado"].values)
    assert linhas[0][2] == "BASE DE ORIGEM"
    return [(l[0], l[2], l[5].split(":")[0]) for l in linhas[1:]]


ANA = ["Ana Paula Lima", "1234567-1"]


def test_uma_base_e_varias_abas_citam_o_arquivo_uma_vez(tmp_path):
    assert resultado(tmp_path, {"ativos.xlsx": [ANA]}, abas=2) == [
        ("Ana Paula Lima", "ativos.xlsx", "Confirmado")]


def test_duas_bases_uma_linha_so(tmp_path):
    assert resultado(tmp_path, {"inativos.xlsx": [ANA], "ativos.xlsx": [ANA]}) == [
        ("Ana Paula Lima", "ativos.xlsx; inativos.xlsx", "Confirmado")]


def test_extensoes_diferentes(tmp_path):
    bases = {"a.csv": [ANA], "b.xlsm": [ANA], "c.xlsx": [ANA]}
    assert resultado(tmp_path, bases)[0][1] == "a.csv; b.xlsm; c.xlsx"


def test_revisar_mostra_a_base_candidata(tmp_path):
    bases = {"ativos.xlsx": [["Ana Paula Lima", "9999999-1"]]}
    assert resultado(tmp_path, bases) == [("Ana Paula Lima", "ativos.xlsx", "Revisar")]


def test_matriculas_diferentes_ficam_em_linhas_separadas(tmp_path):
    bases = {"a.csv": [ANA], "b.csv": [["Ana Paula Lima", "9999999-1"]]}
    assert sorted(resultado(tmp_path, bases)) == [
        ("Ana Paula Lima", "a.csv", "Confirmado"), ("Ana Paula Lima", "b.csv", "Revisar")]


def test_nao_encontrado_nao_gera_linha(tmp_path):
    bases = {"a.csv": [["Carlos Eduardo Rocha", "7654321-1"]]}
    assert resultado(tmp_path, bases) == []
