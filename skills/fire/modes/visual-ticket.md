# Visual ticket: collecting the design references

A visual ticket is one that cites a prototype (design link, embedded image or image attachment) or has an appearance criterion (color, shape, size, position, material). Everything in the skill applies; this file only says what else the Orchestrator does in stage 1, step 3, after writing `ticket.md`.

1. Download each image attachment from Jira to `<run_dir>/design/`: the ids come from `getJiraIssue` with `fields: ["attachment"]`; call `executeRead` with `name: "downloadJiraIssueAttachment"`, `cloudId` at the top level and `inputs: {attachmentId, outputPath}`, and run the returned `downloadCommand`.
2. Export each cited design node through the host's design connector (Figma MCP): the node image to `design/<node>.png` and, to `design/<node>.md`, the properties the ticket does not give (radius, color, height, margin) and, per frame element, the layout: horizontal and vertical sizing (`FIXED`, `FILL` or `HUG`), padding, spacing between items, auto layout direction and constraints, with color and typography variables and styles by name. The Planner takes from there the class of each row of the `Appearance` table (`requests/planner.md`); a frame without auto layout keeps the constraints and the remark `no auto layout`.
3. In `## Attachments` of `ticket.md`, give each reference the relative path or the exact reason for the failure:

   ```markdown
   ## Attachments
   - screen.png: design/screen.png
   - Figma node 8085-28222 (unavailable: design connector not connected)
   ```

An unavailable reference does not pause the run: the Planner records it as an `open gap` (`requests/planner.md`). With Figma unavailable, the class of the rows depends on the human: the Planner proposes it and the contract gate confirms it. The `design/` paths hold for the Planner and the Critic (next to `ticket.md`), for QA (in the `run_dir`), for the Developer (`inputs.py` copies the folder to `<inputs>/design/`) and for the Reviewer (`modes/review.md`).

## Contract gate and QA

- When checking the contract (stage 2, step 4), run `python3 <skill>/scripts/appearance.py contract <run_dir>/contract-rN.md --platform <profile platform>`: an exit other than 0 is a content failure, with the Planner retry citing each line of the script. It checks the `class` column in every row, the relation from the closed list in `relative`, the readable value and the `- variants:` line with each dimension reproducible by the platform or with a gap.
- At the `contract` gate, also show the script's `from the capture:` lines, the note `class proposed without Figma` and the `variant not reproducible` gaps. A change of class, relation or variant after the gate is a contract revision and returns to the gate.
- In stage 5, step 2, `rounds.py qa` prints the `appearance:` lines of the visual acceptance and writes them to `round-NN-qa-appearance.txt`, the record that measures the divergence from QA. Also record `- <ISO> appearance rNN: <validator line>` and, if there is one, the divergence line in `## Notes`. They are informative and change neither the result nor the verdict, until the requirement is decided.
