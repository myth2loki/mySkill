import json
import os
import time
from pathlib import Path


url = os.environ["FIGMA_URL"]
expected_scales = [3]
work_dir = Path(os.environ["FIGMA_EXPORT_WORKDIR"])
result_path = Path(os.environ["FIGMA_EXPORT_RESULT"])

add_export_selector = 'button[aria-label="Add export settings"]'
scale_selector = (
    'input[aria-label="Export constraints for content scale or width/height dimensions"]'
)


def element_rect(expression):
    return js(
        f"""(() => {{
          const el = {expression};
          if (!el) return null;
          const rect = el.getBoundingClientRect();
          if (!rect.width || !rect.height) return null;
          return {{x: rect.x, y: rect.y, w: rect.width, h: rect.height}};
        }})()"""
    )


def click_rect(rect):
    click_at_xy(rect["x"] + rect["w"] / 2, rect["y"] + rect["h"] / 2)


def wait_for_export_panel(timeout=35):
    deadline = time.time() + timeout
    while time.time() < deadline:
        add_rect = element_rect(f"document.querySelector({json.dumps(add_export_selector)})")
        scale_rect = element_rect(f"document.querySelector({json.dumps(scale_selector)})")
        if add_rect or scale_rect:
            return
        wait(0.5)
    raise RuntimeError("Figma Export panel did not appear within timeout.")


def reset_export_rows():
    deadline = time.time() + 10
    while time.time() < deadline:
        remove_rects = js(
            """(() => Array.from(document.querySelectorAll('[aria-label="Remove"]'))
              .map((el) => {
                const rect = el.getBoundingClientRect();
                return rect.width && rect.height && rect.x > innerWidth - 600
                  ? {x: rect.x, y: rect.y, w: rect.width, h: rect.height}
                  : null;
              })
              .filter(Boolean))()"""
        )
        if not remove_rects:
            break
        for rect in remove_rects:
            click_rect(rect)
            wait(0.25)

    add_rect = element_rect(f"document.querySelector({json.dumps(add_export_selector)})")
    if not add_rect:
        raise RuntimeError("Figma export settings could not be reset.")
    click_rect(add_rect)

    deadline = time.time() + 10
    while time.time() < deadline:
        scale_rect = element_rect(f"document.querySelector({json.dumps(scale_selector)})")
        if scale_rect:
            current_format = js(
                """(() => {
                  const scale = document.querySelector(
                    'input[aria-label="Export constraints for content scale or width/height dimensions"]'
                  );
                  if (!scale) return null;
                  const y = scale.getBoundingClientRect().y;
                  const button = Array.from(document.querySelectorAll('button'))
                    .find((el) => {
                      const text = (el.innerText || '').trim();
                      const rect = el.getBoundingClientRect();
                      return ['PNG', 'JPG', 'SVG', 'PDF'].includes(text)
                        && Math.abs(rect.y - y) < 16
                        && rect.x > innerWidth - 600;
                    });
                  return button ? button.innerText.trim() : null;
                })()"""
            )
            if current_format != "PNG":
                raise RuntimeError(
                    f"Expected a PNG export row, found {current_format!r}."
                )
            return
        wait(0.25)
    raise RuntimeError("PNG export scale input did not appear.")


def set_scale(scale):
    scale_rect = element_rect(f"document.querySelector({json.dumps(scale_selector)})")
    if not scale_rect:
        raise RuntimeError("Export scale input is missing.")
    click_rect(scale_rect)
    current = js(
        f"document.querySelector({json.dumps(scale_selector)})?.value || ''"
    )
    for _ in range(max(len(current), 2)):
        press_key("Backspace")
    press_key(str(scale))
    press_key("Enter")
    wait(0.5)
    actual = js(
        f"document.querySelector({json.dumps(scale_selector)})?.value || ''"
    )
    if actual != f"{scale}x":
        raise RuntimeError(f"Could not set export scale to {scale}x; got {actual!r}.")


def export_button_rect():
    return js(
        """(() => Array.from(document.querySelectorAll('button'))
          .map((el) => {
            const text = (el.innerText || '').trim();
            const rect = el.getBoundingClientRect();
            if (!/^Export\\b/.test(text) || rect.width < 150) return null;
            return {
              x: rect.x,
              y: rect.y,
              w: rect.width,
              h: rect.height,
              disabled: el.disabled,
            };
          })
          .filter(Boolean)
          .sort((a, b) => a.y - b.y)
          .at(-1) || null)()"""
    )


def wait_for_download(timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = [
            event
            for event in drain_events()
            if event.get("method") == "Browser.downloadProgress"
        ]
        for event in events:
            params = event.get("params", {})
            if params.get("state") == "completed" and params.get("filePath"):
                return params["filePath"]
        wait(0.25)
    raise RuntimeError("Figma export download did not complete within timeout.")


work_dir.mkdir(parents=True, exist_ok=True)
downloads = []
created_target = None

try:
    try:
        created_target = new_tab(url)
    except Exception:
        created_target = current_tab()["targetId"]

    wait_for_load(timeout=30)
    wait_for_export_panel()
    reset_export_rows()

    for scale in expected_scales:
        set_scale(scale)
        scale_dir = work_dir / f"{scale}x"
        scale_dir.mkdir(parents=True, exist_ok=True)
        cdp(
            "Browser.setDownloadBehavior",
            behavior="allow",
            downloadPath=str(scale_dir),
            eventsEnabled=True,
        )
        drain_events()

        button_rect = export_button_rect()
        if not button_rect:
            raise RuntimeError("Figma Export button is missing.")
        if button_rect.get("disabled"):
            raise RuntimeError("Figma Export button is disabled.")
        click_rect(button_rect)

        zip_path = wait_for_download()
        downloads.append({"scale": scale, "zip": zip_path})

    result_path.write_text(
        json.dumps({"downloads": downloads}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
finally:
    try:
        cdp("Browser.setDownloadBehavior", behavior="default")
    except Exception:
        pass
    if created_target:
        try:
            close_tab(created_target)
        except Exception:
            pass
