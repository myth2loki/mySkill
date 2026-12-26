#!/usr/bin/env node

/**
 * Check dependencies for browser automation
 * Validates Node.js version, Chrome debugging port, and proxy connectivity
 */

const { execSync } = require('child_process');
const net = require('net');
const fs = require('fs');
const path = require('path');

const CDP_PROXY_PORT = 3456;
const CHROME_DEBUG_PORT = 9222;

function checkNodeVersion() {
  const version = process.version;
  const match = version.match(/^v(\d+)\./);
  if (match) {
    const major = parseInt(match[1], 10);
    if (major >= 22) {
      return { ok: true, message: `Node.js ${version} (满足要求)` };
    } else {
      return {
        ok: true,
        warn: true,
        message: `Node.js ${version} (建议升级到 22+)`
      };
    }
  }
  return { ok: false, message: '无法检测 Node.js 版本' };
}

function checkChromePort() {
  return new Promise((resolve) => {
    const client = new net.Socket();
    client.setTimeout(2000);

    client.on('connect', () => {
      client.destroy();
      resolve({ ok: true, message: 'Chrome remote debugging 已启用 (port 9222)' });
    });

    client.on('timeout', () => {
      client.destroy();
      resolve({
        ok: false,
        message: 'Chrome remote debugging 未启用。请在 Chrome 地址栏打开 chrome://inspect/#remote-debugging 并勾选 "Allow remote debugging for this browser instance"'
      });
    });

    client.on('error', () => {
      resolve({
        ok: false,
        message: 'Chrome remote debugging 未启用。请在 Chrome 地址栏打开 chrome://inspect/#remote-debugging 并勾选 "Allow remote debugging for this browser instance"'
      });
    });

    client.connect(CHROME_DEBUG_PORT, '127.0.0.1');
  });
}

function checkProxy() {
  return new Promise((resolve) => {
    const client = new net.Socket();
    client.setTimeout(3000);

    client.on('connect', () => {
      client.destroy();
      resolve({ ok: true, message: 'CDP Proxy 已启动' });
    });

    client.on('timeout', () => {
      client.destroy();
      resolve({ ok: false, message: 'CDP Proxy 未运行，尝试启动...' });
    });

    client.on('error', () => {
      resolve({ ok: false, message: 'CDP Proxy 未运行，尝试启动...' });
    });

    client.connect(CDP_PROXY_PORT, '127.0.0.1');
  });
}

function startProxy() {
  try {
    const skillDir = process.env.CLAUDE_SKILL_DIR || path.join(process.env.HOME, '.workbuddy/skills/Web Access（浏览器自动化）');
    const proxyScript = path.join(skillDir, 'scripts/proxy.js');

    if (fs.existsSync(proxyScript)) {
      console.log('正在启动 CDP Proxy...');
      execSync(`node "${proxyScript}" &`, { stdio: 'inherit', detached: true });
      return true;
    }
    return false;
  } catch (err) {
    console.error('启动 Proxy 失败:', err.message);
    return false;
  }
}

async function main() {
  console.log('🔍 检查浏览器自动化依赖...\n');

  // Check Node.js
  const nodeCheck = checkNodeVersion();
  console.log(`Node.js: ${nodeCheck.message}`);

  // Check Chrome debugging
  const chromeCheck = await checkChromePort();
  console.log(`Chrome: ${chromeCheck.message}`);

  // Check proxy
  let proxyCheck = await checkProxy();
  console.log(`Proxy: ${proxyCheck.message}`);

  // Try to start proxy if not running
  if (!proxyCheck.ok) {
    const started = startProxy();
    if (started) {
      // Wait for proxy to start
      await new Promise(resolve => setTimeout(resolve, 2000));
      proxyCheck = await checkProxy();
      console.log(`Proxy: ${proxyCheck.message}`);
    }
  }

  console.log('\n---');
  if (nodeCheck.ok && chromeCheck.ok && proxyCheck.ok) {
    console.log('✅ 所有依赖检查通过');
    process.exit(0);
  } else {
    if (!chromeCheck.ok) {
      console.log('\n⚠️ 请按以下步骤启用 Chrome 远程调试：');
      console.log('1. 在 Chrome 地址栏输入: chrome://inspect/#remote-debugging');
      console.log('2. 勾选 "Allow remote debugging for this browser instance"');
      console.log('3. 如果提示重启 Chrome，请重启浏览器');
    }
    process.exit(1);
  }
}

main().catch(console.error);
