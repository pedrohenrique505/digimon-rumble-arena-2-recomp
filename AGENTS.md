# Regras de fidelidade

- Valor esperado de teste vem do binário original em um oráculo independente (PCSX2, Unicorn, hardware real). Nunca de constante escolhida por quem escreveu o código.
- Não implemente comportamento do jogo a partir de resumo em prosa. Leia as instruções no binário e cite os endereços em `docs/ram-map.json`.
- Não edite `generated/`. Correção vai em override ou em patch do recompilador.
- Melhorias (resolução, widescreen, interpolação) ficam atrás de chave em tempo de execução. Desligada, o estado do jogo é idêntico ao original.
- Lógica do jogo não usa relógio do host, RNG do host, passo de tempo variável nem exceção por fase.
- Antes de commitar: `make check`. Mudou runtime, IOP ou recompilador: rode também `make oracle`.

Detalhes em `docs/verificacao.md`.
