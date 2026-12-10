# Changelog

Histórico de alterações do Z | File Organizer. Este documento segue o formato Keep a Changelog, e as versões seguem Semantic Versioning (SemVer).

## [Unreleased]

Ainda sem alterações registradas.

## [0.1.0]

### Added

- Interface em português com Dashboard de indicadores e atividades recentes, navegação lateral, Varredura, Organização, Histórico e Sobre.
- Varredura recursiva da pasta HOME, com classificação por extensão e tabela de resultados que exibe tamanho, categoria, extensão e caminho; o processamento ocorre em segundo plano e mostra o progresso.
- Pré-visualização dos arquivos antes da organização.
- Organização por categorias por meio de cópia, preservando os originais; nomes alternativos evitam sobrescrita de arquivos duplicados.
- Progresso e resumo da organização, com tratamento de falhas individuais de cópia.
- Relatórios individuais em JSON com arquivos copiados, falhas e problemas de acesso; histórico para consultar detalhes das execuções.
- Ícones personalizados em diferentes resoluções e integração com o menu de aplicativos, implementada e validada no ambiente Linux utilizado no desenvolvimento. Isso não representa um instalador universal nem um pacote pronto para distribuição em outras máquinas; o arquivo `.desktop` atual contém caminhos específicos do ambiente de desenvolvimento.
- Tela Sobre com a versão centralizada do aplicativo.

### Changed

- Histórico compatível com relatórios anteriores que não contêm o campo `scan_issues`.
