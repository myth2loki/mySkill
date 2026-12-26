#!/usr/bin/env node

/**
 * Login automation script for Qunar internal system
 * Handles the third-party login flow
 */

const https = require('https');
const http = require('http');

const CDP_PROXY_HOST = 'localhost';
const CDP_PROXY_PORT = 3456;

/**
 * Make HTTP request to CDP Proxy
 */
function cdpRequest(endpoint, method = 'GET', data = null) {
  return new Promise((resolve, reject) => {
    const options = {
      hostname: CDP_PROXY_HOST,
      port: CDP_PROXY_PORT,
      path: endpoint,
      method: method,
      headers: {
        'Content-Type': 'application/json'
      }
    };

    const req = http.request(options, (res) => {
      let body = '';
      res.on('data', (chunk) => body += chunk);
      res.on('end', () => {
        try {
          resolve(JSON.parse(body));
        } catch (e) {
          resolve(body);
        }
      });
    });

    req.on('error', reject);
    req.setTimeout(10000, () => {
      req.destroy();
      reject(new Error('请求超时'));
    });

    if (data) {
      req.write(JSON.stringify(data));
    }
    req.end();
  });
}

/**
 * Open a new background tab
 */
async function openNewTab(url) {
  console.log(`正在打开: ${url}`);
  const result = await cdpRequest(`/new?url=${encodeURIComponent(url)}`);
  if (result.targetId) {
    console.log(`✅ 页面已打开，Target ID: ${result.targetId}`);
    return result.targetId;
  }
  throw new Error('打开新标签页失败');
}

/**
 * Get page info
 */
async function getPageInfo(targetId) {
  return await cdpRequest(`/info?target=${targetId}`);
}

/**
 * Evaluate JavaScript on page
 */
async function evalOnPage(targetId, script) {
  return await cdpRequest(`/eval?target=${targetId}`, 'POST', script);
}

/**
 * Click element on page
 */
async function clickElement(targetId, selector) {
  return await cdpRequest(`/click?target=${targetId}`, 'POST', selector);
}

/**
 * Wait for page to load
 */
async function waitForPageLoad(targetId, timeout = 10000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const info = await getPageInfo(targetId);
    if (info.ready === 'complete') {
      return true;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  return false;
}

/**
 * Detect login options on page
 */
async function detectLoginOptions(targetId) {
  const result = await evalOnPage(targetId, `
    const text = document.body.textContent;
    const hasThirdPartyLogin = text.includes('第三方登录');
    const hasCtripLogin = text.includes('携程登录');
    const hasQunarLogin = text.includes('去哪儿用户登录');
    const hasDirectLogin = text.includes('直接登录');

    // Find buttons
    const buttons = Array.from(document.querySelectorAll('button, a')).map(el => ({
      text: el.textContent.trim(),
      class: el.className,
      id: el.id
    }));

    return { hasThirdPartyLogin, hasCtripLogin, hasQunarLogin, hasDirectLogin, buttons };
  `);

  return result;
}

/**
 * Handle the login flow
 */
async function handleLogin(targetId) {
  console.log('\n🔐 检测登录选项...');
  const options = await detectLoginOptions(targetId);

  console.log('检测结果:', options);

  if (options.hasThirdPartyLogin) {
    console.log('\n发现第三方登录选项，点击...');
    await clickElement(targetId, 'button:contains("第三方登录"), a:contains("第三方登录")');
    await new Promise(resolve => setTimeout(resolve, 1000));
  }

  if (options.hasQunarLogin) {
    console.log('发现去哪儿用户登录选项，点击...');
    await clickElement(targetId, 'button:contains("去哪儿用户登录"), a:contains("去哪儿用户登录")');
    await waitForPageLoad(targetId);
    console.log('✅ 登录流程完成');
    return true;
  }

  console.log('⚠️ 未找到预期的登录选项');
  return false;
}

/**
 * Main login flow
 */
async function main() {
  const LOGIN_URL = 'http://newoa.corp.qunar.com/';

  try {
    console.log('🚀 开始自动化登录流程\n');

    // Step 1: Open login page
    const targetId = await openNewTab(LOGIN_URL);

    // Step 2: Wait for page load
    console.log('等待页面加载...');
    await waitForPageLoad(targetId);
    console.log('✅ 页面加载完成');

    // Step 3: Handle login
    const success = await handleLogin(targetId);

    if (success) {
      console.log('\n✅ 自动化登录完成');
      console.log(`Target ID: ${targetId}`);

      // Get final page info
      const info = await getPageInfo(targetId);
      console.log(`当前页面: ${info.title}`);
      console.log(`URL: ${info.url}`);
    } else {
      console.log('\n❌ 登录流程未能完成');
    }

  } catch (error) {
    console.error('❌ 登录失败:', error.message);
    process.exit(1);
  }
}

// Export for use in other scripts
module.exports = {
  cdpRequest,
  openNewTab,
  getPageInfo,
  evalOnPage,
  clickElement,
  waitForPageLoad,
  detectLoginOptions,
  handleLogin
};

// Run if executed directly
if (require.main === module) {
  main();
}
