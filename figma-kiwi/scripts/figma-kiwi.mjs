#!/usr/bin/env node
/**
 * figma-kiwi.mjs — 从 Figma 网页端 WebSocket 抓取完整场景图（Kiwi 二进制协议）
 *
 * 为什么用它
 *   Figma REST API 的 Tier 1 端点（GET file / file nodes / image）对 View 与 Collab 席位
 *   限 20 次/月且高峰时可能更低；官方 MCP server 走同一配额；desktop server 又要求
 *   Dev / Full 席位。本脚本改走编辑器自己的 WebSocket 通道，不消耗任何 API 配额。
 *
 * 原理
 *   打开文件时，Figma 把完整场景图以 Kiwi 二进制经
 *     wss://www.figma.com/api/multiplayer/<fileKey>
 *   流式下发：首帧为 "fig-wire"(8B) + version(4B) + zstd(schema)，后续帧是
 *   zstd 压缩的 Kiwi 消息。用 Chrome DevTools Protocol 挂到用户自己的 Chrome 上
 *   监听这些帧，即可解码出与编辑器同源的完整数据。
 *
 * 用法
 *   node figma-kiwi.mjs <figma-url | fileKey> [选项]
 *
 * 选项
 *   --out <dir>     输出目录（默认 ./figma-dump）
 *   --node <id>     只导出该节点及其子树；id 可写 606-25254 或 606:25254
 *   --text-only     只输出真实文案 text.txt（不写 scenegraph.json）
 *   --tree          额外输出节点树 tree.txt（与 MCP get_metadata 同构，TEXT 额外带 fontWeight）
 *   自动输出 links.tsv / links.md（所有保留节点的局部 Figma 链接）
 *   自动输出 coverage.* 并校验子节点覆盖完整性
 *   --port <n>      Chrome 调试端口（默认自动发现）
 *   --wait <sec>    抓帧等待秒数（默认 35）
 *   --keep-tab      抓完保留标签页（调试用）
 *   --attach-current 附着当前已打开的对应 Figma 标签页并刷新抓帧
 *   --debug-protocol 输出收发消息类型与原始解码结果（协议排障用）
 *   --no-independent-fallback 禁用独立 multiplayer 连接兜底
 *   -h, --help
 *
 * 前置条件
 *   1. Chrome 打开 chrome://inspect/#remote-debugging，勾选
 *      "Allow remote debugging for this browser instance"
 *   2. Node.js 22+（需要内置 WebSocket 与 node:zlib 的 zstd）
 *   3. 同一个 Chrome 里已登录 Figma 且有该文件访问权
 */

import { readFileSync, writeFileSync, mkdirSync, existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { homedir } from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { decodeBinarySchema, compileSchema, ByteBuffer } = require('kiwi-schema');
const WsClient = require('ws');
const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
let zstdDecompressSync;

const USAGE = `用法: node figma-kiwi.mjs <figma-url | fileKey> [选项]

选项:
  --out <dir>     输出目录 (默认 ./figma-dump)
  --node <id>     只导出该节点及其子树 (606-25254 或 606:25254)
  --text-only     只输出真实文案 text.txt
  --tree          额外输出节点树 tree.txt
  --port <n>      Chrome 调试端口 (默认自动发现)
  --wait <sec>    抓帧等待秒数 (默认 35)
  --no-auto-allow 不自动点击 Chrome 远程调试授权弹窗
  --keep-tab      抓完保留标签页
  --attach-current 附着当前已打开的对应 Figma 标签页并刷新抓帧
  --debug-protocol 输出收发消息类型与原始解码结果（协议排障用）
  --no-independent-fallback 禁用独立 multiplayer 连接兜底
  -h, --help      显示本帮助`;

function die(msg) { console.error(`错误: ${msg}`); process.exit(1); }
function log(...a) { console.log(...a); }

// 先判定运行时，再动态加载 zstd。若静态 import node:zlib 的 zstd，
// Node 18 会在检查前直接因缺少导出而失败，用户看不到可操作的提示。
async function assertNodeRuntime() {
  const [major] = process.versions.node.split('.').map(Number);
  if (major < 22 || typeof WebSocket !== 'function') {
    die(`需要 Node.js 22+（当前 ${process.version}，${process.execPath}）。原因: 依赖内置 WebSocket 与 node:zlib 的 zstd。\n` +
        `  若用 nvm，可执行: nvm use 22 && node <本脚本> ...\n` +
        `  或直接指定本机 Node 22 的绝对路径: ~/.nvm/versions/node/v22.22.2/bin/node <本脚本> ...`);
  }
  const zlib = await import('node:zlib');
  zstdDecompressSync = zlib.zstdDecompressSync;
  if (typeof zstdDecompressSync !== 'function') {
    die(`Node ${process.version} 缺少 node:zlib.zstdDecompressSync，需要 Node.js 22.15+ 或更新的 22.x/24.x。`);
  }
}

// ---------- 参数 ----------
function parseArgs(argv) {
  const o = { out: './figma-dump', wait: 35, tree: false, textOnly: false, keepTab: false, autoAllow: true, attachCurrent: false, debugProtocol: false, independentFallback: true };
  const pos = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '-h' || a === '--help') { console.log(USAGE); process.exit(0); }
    else if (a === '--out') o.out = argv[++i];
    else if (a === '--node') o.node = argv[++i];
    else if (a === '--port') o.port = Number(argv[++i]);
    else if (a === '--wait') o.wait = Number(argv[++i]);
    else if (a === '--tree') o.tree = true;
    else if (a === '--text-only') o.textOnly = true;
    else if (a === '--no-auto-allow') o.autoAllow = false;
    else if (a === '--keep-tab') o.keepTab = true;
    else if (a === '--attach-current') o.attachCurrent = true;
    else if (a === '--debug-protocol') o.debugProtocol = true;
    else if (a === '--no-independent-fallback') o.independentFallback = false;
    else if (a.startsWith('--')) die(`未知参数 ${a}`);
    else pos.push(a);
  }
  if (!pos.length) die('缺少 Figma URL 或 fileKey，见 --help');
  o.target = pos[0];
  if (!Number.isFinite(o.wait) || o.wait < 3) die('--wait 必须 >= 3 秒');
  return o;
}

function parseTarget(target) {
  let fileKey = target.trim();
  let nodeId = null;
  const mUrl = fileKey.match(/figma\.com\/(?:design|file|board|proto|slides)\/([A-Za-z0-9]+)/);
  if (mUrl) {
    const q = fileKey.match(/[?&]node-id=([0-9]+[-:][0-9]+)/);
    if (q) nodeId = q[1].replace('-', ':');
    fileKey = mUrl[1];
  }
  if (!/^[A-Za-z0-9]+$/.test(fileKey)) die(`无法解析 fileKey: ${target}`);
  return { fileKey, nodeId };
}

function normNodeId(raw) {
  const s = String(raw).trim();
  if (/^\d+:\d+$/.test(s)) return s;
  const m = s.match(/^(\d+)-(\d+)$/);
  if (m) return `${m[1]}:${m[2]}`;
  die(`节点 id 应为 606-25254 或 606:25254，收到 ${raw}`);
}

// ---------- Chrome 调试端口发现 ----------
function candidatePortFiles() {
  const home = homedir();
  const p = [];
  if (process.platform === 'darwin') {
    p.push(path.join(home, 'Library/Application Support/Google/Chrome/DevToolsActivePort'));
    p.push(path.join(home, 'Library/Application Support/Google/Chrome Canary/DevToolsActivePort'));
    p.push(path.join(home, 'Library/Application Support/Chromium/DevToolsActivePort'));
    p.push(path.join(home, 'Library/Application Support/Google/Chrome Beta/DevToolsActivePort'));
  } else if (process.platform === 'win32') {
    const lad = process.env.LOCALAPPDATA || '';
    p.push(path.join(lad, 'Google/Chrome/User Data/DevToolsActivePort'));
    p.push(path.join(lad, 'Chromium/User Data/DevToolsActivePort'));
  } else {
    p.push(path.join(home, '.config/google-chrome/DevToolsActivePort'));
    p.push(path.join(home, '.config/chromium/DevToolsActivePort'));
    p.push(path.join(home, 'snap/chromium/current/.config/chromium/DevToolsActivePort'));
  }
  return p;
}

function portListening(port) {
  return new Promise((resolve) => {
    const s = net.createConnection(port, '127.0.0.1');
    const t = setTimeout(() => { s.destroy(); resolve(false); }, 1500);
    s.once('connect', () => { clearTimeout(t); s.destroy(); resolve(true); });
    s.once('error', () => { clearTimeout(t); resolve(false); });
  });
}

function startChromeRemoteDebuggingAutoAllow(enabled) {
  if (!enabled || process.platform !== 'darwin') return null;
  const script = path.join(SCRIPT_DIR, 'allow-chrome-remote-debugging.sh');
  if (!existsSync(script)) {
    console.error(`提示: 未找到 Chrome 授权点击脚本 ${script}`);
    return null;
  }
  const child = spawn(script, ['--wait-ms', '16000'], {
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let stdout = '';
  let stderr = '';
  child.stdout.setEncoding('utf8');
  child.stderr.setEncoding('utf8');
  child.stdout.on('data', (chunk) => { stdout += chunk; });
  child.stderr.on('data', (chunk) => { stderr += chunk; });
  const finished = new Promise((resolve) => {
    child.once('error', (error) => {
      resolve({ code: -1, stdout, stderr: `${stderr}${error.message}` });
    });
    child.once('close', (code, signal) => {
      resolve({ code: code ?? -1, signal, stdout, stderr });
    });
  });
  finished.then((result) => {
    if (result.stdout.includes('CHROME_REMOTE_DEBUG_CONSENT=clicked')) {
      log('检测到 Chrome 远程调试授权弹窗，已自动点击“允许”');
    } else if (result.stdout.includes('CHROME_REMOTE_DEBUG_CONSENT=clicked_unconfirmed')) {
      console.error('Chrome 远程调试授权弹窗已点击，但弹窗未在确认窗口内消失');
    } else if (result.code === 10) {
      console.error('提示: Chrome 授权弹窗未自动点击，ChatGPT/Codex 缺少辅助功能权限');
    }
  });
  return {
    finished,
    stop() {
      if (child.exitCode === null && !child.killed) child.kill('SIGTERM');
    },
  };
}

async function discoverBrowserWs(explicitPort) {
  if (explicitPort) {
    const f = candidatePortFiles().find(p => {
      try { return Number(readFileSync(p, 'utf8').split('\n')[0]) === explicitPort; } catch { return false; }
    });
    if (f) {
      const [p, wsPath] = readFileSync(f, 'utf8').trim().split('\n');
      return { port: Number(p), wsPath };
    }
    return { port: explicitPort, wsPath: null };
  }
  for (const f of candidatePortFiles()) {
    if (!existsSync(f)) continue;
    const lines = readFileSync(f, 'utf8').trim().split('\n');
    const port = Number(lines[0]);
    if (!(port > 0 && port < 65536)) continue;
    if (await portListening(port)) {
      log(`发现 Chrome 调试端口 ${port}${lines[1] ? ' (带 wsPath)' : ''}`);
      return { port, wsPath: lines[1] || null };
    }
  }
  for (const port of [9222, 9229, 9333]) {
    if (await portListening(port)) { log(`扫描到调试端口 ${port}`); return { port, wsPath: null }; }
  }
  return null;
}

// ---------- CDP ----------
function connectCdp(port, wsPath) {
  const url = wsPath ? `ws://127.0.0.1:${port}${wsPath}` : `ws://127.0.0.1:${port}/devtools/browser`;
  const ws = new WebSocket(url);
  let id = 0;
  const pending = new Map();
  const listeners = [];
  const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const mid = ++id;
    pending.set(mid, { resolve, reject });
    ws.send(JSON.stringify({ id: mid, method, params, ...(sessionId ? { sessionId } : {}) }));
    setTimeout(() => {
      if (pending.has(mid)) { pending.delete(mid); reject(new Error(`CDP 超时: ${method}`)); }
    }, 60000);
  });
  ws.addEventListener('message', (ev) => {
    let m;
    try { m = JSON.parse(typeof ev.data === 'string' ? ev.data : ev.data.toString()); } catch { return; }
    if (m.id && pending.has(m.id)) {
      const { resolve, reject } = pending.get(m.id);
      pending.delete(m.id);
      m.error ? reject(new Error(JSON.stringify(m.error))) : resolve(m.result);
      return;
    }
    if (m.method) for (const fn of listeners) fn(m);
  });
  const on = (fn) => listeners.push(fn);
  const ready = new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      try { ws.close(); } catch { /* ignore */ }
      reject(new Error(`连接 Chrome 调试端口 ${port} 超时。请确认远程调试弹窗已允许，且 ChatGPT/Codex 已获得辅助功能权限。`));
    }, 18000);
    ws.addEventListener('open', () => {
      clearTimeout(timer);
      resolve();
    });
    ws.addEventListener('error', () => {
      clearTimeout(timer);
      reject(new Error(`无法连接 Chrome 调试端口 ${port}。请确认已在 chrome://inspect/#remote-debugging 勾选授权。`));
    });
  });
  return { ws, send, on, ready };
}

async function connectCdpWithConsent(port, wsPath, autoAllow) {
  const consent = startChromeRemoteDebuggingAutoAllow(autoAllow);
  let consentResult = null;
  let consentSettled = false;
  let lastError = null;
  const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  if (consent) {
    consent.finished.then((result) => {
      consentResult = result;
      consentSettled = true;
    });
  }

  try {
    const maxAttempts = 4;
    for (let attempt = 1; attempt <= maxAttempts; attempt++) {
      const cdp = connectCdp(port, wsPath);
      try {
        await cdp.ready;
        return cdp;
      } catch (error) {
        lastError = error;
        try { cdp.ws.close(); } catch { /* ignore */ }
        if (attempt === 1) {
          log('Chrome 调试端口首次连接未通过，等待授权处理后重试');
        }
        if (consentSettled && consentResult?.code === 10) break;
        await delay(consentSettled ? 250 : 900);
      }
    }

    if (consent) {
      const result = consentResult || await consent.finished;
      if (result?.stdout?.includes('CHROME_REMOTE_DEBUG_CONSENT=clicked')) {
        const retry = connectCdp(port, wsPath);
        try {
          await retry.ready;
          return retry;
        } catch (error) {
          lastError = error;
          try { retry.ws.close(); } catch { /* ignore */ }
        }
      } else if (result?.stdout?.includes('CHROME_REMOTE_DEBUG_CONSENT=clicked_unconfirmed')) {
        throw new Error('Chrome 远程调试授权弹窗点击后仍未消失，已重试点击。请手动确认弹窗或重新打开远程调试授权。');
      } else if (result?.code === 10) {
        throw new Error('Chrome 远程调试授权失败：ChatGPT/Codex 缺少辅助功能权限。');
      }
    }

    throw lastError || new Error(`无法连接 Chrome 调试端口 ${port}。`);
  } finally {
    if (consent) consent.stop();
  }
}

const FIGMA_URL_RE = /^https?:\/\/www\.figma\.com\//;

function rotateTrackingSessionId(url) {
  const next = randomBytes(8).toString('base64url').slice(0, 16);
  return url.replace(/tracking_session_id=[^&]+/, `tracking_session_id=${next}`);
}

async function captureIndependentFrames(multiplayerUrl, requestHeaders, waitSec) {
  const wsUrl = rotateTrackingSessionId(multiplayerUrl);
  const waitMs = Math.max(15000, Math.min(waitSec * 1000, 60000));
  const normalizedHeaders = Object.fromEntries(
    Object.entries(requestHeaders || {}).map(([key, value]) => [key.toLowerCase(), value]),
  );
  const cookieHeader = normalizedHeaders.cookie || '';
  if (!cookieHeader) {
    throw new Error(`握手请求没有 Cookie，现有头: ${Object.keys(normalizedHeaders).join(', ')}`);
  }
  const headers = {
    Origin: 'https://www.figma.com',
    'User-Agent': normalizedHeaders['user-agent'] || 'Mozilla/5.0',
    Cookie: cookieHeader,
  };

  const frames = [];
  await new Promise((resolve, reject) => {
    const socket = new WsClient(wsUrl, { headers, perMessageDeflate: false });
    let settled = false;
    const timer = setTimeout(() => finish(), waitMs);
    const finish = (error) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      try { socket.close(1000); } catch { /* ignore */ }
      if (error) reject(error);
      else resolve();
    };
    socket.on('message', (data, isBinary) => {
      if (!isBinary) return;
      const buffer = Buffer.from(data);
      frames.push({ opcode: 2, buf: buffer });
    });
    socket.on('error', (error) => finish(error));
    socket.on('close', () => finish());
  });
  log(`独立 multiplayer 连接完成：收到 ${frames.length} 帧，Cookie ${cookieHeader.split(';').length} 条`);
  const sceneFrames = frames.filter((frame) => frame.buf.length > 100000).length;
  log(`独立 multiplayer: 大帧=${sceneFrames}`);
  return { frames, url: wsUrl };
}

async function captureFrames({ port, wsPath }, url, waitSec, keepTab, autoAllow, attachCurrent = false, focus = null, independentFallback = true) {
  const { ws, send, on, ready } = await connectCdpWithConsent(port, wsPath, autoAllow);
  await ready;
  const frames = [];
  const sentFrames = [];
  const wsUrls = [];
  let multiplayerUrl = null;
  let multiplayerRequestId = null;
  let multiplayerHeaders = null;

  on((m) => {
    const p = m.params || {};
    if (m.method === 'Network.webSocketCreated') {
      wsUrls.push(p.url);
      if (p.url.includes('/api/multiplayer/')) {
        multiplayerUrl = p.url;
        multiplayerRequestId = p.requestId;
      }
    } else if (m.method === 'Network.webSocketWillSendHandshakeRequest' && p.requestId === multiplayerRequestId) {
      multiplayerHeaders = p.request?.headers || null;
    } else if (m.method === 'Network.webSocketFrameReceived' && p.requestId) {
      frames.push({ opcode: p.response.opcode, buf: Buffer.from(p.response.payloadData || '', 'base64') });
    } else if (m.method === 'Network.webSocketFrameSent' && p.requestId) {
      sentFrames.push({ opcode: p.response.opcode, buf: Buffer.from(p.response.payloadData || '', 'base64') });
    }
  });

  let targetId;
  if (attachCurrent) {
    const wanted = new URL(url);
    const wantedNode = wanted.searchParams.get('node-id');
    const targets = await send('Target.getTargets');
    const candidates = targets.targetInfos.filter((item) =>
      item.type === 'page' && /figma\.com\/design\//.test(item.url) && item.url.includes(`/${new URL(url).pathname.split('/')[2]}/`));
    const exact = wantedNode
      ? candidates.find((item) => item.url.includes(`node-id=${wantedNode}`))
      : candidates[0];
    targetId = (exact || candidates[0])?.targetId;
    if (!targetId) die('--attach-current 没找到对应 Figma 标签页，请先在 Chrome 打开目标节点');
  } else {
    // 先建空标签页、attach、开监听，最后才导航 —— 这样不会漏掉加载期的帧，
    // 也不会像 setAutoAttach 那样把用户已有的全部标签页都挂上。
    const created = await send('Target.createTarget', { url: 'about:blank' });
    targetId = created.targetId;
  }
  const att = await send('Target.attachToTarget', { targetId, flatten: true });
  const sessionId = att.sessionId;
  await send('Network.enable', {}, sessionId);
  await send('Page.enable', {}, sessionId);
  await send('Runtime.enable', {}, sessionId).catch(() => {});
  // Figma 在后台标签页里可能只建立 JOIN_START，不返回场景图；导航前必须先激活。
  await send('Page.bringToFront', {}, sessionId).catch(() => {});
  if (attachCurrent) {
    log(`已附着标签页 ${targetId.slice(0, 10)}，监听就绪，开始刷新`);
    await send('Page.reload', {}, sessionId).catch(() => {});
  } else {
    log(`已新建标签页 ${targetId.slice(0, 10)}，监听就绪，开始导航`);
    await send('Page.navigate', { url }, sessionId).catch(() => {});
  }

  await new Promise((r) => setTimeout(r, waitSec * 1000));

  if (independentFallback && !multiplayerUrl) {
    for (let i = 0; i < 20 && !multiplayerUrl; i++) {
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
  }

  let initialHasScene = false;
  if (frames.length) {
    try {
      const decoder = buildDecoder(frames);
      const byId = collectNodes(decodeAll(frames, decoder));
      initialHasScene = focus ? byId.has(focus) : byId.size > 100;
    } catch { /* 独立连接会重新提供 schema */ }
  }

  if (independentFallback && !initialHasScene && multiplayerUrl) {
    log('普通连接只收到连接/增量状态，改用独立 multiplayer 连接请求完整同步');
    try {
      const independent = await captureIndependentFrames(multiplayerUrl, multiplayerHeaders, waitSec);
      if (independent.frames.length) {
        frames.splice(0, frames.length, ...independent.frames);
        sentFrames.length = 0;
        wsUrls.push(independent.url);
      }
    } catch (error) {
      log(`独立 multiplayer 兜底失败: ${error.message}`);
    }
  }

  if (!keepTab && !attachCurrent) { try { await send('Target.closeTarget', { targetId }); } catch { /* ignore */ } }
  try { ws.close(); } catch { /* ignore */ }
  return { frames, sentFrames, wsUrls };
}

// ---------- 解码 ----------
const isZstd = (b) => b.length >= 4 && b[0] === 0x28 && b[1] === 0xb5 && b[2] === 0x2f && b[3] === 0xfd;
const isFigWire = (b) => b.length >= 12 && b.subarray(0, 8).toString('latin1') === 'fig-wire';

function buildDecoder(frames) {
  const wires = frames.filter((f) => isFigWire(f.buf));
  if (!wires.length) throw new Error('没抓到 fig-wire 帧（Kiwi schema）。可能页面未加载完、未登录，或 Figma 改了协议。');

  let lastError = null;
  for (const wire of wires) {
    for (const offset of [12, 16, 8]) {
      try {
        const payload = wire.buf.subarray(offset);
        if (!isZstd(payload)) continue;
        const schemaBin = zstdDecompressSync(payload);
        const schema = decodeBinarySchema(new ByteBuffer(new Uint8Array(schemaBin)));
        if (!Array.isArray(schema.definitions) || !schema.definitions.length) {
          throw new Error('schema 没有定义');
        }
        log(`取到 Kiwi schema: ${schemaBin.length} bytes, ${schema.definitions.length} 个类型 (zstd offset=${offset})`);
        return compileSchema(schema);
      } catch (error) {
        lastError = error;
      }
    }
  }

  throw new Error(`抓到 ${wires.length} 个 fig-wire 帧，但没有可解码的 Kiwi schema: ${lastError ? lastError.message : '未找到 zstd 数据'}`);
}

function decodeAll(frames, decoder) {
  const messages = [];
  const tryDecode = (raw) => {
    try {
      const msg = decoder.decodeMessage(new Uint8Array(raw));
      if (msg) {
        messages.push(msg);
        return true;
      }
    } catch { /* 分块可能还没闭合 */ }
    return false;
  };

  for (let i = 0; i < frames.length; i++) {
    const frame = frames[i];
    if (isFigWire(frame.buf)) continue;

    if (!isZstd(frame.buf)) {
      tryDecode(frame.buf);
      continue;
    }

    let decoded = false;
    for (let end = i; end < frames.length && !decoded; end++) {
      const joined = Buffer.concat(frames.slice(i, end + 1).map((item) => item.buf));
      // Figma can send one zstd frame as a sequence of WebSocket messages.
      // The final empty block is omitted when the stream is sharded.
      for (const suffix of [Buffer.alloc(0), Buffer.from([1, 0, 0])]) {
        try {
          if (tryDecode(zstdDecompressSync(Buffer.concat([joined, suffix])))) {
            i = end;
            decoded = true;
            break;
          }
        } catch { /* 尝试下一个 continuation frame */ }
      }
    }
  }
  return messages;
}

const nodeIdOf = (guid) => `${guid && guid.sessionID ? guid.sessionID : 0}:${guid && guid.localID ? guid.localID : 0}`;

function collectNodes(messages) {
  const byId = new Map();
  for (const msg of messages) {
    for (const nc of msg.nodeChanges || []) {
      if (nc.phase === 'REMOVED') continue;
      const id = nodeIdOf(nc.guid);
      const old = byId.get(id);
      if (!old || (nc.parentIndex && !old.parentIndex)) byId.set(id, nc);
    }
  }
  return byId;
}

function descendants(byId, rootId) {
  const kids = new Map();
  for (const nc of byId.values()) {
    const pid = nc.parentIndex && nc.parentIndex.guid ? nodeIdOf(nc.parentIndex.guid) : null;
    if (!pid) continue;
    if (!kids.has(pid)) kids.set(pid, []);
    kids.get(pid).push(nc);
  }
  const out = [];
  const walk = (id) => {
    const n = byId.get(id);
    if (!n) return;
    out.push(n);
    for (const k of kids.get(id) || []) walk(nodeIdOf(k.guid));
  };
  walk(rootId);
  return out;
}

function collectText(byId) {
  const rows = [];
  for (const nc of byId.values()) {
    if (nc.type !== 'TEXT') continue;
    const chars = nc.textData && typeof nc.textData.characters === 'string' ? nc.textData.characters : '';
    if (!chars) continue;
    rows.push({ id: nodeIdOf(nc.guid), name: nc.name || '', characters: chars });
  }
  rows.sort((a, b) => a.id.localeCompare(b.id));
  return rows;
}

// ---------- 局部节点链接 ----------
function buildLinkRows(byId, fileKey) {
  const kids = new Map();
  const roots = [];
  for (const nc of byId.values()) {
    const pid = nc.parentIndex && nc.parentIndex.guid ? nodeIdOf(nc.parentIndex.guid) : null;
    const pos = (nc.parentIndex && nc.parentIndex.position) || '';
    if (pid && byId.has(pid)) {
      if (!kids.has(pid)) kids.set(pid, []);
      kids.get(pid).push({ nc, pos });
    } else {
      roots.push({ nc, pos });
    }
  }
  for (const arr of kids.values()) arr.sort((a, b) => (a.pos < b.pos ? -1 : a.pos > b.pos ? 1 : 0));
  roots.sort((a, b) => (a.pos < b.pos ? -1 : a.pos > b.pos ? 1 : 0));

  const rows = [];
  const visited = new Set();
  const emit = (nc, parentId, depth) => {
    const id = nodeIdOf(nc.guid);
    if (visited.has(id)) return;
    visited.add(id);
    rows.push({
      id,
      type: nc.type || 'UNKNOWN',
      visible: nc.visible === false ? 'hidden' : 'visible',
      depth,
      parentId: parentId || '',
      name: String(nc.name || '').replace(/\s+/g, ' ').trim(),
      url: `https://www.figma.com/design/${fileKey}?node-id=${id.replace(':', '-')}`,
    });
    for (const child of kids.get(id) || []) emit(child.nc, id, depth + 1);
  };
  for (const root of roots) emit(root.nc, '', 0);
  return rows;
}

function escapeMarkdownText(value) {
  return String(value).replace(/([\\[\]|*_`<>])/g, '\\$1');
}

function buildLinkMarkdown(rows, fileKey, sourceUrl) {
  const lines = [
    '# Figma 局部节点链接',
    '',
    `- fileKey: \`${fileKey}\``,
    `- 来源: ${sourceUrl}`,
    `- 节点数: ${rows.length}`,
    '- 节点 ID 使用 `sessionID:localID`，URL 使用 `node-id=sessionID-localID`。',
    '',
  ];
  for (const row of rows) {
    const indent = '  '.repeat(Math.min(row.depth, 20));
    const label = escapeMarkdownText(row.name || '(未命名)');
    const hidden = row.visible === 'hidden' ? ' hidden' : '';
    lines.push(`${indent}- [${label}](${row.url}) \`${row.type}\` \`${row.id}\`${hidden}`);
  }
  return lines.join('\n') + '\n';
}

// ---------- 子节点覆盖复核 ----------
const textCharacters = (nc) => nc.type === 'TEXT' && nc.textData && typeof nc.textData.characters === 'string'
  ? nc.textData.characters
  : '';
const fontWeightValues = (nc) => {
  const meta = nc.derivedTextData && Array.isArray(nc.derivedTextData.fontMetaData)
    ? nc.derivedTextData.fontMetaData
    : [];
  return [...new Set(meta
    .map((item) => item && item.fontWeight)
    .filter((value) => typeof value === 'number'))];
};
const hasImageFill = (nc) => Array.isArray(nc.fillPaints) && nc.fillPaints.some((p) => p && p.type === 'IMAGE');
const hasEffect = (nc) => Array.isArray(nc.effects) && nc.effects.some((e) => e && e.visible !== false);

function collectFonts(byId) {
  const rows = [];
  const cell = (value) => String(value ?? '').replace(/\t/g, ' ').replace(/\s*\n\s*/g, ' ');
  const lineHeight = (value) => {
    if (!value || typeof value.value !== 'number') return '';
    return value.units === 'PERCENT' ? `${value.value}%` : `${value.value}${value.units || ''}`;
  };
  for (const nc of byId.values()) {
    if (nc.type !== 'TEXT') continue;
    const characters = textCharacters(nc);
    if (!characters) continue;
    const meta = nc.derivedTextData && Array.isArray(nc.derivedTextData.fontMetaData)
      ? nc.derivedTextData.fontMetaData
      : [];
    const fonts = meta.length ? meta : [{ key: nc.fontName || {}, fontWeight: '' }];
    for (const font of fonts) {
      const key = font && font.key ? font.key : {};
      rows.push([
        nodeIdOf(nc.guid),
        cell(characters),
        cell(key.family || nc.fontName?.family),
        cell(key.style || nc.fontName?.style),
        cell(key.postscript || nc.fontName?.postscript),
        cell(font && font.fontWeight),
        cell(nc.fontSize),
        cell(lineHeight(nc.lineHeight)),
      ]);
    }
  }
  rows.sort((a, b) => a[0].localeCompare(b[0]));
  return rows;
}

function buildCoverage(byId, fileKey, focus, sourceUrl, linkRows) {
  const rowById = new Map(linkRows.map((row) => [row.id, row]));
  const children = new Map();
  for (const row of linkRows) {
    if (!row.parentId) continue;
    if (!children.has(row.parentId)) children.set(row.parentId, []);
    children.get(row.parentId).push(row.id);
  }

  const metrics = new Map();
  for (let i = linkRows.length - 1; i >= 0; i--) {
    const row = linkRows[i];
    const nc = byId.get(row.id);
    const own = {
      subtreeNodes: 1,
      directChildren: (children.get(row.id) || []).length,
      maxRelativeDepth: 0,
      textNodes: textCharacters(nc) ? 1 : 0,
      imageFillNodes: hasImageFill(nc) ? 1 : 0,
      vectorNodes: nc.type === 'VECTOR' ? 1 : 0,
      effectNodes: hasEffect(nc) ? 1 : 0,
    };
    for (const childId of children.get(row.id) || []) {
      const child = metrics.get(childId);
      if (!child) continue;
      own.subtreeNodes += child.subtreeNodes;
      own.maxRelativeDepth = Math.max(own.maxRelativeDepth, child.maxRelativeDepth + 1);
      own.textNodes += child.textNodes;
      own.imageFillNodes += child.imageFillNodes;
      own.vectorNodes += child.vectorNodes;
      own.effectNodes += child.effectNodes;
    }
    metrics.set(row.id, own);
  }

  const typeCounts = {};
  let hiddenNodes = 0;
  let emptyNameNodes = 0;
  let instanceNodes = 0;
  for (const nc of byId.values()) {
    typeCounts[nc.type || 'UNKNOWN'] = (typeCounts[nc.type || 'UNKNOWN'] || 0) + 1;
    if (nc.visible === false) hiddenNodes++;
    if (!String(nc.name || '').trim()) emptyNameNodes++;
    if (nc.type === 'INSTANCE') instanceNodes++;
  }

  const roots = linkRows.filter((row) => !row.parentId);
  const rootIds = roots.map((row) => row.id);
  const distinctRowIds = new Set(linkRows.map((row) => row.id));
  const unreachableNodes = byId.size - linkRows.length;
  const duplicateRows = linkRows.length - distinctRowIds.size;
  const unexpectedRoots = focus ? rootIds.filter((id) => id !== focus) : [];
  const maxDepth = linkRows.reduce((max, row) => Math.max(max, row.depth), 0);
  const hardFailures = [];

  if (!byId.size) hardFailures.push('没有可用节点');
  if (focus && !byId.has(focus)) hardFailures.push(`关注节点不存在: ${focus}`);
  if (unreachableNodes) hardFailures.push(`存在 ${unreachableNodes} 个无法从根节点遍历到的节点`);
  if (duplicateRows) hardFailures.push(`存在 ${duplicateRows} 个重复节点行`);
  if (focus && (rootIds.length !== 1 || rootIds[0] !== focus)) {
    hardFailures.push(`关注节点模式下根节点异常: ${rootIds.join(', ') || '(none)'}`);
  }

  const nodeRows = linkRows.map((row) => {
    const nc = byId.get(row.id);
    return {
      ...row,
      ...metrics.get(row.id),
      effectNodes: metrics.get(row.id).effectNodes,
      imageFillNodes: metrics.get(row.id).imageFillNodes,
      vectorNodes: metrics.get(row.id).vectorNodes,
      textNodes: metrics.get(row.id).textNodes,
      instance: nc.type === 'INSTANCE',
    };
  });
  const nodeRowById = new Map(nodeRows.map((row) => [row.id, row]));
  const topBranchIds = focus && byId.has(focus)
    ? (children.get(focus) || [])
    : rootIds;
  const topBranches = topBranchIds.map((id) => {
    const row = nodeRowById.get(id);
    return row ? {
      id: row.id,
      type: row.type,
      visible: row.visible,
      name: row.name,
      directChildren: row.directChildren,
      subtreeNodes: row.subtreeNodes,
      maxRelativeDepth: row.maxRelativeDepth,
      textNodes: row.textNodes,
      imageFillNodes: row.imageFillNodes,
      vectorNodes: row.vectorNodes,
      effectNodes: row.effectNodes,
      url: row.url,
    } : null;
  }).filter(Boolean);
  const topBranchSubtreeSum = topBranches.reduce((sum, row) => sum + row.subtreeNodes, 0);
  const accountedNodes = (focus ? 1 : 0) + topBranchSubtreeSum;
  if (accountedNodes !== byId.size) {
    hardFailures.push(`顶级分支合计 ${accountedNodes} 与节点总数 ${byId.size} 不一致`);
  }

  return {
    status: hardFailures.length ? 'FAIL' : 'PASS',
    fileKey,
    sourceUrl,
    focus,
    nodeCount: byId.size,
    linkCount: linkRows.length,
    uniqueLinkCount: distinctRowIds.size,
    rootIds,
    unexpectedRoots,
    unreachableNodes,
    duplicateRows,
    maxDepth,
    containerNodes: nodeRows.filter((row) => row.directChildren > 0).length,
    leafNodes: nodeRows.filter((row) => row.directChildren === 0).length,
    hiddenNodes,
    emptyNameNodes,
    instanceNodes,
    textNodes: nodeRows.filter((row) => textCharacters(byId.get(row.id))).length,
    imageFillNodes: nodeRows.filter((row) => hasImageFill(byId.get(row.id))).length,
    vectorNodes: nodeRows.filter((row) => byId.get(row.id).type === 'VECTOR').length,
    effectNodes: nodeRows.filter((row) => hasEffect(byId.get(row.id))).length,
    typeCounts,
    topBranches,
    topBranchSubtreeSum,
    accountedNodes,
    nodeRows,
    hardFailures,
  };
}

function buildCoverageTsv(report) {
  const header = [
    'id', 'parent_id', 'depth', 'type', 'visible', 'name',
    'direct_children', 'subtree_nodes', 'max_relative_depth',
    'text_nodes', 'image_fill_nodes', 'vector_nodes', 'effect_nodes', 'url',
  ];
  const rows = report.nodeRows.map((row) => [
    row.id, row.parentId, row.depth, row.type, row.visible, row.name,
    row.directChildren, row.subtreeNodes, row.maxRelativeDepth,
    row.textNodes, row.imageFillNodes, row.vectorNodes, row.effectNodes, row.url,
  ]);
  return [header, ...rows].map((row) => row.join('\t')).join('\n') + '\n';
}

function buildCoverageMarkdown(report) {
  const lines = [
    '# Figma 节点覆盖复核',
    '',
    `- 状态: **${report.status}**`,
    `- fileKey: \`${report.fileKey}\``,
    `- 来源: ${report.sourceUrl}`,
    `- 关注节点: \`${report.focus || '(整份文件)'}\``,
    `- 节点总数: ${report.nodeCount}`,
    `- 链接数: ${report.linkCount}`,
    `- 根节点: ${report.rootIds.map((id) => `\`${id}\``).join(', ') || '(none)'}`,
    `- 最大层级: ${report.maxDepth}`,
    `- 顶级分支子树合计: ${report.topBranchSubtreeSum}`,
    `- 根节点加分支持有数: ${report.accountedNodes} / ${report.nodeCount}`,
    `- 容器/叶子: ${report.containerNodes} / ${report.leafNodes}`,
    `- 文本/图片填充/矢量/效果: ${report.textNodes} / ${report.imageFillNodes} / ${report.vectorNodes} / ${report.effectNodes}`,
    `- 不可达节点: ${report.unreachableNodes}`,
    `- 重复节点行: ${report.duplicateRows}`,
    '',
  ];
  if (report.hardFailures.length) {
    lines.push('## 失败项', '', ...report.hardFailures.map((item) => `- ${item}`), '');
  }
  lines.push('## 类型分布', '', '| 类型 | 数量 |', '| --- | ---: |');
  for (const [type, count] of Object.entries(report.typeCounts).sort((a, b) => b[1] - a[1])) {
    lines.push(`| \`${type}\` | ${count} |`);
  }
  lines.push('', '## 顶级分支', '');
  if (!report.topBranches.length) {
    lines.push('无子分支。');
  } else {
    lines.push('| 分支 | 类型 | 直接子级 | 子树节点 | 文本 | 图片 | 矢量 | 效果 | 最大深度 |');
    lines.push('| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |');
    for (const row of report.topBranches) {
      lines.push(`| [${escapeMarkdownText(row.name || '(未命名)')}](${row.url}) | \`${row.type}\` | ${row.directChildren} | ${row.subtreeNodes} | ${row.textNodes} | ${row.imageFillNodes} | ${row.vectorNodes} | ${row.effectNodes} | ${row.maxRelativeDepth} |`);
    }
  }
  lines.push(
    '',
    '## 强制复核',
    '',
    '- `PASS` 只证明抓取结构闭合，不代替设计语义审计。',
    '- 对照 `coverage.tsv` 检查每个容器分支，不能只看顶级节点。',
    '- 在 `figma-audit.md` 为每个分支记录 `COVERED`、`EXCLUDED` 或 `GAP`；存在未复核分支时禁止进入开发。',
    '',
  );
  return lines.join('\n');
}

// ---------- 节点树 XML（与 MCP get_metadata 同构，TEXT 额外带 fontWeight） ----------
const TAG_ALIASES = { RECTANGLE: 'rounded-rectangle' };
const tagFor = (t) => TAG_ALIASES[String(t || '').toUpperCase()] || String(t || 'unknown').toLowerCase().replace(/_/g, '-');
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function buildTreeXml(byId) {
  const kids = new Map();
  const roots = [];
  for (const nc of byId.values()) {
    const pid = nc.parentIndex && nc.parentIndex.guid ? nodeIdOf(nc.parentIndex.guid) : null;
    const pos = (nc.parentIndex && nc.parentIndex.position) || '';
    if (pid && byId.has(pid)) {
      if (!kids.has(pid)) kids.set(pid, []);
      kids.get(pid).push({ nc, pos });
    } else {
      roots.push({ nc, pos });
    }
  }
  for (const arr of kids.values()) arr.sort((a, b) => (a.pos < b.pos ? -1 : a.pos > b.pos ? 1 : 0));
  roots.sort((a, b) => (a.pos < b.pos ? -1 : a.pos > b.pos ? 1 : 0));

  const lines = [];
  const emit = (nc, indent) => {
    const t = nc.transform || {};
    const s = nc.size || {};
    const x = typeof t.m02 === 'number' ? t.m02 : 0;
    const y = typeof t.m12 === 'number' ? t.m12 : 0;
    const w = typeof s.x === 'number' ? s.x : 0;
    const h = typeof s.y === 'number' ? s.y : 0;
    const tag = tagFor(nc.type);
    const attrs = [`id="${esc(nodeIdOf(nc.guid))}"`, `name="${esc(nc.name || '')}"`, `x="${x}"`, `y="${y}"`, `width="${w}"`, `height="${h}"`];
    if (nc.visible === false) attrs.push('hidden="true"');
    const fontWeights = fontWeightValues(nc);
    if (fontWeights.length) attrs.push(`fontWeight="${esc(fontWeights.join(','))}"`);
    const children = kids.get(nodeIdOf(nc.guid)) || [];
    if (!children.length) {
      lines.push(`${'  '.repeat(indent)}<${tag} ${attrs.join(' ')} />`);
      return;
    }
    lines.push(`${'  '.repeat(indent)}<${tag} ${attrs.join(' ')}>`);
    for (const c of children) emit(c.nc, indent + 1);
    lines.push(`${'  '.repeat(indent)}</${tag}>`);
  };
  for (const r of roots) emit(r.nc, 0);
  return lines.join('\n') + '\n';
}

// ---------- 序列化 ----------
function serialize(nodes) {
  return JSON.stringify(nodes, (k, v) => {
    if (v instanceof Uint8Array) return `<binary ${v.length} bytes>`;
    if (typeof v === 'bigint') return Number(v);
    return v;
  }, 1);
}

// ---------- main ----------
await assertNodeRuntime();

const opts = parseArgs(process.argv.slice(2));
const { fileKey, nodeId: urlNodeId } = parseTarget(opts.target);
const focus = opts.node ? normNodeId(opts.node) : urlNodeId;
const url = focus
  ? `https://www.figma.com/design/${fileKey}?node-id=${focus.replace(':', '-')}`
  : `https://www.figma.com/design/${fileKey}`;

log(`fileKey: ${fileKey}${focus ? ` | 关注节点: ${focus}` : ''}`);

const disc = await discoverBrowserWs(opts.port);
if (!disc) {
  die('找不到 Chrome 调试端口。请:\n' +
      '  1) 打开 chrome://inspect/#remote-debugging\n' +
      '  2) 勾选 "Allow remote debugging for this browser instance"\n' +
      '  3) 若仍不行，用 --remote-debugging-port=9222 重启 Chrome，或加 --port <n>');
}

log(`打开 ${url}`);
const { frames, sentFrames, wsUrls } = await captureFrames(
  disc,
  url,
  opts.wait,
  opts.keepTab,
  opts.autoAllow,
  opts.attachCurrent,
  focus,
  opts.independentFallback,
);
log(`抓到 ${frames.length} 帧，WebSocket: ${wsUrls.length} 条`);
log(`客户端发送 ${sentFrames.length} 帧`);
const mp = wsUrls.find((u) => u.includes('/api/multiplayer/'));
if (mp) log(`  multiplayer: ${mp.slice(0, 100)}`);

if (!frames.length) {
  die('没抓到任何帧。常见原因: 该 Chrome 未登录 Figma、无此文件权限、页面未加载完（可加大 --wait）。');
}

if (opts.debugProtocol) {
  mkdirSync(opts.out, { recursive: true });
  const frameSummary = (frame) => ({
    opcode: frame.opcode,
    length: frame.buf.length,
    prefixHex: frame.buf.subarray(0, 64).toString('hex'),
    prefixLatin1: frame.buf.subarray(0, 24).toString('latin1'),
  });
  writeFileSync(path.join(opts.out, 'protocol-sent-frames.json'), serialize(sentFrames.map(frameSummary)));
  writeFileSync(path.join(opts.out, 'protocol-received-frames.json'), serialize(frames.map(frameSummary)));
  writeFileSync(path.join(opts.out, 'protocol-websockets.json'), JSON.stringify(wsUrls, null, 2) + '\n');
}

const decoder = buildDecoder(frames);
const messages = decodeAll(frames, decoder);
log(`解码消息 ${messages.length} 条: ${JSON.stringify(messages.reduce((a, m) => { a[m.type] = (a[m.type] || 0) + 1; return a; }, {}))}`);
const sentMessages = decodeAll(sentFrames, decoder);
if (sentMessages.length) {
  log(`解码客户端消息 ${sentMessages.length} 条: ${JSON.stringify(sentMessages.reduce((a, m) => { a[m.type] = (a[m.type] || 0) + 1; return a; }, {}))}`);
}
if (opts.debugProtocol) {
  writeFileSync(path.join(opts.out, 'protocol-received.json'), serialize(messages));
  writeFileSync(path.join(opts.out, 'protocol-sent.json'), serialize(sentMessages));
  log(`协议调试输出 -> ${opts.out}/protocol-{received,sent,websockets,frames}.json`);
}

const byIdAll = collectNodes(messages);
let byId = byIdAll;
if (focus && byIdAll.has(focus)) {
  const sub = descendants(byIdAll, focus);
  byId = new Map(sub.map((n) => [nodeIdOf(n.guid), n]));
  log(`按 --node ${focus} 过滤: ${byId.size} / ${byIdAll.size} 个节点`);
} else if (focus) {
  die(`没找到关注节点 ${focus}。为避免输出错误子树，已终止。请检查节点链接或加大 --wait 后重试。`);
}

log(`节点总数: ${byId.size}`);
const types = {};
for (const nc of byId.values()) types[nc.type] = (types[nc.type] || 0) + 1;
log('类型分布: ' + Object.entries(types).sort((a, b) => b[1] - a[1]).slice(0, 8).map((x) => `${x[0]}=${x[1]}`).join(', '));

mkdirSync(opts.out, { recursive: true });

const textRows = collectText(byId);
if (textRows.length) {
  const tf = path.join(opts.out, 'text.txt');
  writeFileSync(tf, textRows.map((r) => `${r.id}\t${r.characters.replace(/\s*\n\s*/g, ' ')}`).join('\n') + '\n');
  log(`真实文案 ${textRows.length} 条 -> ${tf}`);
}

if (!opts.textOnly) {
  const jf = path.join(opts.out, 'scenegraph.json');
  const json = serialize([...byId.values()]);
  writeFileSync(jf, json);
  log(`场景图 -> ${jf} (${(json.length / 1024 / 1024).toFixed(1)} MB)`);

  if (textRows.length) {
    const fontRows = collectFonts(byId);
    const ff = path.join(opts.out, 'fonts.tsv');
    const fontLines = [
      'id\tcharacters\tfamily\tstyle\tpostscript\tfontWeight\tfontSize\tlineHeight',
      ...fontRows.map((row) => row.join('\t')),
    ];
    writeFileSync(ff, fontLines.join('\n') + '\n');
    log(`字体事实 ${fontRows.length} 条 -> ${ff}`);
  }
}

const linkRows = buildLinkRows(byId, fileKey);
const linksTsv = path.join(opts.out, 'links.tsv');
const linksMd = path.join(opts.out, 'links.md');
const tsvLines = [
  'id\ttype\tvisible\tdepth\tparent_id\tname\turl',
  ...linkRows.map((r) => [r.id, r.type, r.visible, r.depth, r.parentId, r.name, r.url].join('\t')),
];
writeFileSync(linksTsv, tsvLines.join('\n') + '\n');
writeFileSync(linksMd, buildLinkMarkdown(linkRows, fileKey, url));
log(`局部节点链接 ${linkRows.length} 条 -> ${linksMd}, ${linksTsv}`);

const coverage = buildCoverage(byId, fileKey, focus, url, linkRows);
const coverageJson = path.join(opts.out, 'coverage.json');
const coverageTsv = path.join(opts.out, 'coverage.tsv');
const coverageMd = path.join(opts.out, 'coverage.md');
writeFileSync(coverageJson, serialize({
  status: coverage.status,
  fileKey: coverage.fileKey,
  sourceUrl: coverage.sourceUrl,
  focus: coverage.focus,
  nodeCount: coverage.nodeCount,
  linkCount: coverage.linkCount,
  uniqueLinkCount: coverage.uniqueLinkCount,
  rootIds: coverage.rootIds,
  unexpectedRoots: coverage.unexpectedRoots,
  unreachableNodes: coverage.unreachableNodes,
  duplicateRows: coverage.duplicateRows,
  maxDepth: coverage.maxDepth,
  containerNodes: coverage.containerNodes,
  leafNodes: coverage.leafNodes,
  hiddenNodes: coverage.hiddenNodes,
  emptyNameNodes: coverage.emptyNameNodes,
  instanceNodes: coverage.instanceNodes,
  textNodes: coverage.textNodes,
  imageFillNodes: coverage.imageFillNodes,
  vectorNodes: coverage.vectorNodes,
  effectNodes: coverage.effectNodes,
  typeCounts: coverage.typeCounts,
  topBranches: coverage.topBranches,
  topBranchSubtreeSum: coverage.topBranchSubtreeSum,
  accountedNodes: coverage.accountedNodes,
  hardFailures: coverage.hardFailures,
}));
writeFileSync(coverageTsv, buildCoverageTsv(coverage));
writeFileSync(coverageMd, buildCoverageMarkdown(coverage));
log(`覆盖复核 ${coverage.status}: ${coverage.nodeCount} 节点, 最大层级 ${coverage.maxDepth} -> ${coverageMd}, ${coverageTsv}, ${coverageJson}`);

if (opts.tree) {
  const xf = path.join(opts.out, 'tree.txt');
  writeFileSync(xf, buildTreeXml(byId));
  log(`节点树 -> ${xf}`);
}

if (coverage.status !== 'PASS') {
  die(`节点覆盖复核失败:\n${coverage.hardFailures.map((item) => `  - ${item}`).join('\n')}`);
}

log('完成。');
process.exit(0);
