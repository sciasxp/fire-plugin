# Project demo-uikit
- profile: fire-project/1
- name: demo-uikit
- repository: ~/Projetos/demo-uikit
- worktree_prefix: demo-uikit-fire
- key: PROJ-[0-9]+
- bug_branch: fix
- feature_branch: feature
- base: main
- forbidden_bases: develop
- platform: ios-simulator
- xcodeproj: DemoLegacy.xcodeproj
- test: make <alvo> SIM_DESTINATION='platform=iOS Simulator,id={SIMULATOR}'
- gate: make verify-ddd test SIM_DESTINATION='platform=iOS Simulator,name={SIMULATOR},OS=26.5'
- test_pattern: func test[A-Za-z0-9_]*
- test_paths: *Tests*
- database_trigger: realm
- handoff: -
- teardown: -
- execution_authorization: contract
- sensitive_paths: ci_scripts/*;*.entitlements;DemoLegacy/Info.plist;DemoLegacy/AppDelegate.swift;DemoLegacy/Session/*

## Stack
3. Swift e Foundation, respeitando o deployment target do projeto (confira antes de usar API mais nova).
4. A plataforma: UIKit com Storyboard, Codable, restrição do banco, comportamento nativo do sistema.
