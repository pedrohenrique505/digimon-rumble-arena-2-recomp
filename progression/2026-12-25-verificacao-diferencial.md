# Verificação diferencial contra oráculos independentes

## Feito

- Patches 0030 e 0032 corrigidos; `apply_upstream_patches.sh` pode rodar de novo sem falhar.
- Build sem contração de ponto flutuante e sem strict aliasing.
- Patch 0038: `CVT.W.S` trunca e satura; `MAX.S`/`MIN.S` comparam padrões de bits.
- `make check` e `make oracle` (ver `docs/verificacao.md`).

## Resultados

- Inteiras: 37 instruções em 96 codificações, 66.726 casos, nenhuma divergência.
- FPU: 8.106 casos; restam 8 lacunas de 1 bit e 1 de operando denormal.
- PCSX2 contra PCSX2: duas capturas de 300 quadros idênticas.
- Recompilado contra recompilado: duas capturas de 300 quadros idênticas.
- Recompilado contra PCSX2: 3.000 quadros sem controle, sem divergência persistente e com zero palavras diferentes no último quadro.
- Com controle (Start no quadro 700): sem divergência persistente até o 709.
- Desempenho no aviso de autoload (quadros 200 a 260, 4 medições por binário, Xvfb): 14,3 a 15,2 quadros/s antes e 14,6 a 15,1 depois. Partida não foi medida.

## Causas encontradas pelo oráculo

- FPU (patch 0039): `add/sub/mul.s`, `cvt.s.w` e `vadd/vsub/vmul` truncam. O somador guarda 1 bit extra. Fonte: [iFPU.cpp do PCSX2](https://github.com/PCSX2/pcsx2/blob/master/pcsx2/x86/iFPU.cpp).
- VU0 (patch 0042): `vdiv/vsqrt/vrsqrt` também truncam. Sem teste próprio ainda.
- `argv` (patch 0040): faltava `cdrom0:\SLUS_210.67;1`.
- `rand`, `__ieee754_rem_pio2f`, `__kernel_sinf` e `__kernel_cosf` usavam a libc do host. Voltaram ao código do jogo.
- `scePadInfoAct` (patch 0043) ignorava o 4º argumento, então o teste em `0x3ed390` nunca habilitava a vibração. `scePadSetActDirect` continua sem efeito: o controle ainda não vibra.
- `Count` (patch 0041), fim das leituras de disco e controle dependem do tempo do hardware: agora são gravados no PCSX2 e reproduzidos.

## CI local

`make ci`, `make ci-full` e o hook `pre-push` (`make hooks`). Sem GitHub Actions.

## Próximos passos

Meta de 10.000 quadros com menu e partida: issue #4. O primeiro bloqueio é o memory card, consultado logo após o Start.
