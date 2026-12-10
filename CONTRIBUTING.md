# Como contribuir

Obrigado por considerar uma contribuição ao Z | File Organizer. Este guia descreve como preparar o ambiente, propor mudanças e relatar problemas.

## Antes de contribuir

Contribuições devem preservar os comportamentos existentes e respeitar o escopo do aplicativo: analisar arquivos da pasta HOME e organizá-los por categoria. Antes de propor uma mudança ampla de comportamento, descreva a necessidade e seus impactos para que ela possa ser discutida.

## Requisitos

- Python 3.12; o desenvolvimento e a validação atuais usam Python 3.12.3. A compatibilidade com outras versões ainda não foi confirmada.
- Tkinter disponível na instalação do Python.
- Linux é o ambiente atualmente validado, incluindo Zorin OS. Windows está planejado, mas ainda não foi validado.
- Em algumas distribuições, Tkinter precisa ser instalado como componente do sistema. Consulte a documentação da sua distribuição; o pacote e o comando variam.

## Preparar o ambiente

Quando a URL oficial do repositório estiver publicada, substitua `URL_OFICIAL_DO_REPOSITORIO` no comando abaixo pela URL real. O endereço é um placeholder, não um repositório já configurado.

```bash
git clone "URL_OFICIAL_DO_REPOSITORIO" z-file-organizer
cd z-file-organizer
python3.12 -m venv .venv
source .venv/bin/activate
```

O `requirements.txt` está vazio atualmente, então não há dependências Python externas a instalar. Se ele passar a listar dependências, instale-as no ambiente virtual com:

```bash
python -m pip install -r requirements.txt
```

Para iniciar o aplicativo a partir da raiz do projeto:

```bash
python app.py
```

## Testes

Execute a suíte automatizada com o `unittest` incluído no Python:

```bash
python -m unittest discover -s tests -v
```

Os testes de interface precisam de um display gráfico. Em um Linux sem display, se o Xvfb estiver instalado, a suíte pode ser executada assim:

```bash
xvfb-run -a .venv/bin/python -m unittest discover -s tests -v
```

O Xvfb não é necessário quando há um display gráfico disponível. Ao enviar uma contribuição, informe quais testes executou e os resultados.

## Diretrizes de código

- Preserve as funcionalidades existentes e a estrutura modular do projeto.
- Mantenha a separação entre a lógica de varredura, organização e relatórios e os componentes da interface.
- Prefira mudanças pequenas, focadas e sem duplicação desnecessária.
- Inclua ou atualize testes para novas funcionalidades e correções, quando aplicável.
- Não adicione dependências sem justificativa clara.
- Atualize a documentação quando a mudança alterar instruções ou comportamentos descritos.

## Segurança e integridade dos arquivos

A organização utiliza a operação COPY: os arquivos originais devem permanecer intactos no local de origem. Não introduza exclusão, movimentação ou sobrescrita de arquivos sem autorização explícita e discussão prévia. Preserve as validações do destino e a proteção contra colisões de nomes. O destino padrão é `~/Z_Organizados`, e os relatórios JSON ficam em `~/Z_Organizados/Relatorios`. Mudanças no escopo da varredura devem ser discutidas antes de serem propostas como comportamento padrão.

## Relatar bugs e sugerir melhorias

Ao abrir um relato, inclua:

- Uma descrição objetiva do problema ou da sugestão.
- Passos para reproduzir o problema, quando aplicável.
- O resultado esperado e o resultado observado.
- O sistema operacional e a versão do Python utilizados.
- Logs ou capturas relevantes, removendo caminhos pessoais e quaisquer outros dados privados.

## Pull requests

- Mantenha cada contribuição focada em uma finalidade.
- Descreva o que mudou e por que a mudança é necessária.
- Informe os testes executados e seus resultados.
- Registre impactos conhecidos ou limitações relevantes.
- Atualize a documentação quando necessário.

Este guia não estabelece regras de branches, revisores ou aprovações; siga as orientações que forem publicadas junto ao repositório quando existirem.

## Licença

As contribuições aceitas serão distribuídas sob a licença MIT do projeto. Ao contribuir, respeite os termos dessa licença e confirme que tem o direito de compartilhar o código, os textos e quaisquer outros materiais enviados. Não inclua conteúdo de terceiros sem autorização ou licença compatível.
