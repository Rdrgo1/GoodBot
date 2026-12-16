# Security

Report suspected vulnerabilities privately through GitHub's **Report a
vulnerability** button on the repository, if enabled, or ask the maintainer
for a private channel. Include a minimal reproduction and the GoodBot version.
Keep secrets and personal data out of public issues.

## What GoodBot protects against

GoodBot lets a language model edit files and run commands. Models make
mistakes and can be steered by text inside files they read. GoodBot limits
the damage:

- **Path containment.** File tools resolve every path (following symlinks)
  and refuse anything outside the project folder or inside `.git`.
- **Command sandbox.** With Bubblewrap, commands see a read-only system,
  empty `/home`, `/root`, `/tmp` and `/run`, the project folder read-write,
  no network, and a cleared environment (no tokens or API keys from your
  shell). Commands are killed with their whole process group at the timeout or
  when you press Stop.
- **Approval.** By default commands need your approval; in `ask` mode file
  writes do too. Without a working sandbox every command needs approval,
  whatever the setting.
- **No silent publishing.** GoodBot never pushes, changes remotes or rewrites
  Git history. Commits happen only from the Git menu.
- **Bounded input.** Tool arguments are validated; file sizes, output sizes,
  rounds and repeated or invalid calls are limited.

## Known limits

- Path checks are not race-free against another process running as your user
  that changes the project folder at the same moment.
- Inside the sandbox a command can still modify or delete anything in the
  project folder. Commit before large tasks; review with Git > Diff.
- With the sandbox off (or unavailable) an approved command runs with your full
  user permissions.
- Bubblewrap relies on unprivileged user namespaces and on the kernel's
  isolation. GoodBot checks at startup that a sandbox can be created and shows
  the result in the status bar.
- The Ollama server is trusted. Do not point `ollama_url` at a server you do
  not control.
