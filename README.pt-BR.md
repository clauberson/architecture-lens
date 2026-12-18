# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · **Português (Brasil)** · [Roadmap](docs/ROADMAP.md) · [Arquitetura](docs/ARCHITECTURE.md)

**Estado: fundação experimental, pré-release.** Não constitui garantia de segurança para produção.

Análise arquitetural Java baseada em evidências e revisão de fronteiras de segurança em alterações de código.

## Disponível nesta etapa

Produzir inventário determinístico de packages e imports de código Java em diretório explicitamente selecionado, extraídos por um lexer Java da biblioteca padrão e um parser do cabeçalho da unidade de compilação (veja [ADR-002](docs/ADR-002-java-extractor.md)): texto parecido com declaração dentro de comentários, strings e blocos de texto nunca é reportado, declarações em várias linhas são encontradas, e um arquivo malformado falha a varredura inteira com código `2` e arquivo/linha como evidência, em vez de produzir inventário parcial.

Verificar esses imports contra regras explícitas allow/deny de fronteira de segurança entre camadas/módulos, reportando a regra decisória e o arquivo e a linha de origem como evidência.

Resolver imports em um grafo de dependências entre packages, distinguindo arestas internas, externas e desconhecidas, e detectar ciclos de dependência (componentes fortemente conexos) com saída JSON ou Mermaid.

Comparar uma arquitetura base com uma head — duas árvores de código, dois relatórios JSON offline de inventário/grafo, ou um de cada — e obter um diff determinístico de packages, arestas, ciclos e violações de política de fronteira, em JSON ou Markdown pronto para PR.

## Executar

Python 3.11+; sem dependências externas de runtime.

```sh
git clone https://github.com/clauberson/architecture-lens.git
cd architecture-lens
python3 -m architecture_lens examples/java
python3 -m unittest discover -s tests -v
```

## Regras de fronteira de segurança

Com `--rules ARQUIVO` e uma política JSON, cada import é verificado contra regras explícitas de camada/módulo:

```json
{
  "schema_version": 1,
  "default": "allow",
  "rules": [
    {"id": "web-must-not-use-db", "effect": "deny", "from": "example.web", "to": "example.db"},
    {"id": "web-may-use-service", "effect": "allow", "from": "example.web", "to": "example.service"}
  ]
}
```

```sh
python3 -m architecture_lens examples/boundary --rules examples/boundary/rules.json
```

`from` e `to` são prefixos de package: `example.web` casa com ele mesmo e seus subpackages, não com `example.webhook`. A regra mais específica decide, deny vence empate, e imports sem regra seguem o `default` (`allow`, ou `deny` para allowlist). A fixture sintética em `examples/boundary` tem um import proibido `example.web` -> `example.db`, então o comando acima o reporta com regra, arquivo e linha e sai com código `1`; árvore limpa sai `0`; arquivo de regras inválido falha fechado com código `2` e não verifica nada. Violação é apenas evidência estrutural de dependência proibida — não é alegação de explorabilidade.

## Grafo de dependências e ciclos

Com `--graph json` ou `--graph mermaid`, cada import é resolvido contra os packages declarados:

```sh
python3 -m architecture_lens examples/graph --graph json
python3 -m architecture_lens examples/graph --graph mermaid
```

A resolução é conservadora. Um import é **interno** apenas quando o prefixo de package declarado mais específico deixa exatamente o tipo importado (`example.db.OrderRepository` -> `example.db`), um wildcard nomeando esse package (`example.db.*`) ou um membro estático de um tipo dele. Imports que compartilham o segmento raiz com um package declarado mas não resolvem exatamente — subpackage não declarado, tipo aninhado, módulo ausente — são **desconhecidos** (`unknown`) e nunca são presumidos no grafo; imports sem raiz comum com nenhum package declarado (por exemplo `java.util.List`) são **externos**. O relatório JSON lista os packages declarados, cada aresta com seu tipo e evidência de arquivo/linha, e os ciclos de dependência em ordem determinística. A saída Mermaid desenha o grafo interno e destaca os membros de ciclos; arestas externas e desconhecidas aparecem só no JSON.

A fixture sintética em `examples/graph` tem um ciclo `example.a` <-> `example.b`, uma aresta acíclica, um import desconhecido e um externo. Reportar ciclos sai com código `0`; com `--fail-on-cycles`, sai `1` quando há ciclo, para uso em CI. Árvore ilegível sai `2`. Um ciclo reportado é apenas evidência estrutural de imports explícitos, e uma aresta desconhecida não é evidência de que a dependência seja segura ou insegura.

## Diff de arquitetura base/head

Com `--compare BASE` e o head como argumento posicional. Cada lado é uma árvore de código ou um relatório JSON offline gerado pela própria ferramenta (inventário ou grafo); relatórios são validados de forma estrita e falham fechados com código `2` diante de schema desconhecido ou relatório inconsistente, sem diff parcial:

```sh
python3 -m architecture_lens examples/compare/head --compare examples/compare/base --rules examples/compare/rules.json
python3 -m architecture_lens examples/compare/head --compare examples/compare/base --rules examples/compare/rules.json --format markdown
python3 -m architecture_lens head.json --compare base.json --format markdown
```

O diff é determinístico e ordenado: packages adicionados/removidos, arestas de import adicionadas/removidas (internas, externas e desconhecidas, com evidência de arquivo/linha), arestas cuja resolução mudou (reportadas uma vez como alteradas, não como remoção mais adição) e ciclos novos/resolvidos. Mudança só de linha de origem não é mudança. Com `--rules ARQUIVO`, a mesma política é avaliada dos dois lados e as violações são reportadas como novas/resolvidas; com `--base-rules` e `--head-rules`, a própria política também é comparada (mudança de default, regras adicionadas/removidas/alteradas por id) e cada lado é avaliado sob sua política. Relatórios de inventário não carregam localizações, então suas arestas são marcadas como `evidence_absent` em vez de inventar evidência. Um package removido e um adicionado com exatamente o mesmo conjunto não vazio de imports de saída são sinalizados como possível rename — `probable` quando o pareamento é único, `uncertain` quando vários packages compartilham o conjunto — mas evidência estrutural nunca prova um rename, e um rename que reescreve os próprios imports aparece como remoção mais adição simples. O formato Markdown lista só as mudanças (comparação sem mudança é um resumo e uma linha), pronto para colar em um pull request.

A fixture sintética em `examples/compare` remove uma aresta proibida `example.web` -> `example.db`, adiciona um import desconhecido e um ciclo novo `example.db`/`example.service`, e renomeia `example.oldname` para `example.newname`. Reportar um diff sai com código `0` mesmo com mudanças; `--fail-on-new-cycles` e `--fail-on-new-violations` ativam o código `1` para CI, e entradas ou combinações de flags inválidas saem `2`.

## Limitações

Não é um parser Java completo, grafo de chamadas, scanner de vulnerabilidades ou analisador de dependências em runtime: só o cabeçalho de package/imports é analisado gramaticalmente, o resto de cada arquivo é validado lexicalmente e quanto a delimitadores, então um corpo de método sintaticamente inválido com delimitadores balanceados pode passar, e escapes unicode não são traduzidos (declaração escrita com eles é falha de parse explícita). As regras de fronteira e o grafo de dependências só enxergam imports explícitos: uso no mesmo package, nomes totalmente qualificados no código, reflexão e wiring em runtime são invisíveis, uma violação reportada não implica explorabilidade, e arestas desconhecidas significam apenas que o import não pôde ser resolvido para um package declarado — não que seja seguro. O diff base/head herda esses limites: compara apenas a estrutura de imports explícitos, candidatos a rename não são provados, e um ciclo cuja composição muda aparece como um ciclo resolvido mais outro novo. Não executa código nem builds, e a análise é somente leitura.

Consulte as [fronteiras de confiança](docs/ARCHITECTURE.md#trust-boundaries) para escopo local, tratamento de symlinks e código gerado, limites de recursos, escopo da saída e códigos de saída. Diretórios chamados `generated`, `generated-sources` ou `generated-test-sources` são ignorados: código escrito à mão nesses diretórios fica invisível para a análise.

## Desenvolvimento e colaboração

Consulte o [roadmap](docs/ROADMAP.md), as [issues](https://github.com/clauberson/architecture-lens/issues), a [arquitetura](docs/ARCHITECTURE.md), a [integração com CI](docs/CI-INTEGRATION.md) (exemplo least-privilege e somente relatório para pull requests, com demo sintética reproduzível), a [política de segurança](SECURITY.md) e o [guia de contribuição](CONTRIBUTING.md). Utilize sistemas autorizados e exemplos sintéticos. Não publique credenciais nem informações confidenciais.

Licença [Apache-2.0](LICENSE).
