# A container is broken

1. `why <container>`. Certain: apply the fix. Likely or a guess: go on here.
2. Where does it stop?

| What you see | Look at |
| :--- | :--- |
| Created, never started | Docker's own message in the evidence: port, mount, command |
| Exited at once, 127 or 255 with "no such file" though the file is there | CRLF, a missing shell, or a program built for another Linux (glibc on Alpine) |
| 137 with OOMKilled | Its memory limit. Measure the real peak: `lab --memory 4g` with the same command |
| 137 without it | `docker stop` waited 10 seconds: the program ignores SIGTERM, often a shell-form CMD |
| 0 again and again | The main program went to the background |
| Runs, no answer | The address it listens on inside (0.0.0.0?), then the port, then the firewall |
| Unhealthy, but it answers you | The health check: does its tool exist in the image, does it ask the right port? |
| "Connection refused" to another service | localhost inside a container is that container; use the service's name. Then: was the other one ready? |

3. Try it apart from the real one: `lab --image <same image> --project . -- sh -c '<the command>'`. If it works there, the difference is the environment, the mounts or the network.
4. Fix, start (the user's container: ask first), do again what failed, and run `why` once more.

`why` looks inside a running container by reading `/proc/net/tcp` with `docker exec`. `--no-exec` leaves that out; then a wrong address inside can't be found.
