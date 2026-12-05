import { readFileSync } from 'node:fs';
import { Script, SourceTextModule } from 'node:vm';

const metadata = JSON.parse(readFileSync('metadata.json', 'utf8'));
for (const path of Object.keys(metadata.sha256)) {
  if (!path.startsWith('static/') || !path.endsWith('.js')) continue;
  const source = readFileSync(path, 'utf8');
  try {
    new Script(source, { filename: path });
  } catch (scriptError) {
    try {
      new SourceTextModule(source, { identifier: path });
    } catch (moduleError) {
      console.error(`JavaScript syntax check failed: ${path}`);
      console.error(scriptError.stack);
      console.error(`Module parse: ${moduleError.message}`);
      process.exitCode = 1;
    }
  }
}
