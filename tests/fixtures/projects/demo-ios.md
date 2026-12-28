# Project demo-ios
- profile: fire-project/1
- name: demo-ios
- repository: ~/Projetos/demo-ios
- worktree_prefix: demo-ios-fire
- key: PROJ-[0-9]+
- bug_branch: fix
- feature_branch: feat
- base: main
- forbidden_bases: develop
- platform: ios-simulator
- xcodeproj: DemoApp.xcodeproj
- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'
- gate: make verify SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR}' DDD_BASE_REF={BASE_SHA}
- test_pattern: func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)
- test_paths: *Tests*
- database_trigger: realm
- handoff: envio-externo --branch {BRANCH} --run {RUN_DIR}
- ontology: yes
- teardown: make -C "{WORKTREE}" sim-gate-delete
- sensitive_paths: ci_scripts/*;*.entitlements;DemoApp/Info.plist;DemoApp/Auth/*;DemoApp/Persistence/Migrations/*

## Stack
3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).
4. A plataforma: modificador SwiftUI ou UIKit, Codable, restrição do banco, comportamento nativo do sistema.
