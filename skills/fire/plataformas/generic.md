# Plataforma generic
- plataforma: fire-plataforma/1
- id: generic
- ferramentas: git
- sonda: git status --short
- placeholder: -
- campos_do_perfil: -

## Preflight
Confirme com `command -v` que existe a primeira palavra de `teste_alvo` e de `gate_canônico` (a que começa por `./` se confere na worktree, depois do preparo) e registre em `## Notas` a versão da linguagem que o projeto usa.

## Recursos
Nenhum: a execução usa só a worktree. Dependência que o projeto instala fora do git, como `node_modules` ou um ambiente virtual, vem do `preparo_worktree` do perfil.

## Teardown
Nada além da worktree e dos insumos.

## Testes novos
Confira na base como o `gate_canônico` escolhe os testes. Se ele descobre os arquivos por padrão de nome, o teste novo só precisa seguir o padrão; se lê uma lista ou um plano, esse arquivo entra em `## Arquivos`.
