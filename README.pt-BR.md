# Architecture Lens

![Architecture Lens](assets/banner.svg)

[English](README.md) · **Português (Brasil)** · [Roadmap](docs/ROADMAP.md) · [Arquitetura](docs/ARCHITECTURE.md)

**Estado: fundação experimental, pré-release.** Não constitui garantia de segurança para produção.

Análise arquitetural Java baseada em evidências e revisão de fronteiras de segurança em alterações de código.

## Disponível nesta etapa

Produzir inventário determinístico de packages e imports de código Java em diretório explicitamente selecionado, usando uma heurística limitada baseada em linhas.

## Executar

Python 3.11+; sem dependências externas de runtime.

```sh
git clone https://github.com/clauberson/architecture-lens.git
cd architecture-lens
python3 -m architecture_lens examples/java
python3 -m unittest discover -s tests -v
```

## Limitações

Não é parser Java, grafo de chamadas, scanner de vulnerabilidades ou analisador de dependências em runtime. Comentários, blocos de texto, formatação e código gerado podem causar erros. Não executa código nem builds.

## Desenvolvimento e colaboração

Consulte o [roadmap](docs/ROADMAP.md), as [issues](https://github.com/clauberson/architecture-lens/issues), a [arquitetura](docs/ARCHITECTURE.md), a [política de segurança](SECURITY.md) e o [guia de contribuição](CONTRIBUTING.md). Utilize sistemas autorizados e exemplos sintéticos. Não publique credenciais nem informações confidenciais.

Licença [Apache-2.0](LICENSE).
