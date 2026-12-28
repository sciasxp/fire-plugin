# Project demo-node
- profile: fire-project/1
- name: demo-node
- repository: ~/Projetos/demo-node
- base: main
- test: node --test <arquivo>
- gate: node --test
- test_pattern: (^|[^A-Za-z0-9_])(test|it)\(
- test_paths: test/*
