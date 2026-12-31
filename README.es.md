# Fire

[English](README.md) | Español | [Português (Brasil)](README.pt-BR.md)

Fire es un plugin de Claude Code que lleva una tarea de un repositorio git hasta una entrega validada. Escribe un contrato con expectativas verificables, espera tu aprobación, implementa en un worktree aislado y usa agentes separados para probar y revisar el resultado. Nunca hace push ni abre un pull request: la entrega es una rama local, y publicarla queda en tus manos.

Una ejecución cuesta dinero de verdad: de US$ 8,74 a US$ 55,58 en las ejecuciones medidas. Consulta [Costo](#costo) antes de la primera.

## Instalación

En Claude Code:

```text
/plugin install fire --marketplace sciasxp/fire-plugin
```

### Requisitos

- Claude Code 2.1.275 o posterior para instalar en una línea. Fire se probó en la 2.1.357 y la 2.1.358.
- Acceso a los modelos Opus, Sonnet y Haiku. Quien verifica un trabajo usa una línea de modelo distinta de la de quien lo hizo.
- macOS o Linux. Windows solo mediante WSL, sin probar.
- `git` y Python 3.9 o posterior. Los scripts usan solo la biblioteca estándar.
- Un repositorio git con pruebas automatizadas. Sin ellas, el setup se niega a continuar.
- Opcionales: `gh` para issues de GitHub, Xcode para el simulador de iOS.

## Primera ejecución

1. En el repositorio, ejecuta `/fire:setup`. Detecta los comandos de prueba y de gate, pregunta lo que no encuentra y, con tu aprobación, los ejecuta en un worktree desechable de la rama base. Después escribe el perfil del proyecto y el archivo de permisos.
2. Abre una sesión nueva con el comando que muestra el setup:

   ```bash
   claude --permission-mode acceptEdits --settings ~/.config/fire/sessions/<name>.json
   ```

3. Pide la tarea: `/fire:fire <tarea>`. Puede ser un texto, la ruta de un archivo o una issue de GitHub. Si el ticket está en otra herramienta, pega su texto o pásalo en un archivo.
4. Aprueba, ajusta o rechaza el contrato. Después vienen la implementación, las pruebas y las rondas de corrección.
5. Con la entrega lista, publica la rama a tu manera y pide `Fire teardown <RUN_ID>`, que elimina el worktree.

| Petición | Qué hace |
| --- | --- |
| `Fire for <task>, base <branch>` | Parte de otra rama base |
| `Fire light for <task>` | Cambio pequeño: sin Planner ni Critic, y te pregunta después de 2 rondas |
| `Fire autodrive for <task>` | Un agente Pilot responde a la mayoría de los gates; el final es tuyo |
| `Fire light autodrive for <task>` | Ambos |
| `Fire review <RUN_ID>` | Revisión de código independiente de la entrega |
| `Fire adjust <RUN_ID>` | Corrige un problema que encontraste antes del teardown |
| `Resume the Fire run <RUN_ID>` | Continúa una ejecución en otra sesión |

En `Fire light` sigues aprobando el contrato, y un agente separado sigue probando el resultado. Un contrato con una decisión de diseño, una ruta sensible, un requisito visual, más de 3 expectativas o más de 5 archivos continúa como ejecución normal.

## Permisos

Fire funciona en `acceptEdits` y rechaza una sesión en `auto` o `bypassPermissions`. El setup muestra las reglas antes de escribir `~/.config/fire/sessions/<name>.json`, y solo valen para las sesiones abiertas con ese archivo:

- **Permitido:** los scripts del plugin, la lectura de la carpeta del plugin y del perfil, algunos subcomandos de `git` en el repositorio y en los worktrees de la ejecución, el comando de prueba del proyecto y las herramientas de su plataforma.
- **Carpetas añadidas:** `~/.fire-out` (archivos de las ejecuciones) y `~/.fire-worktrees` (worktrees).
- **Denegado:** `git push`.
- **Solo si aceptas:** la lectura de los logs de Xcode, que también contienen datos de tus otros proyectos.

Estas reglas evitan solicitudes de permiso y un push accidental. No son un sandbox: quien edita código y ejecuta pruebas puede ejecutar cualquier cosa en tu máquina.

Los comandos de `.fire/project.md` vienen del repositorio, que puede ser de otra persona. Fire los muestra y pide aprobación en el primer uso y cada vez que uno cambia. La aprobación cubre el texto del comando, no el contenido de los scripts que llama.

En auto drive no hay nadie para responder a una solicitud de permiso, así que el plugin rechaza el comando de shell que abriría una y le dice al agente cómo reescribirlo. El mismo comando, ejecutado por segunda vez, abre la solicitud como siempre. El plugin nunca permite un comando que tus permisos no permiten.

## Costo

Seis ejecuciones reales en macOS, en diciembre de 2026, a precios de API calculados a partir de los transcripts. El setup no está incluido.

| Stack | Modo | Rondas | Costo |
| --- | --- | --- | --- |
| Node y TypeScript | light, auto drive | 1 | US$ 8,74 |
| Node y TypeScript | normal | 1 | US$ 11,62 |
| Node y TypeScript | auto drive | 1 | US$ 14,94 |
| Node | auto drive | 2 | US$ 24,30 |
| Swift Package | normal | 5 | US$ 54,33 |
| App de Xcode | auto drive | 3 | US$ 55,58 |

Las tareas eran distintas, así que la tabla no compara los modos. Lo que más pesa es el número de rondas y de revisiones del contrato. La ejecución se detiene y pregunta después de 5 rondas (2 en light), pero no hay un tope de gasto.

## Límites

- Todavía no hubo una ejecución real en Linux: allí solo se ejecutó la suite de pruebas.
- GitHub es el único gestor de issues que lee.
- Las ejecuciones reales cubrieron Node, Swift Package y Xcode. En Go, Rust y Gradle solo se probó la detección, con repositorios sintéticos.
- Fire solo funciona en Claude Code. En un terminal de Herdr puede ejecutar cada agente en un terminal propio, pero ese adaptador sigue en calificación y una ejecución normal no lo usa.
- Una ejecución iniciada en una versión mayor del plugin puede no reanudarse en otra.

## Perfil del proyecto

Fire lee `.fire/project.md` en el repositorio, compartido con el equipo, o un perfil en `~/.config/fire/projects/`, solo tuyo. El setup lo escribe, y los campos están en [`profile.md`](skills/fire/references/profile.md) (en inglés).

## Panel en vivo

Un panel se abre cuando empieza una ejecución en la sesión, con la etapa, la ronda, las decisiones y los hallazgos. Una franja sobre el prompt lo resume, y un aviso aparece cuando la ejecución te espera. El panel solo lee los archivos de la ejecución, y Fire funciona sin él.

- `/fire-panel <RUN_ID>` lo vincula a una ejecución, por ejemplo la de otra sesión.
- `/fire-panel off` lo desvincula.

## Desarrollo

```bash
python3 tests/parallel.py
claude plugin test .
```

El segundo comando prueba el panel y la protección del auto drive. `tests/test_internal_terms.py` se omite, salvo que mantengas una lista privada de términos prohibidos (consulta la docstring del archivo).

## Licencia

[MIT](LICENSE)
