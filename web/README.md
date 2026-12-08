# Tyr frontend

This Angular workspace contains the shell and the assistant/catalog custom-element remotes.
Use the repository-root scripts so all projects share the root pnpm lockfile:

```powershell
pnpm run typecheck
pnpm run build:web
pnpm start
```

`build:web` writes individual Angular outputs to `dist/angular/{shell,assistant,catalog}` and
assembles the runnable site under `dist/site`. The local server listens on
`http://127.0.0.1:4173` by default; set `PORT` to override it.
