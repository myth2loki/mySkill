---
name: zi-dong-hua-bao-xiao
description: This skill should be used when automating internal reimbursement login and navigation processes at Qunar. It handles opening the login page, selecting the appropriate login method, and navigating through the reimbursement workflow.
---

# 自动化报销

## Purpose

Automate the login and navigation process for Qunar's internal reimbursement system, reducing manual intervention in repetitive login tasks.

## When to Use This Skill

Use this skill when:
- Need to access the internal reimbursement system (newoa.corp.qunar.com)
- Requires automated login to the Qunar internal portal
- Need to handle the third-party login workflow
- Performing repetitive reimbursement-related navigation tasks

## Prerequisites

Before using this skill, ensure:
- Chrome remote debugging is enabled (http://localhost:9222)
- Browser automation proxy is running on port 3456
- Have access to the internal network
- Valid Qunar credentials are available in the browser's saved logins

## Core Workflow

### Step 1: Check Browser Automation Dependencies

Run the dependency check script to ensure all requirements are met:

```bash
node "${CLAUDE_SKILL_DIR}/scripts/check-deps.mjs"
```

If the check fails, follow the prompts to:
- Enable Chrome remote debugging at `chrome://inspect/#remote-debugging`
- Install required dependencies (ws module for Node.js 18+)

### Step 2: Open Login Page

Open the Qunar internal authentication page:

```bash
curl -s "http://localhost:3456/new?url=http://newoa.corp.qunar.com/"
```

Wait for the page to load completely before proceeding.

### Step 3: Detect Login Interface

Analyze the page to determine which login options are available:

```bash
curl -s -X POST "http://localhost:3456/eval?target=<TARGET_ID>" -d '
const pageContent = document.body.textContent;
const hasCtripLogin = pageContent.includes("携程登录") || pageContent.includes("第三方登录");
const hasQunarLogin = pageContent.includes("去哪儿用户登录");
return { hasCtripLogin, hasQunarLogin };
'
```

### Step 4: Handle Login Flow

If "携程登录" or "第三方登录" is detected:
1. Click the "第三方登录" button
2. Wait for the next screen to load
3. Click the "去哪儿用户登录" button
4. Wait for authentication to complete

Click the third-party login button:

```bash
curl -s -X POST "http://localhost:3456/click?target=<TARGET_ID>" -d 'button:contains("第三方登录")'
```

Then click Qunar login:

```bash
curl -s -X POST "http://localhost:3456/click?target=<TARGET_ID>" -d 'button:contains("去哪儿用户登录")'
```

If "去哪儿用户登录" is directly available:
- Click the "去哪儿用户登录" button directly

### Step 5: Verify Successful Login

Check if login was successful by:
1. Verifying page title changed
2. Checking for user profile information
3. Confirming redirection to the target system

```bash
curl -s "http://localhost:3456/info?target=<TARGET_ID>"
```

## Navigation After Login

Once authenticated, navigate to specific pages as needed:

```bash
# Navigate to reimbursement dashboard
curl -s "http://localhost:3456/navigate?target=<TARGET_ID>&url=http://newoa.corp.qunar.com/oa/uui/com/sms/dash/DashBoard.html"

# Navigate to specific reimbursement forms
curl -s "http://localhost:3456/navigate?target=<TARGET_ID>&url=<SPECIFIC_FORM_URL>"
```

## Common Scenarios

### Scenario 1: Access Reimbursement Dashboard

1. Complete login flow
2. Navigate to: `http://newoa.corp.qunar.com/oa/uui/com/sms/dash/DashBoard.html`
3. Wait for dashboard to load

### Scenario 2: Find and Open Draft Reimbursement

1. Navigate to reimbursement dashboard
2. Search for rows containing "起草" status
3. Click on the subject link to open the form
4. Wait for form details to load

### Scenario 3: Batch Processing Multiple Reimbursements

1. Complete login flow
2. Iterate through reimbursement list
3. Open each form in sequence
4. Process or extract information as needed

## Error Handling

### Login Timeout

If authentication times out:
- Refresh the page
- Check network connectivity
- Verify credentials are valid in browser
- Retry the login flow

### Element Not Found

If expected buttons or links are not found:
- Use `/eval` to inspect page structure
- Update selectors based on current page layout
- Take screenshot to diagnose issue

### Authentication Failure

If login fails:
- Check for CAPTCHA or additional security prompts
- Verify account status and permissions
- Manually log in once to establish session
- Save browser state for subsequent automated access

## Cleanup

After completing tasks, close the background tab:

```bash
curl -s "http://localhost:3456/close?target=<TARGET_ID>"
```

Do not close any tabs that were opened by the user. Only close tabs created during automation.

## Notes

- This skill uses the browser automation CDP proxy for authentic user-like behavior
- The proxy must be running before executing any commands
- All operations are performed in background tabs to minimize user interruption
- Browser cookies and saved passwords are leveraged for seamless authentication
- Session persistence is maintained as long as the browser remains open

## References

For detailed API documentation and troubleshooting, see:
- `references/cdp-api.md` - Complete CDP Proxy API reference
- `references/login-patterns.md` - Known login page patterns and selectors
