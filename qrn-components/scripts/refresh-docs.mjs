import fs from 'node:fs/promises';
import path from 'node:path';

const PROXY = process.env.QRN_DOC_PROXY || 'http://localhost:3456';

const sources = [
  {
    kind: 'qrn-components',
    index: 'https://ued.qunar.com/qrn/component/index.html',
    includePrefix: 'https://ued.qunar.com/qrn/component/',
    exclude: new Set(['https://ued.qunar.com/qrn/component/index.html']),
  },
  {
    kind: 'qd-components',
    index: 'https://ued.qunar.com/qrn/q-design-components/index.html',
    includePrefix: 'https://ued.qunar.com/qrn/q-design-components/',
    exclude: new Set([
      'https://ued.qunar.com/qrn/q-design-components/index.html',
      'https://ued.qunar.com/qrn/q-design-components/ComponentsList.html',
      'https://ued.qunar.com/qrn/q-design-components/CHANGELOG.html',
      'https://ued.qunar.com/qrn/q-design-components/QdCalendarCHANGELOG.html',
      'https://ued.qunar.com/qrn/q-design-components/QPortalCHANGELOG.html',
      'https://ued.qunar.com/qrn/q-design-components/qdWeb/QdWebDesc.html',
    ]),
  },
  {
    kind: 'apis',
    index: 'https://ued.qunar.com/qrn/api/index.html',
    includePrefix: 'https://ued.qunar.com/qrn/api/',
    exclude: new Set(['https://ued.qunar.com/qrn/api/index.html']),
  },
  {
    kind: 'external-components',
    index: 'https://ued.qunar.com/qrn/ui/INTRO.html',
    includePrefix: 'https://ued.qunar.com/qrn/ui/',
    exclude: new Set(['https://ued.qunar.com/qrn/ui/INTRO.html']),
  },
];

function readOutDir() {
  const index = process.argv.indexOf('--out');
  return path.resolve(index >= 0 ? process.argv[index + 1] : 'references/_raw');
}

function readLimit() {
  const index = process.argv.indexOf('--limit');
  if (index < 0) {
    return 0;
  }
  const limit = Number(process.argv[index + 1]);
  if (!Number.isInteger(limit) || limit < 1) {
    throw new Error('--limit must be a positive integer');
  }
  return limit;
}

async function proxy(endpoint, init) {
  const response = await fetch(`${PROXY}${endpoint}`, init);
  if (!response.ok) {
    throw new Error(`Proxy ${endpoint} failed: ${response.status}`);
  }
  return response.json();
}

async function evaluate(target, expression) {
  const result = await proxy(`/eval?target=${encodeURIComponent(target)}`, {
    method: 'POST',
    body: expression,
  });
  if (result.error) {
    throw new Error(JSON.stringify(result.error));
  }
  return result.value;
}

const extractPageExpression = `JSON.stringify((() => {
  const content = document.querySelector('#js-content');
  const clean = (value) => (value || '')
    .replace(/\\u00a0/g, ' ')
    .replace(/[ \\t]+$/gm, '')
    .trim();
  const blocks = [];
  const push = (block) => {
    const text = clean(block.text || '');
    if (block.type !== 'image' && !text && block.type !== 'table') return;
    blocks.push({ ...block, text });
  };
  const walk = (root) => {
    for (const node of root.children) {
      const tag = node.tagName.toLowerCase();
      if (
        node.matches('.m-paging, .toggle-code, script, style, noscript')
      ) {
        continue;
      }
      if (/^h[1-4]$/.test(tag)) {
        push({ type: 'heading', level: Number(tag.slice(1)), text: node.innerText });
        continue;
      }
      if (tag === 'p') {
        push({ type: 'paragraph', text: node.innerText });
        continue;
      }
      if (tag === 'pre') {
        const code = node.querySelector('code');
        const languageClass = [...(code?.classList || [])]
          .find((name) => name.startsWith('language-'));
        push({
          type: 'code',
          language: languageClass ? languageClass.slice('language-'.length) : 'text',
          text: code?.innerText || node.innerText,
        });
        continue;
      }
      if (tag === 'table') {
        blocks.push({
          type: 'table',
          rows: [...node.querySelectorAll('tr')].map((row) =>
            [...row.querySelectorAll('th,td')].map((cell) => clean(cell.innerText))
          ),
        });
        continue;
      }
      if (tag === 'ul' || tag === 'ol') {
        blocks.push({
          type: 'list',
          ordered: tag === 'ol',
          items: [...node.querySelectorAll(':scope > li')]
            .map((item) => clean(item.innerText))
            .filter(Boolean),
        });
        continue;
      }
      if (tag === 'img') {
        blocks.push({
          type: 'image',
          src: node.getAttribute('src') || '',
          alt: node.getAttribute('alt') || '',
        });
        continue;
      }
      walk(node);
    }
  };
  if (content) walk(content);
  return {
    title: clean(document.title),
    heading: clean(content?.querySelector('h1,h2')?.innerText || document.title),
    url: location.href,
    text: clean(content?.innerText || ''),
    headings: [...(content?.querySelectorAll('h1,h2,h3,h4') || [])]
      .map((node) => ({
        level: Number(node.tagName.slice(1)),
        text: clean(node.innerText),
        id: node.id || '',
      }))
      .filter((item) => item.text),
    paragraphs: [...(content?.querySelectorAll('p') || [])]
      .map((node) => clean(node.innerText))
      .filter(Boolean),
    codeBlocks: [...(content?.querySelectorAll('pre code') || [])]
      .map((node) => clean(node.innerText))
      .filter(Boolean),
    blocks,
  };
})())`;

async function main() {
  const outDir = readOutDir();
  const limit = readLimit();
  await fs.mkdir(outDir, { recursive: true });
  const summary = {};

  for (const source of sources) {
    const { targetId } = await proxy(`/new?url=${encodeURIComponent(source.index)}`);

    try {
      const rawLinks = await evaluate(
        targetId,
        `JSON.stringify([...document.querySelectorAll('a')].map((a) => a.href))`,
      );
      let urls = [...new Set(JSON.parse(rawLinks))]
        .filter((url) => url.startsWith(source.includePrefix))
        .filter((url) => !source.exclude.has(url))
        .filter((url) => !url.includes('#'))
        .sort((a, b) => a.localeCompare(b));
      if (limit) {
        urls = urls.slice(0, limit);
      }

      const pages = [];
      for (const url of urls) {
        await proxy(
          `/navigate?target=${encodeURIComponent(targetId)}&url=${encodeURIComponent(url)}`,
        );
        const page = JSON.parse(await evaluate(targetId, extractPageExpression));
        pages.push(page);
        process.stdout.write(`[${source.kind}] ${page.heading || page.title}\n`);
      }

      await fs.writeFile(
        path.join(outDir, `${source.kind}.json`),
        `${JSON.stringify(
          { source: source.index, capturedAt: new Date().toISOString(), pages },
          null,
          2,
        )}\n`,
      );
      summary[source.kind] = urls.length;
    } finally {
      await proxy(`/close?target=${encodeURIComponent(targetId)}`);
    }
  }

  console.log(JSON.stringify({ outDir, summary }, null, 2));
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
