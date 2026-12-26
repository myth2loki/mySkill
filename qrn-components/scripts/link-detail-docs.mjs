import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const SKILL_DIR = path.resolve(SCRIPT_DIR, '..');
const REFERENCES_DIR = path.join(SKILL_DIR, 'references');

const CATALOGS = {
  'qrn-components': 'qrn-core-components.md',
  'qd-components': 'qd-components.md',
  apis: 'qrn-apis.md',
  'external-components': 'external-components.md',
};

async function main() {
  const manifest = JSON.parse(
    await fs.readFile(
      path.join(REFERENCES_DIR, 'details', 'manifest.json'),
      'utf8',
    ),
  );

  for (const [kind, catalogName] of Object.entries(CATALOGS)) {
    const catalogPath = path.join(REFERENCES_DIR, catalogName);
    let text = await fs.readFile(catalogPath, 'utf8');
    let replaced = 0;

    for (const [sourceUrl, detail] of Object.entries(manifest.pages[kind])) {
      const before = text;
      text = text.replaceAll(`](${sourceUrl})`, `](${detail.file})`);
      if (text !== before) {
        replaced += 1;
      }
    }

    await fs.writeFile(catalogPath, text);
    console.log(`${catalogName}: linked ${replaced} detail pages`);
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
