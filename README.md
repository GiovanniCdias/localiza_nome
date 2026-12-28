# Localiza Nome

![Python](https://img.shields.io/badge/Python-3.10%2B-blue?logo=python)
![Status](https://img.shields.io/badge/Status-Prot%C3%B3tipo-orange)

O **Localiza Nome** é um protótipo em Python que localiza pessoas em documentos PDF do Diário Oficial do Estado (DOE), usando bases de dados com nomes e matrículas. O programa extrai o conteúdo dos PDFs, procura os nomes, verifica a associação com as matrículas e exporta os resultados para Excel.

Também possui um mecanismo para identificar caracteres especiais de fontes incorporadas aos PDFs. Quando não há identificação segura, o caractere é preservado e pode ser encaminhado para revisão.

## Como funciona

1. **Leitura dos arquivos:** o programa procura PDFs na pasta `entrada/` e bases `.xlsx`, `.xlsm` ou `.csv` em `BASE_DADOS/`. As bases devem conter as colunas `NOME` e `MATRICULA`.
2. **Tratamento do PDF:** o texto é reconstruído a partir dos caracteres e de suas posições no documento. Caracteres especiais podem ser identificados por meio das fontes incorporadas e de referências já confirmadas.
3. **Busca e conferência:** os nomes das bases são procurados no texto. Em seguida, o programa verifica se a matrícula encontrada está associada ao mesmo registro.
4. **Exportação:** os resultados são organizados em uma planilha Excel, com os registros classificados como `Confirmado` ou `Revisar`.

## Organização do projeto

| Arquivo/pasta | Função |
|---|---|
| `main.py` | Inicia e coordena o processamento. |
| `leitura.py` | Extrai, reconstrói e normaliza o texto dos PDFs. |
| `cruzamento.py` | Localiza nomes e confere matrículas. |
| `exportacao.py` | Gera as planilhas de resultado. |
| `letras/` | Identifica e permite revisar caracteres especiais. |
| `mapas/` | Armazena referências de caracteres confirmados. |
| `BASE_DADOS/` | Recebe as bases Excel ou CSV. |
| `entrada/` | Recebe os PDFs do DOE. |
| `saida/` | Armazena os resultados. |
| `tests/` | Contém os testes automatizados. |

## Requisitos

- Python 3.10 ou superior.
- `pip`.
- PDFs do DOE e bases de dados compatíveis.

### Principais bibliotecas

- `pandas`: leitura e organização das bases.
- `pdfplumber`: extração de texto e posições dos caracteres nos PDFs.
- `openpyxl`: leitura e criação de planilhas Excel.
- `fonttools`, `numpy` e `Pillow`: análise e representação de caracteres especiais.
- `pytest`: execução dos testes.

## Baixar e instalar o projeto

Você pode baixar o projeto pelo botão **Code > Download ZIP** na página do repositório ou cloná-lo pelo terminal:

```bash
git clone URL_DO_REPOSITORIO
```

Entre na pasta do projeto:

```bash
cd localiza_nome
```

Instale as dependências:

```bash
python -m pip install -r requirements.txt
```

Para instalar também as dependências usadas nos testes:

```bash
python -m pip install -r requirements-dev.txt
```

## Como usar

1. Coloque as bases `.xlsx`, `.xlsm` ou `.csv` em `BASE_DADOS/`, com colunas identificáveis como `NOME` e `MATRICULA`.
2. Coloque os PDFs que deseja analisar em `entrada/`.
3. Na pasta principal do projeto, execute:

```bash
python main.py
```

4. Consulte os arquivos gerados em `saida/`. Cada PDF processado gera uma planilha com o sufixo `_resultado.xlsx`.

A planilha contém as abas `Resultado` e `Resumo`. A aba `Avisos` aparece quando há situações que precisam de atenção.

## Revisão de caracteres

A revisão é opcional e serve para conferir caracteres que não puderam ser identificados com segurança. Para gerar a planilha de revisão de um PDF:

```bash
python -m letras.ensinar entrada/nome_do_arquivo.pdf
```

Depois de preencher a planilha, envie-a para o programa:

```bash
python -m letras.ensinar saida/nome_do_arquivo_revisao_glifos.xlsx
```

As confirmações válidas são armazenadas para auxiliar no reconhecimento desses caracteres em outros documentos.

## Testes

Execute os testes com:

```bash
python -m pytest -q
```

Na versão analisada, os **94 testes foram executados com sucesso**.

> **Atenção:** confira os resultados com o PDF original antes de utilizá-los. Registros classificados como `Revisar` precisam de conferência humana.
