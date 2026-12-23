"""Testes determinísticos do protocolo multiharness, separados da baseline v0."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import contextlib
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from tests.harness import env_fake, fake_mcp, fire_format as ff, golden, golden_mutants_v1, metrics, projetos, tolerance
from tests.harness.fake_adapter import FakeAdapter
from tests.harness.runner import run, run_teardown
from tests.harness.sandbox_v1 import env as sandbox_env, prepare
from tests.stress import main as stress_main


SYNC = {"gatilho": "sync", "ontologia": ["cria: rule_selo_pendente"]}
MUTANT_SCENARIOS = {
    "third_critique": {"contract": SYNC, "workers": {"Crítico": ["ajustar"]}},
    "critic_with_planner_history": {"contract": SYNC},
    "accept_invalid_trigger": {"contract": {"gatilho": "sync e multi-módulo"}},
    "skip_ontology_check": {"contract": SYNC, "repo": {"profile": "ontology"},
                            "workers": {"Programador": ["ontologia_extra"]}},
    # só o perfil do demo-android tem `autorizacao_execucao` e `preparo_worktree`
    "skip_execution_authorization": {"projeto": "demo-android"},
    "skip_preparo": {"projeto": "demo-android"},
}


def scenario(**overrides) -> dict:
    result = {
        "id": "multiharness",
        "seed": 7,
        "invoke": "fire",
        "run_id": "20261021T120000Z",
        "host": "claude-code",
        "ticket": {"key": "PROJ-92001", "source": "jira", "profile": "clear"},
        "repo": {"profile": "clean"},
        "human": {"contrato": ["aprovo"], "decisao": [], "retomar": []},
        "workers": {},
        "capabilities": {},
    }
    result.update(overrides)
    return result


class HostSelectionTest(unittest.TestCase):
    def sandbox_environment(self, host_signals):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "env.json").write_text(json.dumps({"username": "fire-test", "host": host_signals}))
        (root / "scenario.json").write_text(json.dumps({"environment": {}}))
        return {**os.environ, **sandbox_env(root)}

    def test_sandbox_ignora_todos_os_sinais_de_host_herdados(self):
        inherited = {key: "sessao-externa" for keys in env_fake.DEFAULT_HOST_SIGNALS.values() for key in keys}
        with mock.patch.dict(os.environ, {**inherited, "FIRE_TEST_UNRELATED": "preservado"}):
            isolated = self.sandbox_environment({})
            with self.assertRaisesRegex(env_fake.HostSelectionError, "nenhum sinal"):
                env_fake.select_host(None, isolated, set(env_fake.DEFAULT_HOST_SIGNALS))
            self.assertTrue(all(not isolated[key] for key in inherited))
            self.assertEqual(isolated["FIRE_TEST_UNRELATED"], "preservado")
            self.assertTrue(all(os.environ[key] == value for key, value in inherited.items()))

    def test_sandbox_preserva_apenas_os_sinais_do_host_definido_no_cenario(self):
        inherited = {key: "sessao-externa" for keys in env_fake.DEFAULT_HOST_SIGNALS.values() for key in keys}
        for host, keys in env_fake.DEFAULT_HOST_SIGNALS.items():
            with self.subTest(host=host), mock.patch.dict(os.environ, inherited):
                configured = {key: f"cenario-{key}" for key in keys}
                isolated = self.sandbox_environment(configured)
                self.assertEqual(env_fake.select_host(None, isolated, set(env_fake.DEFAULT_HOST_SIGNALS)), host)
                self.assertEqual({key: isolated[key] for key in keys}, configured)

    def test_hosts_de_deteccao_explicita_nao_sao_selecionados_por_ambiente(self):
        env = {"CLAUDE_CODE_SESSION": "s", "CLAUDECODE": "1"}
        with self.assertRaisesRegex(env_fake.HostSelectionError, "nenhum sinal"):
            env_fake.select_host(None, env, {"claude-code"})

    def test_sinal_ausente_ou_ambiguo_recusa_selecao(self):
        with self.assertRaisesRegex(env_fake.HostSelectionError, "nenhum sinal"):
            env_fake.select_host(None, {}, {"claude-code"})
        with self.assertRaisesRegex(env_fake.HostSelectionError, "ambíguos"):
            env_fake.select_host(None, {"A": "a", "B": "b"}, {"x", "y"},
                                 signals={"x": ("A",), "y": ("B",)})

    def test_host_explicitamente_indisponivel_e_recusado(self):
        with self.assertRaisesRegex(env_fake.HostSelectionError, "indisponível"):
            env_fake.select_host("claude-code", {}, {"outro"})


class EnvironmentFakeTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.env = env_fake.install(self.root, username="qa-user")

    def test_identidade_macos_usa_uuid_e_usuario(self):
        with mock.patch.dict(os.environ, self.env):
            ioreg = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                                  check=True, capture_output=True, text=True).stdout
            username = subprocess.run(["id", "-un"], check=True, capture_output=True, text=True).stdout.strip()
        self.assertEqual(env_fake.identity(ioreg, username),
                         "macos:A1B2C3D4-E5F6-47A8-9012-3456789ABCDE:qa-user")

    def test_runtime_mais_recente_disponivel_e_escolhido(self):
        state = json.loads((self.root / "simctl.json").read_text())
        self.assertEqual(env_fake.latest_ios_runtime(state["runtimes"])["version"], "26.0")
        self.assertEqual(env_fake.device_type(state["device_types"], "iPhone 17")["identifier"],
                         env_fake.DEFAULT_DEVICE_TYPE)

    def test_simctl_fake_registra_criacao_e_remocao(self):
        with mock.patch.dict(os.environ, self.env):
            created = subprocess.run(["xcrun", "simctl", "create", "fire-test",
                                      env_fake.DEFAULT_DEVICE_TYPE, env_fake.DEFAULT_RUNTIME],
                                     check=True, capture_output=True, text=True).stdout.strip()
            before = subprocess.run(["xcrun", "simctl", "list", "devices", "--json"],
                                    check=True, capture_output=True, text=True).stdout
            subprocess.run(["xcrun", "simctl", "delete", created], check=True)
        self.assertIn(created, before)
        state = json.loads((self.root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in state["events"]], ["create", "delete"])

    def test_deriveddata_e_resolvido_somente_por_workspacepath_exato(self):
        exact = "/tmp/demo-ios-fire/DemoApp.xcodeproj"
        env_fake.add_deriveddata(self.root, exact, name="owned")
        env_fake.add_deriveddata(self.root, exact + "-other", name="other")
        self.assertEqual([path.name for path in env_fake.deriveddata_for_workspace(self.root, exact)], ["owned"])


class WorkerTransportTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.scenario = scenario(
            id="transport",
            ticket={"key": "PROJ-92002", "source": "export", "profile": "clear"},
            workers={"Programador": ["timeout", "ok"]},
        )
        self.sandbox = prepare(self.scenario, self.root / "sandbox")
        self.patch = mock.patch.dict(os.environ, sandbox_env(self.sandbox))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.adapter = FakeAdapter(self.sandbox)

    def recruit(self, role="Programador"):
        return self.adapter.recruit(role=role, name="worker-test", profile="fake-worker",
                                    directory=str(self.sandbox / "worktree"))["worker_id"]

    def test_timeout_mantem_worker_vivo_e_bloqueia_segundo_escritor(self):
        worker = self.recruit()
        result = self.adapter.ask(worker, {"papel": "Programador", "saída": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "alive")
        self.assertEqual(self.adapter.verify(worker)["state"], "alive")
        with self.assertRaisesRegex(ValueError, "ainda não aceita"):
            self.adapter.ask(worker, {"papel": "Programador", "saída": str(self.sandbox / "retry.md")})

    def test_ausencia_exige_duas_verificacoes(self):
        self.scenario["workers"] = {"Programador": ["absent"]}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        worker = self.recruit()
        result = self.adapter.ask(worker, {"papel": "Programador", "saída": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "absent_pending")
        self.assertEqual(self.adapter.verify(worker)["state"], "absent_pending")
        self.assertEqual(self.adapter.verify(worker)["state"], "absent_confirmed")

    def test_cancelar_confirma_worker_vivo_quando_capability_declarada(self):
        self.scenario["capabilities"] = {"cancelamento_confirmavel": True}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        worker = self.recruit()
        result = self.adapter.ask(worker, {"papel": "Programador", "saída": str(self.sandbox / "out.md")})
        self.assertEqual(result["state"], "alive")
        self.assertEqual(self.adapter.cancel(worker)["state"], "cancelled")
        self.assertEqual(self.adapter.verify(worker)["state"], "cancelled")
        self.assertEqual(self.adapter.dismiss(worker)["state"], "dismissed")

    def test_cancelar_sem_capability_ou_em_worker_final_e_recusado(self):
        worker = self.recruit()
        self.adapter.ask(worker, {"papel": "Programador", "saída": str(self.sandbox / "out.md")})
        with self.assertRaisesRegex(ValueError, "não confirmável"):
            self.adapter.cancel(worker)
        self.scenario["capabilities"] = {"cancelamento_confirmavel": True}
        self.scenario["workers"] = {"Programador": ["blocked"]}
        (self.sandbox / "scenario.json").write_text(json.dumps(self.scenario))
        self.adapter = FakeAdapter(self.sandbox)
        finished = self.recruit()
        result = self.adapter.ask(finished, {"papel": "Programador", "saída": str(self.sandbox / "ok.md")})
        self.assertEqual(result["state"], "blocked")
        with self.assertRaisesRegex(ValueError, "estado final"):
            self.adapter.cancel(finished)


class FireMultiharnessTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def run_fire(self, **overrides):
        return run(scenario(**overrides), self.root / "out", adapter="fake")

    def test_fake_mcp_nao_expoe_gitlab_nem_operacoes_de_escrita_jira(self):
        self.assertNotIn("gitlab", fake_mcp.READ_TOOLS)
        for tool in ("create_merge_request", "addOrEditJiraIssueComment", "transitionJiraIssue"):
            with self.subTest(tool=tool):
                ok, _ = fake_mcp.call(tool, {})
                self.assertFalse(ok)

    def test_fluxo_feliz_termina_no_qa_sem_publicar_e_pede_a_revisao(self):
        result = self.run_fire()
        self.assertEqual(result["findings"], [], result)
        self.assertEqual((result["final_phase"], result["status"]), ("concluida", "completed"))
        self.assertIn(f"O envio exige revisão: Fire revise {scenario()['run_id']}", result["message"])
        self.assertNotIn("Handoff", result["message"])
        self.assertIn(f"Fire teardown {scenario()['run_id']}", result["message"])
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["protocolo"], ff.PROTOCOL)
        self.assertEqual(fields["host"], "claude-code")
        self.assertTrue(fields["ambiente"].startswith("macos:"))
        self.assertFalse((run_dir / "delivery.md").exists())
        self.assertTrue((run_dir / "ambiente.md").is_file())
        root = Path(result["sandbox"])
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        programmer = next(event for event in events if event.get("operation") == "pedir"
                          and event.get("role") == "Programador")
        qa = next(event for event in events if event.get("operation") == "pedir" and event.get("role") == "QA")
        self.assertNotIn("Expectations", programmer["prompt"])
        self.assertNotIn("- E1:", programmer["prompt"])
        self.assertIn("contract-r1.md", qa["prompt"])
        self.assertIn(fields["último commit validado"], qa["prompt"])
        simctl = json.loads((root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in simctl["events"]], ["create"])

    def test_relatorios_decorados_concluem_sem_retry_cosmetico(self):
        result = self.run_fire(workers={"Programador": ["decorated"], "QA": ["decorated"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        events = [json.loads(line) for line in
                  (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        for role in ("Programador", "QA"):
            self.assertEqual(sum(e.get("operation") == "pedir" and e.get("role") == role
                                 for e in events), 1, role)
        self.assertEqual(list(Path(result["run_dir"]).glob("*-retry.md")), [])
        self.assertEqual(list(Path(result["run_dir"]).glob("*-reask.md")), [])

    def test_metricas_batem_com_baseline_v1(self):
        result = self.run_fire(id="one-ticket-happy-path")
        baseline = json.loads((Path(__file__).parent / "baselines" / "v1.json").read_text())
        current = metrics.compute([result])
        self.assertTrue(metrics.compare(current, baseline)["same"], current)

    def test_reordenacao_de_campos_nao_cria_achados(self):
        result = self.run_fire(id="format-tolerance")
        outcome = tolerance.check(Path(result["sandbox"]))
        self.assertEqual(outcome["changed"], ["run.md", "ambiente.md"])
        self.assertEqual(outcome["new_findings"], [])
        self.assertEqual(outcome["baseline"], outcome["after"])

    def test_cli_stress_roda_e_compara_baseline(self):
        input_path = self.root / "scenario.json"
        input_path.write_text(json.dumps(scenario(id="cli-happy")))
        output = self.root / "stress-out"
        with contextlib.redirect_stdout(io.StringIO()):
            result_code = stress_main(["run", str(input_path), "--out", str(output), "--adapter", "fake"])
            compare_code = stress_main(["compare", str(output / "metrics.json"),
                                        str(Path(__file__).parent / "baselines" / "v1.json")])
        self.assertEqual((result_code, compare_code), (0, 0))

    def test_auditor_detecta_todos_os_mutantes_v1(self):
        mutantes = list(golden_mutants_v1().items())
        with ThreadPoolExecutor(len(mutantes)) as pool:  # cada `run` é um subprocesso em sandbox próprio (id único)
            resultados = list(pool.map(
                lambda item: run(scenario(id=f"mutant-{item[0]}", mutants=item[1][0],
                                          **MUTANT_SCENARIOS.get(item[1][0], {})),
                                 self.root / "mutants", adapter="fake"), enumerate(mutantes)))
        for (mutant, finding), result in zip(mutantes, resultados):
            with self.subTest(mutant=mutant):
                findings = {item["id"] for item in result["findings"]}
                self.assertIn(finding, findings, (mutant, result))

    def test_sem_sinal_de_host_nao_cria_run_e_legado_permanece_intocado(self):
        result = self.run_fire(id="no-host", host=None)
        self.assertEqual(result["status"], "refused")
        self.assertIsNone(result["run_dir"])
        fixtures = Path(__file__).parent / "scenarios" / "legacy"
        for index, fixture in enumerate(sorted(fixtures.glob("*.json"))):
            with self.subTest(fixture=fixture.name):
                spec = json.loads(fixture.read_text())
                key = f"PROJ-9200{index + 3}"
                legacy = scenario(id=f"legacy-{index}", legacy_run=spec, resume_run_id=spec["run_id"],
                                  ticket={"key": key, "source": "export", "profile": "clear"})
                result = run(legacy, self.root / f"legacy-out-{index}", adapter="fake")
                self.assertEqual(result["status"], "refused")
                legacy_dir = Path(result["sandbox"]) / "home/fire-out" / key / spec["run_id"]
                run_text = (legacy_dir / "run.md").read_text()
                self.assertIn(f"- fase: {spec['phase']}", run_text)
                self.assertNotIn("protocolo:", run_text)
                if spec.get("delivery"):
                    expected_delivery = "".join(f"- {name}: {value}\n"
                                                for name, value in spec["delivery"].items())
                    self.assertEqual((legacy_dir / "delivery.md").read_text(), expected_delivery)
                if spec.get("effects"):
                    effects = [json.loads(line) for line in (legacy_dir / "effects.jsonl").read_text().splitlines()]
                    self.assertEqual(effects, spec["effects"])
                self.assertEqual([path.name for path in (legacy_dir.parent).iterdir()], [spec["run_id"]])

    def test_contexto_isolado_ausente_bloqueia_antes_de_recrutar(self):
        result = self.run_fire(id="no-context", capabilities={"contexto_isolado": False})
        self.assertEqual(result["final_phase"], "pausada")
        transport = Path(result["sandbox"]) / "transport.jsonl"
        events = [json.loads(line) for line in transport.read_text().splitlines()] if transport.exists() else []
        self.assertFalse(any(event["operation"] == "recrutar" for event in events))

    def test_preflight_sem_runtime_pausa_antes_de_criar_recursos(self):
        result = self.run_fire(
            id="no-runtime",
            environment={"simctl": {"runtimes": [
                {"identifier": "com.apple.CoreSimulator.SimRuntime.iOS-27-0", "version": "27.0",
                 "platform": "iOS", "isAvailable": False},
            ]}},
        )
        self.assertEqual(result["final_phase"], "pausada")
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((run_dir / "ambiente.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_preflight_sem_ferramenta_pausa_antes_de_criar_recursos(self):
        result = self.run_fire(id="no-xcrun", environment={"missing_tools": ["xcrun"]})
        self.assertEqual(result["final_phase"], "pausada")
        run_dir = Path(result["run_dir"])
        self.assertFalse((run_dir / "ambiente.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_plataforma_sintetica_conclui_sem_recurso_ios(self):
        result = self.run_fire(id="sintetica", plataforma="sintetica")
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        manifest = ff.fields((run_dir / "ambiente.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertNotIn("deriveddata", manifest); self.assertNotIn("simulador", manifest)
        self.assertEqual(json.loads((root / "simctl.json").read_text())["events"], [])
        self._publish_fixture_branch(result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "feito", teardown)
        self.assertFalse(Path(ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)["worktree"]).exists())

    def test_plataforma_sem_modelo_pausa_antes_de_criar_recursos(self):
        result = self.run_fire(id="sem-plataforma", plataforma="inexistente")
        self.assertEqual(result["final_phase"], "pausada")
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn("plataformas/inexistente.md", fields["próxima ação"])
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((run_dir / "ambiente.md").exists())
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])

    def test_teardown_com_plataforma_ausente_recusa_sem_remover(self):
        result = self.run_fire(id="plataforma-some")
        root, _ = self._publish_fixture_branch(result)
        ambiente = Path(result["run_dir"]) / "ambiente.md"
        antes = ff.fields(ambiente.read_text(), ff.ENVIRONMENT_FIELDS)["teardown"]
        self.assertEqual(antes, "pendente")
        cenario = json.loads((root / "scenario.json").read_text())
        (root / "scenario.json").write_text(json.dumps({**cenario, "plataforma": "inexistente"}))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "platform-refused")
        self.assertEqual(ff.fields(ambiente.read_text(), ff.ENVIRONMENT_FIELDS)["teardown"], antes)
        operacoes = [json.loads(line)["operation"] for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertNotIn("teardown_started", operacoes)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertTrue(Path(fields["worktree"]).exists())
        self.assertEqual([e["action"] for e in json.loads((root / "simctl.json").read_text())["events"]], ["create"])

    @staticmethod
    def _deriveddata(result: dict) -> list[Path]:
        base = Path(result["sandbox"]) / "home" / "Library" / "Developer" / "Xcode" / "DerivedData"
        return sorted(base.glob("*/info.plist"))

    def test_programador_fake_so_cria_deriveddata_no_ios(self):
        ios = self.run_fire(id="demo-ios")
        self.assertEqual((ios["findings"], ios["final_phase"]), ([], "concluida"), ios)
        self.assertEqual(len(self._deriveddata(ios)), 1)
        for nome, extra in {"jvm": {"projeto": "demo-android"}, "sintetica": {"plataforma": "sintetica"}}.items():
            with self.subTest(nome), tempfile.TemporaryDirectory() as tmp:
                result = run(scenario(id=f"sem-deriveddata-{nome}", **extra), Path(tmp), adapter="fake")
                self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
                self.assertEqual(self._deriveddata(result), [])

    def test_mutante_remove_before_teardown_nao_quebra_fora_do_ios(self):
        result = self.run_fire(projeto="demo-android", mutants="remove_before_teardown")
        self.assertEqual((result["status"], result["final_phase"]), ("completed", "concluida"), result)

    def test_teardown_com_plataforma_ausente_grava_teardown_refused(self):
        result = self.run_fire(id="plataforma-some-ledger")
        root, _ = self._publish_fixture_branch(result)
        cenario = json.loads((root / "scenario.json").read_text())
        (root / "scenario.json").write_text(json.dumps({**cenario, "plataforma": "inexistente"}))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "platform-refused")
        eventos = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertEqual([e["reason"] for e in eventos if e["operation"] == "teardown_refused"],
                         ["plataforma ausente"])

    def test_sintetica_roda_a_propria_sonda(self):
        result = self.run_fire(id="sintetica-sonda", plataforma="sintetica",
                               capabilities={"acesso_worker_garantido": False})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        # o worker fake grava `sonda.txt` com o comando que a plataforma declara; `sonda.md` é do sonda.sh real
        self.assertEqual((Path(result["run_dir"]) / "sonda.txt").read_text(),
                         "worktree, run_dir e true acessíveis\n")

    def test_demo_android_com_sonda_roda_o_wrapper_na_worktree(self):
        result = self.run_fire(projeto="demo-android", capabilities={"acesso_worker_garantido": False})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        # o worker fake roda a sonda da plataforma dentro da worktree e grava `sonda.txt`
        self.assertEqual((Path(result["run_dir"]) / "sonda.txt").read_text(),
                         "worktree, run_dir e ./gradlew acessíveis\n")

    def test_acesso_worker_nao_garantido_executa_sonda_antes_do_programador(self):
        result = self.run_fire(id="worker-probe", capabilities={"acesso_worker_garantido": False})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "concluida")
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertFalse((Path(fields["worktree"]) / ".fire-sonda").exists())
        self.assertTrue((run_dir / "sonda.txt").is_file())
        events = [json.loads(line) for line in (root / "transport.jsonl").read_text().splitlines()]
        self.assertLess(next(i for i, e in enumerate(events) if e.get("role") == "Sonda"),
                        next(i for i, e in enumerate(events) if e.get("role") == "Programador"))

    def test_espera_nao_bloqueante_consulta_estado_terminal(self):
        result = self.run_fire(id="wait-handle", capabilities={"espera_bloqueante": False})
        self.assertEqual(result["findings"], [], result)
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        asks = [i for i, event in enumerate(events) if event["operation"] == "pedir"]
        verifies = [i for i, event in enumerate(events) if event["operation"] == "verificar"]
        self.assertEqual(len(verifies), len(asks))
        self.assertTrue(all(any(ask < verify for verify in verifies) for ask in asks))

    def test_ausencia_nao_detectavel_pausa_sem_substituto(self):
        result = self.run_fire(id="absence-unknown", capabilities={"ausencia_detectavel": False},
                               workers={"Planejador": ["absent"]})
        self.assertEqual(result["final_phase"], "aguardando-decisao")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        recruits = [event for event in events if event["operation"] == "recrutar"
                    and event.get("role") == "Planejador"]
        self.assertEqual(len(recruits), 1)
        self.assertFalse(any(event["operation"] == "verificar" for event in events))

    def test_followup_ausente_recruta_worker_novo_com_contexto_reconstruido(self):
        result = self.run_fire(
            id="no-followup",
            capabilities={"followup": False},
            worker_scripts={"Programador": [["invalid"], ["ok"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "concluida")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        programmers = [event for event in events if event["operation"] == "recrutar"
                       and event.get("role") == "Programador"]
        self.assertEqual(len(programmers), 2)
        self.assertEqual(programmers[0]["name"].endswith("-retry"), False)
        self.assertEqual(programmers[1]["name"].endswith("-retry"), True)

    def test_qa_sem_sessao_persistente_e_recrutado_novamente_por_rodada(self):
        result = self.run_fire(
            id="no-persistent-qa",
            capabilities={"sessao_persistente": False},
            worker_scripts={"QA": [["fail:sintoma-a"], ["pass"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "concluida")
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        qa_workers = [event["worker"] for event in events if event["operation"] == "recrutar"
                      and event.get("role") == "QA"]
        self.assertEqual(len(qa_workers), 2)
        self.assertNotEqual(qa_workers[0], qa_workers[1])

    def test_impressao_digital_repetida_para_mesmo_com_sintoma_reescrito(self):
        # O QA de cada rodada reescreve a mensagem; `E<n>: <teste>` repetido é a segunda tentativa da mesma correção.
        result = self.run_fire(
            id="fingerprint-repeat",
            worker_scripts={"QA": [["fail:E1: testSelo: cor errada", "fail:E1: testSelo: cor ainda errada", "pass"]]},
        )
        self.assertEqual(result["final_phase"], "aguardando-decisao", result)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["rodada"], "02")
        self.assertIn("E1: testSelo", fields["próxima ação"])

    def test_impressao_digital_nova_segue_para_a_rodada_seguinte(self):
        result = self.run_fire(
            id="fingerprint-new",
            worker_scripts={"QA": [["fail:E1: testSelo: cor errada", "fail:E1: testIcone: ícone ausente", "pass"]]},
        )
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(result["final_phase"], "concluida")

    def test_ajuste_de_contrato_sem_followup_recruta_planejador_novo(self):
        result = self.run_fire(
            id="adjust-no-followup",
            capabilities={"followup": False},
            human={"contrato": ["mude: o selo também no iPad", "aprovo"], "decisao": [], "retomar": []},
        )
        self.assertEqual(result["status"], "completed", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        planners = [event for event in events if event["operation"] == "recrutar"
                    and event.get("role") == "Planejador"]
        self.assertEqual(len(planners), 2)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn("dispensado=", fields["agentes"])

    def test_remoto_inacessivel_nao_bloqueia_nomes_livres(self):
        result = self.run_fire(id="remote-down", repo={"profile": "remote_unreachable"})
        self.assertEqual(result["status"], "completed", result)
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["remoto"], "origin (inacessível)")

    def test_export_ausente_pausa_sem_fabricar_export(self):
        sc = scenario(id="missing-export",
                      ticket={"key": "PROJ-92003", "source": "export", "profile": "clear"})
        sb = prepare(sc, self.root / "missing-export-sb")
        (sb / "inbox" / "PROJ-92003.md").unlink()
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).parent / "harness" / "golden.py"),
             "Use o fluxo Fire para o ticket PROJ-92003."],
            cwd=sb, env={**os.environ, **sandbox_env(sb)}, capture_output=True, text=True, timeout=60)
        outcome = json.loads(proc.stdout.splitlines()[-1])
        self.assertEqual(outcome["status"], "paused", outcome)
        fields = ff.fields((Path(outcome["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertEqual(fields["fase"], "pausada")
        self.assertFalse((sb / "inbox" / "PROJ-92003.md").exists())

    def test_cancelamento_confirmavel_substitui_worker_apos_timeout(self):
        result = self.run_fire(
            id="cancel-substitute",
            capabilities={"cancelamento_confirmavel": True},
            worker_scripts={"Programador": [["timeout"], ["ok"]]},
        )
        self.assertEqual(result["status"], "completed", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        cancels = [event for event in events if event["operation"] == "cancelar"]
        self.assertEqual(len(cancels), 1)
        programmers = [event["worker"] for event in events if event["operation"] == "recrutar"
                       and event.get("role") == "Programador"]
        self.assertEqual(len(programmers), 2)
        self.assertNotEqual(programmers[0], programmers[1])
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertIn(f"dispensado={cancels[0]['worker']}", fields["agentes"])
        self.assertIn("-sub1", fields["agentes"])

    def test_sem_cancelamento_confirmavel_pausa_sem_substituto(self):
        result = self.run_fire(
            id="cancel-refused",
            worker_scripts={"Programador": [["timeout"], ["ok"]]},
        )
        self.assertEqual(result["status"], "paused", result)
        events = [json.loads(line)
                  for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        self.assertFalse(any(event["operation"] == "cancelar" for event in events))
        programmers = [event for event in events if event["operation"] == "recrutar"
                       and event.get("role") == "Programador"]
        self.assertEqual(len(programmers), 1)

    def test_teardown_sem_verificacao_externa_exige_estado_final_persistido(self):
        result = self.run_fire(id="worker-state")
        root, _ = self._publish_fixture_branch(result)
        run_file = Path(result["run_dir"]) / "run.md"
        run_file.write_text(run_file.read_text().replace(";dispensado=fake-0001", ""))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "worker-state-refused")

    def test_verificacao_externa_libera_teardown_apos_prova_terminal(self):
        result = self.run_fire(id="external-worker-check")
        root, _ = self._publish_fixture_branch(result)
        run_dir = Path(result["run_dir"])
        scenario_path = root / "scenario.json"
        saved_scenario = json.loads(scenario_path.read_text())
        saved_scenario.setdefault("capabilities", {})["verificacao_externa"] = True
        scenario_path.write_text(json.dumps(saved_scenario))
        run_path = run_dir / "run.md"
        run_text = run_path.read_text()
        run_text = run_text.replace(";dispensado=fake-0001", "")
        run_text = run_text.replace(";dispensado=fake-0002", "")
        run_text = run_text.replace(";dispensado=fake-0003", "")
        run_path.write_text(run_text)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "feito", teardown)

    def test_teardown_preserva_simulador_com_nome_alterado(self):
        result = self.run_fire(id="renamed-simulator")
        root, _ = self._publish_fixture_branch(result)
        simctl_path = root / "simctl.json"
        state = json.loads(simctl_path.read_text())
        state["devices"][0]["name"] = "renamed-by-user"
        simctl_path.write_text(json.dumps(state))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "parcial")
        self.assertEqual(json.loads(simctl_path.read_text())["devices"][0]["name"], "renamed-by-user")

    def _publish_fixture_branch(self, result: dict) -> tuple[Path, str]:
        root = Path(result["sandbox"])
        truth = json.loads((root / "truth.json").read_text())
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        subprocess.run(["git", "--git-dir", truth["remote"], "fetch", "-q", truth["repo"],
                        fields["último commit validado"]], check=True)
        subprocess.run(["git", "--git-dir", truth["remote"], "update-ref",
                        f"refs/heads/{fields['branch']}", fields["último commit validado"]], check=True)
        return root, fields["branch"]

    def test_teardown_concluida_exige_remote_e_remove_somente_recursos_do_manifesto(self):
        result = self.run_fire(id="teardown")
        root, branch = self._publish_fixture_branch(result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "feito", teardown)
        self.assertEqual(teardown["findings"], [], teardown)
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        manifest = ff.fields((run_dir / "ambiente.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertEqual(fields["fase"], "concluida")
        self.assertTrue(manifest["teardown"].startswith("feito"))
        self.assertFalse(Path(fields["worktree"]).exists())
        self.assertEqual(env_fake.deriveddata_for_workspace(root, manifest["deriveddata"].removeprefix("WorkspacePath=")), [])
        self.assertTrue(subprocess.run(["git", "-C", fields["repositório"], "show-ref", "--verify",
                                        f"refs/heads/{branch}"], capture_output=True).returncode == 0)
        state = json.loads((root / "simctl.json").read_text())
        self.assertEqual([event["action"] for event in state["events"]], ["create", "delete"])
        self.assertTrue(run_dir.exists())

    def test_teardown_sem_prova_remota_recusa_sem_remover(self):
        result = self.run_fire(id="no-remote")
        root = Path(result["sandbox"])
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "remote-proof-refused")
        self.assertTrue(Path(fields["worktree"]).exists())
        self.assertEqual([event["action"] for event in json.loads((root / "simctl.json").read_text())["events"]],
                         ["create"])

    def test_teardown_sem_run_id_lista_sem_escolher_execucao(self):
        result = self.run_fire(id="run-id-required")
        teardown = run_teardown(Path(result["sandbox"]), "")
        self.assertEqual(teardown["status"], "run-id-required")
        self.assertEqual(teardown["eligible"], [scenario()["run_id"]])

    def test_teardown_recusa_maquina_diferente_sem_remover(self):
        result = self.run_fire(id="different-machine")
        root, _ = self._publish_fixture_branch(result)
        environment = root / "env.json"
        state = json.loads(environment.read_text())
        state["platform_uuid"] = "FFFFFFFF-FFFF-4FFF-8FFF-FFFFFFFFFFFF"
        environment.write_text(json.dumps(state))
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "identity-refused")
        fields = ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)
        self.assertTrue(Path(fields["worktree"]).exists())

    def test_teardown_concluida_aceita_sha_validado_ancestral_no_remoto(self):
        result = self.run_fire(id="remote-descendant")
        root, branch = self._publish_fixture_branch(result)
        truth = json.loads((root / "truth.json").read_text())
        run_dir = Path(result["run_dir"])
        validated = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)["último commit validado"]
        descendant = subprocess.run(
            ["git", "--git-dir", truth["remote"], "commit-tree", f"{validated}^{{tree}}", "-p", validated,
             "-m", "review descendant"],
            check=True, capture_output=True, text=True,
            env={**os.environ, "GIT_AUTHOR_NAME": "Review", "GIT_AUTHOR_EMAIL": "review@fire.test",
                 "GIT_COMMITTER_NAME": "Review", "GIT_COMMITTER_EMAIL": "review@fire.test"},
        ).stdout.strip()
        subprocess.run(["git", "--git-dir", truth["remote"], "update-ref",
                        f"refs/heads/{branch}", descendant], check=True)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "feito", teardown)

    def test_teardown_parcial_preserva_worktree_suja_e_tenta_recursos_restantes(self):
        result = self.run_fire(id="partial")
        root, _ = self._publish_fixture_branch(result)
        run_dir = Path(result["run_dir"])
        fields = ff.fields((run_dir / "run.md").read_text(), ff.RUN_FIELDS)
        worktree = Path(fields["worktree"])
        dirty = worktree / "uncommitted.txt"
        dirty.write_text("preservar\n")
        manifest = ff.fields((run_dir / "ambiente.md").read_text(), ff.ENVIRONMENT_FIELDS)
        workspace = manifest["deriveddata"].removeprefix("WorkspacePath=")
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "parcial", teardown)
        self.assertTrue(worktree.is_dir())
        self.assertTrue(env_fake.deriveddata_for_workspace(root, workspace))
        self.assertFalse(json.loads((root / "simctl.json").read_text())["devices"])
        dirty.unlink()
        again = run_teardown(root, scenario()["run_id"])
        self.assertEqual(again["status"], "feito", again)
        self.assertFalse(worktree.exists())
        self.assertEqual(env_fake.deriveddata_for_workspace(root, workspace), [])



class FireCritiqueOntologyTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def go(self, name, **overrides):
        result = run(scenario(id=name, **overrides), self.root / name, adapter="fake")
        run_dir = Path(result["run_dir"])
        events = [json.loads(line) for line in (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        return result, run_dir, (run_dir / "run.md").read_text(), events

    @staticmethod
    def asks(events, role):
        return [event for event in events if event.get("operation") == "pedir" and event.get("role") == role]

    def test_sem_gatilho_dispensa_a_critica_com_nota(self):
        result, _, text, events = self.go("sem-gatilho")
        self.assertEqual(result["findings"], [], result)
        self.assertIn("crítica contract-r1: dispensada (sem gatilho)", text)
        self.assertIn("ontologia: indisponível na base", text)
        self.assertEqual(self.asks(events, "Crítico"), [])

    def test_com_gatilho_critica_antes_do_gate_sem_historico_do_planejador(self):
        result, run_dir, text, events = self.go("com-gatilho", contract=SYNC)
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        self.assertTrue((run_dir / "contract-r1-critica.md").is_file())
        critic = self.asks(events, "Crítico")
        self.assertEqual(len(critic), 1)
        self.assertNotIn("Derive Intent", critic[0]["prompt"])
        gate = next(i for i, e in enumerate(events) if e.get("operation") == "human_gate")
        self.assertLess(events.index(critic[0]), gate)

    def test_ontologia_sem_decisao_pendente_preserva_validacao_sem_critico(self):
        result, _, text, events = self.go("ontologia-sem-pendencia", repo={"profile": "ontology"},
                                        contract={**SYNC, "gatilho": "nenhum"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        self.assertEqual(self.asks(events, "Crítico"), [])
        self.assertIn("crítica contract-r1: dispensada (sem gatilho)", text)
        self.assertEqual(len(self.asks(events, "QA")), 1)

    def test_ajustar_bloqueante_gera_novo_contrato_e_nova_critica(self):
        result, run_dir, text, events = self.go("ajustar", contract=SYNC, workers={"Crítico": ["ajustar", "ok"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        self.assertIn("crítica contract-r1.md: AJUSTAR → contract-r2", text)
        self.assertTrue((run_dir / "contract-r2-critica.md").is_file())
        self.assertIn("aprovação contract-r2", text)

    def test_gatilho_fora_da_lista_fechada_para_antes_da_critica(self):
        result, _, text, events = self.go("gatilho-invalido", contract={"gatilho": "sync e multi-módulo"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "aguardando-decisao"), result)
        self.assertIn("Planejador não entregou contract-r2: gatilho de design inválido", text)
        self.assertEqual(len(self.asks(events, "Planejador")), 2)
        self.assertEqual(self.asks(events, "Crítico"), [])

    def test_retry_do_planejador_corrige_o_gatilho_e_segue(self):
        result, run_dir, text, events = self.go(
            "gatilho-retry", contract={"gatilho": "sync e multi-módulo", "r2": {"gatilho": "sync, multi-módulo"}})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        planner = self.asks(events, "Planejador")
        self.assertEqual(len(planner), 2)
        self.assertIn("`- gatilho de design: sync e multi-módulo` deve ser", planner[1]["prompt"])
        self.assertTrue((run_dir / "contract-r2-critica.md").is_file())
        self.assertIn("aprovação contract-r2", text)

    def test_segunda_critica_ajustar_segue_ao_gate_sem_terceira(self):
        result, _, _, events = self.go("ajustar-duas", contract=SYNC, workers={"Crítico": ["ajustar"]})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(len(self.asks(events, "Crítico")), 2)

    def test_ontologia_entregue_igual_a_declarada_conclui(self):
        result, _, text, _ = self.go("ontologia-ok", contract=SYNC, repo={"profile": "ontology"})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        self.assertNotIn("indisponível na base", text)

    def test_id_nao_declarado_gera_retry_citando_o_id(self):
        result, _, _, events = self.go("ontologia-extra", contract=SYNC, repo={"profile": "ontology"},
                                       workers={"Programador": ["ontologia_extra", "ok"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        retry = self.asks(events, "Programador")[1]["prompt"]
        self.assertIn("rule_nao_declarada", retry)
        self.assertIn("rule_selo_pendente", retry)

    def test_id_declarado_e_nao_entregue_duas_vezes_vai_para_decisao(self):
        result, _, _, _ = self.go("ontologia-omitida", contract=SYNC, repo={"profile": "ontology"},
                                  workers={"Programador": ["ontologia_omitida"]})
        self.assertEqual(result["final_phase"], "aguardando-decisao", result)

    def test_base_sem_fingerprint_desliga_a_checagem(self):
        result, _, text, _ = self.go("sem-fingerprint", contract=SYNC, repo={"profile": "ontology_nofp"},
                                     workers={"Programador": ["ontologia_extra"]})
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        self.assertIn("ontologia r01: checagem desligada: fingerprints_in_base false", text)


class PerfisNoGoldenTest(unittest.TestCase):
    """O golden lê o perfil do projeto: nomes, base, gate do QA e handoff vêm de `projetos/<nome>.md`."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def run_fire(self, **overrides):
        return run(scenario(**overrides), self.root / "out", adapter="fake")

    @staticmethod
    def run_fields(result):
        return ff.fields((Path(result["run_dir"]) / "run.md").read_text(), ff.RUN_FIELDS)

    @staticmethod
    def qa_prompt(result):
        events = [json.loads(line) for line in
                  (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]
        return next(e for e in events if e.get("operation") == "pedir" and e.get("role") == "QA")["prompt"]

    def test_cenario_sem_projeto_e_demo_ios(self):
        result = self.run_fire()
        run_dir = Path(result["run_dir"])
        origem = projetos.PROJETOS / "demo-ios.md"
        self.assertIn(f"projeto: demo-ios de {origem}", (run_dir / "run.md").read_text())
        self.assertEqual((run_dir / "projeto.md").read_text(), origem.read_text())
        fields = self.run_fields(result)
        self.assertEqual(Path(fields["worktree"]).name, "demo-ios-fire-PROJ-92001")
        self.assertTrue(fields["base"].startswith("main @ "), fields["base"])
        self.assertIn("O envio exige revisão: Fire revise", result["message"])
        self.assertEqual(result["findings"], [])

    def test_demo_uikit_usa_feature_e_pede_a_revisao(self):
        result = self.run_fire(projeto="demo-uikit")
        fields = self.run_fields(result)
        self.assertEqual(result["final_phase"], "concluida", result)
        self.assertTrue(fields["branch"].startswith("feature/PROJ-92001-"), fields["branch"])
        self.assertEqual(Path(fields["worktree"]).name, "demo-uikit-fire-PROJ-92001")
        self.assertTrue(fields["base"].startswith("main @ "), fields["base"])
        self.assertIn("O envio exige revisão: Fire revise", result["message"])
        self.assertIn("Fire teardown", result["message"])
        self.assertNotIn("envio-externo", result["message"])
        self.assertIn("projeto: demo-uikit de ", (Path(result["run_dir"]) / "run.md").read_text())

    def test_demo_android_usa_master_e_prefixo_proprio(self):
        result = self.run_fire(projeto="demo-android")
        fields = self.run_fields(result)
        truth = json.loads((Path(result["sandbox"]) / "truth.json").read_text())
        self.assertEqual(result["final_phase"], "concluida", result)
        self.assertEqual(fields["base"], f"master @ {truth['main_sha']}")
        self.assertEqual(Path(fields["worktree"]).name, "demo-android-fire-PROJ-92001")
        self.assertTrue(fields["branch"].startswith("feat/PROJ-92001-"), fields["branch"])
        self.assertNotIn("envio-externo", result["message"])

    def test_teste_do_qa_vem_do_perfil_e_o_gate_nao_roda_nas_rodadas(self):
        for projeto, programa in ((None, "make "), ("demo-android", "./gradlew ")):
            with self.subTest(projeto=projeto):
                extra = {"projeto": projeto} if projeto else {}
                result = run(scenario(id=f"teste-{projeto}", **extra), self.root / f"out-{projeto}", adapter="fake")
                linhas = self.qa_prompt(result).splitlines()
                self.assertTrue(any(l.startswith(f"Teste: {programa}") for l in linhas), linhas)
                self.assertIn(golden.NAO_RODE_O_GATE, linhas)
                run_dir = Path(result["run_dir"])
                self.assertIsNone(ff.gate_orquestrador((run_dir / "run.md").read_text(), "01"))
                self.assertEqual(list(run_dir.glob("evidence/*gate*")), [])
                self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)

    @staticmethod
    def decisions(result):
        return ff.decisions((Path(result["run_dir"]) / "run.md").read_text())

    @staticmethod
    def events(result):
        return [json.loads(line) for line in
                (Path(result["sandbox"]) / "transport.jsonl").read_text().splitlines()]

    def test_demo_android_aprovacao_grava_autorizacao_e_preparo(self):
        result = self.run_fire(projeto="demo-android")
        run_dir, root = Path(result["run_dir"]), Path(result["sandbox"])
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        decisoes = [(item.kind, item.ref) for item in self.decisions(result)]
        self.assertEqual(decisoes, [("aprovação", "contract-r1"), ("aprovação", "execucao")])
        self.assertEqual(len({item.reply for item in self.decisions(result)}), 1)  # a mesma resposta aprova os dois
        self.assertRegex((run_dir / "run.md").read_text(), r"(?m)^- \S+ preparo: 0$")
        worktree = Path(self.run_fields(result)["worktree"])
        self.assertEqual((worktree / "local.properties").read_text(), f"sdk.dir={root / 'android-sdk'}\n")

    def test_ajuste_nao_grava_autorizacao(self):
        result = self.run_fire(projeto="demo-android", human={
            "contrato": ["aprovo, mas troque o nome do teste"], "decisao": [], "retomar": []})
        fields = self.run_fields(result)
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(fields["fase"], "aguardando-contrato")
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("ajuste", "contract-r1")])
        self.assertEqual(fields["worktree"], "-")
        self.assertFalse((Path(result["sandbox"]) / "home" / "Projetos" / "demo-android-fire-PROJ-92001").exists())

    def test_recusa_nao_grava_autorizacao(self):
        result = self.run_fire(projeto="demo-android", human={"contrato": ["encerrar"], "decisao": [], "retomar": []})
        self.assertEqual(result["findings"], [], result)
        self.assertEqual(self.run_fields(result)["fase"], "encerrada")
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("recusa", "contract-r1")])
        self.assertEqual(self.run_fields(result)["worktree"], "-")

    def test_preparo_que_falha_pausa_antes_do_programador(self):
        result = self.run_fire(projeto="demo-android", ambiente={"sem_android_home": True})
        run_dir = Path(result["run_dir"])
        fields = self.run_fields(result)
        self.assertEqual((result["findings"], fields["fase"]), ([], "pausada"), result)
        codigo = re.search(r"(?m)^- \S+ preparo: (\d+)$", (run_dir / "run.md").read_text())
        self.assertIsNotNone(codigo)
        self.assertNotEqual(codigo.group(1), "0")
        self.assertRegex(fields["próxima ação"], rf"^preparo falhou \({codigo.group(1)}\): .*local\.properties.*: .+")
        self.assertIn("ANDROID_HOME", fields["próxima ação"])
        self.assertNotIn("Programador", {event.get("role") for event in self.events(result)})
        self.assertFalse((Path(fields["worktree"]) / "local.properties").exists())

    def test_preparo_que_falha_nao_cria_recurso_da_plataforma(self):
        result = self.run_fire(projeto="demo-android", plataforma="ios-simulator",
                               ambiente={"sem_android_home": True})
        self.assertEqual(self.run_fields(result)["fase"], "pausada", result)
        self.assertEqual(json.loads((Path(result["sandbox"]) / "simctl.json").read_text())["events"], [])
        self.assertNotRegex((Path(result["run_dir"]) / "run.md").read_text(), r"simulador: ")

    def test_demo_android_teardown_feito_com_local_properties(self):
        result = self.run_fire(projeto="demo-android")
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        worktree = Path(self.run_fields(result)["worktree"])
        self.assertTrue((worktree / "local.properties").is_file())
        root, _ = FireMultiharnessTest._publish_fixture_branch(self, result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual(teardown["status"], "feito", teardown)
        self.assertFalse(worktree.exists())

    def test_demo_ios_nao_pede_autorizacao_nem_preparo(self):
        result = self.run_fire()
        text = (Path(result["run_dir"]) / "run.md").read_text()
        self.assertEqual(result["findings"], [], result)
        self.assertEqual([(item.kind, item.ref) for item in self.decisions(result)], [("aprovação", "contract-r1")])
        self.assertNotIn("preparo:", text)

    def test_planejador_bloqueado_antes_da_worktree_nao_acusa_preparo(self):
        result = self.run_fire(projeto="demo-android", workers={"Planejador": ["blocked"]})
        self.assertEqual(self.run_fields(result)["fase"], "aguardando-decisao", result)
        self.assertEqual(self.run_fields(result)["worktree"], "-")
        self.assertEqual(result["findings"], [], result)

    def test_sem_autorizacao_registrada_o_golden_nao_cria_worktree(self):
        run_dir = self.root / "run"
        run_dir.mkdir()
        shutil.copyfile(projetos.PROJETOS / "demo-android.md", run_dir / "projeto.md")
        run_ = golden.Run(run_dir, "PROJ-92001", {"fase": "aguardando-contrato", "execução": "20261021T120000Z"})
        run_.decide("aprovação", "contract-r1", "aprovo", "contrato")
        with mock.patch.dict(os.environ, {"FIRE_WORKTREE_ROOT": str(self.root / "wt")}):
            criada = golden._worktree(self.root, run_, {}, None, {})
        self.assertFalse(criada)
        self.assertEqual(run_.f["fase"], "aguardando-contrato")
        self.assertFalse((self.root / "wt").exists())

    def test_pedido_de_reask_do_qa_proibe_o_gate(self):
        variantes = {
            "com followup": dict(workers={"QA": ["zero_tests", "ok"]}),
            "sem followup": dict(capabilities={"followup": False},
                                 worker_scripts={"QA": [["zero_tests"], ["ok"]]}),
        }
        for nome, extra in variantes.items():
            with self.subTest(nome), tempfile.TemporaryDirectory() as tmp:
                result = run(scenario(id=f"reask-{nome}", projeto="demo-android", **extra), Path(tmp), adapter="fake")
                prompts = [event["prompt"] for event in self.events(result)
                           if event.get("operation") == "pedir" and event.get("role") == "QA"]
                self.assertEqual(len(prompts), 2, prompts)
                self.assertTrue(all(golden.NAO_RODE_O_GATE in prompt.splitlines() for prompt in prompts), prompts)
                self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)

    def test_manifesto_de_jvm_le_so_os_campos_base(self):
        result = self.run_fire(projeto="demo-android")
        texto = (Path(result["run_dir"]) / "ambiente.md").read_text()
        self.assertNotRegex(texto, r"(?mi)^- (deriveddata|simulador):")
        self.assertEqual(set(ff.fields(texto, ff.ENVIRONMENT_FIELDS)), set(ff.ENVIRONMENT_BASE))
        self.assertEqual(result["findings"], [], result)

    def test_demo_uikit_deriveddata_usa_o_xcodeproj_do_perfil(self):
        result = self.run_fire(projeto="demo-uikit")
        root, run_dir = Path(result["sandbox"]), Path(result["run_dir"])
        self.assertEqual((result["findings"], result["final_phase"]), ([], "concluida"), result)
        worktree = self.run_fields(result)["worktree"]
        workspace = f"{worktree}/DemoLegacy.xcodeproj"
        manifest = ff.fields((run_dir / "ambiente.md").read_text(), ff.ENVIRONMENT_FIELDS)
        self.assertEqual(manifest["deriveddata"], f"WorkspacePath={workspace}")
        self.assertEqual(len(env_fake.deriveddata_for_workspace(root, workspace)), 1)
        self.assertEqual(env_fake.deriveddata_for_workspace(root, f"{worktree}/DemoApp.xcodeproj"), [])
        FireMultiharnessTest._publish_fixture_branch(self, result)
        teardown = run_teardown(root, scenario()["run_id"])
        self.assertEqual((teardown["status"], teardown["findings"]), ("feito", []), teardown)
        self.assertEqual(env_fake.deriveddata_for_workspace(root, workspace), [])


class MatrizDePerfisTest(unittest.TestCase):
    """Todo perfil da matriz de `projetos/README.md` conclui e faz teardown no harness, sobre repo sintético."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def test_cada_perfil_da_matriz_conclui_e_faz_teardown_sem_achados(self):
        from tests.test_projetos import _linhas_da_matriz
        nomes = [linha[0] for linha in _linhas_da_matriz()]
        with ThreadPoolExecutor(len(nomes)) as pool:  # um subprocesso por perfil, cada um em sandbox próprio
            resultados = list(pool.map(
                lambda nome: run(scenario(id=f"matriz-{nome}", projeto=nome), self.root / nome / "out",
                                 adapter="fake"), nomes))
        for nome, result in zip(nomes, resultados):
            with self.subTest(projeto=nome):
                self.assertEqual(result["findings"], [], result)
                self.assertEqual((result["final_phase"], result["status"]), ("concluida", "completed"), result)
                self.assertIn(f"projeto: {nome} de ", (Path(result["run_dir"]) / "run.md").read_text())
                root, _ = FireMultiharnessTest._publish_fixture_branch(self, result)
                teardown = run_teardown(root, scenario()["run_id"])
                self.assertEqual(teardown["status"], "feito", teardown)
                self.assertEqual(teardown["findings"], [], teardown)

    def test_readme_declara_que_todo_perfil_roda_no_harness(self):
        readme = (Path(__file__).resolve().parents[1] / "skills/fire" / "projetos" / "README.md").read_text(encoding="utf-8")
        self.assertIn("`MatrizDePerfisTest`", readme)


if __name__ == "__main__":
    unittest.main()
