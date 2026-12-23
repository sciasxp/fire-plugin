"""Separação entre I+C e Expectations: insumos do Programador e regras da skill."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIRE = ROOT / "skills/fire"
SCRIPT = FIRE / "scripts/insumos.py"
SKILL = (FIRE / "SKILL.md").read_text()
TEARDOWN = (FIRE / "modos/teardown.md").read_text()
PEDIDOS = {path.stem: path.read_text() for path in (FIRE / "pedidos").glob("*.md")}
PEDIDO_PY = (FIRE / "scripts/pedido.py").read_text()
MONTAGEM_PY = (FIRE / "scripts/montagem.py").read_text()

CONTRACT = """# Contrato PROJ-1 r1
## Intent
Filtrar itens pela unidade.
## Context
Unidade vem de `Unit.name`.
## Expectations
- E1: lista só itens da unidade
- E2: unidade vazia mostra todos
## Fora de escopo
- tela de unidades
## Arquivos
- Sources/Feature/
## Decisões e lacunas
- gatilho de design: nenhum
"""


class InsumosScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "contract-r1.md").write_text(CONTRACT)
        (self.tmp / "ticket.md").write_text("- fonte: jira\n# PROJ-1 título\n")

    def _run(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_grava_contrato_sem_expectations_titulo_e_ids(self):
        out = self.tmp / "insumos"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(out / "implementacao.md"))
        text = (out / "implementacao.md").read_text()
        for absent in ("Expectations", "E1", "E2", "# Contrato", "contract-r1"):
            self.assertNotIn(absent, text)
        for present in ("## Intent", "Filtrar itens", "## Context", "## Fora de escopo", "## Arquivos",
                        "- Sources/Feature/", "- gatilho de design: nenhum"):
            self.assertIn(present, text)
        self.assertEqual(result.stderr, "")
        self.assertEqual((out / "ticket.md").read_text(), "- fonte: jira\n# PROJ-1 título\n")
        self.assertFalse((out / "design").exists())

    def test_copia_design_do_ticket_para_os_caminhos_relativos_valerem(self):
        (self.tmp / "design").mkdir()
        (self.tmp / "design/tela.png").write_bytes(b"\x89PNG")
        out = self.tmp / "insumos"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((out / "design/tela.png").read_bytes(), b"\x89PNG")

    def test_preserva_requisito_com_codigo_de_erro_do_produto(self):
        rule = "Quando o servidor retornar E42, manter os dados locais."
        (self.tmp / "contract-r1.md").write_text(CONTRACT.replace("## Context\n", f"## Context\n{rule}\n"))
        out = self.tmp / "insumos"
        result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(rule, (out / "implementacao.md").read_text())

    def test_referencia_ambigua_falha_sem_apagar_requisito_ou_sobrescrever_insumos(self):
        for existing in (False, True):
            with self.subTest(existing=existing):
                out = self.tmp / str(existing)
                if existing:
                    out.mkdir()
                    (out / "implementacao.md").write_text("insumos anteriores")
                contract = CONTRACT.replace("## Context\n", "## Context\nE1 deve preservar os dados locais.\n")
                (self.tmp / "contract-r1.md").write_text(contract)
                result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
                self.assertEqual(result.returncode, 1)
                self.assertIn("E1", result.stderr)
                self.assertIn("ambígua", result.stderr)
                self.assertEqual((self.tmp / "contract-r1.md").read_text(), contract)
                if existing:
                    self.assertEqual((out / "implementacao.md").read_text(), "insumos anteriores")
                    self.assertFalse((out / "ticket.md").exists())
                else:
                    self.assertFalse(out.exists())

    def test_checar_confere_o_contrato_sem_gravar(self):
        # Regressão: o contrato aprovado citava E<n> em Decisões e lacunas e só travou depois da worktree.
        contract = self.tmp / "contract-r1.md"
        contract.write_text(CONTRACT)
        result = self._run("--checar", str(contract))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        contract.write_text(CONTRACT + "- lacuna resolvida: borda de E2 (leitura adotada: vazio; motivo: ticket)\n")
        result = self._run("--checar", str(contract))
        self.assertEqual(result.returncode, 1)
        self.assertIn("ambígua fora de Expectations: E2", result.stderr)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), sorted(["contract-r1.md", "ticket.md"]))
        self.assertEqual(self._run("--checar").returncode, 2)

    def test_entrada_ausente_falha_sem_gravar(self):
        out = self.tmp / "insumos"
        result = self._run(str(self.tmp / "nao-existe.md"), str(self.tmp / "ticket.md"), str(out))
        self.assertEqual(result.returncode, 1)
        self.assertFalse(out.exists())

    def test_ids_decorados_tambem_exigem_revisao_em_caso_de_ambiguidade(self):
        for declaration in ("**E1**:", "**E1:**", "`E1`:"):
            with self.subTest(declaration=declaration):
                contract = CONTRACT.replace("- E1:", f"- {declaration}")
                contract = contract.replace("## Context\n", "## Context\nE1 deve preservar dados.\n")
                (self.tmp / "contract-r1.md").write_text(contract)
                out = self.tmp / "insumos"
                result = self._run(str(self.tmp / "contract-r1.md"), str(self.tmp / "ticket.md"), str(out))
                self.assertEqual(result.returncode, 1)
                self.assertIn("ambígua", result.stderr)
                self.assertFalse(out.exists())


class SondaScriptTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.worktree, self.insumos, self.run_dir, self.bin = (self.tmp / n for n in ("wt", "ins", "run", "bin"))
        for path in (self.worktree, self.insumos, self.run_dir, self.bin):
            path.mkdir()

    def _run(self, xcrun_exit: int, *comando: str):
        xcrun = self.bin / "xcrun"
        xcrun.write_text(f"#!/bin/sh\nexit {xcrun_exit}\n")
        xcrun.chmod(0o755)
        return subprocess.run(["sh", str(FIRE / "scripts/sonda.sh"), str(self.worktree), str(self.insumos),
                               str(self.run_dir / "sonda.md"), *comando], capture_output=True, text=True,
                              env={"PATH": f"{self.bin}:/usr/bin:/bin"})

    def test_sucesso_apaga_marcadores_e_grava_relatorio(self):
        result = self._run(0, "xcrun", "simctl", "list", "devices")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in (*self.worktree.iterdir(), *self.insumos.iterdir())), [])
        report = (self.run_dir / "sonda.md").read_text()
        self.assertIn(f"- escrita em {self.insumos}: ok", report)
        self.assertIn("- xcrun simctl list devices: ok", report)

    def test_sonda_executa_o_comando_dentro_da_worktree(self):
        marca = self.worktree / "marca"
        marca.write_text(f"#!/bin/sh\npwd -P > {self.tmp}/pwd.txt\n")
        marca.chmod(0o755)
        result = self._run(0, "./marca")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.tmp / "pwd.txt").read_text().strip(), str(self.worktree.resolve()))
        self.assertIn("- ./marca: ok", (self.run_dir / "sonda.md").read_text())

    def test_falha_de_simctl_ou_escrita_sai_com_1(self):
        self.assertEqual(self._run(1, "xcrun", "simctl", "list", "devices").returncode, 1)
        self.assertIn("xcrun simctl list devices: falhou", (self.run_dir / "sonda.md").read_text())
        self.insumos.rmdir()
        result = self._run(0, "xcrun", "simctl", "list", "devices")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"- escrita em {self.insumos}: falhou", result.stdout)

    def test_comando_da_plataforma_aparece_no_relatorio(self):
        result = self._run(0, "xcrun", "--version")  # o xcrun falso sai com 0 para qualquer argumento
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("- xcrun --version: ok", (self.run_dir / "sonda.md").read_text())

    def test_executa_o_comando_recebido_com_os_argumentos(self):
        # `test` não é o xcrun falso: só o comando recebido, com os argumentos dele, produz estes resultados
        existente, inexistente = self.tmp / "existe", self.tmp / "nao-existe"
        existente.mkdir()
        ok = self._run(1, "test", "-d", str(existente))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertIn(f"- test -d {existente}: ok", (self.run_dir / "sonda.md").read_text())
        falha = self._run(0, "test", "-d", str(inexistente))
        self.assertEqual(falha.returncode, 1)
        self.assertIn(f"- test -d {inexistente}: falhou", (self.run_dir / "sonda.md").read_text())

    def test_formato_antigo_de_tres_argumentos_sai_com_2(self):
        result = self._run(0)  # sem comando
        self.assertEqual(result.returncode, 2)
        self.assertIn("uso:", result.stderr)
        self.assertFalse((self.run_dir / "sonda.md").exists())
        self.assertEqual(sorted(p.name for p in (*self.worktree.iterdir(), *self.insumos.iterdir())), [])


class AmbienteHarnessTest(unittest.TestCase):
    def test_whoami_e_user_seguem_o_usuario_do_stub(self):
        from tests.harness import env_fake, sandbox_v1
        root = Path(tempfile.mkdtemp())
        env_fake.install(root)
        (root / "scenario.json").write_text("{}")
        env = {**sandbox_v1.env(root), "PATH": f"{root / 'bin'}:/usr/bin:/bin"}
        self.assertEqual((env["USER"], env["LOGNAME"]), ("fire-test", "fire-test"))
        out = subprocess.run(["whoami"], capture_output=True, text=True, env=env).stdout.strip()
        self.assertEqual(out, "fire-test")

    def test_gatilho_nenhum_com_ponto_ou_justificativa_vale_nenhum(self):
        from tests.harness import audit
        contract = Path(tempfile.mkdtemp()) / "contract-r1.md"
        for text, expected in (("- Gatilho de design: nenhum.\n", "nenhum"),
                               ("- Gatilho de design: nenhum. O ticket só formata.\n- gatilho de design: nenhum\n",
                                "nenhum"),
                               ("- gatilho de design: realm, sync\n", "realm, sync"),
                               ("- gatilho de design: nenhum\n- gatilho de design: realm\n", "")):
            with self.subTest(text=text):
                contract.write_text(text)
                self.assertEqual(audit._trigger(contract), expected)


class EsperaScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / "home"
        self.sub = self.home / ".claude/projects/p/s1/subagents"
        self.sub.mkdir(parents=True)
        self.name = "fire-20261124T000000Z-planejador"
        self.transcript = self.sub / "agent-a1.jsonl"
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"name": self.name, "agentType": "general-purpose"}))
        self.output = str(self.tmp / "contract-r1.md")

    def _write(self, *events):
        self.transcript.write_text("".join(json.dumps(e) + "\n" for e in events))

    @staticmethod
    def _msg(role, text, stop=None):
        message = {"role": role, "content": [{"type": "text", "text": text}]}
        if stop:
            message["stop_reason"] = stop
        return {"type": role, "message": message}

    def _args(self, limit, name=None):
        return [sys.executable, str(FIRE / "scripts/espera.py"), "--nome", name or self.name, self.output, limit]

    def _env(self, intervalo=None):
        """`intervalo` troca a pausa entre consultas do `espera.py` (padrão de 10 s); os testes que esperam a linha
        aparecer passam 0.2 para não pagar o intervalo inteiro."""
        extra = {} if intervalo is None else {"FIRE_ESPERA_INTERVALO": intervalo}
        return {**os.environ, "HOME": str(self.home), **extra}

    def _run(self, limit="0", name=None):
        return subprocess.run(self._args(limit, name), env=self._env(), capture_output=True, text=True)

    def test_prazo_nao_numerico_sai_3(self):
        result = self._run(limit="abc")
        self.assertEqual(result.returncode, 3)
        self.assertTrue(result.stderr.startswith("prazo inválido: abc"), result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_texto_do_pedido_e_retorno_de_outra_saida_nao_contam(self):
        self._write(self._msg("user", f"responda FIRE-DONE {self.output}"),
                    self._msg("assistant", "FIRE-DONE /outro/contract-r0.md"))
        result = self._run()
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")

    def test_done_e_blocked_do_worker_com_a_saida_pedida(self):
        self._write(self._msg("user", "pedido"), self._msg("assistant", f"Pronto.\n\n**FIRE-DONE {self.output}**"))
        result = self._run()
        self.assertEqual((result.returncode, result.stdout.splitlines()[0]), (0, f"FIRE-DONE {self.output}"))
        self._write(self._msg("assistant", f"FIRE-BLOCKED {self.output} sem acesso à worktree"))
        self.assertEqual(self._run().returncode, 1)

    def test_caminho_com_mesmo_prefixo_nao_conclui_a_espera(self):
        for marker in ("FIRE-DONE", "FIRE-BLOCKED"):
            for suffix in ("-retry", ".bak", "/outro.md"):
                with self.subTest(marker=marker, suffix=suffix):
                    self._write(self._msg("assistant", f"{marker} {self.output}{suffix}"))
                    result = self._run()
                    self.assertEqual(result.returncode, 2, result.stdout)
                    self.assertEqual(result.stdout, "")

    def test_caminho_com_espacos_e_done_com_texto_extra(self):
        self.output = str(self.tmp / "pasta com espaços" / "relatório.md")
        Path(self.output).parent.mkdir()
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}"))
        self.assertEqual(self._run().returncode, 0)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output} texto extra"))
        self.assertEqual(self._run().returncode, 2)
        self._write(self._msg("assistant", f"FIRE-BLOCKED {self.output}\tsem permissão"))
        self.assertEqual(self._run().returncode, 1)

    def test_espera_a_linha_aparecer(self):
        self._write(self._msg("user", "pedido"))
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("user", "pedido"), self._msg("assistant", f"FIRE-DONE {self.output}"))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertIn("FIRE-DONE", stdout)

    def test_intervalo_padrao_e_de_10_segundos(self):
        # Produção não define a variável: o padrão tem de continuar sendo 10 s. Os testes acima aceleram por ambiente.
        spec = importlib.util.spec_from_file_location("espera_padrao", FIRE / "scripts/espera.py")
        espera = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(espera)
        self.assertEqual(espera.INTERVALO_PADRAO, 10)
        with mock.patch.dict(os.environ):
            os.environ.pop("FIRE_ESPERA_INTERVALO", None)
            self.assertEqual(espera.intervalo(), 10)
            for valor, esperado in (("0.2", 0.2), ("3", 3), ("0.05", 0.05), ("abc", 10), ("", 10), ("0", 10), ("-1", 10),
                                    ("nan", 10), ("inf", 10), ("1e-9", 10)):
                with self.subTest(valor=valor):
                    os.environ["FIRE_ESPERA_INTERVALO"] = valor
                    self.assertEqual(espera.intervalo(), esperado)

    def test_saida_invalida_sai_com_3_sem_esperar(self):
        for saida in ("/round-01-build.md", "relativo.md", str(self.tmp / "nao-existe" / "x.md")):
            with self.subTest(saida=saida):
                self.output = saida
                inicio = time.monotonic()
                result = self._run(limit="30")
                self.assertEqual(result.returncode, 3)
                self.assertLess(time.monotonic() - inicio, 5)
                self.assertIn(saida, result.stderr)

    def test_meta_que_aparece_depois_e_achada(self):
        (self.sub / "agent-a1.meta.json").unlink()
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}", stop="end_turn"))
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"name": self.name}))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stdout.splitlines(), [f"FIRE-DONE {self.output}", "worker: parado"])

    def test_mesmo_nome_em_duas_sessoes(self):
        outra = self.home / ".claude/projects/p/s2/subagents"
        outra.mkdir(parents=True)
        (outra / "agent-b2.meta.json").write_text(json.dumps({"name": self.name}))
        (outra / "agent-b2.jsonl").write_text(json.dumps(self._msg("assistant", f"FIRE-DONE {self.output}")) + "\n")
        (outra / "agent-c3.meta.json").write_text("{corrompido")
        self._write(self._msg("user", "pedido"))
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_meta_de_outra_sessao_nao_esconde_o_worker_atual(self):
        antiga = self.home / ".claude/projects/p/s0/subagents"
        antiga.mkdir(parents=True)
        (antiga / "agent-z9.meta.json").write_text(json.dumps({"name": self.name}))
        (antiga / "agent-z9.jsonl").write_text(json.dumps(self._msg("assistant", "outra coisa", stop="end_turn")) + "\n")
        (self.sub / "agent-a1.meta.json").unlink()
        process = subprocess.Popen(self._args("30"), env=self._env("0.2"), stdout=subprocess.PIPE,
                                   text=True)
        time.sleep(1)
        self._write(self._msg("assistant", f"FIRE-DONE {self.output}"))
        (self.sub / "agent-a1.meta.json").write_text(json.dumps({"name": self.name}))
        stdout, _ = process.communicate(timeout=25)
        self.assertEqual(process.returncode, 0)
        self.assertEqual(stdout.splitlines(), [f"FIRE-DONE {self.output}", "worker: ativo"])

    def test_nome_sem_meta_esgota_com_2(self):
        result = self._run(name="fire-outro-qa-r01")
        self.assertEqual(result.returncode, 2)
        self.assertIn("worker não encontrado", result.stderr)

    def test_estado_do_worker(self):
        done = self._msg("assistant", f"FIRE-DONE {self.output}", stop="end_turn")
        tool_result = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}}
        for eventos, estado in (((done,), "worker: parado"), ((done, tool_result), "worker: ativo"),
                                ((self._msg("assistant", f"FIRE-DONE {self.output}"),), "worker: ativo")):
            with self.subTest(estado=estado):
                self._write(*eventos)
                self.assertEqual(self._run().stdout.splitlines()[1], estado)

    def test_adapter_claude_code_usa_o_script(self):
        adapter = (FIRE / "adapters/claude-code.md").read_text()
        self.assertIn("execute sem alterar nem reescrever `python3 <skill>/scripts/espera.py --nome <nome> <saída>`",
                      adapter)
        self.assertNotIn("until <condição>", adapter)


class SkillIsolamentoTest(unittest.TestCase):
    def test_falha_dos_insumos_pausa_sem_acionar_programador(self):
        from tests.harness import golden

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contract-r1.md").write_text(CONTRACT)
            run = mock.Mock(directory=root, f={"worktree": str(root / "worktree"),
                                              "contrato": "contract-r1.md", "execução": "run1"})
            failure = subprocess.CompletedProcess([], 1, "", "referência ambígua: E1")
            with mock.patch.object(golden, "_git", return_value="a" * 40), \
                    mock.patch.object(golden.subprocess, "run", return_value=failure), \
                    mock.patch.object(golden, "_summary", return_value={"status": "waiting"}), \
                    mock.patch.object(golden, "_worker") as worker:
                result = golden._rounds(root, run, {}, mock.Mock(), {}, {})
            self.assertEqual(result, {"status": "waiting"})
            self.assertEqual(run.save.call_args.kwargs["fase"], "aguardando-decisao")
            self.assertIn("referência ambígua", run.save.call_args.kwargs["próxima_ação"])
            worker.assert_not_called()

    def test_sonda_executa_o_script_da_skill(self):
        self.assertIn("- `<skill>` é o diretório deste `SKILL.md`", SKILL)
        self.assertIn("Execute, sem alterar nem reescrever, `sh '{{skill}}/scripts/sonda.sh' '{{worktree}}' '{{insumos}}' "
                      "'{{run_dir}}/sonda.md' {{sonda}}`", PEDIDOS["sonda"])

    def test_sem_gatilho_design_livre_e_conferencia_so_da_lista(self):
        self.assertIn("sem gatilho, vale `-` ou uma decisão técnica em texto livre", PEDIDOS["planejador"])
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("A conferência é só esta lista: sem gatilho, o conteúdo de `## Design` não é conferido", etapa2)

    def test_programador_grava_e_le_so_em_insumos(self):
        self.assertIn("`<insumos>` = `<FIRE_WORKTREE_ROOT>/.fire-insumos-<RUN_ID>`", SKILL)
        self.assertIn('ex.insumos / f"round-{ex.nn}-build{sufixo}.md"', MONTAGEM_PY)  # saída do Programador em <insumos>
        etapa4 = SKILL.split("### 4. Rodada: Programador")[1].split("### 5.")[0]
        self.assertIn("python3 <skill>/scripts/insumos.py <run_dir>/contract-rN.md <run_dir>/ticket.md <insumos>", etapa4)
        self.assertIn("preserva códigos do produto", etapa4)
        self.assertIn("referência ambígua", etapa4)
        self.assertIn("nunca leva Expectations, `<run_dir>` nem caminho de contrato", etapa4)
        self.assertIn("Não procure nem leia contrato", PEDIDOS["programador"])
        self.assertIn("nem a skill Fire: este pedido já traz tudo", PEDIDOS["programador"])
        self.assertIn("rodada.py build <run_dir>", etapa4)
        self.assertIn("move o relatório de `<insumos>` para `<run_dir>`", etapa4)

    def test_teardown_remove_insumos(self):
        teardown = TEARDOWN
        self.assertIn('rm -r "<FIRE_WORKTREE_ROOT>/.fire-insumos-<RUN_ID>"', teardown)

    def test_titulo_do_contrato_nao_abre_retry(self):
        etapa2 = SKILL.split("### 2. Derivar e apresentar o contrato")[1].split("### 3.")[0]
        self.assertIn("O título `# Contrato <TICKET> rN` é informativo", etapa2)
        self.assertIn("não abre retry nem vira lacuna", etapa2)

    def test_worker_edita_so_por_caminho_absoluto(self):
        self.assertIn("Edite e crie arquivos só por caminho absoluto dentro de `diretório:`", PEDIDO_PY)

    def test_arquivo_ausente_na_base_nao_bloqueia_o_planejador(self):
        self.assertIn("Arquivo ausente na base ou busca sem resultado não bloqueia o contrato", PEDIDOS["planejador"])


if __name__ == "__main__":
    unittest.main()
