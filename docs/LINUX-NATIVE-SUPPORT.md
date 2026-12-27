# Linux x86-64: estado da porta

## O que já existe no runtime

O builder de TOTK Recomp 0.5.1 já seleciona, no host Linux, os fontes SDL (`*_sdl.*`), `runtime/platform/linux.c`, ELF sem `.exe`, `-no-pie`, `$ORIGIN` e bibliotecas Vulkan/SDL3/Opus/libvpx/zstd. O XRabbids carrega esse runtime e herda esses caminhos. A base de referência está em `source/totk-pc-recomp-0.5.1/tools/build_game.py` e `source/totk-pc-recomp-0.5.1/tools/make_release_linux.py`.

Esta rodada estendeu o lado XRabbids para escolher nomes e verificações PE/ELF por sistema, propagar sysroot nos objetos guest e overlays setjmp, ligar o executável Linux, criar launchers `.sh`, proteger o perfil e a instalação com `flock`, e ignorar a conversão de ícone Windows no Linux. Não foram alterados os valores de resolução, FSR, configurações avançadas, shaders ou caches distribuídos.

## Pacote Linux e requisitos

O pacote experimental requer CPU x86-64-v3, Vulkan 1.3 e kernel Linux 6.7 ou posterior. A CI confirma build e verificações de empacotamento; não confirma instalação completa com arquivos do usuário, gameplay em GPU física, SteamOS ou Steam Deck.

## Pacote Linux e o que a CI verifica

`tools/build_linux_package_xr.py` prepara o bundle Linux a partir do builder pinado do TOTK Recomp: LLVM/sysroot, Python com Tk, hactool, tradutor AOT, Ninja, SDL e dependências. Acrescenta `astcenc` do release oficial ARM-software 5.7.0, compilado para Linux x86-64, e o `xr-hostcheck` do XRabbids. Gera uma pasta portátil, `XRabbids-<versão>-Linux-x86_64.AppImage`, um `.tar.xz`, `bundle-manifest.json` e `SHA256SUMS-Release-v<versão>-Linux.txt`.

O pacote Linux inclui o instalador independente (`AppRun`) e um wrapper shell local. O manifesto público do projeto anuncia apenas `XRabbids-RecompLauncher.cmd`, portanto RecompLauncher recebe somente a variante Windows; os pacotes Linux são anexos diretos do GitHub. A CI verifica o manifesto Windows-only e exercita o wrapper Linux isoladamente, sem disponibilizá-lo no catálogo do RecompLauncher. Isso não substitui uma sessão real de instalação ou gameplay em Linux.

`.github/workflows/linux-package-build.yml` monta o pacote em Ubuntu 24.04 com o SDK .NET 10, compila o runtime Moria sem código guest, minimiza o sysroot com base nos arquivos lidos pelo build, faz auditoria ELF/glibc, verifica manifestos e executa o check-only do instalador, o self-test da janela no Xvfb e os testes existentes de modos de instalação. A workflow envia os artefatos de revisão como artifact temporário do Actions, não cria uma release. Não usa NSP, ExeFS, RomFS, save ou cache.

As verificações da CI não compilam o C guest, overlays nem o executável final do jogo: esses artefatos são gerados localmente a partir dos arquivos do usuário. O check do instalador para quando pede os arquivos do jogo. A CI pode verificar o loader Vulkan/Mesa do runner, mas isso não valida uma GPU física, gameplay nem SteamOS.

## Limite de validação

A workflow Linux do Actions (run `52154656439`) produziu e verificou o AppImage e o `.tar.xz` da 0.3.0. Os checks de bundle, ELF/glibc, manifestos, interface em Xvfb e modos do instalador aplicáveis passaram. Isso confirma a compilação e a estrutura do pacote, não uma instalação completa com arquivos do jogador nem gameplay em GPU física.

O maintainer não tem ambiente Linux ou Steam Deck. Antes de chamar Linux/SteamOS de compatível, um voluntário precisa validar instalação nova, atualização/reparo, saves, DLC/mods, controles, apresentação e cache de shaders em Linux real; o Steam Deck/SteamOS requer validação separada. Até lá, os pacotes são experimentais e estão disponíveis apenas como anexos da release GitHub, não pelo RecompLauncher.

O ZIP `references/sparks-of-hope-revamped-0.4.0.zip` foi consultado apenas como referência de empacotamento AppImage e auditoria ELF/glibc. Seu runtime `switchport` e dados de jogo não são equivalentes ao runtime TOTK/Moria; nenhum código, lista ou cache foi transportado.

## Roteiro curto para voluntário (após existir pacote Linux)

1. Em uma instalação Linux x86-64 com driver Vulkan 1.3, instalar usando os próprios arquivos compatíveis do jogador e escolher uma pasta vazia.
2. Abrir o jogo, confirmar apresentação, áudio e controles; testar uma batalha, o Versus e Donkey Kong se instalados.
3. Confirmar resolução interna e janela em pelo menos 1080p e 1440p; alterar as opções marcadas “após reiniciar” e reiniciar.
4. Reabrir a instalação existente como atualização/reparo e confirmar que saves, configurações, tradução, mods e DLC permanecem.
5. Se algo falhar, anexar somente `game.log`, log do instalador e informações de GPU/driver. Não enviar arquivos do jogo, chaves, saves ou caches.

O roteiro não substitui teste de instalação/execução no Steam Deck.
