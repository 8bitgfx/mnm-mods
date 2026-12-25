# A throwaway database

1. `service start postgres --seed schema.sql --time 1h --project .` prints the address. User and database are both `app`.
2. Give it to the test by the environment, for example `DATABASE_URL=<address> npm test`.
3. `service snapshot <name> clean` after the seed. Before each test that writes: `service restore <name> clean`.
4. `service stop <name>`.

| Kind | Seed | Snapshot |
| :--- | :--- | :--- |
| postgres, mysql, mariadb | SQL | yes |
| redis | one command on a line | yes |
| mongo | a mongosh script | yes, the database `app` |
| rabbitmq, minio | no | no |

- "Ready" means that it answered a real question on its network address, not that the container is up. MySQL and Mongo start twice the first time, which fools a plain check of the port.
- The data lives only in the container. It goes when the time is up, also when this computer or the agent stops. Snapshots stay in the mod's folder until you delete them; never make one of real user data.
- Another version: `--image postgres:16.16-alpine`. The kind stays the first word.
- A sandbox that needs it: `lab --use <name> --env DATABASE_URL=<inside address>`. The host name there is `service`, and there is no way to the internet.
- MinIO is Chainguard's build of it: MinIO no longer gives out images. The address needs S3 clients in "path style".
- Speed for tests of Postgres: after the start, `alter system set fsync=off; select pg_reload_conf();`. Never outside a throwaway one.
