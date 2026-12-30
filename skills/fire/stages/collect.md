# Stage 1. Collect

1. Select the host and read `adapters/<host>.md`. The machine identity is the `identity:` of `step.py open`; exit 2 with `reason: identity unavailable` pauses before creating files.
2. Collect the task (step 3), which creates `<run_dir>`, and write `run.md` with `protocol: fire/2`, `host`, `environment`, `phase: collect`, `round: 00`, `next action: check the ticket`, `plugin` = the `plugin:` line of `step.py open`, `repository` = the profile's `repository`, expanded to an absolute path, `remote: origin` and the other fields `-`. In a host qualification, write `mode: qualification` in `run.md`; add `host: <selected>` and the same mode to `environment.md` in stage 3, before creating resources. Before creating `<run_dir>`, select the project; right after, and before writing `run.md`, freeze the profile (see "Project selection").
3. Text, file, GitHub and GitLab: `python3 <skill>/scripts/collect.py <text|file|github|gitlab> [<ref>] --fire-out <FIRE_OUT> --cwd <repository>`, with the text of the request, literally, on standard input for `text`, through a heredoc (`<<'EOF'`). It generates the RUN_ID, creates `<run_dir>` and `ticket.md` and prints `ticket:`, `key:`, `slug:`, `type:` and `run_dir:`. Text that describes a defect gets `--type Bug`. Exit 2: show the `reason:` and stop; nothing was created. Jira: create `<run_dir>` and read the ticket through the authorized integration (`getJiraIssue`, respecting the project's access guidance) and the comments with `listJiraIssueComments`: `getJiraIssue` only gives the total. Call it directly, if it is in the tool list, or through `executeRead` with `name: "listJiraIssueComments"`, `cloudId` at the top level and `inputs: {issueIdOrKey}`; the `cloudId` comes from `getAccessibleAtlassianResources`, called once per turn when it is not yet in the context, and goes in every Atlassian call. Write `ticket.md` with both. A failure in any read counts as no access: use the file provided (`- source: file <path>`); without a file, `paused` with `next action: provide access to Jira or the ticket in a file`. Visual ticket (prototype or appearance criterion): collect the design through `modes/visual-ticket.md`.
4. With `key` other than `-` in the profile, the ticket key must match it in full; if it does not match, or the task has no key: pause with the reason. Check the repository by the `repository:` and `origin:` lines of `open`, without another command. Discover the model profiles through the adapter. Recruit the Planner (`fire-<RUN_ID>-planner`) and record `Planner=<name>` with the real name returned; the adapter may normalize the name pattern when the host restricts characters.

## Templates

`ticket.md`:

```markdown
- source: jira
- collected: <ISO>
- type: Bug
# PROJ-123 title
## Description
## Comments
## Attachments
- video.mov (unavailable)
```

The first line is `- source: jira`, `- source: github <url>`, `- source: gitlab <url>`, `- source: file <path>` or `- source: text`. The `- type:` line carries the type of the task, or `-` when the source does not carry it; `Bug` chooses `<bug_branch>/`. Mark as unavailable all content that did not come.
