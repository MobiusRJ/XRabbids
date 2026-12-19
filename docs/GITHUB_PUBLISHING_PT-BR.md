# Preparar e publicar no GitHub

## Texto do campo “About”

**Descrição curta (sugestão):**

> Unofficial Windows x64 recompilation of Mario + Rabbids Kingdom Battle (v1.9.589692), based on TOTK Recomp. No game data included.

**Tópicos:** `recompilation`, `vulkan`, `windows`, `nintendo-switch`, `game-compatibility`, `open-source`

O README.md da raiz é exibido automaticamente na página principal do repositório. Ele já descreve o projeto, as duas opções de instalação, os downloads Package/Source, a licença, o que não é distribuído e as limitações conhecidas. Mantenha a arte XR como imagem de identidade; não use capturas ou imagens do jogo sem autorização.

## Criar o repositório remoto

1. Entre no GitHub e crie um repositório público chamado `XRabbids` (ou escolha outro nome).
2. Crie-o vazio: não marque as opções para adicionar README, .gitignore ou licença, pois esses arquivos já estão nesta pasta.
3. No campo About, use a descrição curta e os tópicos sugeridos acima.

## Enviar o repositório local pelo PowerShell

Extraia o arquivo `XRabbids-GitHub-Repository-0.1.0.zip` para uma pasta, abra o PowerShell nessa pasta e execute:

```powershell
git init -b main
git config user.name "SEU NOME"
git config user.email "SEU EMAIL OU ENDEREÇO NOREPLY DO GITHUB"
git add .
git status --short
git diff --cached --stat
git commit -m "Prepare XRabbids 0.1.0 source release"
git remote add origin https://github.com/SEU-USUARIO/XRabbids.git
git push -u origin main
```

Substitua as três informações em maiúsculas pelos seus dados e pela URL do repositório recém-criado. Antes do `commit`, confira o `git status`: o Package ZIP, dependências, arquivos do jogo, chaves, saves e caches não devem aparecer.

## Criar a Release 0.1.0

1. Abra **Releases → Draft a new release**.
2. Crie a tag `v0.1.0` no branch `main`.
3. Use o texto de `RELEASE_NOTES_v0.1.0.md` como descrição.
4. Anexe os três arquivos da pasta `release-assets`: Package ZIP, Source ZIP e SHA256SUMS.txt.
5. Confira os nomes e o tamanho antes de publicar. O Package é um ativo da Release e não deve ser commitado no Git.

O Package ZIP tem cerca de 169 MiB, abaixo do limite de 2 GiB por ativo de Release do GitHub. O GitHub bloqueia arquivos acima de 100 MiB em commits comuns. Portanto, mantenha os ZIPs como ativos da Release.

A criação do repositório e da Release exige sua sessão do GitHub. Os arquivos aqui estão apenas preparados localmente; nenhum envio externo foi feito.
