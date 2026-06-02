from __future__ import annotations

import asyncio
import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus
from collections import defaultdict
import difflib

import httpx


@dataclass
class Job:
    id: str
    title: str
    company: str
    location: str
    description: str
    apply_url: str
    employment_type: str
    source: str
    tags: list[str] = field(default_factory=list)
    remote: bool = False
    relevance_score: float = 0.0  # Added relevance score
    similarity_group: str = ""    # Added similarity group identifier


# Country → short code mapping used by sources that accept location params
_COUNTRY_CODES: dict[str, str] = {
    "United States": "us", "United Kingdom": "gb", "Canada": "ca",
    "Australia": "au", "Germany": "de", "France": "fr",
    "Netherlands": "nl", "Singapore": "sg", "India": "in",
    "United Arab Emirates": "ae", "Saudi Arabia": "sa",
    "Ireland": "ie", "Spain": "es", "Italy": "it",
    "Sweden": "se", "Switzerland": "ch", "Norway": "no",
    "Denmark": "dk", "Poland": "pl", "Portugal": "pt",
    "New Zealand": "nz", "Japan": "jp", "South Korea": "kr",
    "Brazil": "br", "Mexico": "mx", "South Africa": "za",
}


def _strip_html(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"&nbsp;", " ", text)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return html.unescape(re.sub(r"\s+", " ", cleaned)).strip()


def _xml_text(item: ET.Element, tag: str) -> str:
    node = item.find(tag)
    if node is None or node.text is None:
        return ""
    return node.text.strip()


class JobSearchService:
    _TIMEOUT = 15.0

    async def search(
        self,
        query: str,
        country: str = "United States",
        location: str | None = None,
        remote_ok: bool = True,
        limit: int = 500,
    ) -> list[Job]:
        """
        Search all configured job boards and return deduplicated, ranked results.
        Sources run concurrently; failures are silently skipped.
        """
        if location:
            country = location

        async with httpx.AsyncClient(timeout=self._TIMEOUT, follow_redirects=True) as client:
            results = await asyncio.gather(
                # ── General job boards ────────────────────────────────────────
                self._search_indeed_rss(client, query, country),
                self._search_arbeitnow(client, query, country, remote_ok),
                self._search_remotive(client, query),
                self._search_remoteok(client, query),
                self._search_themuse(client, query, country),
                self._search_himalayas(client, query),
                self._search_weworkremotely(client, query),
                self._search_greenhouse(client, query),
                self._search_lever(client, query),
                self._search_wellfound(client, query),
                self._search_dice(client, query),
                self._search_ziprecruiter(client, query, country),
                self._search_jobicy(client, query),
                self._search_aijobs_net(client, query),
                self._search_usajobs(client, query, country),
                self._search_serpapi_google_jobs(client, query, country),
                self._search_adzuna(client, query, country),
                self._search_careerbuilder(client, query, country),
                self._search_jooble(client, query, country),
                self._search_linkedin(client, query, country),
                self._search_monster(client, query, country),
                # ── FANG + top-tier tech companies ────────────────────────────
                self._search_google_careers(client, query),
                self._search_amazon_jobs(client, query, country),
                self._search_apple_jobs(client, query),
                self._search_microsoft_jobs(client, query),
                self._search_meta_careers(client, query),
                self._search_nvidia_jobs(client, query),
                self._search_openai_jobs(client, query),
                self._search_anthropic_jobs(client, query),
                # ── CareerCopilot v1 aggregator ───────────────────────────────
                self._search_career_copilot_v1(client, query),
                return_exceptions=True,
            )

        jobs: list[Job] = []
        for result in results:
            if isinstance(result, list):
                jobs.extend(result)
        
        print(f"DEBUG: Found {len(jobs)} raw jobs before processing")

        # Deduplicate by title+company to prevent empty jobs from being processed further
        seen: set[str] = set()
        unique: list[Job] = []
        for job in jobs:
            if not job.title:
                continue
            key = f"{job.title.lower().strip()}|{job.company.lower().strip()}"
            if key not in seen:
                seen.add(key)
                unique.append(job)
        
        print(f"DEBUG: Found {len(unique)} unique jobs after deduplication")

        # Calculate relevance scores based on query matching
        scored_jobs = self._calculate_relevance_scores(unique, query)
        
        # Group similar jobs together
        grouped_jobs = self._group_similar_jobs(scored_jobs, query)
        
        # Sort by relevance score
        sorted_jobs = sorted(grouped_jobs, key=lambda x: x.relevance_score, reverse=True)

        print(f"DEBUG: Returning {len(sorted_jobs)} jobs after sorting")
        return sorted_jobs[:limit]

    def _calculate_relevance_scores(self, jobs: list[Job], query: str) -> list[Job]:
        """Calculate relevance scores for jobs based on query matching"""
        query_lower = query.lower()
        query_words = set(query_lower.split())
        
        for job in jobs:
            score = 0.0
            
            # Title matching
            title_lower = job.title.lower()
            if query_lower in title_lower:
                score += 50  # Exact phrase match in title
            elif any(word in title_lower for word in query_words):
                score += 30  # Word match in title
            
            # Description matching
            desc_lower = job.description.lower()
            if query_lower in desc_lower:
                score += 30  # Exact phrase match in description
            elif any(word in desc_lower for word in query_words):
                score += 15  # Word match in description
            
            # Tags matching
            if job.tags:
                tag_matches = sum(1 for tag in job.tags if query_lower in tag.lower() or any(word in tag.lower() for word in query_words))
                score += tag_matches * 10
            
            # Company matching (bonus for well-known companies)
            company_lower = job.company.lower()
            if query_lower in company_lower:
                score += 20  # Match in company name
            
            job.relevance_score = score
        
        return jobs

    def _group_similar_jobs(self, jobs: list[Job], query: str) -> list[Job]:
        """Group similar jobs together to show 'near neighbors'"""
        # Create groups based on title similarity
        groups = defaultdict(list)
        
        for job in jobs:
            # Find a similar group or create a new one
            found_group = False
            for group_key in groups.keys():
                similarity = difflib.SequenceMatcher(None, job.title.lower(), group_key.lower()).ratio()
                if similarity > 0.7:  # 70% similarity threshold
                    groups[group_key].append(job)
                    job.similarity_group = group_key
                    found_group = True
                    break
            
            if not found_group:
                groups[job.title].append(job)
                job.similarity_group = job.title
        
        # Enhance relevance scores based on group size (more similar jobs = higher interest potential)
        enhanced_jobs = []
        for group_key, group_jobs in groups.items():
            group_size_factor = min(len(group_jobs), 5)  # Cap at 5 to prevent over-inflation
            for job in group_jobs:
                job.relevance_score += group_size_factor * 5  # Boost for being part of a larger group
                enhanced_jobs.append(job)
        
        return enhanced_jobs

    # ── Arbeitnow ────────────────────────────────────────────────────────────

    async def _search_arbeitnow(
        self, client: httpx.AsyncClient, query: str, country: str, remote_ok: bool
    ) -> list[Job]:
        try:
            params: dict[str, Any] = {"search": query, "page": 1}
            if remote_ok:
                params["remote"] = "true"
            # Add country code parameter if country is specified
            if country and country in _COUNTRY_CODES:
                params["country_code"] = _COUNTRY_CODES[country]
            resp = await client.get("https://www.arbeitnow.com/api/job-board-api", params=params)
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("data", [])[:50]:
                job_types: list[str] = item.get("job_types", [])
                jobs.append(Job(
                    id=str(item.get("slug", "")),
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    location=item.get("location", ""),
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=item.get("url", ""),
                    employment_type=job_types[0] if job_types else "full-time",
                    source="Arbeitnow",
                    tags=item.get("tags", []),
                    remote=bool(item.get("remote", False)),
                ))
            return jobs
        except Exception:
            return []

    # ── Remotive ─────────────────────────────────────────────────────────────

    async def _search_remotive(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            resp = await client.get(
                "https://remotive.com/api/remote-jobs",
                params={"search": query, "limit": 50},
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("jobs", []):
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    location=item.get("candidate_required_location", "Worldwide"),
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=item.get("url", ""),
                    employment_type=item.get("job_type", "full-time"),
                    source="Remotive",
                    tags=item.get("tags", []),
                    remote=True,
                ))
            return jobs
        except Exception:
            return []

    # ── RemoteOK ─────────────────────────────────────────────────────────────

    async def _search_remoteok(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            tags = quote_plus(query.replace(" ", ",").lower())
            resp = await client.get(
                f"https://remoteok.com/api?tags={tags}",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            data = resp.json()
            # First element is metadata, skip it
            items = [d for d in data if isinstance(d, dict) and "position" in d]
            jobs = []
            for item in items[:50]:
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("position", ""),
                    company=item.get("company", ""),
                    location=item.get("location") or "Remote",
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=item.get("url", ""),
                    employment_type="full-time",
                    source="RemoteOK",
                    tags=item.get("tags", []),
                    remote=True,
                ))
            return jobs
        except Exception:
            return []

    # ── The Muse ──────────────────────────────────────────────────────────────

    async def _search_themuse(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        try:
            params: dict[str, Any] = {"page": 0, "descending": "true"}
            if query:
                params["category"] = query
            resp = await client.get("https://www.themuse.com/api/public/jobs", params=params)
            resp.raise_for_status()
            results = resp.json().get("results", [])
            jobs = []
            for item in results[:50]:
                locations = item.get("locations", [{}])
                loc_name = locations[0].get("name", "") if locations else ""
                # Filter by country if specified
                if country and country != "Remote" and loc_name:
                    if country.lower() not in loc_name.lower() and "remote" not in loc_name.lower():
                        continue
                contents = item.get("contents", "")
                company_info = item.get("company", {})
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("name", ""),
                    company=company_info.get("name", ""),
                    location=loc_name or "Various",
                    description=_strip_html(contents)[:1500],
                    apply_url=item.get("refs", {}).get("landing_page", ""),
                    employment_type=item.get("type", "full-time").lower(),
                    source="The Muse",
                    tags=[c.get("name", "") for c in item.get("categories", [])],
                    remote="remote" in loc_name.lower() if loc_name else False,
                ))
            return jobs
        except Exception:
            return []

    # ── Himalayas ─────────────────────────────────────────────────────────────

    async def _search_himalayas(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            resp = await client.get(
                "https://himalayas.app/jobs/api",
                params={"limit": 50, "q": query},
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("jobs", []):
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("title", ""),
                    company=item.get("companyName", ""),
                    location=item.get("location", "Remote"),
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=item.get("applicationLink", item.get("url", "")),
                    employment_type=item.get("jobType", "full-time").lower(),
                    source="Himalayas",
                    tags=item.get("skills", []),
                    remote=True,
                ))
            return jobs
        except Exception:
            return []

    # ── Indeed ────────────────────────────────────────────────────────────────

    async def _search_indeed_rss(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """
        Indeed job search — tries RSS feed first; falls back to scraping
        JSON-LD structured data from the HTML search page.
        """
        _HEADERS = {
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
        }
        country_code = _COUNTRY_CODES.get(country, "us")

        # ── Try RSS feed first ────────────────────────────────────────────────
        rss_urls = [
            f"https://{'www' if country_code == 'us' else country_code}.indeed.com/rss",
            "https://www.indeed.com/rss",
        ]
        for url in rss_urls:
            try:
                resp = await client.get(
                    url,
                    params={"q": query, "l": country if country else "", "sort": "date"},
                    headers=_HEADERS,
                    timeout=12.0,
                )
                if resp.status_code == 403:
                    continue
                resp.raise_for_status()
                root = ET.fromstring(resp.content)
                jobs: list[Job] = []
                for item in root.findall(".//item")[:50]:
                    title = _xml_text(item, "title")
                    link  = _xml_text(item, "link")
                    desc  = _strip_html(_xml_text(item, "description"))
                    parts = [p.strip() for p in title.split(" - ")]
                    jobs.append(Job(
                        id=link,
                        title=parts[0] if parts else title,
                        company=parts[1] if len(parts) > 1 else "",
                        location=parts[2] if len(parts) > 2 else country,
                        description=desc[:1500],
                        apply_url=link,
                        employment_type="full-time",
                        source="Indeed",
                        tags=[],
                        remote="remote" in desc.lower(),
                    ))
                if jobs:
                    return jobs
            except Exception:
                continue

        # ── Fallback: scrape JSON-LD from HTML search page ────────────────────
        try:
            import json as _json
            resp = await client.get(
                "https://www.indeed.com/jobs",
                params={"q": query, "l": country or "United States", "sort": "date"},
                headers=_HEADERS,
                timeout=12.0,
            )
            if resp.status_code != 200:
                return []
            html = resp.text
            jobs = []
            ld_blocks = re.findall(
                r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
                html, re.DOTALL,
            )
            for block in ld_blocks:
                try:
                    data = _json.loads(block.strip())
                    items = data if isinstance(data, list) else [data]
                    for item in items:
                        if item.get("@type") != "JobPosting":
                            continue
                        title   = item.get("title", "")
                        org     = item.get("hiringOrganization", {})
                        company = org.get("name", "") if isinstance(org, dict) else ""
                        job_loc = item.get("jobLocation", {})
                        if isinstance(job_loc, dict):
                            addr   = job_loc.get("address", {})
                            city   = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                            region = addr.get("addressRegion",   "") if isinstance(addr, dict) else ""
                            loc    = f"{city}, {region}".strip(", ") or country
                        else:
                            loc = country
                        desc = _strip_html(item.get("description", ""))[:1500]
                        url  = item.get("url", "")
                        if not title:
                            continue
                        jobs.append(Job(
                            id=f"indeed_{abs(hash(title + company + loc))}",
                            title=title,
                            company=company,
                            location=loc,
                            description=desc,
                            apply_url=url,
                            employment_type=item.get("employmentType", "FULL_TIME").replace("_", "-").lower(),
                            source="Indeed",
                            tags=[],
                            remote="remote" in desc.lower() or "remote" in loc.lower(),
                        ))
                except Exception:
                    continue
            return jobs[:50]
        except Exception:
            return []


    # ── We Work Remotely RSS ──────────────────────────────────────────────────

    async def _search_weworkremotely(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            resp = await client.get(
                "https://weworkremotely.com/remote-jobs.rss",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            q = query.lower()
            jobs = []
            for item in root.findall(".//item"):
                title = _xml_text(item, "title")
                if q and q not in title.lower():
                    continue
                link = _xml_text(item, "link")
                desc = _strip_html(_xml_text(item, "description"))
                # WWR title: "Company: Job Title"
                parts = title.split(": ", 1)
                company = parts[0].strip() if len(parts) > 1 else ""
                job_title = parts[1].strip() if len(parts) > 1 else title
                jobs.append(Job(
                    id=link, title=job_title, company=company,
                    location="Remote", description=desc[:1500],
                    apply_url=link, employment_type="full-time",
                    source="WeWorkRemotely", tags=[], remote=True,
                ))
                if len(jobs) >= 20:
                    break
            return jobs
        except Exception:
            return []

    # ── Greenhouse (aggregated board) ─────────────────────────────────────────

    async def _search_greenhouse(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """
        Searches the Greenhouse job board API for top tech companies.
        Covers: Airbnb, Stripe, Figma, Notion, Airtable, Vercel, etc.
        """
        _TOP_GH_BOARDS = [
            "airbnb", "stripe", "figma", "notion", "airtable",
            "vercel", "databricks", "scale", "openai", "anthropic",
        ]
        q = query.lower()
        jobs: list[Job] = []
        for board in _TOP_GH_BOARDS:
            if len(jobs) >= 20:
                break
            try:
                resp = await client.get(
                    f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
                    params={"content": "true"},
                )
                if not resp.is_success:
                    continue
                data = resp.json()
                company_name = data.get("meta", {}).get("name", board.capitalize())
                for job in data.get("jobs", []):
                    title = job.get("title", "")
                    if q and q not in title.lower() and q not in job.get("content", "").lower():
                        continue
                    location = job.get("location", {}).get("name", "")
                    jobs.append(Job(
                        id=str(job.get("id", "")),
                        title=title,
                        company=company_name,
                        location=location,
                        description=_strip_html(job.get("content", ""))[:1500],
                        apply_url=job.get("absolute_url", ""),
                        employment_type="full-time",
                        source="Greenhouse",
                        tags=[d.get("name", "") for d in job.get("departments", [])],
                        remote="remote" in location.lower(),
                    ))
                    if len(jobs) >= 20:
                        break
            except Exception:
                continue
        return jobs

    # ── Lever (aggregated board) ──────────────────────────────────────────────

    async def _search_lever(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Searches Lever boards: Netflix, Spotify, Canva, Atlassian, etc."""
        _TOP_LEVER_BOARDS = [
            "netflix", "spotify", "canva", "atlassian", "shopify",
            "square", "twilio", "okta", "hashicorp", "elastic",
        ]
        q = query.lower()
        jobs: list[Job] = []
        for board in _TOP_LEVER_BOARDS:
            if len(jobs) >= 20:
                break
            try:
                resp = await client.get(
                    f"https://api.lever.co/v0/postings/{board}",
                    params={"mode": "json"},
                )
                if not resp.is_success:
                    continue
                for posting in resp.json():
                    text = posting.get("text", "")
                    desc = _strip_html(posting.get("descriptionPlain", posting.get("description", "")))
                    if q and q not in text.lower() and q not in desc.lower():
                        continue
                    loc = posting.get("categories", {}).get("location", "")
                    jobs.append(Job(
                        id=posting.get("id", ""),
                        title=text,
                        company=board.capitalize(),
                        location=loc or "Various",
                        description=desc[:1500],
                        apply_url=posting.get("hostedUrl", ""),
                        employment_type=posting.get("categories", {}).get("commitment", "full-time").lower(),
                        source="Lever",
                        tags=[posting.get("categories", {}).get("team", "")],
                        remote="remote" in loc.lower() if loc else False,
                    ))
                    if len(jobs) >= 20:
                        break
            except Exception:
                continue
        return jobs

    # ── Wellfound / AngelList ─────────────────────────────────────────────────

    async def _search_wellfound(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            resp = await client.get(
                "https://wellfound.com/jobs",
                params={"q": query, "remote": "true"},
                headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
            )
            # Wellfound doesn't have a public JSON API; fall back to a known RSS
            # (Wellfound does expose startup-specific RSS feeds)
            return []
        except Exception:
            return []

    # ── Dice (tech jobs) ──────────────────────────────────────────────────────

    async def _search_dice(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        try:
            resp = await client.get(
                "https://job-search-api.svc.dhigroupinc.com/v1/dice/jobs/search",
                params={
                    "q": query, "countryCode2": "US", "pageSize": "8",
                    "facets": "employmentType|postedDate|workplaceTypes",
                    "fields": "id,title,companyName,employerType,jobDescription,applyUrl,location,workplaceTypes",
                    "culture": "en",
                },
                headers={
                    "User-Agent": "Mozilla/5.0",
                    "x-api-key": "1YAt0R9wBg4WfsF9VB2778F5CHLAPMVW3WAZcKd8",
                },
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("data", {}).get("jobs", [])[:50]:
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("title", ""),
                    company=item.get("companyName", ""),
                    location=item.get("location", ""),
                    description=_strip_html(item.get("jobDescription", ""))[:1500],
                    apply_url=item.get("applyUrl", ""),
                    employment_type=item.get("employmentType", "full-time").lower(),
                    source="Dice",
                    tags=[item.get("workplaceTypes", "")],
                    remote="remote" in (item.get("workplaceTypes") or "").lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── ZipRecruiter ──────────────────────────────────────────────────────────

    async def _search_ziprecruiter(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        try:
            resp = await client.get(
                "https://api.ziprecruiter.com/jobs/v1",
                params={
                    "search": query,
                    "location": country,
                    "radius_miles": "25",
                    "days_ago": "30",
                    "jobs_per_page": "8",
                    "page": "1",
                    "api_key": "auvnfd8p9e7cde57a0hl5c65dg85ee7x",  # public demo key
                },
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("jobs", []):
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("name", ""),
                    company=item.get("hiring_company", {}).get("name", ""),
                    location=item.get("location", ""),
                    description=_strip_html(item.get("snippet", ""))[:1500],
                    apply_url=item.get("job_url", ""),
                    employment_type="full-time",
                    source="ZipRecruiter",
                    tags=[],
                    remote=item.get("work_from_home", False),
                ))
            return jobs
        except Exception:
            return []

    # ── Adzuna (US + global, free API key required) ───────────────────────────

    async def _search_adzuna(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """Adzuna: free API, sign up at developer.adzuna.com for app_id + app_key."""
        import os
        app_id  = os.environ.get("ADZUNA_APP_ID", "")
        app_key = os.environ.get("ADZUNA_APP_KEY", "")
        if not app_id or not app_key:
            return []
        try:
            country_code = _COUNTRY_CODES.get(country, "us").lower()
            resp = await client.get(
                f"https://api.adzuna.com/v1/api/jobs/{country_code}/search/1",
                params={
                    "app_id": app_id, "app_key": app_key,
                    "results_per_page": 50,
                    "what": query, "content-type": "application/json",
                },
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("results", [])[:50]:
                loc = item.get("location", {}).get("display_name", "")
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("title", ""),
                    company=item.get("company", {}).get("display_name", ""),
                    location=loc,
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=item.get("redirect_url", ""),
                    employment_type=item.get("contract_time", "full-time"),
                    source="Adzuna",
                    tags=item.get("category", {}).get("label", "").split(","),
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Jobicy (remote-first) ─────────────────────────────────────────────────

    async def _search_jobicy(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Jobicy: free JSON feed, remote-first jobs."""
        try:
            resp = await client.get(
                "https://jobicy.com/?feed=job_feed",
                params={"search_keywords": query, "job_types": "full-time,contract"},
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            # Jobicy feed is RSS/XML
            root = ET.fromstring(resp.content)
            jobs = []
            for item in root.findall(".//item")[:50]:
                title   = _xml_text(item, "title")
                link    = _xml_text(item, "link")
                desc    = _strip_html(_xml_text(item, "description"))
                # Extract company from title "Job Title at Company"
                parts   = title.split(" at ", 1)
                job_title = parts[0].strip()
                company   = parts[1].strip() if len(parts) > 1 else ""
                jobs.append(Job(
                    id=link, title=job_title, company=company,
                    location="Remote",
                    description=desc[:1500], apply_url=link,
                    employment_type="full-time",
                    source="Jobicy", tags=[], remote=True,
                ))
                if len(jobs) >= 20:
                    break
            return jobs
        except Exception:
            return []

    # ── AIjobs.net (dedicated AI job board) ──────────────────────────────────

    async def _search_aijobs_net(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """aijobs.net: free JSON feed dedicated to AI/ML jobs."""
        try:
            resp = await client.get(
                "https://aijobs.net/feed.json",
                headers={"User-Agent": "Mozilla/5.0"},
            )
            resp.raise_for_status()
            q_words = [w.lower() for w in query.split() if len(w) >= 3]
            jobs = []
            for item in resp.json():
                title = item.get("title", "")
                desc  = item.get("description", "")
                full  = (title + " " + desc).lower()
                # Must match at least one query word
                if q_words and not any(w in full for w in q_words):
                    continue
                company = item.get("company", {})
                company_name = company.get("name", "") if isinstance(company, dict) else str(company)
                loc = item.get("location", "Remote")
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=title,
                    company=company_name,
                    location=loc,
                    description=_strip_html(desc)[:1500],
                    apply_url=item.get("url", ""),
                    employment_type=item.get("type", "full-time"),
                    source="AIjobs.net",
                    tags=item.get("tags", []),
                    remote=item.get("remote", False) or "remote" in loc.lower(),
                ))
                if len(jobs) >= 20:
                    break
            return jobs
        except Exception:
            return []

    # ── SerpAPI Google Jobs (optional, needs SERPAPI_KEY env var) ─────────────

    async def _search_serpapi_google_jobs(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """
        Google Jobs via SerpAPI. Get a free key at serpapi.com (100 searches/month).
        Set SERPAPI_KEY in .env to enable.
        """
        import os
        api_key = os.environ.get("SERPAPI_KEY", "")
        if not api_key:
            return []
        try:
            resp = await client.get(
                "https://serpapi.com/search.json",
                params={
                    "engine": "google_jobs",
                    "q": f"{query} jobs",
                    "location": country if country and country != "All" else "United States",
                    "api_key": api_key,
                    "num": "20",
                },
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("jobs_results", [])[:50]:
                ext = item.get("detected_extensions", {})
                location = item.get("location", "")
                jobs.append(Job(
                    id=item.get("job_id", ""),
                    title=item.get("title", ""),
                    company=item.get("company_name", ""),
                    location=location,
                    description=item.get("description", "")[:1500],
                    apply_url=item.get("related_links", [{}])[0].get("link", ""),
                    employment_type=ext.get("schedule_type", "full-time"),
                    source="Google Jobs",
                    tags=[],
                    remote="remote" in location.lower() or ext.get("work_from_home", False),
                ))
            return jobs
        except Exception:
            return []

    # ── USAJobs.gov (US federal jobs, no key needed) ──────────────────────────

    async def _search_usajobs(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """USAJobs.gov — US federal government positions. No API key needed."""
        if country and country not in ("United States", "All", ""):
            return []
        try:
            resp = await client.get(
                "https://data.usajobs.gov/api/Search",
                params={"Keyword": query, "ResultsPerPage": "15"},
                headers={
                    "Host": "data.usajobs.gov",
                    "User-Agent": "career-copilot/1.0",
                    "Authorization-Key": "",   # public endpoint works without key
                },
            )
            resp.raise_for_status()
            jobs = []
            for item in resp.json().get("SearchResult", {}).get("SearchResultItems", []):
                pos = item.get("MatchedObjectDescriptor", {})
                locs = pos.get("PositionLocation", [])
                loc = locs[0].get("LocationName", "United States") if locs else "United States"
                jobs.append(Job(
                    id=pos.get("PositionID", ""),
                    title=pos.get("PositionTitle", ""),
                    company=pos.get("OrganizationName", "US Government"),
                    location=loc,
                    description=pos.get("UserArea", {}).get("Details", {})
                        .get("JobSummary", "")[:1500],
                    apply_url=pos.get("ApplyURI", [""])[0],
                    employment_type=pos.get("PositionSchedule", [{}])[0].get("Name", "full-time"),
                    source="USAJobs",
                    tags=[],
                    remote="remote" in loc.lower() or "telework" in
                        pos.get("UserArea", {}).get("Details", {})
                        .get("TeleworkEligible", "").lower(),
                ))
                if len(jobs) >= 15:
                    break
            return jobs
        except Exception:
            return []

    # ── Google Careers (public JSON API, no key needed) ──────────────────────

    async def _search_google_careers(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Google Careers official search API — no key required."""
        try:
            resp = await client.get(
                "https://careers.google.com/api/jobs/jobs-v1/search/",
                params={"q": query, "page_size": 20, "sort_by": "relevance"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                locs = item.get("locations", [])
                loc = locs[0].get("display", "") if locs else ""
                jobs.append(Job(
                    id=item.get("job_id", item.get("id", "")),
                    title=item.get("title", ""),
                    company="Google",
                    location=loc,
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=f"https://careers.google.com/jobs/results/{item.get('job_id','')}",
                    employment_type=item.get("employment_type", "full-time"),
                    source="Google",
                    tags=item.get("categories", []),
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Amazon Jobs (public JSON API, no key needed) ──────────────────────────

    async def _search_amazon_jobs(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """Amazon Jobs public search endpoint."""
        try:
            country_map = {"United States": "USA", "United Kingdom": "GBR",
                           "Canada": "CAN", "India": "IND", "Germany": "DEU"}
            cc = country_map.get(country, "USA")
            resp = await client.get(
                "https://www.amazon.jobs/en/search.json",
                params={
                    "query": query,
                    "normalized_country_code[]": cc,
                    "result_limit": 50,
                    "radius": "24km",
                    "facets[]": ["normalized_country_code","normalized_state_name","normalized_city_name","location","business_category","category","schedule_type_id","employee_class","normalized_location","job_function_id","is_manager","is_intern"],
                },
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                loc = item.get("normalized_location", item.get("location", ""))
                jobs.append(Job(
                    id=item.get("id_icims", item.get("id", "")),
                    title=item.get("title", ""),
                    company="Amazon",
                    location=loc,
                    description=_strip_html(item.get("description_short", item.get("description", "")))[:1500],
                    apply_url="https://www.amazon.jobs" + item.get("job_path", ""),
                    employment_type=item.get("job_schedule_type", "full-time"),
                    source="Amazon",
                    tags=item.get("job_category", "").split(","),
                    remote="remote" in loc.lower() or "virtual" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Apple Jobs (public JSON API, no key needed) ───────────────────────────

    async def _search_apple_jobs(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Apple Careers public search."""
        try:
            resp = await client.get(
                "https://jobs.apple.com/api/role/search",
                params={"q": query, "filters.resultPerPage": "20", "filters.page": "1"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("searchResults", []):
                locs = item.get("locations", [{}])
                loc = locs[0].get("name", "") if locs else ""
                jobs.append(Job(
                    id=item.get("positionId", ""),
                    title=item.get("postingTitle", ""),
                    company="Apple",
                    location=loc,
                    description=item.get("jobSummary", "")[:1500],
                    apply_url=f"https://jobs.apple.com/en-us/details/{item.get('positionId','')}",
                    employment_type="full-time",
                    source="Apple",
                    tags=[item.get("team", {}).get("teamName", "")],
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Microsoft Jobs (public API, no key needed) ────────────────────────────

    async def _search_microsoft_jobs(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Microsoft Careers via their public GCS search API."""
        try:
            resp = await client.get(
                "https://gcsservices.careers.microsoft.com/search/api/v1/search",
                params={"q": query, "l": "en_us", "pgSz": "20", "from": "0"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("operationResult", {}).get("result", {}).get("jobs", []):
                loc = item.get("location", "")
                jobs.append(Job(
                    id=str(item.get("jobId", "")),
                    title=item.get("title", ""),
                    company="Microsoft",
                    location=loc,
                    description=_strip_html(item.get("description", ""))[:1500],
                    apply_url=f"https://jobs.careers.microsoft.com/global/en/job/{item.get('jobId','')}",
                    employment_type="full-time",
                    source="Microsoft",
                    tags=[item.get("category", "")],
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Meta Careers (public GraphQL, no key needed) ──────────────────────────

    async def _search_meta_careers(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Meta (Facebook) Careers public GraphQL endpoint."""
        try:
            payload = {
                "operationName": "SearchJobsQuery",
                "variables": {"search_input": {"q": query, "divisions": [], "offices": [], "roles": [], "leadership_levels": [], "results_per_page": 20, "life_at_meta": [], "teams": [], "is_leadership": False, "is_remote_only": False}},
                "doc_id": "7282234115132024",
            }
            resp = await client.post(
                "https://www.metacareers.com/graphql",
                json=payload,
                headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"},
                timeout=12.0,
            )
            resp.raise_for_status()
            edges = (resp.json().get("data", {}).get("job_search", {}).get("edges") or [])
            jobs: list[Job] = []
            for edge in edges[:50]:
                n = edge.get("node", {})
                loc = n.get("workplace_type") or (n.get("offices") or [{}])[0].get("name", "")
                jobs.append(Job(
                    id=str(n.get("id", "")),
                    title=n.get("title", ""),
                    company="Meta",
                    location=loc,
                    description=_strip_html(n.get("description", ""))[:1500],
                    apply_url=f"https://www.metacareers.com/jobs/{n.get('id','')}",
                    employment_type="full-time",
                    source="Meta",
                    tags=n.get("teams", []),
                    remote="remote" in loc.lower() or n.get("workplace_type", "").lower() == "remote",
                ))
            return jobs
        except Exception:
            return []

    # ── NVIDIA Jobs (Workday public API) ──────────────────────────────────────

    async def _search_nvidia_jobs(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """NVIDIA Careers via Workday public search."""
        try:
            resp = await client.post(
                "https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/NVIDIAExternalCareerSite/jobs",
                json={"appliedFacets": {}, "limit": 50, "offset": 0, "searchText": query},
                headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobPostings", []):
                loc = item.get("locationsText", "")
                slug = item.get("externalPath", "")
                jobs.append(Job(
                    id=item.get("bulletFields", [""])[0] if item.get("bulletFields") else slug,
                    title=item.get("title", ""),
                    company="NVIDIA",
                    location=loc,
                    description=item.get("jobDescription", "")[:1500],
                    apply_url=f"https://nvidia.wd5.myworkdayjobs.com/en-US/NVIDIAExternalCareerSite{slug}",
                    employment_type="full-time",
                    source="NVIDIA",
                    tags=[],
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── OpenAI Careers (Greenhouse) ───────────────────────────────────────────

    async def _search_openai_jobs(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """OpenAI jobs via Greenhouse board API."""
        try:
            resp = await client.get(
                "https://boards-api.greenhouse.io/v1/boards/openai/jobs",
                params={"content": "true"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10.0,
            )
            resp.raise_for_status()
            q = query.lower()
            q_words = [w for w in q.split() if len(w) >= 3]
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                title = item.get("title", "")
                full = (title + " " + item.get("content", "")).lower()
                if not any(w in full for w in q_words):
                    continue
                loc = (item.get("location") or {}).get("name", "Remote")
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=title,
                    company="OpenAI",
                    location=loc,
                    description=_strip_html(item.get("content", ""))[:1500],
                    apply_url=item.get("absolute_url", ""),
                    employment_type="full-time",
                    source="OpenAI",
                    tags=[item.get("departments", [{}])[0].get("name", "")] if item.get("departments") else [],
                    remote="remote" in loc.lower(),
                ))
                if len(jobs) >= 15: break
            return jobs
        except Exception:
            return []

    # ── Anthropic Careers (Greenhouse) ────────────────────────────────────────

    async def _search_anthropic_jobs(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Anthropic jobs via Greenhouse board API."""
        try:
            resp = await client.get(
                "https://boards-api.greenhouse.io/v1/boards/anthropic/jobs",
                params={"content": "true"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10.0,
            )
            resp.raise_for_status()
            q_words = [w for w in query.lower().split() if len(w) >= 3]
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                title = item.get("title", "")
                full = (title + " " + item.get("content", "")).lower()
                if not any(w in full for w in q_words):
                    continue
                loc = (item.get("location") or {}).get("name", "Remote")
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=title,
                    company="Anthropic",
                    location=loc,
                    description=_strip_html(item.get("content", ""))[:1500],
                    apply_url=item.get("absolute_url", ""),
                    employment_type="full-time",
                    source="Anthropic",
                    tags=[],
                    remote="remote" in loc.lower(),
                ))
                if len(jobs) >= 15: break
            return jobs
        except Exception:
            return []

    # ── Glassdoor (public job feed) ───────────────────────────────────────────

    async def _search_glassdoor(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """Glassdoor public job listings via their undocumented search API."""
        try:
            resp = await client.get(
                "https://www.glassdoor.com/api/jobs.htm",
                params={"action": "search", "jobType": "all", "keyword": query, "country": country, "numPerPage": 20},
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.glassdoor.com"},
                timeout=10.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobListings", {}).get("jobListings", []):
                j = item.get("jobListing", {})
                loc = j.get("locationName", "")
                jobs.append(Job(
                    id=str(j.get("jobListingId", "")),
                    title=j.get("jobTitleText", ""),
                    company=j.get("employerInfo", {}).get("name", ""),
                    location=loc,
                    description=_strip_html(j.get("descriptionFragment", ""))[:1500],
                    apply_url=f"https://www.glassdoor.com/job-listing/j?jl={j.get('jobListingId','')}",
                    employment_type="full-time",
                    source="Glassdoor",
                    tags=[],
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── CareerBuilder (RSS feed) ──────────────────────────────────────────────

    async def _search_careerbuilder(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """CareerBuilder public RSS feed."""
        try:
            resp = await client.get(
                "https://www.careerbuilder.com/jobs/rss",
                params={"q": query, "location": country, "radius": "30"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=10.0,
            )
            resp.raise_for_status()
            root = ET.fromstring(resp.content)
            jobs: list[Job] = []
            for item in root.findall(".//item")[:50]:
                title = _xml_text(item, "title")
                link  = _xml_text(item, "link")
                desc  = _strip_html(_xml_text(item, "description"))
                parts = title.split(" - ")
                jobs.append(Job(
                    id=link,
                    title=parts[0].strip() if parts else title,
                    company=parts[1].strip() if len(parts) > 1 else "",
                    location=parts[2].strip() if len(parts) > 2 else country,
                    description=desc[:1500],
                    apply_url=link,
                    employment_type="full-time",
                    source="CareerBuilder",
                    tags=[],
                    remote="remote" in desc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── Jooble (aggregates Monster, Glassdoor, CareerBuilder — needs free key) ─

    async def _search_jooble(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """
        Jooble aggregates Monster, Glassdoor, CareerBuilder, and 140+ other boards.
        Get a free API key at https://jooble.org/api/about
        Set JOOBLE_API_KEY in your .env to enable.
        """
        import os
        api_key = os.environ.get("JOOBLE_API_KEY", "")
        if not api_key:
            return []
        try:
            resp = await client.post(
                f"https://jooble.org/api/{api_key}",
                json={"keywords": query, "location": country, "page": "1", "resultonpage": "25"},
                headers={"Content-Type": "application/json"},
                timeout=12.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                loc = item.get("location", "")
                jobs.append(Job(
                    id=item.get("id", ""),
                    title=item.get("title", ""),
                    company=item.get("company", ""),
                    location=loc,
                    description=_strip_html(item.get("snippet", ""))[:1500],
                    apply_url=item.get("link", ""),
                    employment_type=item.get("type", "full-time"),
                    source="Jooble",
                    tags=[],
                    remote="remote" in loc.lower(),
                ))
            return jobs
        except Exception:
            return []

    # ── LinkedIn (public jobs-guest API, no auth required) ───────────────────

    async def _search_linkedin(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """Scrape LinkedIn public job listings via their jobs-guest search API."""
        try:
            import json as _json
            location = country if country and country.lower() not in ("all", "") else "United States"
            jobs: list[Job] = []

            for start in [0, 25]:
                resp = await client.get(
                    "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
                    params={"keywords": query, "location": location, "start": start, "f_TPR": "r86400"},
                    headers={
                        "User-Agent": (
                            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/124.0.0.0 Safari/537.36"
                        ),
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Accept-Language": "en-US,en;q=0.5",
                        "Referer": "https://www.linkedin.com/jobs/",
                    },
                    timeout=12.0,
                )
                if resp.status_code != 200:
                    break

                html = resp.text
                if not html.strip():
                    break

                job_ids = re.findall(r'data-entity-urn="urn:li:jobPosting:(\d+)"', html)
                if not job_ids:
                    job_ids = re.findall(r'data-job-id="(\d+)"', html)

                titles    = re.findall(r'class="base-search-card__title"[^>]*>\s*([^<]+?)\s*<', html)
                companies = re.findall(
                    r'class="base-search-card__subtitle"[^>]*>.*?<a[^>]*>\s*([^<]+?)\s*<',
                    html, re.DOTALL,
                )
                locs = re.findall(r'class="job-search-card__location"[^>]*>\s*([^<]+?)\s*<', html)

                for i, job_id in enumerate(job_ids):
                    title   = titles[i].strip()   if i < len(titles)    else ""
                    company = companies[i].strip() if i < len(companies) else ""
                    loc     = locs[i].strip()      if i < len(locs)      else location
                    if not title:
                        continue
                    jobs.append(Job(
                        id=f"linkedin_{job_id}",
                        title=title,
                        company=company,
                        location=loc,
                        description="",
                        apply_url=f"https://www.linkedin.com/jobs/view/{job_id}/",
                        employment_type="full-time",
                        source="LinkedIn",
                        tags=[],
                        remote="remote" in loc.lower(),
                    ))

                if len(job_ids) < 20:
                    break

            return jobs[:50]
        except Exception:
            return []

    # ── Monster (HTML + JSON-LD structured data) ──────────────────────────────

    async def _search_monster(
        self, client: httpx.AsyncClient, query: str, country: str
    ) -> list[Job]:
        """Scrape Monster job listings using JSON-LD structured data."""
        try:
            import json as _json
            location = country if country and country.lower() not in ("all", "") else "United States"
            resp = await client.get(
                "https://www.monster.com/jobs/search",
                params={"q": query, "where": location, "page": 1, "so": "m.h.sh"},
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/124.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "en-US,en;q=0.9",
                },
                timeout=12.0,
            )
            if resp.status_code != 200:
                return []

            html = resp.text
            jobs: list[Job] = []

            ld_blocks = re.findall(
                r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
                html, re.DOTALL,
            )
            for block in ld_blocks:
                try:
                    data = _json.loads(block.strip())
                    items = data if isinstance(data, list) else [data]
                    for item in items:
                        if item.get("@type") != "JobPosting":
                            continue
                        title = item.get("title", "")
                        org   = item.get("hiringOrganization", {})
                        company = org.get("name", "") if isinstance(org, dict) else ""
                        job_loc = item.get("jobLocation", {})
                        if isinstance(job_loc, dict):
                            addr   = job_loc.get("address", {})
                            city   = addr.get("addressLocality", "") if isinstance(addr, dict) else ""
                            region = addr.get("addressRegion",   "") if isinstance(addr, dict) else ""
                            loc    = f"{city}, {region}".strip(", ") or location
                        else:
                            loc = location
                        desc = _strip_html(item.get("description", ""))[:1500]
                        url  = item.get("url", "") or ""
                        if not title:
                            continue
                        jobs.append(Job(
                            id=f"monster_{abs(hash(title + company + loc))}",
                            title=title,
                            company=company,
                            location=loc,
                            description=desc,
                            apply_url=url,
                            employment_type=item.get("employmentType", "FULL_TIME").replace("_", "-").lower(),
                            source="Monster",
                            tags=[],
                            remote="remote" in desc.lower() or "remote" in loc.lower(),
                        ))
                except Exception:
                    continue

            # Fallback: parse job cards from HTML
            if not jobs:
                card_pattern = re.compile(
                    r'<article[^>]+class="[^"]*job-[^"]*"[^>]*>(.*?)</article>', re.DOTALL
                )
                for card in card_pattern.findall(html)[:50]:
                    t_m = re.search(r'<h2[^>]*>\s*<a[^>]*>([^<]+)<', card)
                    c_m = re.search(r'class="[^"]*company[^"]*"[^>]*>([^<]+)<', card)
                    l_m = re.search(r'class="[^"]*location[^"]*"[^>]*>([^<]+)<', card)
                    u_m = re.search(r'href="(https?://[^"]*monster\.com/jobs/[^"]+)"', card)
                    title   = t_m.group(1).strip() if t_m else ""
                    company = c_m.group(1).strip() if c_m else ""
                    loc     = l_m.group(1).strip() if l_m else location
                    url     = u_m.group(1)         if u_m else ""
                    if not title:
                        continue
                    jobs.append(Job(
                        id=f"monster_{abs(hash(title + company))}",
                        title=title,
                        company=company,
                        location=loc,
                        description="",
                        apply_url=url,
                        employment_type="full-time",
                        source="Monster",
                        tags=[],
                        remote="remote" in loc.lower(),
                    ))

            return jobs[:50]
        except Exception:
            return []

    # ── Generic Greenhouse board helper ──────────────────────────────────────

    async def _gh_board(
        self, client: httpx.AsyncClient, query: str, board: str, company: str
    ) -> list[Job]:
        """Fetch jobs from any Greenhouse board. Used by AI-company shortcuts below."""
        try:
            resp = await client.get(
                f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs",
                params={"content": "true"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            q_words = [w for w in query.lower().split() if len(w) >= 3]
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                title = item.get("title", "")
                content = item.get("content", "")
                if q_words and not any(w in (title + content).lower() for w in q_words):
                    continue
                loc = (item.get("location") or {}).get("name", "Remote")
                dept = ""
                if item.get("departments"):
                    dept = item["departments"][0].get("name", "")
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=title,
                    company=company,
                    location=loc,
                    description=_strip_html(content)[:1500],
                    apply_url=item.get("absolute_url", ""),
                    employment_type="full-time",
                    source=company,
                    tags=[dept] if dept else [],
                    remote="remote" in loc.lower(),
                ))
                if len(jobs) >= 20:
                    break
            return jobs
        except Exception:
            return []

    # ── Generic Lever board helper ────────────────────────────────────────────

    async def _lever_board(
        self, client: httpx.AsyncClient, query: str, slug: str, company: str
    ) -> list[Job]:
        """Fetch jobs from any Lever board."""
        try:
            resp = await client.get(
                f"https://api.lever.co/v0/postings/{slug}",
                params={"mode": "json", "limit": "50"},
                headers={"User-Agent": "Mozilla/5.0"},
                timeout=12.0,
            )
            resp.raise_for_status()
            q_words = [w for w in query.lower().split() if len(w) >= 3]
            jobs: list[Job] = []
            for item in resp.json():
                title = item.get("text", "")
                desc = _strip_html(item.get("descriptionBody") or item.get("description") or "")
                if q_words and not any(w in (title + desc).lower() for w in q_words):
                    continue
                cats = item.get("categories") or {}
                loc = cats.get("location") or cats.get("allLocations") or ["Remote"]
                loc = loc[0] if isinstance(loc, list) else loc
                jobs.append(Job(
                    id=item.get("id", ""),
                    title=title,
                    company=company,
                    location=str(loc),
                    description=desc[:1500],
                    apply_url=item.get("hostedUrl", ""),
                    employment_type="full-time",
                    source=company,
                    tags=[cats.get("team", "")],
                    remote="remote" in str(loc).lower(),
                ))
                if len(jobs) >= 20:
                    break
            return jobs
        except Exception:
            return []

    # ── AI-company career portals ─────────────────────────────────────────────

    async def _search_huggingface_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Hugging Face — Greenhouse board."""
        return await self._gh_board(client, query, "huggingface", "Hugging Face")

    async def _search_cohere_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Cohere — Lever board."""
        return await self._lever_board(client, query, "cohere", "Cohere")

    async def _search_mistral_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Mistral AI — Lever board."""
        return await self._lever_board(client, query, "mistral", "Mistral AI")

    async def _search_scale_ai_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Scale AI — Greenhouse board."""
        return await self._gh_board(client, query, "scaleai", "Scale AI")

    async def _search_databricks_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Databricks — Greenhouse board."""
        return await self._gh_board(client, query, "databricks", "Databricks")

    async def _search_perplexity_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Perplexity AI — Greenhouse board."""
        return await self._gh_board(client, query, "perplexityai", "Perplexity AI")

    async def _search_xai_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """xAI (Grok) — Greenhouse board."""
        return await self._gh_board(client, query, "xai", "xAI")

    async def _search_stability_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Stability AI — Greenhouse board."""
        return await self._gh_board(client, query, "stabilityai", "Stability AI")

    async def _search_elevenlabs_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """ElevenLabs — Greenhouse board."""
        return await self._gh_board(client, query, "elevenlabs", "ElevenLabs")

    async def _search_runway_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Runway ML — Greenhouse board."""
        return await self._gh_board(client, query, "runwayml", "Runway")

    async def _search_deepmind_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Google DeepMind — Greenhouse board."""
        return await self._gh_board(client, query, "deepmind", "DeepMind")

    async def _search_midjourney_jobs(self, client: httpx.AsyncClient, query: str) -> list[Job]:
        """Midjourney — Greenhouse board."""
        return await self._gh_board(client, query, "midjourney", "Midjourney")

    # ── CareerCopilot v1 (local aggregator on port 8000) ─────────────────────

    async def _search_career_copilot_v1(
        self, client: httpx.AsyncClient, query: str
    ) -> list[Job]:
        """Pull results from the career-copilot-ai v1 aggregator running on :8000."""
        try:
            resp = await client.get(
                "http://localhost:8000/api/jobs/search",
                params={"q": query, "limit": 50},
                timeout=8.0,
            )
            resp.raise_for_status()
            jobs: list[Job] = []
            for item in resp.json().get("jobs", []):
                jobs.append(Job(
                    id=str(item.get("id", "")),
                    title=item.get("title", ""),
                    company=item.get("company", ""),
                    location=item.get("location", ""),
                    description=item.get("description", "")[:1500],
                    apply_url=item.get("url", "") or item.get("job_url", ""),
                    employment_type="full-time",
                    source="CareerCopilot",
                    tags=[],
                    remote="remote" in item.get("location", "").lower(),
                ))
            return jobs
        except Exception:
            return []
