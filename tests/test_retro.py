"""Retrospectiva da execução a partir dos relatórios e dos transcripts dos workers (`scripts/retro.py`)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/fire" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import retro  # noqa: E402

SCRIPT = SCRIPTS / "retro.py"
RUN_ID = "20261016T120000Z"
PEDIDO = f"papel: {{papel}}\nexecução: {RUN_ID}\nfase: build\nrodada: 01\n\ntexto"


def claude(caminho: Path, primeira: str, eventos: list[dict]) -> None:
    linhas = [{"type": "system"}, {"type": "user", "message": {"role": "user", "content": primeira}}, *eventos]
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("\n".join(json.dumps(l) for l in linhas) + "\n")


def uso(id_: str, comando: str) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": id_, "name": "Bash", "input": {"command": comando}}]}}


def resultado(id_: str, texto: str, erro: bool = True) -> dict:
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": id_, "is_error": erro, "content": texto}]}}


class RetroTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        raiz = Path(tmp.name)
        self.run_dir = raiz / "out" / "PROJ-1" / RUN_ID
        self.run_dir.mkdir(parents=True)
        (self.run_dir / "run.md").write_text(
            f"# Fire PROJ-1\n- ticket: PROJ-1\n- execução: {RUN_ID}\n- fase: concluida\n- rodada: 02\n"
            "- agentes: Planejador=dispensado=t1;Programador-r01=dispensado=t2;QA-r01=dispensado=t3\n\n## Notas\n")
        (self.run_dir / "contract-r1.md").write_text("x")
        (self.run_dir / "contract-r1-critica.md").write_text("x")
        (self.run_dir / "round-01-build.md").write_text(
            "# Build rodada 01\n- commit: abc\n## Plano\n## Obstáculos\n"
            "- make test → 2; porta 8080 ocupada; contorno: usei 8081; fonte: plataformas/ios-simulator.md\n"
            "## Limitações\n")
        (self.run_dir / "round-01-build-retry.md").write_text("# Build\n## Obstáculos\n-\n")
        (self.run_dir / "round-01-qa.md").write_text(
            "# QA rodada 01\n- veredito: FAIL\n\n## Sintoma\n- E3: testSalvaOffline: não salvou\n## Observações\n")
        self.claude_dir = raiz / "claude"
        self.env = {**os.environ, "FIRE_RETRO_CLAUDE_DIR": str(self.claude_dir)}
        self.antigo = os.environ.copy()
        os.environ.update(FIRE_RETRO_CLAUDE_DIR=str(self.claude_dir))
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(self.antigo)))

    def montar(self) -> str:
        return retro.montar(self.run_dir)

    def test_obstaculos_declarados_e_falhas(self):
        saida = self.montar()
        self.assertIn("- round-01-build: make test → 2; porta 8080 ocupada; contorno: usei 8081; "
                      "fonte: plataformas/ios-simulator.md", saida)
        self.assertIn("- novo pedido: round-01-build-retry.md", saida)
        self.assertIn("- FAIL round-01-qa: E3: testSalvaOffline", saida)
        self.assertIn("- revisões de contrato: 1", saida)
        self.assertIn("- transcripts: 0 (agentes no run.md: 3)", saida)
        self.assertIn("- nenhum transcript encontrado: erros de ferramenta não verificados", saida)
        self.assertIn("- achados: 1", saida)

    def test_erros_do_claude_agrupados_por_mensagem(self):
        for nome, papel in (("a.jsonl", "QA"), ("sub/subagents/b.jsonl", "Programador")):
            claude(self.claude_dir / "p" / nome, PEDIDO.format(papel=papel), [
                uso("1", "echo ===; ls"), resultado("1", "Exit code 1\n(eval):1: === not found"),
                uso("2", "grep -c x f"), resultado("2", "Exit code 1\n0"),
                uso("3", "make test"), resultado("3", "ok", erro=False),
            ])
        saida = self.montar()
        self.assertIn("- ×2 (QA r01, Programador r01): (eval):1: === not found ← `Bash: echo ===; ls`", saida)
        self.assertIn("- ×2 (QA r01, Programador r01): 0 ← `Bash: grep -c x f`", saida)
        self.assertIn("- erros de ferramenta: 2", saida)
        self.assertIn("- saídas não zero sem erro: 2", saida)
        self.assertIn("- chamadas de ferramenta: 6", saida)
        self.assertIn("- achados: 2", saida)

    def test_ignora_sessao_sem_pedido_e_de_outra_execucao_ou_antiga(self):
        erro = [uso("1", "x"), resultado("1", "zsh: command not found: x")]
        claude(self.claude_dir / "orq.jsonl", f"Fire para PROJ-1\nexecução: {RUN_ID}", erro)
        claude(self.claude_dir / "outra.jsonl", PEDIDO.format(papel="QA").replace(RUN_ID, "20261016T130000Z"), erro)
        velho = self.claude_dir / "velho.jsonl"
        claude(velho, PEDIDO.format(papel="QA"), erro)
        os.utime(velho, (1000.0, 1000.0))
        self.assertIn("- transcripts: 0", self.montar())

    def test_pedido_colado_pelo_terminal(self):
        colado = f"\n<pasted_content>\n<hc from=\"t3m\">papel: QA\nexecução: {RUN_ID}\nrodada: 01\n"
        claude(self.claude_dir / "h.jsonl", colado, [uso("1", "x"), resultado("1", "zsh: command not found: x")])
        self.assertIn("- ×1 (QA r01): zsh: command not found: x ← `Bash: x`", self.montar())

    def test_pedido_pelo_caminho_do_arquivo(self):
        # 1ª mensagem que só aponta o arquivo: papel e o caminho do pedido, sem `execução:`
        texto = "papel: {papel}\nLeia o arquivo /x/PROJ-1/{run}/pedidos/{nome} e siga o Pedido escrito nele."
        claude(self.claude_dir / "a.jsonl", texto.format(papel="QA", run=RUN_ID, nome="qa-r02.md"),
               [uso("1", "x"), resultado("1", "zsh: command not found: x")])
        claude(self.claude_dir / "b.jsonl", texto.format(papel="Revisor", run="20250101T000000Z", nome="revisor-r01.md"),
               [uso("1", "y"), resultado("1", "zsh: command not found: y")])
        saida = self.montar()
        self.assertIn("- ×1 (QA r02): zsh: command not found: x ← `Bash: x`", saida)
        self.assertNotIn("command not found: y", saida)

    def test_pedido_pelo_caminho_vale_para_revisor_piloto_e_sonda(self):
        # revisor-NN, piloto-NN e sonda.md não seguem o <papel>-rNN dos demais (pedido.py)
        texto = "papel: {papel}\nLeia o arquivo /x/PROJ-1/" + RUN_ID + "/pedidos/{nome} e siga o Pedido escrito nele."
        for arquivo, papel, nome in (("r.jsonl", "Revisor", "revisor-03.md"), ("p.jsonl", "Piloto", "piloto-02.md"),
                                     ("s.jsonl", "Sonda", "sonda.md")):
            claude(self.claude_dir / arquivo, texto.format(papel=papel, nome=nome),
                   [uso("1", "z"), resultado("1", "zsh: command not found: z")])
        self.assertIn("- ×3 (Piloto r02, Revisor r03, Sonda): zsh: command not found: z ← `Bash: z`", self.montar())

    def test_pedido_do_programador_pela_copia_nos_insumos(self):
        # o Programador não recebe o run_dir: lê a cópia em <insumos>/pedido-<arquivo> (pedido.py)
        texto = f"papel: Programador\nLeia o arquivo /wt/.fire-insumos-{RUN_ID}/pedido-programador-r04.md e siga."
        claude(self.claude_dir / "g.jsonl", texto, [uso("1", "w"), resultado("1", "zsh: command not found: w")])
        self.assertIn("- ×1 (Programador r04): zsh: command not found: w ← `Bash: w`", self.montar())

    def test_erro_de_distingue_mensagem_de_codigo(self):
        self.assertEqual(retro.erro_de("Exit code 1\nfor e in errors:\n0"), ("0", False))
        self.assertEqual(retro.erro_de("Exit code 1\nlinha\nfatal: not a git repository"),
                         ("fatal: not a git repository", True))
        self.assertEqual(retro.erro_de("<tool_use_error>String to replace not found</tool_use_error>"),
                         ("String to replace not found", True))
        self.assertEqual(retro.erro_de("x\njson.decoder.JSONDecodeError: Expecting value")[1], True)
        self.assertEqual(retro.erro_de("static let textError = UIColor()")[1], False)

    def test_cli(self):
        ok = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir)], capture_output=True, text=True,
                            env=self.env)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertTrue(ok.stdout.startswith(f"# Retro PROJ-1 {RUN_ID}\n"))
        uso_errado = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, env=self.env)
        self.assertEqual(uso_errado.returncode, 2)
        ilegivel = subprocess.run([sys.executable, str(SCRIPT), str(self.run_dir / "nada")], capture_output=True,
                                  text=True, env=self.env)
        self.assertEqual(ilegivel.returncode, 2)
        self.assertIn("run.md ilegível", ilegivel.stderr)


class ProtocoloRetroTest(unittest.TestCase):
    """Pontos do `SKILL.md` que ligam a retro ao fim da execução."""
    SKILL = (SCRIPTS.parent / "SKILL.md").read_text(encoding="utf-8")

    def test_ativacao_e_gatilho_terminal(self):
        self.assertIn('"Fire retro <RUN_ID>"', self.SKILL)
        self.assertRegex(self.SKILL, r"grava `fase: concluida` ou `fase: encerrada`.{0,80}`modos/retro\.md`")
        self.assertTrue((SCRIPTS.parent / "modos" / "retro.md").exists())

    def test_obstaculos_opcional_nos_dois_modelos(self):
        modelos = [(SCRIPTS.parent / "pedidos" / f"{papel}.md").read_text(encoding="utf-8") for papel in ("programador", "qa")]
        for modelo in modelos:  # o modelo do relatório chega ao worker pelo pedido montado
            self.assertEqual(modelo.count("\n## Obstáculos\n- <comando ou passo> → <erro>; contorno:"), 1)
        self.assertIn("nunca invalida o relatório nem abre retry", self.SKILL)

    def test_pedido_avisa_que_o_shell_e_zsh(self):
        # o `pedido.py montar` acrescenta `pedidos/comum.md` ao pedido de todo papel
        self.assertIn("nunca `===` solto, que o zsh lê como `=cmd`",
                      (SCRIPTS.parent / "pedidos" / "comum.md").read_text(encoding="utf-8"))
        self.assertIn('MODELOS / "comum.md"', (SCRIPTS / "montagem.py").read_text(encoding="utf-8"))

    def test_gates_da_retro_sao_humanos(self):
        self.assertIn("| `retro` |", self.SKILL)
        self.assertIn("| `retro-aplicar` |", self.SKILL)
        self.assertIn("os gates da retro (`retro`, `retro-aplicar`) continuam com o humano", self.SKILL)

    RETRO = (SCRIPTS.parent / "modos" / "retro.md").read_text(encoding="utf-8")

    def test_retro_registra_cada_causa_no_acervo(self):
        for trecho in (
            "e as memórias do acervo (`kb`)",
            "7. Registrar no acervo",
            "<raiz>/bin/kb add --type gotcha --source fire-retro",
            "--key <RUN_ID>:P<n>",
            "`git -C <skill> rev-parse --show-toplevel`",
            "`projeto:` de `python3 <skill>/scripts/perfil.py execucao <run_dir>`",
            "`global` com alvo `skill`",
            "--recurrence-of <id>",
            "--new",
            "- <ISO> kb: P1 <id8>; P2 <id8>",
            "não interrompe a retro",
        ):
            self.assertIn(trecho, self.RETRO)

    def test_retro_registra_o_resultado_do_acervo_por_proposta(self):
        passo7 = self.RETRO.split("\n7. Registrar no acervo")[1]
        for trecho in (
            "- <ISO> kb: P1 <id8>; P2 falhou: <motivo>; P3 <id8>",
            "`P<n> <id8>`",
            "`P<n> falhou: <motivo>`",
            "siga para a próxima proposta",
            "o que já foi gravado fica",
            "`perfil.py execucao` com saída diferente de 0 é falha daquela proposta",
        ):
            self.assertIn(trecho, passo7)
        self.assertNotIn("kb: falhou:", passo7)  # a falha é por proposta, não da retro inteira

    def test_descartar_e_aplicar_remetem_ao_passo_do_acervo(self):
        descartar = next(l for l in self.RETRO.splitlines() if l.lstrip().startswith("- Descartar:"))
        self.assertIn("passo 7", descartar)
        passo6 = self.RETRO.split("\n6. Aplicar")[1].split("\n7. ")[0]
        self.assertIn("passo 7", passo6)

    def test_ignorar_nao_cita_o_kb(self):
        ignorar = next(l for l in self.RETRO.splitlines() if l.lstrip().startswith("- Ignorar:"))
        self.assertNotIn("kb", ignorar)


if __name__ == "__main__":
    unittest.main()
