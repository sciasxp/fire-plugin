# Fire platforms

A platform is the file `platforms/<id>.md` that tells Fire how to build and test on a stack and which resources each run reserves and returns at teardown. The project profile points to it in the `platform` field.

## Format

The `- field: value` fields (`platform`, `id`, `tools`, `probe`, `placeholder`, `profile_fields`) and the sections `## Preflight`, `## Resources` and `## Teardown`, plus the optional `## Hosts`, `## Visual validation`, `## New tests` and `## Real use`. The format rules are in `scripts/project.py`, which is the authority: this README does not repeat them.

Each part tells the Orchestrator:

- `tools` and `probe`: what the machine must have and the command that proves it, without shell metacharacters.
- `placeholder`: the `{NAME}` marker the profile uses in `test` and `gate` for the run's resource (`{SIMULATOR}` on ios-simulator), or `-` when the platform does not reserve one.
- `profile_fields`: the profile fields the platform requires filled in (today only `xcodeproj`), or `-`.
- `## Preflight`: what to check before creating the worktree.
- `## Resources`: what the run reserves in `environment.md` and how it creates it.
- `## Teardown`: how to return each resource, preserving what ownership does not prove to belong to the run.
- `## Visual validation`: how to prove a screen or appearance expectation (viable method, where the measurement holds and what to copy to `evidence/`).
- `## New tests`: what makes a new permanent test run in the canonical gate (plan file or list the gate reads) and how the contract declares it. QA checks the selection; the Reviewer, the run in the gate.
- `## Real use`: how QA proves an expectation through the entry point the user has (command line, HTTP), instead of only through internal calls.
- `## Hosts`: adjustments for a specific host.

## Platforms of the skill

| Platform | For |
| --- | --- |
| generic | any stack tested from the command line: Node, Python, Go, Rust, Swift Package |
| ios-simulator | iOS app with an Xcode project |
| jvm-gradle | Android and JVM with Gradle |

Fire users may have others in `~/.config/fire/platforms/<id>.md`; with the same id, the skill's holds.

A new platform also gets a model in `tests/harness/platforms.py`.
