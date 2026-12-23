# Projeto demo-uikit
- perfil: fire-projeto/1
- nome: demo-uikit
- repositório: ~/Projetos/demo-uikit
- prefixo_worktree: demo-uikit-fire
- chave: PROJ-[0-9]+
- branch_bug: fix
- branch_outros: feature
- base_padrão: main
- bases_proibidas: develop
- plataforma: ios-simulator
- xcodeproj: DemoLegacy.xcodeproj
- teste_alvo: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULADOR}'
- gate_canônico: make verify-ddd test SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR},OS=26.5'
- testes_padrão: func test[A-Za-z0-9_]*
- testes_caminhos: *Tests*
- gatilho_banco: realm
- handoff: nenhum
- teardown_extra: -
- autorizacao_execucao: contrato
- caminhos_sensíveis: ci_scripts/*;*.entitlements;DemoLegacy/Info.plist;DemoLegacy/AppDelegate.swift;DemoLegacy/Session/*

## Pilha
3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).
4. A plataforma: UIKit com Storyboard, Codable, restrição do banco, comportamento nativo do sistema.
