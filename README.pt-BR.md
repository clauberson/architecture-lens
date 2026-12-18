# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · **Português (Brasil)** · [Roadmap](docs/ROADMAP.md) · [Arquitetura](docs/ARCHITECTURE.md)

**Estado: fundação experimental, pré-release.** Não constitui garantia de segurança para produção.

Análise arquitetural Java baseada em evidências e revisão de fronteiras de segurança em alterações de código.

## Disponível nesta etapa

Produzir inventário determinístico de packages e imports de código Java em diretório explicitamente selecionado, usando uma heurística limitada baseada em linhas.

Verificar esses imports contra regras explícitas allow/deny de fronteira de segurança entre camadas/módulos, reportando a regra decisória e o arquivo e a linha de origem como evidência.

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

## Limitações

Não é parser Java, grafo de chamadas, scanner de vulnerabilidades ou analisador de dependências em runtime. Comentários, blocos de texto, formatação e código gerado podem causar erros. As regras de fronteira só enxergam imports explícitos: uso no mesmo package, nomes totalmente qualificados no código, reflexão e wiring em runtime são invisíveis, e uma violação reportada não implica explorabilidade. Não executa código nem builds, e a análise é somente leitura.

## Desenvolvimento e colaboração

Consulte o [roadmap](docs/ROADMAP.md), as [issues](https://github.com/clauberson/architecture-lens/issues), a [arquitetura](docs/ARCHITECTURE.md), a [política de segurança](SECURITY.md) e o [guia de contribuição](CONTRIBUTING.md). Utilize sistemas autorizados e exemplos sintéticos. Não publique credenciais nem informações confidenciais.

Licença [Apache-2.0](LICENSE).
