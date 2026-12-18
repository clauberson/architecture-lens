# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · **Português (Brasil)** · [Roadmap](docs/ROADMAP.md) · [Arquitetura](docs/ARCHITECTURE.md)

**Estado: fundação experimental, pré-release.** Não constitui garantia de segurança para produção.

Análise arquitetural Java baseada em evidências e revisão de fronteiras de segurança em alterações de código.

## Disponível nesta etapa

Produzir inventário determinístico de packages e imports de código Java em diretório explicitamente selecionado, extraídos por um lexer Java da biblioteca padrão e um parser do cabeçalho da unidade de compilação (veja [ADR-002](docs/ADR-002-java-extractor.md)): texto parecido com declaração dentro de comentários, strings e blocos de texto nunca é reportado, declarações em várias linhas são encontradas, e um arquivo malformado falha a varredura inteira com código `2` e arquivo/linha como evidência, em vez de produzir inventário parcial.

Verificar esses imports contra regras explícitas allow/deny de fronteira de segurança entre camadas/módulos, reportando a regra decisória e o arquivo e a linha de origem como evidência.

Resolver imports em um grafo de dependências entre packages, distinguindo arestas internas, externas e desconhecidas, e detectar ciclos de dependência (componentes fortemente conexos) com saída JSON ou Mermaid.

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

## Limitações

Não é um parser Java completo, grafo de chamadas, scanner de vulnerabilidades ou analisador de dependências em runtime: só o cabeçalho de package/imports é analisado gramaticalmente, o resto de cada arquivo é validado lexicalmente e quanto a delimitadores, então um corpo de método sintaticamente inválido com delimitadores balanceados pode passar, e escapes unicode não são traduzidos (declaração escrita com eles é falha de parse explícita). As regras de fronteira e o grafo de dependências só enxergam imports explícitos: uso no mesmo package, nomes totalmente qualificados no código, reflexão e wiring em runtime são invisíveis, uma violação reportada não implica explorabilidade, e arestas desconhecidas significam apenas que o import não pôde ser resolvido para um package declarado — não que seja seguro. Não executa código nem builds, e a análise é somente leitura.

## Desenvolvimento e colaboração

Consulte o [roadmap](docs/ROADMAP.md), as [issues](https://github.com/clauberson/architecture-lens/issues), a [arquitetura](docs/ARCHITECTURE.md), a [política de segurança](SECURITY.md) e o [guia de contribuição](CONTRIBUTING.md). Utilize sistemas autorizados e exemplos sintéticos. Não publique credenciais nem informações confidenciais.

Licença [Apache-2.0](LICENSE).
