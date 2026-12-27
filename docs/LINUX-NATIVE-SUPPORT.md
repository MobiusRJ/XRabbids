# Linux x86-64: estado da porta

## O que já existe no runtime

O builder de TOTK Recomp 0.5.1 já seleciona, no host Linux, os fontes SDL (`*_sdl.*`), `runtime/platform/linux.c`, ELF sem `.exe`, `-no-pie`, `$ORIGIN` e bibliotecas Vulkan/SDL3/Opus/libvpx/zstd. O XRabbids carrega esse runtime e herda esses caminhos. A base de referência está em `source/totk-pc-recomp-0.5.1/tools/build_game.py` e `source/totk-pc-recomp-0.5.1/tools/make_release_linux.py`.

Esta rodada estendeu o lado XRabbids para escolher nomes e verificações PE/ELF por sistema, propagar sysroot nos objetos guest e overlays setjmp, ligar o executável Linux, criar launchers `.sh`, proteger o perfil e a instalação com `flock`, e ignorar a conversão de ícone Windows no Linux. Não foram alterados os valores de resolução, FSR, configurações avançadas, shaders ou caches distribuídos.

## Pacote Linux e o que a CI verifica

`tools/build_linux_package_xr.py` prepara o bundle Linux a partir do builder pinado do TOTK Recomp: LLVM/sysroot, Python com Tk, hactool, tradutor AOT, Ninja, SDL e dependências. Acrescenta `astcenc` do release oficial ARM-software 5.7.0, compilado para Linux x86-64, e o `xr-hostcheck` do XRabbids. Gera uma pasta portátil, `XRabbids-<versão>-Linux-x86_64.AppImage`, um `.tar.xz`, `bundle-manifest.json` e `SHA256SUMS-Release-v<versão>-Linux.txt`.

O pacote também inclui `recomplauncher.json` na raiz. No Windows, os programas continuam sendo `XRabbids-RecompLauncher.cmd`. No Linux, o manifesto seleciona `XRabbids-RecompLauncher.sh`, que encaminha `--launcher-prepare` para o CLI do instalador e inicia `game/Jogar_XRabbids.sh` depois da configuração. `AppRun` continua abrindo a interface gráfica do instalador independente. A CI verifica que o manifesto e o wrapper estão no pacote e que a rota de preparação alcança a CLI; isso não substitui uma sessão real no RecompLauncher/Linux.

`.github/workflows/linux-package-build.yml` monta o pacote em Ubuntu 24.04 com o SDK .NET 10, compila o runtime Moria sem código guest, minimiza o sysroot com base nos arquivos lidos pelo build, faz auditoria ELF/glibc, verifica manifestos e executa o check-only do instalador, o self-test da janela no Xvfb e os testes existentes de modos de instalação. A workflow envia os artefatos de revisão como artifact temporário do Actions, não cria uma release. Não usa NSP, ExeFS, RomFS, save ou cache.

As verificações da CI não compilam o C guest, overlays nem o executável final do jogo: esses artefatos são gerados localmente a partir dos arquivos do usuário. O check do instalador para quando pede os arquivos do jogo. A CI pode verificar o loader Vulkan/Mesa do runner, mas isso não valida uma GPU física, gameplay nem SteamOS.

## Limite de validação

O `bundle/` presente no workspace continua sendo o conjunto Windows. O script gera um bundle Linux isolado em `build/linux-package`; não sobrescreve `bundle/`, `make_release_xr.py` nem as saídas 0.2.1. O artefato Linux só passa a existir depois de uma execução Linux da workflow. Até lá, há um gerador e CI configurados, não um pacote compilado para download.

Antes de chamar Linux/SteamOS de suportado, é necessário executar a workflow e revisar o artifact; compilar um executável completo com arquivos locais autorizados; e validar instalação nova, atualização/reparo, saves, DLC/mods, controles, apresentação e cache de shaders em Linux real. O Steam Deck/SteamOS precisa de uma validação separada. A build resultante deve ser rotulada como experimental até esses testes terminarem.

O ZIP `references/sparks-of-hope-revamped-0.4.0.zip` foi consultado apenas como referência de empacotamento AppImage e auditoria ELF/glibc. Seu runtime `switchport` e dados de jogo não são equivalentes ao runtime TOTK/Moria; nenhum código, lista ou cache foi transportado.

## Roteiro curto para voluntário (após existir pacote Linux)

1. Em uma instalação Linux x86-64 com driver Vulkan 1.3, instalar usando os próprios arquivos compatíveis do jogador e escolher uma pasta vazia.
2. Abrir o jogo, confirmar apresentação, áudio e controles; testar uma batalha, o Versus e Donkey Kong se instalados.
3. Confirmar resolução interna e janela em pelo menos 1080p e 1440p; alterar as opções marcadas “após reiniciar” e reiniciar.
4. Reabrir a instalação existente como atualização/reparo e confirmar que saves, configurações, tradução, mods e DLC permanecem.
5. Se algo falhar, anexar somente `game.log`, log do instalador e informações de GPU/driver. Não enviar arquivos do jogo, chaves, saves ou caches.

O roteiro não substitui teste de instalação/execução no Steam Deck e não deve ser usado antes de haver um pacote Linux revisado.
