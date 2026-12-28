# Project demo-swift
- profile: fire-project/1
- name: demo-swift
- repository: ~/Projetos/demo-swift
- base: main
- test: swift test --filter <filtro>
- gate: swift test
- test_pattern: func test[A-Za-z0-9_]*|@Test([^A-Za-z0-9_]|$)
- test_paths: Tests/*
