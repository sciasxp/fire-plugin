# Project demo-android
- profile: fire-project/1
- name: demo-android
- repository: ~/Projetos/demo-android
- worktree_prefix: demo-android-fire
- key: PROJ-[0-9]+
- bug_branch: fix
- feature_branch: feat
- base: master
- forbidden_bases: develop
- platform: jvm-gradle
- xcodeproj: -
- test: ./gradlew <módulo>:testDebugUnitTest --tests <filtro> --rerun -PtestMetaspace=1g -PtestForks=3
- gate: ./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3
- test_pattern: ^[[:space:]]*@Test
- test_paths: */src/test/*
- database_trigger: room
- handoff: -
- teardown: -
- setup: printf 'sdk.dir=%s\n' "${ANDROID_HOME:?}" > "{WORKTREE}/local.properties"
- execution_authorization: contract
- sensitive_paths: .github/workflows/*;*/src/main/AndroidManifest.xml;*/network_security_config.xml;app/src/main/java/*/database/migrations/*;*/src/main/java/*/security/*

## Stack
3. Kotlin 1.9 com jvmTarget 17, respeitando minSdk 26 (confira antes de usar API mais nova).
4. A plataforma: Android com Compose e XML/dataBinding, Room (ORMLite legado), testes JUnit4 com mockk, Truth e Robolectric; commits no formato `<tipo>(<escopo>): <mensagem em português, imperativo, minúsculas> (PROJ-N)` de `.claude/rules/commits.md`.
