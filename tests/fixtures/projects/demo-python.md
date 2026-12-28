# Project demo-python
- profile: fire-project/1
- name: demo-python
- repository: ~/Projetos/demo-python
- base: main
- test: python3 -m unittest <módulo>
- gate: python3 -m unittest discover -s tests
- test_pattern: def test_[A-Za-z0-9_]*
- test_paths: tests/*
