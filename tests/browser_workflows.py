"""Optional Firefox workflow check: python tests/browser_workflows.py.

Requires Playwright and its Firefox browser, plus the usual Django database
environment. Django creates and destroys a separate test database.
"""
import os
from pathlib import Path
import sys
from datetime import timedelta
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
from django.utils import timezone
from playwright.sync_api import sync_playwright, expect

from planner.models import LibraryItem, Session, StudyProfile, Task


class BrowserWorkflowTests(StaticLiveServerTestCase):
    def test_firefox_date_and_library_workflows(self):
        user = User.objects.create_user(username="browser-learner", password="Browser-study-123!")
        StudyProfile.objects.create(user=user, purpose="Learn", goal="Finish lessons")
        course = user.subject_set.create(name="Botany")
        package = user.libraryitem_set.create(title="Lectures", total=2)
        first = package.items.create(owner=user, subject=course, section="Botany", position=1,
                                     title="Original lesson", done=True, duration_seconds=3600)
        second = package.items.create(owner=user, subject=course, section="Botany", position=2,
                                      duration_seconds=1800)
        javascript = (settings.BASE_DIR / "planner/static/app.js").read_text(encoding="utf-8")
        old_javascript = javascript.replace('form.elements.namedItem("item").value', 'form.elements.item.value')
        # Playwright's sync API owns an event loop; these test assertions still
        # run sequentially, with the live server using its own DB connection.
        with patch.dict(os.environ, {"DJANGO_ALLOW_ASYNC_UNSAFE": "true"}), sync_playwright() as playwright:
            browser = playwright.firefox.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(self.live_server_url + "/login/")
            page.locator('[name="username"]').fill("browser-learner")
            page.locator('[name="password"]').fill("Browser-study-123!")
            page.locator('button[type="submit"], button.primary').last.click()
            page.wait_for_url(self.live_server_url + "/")

            # Reproduce the reported 404 with the previous browser code.
            page.route("**/static/app.js", lambda route: route.fulfill(content_type="application/javascript", body=old_javascript))
            page.goto(self.live_server_url + "/subjects/")
            page.locator("[data-course-expand]").click()
            page.locator("[data-completion-date]").click()
            expect(page.locator("#completion-date-dialog")).to_be_visible()
            self.assertEqual(page.locator('#completion-date-dialog [name="item"]').input_value(), "")
            day = timezone.localdate() - timedelta(days=2)
            page.locator('[name="completion_date"]').fill(day.isoformat())
            with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/subjects/")) as response:
                page.locator("#completion-date-dialog .primary").click()
            self.assertEqual(response.value.status, 404)
            print("Reproduced original Firefox 404: hidden item ID was empty.")

            # Run the same interaction with the corrected script.
            page.unroute("**/static/app.js")
            page.goto(self.live_server_url + "/subjects/")
            page.locator("[data-course-expand]").click()
            page.locator("[data-completion-date]").click()
            self.assertEqual(page.locator('#completion-date-dialog [name="item"]').input_value(), str(first.pk))
            page.locator('[name="completion_date"]').fill(day.isoformat())
            with page.expect_response(lambda response: response.request.method == "POST" and response.url.endswith("/subjects/")) as response:
                page.locator("#completion-date-dialog .primary").click()
            self.assertEqual(response.value.status, 302)
            expect(page.locator("[data-course-expand]")).to_have_attribute("aria-expanded", "true")
            expect(page.locator("[data-completion-date]")).to_have_count(0)
            first.refresh_from_db()
            self.assertEqual(timezone.localdate(first.completed_at), day)

            # Start and stop focus time, then add a task through the dashboard.
            page.goto(self.live_server_url + "/")
            page.locator("#timer-subject").select_option(str(course.pk))
            page.get_by_role("button", name="Start timer").click()
            expect(page.get_by_role("button", name="Stop and save")).to_be_visible()
            Session.objects.filter(owner=user, end=None).update(start=timezone.now() - timedelta(minutes=5))
            page.get_by_role("button", name="Stop and save").click()
            expect(page.get_by_role("button", name="Start timer")).to_be_visible()
            self.assertGreaterEqual(Session.objects.get(owner=user).seconds, 300)
            page.get_by_role("button", name="Add task", exact=True).click()
            page.locator('#task-form [name="title"]').fill("Review leaves")
            page.locator('#task-form [name="subject"]').select_option(str(course.pk))
            page.get_by_role("button", name="Save task").click()
            expect(page.get_by_text("Review leaves", exact=True)).to_be_visible()
            self.assertEqual(Task.objects.get(subject=course).title, "Review leaves")

            # The package list offers its three-dot editor, while the package
            # contents offer a group name/quantity/course editor.
            page.goto(self.live_server_url + "/library/")
            expect(page.get_by_role("link", name="Edit package")).to_have_count(1)
            page.get_by_role("link", name="Edit package").click()
            page.locator('#edit-material [name="title"]').fill("Updated lectures")
            page.locator("#edit-material .primary").click()
            page.get_by_role("link", name="Updated lectures", exact=True).click()
            page.get_by_role("link", name="Edit item", exact=True).click()
            page.locator('#edit-material [name="name"]').fill("Plant Science")
            page.locator('#edit-material [name="quantity"]').fill("4")
            expect(page.locator('#edit-material [name="add_to_courses"]')).to_be_checked()
            page.locator("#edit-material .primary").click()
            expect(page.locator(".material-check")).to_have_count(4)
            course.refresh_from_db()
            self.assertEqual(course.name, "Plant Science")
            page.get_by_role("link", name="Edit metadata").first.click()
            expect(page.locator('#edit-material [name="add_to_courses"]')).to_have_count(0)
            page.locator('#edit-material [name="duration_seconds_hours"]').fill("2")
            page.locator("#edit-material .primary").click()
            expect(page.locator(".material-check")).to_have_count(4)
            page.get_by_role("link", name="Edit item", exact=True).click()
            page.locator('#edit-material [name="quantity"]').fill("2")
            page.locator("#edit-material .primary").click()
            expect(page.locator(".material-check")).to_have_count(2)
            first.refresh_from_db()
            self.assertEqual(first.duration_seconds, 7200)
            self.assertEqual(timezone.localdate(first.completed_at), day)
            page.locator(f"#done-{second.pk}").check()
            page.locator("#playback-speed-dialog").get_by_role("button", name="Mark complete", exact=True).click()
            expect(page.locator(f"#done-{second.pk}")).to_be_enabled()
            page.goto(self.live_server_url + f"/subjects/?course={course.pk}")
            expect(page.get_by_text("02:30:00 / 02:30:00", exact=True)).to_be_visible()
            expect(page.get_by_text("Review leaves", exact=True)).to_be_visible()
            expect(page.locator(".course-entry")).to_have_count(1)
            self.assertEqual(errors, [])
            browser.close()
            connections.close_all()
        print("Firefox date save, timer, task, package edit, group resize/rename, metadata, completion and course overview passed.")


if __name__ == "__main__":
    failures = DiscoverRunner(verbosity=2, interactive=False).run_tests(["__main__"])
    sys.exit(bool(failures))
