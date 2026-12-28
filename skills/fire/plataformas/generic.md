# Platform generic
- platform: fire-platform/1
- id: generic
- tools: git
- probe: git status --short
- placeholder: -
- profile_fields: -

## Preflight
Confirme com `command -v` que existe a primeira palavra de `test` e de `gate` (a que começa por `./` se confere na worktree, depois do preparo) e registre em `## Notes` a versão da linguagem que o projeto usa.

## Resources
Nenhum: a execução usa só a worktree. Dependência que o projeto instala fora do git, como `node_modules` ou um ambiente virtual, vem do `setup` do perfil.

## Teardown
Nada além da worktree e dos insumos.

## New tests
Confira na base como o `gate` escolhe os testes. Se ele descobre os arquivos por padrão de nome, o teste novo só precisa seguir o padrão; se lê uma lista ou um plano, esse arquivo entra em `## Files`.
