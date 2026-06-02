from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ApplyProfile:
    first_name: str
    last_name: str
    email: str
    phone: str
    linkedin_url: str = ""
    portfolio_url: str = ""
    years_experience: int = 0
    location: str = ""
    requires_sponsorship: bool = False
    authorized_to_work: bool = True
    linkedin_email: str = ""
    linkedin_password: str = ""


@dataclass
class ApplyResult:
    success: bool
    message: str
    job_url: str
    application_id: str = ""
    screenshot_path: str = ""


class AutoApplyService:
    """Browser-automation-based job application service using Playwright."""

    async def apply_linkedin(
        self,
        job_url: str,
        resume_path: str,
        profile: ApplyProfile,
        headless: bool = False,
        confirm_before_submit: bool = True,
    ) -> ApplyResult:
        """
        Apply to a LinkedIn job via Easy Apply.

        headless=False shows the browser so the user can observe.
        confirm_before_submit=True pauses before final submission.
        """
        try:
            from playwright.async_api import async_playwright, TimeoutError as PWTimeout
        except ImportError:
            return ApplyResult(
                success=False,
                message="Playwright not installed. Run: pip install playwright && playwright install chromium",
                job_url=job_url,
            )

        if not Path(resume_path).exists():
            return ApplyResult(
                success=False,
                message=f"Resume file not found: {resume_path}",
                job_url=job_url,
            )

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=headless, slow_mo=300)
            context = await browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
            )
            page = await context.new_page()

            try:
                # Login to LinkedIn if credentials provided
                if profile.linkedin_email and profile.linkedin_password:
                    result = await self._linkedin_login(page, profile)
                    if not result:
                        return ApplyResult(
                            success=False,
                            message="LinkedIn login failed. Check LINKEDIN_EMAIL and LINKEDIN_PASSWORD in .env",
                            job_url=job_url,
                        )

                # Navigate to job posting
                await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)

                # Find and click Easy Apply button
                easy_apply = page.locator(
                    "button:has-text('Easy Apply'), .jobs-apply-button:has-text('Easy Apply')"
                )
                if not await easy_apply.count():
                    return ApplyResult(
                        success=False,
                        message=(
                            "Easy Apply not available for this job. "
                            "It may require applying through the company website."
                        ),
                        job_url=job_url,
                    )

                await easy_apply.first.click()
                await asyncio.sleep(2)

                # Fill contact info on first page of form
                await self._fill_contact_info(page, profile)

                # Upload resume if file input is present
                file_input = page.locator("input[type='file']")
                if await file_input.count():
                    await file_input.first.set_input_files(resume_path)
                    await asyncio.sleep(1)

                # Answer standard screening questions
                await self._answer_screening_questions(page, profile)

                if confirm_before_submit:
                    # Leave the filled form open for user review
                    await asyncio.sleep(30)
                    return ApplyResult(
                        success=True,
                        message=(
                            "Form filled and ready. Please review in the browser window "
                            "and click Submit when ready. The window will close in 30 seconds."
                        ),
                        job_url=job_url,
                    )

                # Auto-submit: click through all Next buttons, then Submit
                for _ in range(10):
                    next_btn = page.locator("button:has-text('Next'), button:has-text('Review')")
                    submit_btn = page.locator("button:has-text('Submit application')")
                    if await submit_btn.count():
                        await submit_btn.first.click()
                        await asyncio.sleep(2)
                        return ApplyResult(
                            success=True,
                            message="Application submitted successfully via LinkedIn Easy Apply.",
                            job_url=job_url,
                        )
                    if await next_btn.count():
                        await next_btn.first.click()
                        await asyncio.sleep(1)
                        await self._answer_screening_questions(page, profile)
                    else:
                        break

                return ApplyResult(
                    success=False,
                    message="Could not complete the application flow. Please review manually.",
                    job_url=job_url,
                )

            except Exception as exc:
                return ApplyResult(
                    success=False,
                    message=f"Apply error: {exc}",
                    job_url=job_url,
                )
            finally:
                if confirm_before_submit:
                    await asyncio.sleep(5)
                await browser.close()

    async def apply_indeed(
        self,
        job_url: str,
        resume_path: str,
        profile: ApplyProfile,
        headless: bool = False,
    ) -> ApplyResult:
        """Apply to an Indeed job using Indeed Quick Apply."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            return ApplyResult(
                success=False,
                message="Playwright not installed. Run: pip install playwright && playwright install chromium",
                job_url=job_url,
            )

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=headless, slow_mo=300)
            context = await browser.new_context(viewport={"width": 1280, "height": 800})
            page = await context.new_page()

            try:
                await page.goto(job_url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)

                apply_btn = page.locator(
                    "button:has-text('Apply now'), a:has-text('Apply now'), "
                    "button:has-text('Quick Apply'), a:has-text('Quick Apply')"
                )
                if not await apply_btn.count():
                    return ApplyResult(
                        success=False,
                        message="Apply button not found on Indeed page.",
                        job_url=job_url,
                    )

                await apply_btn.first.click()
                await asyncio.sleep(2)

                file_input = page.locator("input[type='file']")
                if await file_input.count():
                    await file_input.first.set_input_files(resume_path)
                    await asyncio.sleep(1)

                await self._fill_contact_info(page, profile)

                # Leave open for user review
                await asyncio.sleep(20)
                return ApplyResult(
                    success=True,
                    message="Indeed form filled. Please review in browser and submit.",
                    job_url=job_url,
                )

            except Exception as exc:
                return ApplyResult(
                    success=False,
                    message=f"Indeed apply error: {exc}",
                    job_url=job_url,
                )
            finally:
                await browser.close()

    # ── private helpers ──────────────────────────────────────────────────────

    async def _linkedin_login(self, page: object, profile: ApplyProfile) -> bool:
        try:
            await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded", timeout=20000)
            await page.fill("#username", profile.linkedin_email)
            await page.fill("#password", profile.linkedin_password)
            await page.click("button[type='submit']")
            await asyncio.sleep(3)
            return "feed" in page.url or "mynetwork" in page.url
        except Exception:
            return False

    async def _fill_contact_info(self, page: object, profile: ApplyProfile) -> None:
        """Best-effort fill of common contact fields."""
        field_map = {
            "input[name*='firstName'], input[id*='firstName']": profile.first_name,
            "input[name*='lastName'], input[id*='lastName']": profile.last_name,
            "input[name*='email'], input[type='email']": profile.email,
            "input[name*='phone'], input[type='tel']": profile.phone,
            "input[name*='location'], input[id*='location']": profile.location,
        }
        for selector, value in field_map.items():
            if not value:
                continue
            try:
                el = page.locator(selector).first
                if await el.count():
                    current = await el.input_value()
                    if not current:
                        await el.fill(value)
            except Exception:
                pass

    async def _answer_screening_questions(self, page: object, profile: ApplyProfile) -> None:
        """Answer common yes/no screening questions based on profile."""
        try:
            # Work authorization: select "Yes" for authorized radio/select
            auth_options = page.locator(
                "label:has-text('Yes, I am authorized'), "
                "option:has-text('Yes, I am authorized'), "
                "label:has-text('I am legally authorized')"
            )
            if await auth_options.count() and profile.authorized_to_work:
                await auth_options.first.click()

            # Sponsorship: select "No" if no sponsorship needed
            if not profile.requires_sponsorship:
                no_sponsorship = page.locator(
                    "label:has-text('No, I do not require'), "
                    "option:has-text('No, I do not require')"
                )
                if await no_sponsorship.count():
                    await no_sponsorship.first.click()

            # Years of experience: fill numeric fields
            exp_inputs = page.locator("input[id*='experience'], input[name*='experience']")
            if await exp_inputs.count():
                await exp_inputs.first.fill(str(profile.years_experience))
        except Exception:
            pass
