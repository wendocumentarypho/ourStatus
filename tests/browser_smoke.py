"""Exercise the V0.1.1 web flow against a temporary local Uvicorn server."""

import os
import re
import secrets
import socket
import subprocess
import sys
import time
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

from app import ROOT


UVICORN_RUNNER = """
import sys
from threading import Thread

import uvicorn

server = uvicorn.Server(uvicorn.Config(
    "app:app", host="127.0.0.1", port=int(sys.argv[1]), log_level="warning",
))

def wait_for_shutdown():
    sys.stdin.read()
    server.should_exit = True

Thread(target=wait_for_shutdown, daemon=True).start()
server.run()
"""


def available_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


@contextmanager
def server(port, db, passwords):
    environment = {
        **os.environ,
        "STORY_LUNA_DB": str(db),
        "STORY_PASSWORD": passwords.get("Story", ""),
        "LUNA_PASSWORD": passwords.get("Luna", ""),
        "SECURE_COOKIE": "0",
    }
    origin = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [sys.executable, "-c", UVICORN_RUNNER, str(port)],
        cwd=ROOT,
        env=environment,
        stdin=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline and process.poll() is None:
            try:
                with urlopen(f"{origin}/health", timeout=1) as response:
                    if response.status == 200:
                        break
            except (URLError, TimeoutError):
                pass
            time.sleep(0.1)
        else:
            raise RuntimeError(f"Uvicorn startup failed (exit code: {process.poll()})")
        yield origin
    finally:
        # Closing stdin lets Uvicorn exit even if the Windows venv launcher
        # runs the interpreter as a separate child process.
        process.stdin.close()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def login(page, origin, username, password):
    page.goto(origin)
    submit_login(page, username, password)


def submit_login(page, username, password):
    page.locator("#username").select_option(username)
    page.locator("#password").fill(password)
    page.locator("#login-form button").click()


def quick(page, kind):
    page.locator(f'#quick-choices button[data-kind="{kind}"]').click()


def new_duration(page, hours, minutes, seconds):
    page.get_by_label("重新设置时长").check()
    for unit, value in zip(("小时", "分钟", "秒"), (hours, minutes, seconds)):
        page.get_by_role("spinbutton", name=unit, exact=True).fill(value)


def update_from_api(context, origin, kind, note, expires=None):
    response = context.request.put(f"{origin}/api/status/me", data={
        "kind": kind, "note": note, "expires_at": expires.isoformat() if expires else None,
    })
    if not response.ok:
        raise AssertionError(f"Unexpected demo write status {response.status}: {response.text()}")
    return response.json()["me"]


def state(page, card):
    return page.locator(f"#{card} .state-label")


class BrowserSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.port = available_port()
        self.db = Path(self.enterContext(TemporaryDirectory())) / "browser.db"
        self.passwords = {name: secrets.token_urlsafe(24) for name in ("Story", "Luna")}
        self.errors = []
        self.addCleanup(lambda: self.assertEqual(self.errors, []))

    def page(self, width=1440):
        context = self.browser.new_context(
            viewport={"width": width, "height": 900 if width >= 768 else 780},
            is_mobile=width <= 390, has_touch=width <= 390,
        )
        self.addCleanup(context.close)
        page = context.new_page()
        page.on("pageerror", lambda error: self.errors.append(error.message))
        return page

    def save(self, page):
        page.locator("#save").click()
        expect(page.locator("#save-message")).to_have_text("已同步")
        expect(page.locator("#editor")).to_be_hidden()
        return self.record(page)

    def record(self, page):
        response = page.request.get(f"http://127.0.0.1:{self.port}/api/status")
        self.assertEqual(response.status, 200)
        return response.json()["me"]

    def test_two_way_sync_recovery_and_restart(self):
        story = self.page()
        luna = self.page(320)
        with server(self.port, self.db, self.passwords) as origin:
            login(story, origin, "Story", "invalid")
            expect(story.locator("#login-message")).to_have_text("账号或密码错误")
            login(story, origin, "Story", self.passwords["Story"])
            login(luna, origin, "Luna", self.passwords["Luna"])
            expect(story.locator("#me h2")).to_have_text("Story · 我")
            expect(luna.locator("#me h2")).to_have_text("Luna · 我")

            writes = []
            story.on("request", lambda request: writes.append(request) if request.method == "PUT" else None)
            quick(story, "resting")
            expect(story.locator('#choices button[data-kind="resting"]')).to_have_attribute("aria-pressed", "true")
            expect(state(story, "me")).to_have_text("未设置")
            story.locator("#cancel").click()
            expect(story.locator("#editor")).to_be_hidden()
            self.assertEqual(writes, [])

            luna.bring_to_front()
            self.assertFalse(luna.evaluate("document.hidden"))
            quick(story, "studying")
            story.locator("#note").fill("准备明天的读书分享")
            new_duration(story, "00", "30", "00")
            held = []
            story.route("**/api/status/me", lambda route: held.append(route))
            started = time.monotonic()
            story.locator("#save").click()
            expect(story.locator("#save")).to_be_disabled()
            expect(story.locator("#save-message")).to_have_text("正在保存…")
            self.assertEqual(len(held), 1)
            held[0].continue_()
            story.unroute("**/api/status/me")
            expect(story.locator("#save-message")).to_have_text("已同步")
            expect(state(luna, "partner")).to_have_text("学习中", timeout=30_000)
            self.report_sync("Story -> Luna", started)
            story_before = self.record(story)

            story.bring_to_front()
            self.assertFalse(story.evaluate("document.hidden"))
            quick(story, "busy")
            story.locator("#note").fill("编辑中，尚未发布")
            new_duration(story, "01", "05", "09")
            quick(luna, "chat")
            luna.locator("#note").fill("等你忙完一起聊聊")
            started = time.monotonic()
            self.save(luna)
            expect(state(story, "partner")).to_have_text("想聊天", timeout=30_000)
            self.report_sync("Luna -> Story", started)
            expect(story.locator("#note")).to_have_value("编辑中，尚未发布")
            expect(story.locator('#choices button[data-kind="busy"]')).to_have_attribute("aria-pressed", "true")
            expect(story.get_by_role("spinbutton", name="秒", exact=True)).to_have_value("09")
            story.locator("#cancel").click()
            self.assertEqual(self.record(story), story_before)

            last_sync = luna.locator("#sync-message").inner_text()
            luna.context.set_offline(True)
            expect(luna.locator("#sync-message")).to_have_text(re.compile(r"网络已断开.*" + re.escape(last_sync)))
            expect(state(luna, "partner")).to_have_text("学习中")
            quick(luna, "resting")
            luna.locator("#note").fill("离线草稿")
            luna.locator("#save").click()
            expect(luna.locator("#save-message")).to_contain_text("保存失败")
            expect(luna.locator("#note")).to_have_value("离线草稿")
            expect(state(luna, "me")).to_have_text("想聊天")
            saved = update_from_api(story.context, origin, "busy", "当前在整理资料")
            luna.context.set_offline(False)
            expect(luna.locator("#partner .note")).to_have_text("当前在整理资料")
            expect(luna.locator("#sync-message")).to_have_text(re.compile(r"^上次同步"))
            expect(luna.locator("#note")).to_have_value("离线草稿")
            self.save(luna)
            expect(state(luna, "me")).to_have_text("休息中")

            quick(luna, "available")
            luna.locator("#note").fill("登录后可以继续编辑")
            self.assertTrue(luna.request.post(f"{origin}/api/logout", data={}).ok)
            luna.locator("#refresh").click()
            expect(luna.locator("#login-message")).to_contain_text("会话已失效")
            submit_login(luna, "Luna", self.passwords["Luna"])
            expect(state(luna, "me")).to_have_text("休息中")
            expect(luna.locator("#note")).to_have_value("登录后可以继续编辑")
            luna.locator("#cancel").click()
            luna.reload()
            expect(luna.locator("#partner .note")).to_have_text("当前在整理资料")

        with socket.socket() as probe:
            probe.settimeout(2)
            self.assertNotEqual(probe.connect_ex(("127.0.0.1", self.port)), 0)
        with server(self.port, self.db, {}) as origin:
            story.reload()
            luna.reload()
            expect(state(story, "me")).to_have_text("忙碌")
            expect(state(story, "partner")).to_have_text("休息中")
            self.assertEqual(self.record(story), saved)
            luna.locator("#logout").click()
            expect(luna.locator("#login-form")).to_be_visible()
            self.assertEqual(luna.request.get(f"{origin}/api/status").status, 401)
            self.assertEqual(story.request.get(f"{origin}/api/status").status, 200)

    def report_sync(self, direction, started):
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 30)
        print(f"\n{direction}: {elapsed:.2f}s", flush=True)

    def test_old_poll_cannot_overwrite_save(self):
        page = self.page()
        with server(self.port, self.db, self.passwords) as origin:
            login(page, origin, "Story", self.passwords["Story"])
            expect(state(page, "me")).to_have_text("未设置")
            held = []

            def hold_response(route):
                held.append((route, route.fetch()))

            page.route("**/api/status", hold_response, times=1)
            with page.expect_request("**/api/status"):
                page.locator("#refresh").click()
            quick(page, "available")
            self.save(page)
            self.assertEqual(len(held), 1)
            route, response = held[0]
            self.assertEqual(response.json()["me"]["kind"], "unknown")
            route.fulfill(response=response)
            page.wait_for_function("() => !pending")
            expect(state(page, "me")).to_have_text("有空")

    def test_duration_controls_and_saved_deadline(self):
        page = self.page()
        with server(self.port, self.db, self.passwords) as origin:
            login(page, origin, "Story", self.passwords["Story"])
            expect(state(page, "me")).to_have_text("未设置")
            quick(page, "studying")
            new_duration(page, "00", "00", "00")
            page.locator("#save").click()
            expect(page.locator("#save-message")).to_contain_text("大于 00:00:00")
            self.assertEqual(self.record(page)["kind"], "unknown")

            for values in (("24", "00", "00"), ("00", "60", "00"), ("00", "00", "60")):
                new_duration(page, *values)
                page.locator("#save").click()
                expect(page.locator("#save-message")).to_contain_text("请输入有效时长")
                self.assertEqual(self.record(page)["kind"], "unknown")

            new_duration(page, "00", "29", "00")
            minutes = page.get_by_role("spinbutton", name="分钟")
            minutes.hover()
            page.mouse.wheel(0, 120)
            expect(minutes).to_have_value("30")
            minutes.press("ArrowDown")
            expect(minutes).to_have_value("29")
            expect(minutes).to_be_focused()
            self.assertEqual(minutes.evaluate("(element) => getComputedStyle(element).outlineWidth"), "2px")
            minutes.press("ArrowUp")
            expect(minutes).to_have_value("30")
            minutes.press("Control+a")
            minutes.press_sequentially("30")
            expect(minutes).to_have_value("30")
            before = datetime.now(timezone.utc)
            data = self.save(page)
            deadline = datetime.fromisoformat(data["expires_at"])
            self.assertAlmostEqual((deadline - before).total_seconds(), 1800, delta=2)
            expect(page.locator("#me .expiry")).to_be_visible()

            page.locator("#edit").click()
            expect(page.get_by_label("保留原截止时间")).to_be_checked()
            page.locator("#note").fill("仅修改备注")
            self.assertEqual(self.save(page)["expires_at"], data["expires_at"])

            page.locator("#edit").click()
            new_duration(page, "23", "59", "59")
            for wheel in page.get_by_role("spinbutton").all():
                before_limit = wheel.input_value()
                wheel.press("ArrowUp")
                expect(wheel).to_have_value(before_limit)
            before = datetime.now(timezone.utc)
            maximum = datetime.fromisoformat(self.save(page)["expires_at"])
            self.assertAlmostEqual((maximum - before).total_seconds(), 86_399, delta=2)

            page.locator("#edit").click()
            page.get_by_label("重新设置时长").check()
            page.locator("#reset-duration").click()
            for wheel in page.get_by_role("spinbutton").all():
                expect(wheel).to_have_value("00")
            page.get_by_label("不设置时间").check()
            self.assertIsNone(self.save(page)["expires_at"])

            page.locator("#edit").click()
            new_duration(page, "00", "00", "01")
            short = self.save(page)
            self.assertAlmostEqual(
                (datetime.fromisoformat(short["expires_at"]) - datetime.fromisoformat(short["updated_at"])).total_seconds(),
                1, delta=.5,
            )
            expect(state(page, "me")).to_have_text("等待确认", timeout=3_000)
            page.locator("#edit").click()
            expect(page.locator("#keep-time")).to_be_hidden()
            expect(page.get_by_label("不设置时间")).to_be_checked()
            new_duration(page, "00", "01", "00")
            self.assertFalse(self.save(page)["is_expired"])

            page.locator("#edit").click()
            new_duration(page, "00", "00", "01")
            page.locator("#note").fill("极短时长重试")
            slow_request = []
            page.route("**/api/status/me", lambda route: slow_request.append(route), times=1)
            page.locator("#save").click()
            wait_until = datetime.fromisoformat(slow_request[0].request.post_data_json["expires_at"])
            time.sleep(max(0, (wait_until - datetime.now(timezone.utc)).total_seconds()) + .1)
            slow_request[0].continue_()
            expect(page.locator("#save-message")).to_contain_text("所选结束时间已到")
            expect(page.locator("#note")).to_have_value("极短时长重试")
            new_duration(page, "00", "01", "00")
            self.assertEqual(self.save(page)["note"], "极短时长重试")

    def test_countdown_without_per_second_requests(self):
        page = self.page()
        with server(self.port, self.db, self.passwords) as origin:
            login(page, origin, "Story", self.passwords["Story"])
            expect(state(page, "me")).to_have_text("未设置")
            update_from_api(page.context, origin, "resting", "短时演示",
                            datetime.now(timezone.utc) + timedelta(seconds=6))
            page.reload()
            expect(state(page, "me")).to_have_text("休息中")
            requests = []
            page.on("request", lambda request: requests.append(request.url)
                    if "/api/" in request.url else None)
            remaining = page.locator("#me .remaining")
            first = remaining.inner_text()
            expect(remaining).not_to_have_text(first, timeout=3_000)
            self.assertEqual(requests, [])

            # Emulate a tab hidden long enough to cross the absolute deadline.
            page.evaluate("""() => {
                Object.defineProperty(document, 'hidden', { configurable: true, value: true });
            }""")
            page.clock.install()
            page.clock.fast_forward(7000)
            expect(state(page, "me")).to_have_text("休息中")
            page.evaluate("""() => {
                delete document.hidden;
                document.dispatchEvent(new Event('visibilitychange'));
            }""")
            expect(state(page, "me")).to_have_text("等待确认")
            expect(page.locator("#me .expiry")).to_contain_text("已到预计结束时间")
            self.assertEqual(self.record(page)["kind"], "resting")

    def test_responsive_layout_and_touch(self):
        capture = os.getenv("STORY_LUNA_SCREENSHOTS")
        if capture:
            Path(capture).mkdir(parents=True, exist_ok=True)
        with server(self.port, self.db, self.passwords) as origin:
            story = self.page()
            luna = self.page()
            for page, name in ((story, "Story"), (luna, "Luna")):
                login(page, origin, name, self.passwords[name])
                expect(state(page, "me")).to_have_text("未设置")
                expect(page.locator("#me .expiry")).to_be_hidden()
                expect(page.locator("#me .note")).to_be_hidden()
            update_from_api(luna.context, origin, "resting", "做个短暂休息，晚一点来找你。",
                            datetime.now(timezone.utc) + timedelta(minutes=56))
            update_from_api(story.context, origin, "chat", "忙完可以一起聊会儿。")

            for width in (320, 390, 768, 1440):
                with self.subTest(width=width):
                    page = self.page(width)
                    login(page, origin, "Story", self.passwords["Story"])
                    expect(state(page, "partner")).to_have_text("休息中")
                    expect(page.locator("#editor")).to_be_hidden()
                    partner = page.locator("#partner").bounding_box()
                    me = page.locator("#me").bounding_box()
                    if width < 768:
                        self.assertLess(partner["y"], me["y"])
                    else:
                        self.assertLess(partner["x"], me["x"])
                        self.assertGreater(partner["width"], me["width"])
                    self.no_overflow(page, width)
                    if width == 390:
                        quick(page, "studying")
                        new_duration(page, "00", "30", "00")
                        page.locator("#note").fill("看完这一章，我们再聊天。")
                        self.touch_wheel(page)
                        page.get_by_role("spinbutton", name="分钟").fill("30")
                        page.get_by_role("spinbutton", name="分钟").blur()
                        page.evaluate("window.scrollTo(0, 0)")
                    if capture and width != 768:
                        page.screenshot(path=Path(capture) / f"status-{width}.png", full_page=True)
                    if width != 390:
                        quick(page, "resting")
                        new_duration(page, "23", "59", "59")
                    self.no_overflow(page, width)
                    update_from_api(luna.context, origin, "resting", "Demo" * 20)
                    page.locator("#refresh").click()
                    expect(page.locator("#partner .note")).to_have_text("Demo" * 20)
                    self.no_overflow(page, width)
                    update_from_api(luna.context, origin, "resting", "做个短暂休息，晚一点来找你。",
                                    datetime.now(timezone.utc) + timedelta(minutes=56))
                    self.assertEqual(self.errors, [])

    def no_overflow(self, page, width):
        self.assertEqual(page.evaluate("window.innerWidth"), width)
        self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
        for element in page.locator("button:visible, .wheel:visible").all():
            box = element.bounding_box()
            self.assertGreaterEqual(box["x"], 0)
            self.assertLessEqual(box["x"] + box["width"], width + 1)

    def touch_wheel(self, page):
        minutes = page.get_by_role("spinbutton", name="分钟")
        wheel = page.locator(".wheel").nth(1)
        wheel.scroll_into_view_if_needed()
        box = wheel.bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] * .65
        position = page.evaluate("window.scrollY")
        session = page.context.new_cdp_session(page)
        session.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
        for offset in (10, 20, 30, 37):
            session.send("Input.dispatchTouchEvent", {
                "type": "touchMove", "touchPoints": [{"x": x, "y": y - offset}],
            })
        session.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        session.detach()
        expect(minutes).to_have_value("31")
        self.assertEqual(page.evaluate("window.scrollY"), position)


if __name__ == "__main__":
    unittest.main(verbosity=2)
