# Projeto demo-android
- perfil: fire-projeto/1
- nome: demo-android
- repositório: ~/Projetos/demo-android
- prefixo_worktree: demo-android-fire
- chave: PROJ-[0-9]+
- branch_bug: fix
- branch_outros: feat
- base_padrão: master
- bases_proibidas: develop
- plataforma: jvm-gradle
- xcodeproj: -
- teste_alvo: ./gradlew <módulo>:testDebugUnitTest --tests <filtro> --rerun -PtestMetaspace=1g -PtestForks=3
- gate_canônico: ./gradlew assembleDebug app:testDebugUnitTest --rerun -PtestMetaspace=1g -PtestForks=3
- testes_padrão: ^[[:space:]]*@Test
- testes_caminhos: */src/test/*
- gatilho_banco: room
- handoff: nenhum
- teardown_extra: -
- preparo_worktree: printf 'sdk.dir=%s\n' "${ANDROID_HOME:?}" > "{WORKTREE}/local.properties"
- autorizacao_execucao: contrato
- caminhos_sensíveis: .github/workflows/*;*/src/main/AndroidManifest.xml;*/network_security_config.xml;app/src/main/java/*/database/migrations/*;*/src/main/java/*/security/*

## Pilha
3. Kotlin 1.9 com jvmTarget 17, respeitando minSdk 26 (confira antes de usar API mais nova).
4. A plataforma: Android com Compose e XML/dataBinding, Room (ORMLite legado), testes JUnit4 com mockk, Truth e Robolectric; commits no formato `<tipo>(<escopo>): <mensagem em português, imperativo, minúsculas> (PROJ-N)` de `.claude/rules/commits.md`.
