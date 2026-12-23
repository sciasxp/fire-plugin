# Projeto demo-ios
- perfil: fire-projeto/1
- nome: demo-ios
- repositório: ~/Projetos/demo-ios
- prefixo_worktree: demo-ios-fire
- chave: PROJ-[0-9]+
- branch_bug: fix
- branch_outros: feat
- base_padrão: main
- bases_proibidas: develop
- plataforma: ios-simulator
- xcodeproj: DemoApp.xcodeproj
- teste_alvo: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULADOR}'
- gate_canônico: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULADOR}' DDD_BASE_REF={BASE_SHA}
- testes_padrão: func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)
- testes_caminhos: *Tests*
- gatilho_banco: realm
- handoff: envio-externo --branch {BRANCH} --run {RUN_DIR}
- ontologia: sim
- teardown_extra: make -C "{WORKTREE}" sim-gate-delete
- caminhos_sensíveis: ci_scripts/*;*.entitlements;DemoApp/Info.plist;DemoApp/Auth/*;DemoApp/Persistence/Migrations/*

## Pilha
3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).
4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema.
