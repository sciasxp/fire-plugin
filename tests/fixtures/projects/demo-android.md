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
- test: ./gradlew <module>:testDebugUnitTest --tests <filter> --rerun -PtestMetaspace=1g -PtestForks=3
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
3. Kotlin 1.9 with jvmTarget 17, respecting minSdk 26 (check before using a newer API).
4. The platform: Android with Compose and XML/dataBinding, Room (legacy ORMLite), JUnit4 tests with mockk, Truth and Robolectric; commits in the format `<type>(<scope>): <message in Portuguese, imperative, lowercase> (PROJ-N)` from `.claude/rules/commits.md`.
