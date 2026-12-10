# Z | File Organizer

Aplicativo desktop em Python para analisar os arquivos da pasta pessoal e organizá-los por categoria. A operação de organização **copia** os arquivos; os originais permanecem no local de origem.

> **Versão atual:** 0.1.0
> **Plataforma validada:** Linux
> **Windows:** planejado, ainda sem validação
> **Beta pública planejada:** `0.9.0-beta.1`

O projeto é gratuito e utiliza a licença MIT. O texto integral da licença está disponível no arquivo `LICENSE`, na raiz do projeto. O titular indicado é Kevin Willian Domingues Vieira, com copyright de 2026-2027.

## Funcionalidades

- Dashboard com resumo das execuções e atividades recentes.
- Varredura recursiva da pasta HOME.
- Classificação por extensão e categoria.
- Pré-visualização dos arquivos encontrados antes da organização.
- Cópia para subpastas por categoria, preservando os arquivos originais.
- Nomes alternativos para arquivos que já existem no destino, como `relatorio (1).pdf`.
- Progresso durante a varredura e a cópia.
- Registro de falhas de cópia e problemas de acesso.
- Histórico de execuções e relatórios em JSON.
- Tela Sobre com o nome e a versão do aplicativo.

## Categorias

As extensões são classificadas nestas categorias:

- Imagens
- Vídeos
- Áudio
- PDF
- Documentos
- Planilhas
- Apresentações
- Compactados
- ISO
- Executáveis
- Outros
- Sem extensão

Extensões não reconhecidas são classificadas como **Outros**.

## Comportamento e dados

- A interface analisa a pasta HOME do usuário. A varredura coleta metadados dos arquivos, como caminho, extensão e tamanho; não abre o conteúdo dos arquivos.
- Arquivos e diretórios ocultos, links simbólicos e diretórios técnicos configurados são ignorados. Entre os diretórios técnicos estão `.cache`, `.config`, `.local`, `.git`, `node_modules`, `venv`, `.venv` e `Z_Organizados`.
- A organização **copia**, não move nem apaga os arquivos de origem.
- O destino padrão é `~/Z_Organizados`, com subpastas para as categorias.
- Os relatórios ficam em `~/Z_Organizados/Relatorios` e são gravados em JSON. Eles registram o resumo da execução, contagens por categoria, arquivos copiados, falhas e problemas de acesso.

## Requisitos

- Linux, atualmente validado.
- Python 3.12, versão usada e confirmada no ambiente do projeto. A compatibilidade com outras versões ainda não foi confirmada.
- Tkinter disponível no Python instalado. Em algumas distribuições Linux, Tkinter é fornecido por um pacote do sistema separado.
- Não há dependências Python externas obrigatórias no código atual; `requirements.txt` está vazio.

Para verificar se Tkinter está disponível:

```bash
python3.12 -c "import tkinter; print(tkinter.TkVersion)"
```

Se o comando falhar por falta de Tkinter, instale o pacote correspondente à sua distribuição Linux e ao Python usado.

## Obter e executar o código

Ainda não há uma URL pública definida para o repositório. Quando ela estiver disponível, use a URL oficial no comando abaixo:

```bash
git clone <URL_OFICIAL_DO_REPOSITORIO>
cd Z-File-Organizer
```

Crie e ative um ambiente virtual:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

Não é necessário instalar pacotes com `pip` para as dependências atuais do aplicativo. Inicie pela raiz do projeto:

```bash
python app.py
```

O repositório ainda não contém um instalador ou pacote de distribuição genérico. O arquivo `z-file-organizer.desktop` incluído no workspace contém caminhos específicos do ambiente de desenvolvimento e não deve ser tratado como lançador pronto para outras máquinas.

## Testes

Execute a suíte com o `unittest` incluído no Python:

```bash
python -m unittest discover -s tests -v
```

Os testes de interface precisam de um display gráfico. Em um ambiente Linux sem display, se o Xvfb estiver instalado, execute:

```bash
xvfb-run -a .venv/bin/python -m unittest discover -s tests -v
```

## Estrutura do projeto

```text
app.py                 Inicialização da aplicação
config.py              Categorias e diretórios ignorados
scanner.py             Varredura e classificação
organizer.py           Cópia dos arquivos por categoria
reporter.py            Geração e leitura dos relatórios JSON
version.py             Fonte central da versão
ui/                    Janela, navegação e telas
assets/icons/          Ícones PNG e ICO
tests/                 Testes automatizados
```
