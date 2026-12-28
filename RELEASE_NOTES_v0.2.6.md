# XRabbids 0.2.6

### Destaques

- Nova versão de release para o RecompLauncher reconhecer a atualização, após o pacote 0.2.5 publicado ter sido substituído no mesmo release.
- Inclui a configuração gráfica Moria validada pelo usuário, com `run_game.py` e `totk.ini` atualizados.
- A correção de saturação das cutscenes de história foi confirmada visualmente pelo usuário.
- O pacote Linux x86-64 é experimental. A CI compila e executa verificações do instalador, mas isso não valida gameplay, SteamOS ou Steam Deck.
- A preparação de shaders e pipelines usa caches locais; os arquivos públicos não incluem caches pré-compilados do jogo. Podem ocorrer travadas no primeiro uso e quedas ocasionais de frames. Não há promessa de redução geral de stutters numa instalação limpa.

### Linux

Requisitos: CPU x86-64-v3, Vulkan 1.3 e kernel Linux 6.7 ou posterior. Os downloads Linux ficam no GitHub, não no RecompLauncher. Instalação com arquivos de jogo, gameplay Linux, SteamOS e Steam Deck continuam sem validação do mantenedor.

### Windows / RecompLauncher

`XRabbids-0.2.6-Windows-x64.zip` é o pacote portátil Windows para o RecompLauncher, com `recomplauncher.json` na raiz e sem Setup interativo. O Setup fica no Package separado.

Use arquivos compatíveis próprios. Os pacotes não incluem jogo, chaves, saves, caches ou arte derivada do jogo.
