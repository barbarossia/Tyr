import { PGlite } from '@electric-sql/pglite';
import { vector } from '@electric-sql/pglite/vector';
import { PGLiteSocketServer } from '@electric-sql/pglite-socket';

// Optional developer fallback; Compose and hosted deployments use PostgreSQL.
const db = await PGlite.create({ dataDir: process.env.TYR_DEV_DB_DIR ?? '.local/postgres', extensions: { vector } });
const server = new PGLiteSocketServer({ db, host: '127.0.0.1', port: 55432 });
await server.start();
process.stdout.write('Development PostgreSQL listening on 127.0.0.1:55432\n');
for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, async () => { await server.stop(); await db.close(); process.exit(0); });
}
