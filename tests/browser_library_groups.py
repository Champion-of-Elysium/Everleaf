"""Focused browser check for library groups and completion styling."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "study.settings")

import django
django.setup()

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.db import connections
from django.test.runner import DiscoverRunner
from playwright.sync_api import sync_playwright, expect

from planner.models import LibraryGroup, StudyProfile


class LibraryGroupsBrowserTests(StaticLiveServerTestCase):
    def test_playback_speed_prompt_and_daily_study_time(self):
        user = User.objects.create_user(username="browser-speed")
        StudyProfile.objects.create(user=user, purpose="Learn", goal="Finish")
        course = user.subject_set.create(name="Botany")
        item = user.libraryitem_set.create(title="One-hour video", subject=course, duration_seconds=3600)
        self.client.force_login(user)
        with patch.dict(os.environ, {"DJANGO_ALLOW_ASYNC_UNSAFE": "true"}), sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 390, "height": 844})
            page.context.add_cookies([{"name": settings.SESSION_COOKIE_NAME,
                                      "value": self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                                      "url": self.live_server_url}])
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + "/library/")
            checkbox = page.locator(f"#done-{item.pk}")
            dialog = page.locator("#playback-speed-dialog")
            for cancel in ("button", "escape"):
                checkbox.check()
                expect(dialog).to_be_visible()
                if cancel == "button":
                    dialog.get_by_role("button", name="Cancel", exact=True).click()
                else:
                    page.keyboard.press("Escape")
                expect(checkbox).not_to_be_checked()
                expect(checkbox).to_be_enabled()
                item.refresh_from_db()
                self.assertFalse(item.done)
            checkbox.check()
            dialog.get_by_label("Playback speed", exact=True).fill("2")
            expect(dialog.locator("output")).to_have_text("00:30:00")
            self.assertTrue(dialog.evaluate("e => e.scrollWidth <= e.clientWidth"))
            if os.environ.get("GROUP_SCREENSHOT_DIR"):
                page.screenshot(path=str(Path(os.environ["GROUP_SCREENSHOT_DIR"]) / "playback-speed.png"))
            dialog.get_by_role("button", name="Mark complete", exact=True).click()
            expect(checkbox).to_be_enabled()
            expect(checkbox).to_be_checked()
            page.reload()
            expect(checkbox).to_be_checked()
            item.refresh_from_db()
            self.assertEqual(item.study_seconds, 1800)
            page.goto(self.live_server_url)
            expect(page.locator(".stat").filter(has_text="Study time today").locator("strong")).to_have_text("30m")
            page.goto(self.live_server_url + "/subjects/")
            expect(page.locator(".course-entry")).to_contain_text("30m")
            page.goto(self.live_server_url + f"/library/?edit={item.pk}")
            page.locator('#material-dialog input[name="playback_speed"]').fill("1.5")
            page.locator("#edit-material").get_by_role("button", name="Save changes").click()
            page.goto(self.live_server_url)
            expect(page.locator(".stat").filter(has_text="Study time today").locator("strong")).to_have_text("40m")
            page.goto(self.live_server_url + "/library/")
            checkbox.uncheck()
            expect(checkbox).to_be_enabled()
            expect(dialog).not_to_be_visible()
            page.goto(self.live_server_url)
            expect(page.locator(".stat").filter(has_text="Study time today").locator("strong")).to_have_text("0m")
            page.goto(self.live_server_url + "/library/")
            page.route("**/library/?", lambda route: route.fulfill(status=500))
            checkbox.check()
            dialog.get_by_role("button", name="Mark complete", exact=True).click()
            expect(checkbox).not_to_be_checked()
            expect(checkbox).to_be_enabled()
            expect(page.locator("#completion-error")).to_be_visible()
            item.refresh_from_db()
            self.assertFalse(item.done)
            self.assertEqual(errors, [])
            browser.close()
            connections.close_all()

    def test_group_duration_and_completion(self):
        user = User.objects.create_user(username="browser-groups")
        StudyProfile.objects.create(user=user, purpose="Learn", goal="Finish")
        package = user.libraryitem_set.create(title="Lectures", total=4)
        first = package.items.create(owner=user, section="Trees", position=1, duration_seconds=60)
        second = package.items.create(owner=user, section="Trees", position=2, duration_seconds=120)
        third = package.items.create(owner=user, section="Trees", position=3, duration_seconds=90)
        fourth = package.items.create(owner=user, section="Trees", position=4, duration_seconds=60)
        self.client.force_login(user)
        with patch.dict(os.environ, {"DJANGO_ALLOW_ASYNC_UNSAFE": "true"}), sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page()
            page.context.add_cookies([{"name": settings.SESSION_COOKIE_NAME,
                                      "value": self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                                      "url": self.live_server_url}])
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + f"/library/package/{package.pk}/?section=Trees")
            page.get_by_role("link", name="Add group", exact=True).click()
            page.locator("#notes_group_name").fill("Basics")
            page.locator("#notes_group_note").fill("Shared study notes")
            page.get_by_label("Item 1", exact=True).check()
            page.get_by_label("Item 2", exact=True).check()
            page.locator("#material-dialog").get_by_role("button", name="Save changes").click()
            expect(page.locator(".library-group h3")).to_have_text("Basics")
            expect(page.locator(".library-group .material")).to_have_count(2)
            self.assertEqual(page.locator('.material-check input[type="checkbox"]').evaluate_all("items => items.map(item => item.id)"),
                             [f"done-{item.pk}" for item in (first, second, third, fourth)])
            checkbox = page.locator(f"#done-{first.pk}")
            tag = page.locator(f".material:has(#done-{first.pk}) .duration-tag")
            for checked in (True, False):
                checkbox.set_checked(checked)
                if checked:
                    page.locator("#playback-speed-dialog").get_by_role("button", name="Mark complete", exact=True).click()
                expect(page.locator("[data-video-completed]")).to_have_text("00:01:00" if checked else "00:00:00")
                expect(checkbox).to_be_enabled()
                self.assertEqual(tag.evaluate("e => getComputedStyle(e).textDecorationLine"), "line-through" if checked else "none")
                self.assertEqual(tag.evaluate("e => getComputedStyle(e).opacity"), "0.7" if checked else "1")
            page.locator(f".material:has(#done-{second.pk}) .material-options").click()
            expect(page.locator('#material-dialog [data-field="duration_seconds"]')).to_be_visible()
            expect(page.locator('#material-dialog [data-field="note"]')).to_have_count(0)
            page.locator("#edit-material").get_by_role("button", name="Save changes").click()
            expect(page.locator(".library-group h3")).to_have_text("Basics")
            page.reload()
            expect(page.locator(".library-group .material")).to_have_count(2)
            page.get_by_role("link", name="Edit group", exact=True).click()
            page.get_by_label("Item 2", exact=True).uncheck()
            page.get_by_label("Item 3", exact=True).check()
            page.locator("#material-dialog").get_by_role("button", name="Save changes").click()
            expect(page.locator(".library-group h3")).to_have_text(["Basics", "Basics"])
            expect(page.get_by_text("Continued", exact=True)).to_be_visible()
            self.assertEqual(page.locator('.material-check input[type="checkbox"]').evaluate_all("items => items.map(item => item.id)"),
                             [f"done-{item.pk}" for item in (first, second, third, fourth)])
            for width in (1280, 390):
                page.set_viewport_size({"width": width, "height": 900})
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"))
                if os.environ.get("GROUP_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["GROUP_SCREENSHOT_DIR"]) / f"groups-{width}.png"), full_page=True)
                page.get_by_role("link", name="Edit group", exact=True).last.click()
                expect(page.get_by_label("Item 1", exact=True)).to_be_checked()
                expect(page.get_by_label("Item 3", exact=True)).to_be_checked()
                self.assertTrue(page.locator("#material-dialog").evaluate("e => e.scrollWidth <= e.clientWidth"))
                if os.environ.get("GROUP_SCREENSHOT_DIR"):
                    page.screenshot(path=str(Path(os.environ["GROUP_SCREENSHOT_DIR"]) / f"group-editor-{width}.png"))
                page.get_by_role("link", name="Cancel", exact=True).click()
            page.goto(self.live_server_url)
            expect(page.get_by_text("Completed today", exact=True)).to_be_visible()
            expect(page.get_by_text("Last 7 days", exact=True)).to_be_visible()
            expect(page.get_by_text("Last 30 days", exact=True)).to_be_visible()
            self.assertEqual(LibraryGroup.objects.get().items.count(), 2)
            self.assertEqual(errors, [])
            browser.close()
            connections.close_all()


if __name__ == "__main__":
    sys.exit(bool(DiscoverRunner(verbosity=1, interactive=False).run_tests(["__main__"])))
