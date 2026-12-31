`Read` refuses a file over 25 thousand tokens, such as a long contract: read it in parts, with `offset` and `limit`.

Do not send messages to other terminals through `hc`.

Do not add a co-author trailer to the commits, even when the environment's attribution reminder asks for it.

Long command (full gate, suite): wait through your own Bash tool in the background, or with a single `until`, never `sleep` before the `until` (the host blocks it), and never through a child terminal of `hc`. If you create a child terminal, do not remove it with `hc rm`.

The session only allows some commands, and reading through the shell only works in the repository, `run_dir` and worktree folders and in the ones this request names. The script of the project's `test` or `gate` command may live outside them: run it as given, do not read it, and do not report it as an obstacle. To run the product, do not start it directly (`node <script>`, `./bin/...`): write a test file that starts it as a subprocess and run it through the project's test command. To copy a file, read it and write the new one with the file tools, not `cp`. To search with a long pattern, use several simple `grep` commands or read the file. Do not look for tools or versions installed outside the repository: record what you could not check.
