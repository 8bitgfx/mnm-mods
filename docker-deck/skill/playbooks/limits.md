# How far to trust this

Measured on Docker Desktop, engine 29, Windows 11. The numbers come from cases made on purpose, not from a sample of real life: they show that the rules work, not how often they will be right for you.

| What | Caught | False alarms |
| :--- | :--- | :--- |
| `why`, real containers | 19 of 19 causes named (memory, missing command, file, module and shell, CRLF, no right to run, port held by a container and by a program, failing check, check without its tool, localhost, wrong port, dependency, crash loop, a job that ends, empty mount, wrong option, crash) | 0 of 7 healthy or normally ended |
| Watch, real containers | 4 of 4 (crash loop, unhealthy, out of memory, near its limit) | 0 of 3 |
| Secrets in Dockerfiles, planted lines | 6 of 6 | 0 of 8 |
| Secrets, privileged and socket in compose files, planted lines | 6 of 6 | 0 of 8 |

**`why`**
- Certain means that Docker or a file said so. Likely and a guess come from words in the log; a program can write them for another reason.
- Not seen: firewalls, a VPN, DNS outside Docker, a service that answers but wrongly, a deadlock. A wrong processor type and a full disk were only tested with made-up facts, not with real containers.
- A log in another language than English gives fewer clues.

**`lab`**
- Tested for real: no network, no writing in the project, no socket, no rights, ends on time after the tool and its helper were killed.
- It is a container: a hole in the Linux kernel or in Docker is a way out. For code that is out to harm, use a virtual machine.
- `--net` also opens the user's local network and this computer's own services. `--setup` has the network on and sees the project (without the hidden files), so a hostile package could send your code away.
- Files that hold secrets are hidden by name (.env, *.pem, id_rsa, .npmrc and the like), at most 40, five folders deep. A key in `config.json` is visible.
- The room on the disk that a sandbox writes has no limit; `/tmp` has 512 MB, which count as memory.
- The clock inside belongs to the sandbox: code can end it. Then the helper on this computer ends the sandbox, or the next command of this tool. MinIO and `--direct` have only the helper.

**`service`**: for tests only: one node, no TLS, default settings. The images are pinned by digest, so they get old; `--image` takes a newer one.

**`slim`**
- Sizes are unpacked layers, not what is downloaded, which is about a third.
- `--layers` finds files by name and known keys in those files. A key inside another file is not found.
- A placeholder such as `postgres` or `changeme` is not called a secret. It is still a bad password in production.

**`compose`**: health checks that sit in an image are not seen. YAML that is written in an unusual way (long flow style, anchors) can hide a secret from the team's check, not from `compose`.

**The team's check** stops mistakes, not a cheat: evidence can be forged by whoever can read the tool. Without git it can't tell which Dockerfile changed.

**Podman** is used when there is no docker command, but nobody tested it. The needs of the mod name docker, so the panel wants that.
**Docker on Linux or a Mac**: written for it, tested only on Windows.
