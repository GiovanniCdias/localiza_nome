"""Quebras de linha em CSV e separadores de matrícula."""
import pandas as pd
import pytest

import cruzamento
import exportacao
import leitura


def ler_csv(pasta, texto, nome="b.csv"):
    (pasta / nome).write_bytes(texto.encode("utf-8"))
    base, avisos = cruzamento.ler_base(pasta)
    return base[["nome", "matricula"]].values.tolist(), avisos


def citar(base, texto):
    doc = leitura.Documento()
    doc.acrescentar(texto)
    doc.fechar()
    doc.paginas = [(0, (1, 1))]
    return cruzamento.cruzar(base, doc)


@pytest.mark.parametrize("quebra", ["\n", "\r\n", "\r"])
def test_quebra_entre_aspas_nao_cola_as_palavras(tmp_path, quebra):
    texto = quebra.join(["Nome;Matricula", '"ANA PAULA', 'LIMA";1234567-1', "Bruno Neves;7654321-1", ""])
    registros, avisos = ler_csv(tmp_path, texto)
    assert registros == [["ANA PAULA LIMA", "1234567-1"], ["Bruno Neves", "7654321-1"]]
    assert avisos == []


def test_quebra_entre_aspas_no_cabecalho_e_em_outra_coluna(tmp_path):
    texto = 'Nome;Matricula;"Obs\ngeral"\nAna Lima;1234567-1;"licença; volta\nem maio"\nBruno Neves;7654321-1;x\n'
    registros, avisos = ler_csv(tmp_path, texto)
    assert registros == [["Ana Lima", "1234567-1"], ["Bruno Neves", "7654321-1"]]
    assert avisos == []


def test_quebra_fora_das_aspas_separa_registros(tmp_path):
    registros, _ = ler_csv(tmp_path, "Nome;Matricula\nAna Paula\nLima;1234567-1\n")
    assert registros == [["Ana Paula", ""], ["Lima", "1234567-1"]]


def test_nomes_em_registros_diferentes_nao_se_juntam(tmp_path):
    registros, _ = ler_csv(tmp_path, "Nome;Matricula\nAna Paula;1111111-1\nLima;2222222-1\n")
    assert registros == [["Ana Paula", "1111111-1"], ["Lima", "2222222-1"]]


@pytest.mark.parametrize("linhas", [
    ['"Ana Lima;1111111-1', "Bruno Neves;2222222-1", "Carla Mota;3333333-1"],          # nunca fecha
    ['"Ana Lima;1111111-1', 'Bruno "Bru" Neves;2222222-1', "Carla Mota;3333333-1"],   # aspas soltas
    ['"Ana Lima;1111111-1', 'Bruno Neves;2222222-1"', "Carla Mota;3333333-1"],        # fecha linhas depois
])
def test_aspas_defeituosas_nao_engolem_registros(tmp_path, linhas):
    registros, avisos = ler_csv(tmp_path, "\n".join(["Nome;Matricula", *linhas, ""]))
    assert [r[1] for r in registros] == ["1111111-1", "2222222-1", "3333333-1"]
    assert registros[0][0] == "Ana Lima"
    assert len(avisos) == 1 and "linha 2" in avisos[0]


def base_de(*linhas):
    return pd.DataFrame(linhas, columns=["nome", "matricula", "arquivo"])


@pytest.mark.parametrize("outra", ["1234567/1", "1234567 - 1", "1234567/ 1"])
def test_separador_diferente_e_a_mesma_pessoa(outra):
    base = base_de(["Ana Paula Lima", "1234567-1", "a.csv"], ["ANA PAULA LIMA", outra, "b.csv"])
    citados = citar(base, "ANA PAULA LIMA, matrícula 1234567-1")
    assert citados[["Matrícula", "BASE DE ORIGEM", "Status de correspondência"]].values.tolist() == [
        ["1234567-1", "a.csv; b.csv", "Confirmado"]]
    assert list(exportacao.resumir(base, citados)["Total"]) == [1, 1, 0, 0]


@pytest.mark.parametrize("outra", ["12345671", "1234567", "1234567-2", "1234567-01", "123456-71", "1.234.567-1"])
def test_matriculas_diferentes_nao_colidem(outra):
    base = base_de(["Ana Paula Lima", "1234567-1", "a.csv"], ["Ana Paula Lima", outra, "b.csv"])
    assert len(cruzamento.pessoas_unicas(base)) == 2


def test_mesma_matricula_de_nomes_diferentes_continua_separada():
    base = base_de(["Ana Lima", "1234567-1", "a.csv"], ["Bruno Neves", "1234567/1", "b.csv"])
    assert len(cruzamento.pessoas_unicas(base)) == 2


@pytest.mark.parametrize("separador", ["-", "/"])
@pytest.mark.parametrize("no_doe, esperado", [("1234567-1", "Confirmado"), ("1234567-2", "Revisar")])
def test_criterio_de_confirmacao_nao_depende_do_separador(separador, no_doe, esperado):
    base = base_de(["Ana Paula Lima", f"1234567{separador}1", "a.csv"])
    status = citar(base, f"ANA PAULA LIMA, matrícula {no_doe}")["Status de correspondência"]
    assert [s.split(":")[0] for s in status] == [esperado]
