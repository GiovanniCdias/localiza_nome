import pytest

ANA = "Ana Paula Lima"


def test_nome_com_matricula_correta(cruzar):
    assert cruzar(["servidora ANA PAULA LIMA, matrícula 1234567-1."], ANA, "1234567-1") == ["Confirmado"]


@pytest.mark.parametrize("linhas", [
    ["ANA PAULA LIMA, matrícula", "1234567-1, lotada"],                       # quebra de linha
    ["ANA PAULA LIMA, MATRICULA N° 1234567/1"],                               # símbolo de grau
    ["ANA PAULA LIMA, Matrícula nº 1234567-1"],
    ["SERVIDOR(ES): – 1234567/ 1 – ANA PAULA LIMA (ANALISTA)"],               # antes, com travessão
    ["ANA PAULA LIMA, Professor Classe I, matrícula nº 1234567-1"],           # cargo no meio
    ["NOME: ANA PAULA LIMA CARGO: PROFESSOR MATRICULA: 1234567-1"],           # bloco
    ["ANA PAULA LIMA | PROFESSOR | 1234567-1 |"],                             # linha de tabela
    ["ANA PAULA LIMA, 18/12/2026, matrícula 1234567-1"],
])
def test_matricula_do_mesmo_registro_confirma(cruzar, linhas):
    assert cruzar(linhas, ANA, "1234567-1") == ["Confirmado"]


@pytest.mark.parametrize("linhas", [
    ["ANA PAULA LIMA, professora, e JOAO PEDRO ALVES, matrícula 1234567-1"],
    ["designar ANA PAULA LIMA para substituir JOAO PEDRO ALVES, matrícula 1234567-1"],
    ["ANA PAULA LIMA, Professor, JOAO PEDRO ALVES, matrícula 1234567-1"],
    ["ANA PAULA LIMA | PROFESSOR |", "JOAO PEDRO ALVES | VIGIA | 1234567-1 |"],  # linhas diferentes
])
def test_matricula_de_outra_pessoa_nao_confirma(cruzar, linhas):
    status = cruzar(linhas, ANA, "1234567-1")
    assert status and all(s.startswith("Revisar") for s in status)


def test_matricula_diferente(cruzar):
    status = cruzar(["ANA PAULA LIMA, matrícula 7654321-1"], ANA, "1234567-1")
    assert status == ["Revisar: Nome confere, matrícula diferente (possível homônimo)"]


def test_grafia_semelhante_nunca_confirma(cruzar):
    status = cruzar(["LUIS MATOS, matrícula 2222222-1"], "Luiz Mattos", "2222222-1")
    assert status == ["Revisar: Grafia parecida no DOE (LUIS MATOS); matrícula confere"]


def test_nome_abreviado(cruzar):
    # comportamento atual: não acha pelo nome; só sinaliza se a matrícula aparecer
    assert cruzar(["A. P. LIMA, lotada"], ANA, "1234567-1") == []
    assert cruzar(["A. P. LIMA, matrícula 1234567-1"], ANA, "1234567-1") == [
        "Revisar: Matrícula aparece no DOE, mas o nome não confere"]


def test_nome_inexistente(cruzar):
    assert cruzar(["CARLOS EDUARDO ROCHA, matrícula 9999999-1"], ANA, "1234567-1") == []


def test_mesmo_nome_em_publicacoes_diferentes(cruzar):
    linhas = ["ANA PAULA LIMA, matrícula 1234567-1", "Protocolo: 1", "ANA PAULA LIMA, secretária"]
    status = cruzar(linhas, ANA, "1234567-1")
    assert sorted(s.split(":")[0] for s in status) == ["Confirmado", "Revisar"]


def test_letra_nao_decifrada_vira_revisar(cruzar):
    status = cruzar(["ANA PAULA L\ue900MA, matrícula 1234567-1"], ANA, "1234567-1")
    assert status == ["Revisar: Letra não decifrada no DOE (ANA PAULA L?MA); matrícula confere"]
